"""TARS in a real test Home Assistant: set up, used by a foreign automation, restarted, attacked and removed.

    .local/venv-ha/bin/python -m pytest tests/dev/test_real_tars.py

The tests build on each other, in the order in which they stand here.
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

aiohttp = pytest.importorskip("aiohttp")
yaml = pytest.importorskip("yaml")

from test_demo_home import HOMES, REPO, RUN, Instance, free_port, wait_for

SUGGESTED = json.loads((REPO / "tests" / "shared" / "settings_flat.json").read_text(encoding="utf-8"))
SUGGESTED |= {"language": "en"}
SUGGESTED["house"]["modes"] |= {"guests": True, "away": True}
# the first part of the names of the commands about the home
HOME_COMMAND = "tars/home"


class TarsHome(Instance):
    """The flat, in English and without Hue. Can be stopped and started again with everything it knows."""

    # what the folder of this instance ends in
    name = "tars"

    def __init__(self, folder) -> None:
        self.lang, self.bridge_port = "en", None
        self.home = yaml.safe_load((REPO / "dev" / "homes" / "flat.yaml").read_text(encoding="utf-8"))
        self.folder, self.logs, self.starts = HOMES / f"flat-en-{self.name}", folder, 0
        self.port = free_port()
        self.start("--reset")

    def start(self, *extra: str) -> None:
        self.starts += 1
        self.output = self.logs / f"{self.starts}.out"
        command = [sys.executable, str(RUN), "flat", "--lang", "en", "--port", str(self.port), "--instance", self.name]
        with self.output.open("w") as handle:
            self.process = subprocess.Popen([*command, *extra], cwd=REPO, stdout=handle, stderr=subprocess.STDOUT)
        self.wait_until_ready()

    def ask(self, *messages: dict, visitor: bool = False) -> list:
        """The results, or the codes of the errors."""

        async def run() -> list:
            token = self.login["visitor" if visitor else "admin"]["token"]
            url = self.login["url"].replace("http", "ws") + "/api/websocket"
            async with aiohttp.ClientSession() as session, session.ws_connect(url, max_msg_size=0) as ws:
                await ws.receive_json()
                await ws.send_json({"type": "auth", "access_token": token})
                assert (await ws.receive_json())["type"] == "auth_ok"
                results = []
                for number, message in enumerate(messages, 1):
                    await ws.send_json({"id": number, **message})
                    while (answer := await ws.receive_json())["id"] != number or answer["type"] != "result":
                        pass
                    results.append(answer["result"] if answer["success"] else answer["error"]["code"])
                return results

        return asyncio.run(run())

    def listen(self, *actions: dict, admin: bool = False) -> list:
        """What a visitor is told about the home, or an administrator: at once, and after each of these, done by them."""

        async def run() -> list:
            url = self.login["url"].replace("http", "ws") + "/api/websocket"
            async with aiohttp.ClientSession() as session, session.ws_connect(url, max_msg_size=0) as ws:
                await ws.receive_json()
                await ws.send_json({"type": "auth", "access_token": self.login["admin" if admin else "visitor"]["token"]})
                assert (await ws.receive_json())["type"] == "auth_ok"
                told: list = []

                async def until(wanted) -> None:
                    while True:
                        answer = await asyncio.wait_for(ws.receive_json(), 10)
                        if answer["type"] == "event" and answer["id"] == 1:
                            told.append(answer["event"])
                        elif answer["type"] == "result":
                            assert answer["success"], answer["error"]["code"]
                        if wanted(answer):
                            return

                await ws.send_json({"id": 1, "type": HOME_COMMAND})
                await until(lambda answer: answer["type"] == "event")
                for number, action in enumerate(actions, 2):
                    before = len(told)
                    await ws.send_json({"id": number, **action})
                    await until(lambda _, before=before: len(told) > before)
                return told

        return asyncio.run(run())

    def anonymous(self, path: str) -> tuple[int, bytes]:
        try:
            with urllib.request.urlopen(self.login["url"] + path, timeout=10) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def mcp(self, method: str, params: dict | None = None, who: str | None = "admin") -> tuple[int, dict]:
        """What the app of an AI gets at the address of TARS."""
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if who:
            headers["Authorization"] = f"Bearer {self.login[who]['token']}"
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        request = urllib.request.Request(self.login["url"] + "/api/mcp/tars", json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, {}

    def entrances(self) -> list[dict]:
        return [e for e in self.request("/api/config/config_entries/entry") if e["domain"] == "mcp_server"]

    def log(self) -> str:
        return (self.folder / "home-assistant.log").read_text(encoding="utf-8")

    def suggested(self) -> dict:
        """The suggestion for this home. The shared file has invented ids, here they become the real ones."""
        real = {}
        for device in self.ask({"type": "tars/get"})[0]["inventory"]["devices"]:
            name = device["entities"]["main"].partition(".")[2]
            real[name.removesuffix("_temperature") if device["kind"] == "air" else name] = device["id"]

        def replaced(value):
            if isinstance(value, dict):
                return {real.get(key, key): replaced(item) for key, item in value.items()}
            if isinstance(value, list):
                return [replaced(item) for item in value]
            return real.get(value, value) if isinstance(value, str) else value

        return replaced(SUGGESTED)

    def names(self) -> set[str]:
        """What must never be seen by strangers: how rooms, devices and people are called."""
        inventory = self.ask({"type": "tars/get"})[0]["inventory"]
        return {item["name"] for key in ("areas", "devices", "people") for item in inventory[key]}


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    instance = TarsHome(tmp_path_factory.mktemp("tars"))
    try:
        yield instance
    finally:
        instance.stop()


def test_it_is_added_with_one_click(home):
    flow = home.request("/api/config/config_entries/flow", {"handler": "tars"})
    assert (flow["type"], flow["step_id"]) == ("form", "user")
    result = home.request(f"/api/config/config_entries/flow/{flow['flow_id']}", {})
    assert (result["type"], result["result"]["state"]) == ("create_entry", "loaded")
    panels = home.ask({"type": "get_panels"})[0]
    assert (panels["tars-settings"]["title"], panels["tars-settings"]["require_admin"]) == ("Set up TARS", True)
    assert "tars" not in panels


def test_a_second_one_is_refused(home):
    assert home.request("/api/config/config_entries/flow", {"handler": "tars"})["type"] == "abort"


def test_nothing_is_switched_before_the_start(home):
    before = {key: value["state"] for key, value in home.states().items() if key.startswith(("light.", "switch.demo"))}
    settings = home.ask({"type": "tars/get"})[0]
    assert settings["settings"] is None
    assert home.states()["sensor.tars_status"]["state"] == "unknown"
    assert before == {key: home.states()[key]["state"] for key in before}


def test_visitors_get_nothing(home):
    """Somebody who is signed in, but no administrator."""
    commands = [
        {"type": "tars/get"}, {"type": "tars/subscribe"}, {"type": "tars/undo", "revision": 0},
        {"type": "tars/save", "settings": SUGGESTED, "revision": 0}, {"type": "tars/place", "page": "rooms"},
        {"type": "tars/start"}, {"type": "tars/replace", "found": "automation.x"}, {"type": "tars/test_message"}, {"type": "tars/blink", "devices": ["light.x"]},
        {"type": "tars/ai", "copy": True}, {"type": "tars/ai/open"}, {"type": "tars/ai/allow", "whole": True}, {"type": "tars/proposal/back", "proposal": "x"}, {"type": "tars/ai/close"},
        {"type": "tars/proposal/paste", "text": '{"tars": 1}'}, {"type": "tars/proposal/decline"},
        {"type": "tars/proposal/accept", "proposal": "x", "revision": 0, "parts": ["day"], "seal": "0" * 64},
    ]  # fmt: skip
    assert home.ask(*commands, visitor=True) == ["unauthorized"] * len(commands)
    assert not {"tars", "tars-settings"} & set(home.ask({"type": "get_panels"}, visitor=True)[0])
    assert home.ask({"type": "tars/get"})[0]["revision"] == 0


def test_strangers_see_only_the_empty_interface(home):
    module = home.ask({"type": "get_panels"})[0]["tars-settings"]["config"]["_panel_custom"]["module_url"]
    status, content = home.anonymous(module)
    assert status == 200
    text = content.decode()
    rooms = {area["name"] for area in home.ask({"type": "tars/get"})[0]["inventory"]["areas"]}
    people = {person["name"] for person in home.ask({"type": "tars/get"})[0]["inventory"]["people"]}
    assert not [name for name in people if name in text]
    assert rooms  # their names are ordinary words, so they may be part of the texts
    for path in (
        "/tars_files", "/tars_files/", "/tars_files/../manifest.json", "/tars_files/%2e%2e/manifest.json",
        "/tars_files/..%2f..%2f..%2fconfiguration.yaml", "/tars_files/%2e%2e/%2e%2e/%2e%2e/.storage/tars.settings",
        "/tars_files//etc/passwd", "/api/tars", "/local/tars",
    ):  # fmt: skip
        status, content = home.anonymous(path)
        assert status in (400, 401, 403, 404), (path, status)
        assert b"version" not in content, path


def test_the_setup_is_saved_and_started(home):
    first = home.ask({"type": "tars/save", "settings": home.suggested() | {"backup": True}, "revision": 0})[0]
    assert first["revision"] == 1
    assert home.ask({"type": "tars/save", "settings": SUGGESTED, "revision": 0}) == ["conflict"]
    before = len(home.ask({"type": "backup/info"})[0]["backups"])
    assert home.ask({"type": "tars/start"}) == [None]
    # the entry for everybody is there at once, and the open page keeps its own as it is
    panels = home.ask({"type": "get_panels"})[0]
    assert (panels["tars"]["title"], panels["tars-settings"]["title"]) == ("TARS", "Set up TARS")
    backups = home.ask({"type": "backup/info"})[0]["backups"]
    assert [backup["name"] for backup in backups[before:]] == ["TARS"]
    home.ask({"type": "tars/place", "page": "rooms"})
    assert home.ask({"type": "get_panels"})[0]["tars-settings"]["title"] == "TARS settings"


def test_the_home_is_for_everybody(home):
    """A visitor gets rooms and devices and may use them, but never the settings."""
    panels = home.ask({"type": "get_panels"})[0]
    assert (panels["tars"]["url_path"], panels["tars"]["require_admin"]) == ("tars", False)
    assert panels["tars"]["config"]["_panel_custom"]["name"] == "tars-app"
    assert (panels["tars-settings"]["url_path"], panels["tars-settings"]["require_admin"]) == ("tars-settings", True)
    assert panels["tars-settings"]["icon"] == "mdi:home-edit-outline"
    theirs = home.ask({"type": "get_panels"}, visitor=True)[0]
    assert "tars" in theirs and "tars-settings" not in theirs
    for path in ("/tars", "/tars-settings"):
        assert home.anonymous(path)[0] == 200, path
    assert home.ask({"type": "tars/get"}, visitor=True) == ["unauthorized"]

    living = SUGGESTED["rooms"][0]["id"]
    told = home.listen(
        {"type": "call_service", "domain": "tars", "service": "hold", "service_data": {"room": living}},
        {"type": HOME_COMMAND + "/tones", "room": living, "tones": [{"k": 2700, "used": 1}]},
    )
    first, last = told[0], told[-1]
    assert (first["started"], first["admin"], first["language"]) == (True, False, "en")
    assert set(first) == {
        "name", "language", "started", "admin", "zone", "floors", "rooms", "devices", "modes", "day", "light", "why", "messages",
        "timers", "wake", "evening", "blinds", "air", "band", "outside", "unit", "away", "guard", "moments", "roomModes",
        "guests",
        "offer", "picture",
    }  # fmt: skip
    assert [room["name"] for room in first["rooms"]] == [room["name"] for room in SUGGESTED["rooms"]]
    assert [scene["id"] for scene in first["rooms"][0]["scenes"]] == ["scene.movie"]
    assert {device["entities"]["main"] for device in first["devices"]} >= {"light.living_floor_lamp", "light.desk_lamp"}
    assert first["modes"]["guests"] == {"entity": "switch.tars_guests", "on": False}
    assert first["day"]["next"] and "hold" not in first["rooms"][0]
    assert last["rooms"][0]["hold"] and last["rooms"][0]["tones"] == [{"k": 2700, "used": 1}]

    # who may switch something may also say something, a script they start does so in their name
    # (tests/tars/test_home.py has those who may only look)
    send = {"type": "call_service", "domain": "tars", "service": "notify"}
    send["service_data"] = {"level": "quiet", "message": "The bin goes out"}
    [sent] = home.ask(send, visitor=True)
    assert isinstance(sent, dict), sent  # a refusal would be the code as text
    message = home.listen()[0]["messages"][0]
    assert message["message"] == "The bin goes out"
    assert home.ask({"type": HOME_COMMAND + "/dismiss", "message_id": message["id"]}, visitor=True) == [None]
    assert home.listen()[0]["messages"] == []
    release = {"type": "call_service", "domain": "tars", "service": "release", "service_data": {"room": living}}
    [done] = home.ask(release, visitor=True)
    assert isinstance(done, dict), done  # a refusal would be the code as text
    assert "hold" not in home.listen()[0]["rooms"][0]


def test_the_layers_are_there_for_everybody(home):
    states = home.states()
    assert states["sensor.tars_day_phase"]["state"] in (
        "early", "waking", "active", "day", "evening", "winddown", "night",
    )  # fmt: skip
    assert states["sensor.tars_house_mode"]["state"] == "normal"
    assert 1 <= int(states["sensor.tars_light_level"]["state"]) <= 100


def test_a_foreign_automation_builds_on_them(home):
    """Somebody's own automation asks for the day phase and reports through TARS."""
    phase = home.state("sensor.tars_day_phase")["state"]
    automation = {
        "alias": "Built by somebody else",
        "triggers": [{"trigger": "event", "event_type": "test_event"}],
        "conditions": [{"condition": "state", "entity_id": "sensor.tars_day_phase", "state": phase}],
        "actions": [
            {"action": "tars.notify", "data": {"level": "urgent", "message": "The cellar is damp", "tag": "cellar"}},
            {"action": "tars.hold", "data": {"room": SUGGESTED["rooms"][0]["name"], "until": "hour"}},
        ],
        "mode": "single",
    }
    home.request("/api/config/automation/config/tars_test", automation)
    wait_for(lambda: "automation.built_by_somebody_else" in home.states())
    home.request("/api/events/test_event", {})
    status = home.wait_state("sensor.tars_status", "The cellar is damp")
    assert status["attributes"]["kind"] == "urgent"


