"""What the panel may ask and tell. Every command requires an administrator, checked here and not in the interface."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import probatio as vol
from homeassistant.components import websocket_api
from homeassistant.components.light import LightEntityFeature
from homeassistant.const import ATTR_ENTITY_ID, ATTR_SUPPORTED_FEATURES, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from . import proposal, report
from .ai import NothingWaiting
from .backup import async_backup
from .const import DOMAIN, PHASES
from .features.choreo import Choreo
from .features.modes import RoomModes
from .inventory import async_inventory
from .layers.sun import sunrise, sunset
from .names import name
from .runtime import Tars
from .settings import LONGEST, MOMENT, ROOM_MODE
from .store import ConflictError

_LOGGER = logging.getLogger(__name__)
CONFLICT = "conflict"
INVALID = "invalid_settings"
NOT_SAVED = "not_saved"
PAGE = vol.All(str, vol.Match(r"^[a-z]{2,20}(:[a-z]{2,20})?\Z"))
PROPOSAL = vol.All(str, vol.Length(min=1, max=40))


def _each_once(parts: list[str]) -> list[str]:
    if len(set(parts)) != len(parts):
        raise vol.Invalid("contains the same part twice")
    return parts


PARTS = vol.All([vol.In(proposal.PARTS)], vol.Length(min=1), _each_once)
SEAL = vol.All(str, vol.Match(r"^[0-9a-f]{64}\Z"))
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
        "proposal": tars.ai.proposal_view(),
        "ai": tars.ai.view(),
    }


@callback
def _sun(hass: HomeAssistant) -> dict[str, int | None]:
    """When it rises and sets today, in minutes of the day, so that the settings can say what that means for the light."""
    today = dt_util.now().date()

    def minute(moment: datetime | None) -> int | None:
        return None if moment is None else (local := dt_util.as_local(moment)).hour * 60 + local.minute

    return {"rise": minute(sunrise(hass, today)), "set": minute(sunset(hass, today))}


@websocket_api.websocket_command({vol.Required("type"): "tars/get"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_get(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Everything the panel needs to begin."""
    tars = _tars(hass)
    others = await tars.others.async_look(async_inventory(hass))
    # looking took a while: the devices have to be those the proposal speaks of
    connection.send_result(msg["id"], {"inventory": async_inventory(hass) | others | {"sun": _sun(hass)}, **_saved(tars)})


@websocket_api.websocket_command({vol.Required("type"): "tars/subscribe"})
@websocket_api.require_admin
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Tell the panel when another device changed something."""
    tars = _tars(hass)

    @callback
    def changed() -> None:
        connection.send_event(msg["id"], _saved(tars))

    stops = [source.async_listen(changed) for source in (tars.store, tars.others, tars.start_page, tars.ai)]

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
        beside = await tars.store.async_undo(msg["revision"])
    except ConflictError:
        connection.send_error(msg["id"], CONFLICT, "Somebody else saved in between")
        return
    if beside and (scenes := beside.get("scenes")):
        await tars.scenes.async_take_back(scenes["before"], scenes["after"])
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


@websocket_api.websocket_command({vol.Required("type"): "tars/ai", vol.Required("copy"): bool})
@websocket_api.require_admin
@callback
def ws_ai(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The text a person gives to their AI."""
    tars = _tars(hass)
    if tars.store.settings is None:
        connection.send_error(msg["id"], "not_possible", "Nothing has been set up yet")
        return
    connection.send_result(msg["id"], {"text": tars.ai.text(msg["copy"])})


@websocket_api.websocket_command({vol.Required("type"): "tars/proposal/paste", vol.Required("text"): str})
@websocket_api.require_admin
@callback
def ws_proposal_paste(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The answer of an AI, carried over by a person. The problems are for that AI."""
    tars = _tars(hass)
    try:
        changes = proposal.read(msg["text"])
    except proposal.Refused as refused:
        connection.send_result(msg["id"], {"ok": False, "readable": False, "problems": refused.problems})
        return
    problems, _ = tars.ai.propose(changes, "copy")
    connection.send_result(msg["id"], {"ok": not problems, "readable": True, "problems": problems})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "tars/proposal/accept",
        vol.Required("proposal"): PROPOSAL,
        vol.Required("revision"): int,
        vol.Required("parts"): PARTS,
        vol.Required("seal"): SEAL,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_proposal_accept(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """The yes of a person to exactly the result they have seen. An AI can't give it."""
    tars = _tars(hass)
    try:
        await tars.ai.async_accept(msg["proposal"], msg["revision"], msg["parts"], msg["seal"])
    except NothingWaiting:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "No proposal is waiting")
        return
    except ConflictError:
        connection.send_error(msg["id"], CONFLICT, "The settings or the proposal have changed in between")
        return
    except proposal.Refused, vol.Invalid:
        _LOGGER.warning("A proposal no longer fits the settings")
        connection.send_error(msg["id"], INVALID, "The proposal does not fit any more")
        return
    except HomeAssistantError:
        connection.send_error(msg["id"], NOT_SAVED, "Home Assistant could not write the settings")
        return
    tars.others.follow(connection.user.id)
    connection.send_result(msg["id"], {"revision": tars.store.revision, "undo": tars.store.undo_label})


