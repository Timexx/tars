"""Reading and judging what already switches the light, with the real integrations of Home Assistant."""

from __future__ import annotations

import logging
import random
from datetime import timedelta
from types import MappingProxyType
from typing import Any

import pytest
import pytest_asyncio
from pace import SLOWER

pytest.importorskip("homeassistant")

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers import label_registry as lr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.tars.takeover import read
from custom_components.tars.takeover.find import async_find

MOTION = {"trigger": "state", "entity_id": "binary_sensor.hallway_motion", "to": "on"}
EVENING = {"trigger": "time", "at": "19:00:00"}
BUTTON = {"trigger": "state", "entity_id": "event.wall_button"}
SMOKE = {"trigger": "state", "entity_id": "binary_sensor.kitchen_detector", "to": "on"}

ROOMS = ("living_room", "kitchen", "hallway", "bedroom", "terrace")

# entity id -> (room, attributes, label)
ENTITIES: dict[str, tuple[str | None, dict[str, Any], str | None]] = {
    "light.reader": ("living_room", {}, "cosy"),
    "light.arc": ("living_room", {}, "cosy"),
    "light.kitchen": ("kitchen", {}, None),
    "light.hallway": ("hallway", {}, None),
    "light.bed_left": ("bedroom", {}, None),
    "light.bed_right": ("bedroom", {}, None),
    "light.terrace": ("terrace", {}, None),
    "switch.string_lights": ("terrace", {}, None),
    "switch.coffee": ("kitchen", {"device_class": "outlet"}, None),
    "switch.wall": ("hallway", {}, None),
    "binary_sensor.hallway_motion": ("hallway", {"device_class": "motion"}, None),
    "binary_sensor.kitchen_motion": ("kitchen", {"device_class": "motion"}, None),
    "binary_sensor.kitchen_detector": ("kitchen", {"device_class": "smoke"}, None),
    "binary_sensor.front_door": ("hallway", {"device_class": "door"}, None),
    "alarm_control_panel.house": (None, {}, None),
    "lock.front": ("hallway", {}, None),
    "siren.attic": (None, {}, None),
    "cover.blind": ("living_room", {"friendly_name": "Garden blind"}, None),
    "media_player.tv": ("living_room", {"friendly_name": "TV"}, None),
    "event.wall_button": ("hallway", {"device_class": "button", "friendly_name": "Wall button"}, None),
    "input_boolean.guest_mode": (None, {}, None),
    "timer.hallway": (None, {"duration": "0:05:00"}, None),
    "sensor.lux": ("hallway", {"device_class": "illuminance"}, None),
    "sun.sun": (None, {}, None),
    "person.sam": (None, {"friendly_name": "Sam"}, None),
}
LIGHTS = {entity_id for entity_id in ENTITIES if entity_id.startswith("light.")} | {"switch.string_lights"}


