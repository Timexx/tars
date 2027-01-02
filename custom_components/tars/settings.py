"""The settings document: what the person decided. The same for assistant, settings page and AI.

Its twin is `Settings` in frontend/src/core/model.ts, tests/tars/test_settings.py keeps them the same.
"""

from __future__ import annotations

from typing import Any

import probatio as vol

from .const import (
    DARK_LUX,
    DAY_END,
    DAY_START,
    FEATURES,
    HOLDS,
    KEPT_MONTHS,
    LANGUAGES,
    LEVELS,
    MOTIONS,
    PHASES,
    PICTURES,
    POWERS,
)

VERSION = 1
MAX_ROOMS = 100
MAX_ITEMS = 3000
MOST_CAMERAS = 50
MOST_PEOPLE = 100
MOST_MODES = 40

type Settings = dict[str, Any]


def _text(longest: int, shortest: int = 0) -> vol.All:
    return vol.All(str, vol.Length(min=shortest, max=longest))


def _unique(items: list[str]) -> list[str]:
    if len(set(items)) != len(items):
        raise vol.Invalid("contains the same entry twice")
    return items


def _whole(value: Any) -> int:
    """Whole numbers only. True is a number in Python, but not here."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise vol.Invalid("expected a whole number")
    return value


def _number(low: int, high: int) -> vol.All:
    return vol.All(_whole, vol.Range(min=low, max=high))


TRUE = vol.All(bool, vol.Equal(True))
ID = _text(255, 1)
NAME = _text(80, 1)
IDS = vol.All([ID], vol.Length(max=MAX_ITEMS), _unique)
MINUTE_OF_DAY = _number(0, 1439)


def _plan(plan: dict[str, int]) -> dict[str, int]:
    times = [plan[phase] for phase in PHASES]
    if any(later < earlier for earlier, later in zip(times, times[1:], strict=False)):
        raise vol.Invalid("the times of the day are not in order")
    return plan


PLAN = vol.All({vol.Required(phase): _number(DAY_START, DAY_END) for phase in PHASES}, _plan)
# at least two times stay, otherwise there is no day
SKIP = vol.All([vol.In(PHASES)], vol.Length(max=len(PHASES) - 2), _unique)

# how bright and how warm the light is, see "The light curve" in docs/architecture.md
CURVE = {
    vol.Required(phase): {vol.Required("level"): _number(1, 100), vol.Required("kelvin"): _number(1800, 6500)}
    for phase in PHASES
}

ROOM = {
    vol.Required("id"): ID,
    vol.Required("name"): NAME,
    vol.Required("icon"): _text(80),
    vol.Optional("floor"): ID,
    vol.Required("groups"): vol.All(
        [{vol.Required("id"): ID, vol.Required("name"): NAME, vol.Required("devices"): IDS}], vol.Length(max=100)
    ),
}
PLACED = {
    vol.Optional("room"): ID,
    vol.Optional("name"): NAME,
    vol.Optional("lamp"): bool,
    vol.Optional("at"): vol.All([_number(0, 100)], vol.Length(min=2, max=2)),
    vol.Optional("hidden"): bool,
}
# light moments, see docs/moments.md. Times are milliseconds.
LONGEST = 7_200_000
# thirty lamps, each at its own time, have to fit
MOST_MOMENTS, MOST_TRACKS, MOST_STEPS = 60, 60, 240
_COLOUR = {
    vol.Optional("kelvin"): _number(1000, 12000),
    vol.Optional("rgb"): vol.All([_number(0, 255)], vol.Length(min=3, max=3)),
}


def _one_colour(goal: dict[str, Any]) -> dict[str, Any]:
    if "kelvin" in goal and "rgb" in goal:
        raise vol.Invalid("a goal has one colour")
    return goal


GOAL = vol.Any(
    {vol.Required("off"): TRUE},
    vol.All({vol.Required("day"): _number(1, 200), **_COLOUR}, _one_colour),
    vol.All({vol.Required("bri"): _number(1, 100), **_COLOUR}, _one_colour),
)


def _within(step: dict[str, Any]) -> dict[str, Any]:
    if step["at"] + step["len"] > LONGEST:
        raise vol.Invalid("a light moment takes too long")
    return step


STEPS = vol.All(
    [
        vol.All(
            {
                vol.Required("id"): ID,
                vol.Required("track"): ID,
                vol.Required("at"): _number(0, LONGEST),
                vol.Required("len"): _number(0, LONGEST),
                vol.Required("to"): vol.Any("look", "off", GOAL),
                # only if somebody is still there by then
                vol.Optional("stay"): TRUE,
            },
            _within,
        )
    ],
    vol.Length(max=MOST_STEPS),
)
LOOK = vol.All({ID: GOAL}, vol.Length(max=MAX_ITEMS))


def _moment(moment: dict[str, Any]) -> dict[str, Any]:
    """What belongs together within one."""
    tracks = _unique([track["id"] for track in moment["tracks"]])
    _unique([lamp for track in moment["tracks"] for lamp in track["lamps"]])
    for way in (moment["on"], moment.get("off", [])):
        _unique([step["id"] for step in way])
        if any(step["track"] not in tracks for step in way):
            raise vol.Invalid("a step belongs to lamps that do not exist")
    if "off" in moment and moment["plays"] != "room":
        raise vol.Invalid("only the light of a room has a way off")
    if any("stay" in step for step in (*(moment["on"] if moment["plays"] != "room" else ()), *moment.get("off", ()))):
        raise vol.Invalid("only the light of a room can wait for somebody to stay")
    return moment


MOMENT = vol.All(
    {
        vol.Required("id"): ID,
        vol.Required("name"): NAME,
        vol.Required("icon"): _text(80),
        vol.Required("room"): ID,
        vol.Required("plays"): vol.In(("room", "button")),
        vol.Required("tracks"): vol.All(
            [{vol.Required("id"): ID, vol.Required("name"): NAME, vol.Required("lamps"): IDS}],
            vol.Length(max=MOST_TRACKS),
        ),
        vol.Required("on"): STEPS,
        vol.Optional("off"): STEPS,
        vol.Required("looks"): {vol.Required("all"): LOOK, **{vol.Optional(phase): LOOK for phase in PHASES}},
    },
    _moment,
)


def _moments(moments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    _unique([moment["id"] for moment in moments])
    _unique([moment["room"] for moment in moments if moment["plays"] == "room"])
    return moments


def _room_mode(mode: dict[str, Any]) -> dict[str, Any]:
    if any("off" in mode["light"].get(lamp, {"off": True}) for lamp in mode["candle"]):
        raise vol.Invalid("only a lamp that is on can be a candle")
    return mode


# for a while a room is different, see "Room modes" in docs/features.md
ROOM_MODE = vol.All(
    {
        vol.Required("id"): vol.All(str, vol.Match(r"^[a-z0-9_]{1,40}\Z")),
        vol.Required("name"): NAME,
        vol.Required("icon"): _text(80),
        vol.Required("room"): ID,
        vol.Required("light"): LOOK,
        vol.Required("candle"): IDS,
        vol.Required("motion"): vol.In(MOTIONS),
        # minutes after which an empty room ends it, and the time of day at which it ends at the latest
        vol.Optional("empty"): _number(1, 240),
        vol.Optional("until"): MINUTE_OF_DAY,
    },
    _room_mode,
)


def _room_modes(modes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    _unique([mode["id"] for mode in modes])
    return modes


def _cameras(cameras: list[dict[str, Any]]) -> list[dict[str, Any]]:
    _unique([camera["id"] for camera in cameras])
    return cameras


# which cameras film, when, and who may see it, see docs/cameras.md
CAMERA = {
    vol.Required("cameras"): vol.All(
        [{vol.Required("id"): ID, vol.Required("rooms"): IDS}], vol.Length(max=MOST_CAMERAS), _cameras
    ),
    vol.Required("watch"): bool,
    vol.Required("empty"): bool,
    vol.Required("sound"): bool,
    vol.Required("people"): vol.All([ID], vol.Length(max=MOST_PEOPLE), _unique),
    vol.Required("months"): vol.All(_whole, vol.In(KEPT_MONTHS)),
}


def _no_camera() -> dict[str, Any]:
    return {"cameras": [], "watch": True, "empty": True, "sound": False, "people": [], "months": 0}


# the picture on the home page, and whether animals are in it
PICTURE = {vol.Required("picture"): vol.In(PICTURES), vol.Required("animals"): bool}


def _one_after_the_other(morning: dict[str, Any]) -> dict[str, Any]:
    if morning["until"] != "light" and morning["until"] <= morning["from"]:
        raise vol.Invalid("the light of the morning ends before it begins")
    return morning


# the light of the evening can go off at a time of its own, and there can be the same in the morning
LATE = _number(900, DAY_END)
MORNING_LIGHT = vol.All(
    {
        vol.Required("from"): _number(240, 600),
        vol.Required("until"): vol.Any("light", _number(240, 720)),
        vol.Required("lamps"): IDS,
    },
    _one_after_the_other,
)


def _dark_before_bright(room: dict[str, Any]) -> dict[str, Any]:
    if "bright" in room and room["bright"] <= room.get("lux", DARK_LUX):
        raise vol.Invalid("a room is bright below the point at which it is dark")
    return room


# what light on motion does differently in one room, see "One room of its own" in docs/features.md. Without an entry, or
# without a field, a room is like all others.
MOTION_ROOM = vol.All(
    {
        # seconds after which the light goes off behind somebody
        vol.Optional("after"): _number(5, 14_400),
        # below so many lux it is dark, and above so many the light goes off again although somebody is there
        vol.Optional("lux"): _number(1, 2000),
        vol.Optional("bright"): _number(2, 5000),
        # what somebody has set by hand ends as soon as the room is empty
        vol.Optional("empty"): TRUE,
        # Light somebody has chosen gives way to the normal one while somebody is there, and comes back afterwards. Not
        # after more minutes than these, and only while there is light in the room `with`.
        vol.Optional("back"): {vol.Required("minutes"): _number(1, 240), vol.Optional("with"): ID},
        # also while nobody is at home
        vol.Optional("away"): TRUE,
    },
    _dark_before_bright,
)
# how one of the lamps that wake is different: it begins so many minutes later, and never gets brighter than this
WAKE_LAMP = {vol.Optional("after"): _number(1, 19), vol.Optional("most"): _number(1, 100)}


def _no_picture() -> dict[str, Any]:
    return {"picture": "none", "animals": True}


OPTIONS = {
    vol.Required("motion"): {
        vol.Required("rooms"): IDS,
        vol.Required("minutes"): _number(1, 240),
        vol.Required("without"): IDS,
        vol.Required("dark"): IDS,
        # missing in the same way as `house.power`
        vol.Optional("each", default=dict): vol.All({ID: MOTION_ROOM}, vol.Length(max=MAX_ROOMS)),
    },
    vol.Required("evening"): {
        vol.Required("on"): IDS,
        vol.Required("off"): IDS,
        vol.Required("when"): vol.In(("dark", "evening")),
        # without these it is as bright as the day wants it, until the night begins, and only in the evening
        vol.Optional("level"): _number(1, 100),
        vol.Optional("until"): {vol.Required("work"): LATE, vol.Required("free"): LATE},
        vol.Optional("morning"): MORNING_LIGHT,
        # the time at which everything in `off` goes off, instead of the beginning of the night
        vol.Optional("offAt"): {vol.Required("work"): LATE, vol.Required("free"): LATE},
    },
    vol.Required("follow"): {vol.Required("lamps"): IDS},
    vol.Required("wake"): {
        vol.Optional("room"): ID,
        vol.Required("lamps"): IDS,
        vol.Optional("each"): vol.All({ID: WAKE_LAMP}, vol.Length(max=MAX_ITEMS)),
        # minutes before the alarm time at which it begins, to be fully bright by then. 0: it begins at the alarm time and
        # gets brighter from there. Missing: 20
        vol.Optional("before"): _number(0, 60),
        # minutes after it is fully bright until it goes off. Missing: an hour
        vol.Optional("stays"): _number(5, 240),
        # not while TARS knows that nobody is at home
        vol.Optional("home"): TRUE,
    },
    vol.Required("timer"): {vol.Required("devices"): IDS},
    vol.Required("climate"): {
        vol.Required("rooms"): IDS,
        vol.Required("from"): _number(0, 100),
        vol.Required("to"): _number(0, 100),
    },
    vol.Required("simulation"): {vol.Required("lamps"): IDS},
    vol.Required("guard"): {
        vol.Required("sensors"): IDS,
        vol.Required("robot"): bool,
        vol.Required("calm"): _number(1, 240),
    },
    vol.Required("choreo"): {vol.Required("moments"): vol.All([MOMENT], vol.Length(max=MOST_MOMENTS), _moments)},
    vol.Required("guests"): {
        vol.Required("rooms"): IDS,
        vol.Required("shared"): IDS,
        # rooms without a door between them and a room for guests, by that room
        vol.Required("open"): vol.All({ID: IDS}, vol.Length(max=MAX_ROOMS)),
        vol.Required("wifi"): _text(32),
    },
    # missing in the same way as `house.power`
    vol.Optional("camera", default=_no_camera): CAMERA,
}
DECISION = {
    vol.Required("do"): vol.In(("keep", "replace")),
    vol.Optional("alone"): bool,
    vol.Optional("seen"): _text(64),
    vol.Optional("lamps"): IDS,
    vol.Optional("brought"): {
        vol.Optional("feature"): vol.In(FEATURES),
        vol.Optional("before"): vol.Any(
            *(OPTIONS[vol.Required(part)] for part in ("motion", "evening", "follow", "wake"))
        ),
        vol.Optional("rooms"): IDS,
        vol.Optional("without"): IDS,
        vol.Optional("within"): IDS,
        vol.Optional("lamps"): IDS,
        vol.Optional("on"): IDS,
        vol.Optional("off"): IDS,
        vol.Optional("follow"): IDS,
    },
}


def _belongs_together(settings: Settings) -> Settings:
    """What a single field can't know."""
    rooms = [room["id"] for room in settings["rooms"]]
    _unique(rooms)
    floors = {floor["id"] for floor in settings["floors"]}
    for room in settings["rooms"]:
        if room.get("floor") is not None and room["floor"] not in floors:
            raise vol.Invalid("a room is on a floor that does not exist")
        _unique([group["id"] for group in room["groups"]])
    for placed in settings["devices"].values():
        if placed.get("room") is not None and placed["room"] not in rooms:
            raise vol.Invalid("a device is in a room that does not exist")
    climate = settings["options"]["climate"]
    if climate["from"] >= climate["to"]:
        raise vol.Invalid("the lower limit is not below the upper one")
    return settings


