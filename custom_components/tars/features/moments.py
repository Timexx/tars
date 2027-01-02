"""Light moments: from what somebody has set up to what each lamp does when.

docs/moments.md describes it, frontend/src/core/moment.ts calculates the same, and tests/shared/moments.json holds both
to it. Times are milliseconds.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Final

from homeassistant.util.color import color_temperature_to_rgb

from ..layers.curve import Glow

type Moment = Mapping[str, Any]
type Step = Mapping[str, Any]
type Goal = Mapping[str, Any]
type Rgb = tuple[int, int, int]

# on the way back everything begins within the first, and each fade takes the second
SPREAD: Final = 1000
FADE: Final = 1500


@dataclass(frozen=True, slots=True)
class Look:
    """What a lamp looks like, or what it is to look like. Without a level it only goes on, without a colour it keeps
    the one it has.
    """

    on: bool
    level: float | None = None
    kelvin: int | None = None
    rgb: Rgb | None = None
    # such as a candle. It has colours of its own, so it comes without one.
    effect: str | None = None

    @property
    def coloured(self) -> bool:
        return self.kelvin is not None or self.rgb is not None


DARK: Final = Look(False, 0)


def packed(look: Look) -> list[Any]:
    """To be saved."""
    return [look.on, look.level, look.kelvin, list(look.rgb) if look.rgb else None, look.effect]


def unpacked(saved: list[Any]) -> Look:
    on, level, kelvin, rgb, *effect = saved  # without an effect until version 1.2
    return Look(on, level, kelvin, (rgb[0], rgb[1], rgb[2]) if rgb else None, effect[0] if effect else None)


@dataclass(frozen=True, slots=True)
class Cue:
    """What one lamp does, and when. `share`: it goes with the light of the day, with that many percent of it.
    `own`: it has a colour of its own. `stay`: only if somebody is still there by then."""

    lamp: str
    at: int
    len: int
    look: Look
    share: int | None = None
    own: bool = False
    stay: bool = False


def _round(value: float) -> int:
    return math.floor(value + 0.5)


def goal_of(moment: Moment, lamp: str, phase: str | None = None) -> Goal:
    """The goal of a lamp at this time of the day."""
    looks = moment["looks"]
    return (looks.get(phase) or {}).get(lamp) or looks["all"].get(lamp) or {"day": 100}


def look_of(goal: Goal, light: Glow) -> Look:
    """What a goal means in this light."""
    if "off" in goal:
        return Look(False)
    by_day = "day" in goal
    level = min(100, max(1, _round(light.level * goal["day"] / 100))) if by_day else goal["bri"]
    if rgb := goal.get("rgb"):
        return Look(True, level, rgb=(rgb[0], rgb[1], rgb[2]))
    return Look(True, level, goal.get("kelvin") or (light.kelvin if by_day else None))


def way_back(steps: Iterable[Step]) -> list[Step]:
    """Whoever came last goes first."""
    starts: dict[str, int] = {}
    for step in steps:
        starts[step["track"]] = min(starts.get(step["track"], step["at"]), step["at"])
    if not starts:
        return []
    first, last = min(starts.values()), max(starts.values())
    spread = min(SPREAD, last - first)
    back = [
        {
            "id": f"back_{track}",
            "track": track,
            "at": 0 if last == first else _round((last - at) / (last - first) * spread),
            "len": FADE,
            "to": "off",
        }
        for track, at in starts.items()
    ]
    return sorted(back, key=lambda step: step["at"])


def steps_of(moment: Moment, on: bool) -> list[Step]:
    if on:
        return list(moment["on"])
    return list(moment["off"]) if "off" in moment else way_back(moment["on"])


def resolve(
    moment: Moment, on: bool, phase: str | None, light: Glow, lamps: Collection[str] | None = None
) -> list[Cue]:
    """What every lamp does, in the order in which it begins. `lamps`: only these."""
    tracks = {track["id"]: track["lamps"] for track in moment["tracks"]}
    cues: list[Cue] = []
    for step in steps_of(moment, on):
        for lamp in tracks.get(step["track"], ()):
            if lamps is not None and lamp not in lamps:
                continue
            goal: Goal = {"off": True}
            if step["to"] != "off":
                goal = goal_of(moment, lamp, phase) if step["to"] == "look" else step["to"]
            own = "kelvin" in goal or "rgb" in goal
            cues.append(Cue(lamp, step["at"], step["len"], look_of(goal, light), goal.get("day"), own, "stay" in step))
    return sorted(cues, key=lambda cue: cue.at)


def length_of(cues: Iterable[Cue]) -> int:
    return max((cue.at + cue.len for cue in cues), default=0)


def between(was: Look, goal: Look, share: float) -> Look:
    """Part of the way from one look to the next, from 0 to 1. Brightness goes evenly, warmth evenly in mired, colours
    evenly in their parts."""
    start = (was.level or 0) if was.on else 0
    end = (goal.level if goal.level is not None else start if was.on else 100) if goal.on else 0
    lit = goal.on or (was.on and share < 1)
    level = _round((start + (end - start) * share) * 100) / 100 if lit else 0
    if not goal.on or not goal.coloured:
        return Look(lit, level, was.kelvin, was.rgb)  # going out, it keeps its colour
    if not was.on or not was.coloured or share >= 1:
        return Look(lit, level, goal.kelvin, goal.rgb)
    if was.kelvin and goal.kelvin:
        mired = 1e6 / was.kelvin + (1e6 / goal.kelvin - 1e6 / was.kelvin) * share
        return Look(lit, level, _round(1e5 / mired) * 10)
    parts = [_round(a + (b - a) * share) for a, b in zip(_rgb(was), _rgb(goal), strict=True)]
    return Look(lit, level, rgb=(parts[0], parts[1], parts[2]))


def _rgb(look: Look) -> tuple[float, ...]:
    return look.rgb or color_temperature_to_rgb(look.kelvin or 2700)


def value(cues: Iterable[Cue], lamp: str, at: float, before: Look = DARK) -> Look:
    """How a lamp looks at a point in time. `before`: how it was when the moment began."""
    now = before
    mine = [cue for cue in cues if cue.lamp == lamp and cue.at <= at]
    for number, cue in enumerate(mine):
        # the next one goes on from wherever this one is by then
        end = mine[number + 1].at if number + 1 < len(mine) else at
        now = between(now, cue.look, min(1.0, max(0.0, (end - cue.at) / cue.len)) if cue.len else 1.0)
    return replace(now, level=now.level or 0)
