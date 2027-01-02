"""The home for everybody who is signed in: what it says, and above all what it keeps to itself."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from conftest import REPO, Clock
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.auth.models import User
from homeassistant.auth.permissions import PolicyPermissions
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.exceptions import Unauthorized, UnknownUser
from homeassistant.helpers import entity_registry as er
from test_inventory import Home as Registry
from test_websocket import Panel, signed_in

import custom_components.tars as integration
from custom_components.tars import home, panel, services, websocket
from custom_components.tars.hue import OWN
from custom_components.tars.inventory import async_inventory
from custom_components.tars.runtime import Tars

# the names of the commands all begin like this
HOME = home.HOME
TONES = f"{HOME}/tones"
DISMISS = f"{HOME}/dismiss"
COLOURS = [{"k": 2700, "used": 1}, {"h": 33, "s": 62, "used": 2}]


class World:
    """An invented home with TARS running in it."""

    def __init__(self, hass: HomeAssistant, running: Tars, registry: Registry) -> None:
        self.hass, self.tars, self.registry = hass, running, registry
        self.ids: dict[str, str] = {}  # entity id -> id of the device
        self.settings: dict[str, Any] = {}

    def keep(self, entry: er.RegistryEntry) -> str:
        self.ids[entry.entity_id] = entry.id
        return entry.id

    async def save(self) -> None:
        await self.tars.store.async_save(self.settings, self.tars.store.revision)

    def of(self, user: User) -> dict[str, Any]:
        return home.home_of(self.tars, self.hass, user)


@pytest_asyncio.fixture
async def tars(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[Tars]:
    services.async_register(hass)
    websocket.async_register(hass)
    home.async_register(hass)
    running = await Tars.async_create(hass)
    await running.async_start()
    monkeypatch.setattr(services, "_running", lambda _hass: running)
    hass.data[home.DATA].follow(running)
    yield running
    hass.data[home.DATA].follow(None)
    await running.async_stop()


def build(hass: HomeAssistant, world: World) -> None:
    """Rooms, lamps, sensors, scenes and switches."""
    house = world.registry
    lounge, study, porch = house.area("Lounge"), house.area("Study"), house.area("Porch")
    house.area("Attic")  # an area that TARS has no room for

    def lamp(key: str, area: str | None = None, **more: Any) -> str:
        return world.keep(house.light(key, house.device(key.title(), area=area), **more))

    reader, arc = lamp("reader", lounge, modes=("xy",)), lamp("arc", lounge)
    strip_device = house.device("Strip", area=lounge)
    segments = ["light.strip_a", "light.strip_b"]
    strip = world.keep(house.light("strip", strip_device, modes=("rgb",), group_entities=segments))
    for number, segment in enumerate(segments, 1):
        house.light(segment.partition(".")[2], strip_device, name=f"Segment {number}", modes=("rgb",))

    socket = house.device("String", area=lounge)
    string = world.keep(house.entity("switch.string", socket, device_class="outlet"))
    house.entity("sensor.string_power", socket, device_class="power", name="Power")
    kettle = world.keep(house.entity("switch.kettle", house.device("Kettle", area=lounge), device_class="outlet"))

    desk, spare, stowed = lamp("desk", study), lamp("spare"), lamp("stowed", lounge)

    door = house.device("Door", area=study)
    motion = world.keep(house.entity("binary_sensor.door", door, device_class="motion"))
    house.entity("sensor.door_lux", door, device_class="illuminance", name="Lux")
    house.entity("sensor.door_battery", door, device_class="battery", name="Battery", category="diagnostic")
    radar = house.device("Radar", area=study)
    presence = world.keep(house.entity("binary_sensor.radar", radar, device_class="occupancy"))
    house.entity("sensor.radar_temperature", radar, device_class="temperature", name="Temperature")
    house.entity("sensor.radar_humidity", radar, device_class="humidity", name="Humidity")

    house.entity("media_player.tv", house.device("Television", area=study))
    house.entity("light.pair", platform="group", entity_id=["light.reader", "light.arc"])

    # Hue rooms and zones, with a scene each
    def hue_group(key: str, kind: str, members: list[str], scene: str, shown: str) -> None:
        device = house.device(key, domain="hue", service=True)
        house.entity(
            f"light.hue_{key.lower()}", device, platform="hue", is_hue_group=True, hue_type=kind, entity_id=members,
            friendly_name=key,
        )  # fmt: skip
        house.entity(
            f"scene.{scene}", device, platform="hue", name=shown, friendly_name=f"{key} {shown}", state="unknown"
        )

    hue_group("Study", "room", ["light.desk"], "relax", "Relax")
    hue_group("Corner", "zone", ["light.reader", "light.arc"], "cosy", "Cosy")
    everything = ["light.reader", "light.arc", "light.strip", "switch.string"]
    hue_group("Everywhere", "zone", everything, "bright", "Bright")
    hue_group("Both", "zone", ["light.reader", "light.desk"], "across", "Across")

    def scene(key: str, lamps: list[str] | None = None, **more: Any) -> None:
        more.setdefault("friendly_name", key.title())
        if lamps is not None:
            more["entity_id"] = lamps
        house.entity(f"scene.{key}", platform="homeassistant", name=key.title(), state="unknown", **more)

    scene("reading", ["light.desk", "media_player.tv"])
    scene("mixed", ["light.reader", "light.desk"], area=lounge)
    scene("pair", ["light.pair"])
    scene("night", [], area=porch)
    panel_device = house.device("Porch panel", area=porch)
    house.entity(
        "scene.welcome", panel_device, platform="homeassistant", name="Welcome", friendly_name="Porch panel Welcome",
        state="unknown",
    )  # fmt: skip
    scene("spare_time", ["light.spare"], area=study)
    scene("attic", area=house.area("Loft"))
    scene("nowhere")
    scene("concealed", ["light.desk"], hidden=True)
    scene("disabled", ["light.desk"], disabled=True)
    scene("gone", ["light.desk"], restored=True)
    house.entity("scene.quiet", platform="homeassistant", area=study, state=None)
    hass.states.async_set("scene.yaml", "unknown", {"friendly_name": "Yaml", "entity_id": ["light.desk"]})

    for mode in ("holiday", "away", "guests"):
        er.async_get(hass).async_get_or_create("switch", "tars", mode, suggested_object_id=f"tars_{mode}")

    settings = world.settings
    settings["floors"] = [{"id": "ground", "name": "Downstairs"}]
    settings["rooms"] = [
        {
            "id": lounge,
            "name": "Lounge",
            "icon": "mdi:sofa",
            "floor": "ground",
            "groups": [
                {"id": "sofa", "name": "Sofa corner", "devices": [reader, arc, desk, spare]},
                {"id": "shelf", "name": "Shelf", "devices": [stowed]},
            ],
        },
        {"id": study, "name": "Study", "icon": "mdi:desk", "groups": []},
        {"id": porch, "name": "Porch", "icon": "mdi:door", "groups": []},
    ]
    settings["devices"] = {
        **{device: {"room": lounge} for device in (reader, arc, strip, kettle)},
        **{device: {"room": study} for device in (desk, motion, presence)},
        string: {"room": lounge, "lamp": True, "name": "Fairy lights"},
        spare: {},
        stowed: {"room": lounge, "hidden": True},
    }
    settings["house"]["modes"] = {"holiday": True, "away": True, "guests": True, "party": True}


@pytest_asyncio.fixture
async def world(hass: HomeAssistant, tars: Tars, settings: dict[str, Any]) -> World:
    made = World(hass, tars, Registry(hass))
    made.settings = settings
    build(hass, made)
    await made.save()
    await tars.store.async_set_place({"page": "rooms", "done": True})
    await hass.async_block_till_done()
    return made


@pytest_asyncio.fixture
async def admin(hass: HomeAssistant, tars: Tars) -> User:
    # the first person of a new Home Assistant is its owner, so there has to be one before the others
    return await hass.auth.async_create_user("Somebody", group_ids=[GROUP_ID_ADMIN])


async def person(hass: HomeAssistant, group: str = GROUP_ID_USER) -> User:
    return await hass.auth.async_create_user("Somebody", group_ids=[group])


async def only(hass: HomeAssistant, *entities: str, control: bool = True) -> User:
    """Somebody who may see these entities and nothing else."""
    user = await person(hass)
    allowed = {"read": True, "control": control}
    policy = {"entities": {"entity_ids": dict.fromkeys(entities, allowed)}}
    user.__dict__["permissions"] = PolicyPermissions(policy, user.perm_lookup)
    return user


def mains(document: dict[str, Any]) -> list[str]:
    return sorted(device["entities"]["main"] for device in document["devices"])


def rooms(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {room["name"]: room for room in document["rooms"]}


def scenes(document: dict[str, Any], room: str) -> list[tuple[str, str, str | None]]:
    return [(scene["id"], scene["name"], scene.get("part")) for scene in rooms(document)[room]["scenes"]]


def device(document: dict[str, Any], main: str) -> dict[str, Any]:
    return next(each for each in document["devices"] if each["entities"]["main"] == main)


# ---------------------------------------------------------------- the document


@pytest_asyncio.fixture
async def busy(hass: HomeAssistant, world: World) -> World:
    """Something of everything: modes, a hold, messages, colours, and a lamp that TARS switched on."""
    hass.services.async_register("light", "turn_on", lambda call: None)
    study = world.settings["rooms"][1]["id"]
    world.settings["features"]["motion"] = True
    world.settings["options"]["motion"]["rooms"] = [study]
    world.settings["features"]["timer"] = True
    world.settings["options"]["timer"]["devices"] = [world.ids["switch.kettle"]]
    await world.save()
    world.tars.others.functions["motion"] = lambda finding: True
    await world.tars.automatic.async_switch([world.ids["light.reader"]], True, "motion")
    await world.tars.hold.async_hold([study], "hour")
    await world.tars.messages.async_notify("quiet", "The cellar is damp", title="Cellar", tag="cellar")
    await world.tars.messages.async_notify("quiet", "The bin goes out")
    world.tars.memory.async_set(home.TONES, {world.settings["rooms"][0]["id"]: COLOURS})
    return world


async def test_everything_the_interface_needs(busy: World, admin: User) -> None:
    document = busy.of(admin)
    json.dumps(document)
    assert (document["name"], document["language"], document["started"], document["admin"]) == (
        busy.hass.config.location_name, "en", True, True,
    )  # fmt: skip
    assert document["floors"] == [{"id": "ground", "name": "Downstairs"}]
    assert [room["name"] for room in document["rooms"]] == ["Lounge", "Study", "Porch"]
    assert mains(document) == [
        "binary_sensor.door", "binary_sensor.radar", "light.arc", "light.desk", "light.reader", "light.spare",
        "light.strip", "switch.kettle", "switch.string",
    ]  # fmt: skip

    lounge, study, porch = (rooms(document)[name] for name in ("Lounge", "Study", "Porch"))
    assert lounge["floor"] == "ground" and "floor" not in study
    assert lounge["groups"] == [
        {"id": "sofa", "name": "Sofa corner", "devices": [busy.ids["light.reader"], busy.ids["light.arc"]]}
    ]
    assert (lounge["automatic"], study["automatic"], porch["automatic"]) == (False, True, False)
    assert datetime.fromisoformat(study["hold"]).hour == 13 and "hold" not in lounge
    assert (lounge["tones"], study["tones"]) == (COLOURS, [])

    fairy = device(document, "switch.string")
    assert (fairy["name"], fairy["kind"], fairy["light"]) == ("Fairy lights", "plug", True)
    assert fairy["entities"]["power"] == "sensor.string_power"
    assert (device(document, "switch.kettle")["light"], device(document, "switch.kettle")["timer"]) == (False, True)
    assert "timer" not in fairy
    assert "room" not in device(document, "light.spare")
    assert device(document, "light.reader")["can"] == "color"
    strip = device(document, "light.strip")
    assert (strip["can"], strip["segments"]) == ("gradient", ["light.strip_a", "light.strip_b"])
    assert set(device(document, "binary_sensor.door")["entities"]) == {"main", "lux", "battery"}
    assert set(device(document, "binary_sensor.radar")["entities"]) == {"main", "occupancy", "temperature", "humidity"}

    # party is chosen too, but it has no switch
    assert document["modes"] == {
        mode: {"entity": f"switch.tars_{mode}", "on": False} for mode in ("holiday", "away", "guests")
    }
    assert document["light"] == {"level": 100, "kelvin": 3500}
    why = document["why"][busy.ids["light.reader"]]
    assert (list(document["why"]), why["reason"], why["on"]) == ([busy.ids["light.reader"]], "motion", True)
    assert [(m["level"], m["title"], m["message"]) for m in document["messages"]] == [
        ("quiet", None, "The bin goes out"),
        ("quiet", "Cellar", "The cellar is damp"),
    ]


async def test_the_day_and_what_comes_within_one(world: World, admin: User) -> None:
    day = world.of(admin)["day"]
    assert (day["phase"], day["off"]) == ("day", False)
    assert [next_one["phase"] for next_one in day["next"]] == [
        "evening", "winddown", "night", "early", "waking", "active",
    ]  # fmt: skip
    assert [next_one["at"][:16] for next_one in day["next"]][::5] == ["2026-06-10T18:00", "2026-06-11T07:00"]


async def test_away_has_no_light(world: World, admin: User) -> None:
    await world.tars.mode.async_set("away", True)
    document = world.of(admin)
    assert document["light"] is None
    assert document["modes"]["away"]["on"] is True


async def test_automatic_needs_something_that_switches_and_a_room_that_wants_it(world: World, admin: User) -> None:
    lounge, study = (room["id"] for room in world.settings["rooms"][:2])
    world.settings["features"] |= {"motion": True, "wake": True}
    # nothing in the lounge notices anybody, so nothing happens there by itself
    world.settings["options"]["motion"]["rooms"] = [lounge]
    world.settings["options"]["wake"] = {"room": study, "lamps": []}
    await world.save()

    def automatic() -> list[bool]:
        return [room["automatic"] for room in world.of(admin)["rooms"]]

    assert automatic() == [False, False, False]
    world.settings["options"]["motion"]["rooms"] = [lounge, study]
    await world.save()
    assert automatic() == [False, True, False]
    world.settings["options"]["wake"] = {"room": study, "lamps": [world.ids["light.arc"]]}
    await world.save()
    assert automatic() == [True, True, False]
    world.settings["features"] |= {"motion": False, "wake": False}
    await world.save()
    assert automatic() == [False, False, False]


async def test_before_the_settings_and_without_tars(hass: HomeAssistant, tars: Tars, admin: User) -> None:
    empty = {
        "name": hass.config.location_name, "language": "en", "started": False, "admin": True, "zone": "Europe/Berlin", "unit": "°C", "floors": [],
        "rooms": [], "devices": [], "modes": {}, "day": None, "light": None, "why": {}, "messages": [], "timers": {},
        "wake": None, "evening": None, "blinds": {}, "air": {}, "band": None, "outside": None, "away": None, "guard": None, "moments": [], "roomModes": [], "guests": None, "offer": None, "picture": None,
    }  # fmt: skip
    assert home.home_of(tars, hass, admin) == empty
    assert home.home_of(None, hass, admin) == empty
    hass.config.language = "de-DE"
    assert home.home_of(None, hass, admin)["language"] == "de"


async def test_set_up_but_not_started(world: World, admin: User) -> None:
    await world.tars.store.async_set_place({"page": "features", "done": False})
    document = world.of(admin)
    assert document["started"] is False and document["rooms"] and document["devices"]


# ---------------------------------------------------------------- the same shape on both sides

SOURCES = "\n".join(
    (REPO / "frontend" / "src" / "core" / f"{name}.ts").read_text(encoding="utf-8")
    for name in ("home", "model", "tone", "extras")
)
PLAIN = re.sub(r"/\*.*?\*/|(?<![:\"])//[^\n]*", "", SOURCES, flags=re.S)


def split(text: str, mark: str) -> list[str]:
    """The parts of a TypeScript type between `mark`, without looking inside brackets."""
    parts, depth, part = [], 0, ""
    for char in text:
        depth += {"{": 1, "<": 1, "(": 1, "[": 1, "}": -1, ">": -1, ")": -1, "]": -1}.get(char, 0)
        if depth == 0 and char in mark:
            parts.append(part)
            part = ""
        else:
            part += char
    return [each.strip() for each in [*parts, part] if each.strip()]


def fields(body: str) -> dict[str, tuple[bool, str]]:
    """Name -> (may be missing, type)."""
    found = {}
    for part in split(body, ";\n"):
        name, _, kind = part.partition(":")
        found[name.strip().rstrip("?")] = (name.strip().endswith("?"), kind.strip())
    return found


def declared(name: str) -> str:
    """What stands behind a name: an interface, a type or the entries of a list of words."""
    if found := re.search(rf"export interface {name} \{{", PLAIN):
        depth, end = 1, found.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(PLAIN[end], 0)
            end += 1
        return "{" + PLAIN[found.end() : end - 1] + "}"
    if found := re.search(rf"export type {name} =(?=\s)", PLAIN):
        return split(PLAIN[found.end() :].split("\nexport ")[0], ";")[0]
    found = re.search(rf"export const {name} = \[([^\]]+)\]", PLAIN)
    assert found, f"unknown type: {name}"
    return found.group(1).replace(",", " |")


class Shape:
    """Holds a value against a TypeScript type, and remembers which fields were there."""

    def __init__(self) -> None:
        self.declared: set[str] = set()
        self.seen: set[str] = set()

    def fits(self, value: Any, kind: str, where: str) -> None:
        options = split(kind, "|")
        if len(options) > 1:
            failures = []
            for option in options:
                try:
                    return self.fits(value, option, where)
                except AssertionError as failure:
                    failures.append(str(failure))
            raise AssertionError(f"{where}: fits none of {kind}: {failures}")
        kind = options[0]
        if kind == "unknown":
            return
        if kind.endswith("[]"):
            assert isinstance(value, list), where
            for item in value:
                self.fits(item, kind[:-2], where)
        elif kind.startswith("{"):
            self.object(value, fields(kind[1:-1]), where)
        elif found := re.fullmatch(r"Partial<Record<(\w+), (.+)>>|Record<string, (.+)>", kind, re.S):
            assert isinstance(value, dict), where
            for key, item in value.items():
                if found.group(1):
                    self.fits(key, found.group(1), where)
                self.fits(item, found.group(2) or found.group(3), where)
        elif kind == "Place":
            assert re.search(r"export type Place = Tone & \{ used\?: number \}", PLAIN), "Place has changed"
            tone = "{ k: number; used?: number }" if "k" in value else "{ h: number; s: number; used?: number }"
            self.object(value, fields(tone[1:-1]), where)
        elif kind == "Goal":
            shade = "{ kelvin?: number; rgb?: [number, number, number] }"
            written = f"export type Goal = {{ off: true }} | ({{ day: number }} | {{ bri: number }}) & {shade};"
            assert written in PLAIN, "Goal has changed"
            if value != {"off": True}:
                level = "day" if "day" in value else "bri"
                assert len(value.get("rgb", [0, 0, 0])) == 3, where
                self.object(value, fields(f"{level}: number; kelvin?: number; rgb?: number[]"), where)
        elif found := re.fullmatch(r'Exclude<(\w+), "(\w+)">', kind):
            assert value != found.group(2), f"{where}: {value!r} is left out"
            self.fits(value, found.group(1), where)
        elif kind == "string":
            assert isinstance(value, str), where
        elif kind == "number":
            assert isinstance(value, int | float) and not isinstance(value, bool), where
        elif kind == "boolean":
            assert isinstance(value, bool), where
        elif kind == "null":
            assert value is None, where
        elif kind.startswith('"'):
            assert value == kind.strip('"'), f"{where}: {value!r} is not {kind}"
        else:
            name = found.group(1) if (found := re.fullmatch(r"\(typeof (\w+)\)\[number\]", kind)) else kind
            self.fits(value, declared(name), name if name[:4] == "Home" else where)

    def object(self, value: Any, wanted: dict[str, tuple[bool, str]], where: str) -> None:
        assert isinstance(value, dict), f"{where}: no object"
        assert set(value) <= set(wanted), f"{where}: unknown {set(value) - set(wanted)}"
        missing = {name for name, (optional, _) in wanted.items() if not optional} - set(value)
        assert not missing, f"{where}: without {missing}"
        for name, (_, kind) in wanted.items():
            self.declared.add(f"{where}.{name}")
            if name in value:
                self.seen.add(f"{where}.{name}")
                self.fits(value[name], kind, f"{where}.{name}")


def test_the_reader_of_the_types_finds_what_is_wrong() -> None:
    message = {"id": "a", "level": "quiet", "title": None, "message": "b", "at": "c"}
    Shape().fits(message, "HomeMessage", "HomeMessage")
    for wrong in (message | {"tag": "x"}, message | {"level": "loud"}, message | {"title": 1}, {"id": "a"}):
        with pytest.raises(AssertionError):
            Shape().fits(wrong, "HomeMessage", "HomeMessage")


async def test_both_sides_know_the_same_home(hass: HomeAssistant, busy: World, admin: User) -> None:
    shape = Shape()
    # what moved while the cameras are on
    busy.settings["features"]["camera"] = True
    # the one picture that is told where the sun is
    busy.settings["look"] = {"picture": "arc", "animals": True}
    # a blind with a lock for its switch at the wall, and TARS knows how long it takes
    shade = busy.registry.device("Shade")
    blind = busy.registry.entity("cover.shade", shade, device_class="blind", state="open", current_position=100).id
    busy.registry.entity("switch.shade_lock", shade, name="Child lock", translation_key="child_lock", state="off")
    busy.settings["devices"][blind] = {"room": busy.settings["rooms"][0]["id"]}
    busy.tars.memory.async_set("blinds", {blind: [21.5]})
    await busy.tars.store.async_save(busy.settings, busy.tars.store.revision)
    await busy.tars.messages.async_notify("quiet", "12:00.", title="Movement: Hallway", photo=("a report", None))
    # a room that is left alone while something is on, and a message of an automation
    busy.tars.hold.keep("test", {busy.settings["rooms"][0]["id"]: ("Television", None)})
    await busy.tars.messages.async_notify("quiet", "Bins", url="/tars", own=[{"id": "out", "title": "Is outside"}])
    shape.fits(busy.of(admin), "Home", "Home")
    # a scene that somebody has saved, across rooms, and others that are only among all of them
    here = busy.settings["rooms"][0]["id"]
    for lamp in ("light.reader", "light.desk"):
        hass.states.async_set(lamp, "on", {"supported_color_modes": ["xy"], "color_mode": "xy", "brightness": 90})
    others = [room["id"] for room in busy.settings["rooms"]]
    assert await busy.tars.scenes.async_save(here, "Ours", others, lambda _: True)
    saved = next(iter(busy.tars.scenes.saved))
    er.async_get(hass).async_get_or_create("scene", "tars", f"scene/{saved}", suggested_object_id="ours")
    hass.states.async_set("scene.ours", "unknown", {"friendly_name": "TARS Ours"})
    corner = er.async_get(hass).async_get("scene.cosy").device_id
    entry = er.async_get(hass).async_get_or_create("scene", "hue", "again", suggested_object_id="cosy_2")
    er.async_get(hass).async_update_entity(entry.entity_id, device_id=corner)
    hass.states.async_set("scene.cosy_2", "unknown", {"friendly_name": "Corner Cosy"})
    tiles = home.scenes_of(hass, busy.settings, async_inventory(hass), busy.tars.scenes.saved)[here]
    await busy.tars.scenes.async_sort(here, tiles, ["scene.pair"], ["scene.bright"])
    shape.fits(busy.of(admin), "Home", "Home")
    # the night has begun before its time
    assert busy.tars.day.turn("night")
    shape.fits(busy.of(admin), "Home", "Home")
    # every field, also every one that may be missing, is there at least once
    assert shape.declared - shape.seen == set()


# ---------------------------------------------------------------- the picture


async def test_the_picture_and_what_it_knows_of_the_sky(hass: HomeAssistant, world: World, admin: User) -> None:
    hass.states.async_set("weather.home", "snowy", {"supported_features": 0, "temperature": -2})
    world.settings["look"] = {"picture": "none", "animals": True}
    await world.save()
    assert world.of(admin)["picture"] is None

    world.settings["look"] = {"picture": "sea", "animals": False}
    await world.save()
    assert world.of(admin)["picture"] == {"is": "sea", "animals": False, "sky": "day", "snow": "now", "sun": None}

    # only the arc is told where the sun is, and it shows no land that snow could fall on
    world.settings["look"] = {"picture": "arc", "animals": True}
    await world.save()
    picture = world.of(admin)["picture"]
    assert (picture["snow"], picture["sun"]["up"]) == (None, True)
    assert picture["sun"] == world.tars.sky.sun


async def test_snow_is_only_told_to_who_may_see_the_weather(hass: HomeAssistant, world: World, admin: User) -> None:
    hass.states.async_set("weather.home", "snowy", {"supported_features": 0})
    world.settings["look"] = {"picture": "forest", "animals": True}
    await world.save()
    without = world.of(await only(hass, "light.reader"))["picture"]
    assert (without["is"], without["snow"]) == ("forest", None)
    assert world.of(await only(hass, "light.reader", "weather.home"))["picture"]["snow"] == "now"


async def test_pages_hear_when_the_sky_changes(hass: HomeAssistant, clock: Clock, world: World, admin: User) -> None:
    hass.states.async_set("weather.home", "cloudy", {"supported_features": 0})
    world.settings["look"] = {"picture": "dunes", "animals": True}
    await world.save()
    page = await listening(hass, clock, admin)
    assert page.events[-1]["picture"]["snow"] is None
    hass.states.async_set("weather.home", "snowy-rainy", {"supported_features": 0})
    await clock.on(seconds=1)
    assert page.events[-1]["picture"]["snow"] == "now"
    # and in the evening it gets dark without anything else happening
    await clock.to(clock.now.replace(hour=23, minute=30))
    assert page.events[-1]["picture"]["sky"] == "dark"


# ---------------------------------------------------------------- scenes


async def test_every_scene_finds_its_room(world: World, admin: User) -> None:
    document = world.of(admin)
    assert scenes(document, "Lounge") == [
        ("scene.across", "Across", None),  # as many lamps here as in the study, and this room comes first
        ("scene.bright", "Bright", None),  # a zone with every lamp of the room is the room
        ("scene.mixed", "Mixed", None),
        ("scene.pair", "Pair", None),
        ("scene.cosy", "Cosy", "Corner"),
    ]
    assert scenes(document, "Study") == [
        ("scene.reading", "Reading", None),
        ("scene.relax", "Relax", None),
        ("scene.spare_time", "Spare_Time", None),  # its lamp has no room, so the area of the scene decides
        ("scene.yaml", "Yaml", None),
    ]
    assert scenes(document, "Porch") == [("scene.night", "Night", None), ("scene.welcome", "Welcome", None)]
    said = json.dumps(document)
    study = world.settings["rooms"][1]["id"]
    also = {scene["id"]: scene.get("also") for scene in rooms(document)["Lounge"]["scenes"]}
    assert also["scene.across"] == also["scene.mixed"] == [study] and also["scene.bright"] is None
    for left_out in ("attic", "nowhere", "concealed", "disabled", "gone", "quiet"):
        assert f"scene.{left_out}" not in said, left_out


async def test_what_tars_has_made_itself_is_no_scene_of_a_room(hass: HomeAssistant, world: World, admin: User) -> None:
    """A light moment is shown as what it is, and the scenes TARS keeps on a Hue Bridge are nobody's."""
    registry, lounge = er.async_get(hass), world.settings["rooms"][0]["id"]
    for platform, unique, name in (("tars", "film", "tars_film"), ("hue", "kept", "tars_kept"), ("hue", "own", "one")):
        entry = registry.async_get_or_create("scene", platform, unique, suggested_object_id=name)
        registry.async_update_entity(entry.entity_id, area_id=lounge)
        hass.states.async_set(entry.entity_id, "unknown", {"friendly_name": name})
    hass.data.setdefault(OWN, set()).add("kept")
    shown = [scene for scene, _, _ in scenes(world.of(admin), "Lounge")]
    assert "scene.one" in shown and not {"scene.tars_film", "scene.tars_kept"} & set(shown)


