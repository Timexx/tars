"""Demo smart plugs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity

from .const import DOMAIN
from .entity import DemoEntity


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoPlug(device) for device in home.own_devices("plug"))


class DemoPlug(DemoEntity, SwitchEntity):
    _attr_name = None
    _attr_device_class = SwitchDeviceClass.OUTLET

    def __init__(self, device) -> None:
        super().__init__("switch", device)

    @property
    def is_on(self) -> bool:
        return self.values["on"]

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.device.update(on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.device.update(on=False)
