"""Where blinds are while they move, and how long they take.

Some report their goal as soon as they set off, and then say "opening" while they close. So TARS reckons itself: from
where, to where, and how long the whole way takes, which it learns from journeys nobody has interrupted. What moves
without an action in Home Assistant, such as at the wall, is taken as told.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from statistics import median
from typing import Any, Final

from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_CALL_SERVICE,
    EVENT_STATE_CHANGED,
    STATE_CLOSING,
    STATE_OPENING,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.target import TargetSelection, async_extract_referenced_entity_ids

from .features.things import Things
from .store import Memory

type Json = dict[str, Any]

COVER: Final = "cover"
# device -> seconds for the whole way, the last few of them
MEMORY: Final = "blinds"
KEPT: Final = 3
# as long as nothing is known
USUAL: Final = 20.0
SHORTEST: Final = 5.0
LONGEST: Final = 180.0
# seconds until the motor turns
LATE: Final = 0.6
# so long after its end, and after a stop, a blind may still say something else
SETTLE: Final = 4.0
# share of the way, in percent, from which on it says something about the whole, how near is there, and how near is where
# it was stopped
TELLING: Final = 25
NEAR: Final = 2
ABOUT: Final = 12
MOVING: Final = (STATE_OPENING, STATE_CLOSING)
GOALS: Final = {"open_cover": 0, "close_cover": 100}


@dataclass(slots=True)
class _Journey:
    """On its way, all of it in percent closed."""

    start: float
    goal: float
    at: float
    seconds: float
    """For the whole way."""
    stopped: bool = False

    def end(self) -> float:
        return self.at + LATE + abs(self.goal - self.start) / 100 * self.seconds

    def place(self, now: float) -> float:
        way = self.end() - self.at - LATE
        part = min(1.0, max(0.0, (now - self.at - LATE) / way)) if way > 0 else 1.0
        return self.start + (self.goal - self.start) * part


class Blinds:
    def __init__(self, hass: HomeAssistant, things: Things, memory: Memory) -> None:
        self._hass, self._things, self._memory = hass, things, memory
        self._journeys: dict[str, _Journey] = {}
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._stops: list[CALLBACK_TYPE] = []
        self._listeners: dict[Callable[[], None], None] = {}

    # ------------------------------------------------------------------ what it says

    def journey(self, device: str) -> Json | None:
        """`from` and `to` in percent closed, `seconds` for the whole way, `passed` since it set off."""
        if (run := self._journeys.get(device)) is None:
            return None
        passed = round(max(0.0, self._hass.loop.time() - run.at), 1)
        return {"from": round(run.start), "to": round(run.goal), "seconds": run.seconds, "passed": passed} | (
            {"stopped": True} if run.stopped else {}
        )

    def seconds(self, device: str) -> float | None:
        """How long the whole way takes. None as long as nobody knows."""
        known = (self._memory.get(MEMORY) or {}).get(device)
        return round(median(known), 1) if known else None

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners[listener] = None

        def stop() -> None:
            self._listeners.pop(listener, None)

        return stop

    @callback
    def _tell(self) -> None:
        for listener in list(self._listeners):
            listener()

    # ------------------------------------------------------------------ start and stop

    async def async_start(self) -> None:
        bus = self._hass.bus
        self._stops = [
            bus.async_listen(EVENT_CALL_SERVICE, self._called, event_filter=_is_about_covers),
            bus.async_listen(EVENT_STATE_CHANGED, self._changed, event_filter=self._is_on_its_way),
        ]

    async def async_stop(self) -> None:
        while self._stops:
            self._stops.pop()()
        for stop in self._timers.values():
            stop()
        self._timers.clear()
        self._journeys.clear()

    # ------------------------------------------------------------------ setting off

    def _device(self, entity_id: str) -> str | None:
        return next(
            (
                device
                for device, found in self._things.devices.items()
                if found["kind"] == COVER and found["entities"]["main"] == entity_id
            ),
            None,
        )

    @callback
    def _called(self, event: Event[Any]) -> None:
        service, data = event.data["service"], event.data.get("service_data") or {}
        if service == "set_cover_position":
            position = data.get("position")
            if isinstance(position, bool) or not isinstance(position, int | float) or not 0 <= position <= 100:
                return
            goal: float | None = 100 - position
        elif service == "stop_cover":
            goal = None
        elif service in GOALS:
            goal = GOALS[service]
        else:
            return  # where "toggle" goes only the blind knows
        try:
            selected = async_extract_referenced_entity_ids(self._hass, TargetSelection(data))
        except (KeyError, TypeError, ValueError):  # whatever somebody has sent, it is not for TARS to complain
            return
        for entity_id in selected.referenced | selected.indirectly_referenced:
            if entity_id.startswith(f"{COVER}.") and (device := self._device(entity_id)):
                self._sets_off(device, entity_id, goal)

    @callback
    def _sets_off(self, device: str, entity_id: str, goal: float | None) -> None:
        now, run = self._hass.loop.time(), self._journeys.get(device)
        if (told := _closed(self._hass.states.get(entity_id))) is None:
            return
        here = told if run is None else run.place(now)
        if goal is None:
            if run is None or run.stopped:
                return
            self._journeys[device] = _Journey(here, here, now, run.seconds, stopped=True)
            self._wait(device, SETTLE)
        elif abs(goal - here) < 1:
            self._over(device)
            return
        else:
            self._journeys[device] = new = _Journey(here, goal, now, self.seconds(device) or USUAL)
            self._wait(device, new.end() - now + SETTLE)
        self._tell()

    # ------------------------------------------------------------------ arriving

    @callback
    def _is_on_its_way(self, data: Mapping[str, Any]) -> bool:
        return bool(self._journeys) and data[ATTR_ENTITY_ID].startswith(f"{COVER}.")

    @callback
    def _changed(self, event: Event[Any]) -> None:
        device, state = self._device(event.data[ATTR_ENTITY_ID]), event.data["new_state"]
        if device is None or (run := self._journeys.get(device)) is None:
            return
        closed = _closed(state)
        if closed is None:
            self._over(device)
            return
        if state.state in MOVING or abs(closed - run.goal) > (ABOUT if run.stopped else NEAR):
            return
        if run.stopped:
            self._over(device)
            return
        passed = self._hass.loop.time() - run.at - LATE
        if passed <= 1:
            return  # it says where it is going, and will not say when it is there
        way = abs(run.goal - run.start)
        if way >= TELLING and SHORTEST <= (whole := passed / way * 100) <= LONGEST:
            known = self._memory.get(MEMORY) or {}
            there = {each for each, found in self._things.devices.items() if found["kind"] == COVER}
            kept = {each: list(times) for each, times in known.items() if each in there}
            kept[device] = [*kept.get(device, []), round(whole, 1)][-KEPT:]
            self._memory.async_set(MEMORY, kept)
        self._over(device)

    @callback
    def _wait(self, device: str, seconds: float) -> None:
        if stop := self._timers.pop(device, None):
            stop()

        @callback
        def due(_: datetime) -> None:
            self._timers.pop(device, None)
            run, state = self._journeys.get(device), self._state(device)
            # slower than expected: as long as it moves, only TARS knows which way
            if run and not run.stopped and state and state.state in MOVING:
                left = run.at + LATE + LONGEST - self._hass.loop.time()
                if left > 0:
                    self._wait(device, min(left, SETTLE))
                    return
            self._over(device)

        self._timers[device] = async_call_later(self._hass, seconds, due)

    def _state(self, device: str) -> State | None:
        entity_id = self._things.entity(device)
        return self._hass.states.get(entity_id) if entity_id else None

    @callback
    def _over(self, device: str) -> None:
        if stop := self._timers.pop(device, None):
            stop()
        if self._journeys.pop(device, None):
            self._tell()


def _closed(state: State | None) -> float | None:
    """What it says itself, in percent closed. None if it does not know, or can't be reached."""
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    position = state.attributes.get("current_position")
    return None if isinstance(position, bool) or not isinstance(position, int | float) else 100 - position


@callback
def _is_about_covers(data: Mapping[str, Any]) -> bool:
    return data["domain"] == COVER
