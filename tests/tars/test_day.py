"""The day phase and its light, worked out by hand from docs/architecture.md."""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("homeassistant")

from conftest import BERLIN, Clock
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.tars.layers.curve import Glow, light_at
from custom_components.tars.layers.day import DayLayer, day_of, light_of, moment_at, tars_date
from custom_components.tars.layers.mode import ModeLayer
from custom_components.tars.layers.sun import sunset
from custom_components.tars.settings import check
from custom_components.tars.store import Memory, SettingsStore

A_NIGHT = ["day", "evening", "winddown", "night", "early", "waking", "active", "day"]
PHASES = ("early", "waking", "active", "day", "evening", "winddown", "night")
WORK = dict(zip(PHASES, (330, 375, 420, 510, 1080, 1290, 1365), strict=True))
FREE = dict(zip(PHASES, (480, 525, 600, 720, 1140, 1380, 1500), strict=True))


def at(day: int, hour: int, minute: int = 0, month: int = 6, second: int = 0) -> datetime:
    """A moment in Berlin in 2026. 2026-06-10 is a Wednesday, the 12th a Friday, the 15th a Monday."""
    return datetime(2026, month, day, hour, minute, second, tzinfo=BERLIN)


@pytest.fixture(autouse=True)
def berlin() -> Any:
    before = dt_util.get_default_time_zone()
    dt_util.set_default_time_zone(BERLIN)
    yield
    dt_util.set_default_time_zone(before)


@pytest.fixture
def home(settings: dict[str, Any]) -> dict[str, Any]:
    house = settings["house"]
    house["plan"] = {"work": dict(WORK), "free": dict(FREE)}
    house["skip"] = {"work": [], "free": []}
    house["freeOwn"] = True
    house["dusk"] = False
    house["modes"] = dict.fromkeys(("holiday", "away", "guests", "party"), True)
    return check(settings)


def phase_at(settings: dict[str, Any], moment: datetime, holiday: bool = False) -> tuple[str, bool]:
    found = moment_at(settings, holiday, moment)
    return found.phase, found.day_off


def light(settings: dict[str, Any], moment: datetime, mode: str = "normal", holiday: bool = False) -> Glow | None:
    found = moment_at(settings, holiday, moment)
    return light_of(settings["house"]["curve"], found, moment.timestamp(), mode)


# ------------------------------------------------------------------ worked out by hand


def test_a_day_begins_at_three() -> None:
    assert tars_date(at(10, 2, 59)) == date(2026, 6, 9)
    assert tars_date(at(10, 3)) == date(2026, 6, 10)


def test_the_plan_of_a_friday_and_a_sunday(home: dict[str, Any]) -> None:
    friday = day_of(home, False, at(12, 12))
    assert (friday.free_morning, friday.free_evening) == (False, True)
    assert friday.plan == {**{p: WORK[p] for p in PHASES[:4]}, **{p: FREE[p] for p in PHASES[4:]}}
    sunday = day_of(home, False, at(14, 12))
    assert (sunday.free_morning, sunday.free_evening) == (True, False)
    assert sunday.plan == {**{p: FREE[p] for p in PHASES[:4]}, **{p: WORK[p] for p in PHASES[4:]}}
    assert day_of(home, False, at(13, 2, 59)).date == date(2026, 6, 12)


@pytest.mark.parametrize(
    ("day", "hour", "minute", "phase", "day_off"),
    [
        (12, 5, 29, "night", False),  # Thursday night, a workday night
        (12, 5, 30, "early", False),  # Friday morning is a workday morning
        (12, 8, 30, "day", False),
        (12, 18, 30, "day", False),  # on Friday evening the day off counts
        (12, 19, 0, "evening", True),
        (12, 23, 0, "winddown", True),
        (13, 0, 59, "winddown", True),
        (13, 1, 0, "night", True),  # night after midnight
        (13, 7, 59, "night", True),  # Saturday: sleeping in
        (13, 8, 0, "early", True),
        (13, 19, 0, "evening", True),
        (14, 8, 0, "early", True),
        (14, 18, 0, "evening", False),  # Sunday evening is a workday evening
        (14, 22, 45, "night", False),
        (15, 3, 0, "night", False),
        (15, 5, 30, "early", False),
    ],
)
def test_a_week(home: dict[str, Any], day: int, hour: int, minute: int, phase: str, day_off: bool) -> None:
    assert phase_at(home, at(day, hour, minute)) == (phase, day_off)


