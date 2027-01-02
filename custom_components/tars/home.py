"""The home as everybody who is signed in gets it: rooms, devices and what is going on.

Its twin is `Home` in frontend/src/core/home.ts, tests/tars/test_home.py keeps them the same. Nobody is told about a
device they may not see, so the document is put together for each person. What the devices are doing is not in it, the
interface has that from the states of Home Assistant.
"""

from __future__ import annotations

import unicodedata
from asyncio import TimerHandle
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any

import probatio as vol
from homeassistant.auth import EVENT_USER_UPDATED
from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, EVENT_STATE_CHANGED
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .cameras.who import may_watch
from .const import DAY_START, DOMAIN, MODES
from .features import Feature
from .features.choreo import Choreo
from .features.evening import Evening
from .features.guard import Guard
from .features.modes import RoomModes
from .features.timer import Timer
from .features.wake import Wake
from .inventory import async_inventory, matters
from .layers.automatic import counts_as_lamp, lamp_entity
from .proposal import clean
from .rights import may, may_control
from .runtime import Tars
from .scenes import scenes_of
from .scenes import shown as scenes_shown
from .settings import MAX_ITEMS, NAME, Settings

# the first part of the names of the commands
HOME = f"{DOMAIN}/home"
# seconds between two looks at the home, however much happens
PAUSE = 0.25
AHEAD = timedelta(hours=24)
MOST_PHASES = 6
# where Memory keeps the colours of the rooms
TONES = "tones"
MOST_TONES = 8
# minutes
LONGEST_TIMER = 720
# the icon of a room that is outside, as the setup gives it
GARDEN = "mdi:flower-outline"
MEASURED = frozenset({"temperature", "humidity"})

type Json = dict[str, Any]


# ---------------------------------------------------------------- rights


@callback
def lamps_in(hass: HomeAssistant, settings: Settings, room: str) -> list[str]:
    """The entities TARS switches in this room."""
    return [
        entity_id
        for lamp, placed in settings["devices"].items()
        if placed.get("room") == room and not placed.get("hidden") and (entity_id := lamp_entity(hass, settings, lamp))
    ]


@callback
def entities_of(hass: HomeAssistant, settings: Settings) -> list[str]:
    """Everything TARS shows or switches."""
    registry = er.async_get(hass)
    found: list[str] = []
    for device, placed in settings["devices"].items():
        if placed.get("hidden"):
            continue
        if entry := registry.async_get(device):
            found.append(entry.entity_id)
        elif hass.states.get(device):
            found.append(device)
    return found


# ---------------------------------------------------------------- the document


@callback
def home_of(tars: Tars | None, hass: HomeAssistant, user: User) -> Json:
    """`Home` of home.ts for this person. Without settings, or while TARS is not running, an empty one."""
    language = (tars.store.language if tars else None) or ("de" if hass.config.language.startswith("de") else "en")
    home: Json = {
        "name": hass.config.location_name,
        "language": language,
        "started": bool(tars and tars.store.started),
        "admin": user.is_admin,
        "zone": hass.config.time_zone,
        "unit": hass.config.units.temperature_unit,
        "floors": [],
        "rooms": [],
        "devices": [],
        "modes": {},
        "day": None,
        "light": None,
        "why": {},
        "messages": [],
        "timers": {},
        "wake": None,
        "evening": None,
        "blinds": {},
        "air": {},
        "band": None,
        "outside": None,
        "away": None,
        "guard": None,
        "moments": [],
        "roomModes": [],
        "guests": None,
        "offer": None,
        "picture": None,
    }
    if tars is None or (settings := tars.store.settings) is None:
        return home

    watch = hass.data.get(DATA)
    found = watch.inventory() if watch else async_inventory(hass)
    devices = _devices(settings, found, user, watches=may_watch(hass, tars.store, user))
    glow = tars.day.light
    home |= {
        "floors": [{"id": floor["id"], "name": floor["name"]} for floor in settings["floors"]],
        "rooms": _rooms(tars, hass, settings, found, devices, user),
        "devices": devices,
        "modes": _modes(tars, hass, settings, user),
        "day": _day(tars, settings, user),
        "light": {"level": glow.level, "kelvin": glow.kelvin} if glow else None,
        "why": {device["id"]: why for device in devices if (why := tars.automatic.why(device["id"]))},
        "outside": _outside(hass, settings, devices, user),
        "picture": _picture(tars, settings, user),
        "blinds": {device["id"]: run for device in devices if (run := tars.blinds.journey(device["id"]))},
    }
    for device in devices:
        if device["kind"] == "cover" and (seconds := tars.blinds.seconds(device["id"])):
            device["seconds"] = seconds
    for feature in tars.features.values():
        home |= feature.shown(partial(may, user))
    # what TARS suggests to those who decide, until they have answered
    if user.is_admin and tars.store.started:
        if tars.ai.waiting:
            home["offer"] = "proposal"
        elif tars.start_page.possible and not tars.start_page.asked:
            home["offer"] = "start_page"
    # messages belong to the home, not to one device: who may see nothing of it gets none
    if user.is_admin or devices or user.permissions.access_all_entities(POLICY_READ):
        shown = ("id", "level", "title", "message", "at", "open", "buttons", *(("report",) if may_watch(hass, tars.store, user) else ()))
        home["messages"] = [
            {key: item[key] for key in shown if key in item}
            for item in tars.messages.items
            if user.is_admin or not item.get("admins")
        ]
    return home


