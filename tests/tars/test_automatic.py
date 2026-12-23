"""Layer 4: every reason not to switch, and why a lamp is as it is."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.tars.layers.automatic import AutomaticLayer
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
        self.sofa = self.house.add("sofa")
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
    assert values == {"brightness_pct": 40, "color_temp_kelvin": 2700}
    assert context.user_id is None and context.parent_id is None
    why = home.layer.why(home.sofa)
    assert (why["reason"], why["on"]) == ("motion", True)
    assert datetime.fromisoformat(why["at"]) == clock.now
    assert home.layer.state == "1" and home.layer.attributes == {}
    assert changes[-1] == "1"


async def test_off_sends_no_values_and_one_call_per_domain(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    lamps = [home.sofa, home.socket, home.spot]

    assert await home.switch(lamps, data={"brightness_pct": 40}) == lamps
    assert [(c[0], c[1], len(c[2]), c[3]) for c in home.house.calls] == [
        ("light", "turn_on", 2, {"brightness_pct": 40}),
        ("switch", "turn_on", 1, {}),
    ]
    assert len({c[4].id for c in home.house.calls}) == 1
    assert home.layer.state == "3"

    home.house.calls.clear()
    assert await home.switch(lamps, on=False, data={"brightness_pct": 40}, reason="nobody") == lamps
    assert [(c[1], c[3]) for c in home.house.calls] == [("turn_off", {}), ("turn_off", {})]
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


async def test_after_a_restart_nothing_is_claimed(hass: HomeAssistant, home: Home, clock) -> None:
    await home.save()
    await home.switch([home.sofa])
    await home.memory.async_flush()
    await home.layer.async_stop()
    await clock.on(minutes=1)

    memory = Memory(hass)
    await memory.async_load()
    fresh = AutomaticLayer(hass, home.store, memory, home.mode, None, home.hold)
    await fresh.async_start()

    assert fresh.why(home.sofa) is None and fresh.state == "0"
    await fresh.async_stop()