def test_holiday_makes_every_day_a_day_off(home: dict[str, Any]) -> None:
    assert phase_at(home, at(10, 7), holiday=True) == ("night", True)
    assert phase_at(home, at(10, 8), holiday=True) == ("early", True)
    assert phase_at(home, at(10, 18, 30), holiday=True) == ("day", True)
    assert phase_at(home, at(14, 19), holiday=True) == ("evening", True)


def test_left_out_phases_do_not_exist(home: dict[str, Any]) -> None:
    home["house"]["skip"]["work"] = ["early", "waking", "winddown"]
    assert phase_at(home, at(10, 6, 30)) == ("night", False)
    assert phase_at(home, at(10, 7)) == ("active", False)
    assert phase_at(home, at(10, 22)) == ("evening", False)
    # the light glides from the night that was still going on
    assert light(home, at(10, 7)) == Glow(5, 2000)
    assert light(home, at(10, 7, 5)) == Glow(53, 2400)


def test_a_late_day_and_an_early_evening(home: dict[str, Any]) -> None:
    home["house"]["plan"]["free"] = dict(zip(PHASES, (480, 525, 600, 1200, 1200, 1380, 1500), strict=True))
    # Sunday: the day of a day off begins at 20:00, the workday evening would begin at 18:00
    assert phase_at(home, at(14, 19, 59)) == ("active", True)
    assert phase_at(home, at(14, 20)) == ("evening", False)
    assert day_of(home, False, at(14, 12)).plan["evening"] == 1200
    # the day never had any time, so the light comes from "active" and does not jump
    assert light(home, at(14, 19, 59)) == light(home, at(14, 20)) == Glow(100, 3000)


def test_a_day_that_has_nothing_of_its_own(home: dict[str, Any]) -> None:
    home["house"]["skip"] = {"work": ["early", "waking", "active", "day"], "free": ["evening", "winddown", "night"]}
    # Friday takes its morning from the workday and its evening from the day off: both are left out
    assert phase_at(home, at(12, 12)) == ("night", False)
    assert phase_at(home, at(12, 23)) == ("night", False)
    assert moment_at(home, False, at(12, 12)).next_phase == "early"
    assert moment_at(home, False, at(12, 12)).next_at == at(13, 8).timestamp()
    assert light(home, at(12, 12)) == Glow(5, 2000)


def test_a_home_with_one_time_for_everything(home: dict[str, Any]) -> None:
    home["house"]["plan"] = {kind: dict.fromkeys(PHASES, 600) for kind in ("work", "free")}
    found = moment_at(home, False, at(10, 12))
    assert (found.phase, found.next_phase, found.next_at) == ("night", "night", None)
    assert light(home, at(10, 12)) == Glow(5, 2000)


def test_the_light_goes_on_across_three_o_clock(home: dict[str, Any]) -> None:
    home["house"]["plan"]["free"]["night"] = 1610  # 02:50, so the glide runs across 03:00
    assert light(home, at(13, 2, 50)) == Glow(35, 2200)
    assert light(home, at(13, 2, 59)) == Glow(17, 2080)
    assert light(home, at(13, 3)) == Glow(15, 2060)
    assert light(home, at(13, 3, 5)) == Glow(5, 2000)
    assert phase_at(home, at(13, 3)) == ("night", True)


def test_an_ordinary_day_is_what_the_curve_says(home: dict[str, Any]) -> None:
    curve = home["house"]["curve"]
    for mode in ("normal", "holiday", "guests", "party", "away"):
        moment = at(10, 3)
        while moment < at(11, 3):
            minute = (moment - at(10, 0)).total_seconds() / 60
            assert light(home, moment, mode) == light_at(WORK, [], curve, minute, mode), (mode, moment)
            moment += timedelta(minutes=7)


# ------------------------------------------------------------------ against a simple calculation

GLIDES = {"early": 15, "waking": 45, "active": 10, "day": 45, "evening": 60, "winddown": 30, "night": 15}


