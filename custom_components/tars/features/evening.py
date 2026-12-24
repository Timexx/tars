"""Evening light: on when it gets dark or when the evening begins, off when the night begins."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any, Final

from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_STATE_CHANGED,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, callback
from homeassistant.util import dt as dt_util

from ..const import DAY_END, PHASES
from ..layers.day import EffectiveDay, effective_day, tars_date, wall_time
from ..takeover.decide import darkens, lights
from . import Feature, Finding, Json
from .by_hand import SETTLE

# the TARS days for which the light has gone on and off, and the lamps that still have to go off tonight
MEMORY: Final = "evening"
# seconds in which the evening comes and goes, slower than a switch: nobody has asked for it
FADE_ON: Final = 5
FADE_OFF: Final = 20
DAY: Final = timedelta(days=1)
# so long after a start, lamps that don't answer may just not have reported yet
SETTLING: Final = timedelta(minutes=5)


class Evening(Feature):
    """Each once a day. What has happened is remembered, so a restart neither repeats nor forgets it."""

    key = "evening"

    def begin(self) -> None:
        self._began = dt_util.utcnow()
        self._lamps: set[str] = set()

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

    def _is_lamp(self, lamp: str) -> bool:
        return (device := self.things.device(lamp)) is not None and device["lamp"]

    def wanted(self) -> set[str]:
        """The lamps that belong to this moment. Whoever comes home now gets them, so nobody has to switch them off."""
        if not self.active or self.away:
            return set()
        now = dt_util.utcnow()
        today = tars_date(now)
        at = self._on_at(today)
        return set(self.options["on"]) if at is not None and at <= now < self._night_at(today) else set()

    # ------------------------------------------------------------------ the times of a day

    def _day(self, day: date) -> EffectiveDay:
        assert self.store.settings is not None
        return effective_day(self.store.settings, self.tars.mode.is_on("holiday"), day)

    def _phase_at(self, day: date, phase: str) -> datetime:
        return dt_util.utc_from_timestamp(wall_time(day, self._day(day).plan[phase]))

    def _on_at(self, day: date) -> datetime | None:
        """At sunset or with the evening, whichever was chosen, and the other one where there is no such thing."""
        begins = None if "evening" in self._day(day).skip else self._phase_at(day, "evening")
        sunset = self.things.sunset(day)
        return (sunset or begins) if self.options["when"] == "dark" else (begins or sunset)

    def _night_at(self, day: date) -> datetime:
        """A day without a night ends at 03:00."""
        if "night" in self._day(day).skip:
            return dt_util.utc_from_timestamp(wall_time(day, DAY_END))
        return self._phase_at(day, "night")

    def _morning_at(self, day: date) -> datetime:
        """When the first phase of this day begins: the night before is over."""
        skip = self._day(day).skip
        return self._phase_at(day, next(phase for phase in PHASES if phase not in skip))

    # ------------------------------------------------------------------ what there is to do

    def _settling(self, now: datetime) -> bool:
        """Right after a start a lamp that does not answer may just not have reported yet. Look again when it has."""
        if now >= (settled := self._began + SETTLING):
            return False
        self.at("settled", settled, self.async_review)
        return True

    def async_review(self) -> None:
        if not self.active:
            for name in ("on", "off", "look", "settled"):
                self.forget(name)
            if self.memory.get(MEMORY):
                self.memory.async_set(MEMORY, {})
            return
        now = dt_util.utcnow()
        today = tars_date(now)
        self._lamps = {
            entity_id for lamp in (*self.options["on"], *self.options["off"]) if (entity_id := self.things.entity(lamp))
        }
        saved: Json = self.memory.get(MEMORY) or {}
        done = dict(saved)
        if "off" not in done:
            # just switched on. If it is night already, whoever sits in the light keeps it: this night is over for TARS.
            night = self._current_night(now, today)
            done |= {"off": night.isoformat() if night else "", "waiting": []}
        self._evening(now, today, done)
        self._night(now, today, done)
        if done != saved:
            self.memory.async_set(MEMORY, done)
        next_on = next(
            (at for day in (today, today + DAY) if (at := self._on_at(day)) and now < at < self._night_at(day)), None
        )
        self.at("on", next_on, self.async_review)
        self.at("off", next(at for day in (today, today + DAY) if (at := self._night_at(day)) > now), self.async_review)

    @callback
    def _evening(self, now: datetime, today: date, done: Json) -> None:
        if self.away:
            done.pop("on", None)  # coming back in the evening is like the beginning of it
            return
        at = self._on_at(today)
        if done.get("on") == today.isoformat() or at is None or not at <= now < self._night_at(today):
            return
        states = {lamp: self.things.state(lamp) for lamp in self.options["on"]}
        if not all(states.values()) and self._settling(now):
            return
        if not any(states.values()):
            return  # it has not been on yet, so it still can
        done["on"] = today.isoformat()
        automatic = self.tars.automatic
        lamps = [
            lamp
            for lamp, state in states.items()
            # coming home: what "Looks lived in" had on is just going off
            if state and (state.state == STATE_OFF or (automatic.why(lamp) or {}).get("reason") == "simulation")
        ]
        if lamps and (light := self.tars.day.light):
            data: dict[str, Any] = {
                "brightness_pct": light.level,
                "color_temp_kelvin": light.kelvin,
                "transition": FADE_ON,
            }
            self.do(self.tars.automatic.async_switch(lamps, True, "evening", data, follow=True))

    def _current_night(self, now: datetime, today: date) -> date | None:
        """The day whose night it is, None while it is not night."""
        return next(
            (day for day in (today, today - DAY) if self._night_at(day) <= now < self._morning_at(day + DAY)), None
        )

    @callback
    def _night(self, now: datetime, today: date, done: Json) -> None:
        if (night := self._current_night(now, today)) is None:
            return
        if done.get("off") != night.isoformat():
            done["off"], done["waiting"] = night.isoformat(), list(self.options["off"])
        if self.away:
            done["waiting"] = []  # leaving sees to the light, and whoever comes home keeps theirs
            return
        if self.tars.mode.is_on("party"):
            return
        waiting: list[str] = []
        lamps: list[str] = []
        for lamp in done.get("waiting", []):
            if lamp not in self.options["off"]:
                continue
            room = self.things.room_of(lamp)
            if room and self.tars.features["by_hand"].waits(f"look {room}"):
                # somebody is just using a lamp there: first see whether that holds the room
                waiting.append(lamp)
                self.after("look", SETTLE, self.async_review)
            elif room and self.tars.hold.is_held(room):
                waiting.append(lamp)
            elif (state := self.things.state(lamp)) is None:
                if self._settling(now):
                    waiting.append(lamp)
            elif state.state == STATE_ON:
                lamps.append(lamp)
        done["waiting"] = waiting
        if lamps:
            self.do(self.tars.automatic.async_switch(lamps, False, "night", {"transition": FADE_OFF}))
