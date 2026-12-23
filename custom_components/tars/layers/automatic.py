"""Layer 4: what happens in a room, and why. The only way in which TARS switches something by itself."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any

from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import CALLBACK_TYPE, Context, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from ..const import EVENT_SWITCHED
from . import Layer

if TYPE_CHECKING:
    from ..settings import Settings
    from ..store import Memory, SettingsStore
    from .day import DayLayer
    from .hold import HoldLayer
    from .mode import ModeLayer

_LOGGER = logging.getLogger(__name__)

# what can be asked of a lamp. Home Assistant leaves out what a lamp can't do.
LIGHT_VALUES = ("brightness_pct", "color_temp_kelvin")
# what somebody sees of a lamp. Other attributes change without anybody touching it.
SEEN = ("brightness", "color_temp_kelvin", "hs_color", "effect")


def lamp_entity(hass: HomeAssistant, settings: Settings, lamp: str) -> str | None:
    """The entity behind a lamp of the settings. None if it is no lamp, or gone from the registry."""
    if (placed := settings["devices"].get(lamp)) is None:
        return None
    entry = er.async_get(hass).async_get(lamp)
    entity_id = entry.entity_id if entry else lamp
    domain = entity_id.partition(".")[0]
    # a socket counts only if the person said that there is a lamp in it
    if domain == "light" or (domain == "switch" and placed.get("lamp")):
        return entity_id
    return None


@dataclass(slots=True)
class _Deed:
    """What TARS did last with a lamp."""

    entity_id: str
    on: bool
    reason: str
    at: str
    # of this and the switches before: a slow lamp may still answer to an earlier one
    contexts: tuple[str, ...]


class AutomaticLayer(Layer):
    """Switches lamps, unless something says no, and remembers why.

    The memory of "why" does not survive a restart: afterwards nobody can tell whether a lamp was touched in between.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        store: SettingsStore,
        memory: Memory,
        mode: ModeLayer,
        day: DayLayer,
        hold: HoldLayer,
    ) -> None:
        super().__init__(hass, store, memory)
        self.mode, self.day, self.hold = mode, day, hold
        self.kept: set[str] = set()
        self._deeds: dict[str, _Deed] = {}
        self._watching: dict[str, CALLBACK_TYPE] = {}

    async def async_stop(self) -> None:
        for lamp in list(self._deeds):
            self._remember(lamp, None)

    @property
    def state(self) -> str:
        """How many lamps are on because of TARS."""
        return str(
            sum(
                1
                for deed in self._deeds.values()
                if deed.on and (now := self.hass.states.get(deed.entity_id)) and now.state == STATE_ON
            )
        )

    def why(self, lamp: str) -> dict[str, Any] | None:
        """What TARS did last with this lamp, as long as nobody else has changed it since."""
        if (deed := self._deeds.get(lamp)) is None:
            return None
        return {"reason": deed.reason, "on": deed.on, "at": deed.at}

    async def async_switch(
        self,
        lamps: list[str],
        on: bool,
        reason: str,
        data: dict[str, Any] | None = None,
        *,
        urgent: bool = False,
    ) -> list[str]:
        """Switch what may be switched and return it. `urgent` is for guard and danger and ignores a hold."""
        wanted: dict[str, str] = {}
        for lamp in dict.fromkeys(lamps):
            if entity_id := self._may_switch(lamp, urgent):
                wanted[lamp] = entity_id
        if not wanted:
            return []

        context = Context()
        at = dt_util.utcnow().isoformat()
        before: dict[str, _Deed | None] = {}
        deeds: dict[str, _Deed] = {}
        # noted before the call: the lamps report their new state while it is still running
        for lamp, entity_id in wanted.items():
            before[lamp] = old = self._deeds.get(lamp)
            contexts = (context.id, *(old.contexts[:2] if old else ()))
            deeds[lamp] = _Deed(entity_id, on, reason, at, contexts)
            self._remember(lamp, deeds[lamp])

        # so that history shows who it was, to people and to TARS itself
        self.hass.bus.async_fire(
            EVENT_SWITCHED, {ATTR_ENTITY_ID: list(wanted.values()), "on": on, "reason": reason}, context=context
        )
        domains: dict[str, dict[str, str]] = {}
        for lamp, entity_id in wanted.items():
            domains.setdefault(entity_id.partition(".")[0], {})[lamp] = entity_id
        results = await asyncio.gather(
            *(self._async_switch_domain(domain, group, on, data, context) for domain, group in domains.items())
        )
        done = {lamp for result in results for lamp in result}

        for lamp, deed in deeds.items():
            # still ours means nobody touched it while the call was running
            if lamp not in done and self._deeds.get(lamp) is deed:
                self._remember(lamp, before[lamp])
        self.async_tell()
        return [lamp for lamp in wanted if lamp in done]

    def _may_switch(self, lamp: str, urgent: bool) -> str | None:
        """The entity to switch, or None if anything speaks against it."""
        if not self.store.started or (settings := self.store.settings) is None:
            return None
        if (placed := settings["devices"].get(lamp)) is None:
            return None
        room = placed.get("room")
        if placed.get("hidden") or not any(known["id"] == room for known in settings["rooms"]):
            return None
        if lamp in self.kept:
            return None
        if not urgent and self.mode.state != "away" and self.hold.is_held(room):
            return None
        if (entity_id := lamp_entity(self.hass, settings, lamp)) is None:
            return None
        # Home Assistant skips what it can't reach without a word, so it must not count as switched
        if (state := self.hass.states.get(entity_id)) is None or state.state == STATE_UNAVAILABLE:
            return None
        return entity_id

    async def _async_switch_domain(
        self, domain: str, group: dict[str, str], on: bool, data: dict[str, Any] | None, context: Context
    ) -> list[str]:
        """One call for all of them. If it fails, one by one, to learn which lamps work."""
        values: dict[str, Any] = {}
        if on and domain == "light" and data:
            values = {key: data[key] for key in LIGHT_VALUES if data.get(key) is not None}
        service = "turn_on" if on else "turn_off"

        async def call(entity_ids: list[str]) -> bool:
            try:
                await self.hass.services.async_call(
                    domain, service, {ATTR_ENTITY_ID: entity_ids, **values}, blocking=True, context=context
                )
            except Exception as error:  # whatever an integration raises must not stop the other lamps
                _LOGGER.warning("Switching %d of %s failed: %s", len(entity_ids), domain, type(error).__name__)
                return False
            return True

        if await call(list(group.values())):
            return list(group)
        if len(group) == 1:
            return []
        worked = await asyncio.gather(*(call([entity_id]) for entity_id in group.values()))
        return [lamp for lamp, ok in zip(group, worked, strict=True) if ok]

    @callback
    def _remember(self, lamp: str, deed: _Deed | None) -> None:
        """Keep or forget a deed, and listen to exactly the lamps that have one."""
        if stop := self._watching.pop(lamp, None):
            stop()
        self._deeds.pop(lamp, None)
        if deed is None:
            return
        self._deeds[lamp] = deed
        listener: Callable[[Event[EventStateChangedData]], None] = partial(self._async_lamp_changed, lamp)
        self._watching[lamp] = async_track_state_change_event(self.hass, deed.entity_id, listener)

    @callback
    def _async_lamp_changed(self, lamp: str, event: Event[EventStateChangedData]) -> None:
        # None: forgotten by an earlier listener of this very change
        if (deed := self._deeds.get(lamp)) is None:
            return
        old, new = event.data["old_state"], event.data["new_state"]
        if new is not None:
            if old is not None and _seen(old) == _seen(new):
                return
            ours = new.context.id in deed.contexts or new.context.parent_id in deed.contexts
            # A wall switch used seconds after TARS can carry the context of TARS, so the direction has to fit too.
            fits = (old is not None and new.state == old.state) or new.state == (STATE_ON if deed.on else STATE_OFF)
            if ours and fits:
                self.async_tell()
                return
        self._remember(lamp, None)
        self.async_tell()


def _seen(state: State) -> tuple[Any, ...]:
    return (state.state, *(state.attributes.get(key) for key in SEEN))
