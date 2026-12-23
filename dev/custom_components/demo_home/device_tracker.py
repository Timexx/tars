"""One phone per person, so that persons can be home or away."""

from __future__ import annotations

from homeassistant.components.device_tracker import SourceType, TrackerEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoPhone(phone) for phone in home.phones.values())


class DemoPhone(TrackerEntity):
    _attr_source_type = SourceType.GPS

    def __init__(self, phone) -> None:
        self.device = phone
        self.entity_id = f"device_tracker.{phone.id}"
        self._attr_unique_id = phone.id
        self._attr_name = phone.name

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        listener = lambda changed: self.async_write_ha_state()  # noqa: E731
        self.device.listeners.append(listener)
        self.async_on_remove(lambda: self.device.listeners.remove(listener))

    @property
    def available(self) -> bool:
        return self.device.values["available"]

    @property
    def latitude(self) -> float:
        # Away is about fifty kilometres north of home.
        return self.hass.config.latitude + (0 if self.device.values["home"] else 0.5)

    @property
    def longitude(self) -> float:
        return self.hass.config.longitude

    @property
    def location_accuracy(self) -> float:
        return 10
