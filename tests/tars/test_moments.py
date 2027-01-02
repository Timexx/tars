"""Light moments are worked out exactly as the editor shows them."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import probatio as vol
import pytest

from custom_components.tars.features.moments import Cue, Look, length_of, resolve, value, way_back
from custom_components.tars.layers.curve import Glow
from custom_components.tars.settings import MOMENT, check

FOLDER = Path(__file__).resolve().parents[1] / "shared"
CASES = json.loads((FOLDER / "moments.json").read_text(encoding="utf-8"))["cases"]
SETTINGS = json.loads((FOLDER / "settings.json").read_text(encoding="utf-8"))


def _seen(look: Look) -> dict[str, Any]:
    shown: dict[str, Any] = {"on": look.on}
    if look.level is not None:
        shown["level"] = look.level
    if look.rgb:
        shown["rgb"] = list(look.rgb)
    elif look.kelvin:
        shown["kelvin"] = look.kelvin
    return shown


def _look(shown: dict[str, Any]) -> Look:
    rgb = shown.get("rgb")
    return Look(shown["on"], shown.get("level"), shown.get("kelvin"), tuple(rgb) if rgb else None)


def _cues(case: dict[str, Any]) -> list[Cue]:
    return resolve(case["moment"], case["on"], case["phase"], Glow(**case["light"]))


def test_does_what_the_interface_calculates() -> None:
    assert len(CASES) > 100
    for case in CASES:
        cues = [
            {"lamp": cue.lamp, "at": cue.at, "len": cue.len, **_seen(cue.look), **({"stay": True} if cue.stay else {})}
            for cue in _cues(case)
        ]
        assert cues == case["cues"], case["moment"]["id"]


def test_looks_like_the_picture_at_any_time() -> None:
    for case in CASES:
        cues = _cues(case)
        for point in case["values"]:
            now, wanted = _seen(value(cues, point["lamp"], point["t"], _look(case["before"]))), dict(point["now"])
            assert now.keys() == wanted.keys(), (case["moment"]["id"], point)
            assert now["on"] is wanted["on"]
            assert now["level"] == pytest.approx(wanted["level"], abs=0.011)
            assert now.get("kelvin", 0) == pytest.approx(wanted.get("kelvin", 0), abs=10)
            # the two approximations of a glowing body differ by a hair
            assert now.get("rgb", [0]) == pytest.approx(wanted.get("rgb", [0]), abs=2)


def test_every_proposal_passes_the_check() -> None:
    for case in CASES:
        MOMENT(deepcopy(case["moment"]))


def test_the_last_goes_first_and_all_begin_within_a_second() -> None:
    steps = [{"id": str(at), "track": str(at), "at": at, "len": 10, "to": "look"} for at in (0, 60_000, 600_000)]
    assert [(step["track"], step["at"]) for step in way_back(steps)] == [("600000", 0), ("60000", 900), ("0", 1000)]
    assert way_back([]) == []
    assert length_of([]) == 0


@pytest.mark.parametrize(
    "change",
    [
        {"tracks": [{"id": "a", "name": "A", "lamps": ["x"]}, {"id": "a", "name": "B", "lamps": ["y"]}]},
        {"tracks": [{"id": "a", "name": "A", "lamps": ["x"]}, {"id": "b", "name": "B", "lamps": ["x"]}]},
        {"on": [{"id": "1", "track": "gone", "at": 0, "len": 0, "to": "look"}]},
        {"on": [{"id": "1", "track": "a", "at": 7_000_000, "len": 300_000, "to": "look"}]},
        {"on": [{"id": "1", "track": "a", "at": 0, "len": 0, "to": {"bri": 5, "kelvin": 2200, "rgb": [1, 2, 3]}}]},
        {"on": [{"id": "1", "track": "a", "at": 0, "len": 0, "to": {"bri": 5, "day": 5}}]},
        {"on": [{"id": "1", "track": "a", "at": 0, "len": 0, "to": {"off": False}}]},
        {"off": []},
        {"looks": {}},
        {"looks": {"all": {}, "noon": {}}},
    ],
)
def test_what_does_not_fit_together_is_refused(change: dict[str, Any]) -> None:
    moment = {
        "id": "m", "name": "M", "icon": "film", "room": "r", "plays": "button",
        "tracks": [{"id": "a", "name": "A", "lamps": ["x"]}], "on": [], "looks": {"all": {}},
    }  # fmt: skip
    MOMENT(deepcopy(moment))
    with pytest.raises(vol.Invalid):
        MOMENT(moment | change)


def test_a_room_has_one_light_of_its_own() -> None:
    moments = [case["moment"] for case in CASES if case["moment"]["plays"] == "room"]
    room = moments[0]["room"]
    settings = deepcopy(SETTINGS)
    settings["options"]["choreo"]["moments"] = [moments[0]]
    check(deepcopy(settings))
    settings["options"]["choreo"]["moments"] = [each for each in moments if each["room"] == room][:2]
    with pytest.raises(vol.Invalid):
        check(settings)
