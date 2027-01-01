"""The home as docs/extras.md describes it, for extras and for the action `tars.home`.

What TARS tells its own page changes with the page. This only ever gets more fields. The same stands in
frontend/src/core/extras.ts, and a test holds the two against each other.
"""

from __future__ import annotations

from typing import Any

type Json = dict[str, Any]


def outline(home: Json) -> Json:
    """`home` is what home.py tells one person. Without anything they may not see, and without names of guests."""
    lamps: dict[str, list[str]] = {}
    for device in home["devices"]:
        if device["light"] and "room" in device:
            lamps.setdefault(device["room"], []).append(device["id"])
    on = {mode["room"]: mode["id"] for mode in home["roomModes"] if "on" in mode}
    day = home["day"]
    return {
        "name": home["name"],
        "language": home["language"],
        "phase": day["phase"] if day else None,
        "light": home["light"],
        "modes": {mode: found["on"] for mode, found in home["modes"].items()},
        "floors": home["floors"],
        "rooms": [
            {
                **{key: room[key] for key in ("id", "name", "icon", "floor") if key in room},
                "lamps": lamps.get(room["id"], []),
                "groups": [{"name": group["name"], "devices": group["devices"]} for group in room["groups"]],
                "held": "hold" in room or "kept" in room,
                "until": room.get("hold"),
                "mode": on.get(room["id"]),
            }
            for room in home["rooms"]
        ],
        "devices": [
            {
                **{key: device[key] for key in ("id", "name", "kind", "room", "can") if key in device},
                "light": device["light"],
                "entity": device["entities"]["main"],
                "entities": device["entities"],
            }
            for device in home["devices"]
            if device["kind"] != "camera"
        ],
        "moments": [{key: moment[key] for key in ("id", "name", "icon", "room")} for moment in home["moments"]],
        "roomModes": [
            {**{key: mode[key] for key in ("id", "name", "icon", "room")}, "on": "on" in mode, "entity": mode.get("entity")}
            for mode in home["roomModes"]
        ],
        "why": home["why"],
    }
