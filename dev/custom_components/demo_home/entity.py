"""Base class of all demo entities."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .model import Device


class DemoEntity(Entity):
    """An entity that shows the values of one demo device.

    The entity ID is fixed: <domain>.<device id>, plus a suffix for extra entities,
    whatever the language of the instance is.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, domain: str, device: Device, suffix: str | None = None) -> None:
        self.device = device
        object_id = f"{device.id}_{suffix}" if suffix else device.id
        self.entity_id = f"{domain}.{object_id}"
        self._attr_unique_id = object_id
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device.id)})

    @property
    def values(self) -> dict[str, Any]:
        return self.device.values

    @property
    def available(self) -> bool:
        return self.device.values["available"]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.device.listeners.append(self.handle_update)
        self.async_on_remove(lambda: self.device.listeners.remove(self.handle_update))

    def handle_update(self, changed: set[str]) -> None:
        """Values of the device changed."""
        self.async_write_ha_state()
