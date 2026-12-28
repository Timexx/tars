"""What there is, for everything TARS does by itself: read once until something changes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime, time
from typing import Any

from astral.sun import elevation
from homeassistant.const import (
    EVENT_CORE_CONFIG_UPDATE,
    EVENT_STATE_CHANGED,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    SUN_EVENT_SUNRISE,
    SUN_EVENT_SUNSET,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.sun import get_astral_observer
from homeassistant.util import dt as dt_util

from ..inventory import async_inventory, matters
from ..layers.automatic import lamp_entity
from ..store import SettingsStore

type Device = dict[str, Any]
# seconds until everybody hears that something has changed: at a start hundreds of things come one after the other
SETTLE = 1.0


class Things:
    """The devices of the settings that are there, have a room and are not hidden."""

    def __init__(self, hass: HomeAssistant, store: SettingsStore) -> None:
        self.hass, self.store = hass, store
        self._devices: dict[str, Device] | None = None
        self._stops: list[CALLBACK_TYPE] = []
        self._timer: CALLBACK_TYPE | None = None
        self._listeners: dict[Callable[[], None], None] = {}

    async def async_start(self) -> None:
        bus = self.hass.bus
        self._stops = [
            self.store.async_listen(self._forget),
            bus.async_listen(EVENT_STATE_CHANGED, self._changed, event_filter=matters),
            *(
                bus.async_listen(event, self._changed)
                for event in (
                    er.EVENT_ENTITY_REGISTRY_UPDATED,
                    dr.EVENT_DEVICE_REGISTRY_UPDATED,
                    ar.EVENT_AREA_REGISTRY_UPDATED,
                    EVENT_CORE_CONFIG_UPDATE,
                )
            ),
        ]
        self._forget()

    async def async_stop(self) -> None:
        while self._stops:
            self._stops.pop()()
        if self._timer:
            self._timer()
            self._timer = None

    @callback
    def async_listen(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call when there is something else than before. Changes of the settings are told by the store itself."""
        self._listeners[listener] = None

        def stop() -> None:
            self._listeners.pop(listener, None)

        return stop

    # ------------------------------------------------------------------ devices and rooms

    @property
    def devices(self) -> Mapping[str, Device]:
        """By id: a device of the inventory with its `room`, and `lamp` for lamps and sockets with a lamp in them."""
        if self._devices is None:
            self._devices = self._read()
        return self._devices

    def device(self, device: str) -> Device | None:
        return self.devices.get(device)

    def entity(self, device: str, role: str = "main") -> str | None:
        """Roles are those of the inventory: main, power, battery, temperature, humidity, lux, occupancy."""
        found = self.devices.get(device)
        return found["entities"].get(role) if found else None

    def state(self, device: str, role: str = "main") -> State | None:
        """Its state, or None if nobody can know it right now."""
        entity_id = self.entity(device, role)
        state = self.hass.states.get(entity_id) if entity_id else None
        return None if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN) else state

    def room_of(self, device: str) -> str | None:
        return found["room"] if (found := self.devices.get(device)) else None

    def sensors(self, room: str | None, *kinds: str) -> list[str]:
        """Devices of these kinds in a room, or everywhere."""
        return [
            device
            for device, found in self.devices.items()
            if found["kind"] in kinds and (room is None or found["room"] == room)
        ]

    def lamps(self, room: str | None = None) -> list[str]:
        """Lamps in a room, or everywhere, sockets with a lamp in them included."""
        return [
            device
            for device, found in self.devices.items()
            if found["lamp"] and (room is None or found["room"] == room)
        ]

    def name(self, device: str) -> str:
        """What people call it."""
        return found["name"] if (found := self.devices.get(device)) else ""

    def room(self, room: str) -> dict[str, Any] | None:
        """The room of the settings: name, icon, floor."""
        settings = self.store.settings
        return next((each for each in settings["rooms"] if each["id"] == room), None) if settings else None

    @callback
    def _read(self) -> dict[str, Device]:
        if (settings := self.store.settings) is None:
            return {}
        rooms = {room["id"] for room in settings["rooms"]}
        found: dict[str, Device] = {}
        for device in async_inventory(self.hass)["devices"]:
            placed = settings["devices"].get(device["id"])
            room = placed.get("room") if placed else None
            if placed is None or placed.get("hidden") or (room not in rooms and device["kind"] != "camera"):
                continue
            lamp = lamp_entity(self.hass, settings, device["id"]) is not None
            name = placed.get("name") or device["name"]
            # a camera sees what it sees, also without a room of its own
            found[device["id"]] = {**device, "room": room if room in rooms else None, "name": name, "lamp": lamp}
        return found

    # ------------------------------------------------------------------ the sky

    def sun(self, at: datetime | None = None) -> float:
        """How high the sun is, in degrees. Below 0 it is under the horizon."""
        return elevation(get_astral_observer(self.hass), at or dt_util.utcnow())

    def sunrise(self, day: date) -> datetime | None:
        return self._sun_event(SUN_EVENT_SUNRISE, day)

    def sunset(self, day: date) -> datetime | None:
        """The sunset of this calendar day of the home, or None where the sun does not set that day."""
        return self._sun_event(SUN_EVENT_SUNSET, day)

    def _sun_event(self, event: str, day: date) -> datetime | None:
        from astral.sun import sunrise, sunset

        zone = dt_util.get_default_time_zone()
        try:
            return (sunrise if event == SUN_EVENT_SUNRISE else sunset)(
                get_astral_observer(self.hass), datetime.combine(day, time(12), zone).date(), tzinfo=zone
            ).astimezone(dt_util.UTC)
        except ValueError:  # in the far north, in summer and in winter
            return None

    # ------------------------------------------------------------------ changes

    @callback
    def _forget(self) -> None:
        self._devices = None

    @callback
    def _changed(self, _: Event[Any]) -> None:
        self._forget()
        if self._timer is None:
            self._timer = async_call_later(self.hass, SETTLE, self._tell)

    @callback
    def _tell(self, _: datetime) -> None:
        self._timer = None
        for listener in list(self._listeners):
            listener()
