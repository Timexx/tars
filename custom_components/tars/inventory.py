"""What Home Assistant has, in the shape of `Inventory` in frontend/src/core/model.ts.

Read only, and without any waiting: it looks at the registries and the current states.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers.entity_platform import async_get_platforms
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration

from .const import DOMAIN, RECORDERS
from .hue import OWN

# the only domains that can be without a registry entry and still matter
UNREGISTERED = (
    "light", "switch", "cover", "climate", "vacuum", "media_player", "binary_sensor", "event", "person", "camera",
)  # fmt: skip
# entities of these platforms are never devices: groups stand for others, phones are not part of the home
NOT_DEVICES = frozenset({"group", "mobile_app", DOMAIN})

COLOR_MODES = frozenset({"hs", "xy", "rgb", "rgbw", "rgbww"})
# what switches off the buttons of a device, such as those of a blind at the wall
LOCKS = re.compile(
    r"(?:child|button|key|keypad|local|wall|switch)[ _-]?lock|kindersicherung|tasten-?sperre|bedien-?sperre", re.IGNORECASE
)
# a thermometer inside a machine or behind it, and one that says it is that of the room
NO_ROOM = re.compile(
    r"coil|pipe|discharge|exhaust|suction|compressor|condens|evaporat|refrigerant|heat.?sink|water|flow|return|outdoor"
    r"|outside|external|target|set.?point|wärmetauscher|rohr|verdichter|wasser|vorlauf|rücklauf|au(?:ß|ss)en|soll",
    re.IGNORECASE,
)
ROOM = re.compile(r"indoor|inside|internal|room|ambient|innen|raum|zimmer", re.IGNORECASE)
# what makers call a socket
SOCKET = re.compile(r"\b(?:plug|outlet|socket)\b|^LOM\d", re.IGNORECASE)
COVERS = frozenset({None, "blind", "shutter", "curtain", "shade", "awning", "window"})
BINARY_KINDS = {
    "motion": "motion",
    "occupancy": "presence",
    "presence": "presence",
    "door": "contact",
    "window": "contact",
    "opening": "contact",
    "garage_door": "contact",
}
# a device with one of these is an appliance, its switches are settings rather than sockets
APPLIANCES = frozenset(
    {
        "alarm_control_panel",
        "camera",
        "climate",
        "cover",
        "fan",
        "humidifier",
        "lawn_mower",
        "lock",
        "media_player",
        "remote",
        "siren",
        "vacuum",
        "valve",
        "water_heater",
    }  # fmt: skip
)
# how integrations name the relays of a device that has several
CHANNEL = re.compile(
    r"(?:relay|switch|output|channel|socket|outlet|plug|relais|schalter|ausgang|kanal|steckdose)(?:[ _]?\d+)?"
    r"|l\d+|(?:left|right|center|centre|middle|links|rechts|mitte)(?: (?:relay|switch|relais|schalter))?",
    re.IGNORECASE,
)
# CameraEntityFeature.STREAM, without loading the camera component for it
STREAM = 2
# only weather stations and weather services measure these
WEATHER = frozenset({"irradiance", "precipitation", "precipitation_intensity", "wind_direction", "wind_speed"})

# a state that comes or goes may change what there is, and so may these attributes
WATCHED = frozenset({*UNREGISTERED, "scene", "sensor"})
SHAPE = ("friendly_name", "supported_color_modes", "device_class", "entity_id", "restored")

type Place = tuple[int, str, str]


@callback
def matters(data: Mapping[str, Any]) -> bool:
    """For events of new states: whether it may change what there is. A lamp going on does not."""
    if data["entity_id"].partition(".")[0] not in WATCHED:
        return False
    old, new = data["old_state"], data["new_state"]
    if old is None or new is None:
        return True
    # only for cameras: a media player changes what it can with everything it plays
    if data["entity_id"].startswith("camera.") and _streams(old.attributes) != _streams(new.attributes):
        return True
    return any(old.attributes.get(key) != new.attributes.get(key) for key in SHAPE)


def _streams(attributes: Mapping[str, Any]) -> bool:
    return bool((attributes.get("supported_features") or 0) & STREAM)


@dataclass(slots=True)
class Item:
    """One entity: registry entry, state, or both."""

    entity_id: str
    domain: str
    entry: er.RegistryEntry | None
    state: State | None

    @property
    def id(self) -> str:
        """Stays when somebody renames the entity."""
        return self.entry.id if self.entry else self.entity_id

    @property
    def order(self) -> tuple[str, str]:
        """Picks one of several in a way that renaming does not change."""
        return (self.entry.platform, self.entry.unique_id) if self.entry else ("", self.entity_id)

    @property
    def platform(self) -> str | None:
        return self.entry.platform if self.entry else None

    @property
    def device_id(self) -> str | None:
        return self.entry.device_id if self.entry else None

    @property
    def attributes(self) -> Mapping[str, Any]:
        return self.state.attributes if self.state else {}

    @property
    def device_class(self) -> str | None:
        if value := self.attributes.get("device_class"):
            return value
        return (self.entry.device_class or self.entry.original_device_class) if self.entry else None

    @property
    def category(self) -> str | None:
        return self.entry.entity_category if self.entry else None

    @property
    def streams(self) -> bool:
        """For cameras: whether it can send video. The registry knows it also while it can't be reached."""
        if "supported_features" in self.attributes:
            return _streams(self.attributes)
        return bool(self.entry and self.entry.supported_features & STREAM)

    @property
    def members(self) -> list[str]:
        """The entities it stands for, if it is a group."""
        value = self.attributes.get("group_entities") or self.attributes.get("entity_id")
        return list(value) if isinstance(value, list | tuple | set) else []

    @property
    def is_collection(self) -> bool:
        """A group of its own kind, such as all blinds together. A thermostat that names its heater is none."""
        return any(member.startswith(f"{self.domain}.") for member in self.members)

    @property
    def usable(self) -> bool:
        """Whether it can stand for a device. Disabled entities are never read in the first place."""
        if self.entry and (self.entry.hidden or self.entry.entity_category):
            return False
        return self.platform not in NOT_DEVICES

    @property
    def hidden_by_group(self) -> bool:
        """Hidden by a helper and not by a person, and nothing else speaks against it."""
        entry = self.entry
        return bool(
            entry
            and entry.hidden_by is er.RegistryEntryHider.INTEGRATION
            and not entry.entity_category
            and self.platform not in NOT_DEVICES
        )

    @property
    def color_modes(self) -> set[str]:
        modes = self.attributes.get("supported_color_modes")
        if not modes and self.entry and self.entry.capabilities:
            modes = self.entry.capabilities.get("supported_color_modes")
        return set(modes or ())

    @property
    def effects(self) -> set[str]:
        """What a lamp can do by itself, such as burn like a candle."""
        effects = self.attributes.get("effect_list")
        if not effects and self.entry and self.entry.capabilities:
            effects = self.entry.capabilities.get("effect_list")
        return set(effects or ())


