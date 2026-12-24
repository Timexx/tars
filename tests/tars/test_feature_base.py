"""What every feature is built on: features/__init__.py and features/things.py, and the order at the start."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from homeassistant.const import EVENT_COMPONENT_LOADED, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from house import House, listeners, timers

from custom_components.tars.features import Feature
from custom_components.tars.features.by_hand import ByHand


class Tiny(Feature):
    """A feature that does nothing but count."""

    key = "timer"

    def __init__(self, tars) -> None:
        super().__init__(tars)
        self.begun = 0
        self.reviews = 0
        self.done: list[str] = []

    def begin(self) -> None:
        self.begun += 1

    def async_review(self) -> None:
        self.reviews += 1

    def note(self, what: str) -> Callable[[], None]:
        return lambda: self.done.append(what)


async def tiny(house: House) -> Tiny:
    feature = Tiny(house.tars)
    await feature.async_start()
    await house.hass.async_block_till_done()
    return feature


@pytest.fixture
async def small(house: House):
    """A flat with TARS started and one feature of our own."""
    house.lamp("sofa", "living_room")
    house.sensor("eye", "living_room")
    await house.begin("timer")
    feature = await tiny(house)
    yield house, feature
    await feature.async_stop()


# ------------------------------------------------------------------ the base


async def test_begins_once_and_reviews_at_once(small) -> None:
    house, feature = small
    assert (feature.begun, feature.reviews) == (1, 1)
    assert feature.chosen and feature.active and feature.options == {"devices": []}
    house.settings["features"]["timer"] = False
    await house.save()
    assert feature.running and not feature.chosen and not feature.active


@pytest.mark.parametrize("what", ["settings", "mode", "hold", "things"])
async def test_reviews_after_a_change(small, clock, what: str) -> None:
    house, feature = small
    before = feature.reviews
    match what:
        case "settings":
            await house.save()
        case "mode":
            await house.mode("away")
        case "hold":
            await house.tars.hold.async_hold(["kitchen"], "hour")
        case "things":
            house.lamp("new", "kitchen")
            await clock.on(seconds=2)
    assert feature.reviews > before


async def test_timers_by_name(small, clock) -> None:
    _, feature = small
    feature.after("a", 10, feature.note("first"))
    feature.after("a", 20, feature.note("replaced"))
    feature.after("b", 5, feature.note("forgotten"))
    feature.forget("b")
    feature.forget("never")
    feature.at("c", dt_util.utcnow() - timedelta(days=1), feature.note("past"))
    feature.after("d", 30, feature.note("stopped"))
    feature.at("d", None, feature.note("stopped"))
    assert feature.waits("a") and not feature.waits("b") and not feature.waits("d")
    await clock.on(seconds=1)
    assert feature.done == ["past"] and not feature.waits("c")
    await clock.on(seconds=15)
    assert feature.done == ["past"]
    await clock.on(seconds=10)
    assert feature.done == ["past", "replaced"] and not feature.waits("a")


async def test_a_timer_may_set_itself_again_and_forget_another(small, clock) -> None:
    _, feature = small

    def again() -> None:
        feature.done.append("again")
        feature.forget("other")
        if len(feature.done) < 3:
            feature.after("a", 1, again)

    when = dt_util.utcnow() + timedelta(seconds=5)
    feature.at("a", when, again)
    # due in the same step, but later: Home Assistant promises no order for two timers at the very same moment
    feature.at("other", when + timedelta(seconds=1), feature.note("other"))
    await clock.on(minutes=1)
    assert feature.done == ["again"] * 3


async def test_nothing_after_stop(hass: HomeAssistant, house: House, clock) -> None:
    await house.begin()
    before = listeners(hass), timers(hass)
    feature = await tiny(house)
    feature.after("a", 10, feature.note("late"))
    await feature.async_stop()
    feature.after("b", 1, feature.note("after stop"))
    feature.at("c", dt_util.utcnow(), feature.note("after stop"))
    reviews = feature.reviews
    await house.save()
    await clock.on(minutes=1)
    assert feature.done == [] and feature.reviews == reviews and not feature.waits("b")
    assert (listeners(hass), timers(hass)) == before


async def test_work_that_is_under_way_can_not_set_a_timer_after_stop(small, clock) -> None:
    house, feature = small

    async def work() -> None:
        await feature.async_stop()
        feature.after("x", 1, feature.note("late"))

    feature.do(work())
    await house.hass.async_block_till_done()
    await clock.on(seconds=5)
    assert feature.done == [] and not feature.waits("x")


async def test_it_waits_until_home_assistant_has_started(hass: HomeAssistant, house: House, clock) -> None:
    hass.set_state(CoreState.not_running)
    await house.begin("timer")
    feature = await tiny(house)
    for state in (CoreState.not_running, CoreState.starting):
        hass.set_state(state)
        await house.save()
        feature.after("a", 1, feature.note("early"))
        await clock.on(seconds=5)
        assert not feature.running and not feature.active and (feature.begun, feature.reviews) == (0, 0)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert feature.active and (feature.begun, feature.reviews) == (1, 1) and feature.done == []
    await feature.async_stop()


async def test_stopped_before_home_assistant_has_started(hass: HomeAssistant, house: House) -> None:
    hass.set_state(CoreState.starting)
    await house.begin()
    feature = await tiny(house)
    await feature.async_stop()
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert not feature.running and feature.begun == 0


# ------------------------------------------------------------------ what there is


async def test_things_renamed_moved_hidden_and_removed(hass: HomeAssistant, house: House, clock) -> None:
    sofa = house.lamp("sofa", "living_room")
    eye = house.sensor("eye", "living_room")
    house.lamp("secret", "living_room", hidden=True)
    house.lamp("homeless", None)
    house.socket("fairy_lights", "living_room", lamp=True)
    house.socket("heater", "living_room")
    things = (await house.begin()).things
    fairy, heater = house.ids["fairy_lights"], house.ids["heater"]
    assert set(things.lamps()) == {sofa, fairy} and things.device(heater)["lamp"] is False
    assert things.sensors("living_room", "motion", "presence") == [eye] and things.sensors(None, "motion") == [eye]
    assert things.room_of(sofa) == "living_room" and things.name(sofa) == "Sofa"

    told: list[None] = []
    stop = things.async_listen(lambda: told.append(None))
    registry = er.async_get(hass)
    registry.async_update_entity(house.entity("sofa"), new_entity_id="light.couch")
    hass.states.async_remove(house.entity("sofa"))
    hass.states.async_set("light.couch", "off", {"friendly_name": "Couch", "supported_color_modes": ["xy"]})
    await hass.async_block_till_done()
    assert told == []  # not one by one
    await clock.on(seconds=2)
    assert told == [None]
    assert things.entity(sofa) == "light.couch" and things.name(sofa) == "Couch"

    house.settings["devices"][sofa] = {"room": "kitchen", "name": "Mine"}
    house.settings["devices"][eye]["hidden"] = True
    await house.save()
    assert things.room_of(sofa) == "kitchen" and things.name(sofa) == "Mine"
    assert things.lamps("kitchen") == [sofa] and things.sensors("living_room", "motion") == []
    assert told == [None]  # the store tells about settings

    registry.async_remove("light.couch")
    hass.states.async_remove("light.couch")
    await clock.on(seconds=2)
    assert told == [None, None]
    assert things.device(sofa) is None and things.entity(sofa) is None and things.name(sofa) == ""
    assert things.room_of(sofa) is None and things.state(sofa) is None
    stop()


async def test_things_without_a_registry_entry(hass: HomeAssistant, house: House, clock) -> None:
    hass.states.async_set("light.plain", "unavailable", {"friendly_name": "Plain"})
    house.settings["devices"]["light.plain"] = {"room": "kitchen"}
    things = (await house.begin()).things
    assert things.lamps("kitchen") == ["light.plain"] and things.state("light.plain") is None
    hass.states.async_set("light.plain", "unknown")
    assert things.state("light.plain") is None
    hass.states.async_set("light.plain", "on")
    assert things.state("light.plain").state == "on"
    hass.states.async_remove("light.plain")
    await clock.on(seconds=2)
    assert things.lamps("kitchen") == []


@pytest.mark.parametrize(
    ("latitude", "longitude", "zone", "day", "rise", "set_"),
    [
        (52.5, 13.4, "Europe/Berlin", date(2026, 6, 21), "06-21 04:43", "06-21 21:32"),
        (52.5, 13.4, "Europe/Berlin", date(2026, 12, 21), "12-21 08:15", "12-21 15:53"),
        (0.0, 0.0, "UTC", date(2026, 6, 21), "06-21 05:58", "06-21 18:05"),
        (0.0, 0.0, "UTC", date(2026, 12, 21), "12-21 05:54", "12-21 18:01"),
        (78.2, 15.6, "Europe/Berlin", date(2026, 6, 21), None, None),
        (78.2, 15.6, "Europe/Berlin", date(2026, 12, 21), None, None),
        (65.6, 11.0, "Europe/Berlin", date(2026, 6, 10), "06-10 02:09", "06-11 00:24"),  # after midnight
    ],
)
async def test_sunrise_and_sunset(
    hass: HomeAssistant, house: House, latitude: float, longitude: float, zone: str, day: date, rise, set_
) -> None:
    await hass.config.async_set_time_zone(zone)
    hass.config.latitude, hass.config.longitude, hass.config.elevation = latitude, longitude, 0
    things = (await house.begin()).things

    def show(moment: datetime | None) -> str | None:
        return dt_util.as_local(moment + timedelta(seconds=30)).strftime("%m-%d %H:%M") if moment else None

    for got, wanted in ((things.sunrise(day), rise), (things.sunset(day), set_)):
        if wanted is None:
            assert got is None
        else:
            expected = datetime.strptime(f"2026-{wanted}", "%Y-%m-%d %H:%M")
            assert abs((datetime.strptime(f"2026-{show(got)}", "%Y-%m-%d %H:%M") - expected).total_seconds()) <= 180


# ------------------------------------------------------------------ the order at the start


def automation_of(lamp: str) -> dict[str, Any]:
    old = {"id": "automation.old", "entity_id": "automation.old", "name": "Old", "fingerprint": "1"}
    return {**old, "verdict": "clash", "lamps": [lamp]}


async def test_a_lamp_in_other_hands_is_left_alone_in_the_first_moments(house: House, clock, monkeypatch) -> None:
    sofa = house.lamp("sofa", "living_room", state="on")
    found = [automation_of(sofa)]
    monkeypatch.setattr(
        "custom_components.tars.takeover.others.async_find", lambda *args: {"found": found, "learned": []}
    )
    await house.begin("follow", follow={"lamps": [sofa]})
    await clock.on(seconds=5)
    assert house.tars.automatic.kept == {sofa}
    house.calls.clear()
    await house.restart()
    await clock.on(seconds=1)
    assert house.calls == [] and house.tars.automatic.kept == {sofa}


async def test_an_automation_that_came_while_home_assistant_was_off(
    hass: HomeAssistant, house: House, clock, monkeypatch
) -> None:
    sofa = house.lamp("sofa", "living_room")
    found: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "custom_components.tars.takeover.others.async_find", lambda *args: {"found": found, "learned": []}
    )
    await house.begin()
    await clock.on(seconds=5)
    known: list[set[str]] = []
    begin = ByHand.begin

    def noted(self) -> None:
        known.append(set(self.tars.automatic.kept))
        begin(self)

    monkeypatch.setattr(ByHand, "begin", noted)

    async def meanwhile() -> None:
        found.append(automation_of(sofa))  # written into the file while Home Assistant was off
        hass.set_state(CoreState.starting)

    await house.restart(meanwhile())
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await hass.async_block_till_done()
    assert known == [{sofa}]


async def test_what_was_known_counts_while_home_assistant_is_starting(
    hass: HomeAssistant, house: House, clock, monkeypatch
) -> None:
    sofa = house.lamp("sofa", "living_room")
    found = [automation_of(sofa)]
    monkeypatch.setattr(
        "custom_components.tars.takeover.others.async_find", lambda *args: {"found": found, "learned": []}
    )
    await house.begin()
    await clock.on(seconds=5)

    async def meanwhile() -> None:
        found.clear()  # not loaded yet
        hass.set_state(CoreState.starting)

    await house.restart(meanwhile())
    hass.bus.async_fire(EVENT_COMPONENT_LOADED, {"component": "automation"})
    await clock.on(seconds=3)
    assert house.tars.automatic.kept == {sofa}
