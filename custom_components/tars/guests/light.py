"""The light of a guest's room, and when things are due. Pure, without Home Assistant, see docs/guests.md."""

from __future__ import annotations

import math
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any, Final

type Rgb = tuple[int, int, int]

# from deep orange to warm apricot, never white. Lamps that only know white stay at their warmest.
DEEP: Final[Rgb] = (255, 118, 38)
APRICOT: Final[Rgb] = (255, 165, 85)
WARMEST: Final = 2000
# nobody likes to be woken by the ceiling
CEILING_AT_MOST: Final = 35
# the light that is left on at night: a guest who makes more than this is up
DIM: Final = 12
NIGHT_LEVEL: Final = 8
NIGHT_LAMPS: Final = 3
REST_LEVEL: Final = 5
REST_LAMPS: Final = 2

LEAD: Final = 20
LASTS: Final = {"bright": 60, "begin": 45}
LATER: Final = 10
SINK: Final = 20
# the longest and the shortest step of getting brighter
STEP_MOST: Final = 60.0
STEP_LEAST: Final = 10.0

# the night in which the rooms next door may rest, and when that ends at the latest
NIGHT_FROM: Final = time(20)
NIGHT_UNTIL: Final = time(6)
REST_UNTIL: Final = time(10)
REST_UNTIL_LATE: Final = time(13)

# Where lamps are, by what people call them: how far down in the room, in percent from above. The first match counts.
# The same as frontend/src/core/compose.ts, so that the guests see the room as the editor of light moments does.
_LEVELS: Final = tuple(
    (re.compile(words, re.IGNORECASE), y)
    for words, y in (
        (r"under|unter|floor(?!.?lamp)|boden|fu(ß|ss)|sockel|plinth", 84),
        (r"counter|worktop|arbeitsplatte|cabinet|schrank", 56),
        (r"pend|h[äa]nge|hanging|chandelier|kronleuchter", 24),
        (r"ceiling|decke|spot|downlight|einbau|strahler", 11),
        (r"bedside|nachttisch", 62),
        (r"sofa|\btv\b|bett|\bbed\b", 78),
        (r"shelf|regal|mirror|spiegel", 36),
        (r"desk|schreibtisch|table|tisch", 58),
        (r"candle|kerze|lichterkette|string|strip|streifen|band\b|leiste", 78),
    )
)
# where the middle of a room begins and ends
_HIGH: Final = 32
_LOW: Final = 68


@dataclass(frozen=True, slots=True)
class Lamp:
    """`can` as the inventory knows it: gradient, color, temp, dim, or None for one that only goes on and off.
    `y`: how far from above it is, in percent."""

    id: str
    can: str | None
    y: float

    @property
    def ceiling(self) -> bool:
        return self.y < _HIGH

    @property
    def band(self) -> int:
        """0 low, 1 in the middle, 2 the ceiling."""
        return 2 if self.ceiling else 0 if self.y >= _LOW else 1


@dataclass(frozen=True, slots=True)
class Shine:
    """What a lamp is to do. Without a level it only goes on."""

    on: bool
    level: int | None = None
    kelvin: int | None = None
    rgb: Rgb | None = None


OUT: Final = Shine(False)


def height(name: str, can: str | None, at: Sequence[float] | None) -> float:
    """Where the person has put the lamp, otherwise a guess from its name."""
    if at:
        return float(at[1])
    return next((y for words, y in _LEVELS if words.search(name)), 78 if can == "gradient" else 46)


def data(lamp: Lamp, shine: Shine, transition: float) -> dict[str, Any]:
    """What layer 4 is asked for, only what the lamp can do."""
    found: dict[str, Any] = {"transition": transition}
    if not shine.on or lamp.can is None:
        return found
    if shine.level is not None:
        found["brightness_pct"] = shine.level
    if lamp.can == "dim":
        return found
    if shine.rgb and lamp.can in ("color", "gradient"):
        found["rgb_color"] = list(shine.rgb)
    elif kelvin := shine.kelvin or (WARMEST if shine.rgb else None):
        found["color_temp_kelvin"] = kelvin
    return found


def _lowest(lamps: Sequence[Lamp], most: int) -> set[str]:
    """The lowest lamps of the room: all of the lowest height there is, but not more than `most`."""
    if not lamps:
        return set()
    band = min(lamp.band for lamp in lamps)
    found = sorted((lamp for lamp in lamps if lamp.band == band), key=lambda lamp: (-lamp.y, lamp.id))
    return {lamp.id for lamp in found[:most]}


def scene(name: str, lamps: Sequence[Lamp]) -> dict[str, Shine]:
    """One of the four, for every lamp of the room. What a scene does not use goes off."""
    if name == "bright":
        return {lamp.id: Shine(True, 100, 3000) for lamp in lamps}
    if name == "night":
        low = _lowest(lamps, NIGHT_LAMPS)
        return {lamp.id: Shine(True, NIGHT_LEVEL, rgb=DEEP) if lamp.id in low else OUT for lamp in lamps}
    below = any(not lamp.ceiling for lamp in lamps)
    if name == "read":
        shine = Shine(True, 75, 2700)
        return {lamp.id: OUT if lamp.ceiling and below else shine for lamp in lamps}
    assert name == "cosy"
    shine = Shine(True, 45, 2200)
    # a ceiling that can't be dimmed would spoil it
    return {lamp.id: OUT if lamp.can is None and lamp.ceiling and below else shine for lamp in lamps}


