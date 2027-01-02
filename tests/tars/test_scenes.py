"""The scenes of a room: where each belongs, what people save themselves, and the order they want."""

from __future__ import annotations

import copy
import json
from collections.abc import AsyncGenerator
from types import MappingProxyType, SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.color import color_hs_to_RGB
from test_home_commands import Living
from test_websocket import Panel

from custom_components.tars import home
from custom_components.tars.features.moments import Look, packed, unpacked
from custom_components.tars.scene_looks import colours
from custom_components.tars.scenes import FIRST, Places, Scenes, Tile, arrange

SORT, SAVE, CHANGE = (f"{home.HOME}/scenes/{what}" for what in ("sort", "save", "change"))


def tile(key: str, *more: str, own: bool = False, part: str | None = None) -> Tile:
    ids = [f"scene.{each}" for each in (key, *more)]
    return Tile(ids, [key, *more], key.capitalize(), {each: [] for each in ids}, [], part, key if own else None)


def named(places: tuple[list[Tile], list[Tile]]) -> tuple[list[str], list[str]]:
    return [each.keys[0] for each in places[0]], [each.keys[0] for each in places[1]]


# ---------------------------------------------------------------- where each stands


def test_without_an_order_it_goes_by_the_name() -> None:
    some = [tile("sea"), tile("art"), tile("bay", part="Corner"), tile("dot")]
    assert named(arrange(some, None)) == (["art", "dot", "sea", "bay"], [])
    many = [tile(f"s{number:02}") for number in range(FIRST + 3)]
    top, more = named(arrange(many, None))
    assert len(top) == FIRST and more == ["s08", "s09", "s10"]


def test_new_ones_move_nothing() -> None:
    places = Places(["sea", "art"], ["dot"])
    some = [tile("sea"), tile("art"), tile("dot"), tile("new"), tile("mine", own=True), tile("also")]
    assert named(arrange(some, places)) == (["sea", "art", "mine"], ["also", "new", "dot"])


def test_twins_are_one_and_stand_where_the_first_of_them_does() -> None:
    places = Places(["sea", "art2", "dot"], ["art"])
    top, more = arrange([tile("art", "art2"), tile("sea"), tile("dot")], places)
    assert named((top, more)) == (["sea", "art", "dot"], [])


# ---------------------------------------------------------------- a flat with scenes


class Flat(Living):
    """A living room that reaches into the kitchen, with scenes of Hue and the platform for those of TARS."""

    def hue(self, key: str, *names: tuple[str, str], kind: str = "room", lamps: tuple[str, ...]) -> None:
        """A Hue room or zone with these scenes: entity and name."""
        devices, registry = dr.async_get(self.hass), er.async_get(self.hass)
        device = devices.async_get_or_create(
            config_entry_id=self.record.entry_id, identifiers={("hue", key)}, name=key, entry_type=dr.DeviceEntryType.SERVICE
        )
        group = registry.async_get_or_create("light", "hue", f"g{key}", object_id_base=f"hue {key}")
        registry.async_update_entity(group.entity_id, device_id=device.id)
        members = [self.entity(lamp) for lamp in lamps]
        self.hass.states.async_set(
            group.entity_id, "off", {"is_hue_group": True, "hue_type": kind, "entity_id": members, "friendly_name": key}
        )
        for entity, name in names:
            entry = registry.async_get_or_create("scene", "hue", entity, suggested_object_id=entity)
            registry.async_update_entity(entry.entity_id, device_id=device.id)
            self.hass.states.async_set(entry.entity_id, "unknown", {"friendly_name": f"{key} {name}"})

    def scenes(self, room: str, page: Panel) -> list[dict[str, Any]]:
        document = self.of(page.connection.user)
        return next(each["scenes"] for each in document["rooms"] if each["id"] == room)

    def parts(self, room: str, page: Panel) -> tuple[list[str], list[str]]:
        """The names on the page of the room, and those under "more"."""
        found = self.scenes(room, page)
        return [s["name"] for s in found if not s.get("more")], [s["name"] for s in found if s.get("more")]

    @property
    def record(self) -> ConfigEntry:
        return next(iter(self.hass.config_entries._entries.values()))


