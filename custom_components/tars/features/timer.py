"""Switch-off timer: a device goes off after the time somebody chose, see docs/features.md."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import Event, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from ..const import EVENT_TIMER
from ..layers.automatic import ENDABLE, NOTHING, lamp_entity
from . import Feature, Json

if TYPE_CHECKING:
    from ..runtime import Tars

MEMORY: Final = "timer"
# seconds until the next try, and how long TARS keeps trying before it says so
AGAIN: Final = 30
PATIENCE: Final = timedelta(minutes=10)
# English and German, docs/voice.md applies
FAILED: Final = ("{name} did not switch off.", "{name} ist nicht ausgegangen.")


@dataclass(slots=True)
class _End:
    at: datetime
    # whether the device has been on since the time was chosen: only then does going off end the timer
    seen_on: bool


class Timer(Feature):
    """The person asked for it, so neither a hold nor the house mode stands in the way."""

    key = "timer"

    def __init__(self, tars: Tars) -> None:
        super().__init__(tars)
        self._ends: dict[str, _End] = {}
        # devices that did not go off, as long as the message about it stands
        self._failed: set[str] = set()
        # devices whose time is up, with the moment at which TARS gives up
        self._trying: dict[str, datetime] = {}
        # entity -> device
        self._watched: dict[str, str] = {}
        self._saved: Json = {}
        self._told: dict[str, datetime] = {}

    def begin(self) -> None:
        saved = self._saved = self.memory.get(MEMORY) or {}
        self._ends = {
            device: _End(dt_util.parse_datetime(end["at"], raise_on_error=True), end["seen_on"])
            for device, end in saved.get("ends", {}).items()
        }
        self._failed = set(saved.get("failed", ()))
        self._trying = {}

        @callback
        def watched(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self._watched

        self.stops.append(self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._changed, event_filter=watched))

    @property
    def ends(self) -> dict[str, datetime]:
        """When the devices with a running timer go off."""
        return {device: end.at for device, end in self._ends.items()}

    @callback
    def set(self, device: str, minutes: int | None) -> bool:
        """Start, replace or cancel. False if the device may not have a timer, or is not there."""
        if not self.active or device not in self._chosen_devices() or (entity := self._entity(device)) is None:
            return False
        if self.hass.states.get(entity) is None and er.async_get(self.hass).async_get(device) is None:
            return False
        self._unfail(device)
        if minutes is None:
            self._drop(device, "cancelled")
        else:
            self._drop(device)
            self._ends[device] = end = _End(dt_util.utcnow() + timedelta(minutes=minutes), self._is_on(device))
            self._say(device, "set", {"minutes": minutes, "at": dt_util.as_local(end.at).isoformat()})
        self.async_review()
        return True

    def shown(self, sees: Callable[[str], bool]) -> Json:
        if not self.active:
            return {}
        return {
            "timers": {
                device: dt_util.as_local(end.at).isoformat()
                for device, end in self._ends.items()
                if (entity := self._entity(device)) and sees(entity)
            }
        }

    @callback
    def async_review(self) -> None:
        chosen = self._chosen_devices() if self.active else set()
        for device in self._ends.keys() - chosen:
            self._drop(device, "cancelled")
        for device in list(self._failed):
            if device not in chosen or self._is_off(device):
                self._unfail(device)
        for device, end in self._ends.items():
            end.seen_on = end.seen_on or self._is_on(device)
            # while it is being tried, the next try is planned already
            if device not in self._trying and not self.waits(f"end {device}"):
                self.at(f"end {device}", end.at, partial(self._due, device))
        self._keep()

    # ------------------------------------------------------------------ the devices

    def _chosen_devices(self) -> set[str]:
        """Those of the settings that may have a timer. A room is not needed to switch something off."""
        if (settings := self.store.settings) is None:
            return set()
        placed = settings["devices"]
        return {
            device
            for device in settings["options"]["timer"]["devices"]
            # a lamp goes off through layer 4, with all its rules
            if device in placed and not placed[device].get("hidden") and lamp_entity(self.hass, settings, device) is None
        }

    def _entity(self, device: str) -> str | None:
        """None if it is nothing that can be switched off."""
        entry = er.async_get(self.hass).async_get(device)
        entity_id = entry.entity_id if entry else device
        return entity_id if entity_id.partition(".")[0] in ENDABLE else None

    def _state(self, device: str) -> State | None:
        """Its state, or None if nobody can know it right now."""
        entity_id = self._entity(device)
        state = self.hass.states.get(entity_id) if entity_id else None
        return None if state is None or state.state in NOTHING else state

    def _is_off(self, device: str) -> bool:
        return (state := self._state(device)) is not None and _off(state)

    def _is_on(self, device: str) -> bool:
        return (state := self._state(device)) is not None and not _off(state)

    def _name(self, device: str) -> str:
        assert self.store.settings is not None
        if name := self.store.settings["devices"].get(device, {}).get("name"):
            return name
        entity_id = self._entity(device) or device
        if state := self.hass.states.get(entity_id):
            return state.name.strip()
        entry = er.async_get(self.hass).async_get(device)
        return (entry and (entry.name or entry.original_name)) or entity_id

    # ------------------------------------------------------------------ what happens

    @callback
    def _changed(self, event: Event[Any]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        device = self._watched.get(event.data["entity_id"])
        if device is None or new is None or new.state in NOTHING:
            return
        end = self._ends.get(device)
        if not _off(new):
            if end:
                end.seen_on = True
        elif old is None:
            return  # the first state after a start says nothing
        else:
            self._unfail(device)
            if end and end.seen_on:
                # somebody was faster, unless it is TARS that is just switching it off
                self._drop(device, "ended" if device in self._trying else "cancelled")
        self._keep()

    @callback
    def _due(self, device: str) -> None:
        self.do(self._async_end(device))

    async def _async_end(self, device: str) -> None:
        if (end := self._ends.get(device)) is None:
            return
        failed = False
        if not self._is_off(device):
            limit = self._trying.setdefault(device, dt_util.utcnow() + PATIENCE)
            went = await self.tars.automatic.async_end(device, "timer")
            if self._ends.get(device) is not end:
                return  # it went off, or got a new time, in the meantime
            if not (went and self._is_off(device)):
                if dt_util.utcnow() < limit:
                    self.after(f"end {device}", AGAIN, partial(self._due, device))
                    return
                failed = True
        self._drop(device, "failed" if failed else "ended")
        if failed:
            self._failed.add(device)
        self._keep()
        if failed:
            message = FAILED[self.store.language == "de"].format(name=self._name(device))
            await self.tars.messages.async_notify("normal", message, tag=_tag(device))

    @callback
    def _drop(self, device: str, why: str | None = None) -> None:
        """`why` is for the others, see `_say`."""
        if self._ends.pop(device, None) is not None and why:
            self._say(device, why)
        self._trying.pop(device, None)
        self.forget(f"end {device}")

    @callback
    def _say(self, device: str, what: str, more: Json | None = None) -> None:
        """For your own automations: "set", "ended", "cancelled" or "failed". docs/build.md promises it."""
        entity_id = self._entity(device) or device
        self.hass.bus.async_fire(EVENT_TIMER, {"entity_id": entity_id, "what": what, **(more or {})})

    @callback
    def _unfail(self, device: str) -> None:
        if device in self._failed:
            self._failed.discard(device)
            self.do(self.tars.messages.async_clear(_tag(device)))

    @callback
    def _keep(self) -> None:
        """Listen to the right entities, remember and tell."""
        self._watched = {
            entity: device for device in {*self._ends, *self._failed} if (entity := self._entity(device)) is not None
        }
        saved = {
            "ends": {device: {"at": end.at.isoformat(), "seen_on": end.seen_on} for device, end in self._ends.items()},
            "failed": sorted(self._failed),
        }
        if saved != self._saved and (self._saved or any(saved.values())):
            self._saved = saved
            self.memory.async_set(MEMORY, saved)
        if (ends := self.ends) != self._told:
            self._told = ends
            self.async_tell()


def _off(state: State) -> bool:
    """A player that rests is off too. One that can't be reached is not."""
    return state.state == "off" or (state.domain == "media_player" and state.state == "standby")


def _tag(device: str) -> str:
    return f"tars_timer_{device}"
