"""One visit's room: when the light goes off by itself, the waking light, and that people win.

Everything with its times is in the data of the house, so a restart at any moment goes on where it would be now.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import State, callback
from homeassistant.util import dt as dt_util

from .light import (
    DIM,
    LASTS,
    LEAD,
    SINK,
    Course,
    Shine,
    begun,
    course,
    glimmer,
    later,
    next_time,
    percent,
    step,
    waking,
)
from .room import REASON

if TYPE_CHECKING:
    from ..features.guests import Guests

type Json = dict[str, Any]

# so long after its time the light still goes off, after a restart
OVERDUE: Final = timedelta(hours=1)
# so long after it should have been brightest a waking light still begins
MISSED: Final = timedelta(minutes=10)
# seconds
FADE_OUT: Final = 60
FADE_AWAY: Final = 3
# points of brightness by which a hand makes a lamp brighter before it counts
BRIGHTER: Final = 25


def new(room: str) -> Json:
    return {
        "room": room,
        "steps": {},
        "scene": None,
        "chosen": {"scene": "cosy", "level": None},
        "off": {"on": True, "at": "01:00", "once": False, "by": "", "due": None},
        "wake": {"on": False, "at": "08:00", "once": True, "kind": "bright", "by": "", "due": None, "skipped": None},
        "run": None,
        "rest": {"wait": None, "since": None, "limit": None, "on": None, "until": None, "held": None},
        "asked": None,
    }


def _at(moment: str) -> datetime:
    return dt_util.as_local(datetime.fromisoformat(moment))


def _clock(moment: str) -> str:
    return _at(moment).strftime("%H:%M")


class Stays:
    """What happens by itself in the rooms of all visits."""

    def __init__(self, house: Guests) -> None:
        self.house = house

    @callback
    def plan(self, visit: str) -> None:
        self._plan_off(visit)
        self._plan_wake(visit)

    @callback
    def cancel(self, visit: str) -> None:
        for name in ("off", "wake", "step"):
            self.house.forget(f"{name} {visit}")

    # ------------------------------------------------------------------ the light goes off by itself

    @callback
    def set_off(self, visit: str, value: Json, by: str) -> None:
        off = self.house.stay(visit)["off"]
        off |= {key: value[key] for key in ("on", "at", "once") if key in value}
        off |= {"by": by, "due": None}
        self._plan_off(visit)

    @callback
    def _plan_off(self, visit: str) -> None:
        off = self.house.stay(visit)["off"]
        if not off["on"]:
            off["due"] = None
            self.house.forget(f"off {visit}")
            return
        off["due"] = off["due"] or next_time(off["at"], dt_util.now()).isoformat()
        self.house.at(f"off {visit}", _at(off["due"]), partial(self._off, visit))

    @callback
    def _off(self, visit: str) -> None:
        if not self.house.live(visit):
            return
        stay = self.house.stay(visit)
        off, room, run = stay["off"], stay["room"], stay["run"]
        due, now = _at(off["due"]), dt_util.now()
        if off["once"]:
            off |= {"on": False, "due": None}
        else:
            off["due"] = next_time(off["at"], max(due, now)).isoformat()
        # the waking light has its own end
        if now - due <= OVERDUE and (run is None or run["waiting"]):
            # nobody is woken by a motor: the blind only goes down if the light was still on
            if lit := self.house.lights.lit(room):
                stay["scene"] = None
                self.house.do(self._async_off(visit, lit, FADE_OUT))
                self.house.lights.move_blinds(room, "down")
            self.house.rest.off_time(visit)
        self._plan_off(visit)
        self.house.changed()

    async def _async_off(self, visit: str, lamps: list[str], fade: float) -> None:
        if self.house.live(visit):
            await self.house.lights.async_off(lamps, fade)

    # ------------------------------------------------------------------ the waking light

    @callback
    def set_wake(self, visit: str, value: Json, by: str) -> None:
        stay = self.house.stay(visit)
        if run := stay["run"]:
            # they want something else now, so what was still rising goes out
            if not run["waiting"] and dt_util.now() < _at(run["brightest"]):
                self._switch_off_run(visit, FADE_AWAY)
            stay["run"] = None
            self.house.forget(f"step {visit}")
        stay["wake"] |= {key: value[key] for key in ("on", "at", "once", "kind") if key in value}
        stay["wake"] |= {"by": by, "due": None, "skipped": None}
        self._plan_wake(visit)

    @callback
    def _plan_wake(self, visit: str) -> None:
        stay = self.house.stay(visit)
        wake, run = stay["wake"], stay["run"]
        if run is not None:
            if not self.house.waits(f"step {visit}"):
                self._go_on(visit)
            return
        if not wake["on"]:
            wake["due"] = None
            self.house.forget(f"wake {visit}")
            return
        wake["due"] = wake["due"] or next_time(wake["at"], dt_util.now()).isoformat()
        first = course(_at(wake["due"]), wake["kind"]).first
        self.house.at(f"wake {visit}", first, partial(self._wake, visit))

    @callback
    def _wake(self, visit: str) -> None:
        """The first light is due."""
        if not self.house.live(visit):
            return
        stay = self.house.stay(visit)
        wake, now = stay["wake"], dt_util.now()
        if stay["run"] is not None or not wake["on"] or not wake["due"]:
            return
        due = _at(wake["due"])
        planned = course(due, wake["kind"])
        wake["due"] = None if wake["once"] else next_time(wake["at"], max(due, now)).isoformat()
        if now > planned.brightest + MISSED:
            if wake["once"]:
                wake["on"] = False
            self._plan_wake(visit)
            return
        stay["run"] = {"kind": wake["kind"], "lamps": [], "seen": [], "again": False, "waiting": False, "top": False}
        self._take(stay["run"], planned)
        stay["run"]["date"] = planned.brightest.date().isoformat()
        if self.house.lights.level(stay["room"]) > DIM:
            # bright light is still on: it begins when that goes off, and if it stays on they are up
            stay["run"]["waiting"] = True
            self.house.at(f"step {visit}", planned.brightest, partial(self._end, visit))
        else:
            self._begin(visit)
        self.house.changed()

    @staticmethod
    def _take(run: Json, way: Course) -> None:
        run |= {"first": way.first.isoformat(), "brightest": way.brightest.isoformat(), "off": way.off.isoformat()}

    @callback
    def _begin(self, visit: str) -> None:
        run = self.house.stay(visit)["run"]
        planned = Course(_at(run["first"]), _at(run["brightest"]), _at(run["off"]))
        self._take(run, begun(planned, run["kind"], dt_util.now()))
        run["waiting"] = False
        self.house.rest.end(visit)
        self._step(visit)

    @callback
    def _go_on(self, visit: str) -> None:
        """A run that has no timer: after a restart, or when the feature was off for a while."""
        stay = self.house.stay(visit)
        run = stay["run"]
        if run["waiting"]:
            if not self.house.lights.lit(stay["room"]):
                self.dark(visit)
            else:
                self.house.at(f"step {visit}", _at(run["brightest"]), partial(self._end, visit))
        # a lamp that had really been on and is off now: somebody has switched it off
        elif any((state := self.house.lights.things.state(lamp)) and state.state == STATE_OFF for lamp in run["seen"]):
            self.person(visit, lit=False)
        else:
            self._step(visit)

    @callback
    def _step(self, visit: str) -> None:
        stay = self.house.stay(visit)
        run, name = stay["run"], f"step {visit}"
        if run is None or run["waiting"] or not self.house.live(visit):
            return
        now = dt_util.now()
        first, brightest, off = _at(run["first"]), _at(run["brightest"]), _at(run["off"])
        lights = self.house.lights
        lamps = lights.reachable(stay["room"])
        run["seen"] += [lamp for lamp in run["lamps"] if lamp not in run["seen"] and lights.is_on(lamp)]
        ramp = (brightest - first).total_seconds()
        if now >= off:
            self._switch_off_run(visit, FADE_OUT)
            self._end(visit)
        elif now < first:
            self.house.at(name, first, partial(self._step, visit))
        elif now < brightest:
            pace = step(ramp)
            passed = min((now - first).total_seconds() + pace, ramp - 0.001)
            fade = min(pace, (brightest - now).total_seconds())
            self.house.do(self._async_shine(visit, run, waking(lamps, passed, ramp, self._goal), fade))
            self.house.at(name, min(now + timedelta(seconds=pace), brightest), partial(self._step, visit))
        else:
            if not run["top"]:
                run["top"] = True
                self.house.do(self._async_shine(visit, run, waking(lamps, ramp, ramp, self._goal), 10))
                lights.move_blinds(stay["room"], "up")
            self.house.at(name, off, partial(self._step, visit))
        self.house.changed()

    @property
    def _goal(self) -> int:
        assert self.house.store.settings is not None
        return self.house.store.settings["house"]["curve"]["waking"]["level"]

    async def _async_shine(self, visit: str, run: Json, shines: dict[str, Shine], fade: float) -> None:
        # asked again here: the visit may have ended, or they are up, since this was planned
        if not self.house.live(visit) or self.house.stay(visit)["run"] is not run:
            return
        lights = self.house.lights
        done = await lights.async_shine(lights.reachable(self.house.stay(visit)["room"]), shines, fade)
        run["lamps"] += [lamp for lamp in done if lamp not in run["lamps"]]

    @callback
    def _switch_off_run(self, visit: str, fade: float) -> None:
        """What the waking light has on and nobody has changed since."""
        run = self.house.stay(visit)["run"]
        automatic = self.house.tars.automatic
        if lamps := [lamp for lamp in run["lamps"] if automatic.is_on_for(lamp, REASON)]:
            self.house.do(self._async_off(visit, lamps, fade))

    @callback
    def _end(self, visit: str) -> None:
        """This waking light is over. No lamp is touched."""
        stay = self.house.stay(visit)
        stay["run"] = None
        self.house.forget(f"step {visit}")
        if stay["wake"]["once"]:
            stay["wake"]["on"] = False
        self._plan_wake(visit)
        self.house.changed()

    # ------------------------------------------------------------------ people win

    @callback
    def person(self, visit: str, *, lit: bool) -> None:
        """Somebody has made light (`lit`) or switched it off."""
        stay = self.house.stay(visit)
        if (run := stay["run"]) is None:
            return
        if run["waiting"]:
            if not lit:
                self.dark(visit)
            return
        if not lit and dt_util.now() < _at(run["brightest"]):
            # while it gets brighter: not today
            stay["wake"]["skipped"] = run["date"]
            self._switch_off_run(visit, FADE_AWAY)
        self._end(visit)

    @callback
    def dark(self, visit: str) -> None:
        """All lamps are off: a waking light that was waiting for that begins."""
        run = self.house.stay(visit)["run"]
        if run is None or not run["waiting"]:
            return
        if dt_util.now() < _at(run["brightest"]):
            self._begin(visit)
        else:
            self._end(visit)

    @callback
    def lamp_changed(self, visit: str, lamp: str, old: State, new: State, who: str) -> None:
        """A lamp of the room. Only what a hand did counts."""
        run = self.house.stay(visit)["run"]
        if run is None:
            return
        if new.state == STATE_ON and lamp in run["lamps"] and lamp not in run["seen"]:
            run["seen"].append(lamp)
        if who != "hand" or run["waiting"]:
            return
        if new.state == STATE_OFF:
            # only a lamp that had really been on was switched off by somebody
            if old.state == STATE_ON and lamp in run["seen"]:
                self.person(visit, lit=False)
        elif old.state == STATE_OFF or (
            percent(new.attributes.get("brightness")) - percent(old.attributes.get("brightness")) > BRIGHTER
        ):
            self.person(visit, lit=True)

    # ------------------------------------------------------------------ what people see

    def waking(self, visit: str, what: str) -> None:
        """ "Get up", "10 more minutes" or "End"."""
        stay = self.house.stay(visit)
        if (run := stay["run"]) is None:
            return
        if what == "later":
            self._take(run, later(run["kind"], dt_util.now()))
            run |= {"again": True, "waiting": False, "top": False}
            lights = self.house.lights
            lit = [lamp for lamp in lights.reachable(stay["room"]) if lamp.id in run["lamps"] and lights.is_on(lamp.id)]
            self.house.do(self._async_shine(visit, run, glimmer(lit), SINK))
            self.house.at(f"step {visit}", _at(run["first"]), partial(self._step, visit))
            return
        if what == "stop" and not run["waiting"]:
            self._switch_off_run(visit, FADE_AWAY)
        self._end(visit)

    def view(self, visit: str) -> Json:
        """`off`, `wake`, `waking`, `waking_until` and `rising` of types.ts."""
        stay = self.house.stay(visit)
        off, wake, run, now = stay["off"], stay["wake"], stay["run"], dt_util.now()
        on = run is not None and not run["waiting"]
        coming = on and now < _at(run["brightest"])
        return {
            "off": {key: off[key] for key in ("on", "at", "once", "by")},
            "wake": {key: wake[key] for key in ("on", "at", "once", "by", "kind")}
            | {
                "lead": LEAD,
                "lasts": dict(LASTS),
                "again": _clock(run["brightest"]) if coming and run["again"] else None,
                "skip": wake["skipped"] == now.date().isoformat(),
            },
            "waking": on and not (run["again"] and coming),
            "waking_until": _clock(run["off"]) if on else None,
            "rising": coming,
        }