def simply(settings: dict[str, Any], holiday: bool, first: datetime, days: int, mode: str) -> Any:
    """Walks the clock minute by minute, without any time change: what starts now, and how far is the glide?"""
    house = settings["house"]

    def plan_of(day: date) -> tuple[dict[str, int], dict[str, bool]]:
        times, free, latest = {}, {}, 0
        for number, phase in enumerate(PHASES):
            other = day if number < 4 else day + timedelta(days=1)
            free[phase] = holiday or other.weekday() in house["freeDays"]
            kind = "free" if free[phase] else "work"
            if phase not in house["skip"][kind]:
                latest = times[phase] = max(house["plan"][kind][phase], latest)
        return times, free

    origin = first - timedelta(days=16)
    plans = {origin.date() + timedelta(days=n): plan_of(origin.date() + timedelta(days=n)) for n in range(days + 40)}
    starts: list[tuple[int, str, bool]] = []
    for minute in range((days + 32) * 1440):
        now = origin + timedelta(minutes=minute)
        of_day = now.hour * 60 + now.minute
        here = None
        for back in (1, 0):  # a time of 27:00 is 03:00 of the next day
            times, free = plans.get(now.date() - timedelta(days=back), ({}, {}))
            for phase, time in times.items():
                if time == of_day + back * 1440:
                    here = (minute, phase, free[phase])
        if here:
            starts.append(here)

    index = 0
    for minute in range(16 * 1440, (16 + days) * 1440):
        while starts[index + 1][0] <= minute:
            index += 1
        (since, phase, day_off), before, until = starts[index], starts[index - 1][1], starts[index + 1][0]
        following = next((s for s in starts[index + 1 : index + 40] if s[1] != phase), None)

        def goal(name: str) -> tuple[int, int]:
            if mode == "party" and name in ("winddown", "night", "early"):
                name = "evening"
            level, kelvin = house["curve"][name]["level"], house["curve"][name]["kelvin"]
            if mode == "guests" and name == "active":
                level = min(level, 60)
            if mode == "guests" and name == "night":
                level = max(level, 10)
            return level, kelvin

        length = until - since
        glide = min(45, length) if phase == "waking" else min(GLIDES[phase], length / 2)
        part = min(1.0, (minute - since) / glide)
        (level_a, kelvin_a), (level_b, kelvin_b) = goal(before), goal(phase)
        mired = 1e6 / kelvin_a * (1 - part) + 1e6 / kelvin_b * part
        glow = (math.floor(level_a + (level_b - level_a) * part + 0.5), math.floor(1e5 / mired + 0.5) * 10)
        yield (
            origin + timedelta(minutes=minute),
            phase,
            day_off,
            following[1] if following else phase,
            (origin + timedelta(minutes=following[0])).timestamp() if following else None,
            glow,
        )


def compare(settings: dict[str, Any], holiday: bool, mode: str) -> None:
    compared = 0
    for moment, phase, day_off, next_phase, next_at, glow in simply(settings, holiday, at(8, 3), 14, mode):
        found = moment_at(settings, holiday, moment)
        said = (found.phase, found.day_off, found.next_phase, found.next_at)
        assert said == (phase, day_off, next_phase, next_at), moment
        ours = light_of(settings["house"]["curve"], found, moment.timestamp(), mode)
        assert ours is not None
        # one unit of rounding on the warmth
        assert ours.level == glow[0] and abs(ours.kelvin - glow[1]) <= 10, (moment, ours, glow)
        compared += 1
    assert compared == 14 * 1440


def test_two_weeks_minute_by_minute(home: dict[str, Any]) -> None:
    compare(home, False, "normal")


def test_two_weeks_of_the_invented_home(settings: dict[str, Any]) -> None:
    compare(check(settings), False, "guests")


@pytest.mark.parametrize("seed", range(6))
def test_two_weeks_of_random_homes(home: dict[str, Any], seed: int) -> None:
    choose = random.Random(seed)
    house = home["house"]
    house["freeDays"] = choose.sample(range(7), choose.randint(0, 7))
    for kind in ("work", "free"):
        # a coarse grid for some, so that equal times happen
        grid = choose.choice((1, 120))
        house["plan"][kind] = dict(zip(PHASES, sorted(choose.randrange(180, 1621, grid) for _ in PHASES), strict=True))
        house["skip"][kind] = choose.sample(PHASES, choose.randint(0, 5))
    compare(check(home), seed == 5, ("normal", "party", "guests")[seed % 3])


