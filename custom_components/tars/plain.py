"""Plain words from an AI: what can be seen of them, which names are the same, and how times are written."""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable
from typing import Any, Final

from .guests.access import BLANK

MOST_NAME: Final = 80
# a text is cut to its length and this many signs more before anything is done with it: room for those that are dropped
MOST_DROPPED: Final = 300
# the two joiners belong to how some languages are written, between two signs that can be seen
JOINERS: Final = "\u200c\u200d"
LOOSE_JOINER: Final = re.compile(rf"(?<![^\s{JOINERS}])[{JOINERS}]|[{JOINERS}](?![^\s{JOINERS}])")


def _shown(char: str) -> str:
    """What is left of one sign: itself, a space for a control sign, or nothing."""
    if char in JOINERS:
        return char
    kind = unicodedata.category(char)
    if kind == "Cc":
        return " "
    return "" if kind[0] == "C" or ord(char) in BLANK else char


def clean(text: str, longest: int = MOST_NAME) -> str:
    """Plain text from an AI: nothing that can't be seen or that turns the reading direction, cut to its length."""
    shown = LOOSE_JOINER.sub("", "".join(map(_shown, text[: longest + MOST_DROPPED])))
    # the same letter is always written the same way
    composed = unicodedata.normalize("NFC", shown)
    return " ".join(composed.split())[:longest].rstrip(f" {JOINERS}")


def fold(name: str) -> str:
    """Two names that people would read as the same. Costs time: once for each name, never once for each room."""
    joined = clean(name).replace("\u200c", "").replace("\u200d", "")
    return unicodedata.normalize("NFC", joined.casefold())


def by_name(things: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Rooms or floors, to be found by their folded name."""
    found: dict[str, list[dict[str, Any]]] = {}
    for thing in things:
        found.setdefault(fold(thing["name"]), []).append(thing)
    return found


def quote(value: Any) -> str:
    """Something from the proposal, to be named in a problem."""
    return json.dumps(clean(str(value), 60), ensure_ascii=False)


def listed(names: Iterable[str]) -> str:
    return ", ".join(names) or "none"


def clock(minutes: int) -> str:
    return f"{minutes % 1440 // 60:02}:{minutes % 60:02}"


def minutes_of(text: Any) -> int | None:
    if not isinstance(text, str) or not (found := re.fullmatch(r"([0-9]{1,2}):([0-5][0-9])", text)):
        return None
    hour, minute = int(found[1]), int(found[2])
    return hour * 60 + minute if hour < 24 else None


def is_whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