class Reader:
    """One look at the home."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.entities = er.async_get(hass)
        self.device_registry = dr.async_get(hass)
        self.areas = ar.async_get(hass)
        self.floors = fr.async_get(hass)
        # rooms and floors stay in the order people gave them in Home Assistant
        self.area_order = {area.id: number for number, area in enumerate(self.areas.async_list_areas())}

        self.items: dict[str, Item] = {}
        self.siblings: dict[str, list[Item]] = {}
        # unique IDs of Hue lamps with segments, read from all entries: segments may be disabled
        self.hue_gradients: dict[str, set[str]] = {}
        # the segments that can be switched, each with its number on the strip
        self.hue_segments: dict[str, list[tuple[int, str]]] = {}
        for entry in self.entities.entities.values():
            if entry.platform == "hue" and entry.translation_key == "gradient_segment":
                lamp, _, number = entry.unique_id.rpartition("_segment_")
                capabilities = entry.capabilities or {}
                self.hue_gradients.setdefault(lamp, set()).update(capabilities.get("supported_color_modes") or ())
                if not entry.disabled:
                    at = int(number) if number.isdigit() else 0
                    self.hue_segments.setdefault(lamp, []).append((at, entry.entity_id))
            elif not entry.disabled:
                item = Item(entry.entity_id, entry.domain, entry, hass.states.get(entry.entity_id))
                self.items[entry.entity_id] = item
                if entry.device_id:
                    self.siblings.setdefault(entry.device_id, []).append(item)
        for items in self.siblings.values():  # what is visible and no side matter comes first
            items.sort(key=lambda item: (item.category is not None, bool(item.entry.hidden), item.order))
        for state in hass.states.async_all(UNREGISTERED):
            if self.entities.async_get(state.entity_id) is None:
                self.items[state.entity_id] = Item(state.entity_id, state.domain, None, state)

        self.found: list[dict[str, Any]] = []
        self.by_entity: dict[str, str] = {}  # main entity -> TARS device
        self.used: set[str] = set()  # Home Assistant devices that are a TARS device already

    # ------------------------------------------------------------------ helpers

    def device(self, item: Item) -> dr.AnyDeviceEntry | None:
        return self.device_registry.async_get(item.device_id) if item.device_id else None

    def physical(self, item: Item) -> bool:
        """Whether it sits on a thing, not on a service such as an add-on, a cloud or a Hue room."""
        device = self.device(item)
        if isinstance(device, dr.ChildDeviceEntry):
            device = self.device_registry.async_get(device.parent_device_id)
        return isinstance(device, dr.DeviceEntry) and device.entry_type is not dr.DeviceEntryType.SERVICE

    def area_of(self, item: Item) -> str | None:
        area_id = item.entry.area_id if item.entry else None
        if not area_id and (device := self.device(item)):
            area_id = dr.async_get_effective_area_id(self.hass, device)
        return area_id if area_id and self.areas.async_get_area(area_id) else None

    def name_of(self, item: Item) -> str:
        """The name Home Assistant shows."""
        if item.state:
            return item.state.name.strip()
        name = er.async_get_legacy_friendly_name(self.hass, item.entry) if item.entry else ""
        return name.strip() or item.entity_id.partition(".")[2].replace("_", " ")

    def device_name(self, item: Item) -> str:
        device = self.device(item)
        name = device and (device.name_by_user or device.name)
        return name.strip() if name else self.name_of(item)

    def place(self, area_id: str | None, name: str, key: str) -> Place:
        """Sort key: room, then name. What has no room comes last."""
        return (self.area_order.get(area_id or "", len(self.area_order)), name.casefold(), key)

    # ------------------------------------------------------------------ devices

    def add(self, item: Item, kind: str, name: str | None = None, **extra: Any) -> None:
        device: dict[str, Any] = {"id": item.id, "name": name or self.name_of(item), "kind": kind}
        if area_id := self.area_of(item):
            device["area"] = area_id
        device |= {key: value for key, value in extra.items() if value}
        device["entities"] = {"main": item.entity_id} | self.roles(item)
        self.found.append(device)
        self.by_entity[item.entity_id] = item.id
        if item.device_id:
            self.used.add(item.device_id)

    def roles(self, main: Item) -> dict[str, str]:
        """What else the same Home Assistant device measures."""
        roles: dict[str, str] = {}
        power: list[Item] = []
        warmth: list[Item] = []
        for item in self.siblings.get(main.device_id or "", ()):
            device_class = item.device_class
            if item.domain == "sensor":
                if device_class == "illuminance":
                    roles.setdefault("lux", item.entity_id)
                elif device_class == "battery":
                    roles.setdefault("battery", item.entity_id)
                elif device_class == "power":
                    power.append(item)
                # a category here means the warmth of the electronics, not of the room
                elif device_class == "temperature" and not item.category:
                    warmth.append(item)
                elif device_class == "humidity" and not item.category:
                    roles.setdefault(device_class, item.entity_id)
            elif item.domain == "binary_sensor" and BINARY_KINDS.get(device_class) == "presence" and not item.category:
                roles.setdefault("occupancy", item.entity_id)
            elif main.domain == "cover" and item.domain == "switch" and self.is_lock(item):
                roles.setdefault("lock", item.entity_id)
        if len(power) > 1:  # several channels: only the one that carries the name of this one
            start = self.name_of(main).casefold()
            power = [item for item in power if self.name_of(item).casefold().startswith(start)]
        if len(power) == 1:
            roles["power"] = power[0].entity_id
        if air := self.air_of(main, warmth):
            roles["temperature"] = air.entity_id
        return roles

    def air_of(self, main: Item, found: list[Item]) -> Item | None:
        """The one of several thermometers that is about the air of the room. An air conditioner has some in its pipes."""
        if len(found) < 2:
            return found[0] if found else None

        def says(item: Item, words: re.Pattern[str]) -> bool:
            entry = item.entry
            names = (entry.translation_key, entry.original_name, entry.name) if entry else (self.name_of(item),)
            return any(name and words.search(name) for name in names)

        fitting = [item for item in found if not says(item, NO_ROOM)]
        if best := next((item for item in fitting if says(item, ROOM)), None):
            return best
        if main.domain == "climate":  # it knows by itself how warm the room is
            return fitting[0] if len(fitting) == 1 else None
        return (fitting or found)[0]

    def is_lock(self, item: Item) -> bool:
        """Whether this switch locks the buttons. Every language calls it something else, the integration does not."""
        entry = item.entry
        return entry is not None and any(
            name and LOCKS.search(name) for name in (entry.translation_key, entry.unique_id, entry.original_name)
        )

    def sensor_name(self, item: Item, same_kind: int) -> str:
        """Sensors are named after their device, unless that could not tell them apart."""
        if same_kind == 1 and len(self.siblings.get(item.device_id or "", ())) > 1:
            return self.device_name(item)
        return self.name_of(item)

    # ------------------------------------------------------------------ lights and light groups

    def read_lights(self) -> dict[str, tuple[Item, list[str]]]:
        """Add the lamps, return the groups with their member entities."""
        from_group_platform = {
            entity_id: list((entity.extra_state_attributes or {}).get("entity_id", ()))
            for platform in async_get_platforms(self.hass, "group")
            if platform.domain == "light"
            for entity_id, entity in platform.entities.items()
        }
        groups: dict[str, tuple[Item, list[str]]] = {}
        lamps: list[tuple[Item, list[str]]] = []
        segments: set[str] = set()
        for item in self.items.values():
            if item.domain != "light":
                continue
            attributes = item.attributes
            members = from_group_platform.get(item.entity_id, item.members)
            others = [member for member in members if member != item.entity_id]
            # A lamp with segments lists lights of its own device, a group lists others.
            parts = item.device_id is not None and all(
                (entry := self.entities.async_get(member)) and entry.device_id == item.device_id for member in others
            )
            if (
                item.entity_id in from_group_platform
                or item.platform == "group"
                or attributes.get("is_deconz_group")
                or attributes.get("is_hue_group")
                or (item.entry and item.entry.translation_key == "hue_grouped_light")
                or (others and not parts)
            ):
                groups[item.entity_id] = (item, others)
            else:
                lamps.append((item, others))
                segments.update(others)

        # A group can hide its members in Home Assistant, to keep lists short. They are still the lamps of the room.
        grouped = {member for _, members in groups.values() for member in members}
        for item, parts_of_it in lamps:
            tidied = item.entity_id in grouped and item.hidden_by_group
            if item.entity_id in segments or not (item.usable or tidied):
                continue
            modes = item.color_modes
            segment_modes: set[str] = set()
            has_segments = bool(parts_of_it)
            # in the order in which the lamp lists them, Hue ones by their number
            strip = [part for part in parts_of_it if part in self.items]
            if item.platform == "hue" and item.entry and item.entry.unique_id in self.hue_gradients:
                has_segments = True
                segment_modes |= self.hue_gradients[item.entry.unique_id]
                strip = [entity_id for _, entity_id in sorted(self.hue_segments.get(item.entry.unique_id, ()))]
            for part in parts_of_it:
                if segment := self.items.get(part):
                    segment_modes |= segment.color_modes
            if has_segments and (modes | segment_modes) & COLOR_MODES:
                can = "gradient"
            elif modes & COLOR_MODES:
                can = "color"
            elif "color_temp" in modes:
                can = "temp"
            elif "brightness" in modes:
                can = "dim"
            else:
                can = None
            # Hue shows its sockets as lights that are only on or off
            if can is None and item.platform == "hue" and self.is_socket(item):
                self.add(item, "plug", hue=True)
                continue
            colours = strip if can == "gradient" else None
            candle = "candle" in item.effects
            self.add(item, "light", can=can, hue=item.platform == "hue", segments=colours, candle=candle)
        return groups

    def groups(self, groups: dict[str, tuple[Item, list[str]]]) -> list[dict[str, Any]]:
        ours = self.hass.data.get(OWN, ())  # the zones TARS keeps on the bridge are no rooms of anybody
        order = {device["id"]: number for number, device in enumerate(self.found)}
        area_of_device = {device["id"]: device.get("area") for device in self.found}
        result: list[tuple[Place, dict[str, Any]]] = []
        for entity_id, (item, direct) in groups.items():
            if item.platform == "hue" and item.entry and item.entry.unique_id in ours:
                continue
            members: set[str] = set()
            seen = {entity_id}
            waiting = list(direct)
            while waiting:  # groups in groups, which may go in circles
                member = waiting.pop()
                if member in seen:
                    continue
                seen.add(member)
                if member in groups:
                    waiting.extend(groups[member][1])
                elif member in self.by_entity:
                    members.add(self.by_entity[member])
            if not members:
                continue

            source = "light_group"
            if item.platform == "hue":
                device = self.device(item)
                kind = item.attributes.get("hue_type") or (isinstance(device, dr.DeviceEntry) and device.model) or ""
                source = {"room": "hue_room", "zone": "hue_zone"}.get(str(kind).lower(), source)
            area_id = None if source == "hue_zone" else self.area_of(item)
            if source == "hue_room" and not area_id:
                shared = {area_of_device[member] for member in members}
                area_id = shared.pop() if len(shared) == 1 else None

            group: dict[str, Any] = {"id": item.id, "name": self.name_of(item), "source": source}
            if area_id:
                group["area"] = area_id
            icon = item.attributes.get("icon") or (item.entry and (item.entry.icon or item.entry.original_icon))
            if icon:
                group["icon"] = icon
            group["members"] = sorted(members, key=order.__getitem__)
            result.append((self.place(area_id, group["name"], group["id"]), group))
        return [group for _, group in sorted(result, key=lambda pair: pair[0])]

    # ------------------------------------------------------------------ everything else

    def read_plugs(self) -> None:
        """A switch counts if it is a socket or a relay, never if it is a setting or a piece of software."""
        wrapped: set[str] = set()  # switches that switch_as_x shows as something else
        for item in self.items.values():
            if item.platform == "switch_as_x" and item.entry and item.entry.config_entry_id:
                helper = self.hass.config_entries.async_get_entry(item.entry.config_entry_id)
                if helper and (source := helper.options.get("entity_id")):
                    wrapped.add(er.async_resolve_entity_id(self.entities, source) or source)
        switches = [item for item in self.items.values() if item.domain == "switch" and not item.category]
        relays = {
            item.entity_id
            for item in switches
            if item.device_class in (None, "switch") and self.physical(item) and self.is_relay_name(item)
        }
        # devices where the sockets or relays are known, so that other switches there are something else
        clear = {item.device_id for item in switches if item.entity_id in relays or item.device_class == "outlet"}
        for item in switches:
            if not item.usable or item.entity_id in wrapped or item.is_collection:
                continue
            siblings = self.siblings.get(item.device_id or "", ())
            if item.device_class != "outlet":
                if not self.physical(item) or any(
                    other.domain in APPLIANCES and other.platform != "switch_as_x" and not other.category
                    for other in siblings
                ):
                    continue
                metered = item.device_id not in clear and any(
                    other.domain == "sensor" and other.device_class in ("power", "energy") for other in siblings
                )
                if item.entity_id not in relays and not metered:
                    continue
            power = any(other.domain == "sensor" and other.device_class == "power" for other in siblings)
            self.add(item, "plug", hue=item.platform == "hue", power=power)

    def is_socket(self, item: Item) -> bool:
        """What the maker calls the device: "Hue smart plug", "On/Off plug"."""
        device = self.device(item)
        return bool(device and SOCKET.search(f"{device.model or ''} {device.model_id or ''}"))

    def is_relay_name(self, item: Item) -> bool:
        """The main feature of a device has no name of its own, further relays are numbered."""
        entry = item.entry
        if entry is None:
            return False
        own = entry.original_name
        if not entry.has_entity_name and entry.original_name_unprefixed is not None:
            own = entry.original_name_unprefixed
        return not own or CHANNEL.fullmatch(own) is not None

    def read_simple(self) -> None:
        for item in self.items.values():
            kind = {"cover": "cover", "climate": "climate", "vacuum": "vacuum", "media_player": "media"}.get(
                item.domain
            )
            if (
                kind is None
                or not item.usable
                or item.is_collection  # a group without registry entry
                or (kind == "cover" and item.device_class not in COVERS)
            ):
                continue
            self.add(item, kind, hue=item.platform == "hue")

    def is_hue_summary(self, item: Item) -> bool:
        """Hue adds one motion sensor for a whole room on top of the real ones. MotionAware, which is one, has
        no entity name of its own kind."""
        return item.platform == "hue" and bool(item.entry and item.entry.has_entity_name) and not self.physical(item)

    def read_sensors(self) -> None:
        found = [
            (item, kind)
            for item in self.items.values()
            if item.domain == "binary_sensor"
            and (kind := BINARY_KINDS.get(item.device_class))
            and item.usable
            and not item.is_collection
            and not self.is_hue_summary(item)
        ]
        occupied = {item.device_id for item, kind in found if kind == "presence" and item.device_id}
        found = [(item, kind) for item, kind in found if kind != "motion" or item.device_id not in occupied]
        count: dict[tuple[str | None, str], int] = {}
        for item, kind in found:
            count[item.device_id, kind] = count.get((item.device_id, kind), 0) + 1
        for item, kind in found:
            name = self.sensor_name(item, count[item.device_id, kind])
            self.add(item, kind, name, hue=item.platform == "hue")

    def read_buttons(self) -> None:
        buttons: dict[str, list[Item]] = {}
        doorbells: set[str] = set()
        for item in self.items.values():
            if item.domain != "event":
                continue
            if item.device_class == "doorbell" and item.device_id:
                doorbells.add(item.device_id)
            elif item.device_class == "button" and item.usable:
                buttons.setdefault(item.device_id or item.entity_id, []).append(item)
        for key, items in buttons.items():
            if key not in doorbells:
                item = min(items, key=lambda item: item.order)
                self.add(item, "button", self.sensor_name(item, 1), hue=item.platform == "hue")

    def read_air(self) -> None:
        """Room climate: temperature and humidity of a thing that is nothing else."""
        for device_id, items in self.siblings.items():
            if device_id in self.used or any(
                item.domain == "weather" or (item.domain in ("light", "climate") and not item.category)
                for item in items
            ):
                continue
            measured: dict[str, Item] = {}
            for item in items:
                if item.domain == "sensor" and item.usable and item.device_class:
                    measured.setdefault(item.device_class, item)
            main = measured.get("temperature")
            if main is None or "humidity" not in measured or WEATHER & measured.keys() or not self.physical(main):
                continue
            self.add(main, "air", self.device_name(main), hue=main.platform == "hue")

    # ------------------------------------------------------------------ cameras

    def read_cameras(self) -> None:
        """One for each thing: the first that can send a stream, see docs/cameras.md."""
        cameras: dict[str, list[Item]] = {}
        for item in self.items.values():
            if item.domain == "camera" and item.usable and not self.is_picture(item):
                cameras.setdefault(item.device_id or item.entity_id, []).append(item)
        for items in cameras.values():
            item = min(items, key=lambda item: (not item.streams, item.order))
            by = RECORDERS.get(item.platform or "")
            camera = {"how": "recorder" if by else "video" if item.streams else "photos", "saves": self.saves(item)}
            name = self.device_name(item) if item.device_id else self.name_of(item)
            self.add(item, "camera", name, camera=camera | ({"by": by} if by else {}))
            # what else the thing measures belongs to its sensors, only the battery matters for the camera itself
            roles = self.found[-1]["entities"]
            self.found[-1]["entities"] = {role: roles[role] for role in ("main", "battery") if role in roles}

    def is_picture(self, item: Item) -> bool:
        """A camera entity that films nothing: the overview of Frigate, its pictures of what it found, a robot's map."""
        if item.platform == "frigate" and item.entry:
            return any(word in item.entry.unique_id for word in ("birdseye", "snapshots"))
        return not item.streams and any(
            other.domain in ("vacuum", "lawn_mower") for other in self.siblings.get(item.device_id or "", ())
        )

    def saves(self, item: Item) -> bool:
        """Whether it has to be careful: it runs on a battery, or its pictures come through a cloud."""
        if any(other.device_class == "battery" for other in self.siblings.get(item.device_id or "", ())):
            return True
        try:  # only what is loaded already: an integration with a camera is, and nothing here may wait
            way = async_get_loaded_integration(self.hass, item.platform or "").iot_class
        except IntegrationNotLoaded:
            return False
        return bool(way) and not way.startswith(("local", "calculated"))

    def people(self) -> list[dict[str, Any]]:
        people: list[dict[str, Any]] = []
        for item in self.items.values():
            if item.domain != "person":
                continue
            person = {"id": item.id, "name": self.name_of(item)}
            trackers = item.attributes.get("device_trackers") or ()
            if phone := self.phone(trackers):
                person["phone"] = phone
            if trackers:
                person["tracked"] = True
            people.append(person)
        return sorted(people, key=lambda person: (person["name"].casefold(), person["id"]))

    def phone(self, trackers: list[str]) -> str | None:
        """What the companion app says about the phone behind the trackers of a person."""
        for tracker in trackers:
            entry = self.entities.async_get(tracker)
            if not entry or entry.platform != "mobile_app" or not entry.config_entry_id:
                continue
            app = self.hass.config_entries.async_get_entry(entry.config_entry_id)
            if system := str(app.data.get("os_name", "") if app else "").lower():
                if system in ("ios", "ipados"):
                    return "ios"
                if system == "android":
                    return "android"
                continue  # a computer with the app is not a phone
            device = self.device_registry.async_get(entry.device_id) if entry.device_id else None
            if isinstance(device, dr.DeviceEntry) and device.manufacturer:
                return "ios" if device.manufacturer == "Apple" else "android"
        return None


