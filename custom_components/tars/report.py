"""What helps to find a mistake, made to be shown to strangers. See docs/report.md.

It is built up from nothing: only what is written down here gets in. Nothing is copied and then cleaned, so something
new in the settings can never slip through. Rooms and devices are numbered, and what a home does or when its people get
up, sleep or are away is not in it at all.
"""

from __future__ import annotations

import builtins
import re
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, __version__
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import IntegrationNotLoaded, async_get_loaded_integration

from .ai import lines
from .const import DOMAIN
from .inventory import async_inventory
from .proposal import KIND_OF

if TYPE_CHECKING:
    from .runtime import Tars

type Json = dict[str, Any]

# the shape of this report. Whoever reads one knows by it what to expect.
VERSION: Final = 1
MOST_MISTAKES: Final = 20
MOST_FRAMES: Final = 12
OURS: Final = f"custom_components/{DOMAIN}/"
# a line of a traceback in a file of TARS or of Home Assistant, from there on. What is before it names a computer.
FRAME: Final = re.compile(rf'File "[^"]*?((?:{re.escape(OURS)}|homeassistant/)[\w/.]+)", line (\d+), in (\w+)')
# what a traceback ends with. Only kinds that are known for sure: any other word may come from a message.
FAILURE: Final = re.compile(r"^([A-Za-z_][\w.]*)(?::|$)", re.MULTILINE)
KNOWN: Final = (
    "homeassistant.",
    "voluptuous.",
    "aiohttp.",
    "aiohue.",
    "asyncio.",
    "sqlalchemy.",
    f"custom_components.{DOMAIN}.",
)
MISSING: Final = (STATE_UNAVAILABLE, STATE_UNKNOWN)


@callback
def async_report(hass: HomeAssistant, tars: Tars | None) -> Json:
    """Everything in it is a number, true or false, or a word of TARS or Home Assistant. No `tars`: it did not start."""
    report: Json = {
        "report": VERSION,
        "tars": _version(hass),
        "home_assistant": __version__,
        "running": tars is not None,
    }
    if tars is not None:
        report |= _home(hass, tars)
    report["mistakes"] = _mistakes(hass)
    return report


@callback
def async_text(hass: HomeAssistant, tars: Tars | None) -> str:
    """The report as somebody copies it: they can read every line of it before they do."""
    return lines(async_report(hass, tars))


def _home(hass: HomeAssistant, tars: Tars) -> Json:
    settings = tars.store.settings
    report: Json = {"started": tars.store.started}
    if settings is not None:
        inventory = async_inventory(hass)
        rooms = {room["id"]: f"room {number}" for number, room in enumerate(settings["rooms"], 1)}
        devices = _numbered(inventory["devices"])
        cameras = [device["camera"] for device in inventory["devices"] if device["kind"] == "camera"]
        report |= {
            "language": settings["language"],
            "rooms": [
                {"id": rooms[room["id"]], "kind": KIND_OF.get(room["icon"], "other")} for room in settings["rooms"]
            ],
            "devices": [
                _device(hass, device, settings, devices, rooms)
                for device in inventory["devices"]
                if device["kind"] != "camera"
            ],
            "cameras": _cameras(cameras),
            "held": sorted(rooms[room] for room in tars.hold.holds if room in rooms),
            "house": _house(settings["house"]),
            "look": _look(settings["look"]),
            "features": _features(settings, devices, rooms),
            "room_modes": [_room_mode(mode, rooms) for mode in settings["roomModes"]],
            "extras": tars.extras.counted(),
            "automations": _automations(tars),
            "outside": {key: bool(value) for key, value in inventory["outside"].items()},
        }
    report["hue"] = {"found": _loaded(hass, "hue"), "paired": bool(settings and settings["huePaired"])}
    return report | {"ai": tars.ai.entrance}


