"""The home as everybody who is signed in gets it: rooms, devices and what is going on.

Its twin is `Home` in frontend/src/core/home.ts, tests/tars/test_home.py keeps them the same. Nobody is told about a
device they may not see, so the document is put together for each person. What the devices are doing is not in it, the
interface has that from the states of Home Assistant.
"""

from __future__ import annotations

from asyncio import TimerHandle
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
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

from .const import DOMAIN, MODES
from .inventory import UNREGISTERED, async_inventory
from .layers.automatic import lamp_entity
from .layers.day import moment_at
from .runtime import Tars
from .settings import Settings

# the first part of the names of the commands
HOME = f"{DOMAIN}/home"
# seconds between two looks at the home, however much happens
PAUSE = 0.25
AHEAD = timedelta(hours=24)
MOST_PHASES = 6
# where Memory keeps the colours of the rooms
TONES = "tones"
MOST_TONES = 8

# a state that comes or goes may change what there is, and so may these attributes
WATCHED = frozenset({*UNREGISTERED, "scene", "sensor"})
SHAPE = ("friendly_name", "supported_color_modes", "device_class", "entity_id", "restored")

type Json = dict[str, Any]


# ---------------------------------------------------------------- rights


def may(user: User, entity_id: str, policy: str = POLICY_READ) -> bool:
    return user.is_admin or user.permissions.check_entity(entity_id, policy)


def may_control(user: User, entity_ids: Iterable[str]) -> bool:
    """Whether this person may control at least one of these. Administrators may in any case."""
    return user.is_admin or any(may(user, entity_id, POLICY_CONTROL) for entity_id in entity_ids)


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
        "floors": [],
        "rooms": [],
        "devices": [],
        "modes": {},
        "day": None,
        "light": None,
        "why": {},
        "messages": [],
    }
    if tars is None or (settings := tars.store.settings) is None:
        return home

    watch = hass.data.get(DATA)
    found = watch.inventory() if watch else async_inventory(hass)
    devices = _devices(settings, found, user)
    glow = tars.day.light
    home |= {
        "floors": [{"id": floor["id"], "name": floor["name"]} for floor in settings["floors"]],
        "rooms": _rooms(tars, hass, settings, found, devices, user),
        "devices": devices,
        "modes": _modes(tars, hass, settings, user),
        "day": _day(tars, settings),
        "light": {"level": glow.level, "kelvin": glow.kelvin} if glow else None,
        "why": {device["id"]: why for device in devices if (why := tars.automatic.why(device["id"]))},
    }
    # messages belong to the home, not to one device: who may see nothing of it gets none
    if user.is_admin or devices or user.permissions.access_all_entities(POLICY_READ):
        home["messages"] = [
            {key: item[key] for key in ("id", "level", "title", "message", "at")} for item in tars.messages.items
        ]
    return home


def _is_lamp(device: Mapping[str, Any], placed: Mapping[str, Any]) -> bool:
    return device["kind"] == "light" or (device["kind"] == "plug" and bool(placed.get("lamp")))


def _devices(settings: Settings, found: Json, user: User) -> list[Json]:
    """The devices of the settings that are there, that are not hidden and that this person may see."""
    rooms = {room["id"] for room in settings["rooms"]}
    devices: list[Json] = []
    for device in found["devices"]:
        placed = settings["devices"].get(device["id"])
        if placed is None or placed.get("hidden") or not may(user, device["entities"]["main"]):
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
        if can := device.get("can"):
            shown["can"] = can
        if segments := [entity_id for entity_id in device.get("segments", ()) if may(user, entity_id)]:
            shown["segments"] = segments
        devices.append(shown)
    return sorted(devices, key=lambda device: (device["name"].casefold(), device["id"]))


def _rooms(
    tars: Tars, hass: HomeAssistant, settings: Settings, found: Json, devices: list[Json], user: User
) -> list[Json]:
    scenes = _scenes(hass, settings, found)
    holds = tars.hold.holds
    tones = tars.memory.get(TONES) or {}
    rooms: list[Json] = []
    for room in settings["rooms"]:
        here = {device["id"] for device in devices if device.get("room") == room["id"]}
        shown: Json = {
            "id": room["id"],
            "name": room["name"],
            "icon": room["icon"],
            "groups": [
                {"id": group["id"], "name": group["name"], "devices": members}
                for group in room["groups"]
                if (members := [device for device in group["devices"] if device in here])
            ],
            # a scene names what it switches, so somebody who may see none of that doesn't hear of it
            "scenes": [
                scene
                for scene, lamps in scenes.get(room["id"], ())
                if may(user, scene["id"]) and (not lamps or any(may(user, lamp) for lamp in lamps))
            ],
            "automatic": _switches_by_itself(tars, settings, room["id"]),
            "tones": tones.get(room["id"], []),
        }
        if floor := room.get("floor"):
            shown["floor"] = floor
        if end := holds.get(room["id"]):
            shown["hold"] = dt_util.as_local(end).isoformat()
        rooms.append(shown)
    return rooms


def _switches_by_itself(tars: Tars, settings: Settings, room: str) -> bool:
    """Whether TARS can switch lamps in this room on its own. A feature that learns to do so adds itself here."""
    features, options = settings["features"], settings["options"]
    return bool(tars.others.functions) and (
        (features["motion"] and room in options["motion"]["rooms"])
        or (features["wake"] and options["wake"].get("room") == room)
    )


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


