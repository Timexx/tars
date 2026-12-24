"""Turns what is written into plain facts. Nothing is run, rendered or triggered, templates are never evaluated."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any, Final

import probatio as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.target import (
    TargetSelection,
    async_extract_excluded_entity_ids,
    async_extract_referenced_entity_ids,
)
from homeassistant.helpers.template import Template
from homeassistant.util import slugify

from ..const import DOMAIN
from ..settings import Settings

SELECTORS: Final = ("entity_id", "device_id", "area_id", "floor_id", "label_id")
TOGGLES: Final = {"turn_on": "on", "turn_off": "off", "toggle": "toggle"}
WEEK: Final = frozenset(("mon", "tue", "wed", "thu", "fri", "sat", "sun"))

SAFETY_DOMAINS: Final = frozenset(("alarm_control_panel", "siren", "lock", "valve"))
SAFETY_CLASSES: Final = frozenset(("smoke", "gas", "moisture", "carbon_monoxide", "tamper", "safety", "heat", "lock"))
# a device with one of these is a detector as a whole. Tamper alone is not, many motion sensors have it.
DETECTOR_CLASSES: Final = frozenset(("smoke", "gas", "moisture", "carbon_monoxide", "heat"))
# purpose triggers and conditions that are about safety by their very name
SAFETY_KEYS: Final = re.compile(
    r"^(alarm_control_panel|lock|siren|valve|moisture)\.|^air_quality\.(is_)?(smoke|gas|co)(_|$)"
)

# event types that only a person causes
HAND_EVENTS: Final = frozenset(
    (
        "zha_event", "deconz_event", "hue_event", "lutron_caseta_button_event", "shelly.click",
        "zwave_js_value_notification", "mobile_app_notification_action", "ios.notification_action_fired",
        "ios.action_fired", "html5_notification.clicked", "tag_scanned", "xiaomi_aqara.click",
        "bthome_ble_event", "xiaomi_ble_event", "homekit_state_change", "insteon.button_pressed",
        "homematic.keypress",
    )
)  # fmt: skip
ENTITY_PLATFORMS: Final = frozenset(
    (
        "alarm_control_panel", "binary_sensor", "button", "climate", "cover", "device_tracker", "event", "fan",
        "humidifier", "lawn_mower", "light", "lock", "media_player", "number", "remote", "select", "sensor", "siren",
        "switch", "text", "update", "vacuum", "valve", "water_heater",
    )
)  # fmt: skip
# device triggers of these integrations are remotes and wall switches, unless the type says otherwise
REMOTE_DOMAINS: Final = frozenset(
    (
        "zha", "deconz", "hue", "lutron_caseta", "shelly", "bthome", "xiaomi_ble", "tasmota", "matter",
        "homekit_controller", "zwave_js", "homematicip_cloud", "nest", "rfxtrx", "insteon",
    )
)  # fmt: skip
NOT_BY_HAND: Final = re.compile(r"offline|online|motion|occup|vibrat|open|clos|status|value_updated|dropped|lux")

# services of these integrations can change lamps in ways that are not written down
LIGHT_INTEGRATIONS: Final = frozenset(
    (
        "adaptive_lighting", "deconz", "elgato", "flux_led", "hue", "knx", "lifx", "nanoleaf", "shelly", "tasmota",
        "tplink", "tuya", "wiz", "wled", "yeelight", "zha", "zwave_js",
    )
)  # fmt: skip
# what homeassistant.turn_on and turn_off reach besides light and switch
GENERIC_DOMAINS: Final = frozenset(
    (
        "automation", "camera", "climate", "fan", "humidifier", "input_boolean", "media_player", "remote", "siren",
        "vacuum", "water_heater",
    )
)  # fmt: skip
HELPER_DOMAINS: Final = frozenset(
    ("counter", "input_boolean", "input_button", "input_datetime", "input_number", "input_select", "input_text",
     "number", "select", "text")
)  # fmt: skip
EFFECT_OF_DOMAIN: Final = {
    "automation": "automation",
    "button": "press",
    "climate": "climate",
    "fan": "fan",
    "humidifier": "climate",
    "lawn_mower": "vacuum",
    "media_player": "media",
    "vacuum": "vacuum",
    "water_heater": "climate",
}
OWN_HANDLING: Final = frozenset(("light", "switch", "scene", "script"))
SILENT_DOMAINS: Final = frozenset(("logbook", "logger", "recorder", "system_log", "group"))
COMMAND_DOMAINS: Final = frozenset(("hassio", "mqtt", "pyscript", "python_script", "rest_command", "shell_command"))

_ENTITY: Final = re.compile(r"\b([a-z_]+)\.([a-z0-9_]+)\b")
_REGISTRY_ID: Final = re.compile(r"[0-9a-f]{32}")
_MARKS: Final = ("{{", "{%", "{#")


# ------------------------------------------------------------------ looking at configuration


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return list(value) if isinstance(value, list | tuple | set) else [value]


def text_of(value: Any) -> Any:
    """The string behind a value the validation has already turned into a template."""
    return value.template if isinstance(value, Template) else value


def is_template(value: Any) -> bool:
    value = text_of(value)
    return isinstance(value, str) and any(mark in value for mark in _MARKS)


def strings(value: Any) -> Iterator[str]:
    """Every string anywhere inside a piece of configuration, keys included."""
    stack = [value]
    while stack:
        item = text_of(stack.pop())
        if isinstance(item, str):
            yield item
        elif isinstance(item, Mapping):
            stack.extend(item)
            stack.extend(item.values())
        elif isinstance(item, list | tuple | set):
            stack.extend(item)


def templates(value: Any) -> Iterator[str]:
    return (text for text in strings(value) if is_template(text))


def seconds_of(value: Any) -> float | None:
    """A duration in seconds, None if it is not written down."""
    value = text_of(value)
    if value is None or is_template(value) or (isinstance(value, Mapping) and any(True for _ in templates(value))):
        return None
    try:
        period: timedelta = cv.time_period(value)
    except vol.Invalid, ValueError, TypeError, OverflowError:
        return None
    return period.total_seconds()


def number_of(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    with suppress(ValueError, TypeError):
        return float(value)
    return None


def domain_of(entity_id: str) -> str:
    return entity_id.partition(".")[0]


# ------------------------------------------------------------------ what Home Assistant has


@dataclass
class Targets:
    """What an action is aimed at, as far as it is written down."""

    named: set[str] = field(default_factory=set)
    reached: set[str] = field(default_factory=set)
    """through a device, area, floor or label"""
    excluded: set[str] = field(default_factory=set)
    everything: bool = False
    open: bool = False
    """part of it is a template, there may be more"""
    hints: set[str] = field(default_factory=set)
    unclear_exclude: bool = False


class Home:
    """Home Assistant and the settings of TARS, as far as reading automations needs them."""

    def __init__(self, hass: HomeAssistant, settings: Settings) -> None:
        self.hass = hass
        self.settings = settings
        self.language: str = settings["language"]
        self.entities = er.async_get(hass)
        self.devices = dr.async_get(hass)
        self._placed: dict[str, dict[str, Any]] = settings["devices"]
        self._leaves: dict[str, frozenset[str]] = {}
        self._safety: dict[str, str | None] = {}
        self._domains: dict[str, list[str]] | None = None
        self._wrapped = self._switches_as_lights()
        self.has_lamp_switches = bool(self._wrapped) or any(
            self.is_lamp(entity_id) for entity_id in self.ids_of("switch")
        )

    def _switches_as_lights(self) -> dict[str, str]:
        """Sockets that Home Assistant shows as a light (switch_as_x): the same lamp under two names."""
        wrapped: dict[str, str] = {}
        for entry in self.hass.config_entries.async_entries("switch_as_x"):
            if entry.options.get("target_domain") != "light":
                continue
            switch = self.resolve(entry.options.get("entity_id"))
            for light in er.async_entries_for_config_entry(self.entities, entry.entry_id):
                if switch and light.domain == "light":
                    wrapped[switch] = light.entity_id
        return wrapped

    def resolve(self, value: Any) -> str | None:
        """An entity id, written as such or as the id of the registry."""
        if not isinstance(value, str) or not value:
            return None
        value = value.strip().lower()
        if _REGISTRY_ID.fullmatch(value):
            entry = self.entities.entities.get_entry(value)
            return entry.entity_id if entry else None
        return value

    def exists(self, entity_id: str) -> bool:
        if self.hass.states.get(entity_id) is not None:
            return True
        entry = self.entities.async_get(entity_id)
        return entry is not None and not entry.disabled

    def ids_of(self, domain: str) -> list[str]:
        if self._domains is None:
            found: dict[str, set[str]] = {}
            for entity_id in self.hass.states.async_entity_ids():
                found.setdefault(domain_of(entity_id), set()).add(entity_id)
            for entry in self.entities.entities.values():
                if not entry.disabled:
                    found.setdefault(entry.domain, set()).add(entry.entity_id)
            self._domains = {key: sorted(value) for key, value in found.items()}
        return self._domains.get(domain, [])

    def ref(self, entity_id: str) -> str:
        """The id TARS uses in its settings."""
        entry = self.entities.async_get(entity_id)
        return entry.id if entry else entity_id

    def placed(self, entity_id: str) -> Mapping[str, Any]:
        return self._placed.get(self.ref(entity_id)) or self._placed.get(entity_id) or {}

    def is_lamp(self, entity_id: str) -> bool:
        domain = domain_of(entity_id)
        if domain not in ("light", "switch") or not self.exists(entity_id):
            return False
        return domain == "light" or bool(self.placed(entity_id).get("lamp"))

    def members(self, entity_id: str) -> list[str]:
        if domain_of(entity_id) not in ("group", "light", "switch", "binary_sensor", "cover"):
            return []
        state = self.hass.states.get(entity_id)
        value = state.attributes.get("entity_id") if state else None
        return [item for item in value if isinstance(item, str)] if isinstance(value, list | tuple) else []

    def leaves(self, entity_id: str) -> frozenset[str]:
        """The single entities behind a group, a group in a group, a Hue room or zone."""
        if (known := self._leaves.get(entity_id)) is None:
            known = self._leaves[entity_id] = frozenset(self._walk_group(entity_id, set()))
        return known

    def _walk_group(self, entity_id: str, seen: set[str]) -> Iterator[str]:
        if entity_id in seen:
            return
        seen.add(entity_id)
        if wrapped := self._wrapped.get(entity_id):
            yield wrapped
        elif members := self.members(entity_id):
            for member in members:
                yield from self._walk_group(member, seen)
        elif not ((entry := self.entities.async_get(entity_id)) and entry.platform == "group"):
            # a group whose members are unknown is not a lamp of its own
            yield entity_id

    def lamps_in(self, entity_ids: Iterable[str]) -> set[str]:
        return {leaf for entity_id in entity_ids for leaf in self.leaves(entity_id) if self.is_lamp(leaf)}

    def classes(self, entity_id: str) -> set[str]:
        """Every device class it goes by. For safety one of them is enough."""
        found: set[str | None] = set()
        if state := self.hass.states.get(entity_id):
            found.add(state.attributes.get("device_class"))
        if entry := self.entities.async_get(entity_id):
            found |= {entry.device_class, entry.original_device_class}
        return {str(item) for item in found if item}

    def platform(self, entity_id: str) -> str | None:
        entry = self.entities.async_get(entity_id)
        return entry.platform if entry else None

    def safety_of(self, entity_id: str) -> str | None:
        """What makes this entity a matter of safety, if anything."""
        if entity_id not in self._safety:
            self._safety[entity_id] = None
            self._safety[entity_id] = self._safety_of(entity_id)
        return self._safety[entity_id]

    def _safety_of(self, entity_id: str) -> str | None:
        domain = domain_of(entity_id)
        if domain in SAFETY_DOMAINS:
            return domain
        if domain == "binary_sensor" and (found := self.classes(entity_id) & SAFETY_CLASSES):
            return min(found)
        # a meter that counts water or gas may be there to notice a burst pipe or a leak
        if domain == "sensor" and (found := self.classes(entity_id) & {"carbon_monoxide", "water", "gas"}):
            return min(found)
        return next((kind for member in self.members(entity_id) if (kind := self.safety_of(member))), None)

    def detector(self, device_id: Any) -> str | None:
        """A device that watches for danger, whatever of it is used."""
        if not isinstance(device_id, str):
            return None
        for entry in er.async_entries_for_device(self.entities, device_id):
            if entry.domain in SAFETY_DOMAINS:
                return entry.domain
            if entry.domain in ("binary_sensor", "sensor") and (
                found := self.classes(entry.entity_id) & DETECTOR_CLASSES
            ):
                return min(found)
        return None

    def mentioned(self, value: Any) -> set[str]:
        """Entities whose id appears anywhere, inside templates too."""
        found: set[str] = set()
        for text in strings(value):
            if _REGISTRY_ID.fullmatch(text):
                if entity_id := self.resolve(text):
                    found.add(entity_id)
                continue
            for match in _ENTITY.finditer(text.lower().replace("states.", " ")):
                if self.exists(match[0]):
                    found.add(match[0])
        return found

    def hinted(self, value: Any) -> set[str]:
        return self.lamps_in(self.mentioned(value))

    def name(self, entity_id: str) -> str:
        if name := self.placed(entity_id).get("name"):
            return str(name)
        if (state := self.hass.states.get(entity_id)) and (name := state.attributes.get("friendly_name")):
            return str(name)
        if (entry := self.entities.async_get(entity_id)) and (name := entry.name or entry.original_name):
            return str(name)
        return entity_id.partition(".")[2].replace("_", " ").capitalize()

    def room(self, entity_id: str) -> str | None:
        if room := self.placed(entity_id).get("room"):
            return str(room)
        if not (entry := self.entities.async_get(entity_id)):
            return None
        if entry.area_id:
            return entry.area_id
        device = self.devices.async_get(entry.device_id) if entry.device_id else None
        return device.area_id if device else None

    def recipient(self, service: str) -> str | None:
        """Who a notify service reaches: the person if the phone belongs to one."""
        if service in ("notify", "send_message", "persistent_notification"):
            return None
        if not service.startswith("mobile_app_"):
            return service.replace("_", " ").title()
        slug = service.removeprefix("mobile_app_")
        for device in self.devices.devices.values():
            name = device.name_by_user or device.name
            if not name or slugify(name) != slug or not any(i[0] == "mobile_app" for i in device.identifiers):
                continue
            phones = {e.entity_id for e in er.async_entries_for_device(self.entities, device.id)}
            for owner in self.hass.states.async_all("person"):
                if phones & set(owner.attributes.get("device_trackers") or ()):
                    return owner.name
            return name
        return slug.replace("_", " ").title()

    def hue_scene_lamps(self, entity_id: str) -> set[str] | None:
        """The lamps of the Hue room or zone a scene belongs to, None if that can't be told."""
        groups: list[str] = []
        entry = self.entities.async_get(entity_id)
        if entry and entry.device_id:
            groups = [
                other.entity_id
                for other in er.async_entries_for_device(self.entities, entry.device_id)
                if other.domain == "light" and self.members(other.entity_id)
            ]
        if groups:
            return self.lamps_in(groups) or None
        state = self.hass.states.get(entity_id)
        return self.hue_group_lamps(state.attributes.get("group_name")) if state else None

    def hue_group_lamps(self, name: Any) -> set[str] | None:
        """The lamps of the Hue room or zone with this name, None if there is none or more than one."""
        groups = [
            light.entity_id
            for light in self.hass.states.async_all("light")
            if isinstance(name, str) and light.attributes.get("is_hue_group") and light.name == name
        ]
        return self.lamps_in(groups) or None if len(groups) == 1 else None

    def targets(self, *sources: Any) -> Targets:
        """The target written in an action. Later sources win, as when Home Assistant merges them."""
        merged: dict[str, Any] = {}
        for source in sources:
            if isinstance(source, Mapping):
                merged.update(source)
        found = Targets()
        selection: dict[str, list[str]] = {}
        for key in SELECTORS:
            for item in as_list(merged.get(key)):
                self._add_target(found, selection, key, text_of(item))
        if selection:
            selected = async_extract_referenced_entity_ids(self.hass, TargetSelection(selection), expand_group=False)
            found.reached = selected.indirectly_referenced - found.named
        if (exclude := merged.get("exclude")) is not None:
            self._exclude(found, exclude)
        return found

    def _add_target(self, found: Targets, selection: dict[str, list[str]], key: str, item: Any) -> None:
        if not isinstance(item, str) or is_template(item):
            found.open = True
            found.hints |= self.hinted(item)
            return
        if key != "entity_id":
            if item != "none":
                selection.setdefault(key, []).append(item)
            return
        for part in (piece.strip().lower() for piece in item.split(",")):
            if part == "all":
                found.everything = True
            elif part and part != "none":
                if entity_id := self.resolve(part):
                    found.named.add(entity_id)

    def _exclude(self, found: Targets, exclude: Any) -> None:
        if not isinstance(exclude, Mapping) or any(True for _ in templates(exclude)):
            found.unclear_exclude = True
            return
        inner = self.targets(exclude)
        selection = {key: as_list(exclude.get(key)) for key in SELECTORS if key != "entity_id" and exclude.get(key)}
        excluded = set(inner.named)
        if selection:
            excluded |= async_extract_excluded_entity_ids(
                self.hass, TargetSelection({"exclude": selection}), expand_group=False
            )
        found.excluded = excluded | {leaf for entity_id in excluded for leaf in self.leaves(entity_id)}

    def split(self, targets: Targets, domains: tuple[str, ...]) -> tuple[set[str], set[str], bool]:
        """The lamps a service of these domains reaches, the other things it reaches, and whether one is gone."""
        lamps: set[str] = set()
        others: set[str] = set()
        gone = False
        ids = targets.named | targets.reached
        if targets.everything:
            ids |= {entity_id for domain in domains for entity_id in self.ids_of(domain)}
        for entity_id in ids - targets.excluded:
            domain = domain_of(entity_id)
            if domain != "group" and domain not in domains:
                continue
            if not self.exists(entity_id):
                gone |= domain == "light" or bool(self.placed(entity_id).get("lamp"))
                continue
            for leaf in self.leaves(entity_id) - targets.excluded:
                if domain == "group" and domain_of(leaf) not in domains:
                    continue
                (lamps if self.is_lamp(leaf) else others).add(leaf)
        return lamps, others, gone


