"""Actions for your own automations: tars.hold, tars.release and tars.notify."""

from __future__ import annotations

from typing import Any

import probatio as vol

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, HOLDS, LEVELS, SERVICE_HOLD, SERVICE_NOTIFY, SERVICE_RELEASE
from .runtime import Tars

ROOMS = vol.All(cv.ensure_list, [cv.string])
HOLD = vol.Schema({vol.Required("room"): ROOMS, vol.Optional("until"): vol.Any(vol.In(HOLDS), cv.time)})
RELEASE = vol.Schema({vol.Optional("room"): ROOMS})
NOTIFY = vol.Schema(
    {
        vol.Required("level"): vol.In(LEVELS),
        vol.Required("message"): vol.All(cv.string, vol.Length(min=1, max=1000)),
        vol.Optional("title"): vol.All(cv.string, vol.Length(max=200)),
        vol.Optional("people"): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional("tag"): vol.All(cv.string, vol.Length(max=100)),
    }
)


@callback
def _running(hass: HomeAssistant) -> Tars:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_running")


@callback
def _rooms(tars: Tars, wanted: list[str]) -> list[str]:
    """Rooms by their id or by the name people gave them."""
    rooms = tars.store.settings["rooms"] if tars.store.settings else []
    known: dict[str, str] = {room["name"].casefold(): room["id"] for room in rooms} | {r["id"]: r["id"] for r in rooms}
    found = [known.get(item) or known.get(item.casefold()) for item in wanted]
    if missing := [item for item, room in zip(wanted, found, strict=True) if room is None]:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_room", translation_placeholders={"room": missing[0]}
        )
    return [room for room in found if room]


@callback
def async_register(hass: HomeAssistant) -> None:
    """Registered once for as long as Home Assistant runs, so automations with these actions stay valid."""

    async def hold(call: ServiceCall) -> None:
        tars = _running(hass)
        await tars.hold.async_hold(_rooms(tars, call.data["room"]), call.data.get("until"))

    async def release(call: ServiceCall) -> None:
        tars = _running(hass)
        rooms: list[str] | None = call.data.get("room")
        await tars.hold.async_release(None if rooms is None else _rooms(tars, rooms))

    async def notify(call: ServiceCall) -> None:
        data: dict[str, Any] = dict(call.data)
        await _running(hass).messages.async_notify(data.pop("level"), data.pop("message"), **data)

    hass.services.async_register(DOMAIN, SERVICE_HOLD, hold, HOLD)
    hass.services.async_register(DOMAIN, SERVICE_RELEASE, release, RELEASE)
    hass.services.async_register(DOMAIN, SERVICE_NOTIFY, notify, NOTIFY)