def test_modes_are_switches(home):
    home.call("switch.turn_on", {"entity_id": "switch.tars_guests"})
    wait_for(lambda: home.state("sensor.tars_house_mode")["attributes"]["guests"])
    assert home.state("sensor.tars_house_mode")["state"] == "normal"
    home.call("switch.turn_on", {"entity_id": "switch.tars_away"})
    home.wait_state("sensor.tars_house_mode", "away")
    assert home.state("sensor.tars_light_level")["state"] == "unknown"
    home.call("switch.turn_off", {"entity_id": "switch.tars_away"})
    home.wait_state("sensor.tars_house_mode", "normal")
    assert "switch.tars_party" not in home.states() or SUGGESTED["house"]["modes"]["party"]


def automation(home, key: str, alias: str, trigger: dict, *actions: dict) -> str:
    home.request(
        f"/api/config/automation/config/{key}", {"alias": alias, "triggers": [trigger], "actions": list(actions)}
    )
    entity_id = "automation." + alias.lower().replace(" ", "_")
    wait_for(lambda: entity_id in home.states())
    return entity_id


def test_what_already_switches_the_light(home):
    """Found, explained, replaced with a yes, brought back with a no."""
    lamp = {"action": "light.turn_on", "target": {"entity_id": "light.hallway_ceiling"}}
    motion = {"trigger": "state", "entity_id": "binary_sensor.hallway_motion", "to": "on"}
    light = automation(home, "old_hall", "Old hall light", motion, lamp)
    late = automation(home, "old_late", "Old late light", {"trigger": "time", "at": "18:30:00"}, lamp)
    siren = automation(
        home, "old_alarm", "Old alarm", motion, lamp, {"action": "siren.turn_on", "target": {"entity_id": "siren.none"}}
    )
    state = home.ask({"type": "tars/get"})[0]
    found = {each["entity_id"]: each for each in state["inventory"]["found"]}
    assert (found[light]["verdict"], found[light]["match"]) == ("clash", {"by": "motion"})
    assert found[late]["match"] == {"by": "phase", "phase": "evening"}
    assert found[siren]["verdict"] == "safety"

    def decide(do: str, *entities: str, **more) -> None:
        now = home.ask({"type": "tars/get"})[0]
        for entity_id in entities:
            each = found[entity_id]
            now["settings"]["others"][each["id"]] = {"do": do, "seen": each["fingerprint"], **more}
        answer = home.ask(
            {"type": "tars/save", "settings": now["settings"] | {"backup": False}, "revision": now["revision"]}
        )
        assert answer[0]["revision"] == now["revision"] + 1

    def standing(entity_id: str) -> dict | None:
        return home.ask({"type": "tars/get"})[0]["others"].get(found[entity_id]["id"])

    # evening light is not switched on, so nobody would do it: the yes waits, and the old one stays on
    decide("replace", late)
    time.sleep(2)
    assert (standing(late), home.state(late)["state"]) == (None, "on")

    # light on motion is: TARS switches the old one off, but never one with a siren, and then does it itself
    for built_in in ("automation.hallway_light",):
        home.call("automation.turn_off", {"entity_id": built_in})
    decide("replace", light, siren)
    wait_for(lambda: standing(light) == {"now": "replaced"})
    assert (home.state(light)["state"], home.state(siren)["state"]) == ("off", "on")
    home.call("automation.turn_off", {"entity_id": siren})
    home.call("tars.release", {})
    home.call("light.turn_off", {"entity_id": "light.hallway_ceiling"})
    time.sleep(3)  # until TARS has looked what this was, and has let go of the dark room
    home.call("tars.release", {})
    # the late one still switches the same lamp, so TARS stays out: one lamp never has two automatic masters
    home.call("demo_home.set", {"device": "hallway_motion", "motion": True, "lux": 3})
    time.sleep(2)
    assert home.state("light.hallway_ceiling")["state"] == "off"
    home.call("demo_home.set", {"device": "hallway_motion", "motion": False})
    home.call("automation.turn_off", {"entity_id": late})
    time.sleep(3)  # until TARS has looked who is in charge now
    home.call("demo_home.set", {"device": "hallway_motion", "motion": True, "lux": 3})
    home.wait_state("light.hallway_ceiling", "on")
    told = home.listen()[0]
    hall = next(each for each in told["devices"] if each["entities"]["main"] == "light.hallway_ceiling")
    assert told["why"][hall["id"]]["reason"] == "motion"
    assert next(room for room in told["rooms"] if room["id"] == hall["room"])["automatic"] is True
    home.call("demo_home.set", {"device": "hallway_motion", "motion": False})
    home.call("automation.turn_on", {"entity_id": [siren, late]})
    # a change of mind: the old one is back, and TARS leaves the lamp to it
    decide("keep", light)
    wait_for(lambda: home.state(light)["state"] == "on")

    # the person says a second time that nobody has to do it
    decide("replace", late, alone=True)
    home.ask({"type": "tars/save", **_left_out(home, "evening")})
    home.ask({"type": "tars/replace", "found": found[late]["id"]})
    wait_for(lambda: standing(late) == {"now": "replaced"})
    assert home.state(late)["state"] == "off"
    decide("keep", late)
    wait_for(lambda: home.state(late)["state"] == "on")
    # and once more, for the removal at the end
    decide("replace", late, alone=True)
    wait_for(lambda: standing(late) == {"now": "replaced"})