# ------------------------------------------------------------------ the facts about one automation


@dataclass(frozen=True, slots=True)
class Trigger:
    index: int
    id: str
    kind: str
    """toggle: a switch or helper, by hand unless something else writes it"""
    entity: str | None = None
    at: int | None = None
    """minutes after midnight"""
    fixed: bool = False
    """the time is written here and nowhere else"""
    hold: float | None = 0.0
    """the `for` in seconds, None if it is not written down"""
    weekdays: frozenset[str] = WEEK


@dataclass(frozen=True, slots=True)
class Switching:
    lamps: frozenset[str]
    do: str
    """on, off or toggle"""
    reach: frozenset[int]
    """the triggers that can lead here"""
    days: frozenset[str] | None
    """None: depends on the day in a way that can't be told"""
    waited: float | None
    timeout: float | None
    ramp: bool = False
    level: float | None = None
    climbs: bool = False
    """each time a bit brighter, which in a loop with pauses makes a slow light"""
    beside: bool = False
    """off as part of a scene that turns other lamps on"""


@dataclass(frozen=True, slots=True)
class Effect:
    """Something besides light that would stop as well."""

    kind: str
    name: str | None = None
    entity: str | None = None


@dataclass(frozen=True, slots=True)
class Quiet:
    on: bool
    reach: frozenset[int]
    days: frozenset[str] | None
    waited: float | None


