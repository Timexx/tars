"""Light on motion: on when somebody comes into a dark room, off when it has been empty for a while."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from functools import partial
from typing import Any, Final, cast

from homeassistant.const import ATTR_ENTITY_ID, EVENT_STATE_CHANGED, STATE_OFF, STATE_ON
from homeassistant.core import Event, State, callback
from homeassistant.util import dt as dt_util

from . import Feature, Finding
from .by_hand import SETTLE
from .choreo import Choreo

MEMORY: Final = "motion"
SENSORS: Final = ("motion", "presence")
# light that is on for one of these is theirs
OTHERS: Final = ("evening", "morning", "wake", "simulation")
# whoever turns over in bed must not be dazzled
ASLEEP: Final = frozenset({"night", "early", "waking"})
# darker than this is dark: what a light sensor says, or how high the sun is in degrees
DARK_LUX: Final = 40
LOW_SUN: Final = 5
LUX_LASTS: Final = timedelta(hours=1)
# when no sensor of a room answers any more
SILENT: Final = timedelta(minutes=30)


class Motion(Feature):
    """Its lamps are those of the chosen rooms, without the ones left out and the ones somebody else is in charge of."""

    key = "motion"

    def begin(self) -> None:
        # entity -> room
        self._sensors: dict[str, str] = {}
        self._lamps: dict[str, str] = {}
        # room -> its minutes do not begin before this
        self._since: dict[str, datetime] = {}
        # room -> whether it was held and which lamps were its own, to notice what comes back
        self._looked: dict[str, tuple[bool, set[str]]] = {}
        # room -> the last light value that counted, and until when it did
        self._lux: dict[str, tuple[float, datetime]] = {
            room: (value, until)
            for room, (value, saved) in (self.memory.get(MEMORY) or {}).items()
            if (until := dt_util.parse_datetime(saved))
        }

        @callback
        def sensors(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._sensors

        @callback
        def lamps(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._lamps

        self.stops += [
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._sensor_changed, event_filter=sensors),
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._lamp_changed, event_filter=lamps),
        ]

    # ------------------------------------------------------------------ which lamps

    def rooms(self) -> set[str]:
        if self.store.settings is None:
            return set()
        return {
            room
            for room in self.options["rooms"]
            if self.things.room(room) and self.things.sensors(room, *SENSORS) and self.chosen_lamps(room)
        }

    def serves(self, finding: Finding) -> bool:
        """Not asking who has the lamps now: at this moment they are still in the hands of what is to be replaced."""
        if not self.active or not finding["lamps"]:
            return False
        rooms = self.rooms()
        for lamp in finding["lamps"]:
            room = self.things.room_of(lamp)
            if room not in rooms or lamp not in self.chosen_lamps(room):
                return False
            if not any(self.things.state(sensor) for sensor in self.things.sensors(room, *SENSORS)):
                return False
        return True

    def chosen_lamps(self, room: str) -> list[str]:
        """By the settings."""
        return [lamp for lamp in self.things.lamps(room) if lamp not in self.options["without"]]

    def _own_lamps(self, room: str) -> list[str]:
        """Right now."""
        automatic = self.tars.automatic
        if self.tars.hold.taken(room):
            return []  # so that its minutes begin anew once the mode is over
        return [
            lamp
            for lamp in self.chosen_lamps(room)
            if lamp not in automatic.kept and not automatic.is_on_for(lamp, *OTHERS)
        ]

    def _is_on(self, lamp: str) -> bool:
        return (state := self.things.state(lamp)) is not None and state.state == STATE_ON

    @property
    def _choreo(self) -> Choreo:
        return cast(Choreo, self.tars.features["choreo"])

    # ------------------------------------------------------------------ what there is to do

    def async_review(self) -> None:
        rooms = self.rooms() if self.active and not self.away else set()
        for room in self._looked.keys() - rooms:
            self.forget(f"off {room}")
            del self._looked[room], self._since[room]
        self._sensors = {
            entity_id: room
            for room in rooms
            for sensor in self.things.sensors(room, *SENSORS)
            if (entity_id := self.things.entity(sensor))
        }
        self._lamps = {
            entity_id: room
            for room in rooms
            for lamp in self.things.lamps(room)
            if (entity_id := self.things.entity(lamp))
        }
        for room in rooms:
            held, own = self.tars.hold.is_held(room), set(self._own_lamps(room))
            before = self._looked.get(room)
            # the minutes begin anew: at the first look, after a hold, and for a lamp that somebody else had
            if before is None or (before[0] and not held) or own - before[1]:
                self._since[room] = dt_util.utcnow()
            self._looked[room] = held, own
            self._plan(room)

    @callback
    def _sensor_changed(self, event: Event[Any]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if (room := self._sensors.get(event.data[ATTR_ENTITY_ID])) is None:
            return
        if old is not None and old.state == STATE_ON and (new is None or new.state != STATE_ON):
            # also when it goes silent: until now somebody was there
            self._since[room] = dt_util.utcnow()
        # only this is somebody coming. From unavailable or unknown to on is not.
        if old is not None and old.state == STATE_OFF and new is not None and new.state == STATE_ON:
            self._arrived(room)
        self._plan(room)

    @callback
    def _lamp_changed(self, event: Event[Any]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        room = self._lamps.get(event.data[ATTR_ENTITY_ID])
        if room is None or old is None or new is None or old.state == new.state:
            return
        if old.state == STATE_OFF and new.state == STATE_ON:
            self._measured(room, before=old)  # the last moment without the light of this lamp
        self._plan(room)

    def _just_used(self, room: str) -> bool:
        """Somebody has used a lamp here and "by hand" has not made up its mind yet."""
        return self.tars.features["by_hand"].waits(f"look {room}")

    # ------------------------------------------------------------------ on

    @callback
    def _arrived(self, room: str) -> None:
        # a room that rests gets its night light from features/guests.py
        if self.tars.automatic.resting(room):
            return
        if self.tars.hold.is_held(room) or self._asleep(room) or self._just_used(room):
            return
        lamps, choreo = self._own_lamps(room), self._choreo
        # a lamp that a light moment is just switching off counts as dark already
        if any(self._is_on(lamp) and not choreo.going_out(lamp) for lamp in lamps) or not self._is_dark(room):
            return
        if choreo.coming_on(room):
            return  # its first lamp may still be to come, and it must not begin anew with every step
        light = self.tars.day.light
        # what the light moment of the room takes care of is left to it
        if light and (lamps := choreo.room(room, True, reason="motion", lamps=lamps)):
            data = {"brightness_pct": light.level, "color_temp_kelvin": light.kelvin}
            self.do(self.tars.automatic.async_switch(lamps, True, "motion", data, follow=True))

    def _asleep(self, room: str) -> bool:
        assert self.store.settings is not None
        features, options = self.store.settings["features"], self.store.settings["options"]
        bed = "bed" in (self.things.room(room) or {}).get("icon", "")
        woken = features["wake"] and options["wake"].get("room") == room
        return (bed or woken) and self.tars.day.phase in ASLEEP

    def _is_dark(self, room: str) -> bool:
        lux = self._measured(room)
        if lux is None and (last := self._lux.get(room)) and dt_util.utcnow() - last[1] <= LUX_LASTS:
            lux = last[0]
        if lux is not None:
            return lux < DARK_LUX
        return room in self.options["dark"] or self.things.sun() < LOW_SUN

    @callback
    def _measured(self, room: str, before: State | None = None) -> float | None:
        """What a light sensor says without any light of the room in it, remembered. None if nothing counts.

        `before`: how the lamp that has just gone on was until now.
        """
        lamps = [
            before if before and before.entity_id == entity_id else self.hass.states.get(entity_id)
            for entity_id, there in self._lamps.items()
            if there == room
        ]
        if any(lamp and lamp.state == STATE_ON for lamp in lamps):
            return None
        unlit = max((lamp.last_changed for lamp in lamps if lamp), default=None)
        found: list[tuple[datetime, float]] = []
        for device, placed in self.things.devices.items():
            if placed["room"] != room or (state := self.things.state(device, "lux")) is None:
                continue
            if unlit is None or state.last_reported > unlit:
                try:
                    found.append((state.last_reported, float(state.state)))
                except ValueError:
                    continue
        if not found:
            return None
        value = max(found)[1]
        self._lux[room] = value, dt_util.utcnow()
        self.memory.async_set(MEMORY, {each: (lux, until.isoformat()) for each, (lux, until) in self._lux.items()})
        return value

    # ------------------------------------------------------------------ off

    def _due(self, room: str) -> tuple[datetime, list[str]] | None:
        """When which lamps go off, as things are. None: not as long as they stay like this."""
        if self.tars.hold.is_held(room):
            return None
        sensors = [
            state
            for entity_id, there in self._sensors.items()
            if there == room and (state := self.hass.states.get(entity_id))
        ]
        answering = [state for state in sensors if state.state in (STATE_ON, STATE_OFF)]
        if any(state.state == STATE_ON for state in answering):
            return None
        choreo = self._choreo
        lamps = [lamp for lamp in self._own_lamps(room) if self._is_on(lamp) and not choreo.going_out(lamp)]
        if not answering:
            lamps = [lamp for lamp in lamps if self.tars.automatic.is_on_for(lamp, "motion")]
        if not lamps:
            return None
        since = max([self._since[room], *(state.last_changed for state in answering or sensors)])
        if not answering:
            return since + SILENT, lamps
        # a lamp that somebody switches on in a room long empty gets its minutes too
        went_on = [state.last_changed for lamp in lamps if (state := self.things.state(lamp))]
        return max(since, *went_on) + timedelta(minutes=self.options["minutes"]), lamps

    @callback
    def _plan(self, room: str) -> None:
        if room not in self._since:
            return
        if due := self._due(room):
            self.at(f"off {room}", due[0], partial(self._leave, room))
        else:
            self.forget(f"off {room}")

    @callback
    def _leave(self, room: str) -> None:
        if (due := self._due(room)) is None:
            return
        if due[0] > dt_util.utcnow():
            self._plan(room)
        elif self._just_used(room):
            self.after(f"off {room}", SETTLE, partial(self._leave, room))
        elif lamps := self._choreo.room(room, False, reason="motion", lamps=due[1]):
            self.do(self.tars.automatic.async_switch(lamps, False, "motion"))
