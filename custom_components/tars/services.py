"""Actions for your own automations: tars.hold, tars.release and tars.notify."""

from __future__ import annotations

from typing import Any

import probatio as vol
from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, HOLDS, LEVELS, SERVICE_HOLD, SERVICE_NOTIFY, SERVICE_RELEASE
from .home import entities_of, lamps_in
from .rights import may_control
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


async def _person(hass: HomeAssistant, call: ServiceCall) -> User | None:
    """Who calls. None for automations and the like, which may do everything."""
    if (user_id := call.context.user_id) is None:
        return None
    if (user := await hass.auth.async_get_user(user_id)) is None:
        raise UnknownUser(context=call.context, permission=POLICY_CONTROL, user_id=user_id)
    return user


@callback
def _need_lamps(hass: HomeAssistant, tars: Tars, call: ServiceCall, user: User, rooms: list[str]) -> None:
    """Whoever says what happens in a room has to be allowed to switch a lamp there."""
    settings = tars.store.settings
    for room in rooms:
        if not may_control(user, lamps_in(hass, settings, room) if settings else []):
            raise Unauthorized(context=call.context, permission=POLICY_CONTROL)


@callback
def async_register(hass: HomeAssistant) -> None:
    """Registered once for as long as Home Assistant runs, so automations with these actions stay valid."""

    async def hold(call: ServiceCall) -> None:
        user = await _person(hass, call)
        tars = _running(hass)
        rooms = _rooms(tars, call.data["room"])
        if user:
            _need_lamps(hass, tars, call, user, rooms)
        await tars.hold.async_hold(rooms, call.data.get("until"))

    async def release(call: ServiceCall) -> None:
        user = await _person(hass, call)
        tars = _running(hass)
        wanted: list[str] | None = call.data.get("room")
        rooms = None if wanted is None else _rooms(tars, wanted)
        if user and not user.is_admin:
            named = rooms
            if named is None:  # everything: every room that has lamps or is held
                settings = tars.store.settings
                every = [room["id"] for room in settings["rooms"]] if settings else []
                named = [room for room in every if room in tars.hold.holds or lamps_in(hass, settings, room)]
            _need_lamps(hass, tars, call, user, named)
        await tars.hold.async_release(rooms)

    async def notify(call: ServiceCall) -> None:
        user = await _person(hass, call)
        tars = _running(hass)
        settings = tars.store.settings
        # a script or a button of somebody who may only look can't make every phone ring
        if user and not may_control(user, entities_of(hass, settings) if settings else []):
            raise Unauthorized(context=call.context, permission=POLICY_CONTROL)
        data: dict[str, Any] = dict(call.data)
        await tars.messages.async_notify(data.pop("level"), data.pop("message"), **data)

    hass.services.async_register(DOMAIN, SERVICE_HOLD, hold, HOLD)
    hass.services.async_register(DOMAIN, SERVICE_RELEASE, release, RELEASE)
    hass.services.async_register(DOMAIN, SERVICE_NOTIFY, notify, NOTIFY)