SCHEMA = vol.Schema(
    vol.All(
        {
            vol.Required("version"): vol.All(_whole, VERSION),
            vol.Required("language"): vol.In(LANGUAGES),
            vol.Required("floors"): vol.All(
                [{vol.Required("id"): ID, vol.Required("name"): NAME}], vol.Length(max=MAX_ROOMS)
            ),
            vol.Required("rooms"): vol.All([ROOM], vol.Length(max=MAX_ROOMS)),
            vol.Required("devices"): vol.All({ID: PLACED}, vol.Length(max=MAX_ITEMS)),
            vol.Required("huePaired"): bool,
            vol.Required("house"): {
                vol.Required("freeDays"): vol.All([_number(0, 6)], vol.Length(max=7), _unique),
                vol.Required("plan"): {vol.Required("work"): PLAN, vol.Required("free"): PLAN},
                vol.Required("freeOwn"): bool,
                vol.Required("curve"): CURVE,
                vol.Required("skip"): {vol.Required("work"): SKIP, vol.Required("free"): SKIP},
                vol.Required("modes"): {
                    vol.Required("holiday"): bool,
                    vol.Required("away"): bool,
                    vol.Required("guests"): bool,
                    vol.Required("party"): bool,
                },
                vol.Required("hold"): vol.In(HOLDS),
                # what was saved before this could be chosen, and a page that is still open, do not have it
                vol.Optional("power", default=POWERS[0]): vol.In(POWERS),
                # whether the light turns into that of the evening when the sun sets, also before the evening begins.
                # Missing in the same way. Nobody's light changes with an update.
                vol.Optional("dusk", default=False): bool,
                # whoever stays in one of these rooms in the morning, from this minute on, is up. So the day begins.
                vol.Optional("up"): {vol.Required("rooms"): IDS, vol.Required("from"): _number(DAY_START, 720)},
            },
            vol.Required("messages"): {
                vol.Required("people"): vol.All(
                    {ID: vol.All([vol.In(LEVELS)], vol.Length(max=len(LEVELS)), _unique)}, vol.Length(max=100)
                ),
                vol.Required("quiet"): {vol.Required("from"): MINUTE_OF_DAY, vol.Required("to"): MINUTE_OF_DAY},
            },
            vol.Required("features"): {vol.Required(feature): bool for feature in FEATURES if feature != "camera"}
            # missing in what was saved before cameras came, and in a page that is still open
            | {vol.Optional("camera", default=False): bool},
            vol.Required("options"): OPTIONS,
            vol.Required("others"): vol.All({ID: DECISION}, vol.Length(max=MAX_ITEMS)),
            vol.Required("backup"): bool,
            # missing in the same way as `house.power`
            vol.Optional("look", default=_no_picture): PICTURE,
            # missing in the same way as `house.power`
            vol.Optional("roomModes", default=list): vol.All([ROOM_MODE], vol.Length(max=MOST_MODES), _room_modes),
        },
        _belongs_together,
    )
)


def check(raw: Any) -> Settings:
    """The checked document, or vol.Invalid. Unknown fields are refused, so nothing gets lost in silence."""
    return SCHEMA(raw)
