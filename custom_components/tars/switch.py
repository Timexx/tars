"""Switches: the modes of the home."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, MODES
from .entity import TarsEntity
from .runtime import TarsConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: TarsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """A mode only has a switch while it is chosen in the settings."""
    tars = entry.runtime_data
    there: set[str] = set()

    @callback
    def sort_out() -> None:
        settings = tars.store.settings
        wanted = {mode for mode in MODES if settings and settings["house"]["modes"][mode]}
        if new := wanted - there:
            async_add_entities(ModeSwitch(mode, tars.mode, tars.store) for mode in MODES if mode in new)
        registry = er.async_get(hass)
        for mode in there - wanted:
            if entity_id := registry.async_get_entity_id("switch", DOMAIN, mode):
                registry.async_remove(entity_id)
        there.clear()
        there.update(wanted)

    sort_out()
    entry.async_on_unload(tars.store.async_listen(sort_out))


class ModeSwitch(TarsEntity, SwitchEntity):
    """Holiday, away, guests or party."""

    _platform = "switch"

    @property
    def is_on(self) -> bool:
        return self._layer.is_on(self._key)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._layer.async_set(self._key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._layer.async_set(self._key, False)