def _version(hass: HomeAssistant) -> str:
    try:
        return str(async_get_loaded_integration(hass, DOMAIN).version)
    except IntegrationNotLoaded:
        return "unknown"


def _loaded(hass: HomeAssistant, domain: str) -> bool:
    return bool(hass.config_entries.async_loaded_entries(domain))


# --------------------------------------------------------------------------- the home, without a name


def _numbered(devices: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """`light 3`: which one that is, only the person could say. `room 3` is the third one in their list of rooms."""
    counted: dict[str, int] = {}
    result: dict[str, str] = {}
    for device in devices:
        kind = device["kind"]
        counted[kind] = counted.get(kind, 0) + 1
        result[device["id"]] = f"{kind} {counted[kind]}"
    return result


def _device(
    hass: HomeAssistant,
    device: Mapping[str, Any],
    settings: Mapping[str, Any],
    devices: Mapping[str, str],
    rooms: Mapping[str, str],
) -> Json:
    placed, entity_id = settings["devices"].get(device["id"]) or {}, device["entities"]["main"]
    state = hass.states.get(entity_id)
    result: Json = {
        "id": devices[device["id"]],
        "room": rooms.get(placed.get("room")),
        "from": _origin(hass, entity_id),
        "answers": state is not None and state.state not in MISSING,
    }
    if can := device.get("can"):
        result["can"] = can
    if more := sorted(set(device["entities"]) - {"main"}):
        result["measures"] = more
    for key in ("hidden", "lamp"):
        if key in placed:
            result[key] = bool(placed[key])
    return result


def _origin(hass: HomeAssistant, entity_id: str) -> str:
    """The integration it comes from, if it is one of Home Assistant. Others may be named after somebody."""
    if (entry := er.async_get(hass).async_get(entity_id)) is None:
        return "none"
    try:
        return entry.platform if async_get_loaded_integration(hass, entry.platform).is_built_in else "custom"
    except IntegrationNotLoaded:
        return "unknown"


def _cameras(cameras: Collection[Mapping[str, Any]]) -> Json:
    """How many and of which kind, never one by itself: where a camera hangs is nobody's business."""
    return {
        "count": len(cameras),
        "how": dict(sorted(Counter(camera["how"] for camera in cameras).items())),
        "by": sorted({camera["by"] for camera in cameras if "by" in camera}),
    }


def _house(house: Mapping[str, Any]) -> Json:
    """What is chosen, but no times: they say when people sleep."""
    return {
        "hold": house["hold"],
        "power": house["power"],
        "cosy_at_dusk": bool(house["dusk"]),
        "modes": {mode: bool(on) for mode, on in house["modes"].items()},
        "left_out": {kind: list(phases) for kind, phases in house["skip"].items()},
        "own_times_on_days_off": bool(house["freeOwn"]),
    }


def _look(look: Mapping[str, Any]) -> Json:
    """The picture on the home page."""
    return {"picture": look["picture"], "animals": bool(look["animals"])}


# --------------------------------------------------------------------------- the features


def _features(settings: Mapping[str, Any], devices: Mapping[str, str], rooms: Mapping[str, str]) -> Json:
    options = settings["options"]

    def named(names: Mapping[str, str], ids: Collection[str]) -> list[str]:
        return [names.get(key, "gone") for key in ids]

    def lamps(feature: str, key: str = "lamps") -> list[str]:
        return named(devices, options[feature][key])

    def places(feature: str, key: str = "rooms") -> list[str]:
        return named(rooms, options[feature][key])

    chosen: dict[str, Callable[[], Json]] = {
        "motion": lambda: {
            "rooms": places("motion"),
            "minutes": options["motion"]["minutes"],
            "without": lamps("motion", "without"),
            "dark": places("motion", "dark"),
        },
        "evening": lambda: {
            "turn_on": lamps("evening", "on"),
            "turn_off": lamps("evening", "off"),
            "when": options["evening"]["when"],
            "own_level": options["evening"].get("level"),
            "own_end": "until" in options["evening"],
            "in_the_morning": named(devices, (options["evening"].get("morning") or {}).get("lamps", ())),
        },
        "follow": lambda: {"lamps": lamps("follow")},
        "wake": lambda: {"room": rooms.get(options["wake"].get("room")), "lamps": lamps("wake")},
        "timer": lambda: {"devices": lamps("timer", "devices")},
        "climate": lambda: {
            "rooms": places("climate"),
            "from": options["climate"]["from"],
            "to": options["climate"]["to"],
        },
        "choreo": lambda: {
            "moments": [
                {
                    "plays": moment["plays"],
                    "room": rooms.get(moment["room"], "gone"),
                    "groups": [len(track["lamps"]) for track in moment["tracks"]],
                    "steps": len(moment["on"]),
                    "own_way_off": "off" in moment,
                }
                for moment in options["choreo"]["moments"]
            ]
        },
        "guests": lambda: {
            "rooms": places("guests"),
            "shared": places("guests", "shared"),
            "without_door": sum(map(len, options["guests"]["open"].values())),
        },
    }
    # which lamps look lived in and which sensors watch while nobody is there stays in the home, also here
    return {
        feature: {"on": bool(on)} | (chosen[feature]() if on and feature in chosen else {})
        for feature, on in settings["features"].items()
    }


def _room_mode(mode: Mapping[str, Any], rooms: Mapping[str, str]) -> Json:
    """Without its name, and without the time at which it ends."""
    return {
        "room": rooms.get(mode["room"], "gone"),
        "lamps": len(mode["light"]),
        "candles": len(mode["candle"]),
        "motion": mode["motion"],
        "ends": [key for key in ("empty", "until") if key in mode],
    }


def _automations(tars: Tars) -> Json:
    """How many TARS has taken over, and where they stand. Which ones is not said."""
    counted: Json = {}
    for standing in tars.others.view().values():
        counted[standing["now"]] = counted.get(standing["now"], 0) + 1
    return counted


# --------------------------------------------------------------------------- what went wrong


def _mistakes(hass: HomeAssistant) -> list[Json]:
    """What Home Assistant has written down about TARS since it started: where, how often and which kind of mistake.

    Never its words: they may hold a name, an address or a key.
    """
    handler = hass.data.get("system_log")
    found: list[Json] = []
    # the latest ones first
    for record in reversed(list(getattr(getattr(handler, "records", None), "values", tuple)())):
        try:
            source, line = record.source
            place = _within(str(source))
            if not (record.name.startswith(OURS.replace("/", ".")[:-1]) or place.startswith(OURS)):
                continue
            trace = str(record.exception or "")
            mistake: Json = {
                "level": str(record.level).lower(),
                "at": f"{place}:{int(line)}",
                "times": int(record.count),
                "minutes_ago": max(0, int((time.time() - record.timestamp) / 60)),
            }
            if failures := [kind for kind in FAILURE.findall(trace) if _is_known(kind)]:
                mistake["kind"] = failures[-1]
            if frames := FRAME.findall(trace):
                mistake["trace"] = [f"{file}:{number} {function}" for file, number, function in frames[-MOST_FRAMES:]]
        except AttributeError, TypeError, ValueError:
            continue  # another Home Assistant keeps its log in another way
        found.append(mistake)
    return found[:MOST_MISTAKES]


def _is_known(kind: str) -> bool:
    found = getattr(builtins, kind, None)
    return kind.startswith(KNOWN) or (isinstance(found, type) and issubclass(found, BaseException))


def _within(path: str) -> str:
    """From the folder of TARS or Home Assistant on. Anything before it, or anywhere else, stays unsaid."""
    path = path.replace("\\", "/")
    for start in (OURS, "homeassistant/"):
        if (at := path.rfind(start)) >= 0 and re.fullmatch(r"[\w/.]+", path[at:]):
            return path[at:]
    return "elsewhere"
