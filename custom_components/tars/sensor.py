"""Sensors: what the layers know."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PHASES
from .entity import TarsEntity
from .runtime import TarsConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: TarsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    tars = entry.runtime_data
    async_add_entities(
        [
            ChoiceSensor("day_phase", tars.day, tars.store, list(PHASES)),
            ChoiceSensor("house_mode", tars.mode, tars.store, ["normal", "holiday", "away"]),
            LightSensor("light_level", tars.day, tars.store),
            LightSensor("light_warmth", tars.day, tars.store),
            StatusSensor("status", tars.status, tars.store),
        ]
    )


class LayerSensor(TarsEntity, SensorEntity):
    """The state and the attributes of a layer."""

    _platform = "sensor"

    @property
    def native_value(self) -> str | int | None:
        return self._layer.state

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._layer.attributes


class ChoiceSensor(LayerSensor):
    """One of a few fixed states."""

    _attr_device_class = SensorDeviceClass.ENUM

    def __init__(self, key: str, layer: Any, store: Any, options: list[str]) -> None:
        super().__init__(key, layer, store)
        self._attr_options = options


class StatusSensor(LayerSensor):
    """One sentence. The items may name people and devices, so they stay out of the history."""

    _unrecorded_attributes = frozenset({"items"})


class LightSensor(TarsEntity, SensorEntity):
    """How bright or how warm the light should be now."""

    _platform = "sensor"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, key: str, layer: Any, store: Any) -> None:
        super().__init__(key, layer, store)
        if key == "light_level":
            self._attr_native_unit_of_measurement = PERCENTAGE
        else:
            self._attr_native_unit_of_measurement = UnitOfTemperature.KELVIN
            self._attr_suggested_display_precision = 0

    @property
    def native_value(self) -> int | None:
        if (light := self._layer.light) is None:
            return None
        return light.level if self._key == "light_level" else light.kelvin