@pytest_asyncio.fixture
async def flat(hass: HomeAssistant, settings: dict[str, Any]) -> AsyncGenerator[Flat]:
    made = Flat(hass, settings)
    await hass.auth.async_create_user("Owner", group_ids=[GROUP_ID_ADMIN])
    for name, room in (("sofa", "living_room"), ("shelf", "living_room"), ("pendant", "kitchen"), ("desk", "study")):
        made.lamp(name, room, effects=name == "shelf")
    made.settings["house"]["hold"] = "hour"
    entry = ConfigEntry(
        data={}, discovery_keys=MappingProxyType({}), domain="tars", minor_version=1, options={}, source=SOURCE_USER,
        subentries_data=None, title="TARS", unique_id=None, version=1,
    )  # fmt: skip
    entry._async_set_state(hass, ConfigEntryState.LOADED, None)
    hass.config_entries._entries[entry.entry_id] = entry  # no setup, only the record
    assert await async_setup_component(hass, "scene", {})
    await made.open("choreo")
    entry.runtime_data = made.tars
    hass.config.components.add("tars")
    assert await hass.data["scene"].async_setup_entry(entry)
    await hass.async_block_till_done()
    yield made
    hass.data[home.DATA].follow(None)
    await made.stop()


async def light(flat: Flat, name: str, level: int, **more: Any) -> None:
    await flat.set(name, "on", brightness=round(level * 2.55), **({"color_mode": "color_temp", "color_temp_kelvin": 2400} | more))


async def activate(hass: HomeAssistant, entity_id: str, context: Context | None = None) -> None:
    human = await hass.auth.async_create_user("Somebody", group_ids=[GROUP_ID_ADMIN])
    context = context or Context(user_id=human.id)
    await hass.services.async_call("scene", "turn_on", {"entity_id": entity_id}, blocking=True, context=context)
    await hass.async_block_till_done()


async def test_a_scene_across_rooms_belongs_where_most_of_its_lamps_are(hass: HomeAssistant, flat: Flat) -> None:
    flat.hue("Living", ("evening", "Evening"), ("film", "Film"), lamps=("sofa", "shelf", "pendant"))
    flat.hue("Table", ("dinner", "Dinner"), kind="zone", lamps=("pendant", "sofa"))
    page = await flat.person()
    shown = {scene["name"]: scene for scene in flat.scenes("living_room", page)}
    assert shown["Film"]["also"] == ["kitchen"] and "part" not in shown["Film"]
    # one lamp in each: the room that comes first in the settings
    assert shown["Dinner"]["also"] == ["kitchen"] and flat.scenes("kitchen", page) == []
    # a hidden lamp does not make a scene one of its room
    flat.settings["devices"][flat.ids["pendant"]]["hidden"] = True
    await flat.save()
    assert all("also" not in scene for scene in flat.scenes("living_room", page))


async def test_nobody_hears_of_a_room_they_know_nothing_of(hass: HomeAssistant, flat: Flat) -> None:
    flat.hue("Living", ("film", "Film"), lamps=("sofa", "shelf", "pendant"))
    page = await flat.person("scene.film", flat.entity("sofa"))
    assert flat.scenes("living_room", page) == [{"id": "scene.film", "name": "Film"}]
    assert "pendant" not in json.dumps(flat.of(page.connection.user))


async def test_scenes_of_one_name_are_one(hass: HomeAssistant, flat: Flat) -> None:
    flat.hue("Living", ("read", "Read"), ("read_2", "read"), ("film", "Film"), lamps=("sofa", "shelf"))
    flat.hue("Sofa", ("read_3", "Read"), kind="zone", lamps=("sofa",))
    page = await flat.person()
    shown = flat.scenes("living_room", page)
    assert [(s["name"], s.get("part"), s.get("twins")) for s in shown] == [
        ("Film", None, None), ("Read", None, ["scene.read_2"]), ("Read", "Sofa", None),
    ]  # fmt: skip
    # who may see only the second of them gets that one
    page = await flat.person("scene.read_2", flat.entity("sofa"))
    assert flat.scenes("living_room", page) == [{"id": "scene.read_2", "name": "Read"}]


async def test_two_zones_across_the_same_rooms_say_which_one(hass: HomeAssistant, flat: Flat) -> None:
    flat.hue("All", ("bright", "Bright"), kind="zone", lamps=("sofa", "shelf", "pendant"))
    flat.hue("Two", ("bright_2", "Bright"), kind="zone", lamps=("sofa", "pendant"))
    shown = flat.scenes("living_room", await flat.person())
    assert [(s["id"], s["part"], s["also"]) for s in shown] == [
        ("scene.bright", "All", ["kitchen"]), ("scene.bright_2", "Two", ["kitchen"]),
    ]  # fmt: skip


