"""How an AI writes the finer settings: times as "22:30", rooms and people by name, devices by id, see docs/ai.md.

Every form goes both ways. `show` turns what is saved into what an AI reads, `take` turns what it writes back into what
is saved, and tells the draft about everything that does not fit. Taking what was shown changes nothing. Nothing here
knows Home Assistant, and nothing has side effects.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final

from .const import DAY_END, KEPT_MONTHS, LEVELS, PHASES
from .features.moments import Look, packed, unpacked
from .plain import clean, clock, fold, is_whole, listed, minutes_of, quote

if TYPE_CHECKING:
    from .proposal import _Draft

type Json = dict[str, Any]

# what `take` answers besides a value: nothing can be taken, or it is to be as if it had never been set
SKIP: Final = object()
GONE: Final = object()
# what an AI is not told although it may set it
SECRET: Final = object()

MOMENT_ICONS: Final = (
    "arrive", "film", "dinner", "winddown", "evening", "read", "party", "night", "early", "day", "media", "flash",
    "guests", "bulb", "moment",
)  # fmt: skip
MODE_ICONS: Final = ("bath", "party", "read", "cook", "active", "winddown", "film", "dinner", "sleep", "own")
# seconds, as LONGEST in settings.py
LONGEST: Final = 7200


@dataclass(frozen=True, slots=True)
class Seen:
    """What an AI knows of a home: the devices it is told of, and the names that fit only one."""

    devices: Mapping[str, Json]
    rooms: Mapping[str, str]
    people: Mapping[str, str]
    # device, what for -> whether an AI can choose it
    fits: Callable[[str, str], bool]


class Form:
    """One setting, both ways."""

    def show(self, seen: Seen, value: Any) -> Any:
        return value

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class Number(Form):
    low: int
    high: int

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        if is_whole(given) and self.low <= given <= self.high:
            return given
        draft.problem(where, f"has to be a whole number from {self.low} to {self.high}")
        return SKIP


@dataclass(frozen=True, slots=True)
class Flag(Form):
    # only there while it is true
    mark: bool = False

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        if isinstance(given, bool):
            return given if given or not self.mark else GONE
        draft.problem(where, "has to be true or false")
        return SKIP


class Choice(Form):
    def __init__(self, *values: Any) -> None:
        self.values = values

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        # True is 1 in Python, but not here
        if any(given == value and type(given) is type(value) for value in self.values):
            return given
        draft.problem(where, f"there is no {quote(given)}, use: {listed(map(str, self.values))}")
        return SKIP


@dataclass(frozen=True, slots=True)
class Clock(Form):
    """A time of the day. One before `low` is meant to be after midnight, if that is allowed."""

    low: int = 0
    high: int = 1439
    # a word that can stand in its place
    word: str = ""

    def show(self, seen: Seen, value: Any) -> Any:
        return value if value == self.word else clock(value)

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        if self.word and given == self.word:
            return given
        if (minutes := minutes_of(given)) is None:
            draft.problem(where, 'has to be a time such as "22:30"' + (f' or "{self.word}"' if self.word else ""))
            return SKIP
        if minutes < self.low and minutes + 1440 <= self.high:
            minutes += 1440
        if self.low <= minutes <= self.high:
            return minutes
        draft.problem(where, f"has to be between {clock(self.low)} and {clock(self.high)}")
        return SKIP


@dataclass(frozen=True, slots=True)
class Words(Form):
    longest: int
    secret: bool = False

    def show(self, seen: Seen, value: Any) -> Any:
        return SECRET if self.secret else value

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        if isinstance(given, str):
            return clean(given, self.longest)
        draft.problem(where, "has to be a text")
        return SKIP


class Room(Form):
    def show(self, seen: Seen, value: Any) -> Any:
        return seen.rooms.get(value, SECRET)

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        room = draft.room_named(where, given)
        return room if room is not None and draft.is_here(room) else SKIP


class Rooms(Form):
    def show(self, seen: Seen, value: Any) -> Any:
        return [seen.rooms[room] for room in value if room in seen.rooms]

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        return draft.room_list(where, given, old or [])


@dataclass(frozen=True, slots=True)
class Devices(Form):
    what: str

    def show(self, seen: Seen, value: Any) -> Any:
        return [device for device in value if seen.fits(device, self.what)]

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        return draft.chosen(where, self.what, given, old or [])


class People(Form):
    def show(self, seen: Seen, value: Any) -> Any:
        return [seen.people[person] for person in value if person in seen.people]

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        told, found = len(draft.problems), []
        for number, name in enumerate(draft.items(where, given, 100)):
            if (person := draft.person(f"{where}[{number}]", name)) is None:
                continue
            if person in found:
                draft.problem(f"{where}[{number}]", "is there twice")
            else:
                found.append(person)
        if len(draft.problems) > told:
            return SKIP
        found += [person for person in old or () if person not in draft.seen.people]
        return old if set(found) == set(old or ()) and old is not None else found


@dataclass(frozen=True, slots=True)
class Fields(Form):
    """Several settings that belong together. What is missing stays, null takes away what can be missing."""

    # as an AI writes it -> as it is saved, its form, and whether it has to be there
    parts: Mapping[str, tuple[str, Form, bool]]
    # without anything in it, it is not there at all
    empty: bool = True

    def show(self, seen: Seen, value: Any) -> Any:
        shown = {
            key: part.show(seen, value[name]) for key, (name, part, _) in self.parts.items() if value and name in value
        }
        return {key: item for key, item in shown.items() if item is not SECRET}

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        told, new = len(draft.problems), copy.deepcopy(old) if old else {}
        for key, item in draft.fields(where, given, tuple(self.parts)).items():
            if key not in self.parts:
                continue
            name, part, needed = self.parts[key]
            if item is None and not needed:
                new.pop(name, None)
            elif (taken := part.take(draft, f"{where}.{key}", item, new.get(name))) is GONE:
                new.pop(name, None)
            elif taken is not SKIP:
                new[name] = taken
        if len(draft.problems) > told:
            return SKIP
        if missing := [key for key, (name, _, needed) in self.parts.items() if needed and name not in new]:
            # a room that is left out with the part "rooms" is no mistake of the AI
            if all(key in given for key in missing):
                return SKIP
            draft.problem(where, f"needs {listed(missing)} as well")
            return SKIP
        return GONE if not new and self.empty else new


@dataclass(frozen=True, slots=True)
class Each(Form):
    """Something for single rooms, devices or people. Only those that are named change, null takes their own away."""

    of: str
    form: Form
    # how it is saved: by id, or as a list of objects with an id and this field
    listing: str = ""
    # whether it is there also with nothing in it
    keeps: bool = True

    def show(self, seen: Seen, value: Any) -> Any:
        called: Callable[[str], str | None] = (
            seen.rooms.get if self.of == "room" else seen.people.get if self.of == "person"
            else lambda each: each if seen.fits(each, self.of) else None
        )  # fmt: skip
        return {
            name: shown
            for each, item in self._pairs(value)
            if (name := called(each)) is not None and (shown := self.form.show(seen, item)) is not SECRET
        }

    def _pairs(self, value: Any) -> Iterable[tuple[str, Any]]:
        if self.listing:
            return [(each["id"], each[self.listing]) for each in value or ()]
        return (value or {}).items()

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        if not isinstance(given, dict):
            draft.problem(where, f"has to be an object, with one entry for each {self._word()}")
            return SKIP
        told, new, named = len(draft.problems), dict(self._pairs(old)), set()
        for key, item in given.items():
            spot = f"{where}.{clean(key, 40)}"
            if (each := self._one(draft, spot, key)) is None:
                continue
            if each in named:
                draft.problem(spot, "is there twice")
                continue
            named.add(each)
            if item is None:
                new.pop(each, None)
                continue
            taken = self.form.take(draft, spot, item, copy.deepcopy(new.get(each)))
            if taken is GONE:
                new.pop(each, None)
            elif taken is not SKIP and draft.has(self.of, each):
                # No rooms means everything. That must not come about because the rooms it speaks of were left out.
                if not (self.listing and item and not taken):
                    new[each] = taken
        if len(draft.problems) > told:
            return SKIP
        if self.listing:
            return [{"id": each, self.listing: item} for each, item in new.items()]
        return new if new or self.keeps else GONE

    def _word(self) -> str:
        return {"room": "room, by its name", "person": "person, by their name"}.get(self.of, "device, by its id")

    def _one(self, draft: _Draft, where: str, key: str) -> str | None:
        if self.of == "room":
            return draft.room_named(where, key)
        return draft.person(where, key) if self.of == "person" else draft.device_for(where, key, self.of)


# ------------------------------------------------------------------ how a lamp is to look


def _look(draft: _Draft, where: str, given: Any, known: tuple[str, ...]) -> Json | None:
    """The fields of a light, each checked. None: something is wrong with it, and that has been told."""
    told = len(draft.problems)
    limits = {"brightness": (1, 100), "with_the_day": (1, 200), "kelvin": (1000, 12000)}
    fields = draft.fields(where, given, known)
    for key, (low, high) in limits.items():
        if key in fields and key in known:
            Number(low, high).take(draft, f"{where}.{key}", fields[key], None)
    if "rgb" in fields and "rgb" in known:
        rgb = fields["rgb"]
        if not (isinstance(rgb, list) and len(rgb) == 3 and all(is_whole(x) and 0 <= x <= 255 for x in rgb)):
            draft.problem(f"{where}.rgb", "has to be three whole numbers from 0 to 255, for red, green and blue")
        if "kelvin" in fields:
            draft.problem(where, 'has one colour, so either "kelvin" or "rgb"')
    return fields if len(draft.problems) == told else None


class Light(Form):
    """How a lamp looks in a light moment or a room mode."""

    known = ("brightness", "with_the_day", "kelvin", "rgb")

    def show(self, seen: Seen, value: Any) -> Any:
        if "off" in value:
            return "off"
        names = {"bri": "brightness", "day": "with_the_day"}
        return {names.get(key, key): item for key, item in value.items()}

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        if given == "off":
            return {"off": True}
        if not isinstance(given, dict):
            draft.problem(where, 'has to be "off" or an object such as {"brightness": 40, "kelvin": 2200}')
            return SKIP
        if (fields := _look(draft, where, given, self.known)) is None:
            return SKIP
        if ("brightness" in fields) == ("with_the_day" in fields):
            draft.problem(where, 'needs either "brightness" or "with_the_day"')
            return SKIP
        names = {"brightness": "bri", "with_the_day": "day"}
        return {names.get(key, key): item for key, item in fields.items()}


class Saved(Form):
    """How a lamp looks in a saved scene, which is kept as a packed `Look`."""

    known = ("brightness", "kelvin", "rgb", "candle")

    def show(self, seen: Seen, value: Any) -> Any:
        look = unpacked(value)
        if not look.on:
            return "off"
        shown: Json = {} if look.level is None else {"brightness": max(1, round(look.level))}
        if look.effect == "candle":
            return shown | {"candle": True}
        return shown | ({"rgb": list(look.rgb)} if look.rgb else {"kelvin": look.kelvin} if look.kelvin else {})

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        if old is not None and given == self.show(draft.seen, old):
            return old  # to the last digit
        if given == "off":
            return packed(Look(False, 0))
        if not isinstance(given, dict):
            draft.problem(where, 'has to be "off" or an object such as {"brightness": 40, "kelvin": 2200}')
            return SKIP
        if (fields := _look(draft, where, given, self.known)) is None:
            return SKIP
        candle = fields.get("candle", False)
        if not isinstance(candle, bool):
            draft.problem(f"{where}.candle", "has to be true or false")
            return SKIP
        if candle and ("kelvin" in fields or "rgb" in fields):
            draft.problem(where, "a candle has colours of its own")
            return SKIP
        if "brightness" not in fields:
            draft.problem(where, 'needs "brightness"')
            return SKIP
        rgb = fields.get("rgb")
        return packed(
            Look(True, fields["brightness"], fields.get("kelvin"), (rgb[0], rgb[1], rgb[2]) if rgb else None, "candle" if candle else None)
        )


@dataclass(frozen=True, slots=True)
class Lights(Form):
    """Lamps, and how each looks. The whole list: a lamp that is not in it is none of it any more."""

    form: Form = field(default_factory=Light)

    def show(self, seen: Seen, value: Any) -> Any:
        return {lamp: self.form.show(seen, item) for lamp, item in value.items() if seen.fits(lamp, "lamps")}

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        if not isinstance(given, dict):
            draft.problem(where, 'has to be an object such as {"<id of a lamp>": {"brightness": 40}}')
            return SKIP
        told, old, found = len(draft.problems), old or {}, {}
        for key, item in given.items():
            spot = f"{where}.{clean(key, 40)}"
            if (lamp := draft.device_for(spot, key, "lamps")) is None:
                continue
            if lamp in found:
                draft.problem(spot, "is there twice")
            elif (taken := self.form.take(draft, spot, item, old.get(lamp))) is not SKIP and draft.has("lamps", lamp):
                found[lamp] = taken
        if len(draft.problems) > told:
            return SKIP
        # what an AI could not see it can't have meant to take out
        found |= {lamp: item for lamp, item in old.items() if lamp not in found and not draft.seen.fits(lamp, "lamps")}
        # in the old order, so that nothing changes that is the same
        return {lamp: found[lamp] for lamp in (*(x for x in old if x in found), *(x for x in found if x not in old))}


# ------------------------------------------------------------------ light moments and room modes


def labels(things: Iterable[Json]) -> list[str]:
    """A name for each that is there only once: two that are called alike get a number."""
    found: dict[str, int] = {}
    names = []
    for thing in things:
        name = thing["name"]
        found[fold(name)] = number = found.get(fold(name), 0) + 1
        names.append(name if number == 1 else f"{name} ({number})")
    return names


def fresh(base: str, used: Iterable[str]) -> str:
    used, number = set(used), 1
    while f"{base}{number}" in used:
        number += 1
    return f"{base}{number}"


LIGHT: Final = Light()
LIGHTS: Final = Lights()
SAVED: Final = Lights(Saved())


def _seconds(milliseconds: int) -> float | int:
    found = milliseconds / 1000
    return int(found) if found == int(found) else round(found, 3)


def _show_steps(seen: Seen, steps: list[Json], names: Mapping[str, str]) -> list[Json]:
    return [
        {
            "group": names.get(step["track"], ""),
            "at": _seconds(step["at"]),
            "takes": _seconds(step["len"]),
            "to": step["to"] if isinstance(step["to"], str) else LIGHT.show(seen, step["to"]),
            **({"stay": True} if step.get("stay") else {}),
        }
        for step in steps
    ]


def show_moment(seen: Seen, moment: Json) -> Json:
    groups = dict(zip((track["id"] for track in moment["tracks"]), labels(moment["tracks"]), strict=True))
    return {
        **({"room": seen.rooms[moment["room"]]} if moment["room"] in seen.rooms else {}),
        "icon": moment["icon"],
        "plays": moment["plays"],
        "groups": {
            groups[track["id"]]: [lamp for lamp in track["lamps"] if seen.fits(lamp, "lamps")]
            for track in moment["tracks"]
        },
        "steps": _show_steps(seen, moment["on"], groups),
        **({"steps_off": _show_steps(seen, moment["off"], groups)} if "off" in moment else {}),
        "looks": {phase: LIGHTS.show(seen, look) for phase, look in moment["looks"].items()},
    }


MOMENT_FIELDS: Final = ("name", "room", "icon", "plays", "groups", "steps", "steps_off", "looks")
STEP_FIELDS: Final = ("group", "at", "takes", "to", "stay")


def take_moment(draft: _Draft, where: str, given: Json, old: Json | None) -> Json | None:
    """A light moment with what is given. None: it can't be, and why has been told, or its room is not there."""
    told = len(draft.problems)
    new: Json = copy.deepcopy(old) if old else {"icon": "moment", "plays": "button", "tracks": [], "on": [], "looks": {"all": {}}}
    if not _about(draft, where, given, new, old, MOMENT_FIELDS, MOMENT_ICONS, "looks"):
        return None
    if "plays" in given and (plays := Choice("room", "button").take(draft, f"{where}.plays", given["plays"], None)) is not SKIP:
        new["plays"] = plays
    if "looks" in given:
        _take_looks(draft, f"{where}.looks", given["looks"], new["looks"])
    if old is None and "groups" not in given:
        # the simplest moment: all lamps together
        new["tracks"] = [{"id": "g1", "name": "1", "lamps": list(new["looks"]["all"])}]
    elif "groups" in given:
        _take_groups(draft, f"{where}.groups", given["groups"], new)
    groups = {fold(label): track["id"] for label, track in zip(labels(new["tracks"]), new["tracks"], strict=True)}
    there = {track["id"] for track in new["tracks"]}
    for key, way in (("steps", "on"), ("steps_off", "off")):
        if key in given and given[key] is None and way == "off":
            new.pop("off", None)
        elif key in given:
            new[way] = _take_steps(draft, f"{where}.{key}", given[key], new.get(way, []), groups, labels(new["tracks"]), new["tracks"])
        elif way in new:
            new[way] = [step for step in new[way] if step["track"] in there]
    if "steps" not in given:
        # a group nobody has said anything about comes on with the others
        for track in new["tracks"]:
            if not any(step["track"] == track["id"] for step in new["on"]):
                ident = fresh("s", (step["id"] for step in new["on"]))
                new["on"].append({"id": ident, "track": track["id"], "at": 0, "len": 1000, "to": "look"})
    if new["plays"] != "room":
        if given.get("steps_off"):
            draft.problem(f"{where}.steps_off", 'only a moment that plays with the "room" has a way off')
        new.pop("off", None)
        for step in new["on"]:
            if step.pop("stay", None) and "steps" in given:
                draft.problem(f"{where}.steps", '"stay" is only for a moment that plays with the "room"')
    if not any(track["lamps"] for track in new["tracks"]) and len(draft.problems) == told:
        if old is None and all(draft.places_known for _ in (0,)) and not draft.partly:
            draft.problem(where, 'needs lamps, in "groups" or in "looks"')
        return None
    return new if len(draft.problems) == told else None


