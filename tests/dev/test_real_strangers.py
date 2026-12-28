"""Everything TARS answers to, tried by people it is not meant for, in a real test Home Assistant.

    .local/venv-ha/bin/python -m pytest tests/dev/test_real_strangers.py

Three of them: somebody who is not signed in, `visitor`, who may switch things but not change them, and `reader`, who may
only look. What there is to try is read from the code, so that nothing new is forgotten here.
"""

from __future__ import annotations

import http.client
import json
import re
import secrets
import urllib.error

import pytest

pytest.importorskip("aiohttp")
pytest.importorskip("yaml")

from test_demo_home import REPO, wait_for
from test_real_camera_night import CameraNight

CODE = REPO / "custom_components" / "tars"
# who only looks may do these: see the home, and wipe a message off the page
LOOKING = {"tars/home"}
FOR_EVERYBODY = {
    "tars/home": {},
    "tars/home/tones": {"room": "living_room", "tones": [{"k": 2700, "used": 1}]},
    "tars/home/dismiss": {"message_id": "x"},
    "tars/home/timer": {"device": "?", "minutes": 5},
    "tars/home/wake": {"skip": True},
    "tars/home/guard": {"do": "good"},
    "tars/home/moment": {"room": "living_room", "on": True},
}
# how the code calls its own names
NAMES = {"HOME": "tars/home", "NAME": "tars/camera", "GUEST": "tars/guests"}
NO = {"unauthorized", "invalid_format", "unknown_command", "not_allowed", "not_found"}
ACTIONS = {
    "hold": {"room": "living_room"},
    "release": {},
    "notify": {"level": "danger", "message": "x"},
    "play": {"room": "living_room"},
    "record": {"place": "x"},
}


def commands() -> set[str]:
    """Every command of TARS, as the code names it."""
    found: set[str] = set()
    for file in CODE.rglob("*.py"):
        code = file.read_text(encoding="utf-8")
        for word in re.findall(r'vol\.Required\("type"\): (f?"[^"]+"|[A-Z]+)', code):
            name = NAMES.get(word) or re.sub(r"\{([A-Z]+)\}", lambda m: NAMES[m[1]], word.strip('f"'))
            if "{name}" not in name:
                found.add(name)
        prefix = {"hosts.py": "tars/guests/", "commands.py": "tars/camera/"}.get(file.name)
        if prefix:
            found |= {prefix + name for name in re.findall(r'^@command\(\s*"([a-z]+)"', code, re.MULTILINE)}
    return found