async def test_a_zone_covers_the_room_without_its_hidden_lamps(world: World, admin: User) -> None:
    world.settings["devices"][world.ids["light.stowed"]].pop("hidden")
    await world.save()
    assert ("scene.bright", "Bright", "Everywhere") in scenes(world.of(admin), "Lounge")


# ---------------------------------------------------------------- who may see what


async def test_everybody_may_see_the_home(hass: HomeAssistant, busy: World, admin: User) -> None:
    for group in (GROUP_ID_USER, GROUP_ID_READ_ONLY):
        document = busy.of(await person(hass, group))
        # the question about the start page is only for those who may answer it, and so is beginning the night
        seen = busy.of(admin)
        assert seen["day"].pop("may") == "night"
        assert document == seen | {"admin": False, "offer": None}


async def test_a_proposal_waits_for_administrators_only(hass: HomeAssistant, busy: World, admin: User) -> None:
    assert busy.tars.ai.propose({"tars": 1, "say": "Secretword", "quiet": {"from": "21:00"}}, "copy")[0] == []
    # before the question about the start page, and without what is in it
    assert busy.of(admin)["offer"] == "proposal"
    assert "Secretword" not in json.dumps(busy.of(admin))
    assert busy.of(await person(hass, GROUP_ID_USER))["offer"] is None
    busy.tars.ai.decline()
    assert busy.of(admin)["offer"] != "proposal"