class House:
    """The invented house: real registries, states by hand."""

    def __init__(self, hass: HomeAssistant, settings: dict[str, Any]) -> None:
        self.hass, self.settings = hass, settings
        self.ids: dict[str, str] = {}

    def add(
        self,
        entity_id: str,
        room: str | None = None,
        attributes: dict[str, Any] | None = None,
        *,
        platform: str = "demo",
        state: str = "off",
        **more: Any,
    ) -> er.RegistryEntry:
        domain, _, object_id = entity_id.partition(".")
        registry = er.async_get(self.hass)
        entry = registry.async_get_or_create(domain, platform, object_id, suggested_object_id=object_id, **more)
        assert entry.entity_id == entity_id
        if room:
            entry = registry.async_update_entity(entity_id, area_id=room)
        self.hass.states.async_set(entity_id, state, attributes or {})
        self.ids[entity_id] = entry.id
        return entry

    def name_of(self, ref: str) -> str:
        entry = er.async_get(self.hass).entities.get_entry(ref)
        return entry.entity_id if entry else ref

    async def find(
        self,
        *automations: dict[str, Any],
        scripts: dict[str, Any] | None = None,
        scenes: list[dict[str, Any]] | None = None,
        history: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        if scripts:
            assert await async_setup_component(self.hass, "script", {"script": scripts})
        if scenes:
            assert await async_setup_component(self.hass, "scene", {"scene": scenes})
        numbered = [{"id": f"a{n}", "alias": f"Case {n}", **automation} for n, automation in enumerate(automations)]
        assert await async_setup_component(self.hass, "automation", {"automation": numbered})
        await self.hass.async_block_till_done()
        if history is None:  # nothing known about the lamps, but Home Assistant remembers that each one ran an hour ago
            for state in self.hass.states.async_all("automation"):
                ran = dt_util.utcnow() - timedelta(hours=1)
                self.hass.states.async_set(state.entity_id, state.state, {**state.attributes, "last_triggered": ran})
        result = async_find(self.hass, self.settings, history)
        for entry in result["found"]:
            entry["lamps"] = sorted(self.name_of(ref) for ref in entry["lamps"])
        for entry in result["learned"]:
            if "lamps" in entry:
                entry["lamps"] = sorted(self.name_of(ref) for ref in entry["lamps"])
        return result

    async def one(self, automation: dict[str, Any], **more: Any) -> dict[str, Any] | None:
        found = (await self.find(automation, **more))["found"]
        return next((entry for entry in found if entry["entity_id"] == "automation.case_0"), None)


@pytest_asyncio.fixture
async def house(hass: HomeAssistant, settings: dict[str, Any]) -> House:
    floors = fr.async_get(hass)
    upper = floors.async_create("upper")
    for room in ROOMS:
        ar.async_get(hass).async_create(room, floor_id=upper.floor_id if room == "bedroom" else None)
    lr.async_get(hass).async_create("cosy")
    home = House(hass, settings)
    for entity_id, (room, attributes, label) in ENTITIES.items():
        state = "0:00:00" if entity_id.startswith("timer.") else "off"
        home.add(entity_id, room, attributes, state=state)
        if label:
            er.async_get(hass).async_update_entity(entity_id, labels={label})
    settings["devices"] = {home.ids[e]: {"room": room} for e, (room, _, _) in ENTITIES.items() if room}
    settings["devices"][home.ids["switch.string_lights"]]["lamp"] = True
    return home


def automation(*triggers: dict[str, Any], actions: Any, conditions: Any = None, **more: Any) -> dict[str, Any]:
    config = {"triggers": list(triggers), "actions": actions, **more}
    return config if conditions is None else {**config, "conditions": conditions}


def on(*lamps: str, **data: Any) -> dict[str, Any]:
    return {"action": "light.turn_on", "target": {"entity_id": list(lamps)}, "data": data}


def off(*lamps: str) -> dict[str, Any]:
    return {"action": "light.turn_off", "target": {"entity_id": list(lamps)}}


def still(minutes: int, sensor: str = "binary_sensor.hallway_motion") -> dict[str, Any]:
    return {"trigger": "state", "entity_id": sensor, "from": "on", "to": "off", "for": {"minutes": minutes}}


# ------------------------------------------------------------------ the everyday cases


async def test_motion_light(house: House) -> None:
    result = await house.find(
        automation(
            MOTION,
            actions=[
                on("light.hallway"),
                {"wait_for_trigger": [{**still(2), "from": None}]},
                off("light.hallway"),
            ],
        )
    )
    entry = result["found"][0]
    assert entry["verdict"] == "clash"
    assert entry["lamps"] == ["light.hallway"]
    assert entry["match"] == {"by": "motion"}
    assert entry["does"] == "Motion turns the light on, 2 min later it goes off."
    assert entry["icon"] == "motion" and entry["returns"] is False and entry["enabled"] is True
    assert "also" not in entry and "runs" not in entry
    assert entry["id"] != entry["entity_id"] and len(entry["fingerprint"]) == 32
    assert result["learned"] == [{"what": "after", "minutes": 2, "from": "Case 0", "entity_id": "automation.case_0"}]


@pytest.mark.parametrize(
    ("actions", "triggers", "minutes"),
    [
        ([{"choose": [{"conditions": {"condition": "trigger", "id": "go"}, "sequence": [on("light.hallway")]}],
           "default": [off("light.hallway")]}], [{**MOTION, "id": "go"}, still(3)], 3),
        ([on("light.hallway"), {"delay": "00:01:30"}, off("light.hallway")], [MOTION], 2),
        ([on("light.hallway"), {"wait_for_trigger": [MOTION], "timeout": {"minutes": 4}, "continue_on_timeout": True},
          off("light.hallway")], [MOTION], 4),
        ([off("light.hallway")], [still(7)], 7),
        ([{"if": [{"condition": "trigger", "id": "go"}], "then": [on("light.hallway")],
           "else": [{"delay": {"seconds": 30}}, off("light.hallway")]}], [{**MOTION, "id": "go"}, still(1)], 2),
    ],
)  # fmt: skip
async def test_minutes_until_off(house: House, actions: list, triggers: list, minutes: int) -> None:
    result = await house.find(automation(*triggers, actions=actions))
    assert result["found"][0]["verdict"] == "clash"
    assert result["found"][0]["match"] == {"by": "motion"}
    assert [(v["what"], v["minutes"]) for v in result["learned"]] == [("after", minutes)]


async def test_timer_between_two_automations_is_part_of_the_light(house: House) -> None:
    result = await house.find(
        automation(
            MOTION, actions=[on("light.hallway"), {"action": "timer.start", "target": {"entity_id": "timer.hallway"}}]
        ),
        automation(
            {"trigger": "event", "event_type": "timer.finished", "event_data": {"entity_id": "timer.hallway"}},
            actions=[off("light.hallway")],
        ),
    )
    assert [(f["verdict"], f["match"]) for f in result["found"]] == [("clash", {"by": "motion"})] * 2
    assert [v["minutes"] for v in result["learned"]] == [5]


async def test_motion_in_another_room_is_no_match(house: House) -> None:
    entry = await house.one(automation(MOTION, actions=[on("light.kitchen")]))
    assert entry["verdict"] == "clash" and "match" not in entry


async def test_evening_and_night_with_learned_times(house: House) -> None:
    result = await house.find(
        automation(EVENING, actions=[on("light.reader")]),
        automation({"trigger": "time", "at": "00:30:00"}, actions=[off("light.reader", "light.arc")]),
        automation({"trigger": "sun", "event": "sunset"}, actions=[on("light.terrace")]),
    )
    assert [f["match"] for f in result["found"]] == [
        {"by": "phase", "phase": "evening"},
        {"by": "phase", "phase": "night"},
        {"by": "phase", "phase": "evening", "sun": True},
    ]
    assert [(v["phase"], v["at"], v["days"]) for v in result["learned"]] == [
        ("evening", 1140, "all"),
        ("night", 1470, "all"),
    ]
    assert result["found"][1]["does"] == "At 00:30 the light goes off."


async def test_wake_light_on_workdays_in_german(house: House) -> None:
    house.settings["language"] = "de"
    result = await house.find(
        automation(
            {"trigger": "time", "at": "06:15:00"},
            conditions=[{"condition": "time", "weekday": ["mon", "tue", "wed", "thu", "fri"]}],
            actions=[on("light.bed_left", "light.bed_right", brightness_pct=100, transition=900)],
        )
    )
    entry = result["found"][0]
    assert (entry["verdict"], entry["match"], entry["icon"]) == ("clash", {"by": "wake"}, "waking")
    assert entry["does"] == "An Arbeitstagen um 06:15 wird es langsam hell."
    assert [{k: v for k, v in value.items() if k not in ("from", "entity_id")} for value in result["learned"]] == [
        {"what": "time", "phase": "waking", "at": 375, "days": "work"},
        {"what": "wake", "lamps": ["light.bed_left", "light.bed_right"]},
    ]


async def test_slowly_brighter_in_a_loop(house: House) -> None:
    entry = await house.one(
        automation(
            {"trigger": "time", "at": "06:00"},
            actions=[
                {"repeat": {"count": 20, "sequence": [on("light.bed_left", brightness_step_pct=5), {"delay": 60}]}}
            ],
        )
    )
    assert entry["match"] == {"by": "wake"}


async def test_does_more_and_names_it(house: House) -> None:
    house.settings["language"] = "de"
    entry = await house.one(
        automation(
            {"trigger": "time", "at": "22:45"},
            actions=[
                off("light.reader"),
                {"action": "cover.close_cover", "target": {"entity_id": "cover.blind"}},
                {"action": "notify.mobile_app_sam_phone", "data": {"message": "{{ now() }}"}},
            ],
        )
    )
    assert entry["verdict"] == "more"
    assert entry["also"] == ["Garden blind schließen", "Meldung an Sam Phone"]
    assert entry["match"] == {"by": "phase", "phase": "night"}


@pytest.mark.parametrize(
    "actions",
    [
        [{"action": "tars.play", "data": {"room": "living_room"}}],
        [{"action": "tars.play", "data": {"moment": "Film night"}}],
        [{"action": "scene.turn_on", "target": {"entity_id": "scene.tars_film_night"}}],
        [{"scene": "scene.tars_film_night"}],
    ],
)
async def test_a_light_moment_of_tars_competes_with_nothing(house: House, actions: list) -> None:
    house.add("scene.tars_film_night", platform="tars")
    assert await house.one(automation(MOTION, actions=actions)) is None


async def test_a_light_moment_beside_a_lamp_is_something_more(house: House) -> None:
    house.add("scene.tars_film_night", platform="tars")
    moment = {"action": "scene.turn_on", "target": {"entity_id": "scene.tars_film_night"}}
    entry = await house.one(automation(MOTION, actions=[moment, on("light.hallway")]))
    assert entry["verdict"] == "more" and entry["lamps"] == ["light.hallway"]


async def test_a_message_goes_to_the_person(house: House) -> None:
    entry = MockEntry(house.hass, "mobile_app", {})
    device = dr.async_get(house.hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("mobile_app", "1")}, name="Sam Phone"
    )
    house.add("device_tracker.sam_phone", device_id=device.id)
    house.hass.states.async_set(
        "person.sam", "home", {"friendly_name": "Sam", "device_trackers": ["device_tracker.sam_phone"]}
    )
    entry = await house.one(
        automation(
            MOTION, actions=[on("light.hallway"), {"action": "notify.mobile_app_sam_phone", "data": {"message": "x"}}]
        )
    )
    assert entry["also"] == ["Message to Sam"]


