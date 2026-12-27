"""What you switch by hand stays, see "By hand" in docs/features.md."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.core import Context
from homeassistant.helpers.event import async_track_state_change_event
from house import House, listeners, timers

PERSON = Context(user_id="somebody")


@pytest.fixture
async def hall(house: House, monkeypatch) -> House:
    """A hallway with two lamps and a sensor and a study with one lamp and none, both switched by TARS."""
    house.lamp("ceiling", "hallway")
    house.lamp("wall", "hallway")
    house.sensor("eye", "hallway")
    house.lamp("desk", "study")
    house.lamp("counter", "kitchen")
    monkeypatch.setattr("custom_components.tars.runtime.Tars.rooms", lambda self: {"hallway", "study"})
    await house.begin()
    return house


def held(house: House) -> set[str]:
    return set(house.tars.hold.holds)


async def test_a_lamp_used_by_hand_holds_its_room(hall: House, clock) -> None:
    await hall.set("ceiling", "on", brightness=200)
    assert held(hall) == set()  # not in the middle of it
    await clock.on(seconds=3)
    assert held(hall) == {"hallway"} and hall.tars.hold.is_by_hand("hallway")
    # as long as the person chose: until the night
    assert hall.tars.hold.holds["hallway"].astimezone(clock.now.tzinfo).strftime("%H:%M") == "23:00"
    await clock.on(hours=4)  # nobody is there any more. A light that is on stays on.
    assert held(hall) == {"hallway"}


async def test_only_where_tars_switches_by_itself(hall: House, clock) -> None:
    await hall.set("counter", "on", by=PERSON)
    await clock.on(seconds=3)
    assert held(hall) == set()


async def test_what_tars_does_is_not_by_hand(hall: House, clock) -> None:
    lamps = [hall.ids["ceiling"], hall.ids["wall"]]
    await hall.tars.automatic.async_switch(lamps, True, "motion", {"brightness_pct": 40})
    await clock.on(seconds=20)
    # the lamp reports once more, rounded and without a name
    await hall.set("ceiling", "on", brightness=99)
    await clock.on(seconds=3)
    assert held(hall) == set()
    await hall.set("ceiling", "on", brightness=230)
    await clock.on(seconds=3)
    assert held(hall) == {"hallway"}


async def test_there_and_back_is_nothing(hall: House, clock) -> None:
    await hall.set("ceiling", "on", by=PERSON)
    await clock.on(seconds=1)
    await hall.set("ceiling", "off", by=PERSON)
    await clock.on(seconds=3)
    assert held(hall) == set()


async def test_a_dark_room_waits_until_everybody_has_left(hall: House, clock) -> None:
    await hall.set("ceiling", "on", by=PERSON, brightness=200)
    await clock.on(minutes=1)
    await hall.set("eye", "on")
    await hall.set("ceiling", "off", by=PERSON)
    await clock.on(hours=2)
    assert held(hall) == {"hallway"}  # somebody is still there and wants it dark
    await hall.set("eye", "off")
    await clock.on(minutes=29)
    assert held(hall) == {"hallway"}
    await clock.on(minutes=2)
    assert held(hall) == set()


async def test_a_dark_room_without_a_sensor_waits_an_hour(hall: House, clock) -> None:
    await hall.set("desk", "on", by=PERSON, brightness=200)
    await hall.set("desk", "on", by=PERSON, brightness=100)
    await clock.on(minutes=1)
    await hall.set("desk", "off", by=PERSON)
    await clock.on(minutes=59)
    assert held(hall) == {"study"}
    await clock.on(minutes=2)
    assert held(hall) == set()


async def test_a_hold_somebody_asked_for_is_not_made_shorter(hall: House, clock) -> None:
    await hall.tars.hold.async_hold(["study"], "morning")
    end = hall.tars.hold.holds["study"]
    await hall.set("desk", "on", by=PERSON, brightness=200)
    await clock.on(seconds=3)
    await hall.set("desk", "off", by=PERSON)
    await clock.on(hours=2)
    assert hall.tars.hold.holds == {"study": end}


async def test_automations_and_scripts(hass, hall: House, clock) -> None:
    run = Context()
    hass.bus.async_fire("automation_triggered", {"name": "x", "entity_id": "automation.x"}, context=run)
    await hall.set("ceiling", "on", by=run)
    script = Context(parent_id=run.id)
    hass.bus.async_fire("script_started", {"name": "y", "entity_id": "script.y"}, context=script)
    await hall.set("wall", "on", by=script)
    await clock.on(seconds=3)
    assert held(hall) == set()

    # an automation that only passes on what somebody pressed
    hall.tars.automatic.by_hand = {"automation.button"}
    press = Context()
    hass.bus.async_fire("automation_triggered", {"name": "b", "entity_id": "automation.button"}, context=press)
    await hall.set("ceiling", "off", by=press)
    await clock.on(seconds=3)
    assert held(hall) == {"hallway"}


async def test_not_while_away_and_nothing_from_a_lamp_that_comes_back(hall: House, clock) -> None:
    await hall.set("ceiling", "unavailable")
    await hall.set("ceiling", "on")
    await clock.on(seconds=3)
    assert held(hall) == set()
    await hall.mode("away")
    await hall.set("ceiling", "off", by=PERSON)
    await clock.on(seconds=3)
    assert held(hall) == set()


async def test_a_restart_in_between(hall: House, clock) -> None:
    await hall.set("desk", "on", by=PERSON, brightness=200)
    await clock.on(minutes=1)
    await hall.set("desk", "off", by=PERSON)
    await clock.on(minutes=20)
    await hall.restart()
    assert held(hall) == {"study"}
    await clock.on(minutes=38)
    assert held(hall) == {"study"}
    await clock.on(minutes=3)
    assert held(hall) == set()


async def test_nothing_is_left_behind(hass, house: House, clock, monkeypatch) -> None:
    before = listeners(hass), timers(hass)
    house.lamp("desk", "study")
    monkeypatch.setattr("custom_components.tars.runtime.Tars.rooms", lambda self: {"study"})
    await house.begin()
    await house.set("desk", "on", by=PERSON)
    await clock.on(seconds=3)
    await house.set("desk", "off", by=PERSON)
    await clock.on(timedelta(seconds=3).total_seconds())
    await house.stop()
    assert (listeners(hass), timers(hass)) == before


# ------------------------------------------------------------------ more ways people use lamps


async def switched_off_by_hand(house: House, clock, name: str) -> None:
    await house.set(name, "on", by=PERSON, brightness=200)
    await clock.on(minutes=1)
    await house.set(name, "off", by=PERSON)
    await clock.on(seconds=3)


@pytest.mark.parametrize("gap", [1.0, 3.0], ids=["within two seconds", "beyond"])
async def test_two_lamps_one_after_the_other(hall: House, clock, gap: float) -> None:
    await hall.set("ceiling", "on", by=PERSON, brightness=200)
    await clock.on(seconds=gap)
    await hall.set("wall", "on", by=PERSON, brightness=200)
    await clock.on(seconds=1.5)
    assert held(hall) == (set() if gap < 2 else {"hallway"})
    await clock.on(seconds=1)
    assert held(hall) == {"hallway"}


@pytest.mark.parametrize(
    ("changed", "noticed"),
    [
        ({"brightness": 195}, False),
        ({"brightness": 150}, True),
        ({"color_temp_kelvin": 2750}, False),
        ({"color_temp_kelvin": 4000}, True),
        ({"color_mode": "xy", "color_temp_kelvin": None, "hs_color": (240.0, 100.0)}, True),
    ],
    ids=["2 % dimmer", "20 % dimmer", "warmth rounded", "colder", "a colour"],
)
async def test_how_much_is_a_change(hall: House, clock, changed: dict, noticed: bool) -> None:
    await hall.set("ceiling", "on", brightness=200, color_mode="color_temp", color_temp_kelvin=2700)
    await clock.on(seconds=3)
    await hall.tars.hold.async_release()
    await hall.set("ceiling", "on", by=PERSON, **changed)
    await clock.on(seconds=3)
    assert held(hall) == ({"hallway"} if noticed else set())


async def test_all_off_in_five_rooms_at_once(house: House, clock, monkeypatch) -> None:
    rooms = ["hallway", "study", "kitchen", "bedroom", "bathroom"]
    for room in rooms:
        house.lamp(f"lamp_{room}", room, state="on")
    monkeypatch.setattr("custom_components.tars.runtime.Tars.rooms", lambda self: set(rooms))
    await house.begin()
    for room in rooms:
        await house.set(f"lamp_{room}", "off", by=PERSON)
    await clock.on(seconds=3)
    assert set(house.tars.hold.holds) == set(rooms)
    await clock.on(minutes=61)
    assert house.tars.hold.holds == {}


@pytest.mark.parametrize("chosen", ["hour", "night", "morning"])
async def test_a_dark_room_without_a_sensor_whatever_the_settings_say(hall: House, clock, chosen: str) -> None:
    hall.settings["house"]["hold"] = chosen
    await hall.save()
    await switched_off_by_hand(hall, clock, "desk")
    await clock.on(minutes=57)
    assert held(hall) == {"study"}
    await clock.on(minutes=4)
    assert held(hall) == set()


async def test_presence_and_motion_in_one_room(house: House, clock, monkeypatch) -> None:
    house.lamp("desk", "study")
    house.sensor("eye", "study")
    house.sensor("radar", "study", "presence")
    monkeypatch.setattr("custom_components.tars.runtime.Tars.rooms", lambda self: {"study"})
    await house.begin()
    await house.set("radar", "on")
    await switched_off_by_hand(house, clock, "desk")
    await house.set("eye", "on")
    await house.set("eye", "off")
    await clock.on(minutes=45)
    assert held(house) == {"study"}  # the radar still sees somebody
    await house.set("radar", "off")
    await clock.on(minutes=29)
    assert held(house) == {"study"}
    await clock.on(minutes=2)
    assert held(house) == set()


async def test_away_switched_on_and_off_in_between(hall: House, clock) -> None:
    await switched_off_by_hand(hall, clock, "desk")
    await hall.mode("away")
    await clock.on(minutes=5)
    await hall.mode("away", False)
    assert held(hall) == {"study"}
    await clock.on(minutes=57)
    assert held(hall) == set()


async def test_the_room_is_removed_from_the_settings(hall: House, clock) -> None:
    await switched_off_by_hand(hall, clock, "desk")
    study = dict(hall.settings["devices"][hall.ids["desk"]])
    hall.settings["rooms"] = [room for room in hall.settings["rooms"] if room["id"] != "study"]
    hall.settings["devices"][hall.ids["desk"]] = {}
    await hall.save()
    assert held(hall) == set()
    hall.settings["devices"][hall.ids["desk"]] = study
    hall.settings["rooms"].append({"id": "study", "name": "Study", "icon": "mdi:desk", "groups": []})
    await hall.save()
    await clock.on(minutes=61)
    assert held(hall) == set()


async def test_a_lamp_that_is_moved_into_a_room(hall: House, clock) -> None:
    hall.settings["devices"][hall.ids["counter"]] = {"room": "hallway"}
    await hall.save()
    await hall.set("counter", "on", by=PERSON, brightness=200)
    await clock.on(seconds=3)
    assert held(hall) == {"hallway"}


# ------------------------------------------------------------------ found by testing


async def test_the_wall_switch_right_after_tars_in_a_real_home(hass, hall: House, clock) -> None:
    # some other integration already watches a state: in a real home that is always so, and it was there first
    stop = async_track_state_change_event(hass, "sensor.anything", lambda event: None)
    await hall.restart()
    await hall.tars.automatic.async_switch([hall.ids["ceiling"]], True, "motion", {"brightness_pct": 40})
    await clock.on(seconds=3)
    # Home Assistant still puts the context of TARS on what the lamp reports
    await hall.set("ceiling", "off", by=hall.contexts[-1])
    await clock.on(seconds=3)
    stop()
    assert held(hall) == {"hallway"}


async def test_dimmed_in_small_steps(hall: House, clock) -> None:
    """A dial or a held button: many reports, each only a little below the last."""
    await hall.set("ceiling", "on", brightness=250)
    await clock.on(seconds=3)
    await hall.tars.hold.async_release()
    for brightness in range(240, 20, -10):
        await hall.set("ceiling", "on", brightness=brightness)
        await clock.on(seconds=0.2)
    await clock.on(seconds=3)
    assert held(hall) == {"hallway"}


async def test_an_asked_hold_that_is_shorter_than_the_usual_one(hall: House, clock) -> None:
    await hall.tars.hold.async_hold(["study"], "hour")
    await switched_off_by_hand(hall, clock, "desk")
    assert not hall.tars.hold.is_by_hand("study")


async def test_an_asked_hold_is_never_made_shorter_in_a_room_with_a_sensor(hall: House, clock) -> None:
    await hall.tars.hold.async_hold(["hallway"], "hour")
    await switched_off_by_hand(hall, clock, "ceiling")
    await clock.on(minutes=45)  # nobody there, but the hour is not over
    assert held(hall) == {"hallway"}


async def test_a_sensor_that_stops_answering_is_no_empty_room(hall: House, clock) -> None:
    await hall.set("eye", "on")
    await switched_off_by_hand(hall, clock, "ceiling")
    await clock.on(hours=3)  # somebody sits in the dark and watches a film
    await hall.set("eye", "unavailable")
    await clock.on(seconds=5)
    assert held(hall) == {"hallway"}


async def test_the_first_state_after_a_restart_is_no_empty_room(hall: House, clock) -> None:
    await hall.set("eye", "on")
    await switched_off_by_hand(hall, clock, "ceiling")
    await clock.on(hours=3)

    async def reboot() -> None:
        await hall.set("eye", "unavailable")

    await hall.restart(reboot())
    await clock.on(seconds=5)  # the radio of the sensor needs a moment
    await hall.set("eye", "on")
    assert held(hall) == {"hallway"}


# ------------------------------------------------------------------ a lamp has power again


@pytest.mark.parametrize("stale", [False, True])
@pytest.mark.parametrize("was", ["on", "off"])
@pytest.mark.parametrize(
    ("lamp", "power", "holds"),
    [("ceiling", "usual", False), ("ceiling", "stay", True), ("desk", "usual", True), ("desk", "stay", True)],
    ids=["with a sensor, usual", "with a sensor, stay", "without, usual", "without, stay"],
)
async def test_a_lamp_that_has_power_again(
    hall: House, clock, lamp: str, power: str, holds: bool, was: str, stale: bool
) -> None:
    hall.settings["house"]["power"] = power
    await hall.save()
    if was == "on":
        await hall.tars.automatic.async_switch([hall.ids[lamp]], True, "motion", {"brightness_pct": 40})
    before = hall.now(lamp)
    await hall.set(lamp, "unavailable")
    await clock.on(minutes=2)
    if stale:
        await hall.set(lamp, before.state, **before.attributes)
        await clock.on(seconds=1)
    await hall.set(lamp, "on", brightness=254)
    await clock.on(seconds=3)
    assert held(hall) == ({"hallway" if lamp == "ceiling" else "study"} if holds else set())
    await clock.on(minutes=2)
    assert hall.level(lamp) == (40 if was == "on" and not holds else 100)


@pytest.mark.parametrize("power", ["usual", "stay"])
async def test_a_jump_to_full_brightness_without_a_break_is_by_hand(hall: House, clock, power: str) -> None:
    hall.settings["house"]["power"] = power
    await hall.save()
    await hall.tars.automatic.async_switch([hall.ids["ceiling"]], True, "motion", {"brightness_pct": 40}, follow=True)
    await clock.on(minutes=1)
    await hall.set("ceiling", "on", brightness=254, color_mode="color_temp", color_temp_kelvin=2732)
    await clock.on(seconds=3)
    assert held(hall) == {"hallway"}
    await clock.on(minutes=30)
    assert hall.level("ceiling") == 100


@pytest.mark.parametrize("power", ["usual", "stay"])
async def test_back_as_it_was_holds_nothing(hall: House, clock, power: str) -> None:
    hall.settings["house"]["power"] = power
    await hall.save()
    for name, state in (("ceiling", "on"), ("desk", "on"), ("wall", "off")):
        if state == "on":
            await hall.tars.automatic.async_switch([hall.ids[name]], True, "motion", {"brightness_pct": 40})
        before = hall.now(name)
        await hall.set(name, "unavailable")
        await hall.set(name, state, **before.attributes)
    await clock.on(minutes=1)
    assert held(hall) == set()
