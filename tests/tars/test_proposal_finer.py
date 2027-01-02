"""An AI can set everything: every setting has a form it can read and write. And what it can't is refused in words."""

from __future__ import annotations

import copy
import json
import random
import sys
from typing import Any

import pytest
from test_proposal import REPO, home, made, shared, wrong

from custom_components.tars import proposal
from custom_components.tars.proposal import apply, present, problems, scene_changes, ways, words
from custom_components.tars.settings import check

sys.path.insert(0, str(REPO / "tools" / "release"))
from keep import extras

# what stays with the person: they are deeds, or a question of safety
NOT_FOR_AN_AI = {"version", "huePaired", "others", "backup", "floors"}
SCENES = {
    "living_room": [
        {"id": "scene.cosy", "label": "Cosy", "name": "Cosy"},
        {"id": "scene.ours", "label": "Ours", "name": "Ours", "own": "a1", "light": {"sofa_strip": [True, 40.2, 2200, None, None]}},
        {"id": "scene.bright", "label": "Bright", "name": "Bright", "more": True},
    ]
}


def whole(settings: dict[str, Any], **more: Any) -> dict[str, Any]:
    """The home with people and cameras, and a person who has allowed an AI to see them."""
    inventory = home(settings)
    for device in inventory["devices"]:
        if device["id"].endswith("_camera"):
            device |= {"kind": "camera", "entities": {"main": f"camera.{device['id']}"}}
        device["candle"] = device["kind"] == "light"
    return inventory | {
        "people": [{"id": "sam", "name": "Sam"}, {"id": "robin", "name": "Robin"}, {"id": "kim", "name": "Kim"}],
        "whole": True,
        "scenes": copy.deepcopy(SCENES),
    } | more


def everything(settings: dict[str, Any]) -> dict[str, Any]:
    """The same home, and there is no setting it does not use."""
    full = copy.deepcopy(settings)
    full["devices"]["hallway_camera"] = {"room": "hallway"}
    full["devices"]["bed_camera"] = {"room": "bedroom"}
    for path, value in extras(full):
        *way, last = path.split("/")
        inside: Any = full
        for name in way:
            inside = inside[name]
        inside[last] = copy.deepcopy(value)
    full["language"] = "de"
    full["house"]["modes"]["guests"] = True  # guest access brings it along
    full["options"]["camera"]["cameras"] = [{"id": "hallway_camera", "rooms": ["hallway"]}]
    full["options"]["camera"]["people"] = ["robin"]
    full["messages"]["people"] = {"sam": ["danger", "urgent"], "kim": []}
    full["house"]["curve"]["evening"] = {"level": 55, "kelvin": 2400}
    full["house"]["skip"] = {"work": ["early"], "free": ["early", "waking"]}
    full["devices"]["sofa_strip"]["at"] = [20, 80]
    full["rooms"][0]["groups"].append({"id": "group_1", "name": "Spots", "devices": ["living_spot_1", "living_spot_2"]})
    return check(full)


@pytest.fixture
def settings() -> dict[str, Any]:
    plain = shared()
    plain["devices"]["hallway_camera"] = {"room": "hallway"}
    plain["devices"]["bed_camera"] = {"room": "bedroom"}
    plain["options"]["camera"]["cameras"], plain["messages"]["people"] = [], {"sam": ["danger", "urgent", "normal"]}
    plain["house"]["dusk"] = False
    return plain


@pytest.fixture
def inventory(settings: dict[str, Any]) -> dict[str, Any]:
    return whole(settings)


def alike(settings: dict[str, Any]) -> dict[str, Any]:
    """Without the ids TARS makes up itself, and without an order that says nothing."""
    found = {key: value for key, value in copy.deepcopy(settings).items() if key not in NOT_FOR_AN_AI | {"scenes"}}
    for moment in found["options"]["choreo"]["moments"]:
        ids = {track["id"]: track.pop("name") for track in moment["tracks"]}
        for step in (*moment["on"], *moment.get("off", ())):
            step["track"] = ids[step["track"]]
            del step["id"]
        for track in moment["tracks"]:
            del track["id"]
        del moment["id"]
    for thing in (*found["roomModes"], *(group for room in found["rooms"] for group in room["groups"])):
        del thing["id"]
    for feature in found["options"].values():
        for key, value in feature.items():
            if isinstance(value, list) and all(isinstance(each, str) for each in value):
                feature[key] = sorted(value)
    return found


