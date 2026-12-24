"""Everything a guest can ask for at all. Pure, without Home Assistant.

A guest never sends an entity, a service or the room they are in, only one of these with a value that is checked
closely. What it means in their room, only the server knows.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection
from typing import Any

from .access import Refused

SCENES = ("bright", "cosy", "read", "night")
KINDS = ("bright", "begin")
STEPS = ("home", "home_done", "wifi", "done")
# only in some rooms
SPECIAL = ("blind", "rest")
_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")

type Check = Callable[[Any], Any]


def _yes_or_no(value: Any) -> bool:
    if not isinstance(value, bool):
        raise Refused("value")
    return value


def _only_yes(value: Any) -> bool:
    if value is not True:
        raise Refused("value")
    return True


def _one_of(*allowed: str) -> Check:
    def check(value: Any) -> str:
        if not isinstance(value, str) or value not in allowed:
            raise Refused("value")
        return value

    return check


def _level(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 100:
        raise Refused("value")
    return value


def _time(value: Any) -> str:
    if not isinstance(value, str) or not _TIME.fullmatch(value):
        raise Refused("value")
    return value


def _room(value: Any) -> str:
    """Which rooms this may be is checked afterwards, against the visit."""
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise Refused("value")
    return value


def _fields(needed: dict[str, Check], optional: dict[str, Check] | None = None) -> Check:
    every = needed | (optional or {})

    def check(value: Any) -> dict[str, Any]:
        if not isinstance(value, dict) or not needed.keys() <= value.keys() <= every.keys():
            raise Refused("value")
        return {key: every[key](one) for key, one in value.items()}

    return check


ACTIONS: dict[str, Check] = {
    "scene": _one_of(*SCENES),
    "light": _yes_or_no,
    "level": _level,
    "off": _fields({"on": _yes_or_no}, {"at": _time, "once": _yes_or_no}),
    "wake": _fields({"on": _yes_or_no}, {"at": _time, "once": _yes_or_no, "kind": _one_of(*KINDS)}),
    "waking": _one_of("up", "later", "stop"),
    "blind": _one_of("up", "down"),
    "rest": _yes_or_no,
    "room": _fields({"id": _room, "on": _yes_or_no}),
    "help": _only_yes,
    "step": _one_of(*STEPS),
}
# what somebody who lives here may do in the view of their guests: the same, without asking themselves for help
HOST_ACTIONS = frozenset(ACTIONS) - {"help", "step"}


def check(
    what: Any, value: Any, shared: Collection[str], special: Collection[str], *, host: bool = False
) -> tuple[str, Any]:
    """The action and its value, and what this visit is allowed. `special`: which of SPECIAL their room has."""
    if not isinstance(what, str) or what not in (HOST_ACTIONS if host else ACTIONS):
        raise Refused("action")
    checked = ACTIONS[what](value)
    if what == "room" and checked["id"] not in shared:
        raise Refused("not_shared")
    if what in SPECIAL and what not in special:
        raise Refused("not_here")
    if what == "rest" and not checked and not host:
        raise Refused("value")  # guests end it by switching on their light
    return what, checked