@websocket_api.websocket_command({vol.Required("type"): "tars/proposal/decline", vol.Optional("proposal"): PROPOSAL})
@websocket_api.require_admin
@callback
def ws_proposal_decline(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    tars = _tars(hass)
    try:
        tars.ai.decline(msg.get("proposal"))
    except NothingWaiting:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "No proposal is waiting")
        return
    except ConflictError:
        connection.send_error(msg["id"], CONFLICT, "Another proposal has come in between")
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "tars/ai/open"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ai_open(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    tars = _tars(hass)
    if not await tars.ai.async_open():
        connection.send_error(msg["id"], "not_possible", "The entrance could not be opened")
        return
    connection.send_result(msg["id"], tars.ai.view())


@websocket_api.websocket_command({vol.Required("type"): "tars/proposal/back", vol.Required("proposal"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_proposal_back(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Somebody takes back a proposal: its scenes as well, unless one of them has changed since."""
    connection.send_result(msg["id"], {"scenes": await _tars(hass).ai.async_back(msg["proposal"])})


@websocket_api.websocket_command({vol.Required("type"): "tars/ai/allow", vol.Required("whole"): bool})
@websocket_api.require_admin
@callback
def ws_ai_allow(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Whether an AI may also see and set people, guests and cameras. An AI can't allow that itself."""
    tars = _tars(hass)
    tars.ai.async_allow(msg["whole"])
    connection.send_result(msg["id"], tars.ai.view())


@websocket_api.websocket_command({vol.Required("type"): "tars/ai/close"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ai_close(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Only the entrance TARS opened itself. Any other one belongs to the person."""
    tars = _tars(hass)
    if not await tars.ai.async_close() and tars.ai.entrance == "open":
        connection.send_error(msg["id"], "not_possible", "TARS has not opened this entrance")
        return
    connection.send_result(msg["id"], tars.ai.view())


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


def _modes(hass: HomeAssistant) -> RoomModes:
    modes = _tars(hass).features["modes"]
    assert isinstance(modes, RoomModes)
    return modes


@websocket_api.websocket_command({vol.Required("type"): "tars/mode/try", vol.Required("mode"): dict})
@websocket_api.require_admin
@callback
def ws_mode_try(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The light of a room mode as it is in the settings right now, saved or not. The mode itself stays off."""
    try:
        mode = ROOM_MODE(msg["mode"])
    except vol.Invalid as error:
        _LOGGER.warning("Room mode refused at %s", "/".join(str(part) for part in error.path[:2]) or "the top")
        connection.send_error(msg["id"], INVALID, "The room mode does not fit together")
        return
    if _modes(hass).try_out(mode, connection.context(msg)):
        connection.send_result(msg["id"])
    else:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "There is no lamp to switch right now")


@websocket_api.websocket_command({vol.Required("type"): "tars/mode/back"})
@websocket_api.require_admin
@callback
def ws_mode_back(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The lamps as they were before the first try."""
    _modes(hass).back(connection.context(msg))
    connection.send_result(msg["id"])


@callback
@websocket_api.websocket_command({vol.Required("type"): "tars/report"})
@websocket_api.require_admin
@callback
def ws_report(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What helps to find a mistake, without a name or an address. It goes nowhere: the person copies it."""
    connection.send_result(msg["id"], {"text": report.async_text(hass, _tars(hass))})


def async_register(hass: HomeAssistant) -> None:
    for command in (
        ws_get, ws_subscribe, ws_save, ws_undo, ws_place, ws_start, ws_start_page, ws_replace, ws_blink,
        ws_test_message, ws_report,
        ws_moment_try, ws_moment_back, ws_moment_look, ws_mode_try, ws_mode_back,
        ws_ai, ws_ai_open, ws_ai_allow, ws_ai_close, ws_proposal_paste, ws_proposal_accept, ws_proposal_decline, ws_proposal_back,
    ):  # fmt: skip
        websocket_api.async_register_command(hass, command)