def _about(
    draft: _Draft, where: str, given: Json, new: Json, old: Json | None, fields: tuple[str, ...], icons: tuple[str, ...], light: str
) -> bool:
    """Name, room and icon, which light moments and room modes have alike. Whether its room is there."""
    draft.fields(where, given, fields)
    if "name" in given and (name := draft.name(f"{where}.name", given["name"])):
        new["name"] = name
    # one that is there already is as the person wants it
    if "icon" in given and given["icon"] != new["icon"] and (icon := Choice(*icons).take(draft, f"{where}.icon", given["icon"], None)) is not SKIP:
        new["icon"] = icon
    if "room" in given:
        if (room := draft.room_named(f"{where}.room", given["room"])) is not None:
            if not draft.is_here(room):
                return False
            new["room"] = room
    elif old is None:
        draft.problem(where, 'needs a "room"')
    if old is None and light not in given and "groups" not in given:
        draft.problem(where, f'needs "{light}": its lamps, and how each looks')
    return True


def _take_looks(draft: _Draft, where: str, given: Any, looks: Json) -> None:
    known = ("all", *PHASES)
    for phase, lamps in draft.fields(where, given, known).items():
        if phase not in known:
            continue
        if lamps is None and phase != "all":
            looks.pop(phase, None)
        elif (taken := LIGHTS.take(draft, f"{where}.{phase}", lamps, looks.get(phase))) is not SKIP:
            looks[phase] = taken


