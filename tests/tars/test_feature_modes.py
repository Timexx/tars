"""Room modes: a bath and a party, see "Room modes" in docs/features.md."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

import pytest
from conftest import BERLIN, Clock
from homeassistant.core import Context
from house import House, listeners, timers

from custom_components.tars.features.modes import RoomModes

PERSON = Context(user_id="somebody")


def at(hour: int, minute: int = 0, day: int = 10) -> datetime:
    return datetime(2026, 6, day, hour, minute, tzinfo=BERLIN)


@pytest.fixture
def start() -> datetime:
    return at(22)


def bath(flat: House, **more: Any) -> dict[str, Any]:
    light = {"tub": {"bri": 15, "kelvin": 2200}, "ceiling": {"bri": 4, "kelvin": 2200}, "mirror": {"off": True}}
    return {
        "id": "bath",
        "name": "Bath",
        "icon": "bath",
        "room": "bathroom",
        "light": {flat.ids[lamp]: goal for lamp, goal in light.items()},
        "candle": [flat.ids["tub"]],
        "motion": "ignore",
        "empty": 5,
    } | more


def party(flat: House, **more: Any) -> dict[str, Any]:
    return {
        "id": "party",
        "name": "Kitchen party",
        "icon": "party",
        "room": "kitchen",
        "light": {flat.ids["counter"]: {"bri": 70, "kelvin": 2800}},
        "candle": [],
        "motion": "use",
        "until": 360,
    } | more


@pytest.fixture
def flat(hass, house: House) -> House:
    """A bathroom and a kitchen with a sensor each and light on motion, and a study without a sensor."""
    hass.config.latitude, hass.config.longitude, hass.config.elevation = 52.0, 13.0, 0
    house.lamp("tub", "bathroom", effects=True)
    house.lamp("ceiling", "bathroom")
    house.lamp("mirror", "bathroom")
    house.sensor("bath_eye", "bathroom")
    house.lamp("counter", "kitchen")
    house.sensor("kitchen_eye", "kitchen")
    house.lamp("desk", "study")
    house.settings["house"]["hold"] = "hour"
    house.settings["roomModes"] = [bath(house), party(house)]
    return house


async def begin(flat: House, *rooms: str) -> RoomModes:
    await flat.begin("motion", motion={"rooms": list(rooms or ("bathroom", "kitchen")), "minutes": 3})
    return modes(flat)


def modes(flat: House) -> RoomModes:
    return cast(RoomModes, flat.feature("modes"))


async def settle(flat: House, clock: Clock, seconds: float = 2) -> None:
    await flat.hass.async_block_till_done()
    await clock.on(seconds)


# ------------------------------------------------------------------ on


async def test_it_gives_the_room_its_light(flat: House, clock: Clock) -> None:
    await begin(flat)
    await flat.set("bath_eye", "on")
    assert flat.lit() == {"tub", "ceiling", "mirror"}
    assert modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    assert flat.lit() == {"tub", "ceiling"} and modes(flat).is_on("bath")
    assert (flat.level("tub"), flat.level("ceiling")) == (15, 4)
    assert flat.now("tub").attributes["effect"] == "candle"
    assert flat.why("tub") == flat.why("ceiling") == "mode"


async def test_a_candle_begins_alone_and_gets_its_brightness_later(flat: House, clock: Clock) -> None:
    """Together they would be a matter of luck: an effect sets the lamp to values of its own, and a colour ends it."""
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    told = [values for _, _, names, values in flat.calls if names == ["tub"]]
    assert told == [{"effect": "candle"}, {"brightness_pct": 15, "transition": 3}]


async def test_whoever_dims_the_candle_at_once_keeps_their_light(flat: House, clock: Clock) -> None:
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await flat.hass.async_block_till_done()
    await flat.set("tub", "on", by=Context(user_id="somebody"), brightness=200)
    await settle(flat, clock)
    assert flat.level("tub") == 78


async def test_nothing_else_switches_in_the_room(flat: House, clock: Clock) -> None:
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    for state in ("on", "off", "on"):
        await flat.set("bath_eye", state)
        await clock.on(20)
    assert flat.lit() == {"tub", "ceiling"}
    # the other rooms go on as usual
    await flat.set("kitchen_eye", "on")
    assert flat.on("counter") and flat.why("counter") == "motion"


async def test_a_lamp_somebody_uses_stays_and_the_mode_goes_on(flat: House, clock: Clock) -> None:
    await begin(flat)
    await flat.set("bath_eye", "on")
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    await flat.set("mirror", "on", brightness=100)
    await clock.on(5)
    assert flat.on("mirror") and modes(flat).is_on("bath")
    assert not flat.tars.hold.holds and flat.tars.hold.is_held("bathroom")


async def test_what_was_by_hand_before_is_over(flat: House, clock: Clock) -> None:
    await begin(flat)
    await flat.set("mirror", "on", brightness=100)
    await clock.on(3)
    assert flat.tars.hold.is_by_hand("bathroom")
    modes(flat).begin_mode("bath", by=PERSON)
    assert not flat.tars.hold.holds and not flat.tars.hold.is_by_hand("bathroom")


async def test_one_at_a_time_in_each_room(flat: House, clock: Clock) -> None:
    flat.settings["roomModes"].append(bath(flat, id="shower", name="Shower", candle=[]))
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    modes(flat).begin_mode("shower", by=PERSON)
    await settle(flat, clock)
    assert modes(flat).is_on("shower") and not modes(flat).is_on("bath")
    assert flat.now("tub").attributes["effect"] == "off" and flat.level("tub") == 15


async def test_only_the_lamps_somebody_may_switch(flat: House, clock: Clock) -> None:
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON, lamps=[flat.ids["ceiling"]])
    await settle(flat, clock)
    assert flat.lit() == {"ceiling"}


# ------------------------------------------------------------------ off


async def test_an_empty_room_ends_it_in_the_dark(flat: House, clock: Clock) -> None:
    await begin(flat)
    await flat.set("bath_eye", "on")
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    await flat.set("bath_eye", "off")
    await clock.on(minutes=4, seconds=50)
    assert modes(flat).is_on("bath") and flat.lit() == {"tub", "ceiling"}
    await clock.on(15)
    assert not modes(flat).is_on("bath") and not flat.lit()
    # and light on motion is back
    await flat.set("bath_eye", "on")
    assert flat.lit() == {"tub", "ceiling", "mirror"} and flat.now("tub").attributes["effect"] == "off"


async def test_the_minutes_begin_with_the_mode(flat: House, clock: Clock) -> None:
    """The water is running, and nobody is in there yet."""
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await clock.on(minutes=4, seconds=50)
    assert modes(flat).is_on("bath")
    await clock.on(15)
    assert not modes(flat).is_on("bath")


async def test_who_ends_it_gets_the_light_of_the_day(flat: House, clock: Clock) -> None:
    """Also if no sensor sees them: who lies still in a tub moves too little for most of them."""
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await clock.on(minutes=4)
    assert modes(flat).end_mode("bath", by=PERSON)
    await settle(flat, clock)
    light = flat.tars.day.light
    assert flat.lit() == {"tub", "ceiling", "mirror"} and flat.level("tub") == light.level
    assert flat.now("tub").attributes["effect"] == "off" and flat.why("tub") == "mode_over"
    assert not flat.tars.hold.is_held("bathroom")
    # from here on it is a normal evening: it goes off behind them
    await clock.on(minutes=3, seconds=5)
    assert not flat.lit()


async def test_the_clock_ends_it(flat: House, clock: Clock) -> None:
    await begin(flat)
    await flat.set("kitchen_eye", "on")
    modes(flat).begin_mode("party", by=PERSON)
    await settle(flat, clock)
    assert flat.level("counter") == 70
    await clock.to(at(5, 59, day=11))
    assert modes(flat).is_on("party")
    await clock.to(at(6, 1, day=11))
    # somebody is still there
    assert not modes(flat).is_on("party") and flat.on("counter") and flat.level("counter") != 70


async def test_without_a_sensor_the_clock_leaves_it_dark(flat: House, clock: Clock) -> None:
    flat.settings["roomModes"] = [
        party(flat, id="read", room="study", light={flat.ids["desk"]: {"bri": 30}}, until=1350)
    ]
    await begin(flat)
    modes(flat).begin_mode("read", by=PERSON)
    await settle(flat, clock)
    assert flat.lit() == {"desk"}
    await clock.to(at(22, 31))
    assert not flat.lit() and not modes(flat).is_on("read")


async def test_a_sensor_that_says_nothing_ends_nothing(flat: House, clock: Clock) -> None:
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await flat.set("bath_eye", "unavailable")
    await clock.on(minutes=30)
    assert modes(flat).is_on("bath") and flat.lit() == {"tub", "ceiling"}


async def test_away_ends_it(flat: House, clock: Clock) -> None:
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    await flat.mode("away")
    assert not modes(flat).is_on("bath") and not modes(flat).begin_mode("bath", by=PERSON)
    await flat.mode("away", False)
    assert not modes(flat).is_on("bath")


@pytest.mark.parametrize("gone", ["mode", "room"])
async def test_what_is_taken_out_of_the_settings_is_over(flat: House, clock: Clock, gone: str) -> None:
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    if gone == "mode":
        flat.settings["roomModes"] = []
    else:
        flat.settings["rooms"] = [room for room in flat.settings["rooms"] if room["id"] != "bathroom"]
        for placed in flat.settings["devices"].values():
            if placed.get("room") == "bathroom":
                del placed["room"]
        flat.settings["options"]["motion"]["rooms"] = ["kitchen"]
    await flat.save()
    assert not modes(flat).is_on("bath") and not flat.tars.hold.is_held("bathroom")


# ------------------------------------------------------------------ whoever moves gets this light


async def test_motion_uses_the_light_of_the_mode(flat: House, clock: Clock) -> None:
    await begin(flat)
    await flat.set("kitchen_eye", "on")
    modes(flat).begin_mode("party", by=PERSON)
    await settle(flat, clock)
    await flat.set("kitchen_eye", "off")
    await clock.on(minutes=3, seconds=5)
    assert not flat.lit() and modes(flat).is_on("party")
    await flat.set("kitchen_eye", "on")
    await settle(flat, clock)
    assert flat.lit() == {"counter"} and flat.level("counter") == 70 and flat.why("counter") == "mode"


async def test_who_switches_it_off_sits_in_the_dark(flat: House, clock: Clock) -> None:
    await begin(flat)
    await flat.set("kitchen_eye", "on")
    modes(flat).begin_mode("party", by=PERSON)
    await settle(flat, clock)
    await flat.set("counter", "off")
    await flat.set("kitchen_eye", "off")
    await clock.on(30)
    await flat.set("kitchen_eye", "on")
    await settle(flat, clock)
    assert not flat.lit()
    # once everybody has left, it is a new beginning
    await flat.set("kitchen_eye", "off")
    await clock.on(minutes=3, seconds=5)
    await flat.set("kitchen_eye", "on")
    await settle(flat, clock)
    assert flat.lit() == {"counter"}


# ------------------------------------------------------------------ a restart, and trying it out


async def test_a_restart_changes_nothing(flat: House, clock: Clock) -> None:
    await begin(flat)
    await flat.set("bath_eye", "on")
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    calls = len(flat.calls)
    await flat.restart()
    await clock.on(minutes=2)
    assert modes(flat).is_on("bath") and len(flat.calls) == calls and flat.lit() == {"tub", "ceiling"}
    await flat.set("bath_eye", "off")
    await clock.on(minutes=5, seconds=5)
    assert not modes(flat).is_on("bath") and not flat.lit()


async def test_it_ends_on_time_although_tars_was_off(flat: House, clock: Clock) -> None:
    await begin(flat)
    modes(flat).begin_mode("party", by=PERSON)
    await settle(flat, clock)
    await flat.restart(clock.to(at(7, day=11)))
    assert not modes(flat).is_on("party") and not flat.lit()


async def test_trying_it_out_can_be_taken_back(flat: House, clock: Clock) -> None:
    await begin(flat)
    await flat.set("mirror", "on", brightness=128)
    await clock.on(3)
    assert modes(flat).try_out(bath(flat), PERSON)
    await settle(flat, clock)
    assert flat.lit() == {"tub", "ceiling"} and not modes(flat).is_on("bath")
    assert modes(flat).back(PERSON)
    await settle(flat, clock)
    assert flat.lit() == {"mirror"} and flat.level("mirror") == 50
    assert not modes(flat).back(PERSON)


async def test_it_leaves_nothing_behind(hass, flat: House, clock: Clock) -> None:
    before = listeners(hass)
    await begin(flat)
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    await flat.stop()
    assert listeners(hass) == before and timers(hass) == 0


# ------------------------------------------------------------------ what people see


async def test_everybody_sees_what_is_on(flat: House, clock: Clock) -> None:
    await begin(flat)
    shown = {mode["id"]: mode for mode in modes(flat).shown(lambda _: True)["roomModes"]}
    assert shown["bath"]["candle"] == [flat.ids["tub"]] and shown["bath"]["empty"] == 5 and "on" not in shown["bath"]
    assert shown["party"]["until"] == 360 and shown["party"]["motion"] == "use"
    modes(flat).begin_mode("bath", by=PERSON)
    await settle(flat, clock)
    shown = {mode["id"]: mode for mode in modes(flat).shown(lambda _: True)["roomModes"]}
    assert shown["bath"]["on"] == "2026-06-10T22:00:00+02:00"
    assert flat.tars.status.state == "Bath (Bathroom)"
    # who may see none of its lamps does not hear of it
    assert modes(flat).shown(lambda _: False) == {"roomModes": []}
    only = modes(flat).shown(lambda entity: entity == flat.entity("ceiling"))["roomModes"]
    assert [list(mode["light"]) for mode in only] == [[flat.ids["ceiling"]]] and only[0]["candle"] == []
