"""An invented weather report."""

from __future__ import annotations

from homeassistant.components.weather import WeatherEntity
from homeassistant.const import UnitOfTemperature

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    if weather := hass.data[DOMAIN].home.weather:
        async_add_entities([DemoWeather(weather)])


class DemoWeather(WeatherEntity):
    _attr_should_poll = False
    _attr_unique_id = "weather"
    _attr_condition = "cloudy"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS

    def __init__(self, device) -> None:
        self._device = device
        self._attr_name = device.name
        self.entity_id = "weather.home"

    async def async_added_to_hass(self) -> None:
        self._device.listeners.append(self._changed)
        self.async_on_remove(lambda: self._device.listeners.remove(self._changed))

    def _changed(self, changed: set[str]) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        return self._device.values["available"]

    @property
    def native_temperature(self) -> float:
        return self._device.values["temperature"]

    @property
    def humidity(self) -> float:
        return self._device.values["humidity"]
