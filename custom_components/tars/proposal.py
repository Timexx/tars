"""What an AI may propose, and what becomes of it, see docs/ai.md. Only functions: no Home Assistant, no side effects.

A proposal says only what should change, with names instead of ids where people know them. It is applied to the settings
as they are at that moment, and what comes out always passes `settings.check`. Whatever does not fit is a problem, never
a guess, and all problems are told at once.
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from bisect import bisect_left
from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from itertools import combinations
from typing import Any, Final

import probatio as vol

from .const import DAY_END, DAY_START, MODES, PHASES
from .guests.access import BLANK
from .layers.automatic import counts_as_lamp
from .settings import MAX_ITEMS, MAX_ROOMS, Settings, check

VERSION: Final = 1
MOST_BYTES: Final = 200_000
MOST_SAID: Final = 500
MOST_NAME: Final = 80
# a text is cut to its length and this many signs more before anything is done with it: room for those that are dropped
MOST_DROPPED: Final = 300
# so many braces that begin nothing are looked at: an answer in words has a few, and each one costs time
MOST_BROKEN: Final = 50
# the blocks of the page on which the person says yes. Each can be left out.
PARTS: Final = ("rooms", "day", "features")
# what of the proposal belongs to each, in the order it is applied: what a feature may choose depends on the rooms
STEPS: Final = {
    "rooms": ("rooms", "names", "lamps", "hidden"),
    "day": ("day", "modes", "quiet"),
    "features": ("features",),
}
# the parts that stand for themselves, and what of the settings they touch
TOUCHED: Final = {"rooms": ("rooms", "devices", "options"), "day": ("house", "messages")}
FIELDS: Final = ("tars", "say", "rooms", "names", "lamps", "hidden", "day", "modes", "quiet", "features")
ROOM_FIELDS: Final = ("name", "was", "floor", "kind", "devices")
# the kinds of rooms the setup offers, as ROOM_TYPES in frontend/src/setup/page.ts: kind, name, icon
ROOM_KINDS: Final = (
    ("living", "Living room", "mdi:sofa"),
    ("kitchen", "Kitchen", "mdi:pot-steam-outline"),
    ("dining", "Dining area", "mdi:silverware-fork-knife"),
    ("bedroom", "Bedroom", "mdi:bed"),
    ("child", "Child's room", "mdi:baby-face-outline"),
    ("study", "Study", "mdi:desk"),
    ("bath", "Bathroom", "mdi:shower"),
    ("hall", "Hallway", "mdi:door"),
    ("stairs", "Stairs", "mdi:stairs"),
    ("laundry", "Laundry", "mdi:washing-machine"),
    ("garage", "Garage", "mdi:garage-variant"),
    ("outside", "Garden", "mdi:flower-outline"),
)
ICON_OF: Final = {kind: icon for kind, _, icon in ROOM_KINDS}
# what else people and TARS itself give a room of this kind in Home Assistant
KIND_OF: Final = {icon: kind for kind, _, icon in ROOM_KINDS} | {
    "mdi:bed-king-outline": "bedroom",
    "mdi:bed-outline": "bedroom",
    "mdi:sofa-outline": "living",
    "mdi:bathtub-outline": "bath",
}
NO_KIND_ICON: Final = "mdi:home-outline"
DAYS: Final = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
PLANS: Final = {"work": "times on workdays", "free": "times on days off"}
# what no AI may touch, and why
NEVER: Final = {
    "others": "what happens to existing automations is decided by the person in TARS",
    "huepaired": "the Hue Bridge is paired by the person in TARS",
    "backup": "whether a backup is made is decided by the person",
    "startpage": "whether Home Assistant opens with TARS is decided by the person",
    "people": "TARS takes nothing about people from an AI",
    "messages": 'who gets messages is decided by the person. Quiet hours go into "quiet"',
    "guests": 'guests are set up by the person in TARS, only {"features": {"guests": {"on": true}}} can be proposed',
    "camera": "cameras are set up by the person in TARS",
    "cameras": "cameras are set up by the person in TARS",
}


@dataclass(frozen=True, slots=True)
class Option:
    """One thing a feature can be told. `what`: rooms, room, lamps, timer, sensors, number, flag or when."""

    what: str
    about: str
    # the name in the settings, where the proposal has another one
    field: str = ""
    low: int = 0
    high: int = 0


# every feature: what it does, and what of it can be proposed, see docs/features.md
FEATURE_HELP: Final[dict[str, tuple[str, dict[str, Option]]]] = {
    "motion": (
        "Light goes on when somebody comes and off when the room has been empty for a while.",
        {
            "rooms": Option("rooms", "rooms with a motion or presence sensor where this happens"),
            "minutes": Option(
                "number", "minutes without motion until the light goes off, the same for all rooms", low=1, high=240
            ),
            "without": Option("lamps", "lamps of these rooms that stay out of it"),
            "dark": Option("rooms", "rooms without a light sensor that are dark in daytime as well"),
        },
    ),
    "evening": (
        "Switches the chosen lamps on by itself every evening, and off when the night begins.",
        {
            "turn_on": Option("lamps", "lamps that go on in the evening", field="on"),
            "turn_off": Option("lamps", "lamps that go off when the night begins", field="off"),
            "when": Option("when", '"dark": on at sunset. "evening": on when the evening of the day begins'),
        },
    ),
    "follow": (
        "Lamps that are on get warmer and dimmer towards the night. It never switches one on. "
        "Lamps that can only dim do not get warmer.",
        {"lamps": Option("lamps", "lamps that do so no matter who switched them on")},
    ),
    "wake": (
        'Light instead of an alarm: it slowly gets brighter until the time "waking", on workdays and days off.',
        {
            "room": Option("room", "the room where somebody is woken"),
            "lamps": Option("lamps", "the lamps that wake"),
        },
    ),
    "timer": (
        "A device goes off after a time somebody chooses when they need it.",
        {"devices": Option("timer", "sockets without a lamp and media players that may get a timer")},
    ),
    "climate": (
        "Says when a room has been too damp or too dry for long.",
        {
            "rooms": Option("rooms", "rooms with a humidity sensor to watch"),
            "from": Option("number", "good air begins at this humidity, in percent", low=0, high=100),
            "to": Option("number", "and ends at this one", low=0, high=100),
        },
    ),
    "simulation": (
        'Light at believable times while everybody is away. Works while the person has set TARS to "away".',
        {"lamps": Option("lamps", "lamps that can be seen from outside")},
    ),
    "guard": (
        'Tells the person when something moves while everybody is away. Works while TARS is set to "away".',
        {
            "sensors": Option("sensors", "motion, presence, door and window sensors that count"),
            "robot": Option("flag", "ignore motion sensors while a vacuum robot drives"),
            "calm": Option("number", "minutes without motion after leaving until it watches", low=1, high=240),
        },
    ),
    "choreo": ("Lamps come on one group after the other. The person composes this in TARS.", {}),
    "guests": ("Guests control the light of their room with their phone. The person sets this up in TARS.", {}),
    "camera": ("Photos and videos while nobody is at home. The person sets this up in TARS.", {}),
}
WANTED: Final = {
    "lamps": "a lamp or a socket with a lamp in it",
    "timer": "a socket without a lamp or a media player",
    "sensors": "a motion, presence, door or window sensor",
}
NO_ROOM: Final = "is in no room"


class Refused(Exception):
    """It does not fit. Every problem says where it is and what would be right."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