@dataclass
class Facts:
    triggers: list[Trigger] = field(default_factory=list)
    switchings: list[Switching] = field(default_factory=list)
    hints: set[str] = field(default_factory=set)
    """lamps that may be switched"""
    loose: set[str] = field(default_factory=set)
    """lamps named in variables, which only count if something can't be read"""
    open: bool = False
    """lamps may be switched that are not named anywhere"""
    gone: bool = False
    """something it names does not exist"""
    effects: list[Effect] = field(default_factory=list)
    safety: set[str] = field(default_factory=set)
    routine: set[str] = field(default_factory=set)
    """the part of `safety` that comes from locking up, arming or closing"""
    writes: set[str] = field(default_factory=set)
    """helpers and switches that it sets itself"""
    started: dict[str, float | None] = field(default_factory=dict)
    """timers and how long they run"""
    quiet: list[Quiet] = field(default_factory=list)
    weather: bool = False
    errors: list[str] = field(default_factory=list)

    def certain(self) -> set[str]:
        return {lamp for switching in self.switchings for lamp in switching.lamps}

    def possible(self) -> set[str]:
        """Lamps that are only hinted at."""
        loose = self.loose if self.open or self.hints else set()
        return (self.hints | loose) - self.certain()


@dataclass(frozen=True, slots=True)
class _Path:
    reach: frozenset[int]
    days: frozenset[str] | None
    sure: bool = True
    in_script: bool = False


@dataclass(slots=True)
class _Clock:
    waited: float | None = 0.0
    timeout: float | None = None

    def add(self, seconds: float | None) -> None:
        self.waited = None if self.waited is None or seconds is None else self.waited + seconds


def _climbs(data: Mapping[str, Any]) -> bool:
    if (step := data.get("brightness_step", data.get("brightness_step_pct"))) is not None:
        return is_template(step) or (number_of(step) or 0) > 0
    return is_template(data.get("brightness", data.get("brightness_pct")))


def _only_maybe_triggered(config: Mapping[str, Any]) -> bool:
    """Every trigger that is not switched off is switched on by a template."""
    items = as_list(config.get("triggers", config.get("trigger")))
    states = [item.get("enabled", True) for item in items if isinstance(item, Mapping)]
    states = [state for state in states if state is not False]
    return bool(states) and all(state is not True for state in states)


def _both(first: frozenset[str] | None, second: frozenset[str] | None) -> frozenset[str] | None:
    return None if first is None or second is None else first & second