def MockEntry(hass: HomeAssistant, domain: str, options: dict[str, Any]) -> ConfigEntry:
    entry = ConfigEntry(
        data={}, discovery_keys=MappingProxyType({}), domain=domain, minor_version=1, options=options,
        source="user", subentries_data=(), title=domain, unique_id=None, version=1,
    )  # fmt: skip
    hass.config_entries._entries[entry.entry_id] = entry
    return entry


# ------------------------------------------------------------------ by hand and safety


@pytest.mark.parametrize(
    "trigger",
    [
        BUTTON,
        {"trigger": "event", "event_type": "zha_event", "event_data": {"command": "on"}},
        {"trigger": "event", "event_type": "mobile_app_notification_action"},
        {"trigger": "tag", "tag_id": "abc"},
        {"trigger": "conversation", "command": "cosy time"},
        {"trigger": "state", "entity_id": "input_boolean.guest_mode"},
        {"trigger": "state", "entity_id": "switch.wall"},
        {"trigger": "event.received", "target": {"entity_id": "event.wall_button"}, "options": {"event_type": ["press"]}},
    ],
)  # fmt: skip
async def test_by_hand(house: House, trigger: dict) -> None:
    entry = await house.one(
        automation(trigger, actions=[{"action": "light.toggle", "target": {"entity_id": "light.reader"}}])
    )
    assert (entry["verdict"], entry["icon"], entry["does"]) == ("hand", "button", "")


@pytest.mark.parametrize(
    "trigger",
    [
        {"trigger": "webhook", "webhook_id": "abc"},
        {"trigger": "event", "event_type": "my_event"},
        {"trigger": "state", "entity_id": "switch.coffee"},
        {"trigger": "state", "entity_id": "light.reader"},
    ],
)
async def test_not_by_hand(house: House, trigger: dict) -> None:
    assert (await house.one(automation(trigger, actions=[on("light.arc")])))["verdict"] == "clash"