# ---------------------------------------------------------------- saving


async def test_the_light_of_now_becomes_a_scene(hass: HomeAssistant, flat: Flat) -> None:
    page = await flat.person()
    # in the dark there is nothing to save
    assert await page.ask(SAVE, room="living_room", name="Ours") == "not_found"
    await light(flat, "sofa", 35)
    await light(flat, "shelf", 60, effect="candle")
    await light(flat, "pendant", 20, color_mode="xy", color_temp_kelvin=None, rgb_color=(255, 90, 10), hs_color=(20, 96))
    assert "scene" in await page.ask(SAVE, room="living_room", name="Ours", **{"with": ["kitchen"]})
    await hass.async_block_till_done()
    shown = flat.scenes("living_room", page)
    assert [(s["id"], s["name"], s["also"], s["own"]) for s in shown] == [
        ("scene.tars_ours", "Ours", ["kitchen"], next(iter(flat.tars.scenes.saved)))
    ]
    assert hass.states.get("scene.tars_ours").attributes["icon"] == "mdi:palette-outline"

    for name in ("sofa", "shelf", "pendant"):
        await flat.set(name, "off")
    await light(flat, "desk", 50)
    await activate(hass, "scene.tars_ours")
    assert flat.level("sofa") == 35 and flat.now("sofa").attributes["color_temp_kelvin"] == 2400
    assert flat.level("pendant") == 20 and flat.now("pendant").attributes["hs_color"][0] == pytest.approx(19.6, abs=1)
    assert flat.now("shelf").attributes["effect"] == "candle" and flat.level("desk") == 50
    assert flat.tars.automatic.by_person(flat.ids["sofa"])


async def test_lamps_that_were_off_go_off(hass: HomeAssistant, flat: Flat) -> None:
    page = await flat.person()
    await light(flat, "sofa", 35)
    await flat.set("shelf", "unavailable")
    assert "scene" in await page.ask(SAVE, room="living_room", name="Low")
    await hass.async_block_till_done()
    assert await page.ask(SAVE, room="kitchen", name="Dark") == "not_found"
    await light(flat, "sofa", 90)
    await flat.set("sofa", "off")
    await flat.set("shelf", "on", brightness=200)
    await activate(hass, "scene.tars_low")
    # nobody could know how the shelf was, so it is left alone
    assert flat.lit() == {"sofa", "shelf"}
    await flat.set("shelf", "off")
    await light(flat, "shelf", 20)
    await flat.set("sofa", "off")
    assert "scene" in await page.ask(SAVE, room="living_room", name="Shelf")
    await hass.async_block_till_done()
    await light(flat, "sofa", 80)
    await activate(hass, "scene.tars_shelf")
    assert flat.lit() == {"shelf"}


async def test_rename_take_the_light_of_now_and_delete(hass: HomeAssistant, flat: Flat) -> None:
    page = await flat.person()
    await light(flat, "sofa", 35)
    await page.ask(SAVE, room="living_room", name="Ours")
    await hass.async_block_till_done()
    scene = next(iter(flat.tars.scenes.saved))

    assert await page.ask(CHANGE, scene=scene, name="Theirs") is None
    await hass.async_block_till_done()
    assert hass.states.get("scene.tars_ours").attributes["friendly_name"] == "TARS Theirs"
    assert flat.parts("living_room", page) == (["Theirs"], [])

    await light(flat, "sofa", 80)
    assert await page.ask(CHANGE, scene=scene, do="light") is None
    assert unpacked(flat.tars.scenes.saved[scene]["looks"][flat.ids["sofa"]]).level == 80

    assert await page.ask(CHANGE, scene=scene, do="delete") is None
    await hass.async_block_till_done()
    assert flat.scenes("living_room", page) == [] and hass.states.get("scene.tars_ours") is None
    assert await page.ask(CHANGE, scene=scene, do="delete") == "not_found"
    # and taken back, with the name that automations know it by
    assert await page.ask(CHANGE, scene=scene, do="back") is None
    await hass.async_block_till_done()
    assert flat.scenes("living_room", page)[0] == {
        "id": "scene.tars_ours", "name": "Theirs", "own": scene, "colors": [{"k": 2400, "l": 80}]
    }  # fmt: skip
    assert await page.ask(CHANGE, scene=scene, do="back") == "not_found"