# ------------------------------------------------------------------ small helpers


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


def _fold(name: str) -> str:
    """Two names that people would read as the same. Costs time: once for each name, never once for each room."""
    joined = clean(name).replace("\u200c", "").replace("\u200d", "")
    return unicodedata.normalize("NFC", joined.casefold())


def _by_name(things: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Rooms or floors, to be found by their folded name."""
    found: dict[str, list[dict[str, Any]]] = {}
    for thing in things:
        found.setdefault(_fold(thing["name"]), []).append(thing)
    return found


def _quote(value: Any) -> str:
    """Something from the proposal, to be named in a problem."""
    return json.dumps(clean(str(value), 60), ensure_ascii=False)


def _listed(names: Iterable[str]) -> str:
    return ", ".join(names) or "none"


def _clock(minutes: int) -> str:
    return f"{minutes % 1440 // 60:02}:{minutes % 60:02}"


def _minutes(text: Any) -> int | None:
    if not isinstance(text, str) or not (found := re.fullmatch(r"([0-9]{1,2}):([0-5][0-9])", text)):
        return None
    hour, minute = int(found[1]), int(found[2])
    return hour * 60 + minute if hour < 24 else None


def _is_whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def tidy(value: Any, depth: int = 0) -> Any:
    """A copy that can be saved and sent: half characters are dropped. Nothing a proposal holds is nested deeply."""
    if depth > 10:
        raise Refused(["the proposal is nested too deeply"])
    if isinstance(value, str):
        return value.encode("utf-8", "ignore").decode()
    if isinstance(value, dict):
        return {tidy(str(key), depth + 1): tidy(item, depth + 1) for key, item in value.items()}
    if isinstance(value, list):
        return [tidy(item, depth + 1) for item in value]
    return value


# ------------------------------------------------------------------ devices by the beginning of their id

LONG_ID: Final = re.compile(r"[0-9a-f]{32}")
SHORT_ID: Final = re.compile(r"[0-9a-f]{4,32}")


def seen(inventory: dict[str, Any]) -> list[dict[str, Any]]:
    """The devices an AI is told about and may speak of. Cameras are none of its business, see docs/cameras.md."""
    return [device for device in inventory["devices"] if device["kind"] != "camera"]


def short_ids(inventory: dict[str, Any]) -> dict[str, str]:
    """As much of each id as it takes to tell the devices apart. An AI has to write them again and again."""
    ids = [device["id"] for device in seen(inventory)]
    if not ids or not all(LONG_ID.fullmatch(each) for each in ids):
        return {}
    length = next(n for n in range(4, 33) if len({each[:n] for each in ids}) == len(set(ids)))
    return {each: each[:length] for each in ids}


def shorten(value: Any, short: dict[str, str]) -> Any:
    """The same with short ids, wherever one stands by itself."""
    if isinstance(value, str):
        return short.get(value, value)
    if isinstance(value, dict):
        return {short.get(key, key): shorten(item, short) for key, item in value.items()}
    return [shorten(item, short) for item in value] if isinstance(value, list) else value


# ------------------------------------------------------------------ reading a pasted answer


def read(text: str) -> dict[str, Any]:
    """The one JSON object with "tars" in an answer, which may have words or a code fence around it."""
    if len(text.encode("utf-8", "ignore")) > MOST_BYTES:
        raise Refused([f"the answer is longer than {MOST_BYTES // 1000} kB"])
    found, broken = _objects(text)
    proposals = [each for each in found if "tars" in each]
    if len(proposals) > 1:
        raise Refused(['there is more than one object with "tars" in the answer, only one can be read'])
    if proposals:
        return tidy(proposals[0])
    if broken:
        raise Refused([f"the JSON is incomplete or broken: {broken}"])
    raise Refused(['there is no JSON object with "tars": 1 in the answer'])


def _objects(text: str) -> tuple[list[dict[str, Any]], str]:
    """The outermost JSON objects in a text, and what was wrong with the first that could not be read."""
    decoder = json.JSONDecoder()
    found: list[dict[str, Any]] = []
    broken, tries = "", 0
    at = text.find("{")
    while at >= 0 and tries < MOST_BROKEN:
        try:
            value, end = decoder.raw_decode(text, at)
            found.append(value)
        except json.JSONDecodeError as error:
            tries += 1
            broken = broken or f"{error.msg} in line {error.lineno}, column {error.colno}"
            # never inside what is broken: a piece of a proposal must not pass for the whole one
            end = max(error.pos, at + 1)
        except RecursionError, ValueError:
            return found, broken or "it is nested too deeply or has a number that is too long"
        at = text.find("{", end)
    return found, broken


# ------------------------------------------------------------------ what there is


def _visible(
    settings: Settings, devices: dict[str, Any], device: str, what: str, rooms: Collection[str] | None = None
) -> str | None:
    """Why this device can't be chosen for `what`, or None if it can. The interface offers the same ones."""
    if device not in devices:
        return "there is no such device"
    placed = settings["devices"].get(device, {})
    if placed.get("hidden"):
        return "is hidden"
    if placed.get("room") not in (_room_ids(settings) if rooms is None else rooms):
        return NO_ROOM
    kind, lamp = devices[device]["kind"], counts_as_lamp(devices[device]["entities"]["main"], placed)
    fits = {
        "lamps": kind in ("light", "plug") and lamp,
        "timer": kind in ("plug", "media") and not lamp,
        "sensors": kind in ("motion", "presence", "contact"),
    }[what]
    return None if fits else f"is not {WANTED[what]}"


def _room_ids(settings: Settings) -> set[str]:
    return {room["id"] for room in settings["rooms"]}


def _named_rooms(settings: Settings) -> dict[str, str]:
    """Rooms that can be named, by id. Two with the same name can't."""
    return {same[0]["id"]: same[0]["name"] for same in _by_name(settings["rooms"]).values() if len(same) == 1}


def _room_refs(options: dict[str, Any]) -> set[str]:
    """Every room the options speak of, gone ones as well."""
    guests = options["guests"]
    refs = {*options["motion"]["rooms"], *options["motion"]["dark"], *options["climate"]["rooms"]}
    refs |= {
        *guests["rooms"],
        *guests["shared"],
        *guests["open"],
        *(x for rooms in guests["open"].values() for x in rooms),
    }
    refs |= {moment["room"] for moment in options["choreo"]["moments"]}
    refs |= {room for camera in options["camera"]["cameras"] for room in camera["rooms"]}
    return refs | {options["wake"].get("room", "")}


def _new_id(name: str, used: set[str]) -> str:
    """As newId in frontend/src/setup/page.ts."""
    plain = unicodedata.normalize("NFD", name.lower())
    base = re.sub(r"^_|_$", "", re.sub(r"[^a-z0-9]+", "_", plain)) or "room"
    found, number = base, 2
    while found in used:
        found, number = f"{base}_{number}", number + 1
    return found


# ------------------------------------------------------------------ applying


class _Draft:
    """The settings while a proposal is laid on them. Collects every problem instead of stopping at the first."""

    def __init__(
        self, settings: Settings, inventory: dict[str, Any], proposal: Any, meant: Settings | None = None
    ) -> None:
        self.before = settings
        self.after = copy.deepcopy(settings)
        # the names of the proposal are always those of the whole result, also when only parts of it are taken
        self.meant = self.after if meant is None else meant
        self.inventory, self.proposal = inventory, proposal
        self.devices: dict[str, Any] = {device["id"]: device for device in seen(inventory)}
        self.ids = sorted(self.devices)
        self.problems: list[str] = []
        # what each part made of the settings, before the features came
        self.made: dict[str, Settings] = {}
        # What could not be read is told once, and not again wherever something speaks of it: names of rooms that are
        # already a problem, and whether the rooms, or the places of the devices, are known at all
        self.unclear: set[str] = set()
        self.rooms_known = self.places_known = True

    def problem(self, where: str, what: str) -> None:
        self.problems.append(f"{where}: {what}")

    def fields(self, where: str, given: Any, known: Iterable[str]) -> dict[str, Any]:
        """An object with only these fields. Empty if it is something else."""
        if not isinstance(given, dict):
            self.problem(where, "has to be an object")
            return {}
        for key in given:
            if key not in known:
                self.problem(f"{where}.{clean(key, 40)}", f"there is no such field, use: {_listed(known)}")
        return given

    def items(self, where: str, given: Any, most: int = MAX_ITEMS) -> list[Any]:
        if not isinstance(given, list):
            self.problem(where, "has to be a list")
            return []
        if len(given) > most:
            self.problem(where, f"has more than {most} entries")
            return []
        return given

    def name(self, where: str, given: Any) -> str:
        found = clean(given) if isinstance(given, str) else ""
        # accents alone are no name
        if any(unicodedata.category(char)[0] in "LNPS" for char in found):
            return found
        self.problem(where, "has to be a name")
        return ""

    def device(self, where: str, given: Any) -> str | None:
        if isinstance(given, str) and given in self.devices:
            return given
        same = []
        if isinstance(given, str) and SHORT_ID.fullmatch(given):
            same = self.ids[bisect_left(self.ids, given) : bisect_left(self.ids, f"{given}\uffff")]
        if len(same) == 1:
            return same[0]
        if same:
            self.problem(where, f"{_quote(given)} fits {len(same)} devices, use more of the id")
        else:
            self.problem(where, f"there is no device {_quote(given)}, use the ids of the devices")
        return None

    def device_list(self, where: str, given: list[Any]) -> list[tuple[int, str]]:
        """The known devices of a list, each once, with where it stands."""
        found: dict[str, int] = {}
        for number, item in enumerate(given):
            if (device := self.device(f"{where}[{number}]", item)) is None:
                continue
            if device in found:
                self.problem(f"{where}[{number}]", "is there twice")
            else:
                found[device] = number
        return [(number, device) for device, number in found.items()]

    def placed(self, device: str) -> dict[str, Any]:
        return self.after["devices"].setdefault(device, {})

    # -------------------------------------------------------------- rooms and devices

    def rooms(self, given: Any) -> None:
        """The whole list: what is not in it is gone, and a device that is in no room of it has none."""
        told = len(self.problems)
        items = self.items("rooms", given, MAX_ROOMS)
        if len(self.problems) > told:
            self.rooms_known = self.places_known = False
            return
        rooms: list[dict[str, Any]] = []
        moved: dict[str, str] = {}
        # rooms that say nothing about their devices keep them
        keeping: set[str] = set()
        used = _room_ids(self.before) | _room_refs(self.before["options"])
        self.floors, self.old_rooms = _by_name(self.before["floors"]), _by_name(self.before["rooms"])
        # the names in the new list, with how many rooms have each
        names: Counter[str] = Counter()
        for number, item in enumerate(items):
            where = f"rooms[{number}]"
            fields = self.fields(where, item, ROOM_FIELDS)
            if not isinstance(item, dict):
                self.rooms_known = self.places_known = False
                continue
            room, clear = self._room(where, fields, {room["id"] for room in rooms}, names, used)
            rooms.append(room)
            used.add(room["id"])
            if not clear:
                self.unclear.add(_fold(room["name"]))
            if "devices" not in item:
                keeping.add(room["id"])
                self.places_known &= clear
                continue
            told = len(self.problems)
            devices = self.items(f"{where}.devices", item["devices"])
            self.places_known &= len(self.problems) == told
            for position, device in enumerate(devices):
                spot = f"{where}.devices[{position}]"
                if (device := self.device(spot, device)) is None:
                    # the one that was meant may be in no room only for that reason
                    self.places_known = False
                    continue
                if device in moved:
                    self.problem(spot, f"{_quote(device)} is in two places, a device has one room")
                else:
                    moved[device] = room["id"]
        # a renamed room must not take the name of another one
        for name, times in names.items():
            if times > max(1, len(self.old_rooms.get(name, []))):
                self.problem("rooms", f"{times} rooms are called {_quote(name)}, give each its own name")
                self.unclear.add(name)
        self._move(rooms, moved, keeping)

    def _room(
        self, where: str, item: dict[str, Any], there: set[str], names: Counter[str], used: set[str]
    ) -> tuple[dict[str, Any], bool]:
        """One room of the new list: the one of this name as it is, or a new one. And whether it is clear which one.

        If it is not, a new one stands in for it, so that everything else about it can be looked at as well.
        """
        given, renamed = item.get("name"), "was" in item
        # the name it has now: the one it gets, or the one a renamed room had
        called = item["was"] if renamed else given
        same = self.old_rooms.get(_fold(called), []) if isinstance(called, str) else []
        # a name that is there already is as the person wants it, whatever it is made of
        name = given if any(room["name"] == given for room in same) else self.name(f"{where}.name", given)
        floor = self._floor(f"{where}.floor", item["floor"]) if "floor" in item else None
        kind = item.get("kind")
        if "kind" in item and not (isinstance(kind, str) and kind in ICON_OF):
            self.problem(f"{where}.kind", f"there is no kind {_quote(kind)}, use: {_listed(ICON_OF)}")
            kind = None
        # `counts`: whether the new name can be compared with those of the other rooms
        clear = counts = bool(name)
        if renamed and not same:
            clear = False
            if self.name(f"{where}.was", called):
                old = _listed(room["name"] for room in self.before["rooms"])
                self.problem(f"{where}.was", f"there is no room {_quote(called)}, the rooms are: {old}")
        if len(same) > 1 and not (same := self._one_of(same, called, floor, "floor" in item)):
            clear = counts = False
            # with a floor that does not exist it can't be known, and that is told already
            if floor or "floor" not in item:
                self.problem(f"{where}.name", f"two rooms are called {_quote(called)}, name their floor or rename one")
        if same and same[0]["id"] in there:
            self.problem(f"{where}.name", f"the room {_quote(called)} is there twice")
            same, clear, counts = [], False, False
        if not same and counts and names[_fold(name)]:
            self.problem(f"{where}.name", f"two rooms are called {_quote(name)}, give each its own name")
            clear = counts = False
        if counts:
            names[_fold(name)] += 1
        if same:
            # whoever says which room it was wants exactly this name. Without that, capital letters say nothing
            new_name = {"name": name} if renamed and name else {}
            # its own icon stays, unless it is to be another kind of room than it looks like
            new_icon = {"icon": ICON_OF[kind]} if kind and kind != KIND_OF.get(same[0]["icon"]) else {}
            return copy.deepcopy(same[0]) | new_name | new_icon | ({"floor": floor} if floor else {}), clear
        room = {"id": _new_id(name, used), "name": name, "icon": ICON_OF.get(kind, NO_KIND_ICON), "groups": []}
        # as the setup does it: the lowest floor, but nothing for the garden
        if floor is None and kind != "outside" and self.before["floors"]:
            floor = self.before["floors"][-1]["id"]
        return room | ({"floor": floor} if floor else {}), clear

    @staticmethod
    def _one_of(same: list[dict[str, Any]], called: str, floor: str | None, told: bool) -> list[dict[str, Any]]:
        """The one of several rooms with this name: its floor tells, or else that it is written exactly like this."""
        if told:
            same = [room for room in same if floor and room.get("floor") == floor]
            if len(same) == 1:
                return same
        exactly = [room for room in same if room["name"] == called]
        return exactly if len(exactly) == 1 else []

    def _floor(self, where: str, given: Any) -> str | None:
        same = self.floors.get(_fold(given), []) if isinstance(given, str) else []
        if len(same) == 1:
            return same[0]["id"]
        floors = _listed(floor["name"] for floor in self.before["floors"])
        self.problem(where, f"there is no one floor {_quote(given)}, the floors are: {floors}")
        return None

    def _move(self, rooms: list[dict[str, Any]], moved: dict[str, str], keeping: set[str]) -> None:
        here = {room["id"] for room in rooms}
        was = {device: placed.get("room") for device, placed in self.after["devices"].items()}
        for device, placed in self.after["devices"].items():
            room = placed.get("room")
            if device in moved or room is None:
                continue
            # what TARS can't see any more stays where it is, as long as the room does
            if (device in self.devices and room not in keeping) or room not in here:
                del placed["room"]
        for device, room in moved.items():
            self.placed(device)["room"] = room
        # who leaves a room leaves its groups
        for room in rooms:
            for group in room["groups"]:
                group["devices"] = [
                    device
                    for device in group["devices"]
                    if not (was.get(device) == room["id"] and self.after["devices"][device].get("room") != room["id"])
                ]
        self.after["rooms"] = rooms
        self._forget(_room_ids(self.before) - here)

    def _forget(self, gone: set[str]) -> None:
        """A room that goes takes its place in the options with it. Light moments stay, they are the person's work."""
        options = self.after["options"]
        for feature, field in (("motion", "rooms"), ("motion", "dark"), ("climate", "rooms"), ("guests", "rooms"),
                               ("guests", "shared")):  # fmt: skip
            options[feature][field] = [room for room in options[feature][field] if room not in gone]
        options["guests"]["open"] = {
            room: [other for other in others if other not in gone]
            for room, others in options["guests"]["open"].items()
            if room not in gone
        }
        if options["wake"].get("room") in gone:
            del options["wake"]["room"]
        # no rooms means everything: a camera that loses its last one stops filming instead
        options["camera"]["cameras"] = [
            camera | {"rooms": left}
            for camera in options["camera"]["cameras"]
            if (left := [room for room in camera["rooms"] if room not in gone]) or not camera["rooms"]
        ]

    def names(self, given: Any) -> None:
        if not isinstance(given, dict):
            return self.problem("names", "has to be an object with a name for each id")
        for key, value, device in self._each("names", given):
            now = self.after["devices"].get(device, {}).get("name")
            # a name that is there already is as the person wants it, whatever it is made of
            if now is not None and value == now:
                continue
            name = self.name(f"names.{clean(key, 40)}", value)
            if device and name and clean(now or "") != name:
                self.placed(device)["name"] = name

    def lamps(self, given: Any) -> None:
        if not isinstance(given, dict):
            return self.problem("lamps", "has to be an object with true or false for each id of a socket")
        for key, value, device in self._each("lamps", given):
            if device is None:
                continue
            where = f"lamps.{clean(key, 40)}"
            if self.devices[device]["kind"] != "plug":
                self.problem(where, "is no socket, only a socket can have a lamp in it")
            elif not isinstance(value, bool):
                self.problem(where, "has to be true or false")
            else:
                self.placed(device)["lamp"] = value

    def _each(self, where: str, given: dict[str, Any]) -> Iterable[tuple[str, Any, str | None]]:
        """What is said about each device, and which one it is. Two lengths of an id can be the same device."""
        found: set[str] = set()
        for key, value in given.items():
            device = self.device(where, key)
            if device in found:
                self.problem(f"{where}.{clean(key, 40)}", "is there twice")
            elif device:
                found.add(device)
            yield key, value, device

    def hidden(self, given: Any) -> None:
        """The whole list of what is hidden."""
        hidden = {device for _, device in self.device_list("hidden", self.items("hidden", given))}
        for device, placed in self.after["devices"].items():
            if device in self.devices and device not in hidden and placed.get("hidden"):
                del placed["hidden"]
        for device in sorted(hidden):
            self.placed(device)["hidden"] = True

    # -------------------------------------------------------------- day, modes, quiet

    def day(self, given: Any) -> None:
        day = self.fields("day", given, ("work", "free", "free_days"))
        house, old = self.after["house"], self.before["house"]["plan"]
        plan = house["plan"]
        if "work" in day:
            self._times("work", day["work"])
        # days off without times of their own go along with the workdays
        if not house["freeOwn"] and plan["work"] != old["work"]:
            plan["free"] = dict(plan["work"])
        if "free" in day:
            self._times("free", day["free"])
        if plan != old and plan["free"] != plan["work"]:
            house["freeOwn"] = True
        for kind in PLANS:
            if plan[kind] != old[kind] or house["skip"][kind] != self.before["house"]["skip"][kind]:
                self._order(kind)
        if "free_days" in day:
            self._free_days(day["free_days"])

    def _times(self, kind: str, given: Any) -> None:
        house = self.after["house"]
        times = house["plan"][kind]
        for phase, text in self.fields(f"day.{kind}", given, PHASES).items():
            if phase not in PHASES:
                continue
            if (minutes := _minutes(text)) is None:
                self.problem(f"day.{kind}.{phase}", 'has to be a time such as "06:30"')
                continue
            if text != _clock(times[phase]):
                times[phase] = minutes if minutes >= DAY_START else minutes + 1440
            # a time that was left out happens again once it gets a time
            if phase in house["skip"][kind]:
                both = ("work", "free") if kind == "work" and not house["freeOwn"] else (kind,)
                for each in both:
                    house["skip"][each] = [x for x in house["skip"][each] if x != phase]
                if kind == "free":
                    house["freeOwn"] = True

    def _order(self, kind: str) -> None:
        times, skip = self.after["house"]["plan"][kind], self.after["house"]["skip"][kind]
        happens = [phase for phase in PHASES if phase not in skip]
        for earlier, later in zip(happens, happens[1:], strict=False):
            if times[later] < times[earlier]:
                self.problem(
                    f"day.{kind}",
                    f"{later} ({_clock(times[later])}) is before {earlier} ({_clock(times[earlier])}). "
                    f"The times come in the order {_listed(PHASES)}, give {later} a later time as well",
                )
        # what is left out stands between its neighbours, where it is in nobody's way
        before = DAY_START
        for number, phase in enumerate(PHASES):
            if phase in skip:
                after = next((times[x] for x in PHASES[number + 1 :] if x not in skip), DAY_END)
                times[phase] = max(before, min(times[phase], after))
            before = times[phase]

    def _free_days(self, given: Any) -> None:
        days = self.items("day.free_days", given, len(DAYS))
        for number, day in enumerate(days):
            if day not in DAYS:
                self.problem(f"day.free_days[{number}]", f"there is no day {_quote(day)}, use: {_listed(DAYS)}")
            elif day in days[:number]:
                self.problem(f"day.free_days[{number}]", "is there twice")
        wanted = sorted({DAYS.index(day) for day in days if day in DAYS})
        if wanted != sorted(self.after["house"]["freeDays"]):
            self.after["house"]["freeDays"] = wanted

    def modes(self, given: Any) -> None:
        for mode, on in self.fields("modes", given, MODES).items():
            if mode not in MODES:
                continue
            if not isinstance(on, bool):
                self.problem(f"modes.{mode}", "has to be true or false")
            else:
                self.after["house"]["modes"][mode] = on

    def quiet(self, given: Any) -> None:
        for key, text in self.fields("quiet", given, ("from", "to")).items():
            if key not in ("from", "to"):
                continue
            if (minutes := _minutes(text)) is None:
                self.problem(f"quiet.{key}", 'has to be a time such as "22:00"')
            else:
                self.after["messages"]["quiet"][key] = minutes

    # -------------------------------------------------------------- features

    def features(self, given: Any) -> None:
        self.meant_rooms, self.meant_ids = _by_name(self.meant["rooms"]), _room_ids(self.meant)
        self.named = _named_rooms(self.before)
        self.fitting: dict[str, list[set[str]]] = {}
        for feature, wanted in self.fields("features", given, tuple(FEATURE_HELP)).items():
            if feature in FEATURE_HELP:
                self._feature(feature, wanted)
        climate = self.after["options"]["climate"]
        if climate["from"] >= climate["to"]:
            self.problem("features.climate", f'"from" ({climate["from"]}) has to be below "to" ({climate["to"]})')

    def _feature(self, feature: str, wanted: Any) -> None:
        options = FEATURE_HELP[feature][1]
        if not isinstance(wanted, dict):
            return self.problem(f"features.{feature}", 'has to be an object such as {"on": true}')
        for key, value in wanted.items():
            where = f"features.{feature}.{clean(key, 40)}"
            if key == "on":
                self._switch(feature, where, value)
            elif key in options:
                self._option(feature, where, options[key], options[key].field or key, value)
            elif feature == "camera":
                self.problem(where, "the person sets this up in TARS")
            elif not options:
                self.problem(where, 'the person sets this up in TARS, only "on" can be proposed')
            else:
                self.problem(where, f"there is no such option, use: {_listed(['on', *options])}")

    def _switch(self, feature: str, where: str, on: Any) -> None:
        if not isinstance(on, bool):
            return self.problem(where, "has to be true or false")
        # nobody films a home because an AI said so
        if feature == "camera" and on and not self.before["features"][feature]:
            return self.problem(where, "the person switches this on in TARS")
        # as the interface does it: whoever lets guests in wants the mode for guests as well
        if feature == "guests" and on and not self.after["features"][feature]:
            self.after["house"]["modes"]["guests"] = True
        self.after["features"][feature] = on

    def _option(self, feature: str, where: str, option: Option, field: str, value: Any) -> None:
        options = self.after["options"][feature]
        if option.what == "number":
            if _is_whole(value) and option.low <= value <= option.high:
                options[field] = value
            else:
                self.problem(where, f"has to be a whole number from {option.low} to {option.high}")
        elif option.what == "flag":
            if isinstance(value, bool):
                options[field] = value
            else:
                self.problem(where, "has to be true or false")
        elif option.what == "when":
            if value in ("dark", "evening"):
                options[field] = value
            else:
                self.problem(where, 'has to be "dark" or "evening"')
        elif option.what == "room":
            if (room := self._room_named(where, value)) in _room_ids(self.after):
                options[field] = room
        elif option.what == "rooms":
            self._room_list(options, field, where, value)
        else:
            self._chosen(options, field, where, option.what, value)

    def _room_named(self, where: str, given: Any) -> str | None:
        """The room this name means in the whole result. Without the part "rooms" it may not be there."""
        called = _fold(given) if isinstance(given, str) else None
        same = self.meant_rooms.get(called, []) if called is not None else []
        if len(same) == 1:
            return same[0]["id"]
        if same:
            if called not in self.unclear:
                self.problem(where, f"two rooms are called {_quote(given)}, the person has to rename one in TARS")
        elif self.rooms_known or called is None:
            there = _listed(room["name"] for room in self.meant["rooms"])
            self.problem(where, f"there is no room {_quote(given)}, the rooms are: {there}")
        return None

    def _room_list(self, options: dict[str, Any], field: str, where: str, value: Any) -> None:
        given = self.items(where, value, MAX_ROOMS)
        found: list[str] = []
        for number, name in enumerate(given):
            if (room := self._room_named(f"{where}[{number}]", name)) is None:
                continue
            if room in found:
                self.problem(f"{where}[{number}]", "is there twice")
            else:
                found.append(room)
        self._replace(options, field, given, found, self.named, self.meant_ids, _room_ids(self.after))

    def _chosen(self, options: dict[str, Any], field: str, where: str, what: str, value: Any) -> None:
        if what not in self.fitting:
            self.fitting[what] = [self._fitting(each, what) for each in (self.before, self.meant, self.after)]
        seen, meant, here = self.fitting[what]
        given = self.items(where, value)
        found: list[str] = []
        for number, device in self.device_list(where, given):
            why = _visible(self.meant, self.devices, device, what, self.meant_ids)
            if why is None:
                found.append(device)
            elif why != NO_ROOM or self.places_known:
                self.problem(f"{where}[{number}]", f"{_quote(device)} {why}")
        self._replace(options, field, given, found, seen, meant, here)

    def _fitting(self, settings: Settings, what: str) -> set[str]:
        """Every device that can be chosen for `what` with these settings."""
        rooms = _room_ids(settings)
        return {device for device in self.devices if _visible(settings, self.devices, device, what, rooms) is None}

    def _replace(
        self,
        options: dict[str, Any],
        field: str,
        given: list[Any],
        found: list[str],
        seen: Collection[str],
        meant: Collection[str],
        here: Collection[str],
    ) -> None:
        """The new list. `seen`: what the AI could see, `meant`: what is in the whole result, `here`: in this one."""
        old, new = options[field], [x for x in found if x in here]
        # nothing of it is there when the rooms were left out: then the list stays as it is
        if given and not new:
            return
        # What the AI could not see it can't have meant to take out. And what is not there any more in the whole result
        # it could not name: if that stays after all, it stays in the list as well.
        chosen = set(new)
        new += [x for x in old if x not in chosen and (x not in seen or (x in here and x not in meant))]
        # the order says nothing
        if set(new) != set(old):
            options[field] = new


def _draft(settings: Settings, inventory: dict[str, Any], proposal: Any) -> _Draft:
    """The whole proposal, laid on the settings."""
    draft = _Draft(settings, inventory, proposal)
    if not isinstance(proposal, dict):
        draft.problems.append("the proposal has to be one JSON object")
        return draft
    for key in proposal:
        if key in FIELDS:
            continue
        if why := NEVER.get(key.replace("_", "").lower()):
            draft.problem(clean(key, 40), f"is refused: {why}")
        else:
            draft.problem(clean(key, 40), f"there is no such field, use: {_listed(FIELDS)}")
    if not _is_whole(proposal.get("tars")) or proposal["tars"] != VERSION:
        draft.problem("tars", f"has to be {VERSION}")
    if not isinstance(proposal.get("say", ""), str):
        draft.problem("say", "has to be a short text")
    for part, fields in STEPS.items():
        for field in fields:
            if field in proposal:
                getattr(draft, field)(proposal[field])
        draft.made[part] = copy.deepcopy({key: draft.after[key] for key in TOUCHED.get(part, ())})
    return draft


def _taken(whole: _Draft, parts: Collection[str]) -> Settings:
    """The settings with only these parts. What the proposal means is known by now, this only decides what is taken."""
    if all(part in parts for part in PARTS):
        return whole.after
    draft = _Draft(whole.before, whole.inventory, whole.proposal, whole.after)
    for part in TOUCHED:
        if part in parts:
            draft.after |= copy.deepcopy(whole.made[part])
    if "features" in parts and "features" in whole.proposal:
        draft.features(whole.proposal["features"])
    return draft.after


def _checked(settings: Settings) -> list[str]:
    """What `settings.check` has against it. Only where and what kind, never a value."""
    try:
        check(copy.deepcopy(settings))
    except vol.Invalid as error:
        where = ".".join(str(step) for step in error.path[:2]) or "the settings"
        return [f"{where}: the result would not fit together ({error.error_message})"]
    return []


def _whole(settings: Settings, inventory: dict[str, Any], proposal: Any) -> _Draft:
    """The whole proposal, if it fits. Raises `Refused` with everything that is wrong with it."""
    proposal = tidy(proposal)
    if len(json.dumps(proposal, ensure_ascii=False, default=str).encode()) > MOST_BYTES:
        raise Refused([f"the proposal is longer than {MOST_BYTES // 1000} kB"])
    draft = _draft(settings, inventory, proposal)
    if found := draft.problems or _checked(draft.after):
        raise Refused(found)
    return draft


def problems(settings: Settings, inventory: dict[str, Any], proposal: Any) -> list[str]:
    """Everything that is wrong with it, or nothing."""
    try:
        _whole(settings, inventory, proposal)
    except Refused as refused:
        return refused.problems
    return []


def apply(settings: Settings, inventory: dict[str, Any], proposal: Any, parts: Iterable[str] = PARTS) -> Settings:
    """The settings with these parts of the proposal. Raises `Refused` if the proposal does not fit as a whole.

    What only the parts that are left out would have brought, such as a new room a feature speaks of, is left out too.
    """
    after = _taken(_whole(settings, inventory, proposal), set(parts))
    if found := _checked(after):
        raise Refused(found)
    return after


def ways(settings: Settings, inventory: dict[str, Any], proposal: Any) -> dict[tuple[str, ...], Settings]:
    """Every choice of parts a person has, with the settings it leads to. Raises `Refused` like `apply`.

    First the smallest choice that leads to the same as all parts, then every other one out of its parts. A part that
    changes nothing is in none, and without any change there is no choice at all.
    """
    whole = _whole(settings, inventory, proposal)
    needed: tuple[str, ...] = PARTS
    for part in PARTS:
        less = tuple(each for each in needed if each != part)
        if _taken(whole, less) == whole.after:
            needed = less
    found: dict[tuple[str, ...], Settings] = {}
    for many in range(len(needed), 0, -1):
        for parts in combinations(needed, many):
            found[parts] = whole.after if parts == needed else _taken(whole, parts)
            if parts != needed and (wrong := _checked(found[parts])):
                raise Refused(wrong)
    return found


def said(proposal: dict[str, Any]) -> str:
    """The sentence of the AI, cut to its length."""
    return clean(proposal.get("say", ""), MOST_SAID)


# ------------------------------------------------------------------ the settings in the form of a proposal


def present(settings: Settings, inventory: dict[str, Any]) -> dict[str, Any]:
    """What is set now, as a proposal that changes nothing. Only what an AI may see."""
    devices = {device["id"]: device for device in seen(inventory)}
    placed = {device: values for device, values in settings["devices"].items() if device in devices}
    house = settings["house"]
    return {
        "tars": VERSION,
        "rooms": [_present_room(settings, room, placed) for room in settings["rooms"]],
        "names": {device: values["name"] for device, values in placed.items() if "name" in values},
        "lamps": {
            device: counts_as_lamp(devices[device]["entities"]["main"], values)
            for device, values in placed.items()
            # one of Hue is a lamp as long as nobody says something else, and that has to be known
            if devices[device]["kind"] == "plug" and ("lamp" in values or counts_as_lamp(devices[device]["entities"]["main"], {}))
        },
        "hidden": [device for device, values in placed.items() if values.get("hidden")],
        "day": {
            **{
                kind: {p: _clock(house["plan"][kind][p]) for p in PHASES if p not in house["skip"][kind]}
                for kind in PLANS
            },
            "free_days": [DAYS[day] for day in house["freeDays"]],
        },
        "modes": dict(house["modes"]),
        "quiet": {key: _clock(value) for key, value in settings["messages"]["quiet"].items()},
        "features": {feature: _present_feature(settings, devices, feature) for feature in FEATURE_HELP},
    }


def _present_room(settings: Settings, room: dict[str, Any], placed: dict[str, Any]) -> dict[str, Any]:
    floors = {floor["id"]: floor["name"] for floor in settings["floors"]}
    shown: dict[str, Any] = {"name": room["name"]}
    if room.get("floor") in floors:
        shown["floor"] = floors[room["floor"]]
    if room["icon"] in KIND_OF:
        shown["kind"] = KIND_OF[room["icon"]]
    shown["devices"] = [device for device, values in placed.items() if values.get("room") == room["id"]]
    return shown


def _present_feature(settings: Settings, devices: dict[str, Any], feature: str) -> dict[str, Any]:
    options, rooms = settings["options"].get(feature, {}), _named_rooms(settings)
    shown: dict[str, Any] = {"on": settings["features"][feature]}
    for key, option in FEATURE_HELP[feature][1].items():
        value = options.get(option.field or key)
        if option.what == "rooms":
            shown[key] = [rooms[room] for room in value if room in rooms]
        elif option.what == "room":
            if value in rooms:
                shown[key] = rooms[value]
        elif option.what in WANTED:
            shown[key] = [device for device in value if _visible(settings, devices, device, option.what) is None]
        else:
            shown[key] = value
    return shown


# ------------------------------------------------------------------ what would change, in words


def words(before: Settings, after: Settings, inventory: dict[str, Any], proposal: dict[str, Any]) -> list[str]:
    """For the AI: a few short phrases. Only about what it may see."""
    found = [
        *_room_words(before, after),
        *_device_words(before, after, _seen_names(after, inventory), inventory),
        *_day_words(before, after),
        *_feature_words(before, after, proposal.get("features", {}), _seen_names(after, inventory)),
    ]
    return found or ["nothing would change"]


def _seen_names(settings: Settings, inventory: dict[str, Any]) -> dict[str, str]:
    placed = settings["devices"]
    return {device["id"]: placed.get(device["id"], {}).get("name") or device["name"] for device in seen(inventory)}


def _room_words(before: Settings, after: Settings) -> list[str]:
    old = {room["id"]: room for room in before["rooms"]}
    new = {room["id"]: room for room in after["rooms"]}
    found = []
    if added := [room["name"] for key, room in new.items() if key not in old]:
        found.append(f"new rooms: {_listed(added)}")
    if gone := [room["name"] for key, room in old.items() if key not in new]:
        found.append(f"rooms that go away: {_listed(gone)}")
    if renamed := [f"{old[key]['name']} is now {room['name']}" for key, room in new.items()
                   if key in old and old[key]["name"] != room["name"]]:  # fmt: skip
        found.append(f"renamed: {_listed(renamed)}")
    if kinds := [room["name"] for key, room in new.items() if key in old and room["icon"] != old[key]["icon"]]:
        found.append(f"another kind of room: {_listed(kinds)}")
    if moved := [
        room["name"] for key, room in new.items() if key in old and room.get("floor") != old[key].get("floor")
    ]:
        found.append(f"on another floor: {_listed(moved)}")
    return found


def _device_words(
    before: Settings, after: Settings, names: dict[str, str], inventory: dict[str, Any]
) -> list[str]:
    """Which ones, so that a wrong id is noticed."""
    entities = {device["id"]: device["entities"]["main"] for device in inventory["devices"]}
    rooms = {room["id"]: room["name"] for room in after["rooms"]}
    changes: dict[str, list[str]] = {}
    for device, name in names.items():
        old, new = before["devices"].get(device, {}), after["devices"].get(device, {})
        if old.get("room") != new.get("room"):
            changes.setdefault(
                f"now in {rooms[new['room']]}" if new.get("room") in rooms else "without a room", []
            ).append(name)
        if old.get("name") != new.get("name"):
            changes.setdefault("devices with another name", []).append(name)
        was, now = (counts_as_lamp(entities.get(device, ""), placed) for placed in (old, new))
        if was != now:
            changes.setdefault(
                "sockets that count as a lamp" if now else "sockets that count as no lamp", []
            ).append(name)
        if bool(old.get("hidden")) != bool(new.get("hidden")):
            changes.setdefault("hidden from now on" if new.get("hidden") else "shown again", []).append(name)
    return [f"{what}: {_some(some)}" for what, some in changes.items()]


def _day_words(before: Settings, after: Settings) -> list[str]:
    old, new = before["house"], after["house"]
    found = []
    for kind, label in PLANS.items():
        times = [
            f"{phase} {_clock(new['plan'][kind][phase])}"
            for phase in PHASES
            if phase not in new["skip"][kind]
            and (old["plan"][kind][phase] != new["plan"][kind][phase] or phase in old["skip"][kind])
        ]
        if times:
            found.append(f"{label}: {_listed(times)}")
    if old["freeDays"] != new["freeDays"]:
        found.append(f"these days are off now: {_listed(DAYS[day] for day in new['freeDays'])}")
    found += [
        f"mode {mode} {'can' if on else 'can no longer'} be chosen"
        for mode, on in new["modes"].items()
        if old["modes"][mode] != on
    ]
    quiet = after["messages"]["quiet"]
    if before["messages"]["quiet"] != quiet:
        found.append(f"quiet hours {_clock(quiet['from'])} to {_clock(quiet['to'])}")
    return found


def _feature_words(before: Settings, after: Settings, proposed: dict[str, Any], names: dict[str, str]) -> list[str]:
    rooms = {room["id"]: room["name"] for room in (*before["rooms"], *after["rooms"])}
    found = []
    for feature in FEATURE_HELP:
        if before["features"][feature] != (on := after["features"][feature]):
            found.append(f"{feature} switched {'on' if on else 'off'}")
        starts = on and not before["features"][feature]
        old, new = before["options"].get(feature, {}), after["options"].get(feature, {})
        # only what was proposed: what else changes may be none of an AI's business
        options = FEATURE_HELP[feature][1]
        # a feature that goes on works with everything that was chosen for it before
        for key in options if starts else proposed.get(feature, {}):
            if key not in options:
                continue
            was, now = old.get(options[key].field or key), new.get(options[key].field or key)
            if starts and isinstance(now, list):
                called = rooms if options[key].what == "rooms" else names
                found.append(f"{feature} works with {key}: {_some([called[x] for x in now if x in called])}")
                continue
            if was == now:
                continue
            if options[key].what == "room":
                found.append(f"{feature}: {key} is now {rooms.get(now, now)}")
            elif not isinstance(now, list):
                found.append(f"{feature}: {key} is now {json.dumps(now)}")
            else:
                called = rooms if options[key].what == "rooms" else names
                for word, some in (
                    ("added", [x for x in now if x not in was]),
                    ("taken out", [x for x in was if x not in now]),
                ):
                    if some := [called[x] for x in some if x in called]:
                        found.append(f"{feature}: {word} in {key}: {_some(some)}")
    return found


def _some(names: list[str]) -> str:
    return _listed(names) if len(names) <= 6 else f"{_listed(names[:5])} and {len(names) - 5} more"
