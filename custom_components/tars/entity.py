"""What all entities of TARS have in common."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .layers import Layer
from .names import name
from .store import SettingsStore


class TarsEntity(Entity):
    """Shows one answer of a layer. The entity id is the same in every language."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _platform: str

    def __init__(self, key: str, layer: Layer, store: SettingsStore) -> None:
        self._key, self._layer, self._store = key, layer, store
        self._attr_unique_id = key
        self._attr_translation_key = key
        self.entity_id = f"{self._platform}.{DOMAIN}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DOMAIN)}, name="TARS", entry_type=DeviceEntryType.SERVICE
        )

    @property
    def name(self) -> str:
        return name(self._key, self._store.language)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._layer.async_listen(self._async_changed))
        self.async_on_remove(self._store.async_listen(self._async_changed))

    @callback
    def _async_changed(self) -> None:
        self.async_write_ha_state()
