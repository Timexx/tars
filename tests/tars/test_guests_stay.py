"""A guest's room during a visit."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from conftest import BERLIN, Clock
from guest_home import connect, do, guest_home, invite
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers.storage import Store

from custom_components.tars.features.guests import STORE
from custom_components.tars.guests.access import Refused
from custom_components.tars.layers.automatic import Order

EVENING = datetime(2026, 6, 10, 23, 0, tzinfo=BERLIN)


@pytest.mark.parametrize("reason", ["motion", "evening", "follow", "wake", "simulation", "leaving", "choreo", "timer"])
async def test_nothing_switches_by_itself_there(hass: HomeAssistant, settings: dict[str, Any], reason: str) -> None:
    house = await guest_home(hass, settings)
    await invite(house)
    assert house.tars
    lamps = [house.ids["ceiling"], house.ids["kitchen_lamp"]]
    done = await house.tars.automatic.async_switch(lamps, True, reason, urgent=True)
    assert done == [house.ids["kitchen_lamp"]]
    # a person asking TARS for it gets through
    done = await house.tars.automatic.async_switch(lamps, True, reason, urgent=True, by=Context())
    assert house.ids["ceiling"] in done


async def test_without_a_visit_the_room_is_as_always(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    assert house.tars
    assert await house.tars.automatic.async_switch([house.ids["ceiling"]], True, "motion")


async def test_motion_leaves_the_room_alone(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    await clock.to(EVENING)
    house = await guest_home(hass, settings, "motion", motion={"rooms": ["study"]})
    house.sensor("study_motion", "study")
    await invite(house)
    await house.set("study_motion", "on")
    assert house.lit() == set()


async def test_leaving_leaves_the_light_of_a_guest(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    house = await guest_home(hass, settings)
    visit = await invite(house)
    grant = await connect(house, visit)
    await do(house, grant, "scene", "bright")
    await house.set("sofa", "on")
    await house.mode("away")
    await clock.on(minutes=11)
    assert {"ceiling", "desk", "floor_lamp"} <= house.lit() and "sofa" not in house.lit()


async def test_the_house_mode_follows_the_visits(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    assert house.tars
    visit = await invite(house)
    assert house.tars.mode.is_on("guests")
    guests: Any = house.feature("guests")
    guests.access.end(visit)
    guests.async_review()
    await hass.async_block_till_done()
    assert not house.tars.mode.is_on("guests") and not guests.data["stays"]


async def test_a_mode_somebody_else_switched_on_stays(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    assert house.tars
    await house.mode("guests")
    visit = await invite(house)
    guests: Any = house.feature("guests")
    guests.access.end(visit)
    guests.async_review()
    await hass.async_block_till_done()
    assert house.tars.mode.is_on("guests")


async def test_nobody_new_gets_in_while_away(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    """Watching over the house and looking lived in only run while away, and then there are no guests to invite."""
    house = await guest_home(hass, settings, "guard", "simulation")
    assert house.tars
    visit = await invite(house, "Robin", "Kim")
    grant = await connect(house, visit)
    guests: Any = house.feature("guests")
    code, _ = guests.access.new_code(visit)
    assert guests.access.is_open() and house.tars.mode.is_on("guests")

    await house.mode("away")
    assert not house.tars.mode.is_on("guests") and guests.visits()["why"] == "away"
    # a code that is still on a phone somewhere is worth nothing, and the door looks like none
    assert not guests.access.is_open()
    with pytest.raises(Refused):
        guests.access.visit_of(code)
    # who is there already still has light
    state = await do(house, grant, "scene", "cosy")
    assert state["light"]["on"]

    await house.mode("away", False)
    assert house.tars.mode.is_on("guests")
    guests.access.end(visit)
    guests.async_review()
    await hass.async_block_till_done()
    assert not house.tars.mode.is_on("guests")


async def test_a_new_phone_is_a_message_and_greeted(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    visit = await invite(house)
    guests: Any = house.feature("guests")
    assert guests.welcome(visit, "en") == {
        "title": "Hello, Robin.",
        "text": "Your phone becomes the remote for your room.",
        "question": "",
        "go": "Let's go",
        "people": [{"id": guests.data["visits"][visit]["people"][0], "text": "Robin"}],
    }
    await connect(house, visit)
    assert house.messages() == [("normal", "Study: Robin's phone is connected.")]


async def test_two_guests_are_asked_who_they_are(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    visit = await invite(house, "Robin", "Kim")
    guests: Any = house.feature("guests")
    words = guests.welcome(visit, "de")
    assert words["title"] == "Willkommen." and words["question"] == "Wer bist du?"
    assert [one["text"] for one in words["people"]] == ["Robin", "Kim"]
    await connect(house, visit)
    assert guests.welcome(visit, "de")["title"] == "Hallo, Kim."


async def test_scenes_level_and_off(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    state = await do(house, grant, "scene", "night")
    assert house.lit() == {"floor_lamp"} and state["light"]["scene"] == "night" and state["me"] == "Robin"
    state = await do(house, grant, "level", 60)
    assert house.level("floor_lamp") == 60 and state["light"]["scene"] is None
    state = await do(house, grant, "light", False)
    assert house.lit() == set() and not state["light"]["on"]


async def test_a_room_without_a_dimmable_lamp(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    house.lamp("plain", "bedroom", "on")
    await house.save()
    grant = await connect(house, await invite(house, room="bedroom"))
    state = await do(house, grant, "scene", "cosy")
    assert house.lit() == {"plain"} and state["light"] == {"on": True, "level": 100, "scene": "cosy", "colour": None}


async def test_the_shared_kitchen(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    state = await do(house, grant, "room", {"id": "kitchen", "on": True})
    assert house.on("kitchen_lamp") and state["rooms"][0]["on"]


async def test_after_the_visit_nothing_may_be_done(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    house = await guest_home(hass, settings)
    visit = await invite(house, days=1)
    grant = await connect(house, visit)
    await do(house, grant, "scene", "bright")
    await do(house, grant, "off", {"on": False})
    await clock.to(datetime(2026, 6, 11, 18, 0, 5, tzinfo=BERLIN))
    guests: Any = house.feature("guests")
    assert not guests.data["stays"] and house.on("ceiling")
    with pytest.raises(Refused):
        await guests.async_do(grant, "light", False)


async def test_a_room_taken_out_of_the_settings_ends_the_visit(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    visit = await invite(house)
    house.settings["options"]["guests"]["rooms"] = ["bedroom"]
    await house.save()
    guests: Any = house.feature("guests")
    assert visit not in guests.data["visits"] and not guests.data["stays"]


async def test_the_light_goes_off_at_one(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    await do(house, grant, "scene", "cosy")
    await clock.to(datetime(2026, 6, 11, 0, 59, tzinfo=BERLIN))
    assert house.lit()
    await clock.to(datetime(2026, 6, 11, 1, 0, 5, tzinfo=BERLIN))
    assert house.lit() == set()


async def test_the_waking_light(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    await clock.to(EVENING)
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    state = await do(house, grant, "wake", {"on": True, "at": "07:00", "once": True, "kind": "bright"})
    assert state["wake"]["by"] == "Robin" and house.lit() == set()
    await clock.to(datetime(2026, 6, 11, 6, 45, tzinfo=BERLIN))
    assert "floor_lamp" in house.lit() and "ceiling" not in house.lit()
    await clock.to(datetime(2026, 6, 11, 7, 1, tzinfo=BERLIN))
    guests: Any = house.feature("guests")
    state = guests.state(grant, None)
    assert state["waking"] and not state["rising"] and house.level("ceiling") <= 35
    await clock.to(datetime(2026, 6, 11, 7, 45, 0, tzinfo=BERLIN) + timedelta(minutes=2))
    state = guests.state(grant, None)
    assert house.lit() == set() and not state["waking"] and not state["wake"]["on"]


async def test_an_alarm_in_five_minutes(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    await do(house, grant, "wake", {"on": True, "at": "12:05", "once": True, "kind": "bright"})
    await clock.on(seconds=30)
    assert house.lit()
    await clock.to(datetime(2026, 6, 10, 12, 5, 5, tzinfo=BERLIN))
    assert {"ceiling", "desk", "floor_lamp"} <= house.lit()


async def test_off_while_it_rises_means_not_today(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    await clock.to(EVENING)
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    await do(house, grant, "wake", {"on": True, "at": "07:00", "once": False, "kind": "bright"})
    await clock.to(datetime(2026, 6, 11, 6, 45, tzinfo=BERLIN))
    state = await do(house, grant, "light", False)
    assert state["wake"]["skip"] and state["wake"]["on"] and not state["rising"]
    await clock.to(datetime(2026, 6, 11, 7, 5, tzinfo=BERLIN))
    assert house.lit() == set()


async def test_the_wall_switch_wins_too(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    await clock.to(EVENING)
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    await do(house, grant, "wake", {"on": True, "at": "07:00", "once": True, "kind": "bright"})
    await clock.to(datetime(2026, 6, 11, 6, 45, tzinfo=BERLIN))
    for lamp in list(house.lit()):
        await house.set(lamp, "off")
    await clock.to(datetime(2026, 6, 11, 7, 5, tzinfo=BERLIN))
    assert house.lit() == set()


async def test_ten_more_minutes(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    await clock.to(EVENING)
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    await do(house, grant, "wake", {"on": True, "at": "07:00", "once": True, "kind": "bright"})
    await clock.to(datetime(2026, 6, 11, 7, 2, tzinfo=BERLIN))
    state = await do(house, grant, "waking", "later")
    assert state["wake"]["again"] == "07:15" and not state["waking"]
    await clock.to(datetime(2026, 6, 11, 7, 16, tzinfo=BERLIN))
    guests: Any = house.feature("guests")
    assert guests.state(grant, None)["waking"] and "ceiling" in house.lit()


async def test_a_restart_in_the_middle_of_the_waking_light(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    await clock.to(EVENING)
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    await do(house, grant, "wake", {"on": True, "at": "07:00", "once": True, "kind": "bright"})
    await clock.to(datetime(2026, 6, 11, 6, 45, tzinfo=BERLIN))
    await house.restart()
    await clock.to(datetime(2026, 6, 11, 7, 1, tzinfo=BERLIN))
    assert "ceiling" in house.lit()
    guests: Any = house.feature("guests")
    assert guests.state(grant, None)["waking"]


async def test_rooms_next_door_rest(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    await clock.to(EVENING)
    house = await guest_home(hass, settings, guests={"open": {"study": ["living_room"]}})
    house.sensor("living_motion", "living_room")
    await house.save()
    grant = await connect(house, await invite(house))
    await house.set("sofa", "on")
    await do(house, grant, "scene", "cosy")
    state = await do(house, grant, "light", False)
    assert state["rest"] == "waits" and house.on("sofa")
    await clock.on(minutes=3)
    guests: Any = house.feature("guests")
    assert guests.state(grant, None)["rest"] == "on" and not house.on("sofa")
    await house.set("living_motion", "on")
    assert house.on("sofa") and house.level("sofa") == 5
    await house.set("living_motion", "off")
    await clock.on(minutes=6)
    assert not house.on("sofa")
    await clock.to(datetime(2026, 6, 11, 10, 0, 5, tzinfo=BERLIN))
    assert guests.state(grant, None)["rest"] == "off"


async def resting(hass: HomeAssistant, settings: dict[str, Any], clock: Clock, *features: str, **options: Any) -> Any:
    """The guest has gone to bed, and the living room next door rests."""
    await clock.to(EVENING)
    house = await guest_home(hass, settings, *features, guests={"open": {"study": ["living_room"]}}, **options)
    house.sensor("living_motion", "living_room")
    await house.save()
    grant = await connect(house, await invite(house))
    await do(house, grant, "scene", "cosy")
    await do(house, grant, "light", False)
    await clock.on(minutes=3)
    guests: Any = house.feature("guests")
    assert guests.state(grant, None)["rest"] == "on"
    return house, grant


@pytest.mark.parametrize("reason", ["motion", "evening", "wake", "choreo"])
async def test_nothing_goes_on_by_itself_next_door(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, reason: str
) -> None:
    house, _ = await resting(hass, settings, clock)
    automatic, sofa = house.tars.automatic, house.ids["sofa"]
    assert await automatic.async_switch([sofa], True, reason, urgent=True) == []
    assert not await automatic.async_together({sofa: Order(True)}, reason, AsyncMock(return_value=True))
    # somebody who asks for it gets it, and it may always go off
    assert await automatic.async_switch([sofa], True, reason, urgent=True, by=Context()) == [sofa]
    assert await automatic.async_switch([sofa], False, reason, urgent=True) == [sofa]


async def test_what_is_switched_on_next_door_does_not_burn_all_night(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    settings["house"]["hold"] = "hour"  # what is switched on by hand stays for an hour, not for the whole night
    house, grant = await resting(hass, settings, clock, "motion", motion={"rooms": ["living_room"]})
    await house.set("living_motion", "on")
    await house.set("sofa", "on", brightness=200)
    await clock.on(minutes=1)
    await house.set("living_motion", "off")
    await clock.on(hours=2)
    guests: Any = house.feature("guests")
    assert not house.on("sofa") and guests.state(grant, None)["rest"] == "on"


async def test_the_night_light_goes_off_after_the_rest_has_ended(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, grant = await resting(hass, settings, clock)
    await house.set("living_motion", "on")
    await clock.on(minutes=12)
    assert house.level("sofa") == 5
    await do(house, grant, "scene", "bright")
    guests: Any = house.feature("guests")
    assert guests.state(grant, None)["rest"] == "off" and house.on("sofa")
    await house.set("living_motion", "off")
    await clock.on(minutes=6)
    assert not house.on("sofa")


async def test_a_restart_does_not_forget_the_night_light(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, _ = await resting(hass, settings, clock)
    await house.set("living_motion", "on")
    await house.restart(house.set("living_motion", "off"))
    assert house.level("sofa") == 5
    await clock.on(minutes=6)
    assert not house.on("sofa")


async def test_a_night_light_made_brighter_stays(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    house, _ = await resting(hass, settings, clock)
    await house.set("living_motion", "on")
    await clock.on(seconds=30)
    await house.set("sofa", "on", brightness=200)
    await house.set("living_motion", "off")
    await clock.on(minutes=6)
    assert house.on("sofa")


async def walked_through(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> Any:
    """Somebody has just walked through the room that rests: its night light is on."""
    house, grant = await resting(hass, settings, clock)
    await house.set("living_motion", "on")
    assert house.level("sofa") == 5
    return house, grant


def owed(house: Any) -> dict[str, Any]:
    """The night lights that are still to be put out."""
    return house.feature("guests").data["night"]


def look_of(house: Any) -> dict[str, Any]:
    """What the night light looks like, for a lamp that comes back as it was."""
    return dict(house.now("sofa").attributes)


async def end_visit(house: Any) -> None:
    guests: Any = house.feature("guests")
    guests.access.end(next(iter(guests.data["visits"])))
    guests.async_review()
    await house.hass.async_block_till_done()


@pytest.mark.parametrize("over", ["rest", "visit"])
async def test_a_restart_after_it_is_over_still_ends_the_night_light(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, over: str
) -> None:
    house, grant = await walked_through(hass, settings, clock)
    if over == "rest":
        await do(house, grant, "scene", "bright")
    else:
        await end_visit(house)
    await house.set("living_motion", "off")
    await clock.on(minutes=1)
    await house.restart()
    assert house.on("sofa")
    await clock.on(minutes=5)
    assert not house.on("sofa") and owed(house) == {}


async def test_guest_access_switched_off_still_ends_the_night_light(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    house.settings["features"]["guests"] = False
    await house.save()
    await house.set("living_motion", "off")
    await house.restart()
    await clock.on(minutes=6)
    assert not house.on("sofa") and owed(house) == {}


@pytest.mark.parametrize("late", [20, 600])
async def test_a_lamp_that_answers_late_after_a_restart_still_goes_off(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, late: int
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    look = look_of(house)
    await house.set("living_motion", "off")
    await house.restart(house.set("sofa", "unavailable"))
    await clock.on(seconds=late)
    await house.set("sofa", "on", **look)
    await clock.on(minutes=6)
    assert not house.on("sofa") and owed(house) == {}


@pytest.mark.parametrize("gone", [1, 120])
async def test_a_lamp_out_of_reach_when_it_is_due_goes_off_when_it_is_back(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, gone: int
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    look = look_of(house)
    await house.set("living_motion", "off")
    await clock.on(minutes=4.5)
    await house.set("sofa", "unavailable")
    await clock.on(minutes=gone)
    assert list(owed(house)) == ["living_room"]
    await house.set("sofa", "on", **look)
    await clock.on(seconds=35)
    assert not house.on("sofa") and owed(house) == {}


async def test_a_night_light_that_does_not_go_off_is_asked_again(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    house.silent.add("sofa")
    await house.set("living_motion", "off")
    await clock.on(minutes=20)
    assert house.on("sofa")
    house.silent.clear()
    await clock.on(seconds=65)
    assert not house.on("sofa")


@pytest.mark.parametrize("restart", [False, True])
async def test_a_lamp_that_was_gone_just_as_it_was_to_go_off_still_goes_off(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, restart: bool
) -> None:
    """It is asked to go off before anybody knows that it can't be reached."""
    house, _ = await walked_through(hass, settings, clock)
    look = look_of(house)
    house.silent.add("sofa")
    await house.set("living_motion", "off")
    await clock.on(minutes=5.5)
    house.silent.clear()
    if restart:
        await house.restart()
    else:
        await house.set("sofa", "unavailable")
        await house.set("sofa", "on", **look)
    await clock.on(seconds=65)
    assert not house.on("sofa") and owed(house) == {}


