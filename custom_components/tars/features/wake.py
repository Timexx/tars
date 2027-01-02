"""Waking up gently: light that slowly gets brighter until the alarm time, or from then on, see docs/features.md."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Collection
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any, Final, Literal, NamedTuple

from homeassistant.const import STATE_HOME, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from ..const import PHASES
from ..layers.day import tars_date, wall_time
from . import Feature, Finding, Json

MEMORY: Final = "wake"
# minutes before the alarm time at which it begins, as long as nobody has chosen something else
BEFORE: Final = 20
# minutes it gets brighter for if it only begins at the alarm time
RISE: Final = 20
# one step a minute, each with a fade as long as the step
STEP: Final = 60
# minutes after it is fully bright until the light goes off again
STAYS: Final = 60
# a person about whom nobody knows anything may be asleep upstairs
MAY_BE_HOME: Final = frozenset({STATE_HOME, STATE_UNKNOWN, STATE_UNAVAILABLE})
# from deep orange to warm apricot, and lamps that only know white stay at their warmest
DEEP: Final = (255, 118, 38)
APRICOT: Final = (255, 165, 85)
WARMEST: Final = 2000
# mornings that can be chosen one by one. Within so many there is always a next alarm time, if there is one at all.
AHEAD: Final = 14
# seconds in which it goes out when somebody asks to sleep on
FADE: Final = 3
# points of brightness by which lamps round what they were told
NEAR: Final = 5


@dataclass(slots=True)
class _Run:
    """A waking light that has begun and is not over."""

    day: str
    at: float
    """The alarm time."""
    lamps: list[str]
    """What this feature has switched on."""
    before: int = BEFORE
    """So many minutes before the alarm time it has begun. It ends as it began, whatever is chosen meanwhile."""

    @property
    def rise(self) -> int:
        """Minutes from the first light to the brightest."""
        return self.before or RISE

    @property
    def full(self) -> float:
        """When it is fully bright."""
        return _full(self.at, self.before)

    @property
    def begins(self) -> float:
        return self.at - self.before * STEP


class _Morning(NamedTuple):
    """One of the next mornings. Minutes after midnight, None: no light."""

    day: date
    at: int | None
    usual: int | None
    """What the plan says, without what was chosen for this one day."""

    @property
    def moment(self) -> float | None:
        """The alarm time, or the one that is left out."""
        minute = self.usual if self.at is None else self.at
        return None if minute is None else wall_time(self.day, minute)


class Wake(Feature):
    key = "wake"

    def begin(self) -> None:
        saved = self.memory.get(MEMORY) or {}
        # the last day on which it began
        self._done: str | None = saved.get("done")
        # what somebody has chosen for one day, and for that day only: minutes after midnight, None: no light
        self._days: dict[str, int | None] = dict(saved.get("days") or {})
        if left_out := saved.get("skip"):  # as it was written until 1.1
            self._days.setdefault(left_out, None)
        self._run = _Run(**run) if (run := saved.get("run")) else None
        self._saved = saved
        # a run from before a restart: look once what has become of it, and only ever make its lamps brighter
        self._unseen = self._restarted = self._run is not None
        # lamps that were out of reach for a while
        self._gone: set[str] = set()
        self._told: tuple[Any, ...] | None = None
        self.stops.append(self.tars.automatic.async_listen(self._check))

    def rooms(self) -> set[str]:
        return {room for lamp in self._lamps() if (room := self.things.room_of(lamp))}

    def serves(self, finding: Finding) -> bool:
        if not self.active:
            return False
        wanted = set(finding["lamps"])
        return bool(wanted) and wanted <= set(self._lamps()) and self._next() is not None

    def shown(self, sees: Callable[[str], bool]) -> Json:
        if not self.active or self.away or (coming := self._coming()) is None:
            return {}
        lamps = self._lamps()
        if not any((entity := self.things.entity(lamp)) and sees(entity) for lamp in lamps):
            return {}
        _, at, skip, now = coming
        before = self._run.before if self._run and now else self._before
        room = self.options.get("room")
        if room is None or self.things.room(room) is None:
            room = self.things.room_of(lamps[0])
        days = [{"date": day.isoformat(), "at": at, "usual": usual} for day, at, usual in self._mornings()]
        moment = dt_util.as_local(_moment(at)).isoformat()
        return {"wake": {"room": room, "at": moment, "before": before, "skip": skip, "now": now, "days": days}}

    @callback
    def leave_out(self, skip: bool) -> bool:
        """Leave out the next waking light once, or take that back. False if there is no next one."""
        if not self.active or self.away or (coming := self._coming()) is None:
            return False
        return self.choose(date.fromisoformat(coming[0]), None if skip else "usual")

    @callback
    def choose(self, day: date, at: int | Literal["usual"] | None) -> bool:
        """When light wakes on this one day: a minute of it, None for not at all, or as usual. False if that is over."""
        if not self.active or self.away or not self._lamps():
            return False
        if (morning := next((each for each in self._mornings() if each.day == day), None)) is None:
            return False
        at = morning.usual if at == "usual" else at
        now = dt_util.utcnow().timestamp()
        if at is not None and _full(wall_time(day, at), self._before) <= now:
            return False
        name = day.isoformat()
        if at == morning.usual:
            self._days.pop(name, None)
        else:
            self._days[name] = at
        if (run := self._run) and run.day == name and now < run.full:
            # in the middle of it
            if at is not None and (moment := wall_time(day, at)) - run.before * STEP <= now:
                if moment != run.at:
                    run.at = moment
                    self.forget("step")
            else:
                # they want to sleep on, so the light goes out, and may come back
                self._switch_off(run, FADE)
                self._done = None
        self.async_review()
        return True

    # ------------------------------------------------------------------ what is planned

    @callback
    def async_review(self) -> None:
        if not self.active or self.away:
            # the lamps stay as they are
            self._end()
            self.forget("begin")
            self.forget("alarm")
        else:
            if self._run:
                self._go_on()
            coming = self._next()
            at = coming.moment if coming else None
            goes = coming is not None and coming.at is not None
            self.at("begin", _moment(at - self._before * STEP) if at is not None and goes else None, self._start)
            # what is shown moves on to the day after, also when this one is left out
            self.at("alarm", None if at is None else _moment(_full(at, self._before)), self.async_review)
        self._keep()

    @property
    def _before(self) -> int:
        """So many minutes before the alarm time the next one begins. 0: with it."""
        before: int = self.options.get("before", BEFORE)
        return before

    def _lamps(self) -> list[str]:
        """The chosen lamps that are there."""
        return [
            lamp
            for lamp in self.options["lamps"]
            if (device := self.things.device(lamp)) is not None
            and device["lamp"]
            # a room with a visit belongs to the guest
            and not self.tars.automatic.guest_room(device["room"])
        ]

    def _mornings(self) -> list[_Morning]:
        """The mornings that are still to come. Today's is one of them until it would be fully bright or its light is
        over."""
        if self.store.settings is None:
            return []
        now = dt_util.utcnow()
        over = self._done if self._run is None or self._run.day != self._done else None
        found: list[_Morning] = []
        for offset in range(AHEAD + 2):
            plan = self.tars.day.planned(tars_date(now) + timedelta(days=offset))
            if plan.date.isoformat() == over or self.tars.day.is_up(plan.date):
                continue
            usual = None if "waking" in plan.skip else plan.plan["waking"]
            morning = _Morning(plan.date, self._days.get(plan.date.isoformat(), usual), usual)
            # a day without any light can be given some until it begins
            ends = (
                wall_time(plan.date, min(plan.plan[p] for p in PHASES if p not in plan.skip))
                if morning.moment is None
                else _full(morning.moment, self._before)
            )
            if ends > now.timestamp():
                found.append(morning)
        return found[:AHEAD]

    def _next(self) -> _Morning | None:
        """The next morning with an alarm time whose light has not begun. It may be left out."""
        if not self._lamps():
            return None
        return next(
            (each for each in self._mornings() if each.moment is not None and each.day.isoformat() != self._done), None
        )

    def _coming(self) -> tuple[str, float, bool, bool] | None:
        """What people hear of: day, alarm time, whether it is left out and whether it is getting brighter."""
        if (run := self._run) and dt_util.utcnow().timestamp() < run.full:
            return run.day, run.at, False, True
        if (found := self._next()) is None or found.moment is None:
            return None
        return found.day.isoformat(), found.moment, found.at is None, False

    # ------------------------------------------------------------------ getting brighter

    @callback
    def _start(self) -> None:
        if not self.active or self.away or (found := self._next()) is None or found.at is None:
            return
        day, at = found.day.isoformat(), wall_time(found.day, found.at)
        if dt_util.utcnow().timestamp() < at - self._before * STEP:
            return
        self._done = day
        room = self.options.get("room")
        theirs = self.tars.automatic.guest_room
        lamps = {
            lamp for each in {*self.rooms(), room} if each and not theirs(each) for lamp in self.things.lamps(each)
        }
        # a lamp of the room is on: somebody is up
        if any(
            (state := self.things.state(lamp)) and state.state == STATE_ON and not self._by_itself(lamp)
            for lamp in lamps
        ):
            self.async_review()
            return
        if "home" in self.options and self._nobody_home():
            self.async_review()
            return
        # Switching off the light in the evening holds the room, and that is over now. What somebody asked for is not.
        hold = self.tars.hold
        for each in self.rooms():
            hold.release_by_hand(each)
        if not all(hold.is_held(each) for each in self.rooms()):
            self._end()
            self._run, self._restarted = _Run(day, at, [], self._before), False
            self._step()
        self.async_review()

    def _minute(self, run: _Run) -> int:
        """How many of the steps are behind us."""
        passed = dt_util.utcnow().timestamp() - run.begins
        return max(0, min(run.rise, int((passed + 1) // STEP)))

    def _nobody_home(self) -> bool:
        """Only if that is certain: of every person it is known that they are somewhere else."""
        people = self.hass.states.async_all("person")
        return bool(people) and not any(each.state in MAY_BE_HOME for each in people)

    def _level(self, lamp: str, minute: int, rise: int) -> int:
        """Slowly at first: the eye sees twice as much light as one step. 0: this lamp only begins later."""
        assert self.store.settings is not None
        own = self.options.get("each", {}).get(lamp, {})
        begins = min(own.get("after", 0), rise - 1)
        if minute < begins:
            return 0
        goal = min(self.store.settings["house"]["curve"]["waking"]["level"], own.get("most", 100))
        return round(1 + (goal - 1) * ((minute - begins) / (rise - begins)) ** 2)

    def _ends(self, run: _Run) -> float:
        """When the light goes off again."""
        return run.full + self.options.get("stays", STAYS) * 60

    @callback
    def _step(self) -> None:
        if (run := self._run) is None:
            return
        if self._somebody_else(run):
            self._end()
        else:
            minute = self._minute(run)
            self.do(self._async_brighten(run, minute))
            if minute < run.rise:
                self.at("step", _moment(run.begins + (minute + 1) * STEP), self._step)
            else:
                self.at("off", _moment(self._ends(run)), self._off)
        self._keep()

    async def _async_brighten(self, run: _Run, minute: int) -> None:
        colour = [round(deep + (end - deep) * minute / run.rise) for deep, end in zip(DEEP, APRICOT, strict=True)]
        shade: dict[str, dict[str, Any]] = {
            "color": {"rgb_color": colour},
            "temp": {"color_temp_kelvin": WARMEST},
            "dim": {},
        }
        # the lamps that do the same: what they can, and how bright they are
        groups: dict[tuple[str | None, int], list[str]] = {}
        for lamp in self._lamps():
            if not (level := self._level(lamp, minute, run.rise)) or (self._restarted and self._brighter(lamp, level)):
                continue
            can = self.things.devices[lamp].get("can")
            can = "color" if can == "gradient" else can
            # what can only be on or off waits for the alarm time
            if can or minute >= run.before:
                groups.setdefault((can, level if can else 100), []).append(lamp)
        # They do not go with the day afterwards: that is only just getting brighter, and the light would drop again.
        results = await asyncio.gather(
            *(
                self.tars.automatic.async_switch(
                    lamps,
                    True,
                    "wake",
                    {"brightness_pct": level, "transition": STEP, **shade[can]} if can else None,
                )
                for (can, level), lamps in groups.items()
            )
        )
        if self._run is not run:
            return
        done = [lamp for result in results for lamp in result]
        self._gone.difference_update(done)
        run.lamps += [lamp for lamp in done if lamp not in run.lamps]
        self._keep()

    # ------------------------------------------------------------------ people win

    @callback
    def _check(self) -> None:
        """Layer 4 has something new to say: has somebody touched one of the lamps?"""
        if (run := self._run) is None:
            return
        if dt_util.utcnow().timestamp() >= self._ends(run) and not self.waits("off"):
            # one that could not go off in time may be able to now
            self.after("off", 0, self._off)
        for lamp in list(run.lamps):
            why = self.tars.automatic.why(lamp)
            if why and why["reason"] == "wake":
                self._gone.discard(lamp)
            elif self.things.state(lamp) is None:
                self._gone.add(lamp)
            elif lamp in self._gone:
                # back and different, which is nobody's doing. TARS no longer knows this lamp.
                run.lamps.remove(lamp)
                self._keep()
            else:
                self._end()
                self._keep()
                return

    def _somebody_else(self, run: _Run) -> bool:
        """A waking lamp is on that TARS did not switch on."""
        return any(
            lamp not in run.lamps
            and lamp not in self._gone
            and (state := self.things.state(lamp)) is not None
            and state.state == STATE_ON
            and not self._by_itself(lamp)
            for lamp in self._lamps()
        )

    def _by_itself(self, lamp: str) -> bool:
        """On without anybody being up: because of this light, or because of the one of the evening, in the morning."""
        return self.tars.automatic.is_on_for(lamp, "wake", "morning")

    def _brighter(self, lamp: str, level: int) -> bool:
        """On, and brighter than the waking light would be. Without a brightness to compare, on is brighter."""
        if (state := self.things.state(lamp)) is None or state.state != STATE_ON:
            return False
        brightness = state.attributes.get("brightness")
        return brightness is None or brightness / 2.55 > level + NEAR

    # ------------------------------------------------------------------ afterwards, and after a restart

    @callback
    def _go_on(self) -> None:
        run = self._run
        assert run
        ramp = dt_util.utcnow().timestamp() < run.full
        if self._unseen:
            self._unseen = False
            self._gone = {lamp for lamp in run.lamps if self.things.state(lamp) is None}
            # layer 4 still knows the lamps that are as TARS left them. Any other was touched in between.
            touched = [
                lamp for lamp in run.lamps if lamp not in self._gone and not self.tars.automatic.is_on_for(lamp, "wake")
            ]
            if not ramp:
                # what somebody did stays, the rest still goes off
                run.lamps = [lamp for lamp in run.lamps if lamp not in touched]
            elif touched or any(
                # its own are as it has left them, and one that can only be on has no brightness to compare
                self._brighter(lamp, self._level(lamp, self._minute(run), run.rise))
                for lamp in self._lamps()
                if lamp not in run.lamps
            ):
                self._end()
                return
        # otherwise what comes next is planned already
        if self.waits("step"):
            return
        if ramp:
            self._step()
        else:  # also when it is planned: how long it stays may have been changed
            self.at("off", _moment(self._ends(run)), self._off)

    @callback
    def _off(self) -> None:
        """Its time is over. What is in use or out of reach right now goes off when that is over."""
        if (run := self._run) is None:
            return
        later = [lamp for lamp in run.lamps if self._is_not_ours_now(lamp)]
        self._switch_off(run, STEP, later)
        if later:
            self._run = replace(run, lamps=later)
            self._gone = {lamp for lamp in later if self.things.state(lamp) is None}
        self._keep()

    def _is_not_ours_now(self, lamp: str) -> bool:
        if self.things.state(lamp) is None:
            return True
        room = self.things.room_of(lamp)
        # Somebody has used another lamp there. That holds the room until the night, far too long for these.
        held = room is not None and self.tars.hold.is_held(room) and not self.tars.hold.is_by_hand(room)
        return held and self.tars.automatic.is_on_for(lamp, "wake")

    @callback
    def _switch_off(self, run: _Run, fade: int, but: Collection[str] = ()) -> None:
        """Whatever is still on because of this."""
        lamps = [lamp for lamp in run.lamps if lamp not in but and self.tars.automatic.is_on_for(lamp, "wake")]
        self._end()
        free = [lamp for lamp in lamps if self.tars.hold.is_by_hand(self.things.room_of(lamp) or "")]
        for going, urgent in (([lamp for lamp in lamps if lamp not in free], False), (free, True)):
            if going:
                self.do(self.tars.automatic.async_switch(going, False, "wake", {"transition": fade}, urgent=urgent))

    @callback
    def _end(self) -> None:
        """This waking light is over. No lamp is touched."""
        self._run = None
        self._gone.clear()
        self.forget("step")
        self.forget("off")

    @callback
    def _keep(self) -> None:
        """Remember and tell, if anything is different."""
        yesterday = (dt_util.now().date() - timedelta(days=1)).isoformat()
        self._days = {day: at for day, at in self._days.items() if day >= yesterday}
        saved = {"done": self._done, "days": dict(self._days), "run": asdict(self._run) if self._run else None}
        if saved != self._saved and (self._saved or any(saved.values())):
            self._saved = saved
            self.memory.async_set(MEMORY, saved)
        told = (self._coming(), *self._mornings()) if self.active and not self.away else None
        if told != self._told:
            self._told = told
            self.async_tell()


def _full(at: float, before: int) -> float:
    """When it is fully bright: at the alarm time, or so much later if it only begins then."""
    return at if before else at + RISE * STEP


def _moment(timestamp: float) -> datetime:
    return dt_util.utc_from_timestamp(timestamp)
