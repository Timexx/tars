"""What the panel may ask and tell. Every command requires an administrator, checked here and not in the interface."""

from __future__ import annotations

import logging
from typing import Any

import probatio as vol
from homeassistant.components import websocket_api
from homeassistant.components.light import LightEntityFeature
from homeassistant.const import ATTR_ENTITY_ID, ATTR_SUPPORTED_FEATURES, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .backup import async_backup
from .const import DOMAIN, PHASES
from .features.choreo import Choreo
from .inventory import async_inventory
from .names import name
from .runtime import Tars
from .settings import LONGEST, MOMENT
from .store import ConflictError

_LOGGER = logging.getLogger(__name__)
CONFLICT = "conflict"
INVALID = "invalid_settings"
NOT_SAVED = "not_saved"
PAGE = vol.All(str, vol.Match(r"^[a-z]{2,20}(:[a-z]{2,20})?\Z"))
LAMPS = vol.All([vol.All(str, vol.Length(min=1, max=255))], vol.Length(max=500))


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
        "others": tars.others.view(),
        "start_page": tars.start_page.view(),
    }


@websocket_api.websocket_command({vol.Required("type"): "tars/get"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_get(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Everything the panel needs to begin."""
    tars = _tars(hass)
    inventory = async_inventory(hass)
    inventory |= await tars.others.async_look(inventory)
    connection.send_result(msg["id"], {"inventory": inventory, **_saved(tars)})


@websocket_api.websocket_command({vol.Required("type"): "tars/subscribe"})
@websocket_api.require_admin
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Tell the panel when another device changed something."""
    tars = _tars(hass)

    @callback
    def changed() -> None:
        connection.send_event(msg["id"], _saved(tars))

    stops = [source.async_listen(changed) for source in (tars.store, tars.others, tars.start_page)]

    @callback
    def leave() -> None:
        for stop in stops:
            stop()

    connection.subscriptions[msg["id"]] = leave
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
    except HomeAssistantError:
        connection.send_error(msg["id"], NOT_SAVED, "Home Assistant could not write the settings")
        return
    tars.others.follow(connection.user.id)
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
    tars.others.follow(connection.user.id)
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
            await async_backup(hass)
            tars.others.handover.note_backup()
        except Exception as error:
            _LOGGER.warning("The backup before the start failed: %s", type(error).__name__)
            connection.send_error(msg["id"], "backup_failed", "The backup did not work")
            return
    await tars.store.async_set_place({**tars.store.place, "page": "done", "done": True})
    tars.others.follow(connection.user.id)
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "tars/start_page", vol.Required("on"): bool})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_start_page(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The answer of a person: whether Home Assistant opens with TARS. An AI can't give it."""
    tars = _tars(hass)
    if not tars.store.started or not tars.start_page.possible:
        connection.send_error(msg["id"], "not_possible", "This is not possible right now")
        return
    await tars.start_page.async_set(msg["on"], connection.user.id)
    connection.send_result(msg["id"], tars.start_page.view())


@websocket_api.websocket_command(
    {vol.Required("type"): "tars/replace", vol.Required("found"): vol.All(str, vol.Length(min=1, max=255))}
)
@websocket_api.require_admin
@callback
def ws_replace(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Once more, for one that did not work or was switched on again. The yes itself lies in the settings."""
    ok = _tars(hass).others.try_again(msg["found"], connection.user.id)
    connection.send_result(msg["id"], {"ok": ok})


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
    context = connection.context(msg)  # in the name of the person, so that history doesn't show a stranger
    for entity_id in entities:
        state = hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            continue
        if state.attributes.get(ATTR_SUPPORTED_FEATURES, 0) & LightEntityFeature.FLASH:
            await hass.services.async_call(
                "light", "turn_on", {ATTR_ENTITY_ID: entity_id, "flash": "short"}, context=context
            )
        else:
            await hass.services.async_call(
                "light", "toggle", {ATTR_ENTITY_ID: entity_id}, blocking=True, context=context
            )
            hass.loop.call_later(0.9, _toggle_back, hass, entity_id, context)
    connection.send_result(msg["id"], {"lamps": len(entities)})


@callback
def _toggle_back(hass: HomeAssistant, entity_id: str, context: Context) -> None:
    hass.async_create_task(hass.services.async_call("light", "toggle", {ATTR_ENTITY_ID: entity_id}, context=context))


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


def _choreo(hass: HomeAssistant) -> Choreo:
    choreo = _tars(hass).features["choreo"]
    assert isinstance(choreo, Choreo)
    return choreo


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tars/moment/try",
        vol.Required("moment"): dict,
        vol.Required("on"): bool,
        # milliseconds
        vol.Optional("from", default=0): vol.All(vol.Any(int, float), vol.Range(min=0, max=LONGEST)),
        vol.Optional("phase"): vol.In(PHASES),
    }
)
@websocket_api.require_admin
@callback
def ws_moment_try(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Play what is in the editor right now, saved or not."""
    choreo = _choreo(hass)
    try:
        moment = MOMENT(msg["moment"])
    except vol.Invalid as error:
        # only where, never what, as with the settings
        _LOGGER.warning("Light moment refused at %s", "/".join(str(part) for part in error.path[:2]) or "the top")
        connection.send_error(msg["id"], INVALID, "The light moment does not fit together")
        return
    if choreo.try_out(moment, msg["on"], msg["from"], connection.context(msg), msg.get("phase")):
        connection.send_result(msg["id"])
    else:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "There is nothing to play right now")


@websocket_api.websocket_command({vol.Required("type"): "tars/moment/back"})
@websocket_api.require_admin
@callback
def ws_moment_back(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The lamps as they were before the first try."""
    _choreo(hass).back(connection.context(msg))
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "tars/moment/look", vol.Required("lamps"): LAMPS})
@websocket_api.require_admin
@callback
def ws_moment_look(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """How these lamps look right now, as goals of a moment."""
    connection.send_result(msg["id"], _choreo(hass).look(msg["lamps"]))


@callback
def async_register(hass: HomeAssistant) -> None:
    for command in (
        ws_get, ws_subscribe, ws_save, ws_undo, ws_place, ws_start, ws_start_page, ws_replace, ws_blink, ws_test_message,
        ws_moment_try, ws_moment_back, ws_moment_look,
    ):  # fmt: skip
        websocket_api.async_register_command(hass, command)
