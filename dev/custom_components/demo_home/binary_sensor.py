"""Demo motion, presence and contact sensors."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .const import DOMAIN
from .entity import DemoEntity

VALUE = {"motion": "motion", "presence": "occupied", "contact": "open"}


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoBinarySensor(device) for device in home.own_devices(*VALUE))


class DemoBinarySensor(DemoEntity, BinarySensorEntity):
    _attr_name = None

    def __init__(self, device) -> None:
        super().__init__("binary_sensor", device)
        if device.kind == "motion":
            self._attr_device_class = BinarySensorDeviceClass.MOTION
        elif device.kind == "presence":
            self._attr_device_class = BinarySensorDeviceClass.OCCUPANCY
        elif "door" in device.id:
            self._attr_device_class = BinarySensorDeviceClass.DOOR
        else:
            self._attr_device_class = BinarySensorDeviceClass.WINDOW

    @property
    def is_on(self) -> bool:
        return self.values[VALUE[self.device.kind]]
