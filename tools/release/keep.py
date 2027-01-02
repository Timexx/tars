"""Keep the settings of an invented home that uses everything this version has, for every version to come.

Run it once for each new version, see docs/release.md. `tests/tars/test_published.py` then watches over them: no later
version may lose a word of what people have set.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
WHERE = REPO / "tests" / "tars" / "published"
TIMES = {"work": 1380, "free": 1440}


def extras(home: dict[str, Any]) -> list[tuple[str, Any]]:
    """Everything that is there besides what the setup suggests, each with its place. Add what is new, never take away."""
    lamps = [each for each, placed in home["devices"].items() if placed.get("room")][:3]
    room, other = home["rooms"][0]["id"], home["rooms"][1]["id"]
    goal = {"bri": 40, "kelvin": 2200}
    moment = home["options"]["choreo"]["moments"][0] if home["options"]["choreo"]["moments"] else None
    return [
        *((f"features/{feature}", True) for feature in home["features"] if feature != "sound"),
        ("options/evening/on", lamps),
        ("options/evening/off", lamps),
        ("options/evening/level", 30),
        ("options/evening/until", TIMES),
        ("options/evening/offAt", TIMES),
        ("options/evening/morning", {"from": 360, "until": "light", "lamps": lamps[:1]}),
        ("options/follow/lamps", lamps),
        ("options/wake/room", room),
        ("options/wake/lamps", lamps[:2]),
        ("options/wake/each", {lamps[0]: {"after": 5, "most": 50}}),
        ("options/wake/before", 0),
        ("options/wake/stays", 45),
        ("options/wake/home", True),
        ("options/motion/rooms", [room, other]),
        ("options/motion/without", lamps[2:]),
        ("options/motion/dark", [room]),
        ("options/motion/each", {room: {"after": 30, "lux": 90, "bright": 450, "back": {"minutes": 20, "with": other}, "away": True}, other: {"empty": True}}),
        ("options/simulation/lamps", lamps),
        ("options/guests", {"rooms": [room], "shared": [other], "open": {room: [other]}, "wifi": "Invented"}),
        ("options/camera", {"cameras": [{"id": "camera_of_the_hall", "rooms": [other]}], "watch": False, "empty": False, "sound": True, "people": ["somebody"], "months": 3}),
        ("house/hold", "morning"),
        ("house/power", "stay"),
        ("house/dusk", True),
        ("house/up", {"rooms": [other], "from": 300}),
        ("house/modes/party", True),
        ("look", {"picture": "sea", "animals": False}),
        ("roomModes", [{"id": "bath", "name": "Bath", "icon": "bath", "room": other, "light": {lamps[0]: goal}, "candle": [lamps[0]], "motion": "ignore", "empty": 15, "until": 1380}]),
        *([("options/choreo/moments", [moment | {"on": [*moment["on"][:-1], moment["on"][-1] | {"at": 120_000, "stay": True}]}])] if moment and moment["plays"] == "room" else []),
    ]  # fmt: skip


def everything() -> dict[str, Any]:
    """What this version does not know yet, it says itself: that is left out. So this also works for the older ones."""
    from custom_components.tars.settings import check

    home = check(json.loads((Path.cwd() / "tests" / "shared" / "settings.json").read_text(encoding="utf-8")))
    for path, value in extras(home):
        trial = copy.deepcopy(home)
        *way, last = path.split("/")
        inside: Any = trial
        for name in way:
            inside = inside[name]
        inside[last] = value
        try:
            home = check(trial)
        except Exception as problem:  # noqa: BLE001
            print(f"  without {path}: {problem}")
    return home


def main() -> None:
    sys.path.insert(0, str(Path.cwd()))
    version = json.loads((Path.cwd() / "custom_components" / "tars" / "manifest.json").read_text())["version"]
    WHERE.mkdir(exist_ok=True)
    text = json.dumps(everything(), ensure_ascii=False, indent=1, sort_keys=True)
    (WHERE / f"settings-{version}.json").write_text(text + "\n", encoding="utf-8")
    print(f"settings-{version}.json")


if __name__ == "__main__":
    main()