def _is_lamp(device: Mapping[str, Any], placed: Mapping[str, Any]) -> bool:
    return device["kind"] in ("light", "plug") and counts_as_lamp(device["entities"]["main"], placed)


def _devices(settings: Settings, found: Json, user: User, *, watches: bool = False) -> list[Json]:
    """The devices of the settings that are there, that are not hidden and that this person may see.

    Cameras only for `watches`: who may see them is chosen in TARS, see docs/cameras.md.
    """
    rooms = {room["id"] for room in settings["rooms"]}
    timed = settings["options"]["timer"]["devices"] if settings["features"]["timer"] else ()
    devices: list[Json] = []
    for device in found["devices"]:
        placed = settings["devices"].get(device["id"])
        if placed is None or placed.get("hidden") or not may(user, device["entities"]["main"]):
            continue
        if device["kind"] == "camera" and not watches:
            continue
        shown: Json = {
            "id": device["id"],
            "name": placed.get("name") or device["name"],
            "kind": device["kind"],
            "light": _is_lamp(device, placed),
            "entities": {role: entity_id for role, entity_id in device["entities"].items() if may(user, entity_id)},
        }
        if placed.get("room") in rooms:
            shown["room"] = placed["room"]
        if device["id"] in timed and not shown["light"]:
            shown["timer"] = True
        if can := device.get("can"):
            shown["can"] = can
        if segments := [entity_id for entity_id in device.get("segments", ()) if may(user, entity_id)]:
            shown["segments"] = segments
        devices.append(shown)
    return sorted(devices, key=lambda device: (device["name"].casefold(), device["id"]))


def _rooms(
    tars: Tars, hass: HomeAssistant, settings: Settings, found: Json, devices: list[Json], user: User
) -> list[Json]:
    scenes = scenes_of(hass, settings, found, tars.scenes.saved)
    inside: dict[str, set[str]] = {room["id"]: set() for room in settings["rooms"]}
    for device in devices:
        if room_id := device.get("room"):
            inside[room_id].add(device["id"])
    holds, kept = tars.hold.holds, tars.hold.kept
    tones = tars.memory.get(TONES) or {}
    by_itself = tars.rooms()
    rooms: list[Json] = []
    for room in settings["rooms"]:
        here = inside[room["id"]]
        shown: Json = {
            "id": room["id"],
            "name": room["name"],
            "icon": room["icon"],
            "groups": [
                {"id": group["id"], "name": group["name"], "devices": members}
                for group in room["groups"]
                if (members := [device for device in group["devices"] if device in here])
            ],
            "scenes": scenes_shown(
                scenes.get(room["id"], ()), tars.scenes.places(room["id"]), partial(may, user), inside
            ),
            "automatic": room["id"] in by_itself,
            "tones": tones.get(room["id"], []),
        }
        if floor := room.get("floor"):
            shown["floor"] = floor
        if end := holds.get(room["id"]):
            shown["hold"] = dt_util.as_local(end).isoformat()
        if found_kept := kept.get(room["id"]):
            # what it is called only for who may see it
            name, entity_id = found_kept
            shown["kept"] = name if entity_id is None or may(user, entity_id) else ""
        rooms.append(shown)
    return rooms


