"""The light through the day: how bright and how warm.

"The light curve" in docs/architecture.md describes it, frontend/src/core/curve.ts calculates the same, and
tests/shared/curve.json holds both to it.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from typing import NamedTuple

from ..const import PHASES

GLIDE = {"early": 15, "active": 10, "day": 45, "evening": 60, "winddown": 30, "night": 15}


class Glow(NamedTuple):
    """Brightness in percent, warmth in kelvin."""

    level: int
    kelvin: int


def _goal(curve: Mapping[str, Mapping[str, int]], phase: str, mode: str) -> Glow:
    """Where the light of a phase is heading."""
    if mode == "party" and phase in ("winddown", "night", "early"):
        phase = "evening"
    level, kelvin = curve[phase]["level"], curve[phase]["kelvin"]
    if mode == "guests" and phase == "active":
        level = min(level, 60)
    if mode == "guests" and phase == "night":
        level = max(level, 10)
    return Glow(level, kelvin)


def light_at(
    plan: Mapping[str, int],
    skip: Collection[str],
    curve: Mapping[str, Mapping[str, int]],
    minute: float,
    mode: str = "normal",
) -> Glow | None:
    """The light at a minute of the day (03:00 to 03:00, so 180 to 1619). None while everybody is away."""
    if mode == "away":
        return None
    used = [phase for phase in PHASES if phase not in skip]
    index = max((i for i, phase in enumerate(used) if minute >= plan[phase]), default=-1)
    before = index < 0  # still the last phase of the day before
    if before:
        index = len(used) - 1
    phase = used[index]
    start = plan[phase] - (1440 if before else 0)
    following = (index + 1) % len(used)
    length = plan[used[following]] + (1440 if following == 0 and not before else 0) - start
    origin, target = _goal(curve, used[index - 1], mode), _goal(curve, phase, mode)
    glide = min(45, length) if phase == "waking" else min(GLIDE[phase], length / 2)
    k = min(1.0, (minute - start) / glide) if glide > 0 else 1.0
    mired = 1e6 / origin.kelvin + (1e6 / target.kelvin - 1e6 / origin.kelvin) * k
    return Glow(
        math.floor(origin.level + (target.level - origin.level) * k + 0.5),
        math.floor(1e5 / mired + 0.5) * 10,
    )
