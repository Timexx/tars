"""Light on motion: on when somebody comes into a dark room, off when it has been empty for a while.

A room can be different from the others, see "One room of its own" in docs/features.md.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from functools import partial
from typing import Any, Final, cast

from homeassistant.const import ATTR_ENTITY_ID, EVENT_STATE_CHANGED, STATE_OFF, STATE_ON
from homeassistant.core import Event, State, callback
from homeassistant.util import dt as dt_util

from ..const import DARK_LUX
from . import Feature, Finding, Json
from .by_hand import SETTLE, ByHand
from .choreo import Choreo
from .mood import GAP, Moods

MEMORY: Final = "motion"
SENSORS: Final = ("motion", "presence")
# light that is on for one of these is theirs
OTHERS: Final = ("evening", "morning", "wake", "simulation")
# whoever turns over in bed must not be dazzled
ASLEEP: Final = frozenset({"night", "early", "waking"})
# without a light sensor it is dark while the sun is not as high as this, in degrees
LOW_SUN: Final = 5
LUX_LASTS: Final = timedelta(hours=1)
# when no sensor of a room answers any more
SILENT: Final = timedelta(minutes=30)
# whoever switches light on in an empty room is on the way there
ON_THE_WAY: Final = timedelta(minutes=10)
# one scene follows the other, and for a moment nothing is on
ALONE: Final = timedelta(seconds=30)
# seconds for which the sun has to be enough until the light goes off, and then goes off in
SUNNY, SUN_FADE = 600, 5.0
# if it is dark again this soon after that, the light that went off was what made it bright
DECEIVED: Final = timedelta(minutes=2)
# a robot on its way is nobody who comes home
DRIVES: Final = frozenset({"cleaning", "returning"})


class Motion(Feature):
    """Its lamps are those of the chosen rooms, without the ones left out and the ones somebody else is in charge of."""

    key = "motion"

    def begin(self) -> None:
        # entity -> room
        self._sensors: dict[str, str] = {}
        self._lamps: dict[str, str] = {}
        # light sensors of rooms in which the sun can be enough
        self._suns: dict[str, str] = {}
        # room -> when the sun was enough, and rooms in which the light stays on for this visit all the same
        self._enough: dict[str, datetime] = {}
        self._deceived: set[str] = set()
        # room -> its minutes do not begin before this
        self._since: dict[str, datetime] = {}
        # room -> when somebody came last, and what counts for those nobody knows that of
        self._came: dict[str, datetime] = {}
        self._began = dt_util.utcnow()
        # lamps next door that chosen light stays on for -> those rooms, and room -> when the last of them went off
        self._next_door: dict[str, set[str]] = {}
        self._alone: dict[str, datetime] = {}
        # room -> whether it was held and which lamps were its own, to notice what comes back
        self._looked: dict[str, tuple[bool, set[str]]] = {}
        # room -> the last light value that counted, and until when it did
        self._lux: dict[str, tuple[float, datetime]] = {
            room: (value, until)
            for room, (value, saved) in (self.memory.get(MEMORY) or {}).items()
            if (until := dt_util.parse_datetime(saved))
        }

        self.moods = Moods(self)
        self.moods.load()

        @callback
        def sensors(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._sensors

        @callback
        def lamps(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._lamps

        @callback
        def suns(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._suns

        @callback
        def next_door(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._next_door

        self.stops += [
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._sensor_changed, event_filter=sensors),
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._lamp_changed, event_filter=lamps),
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._sun_changed, event_filter=suns),
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._next_door_changed, event_filter=next_door),
        ]

    async def async_stop(self) -> None:
        await super().async_stop()
        self._suns, self._enough, self._next_door = {}, {}, {}

    # ------------------------------------------------------------------ a room of its own

    def each(self, room: str) -> Json:
        """What is different in this room."""
        return self.options["each"].get(room, {})

    def behind(self, room: str) -> timedelta:
        """How long light stays on behind somebody."""
        after = self.each(room).get("after")
        return timedelta(minutes=self.options["minutes"]) if after is None else timedelta(seconds=after)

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
        rooms = self.rooms() if self.active else set()
        if self.away:
            rooms = {room for room in rooms if "away" in self.each(room)}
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
        self._suns = {
            entity_id: room
            for room in rooms
            if "bright" in self.each(room)
            for device, placed in self.things.devices.items()
            if placed["room"] == room and (entity_id := self.things.entity(device, "lux"))
        }
        self._next_door = {}
        for room in rooms:
            for lamp in self.things.lamps(other) if (other := self.each(room).get("back", {}).get("with")) else ():
                if entity_id := self.things.entity(lamp):
                    self._next_door.setdefault(entity_id, set()).add(room)
        self.moods.review([room for room in rooms if "back" in self.each(room)] if not self.away else ())
        for room in rooms:
            held, own = self._held(room), set(self._own_lamps(room))
            before = self._looked.get(room)
            # the minutes begin anew: at the first look, after a hold, and for a lamp that somebody else had
            if before is None or (before[0] and not held) or own - before[1]:
                self._since[room] = dt_util.utcnow()
            self._looked[room] = held, own
            self._plan(room)
            self._look_outside(room)

    def _held(self, room: str) -> bool:
        """While nobody is at home no hold counts."""
        return not self.away and self.tars.hold.is_held(room)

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
            left = self._left(room, old)
            if left is not None:  # another visit, and the sun may be enough anew
                self._enough.pop(room, None)
                self._deceived.discard(room)
                if dt_util.utcnow() - left >= GAP:
                    self._came[room] = dt_util.utcnow()
            self._arrived(room, left)
        self._plan(room)
        self._look_outside(room)

    def _left(self, room: str, before: State) -> datetime | None:
        """Since when nobody has been seen, when a sensor that was off until now sees somebody. None: somebody is there.
        """
        others = [
            state
            for entity_id, there in self._sensors.items()
            if there == room and entity_id != before.entity_id and (state := self.hass.states.get(entity_id))
        ]
        if any(state.state == STATE_ON for state in others):
            return None
        return max([before.last_changed, *(state.last_changed for state in others if state.state == STATE_OFF)])

    @callback
    def _lamp_changed(self, event: Event[Any]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        room = self._lamps.get(event.data[ATTR_ENTITY_ID])
        if room is None or old is None or new is None or old.state == new.state:
            return
        if old.state == STATE_OFF and new.state == STATE_ON:
            self._measured(room, before=old)  # the last moment without the light of this lamp
        self._plan(room)
        self._look_outside(room)

    @callback
    def _next_door_changed(self, event: Event[Any]) -> None:
        """Light that stays only while there is some next door ends with it."""
        for room in self._next_door.get(event.data[ATTR_ENTITY_ID], set()).copy():
            lit = any(self.hass.states.is_state(each, STATE_ON) for each, there in self._next_door.items() if room in there)
            if lit:
                self._alone.pop(room, None)
            else:
                self._alone.setdefault(room, dt_util.utcnow())
            self._plan(room)

    def _just_used(self, room: str) -> bool:
        """Somebody has used a lamp here and "by hand" has not made up its mind yet."""
        return self.tars.features["by_hand"].waits(f"look {room}")

    # ------------------------------------------------------------------ on

    @callback
    def _arrived(self, room: str, left: datetime | None) -> None:
        # a room that rests gets its night light from features/guests.py
        if self.tars.automatic.resting(room) or self._asleep(room) or self._just_used(room):
            return
        if self.away and self._robot_drives():
            return
        by_hand = "back" in self.each(room) and not self.away and self.tars.hold.is_by_hand(room)
        if self.moods.waits(room) or (by_hand and self._is_dark(room)):
            if self.moods.arrive(room, self._own_lamps(room), left):
                return
        if self._held(room):
            return
        self._choreo.again(room)
        lamps, choreo = self._own_lamps(room), self._choreo
        # a lamp that a light moment is just switching off counts as dark already
        if any(self._is_on(lamp) and not choreo.going_out(lamp) for lamp in lamps) or not self._is_dark(room):
            return
        if choreo.coming_on(room):
            return  # its first lamp may still be to come, and it must not begin anew with every step
        self.light_up(room, lamps)

    @callback
    def light_up(self, room: str, lamps: list[str]) -> None:
        """Light to see by."""
        # while nobody is at home there is no light of the day, and whoever comes home gets the normal one
        light = self._choreo.light() if self.away else self.tars.day.light
        # what the light moment of the room takes care of is left to it
        if light and (lamps := self._choreo.room(room, True, reason="motion", lamps=lamps)):
            data = {"brightness_pct": light.level, "color_temp_kelvin": light.kelvin}
            self.do(self.tars.automatic.async_switch(lamps, True, "motion", data, follow=True))

    def _robot_drives(self) -> bool:
        states = self.hass.states
        return any(state.state in DRIVES for entity in states.async_entity_ids("vacuum") if (state := states.get(entity)))

    def _asleep(self, room: str) -> bool:
        assert self.store.settings is not None
        features, options = self.store.settings["features"], self.store.settings["options"]
        bed = "bed" in (self.things.room(room) or {}).get("icon", "")
        woken = features["wake"] and options["wake"].get("room") == room
        return (bed or woken) and self.tars.day.phase in ASLEEP

    def _is_dark(self, room: str) -> bool:
        lux, each = self._measured(room), self.each(room)
        limit = each.get("lux", DARK_LUX)
        if lux is None and ("lux" in each or "back" in each):
            # with the light of a lamp in it, it can only be darker than that
            now = self._lux_now(room)
            if now is not None and now[1] < limit:
                return True
        if lux is None and (last := self._lux.get(room)) and dt_util.utcnow() - last[1] <= LUX_LASTS:
            lux = last[0]
        if lux is not None:
            return lux < limit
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
        if (found := self._lux_now(room, unlit)) is None:
            return None
        value = found[1]
        self._lux[room] = value, dt_util.utcnow()
        self.memory.async_set(MEMORY, {each: (lux, until.isoformat()) for each, (lux, until) in self._lux.items()})
        return value

    def _lux_now(self, room: str, after: datetime | None = None) -> tuple[datetime, float] | None:
        """The newest value of a light sensor, whatever light is in it, and when it came."""
        found: list[tuple[datetime, float]] = []
        for device, placed in self.things.devices.items():
            if placed["room"] != room or (state := self.things.state(device, "lux")) is None:
                continue
            if after is None or state.last_reported > after:
                try:
                    found.append((state.last_reported, float(state.state)))
                except ValueError:
                    continue
        return max(found, default=None)

    # ------------------------------------------------------------------ the sun is enough

    @callback
    def _sun_changed(self, event: Event[Any]) -> None:
        if (room := self._suns.get(event.data[ATTR_ENTITY_ID])) is None:
            return
        self._look_outside(room)
        if (since := self._enough.get(room)) is None or (now := self._lux_now(room)) is None:
            return
        # it went off in the middle of a visit, so it has to come on again in the middle of it, too
        if now[1] < self.each(room).get("lux", DARK_LUX) and self._somebody(room):
            if dt_util.utcnow() - since < DECEIVED:
                self._deceived.add(room)
            del self._enough[room]
            self._arrived(room, None)

    def _somebody(self, room: str) -> bool:
        return any(there == room and self.hass.states.is_state(entity, STATE_ON) for entity, there in self._sensors.items())

    def _for_nothing(self, room: str) -> list[str]:
        """The lamps that are on although the sun is enough. Only what TARS has switched on for somebody coming."""
        bright, now = self.each(room).get("bright"), self._lux_now(room)
        if bright is None or now is None or now[1] <= bright or room in self._deceived or self.things.sun() <= 0:
            return []
        if self._held(room) or self.moods.waits(room):
            return []
        automatic = self.tars.automatic
        return [
            lamp
            for lamp in self._own_lamps(room)
            if self._is_on(lamp) and automatic.is_on_for(lamp, "motion") and not automatic.by_person(lamp)
        ]

    @callback
    def _look_outside(self, room: str) -> None:
        if not self._for_nothing(room):
            self.forget(f"sun {room}")
        elif not self.waits(f"sun {room}"):
            self.after(f"sun {room}", SUNNY, partial(self._sun_is_enough, room))

    @callback
    def _sun_is_enough(self, room: str) -> None:
        if lamps := self._for_nothing(room):
            self._enough[room] = dt_util.utcnow()
            if lamps := self._choreo.room(room, False, reason="motion", lamps=lamps):
                self.do(self.tars.automatic.async_switch(lamps, False, "motion", {"transition": SUN_FADE}))

    # ------------------------------------------------------------------ off

    def _ends(self, room: str) -> bool:
        """Whether what somebody has set by hand here ends with the last one who leaves."""
        each = self.each(room)
        if not self.tars.hold.is_by_hand(room):
            return False
        if "back" not in each:
            return "empty" in each
        # Where light comes back it stays, for whoever walks through. Who was there for longer was busy there.
        # Whoever only switches off has chosen nothing that could stay: what TARS had on goes off as always.
        lit = [lamp for lamp in self.things.lamps(room) if (state := self.things.state(lamp)) and state.state == STATE_ON]
        if lit and all(self.tars.automatic.is_on_for(lamp, "motion") for lamp in lit):
            return True
        chosen, left = self._chosen_at(room), self._seen_until(room)
        begun = max(self._came.get(room, self._began), chosen)
        if left <= begun:  # only chosen from next door: for as long as somebody is there
            return self._alone.get(room, chosen) > chosen
        return not self.moods.worth_it(room, begun, left)

    def _chosen_at(self, room: str) -> datetime:
        """When somebody has chosen the light of this room."""
        return cast(ByHand, self.tars.features["by_hand"]).chosen_at.get(room, self._began)

    def _due(self, room: str) -> tuple[datetime, list[str]] | None:
        """When which lamps go off, as things are. None: not as long as they stay like this."""
        ends = not self.away and self._ends(room)
        if self._held(room) and not ends:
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
            if ends:
                return None  # nobody knows whether it is empty
            lamps = [lamp for lamp in lamps if self.tars.automatic.is_on_for(lamp, "motion")]
        if not lamps and not ends and not self.moods.waits(room):
            return None
        since = max([self._since[room], *(state.last_changed for state in answering or sensors)])
        if not answering:
            return since + SILENT, lamps
        # a lamp that somebody switches on in a room long empty gets its minutes too
        went_on = [state.last_changed for lamp in lamps if (state := self.things.state(lamp))]
        behind = self.behind(room)
        if ends and lamps and self._seen_until(room) < self._chosen_at(room):
            behind = max(behind, ON_THE_WAY)
        due = max([since, *went_on]) + behind
        if ends and (alone := self._alone.get(room)):
            # who has switched it on from next door is not on the way any more, but there and gone
            due = max(since + self.behind(room), alone + ALONE)
        return due, lamps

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
        elif not self.moods.leave(room, self._seen_until(room)):
            if not self.away:
                self.tars.hold.release_by_hand(room)
            if due[1] and (lamps := self._choreo.room(room, False, reason="motion", lamps=due[1])):
                self.do(self.tars.automatic.async_switch(lamps, False, "motion"))

    def _seen_until(self, room: str) -> datetime:
        """When somebody was there last."""
        states = (self.hass.states.get(entity) for entity, there in self._sensors.items() if there == room)
        seen = [state.last_changed for state in states if state and state.state == STATE_OFF]
        return max(seen, default=self._since[room])
