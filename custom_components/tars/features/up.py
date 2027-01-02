"""Somebody is up: whoever stays in the bathroom early in the morning does not go back to bed. So the day begins, and no
room is as dark as at night any more. "Up before the plan" in docs/features.md describes it."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, time, timedelta
from typing import Any, Final

from homeassistant.const import ATTR_ENTITY_ID, EVENT_STATE_CHANGED, STATE_OFF, STATE_ON
from homeassistant.core import Event, callback
from homeassistant.util import dt as dt_util

from . import Feature

# who stays this long is up, and a sensor that sees nobody for less than this has only missed them
STAYS: Final = timedelta(minutes=2)
GAP: Final = timedelta(seconds=45)


class Up(Feature):
    key = "up"
    always = True

    def begin(self) -> None:
        # sensor -> its room, and room -> since when somebody is there, and when they were seen last
        self._sensors: dict[str, str] = {}
        self._since: dict[str, datetime] = {}
        self._gone: dict[str, datetime] = {}

        @callback
        def sensors(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._sensors

        self.stops += [
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._changed, event_filter=sensors),
            # the phase has changed, so there may be something to look at again
            self.tars.day.async_listen(self.async_review),
        ]

    @callback
    def async_review(self) -> None:
        settings = self.store.settings
        chosen = settings["house"].get("up") if settings and self.active and not self.away else None
        rooms = [
            room
            for room in (chosen["rooms"] if chosen else ())
            # a guest who gets up early does not wake everybody else
            if not self.tars.automatic.guest_room(room)
        ]
        self._sensors = {
            entity_id: room
            for room in rooms
            for sensor in self.things.sensors(room, "motion", "presence")
            if (entity_id := self.things.entity(sensor))
        }
        for room in self._since.keys() - set(rooms):
            del self._since[room]
        for entity_id, room in self._sensors.items():
            if (state := self.hass.states.get(entity_id)) and state.state == STATE_ON:
                self._since.setdefault(room, state.last_changed)
        self._look()

    @callback
    def _changed(self, event: Event[Any]) -> None:
        new, now = event.data["new_state"], dt_util.utcnow()
        if (room := self._sensors.get(event.data[ATTR_ENTITY_ID])) is None:
            return
        if new is not None and new.state == STATE_ON:
            if (gone := self._gone.pop(room, None)) is not None and now - gone > GAP:
                self._since.pop(room, None)
            self._since.setdefault(room, now)
        elif not self._is_there(room):
            self._gone.setdefault(room, now)
            if new is None or new.state != STATE_OFF:
                self._since.pop(room, None)  # nobody knows
        self._look()

    def _is_there(self, room: str) -> bool:
        return any(there == room and self.hass.states.is_state(entity, STATE_ON) for entity, there in self._sensors.items())

    @callback
    def _look(self) -> None:
        """Begin the day, or look again when it could be time."""
        self.forget("look")
        there = [since for room, since in self._since.items() if self._is_there(room)]
        if not there or not self.tars.day.may_turn("up"):
            return
        assert self.store.settings is not None
        minute: int = self.store.settings["house"]["up"]["from"]
        now = dt_util.now()
        begins = datetime.combine(now.date(), time(minute // 60, minute % 60), now.tzinfo)
        at = max(begins, min(there) + STAYS)
        if now >= at:
            # one of them is: whoever still sleeps is woken as planned
            self.tars.day.turn("up", everybody=False)
        elif now.date() == dt_util.as_local(at).date():
            self.at("look", at, self._look)
