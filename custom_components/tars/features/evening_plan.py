"""One evening of a home that only looks lived in, see "Looks lived in" in docs/features.md.

A pure function: the same day, secret number and home always give the same plan, so a restart in the middle changes
nothing. All times are seconds since 1970. A plan runs from noon to the next noon.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from datetime import date
from random import Random
from typing import Final, NamedTuple

MINUTE: Final = 60
HOUR: Final = 3600
# the far north: below this height of the sun at noon a day without sunrise is winter, above it summer
POLAR_NIGHT: Final = 5.0

# what a room is for, by its icon. Every icon that begins like a bed is a bedroom.
ICONS: Final = {
    "mdi:sofa": "living",
    "mdi:sofa-outline": "living",
    "mdi:television": "living",
    "mdi:pot-steam-outline": "kitchen",
    "mdi:pot-steam": "kitchen",
    "mdi:countertop": "kitchen",
    "mdi:stove": "kitchen",
    "mdi:door": "passage",
    "mdi:door-open": "passage",
    "mdi:stairs": "passage",
    "mdi:coat-rack": "passage",
    "mdi:shower": "bathroom",
    "mdi:shower-head": "bathroom",
    "mdi:bathtub": "bathroom",
    "mdi:bathtub-outline": "bathroom",
    "mdi:toilet": "bathroom",
}

type Span = tuple[float, float]


class Room(NamedTuple):
    kind: str
    lamps: tuple[str, ...]


class Times(NamedTuple):
    # 12:00 on the clock of the home on the day the plan begins
    noon: float
    # the beginning of night of this day
    night: float
    # of the next morning, None if the phase is left out
    waking: float | None
    active: float | None
    # how high the sun is at this noon, in degrees: only for days without sunset or sunrise
    noon_height: float = 45.0


class Block(NamedTuple):
    start: float
    end: float
    lamps: tuple[str, ...]


def kind_of(icon: str) -> str:
    return "bedroom" if icon.startswith("mdi:bed") else ICONS.get(icon, "other")


def plan(
    day: date,
    secret: str,
    rooms: Mapping[str, Room],
    sunset: float | None,
    sunrise: float | None,
    times: Times,
) -> dict[str, list[Block]]:
    """By room, in the order of time. `sunset` is that of `day`, `sunrise` that of the morning after."""

    def dice(*purpose: str) -> Random:
        # one for every room and purpose, so another room does not change the evening of this one
        return Random(hashlib.sha256("\0".join((secret, day.isoformat(), *purpose)).encode()).digest())

    winter = times.noon_height < POLAR_NIGHT
    afternoon = times.noon + 3.5 * HOUR
    # a sun that sets after midnight makes no evening either
    if sunset is None or sunset < times.noon:
        if not winter:
            return {}
        sunset = afternoon
    if sunrise is None:
        sunrise = math.inf if winter else -math.inf

    evening = dice("evening")
    # whatever the plan of the day says, nobody is up at three
    bedtime = min(times.night + evening.uniform(-35, 10) * MINUTE, times.noon + 13 * HOUR)
    dusk = max(sunset + evening.uniform(-10, 30) * MINUTE, afternoon)
    # in summer: how long the living room is lit before the bedroom takes over
    linger = evening.uniform(10, 25) * MINUTE

    morning = dice("morning")
    wake = times.waking if times.waking is not None else times.active
    rise = None
    if wake is not None:
        rise = max(wake + morning.uniform(-10, 10) * MINUTE, times.noon + 16 * HOUR)
    breakfast_after = morning.uniform(20, 35) * MINUTE
    # light until the sun is up, never up to the next plan
    over = min(sunrise + 30 * MINUTE, times.noon + 23 * HOUR)

    living = {room for room, each in rooms.items() if each.kind == "living" and each.lamps}
    if not living and (lit := sorted(room for room, each in rooms.items() if each.lamps)):
        living = {max(lit, key=lambda room: len(rooms[room].lamps))}

    result: dict[str, list[Block]] = {}
    for room, (kind, lamps) in rooms.items():
        if not lamps:
            continue
        chance = dice(room, "evening")
        role = "living" if room in living else kind
        if dusk <= bedtime:
            spans = _evening(role, chance, times.noon, dusk, bedtime)
        else:
            spans = _short_evening(role, chance, dusk, bedtime, linger)
        if rise is not None and rise < sunrise:
            spans += [
                (start, min(end, over))
                for start, end in _morning(kind, dice(room, "morning"), rise, rise + breakfast_after)
            ]
        chosen = _some_of(dice(room, "lamps"), lamps)
        if blocks := [Block(round(start), round(end), chosen) for start, end in sorted(spans) if end - start >= MINUTE]:
            result[room] = blocks
    return result


def _some_of(chance: Random, lamps: tuple[str, ...]) -> tuple[str, ...]:
    """At most two thirds of them, at least one, to save power."""
    count = chance.randint(math.ceil(len(lamps) / 3), max(1, len(lamps) * 2 // 3))
    return tuple(sorted(chance.sample(sorted(lamps), count)))


def _evening(kind: str, chance: Random, noon: float, dusk: float, bedtime: float) -> list[Span]:
    def minutes(low: float, high: float) -> float:
        return chance.uniform(low, high) * MINUTE

    if kind == "living":
        return [(dusk, max(bedtime + minutes(0, 4), dusk + 5 * MINUTE))]
    if kind == "bedroom":
        return [(bedtime, bedtime + minutes(20, 60))]
    if kind == "kitchen":
        length, cooking = minutes(25, 70), []
        if (room := bedtime - 10 * MINUTE - dusk) >= 25 * MINUTE:
            length = min(length, room)
            latest = bedtime - 10 * MINUTE - length
            # around half past five, or when it gets dark if that is later
            usual = max(dusk, noon + 5.5 * HOUR)
            start = chance.uniform(min(usual, latest), min(usual + 90 * MINUTE, latest))
            cooking = [(start, start + length)]
        visits = [minutes(2, 9) for _ in range(chance.randint(2, 4))]
        return cooking + _scatter(chance, dusk, bedtime - 5 * MINUTE, visits, cooking)
    if kind == "passage":
        end = bedtime - minutes(0, 3)
        start = end - minutes(1, 3)
        passes = [minutes(1, 3) for _ in range(chance.randint(1, 3))]
        before_bed = [(start, end)] if start >= dusk else []
        return before_bed + _scatter(chance, dusk, start - 5 * MINUTE, passes)
    if kind == "bathroom":
        start = max(bedtime - minutes(0, 15), dusk)
        spans = [(start, start + minutes(5, 12))]
        if chance.random() < 0.5:
            spans += _scatter(chance, dusk, start - 10 * MINUTE, [minutes(5, 12)])
        return spans
    # any other room: now and then
    if chance.random() < 0.5 and bedtime - dusk >= 30 * MINUTE:
        length = min(minutes(30, 100), bedtime - dusk)
        start = chance.uniform(dusk, bedtime - length)
        return [(start, start + length)]
    return []


def _short_evening(kind: str, chance: Random, dusk: float, bedtime: float, linger: float) -> list[Span]:
    """Summer: it gets dark when it is time for bed already."""
    latest = bedtime + 45 * MINUTE
    over = min(dusk + linger, latest)
    if kind == "living":
        return [(dusk, over)]
    if kind == "bedroom":
        return [(over, min(over + chance.uniform(8, 20) * MINUTE, latest))]
    return []


def _morning(kind: str, chance: Random, rise: float, breakfast: float) -> list[Span]:
    def minutes(low: float, high: float) -> float:
        return chance.uniform(low, high) * MINUTE

    if kind == "bedroom":
        return [(rise, rise + minutes(20, 40))]
    if kind == "kitchen":
        return [(breakfast, breakfast + minutes(15, 45))]
    if kind == "passage":
        start = breakfast - minutes(3, 6)
        return [(start, start + minutes(1, 3))]
    return []


def _scatter(
    chance: Random, first: float, last: float, lengths: list[float], taken: list[Span] | None = None
) -> list[Span]:
    """Stretches of these lengths between two moments, five minutes apart. What does not fit is left out."""
    placed = list(taken or ())
    found: list[Span] = []
    gap = 5 * MINUTE
    for length in lengths:
        # where each of them could start
        free: list[Span] = []
        begin = first
        for start, end in sorted(placed):
            free.append((begin, start - gap - length))
            begin = max(begin, end + gap)
        free.append((begin, last - length))
        free = [(low, high) for low, high in free if high >= low]
        if not free:
            continue
        point = chance.uniform(0, sum(high - low for low, high in free))
        for low, high in free:
            if point <= high - low:
                break
            point -= high - low
        start = min(low + point, high)
        placed.append((start, start + length))
        found.append((start, start + length))
    return found