def _left_out(home, phase: str) -> dict:
    """The settings without this time of the day."""
    now = home.ask({"type": "tars/get"})[0]
    now["settings"]["house"]["skip"]["work"] = [phase]
    return {"settings": now["settings"], "revision": now["revision"]}


# the page this home opened with before
BEFORE = "logbook"


def opens_with(home) -> tuple:
    """What Home Assistant opens with for everybody, and whether what it was before stands in the sidebar."""
    asked = ({"type": "frontend/get_system_data", "key": "core"}, {"type": "get_panels"})
    core, panels = home.ask(*asked, visitor=True)
    return (core["value"] or {}).get("default_panel"), panels[BEFORE]["show_in_sidebar"]


def test_it_becomes_the_start_page_and_back(home):
    yes, no = ({"type": "tars/start_page", "on": on} for on in (True, False))
    assert home.ask({"type": "tars/get"})[0]["start_page"] == {"on": False, "asked": False}
    assert home.listen()[0]["offer"] is None  # nobody else is asked
    assert home.ask(yes, visitor=True) == ["unauthorized"]
    home.ask({"type": "frontend/set_system_data", "key": "core", "value": {"default_panel": BEFORE}})
    before = opens_with(home)
    assert before == (BEFORE, True)
    for answer, expected in ((yes, ("tars", False)), (no, before), (yes, ("tars", False))):
        assert home.ask(answer) == [{"on": answer["on"], "asked": True}]
        wait_for(lambda expected=expected: opens_with(home) == expected)