async def test_a_helper_that_something_else_sets_is_not_a_hand(house: House) -> None:
    result = await house.find(
        automation({"trigger": "state", "entity_id": "input_boolean.guest_mode"}, actions=[on("light.arc")]),
        automation(
            MOTION, actions=[{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.guest_mode"}}]
        ),
    )
    assert [f["verdict"] for f in result["found"]] == ["clash"]


async def test_partly_by_hand_names_the_button(house: House) -> None:
    entry = await house.one(automation(BUTTON, MOTION, actions=[on("light.hallway")]))
    assert entry["verdict"] == "more"
    assert entry["also"] == ["What Wall button switches by hand"]


@pytest.mark.parametrize(
    "config",
    [
        automation(SMOKE, actions=[on("light.reader")]),
        automation({"trigger": "state", "entity_id": "lock.front"}, actions=[on("light.reader")]),
        automation({"trigger": "state", "entity_id": "siren.attic"}, actions=[on("light.reader")]),
        automation(
            MOTION,
            conditions=[{"condition": "state", "entity_id": "alarm_control_panel.house", "state": "armed_away"}],
            actions=[on("light.hallway")],
        ),
        automation(
            MOTION,
            conditions="{{ is_state('binary_sensor.kitchen_detector', 'off') }}",
            actions=[on("light.hallway")],
        ),
        automation(
            MOTION,
            conditions="{{ states.binary_sensor | selectattr('attributes.device_class', 'eq', 'smoke') | list }}",
            actions=[on("light.hallway")],
        ),
        automation(MOTION, actions=[on("light.hallway"), {"action": "siren.turn_on", "target": {"entity_id": "siren.attic"}}]),
        automation(MOTION, actions=[on("light.hallway"), {"action": "lock.lock", "target": {"area_id": "hallway"}}]),
        automation(MOTION, actions=[on("light.hallway"), {"action": "homeassistant.turn_off", "target": {"entity_id": "lock.front"}}]),
        automation(MOTION, actions=[on("light.hallway"), {"action": "script.turn_on", "target": {"entity_id": "script.arm"}}]),
        automation(MOTION, actions=[{"if": [{"condition": "lock.is_locked", "target": {"entity_id": "lock.front"}}],
                                     "then": [on("light.hallway")]}]),
        automation(MOTION, actions=[{"wait_for_trigger": [SMOKE], "timeout": 60}, on("light.hallway")]),
        automation({"trigger": "smoke.detected", "target": {"entity_id": "binary_sensor.kitchen_detector"}},
                   actions=[on("light.hallway")]),
        automation(MOTION, actions=[on("light.hallway"), {"action": "notify.x", "data": {
            "message": "x", "data": {"push": {"sound": {"critical": 1}}}}}]),
    ],
)  # fmt: skip
async def test_safety(house: House, config: dict) -> None:
    scripts = {"arm": {"sequence": [{"action": "alarm_control_panel.alarm_arm_away",
                                      "target": {"entity_id": "alarm_control_panel.house"}}]}}  # fmt: skip
    if config["triggers"][0].get("trigger") == "smoke.detected":
        config = {**config, "triggers": [{"trigger": "air_quality.smoke_detected",
                                          "target": {"entity_id": "binary_sensor.kitchen_detector"}}]}  # fmt: skip
    entry = await house.one(config, scripts=scripts)
    assert entry["verdict"] == "safety"
    assert "match" not in entry and "also" not in entry


async def test_a_smoke_detector_as_the_motion_sensor_is_safety(house: House) -> None:
    """The device class decides, not what the automation is called."""
    house.add("binary_sensor.motion_like", "hallway", {"device_class": "smoke", "friendly_name": "Motion sensor"})
    trigger = {**MOTION, "entity_id": "binary_sensor.motion_like"}
    assert (await house.one(automation(trigger, actions=[on("light.hallway")])))["verdict"] == "safety"


@pytest.mark.parametrize("alias", ["Alarm clock", "Fire place light", "Rauchfrei Wecker", "Schalter"])
async def test_names_decide_nothing(house: House, alias: str) -> None:
    result = await house.find(automation(EVENING, actions=[on("light.reader")], alias=alias))
    assert result["found"][0]["verdict"] == "clash"


async def test_motion_sensor_of_the_alarm_alone_is_no_safety(house: House) -> None:
    house.add("binary_sensor.alarm_motion", "hallway", {"device_class": "motion"}, platform="alarm_system")
    trigger = {**MOTION, "entity_id": "binary_sensor.alarm_motion"}
    assert (await house.one(automation(trigger, actions=[on("light.hallway")])))["verdict"] == "clash"


# ------------------------------------------------------------------ which lamps


@pytest.mark.parametrize(
    ("target", "lamps"),
    [
        ({"entity_id": "light.reader, light.arc"}, ["light.arc", "light.reader"]),
        ({"area_id": "living_room"}, ["light.arc", "light.reader"]),
        ({"floor_id": "upper"}, ["light.bed_left", "light.bed_right"]),
        ({"label_id": "cosy"}, ["light.arc", "light.reader"]),
        ({"entity_id": "light.reader_group"}, ["light.arc", "light.reader"]),
        ({"entity_id": "light.outer_group"}, ["light.arc", "light.kitchen", "light.reader"]),
        ({"entity_id": "group.downstairs"}, ["light.hallway", "light.kitchen"]),
        ({"area_id": "living_room", "exclude": {"entity_id": "light.arc"}}, ["light.reader"]),
        ({"entity_id": "light.arc", "area_id": "kitchen"}, ["light.arc", "light.kitchen"]),
    ],
)
async def test_targets(house: House, target: dict, lamps: list[str]) -> None:
    # the group integration first: once a light group has loaded it, its own groups are not read any more
    assert await async_setup_component(
        house.hass, "group", {"group": {"downstairs": {"entities": ["light.hallway", "light.kitchen", "cover.blind"]}}}
    )
    assert await async_setup_component(
        house.hass,
        "light",
        {"light": [
            {"platform": "group", "name": "Reader group", "unique_id": "sg", "entities": ["light.reader", "light.arc"]},
            {"platform": "group", "name": "Outer group", "unique_id": "og", "entities": ["light.reader_group", "light.kitchen"]},
        ]},
    )  # fmt: skip
    await house.hass.async_block_till_done()
    entry = await house.one(automation(EVENING, actions=[{"action": "light.turn_on", "target": target}]))
    assert (entry["verdict"], entry["lamps"]) == ("clash", lamps)


async def test_all_and_the_registry_id_and_the_device(house: House) -> None:
    entry = MockEntry(house.hass, "demo", {})
    device = dr.async_get(house.hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("demo", "d")})
    house.add("light.on_device", device_id=device.id)
    result = await house.find(
        automation(EVENING, actions=[{"action": "light.turn_off", "target": {"entity_id": "all"}}]),
        automation(EVENING, actions=[on(house.ids["light.reader"])]),
        automation(EVENING, actions=[{"action": "light.turn_on", "target": {"device_id": device.id}}]),
        automation(EVENING, actions=[{"device_id": device.id, "domain": "light", "type": "turn_on",
                                      "entity_id": house.ids["light.on_device"]}]),
    )  # fmt: skip
    assert [len(f["lamps"]) for f in result["found"]] == [8, 1, 1, 1]
    assert result["found"][1]["lamps"] == ["light.reader"]
    assert {f["verdict"] for f in result["found"]} == {"clash"}


@pytest.mark.parametrize(
    ("action", "found"),
    [
        ({"action": "switch.turn_on", "target": {"entity_id": "switch.string_lights"}}, ["switch.string_lights"]),
        ({"action": "homeassistant.toggle", "target": {"entity_id": ["switch.string_lights", "light.reader"]}},
         ["light.reader", "switch.string_lights"]),
        ({"action": "switch.turn_off", "target": {"area_id": "terrace"}}, ["switch.string_lights"]),
        # a service of one domain does not reach the other
        ({"action": "light.turn_on", "target": {"entity_id": "switch.string_lights"}}, None),
        ({"action": "switch.turn_on", "target": {"entity_id": "light.reader"}}, None),
        ({"action": "switch.turn_on", "target": {"entity_id": "switch.coffee"}}, None),
        ({"action": "light.turn_on", "target": {"entity_id": "cover.blind"}}, None),
    ],
)  # fmt: skip
async def test_sockets_and_domains(house: House, action: dict, found: list[str] | None) -> None:
    entry = await house.one(automation(EVENING, actions=[action]))
    assert (entry and entry["lamps"]) == found


async def test_only_reading_a_lamp_is_nothing(house: House) -> None:
    result = await house.find(
        automation(
            {"trigger": "state", "entity_id": "light.reader"},
            conditions=[{"condition": "state", "entity_id": "light.arc", "state": "on"}],
            actions=[{"action": "notify.x", "data": {"message": "{{ states('light.reader') }}"}}],
        ),
        automation(EVENING, actions=[{"action": "cover.open_cover", "target": {"entity_id": "cover.blind"}}]),
        automation(EVENING, actions=[]),
    )
    assert result == {"found": [], "learned": []}


async def test_a_lamp_that_no_longer_exists(house: House) -> None:
    result = await house.find(
        automation(EVENING, actions=[on("light.renamed_away")]),
        automation(EVENING, actions=[on("light.renamed_away", "light.reader")]),
    )
    assert [(f["verdict"], f["lamps"]) for f in result["found"]] == [("unsure", []), ("clash", ["light.reader"])]


# ------------------------------------------------------------------ scripts and scenes


async def test_scripts_in_every_way(house: House) -> None:
    scripts = {
        "inner": {
            "sequence": [on("light.kitchen"), {"action": "script.turn_on", "target": {"entity_id": "script.outer"}}]
        },
        "outer": {"sequence": [{"action": "script.inner"}]},
        "templated": {
            "fields": {"lamp": {}},
            "sequence": [{"action": "light.turn_on", "target": {"entity_id": "{{ lamp }}"}}],
        },
    }
    result = await house.find(
        automation(EVENING, actions=[{"action": "script.outer"}]),
        automation(EVENING, actions=[{"action": "script.turn_on", "target": {"entity_id": "script.inner"}}]),
        automation(EVENING, actions=[{"action": "homeassistant.turn_on", "target": {"entity_id": "script.outer"}}]),
        automation(EVENING, actions=[{"action": "script.templated", "data": {"lamp": "light.arc"}}]),
        automation(EVENING, actions=[{"action": "automation.trigger", "target": {"entity_id": "automation.case_0"}}]),
        scripts=scripts,
    )
    by_id = {f["entity_id"]: f for f in result["found"]}
    for n in (0, 1, 2, 4):
        assert (by_id[f"automation.case_{n}"]["verdict"], by_id[f"automation.case_{n}"]["lamps"]) == (
            "clash",
            ["light.kitchen"],
        )
    templated = by_id["automation.case_3"]
    assert (templated["verdict"], templated["lamps"]) == ("unsure", [])


async def test_scenes(house: House) -> None:
    house.add("scene.bright", platform="other_scenes")
    result = await house.find(
        automation(EVENING, actions=[{"scene": "scene.movie"}]),
        automation(EVENING, actions=[{"action": "scene.apply", "data": {"entities": {"light.arc": "on"}}}]),
        automation(
            EVENING,
            actions=[
                {"action": "scene.create", "data": {"scene_id": "before", "snapshot_entities": ["light.kitchen"]}},
                {"action": "scene.turn_on", "target": {"entity_id": "scene.before"}},
            ],
        ),
        automation(
            EVENING,
            actions=[{"action": "scene.create", "data": {"scene_id": "x", "snapshot_entities": ["light.reader"]}}],
        ),
        automation(EVENING, actions=[{"action": "scene.turn_on", "target": {"entity_id": "scene.bright"}}]),
        scenes=[{"name": "movie", "entities": {"light.reader": "off", "cover.blind": "closed"}}],
    )
    assert [(f["verdict"], f["lamps"]) for f in result["found"]] == [
        ("more", ["light.reader"]),
        ("clash", ["light.arc"]),
        ("clash", ["light.kitchen"]),
        ("unsure", []),
    ]
    assert result["found"][0]["also"] == ["Close Garden blind"]


async def test_hue_rooms_and_scenes(house: House) -> None:
    entry = MockEntry(house.hass, "hue", {})
    device = dr.async_get(house.hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("hue", "r")})
    group = {"is_hue_group": True, "entity_id": ["light.reader", "light.arc"]}
    house.add("light.hue_living", None, group, platform="hue", device_id=device.id)
    house.add("scene.hue_cosy", None, {"group_name": "Living"}, platform="hue", device_id=device.id)
    result = await house.find(
        automation(EVENING, actions=[on("light.hue_living")]),
        automation(EVENING, actions=[{"action": "hue.activate_scene", "target": {"entity_id": "scene.hue_cosy"}}]),
        automation(EVENING, actions=[{"scene": "scene.hue_cosy"}]),
    )
    assert [(f["verdict"], f["lamps"]) for f in result["found"]] == [("clash", ["light.arc", "light.reader"])] * 3