def _outside(hass: HomeAssistant, settings: Settings, devices: list[Json], user: User) -> Json | None:
    """Where the air outside is measured: best by something in the garden, else by the weather report.

    The garden may not know both values, and a thermometer in the sun does not fit the humidity of a report. So the
    report comes along whole, for the interface to reckon the water in the air from one of the two.
    """
    report = None
    if reports := [state for state in hass.states.async_all("weather") if may(user, state.entity_id)]:
        # one that knows both, else at least the temperature
        best = min(
            reports,
            key=lambda state: (
                not all(role in state.attributes for role in MEASURED),
                "temperature" not in state.attributes,
                state.entity_id,
            ),
        )
        report = {role: f"{best.entity_id}@{role}" for role in sorted(MEASURED)}
    for room in settings["rooms"]:
        if room["icon"] != GARDEN:
            continue
        here = [device["entities"] for device in devices if device.get("room") == room["id"]]
        # who knows both comes first
        here.sort(key=lambda entities: len(MEASURED & entities.keys()), reverse=True)
        if here and (found := {role: here[0][role] for role in sorted(MEASURED & here[0].keys())}):
            return {"room": room["id"], **found} | ({"report": report} if report else {})
    return report


def _picture(tars: Tars, settings: Settings, user: User) -> Json | None:
    """The chosen picture, and what of the sky it shows."""
    look, sky = settings["look"], tars.sky
    if look["picture"] == "none":
        return None
    return {
        "is": look["picture"],
        "animals": look["animals"],
        "sky": sky.light,
        # snow comes from a weather report, which not everybody may see
        "snow": sky.snow if sky.report and may(user, sky.report) else None,
        "sun": sky.sun if look["picture"] == "arc" else None,
    }


@callback
def _new_weather(data: Mapping[str, Any]) -> bool:
    """For events of new states: whether a weather report came, went, or can be reached again."""
    if not data["entity_id"].startswith("weather."):
        return False
    old, new = data["old_state"], data["new_state"]
    return old is None or new is None or any((role in old.attributes) != (role in new.attributes) for role in MEASURED)


def _modes(tars: Tars, hass: HomeAssistant, settings: Settings, user: User) -> Json:
    """The modes this home uses, with the switch behind each, which may have been renamed."""
    registry = er.async_get(hass)
    modes: Json = {}
    for mode in MODES:
        if not settings["house"]["modes"][mode]:
            continue
        entity_id = registry.async_get_entity_id("switch", DOMAIN, mode)
        if entity_id is None or registry.entities[entity_id].disabled or not may(user, entity_id):
            continue
        modes[mode] = {"entity": entity_id, "on": tars.mode.is_on(mode)}
    return modes


def may_turn_day(hass: HomeAssistant, user: User) -> bool:
    """Whether somebody may say that it is night now: whoever may press the button that does the same."""
    entity_id = er.async_get(hass).async_get_entity_id("button", DOMAIN, "night_now")
    return may_control(user, [entity_id]) if entity_id else user.is_admin


def _day(tars: Tars, settings: Settings, user: User) -> Json:
    """The running phase and those that begin within a day."""
    now = dt_util.utcnow()
    current = moment = tars.day.moment(now)
    until = (now + AHEAD).timestamp()
    coming: list[Json] = []
    while moment.next_at is not None and moment.next_at <= until and len(coming) < MOST_PHASES:
        begins = dt_util.utc_from_timestamp(moment.next_at)
        coming.append({"phase": moment.next_phase, "at": dt_util.as_local(begins).isoformat()})
        moment = tars.day.moment(begins)
    shown: Json = {"phase": current.phase, "off": current.day_off, "next": coming}
    if not may_turn_day(tars.hass, user):
        return shown
    if turned := tars.day.turned:
        shown["turned"] = turned
    # what may begin before its time now
    if may_turn := next((to for to in ("night", "up") if to != turned and tars.day.may_turn(to)), None):
        shown["may"] = may_turn
    return shown


# ---------------------------------------------------------------- the watch


@dataclass(eq=False)
class _Page:
    """Somebody who listens, and what they were told last."""

    user: User
    send: Callable[[Json], None]
    shown: Json | None = None