def test_wrong_calls_are_refused_with_words(home):
    for service, data in (
        ("tars.hold", {"room": "Nowhere"}), ("tars.notify", {"level": "loud", "message": "x"}),
        ("tars.notify", {"level": "normal", "message": "x", "people": ["person.nobody"]}),
    ):  # fmt: skip
        with pytest.raises(urllib.error.HTTPError) as refused:
            home.call(service, data)
        assert refused.value.code in (400, 500)


def test_an_ai_can_only_propose(home):
    """Through the MCP server of Home Assistant, as the app of an AI comes in."""
    assert home.ask({"type": "tars/get"})[0]["ai"] == {"entrance": "closed", "ours": False, "whole": False}
    assert (home.entrances(), home.mcp("tools/list")[0]) == ([], 404)
    assert home.ask({"type": "tars/ai/open"}) == [{"entrance": "open", "ours": True, "whole": False}]
    [entry] = home.entrances()
    assert (entry["title"], entry["state"]) == ("TARS", "loaded")

    assert home.mcp("tools/list", who=None)[0] == 401
    assert home.mcp("tools/list", who="visitor")[0] == 403
    tools = home.mcp("tools/list")[1]["result"]["tools"]
    assert [tool["name"] for tool in tools] == ["tars_read", "tars_check", "tars_propose"]

    def call(tool: str, **arguments) -> str:
        status, answer = home.mcp("tools/call", {"name": tool, "arguments": arguments})
        assert status == 200
        return answer["result"]["content"][0]["text"]

    read = call("tars_read")
    assert "Living room" in read and not re.search(r"\b(Robin|Sam|Alex)\b|mobile_app|notify\.|person\.", read)

    before = home.ask({"type": "tars/get"})[0]
    assert '"proposed":true' in call("tars_propose", proposal={"tars": 1, "quiet": {"from": "21:15"}}).replace(" ", "")
    waiting = home.ask({"type": "tars/get"})[0]
    assert (waiting["revision"], waiting["settings"]) == (before["revision"], before["settings"])
    assert (waiting["proposal"]["way"], waiting["proposal"]["parts"]) == ("mcp", ["day"])

    yes = {"type": "tars/proposal/accept", "proposal": waiting["proposal"]["id"], "parts": ["day"]}
    yes["seal"] = waiting["proposal"]["seal"]
    assert home.ask(yes | {"revision": before["revision"]})[0]["revision"] == before["revision"] + 1
    assert home.ask({"type": "tars/get"})[0]["settings"]["messages"]["quiet"]["from"] == 21 * 60 + 15
    back = home.ask({"type": "tars/undo", "revision": before["revision"] + 1})[0]
    assert back["settings"] == before["settings"]

    # closed, the address stays until the next start of Home Assistant, but there is nothing behind it
    assert home.ask({"type": "tars/ai/close"}) == [{"entrance": "closed", "ours": False, "whole": False}]
    assert (home.entrances(), home.mcp("tools/list")[1]["result"]["tools"]) == ([], [])
    assert home.ask({"type": "tars/ai/open"}) == [{"entrance": "open", "ours": True, "whole": False}]


