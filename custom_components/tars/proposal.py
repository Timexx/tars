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

from .const import DAY_END, DAY_START, HOLDS, LANGUAGES, MODES, PHASES, PICTURES, POWERS
from .layers.automatic import counts_as_lamp
from .plain import by_name, clean, clock, fold, is_whole, listed, minutes_of, quote
from .proposal_forms import (
    BOTH,
    GONE,
    LIGHT_OF_THE_DAY,
    MESSAGES,
    MONTHS,
    MORNING,
    MOTION_ROOM,
    SAVED,
    SECRET,
    SKIP,
    UP,
    WAKE_LAMP,
    Choice,
    Each,
    Flag,
    Form,
    Number,
    People,
    Rooms,
    Seen,
    Words,
    fresh,
    labels,
    show_mode,
    show_moment,
    take_mode,
    take_moment,
)
from .settings import MAX_ITEMS, MAX_ROOMS, Settings, check

VERSION: Final = 1
MOST_BYTES: Final = 200_000
MOST_SAID: Final = 500
# so many braces that begin nothing are looked at: an answer in words has a few, and each one costs time
MOST_BROKEN: Final = 50
# the blocks of the page on which the person says yes. Each can be left out.
PARTS: Final = ("rooms", "day", "features", "moments", "page")
# what of the proposal belongs to each, in the order it is applied: what a feature may choose depends on the rooms
STEPS: Final = {
    "rooms": ("rooms", "names", "lamps", "hidden", "places"),
    "day": ("day", "modes", "quiet", "messages"),
    "features": ("features",),
    "moments": ("moments", "room_modes"),
    "page": ("picture", "language", "scenes"),
}
# the parts that stand for themselves, and what of the settings they touch
TOUCHED: Final = {
    "rooms": ("rooms", "devices", "options"),
    "day": ("house", "messages"),
    "page": ("look", "language", "scenes"),
}
# What a proposal does to the scenes stands beside the settings until it is taken: they are kept elsewhere
SCENES: Final = "scenes"
FIELDS: Final = ("tars", "say", *(field for fields in STEPS.values() for field in fields))
ROOM_FIELDS: Final = ("name", "was", "floor", "kind", "devices", "groups")
DAY_FIELDS: Final = ("work", "free", "free_days", "light", "hold", "power", "dusk", "up")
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
    "people": 'who lives here is none of an AI\'s business. Who gets which messages goes into "messages"',
    "guests": 'how guest access works goes into "features", "guests". Whom to invite is decided by the person',
    "camera": 'goes into "features", "camera"',
    "cameras": 'goes into "features", "camera"',
    "extras": "an extra is switched on by the person, who reads first what it does",
}
# people, guests and cameras: an AI may only see and set this once the person has allowed it
NOT_ALLOWED: Final = (
    'the person has to allow this first, in TARS under "AI access": "People, guests and cameras". Ask them to, then read again'
)


@dataclass(frozen=True, slots=True)
class Option:
    """One thing a feature can be told. `what`: rooms, room, lamps, timer, sensors, number, flag, when or form."""

    what: str
    about: str
    # the name in the settings, where the proposal has another one
    field: str = ""
    low: int = 0
    high: int = 0
    # the finer ones have a form of their own, and null takes them away
    form: Form | None = None
    # only with people, guests and cameras
    private: bool = False


def _finer(about: str, form: Form, field: str = "", private: bool = False) -> Option:
    return Option("form", about, field=field, form=form, private=private)


