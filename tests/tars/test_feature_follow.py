"""Light follows the day, see docs/features.md."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from conftest import BERLIN
from homeassistant.core import Context
from house import House, listeners, timers

PERSON = Context(user_id="somebody")
EVENING = datetime(2026, 6, 10, 17, 30, tzinfo=BERLIN)  # the evening begins at 18:00 and glides for an hour


@pytest.fixture
def start() -> datetime:
    return EVENING


@pytest.fixture
async def flat(house: House) -> House:
    house.lamp("sofa", "living_room")
    house.lamp("spot", "living_room", "temp")
    house.lamp("old", "living_room", "dim")
    house.lamp("plain", "living_room", "on")
    return house


def look(house: House, name: str) -> tuple[int, int | None]:
    return house.level(name), house.now(name).attributes.get("color_temp_kelvin")


async def test_what_tars_switched_on_goes_with_the_day(flat: House, clock) -> None:
    await flat.begin()
    light = flat.tars.day.light
    data = {"brightness_pct": light.level, "color_temp_kelvin": light.kelvin}
    ids = [flat.ids[name] for name in ("sofa", "spot", "old", "plain")]
    await flat.tars.automatic.async_switch(ids, True, "motion", data, follow=True)
    at = flat.tars.automatic.why(flat.ids["sofa"])["at"]
    flat.calls.clear()
    await clock.on(minutes=25)
    assert flat.calls == []  # nothing changes, so nothing is said

    await clock.on(minutes=70)
    light = flat.tars.day.light
    assert (light.level, light.kelvin) == (70, 2700)
    for name in ("sofa", "spot"):
        level, kelvin = look(flat, name)
        assert abs(level - 70) < 3 and abs(1 - kelvin / 2700) < 0.05
    assert abs(flat.level("old") - 70) < 3
    # never more often than once a minute, always slowly, and no jump
    assert 5 < len(flat.calls) < 70 and all(values["transition"] == 30 for *_, values in flat.calls)
    assert not any("plain" in names for _, _, names, _ in flat.calls)
    # still the same reason, from the same time
    assert flat.tars.automatic.why(flat.ids["sofa"]) == {"reason": "motion", "on": True, "at": at}


async def test_not_what_somebody_has_touched(flat: House, clock) -> None:
    await flat.begin()
    await flat.tars.automatic.async_switch(
        [flat.ids["sofa"], flat.ids["spot"]], True, "motion", {"brightness_pct": 100}, follow=True
    )
    await clock.on(minutes=1)
    await flat.set("sofa", "on", by=PERSON, brightness=26)
    await clock.on(hours=2)
    assert flat.level("sofa") == 10 and abs(flat.level("spot") - 70) < 3


async def test_lamps_in_the_list_no_matter_who_switched_them_on(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids[name] for name in ("sofa", "spot", "old")]})
    await clock.on(hours=2)
    await flat.set("sofa", "on", by=PERSON, brightness=255, color_temp_kelvin=5000, color_mode="color_temp")
    await clock.on(seconds=1)
    assert look(flat, "sofa") == (70, 2700)
    assert flat.why("sofa") is None  # it was not TARS that switched it on
    # the wall switch says nothing about itself
    await flat.set("old", "on", brightness=255)
    await clock.on(seconds=1)
    assert flat.level("old") == 70


async def test_who_chooses_a_look_keeps_it(hass, flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"], flat.ids["spot"]]})
    await clock.on(hours=1)
    # switched on with a brightness
    asked = Context(user_id="somebody")
    hass.bus.async_fire(
        "call_service",
        {"domain": "light", "service": "turn_on", "service_data": {"brightness_pct": 20}},
        context=asked,
    )
    await flat.set("sofa", "on", by=asked, brightness=51)
    # dimmed later, at the wall
    await flat.set("spot", "on", brightness=255)
    await clock.on(minutes=5)
    await flat.set("spot", "on", brightness=30)
    await clock.on(hours=4)
    assert (flat.level("sofa"), flat.level("spot")) == (20, 12)
    # until it has been off
    await flat.set("sofa", "off", by=PERSON)
    await flat.set("sofa", "on", by=PERSON, brightness=51)
    await clock.on(seconds=1)
    assert flat.level("sofa") == flat.tars.day.light.level


async def test_a_scene_is_a_look(hass, flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    hass.bus.async_fire(
        "call_service",
        {"domain": "scene", "service": "turn_on", "service_data": {"entity_id": "scene.film"}},
        context=PERSON,
    )
    await flat.set("sofa", "on", brightness=26)
    await clock.on(hours=2)
    assert flat.level("sofa") == 10


async def test_after_a_restart_only_what_looks_like_the_day(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"], flat.ids["spot"]]})
    await flat.set("sofa", "on", by=PERSON, brightness=255)
    await flat.set("spot", "on", by=PERSON, brightness=255)
    await clock.on(minutes=1)
    await flat.set("spot", "on", by=PERSON, brightness=26)
    await flat.restart()
    await clock.on(hours=2)
    assert abs(flat.level("sofa") - 70) < 3 and flat.level("spot") == 10


async def test_left_alone_when_somebody_asked_for_it_and_while_away(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    await flat.set("sofa", "on", by=PERSON, brightness=255)
    await clock.on(seconds=2)
    await flat.tars.hold.async_hold(["living_room"], "hour")
    flat.calls.clear()
    await clock.on(minutes=59)
    assert flat.calls == []
    await clock.on(minutes=40)
    assert flat.calls
    await flat.mode("away")
    flat.calls.clear()
    await clock.on(hours=5)
    assert {service for _, service, *_ in flat.calls} <= {"light.turn_off"}  # leaving, once it has become quiet


async def test_serves_only_what_it_really_does(flat: House, clock) -> None:
    sofa, spot, plain = (flat.ids[name] for name in ("sofa", "spot", "plain"))
    await flat.begin("follow", follow={"lamps": [sofa, plain]})
    feature = flat.feature("follow")
    assert feature.serves({"lamps": [sofa]})
    assert not feature.serves({"lamps": [sofa, spot]}) and not feature.serves({"lamps": [plain]})
    assert not feature.serves({"lamps": []})
    flat.settings["features"]["follow"] = False
    await flat.save()
    assert not feature.serves({"lamps": [sofa]})


async def test_nothing_is_left_behind(hass, house: House, clock) -> None:
    before = listeners(hass), timers(hass)
    house.lamp("sofa", "living_room")
    await house.begin("follow", follow={"lamps": [house.ids["sofa"]]})
    await house.set("sofa", "on", by=PERSON, brightness=255)
    await house.stop()
    assert (listeners(hass), timers(hass)) == before


# ------------------------------------------------------------------ kinds of lamps and steps


def colour_only(house: House, name: str) -> str:
    """A lamp with colour and without white tones."""
    return house._add("light", name, "living_room", "off", {"supported_color_modes": ["xy"]})


BLUE = {"color_mode": "xy", "color_temp_kelvin": None, "hs_color": (240.0, 100.0)}


async def test_each_kind_of_lamp_gets_what_it_can(flat: House, clock) -> None:
    ids = [flat.ids[name] for name in ("sofa", "spot", "old", "plain")] + [colour_only(flat, "mood")]
    await flat.begin("follow", follow={"lamps": ids})
    await clock.on(hours=2)
    for name in ("sofa", "spot", "old", "plain", "mood"):
        await flat.set(name, "on")
    await clock.on(seconds=1)

    asked: dict[str, set[str]] = {}
    for _, _, names, values in flat.calls:
        for name in names:
            asked.setdefault(name, set()).update(values)
    both = {"brightness_pct", "color_temp_kelvin", "transition"}
    assert asked["sofa"] == asked["spot"] == both
    assert asked["old"] == {"brightness_pct", "transition"}
    assert "plain" not in asked


async def test_the_steps_of_an_evening(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["spot"]]})
    await clock.on(minutes=20)
    await flat.set("spot", "on")
    await clock.on(seconds=2)
    flat.calls.clear()
    seen = [look(flat, "spot")]
    times = []
    for _ in range(100):
        await clock.on(minutes=1)
        for when, _, _, values in flat.calls:
            seen.append((values["brightness_pct"], values["color_temp_kelvin"]))
            times.append(when)
        flat.calls.clear()

    assert 8 <= len(times) <= 14
    assert all(later - earlier >= timedelta(seconds=59) for earlier, later in zip(times, times[1:], strict=False))
    for (level, kelvin), (following, colder) in zip(seen, seen[1:], strict=False):
        assert following <= level and colder <= kelvin
        assert level - following >= 3 or abs(1 - colder / kelvin) >= 0.045  # worth it
        assert level - following <= 4 and abs(1 - colder / kelvin) <= 0.08  # and no jump


async def test_two_rooms_one_held_and_one_call_for_the_other(house: House, clock) -> None:
    house.lamp("sofa", "living_room")
    house.lamp("counter", "kitchen")
    await house.begin("follow", follow={"lamps": [house.ids["sofa"], house.ids["counter"]]})
    await house.set("sofa", "on")
    await house.set("counter", "on")
    await clock.on(seconds=2)
    await house.tars.hold.async_hold(["kitchen"], "night")
    house.calls.clear()
    await clock.on(hours=2)
    assert house.calls and all(names == ["sofa"] for _, _, names, _ in house.calls)


async def test_switched_off_in_the_middle(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    await flat.tars.automatic.async_switch([flat.ids["spot"]], True, "motion", follow=True)
    await flat.set("sofa", "on")
    await clock.on(minutes=35)
    flat.settings["features"]["follow"] = False
    await flat.save()
    flat.calls.clear()
    await clock.on(hours=2)
    # what TARS switched on itself still goes with the day, the list does not
    assert flat.calls and all(names == ["spot"] for _, _, names, _ in flat.calls)


async def test_not_what_tars_switched_on_without_follow(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    await flat.tars.automatic.async_switch([flat.ids["sofa"]], True, "wake", {"brightness_pct": 1})
    await clock.on(hours=3)
    assert flat.level("sofa") == 1


@pytest.mark.parametrize("mode", ["holiday", "guests", "party"])
async def test_other_modes_have_their_own_light(flat: House, clock, mode: str) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["spot"]]})
    await flat.set("spot", "on")
    await clock.on(seconds=2)
    await flat.mode(mode)
    await clock.on(hours=6)  # into the night
    light = flat.tars.day.light
    assert abs(flat.level("spot") - light.level) < 3
    assert abs(1 - look(flat, "spot")[1] / light.kelvin) < 0.05


# ------------------------------------------------------------------ found by testing


async def test_a_colour_switched_on_at_the_wall_stays(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    await clock.on(hours=2)
    await flat.set("sofa", "on", brightness=255, **BLUE)
    flat.calls.clear()
    await clock.on(minutes=5)
    assert flat.calls == []


async def test_a_colour_that_is_as_bright_as_the_day_stays(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    light = flat.tars.day.light
    await flat.set("sofa", "on", brightness=round(light.level * 2.55), **BLUE)
    await clock.on(seconds=2)
    assert flat.calls == []


async def test_a_chosen_look_survives_a_lamp_that_stops_answering(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    await flat.set("sofa", "on")
    await clock.on(minutes=1)
    await flat.set("sofa", "on", brightness=26)  # somebody dims it
    await flat.set("sofa", "unavailable")
    await flat.set("sofa", "on", brightness=26, color_mode="color_temp", color_temp_kelvin=3500)
    await clock.on(minutes=1)
    assert flat.level("sofa") == 10


async def test_dimmed_in_small_steps_is_a_look(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    await flat.set("sofa", "on")
    await clock.on(seconds=20)
    start = flat.now("sofa").attributes["brightness"]
    for brightness in range(start - 10, 30, -10):
        await flat.set("sofa", "on", brightness=brightness)
        await clock.on(seconds=0.2)
    chosen = flat.level("sofa")
    await clock.on(minutes=45)  # the evening begins
    assert flat.level("sofa") == chosen


async def test_a_listed_lamp_that_tars_switched_on_follows_in_a_room_held_by_hand(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    await flat.tars.automatic.async_switch([flat.ids["sofa"]], True, "motion", follow=True)
    flat.tars.hold.hold_by_hand("living_room")  # somebody used another lamp there
    await clock.on(hours=2)
    assert abs(flat.level("sofa") - flat.tars.day.light.level) < 3


async def test_a_room_asked_to_be_left_alone_stays_so_after_a_switch_by_hand(flat: House, clock, monkeypatch) -> None:
    # motion is on there as well, say
    monkeypatch.setattr("custom_components.tars.runtime.Tars.rooms", lambda self: {"living_room"})
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    await flat.tars.hold.async_hold(["living_room"], "hour")
    await flat.set("sofa", "on", by=PERSON, brightness=255)
    await clock.on(seconds=3)
    flat.calls.clear()
    await clock.on(minutes=50)
    assert flat.calls == []


async def test_one_call_for_all_lamps_that_get_the_same(flat: House, clock) -> None:
    await flat.begin("follow", follow={"lamps": [flat.ids["sofa"]]})
    light = flat.tars.day.light
    data = {"brightness_pct": light.level, "color_temp_kelvin": light.kelvin}
    await flat.tars.automatic.async_switch([flat.ids["spot"]], True, "motion", data, follow=True)
    await flat.set(
        "sofa", "on", brightness=round(light.level * 2.55), color_temp_kelvin=light.kelvin, color_mode="color_temp"
    )
    flat.calls.clear()
    await clock.on(minutes=45)
    assert flat.calls
    assert len({when.replace(second=0, microsecond=0) for when, *_ in flat.calls}) == len(flat.calls)
