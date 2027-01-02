"""One thing others may want to know: guests next door are asleep, so the vacuum cleaner had better wait."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, cast

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .entity import TarsEntity
from .runtime import TarsConfigEntry

if TYPE_CHECKING:
    from .features.guests import Guests

PARALLEL_UPDATES = 0
RESTING: Final = "guests_resting"


async def async_setup_entry(
    hass: HomeAssistant, entry: TarsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Only in a home that has guests."""
    tars = entry.runtime_data
    there = False

    @callback
    def sort_out() -> None:
        nonlocal there
        if (settings := tars.store.settings) is None:
            return  # nothing is known, so nothing is taken away
        wanted = settings["features"]["guests"]
        if wanted and not there:
            async_add_entities([RestingSensor(RESTING, tars.features["guests"], tars.store)])
        registry = er.async_get(hass)
        if not wanted and (entity_id := registry.async_get_entity_id("binary_sensor", DOMAIN, RESTING)):
            registry.async_remove(entity_id)
        there = wanted

    sort_out()
    entry.async_on_unload(tars.store.async_listen(sort_out))


class RestingSensor(TarsEntity, BinarySensorEntity):
    """Whether the rooms next to guests rest for the night. Who they are and where stays with TARS."""

    _platform = "binary_sensor"

    @property
    def is_on(self) -> bool:
        return cast("Guests", self._layer).resting