def night_light(lamps: Sequence[Lamp]) -> dict[str, Shine]:
    """For whoever walks through a room that rests: only the lamps to switch on."""
    low = _lowest(lamps, REST_LAMPS)
    return {lamp.id: Shine(True, REST_LEVEL, rgb=DEEP) for lamp in lamps if lamp.id in low}


# ---------------------------------------------------------------- waking up


def waking(lamps: Sequence[Lamp], passed: float, ramp: float, goal: int) -> dict[str, Shine]:
    """How the lamps look `passed` seconds after the first light of a way of `ramp` seconds. Lamps that are not named
    stay as they are.

    One height after the other begins, from below. The last one begins half way, all of them arrive together.
    """
    bands = sorted({lamp.band for lamp in lamps})
    done = passed >= ramp
    # what can only be on or off is on at the end, and the ceiling only if nothing else is there to wake with
    only_ceiling = all(lamp.ceiling and lamp.can is None for lamp in lamps)
    colour = min(1.0, max(0.0, passed / ramp)) if ramp else 1.0
    rgb = tuple(round(deep + (end - deep) * colour) for deep, end in zip(DEEP, APRICOT, strict=True))
    found: dict[str, Shine] = {}
    for lamp in lamps:
        if lamp.can is None:
            if done and (not lamp.ceiling or only_ceiling):
                found[lamp.id] = Shine(True)
            continue
        start = ramp * bands.index(lamp.band) / (2 * (len(bands) - 1)) if len(bands) > 1 else 0.0
        if passed < start:
            continue
        share = 1.0 if done else (passed - start) / (ramp - start)
        most = min(goal, CEILING_AT_MOST) if lamp.ceiling else goal
        # slowly at first: the eye sees twice as much light as one step
        level = max(1, round(1 + (most - 1) * share**2))
        found[lamp.id] = Shine(True, level, WARMEST, (rgb[0], rgb[1], rgb[2]))
    return found


def glimmer(lamps: Collection[Lamp]) -> dict[str, Shine]:
    """ "10 more minutes": what is on sinks to almost nothing."""
    return {lamp.id: Shine(True, 1, WARMEST, DEEP) for lamp in lamps if lamp.can is not None}


@dataclass(frozen=True, slots=True)
class Course:
    """A waking light: its first light, when it is brightest, and when it goes off by itself."""

    first: datetime
    brightest: datetime
    off: datetime


def course(at: datetime, kind: str) -> Course:
    """For an alarm at `at`."""
    first = at - timedelta(minutes=LEAD) if kind == "bright" else at
    return Course(first, first + timedelta(minutes=LEAD), first + timedelta(minutes=LASTS[kind]))


def begun(planned: Course, kind: str, now: datetime) -> Course:
    """As it really goes if it can only begin now: it fits into the time that is left."""
    first = max(planned.first, now)
    brightest = max(planned.brightest, first + timedelta(minutes=1))
    return Course(first, brightest, max(first + timedelta(minutes=LASTS[kind]), brightest))


def later(kind: str, now: datetime) -> Course:
    """ "10 more minutes": at the next full five, as the page counts it."""
    at = now.replace(second=0, microsecond=0) + timedelta(minutes=LATER)
    at += timedelta(minutes=-at.minute % 5)
    return Course(now + timedelta(seconds=SINK), at, at + timedelta(minutes=LASTS[kind] - LEAD))


def step(ramp: float) -> float:
    """Seconds between two steps of getting brighter, about twenty of them."""
    return min(STEP_MOST, max(STEP_LEAST, ramp / LEAD))


# ---------------------------------------------------------------- times


def next_time(clock: str, after: datetime) -> datetime:
    """The next moment after `after` at which the clock of the home shows "HH:MM". `after` is in the zone of the home.

    Once a day, also in the night in which the hour from two to three comes twice. A time that is left out in spring
    comes an hour later.
    """
    hour, minute = int(clock[:2]), int(clock[3:])
    for days in range(3):
        found = datetime.combine(after.date() + timedelta(days=days), time(hour, minute), after.tzinfo)
        if found.timestamp() > after.timestamp():
            # through the timestamp, or a time that does not exist would keep its impossible name
            return datetime.fromtimestamp(found.timestamp(), after.tzinfo)
    raise AssertionError("there is one within two days")


def in_night(now: datetime) -> bool:
    """`now` in the zone of the home."""
    return now.time() >= NIGHT_FROM or now.time() < NIGHT_UNTIL


def rest_ends(began: datetime, alarm: datetime | None) -> datetime:
    """When the rooms next door are normal again, at the latest. `alarm`: when the waking light would begin."""
    clock = f"{REST_UNTIL.hour:02}:00"
    morning = next_time(clock, began)
    if alarm is not None and morning < alarm < morning + timedelta(hours=12):
        return min(alarm, next_time(f"{REST_UNTIL_LATE.hour:02}:00", began))
    return morning


def percent(brightness: float | None) -> int:
    """Of the 0 to 255 of Home Assistant. A lamp without any says it is all the way on."""
    return 100 if brightness is None else max(1, math.floor(brightness / 2.55 + 0.5))
