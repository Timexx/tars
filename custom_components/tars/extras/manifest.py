"""What an extra says about itself: reading a folder and its extra.yaml. Everything here runs outside the event loop.

A mistake in one of them never stops the others. It becomes a `problem` the settings can say in words.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

import probatio as vol
import yaml

type Json = dict[str, Any]
type Problem = Literal["unreadable", "newer", "nothing"]

# the version of what docs/extras.md promises. A later one only adds to it.
API: Final = 1
FOLDER: Final = "tars_extras"
ABOUT: Final = "extra.yaml"
MAIN: Final = "main.js"
PICTURES: Final = ("picture.webp", "picture.png", "picture.jpg")
ID: Final = re.compile(r"[a-z][a-z0-9_]{0,39}")
REF: Final = re.compile(r"\$([a-z][a-z0-9_]{0,39})(?:\.([A-Za-z_][A-Za-z0-9_]{0,59}))?")
ENTITY: Final = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
# the places in which people choose the order themselves. "*" stands for what TARS shows there.
PLACES: Final = ("overview", "room", "climate", "tech")
LARGEST_ABOUT: Final = 64 * 1024
MOST_FILES: Final = 2000
MOST_GIVES: Final = 5


def _text(longest: int) -> Any:
    """A text, or one in each language. Afterwards there is always one for each."""
    one = vol.All(str, lambda value: " ".join(value.split()), vol.Length(min=1, max=longest))

    def both(value: Any) -> dict[str, str]:
        if not isinstance(value, Mapping):
            said = one(value)
            return {"en": said, "de": said}
        given = vol.Schema({vol.Optional("en"): one, vol.Optional("de"): one})(dict(value))
        if not given:
            raise vol.Invalid("needs a text")
        return {"en": given.get("en", given.get("de")), "de": given.get("de", given.get("en"))}

    return both


def _list(each: Any, most: int) -> Any:
    """One or several."""

    def several(value: Any) -> list[Any]:
        return vol.All([each], vol.Length(max=most))(value if isinstance(value, list) else [value])

    return several


def minute(value: Any) -> int:
    """A time of the day in minutes: "19:00", or 1140, which is what YAML makes of 19:00 without quotes."""
    if isinstance(value, str) and (found := re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", value)):
        return int(found[1]) * 60 + int(found[2])
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 1440:
        return value
    raise vol.Invalid('has to be a time such as "19:00"')


def _number(value: Any) -> float | int:
    if isinstance(value, int | float) and not isinstance(value, bool) and abs(value) < 1e9:
        return value
    raise vol.Invalid("has to be a number")


def _key(value: Any) -> str:
    if isinstance(value, str) and ID.fullmatch(value):
        return value
    raise vol.Invalid("has to be a short name of small letters, digits and underscores")


def _entity(value: Any) -> str:
    if isinstance(value, str) and ENTITY.fullmatch(value):
        return value
    raise vol.Invalid("has to be an entity such as sensor.pickup")


_WORD = vol.All(str, vol.Length(min=1, max=60))
_COMMON: Final = {
    vol.Required("name"): _text(60),
    vol.Optional("about"): _text(160),
    # without a value the extra waits, unless it can do without
    vol.Optional("optional", default=False): bool,
}


def _option(value: Any) -> Json:
    if not isinstance(value, Mapping):
        value = {"value": value, "name": str(value)}
    return vol.Schema({vol.Required("value"): vol.Any(str, int, float), vol.Required("name"): _text(60)})(dict(value))


_KINDS: Final[dict[str, Json]] = {
    "entity": {
        vol.Optional("domain", default=[]): _list(_WORD, 20),
        vol.Optional("device_class", default=[]): _list(_WORD, 20),
        # for who knows that it is there: an integration that brings it along, or somebody's own home
        vol.Optional("default"): vol.Any(_entity, [_entity]),
        vol.Optional("many", default=False): bool,
    },
    "room": {vol.Optional("many", default=False): bool},
    "lamps": {},
    "time": {vol.Optional("default"): minute},
    "number": {
        vol.Optional("default"): _number,
        vol.Optional("min", default=0): _number,
        vol.Optional("max", default=100): _number,
        vol.Optional("step", default=1): vol.All(_number, vol.Range(min=0, min_included=False)),
        vol.Optional("unit", default=""): vol.All(str, vol.Length(max=12)),
    },
    "text": {vol.Optional("default"): vol.All(str, vol.Length(max=500))},
    "toggle": {vol.Optional("default", default=False): bool},
    "choice": {
        vol.Optional("default"): vol.Any(str, int, float),
        vol.Required("options"): vol.All([_option], vol.Length(min=1, max=30)),
    },
}


def _setting(value: Any) -> Json:
    if not isinstance(value, Mapping) or value.get("type") not in _KINDS:
        raise vol.Invalid(f"type has to be one of {', '.join(_KINDS)}")
    return vol.Schema({vol.Required("type"): str, **_COMMON, **_KINDS[value["type"]]})(dict(value))


_EXPRESSION = _text(1000)
_GIVES: Final = vol.Schema(
    {
        # a sentence of its own on the home page and in sensor.tars_status
        vol.Optional("status"): _list(
            {
                vol.Required("when"): _EXPRESSION,
                vol.Required("text"): _EXPRESSION,
                vol.Optional("level", default="normal"): vol.In(("normal", "urgent")),
            },
            MOST_GIVES,
        ),
        # an entry under "Coming up"
        vol.Optional("next"): _list(
            {vol.Required("at"): _EXPRESSION, vol.Required("text"): _EXPRESSION, vol.Optional("when"): _EXPRESSION},
            MOST_GIVES,
        ),
        # nothing switches by itself in the room
        vol.Optional("hold"): _list(
            {vol.Required("room"): _EXPRESSION, vol.Required("while"): _EXPRESSION}, MOST_GIVES
        ),
        # a note on the page about the technology
        vol.Optional("warn"): _list({vol.Required("when"): _EXPRESSION, vol.Required("text"): _EXPRESSION}, MOST_GIVES),
    }
)
_NOTHING = vol.Schema({})
_SAYS = vol.All([_text(100)], vol.Length(max=10))


def _empty(value: Any) -> Any:
    """`climate:` without anything behind it is None in YAML."""
    return {} if value is None else value


_ABOUT: Final = vol.Schema(
    {
        vol.Required("api"): int,
        vol.Required("name"): _text(40),
        vol.Optional("about", default=""): vol.Any("", _text(160)),
        vol.Optional("icon", default="mdi:puzzle-outline"): vol.Match(r"^mdi:[a-z0-9-]{1,60}$"),
        vol.Optional("by", default=""): vol.All(str, vol.Length(max=60)),
        vol.Optional("version", default=""): vol.All(vol.Coerce(str), vol.Length(max=30)),
        vol.Optional("settings", default={}): vol.All(_empty, {_key: _setting}, vol.Length(max=40)),
        vol.Optional("places", default={}): vol.All(
            _empty,
            {
                vol.Optional("overview"): vol.All(
                    _empty, {vol.Optional("size", default="card"): vol.In(("card", "wide"))}
                ),
                vol.Optional("room"): vol.All(
                    _empty, {vol.Optional("rooms"): str, vol.Optional("size", default="card"): vol.In(("card", "wide"))}
                ),
                vol.Optional("climate"): vol.All(
                    _empty, {vol.Optional("size", default="card"): vol.In(("card", "wide"))}
                ),
                vol.Optional("tech"): vol.All(_empty, {vol.Optional("size", default="card"): vol.In(("card", "wide"))}),
                vol.Optional("dialog"): vol.All(_empty, {vol.Optional("wide", default=False): bool}),
            },
        ),
        vol.Optional("gives", default={}): vol.All(_empty, _GIVES),
        # in words, for whoever decides about it: what it reads and does beyond what TARS can tell from the rest
        vol.Optional("reads", default=[]): _SAYS,
        vol.Optional("does", default=[]): _SAYS,
    }
)


@dataclass(frozen=True, slots=True)
class Found:
    """A folder with an extra, as it is right now."""

    id: str
    path: Path
    # another one as soon as any file is another one, so that no browser shows an old one
    stamp: str
    about: Json | None = None
    problem: Problem | None = None
    # for whoever builds it
    detail: str = ""
    main: bool = False
    picture: str | None = None


def check(raw: Any) -> Json:
    """The checked content of extra.yaml."""
    about: Json = _ABOUT(raw)
    settings = about["settings"]
    if about["about"] == "":
        about["about"] = {"en": "", "de": ""}
    for key, field in settings.items():
        if field["type"] == "choice" and "default" in field:
            if field["default"] not in [option["value"] for option in field["options"]]:
                raise vol.Invalid("is none of the options", path=["settings", key, "default"])
        if field["type"] == "entity" and "default" in field and isinstance(field["default"], list) != field["many"]:
            raise vol.Invalid("has to be a list exactly if many is true", path=["settings", key, "default"])
        if field["type"] == "number":
            if field["min"] >= field["max"]:
                raise vol.Invalid("has to be smaller than max", path=["settings", key, "min"])
            if "default" in field and not field["min"] <= field["default"] <= field["max"]:
                raise vol.Invalid("lies outside of min and max", path=["settings", key, "default"])
    if rooms := about["places"].get("room", {}).get("rooms"):
        found = REF.fullmatch(rooms)
        if not found or found[2] or settings.get(found[1], {}).get("type") != "room":
            raise vol.Invalid('has to be a setting of the type room, such as "$where"', path=["places", "room", "rooms"])
    for kind, entries in about["gives"].items():
        for entry in entries:
            for key, value in entry.items():
                for said in value.values() if isinstance(value, dict) else ():
                    if said.startswith("$") and (not (ref := REF.fullmatch(said)) or ref[1] not in settings):
                        raise vol.Invalid(f"{said} is no setting", path=["gives", kind, key])
    return about


def _files(path: Path) -> Iterator[os.DirEntry[str]]:
    """Every file below, without what is hidden."""
    with os.scandir(path) as entries:
        for entry in sorted(entries, key=lambda each: each.name):
            if entry.name.startswith((".", "node_modules")):
                continue
            if entry.is_dir(follow_symlinks=False):
                yield from _files(Path(entry.path))
            elif entry.is_file():
                yield entry


def _stamp(path: Path) -> str:
    seen = hashlib.sha256()
    for number, entry in enumerate(_files(path)):
        if number >= MOST_FILES:
            break
        info = entry.stat()
        seen.update(f"{entry.path}\0{info.st_size}\0{info.st_mtime_ns}\n".encode())
    return seen.hexdigest()[:12]


def _where(error: vol.Invalid) -> str:
    """Where it is wrong and why, such as "settings / hour / default: has to be a time"."""
    first = error.errors[0] if isinstance(error, vol.MultipleInvalid) else error
    at = " / ".join(str(part) for part in first.path)
    return f"{at}: {first.msg}" if at else first.msg


def read(extra: str, path: Path) -> Found:
    """One folder. Never raises."""
    try:
        path = path.resolve(strict=True)
        stamp = _stamp(path)
        about = path / ABOUT
        if about.stat().st_size > LARGEST_ABOUT:
            return Found(extra, path, stamp, problem="unreadable", detail=f"{ABOUT} is too large")
        # the plain loader: no !include and no !secret, which could read more than this folder
        raw = yaml.safe_load(about.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("api"), int) and raw["api"] > API:
            return Found(extra, path, stamp, problem="newer", detail=f"api: {raw['api']}")
        checked = check(raw)
    except vol.Invalid as error:
        return Found(extra, path, stamp, problem="unreadable", detail=f"{ABOUT}: {_where(error)}"[:300])
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        line = f", line {mark.line + 1}" if mark else ""
        return Found(extra, path, stamp, problem="unreadable", detail=f"{ABOUT}{line}: no valid YAML")
    except (OSError, UnicodeDecodeError, RecursionError, ValueError) as error:
        return Found(extra, path, "0", problem="unreadable", detail=f"{ABOUT}: {type(error).__name__}")
    main = (path / MAIN).is_file()
    picture = next((name for name in PICTURES if (path / name).is_file()), None)
    drawn = bool(checked["places"])
    if drawn and not main:
        return Found(extra, path, stamp, checked, "unreadable", f"{MAIN} is missing", picture=picture)
    if not drawn and not checked["gives"]:
        return Found(extra, path, stamp, checked, "nothing", "no places and no gives", main, picture)
    return Found(extra, path, stamp, checked, None, "", main and drawn, picture)


def look(folder: Path, brought: Mapping[str, Path]) -> dict[str, Found]:
    """Everything there is: the folders in /config/tars_extras, and what integrations bring along."""
    found = {extra: read(extra, path) for extra, path in brought.items() if ID.fullmatch(extra)}
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return found
    for name in names:
        # a folder without extra.yaml is none, such as one that is just being copied
        if ID.fullmatch(name) and name not in found and (folder / name / ABOUT).is_file():
            found[name] = read(name, folder / name)
    return found
