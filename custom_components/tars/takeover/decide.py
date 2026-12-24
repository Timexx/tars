"""What follows from the decisions of the person. The same rules as in frontend/src/core/model.ts, and the server never
relies on the interface having kept them. tests/shared/decisions.json holds both to the same answers.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final, Literal

from ..settings import Settings

type Found = Mapping[str, Any]

DECIDABLE: Final = frozenset({"clash", "more", "unsure", "other"})


def can_decide(found: Found) -> bool:
    """Safety, by hand and what is off already are never up for a decision."""
    return found["verdict"] in DECIDABLE


def cover(settings: Settings, found: Found, kinds: Mapping[str, str]) -> Literal["yes", "off", "skipped", "none"]:
    """Whether TARS does the same right now. "off": it could. "skipped": the time of the day was left out."""
    match = found.get("match")
    if not match or found["verdict"] in ("unsure", "other"):
        return "none"
    skipped = settings["house"]["skip"]
    if match["by"] == "phase" and {*skipped["work"], *skipped["free"]} & {match["phase"], match.get("until")}:
        return "skipped"
    devices, features, options = settings["devices"], settings["features"], settings["options"]
    known = {room["id"] for room in settings["rooms"]}
    rooms = [devices.get(lamp, {}).get("room") for lamp in found["lamps"]]
    if not rooms or any(room not in known for room in rooms):
        return "none"
    lamps = set(found["lamps"])
    if match["by"] == "phase":
        evening = options["evening"]
        lit = not lights(match) or lamps <= {*evening["on"]}
        return "yes" if features["evening"] and lit and (not darkens(match) or lamps <= {*evening["off"]}) else "off"
    if match["by"] == "curve":
        return "yes" if features["follow"] and lamps <= {*options["follow"]["lamps"]} else "off"
    if match["by"] == "motion":
        sensed = {
            placed.get("room")
            for device, placed in devices.items()
            if not placed.get("hidden") and kinds.get(device) in ("motion", "presence")
        }
        if any(room not in sensed for room in rooms):
            return "none"
        motion = options["motion"]
        ours = {*rooms} <= {*motion["rooms"]} and not lamps & {*motion["without"]}
        return "yes" if features["motion"] and ours else "off"
    if "waking" in skipped["work"]:
        return "skipped"
    return "yes" if features["wake"] and lamps <= {*options["wake"]["lamps"]} else "off"


def lights(match: Mapping[str, Any]) -> bool:
    """Whether it switches on at that time of the day. "Night" means going off."""
    return match["phase"] != "night"


def darkens(match: Mapping[str, Any]) -> bool:
    return match["phase"] == "night" or bool(match.get("until"))


def outcome(
    settings: Settings, found: Found, kinds: Mapping[str, str]
) -> Literal["keep", "replace", "waiting", "changed"]:
    """What is to happen. "waiting": confirmed, but TARS doesn't do the same any more, so it stays on.
    "changed": it is not what the person said yes to any more.
    """
    decision = settings["others"].get(found["id"])
    if not decision or decision["do"] == "keep" or not can_decide(found):
        return "keep"
    if found["verdict"] == "other":
        return "replace"
    if decision.get("seen") != found.get("fingerprint"):
        return "changed"
    if decision.get("alone") or cover(settings, found, kinds) == "yes":
        return "replace"
    return "waiting"


def named_lamps(settings: Settings, found: Found) -> set[str]:
    """The lamps TARS has read and the ones the person has named."""
    return {*found["lamps"], *settings["others"].get(found["id"], {}).get("lamps", ())}


def kept_lamps(settings: Settings, everything: Iterable[Found], kinds: Mapping[str, str]) -> set[str]:
    """Lamps that TARS never switches by itself once everything has been done as decided."""
    return {
        lamp
        for found in everything
        if can_decide(found) and outcome(settings, found, kinds) != "replace"
        for lamp in named_lamps(settings, found)
    }


def lamps_in_other_hands(settings: Settings, everything: Iterable[Found], served: set[str]) -> set[str]:
    """Lamps that TARS must leave alone right now. Unlike a decision this looks at who is really in charge:
    `served` are the findings that are switched off and whose work TARS does.
    """
    return {
        lamp
        for found in everything
        if can_decide(found)
        and found["id"] not in served
        # nobody can switch off what comes from outside. There the word of the person counts.
        and not (found["verdict"] == "other" and settings["others"].get(found["id"], {}).get("do") == "replace")
        for lamp in named_lamps(settings, found)
    }
