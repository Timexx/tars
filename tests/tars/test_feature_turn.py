"""Light moments go with the time of day, and get brighter only for who stays. See "With the time of day" and "Only for
who stays" in docs/moments.md."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from conftest import BERLIN
from homeassistant.core import Context, HomeAssistant
from house import House
from test_feature_choreo import bri, choreo, moment

PERSON = Context(user_id="somebody")


def at(hour: int, minute: int = 0, second: int = 0, day: int = 10) -> datetime:
    return datetime(2026, 6, day, hour, minute, second, tzinfo=BERLIN)


# the evening begins at 18:00, the quiet part at 21:30, the night at 23:00
@pytest.fixture
def start() -> datetime:
    return at(22, 30)


@pytest.fixture
def flat(hass: HomeAssistant, house: House) -> House:
    hass.config.latitude, hass.config.longitude, hass.config.elevation = 52.0, 13.0, 0
    house.lamp("counter", "kitchen")
    house.lamp("table", "kitchen")
    house.lamp("mirror", "kitchen")
    house.sensor("eye", "kitchen", "presence")
    house.lamp("sofa", "living_room")
    house.settings["house"]["hold"] = "morning"
    return house


LOOKS: dict[str, Any] = {
    "all": {"counter": bri(90, kelvin=3000), "table": bri(60), "mirror": {"off": True}},
    "night": {"counter": bri(5, kelvin=2000), "table": {"off": True}, "mirror": bri(3, rgb=[255, 80, 0])},
}


def arrive(flat: House, *steps: tuple[Any, ...], looks: dict[str, Any] | None = None, **more: Any) -> dict[str, Any]:
    steps = steps or ((0, 500, ["counter", "table", "mirror"]),)
    return moment(flat, "arrive", *steps, plays="room", room="kitchen", looks=looks or LOOKS, **more)


async def begin(flat: House, *moments: dict[str, Any], **motion: Any) -> None:
    await flat.begin(
        "motion", "choreo", "follow", choreo={"moments": list(moments)}, motion={"rooms": ["kitchen"]} | motion
    )


def levels(flat: House) -> dict[str, int]:
    return {name: flat.level(name) for name in ("counter", "table", "mirror") if flat.on(name)}


# ---------------------------------------------------------------- with the time of day


async def test_the_picture_of_the_night_follows_that_of_the_evening(flat: House, clock: Any) -> None:
    await begin(flat, arrive(flat))
    await flat.set("eye", "on")
    await clock.on(seconds=1)
    assert levels(flat) == {"counter": 90, "table": 60}
    calls = len(flat.calls)
    await clock.to(at(22, 59, 58))
    assert len(flat.calls) == calls
    await clock.to(at(23, 0, 1))
    assert levels(flat) == {"counter": 5, "mirror": 3}
    assert {values["transition"] for *_, values in flat.calls[calls:]} == {60.0}
    assert flat.now("counter").attributes["color_temp_kelvin"] == 2000
    # still because somebody has come, so it goes off behind them
    assert flat.why("counter") == flat.why("mirror") == "motion"
    await flat.set("eye", "off")
    await clock.on(minutes=5, seconds=5)
    assert flat.lit() == set()


async def test_nothing_goes_on_in_an_empty_room(flat: House, clock: Any) -> None:
    await begin(flat, arrive(flat))
    await flat.set("eye", "on")
    await flat.set("eye", "off")
    await clock.on(minutes=6)
    assert flat.lit() == set()
    calls = len(flat.calls)
    await clock.to(at(23, 1))
    assert len(flat.calls) == calls


async def test_not_where_somebody_has_changed_it(flat: House, clock: Any) -> None:
    await begin(flat, arrive(flat))
    await flat.set("eye", "on")
    await clock.on(seconds=1)
    await flat.set("table", "on", by=PERSON, brightness=255)
    await clock.to(at(23, 1))
    assert levels(flat) == {"counter": 90, "table": 100}


async def test_who_has_asked_tars_for_the_light_of_the_room_gets_it_too(flat: House, clock: Any) -> None:
    await begin(flat, arrive(flat))
    assert choreo(flat).play("arrive", by=PERSON)
    await flat.hass.async_block_till_done()
    assert flat.tars.hold.is_by_hand("kitchen")
    await clock.to(at(23, 0, 1))
    assert levels(flat) == {"counter": 5, "mirror": 3} and flat.tars.automatic.by_person(flat.ids["counter"])
    assert flat.tars.hold.is_by_hand("kitchen")


async def test_not_in_a_room_that_is_to_be_left_alone(flat: House, clock: Any) -> None:
    await begin(flat, arrive(flat))
    await flat.set("eye", "on")
    await flat.tars.hold.async_hold(["kitchen"], "morning")
    await clock.to(at(23, 1))
    assert levels(flat) == {"counter": 90, "table": 60}


async def test_a_moment_somebody_has_chosen_stays(flat: House, clock: Any) -> None:
    film = moment(flat, "film", (0, 500, ["counter"]), room="kitchen", looks=LOOKS)
    await begin(flat, film)
    assert choreo(flat).play("film", by=PERSON)
    await clock.to(at(23, 1))
    assert levels(flat) == {"counter": 90}


async def test_lamps_that_go_with_the_day_are_left_to_it(flat: House, clock: Any) -> None:
    await begin(flat, arrive(flat, looks={"all": {"counter": {"day": 50}}, "night": {"table": bri(7)}}))
    await flat.set("eye", "on")
    await clock.on(seconds=1)
    await clock.to(at(23, 0, 1))
    assert flat.level("table") == 7
    asked = [values for _, _, names, values in flat.calls if "counter" in names]
    assert all(values["transition"] != 60.0 for values in asked)
    assert flat.tars.automatic.light_share(flat.ids["counter"]) == (50, False)


async def test_one_that_is_just_playing_turns_at_its_end(flat: House, clock: Any) -> None:
    await clock.to(at(22, 59, 50))
    await begin(flat, arrive(flat, (0, 500, ["counter"]), (20_000, 500, ["table"])))
    await flat.set("eye", "on")
    await clock.to(at(23, 0, 5))
    assert levels(flat) == {"counter": 90}
    await clock.to(at(23, 0, 12))
    assert levels(flat) == {"counter": 5}


async def test_after_a_restart_in_between(flat: House, clock: Any) -> None:
    await begin(flat, arrive(flat))
    await flat.set("eye", "on")
    await clock.on(seconds=1)
    await flat.restart(clock.to(at(23, 5)))
    assert levels(flat) == {"counter": 5, "mirror": 3}


async def test_night_now_turns_it_as_well(flat: House, clock: Any) -> None:
    await begin(flat, arrive(flat))
    await flat.set("eye", "on")
    await clock.on(seconds=1)
    assert flat.tars.day.turn("night")
    await flat.hass.async_block_till_done()
    assert levels(flat) == {"counter": 5, "mirror": 3}


# ---------------------------------------------------------------- only for who stays


def stays(flat: House, **more: Any) -> dict[str, Any]:
    """Somebody passes through, or gets dressed: after 45 seconds it gets bright."""
    made = arrive(flat, (0, 500, ["counter"], bri(20)), (45_000, 3000, ["counter"], bri(90)), **more)
    made["on"][1]["stay"] = True
    return made


@pytest.mark.parametrize(("leaves", "bright"), [(10, False), (30, False), (40, True), (46, True), (None, True)])
async def test_it_gets_bright_only_for_who_stays(flat: House, clock: Any, leaves: int | None, bright: bool) -> None:
    await begin(flat, stays(flat))
    await flat.set("eye", "on")
    began = clock.now
    if leaves:
        await clock.on(seconds=leaves)
        await flat.set("eye", "off")
    await clock.to(began.replace(microsecond=0) + (at(0, 0, 50) - at(0)))
    assert levels(flat) == {"counter": 90 if bright else 20}


async def test_who_comes_back_and_stays_gets_it_then(flat: House, clock: Any) -> None:
    await begin(flat, stays(flat))
    await flat.set("eye", "on")
    await clock.on(seconds=10)
    await flat.set("eye", "off")
    await clock.on(seconds=90)
    await flat.set("eye", "on")
    await clock.on(seconds=40)
    assert levels(flat) == {"counter": 20}
    await clock.on(seconds=6)
    assert levels(flat) == {"counter": 90}
    calls = len(flat.calls)
    for _ in range(2):  # and that is that
        await flat.set("eye", "off")
        await clock.on(seconds=30)
        await flat.set("eye", "on")
        await clock.on(seconds=60)
    assert len(flat.calls) == calls


async def test_the_rest_of_a_moment_goes_on(flat: House, clock: Any) -> None:
    made = stays(flat)
    made["tracks"].append({"id": "late", "name": "Late", "lamps": [flat.ids["table"]]})
    made["on"].append({"id": "x", "track": "late", "at": 50_000, "len": 500, "to": bri(40)})
    await begin(flat, made)
    await flat.set("eye", "on")
    await clock.on(seconds=10)
    await flat.set("eye", "off")
    await clock.on(seconds=45)
    assert levels(flat) == {"counter": 20, "table": 40}


async def test_without_a_sensor_that_answers_somebody_is_there(flat: House, clock: Any) -> None:
    await begin(flat, stays(flat))
    await flat.set("eye", "on")
    await flat.set("eye", "unavailable")
    await clock.on(seconds=46)
    assert levels(flat) == {"counter": 90}


async def test_a_restart_before_it(flat: House, clock: Any) -> None:
    made = stays(flat)
    made["on"][1]["at"] = 90_000
    await begin(flat, made)
    await flat.set("eye", "on")
    await clock.on(seconds=30)
    await flat.restart(clock.on(seconds=5))
    await clock.on(seconds=50)
    assert levels(flat) == {"counter": 20}
    await clock.on(seconds=7)
    assert levels(flat) == {"counter": 90}


async def test_in_the_editor_it_is_seen_in_any_case(flat: House, clock: Any) -> None:
    await begin(flat)
    assert choreo(flat).try_out(stays(flat), True, 0, PERSON)
    await clock.on(seconds=49)
    assert levels(flat) == {"counter": 90}