@callback
def _outside(hass: HomeAssistant) -> dict[str, bool]:
    """What the network looks like, without any address."""
    cloud = False
    try:  # only answers if the cloud is loaded and remote access is on
        get_url(hass, require_cloud=True)
        cloud = True
    except NoURLAvailableError:
        pass
    https = cloud or (hass.config.external_url or "").lower().startswith("https://")
    # "proxy": whether visitors arrive as themselves. Behind a proxy that is not set up, all of them look like the
    # proxy, and one who guesses wrongly would lock out everybody.
    return {"https": https, "proxy": cloud or _arrive_as_themselves(hass)}


@callback
def _arrive_as_themselves(hass: HomeAssistant) -> bool:
    """A proxy that is set up, or a certificate of Home Assistant's own, so nothing is in between. There is no official
    way to ask, so a change in Home Assistant may cost only this.
    """
    try:
        from homeassistant.components.http.config import DATA_STORE, ActiveConfigType

        if (store := hass.data.get(DATA_STORE)) is None:
            return False
        # pending settings only count while the server is on trial with them
        trial = store.active_config_type is ActiveConfigType.PENDING and store.pending
        config = store.pending if trial else store.stable
        proxied = bool(config.get("use_x_forwarded_for") and config.get("trusted_proxies"))
        return proxied or bool(config.get("ssl_certificate"))
    except ImportError, AttributeError:
        return False


