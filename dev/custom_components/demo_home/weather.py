"""An invented weather report."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.weather import Forecast, WeatherEntity, WeatherEntityFeature
from homeassistant.const import UnitOfTemperature
from homeassistant.util import dt as dt_util

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    if weather := hass.data[DOMAIN].home.weather:
        async_add_entities([DemoWeather(weather)])


class DemoWeather(WeatherEntity):
    _attr_should_poll = False
    _attr_unique_id = "weather"
    _attr_supported_features = WeatherEntityFeature.FORECAST_DAILY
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
        if "forecast" in changed:
            self.hass.async_create_task(self.async_update_listeners(["daily"]))

    @property
    def available(self) -> bool:
        return self._device.values["available"]

    @property
    def condition(self) -> str:
        return self._device.values["condition"]

    async def async_forecast_daily(self) -> list[Forecast]:
        """One condition a day, beginning with today."""
        today = dt_util.start_of_local_day()
        return [
            Forecast(datetime=(today + timedelta(days=day, hours=12)).isoformat(), condition=condition)
            for day, condition in enumerate(self._device.values["forecast"])
        ]

    @property
    def native_temperature(self) -> float:
        return self._device.values["temperature"]

    @property
    def humidity(self) -> float:
        return self._device.values["humidity"]
