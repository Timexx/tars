"""Demo sensors and the list of recorded notifications."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import LIGHT_LUX, PERCENTAGE, EntityCategory, UnitOfPower, UnitOfTemperature

from .const import DOMAIN
from .entity import DemoEntity

# suffix: (value, device class, unit, is diagnostic)
SENSORS = {
    "temperature": ("temperature", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS, False),
    "humidity": ("humidity", SensorDeviceClass.HUMIDITY, PERCENTAGE, False),
    "illuminance": ("lux", SensorDeviceClass.ILLUMINANCE, LIGHT_LUX, False),
    "battery": ("battery", SensorDeviceClass.BATTERY, PERCENTAGE, True),
    "power": ("watts", SensorDeviceClass.POWER, UnitOfPower.WATT, False),
}
BY_KIND = {
    "motion": ["illuminance", "battery"],
    "presence": ["illuminance"],
    "contact": ["battery"],
    "air": ["temperature", "humidity", "battery"],
    "vacuum": ["battery"],
}


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = hass.data[DOMAIN]
    entities: list[SensorEntity] = [NotificationLog(runtime)]
    for device in runtime.home.own_devices():
        suffixes = BY_KIND.get(device.kind, [])
        if device.kind == "plug" and device.power:
            suffixes = ["power"]
        entities.extend(DemoSensor(device, suffix) for suffix in suffixes)
    async_add_entities(entities)


class DemoSensor(DemoEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, device, suffix: str) -> None:
        super().__init__("sensor", device, suffix)
        self._key, self._attr_device_class, self._attr_native_unit_of_measurement, diagnostic = SENSORS[suffix]
        if diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        # A plug that is off draws nothing.
        if self._key == "watts" and not self.values["on"]:
            return 0
        return self.values[self._key]


class NotificationLog(SensorEntity):
    """What was sent to the demo phones, newest last."""

    _attr_should_poll = False
    _attr_unique_id = "notifications"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({"messages"})

    def __init__(self, runtime) -> None:
        self._runtime = runtime
        self.entity_id = "sensor.demo_notifications"
        self._attr_name = "Demo-Mitteilungen" if runtime.home.language == "de" else "Demo notifications"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._runtime.listen_notifications(self.async_write_ha_state))

    @property
    def native_value(self) -> int:
        return self._runtime.notification_count

    @property
    def extra_state_attributes(self):
        return {"messages": list(self._runtime.notifications)}