class Strangers(CameraNight):
    name = "strangers"

    def raw(self, method: str, path: str, token: str | None = None) -> tuple[int, bytes]:
        """As it stands there, also what a browser would tidy up before."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, headers={"Authorization": f"Bearer {token}"} if token else {})
            answer = connection.getresponse()
            return answer.status, answer.read()
        finally:
            connection.close()

    def add_reader(self) -> None:
        """Somebody who may look at everything and touch nothing."""
        word = secrets.token_urlsafe(16)
        [made] = self.ask({"type": "config/auth/create", "name": "reader", "group_ids": ["system-read-only"]})
        account = {"user_id": made["user"]["id"], "username": "reader", "password": word}
        assert self.ask({"type": "config/auth_provider/homeassistant/create", **account}) == [None]
        client = f"{self.login['url']}/"
        flow = self.request(
            "/auth/login_flow", {"client_id": client, "handler": ["homeassistant", None], "redirect_uri": client}
        )
        given = {"client_id": client, "username": "reader", "password": word}
        code = self.request(f"/auth/login_flow/{flow['flow_id']}", given)["result"]
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        form = f"grant_type=authorization_code&code={code}&client_id={client}"
        connection.request("POST", "/auth/token", form, {"Content-Type": "application/x-www-form-urlencoded"})
        self.login["reader"] = {"token": json.loads(connection.getresponse().read())["access_token"]}
        connection.close()

    def tried(self, who: str, *messages: dict) -> list:
        """The answers this person gets, one by one."""
        mine, self.login["visitor"] = self.login["visitor"], self.login[who]
        try:
            return self.ask(*messages, visitor=True)
        finally:
            self.login["visitor"] = mine

    def everything(self) -> tuple:
        """What nobody of them may change."""
        [now] = self.ask({"type": "tars/get"})
        lamps = {name: state["state"] for name, state in self.states().items() if name.startswith(("light.", "switch."))}
        entries = sorted(each["entry_id"] for each in self.request("/api/config/config_entries/entry"))
        return now["settings"], now["revision"], lamps, entries, len(self.ask({"type": "tars/camera/list", "count": 50})[0]["reports"])


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    instance = Strangers(tmp_path_factory.mktemp("strangers"))
    try:
        flow = instance.request("/api/config/config_entries/flow", {"handler": "tars"})
        instance.request(f"/api/config/config_entries/flow/{flow['flow_id']}", {})
        settings = instance.suggested()
        devices = instance.ask({"type": "tars/get"})[0]["inventory"]["devices"]
        [camera] = [each["id"] for each in devices if each["kind"] == "camera"]
        settings["devices"][camera] = {"room": "hallway"}
        settings["features"] |= {"guard": True, "camera": True, "guests": True, "choreo": True, "timer": True, "wake": True}
        settings["options"]["camera"] |= {"cameras": [{"id": camera, "rooms": []}]}
        settings["options"]["guests"] |= {"rooms": ["bedroom"]}
        saved = instance.ask({"type": "tars/save", "settings": settings, "revision": 0})[0]
        assert saved["revision"] == 1, saved
        assert instance.ask({"type": "tars/start"}) == [None]
        wait_for(lambda: instance.ask({"type": "tars/camera/list", "count": 1})[0] != "unknown_command", 20)
        instance.filmed(instance.record())
        instance.add_reader()
        yield instance
    finally:
        instance.stop()


def test_every_command_is_found() -> None:
    """If the code is written differently one day, this test must not become an empty one."""
    found = commands()
    assert {"tars/get", "tars/report", "tars/hue/pair", "tars/guests/invite", "tars/camera/export", "tars/camera"} <= found
    assert len(found) >= 50 and set(FOR_EVERYBODY) == {name for name in found if name.startswith("tars/home")}


@pytest.mark.parametrize("who", ["visitor", "reader"])
def test_no_command_for_administrators(home, who: str) -> None:
    before, wanted = home.everything(), sorted(commands() - set(FOR_EVERYBODY))
    some = {"revision": 1, "on": True, "text": '{"tars": 1}', "copy": False, "settings": before[0], "room": "bedroom"}
    for name in wanted:
        [bare, full] = home.tried(who, {"type": name}, {"type": name, **some})
        if name == "tars/camera":
            # listening is answered as in a home without cameras: there are none
            assert (bare, full) == (None, "invalid_format")
            continue
        assert {bare, full} <= NO, (name, bare, full)
        if name.startswith("tars/camera/"):
            assert bare == full == "unknown_command", name
    assert home.everything() == before


def test_who_only_looks_changes_nothing(home) -> None:
    before = home.everything()
    device = next(each["id"] for each in home.ask({"type": "tars/get"})[0]["inventory"]["devices"] if each["kind"] == "media")
    for name, values in FOR_EVERYBODY.items():
        values = {key: device if value == "?" else value for key, value in values.items()}
        [answer] = home.tried("reader", {"type": name, **values})
        assert (answer is None) == (name in LOOKING | {"tars/home/dismiss"}) or answer in NO, (name, answer)
    for action, data in ACTIONS.items():
        with pytest.raises(urllib.error.HTTPError) as refused:
            home.request(f"/api/services/tars/{action}", data, token=home.login["reader"]["token"])
        assert refused.value.code == 401, action
    assert home.everything() == before


def test_every_action_is_tried() -> None:
    known = set(re.findall(r"^([a-z]+):", (CODE / "services.yaml").read_text(encoding="utf-8"), re.MULTILINE))
    assert known == set(ACTIONS)


def test_without_signing_in_there_is_only_the_interface(home) -> None:
    [entry] = [e["entry_id"] for e in home.request("/api/config/config_entries/entry") if e["domain"] == "tars"]
    never = home.raw("GET", "/never-there")
    [report] = home.ask({"type": "tars/camera/list", "count": 1})[0]["reports"]
    camera = report["takes"][0]["camera"]
    hidden = [
        "/guest", "/guest/", "/guest/start", "/guest/app", "/guest/camera", "/guest/manifest-en", "/guest/api/state",
        "/guest/api/connect", "/guest/api/do", "/guest/api/move", f"/api/tars/camera/photo/{report['id']}/{camera}/0",
        f"/api/tars/camera/video/{report['id']}/{camera}", "/api/tars/camera/export/x", "/api/tars", "/api/tars/",
        "/tars_files", "/tars_files/", "/tars_files/../const.py", "/tars_files/%2e%2e/const.py", "/tars_files/..%2fconst.py",
        "/tars_files/%2e%2e%2f%2e%2e%2f%2e%2e%2f.storage/tars.settings", "/tars_files//etc/passwd", "/guest/../const.py",
        "/guest/%2e%2e/%2e%2e/const.py", "/guest/..%2f..%2fconst.py",
    ]  # fmt: skip
    for path in hidden:
        for method in ("GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS"):
            for who in (None, "visitor", "reader"):
                status, body = home.raw(method, path, home.login[who]["token"] if who else None)
                assert status in (400, 403, 404, 405), (method, path, who, status)
                assert b"import " not in body and b"rooms" not in body and b"Kitchen" not in body, (path, who)
    assert home.raw("GET", "/guest") == never
    for path in ("/api/mcp/tars", f"/api/diagnostics/config_entry/{entry}", "/api/states", "/api/config"):
        for method in ("GET", "POST"):
            assert home.raw(method, path)[0] in (401, 404, 405), path
    for who in ("visitor", "reader"):
        assert home.raw("GET", f"/api/diagnostics/config_entry/{entry}", home.login[who]["token"])[0] == 401
    # the interface itself is for everybody, as that of Home Assistant is. It says nothing about this home
    status, code = home.raw("GET", "/tars_files/tars.js")
    assert status == 200
    names = [state["attributes"].get("friendly_name", "") for state in home.states().values()]
    assert not [name for name in names if "Hallway" in name and name.encode() in code]
    assert home.login["token"].encode() not in code and b"/Users/" not in code
