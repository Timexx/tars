"""The own scenes of TARS on a Hue Bridge: pairing, what gets a scene, keeping it right and playing it.

The bridge here is the model of dev/hue_bridge without its server, so every request is checked by its rules, and the
clock only moves when a test says so. tests/dev/test_hue_link.py does the same over real TLS.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from collections.abc import AsyncGenerator
from copy import deepcopy
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
import pytest_asyncio
import yaml
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.components.websocket_api.connection import ActiveConnection
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.tars import hue
from custom_components.tars.features.moments import Cue, Look, resolve
from custom_components.tars.hue import OWN, HueLink, PairError, scenes, sync
from custom_components.tars.hue.client import Lost, Missing, Refused, Unreachable
from custom_components.tars.hue.scenes import Lamp, plan_of
from custom_components.tars.inventory import async_inventory
from custom_components.tars.layers.curve import Glow
from custom_components.tars.runtime import Tars

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dev.hue_bridge.bridge import Bridge, uid  # noqa: E402
from dev.hue_bridge.validate import ClipError  # noqa: E402

HOME = yaml.safe_load((Path(__file__).resolve().parents[2] / "dev/homes/house.yaml").read_text(encoding="utf-8"))
BRIDGE_ID, OTHER_ID = "00005efffe005301", "00005efffe005302"
LAMPS = {
    "reading_lamp": "color",
    "arc_lamp": "color",
    "living_spot_1": "temp",
    "living_spot_2": "temp",
    "sofa_strip": "color",
    "tv_strip": "color",
}
ABOUT = {
    "temp": {"supported_color_modes": ["color_temp"], "min_color_temp_kelvin": 2202, "max_color_temp_kelvin": 6535},
    "color": {
        "supported_color_modes": ["color_temp", "xy"],
        "min_color_temp_kelvin": 2000,
        "max_color_temp_kelvin": 6535,
    },
}


class FakeBridge:
    """What the client of TARS talks to."""

    def __init__(self, host: str) -> None:
        self.host, self.model = host, Bridge(HOME, "en")
        self.pin, self.keys = bytes([len(host)]) * 32, set()
        self.pressed = self.down = self.silent = False
        self.writes: list[tuple[str, str]] = []
        self.requests = 0
        self.recalls: list[str] = []

    async def reach(self) -> None:
        self.requests += 1
        if self.silent:
            await asyncio.sleep(3600)
        if self.down:
            raise Unreachable

    async def answer(self, pin: bytes, key: str) -> None:
        await self.reach()
        if pin != self.pin or key not in self.keys:
            raise Lost

    def dump(self) -> Any:
        return json.loads(json.dumps([self.model.collection(kind) for kind in ("zone", "scene", "grouped_light")]))

    def ours(self, kind: str) -> list[dict[str, Any]]:
        return [each for each in self.model.collection(kind) if each["metadata"]["name"] != "Own"]


class FakeClient:
    bridges: dict[str, FakeBridge] = {}

    def __init__(self, session: Any, host: str, key: str, pin: bytes) -> None:
        self.about = (host, key, pin)
        self.bridge, self.key, self.pin = self.bridges[host], key, pin

    async def _do(self, work: Any, *write: str) -> Any:
        await self.bridge.answer(self.pin, self.key)
        if write:
            self.bridge.writes.append(write)
        try:
            return work()
        except ClipError as error:
            raise (Missing if error.status == 404 else Refused) from None

    async def get(self, kind: str) -> dict[str, Any]:
        return await self._do(lambda: {each["id"]: each for each in self.bridge.model.collection(kind)})

    async def post(self, kind: str, body: Any) -> str:
        return await self._do(lambda: self.bridge.model.post(kind, deepcopy(body)), "POST", kind)

    async def put(self, kind: str, rid: str, body: Any) -> None:
        await self._do(lambda: self.bridge.model.put(kind, rid, deepcopy(body)), "PUT", kind)

    async def delete(self, kind: str, rid: str) -> None:
        def work() -> None:
            try:
                self.bridge.model.delete(kind, rid)
            except ClipError as error:
                if error.status != 404:
                    raise

        await self._do(work, "DELETE", kind)

    async def recall(self, scene: str) -> None:
        await self.put("scene", scene, {"recall": {"action": "active"}})
        self.bridge.recalls.append(scene)


class Room:
    """A flat whose lamps in the living room hang on a bridge."""

    def __init__(self, hass: HomeAssistant, house: Any, bridge: FakeBridge) -> None:
        self.hass, self.house, self.bridge = hass, house, bridge
        self.settings = house.settings
        self.settings["features"]["choreo"] = True
        self.settings["options"]["choreo"] = {"moments": []}
        self.settings["huePaired"] = True
        self.rids = {lamp.key: lamp.rid for lamp in bridge.model.lamps.values()}
        self.tars: Tars
        self.link: HueLink
        self.entries: dict[str, ConfigEntry] = {}

    def entry(self, unique_id: str, host: str, api_version: int = 2) -> ConfigEntry:
        entry = ConfigEntry(
            data={"host": host, "api_version": api_version},
            discovery_keys=MappingProxyType({}),
            domain="hue",
            minor_version=1,
            options={},
            source=SOURCE_USER,
            subentries_data=None,
            title="Bridge",
            unique_id=unique_id,
            version=1,
        )
        entry._async_set_state(self.hass, ConfigEntryState.LOADED, None)
        self.hass.config_entries._entries[entry.entry_id] = entry  # no setup, only the record
        self.entries[unique_id] = entry
        return entry

    def lamp(self, name: str, room: str = "living_room", state: str = "off") -> str:
        can = LAMPS.get(name, "temp")
        about = ABOUT[can]
        entry = er.async_get(self.hass).async_get_or_create(
            "light",
            "hue",
            self.rids[name],
            config_entry=self.entries[BRIDGE_ID],
            capabilities=about,
            object_id_base=name,
        )
        self.house.ids[name], self.house._entities[name] = entry.id, entry.entity_id
        self.hass.states.async_set(entry.entity_id, state, {"friendly_name": name, **about})
        self.settings["devices"][entry.id] = {"room": room}
        return entry.id

    def moment(
        self,
        steps: list[tuple[str, int, int]],
        *,
        id: str = "welcome",
        name: str = "Welcome",
        room: str = "living_room",
        plays: str = "button",
        looks: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """One group of lamps for each step: name of the lamp, when and how long."""
        ids = self.house.ids
        moment = {
            "id": id,
            "name": name,
            "icon": "mdi:movie-open-outline",
            "room": room,
            "plays": plays,
            "tracks": [{"id": f"t_{lamp}", "name": lamp, "lamps": [ids[lamp]]} for lamp, _, _ in steps],
            "on": [
                {"id": f"s_{lamp}", "track": f"t_{lamp}", "at": at, "len": length, "to": "look"}
                for lamp, at, length in steps
            ],
            "looks": {"all": {ids[lamp]: goal for lamp, goal in (looks or {}).items()}},
        }
        self.settings["options"]["choreo"]["moments"].append(moment)
        return moment

    async def begin(self, paired: bool = True, start: bool = True) -> HueLink:
        self.tars = await Tars.async_create(self.hass)
        await self.tars.store.async_save(self.settings, self.tars.store.revision)
        await self.tars.things.async_start()
        self.link = HueLink(self.tars)
        if paired:
            self.bridge.keys.add("secret-key")
            record = {"key": "secret-key", "fingerprint": self.bridge.pin.hex(), "lost": False}
            await self.link._store.async_save({"bridges": {BRIDGE_ID: {**record, "zones": {}, "scenes": {}}}})
        if start:
            await self.link.async_start()
            await self.synced()
        return self.link

    async def synced(self, seconds: float = 6) -> None:
        """Past the quiet time, and until the run is over."""
        await self.hass.data["test_clock"].on(seconds)
        while self.link._syncing and not self.link._syncing.done():
            await asyncio.wait([self.link._syncing], timeout=5)
        await self.hass.async_block_till_done()

    async def save(self) -> None:
        await self.tars.store.async_save(self.settings, self.tars.store.revision)
        await self.synced()

    def cues(self, moment: str, phase: str = "day", on: bool = True, light: Glow | None = None) -> list[Cue]:
        found = next(m for m in self.settings["options"]["choreo"]["moments"] if m["id"] == moment)
        curve = self.settings["house"]["curve"][phase]
        return resolve(found, on, phase, light or Glow(curve["level"], curve["kelvin"]))

    def waves(self, moment: str, phase: str = "day", on: bool = True, **more: Any) -> list[Any]:
        return self.link.waves(moment, on, phase, self.cues(moment, phase, on, **more))

    async def stop(self) -> None:
        if hasattr(self, "link"):
            await self.link.async_stop()
            await self.tars.things.async_stop()


@pytest.fixture
def bridges(monkeypatch: pytest.MonkeyPatch) -> dict[str, FakeBridge]:
    found = {host: FakeBridge(host) for host in ("192.0.2.5", "192.0.2.25")}

    async def fingerprint(host: str, timeout: float = 5) -> bytes:
        await found[host].reach()
        return found[host].pin

    async def pair(session: Any, host: str, pin: bytes, timeout: float = 5) -> str | None:
        bridge = found[host]
        await bridge.reach()
        if not bridge.pressed:
            return None
        bridge.keys.add("secret-key")
        return "secret-key"

    FakeClient.bridges = found
    monkeypatch.setattr(hue, "Client", FakeClient)
    monkeypatch.setattr(hue, "async_fingerprint", fingerprint)
    monkeypatch.setattr(hue, "async_pair", pair)
    monkeypatch.setattr(hue, "PAUSE", 0)
    # the shared session of Home Assistant needs its network, which these tests do not have
    monkeypatch.setattr(HueLink, "_session", lambda self: None)
    return found


@pytest_asyncio.fixture
async def flat(hass: HomeAssistant, house: Any, bridges: dict[str, FakeBridge]) -> AsyncGenerator[Room]:
    room = Room(hass, house, bridges["192.0.2.5"])
    room.entry(BRIDGE_ID, "192.0.2.5")
    for name in LAMPS:
        room.lamp(name)
    yield room
    await room.stop()


def three(flat: Room, **more: Any) -> None:
    """Three lamps that start together, on the light of the day."""
    flat.moment([("reading_lamp", 0, 1000), ("arc_lamp", 0, 1000), ("living_spot_1", 0, 1000)], **more)


# ------------------------------------------------------------------ pairing


class Panel:
    def __init__(self, hass: HomeAssistant, user: Any) -> None:
        self.hass, self.heard, self.id = hass, [], 0
        self.connection = ActiveConnection(logging.getLogger("test.hue"), hass, self._hear, user, None, "127.0.0.1")

    def _hear(self, message: Any) -> None:
        self.heard.append(json.loads(message) if isinstance(message, (bytes, str)) else message)

    async def ask(self, command: str, **values: Any) -> Any:
        self.id += 1
        self.connection.async_handle({"id": self.id, "type": command, **values})
        while not (found := [a for a in self.heard if a["id"] == self.id and a["type"] == "result"]):
            await asyncio.sleep(0)
        answer = found[0]
        return answer["result"] if answer["success"] else answer["error"]["code"]

    @property
    def states(self) -> list[str]:
        return [a["event"]["state"] for a in self.heard if a["type"] == "event"]


async def panel_for(flat: Room, monkeypatch: pytest.MonkeyPatch, group: str = GROUP_ID_ADMIN) -> Panel:
    monkeypatch.setattr(hue, "_link", lambda _hass: flat.link)
    hue.async_register(flat.hass)
    user = await flat.hass.auth.async_create_user("Somebody", group_ids=[group])
    return Panel(flat.hass, user)


async def test_pairing_with_the_button(flat, clock, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    await flat.begin(paired=False)
    panel = await panel_for(flat, monkeypatch)
    assert await panel.ask("tars/hue/state") == {"paired": False, "bridges": 1, "lost": False}
    assert await panel.ask("tars/hue/pair") is None
    await clock.on(3)
    assert panel.states[0] == "waiting" and panel.heard[-1]["event"]["left"] < 30
    flat.bridge.pressed = True
    await clock.on(2)
    await asyncio.wait([flat.link._pairing], timeout=5)
    assert panel.states[-1] == "paired"
    assert await panel.ask("tars/hue/state") == {"paired": True, "bridges": 1, "lost": False}
    saved = await flat.link._store.async_load()
    assert saved["bridges"][BRIDGE_ID]["key"] == "secret-key"
    assert saved["bridges"][BRIDGE_ID]["fingerprint"] == flat.bridge.pin.hex()
    for text in (json.dumps(panel.heard), caplog.text):
        assert "secret-key" not in text and "192.0.2" not in text


async def test_the_button_is_never_pressed(flat, clock, monkeypatch):
    await flat.begin(paired=False)
    panel = await panel_for(flat, monkeypatch)
    await panel.ask("tars/hue/pair")
    await clock.on(32)
    assert panel.states == ["waiting"] * 30 + ["late"]
    assert [a["event"]["left"] for a in panel.heard if a["type"] == "event" and "left" in a["event"]] == list(
        range(30, 0, -1)
    )
    assert flat.link.state()["paired"] is False


async def test_a_bridge_that_never_answers_fails(flat, clock, monkeypatch):
    await flat.begin(paired=False)
    flat.bridge.down = True
    panel = await panel_for(flat, monkeypatch)
    await panel.ask("tars/hue/pair")
    await clock.on(32)
    assert panel.states[-1] == "failed"


async def test_unsubscribing_gives_up(flat, clock, monkeypatch):
    await flat.begin(paired=False)
    panel = await panel_for(flat, monkeypatch)
    await panel.ask("tars/hue/pair")
    await clock.on(2)
    panel.connection.async_handle_close()
    heard, asked = len(panel.heard), flat.bridge.requests
    flat.bridge.pressed = True
    await clock.on(5)
    assert len(panel.heard) == heard and flat.bridge.requests == asked and not flat.link.state()["paired"]


async def test_only_one_pairing_at_a_time(flat, clock, monkeypatch):
    await flat.begin(paired=False)
    panel = await panel_for(flat, monkeypatch)
    await panel.ask("tars/hue/pair")
    assert await panel.ask("tars/hue/pair") == "busy"
    panel.connection.async_handle_close()
    await clock.on(1)
    assert flat.link.pairable()  # free again


@pytest.mark.parametrize("command", ["tars/hue/pair", "tars/hue/unpair", "tars/hue/state"])
async def test_only_administrators(flat, monkeypatch, command):
    await flat.begin()
    await flat.hass.auth.async_create_user("Owner", group_ids=[GROUP_ID_ADMIN])
    panel = await panel_for(flat, monkeypatch, GROUP_ID_USER)
    assert await panel.ask(command) == "unauthorized"
    assert flat.link.state()["paired"]


async def test_nothing_to_pair_with(flat, monkeypatch):
    await flat.begin(paired=False)
    panel = await panel_for(flat, monkeypatch)
    entry = flat.entries[BRIDGE_ID]
    flat.hass.config_entries._entries.pop(entry.entry_id)
    assert await panel.ask("tars/hue/pair") == "no_bridge"
    flat.entry(BRIDGE_ID, "192.0.2.5", api_version=1)
    assert await panel.ask("tars/hue/pair") == "old_bridge"
    assert flat.bridge.requests == 0


async def test_of_two_bridges_the_pressed_one_is_paired(flat, clock, monkeypatch, bridges):
    await flat.begin(paired=False)
    flat.entry(OTHER_ID, "192.0.2.25")
    panel = await panel_for(flat, monkeypatch)
    await panel.ask("tars/hue/pair")
    bridges["192.0.2.25"].pressed = True
    await clock.on(2)
    await asyncio.wait([flat.link._pairing], timeout=5)
    assert panel.states[-1] == "paired"
    assert list((await flat.link._store.async_load())["bridges"]) == [OTHER_ID]
    assert list(flat.link.pairable()) == [BRIDGE_ID]  # the other one is left


async def test_pairing_twice_is_refused_in_code(flat):
    await flat.begin(paired=False)
    flat.link.pair(flat.link.pairable(), lambda event: None)
    with pytest.raises(PairError):
        flat.link.pairable()


# ------------------------------------------------------------------ what gets a scene


async def test_zone_and_scenes_of_a_moment(flat):
    three(flat)
    await flat.begin()
    zones, found = flat.bridge.ours("zone"), flat.bridge.ours("scene")
    mine = [zone for zone in zones if zone["metadata"]["name"].startswith("TARS")]
    assert [zone["metadata"]["name"] for zone in mine] == ["TARS Living room"]
    assert {child["rid"] for child in mine[0]["children"]} == {
        flat.rids[name] for name in ("reading_lamp", "arc_lamp", "living_spot_1")
    }
    made = [scene for scene in found if scene["group"]["rid"] == mine[0]["id"]]
    curve = flat.settings["house"]["curve"]
    looks = {(curve[phase]["level"], curve[phase]["kelvin"]) for phase in curve}
    assert len(made) == len(looks) and all(scene["metadata"]["name"] == "Welcome" for scene in made)
    action = made[0]["actions"][0]["action"]
    assert action["on"] == {"on": True} and action["dynamics"] == {"duration": 1000}
    assert "mirek" in action["color_temperature"]


async def test_nothing_is_written_twice(flat):
    three(flat)
    await flat.begin()
    writes = len(flat.bridge.writes)
    assert writes > 0
    flat.link._changed()
    await flat.synced()
    assert len(flat.bridge.writes) == writes


async def test_a_start_that_is_later_becomes_part_of_the_fade(flat):
    flat.moment([("reading_lamp", 0, 1000), ("arc_lamp", 200, 1000), ("living_spot_1", 400, 2000)])
    await flat.begin()
    (wave,) = flat.waves("welcome")
    actions = next(s for s in flat.bridge.ours("scene") if s["metadata"]["name"] == "Welcome")["actions"]
    lengths = {a["target"]["rid"]: a["action"]["dynamics"]["duration"] for a in actions}
    assert lengths == {flat.rids["reading_lamp"]: 1000, flat.rids["arc_lamp"]: 1200, flat.rids["living_spot_1"]: 2400}
    assert [cue.at for cue in wave.cues] == [0, 200, 400]


async def test_only_two_lamps_get_no_scene(flat):
    flat.moment([("reading_lamp", 0, 1000), ("arc_lamp", 0, 1000), ("living_spot_1", 401, 1000)])
    await flat.begin()
    assert flat.bridge.writes == [] and flat.waves("welcome") == []


async def test_long_fades_go_the_normal_way(flat):
    flat.moment([("reading_lamp", 0, 61_000), ("arc_lamp", 0, 61_000), ("living_spot_1", 0, 61_000)])
    await flat.begin()
    assert flat.bridge.writes == []


async def test_off_for_the_light_of_a_room_and_colours(flat):
    three(flat, plays="room", looks={"reading_lamp": {"bri": 40, "rgb": [255, 0, 0]}, "arc_lamp": {"off": True}})
    await flat.begin()
    actions = [
        a["action"] for s in flat.bridge.ours("scene") if s["metadata"]["name"] == "Welcome" for a in s["actions"]
    ]
    assert any(set(a) == {"on", "dynamics"} and a["on"] == {"on": False} for a in actions)
    red = next(a for a in actions if "color" in a)
    assert red["dimming"] == {"brightness": 40.0} and 0.6 < red["color"]["xy"]["x"] < 0.75
    for phase in ("day", "night"):
        assert flat.waves("welcome", phase) and flat.waves("welcome", phase, on=False)


async def test_a_hidden_lamp_is_left_out(flat):
    three(flat)
    flat.settings["devices"][flat.house.ids["arc_lamp"]]["hidden"] = True
    await flat.begin()
    assert flat.bridge.writes == []


def test_no_more_than_twenty_zones_and_eighty_scenes(settings):
    lamps = {f"l{n}": Lamp(uid(11, n), "b", f"light.l{n}", True, True, True) for n in range(90)}
    moments = []
    for number in range(30):
        ids = [f"l{number * 3 + n}" for n in range(3)]
        moments.append(
            {
                "id": f"m{number}",
                "name": "A name that is much longer than the bridge takes",
                "room": settings["rooms"][0]["id"],
                "plays": "button",
                "tracks": [{"id": "t", "lamps": ids}],
                "on": [{"id": "s", "track": "t", "at": 0, "len": 1000, "to": "look"}],
                "looks": {"all": {}},
            }
        )
    settings["options"]["choreo"]["moments"] = moments

    def planned() -> Any:
        return plan_of(settings, lambda moment: {k: lamps[k] for k in moment["tracks"][0]["lamps"]})

    plan = planned()
    assert len(plan.scenes["b"]) == 80 and len(plan.zones["b"]) <= 20
    assert all(len(w.name) <= 32 for w in plan.scenes["b"].values())
    # one look through the whole day: now the zones run out first
    settings["house"]["curve"] = dict.fromkeys(settings["house"]["curve"], {"level": 50, "kelvin": 2700})
    plan = planned()
    assert len(plan.zones["b"]) == 20 and len(plan.scenes["b"]) == 20


async def test_limits_on_the_bridge(flat, monkeypatch):
    for module in (scenes, sync):
        monkeypatch.setattr(module, "MOST_SCENES", 2)
        monkeypatch.setattr(module, "MOST_ZONES", 1)
    three(flat)
    flat.moment([("sofa_strip", 0, 500), ("tv_strip", 0, 500), ("living_spot_2", 0, 500)], id="other")
    await flat.begin()
    assert flat.bridge.writes.count(("POST", "zone")) == 1 and flat.bridge.writes.count(("POST", "scene")) == 2


# ------------------------------------------------------------------ playing


async def test_play_recalls_the_scene_of_the_time_of_day(flat):
    three(flat)
    await flat.begin()
    (wave,) = flat.waves("welcome", "night")
    assert await wave.play() is True
    (recalled,) = flat.bridge.recalls
    scene = next(s for s in flat.bridge.model.collection("scene") if s["id"] == recalled)
    assert scene["actions"][0]["action"]["dimming"] == {"brightness": 5.0}
    assert {cue.lamp for cue in wave.cues} == {flat.house.ids[n] for n in ("reading_lamp", "arc_lamp", "living_spot_1")}


async def test_a_lamp_that_is_gone_means_no_wave(flat):
    three(flat)
    await flat.begin()
    await flat.house.set("arc_lamp", "unavailable")
    assert flat.waves("welcome") == []


async def test_not_part_of_the_run_means_no_wave(flat):
    three(flat)
    await flat.begin()
    cues = [cue for cue in flat.cues("welcome") if cue.lamp != flat.house.ids["arc_lamp"]]
    assert flat.link.waves("welcome", True, "day", cues) == []


async def test_the_light_of_the_day_may_still_be_on_its_way(flat):
    three(flat)
    await flat.begin()
    (wave,) = flat.waves("welcome", "evening", light=Glow(83, 3100))
    assert {(cue.look.level, cue.look.kelvin) for cue in wave.cues} == {(70, 2700)}  # what the scene really does
    assert all(cue.share == 100 for cue in wave.cues)


async def test_a_value_of_its_own_has_to_be_the_same(flat):
    three(flat, looks={"reading_lamp": {"bri": 40}, "arc_lamp": {"day": 100, "kelvin": 2200}})
    await flat.begin()
    cues = flat.cues("welcome")
    assert flat.link.waves("welcome", True, "day", cues)

    def with_look(lamp: str, look: Look, **more: Any) -> list[Cue]:
        wanted = flat.house.ids[lamp]
        return [Cue(c.lamp, c.at, c.len, look, c.share, c.own) if c.lamp == wanted else c for c in cues]

    assert flat.link.waves("welcome", True, "day", with_look("reading_lamp", Look(True, 41))) == []
    assert flat.link.waves("welcome", True, "day", with_look("arc_lamp", Look(True, 90, 2300))) == []
    assert flat.link.waves("welcome", True, "day", with_look("arc_lamp", Look(True, 90, 2200)))
    later = [Cue(c.lamp, c.at, c.len + 500, c.look, c.share, c.own) for c in cues]
    assert flat.link.waves("welcome", True, "day", later) == []  # edited, not written yet


@pytest.mark.parametrize("what", ["huePaired", "choreo"])
async def test_switched_off_it_all_goes_but_the_key_stays(flat, what):
    before = flat.bridge.dump()
    three(flat)
    await flat.begin()
    target = flat.settings if what == "huePaired" else flat.settings["features"]
    target[what] = False
    await flat.tars.store.async_save(flat.settings, flat.tars.store.revision)
    assert flat.waves("welcome") == []  # at once
    await flat.synced()
    assert flat.bridge.dump() == before and flat.link.state()["paired"]


async def test_nothing_is_written_while_a_moment_plays(flat):
    three(flat)
    await flat.begin()
    flat.link.waves("welcome", True, "day", [Cue("x", 0, 40_000, Look(True, 50))])
    assert flat.link.busy_until == pytest.approx(flat.hass.loop.time() + 40, abs=1)
    writes = len(flat.bridge.writes)
    flat.settings["options"]["choreo"]["moments"][0]["name"] = "Evening"
    await flat.tars.store.async_save(flat.settings, flat.tars.store.revision)
    clock = flat.hass.data["test_clock"]
    await clock.on(30)
    assert len(flat.bridge.writes) == writes
    await flat.synced(20)
    assert len(flat.bridge.writes) > writes
    assert {s["metadata"]["name"] for s in flat.bridge.ours("scene")} >= {"Evening"}


async def test_a_long_moment_holds_writing_back_for_a_minute_at_most(flat):
    await flat.begin()
    flat.link.waves("x", True, "day", [Cue("x", 0, 3_600_000, Look(True, 50))])
    assert flat.link.busy_until <= flat.hass.loop.time() + 60.5


async def test_not_paired_says_no(flat):
    three(flat)
    await flat.begin(paired=False)
    assert flat.waves("welcome") == [] and flat.bridge.requests == 0
    assert flat.hass.data[OWN] == set()


# ------------------------------------------------------------------ keeping it right


def our_scene(flat: Room) -> str:
    return next(s["id"] for s in flat.bridge.model.collection("scene") if s["metadata"]["name"] == "Welcome")


async def test_what_is_deleted_or_changed_in_the_app_comes_back(flat):
    three(flat)
    await flat.begin()
    before = len(flat.bridge.ours("scene"))
    flat.bridge.model.delete("scene", our_scene(flat))
    changed = our_scene(flat)
    scene = flat.bridge.model.scenes[changed]
    actions = deepcopy(scene["actions"])
    actions[0]["action"]["dimming"] = {"brightness": 3.0}
    flat.bridge.model.put("scene", changed, {"actions": actions, "metadata": {"name": "Mine now"}})
    flat.link._changed()
    await flat.synced()
    assert len(flat.bridge.ours("scene")) == before
    assert flat.bridge.model.scenes[changed]["metadata"]["name"] == "Welcome"
    assert flat.bridge.model.scenes[changed]["actions"][0]["action"]["dimming"]["brightness"] != 3.0


async def test_a_rounding_bridge_is_not_a_change(flat):
    three(flat)
    await flat.begin()
    for scene in flat.bridge.model.scenes.values():
        for action in scene["actions"]:
            if "dimming" in action["action"]:
                action["action"]["dimming"]["brightness"] += 0.39
            action["action"].pop("dynamics", None)
    writes = len(flat.bridge.writes)
    flat.link._changed()
    await flat.synced()
    assert len(flat.bridge.writes) == writes


async def test_a_zone_gets_its_lamps_again(flat):
    three(flat)
    await flat.begin()
    zone = next(z for z in flat.bridge.model.zones.values() if z["metadata"]["name"].startswith("TARS"))
    wanted = {c["rid"] for c in zone["children"]}
    children = [*zone["children"][1:], {"rid": flat.rids["pendant_1"], "rtype": "light"}]
    flat.bridge.model.put("zone", zone["id"], {"children": children})
    flat.link._changed()
    await flat.synced()
    assert {c["rid"] for c in flat.bridge.model.zones[zone["id"]]["children"]} == wanted
    assert flat.waves("welcome")
    for scene in flat.bridge.model.scenes.values():
        if scene["group"]["rid"] == zone["id"]:
            assert {a["target"]["rid"] for a in scene["actions"]} == wanted


async def test_what_is_not_ours_stays(flat):
    lamps = [{"rid": flat.rids[n], "rtype": "light"} for n in ("reading_lamp", "arc_lamp", "living_spot_1")]
    model = flat.bridge.model
    zone = model.post("zone", {"metadata": {"name": "Own", "archetype": "other"}, "children": lamps})
    action = {"target": lamps[0], "action": {"on": {"on": True}}}
    model.post("scene", {"metadata": {"name": "Own"}, "group": {"rid": zone, "rtype": "zone"}, "actions": [action]})
    before = flat.bridge.dump()
    three(flat)
    await flat.begin()
    ours = next(z for z in model.zones.values() if z["metadata"]["name"].startswith("TARS"))["id"]
    # somebody makes a scene of their own in a zone of TARS: then that zone stays too
    theirs = model.post(
        "scene", {"metadata": {"name": "Own"}, "group": {"rid": ours, "rtype": "zone"}, "actions": [action]}
    )
    await flat.link.async_unpair()
    assert theirs in model.scenes and ours in model.zones
    model.delete("zone", ours)
    assert flat.bridge.dump() == before


async def test_a_changed_look_keeps_the_scene(flat):
    three(flat, looks={"reading_lamp": {"bri": 40}})
    await flat.begin()
    ids = {s["id"] for s in flat.bridge.ours("scene")}
    flat.settings["options"]["choreo"]["moments"][0]["looks"]["all"][flat.house.ids["reading_lamp"]] = {"bri": 60}
    await flat.save()
    assert {s["id"] for s in flat.bridge.ours("scene")} == ids
    assert flat.bridge.writes.count(("POST", "zone")) == 1
    assert flat.waves("welcome")


async def test_a_moment_that_is_gone_takes_its_scenes_along(flat):
    before = flat.bridge.dump()
    three(flat)
    await flat.begin()
    assert flat.bridge.dump() != before
    flat.settings["options"]["choreo"]["moments"].clear()
    await flat.save()
    assert flat.bridge.dump() == before


async def test_retries_get_further_apart_and_warn_once(flat, clock, caplog):
    three(flat)
    flat.bridge.down = True
    await flat.begin()
    assert flat.bridge.requests == 1
    for minutes, expected in ((5, 2), (30, 3), (60, 4), (60, 5)):
        await flat.synced(minutes * 60 - 10)
        assert flat.bridge.requests == expected - 1
        await flat.synced(11)
        assert flat.bridge.requests == expected
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1 and "Welcome" not in warnings[0] and "192.0.2" not in warnings[0]
    # a change that asks for nothing new does not make it hurry, one that does is tried at once
    flat.link._changed()
    await flat.synced()
    assert flat.bridge.requests == 5
    flat.bridge.down = False
    flat.settings["options"]["choreo"]["moments"][0]["name"] = "Evening"
    await flat.save()
    assert flat.bridge.ours("scene") and flat.link._failures == 0


async def test_another_certificate_ends_the_pairing(flat, clock, monkeypatch):
    three(flat)
    await flat.begin()
    (wave,) = flat.waves("welcome")
    flat.bridge.pin = bytes(32)
    assert await wave.play() is False
    assert flat.link.state() == {"paired": True, "bridges": 1, "lost": True}
    requests = flat.bridge.requests
    assert flat.waves("welcome") == []
    flat.link._changed()
    await flat.synced()
    assert flat.bridge.requests == requests  # nobody talks to it any more
    flat.bridge.pressed = True
    panel = await panel_for(flat, monkeypatch)
    await panel.ask("tars/hue/pair")
    await clock.on(2)
    await asyncio.wait([flat.link._pairing], timeout=5)
    assert panel.states[-1] == "paired" and not flat.link.state()["lost"]
    await flat.synced()
    assert flat.waves("welcome")


async def test_a_recall_that_fails_says_no(flat):
    three(flat)
    await flat.begin()
    (wave,) = flat.waves("welcome")
    flat.bridge.down = True
    assert await wave.play() is False
    flat.bridge.down = False
    assert await wave.play() is True


async def test_a_recall_of_a_deleted_scene_brings_it_back(flat):
    three(flat)
    await flat.begin()
    (wave,) = flat.waves("welcome")
    for scene in [s for s, each in flat.bridge.model.scenes.items() if each["metadata"]["name"] == "Welcome"]:
        flat.bridge.model.delete("scene", scene)
    assert await wave.play() is False
    await flat.synced()
    (wave,) = flat.waves("welcome")
    assert await wave.play() is True


# ------------------------------------------------------------------ start, stop, unpair, remove


async def test_a_bridge_without_answer_delays_nothing(flat, clock):
    three(flat)
    flat.bridge.silent = True
    await flat.begin(start=False)
    await asyncio.wait_for(flat.link.async_start(), 1)
    await clock.on(6)
    assert flat.bridge.requests == 1
    await asyncio.wait_for(flat.link.async_stop(), 1)
    assert not [h for h in flat.hass.loop._scheduled if not h.cancelled() and "HueLink" in repr(h)]
    await clock.on(3600)
    assert flat.bridge.requests == 1


async def test_nothing_happens_before_home_assistant_has_started(flat, clock):
    from homeassistant.core import CoreState

    three(flat)
    await flat.begin(start=False)
    flat.hass.set_state(CoreState.starting)
    await flat.link.async_start()
    await clock.on(60)
    assert flat.bridge.requests == 0
    flat.hass.set_state(CoreState.running)
    flat.hass.bus.async_fire("homeassistant_started")
    await flat.synced()
    assert flat.bridge.ours("scene")


async def test_unpair_leaves_the_bridge_as_it_was(flat, monkeypatch):
    before = flat.bridge.dump()
    three(flat, plays="room")
    await flat.begin()
    panel = await panel_for(flat, monkeypatch)
    await panel.ask("tars/hue/unpair")
    assert flat.bridge.dump() == before
    assert flat.link.state()["paired"] is False and flat.hass.data[OWN] == set()
    assert await flat.link._store.async_load() is None
    requests = flat.bridge.requests
    await flat.synced()
    assert flat.bridge.requests == requests and flat.waves("welcome") == []


async def test_removing_tars_leaves_nothing(flat):
    before = flat.bridge.dump()
    three(flat)
    await flat.begin()
    await flat.link.async_stop()
    fresh = HueLink(flat.tars)  # as async_remove_entry does it: never started
    await fresh.async_remove()
    assert flat.bridge.dump() == before and await fresh._store.async_load() is None


async def test_removing_does_not_wait_for_a_silent_bridge(flat, clock):
    three(flat)
    await flat.begin()
    flat.bridge.silent = True
    # in the background: the test clock would otherwise wait for it in real time
    task = flat.hass.async_create_background_task(flat.link.async_remove(), "test")
    await clock.on(11)
    await asyncio.wait([task], timeout=1)  # the file is removed in a thread
    assert task.done() and await flat.link._store.async_load() is None


@pytest.mark.parametrize("way", ["moment gone", "unpair"])
async def test_a_zone_goes_although_its_scenes_were_deleted_first(flat, way):
    """Scenes that have just been deleted must not look like those of somebody else, in neither way of removing."""
    three(flat)
    await flat.begin()
    flat.bridge.writes.clear()
    if way == "unpair":
        await flat.link.async_unpair()
    else:
        flat.settings["options"]["choreo"]["moments"].clear()
        await flat.save()
    assert ("DELETE", "zone") in flat.bridge.writes
    assert not [z for z in flat.bridge.model.zones.values() if z["metadata"]["name"].startswith("TARS")]


@pytest.mark.parametrize("way", ["unpair", "remove"])
@pytest.mark.parametrize("trouble", ["gone from Home Assistant", "lost", "silent", "no client", "unreadable entry"])
async def test_the_key_goes_in_every_case(flat, clock, monkeypatch, way, trouble):
    three(flat)
    await flat.begin()
    entry = flat.entries[BRIDGE_ID]
    if trouble == "gone from Home Assistant":
        flat.hass.config_entries._entries.pop(entry.entry_id)
    elif trouble == "lost":
        (wave,) = flat.waves("welcome")
        flat.bridge.pin = bytes(32)
        await wave.play()
    elif trouble == "silent":
        flat.bridge.silent = True
    elif trouble == "no client":

        def broken(self: Any, *args: Any, **kwargs: Any) -> None:
            raise KeyError("network")

        monkeypatch.setattr(HueLink, "_client", broken)
    else:
        flat.hass.config_entries.async_update_entry(entry, data={"api_version": 2})
    requests = flat.bridge.requests
    work = flat.link.async_unpair() if way == "unpair" else flat.link.async_remove()
    task = flat.hass.async_create_background_task(work, "test")
    await clock.on(11)
    await asyncio.wait_for(task, 5)
    assert await flat.link._store.async_load() is None and flat.hass.data[OWN] == set()
    assert flat.link.state()["paired"] is False
    if trouble != "silent":
        assert flat.bridge.requests == requests  # not a word to a bridge that is not there or not ours


async def test_the_inventory_leaves_the_zones_of_tars_out(flat):
    model = flat.bridge.model
    lamps = [{"rid": flat.rids[n], "rtype": "light"} for n in ("reading_lamp", "arc_lamp", "living_spot_1")]
    model.post("zone", {"metadata": {"name": "Own", "archetype": "other"}, "children": lamps})
    three(flat)
    await flat.begin()
    for zone in model.zones.values():
        grouped = zone["services"][0]["rid"]
        entry = er.async_get(flat.hass).async_get_or_create(
            "light",
            "hue",
            grouped,
            config_entry=flat.entries[BRIDGE_ID],
            translation_key="hue_grouped_light",
            object_id_base=zone["metadata"]["name"],
        )
        flat.hass.states.async_set(
            entry.entity_id,
            "off",
            {
                "friendly_name": zone["metadata"]["name"],
                "is_hue_group": True,
                "hue_type": "zone",
                "entity_id": [flat.house.entity("reading_lamp")],
            },
        )
    groups = [group["name"] for group in async_inventory(flat.hass)["groups"]]
    assert "Own" in groups and not [name for name in groups if name.startswith("TARS")]
    mine = next(z for z in model.zones.values() if z["metadata"]["name"].startswith("TARS"))
    assert flat.link.owns(mine["id"]) and flat.link.owns(mine["services"][0]["rid"])
    assert flat.link.owns(our_scene(flat)) and not flat.link.owns(flat.rids["arc_lamp"])
