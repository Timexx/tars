"""Light moments in real test homes: the flat without Hue, and the house with its simulated bridge.

    .local/venv-ha/bin/python -m pytest tests/dev/test_real_moments.py

What counts is when each lamp begins, as Home Assistant tells it. The tests of a home build on each other.
"""

from __future__ import annotations

import asyncio
import json
import ssl
import subprocess
import sys
import time
import urllib.request

import pytest

aiohttp = pytest.importorskip("aiohttp")
yaml = pytest.importorskip("yaml")

from test_demo_home import HOMES, REPO, RUN, free_port, wait_for
from test_real_tars import TarsHome

ALL = {"bri": 40, "kelvin": 2700}


class MomentHome(TarsHome):
    """A home with TARS in it, set up and started."""

    # every kind of home has a folder of its own, so that they can run at the same time
    instance = "moments"

    def __init__(self, folder, name: str, shared: str) -> None:
        self.name, self.lang, self.starts, self.logs = name, "en", 0, folder
        self.home = yaml.safe_load((REPO / "dev" / "homes" / f"{name}.yaml").read_text(encoding="utf-8"))
        self.folder = HOMES / f"{name}-en-{self.instance}"
        self.port, self.bridge_port = free_port(), free_port() if name == "house" else None
        self.shared = json.loads((REPO / "tests" / "shared" / shared).read_text(encoding="utf-8"))
        self.start("--reset")
        flow = self.request("/api/config/config_entries/flow", {"handler": "tars"})
        self.request(f"/api/config/config_entries/flow/{flow['flow_id']}", {})
        self.real = {}
        for device in self.ask({"type": "tars/get"})[0]["inventory"]["devices"]:
            key = device["entities"]["main"].partition(".")[2]
            self.real[key.removesuffix("_temperature") if device["kind"] == "air" else key] = device["id"]
        # what else switches lamps in the invented home stays out of the way
        self.call("automation.turn_off", {"entity_id": "all"})

    def start(self, *extra: str) -> None:
        self.starts += 1
        self.output = self.logs / f"{self.name}-{self.starts}.out"
        command = [
            sys.executable,
            str(RUN),
            self.name,
            "--lang",
            "en",
            "--port",
            str(self.port),
            "--instance",
            self.instance,
        ]
        if self.bridge_port:
            command += ["--bridge-port", str(self.bridge_port)]
        with self.output.open("w") as handle:
            self.process = subprocess.Popen([*command, *extra], cwd=REPO, stdout=handle, stderr=subprocess.STDOUT)
        self.wait_until_ready()

    def real_ids(self, value):
        """The shared files have invented ids, here they become the real ones."""
        if isinstance(value, dict):
            return {self.real.get(key, key): self.real_ids(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.real_ids(item) for item in value]
        return self.real.get(value, value) if isinstance(value, str) else value

    def set_up(self, *moments: dict) -> None:
        settings = self.real_ids(self.shared) | {"backup": False}
        settings["features"] = dict.fromkeys(settings["features"], False) | {"choreo": True}
        settings["options"]["choreo"]["moments"] = self.real_ids(list(moments))
        self.ask({"type": "tars/save", "settings": settings, "revision": 0})
        assert self.ask({"type": "tars/start"}) == [None]
        self.ask({"type": "tars/place", "page": "rooms"})

    def change(self, work) -> None:
        now = self.ask({"type": "tars/get"})[0]
        work(now["settings"])
        [answer] = self.ask({"type": "tars/save", "settings": now["settings"], "revision": now["revision"]})
        assert isinstance(answer, dict), answer

    def watch(
        self, seconds: float, *actions: tuple[float, dict], visitor: bool = False
    ) -> list[tuple[float, str, dict]]:
        """What lights do in this time, in seconds since the first action was sent. Actions: (after seconds, message)."""

        async def run() -> list:
            url = self.login["url"].replace("http", "ws") + "/api/websocket"
            async with aiohttp.ClientSession() as session, session.ws_connect(url, max_msg_size=0) as ws:
                await ws.receive_json()
                token = self.login["visitor" if visitor else "admin"]["token"]
                await ws.send_json({"type": "auth", "access_token": token})
                assert (await ws.receive_json())["type"] == "auth_ok"
                lights = [entity_id for entity_id in self.states() if entity_id.startswith("light.")]
                await ws.send_json({"id": 1, "type": "subscribe_entities", "entity_ids": lights})
                while (await ws.receive_json()).get("event", {}).get("a") is None:
                    pass
                began, seen = time.monotonic(), []

                async def act() -> None:
                    for number, (after, message) in enumerate(actions, 2):
                        await asyncio.sleep(max(0.0, began + after - time.monotonic()))
                        await ws.send_json({"id": number, **message})

                acting = asyncio.create_task(act())
                while (left := began + seconds - time.monotonic()) > 0:
                    try:
                        answer = await asyncio.wait_for(ws.receive_json(), left)
                    except TimeoutError:
                        break
                    if answer["type"] == "result":
                        assert answer["success"], answer["error"]
                    elif answer["id"] == 1:
                        for entity_id, change in answer["event"].get("c", {}).items():
                            seen.append(
                                (time.monotonic() - began, entity_id.removeprefix("light."), change.get("+", {}))
                            )
                await acting
                return seen

        return asyncio.run(run())

    def lit(self, *lamps: str) -> list[str]:
        return [lamp for lamp in lamps if self.state(f"light.{lamp}")["state"] == "on"]

    def moments(self) -> dict[str, dict]:
        return {moment["id"]: moment for moment in self.listen()[0]["moments"]}


def play(**data) -> dict:
    return {"type": "call_service", "domain": "tars", "service": "play", "service_data": data}


def switch(lamp: str, on: bool, **data) -> dict:
    service = "turn_on" if on else "turn_off"
    target = {"entity_id": f"light.{lamp}"}
    return {"type": "call_service", "domain": "light", "service": service, "service_data": data, "target": target}


def firsts(seen: list, state: str, lamps: list[str] | None = None) -> dict[str, float]:
    """When each lamp went to this state."""
    found: dict[str, float] = {}
    for at, lamp, change in seen:
        if change.get("s") == state and (lamps is None or lamp in lamps):
            found.setdefault(lamp, at)
    return found


def moment(key: str, name: str, plays: str, *steps: tuple[int, int, list[str]], **looks) -> dict:
    """One track for each step: (at, len, lamps)."""
    return {
        "id": key, "name": name, "icon": "film", "room": "living_room", "plays": plays,
        "tracks": [{"id": f"t{n}", "name": f"Group {n}", "lamps": lamps} for n, (_, _, lamps) in enumerate(steps)],
        "on": [{"id": f"s{n}", "track": f"t{n}", "at": at, "len": length, "to": "look"} for n, (at, length, _) in enumerate(steps)],
        "looks": {"all": looks.get("looks") or {lamp: ALL for _, _, lamps in steps for lamp in lamps}},
    }  # fmt: skip


# ---------------------------------------------------------------------- the flat, without Hue


@pytest.fixture(scope="module")
def flat(tmp_path_factory):
    instance = MomentHome(tmp_path_factory.mktemp("flat"), "flat", "settings_flat.json")
    try:
        yield instance
    finally:
        instance.stop()


def test_lamps_come_one_after_the_other(flat):
    lamps = [key for key, lamp in flat.shared["devices"].items() if lamp.get("room") == "living_room"]
    # without the light group of the invented home, which goes on with the first of its lamps
    there = {key: state for key, state in flat.states().items() if "entity_id" not in state["attributes"]}
    flat.lamps = [key for key in lamps if f"light.{key}" in there][:3]
    first, *others = flat.lamps
    assert others
    flat.set_up(
        moment("arrive", "Arriving", "room", *((n * 700, 500, [lamp]) for n, lamp in enumerate(flat.lamps))),
        moment("film", "Film night", "button", (0, 500, [first]), looks={first: {"bri": 15, "kelvin": 2200}}),
    )
    flat.call("light.turn_off", {"entity_id": "all"})
    wait_for(lambda: not flat.lit(*flat.lamps))
    on = firsts(flat.watch(4, (0, play(room="living_room", on=True))), "on", flat.lamps)
    assert list(on) == flat.lamps
    for n, lamp in enumerate(flat.lamps):
        assert on[lamp] == pytest.approx(n * 0.7, abs=0.35), on
    off = firsts(flat.watch(4, (0, play(room="living_room", on=False))), "off", flat.lamps)
    assert list(off) == flat.lamps[::-1]


def test_it_is_a_scene_as_well(flat):
    scenes = [key for key in flat.states() if key.startswith("scene.tars_")]
    assert scenes == ["scene.tars_film_night"]
    flat.call("scene.turn_on", {"entity_id": scenes[0]})
    wait_for(lambda: flat.lit(*flat.lamps) == flat.lamps[:1])
    now = flat.moments()
    assert now["film"].get("now") is True and not now["arrive"].get("now")
    # its own scenes are no scenes of the room, or everything would be there twice
    assert not [
        scene for room in flat.listen()[0]["rooms"] for scene in room.get("scenes", ()) if scene["id"] in scenes
    ]
    # somebody else dims the lamp: the moment does not stand any more
    flat.call("light.turn_on", {"entity_id": f"light.{flat.lamps[0]}", "brightness_pct": 80})
    wait_for(lambda: not flat.moments()["film"].get("now"))


def test_visitors_play_but_do_not_try_out(flat):
    flat.call("light.turn_off", {"entity_id": "all"})
    wait_for(lambda: not flat.lit(*flat.lamps))
    seen = flat.watch(2, (0, {"type": "tars/home/moment", "moment": "film"}), visitor=True)
    assert list(firsts(seen, "on", flat.lamps)) == flat.lamps[:1]
    mine = moment("x", "X", "button", (0, 0, [flat.real[flat.lamps[0]]]))
    refused = [
        {"type": "tars/moment/try", "moment": mine, "on": True, "from": 0}, {"type": "tars/moment/back"},
        {"type": "tars/moment/look", "lamps": [flat.real[flat.lamps[0]]]},
        {"type": "tars/hue/pair"}, {"type": "tars/hue/unpair"}, {"type": "tars/hue/state"},
    ]  # fmt: skip
    assert flat.ask(*refused, visitor=True) == ["unauthorized"] * len(refused)
    assert flat.ask({"type": "tars/home/moment", "moment": "nothing"})[0] not in (None, {})


def test_trying_out_brings_everything_back(flat):
    lamp = flat.lamps[0]
    flat.call("light.turn_on", {"entity_id": f"light.{lamp}", "brightness_pct": 70})
    wait_for(lambda: flat.lit(lamp))
    mine = moment("draft", "Draft", "button", (0, 0, [flat.real[lamp]]), looks={flat.real[lamp]: {"bri": 10}})
    assert flat.ask({"type": "tars/moment/try", "moment": mine, "on": True, "from": 0}) == [None]
    wait_for(lambda: flat.state(f"light.{lamp}")["attributes"]["brightness"] < 40)
    [looks] = flat.ask({"type": "tars/moment/look", "lamps": [flat.real[lamp]]})
    assert looks[flat.real[lamp]]["bri"] == pytest.approx(10, abs=1)
    assert flat.ask({"type": "tars/moment/back"}) == [None]
    wait_for(lambda: flat.state(f"light.{lamp}")["attributes"]["brightness"] > 160)


def test_a_long_one_goes_on_after_a_restart(flat):
    lamp, other = flat.lamps[:2]
    long = moment(
        "calm", "Winding down", "button", (0, 600_000, [flat.real[lamp]]), looks={flat.real[lamp]: {"bri": 5}}
    )
    flat.change(lambda settings: settings["options"]["choreo"]["moments"].append(long))
    flat.call("light.turn_on", {"entity_id": f"light.{lamp}", "brightness_pct": 90})
    flat.call("light.turn_off", {"entity_id": f"light.{other}"})
    time.sleep(1)
    flat.watch(1, (0, play(moment="Winding down")))
    until = flat.moments()["calm"]["until"]
    assert flat.stop() == 0
    flat.start()
    wait_for(lambda: flat.moments()["calm"].get("until") == until, 20)
    assert flat.lit(lamp, other) == [lamp]


def test_the_log_stays_quiet(flat):
    trouble = [
        line for line in flat.log().splitlines() if "tars" in line and (" ERROR " in line or "Traceback" in line)
    ]
    assert not trouble
    assert not flat.blocked()


# ---------------------------------------------------------------------- the house, with the simulated bridge

LIVING = ["sofa_strip", "tv_strip", "reading_lamp", "arc_lamp", "living_spot_1", "living_spot_2"]


@pytest.fixture(scope="module")
def house(tmp_path_factory):
    instance = MomentHome(tmp_path_factory.mktemp("house"), "house", "settings.json")
    try:
        instance.set_up(
            moment(
                "arrive", "Arriving", "room", (0, 900, LIVING[:2]), (250, 900, LIVING[2:4]), (1200, 900, LIVING[4:])
            ),
            moment("all", "All at once", "button", (0, 400, LIVING)),
        )
        yield instance
    finally:
        instance.stop()


def dark(house) -> None:
    house.call("light.turn_off", {"entity_id": [f"light.{lamp}" for lamp in LIVING]})
    wait_for(lambda: not house.lit(*LIVING))
    time.sleep(0.5)


def own_scenes(house) -> list[str]:
    """What TARS has on the bridge must not show up in the inventory, so this asks Home Assistant. The scene that TARS
    offers there itself has the same name, but nothing to do with the bridge.
    """
    return [
        key
        for key, state in house.states().items()
        if key.startswith("scene.")
        and key != "scene.tars_all_at_once"
        and "all at once" in state["attributes"].get("friendly_name", "").lower()
    ]


def spread(seen: list) -> float:
    on = firsts(seen, "on")
    assert set(on) >= set(LIVING), on
    return max(on[lamp] for lamp in LIVING) - min(on[lamp] for lamp in LIVING)


def test_without_pairing_it_works_the_normal_way(house):
    dark(house)
    on = firsts(house.watch(4, (0, play(room="living_room", on=True))), "on")
    assert set(on) >= set(LIVING)
    assert max(on[lamp] for lamp in LIVING[:4]) < min(on[lamp] for lamp in LIVING[4:])
    assert house.ask({"type": "tars/hue/state"})[0]["paired"] is False


def test_pairing_with_the_button(house):
    async def run() -> list:
        url = house.login["url"].replace("http", "ws") + "/api/websocket"
        async with aiohttp.ClientSession() as session, session.ws_connect(url) as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": house.login["admin"]["token"]})
            await ws.receive_json()
            await ws.send_json({"id": 1, "type": "tars/hue/pair"})
            told = []
            while not told or told[-1]["state"] == "waiting":
                answer = await asyncio.wait_for(ws.receive_json(), 10)
                if answer["type"] == "event":
                    told.append(answer["event"])
                    if len(told) == 2:
                        press = f"https://127.0.0.1:{house.bridge_port}/demo/press-button"
                        async with session.post(press, ssl=False) as response:
                            assert response.status == 200
                else:
                    assert answer["success"], answer
            return told

    told = asyncio.run(run())
    assert [each["state"] for each in told[:2]] == ["waiting", "waiting"] and told[-1] == {"state": "paired"}
    house.change(lambda settings: settings.update(huePaired=True))
    assert house.ask({"type": "tars/hue/state"})[0] == {"paired": True, "bridges": 1, "lost": False}
    # the key is in no answer, and the settings do not hold it
    key = next(iter(json.loads((house.folder / ".storage/tars.hue").read_text())["data"]["bridges"].values()))["key"]
    assert key not in json.dumps(house.ask({"type": "tars/get"})) + house.log()


def test_paired_they_start_together(house):
    wait_for(lambda: own_scenes(house), 40)
    time.sleep(3)
    dark(house)
    together = spread(house.watch(3, (0, play(moment="all"))))
    assert together < 0.12, together
    inventory = house.ask({"type": "tars/get"})[0]["inventory"]
    assert not [group for group in inventory["groups"] if group["name"].startswith("TARS")]
    assert not [
        scene
        for room in house.listen()[0]["rooms"]
        for scene in room.get("scenes", ())
        if "All at once" in scene["name"]
    ]


def test_a_hand_in_the_middle_wins(house):
    dark(house)
    lamp = LIVING[4]
    seen = house.watch(4, (0, play(room="living_room", on=True)), (0.4, switch(lamp, True, brightness_pct=3)))
    assert set(firsts(seen, "on")) >= set(LIVING)
    assert house.state(f"light.{lamp}")["attributes"]["brightness"] <= 10  # not what the moment wanted


def test_unpairing_leaves_nothing(house):
    assert house.ask({"type": "tars/hue/unpair"}) == [None]
    house.change(lambda settings: settings.update(huePaired=False))
    wait_for(lambda: not own_scenes(house), 20)
    assert not (house.folder / ".storage/tars.hue").exists()
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    with urllib.request.urlopen(f"https://127.0.0.1:{house.bridge_port}/api/config", context=context) as answer:
        assert answer.status == 200  # it is still there, and the lamps still work
    dark(house)
    assert spread(house.watch(4, (0, play(moment="all")))) >= 0


def test_the_log_of_the_house_stays_quiet(house):
    trouble = [
        line for line in house.log().splitlines() if "tars" in line and (" ERROR " in line or "Traceback" in line)
    ]
    assert not trouble
    assert not house.blocked()
