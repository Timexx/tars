"""Holds that last for as long as something is on: `tars.hold` with `while`, such as while the television plays."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_point_in_utc_time, async_track_state_change_event
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from ..store import Memory
    from .hold import HoldLayer

# what people call the reason of a hold, and the entity behind it, if there is one
type Kept = tuple[str, str | None]

MEMORY: Final = "hold_while"
OFF: Final = frozenset({"off", "idle", "standby", "closed", "not_home", "docked", "disarmed", "false", "0"})
GONE: Final = frozenset({STATE_UNAVAILABLE, STATE_UNKNOWN})
# many devices can't be reached once they are off. But a short gap in the network ends nothing.
GAP: Final = timedelta(minutes=1)
# after a restart everything needs a while until it is there
START: Final = timedelta(minutes=5)


def is_on(state: State | None) -> bool:
    return state is not None and state.state not in OFF and state.state not in GONE


class Whiles:
    """Which rooms are held for which entity. Survives a restart."""

    def __init__(self, hass: HomeAssistant, memory: Memory, hold: HoldLayer) -> None:
        self._hass, self._memory, self._hold = hass, memory, hold
        self._rooms: dict[str, list[str]] = {}
        # until when something that is gone may come back
        self._gone: dict[str, datetime] = {}
        self._stop: CALLBACK_TYPE | None = None
        self._timer: CALLBACK_TYPE | None = None

    @callback
    def start(self) -> None:
        self._rooms = self._memory.get(MEMORY) or {}
        now = dt_util.utcnow()
        self._gone = {entity: now + START for entity in self._rooms if self._is_gone(entity)}
        self._look()

    @callback
    def stop(self) -> None:
        for stop in (self._stop, self._timer):
            if stop:
                stop()
        self._stop = self._timer = None

    @callback
    def hold(self, rooms: Collection[str], entity_id: str) -> bool:
        """False: it is not on, so there is nothing to wait for."""
        if not is_on(self._hass.states.get(entity_id)):
            return False
        self._take(self._rooms | {entity_id: list(dict.fromkeys([*self._rooms.get(entity_id, ()), *rooms]))})
        return True

    @callback
    def forget(self, rooms: Collection[str] | None) -> None:
        """A person has ended it, in these rooms or in all of them."""
        left = {
            entity: [room for room in held if rooms is not None and room not in rooms]
            for entity, held in self._rooms.items()
        }
        self._take({entity: held for entity, held in left.items() if held})

    def _is_gone(self, entity_id: str) -> bool:
        state = self._hass.states.get(entity_id)
        return state is None or state.state in GONE

    @callback
    def _take(self, rooms: dict[str, list[str]]) -> None:
        if rooms != self._rooms:
            self._rooms = rooms
            self._memory.async_set(MEMORY, rooms)
        self._look()

    @callback
    def _changed(self, _: Event[EventStateChangedData]) -> None:
        self._look()

    @callback
    def _due(self, _: datetime) -> None:
        self._timer = None
        self._look()

    @callback
    def _look(self) -> None:
        """Who is still on? Everything else ends."""
        self.stop()
        now = dt_util.utcnow()
        self._gone = {
            entity: self._gone.get(entity, now + GAP) for entity in self._rooms if self._is_gone(entity)
        }
        over = {
            entity
            for entity in self._rooms
            if (self._gone[entity] <= now if entity in self._gone else not is_on(self._hass.states.get(entity)))
        }
        if over:
            self._rooms = {entity: held for entity, held in self._rooms.items() if entity not in over}
            self._memory.async_set(MEMORY, self._rooms)
        kept: dict[str, Any] = {}
        for entity, held in self._rooms.items():
            state = self._hass.states.get(entity)
            for room in held:
                kept.setdefault(room, (state.name if state else entity, entity))
        self._hold.keep("whiles", kept)
        if self._rooms:
            self._stop = async_track_state_change_event(self._hass, list(self._rooms), self._changed)
            if waiting := [end for entity, end in self._gone.items() if entity in self._rooms]:
                self._timer = async_track_point_in_utc_time(self._hass, self._due, min(waiting))