@pytest.mark.parametrize("level", [13, 200])
async def test_switched_off_and_on_again_it_is_theirs(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, level: int
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    await house.set("sofa", "off")
    assert owed(house) == {}
    await house.set("sofa", "on", brightness=level)
    await house.set("living_motion", "off")
    await clock.on(minutes=6)
    assert house.on("sofa")


@pytest.mark.parametrize("how", ["hidden", "moved"])
async def test_without_its_sensor_the_night_light_still_goes_off(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, how: str
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    sensor = house.settings["devices"][house.ids["living_motion"]]
    sensor |= {"hidden": True} if how == "hidden" else {"room": "hallway"}
    await house.save()
    await house.set("living_motion", "off")
    await clock.on(minutes=4)
    assert house.on("sofa")
    await clock.on(minutes=2)
    assert not house.on("sofa") and owed(house) == {}


async def test_a_night_light_made_brighter_stays_also_after_a_restart(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    await clock.on(seconds=30)
    await house.set("sofa", "on", brightness=200)
    await house.set("living_motion", "off")
    await house.restart()
    await clock.on(minutes=6)
    assert house.level("sofa") == 78 and owed(house) == {}


async def test_motion_again_keeps_the_night_light_on_also_after_the_rest(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, grant = await walked_through(hass, settings, clock)
    await do(house, grant, "scene", "bright")
    await house.set("living_motion", "off")
    await house.restart()
    await clock.on(minutes=4)
    await house.set("living_motion", "on")
    await clock.on(minutes=20)
    assert house.on("sofa")
    await house.set("living_motion", "off")
    await clock.on(minutes=4)
    assert house.on("sofa")
    await clock.on(minutes=2)
    assert not house.on("sofa")


async def test_five_percent_that_somebody_chose_stays(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, grant = await resting(hass, settings, clock)
    house.lamp("corner", "living_room", "dim")
    await house.save()
    # the guest in their own room, and somebody at home with another lamp of the room that rests
    await do(house, grant, "level", 5)
    await house.set("living_motion", "on")
    await house.set("corner", "on", brightness=13)
    theirs = house.lit() - {"sofa"}
    await house.set("living_motion", "off")
    await house.restart()
    await clock.on(minutes=6)
    assert house.lit() == theirs and "corner" in theirs and len(theirs) > 1


@pytest.mark.parametrize("who", ["hand", "asked"])
async def test_the_same_lamp_at_five_percent_by_choice_stays(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, who: str
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    if who == "hand":
        await house.set("sofa", "off")
        await house.set("sofa", "on", brightness=13)
    else:
        sofa = [house.ids["sofa"]]
        await house.tars.automatic.async_switch(sofa, True, "guests", {"brightness_pct": 5}, by=Context())
    await house.set("living_motion", "off")
    await clock.on(minutes=6)
    assert house.level("sofa") == 5 and owed(house) == {}


async def test_the_room_of_a_new_guest_is_left_alone(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    house.settings["options"]["guests"]["rooms"].append("living_room")
    await house.save()
    visit = await invite(house, "Kim", room="living_room")
    await house.set("living_motion", "off")
    await clock.on(minutes=30)
    assert house.level("sofa") == 5
    guests: Any = house.feature("guests")
    guests.access.end(visit)
    guests.async_review()
    await clock.on(minutes=2)
    assert not house.on("sofa") and owed(house) == {}


@pytest.mark.parametrize("what", ["lamp", "room"])
async def test_what_is_taken_out_of_tars_is_forgotten(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, caplog: pytest.LogCaptureFixture, what: str
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    if what == "lamp":
        house.settings["devices"][house.ids["sofa"]]["hidden"] = True
    else:
        house.settings["rooms"] = [room for room in house.settings["rooms"] if room["id"] != "living_room"]
        for name in ("sofa", "living_motion"):
            del house.settings["devices"][house.ids[name]]["room"]
        house.settings["options"]["guests"]["open"] = {}
    await house.save()
    assert owed(house) == {}
    await house.set("living_motion", "off")
    await clock.on(minutes=6)
    assert house.on("sofa") and not [record for record in caplog.records if record.levelname == "ERROR"]


async def test_a_file_from_before_the_night_lights_loads(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    visit = await invite(house)

    async def as_it_was() -> None:
        store: Store[dict[str, Any]] = Store(hass, 1, STORE, private=True)
        saved = await store.async_load()
        assert saved
        saved.pop("night", None)
        await store.async_save(saved)

    await house.restart(as_it_was())
    guests: Any = house.feature("guests")
    assert visit in guests.data["visits"] and guests.data["night"] == {}


@pytest.mark.parametrize("level", [10, 90])
async def test_dimming_at_the_wall_means_they_are_awake(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, level: int
) -> None:
    await clock.to(EVENING)
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    await do(house, grant, "wake", {"on": True, "at": "07:00", "once": True, "kind": "bright"})
    await clock.to(datetime(2026, 6, 11, 6, 58, tzinfo=BERLIN))
    assert 30 < house.level("floor_lamp") < 80
    await house.set("floor_lamp", "on", brightness=round(level * 2.55))
    await clock.to(datetime(2026, 6, 11, 8, 0, tzinfo=BERLIN))
    guests: Any = house.feature("guests")
    assert house.level("floor_lamp") == level and not guests.state(grant, None)["waking"]


async def test_a_lamp_without_power_is_said(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    await house.set("ceiling", "unavailable")
    await clock.on(minutes=2)
    guests: Any = house.feature("guests")
    assert guests.state(grant, None)["dead"]
    state = await do(house, grant, "scene", "bright")
    assert state["light"]["on"]


async def test_two_rooms_at_the_same_time(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    house.lamp("bed", "bedroom")
    await house.save()
    robin = await connect(house, await invite(house))
    kim = await connect(house, await invite(house, "Kim", room="bedroom"))
    await do(house, robin, "scene", "bright")
    state = await do(house, kim, "scene", "night")
    assert house.level("bed") == 8 and house.level("ceiling") == 100 and state["me"] == "Kim"


async def test_help_reaches_the_hosts_without_a_name(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house))
    await do(house, grant, "help", True)
    await do(house, grant, "help", True)
    assert house.messages()[0] == ("urgent", "Study: Your guest would like help.")
    assert [level for level, _ in house.messages()].count("urgent") == 1


async def test_only_the_room_and_the_day_are_shown_to_the_home(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    house = await guest_home(hass, settings)
    await invite(house)
    guests: Any = house.feature("guests")
    assert guests.shown(lambda entity: True) == {"guests": [{"room": "study", "until": "2026-06-12T18:00:00+02:00"}]}
    assert guests.shown(lambda entity: False) == {"guests": []}


async def test_the_other_features_leave_the_room(hass: HomeAssistant, settings: dict[str, Any], clock: Clock) -> None:
    """Wake light, watch over the house and light by hand do not even count the room."""
    house = await guest_home(hass, settings, "wake", "guard", "motion")
    house.sensor("study_motion", "study")
    house.sensor("kitchen_motion", "kitchen")
    house.settings["options"]["wake"]["lamps"] = [house.ids["ceiling"], house.ids["kitchen_lamp"]]
    house.settings["options"]["guard"]["sensors"] = [house.ids["study_motion"], house.ids["kitchen_motion"]]
    house.settings["options"]["motion"]["rooms"] = ["study", "kitchen"]
    await house.save()
    await invite(house)
    wake: Any = house.feature("wake")
    guard: Any = house.feature("guard")
    await house.mode("away")
    assert wake.rooms() == {"kitchen"}
    assert set(guard._sensors) == {house.entity("kitchen_motion")}
    await house.mode("away", False)
    assert house.tars
    await house.set("ceiling", "on")
    assert not house.tars.hold.is_held("study")


HUE = {"brightness": 254, "color_mode": "color_temp", "color_temp_kelvin": 2732, "hs_color": None}


async def night_light_without_power(house: Any, clock: Clock, sensor: str, gone: int, stale: bool) -> None:
    """The switch on the wall, or somebody lets it connect anew. Lamps of Hue then shine at full by themselves."""
    look = look_of(house)
    await house.set("living_motion", sensor)
    if gone:
        await house.set("sofa", "unavailable")
        await clock.on(minutes=gone)
        if stale:  # first how it was before, and a moment later how it is
            await house.set("sofa", "on", **look)
            await clock.on(seconds=2)
    await house.set("sofa", "on", **HUE)


@pytest.mark.parametrize("sensor", ["on", "off", "unavailable"])
@pytest.mark.parametrize("gone", [0, 1, 30])
@pytest.mark.parametrize("stale", [False, True])
async def test_a_night_light_with_power_again_stays_on_if_that_is_chosen(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, sensor: str, gone: int, stale: bool
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    house.settings["house"]["power"] = "stay"
    await house.save()
    await night_light_without_power(house, clock, sensor, gone, stale)
    await clock.on(hours=2)
    assert house.level("sofa") == 100
    if sensor != "on":
        assert owed(house) == {}


@pytest.mark.parametrize("sensor", ["on", "off", "unavailable"])
@pytest.mark.parametrize("stale", [False, True])
async def test_a_night_light_with_power_again_is_a_night_light_again(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock, sensor: str, stale: bool
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    await night_light_without_power(house, clock, sensor, 1, stale)
    await clock.on(seconds=35)
    assert house.level("sofa") == 5 and house.why("sofa") == "guests"
    await clock.on(minutes=30)
    assert house.on("sofa") is (sensor == "on")
    if sensor != "on":
        assert owed(house) == {}


async def test_a_night_light_that_gets_power_after_its_time_goes_off(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    await night_light_without_power(house, clock, "off", 30, False)
    assert house.on("sofa")
    await clock.on(seconds=35)
    assert not house.on("sofa") and owed(house) == {}


async def test_a_night_light_that_was_never_gone_and_is_bright_is_somebodys(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    house, _ = await walked_through(hass, settings, clock)
    await night_light_without_power(house, clock, "off", 0, False)
    await clock.on(hours=2)
    assert house.level("sofa") == 100 and owed(house) == {}


async def test_a_night_light_in_a_room_held_by_hand_comes_back_too(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    """The night light goes on in such a room, so it is one again there as well."""
    house, _ = await walked_through(hass, settings, clock)
    house.tars.hold.hold_by_hand("living_room")
    await night_light_without_power(house, clock, "on", 1, False)
    await clock.on(seconds=35)
    assert house.level("sofa") == 5


async def test_the_answer_in_the_docs_is_all_a_phone_gets(
    hass: HomeAssistant, settings: dict[str, Any], clock: Clock
) -> None:
    """People decide by docs/guests.md whether they trust this. So what stands there has to be the whole truth."""
    docs = (Path(__file__).parents[2] / "docs" / "guests.md").read_text(encoding="utf-8")
    told = docs[docs.index("### What travels") : docs.index("### How long a phone has rights")]
    shown = re.search(r"```json\n(.*?)\n```", told, re.DOTALL)
    assert shown
    house = await guest_home(hass, settings)
    grant = await connect(house, await invite(house, "Robin"))
    answer = await do(house, grant, "scene", "cosy")
    assert json.loads(shown[1]) == answer
    # every field is explained, also those only some rooms have
    explained = {
        word for row in re.findall(r"^\| (`.*?) \|", told, re.MULTILINE) for word in re.findall(r"`(\w+)`", row)
    }
    assert explained == answer.keys() - {"state"} | {"blind", "rest"}