def test_an_ai_can_set_everything(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    """One proposal makes a home that uses every setting out of one that has just been set up. A setting that is new and has
    no form for an AI fails here."""
    full = everything(settings)
    wanted = present(full, inventory)
    assert all(full[key] != settings[key] for key in full.keys() - NOT_FOR_AN_AI - {"devices"})
    for moments in (False, True):
        if moments:  # the ones of before make place for the same ones, so that they are really written anew
            settings["options"]["choreo"]["moments"] = []
        wanted["features"]["guests"]["wifi"] = full["options"]["guests"]["wifi"]  # never shown, but it can be set
        result = made(settings, inventory, **{key: value for key, value in wanted.items() if key != "tars"})
        assert alike(result) == alike(full)


def test_what_is_there_changes_nothing(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    full = everything(settings)
    now = json.loads(json.dumps(present(full, inventory)))
    assert problems(full, inventory, now) == [] and apply(full, inventory, now) == full
    assert words(full, full, inventory, now) == ["nothing would change"]
    for part in proposal.PARTS:
        assert apply(full, inventory, now, [part]) == full


def test_every_option_says_what_it_is(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    now = present(settings, inventory)["features"]
    for feature in proposal.FEATURE_HELP:
        offered = proposal.offered(feature, True)
        assert all(option.about for option in offered.values())
        assert now[feature].keys() - {"on"} == offered.keys() - {"wifi"} or feature == "wake"
        hidden = offered.keys() - proposal.offered(feature, False).keys()
        assert bool(hidden) == (feature in ("guests", "camera"))


# ------------------------------------------------------------------ one by one


def test_one_room_of_its_own(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    def each(**rooms: Any) -> Any:
        return made(settings, inventory, features={"motion": {"each": rooms}})["options"]["motion"]["each"]

    settings["options"]["motion"]["each"] = {"kitchen": {"after": 30}, "hallway": {"empty": True}}
    assert each(Kitchen={"lux": 90}) == {"kitchen": {"after": 30, "lux": 90}, "hallway": {"empty": True}}
    assert each(Kitchen={"after": None}, Hallway=None) == {}
    back = {"back": {"minutes": 20, "with": "Living room"}}
    assert each(Bathroom=back)["bathroom"] == {"back": {"minutes": 20, "with": "living_room"}}
    assert each(Hallway={"empty": False}) == {"kitchen": {"after": 30}}
    for wrong_one, where in (
        ({"Cellar": {}}, "features.motion.each.Cellar: there is no room"),
        ({"Kitchen": {"after": 2}}, "features.motion.each.Kitchen.after: has to be a whole number from 5"),
        ({"Kitchen": {"back": {"with": "Hallway"}}}, "features.motion.each.Kitchen.back: needs minutes"),
        ({"Kitchen": {"lux": 90, "bright": 50}}, "options.motion: the result would not fit together"),
        ({"Kitchen": {"light": 1}}, "features.motion.each.Kitchen.light: there is no such field"),
        ({"Kitchen": {"after": 20}, "kitchen": {}}, "features.motion.each.kitchen: is there twice"),
        ([], "features.motion.each: has to be an object"),
    ):
        assert wrong(settings, inventory, features={"motion": {"each": wrong_one}})[0].startswith(where)


def test_times_after_midnight_belong_to_the_evening(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(settings, inventory, features={"evening": {"off_at": {"work": "23:30", "free": "01:00"}}})
    assert result["options"]["evening"]["offAt"] == {"work": 1410, "free": 1500}
    assert "offAt" not in made(result, inventory, features={"evening": {"off_at": None}})["options"]["evening"]
    [problem] = wrong(settings, inventory, features={"evening": {"off_at": {"work": "09:00", "free": "01:00"}}})
    assert problem == "features.evening.off_at.work: has to be between 15:00 and 03:00"


def test_the_day_in_every_detail(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(
        settings, inventory,
        day={"work": {"early": None}, "light": {"evening": {"brightness": 40}}, "hold": "hour", "dusk": True,
             "power": "stay", "up": {"rooms": ["Bathroom"], "from": "05:00"}},
    )["house"]  # fmt: skip
    assert result["skip"]["work"] == ["early"] and result["curve"]["evening"]["level"] == 40
    assert result["curve"]["evening"]["kelvin"] == settings["house"]["curve"]["evening"]["kelvin"]
    assert (result["hold"], result["power"], result["dusk"], result["up"]) == ("hour", "stay", True, {"rooms": ["bathroom"], "from": 300})
    everything_out = dict.fromkeys(("early", "waking", "active", "day", "evening", "winddown"))
    assert "at least two times" in wrong(settings, inventory, day={"work": everything_out})[0]
    assert "there is no" in wrong(settings, inventory, day={"hold": "forever"})[0]


def test_a_new_light_moment_plays(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    settings["features"]["choreo"] = False
    light = {"sofa_strip": {"brightness": 15, "kelvin": 2200}, "tv_strip": "off"}
    result = made(settings, inventory, moments={"Film night": {"room": "Living room", "looks": {"all": light}}})
    moment = result["options"]["choreo"]["moments"][-1]
    assert result["features"]["choreo"] and moment["plays"] == "button" and moment["id"] == "film_night"
    assert moment["tracks"][0]["lamps"] == ["sofa_strip", "tv_strip"]
    assert moment["on"] == [{"id": "s1", "track": "g1", "at": 0, "len": 1000, "to": "look"}]
    assert moment["looks"]["all"] == {"sofa_strip": {"bri": 15, "kelvin": 2200}, "tv_strip": {"off": True}}
    off = {"choreo": {"on": False}}
    assert not made(settings, inventory, features=off, moments={"Film": {"room": "Living room", "looks": {"all": light}}})["features"]["choreo"]


def test_a_light_moment_changes_only_where_it_is_told(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    [old] = settings["options"]["choreo"]["moments"]
    shown = present(settings, inventory)["moments"]["Arriving"]
    shown["steps"][1]["at"] = 90.5
    shown["steps"][1]["stay"] = True
    [new] = made(settings, inventory, moments={"arriving": {"steps": shown["steps"], "name": "Hello"}})["options"]["choreo"]["moments"]
    assert new["name"] == "Hello" and new["id"] == old["id"] and new["tracks"] == old["tracks"] and new["looks"] == old["looks"]
    assert new["on"][0] == old["on"][0] and new["on"][2] == old["on"][2]
    assert new["on"][1] == old["on"][1] | {"id": "s4", "at": 90_500, "stay": True}
    assert made(settings, inventory, moments={"Arriving": None})["options"]["choreo"]["moments"] == []


@pytest.mark.parametrize(
    ("wish", "says"),
    [
        ({"Nothing": None}, "moments.Nothing: there is none of this name"),
        ({"X": {"looks": {"all": {"sofa_strip": "off"}}}}, 'moments.X: needs a "room"'),
        ({"X": {"room": "Living room"}}, 'moments.X: needs "looks"'),
        ({"X": {"room": "Living room", "looks": {"all": {"living_tv": "off"}}}}, "is not a lamp"),
        ({"X": {"room": "Living room", "looks": {"all": {"sofa_strip": {"kelvin": 2200}}}}}, 'needs either "brightness"'),
        ({"X": {"room": "Living room", "looks": {"all": {"sofa_strip": {"brightness": 5, "kelvin": 2200, "rgb": [1, 2, 3]}}}}}, "has one colour"),
        ({"X": {"room": "Living room", "looks": {"all": {"sofa_strip": "off"}}, "icon": "<svg>"}}, "moments.X.icon: there is no"),
        ({"X": {"room": "Living room", "looks": {"all": {"sofa_strip": "off"}}, "steps": [{"group": "Y"}]}}, "there is no group"),
        ({"X": {"room": "Living room", "looks": {"all": {"sofa_strip": "off"}}, "plays": "room"}}, "both play with the light of the same room"),
        ({"Arriving": {"steps": [{"group": "Below", "at": 7000, "takes": 900}]}}, "ends after more than 7200 seconds"),
        ({"Arriving": {"groups": {"A": ["sofa_strip"], "B": ["sofa_strip"]}}}, "is in two groups"),
        ({"Arriving": "off"}, "moments.Arriving: has to be an object, or null"),
    ],
)
def test_what_is_wrong_with_a_light_moment(settings: dict[str, Any], inventory: dict[str, Any], wish: Any, says: str) -> None:
    assert any(says in each for each in wrong(settings, inventory, moments=wish))


def test_room_modes(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    bath = {"room": "Bathroom", "icon": "bath", "light": {"bathroom_mirror": {"brightness": 20, "kelvin": 2000}}, "candle": ["bathroom_mirror"]}
    lamp = next(each for each, placed in settings["devices"].items() if placed.get("room") == "bathroom" and "motion" not in each and "air" not in each)
    bath = json.loads(json.dumps(bath).replace("bathroom_mirror", lamp))
    result = made(settings, inventory, room_modes={"Bath": bath | {"empty": 15, "until": "23:00"}})
    [mode] = result["roomModes"]
    assert mode == {"id": "bath", "name": "Bath", "icon": "bath", "room": "bathroom", "light": {lamp: {"bri": 20, "kelvin": 2000}},
                    "candle": [lamp], "motion": "ignore", "empty": 15, "until": 1380}  # fmt: skip
    # its id stays, whatever it is called: the switch in Home Assistant goes by it
    assert made(result, inventory, room_modes={"Bath": {"name": "Quiet", "until": None}})["roomModes"] == [
        {key: value for key, value in mode.items() if key != "until"} | {"name": "Quiet"}
    ]
    assert "has to be on" in wrong(settings, inventory, room_modes={"Bath": bath | {"light": {lamp: "off"}}})[0]
    for device in inventory["devices"]:
        device["candle"] = False
    assert "can't flicker" in wrong(settings, inventory, room_modes={"Bath": bath})[0]


def test_what_an_ai_cannot_see_stays_in_what_it_changes(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    settings["devices"]["reading_lamp"]["hidden"] = True
    result = made(settings, inventory, moments={"Arriving": {"looks": {"all": {"sofa_strip": "off"}}, "groups": {"In the middle": ["arc_lamp"]}}})
    [moment] = result["options"]["choreo"]["moments"]
    assert moment["looks"]["all"] == {"sofa_strip": {"off": True}, "reading_lamp": {"day": 90}}
    assert [sorted(track["lamps"]) for track in moment["tracks"]] == [["arc_lamp", "reading_lamp"]]


# ------------------------------------------------------------------ scenes


def scenes(settings: dict[str, Any], inventory: dict[str, Any], **wish: Any) -> Any:
    result = apply(settings, inventory, {"tars": 1, "scenes": {"Living room": wish}})
    return result.get("scenes"), scene_changes(settings, result, inventory)


def test_scenes_get_their_places(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    changes, [told] = scenes(settings, inventory, top=["bright", "Cosy"])
    # what is no longer on the page waits first under "more"
    assert changes["sort"] == {"living_room": {"top": ["scene.bright", "scene.cosy"], "more": ["scene.ours"]}}
    assert (told["top"], told["more"]) == (["Bright", "Cosy"], ["Ours"])
    assert scenes(settings, inventory, top=["Cosy", "Ours"]) == (None, [])
    assert scenes(settings, inventory, more=["Cosy"])[0]["sort"]["living_room"] == {"top": ["scene.ours"], "more": ["scene.cosy", "scene.bright"]}


def test_scenes_are_saved_renamed_and_deleted(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    light = {"sofa_strip": {"brightness": 30, "rgb": [255, 90, 0]}, "tv_strip": {"brightness": 20, "candle": True}, "arc_lamp": "off"}
    changes, [told] = scenes(settings, inventory, top=["Warm", "Cosy"], saved={"Warm": {"light": light}, "Ours": {"name": "Yours"}})
    assert changes["new"] == [{"room": "living_room", "name": "Warm", "looks": {
        "sofa_strip": [True, 30, None, [255, 90, 0], None], "tv_strip": [True, 20, None, None, "candle"], "arc_lamp": [False, 0, None, None, None],
    }}]  # fmt: skip
    assert changes["saved"] == {"a1": {"name": "Yours"}}
    assert told == {"room": "living_room", "name": "Living room", "new": ["Warm"], "gone": [], "light": [],
                    "names": [{"was": "Ours", "is": "Yours"}], "top": ["Warm", "Cosy"], "more": ["Yours", "Bright"]}  # fmt: skip
    changes, [told] = scenes(settings, inventory, saved={"Ours": None})
    assert changes["saved"] == {"a1": None} and told["gone"] == ["Ours"]
    # the same light again is no change, to the last digit
    assert scenes(settings, inventory, saved={"Ours": {"light": {"sofa_strip": {"brightness": 40, "kelvin": 2200}}}}) == (None, [])


@pytest.mark.parametrize(
    ("wish", "says"),
    [
        ({"top": ["Nope"]}, "there is no scene"),
        ({"top": ["Cosy", "cosy"]}, "is there twice"),
        ({"saved": {"Cosy": None}}, "was not saved in TARS"),
        ({"saved": {"New": {"name": "New"}}}, 'a new scene needs "light"'),
        ({"saved": {"New": {"light": {"sofa_strip": {"with_the_day": 50}}}}}, "there is no such field"),
        ({"saved": {"New": {"light": {"sofa_strip": {"brightness": 50, "candle": True, "kelvin": 2000}}}}}, "colours of its own"),
        ({"saved": {"Ours": None}, "top": ["Ours"]}, "there is no scene"),
        ({"play": "Cosy"}, "there is no such field"),
    ],
)
def test_what_is_wrong_with_scenes(settings: dict[str, Any], inventory: dict[str, Any], wish: Any, says: str) -> None:
    assert any(says in each for each in wrong(settings, inventory, scenes={"Living room": wish}))


def test_scenes_of_a_room_that_is_left_out(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    rooms = [*present(settings, inventory)["rooms"], {"name": "Attic", "devices": ["desk_lamp"]}]
    for each in rooms[:-1]:
        each["devices"] = [device for device in each["devices"] if device != "desk_lamp"]
    wish = {"tars": 1, "rooms": rooms, "scenes": {"Attic": {"top": ["Up"], "saved": {"Up": {"light": {"desk_lamp": {"brightness": 50}}}}}}}
    found = ways(settings, inventory, wish)
    assert found["rooms", "page"]["scenes"]["new"] and "scenes" not in found["page",] and "scenes" not in found["rooms",]


# ------------------------------------------------------------------ people, guests and cameras


def test_who_gets_what_and_who_sees_the_cameras(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    result = made(
        settings, inventory, messages={"kim": ["normal", "danger"]},
        features={"camera": {"on": True, "cameras": {"hallway_camera": ["Hallway"]}, "people": ["Kim"], "months": 6}},
    )  # fmt: skip
    assert result["messages"]["people"] == settings["messages"]["people"] | {"kim": ["danger", "normal"]}
    camera = result["options"]["camera"]
    assert camera["cameras"] == [{"id": "hallway_camera", "rooms": ["hallway"]}] and camera["people"] == ["kim"] and camera["months"] == 6
    for fields, says in (
        ({"messages": {"Alex": []}}, "there is no one person"),
        ({"messages": {"Kim": ["loud"]}}, "there is no"),
        ({"features": {"camera": {"on": True}}}, 'needs "cameras"'),
        # where people sleep or wash only the person decides
        ({"features": {"camera": {"cameras": {"bed_camera": []}}}}, "outside of bedrooms and bathrooms"),
        ({"features": {"camera": {"cameras": {"sofa_strip": []}}}}, "is not a camera"),
        ({"features": {"camera": {"months": True}}}, "there is no"),
    ):
        assert any(says in each for each in wrong(settings, inventory, **fields))


def test_a_camera_never_films_everything_because_its_room_was_left_out(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    """No rooms means everything. Without the part that brings the new room, the camera stays out of it."""
    rooms = [*present(settings, inventory)["rooms"], {"name": "Porch", "devices": []}]
    wish = {"tars": 1, "rooms": rooms, "features": {"camera": {"on": True, "cameras": {"hallway_camera": ["Porch"]}}}}
    found = ways(settings, inventory, wish)
    assert found["rooms", "features"]["options"]["camera"]["cameras"] == [{"id": "hallway_camera", "rooms": ["porch"]}]
    assert found["features",]["options"]["camera"]["cameras"] == []


def test_without_a_yes_nobody_is_named(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    full = everything(settings)
    narrow = inventory | {"whole": False}
    told = json.dumps(present(full, narrow))
    for private in ("Sam", "Robin", "Kim", "hallway_camera", "Invented", '"people"', '"messages"', '"cameras"', '"shared"'):
        assert private not in told
    for fields in ({"messages": {"Kim": []}}, {"features": {"camera": {"on": True}}}, {"features": {"guests": {"shared": ["Hallway"]}}}):
        assert wrong(settings, narrow, **fields)[0].endswith(proposal.NOT_ALLOWED)
    assert apply(full, narrow, present(full, narrow)) == full


# ------------------------------------------------------------------ in parts, and in words


def test_every_part_can_be_left_out(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    full = everything(settings)
    wanted = present(full, inventory) | {"scenes": {"Living room": {"top": ["Ours"]}}}
    found = ways(settings, inventory, wanted)
    assert len(found) == 31 and set(next(iter(found))) == set(proposal.PARTS)
    for parts, result in found.items():
        assert check({key: value for key, value in result.items() if key != "scenes"})
        assert (result["look"] == full["look"]) == ("page" in parts) == ("scenes" in result)
        assert (len(result["roomModes"]) == 1) == ("moments" in parts)
        assert (result["house"]["curve"] == full["house"]["curve"]) == ("day" in parts)


def test_everything_it_changes_is_said(settings: dict[str, Any], inventory: dict[str, Any]) -> None:
    full = everything(settings)
    wanted = present(full, inventory) | {"scenes": {"Living room": {"top": ["Ours"], "saved": {"Ours": {"name": "Yours"}}}}}
    told = "\n".join(words(settings, apply(settings, inventory, wanted), inventory, wanted))
    for word in (
        "day.light", "day.hold", "day.power", "day.dusk", "day.up", "messages", "picture", "language", "places", "new room mode", "other groups of lamps",
        "light moment changed", "motion: each", "evening: off_at", "wake: each", "guests switched on", "camera: cameras",
        "scenes in Living room", "without early",
    ):  # fmt: skip
        assert word in told, word


@pytest.mark.parametrize("seed", range(4))
def test_no_proposal_gets_past_what_nobody_has_allowed(settings: dict[str, Any], inventory: dict[str, Any], seed: int) -> None:
    """Believable and broken changes at random places, also about people, guests and cameras. Whatever is accepted leaves those
    alone, and the deeds of a person as well, for every choice of parts."""
    dice, full, narrow = random.Random(seed), everything(settings), inventory | {"whole": False}
    shown = present(full, narrow)
    wishes = [
        {"messages": {"Kim": ["danger"]}}, {"others": {}}, {"whole": True},
        *({"features": {"camera": wish}} for wish in ({"on": True}, {"sound": False}, {"people": ["Kim"]}, {"cameras": {"hallway_camera": []}})),
        *({"features": {"guests": wish}} for wish in ({"wifi": "x"}, {"shared": ["Kitchen"]}, {"open": {}})),
    ]  # fmt: skip

    def other(value: Any) -> Any:
        if isinstance(value, bool):
            return not value
        if isinstance(value, int):
            return max(0, value + dice.choice([-9, -1, 1, 20]))
        if isinstance(value, str) and ":" in value:
            return f"{dice.randrange(24):02}:{dice.randrange(0, 60, 5):02}"
        if isinstance(value, list):
            return dice.sample(value, dice.randrange(len(value) + 1))
        return dice.choice([value, None, [], {}, "", -1])

    accepted = 0
    for _ in range(150):
        wish = {"tars": 1} | {key: copy.deepcopy(shown[key]) for key in dice.sample([k for k in shown if k != "tars"], dice.choice([1, 2, 3]))}
        for _ in range(dice.choice([1, 2, 4])):
            inside: Any = wish
            while isinstance(inside, dict | list) and inside:
                key = dice.choice([k for k in inside if k != "tars"] or ["say"] if isinstance(inside, dict) else range(len(inside)))
                if not isinstance(inside[key] if key != "say" else None, dict | list) or dice.random() < 0.15:
                    inside[key] = other(inside.get(key) if isinstance(inside, dict) else inside[key])
                    break
                inside = inside[key]
        if dice.random() < 0.25:
            wish |= copy.deepcopy(dice.choice(wishes))
        try:
            results = ways(full, narrow, wish)
        except proposal.Refused:
            continue
        accepted += 1
        for result in results.values():
            assert check(copy.deepcopy({key: value for key, value in result.items() if key != "scenes"}))
            assert all(result[key] == full[key] for key in ("others", "huePaired", "backup", "version"))
            assert result["messages"]["people"] == full["messages"]["people"]
            assert result["options"]["guests"]["wifi"] == full["options"]["guests"]["wifi"]
            now, was = result["options"]["camera"], full["options"]["camera"]
            assert all(now[key] == was[key] for key in ("people", "months", "sound", "watch", "empty"))
            # a room that goes can take a camera with it, but none films more than before
            assert all(camera in was["cameras"] for camera in now["cameras"])
    assert accepted > 30
