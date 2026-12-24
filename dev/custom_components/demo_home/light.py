"""Demo lights: they do exactly what ``can`` says."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.helpers.restore_state import ExtraStoredData, RestoredExtraData, RestoreEntity

from .const import DOMAIN, MAX_KELVIN, MIN_KELVIN
from .entity import DemoEntity
from .model import Device

COLOR_MODES = {
    "dim": {ColorMode.BRIGHTNESS},
    "temp": {ColorMode.COLOR_TEMP},
    "color": {ColorMode.COLOR_TEMP, ColorMode.XY},
    # Without the bridge there is nothing to drive segments with.
    "gradient": {ColorMode.COLOR_TEMP, ColorMode.XY},
}


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoLight(device) for device in home.own_devices("light"))


# a real lamp stays as it is while Home Assistant restarts
KEPT = ("on", "brightness", "kelvin", "xy", "mode")


class DemoLight(DemoEntity, LightEntity, RestoreEntity):
    _attr_name = None
    _attr_supported_features = LightEntityFeature.TRANSITION
    _attr_min_color_temp_kelvin = MIN_KELVIN
    _attr_max_color_temp_kelvin = MAX_KELVIN

    def __init__(self, device: Device) -> None:
        super().__init__("light", device)
        self._attr_supported_color_modes = COLOR_MODES[device.can or "dim"]

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        return RestoredExtraData({key: self.values[key] for key in KEPT})

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if kept := await self.async_get_last_extra_data():
            found = kept.as_dict()
            if found["xy"]:
                found["xy"] = tuple(found["xy"])
            self.values.update(found)

    @property
    def is_on(self) -> bool:
        return self.values["on"]

    @property
    def brightness(self) -> int:
        return self.values["brightness"]

    @property
    def color_mode(self) -> ColorMode:
        if self.device.can == "dim":
            return ColorMode.BRIGHTNESS
        return ColorMode.XY if self.values["mode"] == "xy" else ColorMode.COLOR_TEMP

    @property
    def color_temp_kelvin(self) -> int | None:
        return self.values["kelvin"]

    @property
    def xy_color(self) -> tuple[float, float] | None:
        return self.values["xy"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        # For tests: the state changes at once, but the wish stays visible.
        return {"last_transition": self.values["last_transition"]}

    async def async_turn_on(self, **kwargs: Any) -> None:
        changes: dict[str, Any] = {"on": True, "last_transition": kwargs.get(ATTR_TRANSITION)}
        if ATTR_BRIGHTNESS in kwargs:
            changes["brightness"] = kwargs[ATTR_BRIGHTNESS]
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            changes.update(kelvin=kwargs[ATTR_COLOR_TEMP_KELVIN], mode="temp")
        if ATTR_XY_COLOR in kwargs:
            changes.update(xy=tuple(kwargs[ATTR_XY_COLOR]), mode="xy")
        self.device.update(**changes)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.device.update(on=False, last_transition=kwargs.get(ATTR_TRANSITION))