def _take_groups(draft: _Draft, where: str, given: Any, new: Json) -> None:
    if not isinstance(given, dict):
        return draft.problem(where, 'has to be an object such as {"Below": ["<id of a lamp>"]}')
    old = {fold(label): track for label, track in zip(labels(new["tracks"]), new["tracks"], strict=True)}
    used, tracks, placed = {track["id"] for track in new["tracks"]}, [], set()
    for key, lamps in given.items():
        spot = f"{where}.{clean(key, 40)}"
        was = old.get(fold(key))
        if (name := was["name"] if was else draft.name(spot, key)) == "":
            continue
        if (found := draft.chosen(spot, "lamps", lamps, was["lamps"] if was else [])) is SKIP:
            continue
        if twice := [lamp for lamp in found if lamp in placed]:
            draft.problem(spot, f"{quote(twice[0])} is in two groups")
            continue
        placed |= set(found)
        ident = was["id"] if was else fresh("g", used)
        used.add(ident)
        if found or was:
            tracks.append({"id": ident, "name": name, "lamps": found})
    new["tracks"] = tracks


def _take_steps(
    draft: _Draft, where: str, given: Any, old: list[Json], groups: Mapping[str, str], names: list[str], tracks: list[Json]
) -> list[Json]:
    called = dict(zip((track["id"] for track in tracks), names, strict=True))
    known = [(step, shown) for step, shown in zip(old, _show_steps(draft.seen, old, called), strict=True)]
    used, steps = {step["id"] for step in old}, []
    for number, item in enumerate(draft.items(where, given, 240)):
        spot = f"{where}[{number}]"
        if (same := next((pair for pair in known if pair[1] == item), None)) is not None:
            known.remove(same)
            steps.append(same[0])
            continue
        fields = draft.fields(spot, item, STEP_FIELDS)
        if not isinstance(item, dict):
            continue
        group = fields.get("group")
        if (track := groups.get(fold(group)) if isinstance(group, str) else None) is None:
            # with the part "rooms" left out, a group can be gone without anybody being wrong
            if not draft.partly:
                draft.problem(f"{spot}.group", f"there is no group {quote(group)}, the groups are: {listed(names)}")
            continue
        at, takes = (_moment_of(draft, f"{spot}.{key}", fields.get(key, usual)) for key, usual in (("at", 0), ("takes", 1)))
        to = fields.get("to", "look")
        if to not in ("look", "off"):
            to = LIGHT.take(draft, f"{spot}.to", to, None)
        stay = fields.get("stay", False)
        if not isinstance(stay, bool):
            draft.problem(f"{spot}.stay", "has to be true or false")
        if at is None or takes is None or to is SKIP:
            continue
        if at + takes > LONGEST * 1000:
            draft.problem(spot, f"ends after more than {LONGEST} seconds")
            continue
        ident = fresh("s", used)
        used.add(ident)
        steps.append({"id": ident, "track": track, "at": at, "len": takes, "to": to} | ({"stay": True} if stay is True else {}))
    return steps