def test_an_ai_sets_everything_a_person_says_yes_to(home):
    """Light moments, room modes, scenes and the cover picture in one proposal: it waits on the overview of those who decide,
    happens with their yes, and is gone again with their undo."""

    def call(tool: str, **arguments) -> dict:
        return json.loads(home.mcp("tools/call", {"name": tool, "arguments": arguments})[1]["result"]["content"][0]["text"])

    told = call("tars_read")
    now, lights = told["now"], {device["id"] for device in told["devices"] if device["kind"] == "light"}
    room = next(each for each in now["rooms"] if len(lights & set(each["devices"])) >= 2)
    first, second = [device for device in room["devices"] if device in lights][:2]
    look = {first: {"brightness": 20, "kelvin": 2200}, second: "off"}
    wish = {
        "tars": 1, "say": "For long evenings",
        "moments": {"Film night": {"room": room["name"], "icon": "film", "looks": {"all": look}}},
        "room_modes": {"Story time": {"room": room["name"], "icon": "read", "light": look, "empty": 20}},
        "scenes": {room["name"]: {"saved": {"Ember": {"light": {first: {"brightness": 10, "kelvin": 2000}}}}, "top": ["Ember"]}},
        "picture": {"name": "sea"},
    }  # fmt: skip
    # people and cameras stay untold until somebody allows it
    assert "people" not in told and call("tars_check", proposal={"tars": 1, "messages": {}})["problems"]
    answer = call("tars_propose", proposal=wish)
    assert answer["proposed"], answer

    assert home.listen(admin=True)[0]["offer"] == "proposal" and home.listen()[0]["offer"] is None
    before = home.ask({"type": "tars/get"})[0]
    waiting = before["proposal"]
    assert waiting["parts"] == ["moments", "page"] and waiting["scenes"][0]["new"] == ["Ember"]
    yes = {"type": "tars/proposal/accept", "proposal": waiting["id"], "revision": before["revision"]}
    yes |= {"parts": waiting["parts"], "seal": waiting["seal"]}
    assert home.ask(yes, visitor=True) == ["unauthorized"]
    assert home.ask(yes)[0]["revision"] == before["revision"] + 1

    def there() -> set[str]:
        names = {state["attributes"].get("friendly_name", "") for state in home.states().values()}
        return {name for name in ("Film night", "Story time", "Ember") if any(each.endswith(name) for each in names)}

    wait_for(lambda: there() == {"Film night", "Story time", "Ember"})
    scenes = next(each["scenes"] for each in home.listen(admin=True)[0]["rooms"] if each["name"] == room["name"])
    assert scenes[0]["name"] == "Ember" and home.listen(admin=True)[0]["offer"] != "proposal"

    # as the page takes it back: the settings of before, and the scenes that came along
    saved = {"type": "tars/save", "settings": before["settings"], "revision": before["revision"] + 1}
    assert home.ask(saved)[0]["revision"] == before["revision"] + 2
    assert home.ask({"type": "tars/proposal/back", "proposal": waiting["id"]}) == [{"scenes": True}]
    wait_for(lambda: there() == set())


