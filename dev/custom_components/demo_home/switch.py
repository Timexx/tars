"""Demo smart plugs, and the lock of a blind."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity

from .const import DOMAIN
from .entity import DemoEntity


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoPlug(device) for device in home.own_devices("plug"))
    german = home.language == "de"
    async_add_entities(DemoLock(device, german) for device in home.own_devices("cover") if device.odd)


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


class DemoLock(DemoEntity, SwitchEntity):
    """As long as it is on, the switch at the wall does nothing."""

    def __init__(self, device, german: bool) -> None:
        super().__init__("switch", device, "lock")
        self._attr_name = "Kindersicherung" if german else "Child lock"

    @property
    def is_on(self) -> bool:
        return self.values["locked"]

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.device.update(locked=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.device.update(locked=False)
