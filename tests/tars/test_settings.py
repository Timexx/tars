"""The settings document: what is accepted, what is refused, and that Python and TypeScript mean the same."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import probatio as vol
import pytest

from custom_components.tars import const
from custom_components.tars.settings import check

REPO = Path(__file__).resolve().parents[2]
MODEL = (REPO / "frontend" / "src" / "core" / "model.ts").read_text(encoding="utf-8")


def put(settings: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    """A copy with one field changed. The path is written with slashes."""
    changed = copy.deepcopy(settings)
    *way, last = path.split("/")
    place = changed
    for step in way:
        place = place[int(step)] if isinstance(place, list) else place[step]
    if value is ...:
        del place[last]
    else:
        place[last] = value
    return changed


@pytest.mark.parametrize("file", ["settings.json", "settings_flat.json"])
def test_accepts_what_the_interface_suggests(file: str) -> None:
    suggested = json.loads((REPO / "tests" / "shared" / file).read_text(encoding="utf-8"))
    assert check(copy.deepcopy(suggested)) == suggested


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("version", 2), ("version", True), ("language", "fr"), ("rooms", {}), ("unknown", 1), ("house", ...),
        ("house/hold", "forever"), ("house/power", "never"), ("house/power", None), ("house/freeDays", [7]), ("house/freeDays", [1, 1]), ("house/freeDays", [True]),
        ("house/plan/work/night", 1621), ("house/plan/work/early", 179), ("house/plan/work/early", 390.5),
        ("house/plan/work/evening", 400), ("house/skip/work", ["early", "waking", "active", "day", "evening", "night"]),
        ("house/skip/work", ["noon"]), ("house/curve/day/level", 0), ("house/curve/day/kelvin", 9000),
        ("house/curve/day", ...), ("messages/people", {"a": ["loud"]}), ("messages/quiet/from", 1440),
        ("features/fly", True), ("features/motion", "yes"), ("options/motion/minutes", 0),
        ("options/climate/from", 60), ("options/guests/wifi", "x" * 33), ("rooms/0/name", ""), ("rooms/0/name", "x" * 81),
        ("rooms/0/floor", "nowhere"), ("rooms/0/id", "kitchen"), ("devices/tv_strip", {"room": "nowhere"}),
        ("devices/tv_strip", {"owner": "me"}), ("others", {"a": {"do": "delete"}}), ("others", {"a": {}}),
        ("options/timer/devices", ["a"] * 2), ("options/timer/devices", [str(i) for i in range(3001)]),
        ("options/camera/cameras", [{"id": "a", "rooms": []}] * 2),
        ("options/camera/cameras", [{"id": str(i), "rooms": []} for i in range(51)]),
        ("options/camera/cameras", [{"id": "a", "rooms": ["kitchen"] * 2}]), ("options/camera/cameras", [{"id": "a"}]),
        ("options/camera/months", 2), ("options/camera/months", False), ("options/camera/sound", "yes"),
        ("options/camera/people", ["a"] * 2), ("options/camera/watch", ...), ("features/camera", None),
        ("look", None), ("look", {}), ("look", {"picture": "sea"}), ("look", {"animals": True}),
        ("look", {"picture": "city", "animals": True}), ("look", {"picture": None, "animals": True}),
        ("look", {"picture": "sea", "animals": 1}), ("look", {"picture": "sea", "animals": "yes"}),
        ("look", {"picture": "sea", "animals": True, "snow": True}),
    ],
)  # fmt: skip
def test_refuses(settings: dict[str, Any], path: str, value: Any) -> None:
    with pytest.raises(vol.Invalid):
        check(put(settings, path, value))


def test_without_an_answer_about_power_it_is_as_usual(settings: dict[str, Any]) -> None:
    """Saved before it could be chosen, or sent by a page that has been open since then."""
    assert check(put(settings, "house/power", ...)) == put(settings, "house/power", "usual")
    assert check(put(settings, "house/power", "stay"))["house"]["power"] == "stay"


def test_what_was_saved_before_the_cameras_has_none(settings: dict[str, Any]) -> None:
    """Also sent by a page that has been open since then."""
    old = put(put(settings, "features/camera", ...), "options/camera", ...)
    none = {"cameras": [], "watch": True, "empty": True, "sound": False, "people": [], "months": 0}
    assert check(copy.deepcopy(old)) == put(put(settings, "features/camera", False), "options/camera", none)
    # each gets lists of its own
    check(copy.deepcopy(old))["options"]["camera"]["cameras"].append("a")
    assert check(copy.deepcopy(old))["options"]["camera"]["cameras"] == []
    chosen = none | {"cameras": [{"id": str(i), "rooms": ["gone"]} for i in range(50)], "people": ["a"], "months": 12}
    assert check(put(settings, "options/camera", chosen))["options"]["camera"] == chosen


def test_what_was_saved_before_the_pictures_has_none(settings: dict[str, Any]) -> None:
    """Also sent by a page that has been open since then."""
    old = {key: value for key, value in settings.items() if key != "look"}
    none = {"picture": "none", "animals": True}
    assert check(copy.deepcopy(old)) == old | {"look": none}
    # each gets its own
    check(copy.deepcopy(old))["look"]["picture"] = "sea"
    assert check(copy.deepcopy(old))["look"] == none


@pytest.mark.parametrize("picture", const.PICTURES)
def test_every_picture_can_be_chosen(settings: dict[str, Any], picture: str) -> None:
    look = {"picture": picture, "animals": False}
    assert check(put(settings, "look", look))["look"] == look


def test_only_pictures_know_snow() -> None:
    assert set(const.NATURE) < set(const.PICTURES) - {"none"}


@pytest.mark.parametrize("raw", [None, [], "tars", 1, {}])
def test_refuses_what_is_no_document(raw: Any) -> None:
    with pytest.raises(vol.Invalid):
        check(raw)


def _names(constant: str) -> tuple[str, ...]:
    found = re.search(rf"export const {constant} = \[([^\]]+)\]", MODEL)
    assert found, constant
    return tuple(re.findall(r'"(\w+)"', found.group(1)))


def test_both_languages_know_the_same_words() -> None:
    assert _names("PHASES") == const.PHASES
    assert _names("FEATURES") == const.FEATURES
    assert _names("LEVELS") == const.LEVELS
    assert _names("PICTURES") == const.PICTURES
    kinds = re.search(r"export type Kind =([^;]+);", MODEL)
    assert kinds and tuple(re.findall(r'"(\w+)"', kinds.group(1))) == const.KINDS


def _fields(interface: str) -> set[str]:
    """The names of the fields of a TypeScript interface, first level only."""
    body = MODEL.split(f"export interface {interface} {{", 1)[1]
    depth, line, names = 1, "", set()
    for char in re.sub(r"/\*.*?\*/|//[^\n]*", "", body, flags=re.S):
        if depth == 1 and char in ";\n{":
            if found := re.match(r"\s*(\w+)\??:", line):
                names.add(found.group(1))
            line = ""
        elif depth == 1:
            line += char
        depth += {"{": 1, "}": -1}.get(char, 0)
        if depth == 0:
            break
    return names


def test_both_languages_know_the_same_fields(settings: dict[str, Any]) -> None:
    assert _fields("Settings") == set(settings)
    assert _fields("Room") - {"floor"} <= set(settings["rooms"][0])