# ------------------------------------------------------------------ the clock goes forward and back


def walk(settings: dict[str, Any], first: datetime, last: datetime) -> list[tuple[str, datetime]]:
    """Every change of phase, minute by minute in real time. Also checks that the light never turns back."""
    changes: list[tuple[str, datetime]] = []
    moment, end = first.astimezone(UTC), last.astimezone(UTC)
    before = None
    while moment <= end:
        found = moment_at(settings, False, moment)
        glow = light_of(settings["house"]["curve"], found, moment.timestamp(), "normal")
        assert glow is not None
        if before and before[0] == found.phase and found.phase in ("evening", "winddown", "night"):
            assert glow.level <= before[1].level and glow.kelvin <= before[1].kelvin, moment
        if before and found.phase in ("winddown", "night"):
            assert before[1].level - glow.level <= 3, moment
        if not before or before[0] != found.phase:
            changes.append((found.phase, moment))
        before = (found.phase, glow)
        moment += timedelta(minutes=1)
    return changes


def utc(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


@pytest.mark.parametrize(
    ("winddown", "night", "winddown_utc", "night_utc"),
    [
        # both fall into the hour that is missing: they count one hour later
        (1575, 1605, utc(3, 29, 1, 15), utc(3, 29, 1, 45)),
        # before the jump and inside it: still a quarter of an hour and more apart, as planned
        (1550, 1590, utc(3, 29, 0, 50), utc(3, 29, 1, 30)),
        (1380, 1560, utc(3, 28, 22, 0), utc(3, 29, 1, 0)),
    ],
)
def test_the_clock_goes_forward(
    home: dict[str, Any], winddown: int, night: int, winddown_utc: datetime, night_utc: datetime
) -> None:
    home["house"]["plan"]["free"].update(winddown=winddown, night=night)
    changes = walk(home, at(28, 12, month=3), at(29, 12, month=3))
    assert [phase for phase, _ in changes] == A_NIGHT
    assert dict(changes)["winddown"] == winddown_utc
    assert dict(changes)["night"] == night_utc
    assert dict(changes)["early"] == utc(3, 29, 6)  # 08:00 summer time


@pytest.mark.parametrize(
    ("winddown", "night", "winddown_utc", "night_utc"),
    [
        # 02:00 and 02:30 come twice and count the first time
        (1560, 1590, utc(10, 25, 0, 0), utc(10, 25, 0, 30)),
        (1550, 1620, utc(10, 24, 23, 50), utc(10, 25, 2, 0)),
    ],
)
def test_the_clock_goes_back(
    home: dict[str, Any], winddown: int, night: int, winddown_utc: datetime, night_utc: datetime
) -> None:
    home["house"]["plan"]["free"].update(winddown=winddown, night=night)
    changes = walk(home, at(24, 12, month=10), at(25, 12, month=10))
    assert [phase for phase, _ in changes] == A_NIGHT
    assert dict(changes)["winddown"] == winddown_utc
    assert dict(changes)["night"] == night_utc
    assert dict(changes)["early"] == utc(10, 25, 7)  # 08:00 winter time


# ------------------------------------------------------------------ the running layer


def handles(hass: HomeAssistant) -> list[Any]:
    """The timers that wait for a point in time."""
    return [
        handle
        for handle in hass.loop._scheduled  # type: ignore[attr-defined]
        if not handle.cancelled() and type(handle._callback).__name__ == "_TrackPointUTCTime"
    ]


@pytest.fixture
def waiting(hass: HomeAssistant) -> Callable[[], list[float]]:
    """When the timers of TARS will fire. Home Assistant has some of its own, which are there before."""
    own = set(handles(hass))
    return lambda: sorted(h._callback.expected_fire_timestamp for h in handles(hass) if h not in own)


async def run(hass: HomeAssistant, settings: dict[str, Any] | None) -> tuple[SettingsStore, ModeLayer, DayLayer]:
    store, memory = SettingsStore(hass), Memory(hass)
    await store.async_load()
    await memory.async_load()
    if settings:
        await store.async_save(settings, store.revision)
    mode = ModeLayer(hass, store, memory)
    day = DayLayer(hass, store, memory, mode)
    await mode.async_start()
    await day.async_start()
    return store, mode, day


async def test_what_the_layer_says(
    hass: HomeAssistant, home: dict[str, Any], waiting: Callable[[], list[float]]
) -> None:
    _, _, day = await run(hass, home)
    assert day.state == day.phase == "day"
    assert day.day_off is False
    assert day.attributes == {"next": "evening", "next_at": "2026-06-10T18:00:00+02:00", "day_off": False}
    assert day.light == Glow(100, 3500)
    assert waiting() == [at(10, 18).timestamp()]  # nothing changes before the evening
    await day.async_stop()


async def test_without_settings(hass: HomeAssistant, home: dict[str, Any], waiting: Callable[[], list[float]]) -> None:
    store, _, day = await run(hass, None)
    assert (day.state, day.light, day.day_off, day.attributes) == (None, None, False, {})
    assert waiting() == []
    told: list[str | None] = []
    day.async_listen(lambda: told.append(day.state))
    await store.async_save(home, store.revision)
    assert told == ["day"]
    await day.async_stop()


async def test_a_day_goes_by(hass: HomeAssistant, clock: Clock, home: dict[str, Any]) -> None:
    _, _, day = await run(hass, home)
    told: list[tuple[datetime, str | None, Glow | None]] = []
    day.async_listen(lambda: told.append((clock.now, day.state, day.light)))
    await clock.to(at(11, 12))
    changes, before = [], "day"
    for moment, phase, _glow in told:
        if phase != before:
            changes.append((phase, moment.day, moment.hour, moment.minute))
            before = phase
    assert changes == [
        ("evening", 10, 18, 0), ("winddown", 10, 21, 30), ("night", 10, 22, 45), ("early", 11, 5, 30),
        ("waking", 11, 6, 15), ("active", 11, 7, 0), ("day", 11, 8, 30),
    ]  # fmt: skip
    evening = [moment for moment, phase, _ in told if phase == "evening" and moment.hour == 18]
    assert 10 < len(evening) <= 61
    assert len({(m.hour, m.minute) for m in evening}) == len(evening)  # not more than once a minute
    assert not [m for m, _, _ in told if 19 < m.hour < 21]  # the evening light has arrived, nothing to say
    for moment, _, glow in told:
        assert glow == light(home, moment), moment
    assert told[-1][2] == Glow(100, 3500)
    await day.async_stop()


@pytest.mark.parametrize("start", [at(28, 12, month=3), at(24, 12, month=10)])
async def test_the_layer_on_a_night_the_clock_changes(
    hass: HomeAssistant, clock: Clock, home: dict[str, Any], start: datetime
) -> None:
    home["house"]["plan"]["free"].update(winddown=1560, night=1590)
    _, _, day = await run(hass, home)
    phases: list[str | None] = [day.state]
    day.async_listen(lambda: phases.append(day.state) if day.state != phases[-1] else None)
    await clock.to(start + timedelta(days=1))
    assert phases == A_NIGHT
    await day.async_stop()


async def test_modes_and_settings_change_the_answer(hass: HomeAssistant, home: dict[str, Any]) -> None:
    store, mode, day = await run(hass, home)
    told: list[tuple[str | None, Glow | None]] = []
    day.async_listen(lambda: told.append((day.state, day.light)))

    await mode.async_set("guests", True)  # nothing about guests matters at noon
    assert told == []
    await mode.async_set("holiday", True)
    # on a day off "day" begins right now, so the light still comes from "active", which guests dim
    assert told == [("day", Glow(60, 3000))]
    assert day.attributes["next_at"] == "2026-06-10T19:00:00+02:00"
    assert day.day_off
    await mode.async_set("away", True)
    assert told[-1] == ("day", None)
    await mode.async_set("away", False)

    changed = dict(home, house={**home["house"], "plan": {"work": dict(WORK), "free": {**FREE, "day": 725}}})
    await store.async_save(changed, store.revision)
    assert day.state == "active"
    assert told[-1][0] == "active"
    count = len(told)
    await store.async_save(changed, store.revision)
    assert len(told) == count
    await day.async_stop()


async def test_no_minute_timer_while_away(
    hass: HomeAssistant, clock: Clock, home: dict[str, Any], waiting: Callable[[], list[float]]
) -> None:
    _, mode, day = await run(hass, home)
    await clock.to(at(10, 18, 5))
    assert waiting() == [at(10, 18, 6).timestamp()]
    await mode.async_set("away", True)
    assert waiting() == [at(10, 21, 30).timestamp()]
    await day.async_stop()


async def test_another_time_zone(hass: HomeAssistant, home: dict[str, Any]) -> None:
    _, _, day = await run(hass, home)
    told: list[str | None] = []
    day.async_listen(lambda: told.append(day.state))
    await hass.config.async_update(time_zone="Asia/Tokyo")  # noon in Berlin is 19:00 there
    await hass.async_block_till_done()
    assert told == ["evening"]
    assert day.attributes["next_at"] == "2026-06-10T21:30:00+09:00"
    await day.async_stop()


async def test_stopping_leaves_nothing(
    hass: HomeAssistant, home: dict[str, Any], waiting: Callable[[], list[float]]
) -> None:
    listening = hass.bus.async_listeners().get("core_config_updated", 0)
    store, mode, day = await run(hass, home)
    told: list[None] = []
    day.async_listen(lambda: told.append(None))
    await day.async_stop()
    assert waiting() == []
    assert hass.bus.async_listeners().get("core_config_updated", 0) == listening
    await mode.async_set("holiday", True)
    await store.async_save(home, store.revision)
    assert told == []
    assert waiting() == []
    await mode.async_stop()


# ------------------------------------------------------------------ it gets dark before the evening begins


def in_berlin(hass: HomeAssistant) -> None:
    hass.config.latitude, hass.config.longitude, hass.config.elevation = 52.0, 13.0, 0


@pytest.mark.parametrize("start", [at(9, 12, month=12)])
async def test_cosy_by_sunset(
    hass: HomeAssistant, clock: Clock, home: dict[str, Any], waiting: Callable[[], list[float]]
) -> None:
    """On this Wednesday the sun sets at 15:55, the evening begins at 18:00."""
    in_berlin(hass)
    home["house"]["dusk"] = True
    _, _, day = await run(hass, home)
    dusk = sunset(hass, date(2026, 12, 9))
    assert dusk is not None and at(9, 15, 50, month=12) < dusk < at(9, 16, 0, month=12)
    assert day.light == Glow(100, 3500)
    # nothing changes until an hour before, so nobody looks before that
    assert waiting() == [pytest.approx(dusk.timestamp() - 3600, abs=1)]
    told: list[tuple[str | None, Glow | None]] = []
    day.async_listen(lambda: told.append((day.state, day.light)))
    await clock.to(dusk - timedelta(minutes=30))
    assert day.light == Glow(85, 3050)
    await clock.to(dusk + timedelta(minutes=2))
    assert (day.state, day.light) == ("day", Glow(70, 2700))
    levels = [light.level for _, light in told if light]
    assert levels == sorted(levels, reverse=True) and len(levels) > 20
    assert waiting() == [at(9, 18, month=12).timestamp()]
    told.clear()
    await clock.to(at(9, 21, month=12))
    assert told == [("evening", Glow(70, 2700))]  # the evening has nothing left to change
    await day.async_stop()


@pytest.mark.parametrize("start", [at(9, 17, month=12)])
async def test_cosy_only_where_it_is_wanted_and_possible(hass: HomeAssistant, home: dict[str, Any]) -> None:
    in_berlin(hass)
    store, _, day = await run(hass, home)
    assert day.light == Glow(100, 3500)  # by the clock alone
    home["house"]["dusk"] = True
    await store.async_save(home, store.revision)
    assert day.light == Glow(70, 2700)
    home["house"]["skip"]["work"] = ["evening"]
    await store.async_save(home, store.revision)
    assert day.light == Glow(100, 3500)  # there is no evening it could turn into
    home["house"]["skip"]["work"] = []
    await store.async_save(home, store.revision)
    hass.config.latitude = 75.0  # the sun has not been up for weeks, so it does not set either
    assert day.light == Glow(100, 3500)
    await day.async_stop()


@pytest.mark.parametrize("start", [at(10, 12)])
async def test_a_long_summer_day_stays_as_it_is(hass: HomeAssistant, clock: Clock, home: dict[str, Any]) -> None:
    in_berlin(hass)
    home["house"]["dusk"] = True
    _, _, day = await run(hass, home)
    for hour, minute in ((17, 59), (18, 30), (19, 0), (21, 20), (21, 45), (23, 0)):
        await clock.to(at(10, hour, minute))
        assert day.light == light(home, at(10, hour, minute)), (hour, minute)
    await day.async_stop()


async def test_settings_from_before_keep_their_light(home: dict[str, Any]) -> None:
    del home["house"]["dusk"]
    assert check(home)["house"]["dusk"] is False


# ---------------------------------------------------------------- before its time


@pytest.mark.parametrize("start", [at(10, 21)])
async def test_the_night_can_begin_before_its_time(hass: HomeAssistant, clock: Clock, home: dict[str, Any]) -> None:
    """Until the next morning, and only this once."""
    night = home["house"]["plan"]["work"]["night"]
    store, _, day = await run(hass, home)
    told: list[str | None] = []
    day.turns.async_listen(lambda: told.append(day.phase))
    assert day.phase != "night" and day.may_turn("night") and not day.may_turn("up") and day.turned is None
    assert day.turn("night") and told == ["night"] and day.turned == "night" and not day.may_turn("night")
    assert day.plan_of(at(10, 21).date()).plan["night"] == 21 * 60
    await clock.on(minutes=20)
    assert day.light == Glow(**home["house"]["curve"]["night"])
    # after a restart as well
    await day.async_stop()
    again = DayLayer(hass, store, day.memory, day.mode)
    await again.async_start()
    assert (again.phase, again.turned) == ("night", "night")
    # from its usual time on there is nothing to take back, and the light does not begin anew
    await clock.to(datetime.fromtimestamp(at(10, 0).timestamp() + (night + 1) * 60, UTC))
    assert (again.phase, again.turned, again.turn("plan")) == ("night", None, False)
    assert again.light == Glow(**home["house"]["curve"]["night"])
    await clock.to(at(11, 12))
    assert again.phase == "day"
    await clock.to(at(11, 21))
    assert again.phase != "night"
    await again.async_stop()


@pytest.mark.parametrize("start", [at(10, 21)])
async def test_who_changes_their_mind_goes_on_by_the_plan(hass: HomeAssistant, home: dict[str, Any]) -> None:
    _, _, day = await run(hass, home)
    before = day.phase
    for back in ("plan", "up"):
        assert day.turn("night") and day.phase == "night"
        assert day.turn(back) and (day.phase, day.turned) == (before, None)
    assert not day.turn("plan")
    await day.async_stop()


@pytest.mark.parametrize("start", [at(10, 5, 10)])
async def test_who_is_up_early_begins_the_day(hass: HomeAssistant, clock: Clock, home: dict[str, Any]) -> None:
    _, _, day = await run(hass, home)
    assert day.phase in ("night", "early") and day.may_turn("up") and not day.is_up(at(10, 5).date())
    assert day.turn("up") and (day.phase, day.turned) == ("active", "up") and day.is_up(at(10, 5).date())
    assert not day.may_turn("up") and not day.is_up(at(11, 5).date())
    assert day.turn("plan") and day.phase in ("night", "early")
    await clock.to(at(10, 12))
    assert not day.may_turn("up") and not day.turn("up")
    await day.async_stop()


@pytest.mark.parametrize("start", [at(10, 21)])
async def test_a_day_without_a_night_can_have_one(hass: HomeAssistant, home: dict[str, Any]) -> None:
    home["house"]["skip"]["work"] = ["night"]
    _, _, day = await run(hass, home)
    assert day.phase != "night" and day.turn("night") and day.phase == "night"
    assert day.turn("plan") and day.phase != "night"
    await day.async_stop()
