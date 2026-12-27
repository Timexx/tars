"""Leaving: once nobody moves or touches anything any more, the light goes off behind them."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final, cast

from homeassistant.const import EVENT_STATE_CHANGED, STATE_OFF, STATE_ON
from homeassistant.core import Event, callback
from homeassistant.util import dt as dt_util

from . import Feature, Json
from .by_hand import alike

if TYPE_CHECKING:
    from .simulation import Simulation

MEMORY: Final = "leaving"
# so long nothing has to move or be touched until everybody counts as gone
QUIET: Final = timedelta(minutes=10)
# a sensor that sees something for longer than this is stuck
STUCK: Final = timedelta(minutes=45)


class Leaving(Feature):
    """`away` is a button that people press with bags in hand, so nothing happens until it has become quiet."""

    key = "leaving"
    always = True

    def begin(self) -> None:
        # entity -> kind of the sensor, and entity -> lamp. Empty unless away.
        self._sensors: dict[str, str] = {}
        self._lamps: dict[str, str] = {}
        # the `away` this is about, by the moment it began
        self._period: datetime | None = None
        self._touched = dt_util.utcnow()
        # the light goes off after the next quiet ten minutes
        self._due = False

        @callback
        def concerns(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self._sensors or data["entity_id"] in self._lamps

        self.stops.append(self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._changed, event_filter=concerns))

    # ------------------------------------------------------------------ what others ask

    @property
    def since(self) -> datetime | None:
        """When `away` was switched on, None while it is not."""
        if not self.active or not self.away:
            return None
        since = self.tars.mode.attributes["since"]
        return dt_util.parse_datetime(since) if isinstance(since, str) else None

    @property
    def gone(self) -> bool:
        """Whether everybody has really left. Kept with the time, so it is never true for a later `away`."""
        return (since := self.since) is not None and (self.memory.get(MEMORY) or {}).get("gone") == since.isoformat()

    def shown(self, sees: Callable[[str], bool]) -> Json:
        if (since := self.since) is None:
            return {}
        away: Json = {"gone": self.gone, "since": dt_util.as_local(since).isoformat()}
        simulation = self._simulation
        if self.gone and (span := simulation.span()) and any(map(sees, simulation.entities())):
            away["simulation"] = {
                key: dt_util.as_local(moment).isoformat() for key, moment in zip(("from", "until"), span, strict=True)
            }
        return {"away": away}

    @property
    def _simulation(self) -> Simulation:
        return cast("Simulation", self.tars.features["simulation"])

    # ------------------------------------------------------------------ moved or touched

    def async_review(self) -> None:
        since = self.since
        found = self.things.devices if since else {}
        self._sensors = {
            entity: device["kind"]
            for key, device in found.items()
            if device["kind"] in ("motion", "presence", "contact") and (entity := self.things.entity(key))
        }
        self._lamps = {
            entity: key for key, device in found.items() if device["lamp"] and (entity := self.things.entity(key))
        }
        changed = since != self._period
        if changed:
            # just switched on, or just started: what happened before is not known, so the minutes begin now.
            # Also when they are gone already: something may still be on that has to go off.
            self._period, self._touched, self._due = since, dt_util.utcnow(), since is not None
        self._wait()
        if changed:
            self.async_tell()

    @callback
    def _changed(self, event: Event[Any]) -> None:
        entity_id = event.data["entity_id"]
        old, new = event.data["old_state"], event.data["new_state"]
        now = dt_util.utcnow()
        if kind := self._sensors.get(entity_id):
            was, is_ = old.state if old else None, new.state if new else None
            if kind == "contact":
                moved = {was, is_} == {STATE_ON, STATE_OFF}
            else:
                # it begins to see something, or has seen something until now
                moved = (is_ == STATE_ON and was != STATE_ON) or (
                    was == STATE_ON and is_ != STATE_ON and now - old.last_changed <= STUCK
                )
            if moved:
                self._touched = now
        else:
            lamp = self._lamps.get(entity_id)
            if lamp is None or old is None or new is None or alike(old, new):
                return
            by_hand = self.tars.automatic.who(lamp, old, new) == "hand"
            # a lamp that has power again shines by itself, and nobody is there to switch it off
            if not by_hand and not (self.gone and self.tars.automatic.shines_by_itself(lamp)):
                return
            self._touched = now
            if new.state == STATE_ON and self.gone:
                self._due = True
        self._wait()

    @callback
    def _wait(self) -> None:
        """Plan the moment at which it has been quiet for long enough."""
        if not self._due:
            self.forget("quiet")
            return
        now = dt_util.utcnow()
        seeing = [
            state.last_changed
            for entity_id, kind in self._sensors.items()
            if kind != "contact"
            and (state := self.hass.states.get(entity_id))
            and state.state == STATE_ON
            and now - state.last_changed <= STUCK
        ]
        if seeing:
            # nothing is quiet now. Unless one of them says so before, look again when the last one counts as stuck.
            self.at("quiet", max(seeing) + STUCK + timedelta(seconds=1), self._wait)
        else:
            self.at("quiet", self._touched + QUIET, self._quiet)

    # ------------------------------------------------------------------ the light goes off

    @callback
    def _quiet(self) -> None:
        if (since := self.since) is None:
            return
        self._due = False
        first = not self.gone
        if first:
            self.memory.async_set(MEMORY, {"gone": since.isoformat()})
        keep = self._simulation.wanted()
        lamps = [
            lamp
            for lamp in self.things.lamps()
            if lamp not in keep and (state := self.things.state(lamp)) and state.state == STATE_ON
        ]
        if lamps:
            self.do(self.tars.automatic.async_switch(lamps, False, "away"))
        # after the switching, so that who listens sees what is on its way already
        if first:
            self.async_tell()