def _day(tars: Tars, settings: Settings) -> Json:
    """The running phase and those that begin within a day."""
    holiday = tars.mode.is_on("holiday")
    now = dt_util.utcnow()
    current = moment = moment_at(settings, holiday, now)
    until = (now + AHEAD).timestamp()
    coming: list[Json] = []
    while moment.next_at is not None and moment.next_at <= until and len(coming) < MOST_PHASES:
        begins = dt_util.utc_from_timestamp(moment.next_at)
        coming.append({"phase": moment.next_phase, "at": dt_util.as_local(begins).isoformat()})
        moment = moment_at(settings, holiday, begins)
    return {"phase": current.phase, "off": current.day_off, "next": coming}


# ---------------------------------------------------------------- scenes


def _scenes(hass: HomeAssistant, settings: Settings, found: Json) -> dict[str, list[tuple[Json, list[str]]]]:
    """Every scene that belongs to exactly one room, with the lamps it is known to switch.

    A Hue scene belongs where the lamps of its Hue room or zone are. Another scene that lists its lamps belongs where
    those are. Whatever that doesn't settle goes by the area of the scene.
    """
    registry, devices = er.async_get(hass), dr.async_get(hass)
    rooms = {room["id"] for room in settings["rooms"]}

    main: dict[str, str] = {}  # lamp -> entity
    room_of: dict[str, str] = {}  # lamp -> room
    lamp_at: dict[str, str] = {}  # entity -> lamp
    wanted: dict[str, set[str]] = {}  # room -> the lamps a zone needs to cover all of it
    for device in found["devices"]:
        placed = settings["devices"].get(device["id"])
        if placed is None or not _is_lamp(device, placed):
            continue
        lamp = device["id"]
        main[lamp] = device["entities"]["main"]
        for entity_id in (main[lamp], *device.get("segments", ())):
            lamp_at[entity_id] = lamp
        if (room := placed.get("room")) in rooms:
            room_of[lamp] = room
            if not placed.get("hidden"):
                wanted.setdefault(room, set()).add(lamp)

    light_groups: dict[str, list[str]] = {}  # entity of a group -> its lamps
    hue_groups: dict[str, Json] = {}  # Hue device -> its room or zone
    for group in found["groups"]:
        entry = registry.async_get(group["id"])
        light_groups[entry.entity_id if entry else group["id"]] = group["members"]
        if group["source"].startswith("hue_") and entry and entry.device_id:
            hue_groups[entry.device_id] = group

    result: dict[str, list[tuple[Json, list[str]]]] = {}
    for state in hass.states.async_all("scene"):
        entry = registry.async_get(state.entity_id)
        if (entry and (entry.hidden or entry.disabled)) or state.attributes.get("restored"):
            continue
        room, part, lamps = None, None, []

        if entry and entry.platform == "hue" and (group := hue_groups.get(entry.device_id or "")):
            lamps = [lamp for lamp in group["members"] if lamp in main]
            spanned = {room_of[lamp] for lamp in lamps if lamp in room_of}
            if len(spanned) > 1:
                continue
            if spanned:
                room = spanned.pop()
                if group["source"] == "hue_zone" and not wanted.get(room, set()) <= set(lamps):
                    part = group["name"]

        if room is None:
            listed = state.attributes.get("entity_id") or ()
            lamps = [
                lamp
                for entity_id in listed
                for lamp in light_groups.get(entity_id, [lamp_at.get(entity_id)])
                if lamp in main
            ]
            spanned = {room_of[lamp] for lamp in lamps if lamp in room_of}
            if len(spanned) > 1:
                continue
            if spanned:
                room = spanned.pop()

        device = devices.async_get(entry.device_id) if entry and entry.device_id else None
        if room is None:
            area = entry.area_id if entry else None
            if not area and device:
                area = dr.async_get_effective_area_id(hass, device)
            # a room that was taken over from an area has the id of the area
            if area not in rooms or not ar.async_get(hass).async_get_area(area):
                continue
            room, lamps = area, list(wanted.get(area, ()))

        name = state.name.strip()
        # Home Assistant puts the name of the Hue room or zone in front, which is said by where the scene is shown
        prefix = ((device.name_by_user or device.name) if device else "") or ""
        if prefix and name[: len(prefix) + 1].casefold() == f"{prefix} ".casefold():
            name = name[len(prefix) + 1 :].strip()
        scene: Json = {"id": state.entity_id, "name": name}
        if part:
            scene["part"] = part
        result.setdefault(room, []).append((scene, [main[lamp] for lamp in lamps]))

    for listed in result.values():
        listed.sort(key=lambda pair: ("part" in pair[0], pair[0]["name"].casefold(), pair[0]["id"]))
    return result


# ---------------------------------------------------------------- the watch


@dataclass(eq=False)
class _Page:
    """Somebody who listens, and what they were told last."""

    user: User
    send: Callable[[Json], None]
    shown: Json | None = None


@callback
def _matters(data: Mapping[str, Any]) -> bool:
    """Whether a new state may change the document. A lamp going on does not."""
    if data["entity_id"].partition(".")[0] not in WATCHED:
        return False
    old, new = data["old_state"], data["new_state"]
    if old is None or new is None:
        return True
    return any(old.attributes.get(key) != new.attributes.get(key) for key in SHAPE)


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
        self._stops.append(bus.async_listen(EVENT_STATE_CHANGED, self._home_changed, event_filter=_matters))
        self._stops.append(bus.async_listen(EVENT_USER_UPDATED, self.changed))
        if tars := self.tars:
            sources = (tars.store, tars.mode, tars.day, tars.hold, tars.automatic, tars.messages, tars.others)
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
def async_register(hass: HomeAssistant) -> None:
    hass.data[DATA] = Watch(hass)
    for command in (ws_home, ws_tones, ws_dismiss):
        websocket_api.async_register_command(hass, command)
