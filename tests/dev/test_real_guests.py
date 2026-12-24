"""Guests in a real test home: from the invitation to the goodbye, over the same addresses as a phone from outside.

    .local/venv-ha/bin/python -m pytest tests/dev/test_real_guests.py

The tests build on each other. The home is told that it can be reached at an invented address, and the requests say that
they came there, as they do behind a proxy.
"""

from __future__ import annotations

import http.client
import json
import re
import time

import pytest

pytest.importorskip("aiohttp")
pytest.importorskip("yaml")

from test_demo_home import wait_for
from test_real_moments import MomentHome

HOST = "home.example.test"
ROOM, OTHER, SHARED = "study", "bedroom", "bathroom"
NEUTRAL = ["", "/start", "/camera", "/font", "/icon-180", "/icon-192", "/icon-512"]
KNOWN = ["/app", "/manifest-en", "/manifest-de"]
APIS = ["state", "connect", "move", "do"]


class Phone:
    """A browser that keeps its cookie, and does what our own page does."""

    def __init__(self, home: GuestHome) -> None:
        self.home, self.cookie = home, ""

    def ask(self, method: str, path: str, body: object = None, **headers: str) -> tuple[int, bytes, dict[str, str]]:
        connection = http.client.HTTPConnection("127.0.0.1", self.home.port, timeout=10)
        send = {"Host": HOST} | ({"Cookie": self.cookie} if self.cookie else {})
        if body is not None:
            send |= {"Origin": f"https://{HOST}", "Content-Type": "application/json", "X-Guest-Page": "1"}
        send |= {name.replace("_", "-"): value for name, value in headers.items()}
        try:
            connection.request(method, path, None if body is None else json.dumps(body), send)
            answer = connection.getresponse()
            data, heads = answer.read(), {name.lower(): value for name, value in answer.getheaders()}
        finally:
            connection.close()
        if "set-cookie" in heads:
            self.cookie = heads["set-cookie"].partition(";")[0]
        return answer.status, data, heads

    def get(self, name: str = "") -> int:
        return self.ask("GET", f"/guest{name}")[0]

    def post(self, api: str, body: object = None, **headers: str) -> tuple[int, dict]:
        status, data, _ = self.ask("POST", f"/guest/api/{api}", body if body is not None else {}, **headers)
        return status, json.loads(data) if status != 404 else {}

    def do(self, what: str, value: object) -> int:
        return self.post("do", {"what": what, "value": value})[0]


class GuestHome(MomentHome):
    """The house, with TARS in it. The study is for guests."""

    instance = "guests"

    def choose(self, settings: dict) -> None:
        """What else a test needs from the first moment on."""

    def __init__(self, folder) -> None:
        super().__init__(folder, "house", "settings.json")
        [_] = self.ask({"type": "config/core/update", "external_url": f"https://{HOST}"})
        settings = self.real_ids(self.shared) | {"backup": False}
        settings["features"] = dict.fromkeys(settings["features"], False) | {"guests": True}
        settings["options"]["guests"] = {"rooms": [ROOM], "shared": [SHARED], "open": {}, "wifi": ""}
        self.choose(settings)
        [saved] = self.ask({"type": "tars/save", "settings": settings, "revision": 0})
        assert isinstance(saved, dict), saved
        assert self.ask({"type": "tars/start"}) == [None]

    def guests(self, what: str, visitor: bool = False, **data):
        [answer] = self.ask({"type": f"tars/guests/{what}", **data}, visitor=visitor)
        return answer

    def lamps(self, room: str) -> list[str]:
        """The lamps of a room, as Home Assistant knows them."""
        now = self.ask({"type": "tars/get"})[0]
        places = now["settings"]["devices"]
        return [
            device["entities"]["main"]
            for device in now["inventory"]["devices"]
            if device["kind"] == "light" and places.get(device["id"], {}).get("room") == room
        ]

    def burning(self, room: str) -> list[str]:
        return [lamp for lamp in self.lamps(room) if self.state(lamp)["state"] == "on"]


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    instance = GuestHome(tmp_path_factory.mktemp("guests"))
    try:
        yield instance
    finally:
        instance.stop()


@pytest.fixture(scope="module")
def robin(home) -> Phone:
    return Phone(home)


@pytest.fixture(scope="module")
def secrets() -> list[str]:
    """Everything that must never be in a log."""
    return ["Robin", "Kim"]


def looks_like_nothing(phone: Phone) -> None:
    for name in (*NEUTRAL, *KNOWN, "/api", "/anything"):
        for method in ("GET", "HEAD", "PUT", "OPTIONS"):
            assert phone.ask(method, f"/guest{name}")[0] == 404, (method, name)
    for api in APIS:
        assert phone.post(api)[0] == 404, api
        assert phone.ask("GET", f"/guest/api/{api}")[0] == 404, api


