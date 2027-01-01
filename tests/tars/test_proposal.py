"""What an AI may propose, what it may not, and what becomes of it. No Home Assistant."""

from __future__ import annotations

import copy
import itertools
import json
import random
import time
import unicodedata
from pathlib import Path
from typing import Any

import pytest
from pace import SLOWER

from custom_components.tars import proposal
from custom_components.tars.const import FEATURES
from custom_components.tars.proposal import Refused, apply, clean, present, problems, read, ways, words
from custom_components.tars.settings import check

REPO = Path(__file__).resolve().parents[2]
KINDS = {
    "living_presence": "presence",
    "living_air": "air",
    "bedroom_air": "air",
    "bathroom_air": "air",
    "living_climate": "climate",
    "living_blind": "cover",
    "bedroom_blind": "cover",
    "living_tv": "media",
    "streaming_box": "media",
    "vacuum": "vacuum",
    "front_door": "contact",
    "bedroom_window": "contact",
    "wall_button": "button",
    "living_shelf_plug": "plug",
    "living_tv_plug": "plug",
    "string_lights": "plug",
    "terrace_string_lights": "plug",
    "study_printer": "plug",
}
# Hue shows its sockets as lights
HUE_SOCKETS = ("study_printer",)


def shared(file: str = "settings.json") -> dict[str, Any]:
    return json.loads((REPO / "tests" / "shared" / file).read_text(encoding="utf-8"))


def domain(device: str, kind: str) -> str:
    """Of its main entity. Only lamps and sockets have to be right."""
    return "switch" if kind == "plug" and device not in HUE_SOCKETS else "light" if kind in ("light", "plug") else kind


def home(settings: dict[str, Any]) -> dict[str, Any]:
    """What Home Assistant would have, for the devices of these settings."""
    devices = [
        {"id": each, "name": each.replace("_", " ").capitalize(),
         "kind": (kind := KINDS.get(each, "motion" if each.endswith("_motion") else "light")),
         "entities": {"main": f"{domain(each, kind)}.{each}"}}
        for each in settings["devices"]
    ]  # fmt: skip
    return {"devices": devices, "areas": []}


@pytest.fixture
def settings() -> dict[str, Any]:
    return shared()


@pytest.fixture
def inventory(settings: dict[str, Any]) -> dict[str, Any]:
    return home(settings)


def made(settings: dict[str, Any], inventory: dict[str, Any], parts: Any = proposal.PARTS, **fields: Any) -> dict:
    result = apply(settings, inventory, {"tars": 1, **fields}, parts)
    assert check(copy.deepcopy(result)) == result
    return result


def wrong(settings: dict[str, Any], inventory: dict[str, Any], **fields: Any) -> list[str]:
    found = problems(settings, inventory, {"tars": 1, **fields})
    assert found
    with pytest.raises(Refused) as refused:
        apply(settings, inventory, {"tars": 1, **fields})
    assert refused.value.problems == found
    return found


def room(settings: dict[str, Any], name: str) -> dict[str, Any]:
    return next(each for each in settings["rooms"] if each["name"] == name)


def rooms_as_they_are(settings: dict[str, Any], inventory: dict[str, Any]) -> list[dict[str, Any]]:
    return present(settings, inventory)["rooms"]


# ------------------------------------------------------------------ round trip


@pytest.mark.parametrize("file", ["settings.json", "settings_flat.json"])
def test_applying_what_is_there_changes_nothing(file: str) -> None:
    settings = shared(file)
    inventory = home(settings)
    now = present(settings, inventory)
    assert problems(settings, inventory, now) == []
    assert apply(settings, inventory, now) == settings
    assert apply(settings, inventory, read(f"Here you are:\n```json\n{json.dumps(now)}\n```")) == settings
    assert words(settings, settings, inventory, now) == ["nothing would change"]
    for part in proposal.PARTS:
        assert apply(settings, inventory, now, [part]) == settings