# every feature: what it does, and what of it can be proposed, see docs/features.md
FEATURE_HELP: Final[dict[str, tuple[str, dict[str, Option]]]] = {
    "motion": (
        "Light goes on when somebody comes and off when the room has been empty for a while.",
        {
            "rooms": Option("rooms", "rooms with a motion or presence sensor where this happens"),
            "minutes": Option(
                "number", "minutes without motion until the light goes off, for every room that has no time of its own", low=1, high=240
            ),
            "without": Option("lamps", "lamps of these rooms that stay out of it"),
            "dark": Option("rooms", "rooms without a light sensor that are dark in daytime as well"),
            "each": _finer(
                'what is different in one room, by its name, each field can be left out: {"Kitchen": {"after": seconds until it goes off '
                '(5-14400), "lux": dark below this, "bright": off again above this much daylight, "empty": true (light set by hand ends when '
                'the room is empty), "back": {"minutes": 20, "with": "Living room"} (light set by hand gives way while somebody is there and '
                'comes back afterwards, at most after so many minutes, and only while there is light in that other room), "away": true (also '
                'while everybody is away)}}. null for a room: like all others',
                Each("room", MOTION_ROOM),
            ),
        },
    ),
    "evening": (
        "Switches the chosen lamps on by itself every evening, and off when the night begins.",
        {
            "turn_on": Option("lamps", "lamps that go on in the evening", field="on"),
            "turn_off": Option("lamps", "lamps that go off when the night begins", field="off"),
            "when": Option("when", '"dark": on at sunset. "evening": on when the evening of the day begins'),
            "level": _finer("always this bright, in percent. null: as bright as the evening of the day", Number(1, 100)),
            "until": _finer(
                'turn_on goes off at a time of its own: {"work": "23:00", "free": "00:30"}, before a workday and before a day off. null: with the night',
                BOTH,
            ),
            "morning": _finer(
                'the same light before the day begins: {"from": "05:30", "until": "light" or a time, "lamps": [ids out of turn_on]}. null: none',
                MORNING,
            ),
            "off_at": _finer(
                'everything in turn_off goes off at this time, also what somebody has switched on by hand: {"work": "23:30", "free": "01:00"}. '
                "null: when the night begins",
                BOTH,
                field="offAt",
            ),
        },
    ),
    "follow": (
        "Lamps that are on get warmer and dimmer towards the night. It never switches one on. "
        "Lamps that can only dim do not get warmer.",
        {"lamps": Option("lamps", "lamps that do so no matter who switched them on")},
    ),
    "wake": (
        'Light instead of an alarm: it slowly gets brighter until the time "waking", or from then on, on workdays and days off.',
        {
            "room": Option("room", "the room where somebody is woken"),
            "lamps": Option("lamps", "the lamps that wake"),
            "each": _finer(
                'which lamp comes later or stays darker: {"<id>": {"after": minutes after the first one (1-19), "most": percent}}. null: like the others',
                Each("lamps", WAKE_LAMP, keeps=False),
            ),
            "before": _finer(
                'minutes before the time "waking" at which it begins, 1 to 60, and at "waking" it is fully bright. 0: it only begins '
                'at "waking" and is fully bright 20 minutes later. null: 20',
                Number(0, 60),
            ),
            "stays": _finer("minutes after it is fully bright until they go off, 5 to 240. null: an hour", Number(5, 240)),
            "home": _finer("true: not while nobody is at home", Flag(mark=True)),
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
    "choreo": ('Lamps come on one group after the other. What they do goes into "moments".', {}),
    "guests": (
        "Guests control the light of their room with their phone. The person invites them in TARS.",
        {
            "rooms": _finer("the rooms guests sleep in", Rooms(), private=True),
            "shared": _finer("other rooms whose light they may switch", Rooms(), private=True),
            "open": _finer(
                'rooms without a door to a room for guests, which stay dark while they sleep: {"Study": ["Kitchen"]}', Each("room", Rooms()), private=True
            ),
            "wifi": _finer("the name of the Wi-Fi for guests. What it is now is not told. Never a password", Words(32, secret=True), private=True),
        },
    ),
    "camera": (
        "Photos and videos when something moves. An AI never sees any of them.",
        {
            "cameras": _finer(
                'which ones film: {"<id of a camera>": ["Hallway"]}, only what moves in these rooms, an empty list for everything. null: it does not film',
                Each("camera", Rooms(), listing="rooms"),
                private=True,
            ),
            "watch": _finer("true: while TARS watches over the house", Flag(), private=True),
            "empty": _finer("true: whenever nobody is at home", Flag(), private=True),
            "sound": _finer("true: videos with sound", Flag(), private=True),
            "people": _finer("who may see the cameras besides administrators, by name", People(), private=True),
            "months": _finer("recordings are deleted after so many months: 1, 3, 6 or 12. 0: never", MONTHS, private=True),
        },
    ),
}
WANTED: Final = {
    "lamps": "a lamp or a socket with a lamp in it",
    "timer": "a socket without a lamp or a media player",
    "sensors": "a motion, presence, door or window sensor",
    "camera": "a camera outside of bedrooms and bathrooms, those only the person can choose",
}
# as PRIVATE_ICONS and PRIVATE_NAMES in frontend/src/core/model.ts: nobody films where people sleep or wash without saying so
PRIVATE_ICON: Final = re.compile(r"bed|baby|shower|bath|toilet")
PRIVATE_NAME: Final = re.compile(
    r"bed ?room|bath|shower|toilet|nursery|\bwc\b|\bbad\b|badezimmer|schlafzimmer|kinderzimmer|dusche", re.IGNORECASE
)
NO_ROOM: Final = "is in no room"


class Refused(Exception):
    """It does not fit. Every problem says where it is and what would be right."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


# ------------------------------------------------------------------ small helpers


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
    """The devices an AI is told about and may speak of. Cameras only if the person has allowed it, see docs/cameras.md."""
    return [device for device in inventory["devices"] if device["kind"] != "camera" or inventory.get("whole")]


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
        "camera": kind == "camera" and not _is_private(settings, placed["room"]),
    }[what]
    return None if fits else f"is not {WANTED[what]}"


def _is_private(settings: Settings, room: str) -> bool:
    return any(
        each["id"] == room and bool(PRIVATE_ICON.search(each["icon"]) or PRIVATE_NAME.search(each["name"]))
        for each in settings["rooms"]
    )


def _seen(settings: Settings, inventory: dict[str, Any]) -> Seen:
    """What an AI knows of a home that is set up like this."""
    devices, rooms = {device["id"]: device for device in seen(inventory)}, _room_ids(settings)
    people = by_name(inventory.get("people", ()) if inventory.get("whole") else ())
    return Seen(
        devices,
        _named_rooms(settings),
        {same[0]["id"]: same[0]["name"] for same in people.values() if len(same) == 1},
        lambda device, what: _visible(settings, devices, device, what, rooms) is None,
    )


def _room_ids(settings: Settings) -> set[str]:
    return {room["id"] for room in settings["rooms"]}


def _named_rooms(settings: Settings) -> dict[str, str]:
    """Rooms that can be named, by id. Two with the same name can't."""
    return {same[0]["id"]: same[0]["name"] for same in by_name(settings["rooms"]).values() if len(same) == 1}


def _room_refs(settings: Settings) -> set[str]:
    """Every room the settings speak of, gone ones as well."""
    options = settings["options"]
    guests = options["guests"]
    refs = {*options["motion"]["rooms"], *options["motion"]["dark"], *options["climate"]["rooms"]}
    refs |= {
        *guests["rooms"],
        *guests["shared"],
        *guests["open"],
        *(x for rooms in guests["open"].values() for x in rooms),
    }
    refs |= {*options["motion"]["each"]}
    refs |= {own["back"]["with"] for own in options["motion"]["each"].values() if "with" in own.get("back", {})}
    refs |= {moment["room"] for moment in options["choreo"]["moments"]}
    refs |= {room for camera in options["camera"]["cameras"] for room in camera["rooms"]}
    refs |= {mode["room"] for mode in settings["roomModes"]} | {*settings["house"].get("up", {}).get("rooms", ())}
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
        # only some parts of it are taken: what they speak of can be missing without anybody being wrong
        self.partly = meant is not None
        self.whole = bool(inventory.get("whole"))
        self.seen = _seen(settings, inventory)
        self.fitting: dict[str, list[set[str]]] = {}
        self._rooms: tuple[dict[str, list[dict[str, Any]]], set[str]] | None = None

    def problem(self, where: str, what: str) -> None:
        self.problems.append(f"{where}: {what}")

    def fields(self, where: str, given: Any, known: Iterable[str]) -> dict[str, Any]:
        """An object with only these fields. Empty if it is something else."""
        if not isinstance(given, dict):
            self.problem(where, "has to be an object")
            return {}
        for key in given:
            if key not in known:
                self.problem(f"{where}.{clean(key, 40)}", f"there is no such field, use: {listed(known)}")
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
            self.problem(where, f"{quote(given)} fits {len(same)} devices, use more of the id")
        else:
            self.problem(where, f"there is no device {quote(given)}, use the ids of the devices")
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
        groups: dict[str, tuple[str, Any]] = {}
        # rooms that say nothing about their devices keep them
        keeping: set[str] = set()
        used = _room_ids(self.before) | _room_refs(self.before)
        self.floors, self.old_rooms = by_name(self.before["floors"]), by_name(self.before["rooms"])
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
                self.unclear.add(fold(room["name"]))
            if "groups" in item:
                groups[room["id"]] = (f"{where}.groups", item["groups"])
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
                    self.problem(spot, f"{quote(device)} is in two places, a device has one room")
                else:
                    moved[device] = room["id"]
        # a renamed room must not take the name of another one
        for name, times in names.items():
            if times > max(1, len(self.old_rooms.get(name, []))):
                self.problem("rooms", f"{times} rooms are called {quote(name)}, give each its own name")
                self.unclear.add(name)
        self._move(rooms, moved, keeping)
        for room in self.after["rooms"]:
            if room["id"] in groups:
                self._groups(room, *groups[room["id"]])

    def _groups(self, room: dict[str, Any], where: str, given: Any) -> None:
        """The whole list: lamps of a room that people see together, by the name of their group."""
        if not isinstance(given, dict):
            return self.problem(where, 'has to be an object such as {"Sofa corner": ["<id>"]}')
        old = {fold(label): group for label, group in zip(labels(room["groups"]), room["groups"], strict=True)}
        groups, used = [], {group["id"] for group in room["groups"]}
        for key, devices in given.items():
            spot = f"{where}.{clean(key, 40)}"
            was = old.get(fold(key))
            name = was["name"] if was else self.name(spot, key)
            found = []
            for number, device in self.device_list(spot, self.items(spot, devices)):
                if self.after["devices"].get(device, {}).get("room") == room["id"]:
                    found.append(device)
                elif self.places_known:
                    self.problem(f"{spot}[{number}]", f"{quote(device)} is not in this room")
            if not name:
                continue
            # what an AI could not see it can't have meant to take out
            found += [device for device in (was["devices"] if was else ()) if device not in self.devices]
            ident = was["id"] if was else fresh("group_", used)
            used.add(ident)
            if was and set(found) == set(was["devices"]):
                groups.append(was)
            elif found:
                groups.append({"id": ident, "name": name, "devices": found})
        room["groups"] = groups

    def _room(
        self, where: str, item: dict[str, Any], there: set[str], names: Counter[str], used: set[str]
    ) -> tuple[dict[str, Any], bool]:
        """One room of the new list: the one of this name as it is, or a new one. And whether it is clear which one.

        If it is not, a new one stands in for it, so that everything else about it can be looked at as well.
        """
        given, renamed = item.get("name"), "was" in item
        # the name it has now: the one it gets, or the one a renamed room had
        called = item["was"] if renamed else given
        same = self.old_rooms.get(fold(called), []) if isinstance(called, str) else []
        # a name that is there already is as the person wants it, whatever it is made of
        name = given if any(room["name"] == given for room in same) else self.name(f"{where}.name", given)
        floor = self._floor(f"{where}.floor", item["floor"]) if "floor" in item else None
        kind = item.get("kind")
        if "kind" in item and not (isinstance(kind, str) and kind in ICON_OF):
            self.problem(f"{where}.kind", f"there is no kind {quote(kind)}, use: {listed(ICON_OF)}")
            kind = None
        # `counts`: whether the new name can be compared with those of the other rooms
        clear = counts = bool(name)
        if renamed and not same:
            clear = False
            if self.name(f"{where}.was", called):
                old = listed(room["name"] for room in self.before["rooms"])
                self.problem(f"{where}.was", f"there is no room {quote(called)}, the rooms are: {old}")
        if len(same) > 1 and not (same := self._one_of(same, called, floor, "floor" in item)):
            clear = counts = False
            # with a floor that does not exist it can't be known, and that is told already
            if floor or "floor" not in item:
                self.problem(f"{where}.name", f"two rooms are called {quote(called)}, name their floor or rename one")
        if same and same[0]["id"] in there:
            self.problem(f"{where}.name", f"the room {quote(called)} is there twice")
            same, clear, counts = [], False, False
        if not same and counts and names[fold(name)]:
            self.problem(f"{where}.name", f"two rooms are called {quote(name)}, give each its own name")
            clear = counts = False
        if counts:
            names[fold(name)] += 1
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
        same = self.floors.get(fold(given), []) if isinstance(given, str) else []
        if len(same) == 1:
            return same[0]["id"]
        floors = listed(floor["name"] for floor in self.before["floors"])
        self.problem(where, f"there is no one floor {quote(given)}, the floors are: {floors}")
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
        options["motion"]["each"] = {room: own for room, own in options["motion"]["each"].items() if room not in gone}
        for own in options["motion"]["each"].values():
            if own.get("back", {}).get("with") in gone:
                del own["back"]["with"]
        if up := self.after["house"].get("up"):
            up["rooms"] = [room for room in up["rooms"] if room not in gone]
            if not up["rooms"]:
                del self.after["house"]["up"]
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

    def places(self, given: Any) -> None:
        """Where a lamp is in the picture of its room, in percent from the left and from above."""
        if not isinstance(given, dict):
            return self.problem("places", 'has to be an object such as {"<id>": [50, 20]}')
        for key, value, device in self._each("places", given):
            if device is None:
                continue
            if isinstance(value, list) and len(value) == 2 and all(is_whole(each) and 0 <= each <= 100 for each in value):
                self.placed(device)["at"] = value
            else:
                self.problem(f"places.{clean(key, 40)}", "has to be two whole numbers from 0 to 100: from the left, from above")

    # -------------------------------------------------------------- what the forms ask

    def _known_rooms(self) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
        """The rooms of the whole result by name, and their ids. They are known once the part "rooms" is through."""
        if self._rooms is None:
            self._rooms = by_name(self.meant["rooms"]), _room_ids(self.meant)
        return self._rooms

    def is_here(self, room: str) -> bool:
        """Whether this room is there with the parts that are taken."""
        return any(each["id"] == room for each in self.after["rooms"])

    def has(self, of: str, each: str) -> bool:
        if of == "person":
            return True
        return self.is_here(each) if of == "room" else each in self._fits(of)[2]

    def person(self, where: str, given: Any) -> str | None:
        called = fold(given) if isinstance(given, str) else None
        same = [person for person, name in self.seen.people.items() if fold(name) == called]
        if len(same) == 1:
            return same[0]
        self.problem(where, f"there is no one person {quote(given)}, there are: {listed(self.seen.people.values())}")
        return None

    def device_for(self, where: str, given: Any, what: str) -> str | None:
        """A device that can be chosen for this, in the whole result."""
        if (device := self.device(where, given)) is None:
            return None
        if (why := _visible(self.meant, self.devices, device, what, self._known_rooms()[1])) is None:
            return device
        if why != NO_ROOM or self.places_known:
            self.problem(where, f"{quote(device)} {why}")
        return None

    def _listing(self, old: list[str], take: Any) -> Any:
        told, holder = len(self.problems), {"list": list(old)}
        take(holder)
        return SKIP if len(self.problems) > told else holder["list"]

    def room_list(self, where: str, given: Any, old: list[str]) -> Any:
        return self._listing(old, lambda holder: self._room_list(holder, "list", where, given))

    def chosen(self, where: str, what: str, given: Any, old: list[str]) -> Any:
        return self._listing(old, lambda holder: self._chosen(holder, "list", where, what, given))

    def _formed(self, holder: dict[str, Any], field: str, where: str, form: Form, given: Any, needed: bool = False) -> None:
        """One of the finer settings. null takes it away, unless it has to be there."""
        if given is None and not needed:
            if isinstance(form, Each) and form.keeps:
                holder[field] = {}
            else:
                holder.pop(field, None)
        elif (taken := form.take(self, where, given, holder.get(field))) is GONE:
            holder.pop(field, None)
        elif taken is not SKIP:
            holder[field] = taken

    # -------------------------------------------------------------- day, modes, quiet

    def day(self, given: Any) -> None:
        day = self.fields("day", given, DAY_FIELDS)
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
        for field, name, form, needed in (
            ("light", "curve", LIGHT_OF_THE_DAY, True),
            ("hold", "hold", Choice(*HOLDS), True),
            ("power", "power", Choice(*POWERS), True),
            ("dusk", "dusk", Flag(), True),
            ("up", "up", UP, False),
        ):
            if field in day:
                self._formed(house, name, f"day.{field}", form, day[field], needed)
        if "up" in house and not house["up"]["rooms"]:
            del house["up"]

    def _times(self, kind: str, given: Any) -> None:
        house = self.after["house"]
        times = house["plan"][kind]
        for phase, text in self.fields(f"day.{kind}", given, PHASES).items():
            if phase not in PHASES:
                continue
            both = ("work", "free") if kind == "work" and not house["freeOwn"] else (kind,)
            if text is None:
                for each in both:
                    if phase not in house["skip"][each]:
                        house["skip"][each] = [x for x in PHASES if x == phase or x in house["skip"][each]]
                if len(PHASES) - len(house["skip"][kind]) < 2:
                    self.problem(f"day.{kind}", "leaves out too much, at least two times have to stay")
                continue
            if (minutes := minutes_of(text)) is None:
                self.problem(f"day.{kind}.{phase}", 'has to be a time such as "06:30", or null to leave it out')
                continue
            if text != clock(times[phase]):
                times[phase] = minutes if minutes >= DAY_START else minutes + 1440
            # a time that was left out happens again once it gets a time
            if phase in house["skip"][kind]:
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
                    f"{later} ({clock(times[later])}) is before {earlier} ({clock(times[earlier])}). "
                    f"The times come in the order {listed(PHASES)}, give {later} a later time as well",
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
                self.problem(f"day.free_days[{number}]", f"there is no day {quote(day)}, use: {listed(DAYS)}")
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
            if (minutes := minutes_of(text)) is None:
                self.problem(f"quiet.{key}", 'has to be a time such as "22:00"')
            else:
                self.after["messages"]["quiet"][key] = minutes

    def messages(self, given: Any) -> None:
        """Who gets which messages."""
        if not self.whole:
            return self.problem("messages", NOT_ALLOWED)
        self._formed(self.after["messages"], "people", "messages", MESSAGES, given, needed=True)

    # -------------------------------------------------------------- features

    def features(self, given: Any) -> None:
        for feature, wanted in self.fields("features", given, tuple(FEATURE_HELP)).items():
            if feature in FEATURE_HELP:
                self._feature(feature, wanted)
        climate = self.after["options"]["climate"]
        if climate["from"] >= climate["to"]:
            self.problem("features.climate", f'"from" ({climate["from"]}) has to be below "to" ({climate["to"]})')
        camera = self.after["options"]["camera"]
        if self.after["features"]["camera"] and not self.before["features"]["camera"] and not camera["cameras"] and not self.partly:
            self.problem("features.camera", 'needs "cameras": which ones film')

    def _feature(self, feature: str, wanted: Any) -> None:
        options = FEATURE_HELP[feature][1]
        if not isinstance(wanted, dict):
            return self.problem(f"features.{feature}", 'has to be an object such as {"on": true}')
        for key, value in wanted.items():
            where = f"features.{feature}.{clean(key, 40)}"
            if key == "on":
                self._switch(feature, where, value)
            elif key in options and options[key].private and not self.whole:
                self.problem(where, NOT_ALLOWED)
            elif key in options:
                self._option(feature, where, options[key], options[key].field or key, value)
            else:
                self.problem(where, f"there is no such option, use: {listed(['on', *options])}")

    def _switch(self, feature: str, where: str, on: Any) -> None:
        if not isinstance(on, bool):
            return self.problem(where, "has to be true or false")
        # nobody films a home because an AI said so, unless the person has allowed it to say so
        if feature == "camera" and on and not self.before["features"][feature] and not self.whole:
            return self.problem(where, NOT_ALLOWED)
        # as the interface does it: whoever lets guests in wants the mode for guests as well
        if feature == "guests" and on and not self.after["features"][feature]:
            self.after["house"]["modes"]["guests"] = True
        self.after["features"][feature] = on

    def _option(self, feature: str, where: str, option: Option, field: str, value: Any) -> None:
        options = self.after["options"][feature]
        if option.what == "number":
            if is_whole(value) and option.low <= value <= option.high:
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
        elif option.form:
            self._formed(options, field, where, option.form, value, needed=option.private)
        elif option.what == "room":
            if (room := self.room_named(where, value)) in _room_ids(self.after):
                options[field] = room
        elif option.what == "rooms":
            self._room_list(options, field, where, value)
        else:
            self._chosen(options, field, where, option.what, value)

    def room_named(self, where: str, given: Any) -> str | None:
        """The room this name means in the whole result. Without the part "rooms" it may not be there."""
        called = fold(given) if isinstance(given, str) else None
        same = self._known_rooms()[0].get(called, []) if called is not None else []
        if len(same) == 1:
            return same[0]["id"]
        if same:
            if called not in self.unclear:
                self.problem(where, f"two rooms are called {quote(given)}, the person has to rename one in TARS")
        elif self.rooms_known or called is None:
            there = listed(room["name"] for room in self.meant["rooms"])
            self.problem(where, f"there is no room {quote(given)}, the rooms are: {there}")
        return None

    def _room_list(self, options: dict[str, Any], field: str, where: str, value: Any) -> None:
        given = self.items(where, value, MAX_ROOMS)
        found: list[str] = []
        for number, name in enumerate(given):
            if (room := self.room_named(f"{where}[{number}]", name)) is None:
                continue
            if room in found:
                self.problem(f"{where}[{number}]", "is there twice")
            else:
                found.append(room)
        self._replace(options, field, given, found, self.seen.rooms, self._known_rooms()[1], _room_ids(self.after))

    def _chosen(self, options: dict[str, Any], field: str, where: str, what: str, value: Any) -> None:
        seen, meant, here = self._fits(what)
        given = self.items(where, value)
        found: list[str] = []
        for number, device in self.device_list(where, given):
            why = _visible(self.meant, self.devices, device, what, self._known_rooms()[1])
            if why is None:
                found.append(device)
            elif why != NO_ROOM or self.places_known:
                self.problem(f"{where}[{number}]", f"{quote(device)} {why}")
        self._replace(options, field, given, found, seen, meant, here)

    def _fits(self, what: str) -> list[set[str]]:
        """What an AI could see, what is in the whole result, and what is in this one. Known once the rooms are through."""
        if what not in self.fitting:
            self.fitting[what] = [self._fitting(each, what) for each in (self.before, self.meant, self.after)]
        return self.fitting[what]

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

    # -------------------------------------------------------------- light moments and room modes

    def _wishes(self, where: str, given: Any, things: list[dict[str, Any]], take: Any, used: set[str]) -> tuple[list[Any], bool]:
        """Only what is named changes. null takes it away, a name that is not there yet is a new one."""
        if not isinstance(given, dict):
            self.problem(where, "has to be an object, with the name of each")
            return things, False
        found, names, added = list(things), {fold(label): thing["id"] for label, thing in zip(labels(things), things, strict=True)}, False
        for key, wish in given.items():
            spot = f"{where}.{clean(key, 40)}"
            old = next((thing for thing in found if thing["id"] == names.get(fold(key))), None)
            if wish is None:
                if old:
                    found.remove(old)
                elif not self.partly:
                    self.problem(spot, f"there is none of this name, there are: {listed(labels(things))}")
                continue
            if not isinstance(wish, dict):
                self.problem(spot, "has to be an object, or null to delete it")
                continue
            if old is None and not (name := self.name(spot, key)):
                continue
            if (new := take(self, spot, wish, old)) is None:
                continue
            if old:
                found[found.index(old)] = new
                continue
            added = True
            ident = _new_id(name, used)[:40].rstrip("_")
            used.add(ident)
            found.append({"id": ident, "name": name} | new)
        return found, added

    def moments(self, given: Any) -> None:
        options, features = self.after["options"]["choreo"], self.after["features"]
        used = {moment["id"] for moment in options["moments"]} | {mode["id"] for mode in self.after["roomModes"]}
        options["moments"], added = self._wishes("moments", given, options["moments"], take_moment, used)
        # as the setup does it: whoever gets a light moment wants it to play
        wish = self.proposal.get("features") if isinstance(self.proposal.get("features"), dict) else {}
        if added and not features["choreo"] and "on" not in (wish.get("choreo") or {}):
            features["choreo"] = True
        rooms: dict[str, str] = {}
        for moment in options["moments"]:
            if moment["plays"] != "room":
                continue
            if first := rooms.get(moment["room"]):
                self.problem(
                    "moments",
                    f"{quote(first)} and {quote(moment['name'])} both play with the light of the same room, only one can. "
                    'Give the other one "plays": "button"',
                )
            rooms[moment["room"]] = moment["name"]

    def room_modes(self, given: Any) -> None:
        used = {mode["id"] for mode in self.after["roomModes"]} | {moment["id"] for moment in self.after["options"]["choreo"]["moments"]}
        self.after["roomModes"], _ = self._wishes("room_modes", given, self.after["roomModes"], take_mode, used)

    # -------------------------------------------------------------- what the home looks like

    def picture(self, given: Any) -> None:
        for key, value in self.fields("picture", given, ("name", "animals")).items():
            if key == "name":
                self._formed(self.after["look"], "picture", "picture.name", Choice(*PICTURES), value, needed=True)
            elif key == "animals":
                self._formed(self.after["look"], "animals", "picture.animals", Flag(), value, needed=True)

    def language(self, given: Any) -> None:
        self._formed(self.after, "language", "language", Choice(*LANGUAGES), given, needed=True)

    def scenes(self, given: Any) -> None:
        """What is to happen to the scenes of a room: their places, and those that somebody has saved in TARS."""
        if not isinstance(given, dict):
            return self.problem("scenes", 'has to be an object such as {"Kitchen": {"top": ["Bright"]}}')
        changes: dict[str, Any] = {"sort": {}, "saved": {}, "new": []}
        for key, wish in given.items():
            spot = f"scenes.{clean(key, 40)}"
            if (room := self.room_named(spot, key)) is not None:
                self._scenes_of(spot, room, self.fields(spot, wish, ("top", "more", "saved")), changes)
        if any(changes.values()):
            self.after[SCENES] = changes

    def _scenes_of(self, where: str, room: str, wish: dict[str, Any], changes: dict[str, Any]) -> None:
        there = self.inventory.get(SCENES, {}).get(room, [])
        refs = {fold(scene["label"]): scene["id"] for scene in there}
        own = {fold(scene["label"]): scene for scene in there if scene.get("own")}
        names = [scene["label"] for scene in there]
        saved = wish.get("saved", {})
        if not isinstance(saved, dict):
            self.problem(f"{where}.saved", "has to be an object, with the name of each scene")
            saved = {}
        gone = set()
        for key, item in saved.items():
            spot = f"{where}.saved.{clean(key, 40)}"
            old = own.get(fold(key))
            if old is None and fold(key) in refs:
                self.problem(spot, "was not saved in TARS, so it can only be changed where it was made")
            elif item is None:
                if old is None:
                    self.problem(spot, f"there is no such scene, those saved in TARS are: {listed(s['label'] for s in own.values())}")
                else:
                    changes["saved"][old["own"]] = None
                    gone.add(old["id"])
            elif fields := self.fields(spot, item, ("name", "light")):
                change: dict[str, Any] = {}
                if "name" in fields and (name := self.name(f"{spot}.name", fields["name"])) and (old is None or name != old["name"]):
                    change["name"] = name
                if "light" in fields:
                    was = old["light"] if old else {}
                    if (light := SAVED.take(self, f"{spot}.light", fields["light"], was)) is not SKIP and light != was:
                        change["looks"] = light
                if old is not None:
                    if change:
                        changes["saved"][old["own"]] = change
                elif change.get("looks") and (name := change.get("name") or self.name(spot, key)):
                    refs[fold(key)] = f"new/{len(changes['new'])}"
                    names.append(name)
                    changes["new"].append({"room": room, "name": name, "looks": change["looks"]})
                elif "light" not in fields:
                    self.problem(spot, 'a new scene needs "light": its lamps, and how each looks')
        if not {"top", "more"} & wish.keys():
            return
        now = {part: [s["id"] for s in there if bool(s.get("more")) is more] for part, more in (("top", False), ("more", True))}
        found: dict[str, list[str]] = {}
        for part in ("top", "more"):
            if part in wish:
                found[part] = []
                for number, name in enumerate(self.items(f"{where}.{part}", wish[part], 500)):
                    ref = refs.get(fold(name)) if isinstance(name, str) else None
                    if ref is None or ref in gone:
                        self.problem(f"{where}.{part}[{number}]", f"there is no scene {quote(name)} in this room, there are: {listed(names)}")
                    elif any(ref in each for each in found.values()):
                        self.problem(f"{where}.{part}[{number}]", "is there twice")
                    else:
                        found[part].append(ref)
        # `top` is the whole list of what is on the page of the room: what is not in it any more waits first under "more"
        named = {ref for each in found.values() for ref in each}
        rest = {part: [ref for ref in now[part] if ref not in named and ref not in gone] for part in now}
        if "top" in found:
            found["more"] = [*found.get("more", ()), *rest["top"], *rest["more"]]
        else:
            found = {"top": rest["top"], "more": [*found["more"], *rest["more"]]}
        if found != now:
            changes["sort"][room] = found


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
            draft.problem(clean(key, 40), f"there is no such field, use: {listed(FIELDS)}")
    if not is_whole(proposal.get("tars")) or proposal["tars"] != VERSION:
        draft.problem("tars", f"has to be {VERSION}")
    if not isinstance(proposal.get("say", ""), str):
        draft.problem("say", "has to be a short text")
    for part, fields in STEPS.items():
        for field in fields:
            if field in proposal:
                getattr(draft, field)(proposal[field])
        draft.made[part] = copy.deepcopy({key: draft.after[key] for key in TOUCHED.get(part, ()) if key in draft.after})
    return draft


def _taken(whole: _Draft, parts: Collection[str]) -> Settings:
    """The settings with only these parts. What the proposal means is known by now, this only decides what is taken."""
    if all(part in parts for part in PARTS):
        return whole.after
    draft = _Draft(whole.before, whole.inventory, whole.proposal, whole.after)
    for part in TOUCHED:
        if part in parts:
            draft.after |= copy.deepcopy(whole.made[part])
    if "rooms" not in parts:
        _without_rooms(draft)
    for part in ("features", "moments"):
        for field in STEPS[part] if part in parts else ():
            if field in whole.proposal:
                getattr(draft, field)(whole.proposal[field])
    return draft.after


def _without_rooms(draft: _Draft) -> None:
    """What the other parts say about a room that only the part "rooms" would have brought."""
    house = draft.after["house"]
    if up := house.get("up"):
        up["rooms"] = [room for room in up["rooms"] if draft.is_here(room)]
        if not up["rooms"]:
            del house["up"]
    if changes := draft.after.get(SCENES):
        new = changes["new"]
        kept = [number for number, scene in enumerate(new) if draft.is_here(scene["room"])]
        names = {f"new/{number}": f"new/{place}" for place, number in enumerate(kept)}
        changes["new"] = [new[number] for number in kept]
        changes["sort"] = {
            room: {part: [names.get(ref, ref) for ref in refs if ref in names or not ref.startswith("new/")] for part, refs in order.items()}
            for room, order in changes["sort"].items()
            if draft.is_here(room)
        }
        if not any(changes.values()):
            del draft.after[SCENES]


def _checked(settings: Settings) -> list[str]:
    """What `settings.check` has against it. Only where and what kind, never a value."""
    try:
        check(copy.deepcopy({key: value for key, value in settings.items() if key != SCENES}))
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
    house, known = settings["house"], _seen(settings, inventory)
    moments, modes = settings["options"]["choreo"]["moments"], settings["roomModes"]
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
        "places": {device: values["at"] for device, values in placed.items() if "at" in values},
        "day": {
            **{
                kind: {p: None if p in house["skip"][kind] else clock(house["plan"][kind][p]) for p in PHASES}
                for kind in PLANS
            },
            "free_days": [DAYS[day] for day in house["freeDays"]],
            "light": LIGHT_OF_THE_DAY.show(known, house["curve"]),
            **{key: house[key] for key in ("hold", "power", "dusk")},
            "up": UP.show(known, house["up"]) if "up" in house else None,
        },
        "modes": dict(house["modes"]),
        "quiet": {key: clock(value) for key, value in settings["messages"]["quiet"].items()},
        **({"messages": MESSAGES.show(known, settings["messages"]["people"])} if inventory.get("whole") else {}),
        "features": {feature: _present_feature(settings, inventory, feature) for feature in FEATURE_HELP},
        "moments": {label: show_moment(known, moment) for label, moment in zip(labels(moments), moments, strict=True)},
        "room_modes": {label: show_mode(known, mode) for label, mode in zip(labels(modes), modes, strict=True)},
        "picture": {"name": settings["look"]["picture"], "animals": settings["look"]["animals"]},
        "language": settings["language"],
        "scenes": {
            known.rooms[room]: _present_scenes(known, scenes)
            for room, scenes in inventory.get(SCENES, {}).items()
            if room in known.rooms and scenes
        },
    }


def _present_scenes(known: Seen, scenes: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "top": [scene["label"] for scene in scenes if not scene.get("more")],
        "more": [scene["label"] for scene in scenes if scene.get("more")],
        "saved": {scene["label"]: {"light": SAVED.show(known, scene["light"])} for scene in scenes if scene.get("own")},
    }


def _present_room(settings: Settings, room: dict[str, Any], placed: dict[str, Any]) -> dict[str, Any]:
    floors = {floor["id"]: floor["name"] for floor in settings["floors"]}
    shown: dict[str, Any] = {"name": room["name"]}
    if room.get("floor") in floors:
        shown["floor"] = floors[room["floor"]]
    if room["icon"] in KIND_OF:
        shown["kind"] = KIND_OF[room["icon"]]
    shown["devices"] = [device for device, values in placed.items() if values.get("room") == room["id"]]
    if room["groups"]:
        called = zip(labels(room["groups"]), room["groups"], strict=True)
        shown["groups"] = {label: [device for device in group["devices"] if device in placed] for label, group in called}
    return shown


def offered(feature: str, whole: bool) -> dict[str, Option]:
    """The options of a feature an AI may set."""
    return {key: option for key, option in FEATURE_HELP[feature][1].items() if whole or not option.private}


def _present_feature(settings: Settings, inventory: dict[str, Any], feature: str) -> dict[str, Any]:
    options, known = settings["options"].get(feature, {}), _seen(settings, inventory)
    devices, rooms = known.devices, known.rooms
    shown: dict[str, Any] = {"on": settings["features"][feature]}
    for key, option in offered(feature, bool(inventory.get("whole"))).items():
        value = options.get(option.field or key)
        if option.form:
            if value is None:
                shown[key] = None
            elif (item := option.form.show(known, value)) is not SECRET:
                shown[key] = item
        elif option.what == "rooms":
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
        *_feature_words(before, after, proposal.get("features", {}), _seen_names(after, inventory), _seen(after, inventory)),
        *_finer_words(before, after, inventory),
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
        found.append(f"new rooms: {listed(added)}")
    if gone := [room["name"] for key, room in old.items() if key not in new]:
        found.append(f"rooms that go away: {listed(gone)}")
    if renamed := [f"{old[key]['name']} is now {room['name']}" for key, room in new.items()
                   if key in old and old[key]["name"] != room["name"]]:  # fmt: skip
        found.append(f"renamed: {listed(renamed)}")
    if kinds := [room["name"] for key, room in new.items() if key in old and room["icon"] != old[key]["icon"]]:
        found.append(f"another kind of room: {listed(kinds)}")
    if moved := [
        room["name"] for key, room in new.items() if key in old and room.get("floor") != old[key].get("floor")
    ]:
        found.append(f"on another floor: {listed(moved)}")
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
            f"{phase} {clock(new['plan'][kind][phase])}"
            for phase in PHASES
            if phase not in new["skip"][kind]
            and (old["plan"][kind][phase] != new["plan"][kind][phase] or phase in old["skip"][kind])
        ]
        if times:
            found.append(f"{label}: {listed(times)}")
    if old["freeDays"] != new["freeDays"]:
        found.append(f"these days are off now: {listed(DAYS[day] for day in new['freeDays'])}")
    found += [
        f"mode {mode} {'can' if on else 'can no longer'} be chosen"
        for mode, on in new["modes"].items()
        if old["modes"][mode] != on
    ]
    quiet = after["messages"]["quiet"]
    if before["messages"]["quiet"] != quiet:
        found.append(f"quiet hours {clock(quiet['from'])} to {clock(quiet['to'])}")
    return found