def test_strangers_find_nothing(home):
    looks_like_nothing(Phone(home))
    stranger = Phone(home)
    stranger.cookie = f"__Host-tars-guest={'x' * 43}"
    looks_like_nothing(stranger)


def test_only_administrators_may_invite(home):
    assert (
        home.guests("invite", visitor=True, room=ROOM, days=2, names=["Robin"], known=[], shared=[]) == "unauthorized"
    )
    for what, data in {
        "subscribe": {},
        "wifi": {},
        "code": {"visit": "x"},
        "end": {"visit": "x"},
        "forget": {"person": "x"},
    }.items():
        assert home.guests(what, visitor=True, **data) == "unauthorized", what


def test_a_code_opens_the_page_and_a_name_connects_the_phone(home, robin, secrets):
    made = home.guests("invite", room=ROOM, days=2, names=["Robin", "Kim"], known=[], shared=[])
    assert isinstance(made, dict), made
    home.visit = made["visit"]
    looks_like_nothing(Phone(home))  # a visit alone opens nothing
    shown = home.guests("code", visit=home.visit)
    address, _, home.code = shown["url"].partition("#c=")
    assert address == f"https://{HOST}/guest" and re.fullmatch(r"[\w-]{43}", home.code)
    secrets.append(home.code)

    assert [robin.get(name) for name in NEUTRAL] == [200] * len(NEUTRAL)
    assert [robin.get(name) for name in KNOWN] == [404] * len(KNOWN)
    assert robin.post("state") == (403, {"state": "unknown"})
    status, hello = robin.post("connect", {"code": home.code, "language": "de"})
    assert status == 200 and hello["question"] and [one["text"] for one in hello["people"]] == ["Robin", "Kim"]
    assert not robin.cookie
    status, _ = robin.post("connect", {"code": home.code, "person": hello["people"][0]["id"]})
    assert status == 200 and robin.cookie
    secrets.append(robin.cookie.partition("=")[2])
    assert [robin.get(name) for name in KNOWN] == [200] * len(KNOWN)


def test_the_page_knows_the_name_and_only_this_room(home, robin):
    status, state = robin.post("state")
    assert status == 200 and state["state"] == "active" and state["me"] == "Robin"
    assert state["room"]["id"] == ROOM and state["rooms"] == [] and state["wifi"] is None
    known = json.dumps(state)
    assert "light." not in known and "entity" not in known and OTHER not in known


def test_the_light_follows_the_phone(home, robin):
    everything = home.lamps(ROOM)
    assert everything
    assert robin.do("light", True) == 200
    wait_for(lambda: home.burning(ROOM))
    assert robin.do("light", False) == 200
    wait_for(lambda: not home.burning(ROOM))
    assert robin.do("scene", "cosy") == 200
    wait_for(lambda: home.burning(ROOM))
    status, state = robin.post("state")
    assert status == 200 and state["light"]["on"] and state["light"]["scene"] == "cosy"


def test_nothing_else_can_be_switched(home, robin):
    before = {lamp: home.state(lamp)["state"] for room in (OTHER, SHARED) for lamp in home.lamps(room)}
    lamp = home.lamps(OTHER)[0]
    for what, value in (
        ("room", {"id": OTHER, "on": True}), ("room", {"id": SHARED, "on": True}), ("room", {"id": ROOM, "on": True}),
        ("light", lamp), ("scene", lamp), ("light.turn_on", {"entity_id": lamp}), ("level", 101), ("rest", True), ("rest", False),
        ("blind", "sideways"), ("off", {"on": True, "at": "25:00"}), ("wake", {"on": True, "entity_id": lamp}),
    ):  # fmt: skip
        assert robin.do(what, value) == 403, (what, value)
    time.sleep(1)
    assert before == {lamp: home.state(lamp)["state"] for lamp in before}


def test_a_room_that_was_given_can_be_switched(home, robin):
    assert home.guests("change", visit=home.visit, shared=[SHARED]) is None
    assert [room["id"] for room in robin.post("state")[1]["rooms"]] == [SHARED]
    assert robin.do("room", {"id": SHARED, "on": True}) == 200
    wait_for(lambda: home.burning(SHARED))
    assert home.guests("change", visit=home.visit, shared=[]) is None
    assert robin.do("room", {"id": SHARED, "on": False}) == 403
    assert home.burning(SHARED)


def test_other_pages_can_not_use_the_phone(home, robin):
    for wrong in ({"Origin": "https://elsewhere.example"}, {"Content_Type": "text/plain"}, {"X_Guest_Page": "0"}):
        assert robin.post("do", {"what": "light", "value": False}, **wrong)[0] == 403, wrong
    assert robin.ask("POST", "/guest/api/do", {"what": "light", "value": False}, Host="elsewhere.example")[0] == 404
    assert home.burning(ROOM)


