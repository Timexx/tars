"""Demo wall button."""

from __future__ import annotations

from homeassistant.components.event import EventDeviceClass, EventEntity

from .const import BUTTON_EVENTS, DOMAIN
from .entity import DemoEntity


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoButton(device) for device in home.own_devices("button"))


class DemoButton(DemoEntity, EventEntity):
    _attr_name = None
    _attr_device_class = EventDeviceClass.BUTTON
    _attr_event_types = BUTTON_EVENTS

    def __init__(self, device) -> None:
        super().__init__("event", device)

    def handle_update(self, changed: set[str]) -> None:
        if "press" in changed:
            self._trigger_event(self.values["press"])
        super().handle_update(changed)