def _feature_words(
    before: Settings, after: Settings, proposed: dict[str, Any], names: dict[str, str], known: Seen
) -> list[str]:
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
            if form := options[key].form:
                if was != now:
                    shown = None if now is None else form.show(known, now)
                    found.append(f"{feature}: {key} is now {_short(shown)}" if shown is not SECRET else f"{feature}: {key} is another one now")
                continue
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


def _short(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= 300 else f"{text[:300]} ..."


def _finer_words(before: Settings, after: Settings, inventory: dict[str, Any]) -> list[str]:
    """Everything that has no words of its own above: what it was and what it is, in the form of a proposal."""
    old, new = present(before, inventory), present(after, inventory)
    found = []
    for key in ("light", "hold", "power", "dusk", "up"):
        if old["day"][key] != new["day"][key]:
            found.append(f"day.{key} is now {_short(new['day'][key])}")
    for key in ("messages", "picture", "language", "places"):
        if old.get(key) != new.get(key):
            found.append(f"{key}: now {_short(new.get(key))}")
    for word, was, now in (
        ("light moment", before["options"]["choreo"]["moments"], after["options"]["choreo"]["moments"]),
        ("room mode", before["roomModes"], after["roomModes"]),
    ):
        ids, there = {each["id"]: each for each in was}, {each["id"] for each in now}
        found += [f"new {word}: {quote(each['name'])}" for each in now if each["id"] not in ids]
        found += [f"{word} that goes away: {quote(each['name'])}" for each in was if each["id"] not in there]
        found += [f"{word} changed: {quote(each['name'])}" for each in now if each["id"] in ids and ids[each["id"]] != each]
    groups = [
        room["name"]
        for room in after["rooms"]
        if any(each["id"] == room["id"] and each["groups"] != room["groups"] for each in before["rooms"])
    ]
    if groups:
        found.append(f"other groups of lamps in: {listed(groups)}")
    left_out = [
        f"{label} without {phase}"
        for kind, label in PLANS.items()
        for phase in PHASES
        if phase in after["house"]["skip"][kind] and phase not in before["house"]["skip"][kind]
    ]
    return [*found, *left_out, *(line for room in scene_changes(before, after, inventory) for line in _scene_words(room))]


def _scene_words(room: dict[str, Any]) -> list[str]:
    where = f"scenes in {room['name']}"
    return [
        *(f"{where}: new {quote(name)}" for name in room["new"]),
        *(f"{where}: {quote(name)} is deleted" for name in room["gone"]),
        *(f"{where}: {quote(name)} gets another light" for name in room["light"]),
        *(f"{where}: {quote(each['was'])} is now called {quote(each['is'])}" for each in room["names"]),
        *([f"{where}: on the page are {listed(room['top'])}"] if "top" in room else []),
    ]


def scene_changes(before: Settings, after: Settings, inventory: dict[str, Any]) -> list[dict[str, Any]]:
    """What happens to scenes, room by room, in names a person knows. Twin: `SceneChange` in frontend/src/core/review.ts."""
    if not (changes := after.get(SCENES)):
        return []
    rooms = {room["id"]: room["name"] for room in (*before["rooms"], *after["rooms"])}
    found = []
    for room, name in rooms.items():
        there = inventory.get(SCENES, {}).get(room, [])
        own = {scene["own"]: scene for scene in there if scene.get("own")}
        mine = {scene: change for scene, change in changes["saved"].items() if scene in own}
        new = {f"new/{number}": scene["name"] for number, scene in enumerate(changes["new"]) if scene["room"] == room}
        order = changes["sort"].get(room)
        if not mine and not new and not order:
            continue
        renamed = {own[scene]["id"]: change["name"] for scene, change in mine.items() if change and "name" in change}
        called = {scene["id"]: scene["label"] for scene in there} | renamed | new
        found.append({
            "room": room,
            "name": name,
            "new": list(new.values()),
            "gone": [own[scene]["label"] for scene, change in mine.items() if change is None],
            "light": [own[scene]["label"] for scene, change in mine.items() if change and "looks" in change],
            "names": [{"was": own[scene]["label"], "is": change["name"]} for scene, change in mine.items() if change and "name" in change],
            **({part: [called[ref] for ref in order[part] if ref in called] for part in ("top", "more")} if order else {}),
        })  # fmt: skip
    return found


def _some(names: list[str]) -> str:
    return listed(names) if len(names) <= 6 else f"{listed(names[:5])} and {len(names) - 5} more"