def _moment_of(draft: _Draft, where: str, given: Any) -> int | None:
    """Seconds, also parts of one, in milliseconds."""
    if isinstance(given, int | float) and not isinstance(given, bool) and 0 <= given <= LONGEST:
        return round(given * 1000)
    draft.problem(where, f"has to be a number of seconds from 0 to {LONGEST}")
    return None


def show_mode(seen: Seen, mode: Json) -> Json:
    return {
        **({"room": seen.rooms[mode["room"]]} if mode["room"] in seen.rooms else {}),
        "icon": mode["icon"],
        "light": LIGHTS.show(seen, mode["light"]),
        "candle": [lamp for lamp in mode["candle"] if seen.fits(lamp, "lamps")],
        "motion": mode["motion"],
        "empty": mode.get("empty"),
        "until": clock(mode["until"]) if "until" in mode else None,
    }


MODE_FIELDS: Final = ("name", "room", "icon", "light", "candle", "motion", "empty", "until")


def take_mode(draft: _Draft, where: str, given: Json, old: Json | None) -> Json | None:
    told = len(draft.problems)
    new: Json = copy.deepcopy(old) if old else {"icon": "own", "light": {}, "candle": [], "motion": "ignore"}
    if not _about(draft, where, given, new, old, MODE_FIELDS, MODE_ICONS, "light"):
        return None
    if "light" in given and (light := LIGHTS.take(draft, f"{where}.light", given["light"], new["light"])) is not SKIP:
        new["light"] = light
    if "candle" in given and (candle := draft.chosen(f"{where}.candle", "lamps", given["candle"], new["candle"])) is not SKIP:
        for lamp in candle:
            if lamp not in new["candle"] and not draft.devices.get(lamp, {}).get("candle"):
                draft.problem(f"{where}.candle", f"{quote(lamp)} can't flicker like a candle")
        new["candle"] = candle
    for lamp in new["candle"]:
        if "off" in new["light"].get(lamp, {"off": True}) and "candle" in given and len(draft.problems) == told:
            draft.problem(f"{where}.candle", f'{quote(lamp)} has to be on in "light" to be a candle')
    new["candle"] = [lamp for lamp in new["candle"] if "off" not in new["light"].get(lamp, {"off": True})]
    if "motion" in given and (motion := Choice("ignore", "use").take(draft, f"{where}.motion", given["motion"], None)) is not SKIP:
        new["motion"] = motion
    for key, form in (("empty", Number(1, 240)), ("until", Clock())):
        if key in given and given[key] is None:
            new.pop(key, None)
        elif key in given and (taken := form.take(draft, f"{where}.{key}", given[key], None)) is not SKIP:
            new[key] = taken
    if not new["light"] and len(draft.problems) == told:
        if not draft.partly:
            draft.problem(f"{where}.light", "needs at least one lamp")
        return None
    return new if len(draft.problems) == told else None