async def test_only_own_scenes_and_only_with_the_right(hass: HomeAssistant, flat: Flat) -> None:
    flat.hue("Living", ("film", "Film"), lamps=("sofa", "shelf"))
    await light(flat, "sofa", 35)
    await light(flat, "pendant", 35)
    page = await flat.person()
    await page.ask(SAVE, room="living_room", name="Ours", **{"with": ["kitchen"]})
    await hass.async_block_till_done()
    scene = next(iter(flat.tars.scenes.saved))
    for other in ("film", "scene.film", "nothing"):
        assert await page.ask(CHANGE, scene=other, do="delete") == "not_found"

    looking = await flat.person(flat.entity("sofa"), control=False)
    one = await flat.person(flat.entity("sofa"), flat.entity("shelf"))
    blind = await flat.person(flat.entity("desk"))
    for what in ({"name": "Mine"}, {"do": "delete"}, {"do": "light"}):
        assert await looking.ask(CHANGE, scene=scene, **what) == "unauthorized"
        assert await blind.ask(CHANGE, scene=scene, **what) == "not_found"
    # half of it is not enough to take it away from everybody
    assert await one.ask(CHANGE, scene=scene, do="delete") == "unauthorized"
    assert await one.ask(CHANGE, scene=scene, name="Mine") == "unauthorized"
    for room, wrong in (("living_room", looking), ("living_room", blind)):
        assert await wrong.ask(SAVE, room=room, name="X") == "unauthorized"
        assert await wrong.ask(SORT, room=room, top=[], more=[]) == "unauthorized"
    assert await page.ask(SAVE, room="nowhere", name="X") == "not_found"
    for nothing in ("", "  ", "\u200b", "x" * 81):
        assert await page.ask(SAVE, room="living_room", name=nothing) == "invalid_format"
    assert await page.ask(CHANGE, scene=scene) == "not_found"
    assert list(flat.tars.scenes.saved) == [scene]


async def test_somebody_with_part_of_the_lamps_leaves_the_others_as_they_were(hass: HomeAssistant, flat: Flat) -> None:
    await light(flat, "sofa", 35)
    await light(flat, "shelf", 35)
    page = await flat.person()
    await page.ask(SAVE, room="living_room", name="Ours")
    scene = next(iter(flat.tars.scenes.saved))
    await light(flat, "sofa", 70)
    await light(flat, "shelf", 70)
    one = await flat.person(flat.entity("sofa"))
    assert await one.ask(CHANGE, scene=scene, do="light") is None
    looks = {name: round(unpacked(flat.tars.scenes.saved[scene]["looks"][flat.ids[name]]).level) for name in ("sofa", "shelf")}
    assert looks == {"sofa": 70, "shelf": 35}
    # and what they save holds only what they may switch
    await one.ask(SAVE, room="living_room", name="Half")
    assert list(list(flat.tars.scenes.saved.values())[-1]["looks"]) == [flat.ids["sofa"]]


async def test_an_automation_gets_it_only_where_nobody_is_in_charge(hass: HomeAssistant, flat: Flat) -> None:
    await light(flat, "sofa", 35)
    await (await flat.person()).ask(SAVE, room="living_room", name="Ours")
    await hass.async_block_till_done()
    await flat.set("sofa", "off")
    context = Context()
    hass.bus.async_fire("automation_triggered", {"entity_id": "automation.x", "name": "x"}, context=context)
    await hass.async_block_till_done()
    await flat.tars.hold.async_hold(["living_room"], "night")
    await activate(hass, "scene.tars_ours", context)
    assert not flat.on("sofa")
    await flat.tars.hold.async_release(["living_room"])
    await activate(hass, "scene.tars_ours", context)
    assert flat.level("sofa") == 35


async def test_saved_scenes_and_their_order_survive_a_restart(hass: HomeAssistant, flat: Flat) -> None:
    flat.hue("Living", ("film", "Film"), ("read", "Read"), lamps=("sofa", "shelf"))
    await light(flat, "sofa", 35)
    page = await flat.person()
    await page.ask(SAVE, room="living_room", name="Ours")
    await hass.async_block_till_done()
    assert await page.ask(SORT, room="living_room", top=["scene.tars_ours", "scene.read"], more=["scene.film"]) is None
    fresh = Scenes(flat.tars)
    await fresh.async_load()
    assert fresh.saved == flat.tars.scenes.saved and fresh.places("living_room") == flat.tars.scenes.places("living_room")
    assert flat.parts("living_room", page) == (["Ours", "Read"], ["Film"])


