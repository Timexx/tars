"""What a guest can ask for: guests/actions.py, tried with everything that is not on the list of docs/guests.md."""

from __future__ import annotations

import itertools
import json
from typing import Any

import pytest

from custom_components.tars.guests.access import Refused
from custom_components.tars.guests.actions import ACTIONS, HOST_ACTIONS, check

SHARED = ["kitchen", "bath"]
SPECIAL = ["blind", "rest"]
EVERY_TIME = [f"{hour:02}:{minute:02}" for hour in range(24) for minute in range(60)]

# the values of the table in docs/guests.md
YES_NO = [True, False]
RIGHT: dict[str, list[Any]] = {
    "scene": ["bright", "cosy", "read", "night"],
    "light": YES_NO,
    "level": list(range(1, 101)),
    "off": [{"on": True}, {"on": False}, {"on": True, "at": "01:00"}, {"on": True, "at": "23:59", "once": True}],
    "wake": [{"on": True}, {"on": False}, {"on": True, "at": "08:30", "once": False, "kind": "begin"}],
    "waking": ["up", "later", "stop"],
    "blind": ["up", "down"],
    "rest": [True],
    "room": [{"id": "kitchen", "on": True}, {"id": "bath", "on": False}],
    "help": [True],
    "step": ["home", "home_done", "wifi", "done"],
}

# every kind of thing JSON can hold, and what looks almost right
THINGS: list[Any] = [None, True, False, 0, 1, -1, 2, 100, 101, 10**100, -(10**100), 1.0, 1.5, 100.0, 1e308]
THINGS += [float("nan"), float("inf"), float("-inf")]
THINGS += ["", " ", "1", "50", "true", "True", "on", "off", "null", "x" * 65, "x" * 100_000, "\x00", "kitchen "]
THINGS += ["Bright", "bright ", "bright\n", " up", "UP", "home ", "__class__", "constructor", "br\u0131ght"]
THINGS += ["08:30", "24:00", "23:60", "99:99", "8:30", "08:3", "08:30\n", "\n08:30", " 08:30", "08:30 ", "08:30:00"]
THINGS += ["08.30", "0830", "-1:30", "\uff10\uff18:\uff13\uff10", "\u0660\u0668:\u0663\u0660", "0\u096e:30"]
THINGS += [[], [True], [1], ["up"], ["bright"], [["bright"]], [{"on": True}]]
THINGS += [{}, {"on": True}, {"value": True}, {"on": {"on": True}}, {"id": "kitchen"}, {"id": "kitchen", "on": True}]


def same(value: Any) -> str:
    """Told apart by type as well: True is not 1, and 1.0 is not 1."""
    return json.dumps(value, sort_keys=True)


def ask(what: Any, value: Any, *, shared=SHARED, special=SPECIAL, host=False) -> tuple[str, Any]:
    return check(what, value, shared, special, host=host)


def refused(why: str, what: Any, value: Any, **more: Any) -> None:
    with pytest.raises(Refused) as no:
        ask(what, value, **more)
    assert no.value.why == why, (what, value)


def test_the_list_of_actions_is_the_one_of_the_docs() -> None:
    assert set(ACTIONS) == set(RIGHT)
    assert HOST_ACTIONS == set(RIGHT) - {"help", "step"}


@pytest.mark.parametrize("what", sorted(RIGHT))
def test_right_values_pass_unchanged(what: str) -> None:
    for value in RIGHT[what]:
        assert same(ask(what, value)) == same((what, value))


@pytest.mark.parametrize("what", sorted(RIGHT))
def test_everything_else_is_refused(what: str) -> None:
    right = {same(value) for value in RIGHT[what]}
    if what == "off":
        right.add(same({"on": True}))
    wrong = [thing for thing in THINGS if same(thing) not in right]
    assert len(wrong) > 60  # the table really is tried
    for thing in wrong:
        with pytest.raises(Refused):
            ask(what, thing)
            pytest.fail(f"{what} took {thing!r}")


