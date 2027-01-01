"""What the page asks about extras. Who it is for is decided here, never in the page.

Everybody who is signed in gets the extras that are switched on, with what they may see. Switching one on, setting it
and putting them in order is only for administrators.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final

import probatio as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized

from ..const import DOMAIN
from ..rights import may_control
from .manifest import PLACES, Json
from .shelf import OURS, Shelf, WrongError

if TYPE_CHECKING:
    from ..runtime import Tars

EXTRAS: Final = f"{DOMAIN}/extras"
ID = vol.All(str, vol.Length(min=1, max=40))
KEY = vol.All(str, vol.Length(min=1, max=100))


def _tars(hass: HomeAssistant) -> Tars:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    raise HomeAssistantError("TARS is not running")


def _shelf(hass: HomeAssistant) -> Shelf:
    return _tars(hass).extras


def _sign_in(connection: websocket_api.ActiveConnection) -> str | None:
    return connection.refresh_token_id


@websocket_api.websocket_command({vol.Required("type"): EXTRAS})
@websocket_api.async_response
async def ws_extras(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The extras for this person, now and after every change."""
    shelf = _shelf(hass)
    await shelf.async_look()
    last: Json | None = None

    @callback
    def send() -> None:
        nonlocal last
        if (now := shelf.shown(connection.user, _sign_in(connection))) != last:
            last = now
            connection.send_event(msg["id"], now)

    connection.send_result(msg["id"])
    connection.subscriptions[msg["id"]] = shelf.async_listen(send)
    send()


@websocket_api.websocket_command(
    {vol.Required("type"): f"{EXTRAS}/remember", vol.Required("extra"): ID, vol.Required("key"): KEY,
     vol.Required("value"): object}
)  # fmt: skip
@callback
def ws_remember(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """A small thing an extra wants to know again, on every screen. Not for who may only look."""
    from ..home import entities_of

    tars = _tars(hass)
    settings = tars.store.settings
    if not may_control(connection.user, entities_of(hass, settings) if settings else []):
        raise Unauthorized
    _answer(connection, msg, lambda: tars.extras.remember(msg["extra"], msg["key"], msg["value"]))


@callback
def _answer(connection: websocket_api.ActiveConnection, msg: dict[str, Any], do: Any) -> None:
    try:
        do()
    except WrongError as error:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, str(error))
    else:
        connection.send_result(msg["id"])


# ---------------------------------------------------------------- only for administrators


@websocket_api.websocket_command({vol.Required("type"): f"{EXTRAS}/list"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_list(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """All of them, also those nobody has switched on, and those with a mistake."""
    shelf = _shelf(hass)
    await shelf.async_look(force=True)
    connection.send_result(msg["id"], shelf.listed(_sign_in(connection)))


async def _change(connection: websocket_api.ActiveConnection, msg: dict[str, Any], shelf: Shelf, done: Any) -> None:
    """Do it and answer with how all of them are afterwards."""
    try:
        await done
    except WrongError as error:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_ALLOWED, str(error))
    else:
        connection.send_result(msg["id"], shelf.listed(_sign_in(connection)))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{EXTRAS}/turn", vol.Required("extra"): ID, vol.Required("on"): bool}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_turn(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    shelf = _shelf(hass)
    await _change(connection, msg, shelf, shelf.async_turn(msg["extra"], msg["on"]))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{EXTRAS}/set", vol.Required("extra"): ID, vol.Required("key"): KEY,
     vol.Required("value"): object}
)  # fmt: skip
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    shelf = _shelf(hass)
    await _change(connection, msg, shelf, shelf.async_set(msg["extra"], msg["key"], msg["value"]))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{EXTRAS}/place", vol.Required("extra"): ID, vol.Required("place"): vol.In(PLACES),
     vol.Required("shown"): bool}
)  # fmt: skip
@websocket_api.require_admin
@websocket_api.async_response
async def ws_place(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    shelf = _shelf(hass)
    await _change(connection, msg, shelf, shelf.async_place(msg["extra"], msg["place"], msg["shown"]))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{EXTRAS}/sort", vol.Required("place"): vol.In(PLACES),
     vol.Required("order"): vol.All([vol.Any(OURS, ID)], vol.Length(max=500))}
)  # fmt: skip
@websocket_api.require_admin
@websocket_api.async_response
async def ws_sort(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    shelf = _shelf(hass)
    await _change(connection, msg, shelf, shelf.async_sort(msg["place"], msg["order"]))


@callback
def async_register(hass: HomeAssistant) -> None:
    for command in (ws_extras, ws_remember, ws_list, ws_turn, ws_set, ws_place, ws_sort):
        websocket_api.async_register_command(hass, command)
