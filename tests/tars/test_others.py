"""What else switches the light, end to end: real automations, real decisions, and never two masters for a lamp."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest
import pytest_asyncio
from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.tars.runtime import Tars
from custom_components.tars.takeover import others as module

HALL_LIGHT = {
    "id": "hall",
    "alias": "Hall light",
    "triggers": [{"trigger": "state", "entity_id": "binary_sensor.hall", "to": "on"}],
    "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.hall"}}],
}
KITCHEN_LIGHT = {
    "id": "kitchen",
    "alias": "Kitchen light",
    "triggers": [{"trigger": "state", "entity_id": "binary_sensor.kitchen", "to": "on"}],
    "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.kitchen"}}],
}
SMOKE = {
    "id": "smoke",
    "alias": "Smoke",
    "triggers": [{"trigger": "state", "entity_id": "binary_sensor.smoke", "to": "on"}],
    "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.hall"}}],
}


class House:
    """Two rooms, two lamps, their sensors, and automations that switch them already."""

    def __init__(self, hass: HomeAssistant, settings: dict[str, Any]) -> None:
        self.hass, self.switched = hass, []
        self.settings = copy.deepcopy(settings)
        registry = er.async_get(hass)
        self.ids: dict[str, str] = {}
        rooms = [room["id"] for room in settings["rooms"][:2]]
        self.settings["devices"], self.settings["others"], self.settings["backup"] = {}, {}, False
        for key, room in zip(("hall", "kitchen"), rooms, strict=True):
            lamp = registry.async_get_or_create("light", "demo", key, object_id_base=key)
            sensor = registry.async_get_or_create(
                "binary_sensor", "demo", key, object_id_base=key, original_device_class="motion"
            )
            hass.states.async_set(lamp.entity_id, "off", {"supported_color_modes": ["onoff"]})
            hass.states.async_set(sensor.entity_id, "off", {"device_class": "motion"})
            self.ids[key], self.ids[f"{key}_sensor"] = lamp.id, sensor.id
            self.settings["devices"] |= {lamp.id: {"room": room}, sensor.id: {"room": room}}
        hass.states.async_set("binary_sensor.smoke", "off", {"device_class": "smoke"})
        self.settings["features"]["motion"] = True
        self.settings["options"]["motion"]["rooms"] = rooms
        self.settings["options"]["wake"]["lamps"] = []

        async def switch(call: ServiceCall) -> None:
            for entity_id in call.data["entity_id"]:
                self.switched.append((entity_id, call.service))
                hass.states.async_set(
                    entity_id, "on" if call.service == "turn_on" else "off", {"supported_color_modes": ["onoff"]},
                    context=call.context,
                )  # fmt: skip

        for service in ("turn_on", "turn_off"):
            hass.services.async_register("light", service, switch)

    async def move(self, sensor: str) -> None:
        for state in ("on", "off"):
            self.hass.states.async_set(f"binary_sensor.{sensor}", state, {"device_class": "motion"}, context=Context())
            await self.hass.async_block_till_done()


@pytest.fixture(autouse=True)
def past(monkeypatch: pytest.MonkeyPatch) -> None:
    async def nothing_known(_hass: HomeAssistant, _lamps: Any) -> None:
        return None

    monkeypatch.setattr(module, "async_past", nothing_known)


@pytest_asyncio.fixture
async def house(hass: HomeAssistant, settings: dict[str, Any]) -> House:
    built = House(hass, settings)
    assert await async_setup_component(hass, "automation", {"automation": [HALL_LIGHT, KITCHEN_LIGHT, SMOKE]})
    await hass.async_block_till_done()
    return built


@pytest_asyncio.fixture
async def tars(hass: HomeAssistant, house: House):
    running = await Tars.async_create(hass)
    await running.async_start()
    yield running
    await running.async_stop()


async def begin(hass: HomeAssistant, tars: Tars, settings: dict[str, Any]) -> None:
    """What the panel does: save, then start."""
    await tars.store.async_save(settings, tars.store.revision)
    await tars.store.async_set_place({"page": "done", "done": True})
    tars.others.follow("robin")
    await done(hass, tars)


async def done(hass: HomeAssistant, tars: Tars) -> None:
    while (task := tars.others._following) and not task.done():
        await task
    await hass.async_block_till_done()


def found(tars: Tars, name: str) -> dict[str, Any]:
    return next(each for each in tars.others._read() if each["name"] == name)


def say_yes(tars: Tars, settings: dict[str, Any], name: str, **more: Any) -> dict[str, Any]:
    each = found(tars, name)
    changed = copy.deepcopy(settings)
    changed["others"][each["id"]] = {"do": "replace", "seen": each["fingerprint"], **more}
    return changed


def on(hass: HomeAssistant, name: str) -> bool:
    return hass.states.get(f"automation.{name}").state == "on"


def serving(tars: Tars, answer: Callable[..., bool] = lambda _found: True) -> None:
    tars.others.functions["motion"] = answer


async def test_without_a_decision_nothing_changes(hass: HomeAssistant, house: House, tars: Tars) -> None:
    await begin(hass, tars, house.settings)
    assert all(on(hass, name) for name in ("hall_light", "kitchen_light", "smoke"))
    assert tars.automatic.kept == {house.ids["hall"], house.ids["kitchen"]}
    assert await tars.automatic.async_switch([house.ids["hall"]], True, "motion") == []


async def test_replacing_exactly_the_one(hass: HomeAssistant, house: House, tars: Tars) -> None:
    serving(tars)
    await tars.store.async_save(house.settings, 0)
    await begin(hass, tars, say_yes(tars, house.settings, "Hall light"))
    assert (on(hass, "hall_light"), on(hass, "kitchen_light"), on(hass, "smoke")) == (False, True, True)
    assert tars.automatic.kept == {house.ids["kitchen"]}
    assert tars.others.view() == {found(tars, "Hall light")["id"]: {"now": "replaced"}}
    # it still reads as what it is, not as "already off"
    assert found(tars, "Hall light")["verdict"] == "clash"
    assert await tars.automatic.async_switch([house.ids["hall"]], True, "motion") == [house.ids["hall"]]


async def test_what_tars_cannot_do_stays_on(hass: HomeAssistant, house: House, tars: Tars) -> None:
    """No function has registered: never none."""
    tars.others.functions.clear()
    await tars.store.async_save(house.settings, 0)
    await begin(hass, tars, say_yes(tars, house.settings, "Hall light"))
    assert on(hass, "hall_light")
    assert house.ids["hall"] in tars.automatic.kept
    assert tars.others.view() == {found(tars, "Hall light")["id"]: {"now": "failed", "problem": "not_served"}}
    # and it is not tried again and again
    calls = []
    hass.bus.async_listen("state_changed", lambda e: calls.append(e.data["entity_id"]))
    tars.others.follow("robin")
    await done(hass, tars)
    assert "automation.hall_light" not in calls
    # until there is a new yes
    serving(tars)
    assert tars.others.try_again(found(tars, "Hall light")["id"], "robin")
    await done(hass, tars)
    assert not on(hass, "hall_light")
    assert tars.others.view() == {found(tars, "Hall light")["id"]: {"now": "replaced"}}


async def test_a_yes_while_it_is_still_trying_is_not_lost(hass: HomeAssistant, house: House, tars: Tars) -> None:
    """The first try is just failing. The person has already changed something and says yes once more."""
    asked = []

    def answer(finding: dict[str, Any]) -> bool:
        asked.append(finding["id"])
        if len(asked) == 1:
            assert tars.others.try_again(finding["id"], "robin")
            return False
        return True

    serving(tars, answer)
    await tars.store.async_save(house.settings, 0)
    await begin(hass, tars, say_yes(tars, house.settings, "Hall light"))
    each = found(tars, "Hall light")["id"]
    assert asked == [each, each]
    assert not on(hass, "hall_light")
    assert tars.others.view() == {each: {"now": "replaced"}}


async def test_once_more_is_only_once(hass: HomeAssistant, house: House, tars: Tars) -> None:
    asked = []
    serving(tars, lambda finding: bool(asked.append(finding["id"])))
    await tars.store.async_save(house.settings, 0)
    await begin(hass, tars, say_yes(tars, house.settings, "Hall light"))
    each = found(tars, "Hall light")["id"]
    for times in (2, 3):
        assert tars.others.try_again(each, "robin")
        await done(hass, tars)
        tars.others.follow("robin")
        await done(hass, tars)
        assert len(asked) == times
    assert on(hass, "hall_light")
    assert tars.others.view() == {each: {"now": "failed", "problem": "not_served"}}


async def test_even_if_nobody_does_it_is_a_new_yes(hass: HomeAssistant, house: House, tars: Tars) -> None:
    """TARS could not do it. Now the person leaves it out, and says that nobody has to do it any more."""
    tars.others.functions.clear()
    await tars.store.async_save(house.settings, 0)
    await begin(hass, tars, say_yes(tars, house.settings, "Hall light"))
    each = found(tars, "Hall light")["id"]
    assert tars.others.view() == {each: {"now": "failed", "problem": "not_served"}}
    without = say_yes(tars, house.settings, "Hall light", alone=True)
    without["features"]["motion"] = False
    without["options"]["motion"]["rooms"] = []
    await tars.store.async_save(without, tars.store.revision)
    tars.others.follow("robin")
    await done(hass, tars)
    assert not on(hass, "hall_light")
    assert tars.others.view() == {each: {"now": "replaced"}}


async def test_a_yes_to_something_else_does_not_count(hass: HomeAssistant, house: House, tars: Tars) -> None:
    serving(tars)
    await tars.store.async_save(house.settings, 0)
    settings = say_yes(tars, house.settings, "Hall light")
    settings["others"][found(tars, "Hall light")["id"]]["seen"] = "0" * 32
    await begin(hass, tars, settings)
    assert on(hass, "hall_light")
    assert house.ids["hall"] in tars.automatic.kept


async def test_safety_can_never_be_replaced(hass: HomeAssistant, house: House, tars: Tars) -> None:
    serving(tars)
    await tars.store.async_save(house.settings, 0)
    settings = say_yes(tars, house.settings, "Smoke", alone=True)
    await begin(hass, tars, settings)
    assert on(hass, "smoke")
    assert not tars.others.try_again(found(tars, "Smoke")["id"], "robin")
    assert on(hass, "smoke")


async def test_before_the_start_nothing_is_switched(hass: HomeAssistant, house: House, tars: Tars) -> None:
    serving(tars)
    await tars.store.async_save(house.settings, 0)
    await tars.store.async_save(say_yes(tars, house.settings, "Hall light"), 1)
    tars.others.follow("robin")
    await done(hass, tars)
    assert on(hass, "hall_light")
    assert not tars.others.try_again(found(tars, "Hall light")["id"], "robin")
    assert on(hass, "hall_light")


async def test_changing_your_mind_brings_it_back(hass: HomeAssistant, house: House, tars: Tars) -> None:
    serving(tars)
    await tars.store.async_save(house.settings, 0)
    await begin(hass, tars, say_yes(tars, house.settings, "Hall light"))
    assert not on(hass, "hall_light")
    await tars.store.async_save(house.settings, tars.store.revision)
    tars.others.follow("robin")
    await done(hass, tars)
    assert on(hass, "hall_light")
    assert house.ids["hall"] in tars.automatic.kept
    assert tars.others.view() == {}


async def test_somebody_switches_one_off_and_on_in_home_assistant(
    hass: HomeAssistant, clock: Any, house: House, tars: Tars
) -> None:
    """Without a decision and without asking TARS: whoever is in charge now switches the lamp, and only that one."""
    await begin(hass, tars, house.settings)
    hall, kitchen = house.ids["hall"], house.ids["kitchen"]
    assert tars.automatic.kept == {hall, kitchen}
    for turn, kept in (("turn_off", {kitchen}), ("turn_on", {hall, kitchen})):
        await hass.services.async_call("automation", turn, {"entity_id": "automation.hall_light"}, blocking=True)
        await clock.on(seconds=3)
        assert tars.automatic.kept == kept
    # that it has run says nothing new
    looked = []
    tars.others.review = lambda: looked.append(True)
    await hass.services.async_call("automation", "trigger", {"entity_id": "automation.hall_light"}, blocking=True)
    await clock.on(seconds=3)
    assert looked == []


async def test_somebody_switches_it_on_again(hass: HomeAssistant, clock: Any, house: House, tars: Tars) -> None:
    serving(tars)
    await tars.store.async_save(house.settings, 0)
    await begin(hass, tars, say_yes(tars, house.settings, "Hall light"))
    await hass.services.async_call("automation", "turn_on", {"entity_id": "automation.hall_light"}, blocking=True)
    await clock.on(seconds=5)
    assert on(hass, "hall_light")
    assert house.ids["hall"] in tars.automatic.kept
    each = found(tars, "Hall light")["id"]
    assert tars.others.view() == {each: {"now": "on_again"}}
    assert [message["level"] for message in tars.messages.items] == ["normal"]
    # saving something else is no answer to that
    tars.others.follow("robin")
    await done(hass, tars)
    assert on(hass, "hall_light")
    assert tars.others.try_again(each, "robin")
    await done(hass, tars)
    assert not on(hass, "hall_light")
    assert house.ids["hall"] not in tars.automatic.kept


async def test_removing_tars_brings_everything_back(hass: HomeAssistant, house: House, tars: Tars) -> None:
    serving(tars)
    await tars.store.async_save(house.settings, 0)
    settings = say_yes(tars, say_yes(tars, house.settings, "Hall light"), "Kitchen light")
    await begin(hass, tars, settings)
    assert not on(hass, "hall_light") and not on(hass, "kitchen_light")
    await tars.async_stop()
    later = await Tars.async_create(hass)
    assert await later.others.async_give_back() == []
    assert on(hass, "hall_light") and on(hass, "kitchen_light")


async def test_when_nothing_can_be_read_tars_does_nothing(
    hass: HomeAssistant, house: House, tars: Tars, monkeypatch: pytest.MonkeyPatch
) -> None:
    await begin(hass, tars, house.settings)

    def broken(*_args: Any) -> None:
        raise ValueError("Hall light")

    monkeypatch.setattr(module, "async_find", broken)
    tars.others.review()
    assert tars.automatic.kept == set(house.settings["devices"])
    assert tars.others.look({"devices": []})["blind"] is True


async def test_after_a_restart_lamps_stay_protected_until_everything_is_read(
    hass: HomeAssistant, house: House, tars: Tars, monkeypatch: pytest.MonkeyPatch
) -> None:
    await begin(hass, tars, house.settings)
    kept = set(tars.automatic.kept)
    await tars.async_stop()
    monkeypatch.setattr(type(hass), "is_running", property(lambda _self: False))
    later = await Tars.async_create(hass)
    await later.async_start()
    assert later.automatic.kept == kept
    await later.async_stop()


async def test_a_new_automation_is_kept_away_from(hass: HomeAssistant, clock: Any, house: House, tars: Tars) -> None:
    serving(tars)
    await tars.store.async_save(house.settings, 0)
    await begin(hass, tars, say_yes(tars, house.settings, "Hall light"))
    assert house.ids["hall"] not in tars.automatic.kept
    new = {**HALL_LIGHT, "id": "second", "alias": "Second hall light"}
    config = {"automation": [HALL_LIGHT, KITCHEN_LIGHT, SMOKE, new]}

    async def files(_hass: HomeAssistant) -> dict[str, Any]:
        return config

    from homeassistant import config as ha_config

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ha_config, "async_hass_config_yaml", files)
        await hass.services.async_call("automation", "reload", blocking=True)
    await clock.on(seconds=5)
    assert house.ids["hall"] in tars.automatic.kept
    assert not on(hass, "hall_light")
    assert on(hass, "second_hall_light")
