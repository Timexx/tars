"""demo_home.* to stage situations, and notify.* for the invented phones."""

from __future__ import annotations

import socket
from typing import Any

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import past
from .const import BUTTON_EVENTS, DOMAIN, MAX_KELVIN, MIN_KELVIN
from .model import CONDITIONS, SETTABLE, Device, percent_to_brightness

PERCENT = vol.All(vol.Coerce(int), vol.Range(0, 100))
NUMBER = vol.Coerce(float)
VALUES = {
    "available": cv.boolean,
    "battery": PERCENT,
    "bri": vol.All(vol.Coerce(int), vol.Range(1, 100)),
    "condition": vol.In(CONDITIONS),
    "forecast": vol.Schema([vol.In(CONDITIONS)]),
    "home": cv.boolean,
    "humidity": PERCENT,
    "kelvin": vol.All(vol.Coerce(int), vol.Range(MIN_KELVIN, MAX_KELVIN)),
    "lux": vol.All(NUMBER, vol.Range(min=0)),
    "mode": vol.In(["off", "heat", "cool"]),
    "motion": cv.boolean,
    "muted": cv.boolean,
    "occupied": cv.boolean,
    "on": cv.boolean,
    "open": cv.boolean,
    "playing": vol.Any(None, cv.boolean),
    "position": PERCENT,
    "press": vol.In(BUTTON_EVENTS),
    "source": cv.string,
    "status": vol.In(["cleaning", "docked", "error", "idle", "paused", "returning"]),
    "target": NUMBER,
    "temperature": NUMBER,
    "volume": vol.All(NUMBER, vol.Range(0, 1)),
    "watts": vol.All(NUMBER, vol.Range(min=0)),
    "xy": vol.All(vol.Coerce(tuple), vol.ExactSequence([NUMBER, NUMBER])),
}


def _device(hass: HomeAssistant, device_id: str) -> Device:
    home = hass.data[DOMAIN].home
    for phone in home.phones.values():
        if phone.id == device_id:
            return phone
    if home.weather and device_id == home.weather.id:
        return home.weather
    device = home.devices.get(device_id)
    if device is None:
        raise ServiceValidationError(f"Unknown demo device: {device_id}")
    if device.via_hue and home.bridge:
        raise ServiceValidationError(f"{device_id} belongs to the simulated bridge, not to demo_home")
    return device


def async_register(hass: HomeAssistant) -> None:
    async def set_values(call: ServiceCall) -> None:
        data = dict(call.data)
        device = _device(hass, data.pop("device"))
        allowed = SETTABLE[device.kind] | {"available"}
        changes: dict[str, Any] = {}
        for key, value in data.items():
            if key not in allowed:
                raise ServiceValidationError(f"{device.id} has no value {key}, only {sorted(allowed)}")
            try:
                value = VALUES[key](value)
            except vol.Invalid as error:
                raise ServiceValidationError(f"Bad value for {key}: {error}") from error
            if key == "bri":
                changes["brightness"] = percent_to_brightness(value)
            else:
                changes[key] = value
        if "kelvin" in changes:
            changes["mode"] = "temp"
        if "xy" in changes:
            changes["mode"] = "xy"
        device.update(**changes)

    async def set_unavailable(call: ServiceCall) -> None:
        _device(hass, call.data["device"]).update(available=not call.data["unavailable"])

    async def invent_past(call: ServiceCall) -> ServiceResponse:
        return {"values": await past.async_invent(hass, hass.data[DOMAIN].home)}

    async def network_selftest(call: ServiceCall) -> ServiceResponse:
        """Try to get out. Only reserved documentation targets, in case the guard fails."""

        def attempt(action) -> str:
            try:
                action()
            except OSError:
                return "blocked"
            return "ALLOWED"

        def tcp() -> None:
            with socket.socket() as sock:
                sock.settimeout(1)
                sock.connect(("192.0.2.1", 80))

        def udp() -> None:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.sendto(b"selftest", ("192.0.2.1", 9))

        def listen() -> None:
            with socket.socket() as sock:
                sock.bind(("0.0.0.0", 0))

        def lookup() -> None:
            socket.getaddrinfo("selftest.invalid", 80)

        result: dict[str, Any] = {}
        for name, action in (("tcp", tcp), ("udp", udp), ("listen", listen), ("lookup", lookup)):
            result[name] = await hass.async_add_executor_job(attempt, action)
        try:
            async with async_get_clientsession(hass).get("http://selftest.invalid/"):
                result["http"] = "ALLOWED"
        except Exception:  # noqa: BLE001
            result["http"] = "blocked"
        return result

    hass.services.async_register(
        DOMAIN, "set", set_values, schema=vol.Schema({vol.Required("device"): cv.string}, extra=vol.ALLOW_EXTRA)
    )
    hass.services.async_register(
        DOMAIN,
        "unavailable",
        set_unavailable,
        schema=vol.Schema({vol.Required("device"): cv.string, vol.Optional("unavailable", default=True): cv.boolean}),
    )
    hass.services.async_register(DOMAIN, "past", invent_past, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(
        DOMAIN, "network_selftest", network_selftest, supports_response=SupportsResponse.ONLY
    )

    # What the mobile app would offer, one per person; nothing leaves the computer.
    for person in hass.data[DOMAIN].home.persons:
        hass.services.async_register(
            "notify",
            f"mobile_app_{person['id']}_phone",
            hass.data[DOMAIN].async_notify,
            schema=vol.Schema(
                {
                    vol.Required("message"): cv.string,
                    vol.Optional("title"): cv.string,
                    vol.Optional("target"): object,
                    vol.Optional("data"): dict,
                }
            ),
        )