class Watch:
    """One pair of eyes for all open pages, so ten tablets don't read the home ten times.

    It lives as long as Home Assistant does: pages stay subscribed while TARS is reloaded.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.tars: Tars | None = None
        self._pages: set[_Page] = set()
        self._stops: list[CALLBACK_TYPE] = []
        self._inventory: Json | None = None
        self._timer: TimerHandle | None = None
        self._looked = float("-inf")

    @callback
    def follow(self, tars: Tars | None) -> None:
        """TARS has started, or is gone."""
        self._stop_listening()
        self.tars = tars
        if self._pages:
            self._listen()
            self.changed()

    @callback
    def join(self, user: User, send: Callable[[Json], None]) -> CALLBACK_TYPE:
        """Tell this page now and after every change. Returns how to leave."""
        if not self._pages:
            self._listen()
        page = _Page(user, send)
        self._pages.add(page)
        self._looked = self.hass.loop.time()
        self._show(page)

        @callback
        def leave() -> None:
            self._pages.discard(page)
            if not self._pages:
                self._stop_listening()

        return leave

    @callback
    def inventory(self) -> Json:
        """Read once until something changes. Without listeners nothing would tell, so then nothing is kept."""
        if not self._stops:
            return async_inventory(self.hass)
        if self._inventory is None:
            self._inventory = async_inventory(self.hass)
        return self._inventory

    @callback
    def changed(self, _: Event | None = None) -> None:
        """Look again, soon."""
        if not self._pages or self._timer:
            return
        loop = self.hass.loop
        self._timer = loop.call_later(max(0.0, self._looked + PAUSE - loop.time()), self._look)

    @callback
    def _home_changed(self, event: Event) -> None:
        self._inventory = None
        self.changed()

    @callback
    def _look(self) -> None:
        self._timer = None
        self._looked = self.hass.loop.time()
        for page in list(self._pages):
            self._show(page)

    @callback
    def _show(self, page: _Page) -> None:
        if (home := home_of(self.tars, self.hass, page.user)) != page.shown:
            page.shown = home
            page.send(home)

    @callback
    def _listen(self) -> None:
        bus = self.hass.bus
        self._stops = [
            bus.async_listen(event, self._home_changed)
            for event in (
                er.EVENT_ENTITY_REGISTRY_UPDATED,
                dr.EVENT_DEVICE_REGISTRY_UPDATED,
                ar.EVENT_AREA_REGISTRY_UPDATED,
                EVENT_CORE_CONFIG_UPDATE,
            )
        ]
        self._stops.append(bus.async_listen(EVENT_STATE_CHANGED, self._home_changed, event_filter=matters))
        self._stops.append(bus.async_listen(EVENT_STATE_CHANGED, self.changed, event_filter=_new_weather))
        self._stops.append(bus.async_listen(EVENT_USER_UPDATED, self.changed))
        if tars := self.tars:
            sources = (tars.store, tars.mode, tars.day, tars.hold, tars.automatic, tars.messages, tars.others)
            sources += (tars.sky, tars.blinds, tars.start_page, tars.ai, tars.scenes, *tars.features.values())
            self._stops += [source.async_listen(self.changed) for source in sources]

    @callback
    def _stop_listening(self) -> None:
        while self._stops:
            self._stops.pop()()
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self._inventory = None


DATA: HassKey[Watch] = HassKey(f"{DOMAIN}_home")


# ---------------------------------------------------------------- what may be asked


def _running(hass: HomeAssistant) -> Tars:
    if (tars := hass.data[DATA].tars) is None:
        raise HomeAssistantError("TARS is not running")
    return tars


def _between(low: int, high: int) -> Callable[[Any], float]:
    def check(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
            raise vol.Invalid("out of range")
        return value

    return check


def _count(value: Any) -> int:
    # no larger than the interface can count, and than can be written to disk
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 2**53:
        raise vol.Invalid("expected a count")
    return value


def _date(value: Any) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as error:
        raise vol.Invalid("expected a date") from error


def _moment(value: Any) -> datetime:
    """A point in time that means the same everywhere."""
    moment = dt_util.parse_datetime(value) if isinstance(value, str) else None
    if moment is None or moment.tzinfo is None:
        raise vol.Invalid("expected a point in time")
    return moment


USED = vol.Optional("used")
PLACE = vol.Any(
    {vol.Required("k"): _between(1000, 12000), USED: _count},
    {vol.Required("h"): _between(0, 360), vol.Required("s"): _between(0, 100), USED: _count},
)
ROOM_ID = vol.All(str, vol.Length(min=1, max=255))


@websocket_api.websocket_command({vol.Required("type"): HOME})
@callback
def ws_home(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The home, now and after every change. For everybody who is signed in."""

    @callback
    def send(home: Json) -> None:
        connection.send_event(msg["id"], home)

    connection.send_result(msg["id"])
    connection.subscriptions[msg["id"]] = hass.data[DATA].join(connection.user, send)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{HOME}/tones",
        vol.Required("room"): ROOM_ID,
        vol.Required("tones"): vol.All([PLACE], vol.Length(max=MOST_TONES)),
    }
)
@callback
def ws_tones(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Remember the colours used last in a room."""
    tars = _running(hass)
    settings = tars.store.settings
    rooms = {room["id"] for room in settings["rooms"]} if settings else set()
    if settings is None or msg["room"] not in rooms:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "There is no such room")
        return
    if not may_control(connection.user, lamps_in(hass, settings, msg["room"])):
        raise Unauthorized
    saved = {room: tones for room, tones in (tars.memory.get(TONES) or {}).items() if room in rooms}
    tars.memory.async_set(TONES, saved | {msg["room"]: msg["tones"]})
    hass.data[DATA].changed()
    connection.send_result(msg["id"])


# not `id`: that one numbers the messages of the connection itself
@websocket_api.websocket_command(
    {vol.Required("type"): f"{HOME}/dismiss", vol.Required("message_id"): vol.All(str, vol.Length(min=1, max=64))}
)
@websocket_api.async_response
async def ws_dismiss(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    tars = _running(hass)
    settings = tars.store.settings
    if settings is None or not may_control(connection.user, entities_of(hass, settings)):
        raise Unauthorized
    await tars.messages.async_dismiss(msg["message_id"])
    connection.send_result(msg["id"])


@callback
def _feature[F: Feature](tars: Tars, kind: type[F]) -> F | None:
    """One of the things TARS does by itself, if it is switched on."""
    feature = tars.features.get(kind.key)
    return feature if isinstance(feature, kind) and feature.active else None


@callback
def _answer(connection: websocket_api.ActiveConnection, msg: dict[str, Any], done: bool) -> None:
    if done:
        connection.send_result(msg["id"])
    else:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "There is no such thing right now")


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{HOME}/timer",
        vol.Required("device"): vol.All(str, vol.Length(min=1, max=255)),
        vol.Required("minutes"): vol.Any(None, vol.All(_count, vol.Range(min=1, max=LONGEST_TIMER))),
    }
)
@callback
def ws_timer(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """When a device goes off by itself. Whoever may switch it may say so."""
    tars = _running(hass)
    timer, entity_id = _feature(tars, Timer), tars.things.entity(msg["device"])
    if timer is None or entity_id is None or not may(connection.user, entity_id):
        _answer(connection, msg, False)  # not even whether there is such a device
        return
    if not may_control(connection.user, [entity_id]):
        raise Unauthorized
    _answer(connection, msg, timer.set(msg["device"], msg["minutes"]))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{HOME}/wake",
        vol.Optional("date"): _date,
        vol.Optional("at"): vol.Any(None, "usual", vol.All(_count, vol.Range(min=DAY_START, max=1439))),
        vol.Optional("skip"): bool,
    }
)
@callback
def ws_wake(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """When light wakes on one day: a minute of it, None to sleep in, or as usual. With `skip` it is the next time."""
    if ("skip" in msg) == ("date" in msg) or ("date" in msg) != ("at" in msg):
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Either a date and at, or skip")
        return
    tars = _running(hass)
    if (wake := _feature(tars, Wake)) is None:
        _answer(connection, msg, False)
        return
    lamps = [entity_id for lamp in wake.options["lamps"] if (entity_id := tars.things.entity(lamp))]
    if not may_control(connection.user, lamps):
        raise Unauthorized
    _answer(connection, msg, wake.leave_out(msg["skip"]) if "skip" in msg else wake.choose(msg["date"], msg["at"]))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{HOME}/evening",
        vol.Required("is"): vol.In(("evening", "morning")),
        vol.Required("lamps"): vol.All([vol.All(str, vol.Length(min=1, max=255))], vol.Length(min=1, max=MAX_ITEMS)),
        vol.Required("to"): vol.Any(None, "usual", _moment),
    }
)
@callback
def ws_evening(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Until when lamps of the evening stay on this time, None for not at all. Whoever may switch them may say so."""
    tars = _running(hass)
    evening, entities = _feature(tars, Evening), [tars.things.entity(lamp) for lamp in msg["lamps"]]
    if evening is None or not all(entity_id and may(connection.user, entity_id) for entity_id in entities):
        _answer(connection, msg, False)  # not even whether there is such a lamp
        return
    if not all(entity_id and may_control(connection.user, [entity_id]) for entity_id in entities):
        raise Unauthorized
    _answer(connection, msg, evening.choose(msg["is"], msg["lamps"], msg["to"], connection.context(msg)))


@websocket_api.websocket_command({vol.Required("type"): f"{HOME}/guard", vol.Required("do"): vol.In(("good", "empty"))})
@callback
def ws_guard(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """All is well, or only empty the list. For whoever may end `away`, because that would do the same."""
    tars = _running(hass)
    switch = er.async_get(hass).async_get_entity_id("switch", DOMAIN, "away")
    if not may_control(connection.user, [switch] if switch else []):
        raise Unauthorized
    guard = _feature(tars, Guard)
    done = guard is not None and (guard.all_good if msg["do"] == "good" else guard.empty)(connection.user)
    _answer(connection, msg, done)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{HOME}/moment",
        vol.Optional("moment"): ROOM_ID,
        vol.Optional("room"): ROOM_ID,
        vol.Optional("on"): bool,
    }
)
@callback
def ws_moment(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Play a light moment, or switch the light of a room as a whole. Whoever may switch a lamp of it may say so, and
    only the lamps this person may switch are touched.
    """
    # `{moment}` or `{room, on}`
    if ("moment" in msg) == ("room" in msg) or ("on" in msg) != ("room" in msg):
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, "Either a moment, or a room and on")
        return
    tars = _running(hass)
    choreo = tars.features["choreo"]
    assert isinstance(choreo, Choreo)
    lamps: list[str] = []
    if tars.store.started:
        lamps = choreo.lamps_of(msg["moment"]) if "moment" in msg else tars.things.lamps(msg["room"])
    entities = {lamp: entity_id for lamp in lamps if (entity_id := tars.things.entity(lamp))}
    if not any(may(connection.user, entity_id) for entity_id in entities.values()):
        _answer(connection, msg, False)  # not even whether there is such a thing
        return
    mine = [lamp for lamp, entity_id in entities.items() if may_control(connection.user, [entity_id])]
    if not mine:
        raise Unauthorized
    context = connection.context(msg)
    if "moment" in msg:
        _answer(connection, msg, choreo.play(msg["moment"], by=context, lamps=mine))
    else:
        _answer(connection, msg, choreo.whole_room(msg["room"], msg["on"], by=context, lamps=mine))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{HOME}/press",
        vol.Required("message_id"): vol.All(str, vol.Length(min=1, max=64)),
        # which of its buttons, counted from 0
        vol.Required("button"): vol.All(int, vol.Range(min=0, max=9)),
    }
)
@websocket_api.async_response
async def ws_press(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Somebody answers a message of an automation or an extra. The same rights as for taking it away."""
    tars = _running(hass)
    settings = tars.store.settings
    if settings is None or not may_control(connection.user, entities_of(hass, settings)):
        raise Unauthorized
    done = await tars.messages.async_press(msg["message_id"], msg["button"], connection.context(msg))
    _answer(connection, msg, done)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{HOME}/mode", vol.Required("mode"): ROOM_ID, vol.Required("on"): bool}
)
@callback
def ws_mode(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Switch the mode of a room on or off. The same rights as for a light moment."""
    tars = _running(hass)
    modes = tars.features["modes"]
    assert isinstance(modes, RoomModes)
    lamps = modes.lamps_of(msg["mode"]) if tars.store.started else []
    entities = {lamp: entity_id for lamp in lamps if (entity_id := tars.things.entity(lamp))}
    if not any(may(connection.user, entity_id) for entity_id in entities.values()):
        _answer(connection, msg, False)
        return
    mine = [lamp for lamp, entity_id in entities.items() if may_control(connection.user, [entity_id])]
    if not mine:
        raise Unauthorized
    context = connection.context(msg)
    if msg["on"]:
        _answer(connection, msg, modes.begin_mode(msg["mode"], by=context, lamps=mine))
    else:
        _answer(connection, msg, modes.end_mode(msg["mode"], by=context))


# ---------------------------------------------------------------- scenes


def _named(value: Any) -> str:
    """A name that people can see."""
    if not isinstance(value, str) or not any(unicodedata.category(char)[0] in "LNPS" for char in clean(value)):
        raise vol.Invalid("expected a name")
    return clean(value)


SCENE_NAME = vol.All(NAME, _named)
ENTITIES = vol.All([vol.All(str, vol.Length(min=1, max=255))], vol.Length(max=MAX_ITEMS))


def _room(connection: websocket_api.ActiveConnection, msg: dict[str, Any], tars: Tars) -> Settings | None:
    """The settings, if there is this room and the person may switch something in it. Otherwise it has been answered."""
    settings = tars.store.settings
    if settings is None or not any(room["id"] == msg["room"] for room in settings["rooms"]):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "There is no such room")
        return None
    if not may_control(connection.user, lamps_in(tars.hass, settings, msg["room"])):
        raise Unauthorized
    return settings


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{HOME}/scenes/sort",
        vol.Required("room"): ROOM_ID,
        vol.Required("top"): ENTITIES,
        vol.Required("more"): ENTITIES,
    }
)
@websocket_api.async_response
async def ws_scenes_sort(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Which scenes stand on the page of a room, and in which order. The same for everybody, on every device."""
    tars = _running(hass)
    if (settings := _room(connection, msg, tars)) is None:
        return
    tiles = scenes_of(hass, settings, hass.data[DATA].inventory(), tars.scenes.saved).get(msg["room"], [])
    await tars.scenes.async_sort(msg["room"], tiles, msg["top"], msg["more"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{HOME}/scenes/save",
        vol.Required("room"): ROOM_ID,
        vol.Required("name"): SCENE_NAME,
        # other rooms that belong to it
        vol.Optional("with", default=[]): vol.All([ROOM_ID], vol.Length(max=100)),
    }
)
@websocket_api.async_response
async def ws_scenes_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Save the light of now as a scene, of the lamps this person may switch. Answers with its id."""
    tars = _running(hass)
    if _room(connection, msg, tars) is None:
        return
    mine = partial(may, connection.user, policy=POLICY_CONTROL)
    if (scene := await tars.scenes.async_save(msg["room"], msg["name"], msg["with"], mine)) is None:
        _answer(connection, msg, False)
    else:
        connection.send_result(msg["id"], {"scene": scene})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{HOME}/scenes/change",
        vol.Required("scene"): vol.All(str, vol.Length(min=1, max=64)),
        vol.Exclusive("name", "what"): SCENE_NAME,
        # take the light of now, delete it, or take back that it was deleted
        vol.Exclusive("do", "what"): vol.In(("light", "delete", "back")),
    }
)
@websocket_api.async_response
async def ws_scenes_change(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Change a scene that somebody has saved in TARS. Those of other apps are none of our business."""
    scenes, user = _running(hass).scenes, connection.user
    lamps = scenes.lamps_of(msg["scene"])
    if not any(may(user, lamp) for lamp in lamps):
        _answer(connection, msg, False)  # not even whether there is such a scene
        return
    # the name, and whether there is one at all, is for everybody in its rooms: that takes all of its lamps
    mine = partial(may, user, policy=POLICY_CONTROL)
    if not (any if msg.get("do") == "light" else all)(mine(lamp) for lamp in lamps):
        raise Unauthorized
    match msg.get("do"):
        case "light":
            done = await scenes.async_take_light(msg["scene"], mine)
        case "delete":
            done = await scenes.async_delete(msg["scene"])
        case "back":
            done = await scenes.async_bring_back(msg["scene"])
        case _:
            done = "name" in msg and await scenes.async_rename(msg["scene"], msg["name"])
    _answer(connection, msg, done)


@callback
@websocket_api.websocket_command(
    {vol.Required("type"): f"{HOME}/day", vol.Required("to"): vol.In(("night", "up", "plan"))}
)
@callback
def ws_day(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """It is night now, or everybody is up, or after all as planned."""
    tars = _running(hass)
    if not may_turn_day(hass, connection.user):
        connection.send_error(msg["id"], websocket_api.ERR_UNAUTHORIZED, "Not allowed")
        return
    _answer(connection, msg, tars.store.started and tars.day.turn(msg["to"]))


def async_register(hass: HomeAssistant) -> None:
    hass.data[DATA] = Watch(hass)
    for command in (
        ws_home, ws_tones, ws_dismiss, ws_timer, ws_wake, ws_evening, ws_guard, ws_moment, ws_press, ws_mode,
        ws_scenes_sort, ws_scenes_save, ws_scenes_change, ws_day,
    ):  # fmt: skip
        websocket_api.async_register_command(hass, command)