def test_nothing_but_the_number_changes_nothing(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    assert made(settings, inventory) == settings


def test_what_is_shown_holds_nothing_private(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    settings["huePaired"] = True
    settings["options"]["guests"] |= {"rooms": ["study"], "wifi": "Gartenhaus"}
    settings["others"] = {"automation.secret": {"do": "keep"}}
    text = json.dumps(present(settings, inventory))
    for private in ("sam", "robin", "huePaired", "others", "Gartenhaus", "backup", "automation.secret", "arrive"):
        assert private not in text.lower() if private.islower() else private not in text
    assert present(settings, inventory)["features"]["guests"] == {"on": False}
    assert present(settings, inventory)["features"]["choreo"] == {"on": False}


def test_what_cannot_be_seen_stays(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    """A device that Home Assistant has no more, a hidden one in a list, a room that was deleted."""
    settings["options"]["follow"]["lamps"] += ["gone_lamp"]
    settings["options"]["motion"]["rooms"].insert(0, "deleted_room")
    settings["devices"]["gone_lamp"] = {"room": "study", "name": "Old lamp"}
    settings["devices"]["desk_lamp"]["hidden"] = True
    inventory = home(settings)
    inventory["devices"] = [device for device in inventory["devices"] if device["id"] != "gone_lamp"]
    now = present(settings, inventory)
    assert "gone_lamp" not in json.dumps(now) and "desk_lamp" not in now["features"]["follow"]["lamps"]
    assert apply(settings, inventory, now) == settings
    result = made(settings, inventory, features={"follow": {"lamps": ["sofa_strip"]}, "motion": {"rooms": ["Kitchen"]}})
    assert result["options"]["follow"]["lamps"] == ["sofa_strip", "desk_lamp", "gone_lamp"]
    assert result["options"]["motion"]["rooms"] == ["kitchen", "deleted_room"]


# ------------------------------------------------------------------ reading a pasted answer


@pytest.mark.parametrize(
    "text",
    [
        '{"tars": 1}',
        'Sure. Use {this}:\n```json\n{"tars": 1}\n```\nAnything else {"a": 1}?',
        'I set "quiet" to {"from": "22:00"}.\n{"tars": 1}',
    ],
)
def test_reads_an_answer_with_words_around_it(text: str) -> None:
    assert read(text) == {"tars": 1}


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("nothing here", "no JSON object"),
        ('{"a": 1}', "no JSON object"),
        ('{"tars": 1} {"tars": 1}', "more than one"),
        ('{"tars": 1, "day": {"work": {}}', "incomplete or broken"),
        # a piece of a broken proposal must not pass for the whole one
        ('{"tars": 1, "rooms": [{"name": "A"},], "quiet": {"from": "22:00"}}', "incomplete or broken"),
        ('{"tars": 1, "say": "' + "a" * 200_000 + '"}', "longer than 200 kB"),
        # how deep Python reads depends on the system. Whatever it does read is still refused
        ('{"tars": 1, "say": ' + "[" * 95_000 + "]" * 95_000 + "}", "nested too deeply"),
        ('{"tars": ' + "9" * 10_000 + "}", "too long"),
        ('{"tars": 1, "say": ' + "[" * 50 + "]" * 50 + "}", "nested too deeply"),
    ],
)
def test_says_what_is_wrong_with_an_answer(text: str, problem: str) -> None:
    with pytest.raises(Refused) as refused:
        read(text)
    assert problem in refused.value.problems[0]


def test_many_braces_are_read_quickly() -> None:
    began = time.perf_counter()
    for text in ("{" * 199_000, '{"a":' * 30_000, "{ x } " * 30_000, "{\n" * 99_000, "[{" * 99_000):
        with pytest.raises(Refused):
            read(text)
    # Home Assistant does nothing else in the meantime
    assert time.perf_counter() - began < 1 * SLOWER


def test_a_few_braces_in_the_words_do_no_harm() -> None:
    assert read("{so} {to} {speak} " * 10 + '{"tars": 1}') == {"tars": 1}


def test_what_can_not_be_seen_is_dropped(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, names={"desk_lamp": "\ufeffDesk\u200b lamp\u200f\u00ad"})
    assert result["devices"]["desk_lamp"]["name"] == "Desk lamp"
    # one room can't be there twice just because of a sign nobody sees
    name = settings["rooms"][0]["name"]
    assert "is there twice" in " ".join(wrong(settings, inventory, rooms=[{"name": name}, {"name": f"{name}\u200b"}]))


UNSEEN = ["\u200d", "\u200c", "\u3164", "\u2800", "\ufe0f", "\u034f", "\U000e0101", "\ue000", "\u0301", " \u200d "]


@pytest.mark.parametrize("sign", UNSEEN, ids=ascii)
def test_a_name_nobody_can_see_is_no_name(settings: dict[str, Any], inventory: dict[str, Any], sign: str) -> None:
    rooms = rooms_as_they_are(settings, inventory)
    assert wrong(settings, inventory, rooms=[*rooms, {"name": sign}], names={"desk_lamp": sign * 3}) == [
        "rooms[9].name: has to be a name",
        "names.desk_lamp: has to be a name",
    ]
    rooms[0] = {"name": sign, "was": rooms[0]["name"]}
    assert wrong(settings, inventory, rooms=rooms) == ["rooms[0].name: has to be a name"]


@pytest.mark.parametrize("name", ["Kitchen\u200d", "Kit\u200cchen", "Kitchen\ufe0f", "K\U000e0141itchen"], ids=ascii)
def test_names_that_look_the_same_are_the_same(settings: dict[str, Any], inventory: dict[str, Any], name: str) -> None:
    rooms = rooms_as_they_are(settings, inventory)
    assert "is there twice" in wrong(settings, inventory, rooms=[*rooms, {"name": name}])[0]
    assert made(settings, inventory, features={"wake": {"room": name}})["options"]["wake"]["room"] == "kitchen"


def test_a_letter_is_the_same_however_it_is_written(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    for there, given in itertools.permutations(("NFC", "NFD")):
        room(settings, settings["rooms"][2]["name"])["name"] = unicodedata.normalize(there, "Küche")
        rooms = rooms_as_they_are(settings, inventory)
        rooms[2]["name"] = unicodedata.normalize(given, "Küche")
        assert made(settings, inventory, rooms=rooms) == settings
    # a sign nobody sees between a letter and its accent
    assert clean("Ku\u200b\u0308che") == "Küche" and proposal._fold("KU\u200d\u0308CHE") == "küche"


def test_the_joiners_stay_where_they_are_needed() -> None:
    assert (
        clean("می\u200cخواهم") == "می\u200cخواهم"
        and clean("\U0001f469\u200d\U0001f373") == "\U0001f469\u200d\U0001f373"
    )
    assert clean("\u200dA \u200d B\u200c") == "A B" and clean("A\u200b\ufe0f\tB\ue000") == "A B"
    assert clean("ab\u200dc", 3) == "ab"


def test_names_that_are_there_already_are_never_judged(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    for number, name in enumerate(["\u3164", "Kitchen\u200d", "Kitchen", "  Two   words ", "Ku\u0308che"]):
        settings["rooms"][number] |= {"name": name, "floor": "ground"}
    settings["devices"]["desk_lamp"]["name"] = "\u200d"
    settings["devices"]["arc_lamp"]["name"] = "Arc\u200d lamp\ufe0f"
    now = present(settings, inventory)
    assert problems(settings, inventory, now) == [] and apply(settings, inventory, now) == settings
    assert ways(settings, inventory, now) == {}
    # and the person can be helped out of it
    now["rooms"][0] |= {"name": "Den", "was": "\u3164"}
    assert made(settings, inventory, rooms=now["rooms"])["rooms"][0] == settings["rooms"][0] | {"name": "Den"}


def big_home() -> tuple[dict[str, Any], dict[str, Any]]:
    settings = shared()
    for number in range(len(settings["rooms"]), 20):
        settings["rooms"].append({"id": f"r{number}", "name": f"Room {number}", "icon": "mdi:sofa", "groups": []})
    return settings, home(settings)


def fastest(settings: dict[str, Any], inventory: dict[str, Any], given: dict[str, Any]) -> tuple[float, list[str]]:
    """The best of three, so that a busy computer does not count, and what was wrong."""
    took, found = [], []
    for _ in range(3):
        began = time.perf_counter()
        try:
            ways(settings, inventory, given)
        except Refused as refused:
            found = refused.problems
        took.append(time.perf_counter() - began)
    return min(took), found


def test_a_very_long_text_costs_no_more_than_a_short_one() -> None:
    settings, inventory = big_home()
    for longer in (" " * 199_000, "\u200b" * 66_000, " \u0301" * 66_000):
        given = {"tars": 1, "features": {"wake": {"on": True, "room": f"Study{' ' * 400}{longer}"[:199_000]}}}
        took, found = fastest(settings, inventory, given)
        assert took < 0.05 * SLOWER and not found
        assert apply(settings, inventory, given)["options"]["wake"]["room"] == "study"


def test_no_proposal_holds_up_home_assistant() -> None:
    settings, inventory = big_home()
    ids = {device["id"]: f"{number:08x}{'0' * 24}" for number, device in enumerate(inventory["devices"], 1)}
    settings, inventory = with_ids(settings, ids), with_ids(inventory, ids)
    names = [room["name"] for room in settings["rooms"]]
    long = "a\u0301" * 200
    for fields in (
        {"rooms": [{"name": f"r{n}", "devices": [f"{m:04x}" for m in range(400)]} for n in range(50)]},
        {"rooms": [{"name": f"{n} {long}", "was": long, "floor": long} for n in range(100)]},
        {"names": {f"{n:x}": "" for n in range(15_000)}},
        {"names": dict.fromkeys(ids.values(), long * 4)},
        {"features": {"motion": {"rooms": [name + " " * 9000 for name in names]}}},
        {str(n): 1 for n in range(17_000)},
    ):
        assert 10_000 < len(json.dumps(fields, ensure_ascii=False).encode()) < 200_000
        took, found = fastest(settings, inventory, {"tars": 1, **fields})
        assert took < 0.25 * SLOWER and not any("longer than" in each for each in found[:1])


def test_half_characters_are_dropped(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, names={"desk_lamp": "Desk \ud800lamp\u202e\n now"})
    assert result["devices"]["desk_lamp"]["name"] == "Desk lamp now"
    json.dumps(result).encode()


def test_texts_are_cut_to_their_length(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    assert made(settings, inventory, names={"desk_lamp": "a" * 200})["devices"]["desk_lamp"]["name"] == "a" * 80
    assert proposal.said({"say": "<b>b</b>" * 100}) == ("<b>b</b>" * 100)[:500]


def test_the_size_counts_for_objects_as_well(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    assert "longer than 200 kB" in wrong(settings, inventory, say="a" * 200_000)[0]


def test_it_has_to_be_an_object(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    for given in (None, [], "tars", 1):
        assert problems(settings, inventory, given) == ["the proposal has to be one JSON object"]
    assert problems(settings, inventory, {}) == ["tars: has to be 1"]
    for number in (2, True, 1.0, "1"):
        assert problems(settings, inventory, {"tars": number}) == ["tars: has to be 1"]


# ------------------------------------------------------------------ what is never taken


@pytest.mark.parametrize(
    "field",
    ["others", "huePaired", "backup", "start_page", "startPage", "people", "messages", "guests", "camera", "cameras"],
)
def test_refuses_in_words(settings: dict[str, Any], inventory: dict[str, Any], field: str) -> None:
    found = wrong(settings, inventory, **{field: {}})
    assert len(found) == 1 and found[0].startswith(f"{field}: is refused: ")


@pytest.mark.parametrize(
    ("feature", "option"),
    [
        ("guests", "rooms"), ("guests", "shared"), ("guests", "open"), ("guests", "wifi"),
        ("choreo", "moments"),
    ],
)  # fmt: skip
def test_only_a_wish_for_what_the_person_sets_up(
    settings: dict[str, Any], inventory: dict[str, Any], feature: str, option: str
) -> None:
    found = wrong(settings, inventory, features={feature: {"on": True, option: []}})
    assert found == [f'features.{feature}.{option}: the person sets this up in TARS, only "on" can be proposed']


def test_a_wish_for_guests_brings_their_mode(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, features={"guests": {"on": True}, "choreo": {"on": True}})
    assert result["features"]["guests"] and result["features"]["choreo"] and result["house"]["modes"]["guests"]
    assert result["options"]["guests"] == settings["options"]["guests"]
    assert result["options"]["choreo"] == settings["options"]["choreo"]


@pytest.mark.parametrize(
    ("fields", "where"),
    [
        ({"extra": 1}, "extra: there is no such field"),
        ({"language": "de"}, "language: there is no such field"),
        ({"rooms": [{"name": "Kitchen", "icon": "mdi:cat"}]}, "rooms[0].icon: there is no such field"),
        ({"day": {"skip": []}}, "day.skip: there is no such field"),
        ({"day": {"work": {"noon": "12:00"}}}, "day.work.noon: there is no such field"),
        ({"modes": {"night": True}}, "modes.night: there is no such field"),
        ({"quiet": {"off": True}}, "quiet.off: there is no such field"),
        ({"features": {"alarm": {"on": True}}}, "features.alarm: there is no such field"),
        ({"features": {"motion": {"seconds": 1}}}, "features.motion.seconds: there is no such option"),
    ],
)
def test_unknown_fields_are_problems(
    settings: dict[str, Any], inventory: dict[str, Any], fields: dict[str, Any], where: str
) -> None:
    assert any(found.startswith(where) for found in wrong(settings, inventory, **fields))


@pytest.mark.parametrize(
    ("fields", "where"),
    [
        ({"rooms": [{"name": "Kitchen", "devices": ["abc"]}]}, 'rooms[0].devices[0]: there is no device "abc"'),
        ({"names": {"abc": "Lamp"}}, 'names: there is no device "abc"'),
        ({"lamps": {"abc": True}}, 'lamps: there is no device "abc"'),
        ({"hidden": ["abc"]}, 'hidden[0]: there is no device "abc"'),
        ({"hidden": [1]}, 'hidden[0]: there is no device "1"'),
        ({"features": {"follow": {"lamps": ["sofa_strip", "abc"]}}}, 'features.follow.lamps[1]: there is no device "abc"'),
        ({"features": {"timer": {"devices": ["abc"]}}}, 'features.timer.devices[0]: there is no device "abc"'),
        ({"features": {"wake": {"room": "Cellar"}}}, 'features.wake.room: there is no room "Cellar"'),
        ({"features": {"climate": {"rooms": ["Cellar"]}}}, 'features.climate.rooms[0]: there is no room "Cellar"'),
        ({"rooms": [{"name": "Cellar", "floor": "Basement"}]}, 'rooms[0].floor: there is no one floor "Basement"'),
        ({"rooms": [{"name": "Cellar", "kind": "cellar"}]}, 'rooms[0].kind: there is no kind "cellar"'),
        ({"day": {"free_days": ["sonntag"]}}, 'day.free_days[0]: there is no day "sonntag"'),
    ],
)  # fmt: skip
def test_unknown_things_are_problems(
    settings: dict[str, Any], inventory: dict[str, Any], fields: dict[str, Any], where: str
) -> None:
    assert any(found.startswith(where) for found in wrong(settings, inventory, **fields))


@pytest.mark.parametrize(
    "fields",
    [
        {"rooms": {}}, {"rooms": ["Kitchen"]}, {"rooms": [{}]}, {"rooms": [{"name": " "}]}, {"names": []},
        {"names": {"desk_lamp": ""}}, {"names": {"desk_lamp": 1}}, {"lamps": []},
        {"lamps": {"terrace_string_lights": 1}}, {"lamps": {"desk_lamp": True}}, {"hidden": "desk_lamp"},
        {"hidden": ["desk_lamp", "desk_lamp"]}, {"day": []}, {"day": {"work": {"waking": 390}}},
        {"day": {"work": {"waking": "25:00"}}}, {"day": {"work": {"waking": "6"}}}, {"day": {"free_days": "sun"}},
        {"day": {"free_days": ["sun", "sun"]}}, {"modes": {"party": "on"}}, {"quiet": {"from": "22.00"}},
        {"features": []}, {"features": {"motion": True}}, {"features": {"motion": {"on": "yes"}}},
        {"features": {"motion": {"minutes": 0}}}, {"features": {"motion": {"minutes": 2.5}}},
        {"features": {"motion": {"minutes": True}}}, {"features": {"evening": {"when": "noon"}}},
        {"features": {"guard": {"robot": 1}}}, {"features": {"climate": {"from": 70}}},
        {"features": {"motion": {"rooms": ["Kitchen", "Kitchen"]}}}, {"say": 1},
    ],
)  # fmt: skip
def test_wrong_values_are_problems(settings: dict[str, Any], inventory: dict[str, Any], fields: dict[str, Any]) -> None:
    wrong(settings, inventory, **fields)


@pytest.mark.parametrize(
    ("feature", "option", "device", "why"),
    [
        ("follow", "lamps", "kitchen_motion", "is not a lamp"),
        ("evening", "turn_on", "new_bulb", "is in no room"),
        ("timer", "devices", "terrace_string_lights", "is not a socket without a lamp"),
        ("timer", "devices", "desk_lamp", "is not a socket without a lamp"),
        ("guard", "sensors", "desk_lamp", "is not a motion"),
    ],
)
def test_a_feature_only_gets_what_fits(
    settings: dict[str, Any], inventory: dict[str, Any], feature: str, option: str, device: str, why: str
) -> None:
    found = wrong(settings, inventory, features={feature: {option: [device]}})
    assert len(found) == 1 and why in found[0]


def test_a_feature_does_not_get_what_gets_hidden(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    found = wrong(settings, inventory, hidden=["desk_lamp"], features={"follow": {"lamps": ["desk_lamp"]}})
    assert found == ['features.follow.lamps[0]: "desk_lamp" is hidden']


def test_names_that_fit_twice(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    rooms = rooms_as_they_are(settings, inventory)
    assert "there twice" in wrong(settings, inventory, rooms=[*rooms, {"name": "kitchen"}])[0]
    assert "two rooms are called" in wrong(settings, inventory, rooms=[{"name": "Attic"}, {"name": "attic"}])[0]
    # two that the person has named alike, on one floor
    room(settings, "Study")["name"] = "Bathroom"
    for fields in ({"rooms": [{"name": "Bathroom"}]}, {"features": {"wake": {"room": "Bathroom"}}}):
        assert "two rooms are called" in wrong(settings, inventory, **fields)[0]


def test_the_floor_tells_two_rooms_apart(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    room(settings, "Hallway")["name"] = "Bathroom"
    now = present(settings, inventory)
    assert apply(settings, inventory, now) == settings
    assert "Bathroom" not in now["features"]["motion"]["rooms"]


def test_all_problems_are_told_at_once(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    found = wrong(
        settings,
        inventory,
        backup=False,
        rooms=[{"name": "Kitchen", "devices": ["abc", "sofa_strip"]}, {"name": "Study", "devices": ["sofa_strip"]}],
        names={"xyz": "Lamp"},
        day={"work": {"waking": "99:00"}},
        quiet={"to": "soon"},
        features={"motion": {"minutes": 999}, "guests": {"wifi": "x"}},
    )
    assert [each.partition(":")[0] for each in found] == [
        "backup", "rooms[0].devices[0]", "rooms[1].devices[0]", "names", "day.work.waking", "quiet.to",
        "features.motion.minutes", "features.guests.wifi",
    ]  # fmt: skip


def test_everything_wrong_with_a_room_is_told_at_once(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    rooms = rooms_as_they_are(settings, inventory)
    bad = {"was": "Nowhere", "floor": "Attic", "kind": "cave", "devices": ["nope", "desk_lamp"], "icon": "x"}
    for name in ({}, {"name": "\u200d"}, {"name": 5}):
        found = wrong(settings, inventory, rooms=[*rooms, bad | name])
        assert [each.partition(":")[0] for each in found] == [
            "rooms[9].icon", "rooms[9].name", "rooms[9].floor", "rooms[9].kind", "rooms[9].was",
            "rooms[9].devices[0]", "rooms[9].devices[1]",
        ]  # fmt: skip
    # a name that is taken is told together with the rest
    found = wrong(settings, inventory, rooms=[*rooms, bad | {"name": "Den"}, {"name": "Den", "devices": ["no"]}])
    assert found[-2:] == [
        'rooms[10].name: two rooms are called "Den", give each its own name',
        'rooms[10].devices[0]: there is no device "no", use the ids of the devices',
    ]
    twice = wrong(settings, inventory, rooms=[*rooms, {"name": "Kitchen", "kind": "cave", "devices": ["no"]}])
    assert [each.partition(":")[0] for each in twice] == ["rooms[9].kind", "rooms[9].name", "rooms[9].devices[0]"]


@pytest.mark.parametrize(
    "rooms",
    [
        [{"name": "Den", "was": "Nowhere", "devices": ["new_bulb"]}],
        [{"name": "Den", "was": "Nowhere"}],
        [{"name": "Den", "floor": "Cellar", "devices": ["new_bulb"]}],
        [{"name": "Den", "devices": ["new_bulp"]}],
        [{"name": "Den", "devices": "new_bulb"}],
        ["Den"],
        {"Den": ["new_bulb"]},
        [{"name": "Den", "devices": ["new_bulb"]}] * 101,
    ],
)
def test_what_only_follows_is_no_second_problem(
    settings: dict[str, Any], inventory: dict[str, Any], rooms: Any
) -> None:
    features = {"motion": {"rooms": ["Den"]}, "follow": {"lamps": ["new_bulb"]}}
    assert len(wrong(settings, inventory, rooms=rooms, features=features)) == 1
    # what has nothing to do with it is told all the same
    features["guard"] = {"calm": 0}
    assert len(wrong(settings, inventory, rooms=rooms, features=features)) == 2


def test_a_name_two_rooms_want_is_told_once(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    rooms = [{"name": "Den", "was": "Kitchen"}, {"name": "Den", "was": "Study"}]
    found = wrong(settings, inventory, rooms=rooms, features={"wake": {"room": "Den"}})
    assert found == ['rooms: 2 rooms are called "den", give each its own name']


# ------------------------------------------------------------------ rooms and devices


def test_a_room_that_keeps_its_name_keeps_everything(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    rooms = rooms_as_they_are(settings, inventory)
    rooms[0] = {"name": "living ROOM", "kind": "living", "devices": rooms[0]["devices"]}
    result = made(settings, inventory, rooms=rooms)
    assert result == settings


def test_a_room_can_become_another_kind(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    rooms = rooms_as_they_are(settings, inventory)
    first, *others = copy.deepcopy(settings["rooms"])
    rooms[0]["kind"] = "bedroom"
    result = made(settings, inventory, rooms=rooms)
    assert result["rooms"] == [first | {"icon": "mdi:bed"}, *others]
    assert words(settings, result, inventory, {}) == ["another kind of room: Living room"]

    # an icon of its own stays as long as it is that kind of room, and an AI is told what it is
    settings["rooms"][0]["icon"] = "mdi:bed-king-outline"
    assert present(settings, inventory)["rooms"][0]["kind"] == "bedroom"
    assert made(settings, inventory, rooms=rooms) == settings


def test_devices_move_and_leave_their_groups(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, rooms=[
        {"name": "Living room", "devices": ["sofa_strip", "reading_lamp"]},
        {"name": "Study", "devices": ["arc_lamp", "new_bulb"]},
        {"name": "Kitchen"},
    ])  # fmt: skip
    assert room(result, "Living room")["groups"][0]["devices"] == ["sofa_strip", "reading_lamp"]
    assert result["devices"]["arc_lamp"] == {"room": "study"} == result["devices"]["new_bulb"]
    # in no room any more
    assert result["devices"]["tv_strip"] == {} == result["devices"]["desk_lamp"]
    # a room that says nothing about its devices keeps them
    assert result["devices"]["kitchen_counter"] == {"room": "kitchen"}
    assert result["devices"]["terrace_string_lights"] == {"lamp": True}


def test_new_rooms(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    rooms = rooms_as_they_are(settings, inventory) + [
        {"name": "Küche 2", "kind": "kitchen", "floor": "Upper floor"},
        {"name": "Kitchen!", "kind": "outside"},
        {"name": "Nook"},
    ]
    result = made(settings, inventory, rooms=rooms)
    assert result["rooms"][-3:] == [
        {"id": "ku_che_2", "name": "Küche 2", "icon": "mdi:pot-steam-outline", "floor": "upper", "groups": []},
        {"id": "kitchen_2", "name": "Kitchen!", "icon": "mdi:flower-outline", "groups": []},
        {"id": "nook", "name": "Nook", "icon": "mdi:home-outline", "floor": "outside", "groups": []},
    ]


def test_a_new_room_never_takes_over_what_was_left_behind(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    settings["options"]["guests"]["rooms"] = ["office"]
    result = made(settings, inventory, rooms=rooms_as_they_are(settings, inventory) + [{"name": "Office"}])
    assert result["rooms"][-1]["id"] == "office_2"


def test_a_room_that_goes_leaves_the_options(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    settings["options"]["guests"] |= {"rooms": ["bedroom", "study"], "shared": ["bedroom", "kitchen"]}
    settings["options"]["guests"]["open"] = {"bedroom": ["kitchen"], "study": ["bedroom", "landing"]}
    keep = [each for each in rooms_as_they_are(settings, inventory) if each["name"] not in ("Bedroom", "Living room")]
    result = made(settings, inventory, rooms=keep)
    options = result["options"]
    assert options["motion"]["rooms"] == ["kitchen", "hallway", "bathroom", "landing"]
    assert options["climate"]["rooms"] == ["bathroom"]
    assert "room" not in options["wake"]
    assert options["guests"] == {"rooms": ["study"], "shared": ["kitchen"], "open": {"study": ["landing"]}, "wifi": ""}
    # what the person has composed stays
    assert options["choreo"] == settings["options"]["choreo"]
    assert result["devices"]["bedside_left"] == {}


def test_what_home_assistant_has_no_more_stays_with_its_room(
    settings: dict[str, Any], inventory: dict[str, Any]
) -> None:
    inventory["devices"] = [device for device in inventory["devices"] if device["id"] not in ("desk_lamp", "arc_lamp")]
    result = made(settings, inventory, rooms=[{"name": "Study", "devices": []}])
    assert result["devices"]["desk_lamp"] == {"room": "study"}
    assert result["devices"]["arc_lamp"] == {}


def test_names_lamps_and_hidden(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    settings["devices"]["new_bulb"] = {"hidden": True}
    result = made(
        settings, inventory, names={"desk_lamp": "Green lamp"}, lamps={"terrace_string_lights": False},
        hidden=["wall_button"],
    )  # fmt: skip
    assert result["devices"]["desk_lamp"] == {"room": "study", "name": "Green lamp"}
    assert result["devices"]["terrace_string_lights"] == {"room": "terrace", "lamp": False}
    assert result["devices"]["wall_button"] == {"hidden": True}
    assert result["devices"]["new_bulb"] == {}


def test_a_socket_of_hue_is_a_lamp_until_somebody_says_no(
    settings: dict[str, Any], inventory: dict[str, Any]
) -> None:
    assert settings["devices"]["study_printer"] == {"room": "study", "lamp": False}
    wish = {"features": {"timer": {"devices": ["study_printer"]}}}
    assert made(settings, inventory, **wish)["options"]["timer"]["devices"] == ["study_printer"]
    assert wrong(settings, inventory, features={"follow": {"lamps": ["study_printer"]}})
    # nobody has said anything yet, as in every home that was set up before TARS knew sockets of Hue
    del settings["devices"]["study_printer"]["lamp"]
    assert present(settings, inventory)["lamps"]["study_printer"] is True
    assert wrong(settings, inventory, **wish)
    assert made(settings, inventory, features={"follow": {"lamps": ["study_printer"]}})
    changes = {"tars": 1, "lamps": {"study_printer": False}, **wish}
    after = apply(settings, inventory, changes)
    assert after["devices"]["study_printer"] == {"room": "study", "lamp": False}
    assert "sockets that count as no lamp: Study printer" in words(settings, after, inventory, changes)


# ------------------------------------------------------------------ the day


def test_times_of_the_day(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, day={"work": {"waking": "06:30", "night": "00:30"}})
    plan = result["house"]["plan"]
    assert (plan["work"]["waking"], plan["work"]["night"]) == (390, 1470)
    # days off go along as long as they have no times of their own
    assert plan["free"] == plan["work"] and not result["house"]["freeOwn"]
    assert present(result, inventory)["day"]["work"]["night"] == "00:30"


def test_days_off_of_their_own(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, day={"free": {"active": "09:00", "day": "09:30"}, "free_days": ["sun", "fri"]})
    house = result["house"]
    assert house["freeOwn"] and house["plan"]["free"]["active"] == 540 and house["plan"]["work"]["active"] == 420
    assert house["freeDays"] == [4, 6]
    # the time that is left out stands between its neighbours, and stays left out
    assert house["skip"]["free"] == ["waking"] and 330 <= house["plan"]["free"]["waking"] <= 540
    later = made(result, inventory, day={"free": {"early": "08:00"}})["house"]
    assert later["plan"]["free"]["early"] == later["plan"]["free"]["waking"] == 480


def test_a_time_that_was_left_out_comes_back(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    house = made(settings, inventory, day={"free": {"waking": "06:45"}})["house"]
    assert house["skip"]["free"] == [] and house["plan"]["free"]["waking"] == 405 and house["freeOwn"]


def test_times_stay_in_order(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    found = wrong(settings, inventory, day={"free": {"active": "05:00"}, "work": {"evening": "08:00"}})
    assert any(each.startswith("day.work: evening (08:00) is before day (08:30)") for each in found)
    assert any(each.startswith("day.free: active (05:00) is before early (05:30)") for each in found)


def test_modes_and_quiet_hours(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, modes={"party": True, "holiday": False}, quiet={"from": "23:00"})
    assert result["house"]["modes"] == {"holiday": False, "away": True, "guests": False, "party": True}
    assert result["messages"] == {"people": settings["messages"]["people"], "quiet": {"from": 1380, "to": 390}}


# ------------------------------------------------------------------ features


def test_every_option(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, features={
        "motion": {"on": False, "rooms": ["Kitchen"], "minutes": 9, "without": ["kitchen_counter"], "dark": []},
        "evening": {"on": True, "turn_on": ["desk_lamp"], "turn_off": ["desk_lamp", "arc_lamp"], "when": "evening"},
        "follow": {"on": True, "lamps": []},
        "wake": {"room": "Study", "lamps": ["desk_lamp"]},
        "timer": {"devices": ["living_tv"]},
        "climate": {"rooms": ["Study"], "from": 35, "to": 65},
        "simulation": {"on": True, "lamps": ["desk_lamp"]},
        "guard": {"on": True, "sensors": ["front_door"], "robot": False, "calm": 20},
    })  # fmt: skip
    assert result["features"] | {"choreo": False, "guests": False} == result["features"]
    assert not result["features"]["motion"] and result["features"]["guard"]
    assert result["options"] | {"choreo": 0, "guests": 0, "camera": 0} == {
        "motion": {"rooms": ["kitchen"], "minutes": 9, "without": ["kitchen_counter"], "dark": []},
        "evening": {"on": ["desk_lamp"], "off": ["desk_lamp", "arc_lamp"], "when": "evening"},
        "follow": {"lamps": []},
        "wake": {"room": "study", "lamps": ["desk_lamp"]},
        "timer": {"devices": ["living_tv"]},
        "climate": {"rooms": ["study"], "from": 35, "to": 65},
        "simulation": {"lamps": ["desk_lamp"]},
        "guard": {"sensors": ["front_door"], "robot": False, "calm": 20},
        "choreo": 0,
        "guests": 0,
        "camera": 0,
    }


def test_a_feature_may_speak_of_what_the_proposal_brings(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, **NEW)
    assert result["options"]["motion"]["rooms"] == ["living_room", "office"]
    assert result["options"]["follow"]["lamps"] == ["new_bulb"]


NEW: dict[str, Any] = {
    "rooms": [{"name": "Living room", "devices": []}, {"name": "Office", "devices": ["new_bulb"]}],
    "day": {"work": {"waking": "06:30"}},
    "features": {
        "motion": {"rooms": ["Living room", "Office"], "minutes": 8},
        "follow": {"on": True, "lamps": ["new_bulb"]},
        "climate": {"rooms": ["Office"]},
    },
}


def test_each_part_can_be_left_out(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    only_features = made(settings, inventory, ["features"], **NEW)
    assert only_features["rooms"] == settings["rooms"] and only_features["devices"] == settings["devices"]
    assert only_features["house"] == settings["house"]
    options = only_features["options"]
    # What only the rooms would have brought is left out with them, and a list is never emptied that way. The other
    # rooms were only missing in it because they go away, and now they stay.
    assert options["motion"] == settings["options"]["motion"] | {"minutes": 8}
    assert options["follow"] == settings["options"]["follow"] and only_features["features"]["follow"]
    assert options["climate"] == settings["options"]["climate"]

    only_day = made(settings, inventory, ["day"], **NEW)
    assert only_day["house"]["plan"]["work"]["waking"] == 390
    assert only_day | {"house": settings["house"]} == settings

    only_rooms = made(settings, inventory, ["rooms"], **NEW)
    assert [each["name"] for each in only_rooms["rooms"]] == ["Living room", "Office"]
    assert only_rooms["features"] == settings["features"] and only_rooms["house"] == settings["house"]


def test_a_name_means_the_same_room_without_the_rooms(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    def named(new: dict[str, str]) -> list[dict[str, Any]]:
        rooms = rooms_as_they_are(settings, inventory)
        return [
            each | ({"name": new[each["name"]], "was": each["name"]} if each["name"] in new else {}) for each in rooms
        ]

    settings["options"]["motion"]["rooms"] = ["hallway", "kitchen"]
    # a renamed room is the same room, and keeps its old name
    given = {"rooms": named({"Hallway": "Entrance"}), "features": {"motion": {"rooms": ["Entrance", "Kitchen"]}}}
    assert made(settings, inventory, ["features"], **given) == settings
    given["features"]["motion"]["rooms"] = ["Entrance", "Study"]
    assert made(settings, inventory, ["features"], **given)["options"]["motion"]["rooms"] == ["hallway", "study"]
    # two that swap their names, and one that takes the name another one gives up
    for new in ({"Bedroom": "Study", "Study": "Bedroom"}, {"Bedroom": "Guest room", "Study": "Bedroom"}):
        given = {"rooms": named(new), "features": {"climate": {"rooms": ["Bedroom"]}, "wake": {"room": "Bedroom"}}}
        for parts in (["features"], ["day", "features"], proposal.PARTS):
            options = made(settings, inventory, parts, **given)["options"]
            assert options["climate"]["rooms"] == ["study"] and options["wake"]["room"] == "study"


def test_what_would_go_away_stays_in_the_options(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    """Whatever could not be named, because it is gone in the whole result, was not meant to be taken out."""
    old = settings["options"]
    given = {
        "rooms": [each for each in rooms_as_they_are(settings, inventory) if each["name"] not in ("Hallway", "Bedroom")]
        + [{"name": "Den", "devices": []}],
        "hidden": ["desk_lamp"],
        "features": {
            "motion": {"rooms": ["Living room", "Den"], "minutes": 9},
            "climate": {"rooms": ["Den"]},
            "wake": {"room": "Den", "lamps": []},
            "follow": {"lamps": ["sofa_strip"]},
        },
    }
    whole = made(settings, inventory, **given)["options"]
    assert whole["motion"]["rooms"] == ["living_room", "den"] and whole["wake"] == {"room": "den", "lamps": []}
    part = made(settings, inventory, ["features"], **given)["options"]
    assert part["motion"] == old["motion"] | {"rooms": ["living_room", "hallway"], "minutes": 9}
    # only a new room was wanted: nothing of it is there, so nothing changes
    assert part["climate"] == old["climate"]
    assert part["wake"]["room"] == "bedroom" and part["wake"]["lamps"] == old["wake"]["lamps"]
    assert part["follow"]["lamps"] == ["sofa_strip", "hallway_ceiling", "bedside_left", "bedside_right",
                                       "bedroom_ceiling", "desk_lamp"]  # fmt: skip


def test_the_order_of_a_list_says_nothing(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    features = present(settings, inventory)["features"]
    features["motion"]["rooms"].reverse()
    features["follow"]["lamps"].reverse()
    assert made(settings, inventory, features=features) == settings


def test_the_ways_a_person_has(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    def keys(**fields: Any) -> list[tuple[str, ...]]:
        given = {"tars": 1, **fields}
        found = ways(settings, inventory, given)
        assert all(found[parts] == apply(settings, inventory, given, parts) for parts in found)
        return list(found)

    assert keys(**NEW) == [
        ("rooms", "day", "features"), ("rooms", "day"), ("rooms", "features"), ("day", "features"),
        ("rooms",), ("day",), ("features",),
    ]  # fmt: skip
    assert keys(quiet={"from": "23:00"}) == [("day",)]
    # what changes nothing is no choice
    now = present(settings, inventory)
    assert keys() == [] and keys(**{key: now[key] for key in now if key != "tars"}) == []
    assert keys(rooms=now["rooms"], names={"desk_lamp": "Green lamp"}, day=now["day"]) == [("rooms",)]
    # a room that goes takes its place in the options with it, so naming only the others adds nothing
    fields = {
        "rooms": [each for each in now["rooms"] if each["name"] != "Bathroom"],
        "features": {"climate": {"rooms": ["Living room", "Bedroom"]}},
    }
    assert keys(**fields) == [("rooms",)]
    with pytest.raises(Refused) as refused:
        ways(settings, inventory, {"tars": 1, "names": {"abc": "x"}, "backup": True})
    assert refused.value.problems == problems(settings, inventory, {"tars": 1, "names": {"abc": "x"}, "backup": True})


def some_home(r: random.Random) -> dict[str, Any]:
    settings = shared()
    ids = [each["id"] for each in settings["rooms"]]
    for feature in settings["features"]:
        settings["features"][feature] = r.random() < 0.5
    settings["options"]["guests"] |= {"rooms": r.sample(ids, 2), "shared": r.sample(ids, 2)}
    settings["options"]["motion"]["rooms"] = [*r.sample(ids, r.randint(0, 5)), "deleted_room"]
    settings["options"]["climate"]["rooms"] = r.sample(ids, r.randint(0, 4))
    if r.random() < 0.3:
        del settings["options"]["wake"]["room"]
    for placed in settings["devices"].values():
        if r.random() < 0.08:
            placed["hidden"] = True
    return settings


PLUGS = [each for each in shared()["devices"] if KINDS.get(each) == "plug"]


def some_proposal(r: random.Random, settings: dict[str, Any], inventory: dict[str, Any]) -> dict[str, Any]:
    now = present(settings, inventory)
    given: dict[str, Any] = {"tars": 1}
    if r.random() < 0.8:
        rooms = r.sample(now["rooms"], r.randint(4, len(now["rooms"])))
        # new names, and those that others give up
        renamed = r.sample(rooms, r.randint(0, 4))
        free = [each["name"] for each in renamed] + ["Den", "Nook", "KITCHEN"]
        for each in renamed:
            each["was"], each["name"] = each["name"], free.pop(r.randrange(len(free)))
        for each in rooms:
            if r.random() < 0.3:
                del each["devices"]
            elif each["devices"] and r.random() < 0.3:
                each["devices"].pop()
        given["rooms"] = rooms + [{"name": name, "devices": []} for name in ("Loft", "Porch") if r.random() < 0.4]
    names = [each["name"] for each in given.get("rooms", now["rooms"])]
    if r.random() < 0.3:
        given["hidden"] = r.sample([device["id"] for device in inventory["devices"]], 3)
    if r.random() < 0.3:
        given["lamps"] = {r.choice(PLUGS): r.random() < 0.5}
    if r.random() < 0.5:
        given["day"] = {r.choice(["work", "free"]): {"waking": "06:45"}, "free_days": r.sample(proposal.DAYS, 2)}
        given["quiet"] = {"from": "23:00"}
        given["modes"] = {r.choice(["guests", "party"]): r.random() < 0.5}
    features = given["features"] = {"guests": {"on": r.random() < 0.5}}
    for feature, option in (("motion", "rooms"), ("motion", "dark"), ("climate", "rooms")):
        if r.random() < 0.6:
            features.setdefault(feature, {})[option] = r.sample(names, r.randint(0, min(4, len(names))))
    if r.random() < 0.5:
        features["wake"] = {"room": r.choice(names)}
    lamps = ["sofa_strip", "desk_lamp", "bedside_left", "kitchen_counter", *PLUGS]
    if r.random() < 0.5:
        features["follow"] = {"lamps": r.sample(lamps, 2)}
    return given


def test_whatever_is_left_out_stays_and_nothing_else_is_meant() -> None:
    r, fit = random.Random(5), 0
    while fit < 200:
        settings = some_home(r)
        inventory = home(settings)
        given = some_proposal(r, settings, inventory)
        try:
            whole = apply(settings, inventory, given)
        except Refused:
            continue
        fit += 1
        choices = [each for many in (1, 2, 3) for each in itertools.combinations(proposal.PARTS, many)]
        results = {parts: apply(settings, inventory, given, parts) for parts in choices}
        for parts, result in results.items():
            if "rooms" not in parts:
                assert (result["rooms"], result["devices"]) == (settings["rooms"], settings["devices"])
            if "day" not in parts:
                assert result["house"] | {"modes": 0} == settings["house"] | {"modes": 0}
                assert result["messages"] == settings["messages"]
            if "features" not in parts:
                assert result["features"] == settings["features"]
            stays_after = {each["id"] for each in whole["rooms"]}
            for feature, option in (("motion", "rooms"), ("motion", "dark"), ("climate", "rooms"), ("follow", "lamps")):
                old, all_of_it, now = (set(each["options"][feature][option]) for each in (settings, whole, result))
                assert now <= old | all_of_it and old & all_of_it <= now
                # without the rooms nothing leaves an option just because it goes away
                if "rooms" not in parts and option != "lamps":
                    assert old - stays_after <= now
            old, all_of_it, now = (each["options"]["wake"].get("room") for each in (settings, whole, result))
            assert now in (old, all_of_it) or (now is None and "rooms" in parts and old not in stays_after)
        found = ways(settings, inventory, given)
        assert all(found[parts] == results[parts] for parts in found)
        if not found:
            assert whole == settings
            continue
        first = next(iter(found))
        assert found[first] == whole and set(found) == {parts for parts in choices if set(parts) <= set(first)}
        # none of them could be left out
        assert all(results.get(tuple(x for x in first if x != part), settings) != whole for part in first)


def test_a_proposal_is_checked_as_a_whole_even_in_part(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    with pytest.raises(Refused):
        apply(settings, inventory, {"tars": 1, "names": {"abc": "x"}, "quiet": {"from": "23:00"}}, ["day"])


def test_what_would_change_in_words(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    changes = {"tars": 1, **NEW, "modes": {"party": True}, "quiet": {"from": "23:00"}, "lamps": {}}
    said = words(settings, apply(settings, inventory, changes), inventory, changes)
    assert "new rooms: Office" in said
    assert any(each.startswith("rooms that go away: Dining area, Kitchen") for each in said)
    assert "times on workdays: waking 06:30" in said
    assert "mode party can be chosen" in said
    assert "quiet hours 23:00 to 06:30" in said
    assert "follow switched on" in said
    # which rooms, and not only that something is different
    assert any(each.startswith("motion: minutes is now ") for each in said)
    assert any(
        each.startswith("motion: added in rooms: ") or each.startswith("motion: taken out in rooms: ") for each in said
    )
    assert not any("guests" in each or "sam" in each.lower() for each in said)


def test_the_words_name_what_they_mean(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    lamp = next(
        d["id"] for d in inventory["devices"] if d["kind"] == "light" and settings["devices"][d["id"]].get("room")
    )
    assert not settings["features"]["evening"] or settings["features"].update(evening=False) is None
    settings["options"]["evening"] |= {"on": [lamp], "off": []}
    changes = {"tars": 1, "names": {lamp: "Beacon"}, "features": {"evening": {"on": True}}}
    said = words(settings, apply(settings, inventory, changes), inventory, changes)
    assert "devices with another name: Beacon" in said
    # what was chosen before begins to work now, so it is said as well
    assert "evening works with turn_on: Beacon" in said and "evening works with turn_off: none" in said


def test_other_lamps_for_the_evening_leave_alone_what_an_ai_does_not_know(
    settings: dict[str, Any], inventory: dict[str, Any]
) -> None:
    own = {"level": 40, "until": {"work": 1380, "free": 1440}, "morning": {"from": 360, "until": "light", "lamps": ["desk_lamp"]}}
    settings["options"]["evening"] = {"on": ["desk_lamp", "arc_lamp"], "off": ["desk_lamp"], "when": "dark"} | own
    settings["house"]["dusk"] = True
    result = made(settings, inventory, features={"evening": {"turn_on": ["arc_lamp"], "when": "evening"}})
    # a lamp of the morning that is none of the evening any more is not asked, until it is one again
    assert result["options"]["evening"] == {"on": ["arc_lamp"], "off": ["desk_lamp"], "when": "evening"} | own
    assert result["house"]["dusk"] is True


def test_a_renamed_room_keeps_everything(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    rooms = [{"name": room["name"]} for room in settings["rooms"]]
    first, second = settings["rooms"][0], settings["rooms"][1]
    result = made(settings, inventory, rooms=[{"name": "Den", "was": first["name"]}, *rooms[1:]])
    # only its name is another one: the same id, so everything that hangs on it stays
    assert result == settings | {"rooms": [first | {"name": "Den"}, *settings["rooms"][1:]]}
    changes = {"tars": 1, "rooms": [{"name": "Den", "was": first["name"]}, *rooms[1:]]}
    assert words(settings, result, inventory, changes) == [f"renamed: {first['name']} is now Den"]
    # a feature speaks of it by its new name
    named = made(settings, inventory, **changes | {"features": {"climate": {"rooms": ["Den"]}}} | {"tars": 1})
    assert first["id"] in named["options"]["climate"]["rooms"]

    def why(*given: dict[str, Any]) -> str:
        return " ".join(wrong(settings, inventory, rooms=[*given]))

    assert "there is no room" in why({"name": "Den", "was": "Nowhere"}, *rooms[1:])
    assert "is there twice" in why({"name": "Den", "was": first["name"]}, *rooms)
    assert "2 rooms are called" in why({"name": second["name"], "was": first["name"]}, *rooms[1:])
    assert "has to be a name" in why({"name": "Den", "was": 5}, *rooms[1:])


def test_whoever_says_which_room_it_was_gets_exactly_the_new_name(
    settings: dict[str, Any], inventory: dict[str, Any]
) -> None:
    rooms = rooms_as_they_are(settings, inventory)
    rooms[2] |= {"name": "KITCHEN", "was": "kitchen"}
    result = made(settings, inventory, rooms=rooms)
    assert result["rooms"][2] == settings["rooms"][2] | {"name": "KITCHEN"}
    assert words(settings, result, inventory, {"tars": 1, "rooms": rooms}) == ["renamed: Kitchen is now KITCHEN"]
    # without it the name only says which room is meant
    del rooms[2]["was"]
    assert made(settings, inventory, rooms=rooms) == settings


# ------------------------------------------------------------------ short ids


def with_ids(value: Any, ids: dict[str, str]) -> Any:
    return json.loads(json.dumps(proposal.shorten(value, ids)))


def test_the_beginning_of_an_id_is_enough(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    long = {device["id"]: f"{number:08x}{'0' * 24}" for number, device in enumerate(inventory["devices"], 1)}
    settings, inventory = with_ids(settings, long), with_ids(inventory, long)
    short = proposal.short_ids(inventory)
    assert {len(each) for each in short.values()} == {8}
    lamp = long["desk_lamp"]
    # what is set now says the same with short ones
    now = proposal.shorten(present(settings, inventory), short)
    assert lamp not in json.dumps(now) and apply(settings, inventory, now) == settings
    assert made(settings, inventory, names={short[lamp]: "Reading lamp"})["devices"][lamp]["name"] == "Reading lamp"
    # never a guess
    assert "use more of the id" in wrong(settings, inventory, names={lamp[:6]: "x"})[0]
    assert "there is no device" in wrong(settings, inventory, names={lamp[:3]: "x"})[0]
    assert "there is no device" in wrong(settings, inventory, names={"ffff": "x"})[0]
    # the same device under two of its names is still there twice
    assert "is there twice" in " ".join(wrong(settings, inventory, hidden=[lamp, short[lamp]]))
    for value in ("Reading lamp", "Desk lamp"):
        given = {short[lamp]: "Reading lamp", lamp[:9]: value}
        assert wrong(settings, inventory, names=given) == [f"names.{lamp[:9]}: is there twice"]
    plug = long["terrace_string_lights"]
    found = wrong(settings, inventory, lamps={plug[:8]: True, plug[:9]: False})
    assert found == [f"lamps.{plug[:9]}: is there twice"]


def test_other_ids_stay_as_they_are(inventory: dict[str, Any]) -> None:
    assert proposal.short_ids(inventory) == {}
    assert proposal.short_ids({"devices": []}) == {}


# ------------------------------------------------------------------ cameras


def filming(settings: dict[str, Any], **rooms: list[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The home with a camera in the kitchen for each name, which looks out for these rooms."""
    for camera in rooms:
        settings["devices"][camera] = {"room": "kitchen"}
    settings["options"]["camera"]["cameras"] = [{"id": camera, "rooms": look} for camera, look in rooms.items()]
    inventory = home(settings)
    for device in inventory["devices"]:
        if device["id"] in rooms:
            device["kind"] = "camera"
    return settings, inventory


def test_nobody_films_because_an_ai_said_so(settings: dict[str, Any]) -> None:
    settings, inventory = filming(settings, door_camera=[])
    found = wrong(settings, inventory, features={"camera": {"on": True}})
    assert found == ["features.camera.on: the person switches this on in TARS"]
    for option in ("cameras", "watch", "empty", "sound", "people", "months"):
        found = wrong(settings, inventory, features={"camera": {option: []}})
        assert found == [f"features.camera.{option}: the person sets this up in TARS"]
    assert present(settings, inventory)["features"]["camera"] == {"on": False}
    assert made(settings, inventory, features={"camera": {"on": False}}) == settings
    settings["features"]["camera"] = True
    assert made(settings, inventory, features={"camera": {"on": True}}) == settings
    assert not made(settings, inventory, features={"camera": {"on": False}})["features"]["camera"]


def test_an_ai_never_hears_of_a_camera(settings: dict[str, Any]) -> None:
    settings, inventory = filming(settings, door_camera=[])
    settings["devices"]["door_camera"]["name"] = "Peephole"
    now = present(settings, inventory)
    assert "door_camera" not in json.dumps(now) and "Peephole" not in json.dumps(now)
    assert apply(settings, inventory, now) == settings
    for fields in ({"names": {"door_camera": "Mine"}}, {"hidden": ["door_camera"]}):
        assert "there is no device" in wrong(settings, inventory, **fields)[0]
    # it stays where it is while the rooms are sorted anew
    result = made(settings, inventory, rooms=rooms_as_they_are(settings, inventory), hidden=[])
    assert result["devices"]["door_camera"] == settings["devices"]["door_camera"]


def test_a_room_that_goes_leaves_the_cameras(settings: dict[str, Any]) -> None:
    """No rooms means everything, so a camera that loses its last one stops filming instead."""
    settings, inventory = filming(settings, one=["study"], two=["study", "kitchen"], three=[])
    rooms = [each for each in rooms_as_they_are(settings, inventory) if each["name"] != "Study"]
    result = made(settings, inventory, rooms=rooms)
    assert result["options"]["camera"]["cameras"] == [{"id": "two", "rooms": ["kitchen"]}, {"id": "three", "rooms": []}]


def test_nothing_is_offered_that_does_nothing(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    """A sound of its own has its place in the settings, but no feature behind it yet."""
    [problem] = wrong(settings, inventory, features={"sound": {"on": True}})
    assert problem.startswith("features.sound: ")
    assert set(proposal.FEATURE_HELP) == set(FEATURES) - {"sound"}