def test_every_time_of_the_day_and_nothing_else_is_a_time() -> None:
    for at in EVERY_TIME:
        assert ask("off", {"on": True, "at": at})[1]["at"] == at
    digits = "0123456789"
    every = {"".join(four[:2]) + ":" + "".join(four[2:]) for four in itertools.product(digits, repeat=4)}
    for at in every - set(EVERY_TIME):
        refused("value", "off", {"on": True, "at": at})


FIELDS = {
    "off": {"on": YES_NO, "at": ["23:05", "08:30"], "once": YES_NO},
    "wake": {"on": YES_NO, "at": ["06:45", "08:30"], "once": YES_NO, "kind": ["bright", "begin"]},
    "room": {"id": SHARED, "on": YES_NO},
}


@pytest.mark.parametrize(("what", "field"), [(what, field) for what, fields in FIELDS.items() for field in fields])
def test_every_field_takes_only_its_own_values(what: str, field: str) -> None:
    base = {name: values[0] for name, values in FIELDS[what].items()}
    right = {same(value) for value in FIELDS[what][field]}
    for thing in THINGS:
        if same(thing) not in right:
            with pytest.raises(Refused):
                ask(what, base | {field: thing})
                pytest.fail(f"{what}.{field} took {thing!r}")


@pytest.mark.parametrize("what", FIELDS)
def test_extra_and_missing_fields_are_refused(what: str) -> None:
    base = {name: values[0] for name, values in FIELDS[what].items()}
    assert ask(what, base) == (what, base)
    for extra in ("entity", "entity_id", "room", "service", "rooms", "until", "by", "", "On", "on ", "__proto__"):
        refused("value", what, base | {extra: True})
    for needed in ("on", "id") if what == "room" else ("on",):
        refused("value", what, {name: value for name, value in base.items() if name != needed})
        refused("value", what, {name.upper() if name == needed else name: value for name, value in base.items()})


def test_the_waking_kind_is_no_field_of_switching_off() -> None:
    refused("value", "off", {"on": True, "kind": "bright"})


NO_ACTIONS = [None, True, 0, 1.5, "", "Light", "light ", "light\n", "lights", "scene/bright", "entity", "service"]
NO_ACTIONS += ["call_service", "__class__", "__init__", "get", "keys", "items", "x" * 100_000, [], ["light"], {}]
NO_ACTIONS += [{"light": True}]


@pytest.mark.parametrize("what", NO_ACTIONS, ids=lambda what: repr(what)[:30])
def test_there_are_no_other_actions(what: Any) -> None:
    for host in (False, True):
        refused("action", what, True, host=host)


def test_only_rooms_this_visit_was_given() -> None:
    for room in ("attic", "den", "cellar", "kitchen ", "Kitchen", "kitche", "kitchen,bath", "x" * 64):
        refused("not_shared", "room", {"id": room, "on": True})
        refused("not_shared", "room", {"id": room, "on": True}, host=True)
    refused("not_shared", "room", {"id": "kitchen", "on": True}, shared=[])
    for room in ("", "x" * 65):
        refused("value", "room", {"id": room, "on": True})


@pytest.mark.parametrize(("what", "value"), [("blind", "up"), ("blind", "down"), ("rest", True), ("rest", False)])
def test_blind_and_rest_only_where_there_are(what: str, value: Any) -> None:
    other = [name for name in SPECIAL if name != what]
    for host in (False, True):
        refused("not_here", what, value, special=[], host=host)
        refused("not_here", what, value, special=other, host=host)


def test_guests_do_not_end_the_rest_but_hosts_may() -> None:
    refused("value", "rest", False)
    assert ask("rest", False, host=True) == ("rest", False)


@pytest.mark.parametrize(("what", "value"), [("help", True), ("step", "done")])
def test_hosts_do_not_ask_themselves(what: str, value: Any) -> None:
    refused("action", what, value, host=True)
    assert ask(what, value) == (what, value)