@callback
def async_inventory(hass: HomeAssistant) -> dict[str, Any]:
    """Everything TARS can work with, ready to be sent as JSON."""
    reader = Reader(hass)
    groups = reader.read_lights()
    reader.read_plugs()
    reader.read_simple()
    reader.read_sensors()
    reader.read_buttons()
    reader.read_air()  # last: only what is nothing else yet
    reader.read_cameras()  # after it: a camera that also measures the air stays both
    reader.found.sort(key=lambda device: reader.place(device.get("area"), device["name"], device["id"]))

    floors = list(reader.floors.async_list_floors())
    known_floors = {floor.floor_id for floor in floors}
    return {
        "name": hass.config.location_name,
        "floors": [{"id": floor.floor_id, "name": floor.name, "level": floor.level or 0} for floor in floors],
        "areas": [
            {"id": area.id, "name": area.name, "icon": area.icon or "mdi:home-outline"}
            | ({"floor": area.floor_id} if area.floor_id in known_floors else {})
            for area in reader.areas.async_list_areas()
        ],
        "devices": reader.found,
        "groups": reader.groups(groups),
        "people": reader.people(),
        "found": [],
        "learned": [],
        "hue": any(entry.state is ConfigEntryState.LOADED for entry in hass.config_entries.async_entries("hue")),
        "outside": _outside(hass),
    }
