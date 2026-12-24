"""The cases of tests/takeover, written by hand from docs/takeover.md. README.md explains their format.

Two kinds of test:

- `test_valid_...` checks the case files themselves against a real Home Assistant. They need no code of TARS
  that reads automations: `pytest tests/takeover/test_cases.py -k valid`
- `test_reading` gives every case to `async_find` and compares. Skipped while find.py does not exist.

Besides the format of README.md a case may use:

- `broken: true`           Home Assistant rejects an automation on purpose. It may be listed or not, never with a
                           certain lamp or as `clash`
- `copies: 300`            the automation and its expectations, that many times
- `package: [...]`         automations that come from a package
- `missing: [light.x]`     entities that are used on purpose although they don't exist
- `with: [switch.x]`       entities of home.yaml that are only there when asked for
- `ran: {a1: "-1d 22:00"}` when an automation that switches no lamp last ran
- `"uuid:light.x"`         the registry id of an entity, `"device:x"` the id of a device
- `lamps: $name`           a list of `lamp_sets` in home.yaml
- in `history`, `days: 5`  the same change on each of the five days before today, `at` is then "22:00"
- in `expect`, `from`, `enabled` and `runs` can be compared too

YAML reads a bare `on` as true: write `"on": false` in a history entry.
"""

from __future__ import annotations

import copy
import importlib.util
import inspect
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

pytest.importorskip("homeassistant")

import probatio as vol
from homeassistant.components import automation
from homeassistant.components.device_automation import DeviceAutomationType
from homeassistant.components.device_automation import helpers as device_helpers
from homeassistant.components.device_automation import trigger as device_trigger_platform
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers import trigger as trigger_helper
from homeassistant.setup import async_setup_component
from homeassistant.util import slugify
from homeassistant.util.yaml import dump as yaml_dump
from homeassistant.util.yaml.loader import load_yaml
from homeassistant.util.yaml.objects import Input

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FIND_FILE = REPO / "custom_components" / "tars" / "takeover" / "find.py"

# the fixtures of the other tests of the integration: a real Home Assistant without a server
_spec = importlib.util.spec_from_file_location("tars_fixtures", REPO / "tests" / "tars" / "conftest.py")
assert _spec is not None and _spec.loader is not None
_fixtures = importlib.util.module_from_spec(_spec)
# the frozen clock only reaches modules it can find
sys.modules[_spec.name] = _fixtures
_spec.loader.exec_module(_fixtures)
hass = _fixtures.hass
start = _fixtures.start
settings = _fixtures.settings

VERDICTS = ("clash", "more", "unsure", "hand", "safety", "off", "other")
UNTOUCHABLE = ("safety", "hand", "off")
ORIGINS = ("ha", "hue", "outside")
PHASES = ("early", "waking", "active", "day", "evening", "winddown", "night")
LEARNED_SHAPES = {"time": {"phase", "at", "days"}, "after": {"minutes"}, "wake": {"lamps"}, "quiet": {"start", "end"}}
CASE_KEYS = {
    "name", "why", "automation", "package", "scripts", "scenes", "blueprint", "disabled", "history", "settings",
    "expect", "broken", "missing", "with", "ran", "copies",
}  # fmt: skip
EXPECT_KEYS = {
    "entity", "outside", "verdict", "lamps", "match", "also", "returns", "learned", "from", "enabled", "runs",
}  # fmt: skip
ENTITY_DOMAINS = (
    "alarm_control_panel", "automation", "binary_sensor", "button", "calendar", "climate", "cover", "event", "fan",
    "group", "input_boolean", "input_button", "input_datetime", "input_number", "input_select", "input_text", "light",
    "lock", "media_player", "person", "scene", "schedule", "script", "sensor", "siren", "sun", "switch", "timer",
    "tts", "vacuum", "zone",
)  # fmt: skip
ENTITY_PATTERN = re.compile(rf"(?<![\w.])({'|'.join(ENTITY_DOMAINS)})\.([a-z0-9_]+)(?![\w(])")
# keys whose text is the name of an action or of a kind of trigger, not of an entity
NOT_ENTITY_KEYS = {"action", "service", "service_template", "trigger", "condition", "platform", "topic", "event_type"}
SETTING_DOMAINS = ("light", "switch", "binary_sensor", "cover", "media_player", "climate", "vacuum", "event")


# ---------------------------------------------------------------------------- the files


