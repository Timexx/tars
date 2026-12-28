"""Actions for your own automations: tars.hold, tars.release, tars.notify, tars.play and tars.record."""

from __future__ import annotations

from typing import Any, Final, cast

import probatio as vol
from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import Context, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv

from .cameras.who import Refused, may_watch
from .const import DOMAIN, HOLDS, LEVELS, SERVICE_HOLD, SERVICE_NOTIFY, SERVICE_RELEASE
from .features.camera import Camera
from .features.choreo import Choreo
from .home import entities_of, lamps_in
from .rights import may_control
from .runtime import Tars

SERVICE_PLAY: Final = "play"
SERVICE_RECORD: Final = "record"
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
PLAY = vol.All(
    vol.Schema(
        {
            vol.Exclusive("moment", "what"): cv.string,
            vol.Exclusive("room", "what"): ROOMS,
            vol.Optional("on", default=True): cv.boolean,
        }
    ),
    cv.has_at_least_one_key("moment", "room"),
)
RECORD = vol.Schema(
    {
        vol.Required("place"): vol.All(cv.string, vol.Length(min=1, max=100)),
        vol.Optional("camera"): cv.entity_ids,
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
def _play_moment(tars: Tars, call: ServiceCall, user: User | None, by: Context | None) -> None:
    choreo = cast(Choreo, tars.features["choreo"])
    if not choreo.active:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="moments_off")
    # by its id, or by the name people gave it
    wanted: str = call.data["moment"]
    moments = choreo.options["moments"]
    found = next((each["id"] for each in moments if each["id"] == wanted), None) or next(
        (each["id"] for each in moments if each["name"].casefold() == wanted.casefold()), None
    )
    if found is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_moment", translation_placeholders={"moment": wanted}
        )
    lamps: list[str] | None = None
    if user:
        lamps = _mine(tars, user, choreo.lamps_of(found))
        if not lamps:
            raise Unauthorized(context=call.context, permission=POLICY_CONTROL)
    choreo.play(found, call.data["on"], by=by, lamps=lamps)


@callback
def _play_rooms(tars: Tars, call: ServiceCall, user: User | None, by: Context | None) -> None:
    choreo = cast(Choreo, tars.features["choreo"])
    rooms = _rooms(tars, call.data["room"])
    wanted = {room: tars.things.lamps(room) for room in rooms}
    if user:
        wanted = {room: _mine(tars, user, lamps) for room, lamps in wanted.items()}
        # all or nothing: every room is checked before the first one is switched
        if not all(wanted.values()):
            raise Unauthorized(context=call.context, permission=POLICY_CONTROL)
    for room, lamps in wanted.items():
        choreo.whole_room(room, call.data["on"], by=by, lamps=lamps)


@callback
def _mine(tars: Tars, user: User, lamps: list[str]) -> list[str]:
    """Those of these lamps that this person may switch."""
    return [lamp for lamp in lamps if (entity := tars.things.entity(lamp)) and may_control(user, [entity])]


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

    async def play(call: ServiceCall) -> None:
        user = await _person(hass, call)
        tars = _running(hass)
        if not tars.store.started:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_ready")
        # a person, also one whose button an automation only passes on. Any other automation respects a hold.
        by = call.context if user or tars.automatic.behind(call.context) == "hand" else None
        (_play_moment if "moment" in call.data else _play_rooms)(tars, call, user, by)

    async def record(call: ServiceCall) -> None:
        user = await _person(hass, call)
        tars = _running(hass)
        # whoever may not see the cameras can't make them film either
        if user and not may_watch(hass, tars.store, user):
            raise Unauthorized(context=call.context, permission=POLICY_CONTROL)
        camera = cast(Camera, tars.features["camera"])
        if not camera.active:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="cameras_off")
        chosen = {each["entity"]: each["id"] for each in camera.view()}
        wanted: list[str] | None = call.data.get("camera")
        if missing := [entity_id for entity_id in wanted or () if entity_id not in chosen]:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_camera",
                translation_placeholders={"camera": missing[0]},
            )
        try:
            camera.record(call.data["place"], None if wanted is None else [chosen[each] for each in wanted])
        except Refused as refused:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="cameras_off" if refused.why == "off" else "no_camera_now"
            ) from None

    hass.services.async_register(DOMAIN, SERVICE_RECORD, record, RECORD)
    hass.services.async_register(DOMAIN, SERVICE_PLAY, play, PLAY)
    hass.services.async_register(DOMAIN, SERVICE_HOLD, hold, HOLD)
    hass.services.async_register(DOMAIN, SERVICE_RELEASE, release, RELEASE)
    hass.services.async_register(DOMAIN, SERVICE_NOTIFY, notify, NOTIFY)