# ------------------------------------------------------------------ the finer points of the features and of the day

LATE: Final = Clock(900, DAY_END)
BOTH: Final = Fields({"work": ("work", LATE, True), "free": ("free", LATE, True)})
MOTION_ROOM: Final = Fields({
    "after": ("after", Number(5, 14_400), False),
    "lux": ("lux", Number(1, 2000), False),
    "bright": ("bright", Number(2, 5000), False),
    "empty": ("empty", Flag(mark=True), False),
    "back": ("back", Fields({"minutes": ("minutes", Number(1, 240), True), "with": ("with", Room(), False)}), False),
    "away": ("away", Flag(mark=True), False),
})  # fmt: skip
MORNING: Final = Fields({
    "from": ("from", Clock(240, 600), True),
    "until": ("until", Clock(240, 720, word="light"), True),
    "lamps": ("lamps", Devices("lamps"), True),
})  # fmt: skip
WAKE_LAMP: Final = Fields({"after": ("after", Number(1, 19), False), "most": ("most", Number(1, 100), False)})
UP: Final = Fields({"rooms": ("rooms", Rooms(), True), "from": ("from", Clock(180, 720), True)})
LIGHT_OF_THE_DAY: Final = Fields({
    phase: (phase, Fields({"brightness": ("level", Number(1, 100), True), "kelvin": ("kelvin", Number(1800, 6500), True)}), True)
    for phase in PHASES
})  # fmt: skip
MONTHS: Final = Choice(*KEPT_MONTHS)


class Levels(Form):
    """Which messages somebody gets."""

    def take(self, draft: _Draft, where: str, given: Any, old: Any) -> Any:
        told, found = len(draft.problems), []
        for number, level in enumerate(draft.items(where, given, len(LEVELS))):
            if Choice(*LEVELS).take(draft, f"{where}[{number}]", level, None) is SKIP:
                continue
            if level in found:
                draft.problem(f"{where}[{number}]", "is there twice")
            else:
                found.append(level)
        if len(draft.problems) > told:
            return SKIP
        return old if old is not None and set(old) == set(found) else [level for level in LEVELS if level in found]


MESSAGES: Final = Each("person", Levels())
