"""Layer 4: every reason not to switch, and why a lamp is as it is."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any
from unittest.mock import ANY

import pytest
from homeassistant.core import Context, Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from house import House as Flat
from house import timers

from custom_components.tars.layers.automatic import AutomaticLayer, Order
from custom_components.tars.store import Memory, SettingsStore


class Mode:
    state: str | None = "normal"


class Hold:
    def __init__(self) -> None:
        self.rooms: set[str] = set()

    def is_held(self, room: str) -> bool:
        return room in self.rooms


class House:
    """Invented lamps with their switching actions, and what was asked of them."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.calls: list[tuple[str, str, list[str], dict[str, Any], Context]] = []
        self.broken: set[str] = set()
        self.silent: set[str] = set()
        for domain in ("light", "switch"):
            for service in ("turn_on", "turn_off"):
                hass.services.async_register(domain, service, self._switch)

    def add(self, name: str, domain: str = "light", state: str = "off") -> str:
        """A lamp in the registry. Returns the id the settings use."""
        entry = er.async_get(self.hass).async_get_or_create(domain, "test", name, object_id_base=name)
        self.hass.states.async_set(entry.entity_id, state)
        return entry.id

    async def _switch(self, call: ServiceCall) -> None:
        entity_ids = call.data["entity_id"]
        values = {key: value for key, value in call.data.items() if key != "entity_id"}
        self.calls.append((call.domain, call.service, list(entity_ids), values, call.context))
        state = "on" if call.service == "turn_on" else "off"
        # as Home Assistant does it: every entity is served, then the first error is raised
        for entity_id in entity_ids:
            if entity_id not in self.broken and entity_id not in self.silent:
                self.hass.states.async_set(entity_id, state, values, context=call.context)
        if broken := self.broken.intersection(entity_ids):
            raise HomeAssistantError(f"cannot reach {sorted(broken)}")


class Home:
    def __init__(self, hass: HomeAssistant, settings: dict[str, Any]) -> None:
        self.hass, self.settings = hass, settings
        self.house = House(hass)
        self.store, self.memory = SettingsStore(hass), Memory(hass)
        self.mode, self.hold = Mode(), Hold()
        self.layer = AutomaticLayer(hass, self.store, self.memory, self.mode, None, self.hold)
        self.sofa = self.house.add("couch")
        self.spot = self.house.add("spot")
        self.kitchen = self.house.add("counter")
        self.socket = self.house.add("string_lights", "switch")
        self.freezer = self.house.add("freezer", "switch")
        settings["devices"] = {
            self.sofa: {"room": "living_room"},
            self.spot: {"room": "living_room"},
            self.kitchen: {"room": "kitchen"},
            self.socket: {"room": "terrace", "lamp": True},
            self.freezer: {"room": "kitchen"},
        }

    async def save(self, done: bool = True) -> None:
        await self.store.async_save(self.settings, self.store.revision)
        await self.store.async_set_place({"page": "done", "done": done})

    async def switch(self, lamps: list[str], on: bool = True, **kwargs: Any) -> list[str]:
        return await self.layer.async_switch(lamps, on, kwargs.pop("reason", "motion"), **kwargs)


def entity(hass: HomeAssistant, lamp: str) -> str:
    return er.async_get(hass).async_get(lamp).entity_id


def listeners(hass: HomeAssistant) -> dict[str, int]:
    # the last one belongs to the memory, which saves when Home Assistant stops
    return {event: count for event, count in hass.bus.async_listeners().items() if event != "homeassistant_final_write"}


@pytest.fixture
async def home(hass: HomeAssistant, settings: dict[str, Any]):
    home = Home(hass, settings)
    await home.layer.async_start()
    yield home
    await home.layer.async_stop()


async def test_switches_and_remembers_why(hass: HomeAssistant, home: Home, clock) -> None:
    await home.save()
    changes: list[str] = []
    home.layer.async_listen(lambda: changes.append(home.layer.state))

    done = await home.switch([home.sofa], data={"brightness_pct": 40, "color_temp_kelvin": 2700, "other": 1})

    assert done == [home.sofa]
    [(domain, service, ids, values, context)] = home.house.calls
    assert (domain, service, ids) == ("light", "turn_on", [entity(hass, home.sofa)])
    assert values == {"brightness_pct": 40, "color_temp_kelvin": 2700, "transition": 1}
    assert context.user_id is None and context.parent_id is None
    why = home.layer.why(home.sofa)
    assert (why["reason"], why["on"]) == ("motion", True)
    assert datetime.fromisoformat(why["at"]) == clock.now
    assert home.layer.state == "1" and home.layer.attributes == {}
    assert changes[-1] == "1"


