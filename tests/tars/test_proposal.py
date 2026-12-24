"""What an AI may propose, what it may not, and what becomes of it. No Home Assistant."""

from __future__ import annotations

import copy
import json
import time
from pathlib import Path
from typing import Any

import pytest

from custom_components.tars import proposal
from custom_components.tars.proposal import Refused, apply, present, problems, read, words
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
}


def shared(file: str = "settings.json") -> dict[str, Any]:
    return json.loads((REPO / "tests" / "shared" / file).read_text(encoding="utf-8"))


def home(settings: dict[str, Any]) -> dict[str, Any]:
    """What Home Assistant would have, for the devices of these settings."""
    devices = [
        {"id": each, "name": each.replace("_", " ").capitalize(),
         "kind": KINDS.get(each, "motion" if each.endswith("_motion") else "light")}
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
        ('{"tars": ' + "[" * 100_000, "nested too deeply"),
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
    assert time.perf_counter() - began < 1


def test_a_few_braces_in_the_words_do_no_harm() -> None:
    assert read("{so} {to} {speak} " * 10 + '{"tars": 1}') == {"tars": 1}


def test_what_can_not_be_seen_is_dropped(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, names={"desk_lamp": "\ufeffDesk\u200b lamp\u200f\u00ad"})
    assert result["devices"]["desk_lamp"]["name"] == "Desk lamp"
    # one room can't be there twice just because of a sign nobody sees
    name = settings["rooms"][0]["name"]
    assert "is there twice" in " ".join(wrong(settings, inventory, rooms=[{"name": name}, {"name": f"{name}\u200b"}]))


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
    "field", ["others", "huePaired", "backup", "start_page", "startPage", "people", "messages", "guests"]
)
def test_refuses_in_words(settings: dict[str, Any], inventory: dict[str, Any], field: str) -> None:
    found = wrong(settings, inventory, **{field: {}})
    assert len(found) == 1 and found[0].startswith(f"{field}: is refused: ")


@pytest.mark.parametrize(
    ("feature", "option"),
    [
        ("guests", "rooms"), ("guests", "shared"), ("guests", "open"), ("guests", "wifi"),
        ("choreo", "moments"), ("sound", "file"),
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


# ------------------------------------------------------------------ rooms and devices


def test_a_room_that_keeps_its_name_keeps_everything(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    rooms = rooms_as_they_are(settings, inventory)
    rooms[0] = {"name": "living ROOM", "kind": "bedroom", "devices": rooms[0]["devices"]}
    result = made(settings, inventory, rooms=rooms)
    assert result == settings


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
        "sound": {"on": True},
    })  # fmt: skip
    assert result["features"] | {"choreo": False, "guests": False} == result["features"]
    assert not result["features"]["motion"] and result["features"]["sound"]
    assert result["options"] | {"choreo": 0, "guests": 0} == {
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
    # what only the rooms would have brought is left out with them, and a list is never emptied that way
    assert options["motion"] == settings["options"]["motion"] | {"rooms": ["living_room"], "minutes": 8}
    assert options["follow"] == settings["options"]["follow"] and only_features["features"]["follow"]
    assert options["climate"] == settings["options"]["climate"]

    only_day = made(settings, inventory, ["day"], **NEW)
    assert only_day["house"]["plan"]["work"]["waking"] == 390
    assert only_day | {"house": settings["house"]} == settings

    only_rooms = made(settings, inventory, ["rooms"], **NEW)
    assert [each["name"] for each in only_rooms["rooms"]] == ["Living room", "Office"]
    assert only_rooms["features"] == settings["features"] and only_rooms["house"] == settings["house"]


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


def test_other_ids_stay_as_they_are(inventory: dict[str, Any]) -> None:
    assert proposal.short_ids(inventory) == {}
    assert proposal.short_ids({"devices": []}) == {}