class Reader:
    """Reads one automation, following the scripts, scenes and automations it calls."""

    def __init__(self, home: Home, scripts: Mapping[str, Any], automations: Mapping[str, Any]) -> None:
        self.home = home
        self.facts = Facts()
        self._scripts = scripts
        """by entity id and by `script.<object id>`, the name it is called by"""
        self._automations = automations
        self._created: dict[str, Mapping[str, Any] | None] = {}
        self._stack: list[str] = []
        self.called: dict[str, Any] = {}
        """configuration of every script and automation it calls: what the person says yes to as well"""
        self._seen: set[tuple[str, _Path]] = set()
        self._ids: dict[str, set[int]] = {}

    def read(self, config: Mapping[str, Any]) -> Facts:
        facts = self.facts
        facts.triggers = self.triggers(config.get("triggers", config.get("trigger")))
        for trigger in facts.triggers:
            self._ids.setdefault(trigger.id, set()).add(trigger.index)
        for key in ("variables", "trigger_variables"):
            facts.loose |= self.home.hinted(config.get(key))
            self._safety(config.get(key))
        path = _Path(frozenset(t.index for t in facts.triggers), WEEK, sure=not _only_maybe_triggered(config))
        path = self._restrict(path, config.get("conditions", config.get("condition")))
        self._sequence(config.get("actions", config.get("action")), path, _Clock())
        return facts

    def signs(self, config: Any) -> None:
        """Traces of a lamp in a configuration that can't be run as it is."""
        facts = self.facts
        facts.hints |= self.home.hinted(config)
        stack = [config]
        while stack:
            item = stack.pop()
            if isinstance(item, Mapping):
                selection = {key: item[key] for key in SELECTORS[1:] if key in item}
                if selection:
                    targets = self.home.targets(selection)
                    facts.hints |= self.home.split(targets, ("light", "switch"))[0]
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)
        if any(text.startswith(("light.", "scene.")) for text in strings(config)):
            facts.open = True
        self._safety(config)

    # -------------------------------------------------------------- safety

    def _safety(self, config: Any) -> None:
        """Anything a trigger or condition watches for that makes it a matter of safety."""
        facts = self.facts
        for entity_id in self.home.mentioned(config):
            if domain_of(entity_id) == "weather":
                facts.weather = True
            if kind := self.home.safety_of(entity_id):
                facts.safety.add(kind)
        for text in templates(config):
            facts.safety |= {domain for domain in SAFETY_DOMAINS if f"states.{domain}" in text}
            if "device_class" in text:
                facts.safety |= {kind for kind in SAFETY_CLASSES if f"'{kind}'" in text or f'"{kind}"' in text}

    # -------------------------------------------------------------- triggers

    def triggers(self, config: Any) -> list[Trigger]:
        flat: list[Any] = []
        for item in as_list(config):
            nested = isinstance(item, Mapping) and set(item) == {"triggers"}
            flat.extend(as_list(item["triggers"]) if nested else [item])
        found: list[Trigger] = []
        for index, item in enumerate(flat):
            if not isinstance(item, Mapping):
                self.facts.errors.append("TriggerNotReadable")
                continue
            if item.get("enabled", True) is False:
                continue
            self._safety(item)
            found.extend(self._trigger(index, str(item.get("id", index)), item))
        return found

    def _trigger(self, index: int, ident: str, item: Mapping[str, Any]) -> Iterator[Trigger]:
        platform = str(text_of(item.get("trigger", item.get("platform", ""))))
        options = item.get("options") if isinstance(item.get("options"), Mapping) else {}
        base = Trigger(index, ident, "other", hold=self._hold(item.get("for", options.get("for"))))
        if "." in platform and platform != "":
            yield from self._purpose(base, platform, item)
        elif reader := getattr(self, f"_on_{platform}", None):
            yield from reader(base, item)
        else:
            yield replace(
                base, kind={"tag": "hand", "conversation": "hand", "calendar": "calendar"}.get(platform, "other")
            )

    def _hold(self, value: Any) -> float | None:
        return 0.0 if value is None else seconds_of(value)

    def _on_state(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        ids = self._entity_ids(item.get("entity_id"))
        before, after = as_list(item.get("from")), as_list(item.get("to"))
        for entity_id in ids:
            kind = self._kind_of(entity_id, before, after)
            if kind == "motion_off" and "on" in after:
                yield replace(base, kind="motion", entity=entity_id, hold=0.0)
            elif kind == "motion" and not after and "on" in before:
                kind = "motion_off"
            yield replace(base, kind=kind, entity=entity_id)
        if not ids:
            yield base

    def _on_numeric_state(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        for entity_id in self._entity_ids(item.get("entity_id")) or [""]:
            bright = "illuminance" in self.home.classes(entity_id)
            yield replace(base, kind="brightness" if bright else "other", entity=entity_id or None)

    def _on_time(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        days = frozenset(as_list(item.get("weekday"))) or WEEK
        for at in as_list(item.get("at")):
            at = text_of(at)
            minutes, fixed, entity_id = None, False, None
            if isinstance(at, str) and not is_template(at) and ":" in at:
                with suppress(vol.Invalid, ValueError):
                    moment = cv.time(at)
                    minutes, fixed = moment.hour * 60 + moment.minute, True
            elif isinstance(at, str):
                entity_id = self.home.resolve(at)
                state = self.home.hass.states.get(entity_id) if entity_id else None
                if state and domain_of(state.entity_id) == "input_datetime" and "hour" in state.attributes:
                    minutes = state.attributes["hour"] * 60 + state.attributes["minute"]
            elif hasattr(at, "hour"):
                minutes, fixed = at.hour * 60 + at.minute, True
            yield replace(base, kind="time", at=minutes, fixed=fixed, entity=entity_id, weekdays=days)

    def _on_time_pattern(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        yield replace(base, kind="time")

    def _on_sun(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        yield replace(base, kind="sunrise" if item.get("event") == "sunrise" else "sunset")

    def _on_zone(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        yield replace(base, kind="leave" if item.get("event") == "leave" else "arrive")

    def _on_geo_location(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        yield replace(base, kind="presence")

    def _on_template(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        yield base

    def _on_mqtt(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        yield base

    def _on_device(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        domain = str(item.get("domain", ""))
        kind = str(item.get("type", ""))
        entity_id = self.home.resolve(item.get("entity_id"))
        if domain in SAFETY_DOMAINS:
            self.facts.safety.add(domain)
        elif not entity_id and (found := self.home.detector(item.get("device_id"))):
            self.facts.safety.add(found)
        if domain == "binary_sensor" and kind in ("motion", "occupied", "no_motion", "not_occupied"):
            what = "motion_off" if kind.startswith("no") else "motion"
        elif domain == "binary_sensor" and kind in ("opened", "not_opened"):
            what = "contact"
        elif domain in ("button", "mqtt", "mobile_app"):
            what = "hand"
        elif domain in ENTITY_PLATFORMS:
            what = self._kind_of(entity_id, [], ["off"] if kind == "turned_off" else []) if entity_id else "other"
        elif domain in REMOTE_DOMAINS and not NOT_BY_HAND.search(f"{kind} {item.get('subtype', '')}".lower()):
            what = "hand"
        else:
            what = "other"
        yield replace(base, kind=what, entity=entity_id)

    def _on_event(self, base: Trigger, item: Mapping[str, Any]) -> Iterator[Trigger]:
        types = {str(text_of(event)) for event in as_list(item.get("event_type"))}
        data = item.get("event_data") if isinstance(item.get("event_data"), Mapping) else {}
        if found := self.home.detector(data.get("device_id")):
            self.facts.safety.add(found)
        if types and types <= {"timer.finished"}:
            for entity_id in self._entity_ids(data.get("entity_id")) or [""]:
                yield replace(base, kind="timer", entity=entity_id or None)
            return
        if types and types <= HAND_EVENTS:
            yield replace(base, kind="hand")
            return
        for event in sorted(types) or [""]:
            yield replace(base, entity=f"event:{event}")

    def _purpose(self, base: Trigger, key: str, item: Mapping[str, Any]) -> Iterator[Trigger]:
        """The triggers that name what happens, such as `motion.detected`."""
        domain, _, name = key.partition(".")
        if SAFETY_KEYS.match(key):
            self.facts.safety.add(key.partition(".")[2].split("_")[0] if domain == "air_quality" else domain)
        targets = self.home.targets(item.get("target"))
        ids = sorted(targets.named | targets.reached)
        fixed = {
            "sun": "sunrise" if name in ("sunrise", "dawn") else "sunset",
            "zone": {"entered": "arrive", "left": "leave"}.get(name, "presence"),
            "motion": "motion_off" if name == "cleared" else "motion",
            "occupancy": "motion_off" if name == "cleared" else "motion",
            "door": "contact",
            "window": "contact",
            "gate": "contact",
            "garage_door": "contact",
            "illuminance": "brightness",
            "timer": "timer" if name == "finished" else "other",
            "calendar": "calendar",
            "schedule": "time",
            "button": "hand",
        }.get(domain)
        wanted = {
            "button": ("button", "input_button"),
            "motion": ("binary_sensor",),
            "occupancy": ("binary_sensor",),
            "timer": ("timer",),
        }.get(domain)
        if wanted:
            ids = [entity_id for entity_id in ids if domain_of(entity_id) in wanted]
        if fixed:
            for entity_id in ids or [None]:
                # an input button may be pressed by an automation, then it is nobody's hand
                pressed = entity_id is not None and domain_of(entity_id) == "input_button"
                yield replace(base, kind="toggle" if pressed else fixed, entity=entity_id)
        elif domain in ("event", "switch"):
            ids = [entity_id for entity_id in ids if domain_of(entity_id) == domain]
            for entity_id in ids:
                yield replace(base, kind=self._kind_of(entity_id, [], []), entity=entity_id)
            if not ids:
                yield replace(base, kind="hand" if domain == "event" else "other")
        else:
            yield base

    def _entity_ids(self, value: Any) -> list[str]:
        found: list[str] = []
        for item in as_list(value):
            item = text_of(item)
            if isinstance(item, str) and not is_template(item):
                found.extend(e for part in item.split(",") if (e := self.home.resolve(part)))
        return found

    def _kind_of(self, entity_id: str, before: list[Any], after: list[Any]) -> str:
        """What it means that this entity changes. Never decided by a name."""
        home = self.home
        domain = domain_of(entity_id)
        classes = home.classes(entity_id)
        if domain == "button":
            return "hand"
        if domain in ("input_button", "input_boolean"):
            return "toggle"
        if domain == "switch":
            automatic = home.is_lamp(entity_id) or "outlet" in classes or home.platform(entity_id) in (
                "adaptive_lighting", "circadian_lighting", "flux", "hue", "template",
            )  # fmt: skip
            return "other" if automatic else "toggle"
        if domain == "event":
            if "motion" in classes:
                return "motion"
            return "other" if "doorbell" in classes else "hand"
        if domain == "sun":
            return "sunrise" if "above_horizon" in after else "sunset"
        if domain in ("person", "device_tracker"):
            if "home" in after:
                return "arrive"
            return "leave" if "home" in before or "not_home" in after else "presence"
        if domain == "zone":
            return "presence"
        if domain == "binary_sensor":
            # wall switches are wired to the inputs of Shelly relays, which Home Assistant gives the class "power"
            if home.platform(entity_id) == "shelly" and classes <= {"power"}:
                return "hand"
            if classes & {"motion", "occupancy", "presence", "moving"}:
                return "motion_off" if "off" in after else "motion"
            return "contact" if classes & {"door", "window", "opening", "garage_door"} else "other"
        if domain == "sensor":
            entry = home.entities.async_get(entity_id)
            # remotes of Zigbee bridges report their buttons as a sensor, told apart by the id of the integration
            if entry and entry.platform in ("mqtt", "deconz") and re.search(r"_(action|click)", entry.unique_id):
                return "hand"
            return "brightness" if "illuminance" in classes else "other"
        return {"timer": "timer", "weather": "weather", "schedule": "time", "calendar": "calendar"}.get(domain, "other")

    # -------------------------------------------------------------- conditions

    def _restrict(self, path: _Path, conditions: Any) -> _Path:
        """The path behind these conditions: which triggers get through, and on which days."""
        reach, days = self._conditions(as_list(conditions), "and")
        if reach is not None and not path.in_script:
            path = replace(path, reach=path.reach & reach)
        return replace(path, days=_both(path.days, days))

    def _conditions(self, items: list[Any], join: str) -> tuple[frozenset[int] | None, frozenset[str] | None]:
        results = [self._condition(item) for item in items]
        results = [result for result in results if result is not None]
        reaches = [reach for reach, _ in results]
        days: frozenset[str] | None = WEEK
        if join == "and":
            limited = [reach for reach in reaches if reach is not None]
            for _, day in results:
                days = _both(days, day)
            return (frozenset.intersection(*limited) if limited else None), days
        if any(day != WEEK for _, day in results):
            days = None
        if join == "or" and reaches and all(reach is not None for reach in reaches):
            return frozenset().union(*reaches), days
        return None, days

    def _condition(self, item: Any) -> tuple[frozenset[int] | None, frozenset[str] | None] | None:
        """None for a condition that is switched off."""
        item = text_of(item)
        self._safety(item)
        if isinstance(item, str):
            return None, (None if re.search(r"weekday|workday|%[aAuw]", item) else WEEK)
        if not isinstance(item, Mapping):
            return None, WEEK
        if (enabled := item.get("enabled", True)) is False:
            return None
        for join in ("and", "or", "not"):
            if join in item:
                return self._conditions(as_list(item[join]), join)
        kind = item.get("condition")
        if isinstance(kind, list):
            return self._conditions(kind, "and")
        kind = str(text_of(kind))
        reach, days = None, WEEK
        if kind in ("and", "or", "not"):
            reach, days = self._conditions(as_list(item.get("conditions")), kind)
        elif kind == "trigger":
            reach = frozenset().union(*(self._ids.get(str(i), ()) for i in as_list(item.get("id"))))
        elif kind == "time" and item.get("weekday"):
            days = frozenset(as_list(item["weekday"]))
        elif kind == "template" or is_template(kind):
            text = " ".join(strings(item))
            days = None if re.search(r"weekday|workday|%[aAuw]", text) else WEEK
        elif kind == "state":
            days = self._workday(item)
        elif kind == "device":
            domain = str(item.get("domain", ""))
            if domain in SAFETY_DOMAINS:
                self.facts.safety.add(domain)
        elif SAFETY_KEYS.match(kind):
            self.facts.safety.add(kind.partition(".")[0])
        # a condition switched on or off by a template can't be relied upon to keep anything out
        return (reach, days) if enabled is True else (None, None if days != WEEK else WEEK)

    def _workday(self, item: Mapping[str, Any]) -> frozenset[str] | None:
        """A workday sensor in a state condition."""
        if not any(self.home.platform(e) == "workday" for e in self._entity_ids(item.get("entity_id"))):
            return WEEK
        free = {
            ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[day] for day in self.home.settings["house"]["freeDays"]
        }
        states = [str(text_of(state)) for state in as_list(item.get("state"))]
        return WEEK - free if states == ["on"] else None

    # -------------------------------------------------------------- actions

    def _sequence(self, steps: Any, path: _Path, clock: _Clock) -> bool:
        """Walks a list of steps. True if the run always ends inside of it."""
        for step in as_list(steps):
            if not isinstance(step, Mapping):
                self.facts.errors.append("StepNotReadable")
                continue
            if (enabled := step.get("enabled", True)) is False:
                continue
            here = path if enabled is True else replace(path, sure=False)
            try:
                kind = cv.determine_script_action(dict(step))
            except ValueError:
                self.facts.errors.append("UnknownStep")
                self.signs(step)
                continue
            if kind == "condition":
                restricted = self._restrict(path, step)
                path = restricted if enabled is True else path
                continue
            handler: Callable[..., bool | None] | None = getattr(self, f"_do_{kind}", None)
            if handler is None:
                self.facts.errors.append("UnknownStep")
                self.signs(step)
            elif handler(step, here, clock) and enabled is True:
                return True
            elif kind in ("if", "choose") and self._stops_on_some_days(step):
                path = replace(path, days=None)
        return False

    def _stops_on_some_days(self, step: Mapping[str, Any]) -> bool:
        """What follows then runs on the other days only."""
        if "stop" not in strings(step):
            return False
        asked = [step.get("if")]
        asked += [option.get("conditions", option.get("condition")) for option in as_list(step.get("choose"))]
        return any(self._conditions(as_list(conditions), "and")[1] != WEEK for conditions in asked)

    def _unreachable(self, path: _Path) -> bool:
        """No trigger gets here. Without any trigger it can still be run by hand or be called."""
        return bool(self.facts.triggers) and not path.reach and not path.in_script

    def _branch(self, steps: Any, path: _Path, clock: _Clock) -> tuple[bool, _Clock]:
        """A sequence that may or may not run."""
        own = replace(clock)
        if self._unreachable(path):
            return True, own
        return self._sequence(steps, path, own), own

    def _merge(self, clock: _Clock, branches: list[_Clock]) -> None:
        waited = [branch.waited for branch in branches]
        if waited:
            clock.waited = None if None in waited else max(waited)  # type: ignore[type-var]
        clock.timeout = next((b.timeout for b in branches if b.timeout is not None), clock.timeout)

    def _do_delay(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        clock.add(seconds_of(step["delay"]))

    def _do_wait_template(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        self._safety(step["wait_template"])
        if "timeout" in step:
            clock.timeout = seconds_of(step["timeout"])

    def _do_wait_for_trigger(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        waits = self.triggers(step["wait_for_trigger"])
        still = [trigger.hold for trigger in waits if trigger.kind == "motion_off"]
        if still:
            clock.add(None if None in still else max(still))  # type: ignore[type-var]
        elif "timeout" in step:
            clock.timeout = seconds_of(step["timeout"])

    def _do_event(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        self.facts.effects.append(Effect("event", entity=f"event:{text_of(step['event'])}"))

    def _do_variables(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        self.facts.loose |= self.home.hinted(step["variables"])
        # a later condition may look at them
        self._safety(step["variables"])

    def _do_set_conversation_response(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        return

    def _do_stop(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> bool:
        return path.sure

    def _do_sequence(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> bool:
        return self._sequence(step["sequence"], path, clock)

    def _do_parallel(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> bool:
        branches = []
        stops = False
        for branch in as_list(step["parallel"]):
            steps = branch.get("sequence", branch) if isinstance(branch, Mapping) else branch
            stopped, own = self._branch(steps, path, clock)
            branches.append(own)
            stops |= stopped
        self._merge(clock, branches)
        return stops

    def _do_choose(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> bool:
        branches: list[_Clock] = []
        stops: list[bool] = []
        taken: set[int] = set()
        later = path
        for option in as_list(step["choose"]):
            conditions = option.get("conditions", option.get("condition"))
            stopped, own = self._branch(option.get("sequence"), self._restrict(later, conditions), clock)
            taken |= self._only_triggers(conditions)
            later = self._beyond(later, conditions)
            branches.append(own)
            stops.append(stopped)
        rest = later if path.in_script else replace(later, reach=later.reach - taken)
        stopped, own = self._branch(step.get("default"), rest, clock)
        self._merge(clock, [*branches, own])
        return stopped and all(stops)

    def _do_if(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> bool:
        conditions = step["if"]
        then_stops, then = self._branch(step.get("then"), self._restrict(path, conditions), clock)
        taken = self._only_triggers(conditions)
        other = self._beyond(path, conditions)
        other = other if path.in_script else replace(other, reach=other.reach - taken)
        else_stops, otherwise = self._branch(step.get("else"), other, clock)
        self._merge(clock, [then, otherwise])
        return then_stops and else_stops

    def _beyond(self, path: _Path, conditions: Any) -> _Path:
        """What is left when these conditions were not met: if they asked for days, nobody knows which remain."""
        _, days = self._conditions(as_list(conditions), "and")
        return path if days == WEEK else replace(path, days=None)

    def _only_triggers(self, conditions: Any) -> set[int]:
        """The triggers for which these conditions are surely true, because they ask for nothing else."""
        items = as_list(conditions)
        if len(items) != 1 or not isinstance(item := items[0], Mapping):
            return set()
        if item.get("condition") != "trigger" or item.get("enabled", True) is not True:
            return set()
        return set().union(*(self._ids.get(str(i), ()) for i in as_list(item.get("id"))))

    def _do_repeat(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> bool:
        repeat = step["repeat"]
        count = text_of(repeat.get("count"))
        each = repeat.get("for_each")
        if (not is_template(count) and number_of(count) == 0) or (isinstance(each, list) and not each):
            return False
        for key in ("while", "until"):
            self._conditions(as_list(repeat.get(key)), "and")
        self.facts.loose |= self.home.hinted(each)
        switchings, before = self.facts.switchings, clock.waited
        first = len(switchings)
        stops = self._sequence(repeat.get("sequence"), path, clock)
        if clock.waited != before:
            switchings[first:] = [replace(s, ramp=True) if s.climbs else s for s in switchings[first:]]
        at_least_once = (
            "until" in repeat
            or (not is_template(count) and (number_of(count) or 0) >= 1)
            or bool(isinstance(each, list) and each)
        )
        return stops and at_least_once

    def _do_scene(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        self._activate(step["scene"], path, clock)

    def _do_device(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        home, facts = self.home, self.facts
        domain = str(step.get("domain", ""))
        kind = str(step.get("type", ""))
        entity_id = home.resolve(step.get("entity_id"))
        if domain in SAFETY_DOMAINS or (domain == "zha" and kind in ("warn", "squawk")):
            self._acts_on(domain if domain in SAFETY_DOMAINS else "siren")
        elif entity_id and (found := home.safety_of(entity_id)):
            facts.safety.add(found)
        elif domain in ("light", "switch") and entity_id:
            service = kind if kind in TOGGLES else "turn_on"
            self._switch(service, Targets(named={entity_id}), (domain,), step, path, clock)
        elif entity_id and home.lamps_in([entity_id]):
            facts.hints |= home.lamps_in([entity_id])
            facts.open = True
        elif domain in ("mobile_app", "notify"):
            device = home.devices.async_get(str(step.get("device_id")))
            name = (device.name_by_user or device.name) if device else None
            facts.effects.append(Effect("message", name))
        elif domain == "cover":
            what = "cover_open" if kind == "open" else "cover_close" if kind == "close" else "cover"
            facts.effects.append(Effect(what, home.name(entity_id) if entity_id else None, entity_id))
        elif not entity_id and (lamps := self._lamps_of_device(step.get("device_id"))):
            facts.hints |= lamps
            facts.open = True
        else:
            self._other(entity_id, domain)

    def _lamps_of_device(self, device_id: Any) -> set[str]:
        if not isinstance(device_id, str):
            return set()
        return self.home.lamps_in(e.entity_id for e in er.async_entries_for_device(self.home.entities, device_id))

    def _do_call_service(self, step: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        action = text_of(step.get("action", step.get("service", step.get("service_template"))))
        data: dict[str, Any] = {}
        hidden: list[Any] = []
        for key in ("data", "data_template"):
            if isinstance(value := step.get(key), Mapping):
                data.update(value)
            elif value is not None:
                hidden.append(value)
        target: dict[str, Any] = {}
        if isinstance(value := step.get("target"), Mapping):
            target.update(value)
        elif value is not None:
            hidden.append(value)
        if "entity_id" in step:
            target["entity_id"] = step["entity_id"]
        targets = self.home.targets(data, target)
        if hidden:
            targets.open = True
            targets.hints |= self.home.hinted(hidden)
        if not isinstance(action, str) or is_template(action) or "." not in action:
            self._unknown_action(action, targets, data, path, clock)
            return
        domain, _, service = action.partition(".")
        self._watch_safety(targets)
        if domain != "other" and (handler := getattr(self, f"_call_{domain}", None)):
            handler(service, targets, data, path, clock)
        elif domain in SAFETY_DOMAINS:
            self._acts_on(domain)
        else:
            self._call_other(domain, service, targets, data)

    def _watch_safety(self, targets: Targets) -> None:
        """Whatever is done to a siren, lock, alarm or valve, even through a generic service."""
        for domain in {domain_of(e) for e in targets.named} & SAFETY_DOMAINS:
            self._acts_on(domain)

    def _acts_on(self, domain: str) -> None:
        self.facts.safety.add(domain)
        if domain != "siren":
            self.facts.routine.add(domain)

    def _unknown_action(
        self, action: Any, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock
    ) -> None:
        """A service that is only known when it runs."""
        facts, home = self.facts, self.home
        start = str(action or "").partition("{")[0]
        domain = start.partition(".")[0] if "." in start else None
        if domain == "notify":
            facts.effects.append(Effect("message"))
            return
        lamps, others, _ = home.split(targets, ("light", "switch"))
        facts.hints |= lamps | targets.hints | home.hinted(data)
        followed = False
        for entity_id in sorted(targets.named | targets.reached):
            if domain_of(entity_id) in ("script", "scene"):
                followed = True
                hidden = replace(path, sure=False)
                if domain_of(entity_id) == "script":
                    self._follow(entity_id, hidden, replace(clock))
                else:
                    self._activate(entity_id, hidden, clock)
        aimed = bool(targets.named or targets.reached)
        if targets.open or followed or not aimed or (lamps and domain != "light"):
            facts.open = True
        elif not lamps:
            facts.effects.append(Effect("other", home.name(min(others or targets.named or targets.reached))))

    def _switch(
        self,
        service: str,
        targets: Targets,
        domains: tuple[str, ...],
        data: Mapping[str, Any],
        path: _Path,
        clock: _Clock,
    ) -> None:
        facts, home = self.facts, self.home
        if service not in TOGGLES:
            return
        lamps, others, gone = home.split(targets, domains)
        facts.gone |= gone
        do = TOGGLES[service]
        level = number_of(data.get("brightness_pct"))
        if level is None and (raw := number_of(data.get("brightness"))) is not None:
            level = raw / 255 * 100
        if do == "on" and level == 0:
            do = "off"
        transition = number_of(data.get("transition")) or 0
        self._add(
            lamps,
            do,
            path,
            clock,
            ramp=do == "on" and transition >= 60,
            level=level,
            climbs=do == "on" and _climbs(data),
        )
        for entity_id in sorted(others):
            if domain_of(entity_id) == "switch":
                facts.writes.add(entity_id)
                what = "switch" if do == "toggle" else f"switch_{do}"
                facts.effects.append(Effect(what, home.name(entity_id), entity_id))
        facts.hints |= targets.hints
        if targets.unclear_exclude:
            facts.open = True
        if targets.open:
            if "light" in domains or home.has_lamp_switches:
                facts.open = True
            else:
                facts.effects.append(Effect("switch"))

    def _add(
        self,
        lamps: Iterable[str],
        do: str,
        path: _Path,
        clock: _Clock,
        *,
        ramp: bool = False,
        level: float | None = None,
        climbs: bool = False,
        beside: bool = False,
    ) -> None:
        lamps = frozenset(lamps)
        if not lamps or self._unreachable(path):
            return
        if not path.sure:
            self.facts.hints |= lamps
            return
        self.facts.switchings.append(
            Switching(lamps, do, path.reach, path.days, clock.waited, clock.timeout, ramp, level, climbs, beside)
        )

    def _call_light(self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        if targets.unclear_exclude:
            path = replace(path, sure=False)
        self._switch(service, targets, ("light",), data, path, clock)

    def _call_switch(self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        if targets.unclear_exclude:
            path = replace(path, sure=False)
        self._switch(service, targets, ("switch",), data, path, clock)

    def _call_homeassistant(
        self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock
    ) -> None:
        if service in ("restart", "stop"):
            self.facts.effects.append(Effect("other", "Home Assistant"))
        if service not in TOGGLES:
            return
        # Home Assistant has no "all" for these
        targets = replace(targets, everything=False)
        if targets.unclear_exclude:
            path = replace(path, sure=False)
        self._switch(service, targets, ("light", "switch"), data, path, clock)
        for entity_id in sorted((targets.named | targets.reached) - targets.excluded):
            for leaf in sorted(self.home.leaves(entity_id)):
                domain = domain_of(leaf)
                if domain == "script" and service != "turn_off":
                    self._follow(leaf, path, replace(clock))
                elif domain == "scene" and service == "turn_on":
                    self._activate(leaf, path, clock)
                elif service == "toggle" and domain in ("valve", "cover"):
                    # both can be toggled, so an area reaches them too
                    if domain == "valve":
                        self._acts_on(domain)
                    self._other(leaf, domain)
                elif domain in GENERIC_DOMAINS or (leaf in targets.named and domain not in OWN_HANDLING):
                    if domain == "siren":
                        self._acts_on(domain)
                    self._other(leaf, domain)

    def _call_scene(self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        facts = self.facts
        if service == "apply":
            self._apply(data.get("entities"), path, clock, number_of(data.get("transition")))
            facts.hints |= targets.hints
        elif service == "create":
            self._create(data)
        elif service == "turn_on":
            facts.hints |= targets.hints
            facts.open |= targets.open or targets.everything
            for entity_id in sorted(targets.named | targets.reached):
                if domain_of(entity_id) == "scene":
                    self._activate(entity_id, path, clock, number_of(data.get("transition")))

    def _create(self, data: Mapping[str, Any]) -> None:
        """A scene made on the fly. It switches nothing until it is activated."""
        scene_id = text_of(data.get("scene_id"))
        if not isinstance(scene_id, str) or is_template(scene_id):
            return
        states = data.get("entities") or {}
        snapshot = data.get("snapshot_entities") or []
        if not isinstance(states, Mapping) or any(True for _ in templates([states, snapshot])):
            self._created[f"scene.{scene_id}"] = None
            self.facts.hints |= self.home.hinted([states, snapshot])
            return
        kept = {entity_id: "on" for entity_id in self._entity_ids(snapshot)}
        self._created[f"scene.{scene_id}"] = {**states, **kept}

    def _activate(self, value: Any, path: _Path, clock: _Clock, transition: float | None = None) -> None:
        home, facts = self.home, self.facts
        value = text_of(value)
        if not isinstance(value, str) or is_template(value):
            facts.hints |= home.hinted(value)
            facts.open = True
            return
        entity_id = home.resolve(value)
        if entity_id is None:
            facts.gone = True
            return
        if entity_id in self._created:
            if (states := self._created[entity_id]) is None:
                facts.open = True
            else:
                self._apply(states, path, clock, transition)
            return
        if not home.exists(entity_id):
            facts.gone = True
            return
        if home.platform(entity_id) == DOMAIN:  # a light moment: TARS does not compete with itself
            facts.effects.append(Effect("other"))
            return
        if home.platform(entity_id) == "hue":
            if (lamps := home.hue_scene_lamps(entity_id)) is None:
                facts.open = True
            else:
                self._add(lamps, "on", path, clock, ramp=(transition or 0) >= 60)
            return
        component = home.hass.data.get("scene")
        scene = component.get_entity(entity_id) if component else None
        state = home.hass.states.get(entity_id)
        if config := getattr(scene, "scene_config", None):
            self._apply(config.states, path, clock, transition)
        elif state and isinstance(members := state.attributes.get("entity_id"), list | tuple):
            self._apply(dict.fromkeys(members, "on"), path, clock, transition)
        else:
            facts.open = True

    def _apply(self, states: Any, path: _Path, clock: _Clock, transition: float | None = None) -> None:
        """Entities put into given states, as a scene does."""
        home, facts = self.home, self.facts
        if not isinstance(states, Mapping):
            facts.open = True
            facts.hints |= home.hinted(states)
            return
        by_do: dict[str, set[str]] = {}
        for key, value in states.items():
            entity_id = home.resolve(text_of(key))
            if entity_id is None or is_template(key):
                facts.open = True
                continue
            state = getattr(value, "state", value.get("state") if isinstance(value, Mapping) else value)
            state = {True: "on", False: "off"}.get(state, state) if isinstance(state, bool) else text_of(state)
            unknown = is_template(state)
            for leaf in sorted(home.leaves(entity_id)):
                if home.is_lamp(leaf):
                    do = "off" if state == "off" else "on"
                    if unknown:
                        facts.hints.add(leaf)
                        facts.open = True
                    else:
                        by_do.setdefault(do, set()).add(leaf)
                elif not home.exists(leaf):
                    facts.gone = True
                elif kind := home.safety_of(leaf):
                    if domain_of(leaf) in SAFETY_DOMAINS:
                        self._acts_on(kind)
                else:
                    self._set_state(leaf, str(state))
        for do, lamps in by_do.items():
            beside = do == "off" and "on" in by_do
            self._add(lamps, do, path, clock, ramp=do == "on" and (transition or 0) >= 60, beside=beside)

    def _set_state(self, entity_id: str, state: str) -> None:
        domain = domain_of(entity_id)
        name = self.home.name(entity_id)
        if domain == "cover":
            kind = {"open": "cover_open", "closed": "cover_close"}.get(state, "cover")
        elif domain == "switch":
            self.facts.writes.add(entity_id)
            kind = f"switch_{state}" if state in ("on", "off") else "switch"
        else:
            self._other(entity_id, domain)
            return
        self.facts.effects.append(Effect(kind, name, entity_id))

    def _other(self, entity_id: str | None, domain: str) -> None:
        """Something that is no lamp is changed."""
        name = self.home.name(entity_id) if entity_id else None
        if domain == "cover":
            kind = "cover"
        elif domain == "switch":
            kind = "switch"
        elif domain in HELPER_DOMAINS:
            kind = "helper"
        else:
            kind = EFFECT_OF_DOMAIN.get(domain, "other")
        if entity_id and (domain in HELPER_DOMAINS or domain == "button"):
            self.facts.writes.add(entity_id)
        self.facts.effects.append(Effect(kind, name, entity_id))

    def _call_script(self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        facts = self.facts
        if service in ("turn_off", "reload"):
            return
        facts.loose |= self.home.hinted(data)
        if service in ("turn_on", "toggle"):
            ids = sorted(e for e in targets.named | targets.reached if domain_of(e) == "script")
            if targets.everything:
                ids = self.home.ids_of("script")
            if targets.open:
                facts.hints |= targets.hints
                facts.open = True
                ids += sorted(e for e in self.home.mentioned(data) if domain_of(e) == "script")
            for entity_id in ids:
                self._follow(entity_id, path, replace(clock))
        else:
            self._follow(f"script.{service}", path, clock, by_name=True)

    def _follow(self, entity_id: str, path: _Path, clock: _Clock, by_name: bool = False) -> None:
        key = f"call:{entity_id}" if by_name else entity_id
        script = self._scripts.get(key)
        # a script that is not there switches nothing
        if script is None or self._unreachable(path):
            return
        path = replace(path, in_script=True)
        if script.entity_id in self._stack or (script.entity_id, path) in self._seen:
            return
        if len(self._stack) >= 10:
            self.facts.open = True
            return
        self._seen.add((script.entity_id, path))
        config = script.raw_config or {}
        self.called[script.entity_id] = config
        if not script.available:
            self.signs(config)
            return
        self._stack.append(script.entity_id)
        self.facts.loose |= self.home.hinted([config.get("variables"), config.get("fields")])
        self._sequence(config.get("sequence"), path, clock)
        self._stack.pop()

    def _call_automation(
        self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock
    ) -> None:
        if service == "reload":
            return
        ids = sorted(e for e in targets.named | targets.reached if domain_of(e) == "automation")
        if service != "trigger":
            for entity_id in ids or [None]:
                self._other(entity_id, "automation")
            return
        if targets.open or targets.everything:
            self.facts.open = True
        for entity_id in ids:
            other = self._automations.get(entity_id)
            if other is None or not other.raw_config or entity_id in self._stack or self._unreachable(path):
                continue
            self._stack.append(entity_id)
            config = other.raw_config
            self.called[entity_id] = config
            self._sequence(config.get("actions", config.get("action")), replace(path, in_script=True), replace(clock))
            self._stack.pop()

    def _call_hue(self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        if service == "hue_activate_scene":  # the old one, with the names of room and scene
            lamps = self.home.hue_group_lamps(text_of(data.get("group_name")))
            if lamps:
                self._add(lamps, "on", path, clock, ramp=(number_of(data.get("transition")) or 0) >= 60)
            else:
                self.facts.open = True
            return
        if service != "activate_scene":
            self._call_other("hue", service, targets, data)
            return
        self.facts.open |= targets.open
        self.facts.hints |= targets.hints
        for entity_id in sorted(targets.named | targets.reached):
            if domain_of(entity_id) == "scene":
                self._activate(entity_id, path, clock, number_of(data.get("transition")))

    def _call_notify(self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        facts, home = self.facts, self.home
        extra = data.get("data") if isinstance(data.get("data"), Mapping) else {}
        push = extra.get("push") if isinstance(extra.get("push"), Mapping) else {}
        sound = push.get("sound") if isinstance(push.get("sound"), Mapping) else {}
        if (
            sound.get("critical")
            or push.get("interruption-level") == "critical"
            or extra.get("channel") == "alarm_stream"
        ):
            # a message that rings even on a muted phone is meant for danger
            facts.safety.add("critical")
        message = data.get("message")
        command = str(extra.get("command", ""))
        on = None
        if message == "command_dnd":
            on = (
                True
                if command in ("priority_only", "alarms_only", "total_silence")
                else False
                if command == "off"
                else None
            )
        elif message == "command_ringer_mode":
            on = True if command in ("silent", "vibrate") else False if command == "normal" else None
        if on is not None and path.sure:
            facts.quiet.append(Quiet(on, path.reach, path.days, clock.waited))
        names = sorted(home.name(e) for e in targets.named | targets.reached) if service == "send_message" else []
        for name in names or [home.recipient(service)]:
            facts.effects.append(Effect("message", name))

    def _call_persistent_notification(
        self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock
    ) -> None:
        if service == "create":
            self.facts.effects.append(Effect("message", "Home Assistant"))

    def _call_tts(self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        speakers = self._entity_ids(data.get("media_player_entity_id")) or sorted(targets.named | targets.reached)
        self.facts.effects.append(Effect("spoken", self.home.name(speakers[0]) if speakers else None))

    _call_assist_satellite = _call_tts

    def _call_cover(self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        kind = {"open_cover": "cover_open", "close_cover": "cover_close"}.get(service, "cover")
        ids = sorted(e for e in targets.named | targets.reached if domain_of(e) == "cover")
        for entity_id in ids:
            self.facts.effects.append(Effect(kind, self.home.name(entity_id), entity_id))
        if not ids:
            self.facts.effects.append(Effect(kind))

    def _call_timer(self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock) -> None:
        if service == "reload":
            return
        ids = sorted(e for e in targets.named | targets.reached if domain_of(e) == "timer")
        for entity_id in ids:
            if service == "start":
                state = self.home.hass.states.get(entity_id)
                duration = data["duration"] if "duration" in data else state and state.attributes.get("duration")
                self.facts.started[entity_id] = seconds_of(duration)
            self.facts.effects.append(Effect("timer", self.home.name(entity_id), entity_id))
        if not ids:
            self.facts.effects.append(Effect("timer"))

    def _call_conversation(
        self, service: str, targets: Targets, data: Mapping[str, Any], path: _Path, clock: _Clock
    ) -> None:
        if service == "process":
            # a sentence can switch anything
            self.facts.open = True

    def _call_other(self, domain: str, service: str, targets: Targets, data: Mapping[str, Any]) -> None:
        facts, home = self.facts, self.home
        if domain in SILENT_DOMAINS or service in ("reload", "update_entity"):
            return
        lamps = home.split(targets, ("light", "switch"))[0]
        # adaptive_lighting.apply and the like name their lamps in the data
        lamps |= home.hinted(data) if domain not in HELPER_DOMAINS and domain not in EFFECT_OF_DOMAIN else set()
        ids = sorted(targets.named | targets.reached)
        if lamps:
            facts.hints |= lamps | targets.hints
            facts.open = True
        elif domain in LIGHT_INTEGRATIONS and (targets.open or not ids):
            # it may well be about a lamp, without saying so
            facts.hints |= targets.hints
            facts.open = True
        elif domain in COMMAND_DOMAINS:
            facts.effects.append(Effect("command"))
        elif own := [e for e in ids if domain_of(e) == domain]:
            for entity_id in own:
                self._other(entity_id, domain)
        else:
            known = domain in HELPER_DOMAINS or domain in EFFECT_OF_DOMAIN
            self._other(None, domain) if known else facts.effects.append(Effect("other"))