def test_the_password_of_the_wifi_only_reaches_phones_of_guests(home, robin, secrets):
    password = "invented;pass,word:42"
    secrets.append(password)
    [entry] = [one for one in home.request("/api/config/config_entries/entry") if one["domain"] == "tars"]
    flow = home.request("/api/config/config_entries/options/flow", {"handler": entry["entry_id"]})
    home.request(f"/api/config/config_entries/options/flow/{flow['flow_id']}", {"wifi_password": password})
    assert robin.post("state")[1]["wifi"] is None and home.guests("wifi") == "wifi"  # the name is still missing
    home.change(lambda settings: settings["options"]["guests"].update(wifi="Guest-WiFi"))
    wifi = robin.post("state")[1]["wifi"]
    assert (wifi["name"], wifi["password"]) == ("Guest-WiFi", password)
    assert home.guests("wifi") == {
        "name": "Guest-WiFi",
        "code": r"WIFI:T:WPA;S:Guest-WiFi;P:invented\;pass\,word\:42;;",
    }
    assert home.guests("wifi", visitor=True) == "unauthorized"
    assert password not in json.dumps(home.ask({"type": "tars/get"})) + json.dumps(home.listen())
    flow = home.request("/api/config/config_entries/options/flow", {"handler": entry["entry_id"]})
    assert flow["step_id"] == "stored" and password not in json.dumps(flow)


def test_everybody_sees_that_there_is_a_visit_and_nobody_a_name(home):
    told = home.listen()[0]
    assert [guest["room"] for guest in told["guests"]] == [ROOM]
    assert "Robin" not in json.dumps(told) and "Kim" not in json.dumps(told)


def test_a_restart_keeps_the_phone_and_forgets_the_code(home, robin):
    home.stop()
    home.start()
    assert robin.post("state")[1]["me"] == "Robin"
    looks_like_nothing(Phone(home))


def test_nobody_is_invited_while_everybody_is_away(home, robin):
    assert isinstance(home.guests("code", visit=home.visit), dict)
    assert Phone(home).get() == 200
    home.call("switch.turn_on", {"entity_id": "switch.tars_away"})
    wait_for(lambda: Phone(home).get() == 404)  # the code that was being shown ended
    wait_for(lambda: home.guests("code", visit=home.visit) == "away")
    assert robin.post("state")[0] == 200
    home.call("switch.turn_off", {"entity_id": "switch.tars_away"})
    wait_for(lambda: isinstance(home.guests("code", visit=home.visit), dict))


def test_the_end_takes_the_rights_and_leaves_the_light(home, robin):
    assert robin.do("light", True) == 200
    wait_for(lambda: home.burning(ROOM))
    burning = home.burning(ROOM)
    assert home.guests("end", visit=home.visit) is None
    assert robin.post("state") == (403, {"state": "resting", "me": "Robin"})
    assert robin.do("light", False) == 403
    time.sleep(1)
    assert home.burning(ROOM) == burning
    assert home.listen()[0]["guests"] == []
    looks_like_nothing(Phone(home))


def test_the_next_visit_needs_no_code(home, robin):
    [person] = [one["id"] for one in known(home) if one["name"] == "Robin"]
    made = home.guests("invite", room=ROOM, days=1, names=[], known=[person], shared=[])
    assert isinstance(made, dict), made
    assert robin.post("state")[1]["state"] == "active"
    assert home.guests("forget", person=person) == "already_here"  # nobody is forgotten in the middle of a visit
    assert home.guests("end", visit=made["visit"]) is None
    assert home.guests("forget", person=person) is None
    looks_like_nothing(robin)
    assert all(one["name"] != "Robin" for one in known(home))


def test_the_log_has_no_errors_and_no_secrets(home, secrets):
    log = home.log()
    assert not [secret for secret in secrets if secret in log]
    assert not [line for line in log.splitlines() if " ERROR " in line and "tars" in line.lower()]


def known(home) -> list[dict]:
    """The people who have been here before, as administrators are told."""
    import asyncio

    import aiohttp

    async def run() -> list[dict]:
        url = home.login["url"].replace("http", "ws") + "/api/websocket"
        async with aiohttp.ClientSession() as session, session.ws_connect(url, max_msg_size=0) as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": home.login["admin"]["token"]})
            assert (await ws.receive_json())["type"] == "auth_ok"
            await ws.send_json({"id": 1, "type": "tars/guests/subscribe"})
            while (answer := await asyncio.wait_for(ws.receive_json(), 10))["type"] != "event":
                assert answer["success"], answer
            return answer["event"]["known"]

    return asyncio.run(run())
