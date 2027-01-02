"""Actions for your own automations: tars.hold, tars.release, tars.notify, tars.light, tars.home, tars.play, tars.day
and tars.record. What they promise is in docs/build.md."""

from __future__ import annotations

from typing import Any, Final, cast

import probatio as vol
from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.core import Context, HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv

from .cameras.who import Refused, may_watch
from .const import (
    DOMAIN,
    HOLDS,
    LEVELS,
    SERVICE_DAY,
    SERVICE_HOLD,
    SERVICE_HOME,
    SERVICE_LIGHT,
    SERVICE_NOTIFY,
    SERVICE_RELEASE,
)
from .extras.outline import outline
from .features.camera import Camera
from .features.choreo import Choreo
from .home import entities_of, home_of, lamps_in, may_turn_day
from .rights import EVERYTHING, may, may_control
from .runtime import Tars

SERVICE_PLAY: Final = "play"
SERVICE_RECORD: Final = "record"
ROOMS = vol.All(cv.ensure_list, [cv.string])
HOLD = vol.Schema(
    {
        vol.Required("room"): ROOMS,
        vol.Exclusive("until", "end"): vol.Any(vol.In(HOLDS), cv.time),
        vol.Exclusive("while", "end"): cv.entity_id,
    }
)


def address(value: Any) -> str:
    """A page of Home Assistant, or one on the internet. Nothing else, such as `javascript:`."""
    text = cv.string(value).strip()
    if len(text) > 500 or not (text.startswith(("https://", "http://")) or (text[:1] == "/" and text[1:2] not in "/\\")):
        raise vol.Invalid("has to begin with / or https://")
    return text


BUTTON = vol.Schema(
    {
        vol.Required("id"): vol.All(cv.string, vol.Length(min=1, max=60)),
        vol.Required("title"): vol.All(cv.string, vol.Length(min=1, max=40)),
        # also on a locked phone, whoever holds it
        vol.Optional("locked", default=False): cv.boolean,
    }
)
RELEASE = vol.Schema({vol.Optional("room"): ROOMS})
NOTIFY = vol.Schema(
    {
        vol.Required("level"): vol.In(LEVELS),
        vol.Required("message"): vol.All(cv.string, vol.Length(min=1, max=1000)),
        vol.Optional("title"): vol.All(cv.string, vol.Length(max=200)),
        vol.Optional("people"): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional("tag"): vol.All(cv.string, vol.Length(max=100)),
        vol.Optional("open"): address,
        vol.Optional("buttons"): vol.All(cv.ensure_list, [BUTTON], vol.Length(max=3)),
    }
)
LIGHT = vol.All(
    vol.Schema(
        {
            vol.Optional("lamps"): vol.All(cv.ensure_list, [cv.string], vol.Length(max=500)),
            vol.Optional("room"): ROOMS,
            vol.Optional("on", default=True): cv.boolean,
            vol.Optional("level"): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
            vol.Exclusive("kelvin", "shade"): vol.All(vol.Coerce(int), vol.Range(min=1000, max=12000)),
            vol.Exclusive("rgb", "shade"): vol.All(
                [vol.All(vol.Coerce(int), vol.Range(min=0, max=255))], vol.Length(min=3, max=3)
            ),
            vol.Optional("seconds"): vol.All(vol.Coerce(float), vol.Range(min=0, max=3600)),
        }
    ),
    cv.has_at_least_one_key("lamps", "room"),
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
DAY = vol.Schema(
    {
        vol.Required("to"): vol.In(("night", "up", "plan")),
        # of a night that begins early: what is on stays on until its usual time
        vol.Optional("keep_lights", default=False): cv.boolean,
    }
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
def _lamps(tars: Tars, wanted: list[str]) -> list[str]:
    """Lamps by their entity, by their id in TARS or by the name people gave them."""
    known: dict[str, str] = {}
    for lamp in tars.things.lamps():
        known.setdefault(tars.things.name(lamp).casefold(), lamp)
        if entity := tars.things.entity(lamp):
            known[entity] = lamp
        known[lamp] = lamp
    found = [known.get(item) or known.get(item.casefold()) for item in wanted]
    if missing := [item for item, lamp in zip(wanted, found, strict=True) if lamp is None]:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="unknown_lamp", translation_placeholders={"lamp": missing[0]}
        )
    return [lamp for lamp in found if lamp]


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
        if (entity_id := call.data.get("while")) is None:
            await tars.hold.async_hold(rooms, call.data.get("until"))
            return
        if user and not may(user, entity_id):
            raise Unauthorized(context=call.context, permission=POLICY_READ)
        if not tars.hold.whiles.hold(rooms, entity_id):
            state = hass.states.get(entity_id)
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="nothing_on",
                translation_placeholders={"name": state.name if state else entity_id},
            )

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
        data |= {"url": data.pop("open", None), "own": data.pop("buttons", ())}
        await tars.messages.async_notify(data.pop("level"), data.pop("message"), **data)

    async def light(call: ServiceCall) -> None:
        user = await _person(hass, call)
        tars = _running(hass)
        if not tars.store.started:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_ready")
        data = call.data
        lamps = _lamps(tars, data.get("lamps", []))
        lamps += [lamp for room in _rooms(tars, data.get("room", [])) for lamp in tars.things.lamps(room)]
        lamps = list(dict.fromkeys(lamps))
        if user and not (lamps := _mine(tars, user, lamps)):
            raise Unauthorized(context=call.context, permission=POLICY_CONTROL)
        goal: dict[str, Any] = {key: data[key] for key in ("kelvin", "rgb") if key in data}
        if "level" in data or goal:
            # only a colour: as bright as the day wants it
            goal |= {"bri": data["level"]} if "level" in data else {"day": 100}
        # as with `play`: a person may always, any other automation respects a hold
        by = call.context if user or tars.automatic.behind(call.context) == "hand" else None
        choreo = cast(Choreo, tars.features["choreo"])
        choreo.light_up(lamps, data["on"], goal or None, data.get("seconds"), by=by)

    async def home(call: ServiceCall) -> ServiceResponse:
        user = await _person(hass, call)
        return outline(home_of(_running(hass), hass, user or EVERYTHING))

    async def play(call: ServiceCall) -> None:
        user = await _person(hass, call)
        tars = _running(hass)
        if not tars.store.started:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_ready")
        # a person, also one whose button an automation only passes on. Any other automation respects a hold.
        by = call.context if user or tars.automatic.behind(call.context) == "hand" else None
        (_play_moment if "moment" in call.data else _play_rooms)(tars, call, user, by)

    async def day(call: ServiceCall) -> None:
        user = await _person(hass, call)
        tars = _running(hass)
        if user and not may_turn_day(hass, user):
            raise Unauthorized(context=call.context, permission=POLICY_CONTROL)
        if not tars.store.started:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_ready")
        # nothing to do is fine: whoever says good night twice does not want to hear about it
        tars.day.turn(call.data["to"], keep=call.data["keep_lights"])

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
    hass.services.async_register(DOMAIN, SERVICE_DAY, day, DAY)
    hass.services.async_register(DOMAIN, SERVICE_LIGHT, light, LIGHT)
    hass.services.async_register(
        DOMAIN, SERVICE_HOME, home, vol.Schema({}), supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(DOMAIN, SERVICE_HOLD, hold, HOLD)
    hass.services.async_register(DOMAIN, SERVICE_RELEASE, release, RELEASE)
    hass.services.async_register(DOMAIN, SERVICE_NOTIFY, notify, NOTIFY)