async def test_somebody_without_rights_sees_no_device(hass: HomeAssistant, busy: World, admin: User) -> None:
    document = busy.of(await only(hass))
    assert (document["devices"], document["modes"], document["why"], document["messages"]) == ([], {}, {}, [])
    assert all(not room["scenes"] and not room["groups"] for room in document["rooms"])
    said = json.dumps(document)
    for entity_id, unique in busy.ids.items():
        assert entity_id not in said and unique not in said


async def test_one_lamp_and_nothing_about_the_others(hass: HomeAssistant, busy: World, admin: User) -> None:
    document = busy.of(await only(hass, "light.reader"))
    assert mains(document) == ["light.reader"]
    reader = busy.ids["light.reader"]
    assert rooms(document)["Lounge"]["groups"] == [{"id": "sofa", "name": "Sofa corner", "devices": [reader]}]
    assert list(document["why"]) == [reader]
    assert document["messages"]  # they may see one device of the home
    said = json.dumps(document)
    for entity_id, unique in busy.ids.items():
        if entity_id != "light.reader":
            assert entity_id not in said and unique not in said, entity_id
    for other in ("scene.", "switch.", "sensor.", "Fairy", "Kettle", "Desk", "Strip", "Radar", "Door"):
        assert other not in said, other


async def test_scenes_need_the_right_to_the_scene_and_to_one_of_its_lamps(
    hass: HomeAssistant, busy: World, admin: User
) -> None:
    user = await only(hass, "light.reader", "scene.cosy", "scene.relax", "scene.night")
    document = busy.of(user)
    # relax only switches the desk lamp, which this person may not see. Night switches no lamp at all.
    assert [s["id"] for room in document["rooms"] for s in room["scenes"]] == ["scene.cosy", "scene.night"]


