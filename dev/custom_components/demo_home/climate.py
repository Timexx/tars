"""Demo air conditioner or radiator."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACAction, HVACMode
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature

from .const import DOMAIN
from .entity import DemoEntity


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoClimate(device) for device in home.own_devices("climate"))


class DemoClimate(DemoEntity, ClimateEntity):
    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT, HVACMode.COOL]
    _attr_native_min_temp = 16
    _attr_native_max_temp = 30
    _attr_native_target_temperature_step = 0.5
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, device) -> None:
        super().__init__("climate", device)

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode(self.values["mode"])

    @property
    def hvac_action(self) -> HVACAction:
        current, target = self.values["temperature"], self.values["target"]
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        if self.hvac_mode == HVACMode.HEAT and current < target:
            return HVACAction.HEATING
        if self.hvac_mode == HVACMode.COOL and current > target:
            return HVACAction.COOLING
        return HVACAction.IDLE

    @property
    def native_current_temperature(self) -> float:
        return self.values["temperature"]

    @property
    def current_humidity(self) -> float:
        return self.values["humidity"]

    @property
    def native_target_temperature(self) -> float:
        return self.values["target"]

    async def async_set_temperature(self, **kwargs: Any) -> None:
        changes: dict[str, Any] = {}
        if ATTR_TEMPERATURE in kwargs:
            changes["target"] = kwargs[ATTR_TEMPERATURE]
        if "hvac_mode" in kwargs:
            changes["mode"] = str(kwargs["hvac_mode"])
        self.device.update(**changes)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        self.device.update(mode=str(hvac_mode))

    async def async_turn_on(self) -> None:
        self.device.update(mode="cool")

    async def async_turn_off(self) -> None:
        self.device.update(mode="off")