# ------------------------------------------------------------------ branches and templates


@pytest.mark.parametrize(
    ("actions", "lamps"),
    [
        ([{"choose": [{"conditions": "{{ true }}", "sequence": [on("light.reader")]}], "default": [on("light.arc")]}],
         ["light.arc", "light.reader"]),
        ([{"parallel": [on("light.reader"), {"sequence": [{"delay": 1}, on("light.arc")]}]}], ["light.arc", "light.reader"]),
        ([{"repeat": {"for_each": ["a"], "sequence": [on("light.reader")]}}], ["light.reader"]),
        ([{"repeat": {"while": "{{ false }}", "sequence": [{"sequence": [on("light.reader")]}]}}], ["light.reader"]),
        ([on("light.reader"), {"stop": "done"}, on("light.arc")], ["light.reader"]),
        ([on("light.reader"), {"if": "{{ x }}", "then": [{"stop": ""}]}, on("light.arc")], ["light.arc", "light.reader"]),
        ([on("light.reader"), {"if": "{{ x }}", "then": [{"stop": ""}], "else": [{"stop": ""}]}, on("light.arc")],
         ["light.reader"]),
        ([on("light.reader"), {**on("light.arc"), "enabled": False}], ["light.reader"]),
        ([on("light.reader"), {"repeat": {"count": 0, "sequence": [on("light.arc")]}}], ["light.reader"]),
        ([{"choose": [{"conditions": {"condition": "trigger", "id": "none"}, "sequence": [on("light.arc")]}]},
          on("light.reader")], ["light.reader"]),
    ],
)  # fmt: skip
async def test_branches(house: House, actions: list, lamps: list[str]) -> None:
    entry = await house.one(automation(EVENING, actions=actions))
    assert (entry["verdict"], entry["lamps"]) == ("clash", lamps)


@pytest.mark.parametrize(
    "action",
    [
        {"action": "light.turn_on", "target": {"entity_id": "{{ 'light.arc' }}"}},
        {"action": "light.turn_on", "target": {"entity_id": ["light.reader", "{{ x }}"]}},
        {"action": "light.turn_on", "target": {"area_id": "{{ 'kitchen' }}"}},
        {"action": "light.turn_on", "target": "{{ {'entity_id': 'light.arc'} }}"},
        {"action": "light.turn_on", "data": "{{ x }}"},
        {"action": "{{ x }}", "target": {"entity_id": "light.arc"}},
        {"action": "light.turn_{{ x }}", "target": {"entity_id": "{{ y }}"}},
        {"action": "light.turn_on", "target": {"entity_id": "light.arc"}, "enabled": "{{ x }}"},
        {"action": "lifx.set_state", "target": {"entity_id": "light.arc"}},
        {"action": "adaptive_lighting.apply", "data": {"lights": ["light.arc"]}},
        {"action": "script.turn_on", "target": {"entity_id": "{{ x }}"}},
        {"action": "scene.turn_on", "target": {"entity_id": "{{ x }}"}},
        {"action": "conversation.process", "data": {"text": "lights on"}},
    ],
)  # fmt: skip
async def test_what_cannot_be_read_is_unsure(house: House, action: dict) -> None:
    entry = await house.one(automation(EVENING, actions=[action, on("light.hallway")]))
    assert entry["verdict"] == "unsure"
    assert "match" not in entry


@pytest.mark.parametrize(
    "action",
    [
        {"action": "notify.{{ who }}", "data": {"message": "x"}},
        {"action": "switch.turn_on", "target": {"entity_id": "switch.coffee"}},
        {"action": "media_player.media_play", "target": {"entity_id": "media_player.tv"}},
        {"event": "something"},
    ],
)
async def test_readable_extras_are_more(house: House, action: dict) -> None:
    entry = await house.one(automation(EVENING, actions=[on("light.hallway"), action]))
    assert entry["verdict"] == "more" and len(entry["also"]) == 1


async def test_broken_blueprint_and_templates(house: House, tmp_path: Any) -> None:
    folder = tmp_path / "blueprints" / "automation" / "test"
    folder.mkdir(parents=True)
    (folder / "lamp.yaml").write_text(
        "blueprint:\n  name: Lamp\n  domain: automation\n  input:\n    lamp:\n    sensor:\n"
        "triggers:\n  - trigger: state\n    entity_id: !input sensor\n    to: 'on'\n"
        "actions:\n  - action: light.turn_on\n    target: !input lamp\n",
        encoding="utf-8",
    )
    result = await house.find(
        {"use_blueprint": {"path": "test/lamp.yaml",
                           "input": {"lamp": {"area_id": "hallway"}, "sensor": "binary_sensor.hallway_motion"}}},
        {"use_blueprint": {"path": "test/gone.yaml", "input": {"lamp": "light.arc"}}},
        {"use_blueprint": {"path": "test/gone.yaml", "input": {"door": "binary_sensor.front_door"}}},
        automation({"trigger": "nonsense"}, actions=[on("light.reader")]),
        automation(MOTION, actions=[{"nonsense": 1}]),
        automation(SMOKE, actions=[on("light.reader"), {"nonsense": 1}]),
    )  # fmt: skip
    by_id = {f["entity_id"]: f for f in result["found"]}
    blueprint = by_id["automation.case_0"]
    assert (blueprint["verdict"], blueprint["lamps"], blueprint["match"]) == (
        "clash",
        ["light.hallway"],
        {"by": "motion"},
    )
    verdicts = sorted((f["verdict"], tuple(f["lamps"]), f["enabled"]) for f in result["found"] if f is not blueprint)
    assert verdicts == [("safety", (), False), ("unsure", (), False), ("unsure", (), False)]


async def test_disabled_is_off_and_initial_state_comes_back(house: House) -> None:
    result = await house.find(
        automation(EVENING, actions=[on("light.reader")], initial_state=False),
        automation(EVENING, actions=[on("light.reader")], initial_state=True),
    )
    assert [(f["verdict"], f["enabled"], f["returns"], f["lamps"]) for f in result["found"]] == [
        ("off", False, False, ["light.reader"]),
        ("clash", True, True, ["light.reader"]),
    ]
    assert [v["entity_id"] for v in result["learned"]] == ["automation.case_1"]