async def test_values_and_segments_somebody_may_not_read_are_left_out(
    hass: HomeAssistant, world: World, admin: User
) -> None:
    document = world.of(await only(hass, "light.strip", "light.strip_b", "binary_sensor.door"))
    assert device(document, "light.strip")["segments"] == ["light.strip_b"]
    assert device(document, "binary_sensor.door")["entities"] == {"main": "binary_sensor.door"}


# ---------------------------------------------------------------- listening


async def listening(hass: HomeAssistant, clock: Clock, user: User) -> Panel:
    page = Panel(hass, user)
    assert await page.ask(HOME) is None
    await clock.on(seconds=1)
    return page


async def test_it_is_told_at_once_and_then_at_most_every_quarter_second(
    hass: HomeAssistant, clock: Clock, world: World, admin: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    # ten times as long as at home, so that a slow computer doesn't use it up by itself
    monkeypatch.setattr(home, "PAUSE", 2.5)
    page = Panel(hass, admin)
    await page.ask(HOME)
    assert [event["messages"] for event in page.events] == [[]]
    for number in range(5):
        await world.tars.messages.async_notify("quiet", f"Note {number}")
    await clock.on(seconds=1)
    assert len(page.events) == 1
    await clock.on(seconds=2)
    assert len(page.events) == 2 and len(page.events[-1]["messages"]) == 5
    await world.tars.messages.async_notify("quiet", "Another")
    await clock.on(seconds=1)
    assert len(page.events) == 2
    await clock.on(seconds=2)
    assert len(page.events) == 3
    # after a quiet time there is nothing to wait for
    await clock.on(seconds=5)
    await world.tars.messages.async_notify("quiet", "Much later")
    await clock.on(seconds=0.02)
    assert len(page.events) == 4


async def test_only_what_really_changed_is_told(hass: HomeAssistant, clock: Clock, world: World, admin: User) -> None:
    everything = await listening(hass, clock, admin)
    one = await listening(hass, clock, await only(hass, "light.reader"))
    world.tars.automatic.async_tell()
    world.tars.hold.async_tell()
    await clock.on(seconds=1)
    assert (len(everything.events), len(one.events)) == (1, 1)
    world.settings["devices"][world.ids["light.desk"]]["name"] = "Bureau"
    await world.save()
    await clock.on(seconds=1)
    assert (len(everything.events), len(one.events)) == (2, 1)


async def test_the_home_is_read_once_for_all_pages(
    hass: HomeAssistant, clock: Clock, world: World, admin: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks: list[int] = []

    def counted(_hass: HomeAssistant) -> dict[str, Any]:
        looks.append(1)
        return async_inventory(_hass)

    monkeypatch.setattr(home, "async_inventory", counted)
    pages = [await listening(hass, clock, admin) for _ in range(10)]
    assert len(looks) == 1
    # a lamp that goes on and news from TARS change nothing about what there is
    old = hass.states.get("light.reader")
    hass.states.async_set("light.reader", "on", {**old.attributes, "brightness": 200})
    await world.tars.messages.async_notify("quiet", "A note")
    await clock.on(seconds=1)
    assert len(looks) == 1
    assert all(len(page.events) == 2 for page in pages)
    hass.states.async_set("scene.later", "unknown", {"friendly_name": "Later", "entity_id": ["light.desk"]})
    await clock.on(seconds=1)
    assert len(looks) == 2
    assert all("scene.later" in json.dumps(page.events[-1]) for page in pages)


async def test_it_hears_about_scenes_lamps_and_renames(
    hass: HomeAssistant, clock: Clock, world: World, admin: User
) -> None:
    page = await listening(hass, clock, admin)

    async def news() -> dict[str, Any]:
        await clock.on(seconds=1)
        return page.events[-1]

    hass.states.async_set("scene.later", "unknown", {"friendly_name": "Later", "entity_id": ["light.desk"]})
    assert "scene.later" in [s["id"] for s in rooms(await news())["Study"]["scenes"]]
    hass.states.async_remove("scene.later")
    assert "scene.later" not in json.dumps(await news())

    registry = er.async_get(hass)
    registry.async_update_entity("switch.tars_guests", new_entity_id="switch.visitors")
    assert (await news())["modes"]["guests"] == {"entity": "switch.visitors", "on": False}
    await world.tars.mode.async_set("guests", True)
    assert (await news())["modes"]["guests"]["on"] is True

    hass.states.async_remove("light.desk")
    registry.async_update_entity("light.desk", new_entity_id="light.bureau")
    assert "light.bureau" in mains(await news())

    registry.async_update_entity("light.bureau", disabled_by=er.RegistryEntryDisabler.USER)
    assert "light.bureau" not in mains(await news())


async def test_the_page_stays_while_tars_is_reloaded(
    hass: HomeAssistant, clock: Clock, world: World, admin: User
) -> None:
    page = await listening(hass, clock, admin)
    watch = hass.data[home.DATA]
    watch.follow(None)
    await clock.on(seconds=1)
    assert (page.events[-1]["started"], page.events[-1]["rooms"], page.events[-1]["devices"]) == (False, [], [])
    told = len(page.events)
    await world.tars.messages.async_notify("quiet", "Nobody is listening to this one")
    await clock.on(seconds=1)
    assert len(page.events) == told

    again = await Tars.async_create(hass)
    await again.async_start()
    watch.follow(again)
    await clock.on(seconds=1)
    assert page.events[-1]["started"] and page.events[-1]["devices"]
    await again.messages.async_notify("quiet", "Back again")
    await clock.on(seconds=1)
    assert page.events[-1]["messages"][0]["message"] == "Back again"
    watch.follow(None)
    await again.async_stop()


async def test_somebody_who_listens_before_tars_runs(
    hass: HomeAssistant, clock: Clock, world: World, admin: User
) -> None:
    watch = hass.data[home.DATA]
    watch.follow(None)
    page = await listening(hass, clock, admin)
    assert [event["started"] for event in page.events] == [False]
    watch.follow(world.tars)
    await clock.on(seconds=1)
    assert [event["started"] for event in page.events] == [False, True]


async def test_leaving_leaves_nothing_behind(hass: HomeAssistant, clock: Clock, world: World, admin: User) -> None:
    watch = hass.data[home.DATA]
    layers = (*world.tars.layers, world.tars.store, world.tars.others)

    def listeners() -> tuple[dict[str, int], list[int]]:
        on_the_bus = hass.bus.async_listeners()
        on_the_bus.pop("homeassistant_final_write", None)  # a store that still has something to write
        return on_the_bus, [len(each._listeners) for each in layers]

    before = listeners()
    first, second = await listening(hass, clock, admin), await listening(hass, clock, admin)
    assert listeners() != before
    first.connection.async_handle_close()
    await world.tars.messages.async_notify("quiet", "A note")
    await clock.on(seconds=1)
    assert (len(first.events), len(second.events)) == (1, 2)
    second.connection.async_handle_close()
    assert listeners() == before
    assert watch._timer is None and watch._inventory is None
    await world.tars.messages.async_notify("quiet", "Another")
    await clock.on(seconds=1)
    assert len(second.events) == 2


# ---------------------------------------------------------------- the two other commands


async def test_the_colours_of_a_room(hass: HomeAssistant, clock: Clock, world: World, admin: User) -> None:
    lounge, study, porch = (room["id"] for room in world.settings["rooms"])
    page = await listening(hass, clock, await person(hass))
    assert await page.ask(TONES, room=lounge, tones=COLOURS) is None
    await clock.on(seconds=1)
    assert rooms(page.events[-1])["Lounge"]["tones"] == COLOURS
    assert await page.ask(TONES, room="nowhere", tones=COLOURS) == "not_found"
    assert await page.ask(TONES, room=porch, tones=COLOURS) == "unauthorized"  # no lamp there

    # a room that is gone is forgotten at the next time
    assert await page.ask(TONES, room=study, tones=[]) is None
    assert set(world.tars.memory.get(home.TONES)) == {lounge, study}
    del world.settings["rooms"][1]
    world.settings["devices"] = {k: v for k, v in world.settings["devices"].items() if v.get("room") != study}
    await world.save()
    assert await page.ask(TONES, room=lounge, tones=COLOURS[:1]) is None
    assert world.tars.memory.get(home.TONES) == {lounge: COLOURS[:1]}


async def test_colours_need_a_lamp_of_the_room(hass: HomeAssistant, world: World, admin: User) -> None:
    lounge, study = (room["id"] for room in world.settings["rooms"][:2])
    for user in (
        await person(hass, GROUP_ID_READ_ONLY),
        await only(hass),
        await only(hass, "light.desk"),
        await only(hass, "light.reader", control=False),
        await only(hass, "switch.kettle"),  # in the room, but no lamp
    ):
        page = Panel(hass, user)
        assert await page.ask(TONES, room=lounge, tones=COLOURS) == "unauthorized"
    assert world.tars.memory.get(home.TONES) is None
    page = Panel(hass, await only(hass, "light.desk"))
    assert await page.ask(TONES, room=study, tones=COLOURS) is None


@pytest.mark.parametrize(
    "tones",
    [
        [{"k": 2700}] * 9, [{"k": 900}], [{"k": 13000}], [{"k": "2700"}], [{"k": True}], [{"h": 361, "s": 1}],
        [{"h": 1, "s": -1}], [{"h": 1}], [{"k": 2700, "h": 1}], [{"k": 2700, "used": -1}],
        [{"k": 2700, "used": 1.5}], [{"k": 2700, "used": True}], [{"k": 2700, "used": 2**64}], [{}], [1],
        [{"k": float("nan")}], {"k": 2700},
    ],
)  # fmt: skip
async def test_only_colours_are_remembered(hass: HomeAssistant, world: World, admin: User, tones: Any) -> None:
    lounge = world.settings["rooms"][0]["id"]
    assert await Panel(hass, admin).ask(TONES, room=lounge, tones=tones) == "invalid_format"
    assert world.tars.memory.get(home.TONES) is None


async def test_dismissing_a_message(hass: HomeAssistant, clock: Clock, world: World, admin: User) -> None:
    await world.tars.messages.async_notify("quiet", "A note")
    kept = world.tars.messages.items[0]["id"]
    for user in (await person(hass, GROUP_ID_READ_ONLY), await only(hass), await only(hass, "light.stowed")):
        assert await Panel(hass, user).ask(DISMISS, message_id=kept) == "unauthorized"
    assert [item["id"] for item in world.tars.messages.items] == [kept]
    page = await listening(hass, clock, await only(hass, "binary_sensor.door"))
    assert await page.ask(DISMISS, message_id="unknown") is None
    assert await page.ask(DISMISS, message_id=kept) is None
    await clock.on(seconds=1)
    assert world.tars.messages.items == [] and page.events[-1]["messages"] == []


async def test_without_tars_the_commands_say_so(hass: HomeAssistant, world: World, admin: User) -> None:
    hass.data[home.DATA].follow(None)
    page = Panel(hass, admin)
    lounge = world.settings["rooms"][0]["id"]
    assert await page.ask(TONES, room=lounge, tones=[]) == "home_assistant_error"
    assert await page.ask(DISMISS, message_id="a") == "home_assistant_error"


async def test_the_commands_need_no_administrator(hass: HomeAssistant, world: World, admin: User) -> None:
    visitor = await signed_in(hass, GROUP_ID_READ_ONLY)
    assert await visitor.ask(HOME) is None
    assert await visitor.ask("tars/get") == "unauthorized"


# ---------------------------------------------------------------- the actions


async def act(hass: HomeAssistant, service: str, user: User | str | None, **data: Any) -> None:
    context = Context(user_id=user.id if isinstance(user, User) else user)
    await hass.services.async_call("tars", service, data, blocking=True, context=context)


async def test_holding_a_room_needs_a_lamp_in_it(hass: HomeAssistant, world: World, admin: User) -> None:
    lounge, study = (room["id"] for room in world.settings["rooms"][:2])
    desk = await only(hass, "light.desk")
    for user in (await person(hass, GROUP_ID_READ_ONLY), await only(hass), await only(hass, "light.reader")):
        with pytest.raises(Unauthorized):
            await act(hass, "hold", user, room="Study")
    with pytest.raises(Unauthorized):
        await act(hass, "hold", desk, room=["Study", "Lounge"])
    with pytest.raises(Unauthorized):
        await act(hass, "hold", desk, room="Porch")  # no lamp there
    assert not world.tars.hold.holds
    await act(hass, "hold", desk, room="Study")
    await act(hass, "hold", await person(hass), room="Lounge")
    await act(hass, "hold", admin, room="Porch")
    await act(hass, "hold", None, room="Porch")
    assert set(world.tars.hold.holds) == {lounge, study, world.settings["rooms"][2]["id"]}


async def test_releasing_needs_the_same(hass: HomeAssistant, world: World, admin: User) -> None:
    lounge, study, porch = (room["id"] for room in world.settings["rooms"])
    desk, both = await only(hass, "light.desk"), await only(hass, "light.desk", "light.arc")
    await act(hass, "hold", None, room=["Lounge", "Study"])
    for data in ({"room": "Lounge"}, {"room": ["Study", "Lounge"]}, {}):
        with pytest.raises(Unauthorized):
            await act(hass, "release", desk, **data)
    assert set(world.tars.hold.holds) == {lounge, study}
    await act(hass, "release", desk, room="Study")
    assert set(world.tars.hold.holds) == {lounge}
    await act(hass, "release", both)  # a lamp in every room that has lamps
    assert not world.tars.hold.holds

    await act(hass, "hold", None, room="Porch")  # no lamp there, an automation holds it
    with pytest.raises(Unauthorized):
        await act(hass, "release", both)
    assert set(world.tars.hold.holds) == {porch}
    await act(hass, "release", admin)
    assert not world.tars.hold.holds


async def test_messages_come_from_automations_and_whoever_may_switch_something(
    hass: HomeAssistant, world: World, admin: User
) -> None:
    for user in (await person(hass, GROUP_ID_READ_ONLY), await only(hass), await only(hass, "light.stowed")):
        with pytest.raises(Unauthorized):
            await act(hass, "notify", user, level="quiet", message="Not this one")
    assert not world.tars.messages.items
    # a script that is started from a dashboard acts in the name of the person
    await act(hass, "notify", await person(hass), level="quiet", message="From a person")
    await act(hass, "notify", None, level="quiet", message="From an automation")
    assert [item["message"] for item in world.tars.messages.items] == ["From an automation", "From a person"]


@pytest.mark.parametrize("service", ["hold", "release", "notify"])
async def test_somebody_unknown_does_nothing(hass: HomeAssistant, world: World, admin: User, service: str) -> None:
    data = {"level": "quiet", "message": "x"} if service == "notify" else {"room": "Study"}
    with pytest.raises(UnknownUser):
        await act(hass, service, "0" * 32, **data)


# ---------------------------------------------------------------- strips


def test_the_segments_of_a_hue_strip_in_their_order(hass: HomeAssistant) -> None:
    house = Registry(hass)
    strip = house.device("Strip", domain="hue")
    house.light("strip", strip, platform="hue", unique_id="abc", modes=["xy"])
    for number in (10, 2, 3, 1):
        house.entity(
            f"light.part_{number}", strip, platform="hue", unique_id=f"abc_segment_{number}",
            translation_key="gradient_segment", disabled=number == 3, hidden=number == 2,
            supported_color_modes=["xy"],
        )  # fmt: skip
    found = house.read()["devices"]
    assert [each["entities"]["main"] for each in found] == ["light.strip"]
    assert found[0]["segments"] == ["light.part_1", "light.part_2", "light.part_10"]


def test_only_strips_with_colours_have_segments(hass: HomeAssistant) -> None:
    house = Registry(hass)
    white = house.device("White strip")
    house.light("strip", white, group_entities=["light.strip_a"])
    house.light("strip_a", white, name="Segment 1")
    house.light("plain", house.device("Plain"), modes=["rgb"])
    assert not [each for each in house.read()["devices"] if "segments" in each]


# ---------------------------------------------------------------- the sidebar


class Entry:
    disabled_by = None
    runtime_data: Tars

    def __init__(self) -> None:
        self.on_unload: list[Any] = []

    def async_on_unload(self, callback: Any) -> None:
        self.on_unload.append(callback)


async def test_two_entries_in_the_sidebar(
    hass: HomeAssistant, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(panel, "async_serve", AsyncMock(return_value="/tars_files/tars.js?1"))
    monkeypatch.setattr(hass.config_entries, "async_forward_entry_setups", AsyncMock())
    monkeypatch.setattr(hass.config_entries, "async_unload_platforms", AsyncMock(return_value=True))
    assert await integration.async_setup(hass, {})
    assert {HOME, TONES, DISMISS} <= set(hass.data["websocket_api"])
    entry = Entry()
    assert await integration.async_setup_entry(hass, entry)
    tars, panels = entry.runtime_data, hass.data[DATA_PANELS]

    def about(path: str) -> tuple[str, str, str, bool]:
        each = panels[path]
        return (each.config["_panel_custom"]["name"], each.sidebar_title, each.sidebar_icon, each.require_admin)

    assert set(panels) == {"tars-settings"}
    assert about("tars-settings") == ("tars-panel", "Set up TARS", "mdi:home-lightbulb-outline", True)
    await tars.store.async_save(settings, 0)
    await tars.store.async_set_place({"page": "features", "done": False})
    assert set(panels) == {"tars-settings"}

    # the start: the entry for everybody appears, and the open page keeps its own
    await tars.store.async_set_place({"page": "done", "done": True})
    settings_entry = panels["tars-settings"]
    assert about("tars") == ("tars-app", "TARS", "mdi:home-lightbulb-outline", False)
    assert panels["tars-settings"] is settings_entry and settings_entry.sidebar_title == "Set up TARS"
    home_entry = panels["tars"]
    await tars.store.async_set_place({"page": "rooms", "done": True})
    assert about("tars-settings") == ("tars-panel", "TARS settings", "mdi:home-edit-outline", True)
    assert panels["tars"] is home_entry
    assert hass.data[home.DATA].tars is tars

    assert await integration.async_unload_entry(hass, entry)
    assert not panels
    for stop in reversed(entry.on_unload):  # the order of Home Assistant
        if (waiting := stop()) is not None:
            await waiting
    assert hass.data[home.DATA].tars is None


def test_the_reminder_leads_to_the_settings() -> None:
    assert all("(/tars-settings)" in message for _, message in panel.REMINDER.values())


# ---------------------------------------------------------------- the air outside


def report(hass: HomeAssistant, key: str = "home", **attributes: Any) -> None:
    hass.states.async_set(f"weather.{key}", "cloudy" if attributes else "unavailable", attributes)


async def test_outside_is_the_weather_report(hass: HomeAssistant, world: World, admin: User) -> None:
    assert world.of(admin)["outside"] is None
    report(hass, "broken")
    report(hass, "home", temperature=4.2, humidity=81)
    expected = {"temperature": "weather.home@temperature", "humidity": "weather.home@humidity"}
    assert world.of(admin)["outside"] == expected
    # nobody is told where something is that they may not see
    assert world.of(await only(hass, "light.arc"))["outside"] is None
    assert world.of(await only(hass, "weather.home"))["outside"] == expected
    report(hass, "home")
    assert world.of(admin)["outside"]["temperature"] == "weather.broken@temperature"


async def test_a_thermometer_in_the_garden_knows_better(hass: HomeAssistant, world: World, admin: User) -> None:
    report(hass, temperature=4.2, humidity=81)
    study = world.settings["rooms"][1]
    study["icon"] = "mdi:flower-outline"
    await world.save()
    whole = {"temperature": "weather.home@temperature", "humidity": "weather.home@humidity"}
    garden = {"room": study["id"], "temperature": "sensor.radar_temperature", "humidity": "sensor.radar_humidity"}
    assert world.of(admin)["outside"] == garden | {"report": whole}
    Shape().fits(world.of(admin)["outside"], "HomeOutside", "HomeOutside")
    seen = await only(hass, "weather.home", "binary_sensor.radar", "sensor.radar_temperature")
    thermometer = {"room": study["id"], "temperature": "sensor.radar_temperature"}
    assert world.of(seen)["outside"] == thermometer | {"report": whole}
    # the report comes along only for who may see it
    unseen = await only(hass, "binary_sensor.radar", "sensor.radar_temperature")
    assert world.of(unseen)["outside"] == thermometer
    assert world.of(await only(hass, "weather.home"))["outside"] == whole


async def test_the_report_that_knows_both_is_taken(hass: HomeAssistant, world: World, admin: User) -> None:
    report(hass, "a", temperature=4.0)
    report(hass, "b", temperature=4.2, humidity=81)
    assert world.of(admin)["outside"]["humidity"] == "weather.b@humidity"
    report(hass, "b", humidity=81)
    assert world.of(admin)["outside"]["temperature"] == "weather.a@temperature"


async def test_pages_hear_of_a_new_weather_report(hass: HomeAssistant, world: World, admin: User) -> None:
    told: list[dict[str, Any]] = []
    leave = hass.data[home.DATA].join(admin, told.append)

    async def after(**attributes: Any) -> int:
        before = len(told)
        report(hass, **attributes)
        await hass.async_block_till_done()
        await asyncio.sleep(home.PAUSE + 0.05)
        return len(told) - before

    assert await after(temperature=4.2, humidity=81) == 1 and told[-1]["outside"]
    assert await after(temperature=4.3, humidity=80) == 0
    leave()


def test_a_report_that_gains_or_loses_a_value_is_looked_at_again() -> None:
    """Which report is taken depends on what it tells. Its values changing is no reason."""

    def looks(**attributes: Any) -> bool:
        old = State("weather.home", "cloudy", {"temperature": 4.2, "humidity": 81})
        new = State("weather.home", "cloudy", attributes)
        return home._new_weather({"entity_id": "weather.home", "old_state": old, "new_state": new})

    assert not looks(temperature=4.3, humidity=80)
    assert looks(temperature=4.3) and looks(humidity=80)


# ---------------------------------------------------------------- cameras


async def test_a_camera_is_only_told_to_those_who_may_watch(hass: HomeAssistant, world: World, admin: User) -> None:
    camera = world.registry.entity("camera.porch", world.registry.device("Peephole"), supported_features=2)
    world.settings["devices"][camera.id] = {"room": world.settings["rooms"][2]["id"]}
    await world.save()
    # who may is decided by cameras/who.py. Until it is asked, nobody hears of a camera
    assert "camera.porch" not in json.dumps(world.of(admin))
    found = async_inventory(hass)
    kinds = [shown["kind"] for shown in home._devices(world.tars.store.settings, found, admin)]
    assert kinds and "camera" not in kinds
    shown = home._devices(world.tars.store.settings, found, admin, watches=True)
    assert [each["name"] for each in shown if each["kind"] == "camera"] == ["Peephole"]
    # the rights of Home Assistant hold on top of that
    nobody = await only(hass, "light.reader")
    assert not [each for each in home._devices(world.tars.store.settings, found, nobody, watches=True) if each["kind"] == "camera"]
