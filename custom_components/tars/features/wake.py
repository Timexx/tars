"""Waking up gently: light that slowly gets brighter until the alarm time, see docs/features.md."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Collection
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Final

from homeassistant.const import STATE_ON
from homeassistant.core import callback
from homeassistant.util import dt as dt_util

from ..layers.day import effective_day, tars_date, wall_time
from . import Feature, Finding, Json

MEMORY: Final = "wake"
# one step a minute before the alarm time, each with a fade as long as the step
STEPS: Final = 20
STEP: Final = 60
# seconds after the alarm time until the light goes off again
STAYS: Final = 3600
# from deep orange to warm apricot, and lamps that only know white stay at their warmest
DEEP: Final = (255, 118, 38)
APRICOT: Final = (255, 165, 85)
WARMEST: Final = 2000
# days looked at for the next alarm time
AHEAD: Final = 8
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


class Wake(Feature):
    key = "wake"

    def begin(self) -> None:
        saved = self.memory.get(MEMORY) or {}
        # the last day on which it began, and the one that is left out. Both only ever mean that one day.
        self._done: str | None = saved.get("done")
        self._skip: str | None = saved.get("skip")
        self._run = _Run(**run) if (run := saved.get("run")) else None
        self._saved = saved
        # a run from before a restart: look once what has become of it, and only ever make its lamps brighter
        self._unseen = self._restarted = self._run is not None
        # lamps that were out of reach for a while
        self._gone: set[str] = set()
        self._told: tuple[str, float, bool, bool] | None = None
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
        room = self.options.get("room")
        if room is None or self.things.room(room) is None:
            room = self.things.room_of(lamps[0])
        return {"wake": {"room": room, "at": dt_util.as_local(_moment(at)).isoformat(), "skip": skip, "now": now}}

    @callback
    def leave_out(self, skip: bool) -> bool:
        """Leave out the next waking light once, or take that back. False if there is no next one."""
        if not self.active or self.away or (coming := self._coming()) is None:
            return False
        day, *_ = coming
        if not skip:
            if self._skip == day:
                self._skip = None
        else:
            self._skip = day
            if (run := self._run) and run.day == day and dt_util.utcnow().timestamp() < run.at:
                # asked for in the middle of it: they want to sleep on, so the light goes out, and may come back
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
            day, at = self._next() or (None, None)
            self.at("begin", None if at is None or day == self._skip else _moment(at - STEPS * STEP), self._start)
            # what is shown moves on to the day after, also when this one is left out
            self.at("alarm", None if at is None else _moment(at), self.async_review)
        self._keep()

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

    def _next(self) -> tuple[str, float] | None:
        """The day and the moment of the next alarm time whose light has not begun."""
        settings = self.store.settings
        if settings is None or not self._lamps():
            return None
        holiday = self.tars.mode.is_on("holiday")
        now = dt_util.utcnow()
        for offset in range(AHEAD + 1):
            day = effective_day(settings, holiday, tars_date(now) + timedelta(days=offset))
            if "waking" in day.skip or day.date.isoformat() == self._done:
                continue
            if (at := wall_time(day.date, day.plan["waking"])) > now.timestamp():
                return day.date.isoformat(), at
        return None

    def _coming(self) -> tuple[str, float, bool, bool] | None:
        """What people hear of: day, alarm time, whether it is left out and whether it is getting brighter."""
        if (run := self._run) and dt_util.utcnow().timestamp() < run.at:
            return run.day, run.at, False, True
        if (found := self._next()) is None:
            return None
        day, at = found
        return day, at, day == self._skip, False

    # ------------------------------------------------------------------ getting brighter

    @callback
    def _start(self) -> None:
        if not self.active or self.away or (found := self._next()) is None:
            return
        day, at = found
        if day == self._skip or dt_util.utcnow().timestamp() < at - STEPS * STEP:
            return
        self._done = day
        room = self.options.get("room")
        theirs = self.tars.automatic.guest_room
        lamps = {
            lamp for each in {*self.rooms(), room} if each and not theirs(each) for lamp in self.things.lamps(each)
        }
        # a lamp of the room is on: somebody is up
        if any((state := self.things.state(lamp)) and state.state == STATE_ON for lamp in lamps):
            self.async_review()
            return
        # Switching off the light in the evening holds the room, and that is over now. What somebody asked for is not.
        hold = self.tars.hold
        for each in self.rooms():
            hold.release_by_hand(each)
        if not all(hold.is_held(each) for each in self.rooms()):
            self._end()
            self._run, self._restarted = _Run(day, at, []), False
            self._step()
        self.async_review()

    def _minute(self, run: _Run) -> int:
        """How many of the steps are behind us."""
        passed = dt_util.utcnow().timestamp() - (run.at - STEPS * STEP)
        return max(0, min(STEPS, int((passed + 1) // STEP)))

    def _level(self, minute: int) -> int:
        """Slowly at first: the eye sees twice as much light as one step."""
        assert self.store.settings is not None
        goal = self.store.settings["house"]["curve"]["waking"]["level"]
        return round(1 + (goal - 1) * (minute / STEPS) ** 2)

    @callback
    def _step(self) -> None:
        if (run := self._run) is None:
            return
        if self._somebody_else(run):
            self._end()
        else:
            minute = self._minute(run)
            self.do(self._async_brighten(run, minute))
            if minute < STEPS:
                self.at("step", _moment(run.at - (STEPS - minute - 1) * STEP), self._step)
            else:
                self.at("off", _moment(run.at + STAYS), self._off)
        self._keep()

    async def _async_brighten(self, run: _Run, minute: int) -> None:
        level, last = self._level(minute), minute == STEPS
        colour = [round(deep + (end - deep) * minute / STEPS) for deep, end in zip(DEEP, APRICOT, strict=True)]
        dim = {"brightness_pct": level, "transition": STEP}
        data: dict[str | None, dict[str, Any] | None] = {
            "color": {**dim, "rgb_color": colour},
            "temp": {**dim, "color_temp_kelvin": WARMEST},
            "dim": dim,
            None: None,
        }
        groups: dict[str | None, list[str]] = {}
        for lamp in self._lamps():
            if self._restarted and self._brighter(lamp, level):
                continue
            can = self.things.devices[lamp].get("can")
            can = "color" if can == "gradient" else can
            # what can only be on or off waits for the alarm time
            if can or last:
                groups.setdefault(can, []).append(lamp)
        # They do not go with the day afterwards: that is only just getting brighter, and the light would drop again.
        results = await asyncio.gather(
            *(self.tars.automatic.async_switch(lamps, True, "wake", data[can]) for can, lamps in groups.items())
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
        if dt_util.utcnow().timestamp() >= run.at + STAYS and not self.waits("off"):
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
            and not self.tars.automatic.is_on_for(lamp, "wake")
            for lamp in self._lamps()
        )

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
        ramp = dt_util.utcnow().timestamp() < run.at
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
            elif touched or any(self._brighter(lamp, self._level(self._minute(run))) for lamp in self._lamps()):
                self._end()
                return
        # otherwise what comes next is planned already
        if self.waits("step") or self.waits("off"):
            return
        if ramp:
            self._step()
        else:
            self.at("off", _moment(run.at + STAYS), self._off)

    @callback
    def _off(self) -> None:
        """The hour is over. What is in use or out of reach right now goes off when that is over."""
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
        return room is not None and self.tars.hold.is_held(room) and self.tars.automatic.is_on_for(lamp, "wake")

    @callback
    def _switch_off(self, run: _Run, fade: int, but: Collection[str] = ()) -> None:
        """Whatever is still on because of this."""
        lamps = [lamp for lamp in run.lamps if lamp not in but and self.tars.automatic.is_on_for(lamp, "wake")]
        self._end()
        if lamps:
            self.do(self.tars.automatic.async_switch(lamps, False, "wake", {"transition": fade}))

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
        saved = {"done": self._done, "skip": self._skip, "run": asdict(self._run) if self._run else None}
        if saved != self._saved and (self._saved or any(saved.values())):
            self._saved = saved
            self.memory.async_set(MEMORY, saved)
        told = self._coming() if self.active and not self.away else None
        if told != self._told:
            self._told = told
            self.async_tell()


def _moment(timestamp: float) -> datetime:
    return dt_util.utc_from_timestamp(timestamp)