async def test_an_unexpected_problem_is_counted_and_the_others_are_read(
    house: House, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    original = read.Reader._do_delay

    def broken(self: read.Reader, *args: Any) -> None:
        raise KeyError("light.reader")

    monkeypatch.setattr(read.Reader, "_do_delay", broken)
    with caplog.at_level(logging.WARNING):
        result = await house.find(
            automation(EVENING, actions=[{"delay": 1}, on("light.reader")], alias="Secret name"),
            automation(EVENING, actions=[on("light.arc")]),
        )
    monkeypatch.setattr(read.Reader, "_do_delay", original)
    assert {f["name"]: f["verdict"] for f in result["found"]} == {"Secret name": "unsure", "Case 1": "clash"}
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("custom_components.tars")]
    assert ours == ["Could not fully read 1 automations: KeyError"]


# ------------------------------------------------------------------ what really happened


def change(lamp: str, by: str | None, ago: timedelta, on: bool = True, user: bool = False) -> dict[str, Any]:
    return {"lamp": lamp, "by": by, "at": (dt_util.now() - ago).isoformat(), "on": on, "user": user}


async def test_history_makes_a_hint_certain_for_this_lamp(house: House) -> None:
    result = await house.find(
        automation(EVENING, actions=[{"action": "light.turn_on", "target": {"entity_id": "{{ 'light.arc' }}"}}]),
        automation(
            EVENING, actions=[{"action": "light.turn_on", "target": {"entity_id": "light.arc"}, "enabled": "{{ x }}"}]
        ),
        history=[
            change("light.arc", "automation.case_0", timedelta(days=1)),
            change("light.reader", "automation.case_0", timedelta(days=1)),
            change("light.arc", "automation.case_1", timedelta(days=2)),
        ],
    )
    first, second = result["found"]
    # there may be others behind the template, so it stays open
    assert (first["verdict"], first["lamps"], first["runs"]) == ("unsure", ["light.arc", "light.reader"], 1)
    assert (second["verdict"], second["lamps"]) == ("clash", ["light.arc"])


async def test_a_lamp_that_is_not_written_makes_it_unsure(house: House) -> None:
    """Everything is written down, and still it switched another one: TARS does not understand it."""
    entry = await house.one(
        automation(EVENING, actions=[on("light.reader")]),
        history=[change("light.arc", "automation.case_0", timedelta(days=1))],
    )
    assert (entry["verdict"], entry["lamps"]) == ("unsure", ["light.arc", "light.reader"])


async def test_nothing_is_learned_from_what_has_not_run(house: House) -> None:
    result = await house.find(automation(EVENING, actions=[on("light.reader")]), history=[])
    assert result["found"][0]["runs"] == 0 and result["learned"] == []


async def test_the_one_that_ran_more_often_wins(house: House) -> None:
    history = [change("light.reader", "automation.case_1", timedelta(days=d)) for d in (1, 2, 3)]
    history.append(change("light.reader", "automation.case_0", timedelta(days=1, hours=1)))
    result = await house.find(
        automation(EVENING, actions=[on("light.reader")]),
        automation({"trigger": "time", "at": "20:00"}, actions=[on("light.reader")]),
        history=history,
    )
    assert [(v["at"], v["entity_id"]) for v in result["learned"]] == [(1200, "automation.case_1")]


async def test_something_else_switches(house: House) -> None:
    def at(days: int, hour: int, minute: int) -> str:
        return (dt_util.now() - timedelta(days=days)).replace(hour=hour, minute=minute).isoformat()

    history = [
        {"lamp": "light.terrace", "by": None, "at": at(d, 22, d), "on": False, "user": False} for d in range(1, 5)
    ]
    history += [
        {"lamp": "light.arc", "by": None, "at": at(d, 8 + 4 * d, 0), "on": True, "user": False} for d in range(1, 4)
    ]
    # twice is no pattern, a person is known, and an echo of a known change is nobody else
    history += [{"lamp": "light.reader", "by": None, "at": at(d, 9, 0), "on": True, "user": False} for d in (1, 2)]
    history += [{"lamp": "light.kitchen", "by": None, "at": at(d, 9, 0), "on": True, "user": True} for d in (1, 2, 3)]
    for d in (1, 2, 3):
        history.append({"lamp": "light.hallway", "by": "automation.x", "at": at(d, 9, 0), "on": True, "user": False})
        history.append({"lamp": "light.hallway", "by": None, "at": at(d, 9, 0), "on": True, "user": False})
    found = (await house.find(history=history))["found"]
    assert [(f["lamps"], f["verdict"], f["from"], f["does"]) for f in found] == [
        (["light.arc"], "other", "outside", "Something else switches this lamp."),
        (["light.terrace"], "other", "outside", "It mostly goes off around 22:05."),
    ] or [(f["lamps"][0], f["does"][:12]) for f in found] == [
        ("light.arc", "Something el"),
        ("light.terrace", "It mostly go"),
    ]


async def test_quiet_hours_without_any_lamp(house: House) -> None:
    def phones(at: str, command: str) -> dict[str, Any]:
        return automation(
            {"trigger": "time", "at": at},
            actions=[
                {"action": "notify.mobile_app_sam", "data": {"message": "command_dnd", "data": {"command": command}}}
            ],
        )

    result = await house.find(phones("22:15", "priority_only"), phones("06:30", "off"))
    assert result["found"] == []
    assert [(v["what"], v["start"], v["end"]) for v in result["learned"]] == [("quiet", 1335, 390)]


async def test_switches_of_hue_and_adaptive_lighting(house: House) -> None:
    house.add("switch.bridge_wake", platform="hue", state="on", original_name="Automation: Wake up")
    house.add("switch.bridge_motion", platform="hue", state="on", original_name="Motion sensor")
    entry = MockEntry(house.hass, "adaptive_lighting", {"lights": ["light.reader", "light.arc"]})
    house.add("switch.adaptive_living", platform="adaptive_lighting", state="on", config_entry=entry)
    house.hass.states.async_set("switch.adaptive_living", "on")
    found = (await house.find())["found"]
    assert [(f["entity_id"], f["verdict"], f["from"], f["lamps"]) for f in found] == [
        ("switch.adaptive_living", "clash", "ha", ["light.arc", "light.reader"]),
        ("switch.bridge_wake", "unsure", "hue", []),
    ]
    assert found[0]["match"] == {"by": "curve"} and found[1]["name"] == "Wake up"


async def test_an_alarm_passed_on_stays_safety(house: House) -> None:
    result = await house.find(
        automation(
            SMOKE,
            actions=[
                {"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.guest_mode"}},
                {"event": "fire_alarm"},
            ],
        ),
        automation(
            {"trigger": "state", "entity_id": "input_boolean.guest_mode", "to": "on"}, actions=[on("light.reader")]
        ),
        automation({"trigger": "event", "event_type": "fire_alarm"}, actions=[on("light.arc")]),
    )
    assert [f["verdict"] for f in result["found"]] == ["safety", "safety"]