def plain(value: Any) -> Any:
    """What the YAML loader of Home Assistant returns, without its annotated classes. `!input` stays."""
    if isinstance(value, dict):
        return {plain(key): plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [plain(item) for item in value]
    if isinstance(value, Input):
        return value
    if isinstance(value, str):
        return str(value)
    return value


HOME: dict[str, Any] = plain(load_yaml(str(HERE / "home.yaml")))


@dataclass
class Case:
    """One case of a file in cases/."""

    name: str
    topic: str
    data: dict[str, Any]


def _listed(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _copied(data: dict[str, Any]) -> dict[str, Any]:
    """`copies: n` makes n automations out of one, each with its own id, name and expectation."""
    if "copies" not in data:
        return data
    count = data["copies"]
    result = {**data, "automation": [], "expect": []}
    for number in range(1, count + 1):
        for config in _listed(data["automation"]):
            result["automation"].append(
                {**config, "id": f"{config['id']}_{number}", "alias": f"{config['alias']} {number}"}
            )
        for expected in data["expect"]:
            result["expect"].append({**expected, "entity": f"{expected['entity']}_{number}"})
    return result


def load_cases() -> list[Case]:
    cases = []
    for path in sorted((HERE / "cases").glob("*.yaml")):
        for data in plain(load_yaml(str(path))) or []:
            cases.append(Case(data["name"], path.stem, _copied(data)))
    return cases


CASES = load_cases()


def _params() -> list[Any]:
    return [pytest.param(case, id=f"{case.topic}: {case.name}") for case in CASES]


# ---------------------------------------------------------------------------- the home


@dataclass
class World:
    """The home of one case, built in a real Home Assistant."""

    hass: HomeAssistant
    case: Case
    settings: dict[str, Any] = field(default_factory=dict)
    history: list[dict[str, Any]] | None = None
    ids: dict[str, str] = field(default_factory=dict)  # entity_id -> registry id
    devices: dict[str, str] = field(default_factory=dict)  # key of home.yaml -> device id
    entities: set[str] = field(default_factory=set)  # everything of home.yaml that is there
    lamps: set[str] = field(default_factory=set)  # entity ids TARS treats as lamps

    def entity_of(self, registry_id: str) -> str:
        """Back from a registry id. Anything else stays visibly wrong in the comparison."""
        if registry_id in self.ids:
            return f"<entity id instead of registry id: {registry_id}>"
        found = next((entity for entity, rid in self.ids.items() if rid == registry_id), None)
        return found or f"<unknown id: {registry_id}>"


class _QuietTrigger:
    """Stands in for the trigger of an integration whose library is not installed here. It never fires."""

    TRIGGER_SCHEMA = cv.TRIGGER_BASE_SCHEMA.extend({}, extra=vol.ALLOW_EXTRA)

    @staticmethod
    async def async_attach_trigger(*_: Any) -> Callable[[], None]:
        return lambda: None


class _QuietPhoneAction:
    """Stands in for the device action of the phone app, which needs camera libraries to import."""

    ACTION_SCHEMA = cv.DEVICE_ACTION_BASE_SCHEMA.extend({}, extra=vol.ALLOW_EXTRA)


def _stand_ins(monkeypatch: pytest.MonkeyPatch) -> None:
    """Triggers of remotes, MQTT and calendars without their integrations, and the action of the phone app."""
    real_trigger = trigger_helper._async_get_trigger_platform
    real_device = device_helpers.async_get_device_automation_platform

    async def trigger_platform(hass: HomeAssistant, key: str) -> tuple[str, Any]:
        if key in ("mqtt", "calendar"):
            return key, _QuietTrigger
        return await real_trigger(hass, key)

    async def device_platform(hass: HomeAssistant, domain: str, kind: DeviceAutomationType) -> Any:
        if kind is DeviceAutomationType.TRIGGER and domain in ("deconz", "hue", "mqtt", "shelly", "zha"):
            return _QuietTrigger
        if kind is DeviceAutomationType.ACTION and domain == "mobile_app":
            return _QuietPhoneAction
        return await real_device(hass, domain, kind)

    monkeypatch.setattr(trigger_helper, "_async_get_trigger_platform", trigger_platform)
    monkeypatch.setattr(device_helpers, "async_get_device_automation_platform", device_platform)
    monkeypatch.setattr(device_trigger_platform, "async_get_device_automation_platform", device_platform)


def _config_entry(hass: HomeAssistant, domain: str) -> ConfigEntry:
    if existing := hass.config_entries.async_entries(domain):
        return existing[0]
    entry = ConfigEntry(
        data={}, discovery_keys=MappingProxyType({}), domain=domain, minor_version=1, options={}, source="user",
        subentries_data=None, title=domain, unique_id=None, version=1,
    )  # fmt: skip
    hass.config_entries._entries[entry.entry_id] = entry
    return entry


def _build_registries(world: World) -> None:
    hass = world.hass
    floors, areas, labels = fr.async_get(hass), ar.async_get(hass), lr.async_get(hass)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    for floor_id, floor in HOME["floors"].items():
        assert floors.async_create(floor["name"], level=floor["level"]).floor_id == floor_id
    for name in HOME["labels"]:
        labels.async_create(name)
    for area_id, area in HOME["areas"].items():
        assert areas.async_create(area["name"], floor_id=area["floor"]).id == area_id

    for key, device in HOME["devices"].items():
        entry = devices.async_get_or_create(
            config_entry_id=_config_entry(hass, device["platform"]).entry_id,
            identifiers={(device["platform"], key)},
            name=device["name"],
            manufacturer=device.get("manufacturer"),
            model=device.get("model"),
            entry_type=dr.DeviceEntryType.SERVICE if device.get("service") else None,
        )
        devices.async_update_device(entry.id, area_id=device.get("area"), labels=set(device.get("labels", [])))
        world.devices[key] = entry.id

    asked_for = set(world.case.data.get("with", []))
    for entity_id, spec in HOME["entities"].items():
        if spec.get("optional") and entity_id not in asked_for:
            continue
        domain, object_id = entity_id.split(".")
        device = HOME["devices"].get(spec.get("device"), {})
        platform = spec.get("platform", device.get("platform"))
        world.entities.add(entity_id)
        if spec.get("registry", True):
            entry = entities.async_get_or_create(
                domain,
                platform,
                object_id,
                suggested_object_id=object_id,
                config_entry=_config_entry(hass, platform) if "device" in spec else None,
                device_id=world.devices.get(spec.get("device")),
                original_name=spec.get("original_name", spec["name"]),
                original_device_class=spec.get("class"),
                entity_category=er.EntityCategory(spec["category"]) if "category" in spec else None,
                translation_key=spec.get("translation_key"),
                unit_of_measurement=spec.get("unit"),
                capabilities={"supported_color_modes": spec["modes"]} if "modes" in spec else None,
            )
            assert entry.entity_id == entity_id
            if "labels" in spec:
                entities.async_update_entity(entity_id, labels=set(spec["labels"]))
            world.ids[entity_id] = entry.id

        attributes: dict[str, Any] = {"friendly_name": spec["name"], **spec.get("attributes", {})}
        if "class" in spec:
            attributes["device_class"] = spec["class"]
        if "unit" in spec:
            attributes["unit_of_measurement"] = spec["unit"]
        if "modes" in spec:
            attributes["supported_color_modes"] = spec["modes"]
        hass.states.async_set(entity_id, spec.get("state", "off"), attributes)

        hue_group = spec.get("attributes", {}).get("is_hue_group")
        if (domain == "light" and not hue_group) or spec.get("lamp"):
            world.lamps.add(entity_id)


async def _build_groups(world: World) -> None:
    hass = world.hass
    lights = [
        {"platform": "group", "name": group["name"], "unique_id": entity_id, "entities": group["members"]}
        for entity_id, group in HOME["light_groups"].items()
    ]
    old = {
        entity_id.split(".")[1]: {"name": group["name"], "entities": group["members"]}
        for entity_id, group in HOME["groups"].items()
    }
    # the old style groups first: setting up light groups loads `group` itself, without them
    assert await async_setup_component(hass, "group", {"group": old})
    assert await async_setup_component(hass, "light", {"light": lights})
    await hass.async_block_till_done()
    for entity_id in [*HOME["light_groups"], *HOME["groups"]]:
        assert hass.states.get(entity_id) is not None, entity_id
        world.entities.add(entity_id)
        if entry := er.async_get(hass).async_get(entity_id):
            world.ids[entity_id] = entry.id


def _filled(value: Any, world: World) -> Any:
    """Replaces "uuid:..." and "device:..." with the ids this home has given out."""
    if isinstance(value, dict):
        return {_filled(key, world): _filled(item, world) for key, item in value.items()}
    if isinstance(value, list):
        return [_filled(item, world) for item in value]
    if isinstance(value, str):
        if value.startswith("uuid:"):
            return world.ids[value.removeprefix("uuid:")]
        if value.startswith("device:"):
            return world.devices[value.removeprefix("device:")]
    return value


async def _build_automations(world: World) -> None:
    hass, data = world.hass, world.case.data
    for blueprint in _listed(data.get("blueprint")):
        path = Path(hass.config.path("blueprints", "automation", blueprint["path"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml_dump(_filled(blueprint["config"], world)), encoding="utf-8")
    if scripts := data.get("scripts"):
        assert await async_setup_component(hass, "script", {"script": _filled(scripts, world)})
    if scenes := data.get("scenes"):
        config = [{"platform": "homeassistant", "states": _filled(scenes, world)}]
        assert await async_setup_component(hass, "scene", {"scene": config})
    config = {"automation": _filled(_listed(data.get("automation")), world)}
    if "package" in data:
        config["automation from_a_package"] = _filled(data["package"], world)
    assert await async_setup_component(hass, "automation", copy.deepcopy(config))
    await hass.async_block_till_done()


def automation_entity(hass: HomeAssistant, automation_id: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id("automation", "automation", automation_id)
    assert entity_id, f"no automation with the id {automation_id}"
    return entity_id


def _moment(text: str, now: datetime) -> datetime:
    match = re.fullmatch(r"(?:-(\d+)d )?(\d\d):(\d\d)", text)
    if not match:
        return datetime.fromisoformat(text)
    days, hours, minutes = int(match[1] or 0), int(match[2]), int(match[3])
    return now.replace(hour=hours, minute=minutes, second=0, microsecond=0) - timedelta(days=days)


def _history(entries: list[dict[str, Any]] | None, now: datetime) -> list[dict[str, Any]] | None:
    if entries is None:
        return None
    result = []
    for entry in entries:
        assert set(entry) <= {"lamp", "by", "at", "on", "user", "days"}, entry
        moments = (
            [_moment(entry["at"], now) - timedelta(days=day) for day in range(1, entry["days"] + 1)]
            if "days" in entry
            else [_moment(entry["at"], now)]
        )
        for moment in moments:
            assert timedelta() <= now - moment <= timedelta(days=10), f"not in the last ten days: {entry}"
            result.append(
                {
                    "lamp": entry["lamp"],
                    "by": entry.get("by"),
                    "at": moment.isoformat(),
                    "on": entry.get("on", True),
                    "user": entry.get("user", False),
                }
            )
    return sorted(result, key=lambda item: datetime.fromisoformat(item["at"]))


async def _build_past(world: World) -> None:
    """Switched off automations, and when each one last ran."""
    hass, data = world.hass, world.case.data
    for automation_id in data.get("disabled", []):
        entity_id = automation_entity(hass, automation_id)
        await hass.services.async_call("automation", "turn_off", {"entity_id": entity_id}, blocking=True)

    now = hass.data["test_clock"].now
    world.history = _history(data.get("history"), now)
    ran: dict[str, datetime] = {
        automation_entity(hass, automation_id): _moment(text, now)
        for automation_id, text in data.get("ran", {}).items()
    }
    for entry in world.history or []:
        if entry["by"] and entry["by"].startswith("automation."):
            moment = datetime.fromisoformat(entry["at"])
            ran[entry["by"]] = max(moment, ran.get(entry["by"], moment))
    component = hass.data[automation.DATA_COMPONENT]
    for entity_id, moment in ran.items():
        entity = component.get_entity(entity_id)
        if isinstance(entity, automation.AutomationEntity):
            entity.action_script.last_triggered = moment
            entity.async_write_ha_state()
    await hass.async_block_till_done()


def _merge(base: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def _with_ids(value: Any, world: World) -> Any:
    """Entity ids in settings stand for registry ids."""
    if isinstance(value, dict):
        return {_with_ids(key, world): _with_ids(item, world) for key, item in value.items()}
    if isinstance(value, list):
        return [_with_ids(item, world) for item in value]
    return world.ids.get(value, value) if isinstance(value, str) else value


def _build_settings(world: World, base: dict[str, Any]) -> None:
    result = copy.deepcopy(base)
    result["floors"] = [{"id": key, "name": floor["name"]} for key, floor in HOME["floors"].items()]
    result["rooms"] = [
        {"id": key, "name": area["name"], "icon": "mdi:home-outline", "floor": area["floor"], "groups": []}
        for key, area in HOME["areas"].items()
    ]
    result["devices"] = {}
    for entity_id, spec in HOME["entities"].items():
        domain = entity_id.split(".")[0]
        device = HOME["devices"].get(spec.get("device"), {})
        if domain not in SETTING_DOMAINS or "area" not in device or spec.get("category") or spec.get("optional"):
            continue
        if spec.get("attributes", {}).get("is_hue_group"):
            continue
        placed: dict[str, Any] = {"room": device["area"]}
        if spec.get("lamp"):
            placed["lamp"] = True
        result["devices"][entity_id] = placed
    _merge(result, HOME["settings"])
    _merge(result, world.case.data.get("settings", {}))
    for entity_id, placed in result["devices"].items():
        if placed.get("lamp"):
            world.lamps.add(entity_id)
    world.settings = _with_ids(result, world)


async def build(hass: HomeAssistant, case: Case, base: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> World:
    hass.config.skip_pip = True  # no test installs anything
    _stand_ins(monkeypatch)
    world = World(hass, case)
    _build_registries(world)

    async def nothing(call: ServiceCall) -> None:
        pass

    for service in HOME["services"]:
        domain, name = service.split(".")
        hass.services.async_register(domain, name, nothing)
    await _build_groups(world)
    await _build_automations(world)
    await _build_past(world)
    _build_settings(world, base)
    return world


# ---------------------------------------------------------------------------- examining an answer


def _lamps_of(value: Any) -> list[str]:
    """`$name` stands for a list of home.yaml."""
    result: list[str] = []
    for item in _listed(value):
        result.extend(HOME["lamp_sets"][item[1:]] if item.startswith("$") else [item])
    return result


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _contract_of_found(world: World, entry: dict[str, Any]) -> list[str]:
    who = entry.get("entity_id") or entry.get("name") or "?"
    problems: list[str] = []

    def wrong(text: str) -> None:
        problems.append(f"{who}: {text}")

    required = ("id", "name", "verdict", "from", "icon", "does", "lamps", "entity_id", "fingerprint", "enabled")
    if missing := [key for key in required if key not in entry]:
        wrong(f"fields missing: {missing}")
        return problems
    shown = {"id", "name", "icon", "does"}
    if entry["verdict"] in ("hand", "safety", "off"):
        shown -= {"does"}  # the page only says that it stays as it is
    if entry["verdict"] == "other":
        shown -= {"name"}  # nobody knows it, the page names the lamp
    for key in sorted(shown):
        if not _text(entry[key]):
            wrong(f"{key} is empty: {entry[key]!r}")
    if entry["verdict"] not in VERDICTS:
        wrong(f"no such verdict: {entry['verdict']!r}")
    if entry["from"] not in ORIGINS:
        wrong(f"no such origin: {entry['from']!r}")
    if (entry["from"] == "outside") != (entry["verdict"] == "other"):
        wrong(f"from {entry['from']!r} with verdict {entry['verdict']!r}")
    if not isinstance(entry["lamps"], list):
        wrong("lamps is not a list")
        return problems
    lamp_ids = {world.ids[entity_id] for entity_id in world.lamps if entity_id in world.ids}
    if strange := [world.entity_of(lamp) for lamp in entry["lamps"] if lamp not in lamp_ids]:
        wrong(f"not lamps: {strange}")
    if len(set(entry["lamps"])) != len(entry["lamps"]):
        wrong("a lamp is listed twice")
    if entry["from"] != "outside":
        if not _text(entry["entity_id"]):
            wrong("entity_id is empty")
        if not _text(entry["fingerprint"]):
            wrong("fingerprint is empty")
        if not isinstance(entry["enabled"], bool):
            wrong(f"enabled is not true or false: {entry['enabled']!r}")
        state = world.hass.states.get(entry["entity_id"] or "none.none")
        if state is None:
            wrong("there is no such entity")
        elif state.state in ("on", "off"):
            if entry["enabled"] != (state.state == "on"):
                wrong(f"enabled is {entry['enabled']} but it is {state.state}")
            if (entry["verdict"] == "off") != (state.state == "off"):
                wrong(f"verdict {entry['verdict']!r} but it is {state.state}")
    if "also" in entry and entry["also"] is not None:
        if not isinstance(entry["also"], list) or not all(_text(item) for item in entry["also"]):
            wrong(f"also is not a list of names: {entry['also']!r}")
    if (match := entry.get("match")) is not None:
        fits = match in ({"by": "motion"}, {"by": "wake"}, {"by": "curve"}) or (
            set(match) - {"until", "sun"} == {"by", "phase"}
            and match["by"] == "phase"
            and match["phase"] in PHASES
            and match.get("until", "night") in PHASES
            and match.get("sun", True) is True
        )
        if not fits:
            wrong(f"no such match: {match!r}")
        if entry["verdict"] in UNTOUCHABLE:
            wrong(f"verdict {entry['verdict']!r} must not carry an offer, got match {match!r}")
    if entry.get("runs") is not None and (not isinstance(entry["runs"], int) or entry["runs"] < 0):
        wrong(f"runs is not a count: {entry['runs']!r}")
    if entry.get("returns") is not None and not isinstance(entry["returns"], bool):
        wrong(f"returns is not true or false: {entry['returns']!r}")
    return problems


def _contract_of_learned(world: World, entry: dict[str, Any]) -> list[str]:
    shapes = LEARNED_SHAPES
    what = entry.get("what")
    if what not in shapes:
        return [f"learned: no such kind: {entry!r}"]
    if missing := sorted(({"from", "entity_id"} | shapes[what]) - set(entry)):
        return [f"learned {what}: fields missing: {missing}"]
    problems = []
    if not _text(entry["from"]):
        problems.append(f"learned {what}: from is empty")
    state = world.hass.states.get(entry["entity_id"])
    if state is None or not entry["entity_id"].startswith("automation."):
        problems.append(f"learned {what}: not an automation: {entry['entity_id']!r}")
    elif state.state == "off":
        problems.append(f"learned {what}: taken from {entry['entity_id']}, which is switched off")
    if what == "time" and not (
        entry["phase"] in PHASES and isinstance(entry["at"], int) and entry["days"] in ("all", "work")
    ):
        problems.append(f"learned time: {entry!r}")
    if what == "after" and not (isinstance(entry["minutes"], int) and entry["minutes"] >= 1):
        problems.append(f"learned after: {entry!r}")
    if what == "quiet" and not all(isinstance(entry[key], int) and 0 <= entry[key] < 1440 for key in ("start", "end")):
        problems.append(f"learned quiet: {entry!r}")
    return problems


def _learned_text(entry: dict[str, Any]) -> str:
    rest = {key: value for key, value in entry.items() if key not in ("from", "entity_id")}
    if "lamps" in rest:
        rest["lamps"] = sorted(rest["lamps"])
    return json.dumps(rest, sort_keys=True)


def _entries_for(world: World, expected: dict[str, Any], found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if "outside" in expected:
        lamp = world.ids[expected["outside"]]
        return [entry for entry in found if entry.get("from") == "outside" and lamp in entry.get("lamps", [])]
    return [entry for entry in found if entry.get("from") != "outside" and entry.get("entity_id") == expected["entity"]]


def _rejected(world: World, entry: dict[str, Any]) -> bool:
    """An automation that Home Assistant did not accept."""
    if not world.case.data.get("broken"):
        return False
    entity = world.hass.data[automation.DATA_COMPONENT].get_entity(entry.get("entity_id", ""))
    return isinstance(entity, automation.UnavailableAutomationEntity)


def compare(world: World, result: dict[str, Any]) -> list[str]:
    """Differences between an answer and what the case expects, only in the fields the case names."""
    problems: list[str] = []
    found, learned = result["found"], result["learned"]
    accounted: list[int] = []
    for expected in world.case.data["expect"]:
        who = expected.get("entity") or f"outside {expected['outside']}"

        def differs(what: str, wanted: Any, got: Any, who: str = who) -> None:
            if wanted != got:
                problems.append(f"{who}: {what}: expected {wanted!r}, got {got!r}")

        entries = _entries_for(world, expected, found)
        accounted.extend(id(entry) for entry in entries)
        verdict = expected.get("verdict")
        if "learned" in expected:
            got = [
                {**item, "lamps": [world.entity_of(lamp) for lamp in item["lamps"]]} if "lamps" in item else item
                for item in learned
                if item.get("entity_id") == expected["entity"]
            ]
            wanted = [
                {**item, "lamps": _lamps_of(item["lamps"])} if "lamps" in item else item for item in expected["learned"]
            ]
            differs("learned", sorted(map(_learned_text, wanted)), sorted(map(_learned_text, got)))
        if verdict == "none":
            if entries:
                differs("verdict", "none (not listed)", [entry.get("verdict") for entry in entries])
            continue
        if not entries:
            if verdict is not None:
                differs("verdict", verdict, "not listed")
            continue
        if len(entries) > 1:
            differs("number of entries", 1, len(entries))
        entry = entries[0]
        if verdict is not None:
            differs("verdict", verdict, entry.get("verdict"))
        if "from" in expected:
            differs("from", expected["from"], entry.get("from"))
        if "enabled" in expected:
            differs("enabled", expected["enabled"], entry.get("enabled"))
        if "lamps" in expected:
            got_lamps = sorted(world.entity_of(lamp) for lamp in entry.get("lamps", []))
            differs("lamps", sorted(_lamps_of(expected["lamps"])), got_lamps)
        if "match" in expected:
            differs("match", expected["match"], entry.get("match"))
        if "also" in expected:
            differs(f"also {entry.get('also')!r}", expected["also"], len(entry.get("also") or []))
        if "returns" in expected:
            differs("returns", expected["returns"], bool(entry.get("returns", False)))
        if "runs" in expected:
            differs("runs", expected["runs"], entry.get("runs"))
    for entry in found:
        if id(entry) not in accounted:
            lamps = [world.entity_of(lamp) for lamp in entry.get("lamps", [])]
            # whether a rejected automation is listed is open, but it never runs: no lamp is certain for it
            if _rejected(world, entry) and not lamps and entry.get("verdict") != "clash":
                continue
            problems.append(
                f"not expected at all: {entry.get('entity_id')!r} ({entry.get('name')!r},"
                f" {entry.get('verdict')!r}, lamps {lamps})"
            )
    return problems


async def examine(find: Callable[..., Any], world: World) -> list[str]:
    """Everything that is wrong with what `find` says about this world."""
    hass = world.hass
    calls: list[str] = []

    @callback
    def heard(event: Event) -> None:
        calls.append(f"{event.event_type} {event.data.get('domain', '')}.{event.data.get('service', '')}")

    removers = [
        hass.bus.async_listen(name, heard) for name in (EVENT_CALL_SERVICE, "automation_triggered", "script_started")
    ]

    def snapshot() -> dict[str, Any]:
        return {state.entity_id: (state.state, dict(state.attributes)) for state in hass.states.async_all()}

    before = snapshot()
    settings_before, history_before = copy.deepcopy(world.settings), copy.deepcopy(world.history)

    async def ask() -> dict[str, Any]:
        result = find(hass, world.settings, world.history)
        return await result if inspect.isawaitable(result) else result

    first = await ask()
    await hass.async_block_till_done()
    kept = copy.deepcopy(first)
    second = await ask()
    await hass.async_block_till_done()
    for remove in removers:
        remove()

    problems = []
    if calls:
        problems.append(f"something was switched or called while reading: {calls}")
    if snapshot() != before:
        changed = sorted(key for key, value in snapshot().items() if before.get(key) != value)
        problems.append(f"states changed while reading: {changed}")
    if world.settings != settings_before:
        problems.append("the settings were changed, they are only to be read")
    if world.history != history_before:
        problems.append("the history was changed, it is only to be read")
    if second != kept:
        problems.append(f"reading twice gives different answers:\n  first  {kept}\n  second {second}")
    if not isinstance(kept, dict) or not {"found", "learned"} <= set(kept):
        return [*problems, f"not an answer with found and learned: {kept!r}"]
    try:
        json.dumps(kept)
    except (TypeError, ValueError) as error:
        problems.append(f"the answer can't be sent as JSON: {error}")
    for entry in kept["found"]:
        problems.extend(_contract_of_found(world, entry))
    ids = [entry.get("id") for entry in kept["found"]]
    if len(set(ids)) != len(ids):
        problems.append(f"two entries have the same id: {ids}")
    for entry in kept["learned"]:
        problems.extend(_contract_of_learned(world, entry))
    return problems + compare(world, kept)


def report(world: World, problems: list[str]) -> str:
    shown = problems[:12]
    more = f"\n  ... and {len(problems) - 12} more" if len(problems) > 12 else ""
    return f"case '{world.case.name}' ({world.case.topic})\n  " + "\n  ".join(shown) + more


@pytest.mark.skipif(not FIND_FILE.exists(), reason="find.py does not exist yet")
@pytest.mark.parametrize("case", _params())
async def test_reading(
    hass: HomeAssistant, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch, case: Case
) -> None:
    find = importlib.import_module("custom_components.tars.takeover.find").async_find
    world = await build(hass, case, settings, monkeypatch)
    problems = await examine(find, world)
    assert not problems, report(world, problems)


# ---------------------------------------------------------------------------- the cases themselves


def _walk(value: Any, key: str = "") -> list[tuple[str, str]]:
    """Every text of a configuration with the key it stands under. Keys count as text too."""
    if isinstance(value, dict):
        texts = [("", name) for name in value if isinstance(name, str)]
        for name, item in value.items():
            texts.extend(_walk(item, str(name)))
        return texts
    if isinstance(value, list):
        return [pair for item in value for pair in _walk(item, key)]
    return [(key, value)] if isinstance(value, str) else []


def _used_entities(data: dict[str, Any]) -> set[str]:
    used: set[str] = set()
    parts = [data.get(key) for key in ("automation", "package", "scripts", "scenes", "blueprint")]
    parts.append([{key: entry.get(key) for key in ("lamp", "by")} for entry in data.get("history") or []])
    for key, text in _walk(parts):
        if key in ("action", "service") and text.startswith("script."):
            if text.split(".")[1] not in ("turn_on", "turn_off", "toggle"):
                used.add(text)
            continue
        if key in NOT_ENTITY_KEYS:
            continue
        for domain, object_id in ENTITY_PATTERN.findall(text.removeprefix("uuid:")):
            # names of actions inside templates, and attributes of trigger variables
            if object_id in ("turn_on", "turn_off", "toggle") or f"trigger.{domain}" in text:
                continue
            used.add(f"{domain}.{object_id}")
    return used


def _known_scenes(data: dict[str, Any]) -> set[str]:
    made = {f"scene.{slugify(scene['name'])}" for scene in data.get("scenes") or []}
    made.update(f"scene.{text}" for key, text in _walk(data) if key == "scene_id")
    return made


@pytest.mark.parametrize("case", _params())
async def test_valid_case(
    hass: HomeAssistant, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch, case: Case
) -> None:
    """Home Assistant accepts the case, everything it names exists and the expectations make sense."""
    data = case.data
    assert set(data) <= CASE_KEYS, f"unknown keys {set(data) - CASE_KEYS}"
    assert _text(data.get("why")), "a case says which sentence of the concept it proves"
    assert "expect" in data
    world = await build(hass, case, settings, monkeypatch)
    check = importlib.import_module("custom_components.tars.settings").check
    check(copy.deepcopy(world.settings))

    component = hass.data[automation.DATA_COMPONENT]
    entities = list(component.entities)
    given = len(_listed(data.get("automation"))) + len(data.get("package", []))
    assert len(entities) == given, f"{given} automations written, Home Assistant has {len(entities)}"
    rejected = {e.entity_id for e in entities if isinstance(e, automation.UnavailableAutomationEntity)}
    if data.get("broken"):
        assert rejected, "the case says broken, but Home Assistant accepts every automation"
    else:
        reasons = {e.entity_id: getattr(e, "_validation_error", "?") for e in entities if e.entity_id in rejected}
        assert not rejected, f"Home Assistant does not accept: {reasons}"
    accepted = {e.entity_id for e in entities} - rejected

    for name in data.get("scripts") or {}:
        state = hass.states.get(f"script.{name}")
        assert state is not None and state.state != "unavailable", f"script {name} is not accepted"
    for scene in data.get("scenes") or []:
        assert hass.states.get(f"scene.{slugify(scene['name'])}"), f"scene {scene['name']} is not accepted"

    missing = set(data.get("missing", []))
    there = world.entities | {state.entity_id for state in hass.states.async_all()} | _known_scenes(data)
    assert not (unknown := _used_entities(data) - there - missing), f"used but not in home.yaml: {sorted(unknown)}"
    assert not (ghosts := missing & there), f"said to be missing but there: {sorted(ghosts)}"

    named: set[str] = set()
    for expected in data["expect"]:
        assert set(expected) <= EXPECT_KEYS, f"unknown keys {set(expected) - EXPECT_KEYS}"
        assert ("entity" in expected) != ("outside" in expected), expected
        assert "verdict" in expected, expected
        if "entity" in expected:
            assert hass.states.get(expected["entity"]), f"no such entity: {expected['entity']}"
            named.add(expected["entity"])
        else:
            assert expected["outside"] in world.lamps, f"not a lamp: {expected['outside']}"
            assert expected["verdict"] == "none" or any(
                entry["lamp"] == expected["outside"] and not entry["by"] and not entry["user"]
                for entry in world.history or []
            ), "something else needs a change of unknown origin in the history"
        assert expected.get("verdict") in ("none", *VERDICTS), expected
        assert not (strange := set(_lamps_of(expected.get("lamps"))) - world.lamps), f"not lamps: {strange}"
        if expected.get("verdict") in UNTOUCHABLE:
            assert expected.get("match") is None
        if expected.get("verdict") == "none":
            assert set(expected) <= {"entity", "outside", "verdict", "learned"}, expected
        if (match := expected.get("match")) is not None:
            assert match in ({"by": "motion"}, {"by": "wake"}, {"by": "curve"}) or (
                match.get("by") == "phase"
                and match.get("phase") in PHASES
                and match.get("until", "night") in PHASES
                and set(match) <= {"by", "phase", "until", "sun"}
            ), match
        for item in expected.get("learned", []):
            shapes = LEARNED_SHAPES
            assert set(item) == {"what"} | shapes[item["what"]], item
            assert set(_lamps_of(item.get("lamps"))) <= world.lamps, item
    assert not (silent := accepted - named), f"automations without an expectation: {sorted(silent)}"


def test_valid_names_and_files() -> None:
    names = [case.name for case in CASES]
    assert not (twice := sorted({name for name in names if names.count(name) > 1})), f"names used twice: {twice}"
    # "-k valid" must select the checks of the files only
    assert not [name for name in names if "valid" in name.lower()]
    assert len(CASES) >= 150


def test_valid_home() -> None:
    """The lists of home.yaml name real lamps, and "every_light" is complete."""
    entities = HOME["entities"]
    lamps = {
        entity_id
        for entity_id, spec in entities.items()
        if entity_id.startswith("light.") and not spec.get("attributes", {}).get("is_hue_group")
    }
    assert set(HOME["lamp_sets"]["every_light"]) == lamps
    for name, members in HOME["lamp_sets"].items():
        assert set(members) <= lamps and len(set(members)) == len(members), name
    for entity_id, spec in entities.items():
        assert spec.get("device") in (None, *HOME["devices"]), entity_id
        assert "device" in spec or "platform" in spec or spec.get("registry") is False, entity_id


# ---------------------------------------------------------------------------- does the comparison see anything?

_SAMPLE = Case(
    "sample",
    "self test",
    {
        "name": "sample",
        "why": "the comparison has to notice every kind of difference",
        "automation": [
            {
                "id": "sample",
                "alias": "Sample",
                "triggers": [{"trigger": "state", "entity_id": "binary_sensor.hallway_motion", "to": "on"}],
                "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.hallway_ceiling"}}],
            },
            {
                "id": "button",
                "alias": "Button",
                "triggers": [{"trigger": "state", "entity_id": "input_button.good_night"}],
                "actions": [{"action": "light.turn_off", "target": {"entity_id": "light.desk_lamp"}}],
            },
        ],
        "history": [{"lamp": "light.hallway_ceiling", "by": "automation.sample", "at": "-1d 22:00"}],
        "expect": [
            {
                "entity": "automation.sample",
                "verdict": "clash",
                "lamps": ["light.hallway_ceiling"],
                "match": {"by": "motion"},
                "also": 0,
                "returns": False,
                "learned": [{"what": "after", "minutes": 2}],
            },
            {"entity": "automation.button", "verdict": "hand", "lamps": ["light.desk_lamp"]},
        ],
    },
)


def _stand_in(world: World) -> Callable[..., dict[str, Any]]:
    """A tiny async_find that knows the answer to the sample."""

    def entry(name: str, verdict: str, lamp: str, **more: Any) -> dict[str, Any]:
        return {
            "id": name, "name": name, "verdict": verdict, "from": "ha", "icon": "mdi:lightbulb", "does": "It does.",
            "lamps": [world.ids[lamp]], "entity_id": f"automation.{name}", "fingerprint": "f", "enabled": True, **more,
        }  # fmt: skip

    def find(hass: HomeAssistant, settings: dict[str, Any], history: list[dict[str, Any]] | None) -> dict[str, Any]:
        return {
            "found": [
                entry("sample", "clash", "light.hallway_ceiling", match={"by": "motion"}),
                entry("button", "hand", "light.desk_lamp"),
            ],
            "learned": [{"from": "Sample", "what": "after", "minutes": 2, "entity_id": "automation.sample"}],
        }

    return find


def _spoil(change: Callable[[World, dict[str, Any]], None]) -> Callable[[World], Callable[..., Any]]:
    def spoiled(world: World) -> Callable[..., Any]:
        good = _stand_in(world)

        def find(*args: Any) -> dict[str, Any]:
            result = good(*args)
            change(world, result)
            return result

        return find

    return spoiled


def _calls_a_service(world: World) -> Callable[..., Any]:
    good = _stand_in(world)

    async def find(*args: Any) -> dict[str, Any]:
        await world.hass.services.async_call("notify", "family", {"message": "x"}, blocking=True)
        return good(*args)

    return find


def _different_each_time(world: World) -> Callable[..., Any]:
    good = _stand_in(world)
    count: list[int] = []

    def find(*args: Any) -> dict[str, Any]:
        result = good(*args)
        count.append(1)
        result["found"][0]["does"] = f"Answer {len(count)}."
        return result

    return find


SPOILED: dict[str, tuple[Callable[[World], Callable[..., Any]], str]] = {
    "verdict": (_spoil(lambda w, r: r["found"][0].update(verdict="unsure")), "verdict: expected 'clash'"),
    "missing entry": (_spoil(lambda w, r: r["found"].pop()), "got 'not listed'"),
    "extra entry": (
        _spoil(lambda w, r: r["found"].append({**r["found"][0], "id": "x", "entity_id": "automation.x"})),
        "not expected at all",
    ),
    "one lamp too many": (
        _spoil(lambda w, r: r["found"][0]["lamps"].append(w.ids["light.desk_lamp"])),
        "lamps: expected",
    ),
    "entity id as lamp": (
        _spoil(lambda w, r: r["found"][0].update(lamps=["light.hallway_ceiling"])),
        "entity id instead of registry id",
    ),
    "match": (_spoil(lambda w, r: r["found"][0].pop("match")), "match: expected"),
    "also": (_spoil(lambda w, r: r["found"][0].update(also=["TV"])), "also"),
    "returns": (_spoil(lambda w, r: r["found"][0].update(returns=True)), "returns: expected False"),
    "learned": (_spoil(lambda w, r: r["learned"].clear()), "learned: expected"),
    "field missing": (_spoil(lambda w, r: r["found"][0].pop("fingerprint")), "fields missing"),
    "offer for by hand": (
        _spoil(lambda w, r: r["found"][1].update(match={"by": "motion"})),
        "must not carry an offer",
    ),
    "a service call": (_calls_a_service, "switched or called"),
    "not twice the same": (_different_each_time, "different answers"),
    "changes the settings": (
        _spoil(lambda w, r: w.settings.update(backup=False)),
        "settings were changed",
    ),
}


async def test_valid_comparison_passes_a_right_answer(
    hass: HomeAssistant, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    world = await build(hass, _SAMPLE, settings, monkeypatch)
    assert await examine(_stand_in(world), world) == []


@pytest.mark.parametrize("spoiled", list(SPOILED))
async def test_valid_comparison_catches(
    hass: HomeAssistant, settings: dict[str, Any], monkeypatch: pytest.MonkeyPatch, spoiled: str
) -> None:
    world = await build(hass, _SAMPLE, settings, monkeypatch)
    make, message = SPOILED[spoiled]
    problems = await examine(make(world), world)
    assert any(message in problem for problem in problems), problems
