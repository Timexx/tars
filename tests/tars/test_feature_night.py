"""The night: everything off at a time of its own, the night that begins early, and the day that does. See "The night" in
docs/features.md."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from conftest import BERLIN
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import Unauthorized
from house import House, listeners, timers
from test_own_actions import act, person

from custom_components.tars import services

PERSON = Context(user_id="somebody")


def at(day: int, hour: int, minute: int = 0, second: int = 0, month: int = 6) -> datetime:
    return datetime(2026, month, day, hour, minute, second, tzinfo=BERLIN)


# a Wednesday. The evening begins at 18:00, the night at 23:00. Saturday and Sunday are free.
@pytest.fixture
def start() -> datetime:
    return at(10, 22)


@pytest.fixture
def flat(hass: HomeAssistant, house: House) -> House:
    hass.config.latitude, hass.config.longitude, hass.config.elevation = 52.0, 13.0, 0
    house.lamp("sofa", "living_room", state="on")
    house.lamp("shelf", "living_room", state="on")
    house.lamp("counter", "kitchen", state="on")
    house.lamp("bed", "bedroom", state="on")  # not chosen
    house.sensor("eye", "living_room", "presence")
    house.settings["house"]["hold"] = "morning"
    return house


OFF_AT = {"work": 1440, "free": 1500}


async def begin(flat: House, off: tuple[str, ...] = ("sofa", "shelf", "counter"), **more: Any) -> None:
    options = {"off": [flat.ids[name] for name in off], "offAt": OFF_AT} | more
    await flat.begin("evening", evening=options)


def went_off(flat: House) -> list[str]:
    return sorted(name for _, action, names, _ in flat.calls if action.endswith("turn_off") for name in names)


# ---------------------------------------------------------------- everything off, at a time of its own


@pytest.mark.parametrize(
    ("start", "off"),
    [
        (at(10, 22), at(11, 0)),  # tomorrow is a work day
        (at(12, 22), at(13, 1)),  # a Friday: tomorrow is free
        (at(14, 22), at(15, 0)),  # a Sunday
    ],
)
async def test_at_its_own_time_and_not_with_the_night(flat: House, clock: Any, start: datetime, off: datetime) -> None:
    await begin(flat)
    await clock.to(off - timedelta(seconds=5))
    assert flat.tars.day.phase == "night" and flat.lit() == {"sofa", "shelf", "counter", "bed"}
    await clock.to(off + timedelta(seconds=1))
    assert flat.lit() == {"bed"} and flat.calls[-1][3] == {"transition": 20} and flat.why("counter") == "night"


async def test_a_holiday_has_the_time_of_a_free_day(flat: House, clock: Any) -> None:
    await begin(flat)
    await flat.mode("holiday")
    await clock.to(at(11, 0, 59))
    assert "sofa" in flat.lit()
    await clock.to(at(11, 1, 0, 1))
    assert flat.lit() == {"bed"}


async def test_also_what_somebody_has_set_by_hand(flat: House, clock: Any) -> None:
    """Until the morning is what they have chosen for light by hand, and that is why it would burn all night."""
    await begin(flat)
    await flat.set("counter", "on", by=PERSON, brightness=100)
    await clock.on(seconds=5)
    assert flat.tars.hold.is_by_hand("kitchen")
    await clock.to(at(11, 0, 0, 1))
    assert flat.lit() == {"bed"} and not flat.tars.hold.is_held("kitchen")


async def test_not_what_somebody_asked_to_be_left_alone(flat: House, clock: Any) -> None:
    await begin(flat)
    await flat.tars.hold.async_hold(["kitchen"], "morning")
    await clock.to(at(11, 2))
    assert flat.lit() == {"counter", "bed"}


async def test_it_waits_for_who_is_still_up(flat: House, clock: Any) -> None:
    await begin(flat)
    await flat.set("eye", "on")
    await clock.to(at(11, 1))
    assert flat.lit() == {"sofa", "shelf", "bed"}  # the empty kitchen is dark
    await flat.set("eye", "off")
    await clock.on(minutes=4)
    assert "sofa" in flat.lit()  # only gone for a glass of water
    await flat.set("eye", "on")
    await clock.on(minutes=20)
    await flat.set("eye", "off")
    await clock.on(minutes=6, seconds=5)
    assert flat.lit() == {"bed"}


async def test_only_once_a_night(flat: House, clock: Any) -> None:
    await begin(flat)
    await clock.to(at(11, 0, 5))
    await flat.set("counter", "on", by=PERSON)
    await clock.to(at(11, 9))
    assert "counter" in flat.lit() and len(went_off(flat)) == 3
    await clock.to(at(12, 0, 0, 1))
    assert flat.lit() == {"bed"}


async def test_who_switches_on_right_after_it_keeps_it(flat: House, clock: Any) -> None:
    await begin(flat)
    await clock.to(at(11, 0, 0, 5))
    await flat.set("counter", "on", by=PERSON)
    await clock.on(minutes=3)
    assert "counter" in flat.lit()


async def test_a_lamp_that_has_missed_it_is_told_again(flat: House, clock: Any) -> None:
    await begin(flat)
    flat.silent = {"shelf"}
    await clock.to(at(11, 0, 0, 1))
    flat.silent = set()
    assert flat.lit() == {"shelf", "bed"}
    await clock.on(seconds=36)
    assert flat.lit() == {"bed"} and went_off(flat).count("shelf") == 2 and went_off(flat).count("sofa") == 1


async def test_after_a_party(flat: House, clock: Any) -> None:
    await begin(flat)
    await flat.mode("party")
    await clock.to(at(11, 1, 30))
    assert "counter" in flat.lit()
    await flat.mode("party", False)
    assert flat.lit() == {"bed"}


async def test_not_while_away(flat: House, clock: Any) -> None:
    await begin(flat)
    await flat.mode("away")
    await clock.to(at(10, 23, 55))
    for name in ("sofa", "counter"):
        await flat.set(name, "on")  # leaving had switched them off, and will do so again after ten quiet minutes
    await clock.to(at(11, 0, 1))
    assert {"sofa", "counter"} <= flat.lit()
    await flat.mode("away", False)
    assert {"sofa", "counter"} <= flat.lit()  # whoever comes home that late keeps the light


async def test_a_restart_in_between_makes_up_for_it_once(flat: House, clock: Any) -> None:
    await begin(flat)
    await flat.restart(clock.to(at(11, 0, 20)))
    assert flat.lit() == {"bed"}
    await flat.set("counter", "on", by=PERSON)
    await flat.restart(clock.on(minutes=5))
    await clock.on(minutes=30)
    assert "counter" in flat.lit()


async def test_a_restart_while_it_waits_for_somebody(flat: House, clock: Any) -> None:
    await begin(flat)
    await flat.set("eye", "on")
    await clock.to(at(11, 0, 30))
    await flat.restart()
    assert "sofa" in flat.lit()
    await flat.set("eye", "off")
    await clock.on(minutes=6, seconds=5)
    assert flat.lit() == {"bed"}


async def test_chosen_in_the_middle_of_the_night_it_begins_with_the_next(flat: House, clock: Any) -> None:
    await flat.begin("evening", evening={"off": []})
    await clock.to(at(11, 0, 30))
    flat.settings["options"]["evening"] |= {"off": [flat.ids["sofa"]], "offAt": OFF_AT}
    await flat.save()
    await clock.on(minutes=10)
    assert "sofa" in flat.lit()
    await clock.to(at(12, 0, 0, 1))
    assert "sofa" not in flat.lit()


async def test_evening_light_with_an_end_of_its_own_and_once_longer(flat: House, clock: Any) -> None:
    on = [flat.ids["sofa"], flat.ids["shelf"]]
    await begin(flat, on=on, until={"work": 1350, "free": 1350})
    await clock.to(at(10, 22, 30, 1))
    assert flat.lit() == {"counter", "bed"}
    await flat.set("sofa", "on", by=PERSON)  # somebody wants it again
    await clock.to(at(11, 0, 0, 1))
    assert flat.lit() == {"bed"}
    # tonight the shelf stays on until two
    await clock.to(at(11, 20))
    await flat.set("shelf", "on")
    assert flat.feature("evening").choose("evening", [flat.ids["shelf"]], at(12, 2), PERSON)
    await clock.to(at(12, 1))
    assert flat.lit() == {"shelf", "bed"}
    await clock.to(at(12, 2, 0, 1))
    assert flat.lit() == {"bed"}


async def test_evening_light_without_one_goes_off_with_everything(flat: House, clock: Any) -> None:
    await begin(flat, on=[flat.ids["sofa"]])
    shown = flat.feature("evening").shown(lambda _: True)["evening"][0]
    assert shown["to"].startswith("2026-06-11T00:00") and set(shown["lamps"].values()) == {shown["to"]}
    await clock.to(at(11, 0, 0, 1))
    assert flat.lit() == {"bed"} and went_off(flat) == ["counter", "shelf", "sofa"]


@pytest.mark.parametrize("start", [at(24, 22, month=10), at(28, 22, month=3)])
async def test_when_the_clock_changes(flat: House, clock: Any, start: datetime) -> None:
    await begin(flat)
    await clock.on(hours=2, seconds=1)
    assert "sofa" in flat.lit() if start.month == 10 else True
    await clock.to(datetime(2026, start.month, start.day + 1, 9, tzinfo=BERLIN))
    assert flat.lit() == {"bed"} and went_off(flat) == ["counter", "shelf", "sofa"]


async def test_nothing_is_left_behind(hass: HomeAssistant, flat: House, clock: Any) -> None:
    before = listeners(hass)
    await begin(flat)
    await flat.set("eye", "on")
    await clock.to(at(11, 0, 1))
    await flat.stop()
    assert listeners(hass) == before and timers(hass) == 0


# ---------------------------------------------------------------- the night begins now


async def test_night_now_is_the_night_for_everything(flat: House, clock: Any) -> None:
    await begin(flat)
    bright = flat.tars.day.light.level
    await clock.to(at(10, 22, 10))
    assert flat.tars.day.turn("night")
    await clock.on(seconds=1)
    assert flat.tars.day.phase == "night" and flat.tars.day.light.level <= bright
    # whoever says good night does not wait until midnight for it
    assert flat.lit() == {"bed"}
    await clock.to(at(11, 12))
    assert (flat.tars.day.phase, flat.tars.day.turned) == ("day", None)
    await clock.to(at(11, 22, 30))
    assert flat.tars.day.phase != "night"


async def test_the_night_can_begin_without_switching_off(flat: House, clock: Any) -> None:
    """One of them goes to bed with a film, the other one still sits in the light."""
    await begin(flat)
    await clock.to(at(10, 22, 10))
    lit = flat.lit()
    assert flat.tars.day.turn("night", keep=True) and flat.tars.day.phase == "night"
    await clock.to(at(10, 23, 50))
    assert flat.lit() == lit and len(lit) > 1
    await clock.to(at(11, 0, 1))
    assert flat.lit() == {"bed"}


async def test_without_a_time_of_its_own_everything_goes_off_with_the_night_of_the_plan(flat: House, clock: Any) -> None:
    await begin(flat)
    del flat.settings["options"]["evening"]["offAt"]
    await flat.save()
    await clock.to(at(10, 22, 10))
    lit = flat.lit()
    flat.tars.day.turn("night", keep=True)
    await flat.restart()
    await clock.to(at(10, 22, 59))
    assert flat.lit() == lit
    await clock.to(at(10, 23, 1))
    assert flat.lit() < lit


@pytest.fixture
def can_act(hass: HomeAssistant, flat: House, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    services.async_register(hass)
    monkeypatch.setattr(services, "_running", lambda _hass: flat.tars)
    yield


async def test_the_action(flat: House, clock: Any, can_act: None) -> None:
    await begin(flat)
    for _ in range(2):  # twice does not hurt
        await act(flat, "day", to="night")
        assert flat.tars.day.turned == "night"
    await act(flat, "day", to="plan")
    assert flat.tars.day.turned is None and flat.tars.day.phase != "night"
    await act(flat, "day", to="night", keep_lights=True)
    assert flat.tars.day.keeps_lights(date(2026, 6, 10))
    await act(flat, "day", to="plan")
    await flat.hass.auth.async_create_user("Owner", group_ids=["system-admin"])
    with pytest.raises(Unauthorized):  # may only use one lamp
        await act(flat, "day", await person(flat, "sofa"), to="night")


# ---------------------------------------------------------------- somebody is up


@pytest.fixture
def early(flat: House) -> House:
    flat.sensor("bath", "bathroom")
    flat.settings["house"]["up"] = {"rooms": ["bathroom"], "from": 300}
    return flat


@pytest.mark.parametrize("start", [at(11, 4)])
async def test_who_stays_in_the_bathroom_is_up(early: House, clock: Any) -> None:
    await early.begin()
    day = early.tars.day
    await clock.to(at(11, 4, 30))
    await early.set("bath", "on")
    await clock.on(minutes=10)
    assert day.phase == "night"  # too early
    await early.set("bath", "off")
    await clock.to(at(11, 5, 10))
    await early.set("bath", "on")
    await clock.on(seconds=110)
    await early.set("bath", "off")
    await clock.on(minutes=3)
    assert day.phase == "night"  # only a short visit
    await early.set("bath", "on")
    await clock.on(seconds=60)
    await early.set("bath", "off")
    await clock.on(seconds=20)
    await early.set("bath", "on")  # the same visit
    await clock.on(seconds=41)
    assert (day.phase, day.turned) == ("active", "up")
    await clock.to(at(11, 8, 31))
    assert (day.phase, day.turned) == ("day", None)
    await clock.to(at(12, 0))
    assert day.phase == "night"


@pytest.mark.parametrize("start", [at(11, 4)])
async def test_somebody_who_is_there_already_when_it_counts(early: House, clock: Any) -> None:
    await early.begin()
    await clock.to(at(11, 4, 50))
    await early.set("bath", "on")
    await clock.to(at(11, 5, 0, 1))
    assert early.tars.day.turned == "up"


@pytest.mark.parametrize("start", [at(11, 4)])
@pytest.mark.parametrize("case", ["away", "not chosen", "a guest"])
async def test_nobody_is_up_then(early: House, clock: Any, case: str) -> None:
    if case == "not chosen":
        del early.settings["house"]["up"]
    await early.begin()
    if case == "away":
        await early.mode("away")
    if case == "a guest":
        early.tars.automatic.guest_room = lambda room: room == "bathroom"
        early.feature("up").async_review()
    await clock.to(at(11, 5, 10))
    await early.set("bath", "on")
    await clock.on(minutes=10)
    assert early.tars.day.turned is None


@pytest.mark.parametrize("start", [at(11, 4)])
@pytest.mark.parametrize("everybody", [False, True])
async def test_who_still_sleeps_is_woken_as_planned(early: House, clock: Any, everybody: bool) -> None:
    await early.set("bed", "off")
    await early.begin("wake", wake={"lamps": [early.ids["bed"]]})
    await clock.to(at(11, 5, 10))
    early.tars.day.turn("up", everybody)
    shown = early.feature("wake").shown(lambda _: True)["wake"]
    assert shown["at"].startswith("2026-06-12" if everybody else "2026-06-11T06:30")
    await clock.to(at(11, 6, 31))
    assert early.on("bed") is not everybody


# ---------------------------------------------------------------- others hear of a switch-off timer


async def test_a_timer_tells_others(hass: HomeAssistant, flat: House, clock: Any) -> None:
    flat.tv("tv", "bedroom")
    told: list[tuple[str, int | None]] = []

    @callback
    def note(event: Any) -> None:
        assert event.data["entity_id"] == flat.entity("tv")
        told.append((event.data["what"], event.data.get("minutes")))

    hass.bus.async_listen("tars_timer", note)
    await flat.begin("timer", timer={"devices": [flat.ids["tv"]]})
    timer = flat.feature("timer")
    timer.set(flat.ids["tv"], 30)
    timer.set(flat.ids["tv"], 60)
    await clock.on(minutes=61)
    assert told == [("set", 30), ("set", 60), ("ended", None)]
    told.clear()
    await flat.set("tv", "on")
    timer.set(flat.ids["tv"], 30)
    timer.set(flat.ids["tv"], None)
    timer.set(flat.ids["tv"], None)
    timer.set(flat.ids["tv"], 30)
    await clock.on(minutes=5)
    await flat.set("tv", "off", by=PERSON)
    await hass.async_block_till_done()
    assert told == [("set", 30), ("cancelled", None), ("set", 30), ("cancelled", None)]
    told.clear()
    await flat.set("tv", "on")
    flat.silent = {"tv"}
    timer.set(flat.ids["tv"], 1)
    await clock.on(minutes=15)
    assert told == [("set", 1), ("failed", None)]
