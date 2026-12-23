"""What the panel may ask and tell. Every command requires an administrator, checked here and not in the interface."""

from __future__ import annotations

import logging
from typing import Any

import probatio as vol

from homeassistant.components import websocket_api
from homeassistant.components.light import LightEntityFeature
from homeassistant.const import ATTR_ENTITY_ID, ATTR_SUPPORTED_FEATURES, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .inventory import async_inventory
from .names import name
from .runtime import Tars
from .store import ConflictError

_LOGGER = logging.getLogger(__name__)
CONFLICT = "conflict"
INVALID = "invalid_settings"
PAGE = vol.All(str, vol.Match(r"^[a-z]{2,20}(:[a-z]{2,20})?\Z"))


def _tars(hass: HomeAssistant) -> Tars:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    raise HomeAssistantError("TARS is not running")


def _saved(tars: Tars) -> dict[str, Any]:
    """What changes while somebody works on it."""
    store = tars.store
    return {
        "revision": store.revision,
        "settings": store.settings,
        "place": store.place,
        "undo": store.undo_label,
    }


@websocket_api.websocket_command({vol.Required("type"): "tars/get"})
@websocket_api.require_admin
@callback
def ws_get(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Everything the panel needs to begin."""
    connection.send_result(msg["id"], {"inventory": async_inventory(hass), **_saved(_tars(hass))})


@websocket_api.websocket_command({vol.Required("type"): "tars/subscribe"})
@websocket_api.require_admin
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Tell the panel when another device changed something."""
    tars = _tars(hass)

    @callback
    def changed() -> None:
        connection.send_event(msg["id"], _saved(tars))

    connection.subscriptions[msg["id"]] = tars.store.async_listen(changed)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tars/save",
        vol.Required("settings"): dict,
        vol.Required("revision"): int,
        vol.Optional("label", default=""): vol.All(str, vol.Length(max=200)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    tars = _tars(hass)
    try:
        await tars.store.async_save(msg["settings"], msg["revision"], msg["label"])
    except ConflictError:
        connection.send_error(msg["id"], CONFLICT, "Somebody else saved in between")
        return
    except vol.Invalid as error:
        # only where, never what: values may name people and rooms
        _LOGGER.warning("Settings refused at %s", "/".join(str(part) for part in error.path[:2]) or "the top")
        connection.send_error(msg["id"], INVALID, "The settings do not fit together")
        return
    connection.send_result(msg["id"], {"revision": tars.store.revision, "undo": tars.store.undo_label})


@websocket_api.websocket_command({vol.Required("type"): "tars/undo", vol.Required("revision"): int})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_undo(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    tars = _tars(hass)
    try:
        await tars.store.async_undo(msg["revision"])
    except ConflictError:
        connection.send_error(msg["id"], CONFLICT, "Somebody else saved in between")
        return
    connection.send_result(msg["id"], _saved(tars))


@websocket_api.websocket_command(
    {vol.Required("type"): "tars/place", vol.Required("page"): PAGE, vol.Optional("way"): vol.In(("self", "ai"))}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_place(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Remember the page. Only tars/start can finish the setup."""
    store = _tars(hass).store
    place = {**store.place, "page": msg["page"]} | ({"way": msg["way"]} if "way" in msg else {})
    if place != store.place:
        await store.async_set_place(place)
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "tars/start"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_start(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The person starts TARS. If a backup was wanted and fails, nothing starts."""
    tars = _tars(hass)
    if (settings := tars.store.settings) is None:
        connection.send_error(msg["id"], INVALID, "Nothing has been set up yet")
        return
    if settings["backup"] and not tars.store.started:
        try:
            await _async_backup(hass)
        except Exception as error:  # noqa: BLE001 - whatever went wrong, the person decides what happens now
            _LOGGER.warning("The backup before the start failed: %s", type(error).__name__)
            connection.send_error(msg["id"], "backup_failed", "The backup did not work")
            return
    await tars.store.async_set_place({**tars.store.place, "page": "done", "done": True})
    connection.send_result(msg["id"])


async def _async_backup(hass: HomeAssistant) -> None:
    """Home Assistant without its history, encrypted like all other backups if a key is set."""
    from homeassistant.components.backup import async_get_manager  # noqa: PLC0415 - not everybody has it loaded

    manager = async_get_manager(hass)
    await manager.async_create_backup(
        agent_ids=[next(iter(manager.local_backup_agents))],
        include_addons=None,
        include_all_addons=False,
        include_database=False,
        include_folders=None,
        include_homeassistant=True,
        name="TARS",
        password=manager.config.data.create_backup.password,
    )


@websocket_api.websocket_command(
    {vol.Required("type"): "tars/blink", vol.Required("devices"): vol.All([str], vol.Length(min=1, max=50))}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_blink(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Show which lamp is meant. Only lamps: a socket could have a freezer in it."""
    entities = [
        device["entities"]["main"]
        for device in async_inventory(hass)["devices"]
        if device["kind"] == "light" and device["id"] in msg["devices"]
    ]
    for entity_id in entities:
        state = hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            continue
        if state.attributes.get(ATTR_SUPPORTED_FEATURES, 0) & LightEntityFeature.FLASH:
            await hass.services.async_call("light", "turn_on", {ATTR_ENTITY_ID: entity_id, "flash": "short"})
        else:
            await hass.services.async_call("light", "toggle", {ATTR_ENTITY_ID: entity_id}, blocking=True)
            hass.loop.call_later(0.9, _toggle_back, hass, entity_id)
    connection.send_result(msg["id"], {"lamps": len(entities)})


@callback
def _toggle_back(hass: HomeAssistant, entity_id: str) -> None:
    hass.async_create_task(hass.services.async_call("light", "toggle", {ATTR_ENTITY_ID: entity_id}))


@websocket_api.websocket_command({vol.Required("type"): "tars/test_message"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_test_message(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    tars = _tars(hass)
    try:
        result = await tars.messages.async_notify(
            "normal", name("test_message", tars.store.language), title="TARS", tag="tars_test"
        )
    except HomeAssistantError as error:
        connection.send_error(msg["id"], "not_sent", type(error).__name__)
        return
    connection.send_result(msg["id"], result)


@callback
def async_register(hass: HomeAssistant) -> None:
    for command in (ws_get, ws_subscribe, ws_save, ws_undo, ws_place, ws_start, ws_blink, ws_test_message):
        websocket_api.async_register_command(hass, command)
