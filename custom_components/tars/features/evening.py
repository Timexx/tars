"""Evening light: on when it gets dark or when the evening begins, off when the night begins or at a time of its own.
Who likes it has the same light in the morning. For one evening, every lamp can stay on longer or off.

And "Everything off at night": with a time of its own it is a last look around, see docs/features.md."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final, Literal, cast

from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_STATE_CHANGED,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Context, Event, callback
from homeassistant.util import dt as dt_util

from ..const import DAY_END, PHASES
from ..layers.curve import Glow
from ..layers.day import EffectiveDay, tars_date, wall_time
from ..takeover.decide import darkens, lights
from . import Feature, Finding, Json
from .by_hand import SETTLE, ByHand

if TYPE_CHECKING:
    from .motion import Motion

# the TARS days for which the light has gone on and off, the lamps that still have to go off, and what was chosen for once
MEMORY: Final = "evening"
# seconds in which the evening comes and goes, slower than a switch: nobody has asked for it
FADE_ON: Final = 5
FADE_OFF: Final = 20
# seconds until it is looked whether everything has really gone off, and between two looks for somebody who is still up
CHECK, LOOK = 15, 60
# and when somebody has
FADE_ASKED: Final = 1
DAY: Final = timedelta(days=1)
# so long after a start, lamps that don't answer may just not have reported yet
SETTLING: Final = timedelta(minutes=5)
# how much longer it can be for once, and how long before the next morning it ends then
LONGER: Final = timedelta(hours=5)
BEFORE_MORNING: Final = timedelta(minutes=15)
NOON: Final = 720

type Part = Literal["evening", "morning"]


@dataclass(frozen=True, slots=True)
class _Time:
    """One evening, or one morning."""

    part: Part
    day: date
    begins: datetime
    ends: datetime
    """As usual."""
    most: datetime
    """The latest end for once."""
    light: bool = False
    """It ends because it is light outside."""


class Evening(Feature):
    """Each once a day. What has happened is remembered, so a restart neither repeats nor forgets it."""

    key = "evening"

    def begin(self) -> None:
        self._began = dt_util.utcnow()
        self._lamps: set[str] = set()
        # lamps that go off once the review has been written down
        self._dark: list[str] = []
        # the lamps that go off at night, as they were when it was looked at last
        self._known: set[str] | None = None
        self._told: Json | None = None
        self.tars.automatic.shine |= {"evening": self.shine, "morning": self.shine}

        @callback
        def comes_back(data: Mapping[str, Any]) -> bool:
            old = data["old_state"]
            return data[ATTR_ENTITY_ID] in self._lamps and (
                old is None or old.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            )

        # nobody else tells: a lamp that answers again is not another thing
        self.stops.append(self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._answers, event_filter=comes_back))

    @callback
    def _answers(self, _: Event[Any]) -> None:
        self.async_review()

    def rooms(self) -> set[str]:
        if self.store.settings is None:
            return set()
        chosen = (*self.options["on"], *self.options["off"])
        return {room for lamp in chosen if self._is_lamp(lamp) and (room := self.things.room_of(lamp))}

    def serves(self, finding: Finding) -> bool:
        match, settings = finding["match"], self.store.settings
        if not self.active or settings is None or match["by"] != "phase" or not finding["lamps"]:
            return False
        skipped = settings["house"]["skip"]
        if {*skipped["work"], *skipped["free"]} & {match["phase"], match.get("until")}:
            return False
        needed = [self.options[part] for part, does in (("on", lights), ("off", darkens)) if does(match)]
        return all(self._is_lamp(lamp) and all(lamp in chosen for chosen in needed) for lamp in finding["lamps"])

    def shown(self, sees: Callable[[str], bool]) -> Json:
        if not self.active or self.away:
            return {}
        now = dt_util.utcnow()
        coming = (self._coming("evening", now), self._coming("morning", now))
        times = [shown for time in coming if time and (shown := self._show(time, sees))]
        return {"evening": times} if times else {}

    def _show(self, time: _Time, sees: Callable[[str], bool]) -> Json | None:
        lamps: dict[str, str | None] = {}
        stays: list[str] = []
        chosen = self._chosen(time)
        for lamp in self._of(time.part):
            if (entity := self.things.entity(lamp)) is None or not sees(entity):
                continue
            if (end := self._end(time, lamp)) is None:
                stays.append(lamp)
            lamps[lamp] = None if chosen.get(lamp, 0) is None else _local(end or time.ends)
        if not lamps:
            return None
        shown: Json = {"is": time.part, "from": _local(time.begins), "to": _local(time.ends), "most": _local(time.most)}
        return shown | ({"light": True} if time.light else {}) | ({"stays": stays} if stays else {}) | {"lamps": lamps}

    def _is_lamp(self, lamp: str) -> bool:
        return (device := self.things.device(lamp)) is not None and device["lamp"]

    def _of(self, part: Part) -> list[str]:
        """The lamps that go on by themselves."""
        chosen = self.options["on"]
        if part == "morning":
            chosen = [lamp for lamp in (self.options.get("morning") or {}).get("lamps", ()) if lamp in chosen]
        return [lamp for lamp in chosen if self._is_lamp(lamp)]

    def wanted(self) -> set[str]:
        """The lamps that belong to this moment. Whoever comes home now gets them, so nobody has to switch them off."""
        if not self.active or self.away:
            return set()
        now = dt_util.utcnow()
        time = self._evening_of(self._current(now))
        if time is None or now < time.begins:
            return set()
        return {lamp for lamp in self.options["on"] if self._is_due(time, lamp, now)}

    # ------------------------------------------------------------------ what the light is like

    def shine(self, light: Glow) -> Glow:
        """That of the day, as it is between the beginning of the evening and that of the night: a lamp that goes on
        before is not as bright as the day, and one that stays on longer not as dark as the night."""
        assert self.store.settings is not None
        house, options = self.store.settings["house"], self.options
        bright = house["curve"]["evening"]
        skip = self._day(self._current(dt_util.utcnow())).skip
        calm = bright if "winddown" in skip else house["curve"]["winddown"]
        kelvin = min(max(light.kelvin, calm["kelvin"]), bright["kelvin"])
        return Glow(options.get("level") or min(max(light.level, calm["level"]), bright["level"]), kelvin)

    def _switch(self, lamps: list[str], part: Part, by: Context | None = None) -> None:
        if not lamps or (light := self.tars.day.light) is None:
            return
        glow = self.shine(light)
        data: dict[str, Any] = {
            "brightness_pct": glow.level,
            "color_temp_kelvin": glow.kelvin,
            "transition": FADE_ON if by is None else FADE_ASKED,
        }
        # Whoever has a lamp on at the sofa when it gets dark is at home, and that is what this light is for.
        by_hand = cast(ByHand, self.tars.features["by_hand"])
        free = [lamp for lamp in lamps if by is not None or by_hand.spared(lamp)]
        for going, urgent in (([lamp for lamp in lamps if lamp not in free], False), (free, True)):
            if going:
                switch = self.tars.automatic.async_switch(going, True, part, data, follow=True, by=by, urgent=urgent)
                self.do(switch)

    # ------------------------------------------------------------------ the times of a day

    def _day(self, day: date) -> EffectiveDay:
        return self.tars.day.plan_of(day)

    def _phase_at(self, day: date, phase: str) -> datetime:
        return _moment(day, self._day(day).plan[phase])

    def _on_at(self, day: date) -> datetime | None:
        """At sunset or with the evening, whichever was chosen, and the other one where there is no such thing."""
        begins = None if "evening" in self._day(day).skip else self._phase_at(day, "evening")
        sunset = self.things.sunset(day)
        return (sunset or begins) if self.options["when"] == "dark" else (begins or sunset)

    def _night_at(self, day: date) -> datetime:
        """A day without a night ends at 03:00."""
        if "night" in self._day(day).skip:
            return _moment(day, DAY_END)
        return self._phase_at(day, "night")

    def _morning_at(self, day: date) -> datetime:
        """When the first phase of this day begins: the night before is over."""
        skip = self._day(day).skip
        return self._phase_at(day, next(phase for phase in PHASES if phase not in skip))

    def _current(self, now: datetime) -> date:
        """The day whose evening or night it is. It goes on until the next morning begins."""
        today = tars_date(now)
        return today if now >= self._morning_at(today) else today - DAY

    def _usual_end(self, day: date) -> datetime:
        """With the night, or at a time of its own."""
        if until := self.options.get("until"):
            return _moment(day, until["free" if self._day(day).free_evening else "work"])
        return self._off_at(day)

    def _off_at(self, day: date) -> datetime:
        """When everything goes off: with the night, or at a time of its own. Whoever begins the night early means that
        as well, unless they have said that what is on stays on."""
        early, night = self.tars.day.is_early(day), self._night_at(day)
        if early and self.tars.day.keeps_lights(day):
            early, night = False, _moment(day, self.tars.day.planned_night(day))
        if (own := self.options.get("offAt")) is None:
            return night
        at = _moment(day, own["free" if self._day(day).free_evening else "work"])
        return min(at, night) if early else at

    def _evening_of(self, day: date) -> _Time | None:
        """None if the sun only sets when it would be over."""
        begins, ends = self._on_at(day), self._usual_end(day)
        if begins is None or begins >= ends:
            return None
        most = max(ends, min(ends + LONGER, self._morning_at(day + DAY) - BEFORE_MORNING))
        return _Time("evening", day, begins, ends, most)

    def _morning_of(self, day: date) -> _Time | None:
        """None if it is light already when it would begin."""
        if not (chosen := self.options.get("morning")):
            return None
        begins, light = _moment(day, chosen["from"]), chosen["until"] == "light"
        if not light:
            ends = _moment(day, chosen["until"])
        elif (sunrise := self.things.sunrise(day)) is not None:
            ends = sunrise
        elif self.things.sun(noon := _moment(day, NOON)) < 0:
            ends = noon  # in the far north, in winter
        else:
            return None
        return _Time("morning", day, begins, ends, ends, light) if begins < ends else None

    def _coming(self, part: Part, now: datetime) -> _Time | None:
        """The running one, else the next."""
        if not (lamps := self._of(part)):
            return None
        first, of = (self._current(now), self._evening_of) if part == "evening" else (tars_date(now), self._morning_of)
        for offset in range(3):
            if (time := of(first + offset * DAY)) and now < max(
                time.ends, *(self._end(time, lamp) or time.ends for lamp in lamps)
            ):
                return time
        return None

    # ------------------------------------------------------------------ for once

    def _chosen(self, time: _Time) -> Mapping[str, float | None]:
        """Until when a lamp stays on this time. None: it does not go on."""
        saved: Json = self.memory.get(MEMORY) or {}
        return saved.get("once", {}).get(_name(time.part, time.day), {})

    def _end(self, time: _Time, lamp: str) -> datetime | None:
        """When it goes off. None: it is none of those that go off, so it stays until somebody switches it off. An end of
        its own is for all lamps of the evening."""
        if at := self._chosen(time).get(lamp):
            return dt_util.utc_from_timestamp(at)
        goes = time.part == "morning" or "until" in self.options or lamp in self.options["off"]
        return time.ends if goes else None

    def _is_due(self, time: _Time, lamp: str, now: datetime) -> bool:
        """Whether it belongs to this evening, which has not ended for it yet."""
        return self._chosen(time).get(lamp, 0) is not None and now < (self._end(time, lamp) or time.ends)

    @callback
    def choose(self, part: Part, lamps: list[str], to: datetime | Literal["usual"] | None, by: Context | None) -> bool:
        """Until when these lamps stay on this time, None for not at all. What has begun is changed at once. False if
        there is no such time."""
        now = dt_util.utcnow()
        if not self.active or self.away or (time := self._coming(part, now)) is None:
            return False
        if not lamps or not set(lamps) <= set(self._of(part)):
            return False
        if isinstance(to, datetime) and not now < to <= time.most:
            return False
        before = {lamp: self._is_due(time, lamp, now) for lamp in lamps}
        saved: Json = deepcopy(self.memory.get(MEMORY) or {})
        once = saved.setdefault("once", {}).setdefault(_name(part, time.day), {})
        for lamp in lamps:
            # the page knows the usual end in whole seconds only
            if to == "usual" or (isinstance(to, datetime) and abs(to - time.ends) < timedelta(seconds=1)):
                once.pop(lamp, None)
            else:
                once[lamp] = to.timestamp() if isinstance(to, datetime) else None
        # whoever asks for it has an opinion about it, also if it had been over already
        if part == "evening" and saved.get("off") == time.day.isoformat():
            saved["ended"] = [
                lamp for lamp in saved.get("ended", []) if lamp not in lamps or not isinstance(to, datetime)
            ]
        if (last := saved.get("round")) and last["day"] == time.day.isoformat() and isinstance(to, datetime):
            last["lamps"] = [*dict.fromkeys([*last["lamps"], *lamps])]
        self.memory.async_set(MEMORY, saved)
        if now >= time.begins:
            states = {lamp: state.state for lamp in lamps if (state := self.things.state(lamp))}
            if to is None:
                if on := [lamp for lamp, state in states.items() if state == STATE_ON]:
                    fade = {"transition": FADE_ASKED}
                    self.do(self.tars.automatic.async_switch(on, False, part, fade, by=by, urgent=True))
            else:
                # not what somebody has switched off by hand: it was part of it all the time
                back = [lamp for lamp in lamps if not before[lamp] and self._is_due(time, lamp, now)]
                self._switch([lamp for lamp in back if states.get(lamp) == STATE_OFF], part, by or Context())
                if part == "morning":
                    self._dawn_goes_off(back)
        self.async_review()
        return True

    # ------------------------------------------------------------------ what there is to do

    def _settling(self, now: datetime) -> bool:
        """Right after a start a lamp that does not answer may just not have reported yet. Look again when it has."""
        if now >= (settled := self._began + SETTLING):
            return False
        self.at("settled", settled, self.async_review)
        return True

    def async_review(self) -> None:
        if not self.active:
            for name in ("on", "off", "look", "settled", "round", "check"):
                self.forget(name)
            self._known = None
            if self.memory.get(MEMORY):
                self.memory.async_set(MEMORY, {})
            self._tell()
            return
        now = dt_util.utcnow()
        day, today = self._current(now), tars_date(now)
        self._lamps = {
            entity_id for lamp in (*self.options["on"], *self.options["off"]) if (entity_id := self.things.entity(lamp))
        }
        saved: Json = self.memory.get(MEMORY) or {}
        done = deepcopy(saved)
        ends = self._ends(day)
        over = [lamp for lamp, end in ends.items() if end <= now]
        if "off" not in done:
            # just switched on. If it is night already, whoever sits in the light keeps it: this night is over for TARS.
            done |= {"off": day.isoformat(), "ended": over, "waiting": []}
        elif "ended" not in done:
            # as it was written until 1.1, when all of them went off together
            done["ended"] = list(self.options["off"]) if done["off"] == day.isoformat() else []
        elif self._known is not None and done["off"] == day.isoformat():
            # chosen just now, in the night: the same goes for it
            done["ended"] += [lamp for lamp in over if lamp not in self._known and lamp not in done["ended"]]
        self._known = set(ends)
        self._evening(now, day, done)
        self._night(now, day, over, done)
        self._round(now, day, done)
        self._morning(now, today, done)
        first = (day - DAY).isoformat()
        if once := {name: lamps for name, lamps in done.pop("once", {}).items() if lamps and name.split(" ")[1] >= first}:
            done["once"] = once
        if done != saved:
            self.memory.async_set(MEMORY, done)
        self._plan(now, day, today)
        self._tell()
        # only now: what this changes leads to the next review
        dark, self._dark = self._dark, []
        if dark:
            self._all_off(dark)

    def _ends(self, day: date) -> dict[str, datetime]:
        """When each lamp goes off on this day. Not what the last look around takes care of."""
        off, time = self._off_at(day), self._evening_of(day)
        ends: dict[str, datetime] = {} if "offAt" in self.options else dict.fromkeys(self.options["off"], off)
        if time:
            own = {lamp: end for lamp in self.options["on"] if (end := self._end(time, lamp))}
            if "offAt" in self.options:
                own = {lamp: end for lamp, end in own.items() if end < off or lamp not in self.options["off"]}
            ends |= own
        return ends

    @callback
    def _plan(self, now: datetime, day: date, today: date) -> None:
        """Look again when the next of them begins or ends, or when the next day does."""
        begins: list[datetime] = []
        ends = [self._morning_at(day + DAY), *(end for each in (day, day + DAY) for end in self._ends(each).values())]
        if "offAt" in self.options:
            ends += [self._off_at(each) for each in (day, day + DAY)]
            ends += [self._last(day, lamp) for lamp in self.options["off"]]
        for each in (DAY * 0, DAY):
            for time in (self._evening_of(day + each), self._morning_of(today + each)):
                if time:
                    begins.append(time.begins)
                    ends.append(time.ends)
        self.at("on", min((at for at in begins if at > now), default=None), self.async_review)
        self.at("off", min(at for at in ends if at > now), self.async_review)

    @callback
    def _tell(self) -> None:
        """What people see of it has changed."""
        if (told := self.shown(lambda _: True)) != self._told:
            self._told = told
            self.async_tell()

    @callback
    def _evening(self, now: datetime, day: date, done: Json) -> None:
        if self.away:
            done.pop("on", None)  # coming back in the evening is like the beginning of it
            return
        time = self._evening_of(day)
        if done.get("on") == day.isoformat() or time is None or now < time.begins:
            return
        lamps = [lamp for lamp in self.options["on"] if self._is_due(time, lamp, now)]
        if not lamps and now >= time.ends:
            return
        if (lamps := self._ready(lamps, now)) is not None:
            done["on"] = day.isoformat()
            self._switch(lamps, "evening")

    def _ready(self, lamps: list[str], now: datetime) -> list[str] | None:
        """Those of them that are off. None: it can't be said yet."""
        states = {lamp: self.things.state(lamp) for lamp in lamps}
        if not all(states.values()) and self._settling(now):
            return None
        if states and not any(states.values()):
            return None  # it has not been on yet, so it still can
        automatic = self.tars.automatic
        return [
            lamp
            for lamp, state in states.items()
            # coming home: what "Looks lived in" had on is just going off
            if state and (state.state == STATE_OFF or (automatic.why(lamp) or {}).get("reason") == "simulation")
        ]

    @callback
    def _night(self, now: datetime, day: date, over: list[str], done: Json) -> None:
        if done["off"] != day.isoformat():
            done |= {"off": day.isoformat(), "ended": [], "waiting": []}
        new = [lamp for lamp in over if lamp not in done["ended"]]
        done["ended"], done["waiting"] = [*done["ended"], *new], [*done["waiting"], *new]
        if self.away:
            done["waiting"] = []  # leaving sees to the light, and whoever comes home keeps theirs
            return
        if self.tars.mode.is_on("party"):
            return
        ends = self._ends(day)
        # taken out of the list in the meantime, or asked for until later
        waiting = [lamp for lamp in done["waiting"] if lamp in ends and ends[lamp] <= now]
        done["waiting"], lamps = self._may_go_off(waiting, now)
        if lamps:
            self.do(self.tars.automatic.async_switch(lamps, False, "night", {"transition": FADE_OFF}))

    # ------------------------------------------------------------------ everything off, at a time of its own

    @callback
    def _round(self, now: datetime, day: date, done: Json) -> None:
        """Once a night, also where somebody has set the light by hand. Where somebody still is, it waits for them."""
        if "offAt" not in self.options:
            done.pop("round", None)
            self.forget("round")
            return
        begun = now >= self._off_at(day)
        if "round" not in done:
            # chosen just now: if it is later than that already, this night is over for TARS
            done["round"] = {"day": (day if begun else day - DAY).isoformat(), "lamps": []}
        if begun and done["round"]["day"] != day.isoformat():
            done["round"] = {"day": day.isoformat(), "lamps": list(self.options["off"])}
        waiting: list[str] = done["round"]["lamps"] if begun else []
        if self.away or not waiting:
            done["round"]["lamps"] = []
            self.forget("round")
            return
        if self.tars.mode.is_on("party"):
            return
        # somebody wants these on for longer tonight
        longer = [lamp for lamp in waiting if self._last(day, lamp) > now]
        due = [lamp for lamp in waiting if lamp in self.options["off"] and lamp not in longer]
        busy, self._dark = self._may_go_off(due, now, last=True)
        done["round"]["lamps"] = [*longer, *busy]
        if busy and not self.waits("round"):
            self.after("round", LOOK, self.async_review)

    def _last(self, day: date, lamp: str) -> datetime:
        """When this lamp goes off on the last look around."""
        at, time = self._off_at(day), self._evening_of(day)
        asked = self._chosen(time).get(lamp) if time else None
        return max(at, dt_util.utc_from_timestamp(asked)) if asked else at

    def _still_up(self, room: str, now: datetime) -> bool:
        """Whether somebody is there, or has only just left."""
        states = [self.things.state(sensor) for sensor in self.things.sensors(room, "motion", "presence")]
        behind = cast("Motion", self.tars.features["motion"]).behind(room)
        return any(state and (state.state == STATE_ON or now - state.last_changed < behind) for state in states)

    @callback
    def _all_off(self, lamps: list[str]) -> None:
        for room in {self.things.room_of(lamp) for lamp in lamps}:
            if room:
                self.tars.hold.release_by_hand(room)
        self.do(self.tars.automatic.async_switch(lamps, False, "night", {"transition": FADE_OFF}, urgent=True))
        # the light takes a while to fade, and some lamps miss a message
        self.after("check", FADE_OFF + CHECK, partial(self._check, lamps))

    @callback
    def _check(self, lamps: list[str]) -> None:
        """Once more for those that have not heard it. Whoever has switched one on since keeps it."""
        missed = [
            lamp
            for lamp in lamps
            if (state := self.things.state(lamp))
            and state.state == STATE_ON
            and (why := self.tars.automatic.why(lamp))
            and not why["on"]
        ]
        if missed:
            self.do(self.tars.automatic.async_switch(missed, False, "night", {"transition": 0}, urgent=True))

    def _may_go_off(self, lamps: list[str], now: datetime, last: bool = False) -> tuple[list[str], list[str]]:
        """Those that have to wait, and those that are on and can go off now. `last`: see `_round`."""
        waiting: list[str] = []
        ready: list[str] = []
        for lamp in lamps:
            room = self.things.room_of(lamp)
            if room and self.tars.features["by_hand"].waits(f"look {room}"):
                # somebody is just using a lamp there: first see whether that holds the room
                waiting.append(lamp)
                self.after("look", SETTLE, self.async_review)
            elif room and self.tars.hold.is_held(room) and not (last and self.tars.hold.is_by_hand(room)):
                waiting.append(lamp)
            elif last and room and self._still_up(room, now):
                waiting.append(lamp)
            elif (state := self.things.state(lamp)) is None:
                if self._settling(now):
                    waiting.append(lamp)
            elif state.state == STATE_ON:
                ready.append(lamp)
        return waiting, ready

    # ------------------------------------------------------------------ in the morning

    @callback
    def _morning(self, now: datetime, today: date, done: Json) -> None:
        """`dawn`: the day it went on, and the lamps that are still on because of it."""
        dawn: Json = done.get("dawn") or {}
        time = self._morning_of(today)
        if self.away:
            dawn |= {"lamps": []} if dawn else {}
        elif dawn.get("on") != today.isoformat() and time and time.begins <= now < time.ends:
            due = [lamp for lamp in self._of("morning") if self._is_due(time, lamp, now)]
            if (lamps := self._ready(due, now)) is not None:
                dawn = {"on": today.isoformat(), "lamps": lamps}
                self._switch(lamps, "morning")
        elif dawn.get("lamps") and not self.tars.mode.is_on("party"):
            running = time is not None and time.begins <= now < time.ends and dawn["on"] == today.isoformat()
            going = [lamp for lamp in dawn["lamps"] if not (running and time and self._is_due(time, lamp, now))]
            # only what is still on because of it: who has touched a lamp keeps it
            mine = [lamp for lamp in going if self.tars.automatic.is_on_for(lamp, "morning")]
            waiting, lamps = self._may_go_off(mine, now)
            # Somebody has used another lamp there. That holds the room until the night, far too long for these.
            free = [lamp for lamp in waiting if self._is_held_by_hand(lamp)]
            waiting = [lamp for lamp in waiting if lamp not in free]
            dawn["lamps"] = [lamp for lamp in dawn["lamps"] if lamp not in going or lamp in waiting]
            for going, urgent in ((lamps, False), (free, True)):
                if going:
                    fade = {"transition": FADE_OFF}
                    self.do(self.tars.automatic.async_switch(going, False, "morning", fade, urgent=urgent))
        if dawn:
            done["dawn"] = dawn

    def _is_held_by_hand(self, lamp: str) -> bool:
        room = self.things.room_of(lamp)
        return room is not None and self.tars.hold.is_held(room) and self.tars.hold.is_by_hand(room)

    @callback
    def _dawn_goes_off(self, lamps: list[str]) -> None:
        """These are on after all, so they have to go off again."""
        saved: Json = deepcopy(self.memory.get(MEMORY) or {})
        if dawn := saved.get("dawn"):
            dawn["lamps"] = [*dict.fromkeys([*dawn["lamps"], *lamps])]
            self.memory.async_set(MEMORY, saved)


def _moment(day: date, minute: int) -> datetime:
    return dt_util.utc_from_timestamp(wall_time(day, minute))


def _name(part: Part, day: date) -> str:
    return f"{part} {day.isoformat()}"


def _local(moment: datetime) -> str:
    return dt_util.as_local(moment).isoformat(timespec="seconds")