# ---------------------------------------------------------------- in their colours


def test_the_colours_of_a_scene() -> None:
    warm, cold, red, violet = (
        Look(True, 40, 2210), Look(True, 80, 6500), Look(True, 60, rgb=(255, 20, 0)), Look(True, 50, rgb=(120, 40, 255))
    )  # fmt: skip
    # the same twice is one, off is none, and they lie as on the wheel
    assert colours([warm, cold, Look(False), red, Look(True, 20, 2190), violet]) == [
        {"k": 6400, "l": 80}, {"h": 264, "s": 80, "l": 50}, {"h": 8, "s": 100, "l": 60}, {"k": 2200, "l": 30},
    ]  # fmt: skip
    assert colours([]) == colours([Look(False)]) == []
    assert colours([Look(True)]) == [{"k": 2800, "l": 100}] and colours([Look(True, 5, effect="candle")]) == [{"k": 2000, "l": 5}]
    many = [Look(True, 50 + step, rgb=color_hs_to_RGB(step * 24, 100)) for step in range(15)]
    assert len(colours(many)) == 5


async def test_scenes_of_hue_and_of_home_assistant_show_theirs(hass: HomeAssistant, flat: Flat) -> None:
    """Home Assistant holds what its scenes are made of. Nothing else says it."""
    rids = {}
    for lamp in ("sofa", "shelf"):
        entry = er.async_get(hass).async_get(flat.entity(lamp))
        er.async_get(hass).async_remove(entry.entity_id)
        rids[lamp] = f"rid-{lamp}"
        again = er.async_get(hass).async_get_or_create("light", "hue", rids[lamp], object_id_base=lamp)
        flat.settings["devices"][again.id] = flat.settings["devices"].pop(entry.id)
        flat.ids[lamp] = again.id
        flat._entities[lamp] = again.entity_id
        hass.states.async_set(again.entity_id, "off", {"supported_color_modes": ["color_temp", "xy"]})
    await flat.save()
    flat.hue("Living", ("film", "Film"), ("dark", "Dark"), lamps=("sofa", "shelf"))

    def action(lamp: str, **what: Any) -> Any:
        empty = dict.fromkeys(("on", "dimming", "color", "color_temperature", "gradient", "effects"))
        return SimpleNamespace(target=SimpleNamespace(rid=f"rid-{lamp}"), action=SimpleNamespace(**empty | what))

    on, off = SimpleNamespace(on=True), SimpleNamespace(on=False)
    point = lambda x, y: SimpleNamespace(color=SimpleNamespace(xy=SimpleNamespace(x=x, y=y)))  # noqa: E731
    made = {
        "film": SimpleNamespace(actions=[
            action("sofa", on=on, dimming=SimpleNamespace(brightness=30), color_temperature=SimpleNamespace(mirek=454)),
            action("shelf", on=on, dimming=SimpleNamespace(brightness=60), gradient=SimpleNamespace(points=[point(.67, .32), point(.16, .05)])),
            action("gone", on=on),
        ]),
        "dark": SimpleNamespace(actions=[action("sofa", on=off), action("shelf", on=off)]),
    }  # fmt: skip
    flat.record.runtime_data.api = SimpleNamespace(scenes=SimpleNamespace(scene=made))
    for scene in made:
        er.async_get(hass).async_update_entity(f"scene.{scene}", config_entry_id=flat.record.entry_id)
    page = await flat.person()
    shown = {scene["name"]: scene.get("colors") for scene in flat.scenes("living_room", page)}
    # (.67, .32) is a hue of 12.6° and 91 %, in steps of 8° and 10 %
    assert shown["Film"] == [{"h": 256, "s": 100, "l": 60}, {"h": 16, "s": 90, "l": 60}, {"k": 2200, "l": 30}]
    assert shown["Dark"] is None
    # of a lamp somebody may not see they hear nothing
    some = await flat.person("scene.film", flat.entity("sofa"))
    assert flat.scenes("living_room", some)[0]["colors"] == [{"k": 2200, "l": 30}]
    # and if Home Assistant keeps it somewhere else one day, only the colours are missing
    flat.record.runtime_data.api = None
    assert [scene.get("colors") for scene in flat.scenes("living_room", page)] == [None, None]

    sofa = State(flat.entity("sofa"), "on", {"brightness": 128, "hs_color": (120, 100)})
    desk = State(flat.entity("desk"), "off")
    config = SimpleNamespace(states={sofa.entity_id: sofa, desk.entity_id: desk, "media_player.tv": State("media_player.tv", "on")})
    hass.data["homeassistant_scene"] = SimpleNamespace(entities={"scene.green": SimpleNamespace(scene_config=config)})
    hass.states.async_set("scene.green", "unknown", {"entity_id": [sofa.entity_id], "friendly_name": "Green"})
    green = next(scene for scene in flat.scenes("living_room", page) if scene["name"] == "Green")
    assert green["colors"] == [{"h": 120, "s": 100, "l": 50}]


