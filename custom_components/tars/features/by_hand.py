"""What you switch by hand stays: people come before everything TARS does by itself."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import EVENT_STATE_CHANGED, STATE_ON
from homeassistant.core import Event, State, callback
from homeassistant.util import dt as dt_util

from ..layers.automatic import alike
from . import Feature

if TYPE_CHECKING:
    from ..runtime import Tars

MEMORY: Final = "by_hand"
# seconds after the last change until TARS looks what has become of the room
SETTLE: Final = 2.0
# a room that was switched off by hand and left: when TARS is in charge again, with and without a sensor
EMPTY: Final = timedelta(minutes=30)
WITHOUT_SENSOR: Final = timedelta(minutes=60)


class ByHand(Feature):
    """Sees when somebody uses a lamp where TARS switches by itself, and holds the room."""

    key = "by_hand"
    always = True

    def __init__(self, tars: Tars) -> None:
        super().__init__(tars)
        # room -> whether somebody was seen in it when its light was chosen last, and when that was
        self.inside: dict[str, bool] = {}
        self.chosen_at: dict[str, datetime] = {}
        # room -> the first touch of those that hold it now
        self._begun: dict[str, datetime] = {}
        # a lamp may have power again before anything has begun
        tars.automatic.sensed = self._sensed

    def _sensed(self, room: str | None) -> bool:
        """Whether a room has a sensor for motion or presence, also if it does not answer right now."""
        return room is not None and bool(self.things.sensors(room, "motion", "presence"))

    def begin(self) -> None:
        # entity -> lamp and room
        self._lamps: dict[str, tuple[str, str]] = {}
        # room -> lamp entity -> how it was before somebody began
        self._before: dict[str, dict[str, State]] = {}
        # rooms that were left dark, since when
        self._dark: dict[str, datetime] = {
            room: since
            for room, saved in (self.memory.get(MEMORY) or {}).items()
            if (since := dt_util.parse_datetime(saved))
        }
        self._sensors: dict[str, str] = {}

        @callback
        def lamps(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self._lamps

        @callback
        def sensors(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self._sensors

        self.stops += [
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._lamp_changed, event_filter=lamps),
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._sensor_changed, event_filter=sensors),
        ]

    def async_review(self) -> None:
        rooms = self.tars.rooms() if self.chosen and not self.away else set()
        # nothing switches by itself in a room with a visit or a mode, so there is nothing to hold
        rooms = {room for room in rooms if not (self.tars.automatic.guest_room(room) or self.tars.hold.taken(room))}
        self._lamps = {
            entity_id: (lamp, room)
            for room in rooms
            for lamp in self.things.lamps(room)
            if (entity_id := self.things.entity(lamp))
        }
        for room in list(self._before):
            if room not in rooms:
                del self._before[room]
                self.forget(f"look {room}")
        # a hold that is over, or that somebody asked for in the meantime, is none of our business any more
        self._keep({room: since for room, since in self._dark.items() if self.tars.hold.is_by_hand(room)})
        self._sensors = {
            entity_id: room
            for room in self._dark
            for sensor in self.things.sensors(room, "motion", "presence")
            if (entity_id := self.things.entity(sensor))
        }
        for room in self._dark:
            self._wait_for_empty(room)

    @callback
    def _keep(self, dark: dict[str, datetime]) -> None:
        if dark == self._dark:
            return
        for room in self._dark.keys() - dark.keys():
            self.forget(f"empty {room}")
        self._dark = dark
        self.memory.async_set(MEMORY, {room: since.isoformat() for room, since in dark.items()})

    # ------------------------------------------------------------------ somebody uses a lamp

    @callback
    def _lamp_changed(self, event: Event[Any]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        lamp, room = self._lamps.get(event.data["entity_id"], ("", ""))
        # small steps count too: a dial tells of many, and only what they add up to is worth something
        if not room or old is None or new is None or self.tars.automatic.who(lamp, old, new) != "hand":
            return
        if new.state == old.state != STATE_ON:
            return
        if not self._before.get(room) and not self.tars.hold.is_by_hand(room):
            self._begun[room] = new.last_changed if new.state != old.state else new.last_updated
        self._before.setdefault(room, {}).setdefault(new.entity_id, old)
        self.after(f"look {room}", SETTLE, lambda: self._look(room))

    @callback
    def _look(self, room: str) -> None:
        """Two seconds later: has anything become different, and is the room lit or dark?"""
        before = self._before.pop(room, {})
        states = self.hass.states
        if all((now := states.get(entity_id)) is None or alike(old, now) for entity_id, old in before.items()):
            return
        lit = any(
            states.is_state(entity_id, STATE_ON) for entity_id, (_, there) in self._lamps.items() if there == room
        )
        self._take(room, lit)

    @callback
    def _take(self, room: str, lit: bool) -> None:
        states = [self.things.state(sensor) for sensor in self.things.sensors(room, "motion", "presence")]
        seen = [state for state in states if state]
        self.inside[room] = not seen or any(state.state == STATE_ON for state in seen)
        self.chosen_at[room] = dt_util.utcnow()
        dark = {other: since for other, since in self._dark.items() if other != room}
        if not lit:
            dark[room] = dt_util.utcnow()
        self.tars.hold.hold_by_hand(room)
        self._keep({other: since for other, since in dark.items() if self.tars.hold.is_by_hand(other)})
        self.async_review()

    @callback
    def used(self, room: str, lit: bool) -> None:
        """A person has used the room as a whole through TARS, such as with a light moment: the same as if they had
        switched one lamp after the other. `lit`: whether the room is meant to be lit now.
        """
        if not self.active or self.away or room not in self.tars.rooms() or self.tars.automatic.guest_room(room):
            return
        if self.tars.hold.taken(room):
            return
        self._before.pop(room, None)
        self.forget(f"look {room}")
        if not self.tars.hold.is_by_hand(room):
            self._begun[room] = dt_util.utcnow()
        self._take(room, lit)

    def spared(self, lamp: str) -> bool:
        """In a room that is held only because somebody has light on there: whether nobody has touched this lamp since
        that began. What is known from before a restart is not enough to say so."""
        room, state = self.things.room_of(lamp), self.things.state(lamp)
        if room is None or state is None or room in self._dark or not self.tars.hold.is_by_hand(room):
            return False
        if self.tars.automatic.left_by_tars(lamp):
            return True
        return (begun := self._begun.get(room)) is not None and state.last_changed < begun

    # ------------------------------------------------------------------ a dark room that everybody has left

    @callback
    def _sensor_changed(self, event: Event[Any]) -> None:
        if room := self._sensors.get(event.data["entity_id"]):
            self._wait_for_empty(room)

    @callback
    def _wait_for_empty(self, room: str) -> None:
        if (since := self._dark.get(room)) is None:
            return
        sensors = self.things.sensors(room, "motion", "presence")
        states = [state for sensor in sensors if (state := self.things.state(sensor))]
        # one that sees somebody, or only sensors that say nothing right now: nobody knows that the room is empty
        if any(state.state == STATE_ON for state in states) or (sensors and not states):
            self.forget(f"empty {room}")
            return
        end = since + WITHOUT_SENSOR
        if states:
            end = max(since, *(state.last_changed for state in states)) + EMPTY
        self.at(f"empty {room}", end, lambda: self._left(room))

    @callback
    def _left(self, room: str) -> None:
        self._keep({other: since for other, since in self._dark.items() if other != room})
        self.tars.hold.release_by_hand(room)