async def test_off_only_fades_and_one_call_per_domain(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    lamps = [home.sofa, home.socket, home.spot]

    assert await home.switch(lamps, data={"brightness_pct": 40}) == lamps
    assert [(c[0], c[1], len(c[2]), c[3]) for c in home.house.calls] == [
        ("light", "turn_on", 2, {"brightness_pct": 40, "transition": 1}),
        ("switch", "turn_on", 1, {}),
    ]
    assert len({c[4].id for c in home.house.calls}) == 1
    assert home.layer.state == "3"

    home.house.calls.clear()
    assert await home.switch(lamps, on=False, data={"brightness_pct": 40}, reason="nobody") == lamps
    assert [(c[1], c[3]) for c in home.house.calls] == [("turn_off", {"transition": 3}), ("turn_off", {})]
    assert home.layer.why(home.sofa)["reason"] == "nobody"
    assert home.layer.why(home.sofa)["on"] is False
    assert home.layer.state == "0"


async def test_not_before_tars_is_started(home: Home) -> None:
    assert await home.switch([home.sofa], urgent=True) == []  # nothing saved
    await home.save(done=False)
    assert await home.switch([home.sofa], urgent=True) == []
    assert home.house.calls == []


@pytest.mark.parametrize(
    "placed",
    [None, {}, {"room": "cellar"}, {"room": "living_room", "hidden": True}],
    ids=["not in the settings", "no room", "room is gone", "hidden"],
)
async def test_only_lamps_of_a_room(home: Home, placed: dict[str, Any] | None) -> None:
    await home.save()
    # changed behind the back of the check, which refuses some of these
    devices = home.store.settings["devices"]
    if placed is None:
        del devices[home.sofa]
    else:
        devices[home.sofa] = placed

    assert await home.switch([home.sofa, home.kitchen], urgent=True) == [home.kitchen]
    assert home.layer.why(home.sofa) is None


async def test_a_socket_without_a_lamp_and_other_things_are_never_switched(hass: HomeAssistant, home: Home) -> None:
    blind = home.house.add("blind", "cover")
    home.settings["devices"][blind] = {"room": "living_room", "lamp": True}
    await home.save()

    assert await home.switch([home.freezer, blind], urgent=True) == []
    assert await home.switch([home.freezer], on=False) == []
    assert home.house.calls == []


async def test_what_somebody_says_about_a_socket_of_hue_counts(hass: HomeAssistant, home: Home) -> None:
    """Hue shows it as a light, so it is one. Unless the person says that there is no lamp in it."""
    home.settings["devices"][home.spot] = {"room": "living_room", "lamp": False}
    home.settings["options"]["timer"]["devices"] = [home.sofa, home.spot]
    await home.save()
    assert await home.switch([home.sofa, home.spot], urgent=True) == [home.sofa]
    home.house.calls.clear()
    # and the timer the other way round
    hass.states.async_set(entity(hass, home.spot), "on")
    assert not await home.layer.async_end(home.sofa, "timer")
    assert await home.layer.async_end(home.spot, "timer")
    assert [(c[0], c[1], c[2], c[3]) for c in home.house.calls] == [("light", "turn_off", [entity(hass, home.spot)], {})]


async def test_lamps_that_are_gone(hass: HomeAssistant, home: Home) -> None:
    hass.states.async_set(entity(hass, home.sofa), "unavailable")
    hass.states.async_remove(entity(hass, home.spot))
    removed = home.house.add("old")
    home.settings["devices"][removed] = {"room": "kitchen"}
    hass.states.async_remove(entity(hass, removed))
    er.async_get(hass).async_remove(entity(hass, removed))
    home.settings["devices"]["light.never_was"] = {"room": "kitchen"}
    await home.save()

    assert await home.switch([home.sofa, home.spot, removed, "light.never_was", home.kitchen]) == [home.kitchen]
    assert [c[2] for c in home.house.calls] == [[entity(hass, home.kitchen)]]


async def test_lamp_without_registry_entry_and_twice_in_the_list(hass: HomeAssistant, home: Home) -> None:
    hass.states.async_set("light.plain", "off")
    home.settings["devices"]["light.plain"] = {"room": "kitchen"}
    await home.save()

    assert await home.switch(["light.plain", "light.plain"]) == ["light.plain"]
    assert home.house.calls[0][2] == ["light.plain"]


async def test_kept_by_another_automation(home: Home) -> None:
    await home.save()
    home.layer.kept = {home.sofa}

    assert await home.switch([home.sofa, home.spot]) == [home.spot]
    assert await home.switch([home.sofa], urgent=True) == []
    home.mode.state = "away"
    assert await home.switch([home.sofa]) == []


async def test_hold(home: Home) -> None:
    await home.save()
    home.hold.rooms = {"living_room"}

    assert await home.switch([home.sofa, home.kitchen]) == [home.kitchen]
    assert await home.switch([home.sofa, home.kitchen], on=False) == [home.kitchen]
    assert await home.switch([home.sofa], urgent=True) == [home.sofa]
    home.mode.state = "holiday"
    assert await home.switch([home.spot]) == []
    home.mode.state = "away"
    assert await home.switch([home.spot]) == [home.spot]


async def test_one_broken_lamp(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    home.house.broken = {entity(hass, home.spot)}

    assert await home.switch([home.sofa, home.spot, home.kitchen, home.socket]) == [
        home.sofa,
        home.kitchen,
        home.socket,
    ]
    assert home.layer.why(home.spot) is None
    assert home.layer.why(home.sofa)["on"] is True
    assert home.layer.state == "3"


async def test_a_failed_switch_keeps_the_old_reason(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    await home.switch([home.sofa], reason="wake")
    home.house.broken = {entity(hass, home.sofa)}

    assert await home.switch([home.sofa], on=False, reason="nobody") == []
    assert home.layer.why(home.sofa)["reason"] == "wake"
    assert home.layer.state == "1"


async def test_missing_action(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    hass.services.async_remove("switch", "turn_on")

    assert await home.switch([home.socket, home.sofa]) == [home.sofa]


@pytest.mark.parametrize("who", [Context(user_id="somebody"), Context()], ids=["in the app", "at the lamp"])
async def test_somebody_else_afterwards(hass: HomeAssistant, home: Home, who: Context) -> None:
    await home.save()
    await home.switch([home.sofa, home.spot])
    changes: list[str] = []
    home.layer.async_listen(lambda: changes.append(home.layer.state))

    hass.states.async_set(entity(hass, home.sofa), "off", context=who)
    await hass.async_block_till_done()

    assert home.layer.why(home.sofa) is None
    assert home.layer.why(home.spot) is not None
    assert changes == ["1"]
    # switched back by hand: still not TARS
    hass.states.async_set(entity(hass, home.sofa), "on", context=Context())
    assert home.layer.why(home.sofa) is None
    assert home.layer.state == "1"


async def test_dimmed_or_unplugged_by_somebody_else(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    await home.switch([home.sofa, home.spot], data={"brightness_pct": 40})

    hass.states.async_set(entity(hass, home.sofa), "on", {"brightness": 200}, context=Context())
    hass.states.async_set(entity(hass, home.spot), "unavailable", context=Context())

    assert home.layer.why(home.sofa) is None
    assert home.layer.why(home.spot) is None


async def test_what_nobody_sees_is_no_change(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    await home.switch([home.sofa])

    hass.states.async_set(entity(hass, home.sofa), "on", {"friendly_name": "Renamed", "power": 7}, context=Context())

    assert home.layer.why(home.sofa)["on"] is True


async def test_parent_context_counts_as_tars(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    await home.switch([home.sofa])
    ours = home.house.calls[0][4]

    hass.states.async_set(entity(hass, home.sofa), "on", {"brightness": 99}, context=Context(parent_id=ours.id))

    assert home.layer.why(home.sofa)["on"] is True


async def test_wall_switch_right_after_tars(hass: HomeAssistant, home: Home) -> None:
    """For some seconds Home Assistant puts the context of TARS on whatever the lamp reports."""
    await home.save()
    await home.switch([home.sofa])

    hass.states.async_set(entity(hass, home.sofa), "off", context=home.house.calls[0][4])

    assert home.layer.why(home.sofa) is None


async def test_a_slow_lamp_answers_late(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    home.house.silent = {entity(hass, home.sofa)}
    await home.switch([home.sofa])
    assert home.layer.state == "0"  # not on yet
    first = home.house.calls[0][4]
    await home.switch([home.sofa], data={"brightness_pct": 80}, reason="wake")

    hass.states.async_set(entity(hass, home.sofa), "on", {"brightness": 100}, context=first)

    assert home.layer.why(home.sofa)["reason"] == "wake"
    assert home.layer.state == "1"


@pytest.mark.parametrize("fails", [False, True])
async def test_somebody_else_while_the_call_runs(hass: HomeAssistant, home: Home, fails: bool) -> None:
    await home.save()
    await home.switch([home.sofa], reason="wake")

    async def meddled(call: ServiceCall) -> None:
        hass.states.async_set(entity(hass, home.sofa), "unavailable", context=Context(user_id="somebody"))
        if fails:
            raise HomeAssistantError("gone")

    hass.services.async_register("light", "turn_off", meddled)
    await home.switch([home.sofa], on=False)

    assert home.layer.why(home.sofa) is None  # neither the new nor the old reason comes back


async def test_removed_lamp_is_forgotten(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    await home.switch([home.sofa])

    hass.states.async_remove(entity(hass, home.sofa))

    assert home.layer.why(home.sofa) is None
    assert home.layer.state == "0"


async def test_nothing_is_left_after_stop(hass: HomeAssistant, settings: dict[str, Any], clock) -> None:
    home = Home(hass, settings)
    await home.save()
    before = listeners(hass)
    await home.layer.async_start()
    await home.switch([home.sofa, home.socket])
    await home.switch([home.sofa], on=False)
    await clock.on(hours=1)

    await home.layer.async_stop()

    assert listeners(hass) == before
    assert home.layer.why(home.sofa) is None and home.layer.state == "0"


@pytest.mark.parametrize("touched", [False, True], ids=["as TARS left it", "touched in between"])
async def test_after_a_restart_only_what_is_as_tars_left_it(
    hass: HomeAssistant, home: Home, clock, touched: bool
) -> None:
    await home.save()
    await home.switch([home.sofa], data={"brightness_pct": 40}, follow=True)
    await reports(hass, home, brightness=102)
    before = home.layer.why(home.sofa)
    await home.memory.async_flush()
    await home.layer.async_stop()
    if touched:
        await reports(hass, home, brightness=255)
    await clock.on(minutes=1)

    memory = Memory(hass)
    await memory.async_load()
    fresh = AutomaticLayer(hass, home.store, memory, home.mode, None, home.hold)
    await fresh.async_start()

    assert fresh.why(home.sofa) == (None if touched else before)
    assert fresh.following == ([] if touched else [home.sofa])
    if not touched:
        # and from now on it is watched again
        await reports(hass, home, brightness=255)
        assert fresh.why(home.sofa) is None
    await fresh.async_stop()


# ------------------------------------------------------------------ who was it, with real automations and scripts

SOFA_OFF = {"action": "light.turn_off", "target": {"entity_id": "light.couch"}}


def seen(hass: HomeAssistant, home: Home) -> list[str]:
    """What `who` says about every change of the sofa, at the moment of the change. Call before TARS switches."""
    said: list[str] = []

    @callback
    def note(event: Event[Any]) -> None:
        if event.data["entity_id"] == entity(hass, home.sofa):
            said.append(home.layer.who(home.sofa, event.data["old_state"], event.data["new_state"]))

    hass.bus.async_listen("state_changed", note)
    return said


async def automate(
    hass: HomeAssistant, automations: list[dict[str, Any]], scripts: dict[str, Any] | None = None
) -> None:
    if scripts:
        assert await async_setup_component(hass, "script", {"script": scripts})
    assert await async_setup_component(hass, "automation", {"automation": automations})
    await hass.async_block_till_done()


async def settled(hass: HomeAssistant) -> None:
    """Automations that start other things are done only after a few rounds."""
    for _ in range(5):
        await asyncio.sleep(0)
        await hass.async_block_till_done(wait_background_tasks=True)


def when(event: str, *actions: dict[str, Any], name: str = "first") -> dict[str, Any]:
    return {"alias": name, "triggers": [{"trigger": "event", "event_type": event}], "actions": list(actions)}


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("automation", "other"),
        ("automation called by an automation", "other"),
        ("automation run by a person", "other"),
        ("script of a person", "hand"),
        ("script of a script of a person", "hand"),
        ("script of an automation", "other"),
        ("script of a voice assistant", "hand"),
        ("automation that passes on a press", "hand"),
    ],
)
async def test_who_is_behind_automations_and_scripts(hass: HomeAssistant, home: Home, case: str, expected: str) -> None:
    await home.save()
    said = seen(hass, home)
    await automate(
        hass,
        [
            when("go", SOFA_OFF),
            when("outer", {"event": "inner"}, name="outer"),
            when("inner", SOFA_OFF, name="inner"),
            when("go_script", {"action": "script.dark"}, name="caller"),
        ],
        {"dark": {"sequence": [SOFA_OFF]}, "wrapper": {"sequence": [{"action": "script.dark"}]}},
    )
    hass.states.async_set(entity(hass, home.sofa), "on")
    await hass.async_block_till_done()
    said.clear()
    user = await hass.auth.async_create_user("Somebody", group_ids=["system-admin"])
    person = Context(user_id=user.id)

    match case:
        case "automation":
            hass.bus.async_fire("go")
        case "automation called by an automation":
            hass.bus.async_fire("outer")
        case "automation run by a person":
            await hass.services.async_call(
                "automation", "trigger", {"entity_id": "automation.first"}, blocking=True, context=person
            )
        case "script of a person":
            await hass.services.async_call("script", "dark", blocking=True, context=person)
        case "script of a script of a person":
            await hass.services.async_call("script", "wrapper", blocking=True, context=person)
        case "script of an automation":
            hass.bus.async_fire("go_script")
        case "script of a voice assistant":
            await hass.services.async_call("script", "dark", blocking=True, context=Context())
        case "automation that passes on a press":
            home.layer.by_hand = {"automation.first"}
            hass.bus.async_fire("go", context=Context())
    await settled(hass)

    assert said == [expected]


async def test_a_press_that_is_passed_on_through_a_script(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    said = seen(hass, home)
    await automate(hass, [when("press", {"action": "script.dark"})], {"dark": {"sequence": [SOFA_OFF]}})
    home.layer.by_hand = {"automation.first"}
    hass.states.async_set(entity(hass, home.sofa), "on")
    await hass.async_block_till_done()
    said.clear()

    # as a button does it: the change that triggers carries a context of its own
    hass.bus.async_fire("press", context=Context())
    await settled(hass)

    assert said == ["hand"]


@pytest.mark.parametrize("follows", ["off", "on"], ids=["switches off what TARS had on", "dims it"])
async def test_an_automation_that_reacts_to_tars(hass: HomeAssistant, home: Home, follows: str) -> None:
    """Every automation a person builds on `tars_switched` gets the context of TARS as its parent."""
    await home.save()
    said = seen(hass, home)
    action = {"action": f"light.turn_{follows}", "target": {"entity_id": "light.couch"}}

    async def dimmed(call: ServiceCall) -> None:
        hass.states.async_set(entity(hass, home.sofa), "on", {"brightness": 20}, context=call.context)

    await automate(
        hass,
        [
            {
                "alias": "first",
                "triggers": [{"trigger": "event", "event_type": "tars_switched", "event_data": {"reason": "evening"}}],
                "actions": [action],
            }
        ],
    )
    await home.switch([home.sofa])
    said.clear()
    if follows == "on":
        hass.services.async_register("light", "turn_on", dimmed)
    await home.switch([home.kitchen], reason="evening")
    await settled(hass)

    assert said == ["other"]


# ------------------------------------------------------------------ echoes of real lamps


async def reports(hass: HomeAssistant, home: Home, **attributes: Any) -> None:
    """The sofa says once more how it is, without saying who it was."""
    hass.states.async_set(entity(hass, home.sofa), "on", attributes, context=Context())
    await hass.async_block_till_done()


TEMP = {"supported_color_modes": ["color_temp"], "color_mode": "color_temp"}


@pytest.mark.parametrize(
    ("asked", "shown"),
    [
        ({"brightness_pct": 40}, {"brightness": 101}),
        ({"brightness_pct": 1}, {"brightness": 3}),
        ({"brightness_pct": 100}, {"brightness": 254}),
        ({"color_temp_kelvin": 2700}, {**TEMP, "color_temp_kelvin": 2702}),  # 370 mired
        ({"color_temp_kelvin": 6500}, {**TEMP, "color_temp_kelvin": 6535}),  # 153 mired
    ],
    ids=["zigbee", "almost dark", "254 of 254", "mired", "cold mired"],
)
async def test_rounded_values_are_an_echo(
    hass: HomeAssistant, home: Home, clock, asked: dict[str, Any], shown: dict[str, Any]
) -> None:
    await home.save()
    await home.switch([home.sofa], data=asked)
    await clock.on(hours=1)

    await reports(hass, home, **shown)

    assert home.layer.why(home.sofa) is not None


async def test_a_lamp_that_cannot_be_as_warm_as_asked(hass: HomeAssistant, home: Home, clock) -> None:
    """Many lamps stop at 2700 K. The night asks for 2000 K, the lamp takes what it can and says so."""
    await home.save()
    hass.states.async_set(entity(hass, home.sofa), "off", {**TEMP, "min_color_temp_kelvin": 2700})
    await home.switch([home.sofa], data={"brightness_pct": 5, "color_temp_kelvin": 2000})
    await clock.on(minutes=1)

    await reports(hass, home, **TEMP, min_color_temp_kelvin=2700, color_temp_kelvin=2700, brightness=13)

    assert home.layer.why(home.sofa) is not None


async def test_a_colour_chosen_on_a_lamp_without_white(hass: HomeAssistant, home: Home, clock) -> None:
    await home.save()
    colour = {"supported_color_modes": ["xy"], "color_mode": "xy", "brightness": 102}
    await home.switch([home.sofa], data={"brightness_pct": 40, "color_temp_kelvin": 2700})
    await reports(hass, home, **colour, hs_color=(28.0, 65.0))  # what 2700 K looks like on such a lamp
    await clock.on(hours=2)

    await reports(hass, home, **colour, hs_color=(240.0, 100.0))  # blue, in the app of the maker

    assert home.layer.why(home.sofa) is None


async def test_dimmed_hours_after_a_switch_without_values(hass: HomeAssistant, home: Home, clock) -> None:
    await home.save()
    await home.switch([home.sofa])
    await reports(hass, home, brightness=255)
    await clock.on(hours=3)

    await reports(hass, home, brightness=20)  # at the wall

    assert home.layer.why(home.sofa) is None


async def test_the_echo_comes_soon_and_from_the_way_there(hass: HomeAssistant, home: Home, clock) -> None:
    await home.save()
    await home.switch([home.sofa], data={"brightness_pct": 100, "transition": 1})
    await clock.on(seconds=4)
    await reports(hass, home, brightness=128)  # still on its way
    assert home.layer.why(home.sofa) is not None
    await reports(hass, home, brightness=255)
    await clock.on(seconds=10)
    await reports(hass, home, brightness=128)  # no lamp is that late
    assert home.layer.why(home.sofa) is None


@pytest.mark.parametrize(("way", "goal"), [("up", 100), ("down", 1)])
async def test_values_on_the_way_of_a_long_fade(hass: HomeAssistant, home: Home, clock, way: str, goal: int) -> None:
    await home.save()
    hass.states.async_set(entity(hass, home.sofa), "on", {"brightness": 128})
    home.house.silent = {entity(hass, home.sofa)}
    await home.switch([home.sofa], data={"brightness_pct": goal, "transition": 60})

    for step in range(1, 7):
        await clock.on(seconds=10)
        await reports(hass, home, brightness=round(128 + (goal * 2.55 - 128) * step / 6))
        assert home.layer.why(home.sofa) is not None, step
    await clock.on(minutes=5)
    await reports(hass, home, brightness=128)  # back to before: somebody
    assert home.layer.why(home.sofa) is None


async def test_a_lamp_that_goes_out_late(hass: HomeAssistant, home: Home, clock) -> None:
    await home.save()
    await home.switch([home.sofa])
    await reports(hass, home, brightness=200)
    home.house.silent = {entity(hass, home.sofa)}
    await home.switch([home.sofa], on=False, data={"transition": 20})
    for level in (150, 90, 30):
        await clock.on(seconds=5)
        await reports(hass, home, brightness=level)
    await clock.on(minutes=2)
    hass.states.async_set(entity(hass, home.sofa), "off", context=Context())
    await hass.async_block_till_done()

    assert home.layer.why(home.sofa) == {"reason": "motion", "on": False, "at": ANY}


@pytest.mark.parametrize(
    ("after", "still"),
    [
        ({"state": "on", "attributes": {"brightness": 102}}, True),
        ({"state": "on", "attributes": {"brightness": 255}}, False),
        ({"state": "off", "attributes": {}}, False),
    ],
    ids=["as it was", "brighter", "off"],
)
async def test_a_lamp_that_comes_back(
    hass: HomeAssistant, home: Home, clock, after: dict[str, Any], still: bool
) -> None:
    await home.save()
    await home.switch([home.sofa], data={"brightness_pct": 40})
    await reports(hass, home, brightness=102)
    await clock.on(minutes=5)
    hass.states.async_set(entity(hass, home.sofa), "unavailable")
    await hass.async_block_till_done()
    assert home.layer.why(home.sofa) is None
    await clock.on(minutes=5)

    hass.states.async_set(entity(hass, home.sofa), after["state"], after["attributes"])
    await hass.async_block_till_done()

    assert (home.layer.why(home.sofa) is not None) is still


# ------------------------------------------------------------------ the light of the day, and the timer


async def test_adjust_keeps_who_when_and_why(hass: HomeAssistant, home: Home, clock) -> None:
    await home.save()
    await home.switch([home.sofa], follow=True, data={"brightness_pct": 80})
    before = home.layer.why(home.sofa)
    hass.states.async_set(entity(hass, home.spot), "on")  # somebody's own
    await clock.on(minutes=1)

    lamps = [home.sofa, home.spot, home.kitchen]
    assert await home.layer.async_adjust(lamps, {"brightness_pct": 60, "transition": 30}) == [home.sofa, home.spot]
    assert await home.layer.async_adjust(lamps, {"brightness_pct": 50, "transition": 30}) == [home.sofa, home.spot]

    assert home.layer.why(home.sofa) == before
    assert home.layer.asked(home.sofa) == {"brightness_pct": 50}
    assert home.layer.following == [home.sofa]
    assert home.layer.why(home.spot) is None and home.layer.state == "1"
    assert entity(hass, home.kitchen) not in [each for call in home.house.calls for each in call[2]]


async def test_adjust_in_a_held_room_and_after_a_hand(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    await home.switch([home.sofa], follow=True, data={"brightness_pct": 80})
    home.hold.rooms = {"living_room"}
    assert await home.layer.async_adjust([home.sofa], {"brightness_pct": 60}) == []
    assert await home.layer.async_adjust([home.sofa], {"brightness_pct": 60}, held=True) == [home.sofa]

    await reports(hass, home, brightness=10)
    hass.states.async_set(entity(hass, home.sofa), "off", context=Context())
    await hass.async_block_till_done()

    assert home.layer.following == [] and home.layer.asked(home.sofa) is None
    assert await home.layer.async_adjust([home.sofa], {"brightness_pct": 60}, held=True) == []


async def test_what_the_timer_may_switch_off(hass: HomeAssistant, home: Home) -> None:
    for service in ("turn_on", "turn_off"):
        hass.services.async_register("media_player", service, home.house._switch)
    tv = home.house.add("tv", "media_player", "playing")
    heater = home.house.add("heater", "switch", "on")
    other = home.house.add("iron", "switch", "on")
    gone = home.house.add("fan", "switch", "unavailable")
    unsure = home.house.add("kettle", "switch", "unknown")
    hidden = home.house.add("pump", "switch", "on")
    blind = home.house.add("blind", "cover", "open")
    for device in (tv, heater, other, gone, unsure, blind):
        home.settings["devices"][device] = {"room": "kitchen"}
    home.settings["devices"][hidden] = {"room": "kitchen", "hidden": True}
    home.settings["options"]["timer"]["devices"] = [tv, heater, gone, unsure, hidden, blind, "switch.never_was"]
    assert await home.layer.async_end(heater, "timer") is False  # not saved yet
    await home.save(done=False)
    assert await home.layer.async_end(heater, "timer") is False  # not started
    await home.save()

    for device in (other, gone, unsure, hidden, blind, "switch.never_was"):
        assert await home.layer.async_end(device, "timer") is False, device
    assert home.house.calls == []
    assert await home.layer.async_end(tv, "timer") is True
    home.hold.rooms = {"kitchen"}  # a person chose the time, so a hold says nothing
    assert await home.layer.async_end(heater, "timer") is True
    assert [(c[0], c[1], c[3]) for c in home.house.calls] == [
        ("media_player", "turn_off", {}),
        ("switch", "turn_off", {}),
    ]


async def test_the_timer_is_no_way_around_the_rules_for_lamps(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    home.settings["options"]["timer"]["devices"] = [home.sofa]
    await home.save()
    hass.states.async_set(entity(hass, home.sofa), "on")
    home.layer.kept = {home.sofa}

    assert await home.layer.async_end(home.sofa, "timer") is False


@pytest.mark.parametrize("seconds", [1, 4, 10])
@pytest.mark.parametrize("with_context", [True, False], ids=["with the context of TARS", "without"])
@pytest.mark.parametrize("on", [True, False], ids=["off at the wall", "on at the wall"])
async def test_the_wall_switch_soon_after_tars(
    hass: HomeAssistant, home: Home, clock, seconds: int, with_context: bool, on: bool
) -> None:
    await home.save()
    said = seen(hass, home)
    hass.states.async_set(entity(hass, home.sofa), "off" if on else "on")
    await home.switch([home.sofa], on=on)
    await clock.on(seconds=seconds)
    said.clear()

    context = home.house.calls[-1][4] if with_context else Context()
    hass.states.async_set(entity(hass, home.sofa), "off" if on else "on", context=context)
    await hass.async_block_till_done()

    assert said == ["hand"] and home.layer.why(home.sofa) is None


async def test_a_lamp_that_is_in_other_hands_by_now(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    said = seen(hass, home)
    await home.switch([home.sofa])
    home.layer.kept = {home.sofa}
    said.clear()

    hass.states.async_set(entity(hass, home.sofa), "off", context=Context())  # nobody's name: the other one
    hass.states.async_set(entity(hass, home.sofa), "on", context=Context(user_id="somebody"))
    await hass.async_block_till_done()

    assert said == ["other", "hand"] and home.layer.why(home.sofa) is None


# ---------------------------------------------------------------------- what light moments need


async def test_in_the_name_of_a_person(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    human = Context(user_id="somebody")
    await home.switch([home.sofa], by=human, urgent=True, share=40, own=True, follow=True, ticket="run")
    context = home.house.calls[0][4]
    assert (context.user_id, context.parent_id) == ("somebody", human.id) and context.id != human.id
    assert home.layer.by_person(home.sofa) and home.layer.light_share(home.sofa) == (40, True)
    assert home.layer.mark(home.sofa) == "run"
    # what TARS did stays what TARS did, although it carries a human
    old, new = (hass.states.get("light.couch"), hass.states.get("light.couch"))
    assert home.layer.who(home.sofa, old, new) == "tars"
    await home.layer.async_adjust([home.sofa], {"brightness_pct": 10})
    assert home.layer.by_person(home.sofa) and home.layer.light_share(home.sofa) == (40, True)
    assert home.layer.mark(home.sofa) == "run"


async def test_what_was_saved_before_shares_and_tickets_still_loads(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    await home.switch([home.sofa])
    old = {"on": True, "reason": "motion", "at": "2026-06-10T10:00:00+00:00", "asked": {}, "follow": True, "own": True}
    home.memory.async_set("automatic", {home.sofa: old})
    await home.layer.async_stop()
    await home.layer.async_start()
    assert home.layer.why(home.sofa) == {"reason": "motion", "on": True, "at": old["at"]}
    assert home.layer.light_share(home.sofa) == (100, False) and not home.layer.by_person(home.sofa)
    assert home.layer.mark(home.sofa) == ""


async def test_together(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    told: list[tuple[list[str], bool]] = []
    hass.bus.async_listen("tars_switched", callback(lambda e: told.append((e.data["entity_id"], e.data["on"]))))

    async def works() -> bool:
        hass.states.async_set("light.couch", "on", {"brightness": 128})
        return True

    orders = {home.sofa: Order(True, {"brightness_pct": 50}), home.spot: Order(False)}
    assert await home.layer.async_together(orders, "choreo", works, ticket="run")
    await hass.async_block_till_done()
    assert home.house.calls == []  # `how` did the switching
    assert told == [(["light.couch"], True), (["light.spot"], False)]
    assert home.layer.why(home.sofa) == {"reason": "choreo", "on": True, "at": ANY}
    assert home.layer.mark(home.sofa) == home.layer.mark(home.spot) == "run"


@pytest.mark.parametrize("how", ["says no", "raises"])
async def test_together_fails(hass: HomeAssistant, home: Home, how: str) -> None:
    await home.save()
    await home.switch([home.sofa], reason="evening")

    async def fails() -> bool:
        if how == "raises":
            raise HomeAssistantError("cannot be reached")
        return False

    orders = {home.sofa: Order(False), home.spot: Order(True)}
    assert not await home.layer.async_together(orders, "choreo", fails)
    assert home.layer.why(home.sofa)["reason"] == "evening" and home.layer.why(home.spot) is None


async def test_together_only_all_of_them(home: Home) -> None:
    await home.save()
    home.hold.rooms.add("kitchen")
    ran: list[int] = []

    async def works() -> bool:
        ran.append(1)
        return True

    orders = {home.sofa: Order(True), home.kitchen: Order(True)}
    assert not await home.layer.async_together(orders, "choreo", works)
    assert ran == [] and home.layer.why(home.sofa) is None
    assert await home.layer.async_together(orders, "choreo", works, urgent=True)
    assert not await home.layer.async_together({}, "choreo", works)


# ---------------------------------------------------------------------- a lamp has power again

# how a lamp of Hue shines when it gets power, whatever it did before
BRIGHT = {"brightness": 254, "color_mode": "color_temp", "color_temp_kelvin": 2732, "hs_color": None}
SOMEBODY = Context(user_id="somebody")


async def flat_with(house: Flat, power: str = "usual", sensor: bool = True, can: str = "color") -> Flat:
    house.lamp("ceiling", "hallway", can)
    if sensor:
        house.sensor("eye", "hallway")
    house.settings["house"]["power"] = power
    await house.begin()
    return house


async def lit_by_tars(house: Flat, **more: Any) -> None:
    data = {"brightness_pct": 40, "color_temp_kelvin": 3500}
    await house.tars.automatic.async_switch([house.ids["ceiling"]], True, "motion", data, **more)


def said(house: Flat) -> list[str]:
    """Who is behind every change of the ceiling from now on, asked the way the features do."""
    heard: list[str] = []

    @callback
    def note(event: Event[Any]) -> None:
        if event.data["entity_id"] == house.entity("ceiling"):
            layer = house.tars.automatic
            heard.append(layer.who(house.ids["ceiling"], event.data["old_state"], event.data["new_state"]))

    house.hass.bus.async_listen("state_changed", note)
    return heard


async def power_again(house: Flat, clock, stale: bool = False, name: str = "ceiling", **shines: Any) -> None:
    """No power for three minutes. `stale`: the lamp first says how it was, and then how it is."""
    before = house.now(name)
    await house.set(name, "unavailable")
    await clock.on(minutes=3)
    if stale:
        await house.set(name, before.state, **before.attributes)
        await clock.on(seconds=2)
    await house.set(name, "on", **(shines or BRIGHT))


@pytest.mark.parametrize("stale", [False, True])
async def test_with_power_again_a_lamp_gets_its_light_back(house: Flat, clock, stale: bool) -> None:
    await flat_with(house)
    await lit_by_tars(house, share=50, person=True, ticket="run")
    layer, lamp = house.tars.automatic, house.ids["ceiling"]
    before = layer.why(lamp)
    house.calls.clear()
    heard = said(house)

    await power_again(house, clock, stale)
    assert "hand" not in heard and "other" not in heard
    await clock.on(seconds=25)
    assert house.level("ceiling") == 100 and house.calls == []  # it may still have more to say
    await clock.on(seconds=6)

    assert (house.level("ceiling"), house.now("ceiling").attributes["color_temp_kelvin"]) == (40, 3500)
    assert layer.why(lamp) == before and layer.mark(lamp) == "run"
    assert layer.by_person(lamp) and layer.light_share(lamp) == (50, False) and layer.following == []
    [(_, action, _, values)] = house.calls
    assert action == "light.turn_on" and values["transition"] == 1


@pytest.mark.parametrize("share", [100, 50])
async def test_a_lamp_that_follows_the_day_gets_the_light_of_now(house: Flat, clock, share: int) -> None:
    await flat_with(house)
    await lit_by_tars(house, follow=True, share=share)
    await house.set("ceiling", "unavailable")
    await clock.on(hours=11.5)  # it was noon

    await house.set("ceiling", "on", **BRIGHT)
    await clock.on(seconds=31)

    light = house.tars.day.light
    assert light.level != 40
    assert house.level("ceiling") == pytest.approx(light.level * share / 100, abs=1)
    assert house.now("ceiling").attributes["color_temp_kelvin"] == light.kelvin
    assert house.tars.automatic.following == [house.ids["ceiling"]]


async def test_a_lamp_with_a_colour_of_its_own_gets_that_back(house: Flat, clock) -> None:
    """While it goes with the day only its brightness is asked for, so the colour is that of before."""
    await flat_with(house)
    lamp = house.ids["ceiling"]
    colour = {"brightness_pct": 80, "rgb_color": [255, 0, 0]}
    await house.tars.automatic.async_switch([lamp], True, "choreo", colour, follow=True, own=True)
    await house.tars.automatic.async_adjust([lamp], {"brightness_pct": 60})
    await house.set("ceiling", "on", rgb_color=(255, 0, 0))
    await clock.on(minutes=1)

    white = {"hs_color": (28.0, 65.0), "rgb_color": (255, 169, 90)}
    await power_again(house, clock, **BRIGHT | white)
    await clock.on(seconds=31)

    assert house.now("ceiling").attributes["hs_color"] == (0.0, 100.0)
    assert house.level("ceiling") == house.tars.day.light.level


@pytest.mark.parametrize("stale", [False, True])
@pytest.mark.parametrize(("power", "sensor"), [("stay", True), ("stay", False), ("usual", False)])
async def test_its_light_stays_as_if_switched_by_hand(
    house: Flat, clock, power: str, sensor: bool, stale: bool
) -> None:
    await flat_with(house, power, sensor)
    await lit_by_tars(house, follow=True)
    house.calls.clear()
    heard = said(house)

    await power_again(house, clock, stale)

    assert heard[-1] == "hand" and heard.count("hand") == 1
    assert house.why("ceiling") is None and house.tars.automatic.following == []
    await clock.on(hours=1)
    assert house.level("ceiling") == 100 and house.calls == []


@pytest.mark.parametrize("power", ["usual", "stay"])
async def test_a_lamp_that_was_never_gone_was_used_by_somebody(house: Flat, clock, power: str) -> None:
    """Exactly this light can be chosen with a remote or in the app of the maker, and nobody can tell the difference."""
    await flat_with(house, power)
    await lit_by_tars(house, follow=True)
    await clock.on(minutes=5)
    house.calls.clear()
    heard = said(house)

    await house.set("ceiling", "on", **BRIGHT)

    assert heard == ["hand"] and house.why("ceiling") is None
    await clock.on(minutes=5)
    assert house.level("ceiling") == 100 and house.calls == []


@pytest.mark.parametrize("stale", [False, True])
@pytest.mark.parametrize("had", ["off", "nothing"])
@pytest.mark.parametrize("power", ["usual", "stay"])
async def test_a_lamp_tars_did_not_have_on_is_left_on(house: Flat, clock, power: str, had: str, stale: bool) -> None:
    await flat_with(house, power)
    if had == "off":
        await lit_by_tars(house)
        await house.tars.automatic.async_switch([house.ids["ceiling"]], False, "motion")
        await clock.on(minutes=1)
    house.calls.clear()
    heard = said(house)

    await power_again(house, clock, stale)
    await clock.on(minutes=5)

    assert ("hand" in heard) is (power == "stay")
    assert house.level("ceiling") == 100 and house.calls == [] and house.why("ceiling") is None


@pytest.mark.parametrize("power", ["usual", "stay"])
@pytest.mark.parametrize("had", ["tars", "somebody"])
async def test_a_lamp_that_comes_back_as_it_was(house: Flat, clock, power: str, had: str) -> None:
    """As lamps of other makers do. Rounded a little, as always."""
    await flat_with(house, power)
    if had == "tars":
        await lit_by_tars(house, follow=True)
    else:
        await house.set("ceiling", "on", brightness=102, color_mode="color_temp", color_temp_kelvin=3500)
    why = house.tars.automatic.why(house.ids["ceiling"])
    house.calls.clear()
    heard = said(house)

    await power_again(house, clock, brightness=100, color_mode="color_temp", color_temp_kelvin=3521)
    await clock.on(minutes=5)

    assert heard == ["nobody", "nobody"] and house.calls == []
    assert house.tars.automatic.why(house.ids["ceiling"]) == why


@pytest.mark.parametrize("power", ["usual", "stay"])
@pytest.mark.parametrize("placeholder", [False, True], ids=["bridge away", "loaded anew"])
async def test_ten_lamps_that_are_loaded_anew(house: Flat, clock, power: str, placeholder: bool) -> None:
    names = [f"lamp_{number}" for number in range(10)]
    for name in names:
        house.lamp(name, "hallway")
    await flat_with(house, power)
    layer = house.tars.automatic
    data = {"brightness_pct": 40, "color_temp_kelvin": 3500}
    await layer.async_switch([house.ids[name] for name in names[:5]], True, "motion", data)
    await clock.on(minutes=5)
    house.calls.clear()
    before = {name: house.now(name) for name in names}
    whys = [house.why(name) for name in names]

    for name in names:
        await house.set(name, "unavailable", **({"restored": True} if placeholder else {}))
    for name in names:
        house.hass.states.async_set(house.entity(name), before[name].state, before[name].attributes, context=Context())
    await clock.on(minutes=5)

    assert house.calls == [] and house.tars.hold.holds == {}
    assert [house.why(name) for name in names] == whys == ["motion"] * 5 + [None] * 5


@pytest.mark.parametrize("unheard", [False, True], ids=["at once", "unreachable for a moment"])
async def test_different_after_a_start_of_home_assistant_was_touched_meanwhile(
    house: Flat, clock, unheard: bool
) -> None:
    """What Home Assistant shows until the integration is there says nothing about the lamp."""
    await flat_with(house)
    await lit_by_tars(house)
    house.calls.clear()

    async def rebooted() -> None:
        await house.set("ceiling", "unavailable", restored=True)

    await house.restart(rebooted())
    if unheard:
        await house.set("ceiling", "unavailable", restored=None)
        await clock.on(seconds=3)
    await house.set("ceiling", "on", brightness=200, restored=None)
    await clock.on(minutes=2)

    assert house.why("ceiling") is None and house.calls == [] and house.level("ceiling") == 78


@pytest.mark.parametrize("power", ["usual", "stay"])
async def test_a_restart_while_the_lamp_has_no_power(house: Flat, clock, power: str) -> None:
    await flat_with(house, power)
    await lit_by_tars(house)

    async def rebooted() -> None:
        await house.set("ceiling", "unavailable", restored=True)

    await house.set("ceiling", "unavailable")
    await house.restart(rebooted())
    await house.set("ceiling", "unavailable", restored=None)  # now the bridge says so
    await clock.on(minutes=20)
    await house.set("ceiling", "on", **BRIGHT)
    await clock.on(seconds=31)

    assert house.level("ceiling") == (40 if power == "usual" else 100)
    assert house.why("ceiling") == ("motion" if power == "usual" else None)


@pytest.mark.parametrize("after", [10, 40])
@pytest.mark.parametrize(
    ("state", "values", "who"),
    [
        ("on", {"brightness": 128}, "hand"),
        ("on", {"brightness": 255, "color_temp_kelvin": 4000}, "hand"),
        ("on", {"brightness": 128}, "other"),
        ("off", {}, "hand"),
    ],
    ids=["dimmed", "full on purpose", "an automation", "switched off"],
)
async def test_somebody_else_after_the_lamp_is_back(
    hass: HomeAssistant, house: Flat, clock, after: int, state: str, values: dict[str, Any], who: str
) -> None:
    await flat_with(house)
    await lit_by_tars(house, follow=True)
    await power_again(house, clock)
    await clock.on(seconds=after)
    house.calls.clear()
    by = SOMEBODY
    if who == "other":
        by = Context()
        hass.bus.async_fire("automation_triggered", {"name": "x", "entity_id": "automation.x"}, context=by)
    heard = said(house)

    await house.set("ceiling", state, by=by, **values)

    assert heard == [who] and house.why("ceiling") is None
    await clock.on(minutes=2)
    assert house.calls == [] and house.now("ceiling").state == state
    assert state == "off" or house.now("ceiling").attributes["brightness"] == values["brightness"]


@pytest.mark.parametrize("after", [10, 40])
async def test_switched_off_at_the_wall_after_the_lamp_is_back(house: Flat, clock, after: int) -> None:
    """Nobody's name, but a lamp that has just got power does not go dark by itself."""
    await flat_with(house)
    await lit_by_tars(house, follow=True)
    await power_again(house, clock)
    await clock.on(seconds=after)
    house.calls.clear()
    heard = said(house)
    await house.set("ceiling", "off")
    assert heard == ["hand"]
    await clock.on(minutes=2)
    assert house.lit() == set() and house.calls == [] and house.why("ceiling") is None


async def test_dimmed_at_the_wall_once_the_lamp_has_settled(house: Flat, clock) -> None:
    await flat_with(house)
    await lit_by_tars(house)
    await power_again(house, clock)
    await clock.on(seconds=45)
    await house.set("ceiling", "on", brightness=200)
    assert house.why("ceiling") is None


async def test_full_brightness_of_somebody_as_the_first_thing(house: Flat, clock) -> None:
    await flat_with(house)
    await lit_by_tars(house)
    heard = said(house)
    await house.set("ceiling", "unavailable")
    await house.set("ceiling", "on", by=SOMEBODY, **BRIGHT)
    await clock.on(minutes=2)
    assert heard == ["nobody", "hand"] and house.level("ceiling") == 100 and house.why("ceiling") is None


async def test_a_lamp_that_can_only_dim_has_power_again(house: Flat, clock) -> None:
    await flat_with(house, can="dim")
    await lit_by_tars(house)
    await power_again(house, clock, brightness=255)
    await clock.on(seconds=31)
    assert house.level("ceiling") == 40 and house.why("ceiling") == "motion"


@pytest.mark.parametrize(("how", "level"), [("unavailable", 40), ("hidden", 100), ("moved", 100), ("a door", 100)])
async def test_what_is_a_room_with_a_sensor(house: Flat, clock, how: str, level: int) -> None:
    await flat_with(house, sensor=how != "a door")
    if how == "a door":
        house.sensor("door", "hallway", "door")
        await house.save()
    elif how == "unavailable":
        await house.set("eye", "unavailable")
    else:
        house.settings["devices"][house.ids["eye"]] |= {"hidden": True} if how == "hidden" else {"room": "kitchen"}
        await house.save()
    await lit_by_tars(house)
    await power_again(house, clock)
    await clock.on(seconds=31)
    assert house.level("ceiling") == level


async def test_gone_twice_it_still_gets_its_light_back(house: Flat, clock) -> None:
    await flat_with(house)
    await lit_by_tars(house)
    await power_again(house, clock)
    await clock.on(seconds=20)
    await house.set("ceiling", "unavailable")
    await clock.on(seconds=20)
    assert house.level("ceiling") == 0
    await house.set("ceiling", "on", **BRIGHT)
    await clock.on(seconds=20)
    assert house.level("ceiling") == 100  # its time begins anew
    await clock.on(seconds=11)
    assert house.level("ceiling") == 40


@pytest.mark.parametrize("against", ["held", "kept", "another room", "chosen meanwhile"])
async def test_what_speaks_against_giving_the_light_back(house: Flat, clock, against: str) -> None:
    await flat_with(house)
    await lit_by_tars(house)
    await power_again(house, clock)
    layer, lamp = house.tars.automatic, house.ids["ceiling"]
    if against == "held":
        await house.tars.hold.async_hold(["hallway"])
    elif against == "kept":
        layer.kept = {lamp}
    elif against == "another room":
        layer.guest_room = lambda room: room == "hallway"
    else:
        house.settings["house"]["power"] = "stay"
        await house.save()
    house.calls.clear()
    await clock.on(seconds=31)
    assert house.calls == [] and house.level("ceiling") == 100
    assert house.why("ceiling") is None  # it is not the light of TARS


@pytest.mark.parametrize("person", [False, True])
async def test_in_a_room_held_by_hand_only_what_a_person_asked_for_comes_back(house: Flat, clock, person: bool) -> None:
    await flat_with(house)
    await lit_by_tars(house, person=person)
    house.tars.hold.hold_by_hand("hallway")  # somebody used another lamp there
    await power_again(house, clock)
    await clock.on(seconds=31)
    assert house.level("ceiling") == (40 if person else 100)


async def test_nothing_changes_in_the_room_of_a_guest(house: Flat, clock) -> None:
    await flat_with(house)
    house.tars.automatic.guest_room = lambda room: room == "hallway"
    await lit_by_tars(house, person=True)
    heard = said(house)
    house.calls.clear()
    await power_again(house, clock)
    await house.set("ceiling", "on", brightness=128)
    await clock.on(minutes=2)
    assert heard == ["nobody", "nobody", "hand"] and house.calls == [] and house.level("ceiling") == 50


async def test_tars_stops_while_a_lamp_settles(hass: HomeAssistant, house: Flat, clock) -> None:
    before = listeners(hass), timers(hass)
    await flat_with(house)
    await lit_by_tars(house)
    await power_again(house, clock)
    await clock.on(seconds=10)
    assert timers(hass) > before[1]
    await house.stop()
    assert (listeners(hass), timers(hass)) == before
    await clock.on(minutes=1)
    assert house.level("ceiling") == 100


@pytest.mark.parametrize(("power", "level"), [("usual", None), ("stay", 100)])
@pytest.mark.parametrize("stale", [False, True])
async def test_a_lamp_that_goes_with_the_day_no_matter_who(
    house: Flat, clock, power: str, level: int | None, stale: bool
) -> None:
    """In the list of "Light follows the day", and somebody had switched it on."""
    house.lamp("ceiling", "hallway")
    house.sensor("eye", "hallway")
    house.settings["house"]["power"] = power
    await clock.to(clock.now.replace(hour=22))
    await house.begin("follow", follow={"lamps": [house.ids["ceiling"]]})
    await house.set("ceiling", "on")
    await clock.on(minutes=1)
    assert house.level("ceiling") == house.tars.day.light.level
    await power_again(house, clock, stale)
    await clock.on(minutes=10)
    assert house.level("ceiling") == (level or house.tars.day.light.level)
    # used again, it is a lamp like any other
    await house.set("ceiling", "off")
    await house.set("ceiling", "on", brightness=254)
    await clock.on(minutes=1)
    assert house.level("ceiling") == house.tars.day.light.level