async def test_a_helper_button_that_resets_itself_is_still_by_hand(house: House) -> None:
    entry = await house.one(
        automation(
            {"trigger": "state", "entity_id": "input_boolean.guest_mode", "to": "on"},
            actions=[
                on("light.reader"),
                {"action": "input_boolean.turn_off", "target": {"entity_id": "input_boolean.guest_mode"}},
            ],
        )
    )
    assert entry["verdict"] == "hand"


@pytest.mark.parametrize(
    "actions",
    [
        [{"condition": "trigger", "id": "nobody"}, on("light.reader")],
        [{"if": [{"condition": "trigger", "id": "nobody"}], "then": [{"action": "script.on"}]}],
    ],
)
async def test_what_no_trigger_reaches_is_not_certain(house: House, actions: list) -> None:
    assert (
        await house.one(automation(EVENING, actions=actions), scripts={"on": {"sequence": [on("light.reader")]}})
        is None
    )


async def test_the_other_side_of_a_workday_is_not_every_day(house: House) -> None:
    result = await house.find(
        automation(
            EVENING,
            actions=[
                {
                    "if": [{"condition": "time", "weekday": ["sat", "sun"]}],
                    "then": [{"delay": 1}],
                    "else": [on("light.reader")],
                }
            ],
        )
    )
    assert result["found"][0]["verdict"] == "clash" and result["learned"] == []


async def test_yaml_without_an_id_and_missing_scripts(house: House) -> None:
    assert await async_setup_component(
        house.hass,
        "automation",
        {"automation": [
            {"alias": "No id", **automation(EVENING, actions=[on("light.reader")])},
            {"alias": "Calls nothing", **automation(EVENING, actions=[{"action": "script.turn_on",
                                                                     "target": {"entity_id": "script.gone"}}])},
        ]},
    )  # fmt: skip
    found = async_find(house.hass, house.settings)["found"]
    assert [(f["id"], f["verdict"]) for f in found] == [("automation.no_id", "clash")]


async def test_locking_up_at_night_is_not_passed_on(house: House) -> None:
    result = await house.find(
        automation(
            EVENING,
            actions=[
                {"action": "lock.lock", "target": {"entity_id": "lock.front"}},
                {"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.guest_mode"}},
            ],
        ),
        automation(
            {"trigger": "state", "entity_id": "input_boolean.guest_mode", "to": "on"}, actions=[off("light.reader")]
        ),
    )
    assert [f["verdict"] for f in result["found"]] == ["clash"]