def test_everything_is_still_there_after_a_restart(home):
    before = home.ask({"type": "tars/get"})[0]
    assert home.stop() == 0
    home.start()
    wait_for(lambda: "automation.old_late_light" in home.states(), 20)
    assert home.state("automation.old_late_light")["state"] == "off"
    wait_for(lambda: home.states().get("sensor.tars_status", {}).get("state") == "The cellar is damp", 20)
    after = home.ask({"type": "tars/get"})[0]
    assert {key: after[key] for key in ("settings", "revision", "place", "others")} == {
        key: before[key] for key in ("settings", "revision", "place", "others")
    }
    panels = home.ask({"type": "get_panels"})[0]
    assert (panels["tars"]["title"], panels["tars-settings"]["title"]) == ("TARS", "TARS settings")
    assert opens_with(home) == ("tars", False)
    assert after["ai"] == {"entrance": "open", "ours": True, "whole": False}
    assert len(home.mcp("tools/list")[1]["result"]["tools"]) == 3


def test_the_log_stays_quiet_and_names_nobody(home):
    lines = [line for line in home.log().splitlines() if "tars" in line.lower()]
    trouble = [
        line for line in lines
        if any(word in line for word in (" ERROR ", " CRITICAL ", "Traceback")) and "Unauthorized" not in line
    ]  # fmt: skip
    assert not trouble
    assert not [line for line in lines for person in ("Robin", "Sam", "Alex") if person in line]


def test_removing_it_leaves_nothing_behind(home):
    entry = next(e for e in home.request("/api/config/config_entries/entry") if e["domain"] == "tars")
    request = urllib.request.Request(
        f"{home.login['url']}/api/config/config_entries/entry/{entry['entry_id']}",
        method="DELETE",
        headers={"Authorization": f"Bearer {home.login['token']}"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        assert response.status == 200
    wait_for(lambda: not [key for key in home.states() if ".tars_" in key])
    wait_for(lambda: not home.entrances())
    assert not list((home.folder / ".storage").glob("tars*"))
    # what TARS had switched off is on again
    assert home.state("automation.old_late_light")["state"] == "on"
    assert not {"tars", "tars-settings"} & set(home.ask({"type": "get_panels"})[0])
    # nobody is left with a start page that does not exist
    wait_for(lambda: opens_with(home) == (BEFORE, True))
    assert home.ask({"type": "tars/get"})[0] not in (None, [])
