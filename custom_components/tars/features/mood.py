"""Light that somebody has chosen, while somebody walks through the room: it gives way to light to see by, and comes back
once the room is empty again. "The light from before" in docs/features.md describes it.

A part of light on motion, which says when somebody comes and when they have gone.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, cast

from homeassistant.const import STATE_ON
from homeassistant.core import callback
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from .choreo import light_values
from .moments import Look, packed, unpacked

if TYPE_CHECKING:
    from .by_hand import ByHand
    from .choreo import Choreo
    from .motion import Motion

type Json = dict[str, Any]

MEMORY: Final = "mood"
REASON: Final = "mood"
# seconds in which it comes back
FADE: Final = 3.0
# a sensor that sees nobody for less than this has only missed them
GAP: Final = timedelta(seconds=60)
# lamps may still be on their way for so long after it has come back
ARRIVES: Final = timedelta(seconds=10)
# percent by which a lamp has to get brighter to be worth it
BRIGHTER: Final = 3


@dataclass(slots=True)
class _Was:
    """How a lamp was. `follow`, `share` and `own`: how it went with the light of the day. `hand`: for a person."""

    look: Look
    follow: bool = False
    share: int = 100
    own: bool = False
    hand: bool = False


@dataclass(slots=True)
class _Visit:
    lamps: dict[str, _Was]
    # those that got brighter, and so have to go back
    changed: list[str]
    # the hold that waits meanwhile
    lent: Json
    since: datetime
    # when the light from before came back, and the ticket of that
    back: datetime | None = None
    ticket: str = ""


class Moods:
    """The rooms in which light from before is waiting to come back."""

    def __init__(self, motion: Motion) -> None:
        self.motion, self.tars = motion, motion.tars
        self._visits: dict[str, _Visit] = {}

    @property
    def _choreo(self) -> Choreo:
        return cast("Choreo", self.tars.features["choreo"])

    @callback
    def load(self) -> None:
        """After a restart it goes on, unless somebody has changed a lamp in between."""
        self._visits = {room: _loaded(saved) for room, saved in (self.tars.memory.get(MEMORY) or {}).items()}
        for room, visit in list(self._visits.items()):
            if visit.back is None and any(not self.tars.automatic.mark(lamp) for lamp in visit.changed):
                del self._visits[room]
        self._keep()

    @callback
    def _keep(self) -> None:
        saved = {room: _saved(visit) for room, visit in self._visits.items()}
        if saved != (self.tars.memory.get(MEMORY) or {}):
            self.tars.memory.async_set(MEMORY, saved)

    @callback
    def _forget(self, room: str) -> None:
        if self._visits.pop(room, None):
            self._keep()

    def waits(self, room: str) -> bool:
        """Whether there is normal light instead of the one from before."""
        return (visit := self._visits.get(room)) is not None and visit.back is None

    @callback
    def review(self, rooms: Collection[str]) -> None:
        """`rooms`: where this is wanted, and where somebody is at home."""
        hold, now = self.tars.hold, dt_util.utcnow()
        for room, visit in list(self._visits.items()):
            if visit.back is not None:
                over = now - visit.back > GAP
            else:
                # Held while it waits: somebody has chosen something else, and that is the new mood.
                over = hold.is_held(room)
            if over or room not in rooms or self.tars.automatic.guest_room(room):
                self._forget(room)

    # ------------------------------------------------------------------ somebody comes

    @callback
    def arrive(self, room: str, lamps: Iterable[str], left: datetime | None) -> bool:
        """Somebody comes into a dark room that is held by hand. `left`: since when nobody was there, None: never.
        True: there is light to see by now."""
        now, visit = dt_util.utcnow(), self._visits.get(room)
        short = left is None or now - left < GAP
        if visit is not None and visit.back is None:
            if not short:
                visit.since = now  # a visit of its own, and the light is still on from the one before
                self._keep()
            return False
        known = visit is not None and self._untouched(visit) and (short or now - cast(datetime, visit.back) < ARRIVES)
        was: dict[str, _Was] = {}
        for lamp in lamps:
            if visit is not None and known and lamp in visit.changed:
                was[lamp] = visit.lamps[lamp]  # what it shows right now may only be on the way there
            elif found := self._look(lamp):
                was[lamp] = found
        if short and not known:
            # Whoever has just chosen this light in the room is still there, and the sensor has only missed them. And
            # who has just switched everything off wants it dark.
            by_hand = cast("ByHand", self.tars.features["by_hand"])
            if by_hand.inside.get(room, True) or not any(each.look.on for each in was.values()):
                return False
        changed = [lamp for lamp, goal in self._choreo.goals(room, was).items() if _is_brighter(goal, was[lamp].look)]
        if not changed or (lent := self.tars.hold.lend(room)) is None:
            return False
        since = visit.since if visit is not None and short else now
        self._visits[room] = _Visit(was, changed, lent, since)
        self._keep()
        self.motion.light_up(room, changed)
        return True

    def _look(self, lamp: str) -> _Was | None:
        """None: nobody can know, so it is left alone."""
        if (look := self._choreo.look_of_lamp(lamp, effects=True)) is None:
            return None
        automatic = self.tars.automatic
        share, own = automatic.light_share(lamp)
        return _Was(look, lamp in automatic.following, share, own, automatic.by_person(lamp))

    def _untouched(self, visit: _Visit) -> bool:
        """Whether all lamps are as they came back."""
        return all(
            self.tars.automatic.mark(lamp) == visit.ticket for lamp in visit.changed if self.tars.things.state(lamp)
        )

    # ------------------------------------------------------------------ and has gone

    @callback
    def leave(self, room: str, until: datetime) -> bool:
        """The room is empty. `until`: when somebody was seen last. False: the light goes off as usual."""
        if (visit := self._visits.get(room)) is None or visit.back is not None:
            return False
        if not any(self._is_on(lamp) for lamp in self.tars.things.lamps(room)):
            self._forget(room)  # somebody wanted it dark
            return True
        if not self._comes_back(room, visit, until):
            self._forget(room)
            return False
        visit.back, visit.ticket = dt_util.utcnow(), f"{REASON}/{ulid_now()}"
        self._keep()
        self._bring_back(visit)
        self.tars.hold.give_back(room, visit.lent)
        return True

    def _comes_back(self, room: str, visit: _Visit, until: datetime) -> bool:
        if self.tars.mode.is_on("party") or not self.tars.hold.still(visit.lent):
            return False
        return self.worth_it(room, visit.since, until) and any(was.look.on for was in visit.lamps.values())

    def worth_it(self, room: str, since: datetime, until: datetime) -> bool:
        """Whether light somebody has chosen is still wanted once they have left. They were there from `since` on."""
        if (options := self.motion.each(room).get("back")) is None:
            return False
        if until - since > timedelta(minutes=options["minutes"]):
            return False  # that was no walk through the room
        # without light there, nobody is sitting there any more
        other = options.get("with")
        return not other or any(self._is_on(lamp) for lamp in self.tars.things.lamps(other))

    @callback
    def _bring_back(self, visit: _Visit) -> None:
        day, groups = self.tars.day.light, dict[str, tuple[Look, Json, dict[str, Any], list[str]]]()
        for lamp in visit.changed:
            was = visit.lamps[lamp]
            data: Json = {"transition": FADE, **(light_values(was.look) if was.look.on else {})}
            how: dict[str, Any] = {"person": was.hand}
            if was.look.on and was.follow and day:
                how |= {"follow": True, "share": was.share, "own": was.own}
                data["brightness_pct"] = min(100, max(1, int(day.level * was.share / 100 + 0.5)))
                if not was.own:
                    data = {key: value for key, value in data.items() if key in ("transition", "brightness_pct")}
                    data["color_temp_kelvin"] = day.kelvin
            groups.setdefault(repr((was.look.on, data, how)), (was.look, data, how, []))[3].append(lamp)
        self._choreo.let_go(visit.changed)
        for look, data, how, lamps in groups.values():
            self.motion.do(
                self.tars.automatic.async_switch(
                    lamps, look.on, REASON, data, urgent=True, ticket=visit.ticket, **how
                )
            )

    def _is_on(self, lamp: str) -> bool:
        return (state := self.tars.things.state(lamp)) is not None and state.state == STATE_ON


def _is_brighter(goal: Look, was: Look) -> bool:
    if not goal.on:
        return False
    return not was.on or (goal.level if goal.level is not None else 100) > (was.level or 0) + BRIGHTER


def _saved(visit: _Visit) -> Json:
    return {
        "lamps": {
            lamp: [packed(was.look), was.follow, was.share, was.own, was.hand] for lamp, was in visit.lamps.items()
        },
        "changed": visit.changed,
        "lent": visit.lent,
        "since": visit.since.isoformat(),
        "back": visit.back.isoformat() if visit.back else None,
        "ticket": visit.ticket,
    }


def _loaded(saved: Json) -> _Visit:
    return _Visit(
        {lamp: _Was(unpacked(look), *how) for lamp, (look, *how) in saved["lamps"].items()},
        saved["changed"],
        saved["lent"],
        cast(datetime, dt_util.parse_datetime(saved["since"])),
        dt_util.parse_datetime(saved["back"]) if saved["back"] else None,
        saved["ticket"],
    )