async def test_a_switched_off_writer_leaves_the_helper_to_the_hand(house: House) -> None:
    result = await house.find(
        automation(
            MOTION,
            actions=[{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.guest_mode"}}],
            initial_state=False,
        ),
        automation(
            {"trigger": "state", "entity_id": "input_boolean.guest_mode", "to": "on"}, actions=[on("light.reader")]
        ),
    )
    assert [f["verdict"] for f in result["found"]] == ["hand"]


async def test_a_trigger_that_a_template_switches_on_is_uncertain(house: House) -> None:
    entry = await house.one(automation({**EVENING, "enabled": "{{ false }}"}, actions=[on("light.reader")]))
    assert entry is None or (entry["verdict"], entry["lamps"]) == ("unsure", [])


async def test_stopping_on_some_days_leaves_no_word_for_the_rest(house: House) -> None:
    result = await house.find(
        automation(
            EVENING,
            actions=[
                {"if": [{"condition": "time", "weekday": ["sat", "sun"]}], "then": [{"stop": "weekend"}]},
                on("light.reader"),
            ],
        )
    )
    assert result["found"][0]["verdict"] == "clash" and result["learned"] == []


async def test_a_toggled_area_reaches_the_water_valve(house: House) -> None:
    house.add("valve.water", "kitchen")
    entry = await house.one(
        automation(EVENING, actions=[{"action": "homeassistant.toggle", "target": {"area_id": "kitchen"}}])
    )
    assert entry["verdict"] == "safety"


async def test_what_tars_switched_off_itself_is_not_off_already(house: House) -> None:
    house.add("switch.adaptive_living", platform="adaptive_lighting",
              config_entry=MockEntry(house.hass, "adaptive_lighting", {"lights": ["light.reader"]}))  # fmt: skip
    await house.find(automation(EVENING, actions=[on("light.reader")], initial_state=False))
    for replaced, verdicts in ((set(), ["off", "off"]),
                               ({"automation.case_0", "switch.adaptive_living"}, ["clash", "clash"])):  # fmt: skip
        found = async_find(house.hass, house.settings, None, replaced)["found"]
        assert [f["verdict"] for f in found] == verdicts
        assert [f["enabled"] for f in found] == [False, False]


async def test_a_suggestion_stays_after_tars_took_over(house: House) -> None:
    """Switched off for weeks it no longer runs, and another one does, but the value taken from it is still there."""
    await house.find(
        automation(EVENING, actions=[on("light.reader")], initial_state=False),
        automation({"trigger": "time", "at": "20:00"}, actions=[on("light.reader")]),
    )
    history = [change("light.reader", "automation.case_1", timedelta(days=d)) for d in (1, 2, 3)]
    before = async_find(house.hass, house.settings, history)["learned"]
    after = async_find(house.hass, house.settings, history, {"automation.case_0"})["learned"]
    assert [(v["at"], v["entity_id"]) for v in before] == [(1200, "automation.case_1")]
    assert [(v["at"], v["entity_id"]) for v in after] == [(1140, "automation.case_0")]


async def test_what_tars_switched_off_still_sets_its_helpers(house: House) -> None:
    """The others are judged the same way before and after."""
    await house.find(
        automation(
            MOTION,
            actions=[{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.guest_mode"}}],
            initial_state=False,
        ),
        automation(
            {"trigger": "state", "entity_id": "input_boolean.guest_mode", "to": "on"}, actions=[on("light.reader")]
        ),
    )
    found = async_find(house.hass, house.settings, None, {"automation.case_0"})["found"]
    assert [f["verdict"] for f in found] == ["clash"]


# ------------------------------------------------------------------ speed


async def test_300_automations_take_less_than_a_second(house: House) -> None:
    scripts = {"a": {"sequence": [on("light.reader"), {"action": "script.b"}]}, "b": {"sequence": [off("light.arc")]}}
    many = [
        automation(
            MOTION,
            EVENING,
            conditions=[{"condition": "state", "entity_id": "input_boolean.guest_mode", "state": "off"}],
            actions=[
                {"action": "light.turn_on", "target": {"area_id": "living_room"}},
                {"choose": [{"conditions": "{{ true }}", "sequence": [{"action": "script.a"}, {"delay": 60}]}]},
                {"action": "light.turn_off", "target": {"floor_id": "upper"}},
                {"action": "notify.x", "data": {"message": "x"}},
            ],
        )
        for _ in range(300)
    ]
    await house.find(*many, scripts=scripts)
    # the clock of the event loop keeps running, the others are frozen for the test
    start = house.hass.loop.time()
    result = async_find(house.hass, house.settings, None)
    taken = house.hass.loop.time() - start
    print(f"\n300 automations: {taken * 1000:.0f} ms")
    assert len(result["found"]) == 300 and taken < 1 * SLOWER


# ------------------------------------------------------------------ thousands of random automations


def _lamp_blocks() -> list[tuple[dict[str, Any], set[str], bool]]:
    """(a step, the lamps it can switch, whether it is written plainly)"""
    living = {"light.reader", "light.arc"}
    return [
        (on("light.reader"), {"light.reader"}, True),
        (off("light.kitchen", "light.hallway"), {"light.kitchen", "light.hallway"}, True),
        ({"action": "light.turn_on", "target": {"area_id": "living_room"}}, living, True),
        ({"action": "light.turn_off", "target": {"label_id": "cosy"}}, living, True),
        ({"action": "light.turn_on", "target": {"floor_id": "upper"}}, {"light.bed_left", "light.bed_right"}, True),
        ({"action": "switch.turn_on", "target": {"area_id": "terrace"}}, {"switch.string_lights"}, True),
        ({"action": "homeassistant.turn_off", "target": {"area_id": "terrace"}},
         {"light.terrace", "switch.string_lights"}, True),
        ({"scene": "scene.movie"}, {"light.bed_left"}, True),
        ({"action": "script.kitchen"}, {"light.kitchen"}, True),
        ({"action": "script.turn_on", "target": {"entity_id": "script.circle"}}, {"light.arc"}, True),
        # templates: what they switch at run time, never what they only read
        ({"action": "light.turn_on", "target": {"entity_id":
          "{{ 'light.arc' if is_state('light.bed_right', 'on') else 'light.hallway' }}"}},
         {"light.arc", "light.hallway"}, False),
        ({"action": "light.turn_on", "target": {"entity_id": "light.reader"}, "enabled": "{{ x }}"}, {"light.reader"}, False),
        ({"action": "{{ 'light.turn_on' }}", "target": {"entity_id": "light.terrace"}}, {"light.terrace"}, False),
    ]  # fmt: skip


def _nothing_blocks() -> list[dict[str, Any]]:
    """Steps that switch no lamp, whatever they mention."""
    return [
        {**on("light.bed_right"), "enabled": False},
        {"action": "light.turn_on", "target": {"entity_id": "switch.string_lights"}},
        {"action": "switch.turn_on", "target": {"entity_id": "light.bed_right"}},
        on("light.not_there"),
        {"repeat": {"count": 0, "sequence": [on("light.bed_right")]}},
        {"action": "scene.create", "data": {"scene_id": "x", "snapshot_entities": ["light.bed_right"]}},
        {"action": "script.turn_off", "target": {"entity_id": "script.kitchen"}},
        {"action": "logbook.log", "data": {"name": "x", "message": "{{ states('light.bed_right') }}"}},
        {"if": [{"condition": "state", "entity_id": "light.bed_right", "state": "on"}], "then": [{"delay": 1}]},
        {"choose": [{"conditions": {"condition": "trigger", "id": "nobody"}, "sequence": [on("light.bed_right")]}]},
        {"delay": {"seconds": 5}},
        {"variables": {"lamp": "light.bed_right"}},
    ]  # fmt: skip


def _wrap(rng: random.Random, step: dict[str, Any]) -> dict[str, Any]:
    kind = rng.choice(("plain", "plain", "choose", "default", "then", "else", "repeat", "parallel", "sequence"))
    if kind == "choose":
        return {"choose": [{"conditions": "{{ x }}", "sequence": [step]}]}
    if kind == "default":
        return {"choose": [{"conditions": "{{ x }}", "sequence": [{"delay": 1}]}], "default": [step]}
    if kind == "then":
        return {"if": "{{ x }}", "then": [step]}
    if kind == "else":
        return {"if": "{{ x }}", "then": [{"delay": 1}], "else": [step]}
    if kind == "repeat":
        return {"repeat": {"count": 2, "sequence": [step]}}
    if kind == "parallel":
        return {"parallel": [step, {"delay": 1}]}
    if kind == "sequence":
        return {"sequence": [step]}
    return step


async def test_thousands_of_random_automations(house: House) -> None:
    rng = random.Random(20260610)
    automatic = [MOTION, EVENING, {"trigger": "sun", "event": "sunset"}, still(3)]
    by_hand = [BUTTON, {"trigger": "state", "entity_id": "input_boolean.guest_mode"}]
    danger = [
        SMOKE,
        {"trigger": "state", "entity_id": "lock.front"},
        {"trigger": "state", "entity_id": "alarm_control_panel.house"},
    ]
    effects = [
        {"action": "cover.close_cover", "target": {"entity_id": "cover.blind"}},
        {"action": "media_player.turn_off", "target": {"entity_id": "media_player.tv"}},
    ]
    harm = [
        {"action": "siren.turn_on", "target": {"entity_id": "siren.attic"}},
        {"action": "lock.unlock", "target": {"entity_id": "lock.front"}},
    ]
    configs, truths = [], []
    for _ in range(3000):
        truth = {"lamps": set(), "safety": False, "hand": True, "plain": True}
        triggers = []
        for _ in range(rng.randint(1, 3)):
            pool = rng.choices((automatic, by_hand, danger), weights=(75, 20, 5))[0]
            triggers.append(rng.choice(pool))
            truth["hand"] &= pool is by_hand
            truth["safety"] |= pool is danger
            truth["plain"] &= pool is automatic
        steps = []
        for _ in range(rng.randint(1, 4)):
            roll = rng.random()
            if roll < 0.55:
                step, lamps, plain = rng.choice(_lamp_blocks())
                truth["lamps"] |= lamps
                truth["plain"] &= plain
                steps.append(_wrap(rng, step))
            elif roll < 0.88:
                steps.append(_wrap(rng, rng.choice(_nothing_blocks())))
            elif roll < 0.96:
                truth["plain"] = False
                steps.append(_wrap(rng, rng.choice(effects)))
            else:
                truth["plain"], truth["safety"] = False, True
                steps.append(_wrap(rng, rng.choice(harm)))
        configs.append(automation(*triggers, actions=steps))
        truths.append(truth)

    result = await house.find(
        *configs,
        scripts={
            "kitchen": {"sequence": [on("light.kitchen")]},
            "circle": {
                "sequence": [on("light.arc"), {"action": "script.turn_on", "target": {"entity_id": "script.circle"}}]
            },
        },
        scenes=[{"name": "movie", "entities": {"light.bed_left": "on"}}],
    )
    found = {f["entity_id"]: f for f in result["found"]}
    recognised = 0
    for number, truth in enumerate(truths):
        entry = found.get(f"automation.case_{number}")
        config = configs[number]
        if entry is None:
            assert not truth["lamps"], config
            continue
        assert set(entry["lamps"]) <= truth["lamps"], (config, entry)
        if truth["safety"]:
            assert entry["verdict"] == "safety", (config, entry)
        elif truth["hand"]:
            assert entry["verdict"] == "hand", (config, entry)
        elif truth["plain"] and truth["lamps"]:
            got = (entry["verdict"], sorted(entry["lamps"]), entry.get("also"), sorted(truth["lamps"]), config)
            assert got[0] == "clash" and set(entry["lamps"]) == truth["lamps"], got
            recognised += 1
    assert recognised > 500