# ---------------------------------------------------------------- sorting


async def test_two_devices_sort_at_the_same_time(hass: HomeAssistant, flat: Flat) -> None:
    every = [(name, name.capitalize()) for name in ("art", "bay", "car", "dot")]
    flat.hue("Living", *every, lamps=("sofa", "shelf"))
    page, other = await flat.person(), await flat.person()
    assert await page.ask(SORT, room="living_room", top=["scene.dot", "scene.art", "scene.bay", "scene.car"], more=[]) is None
    # the other one has not seen `dot` yet: it is not lost, and keeps its place
    assert await other.ask(SORT, room="living_room", top=["scene.car", "scene.art"], more=["scene.bay"]) is None
    assert flat.parts("living_room", page) == (["Dot", "Car", "Art"], ["Bay"])
    # what does not exist, or comes twice, does no harm
    assert await page.ask(SORT, room="living_room", top=["scene.x", "scene.art", "scene.art"], more=["scene.art"]) is None
    top, more = flat.parts("living_room", page)
    assert sorted(top + more) == ["Art", "Bay", "Car", "Dot"]


async def test_what_is_missing_keeps_its_place(hass: HomeAssistant, flat: Flat) -> None:
    flat.hue("Living", *((name, name.capitalize()) for name in ("art", "bay", "car", "dot")), lamps=("sofa", "shelf"))
    page = await flat.person()
    await page.ask(SORT, room="living_room", top=["scene.dot", "scene.bay", "scene.art"], more=["scene.car"])
    state = hass.states.get("scene.bay")
    hass.states.async_remove("scene.bay")  # Hue is loading anew
    assert flat.parts("living_room", page) == (["Dot", "Art"], ["Car"])
    await page.ask(SORT, room="living_room", top=["scene.art", "scene.dot"], more=["scene.car"])
    hass.states.async_set("scene.bay", state.state, state.attributes)
    assert flat.parts("living_room", page) == (["Art", "Dot", "Bay"], ["Car"])


async def test_sixty_scenes_stay_where_they_were_put(hass: HomeAssistant, flat: Flat) -> None:
    names = [f"s{number:02}" for number in range(60)]
    flat.hue("Living", *((name, name.upper()) for name in names), lamps=("sofa", "shelf"))
    page = await flat.person()
    wanted = [f"scene.{name}" for name in reversed(names)]
    await page.ask(SORT, room="living_room", top=wanted[:5], more=wanted[5:])
    assert [scene["id"] for scene in flat.scenes("living_room", page)] == wanted
    assert sum(1 for scene in flat.scenes("living_room", page) if not scene.get("more")) == 5
    # other rooms have an order of their own, and one that is gone leaves nothing behind
    flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "living_room"]
    for placed in flat.settings["devices"].values():
        if placed.get("room") == "living_room":
            placed.pop("room")
    await flat.save()
    await page.ask(SORT, room="kitchen", top=[], more=[])
    assert list(flat.tars.scenes._data["order"]) == ["kitchen"]


def test_what_was_saved_before_effects_still_reads() -> None:
    assert unpacked([True, 40, None, [1, 2, 3]]) == Look(True, 40, rgb=(1, 2, 3))
    for look in (Look(False), Look(True, 12.5, 2200), Look(True, 30, effect="candle")):
        assert unpacked(copy.deepcopy(json.loads(json.dumps(packed(look))))) == look
