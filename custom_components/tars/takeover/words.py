"""The sentences about what already switches the light, in English and German. docs/voice.md applies."""

from __future__ import annotations

from typing import Final

from ..const import LANGUAGES

# Every pair is (English, German).
type Pair = tuple[str, str]

# When it happens. A clause ends with a comma, both languages go on with the same word order after it.
_WHEN: Final[dict[str, Pair]] = {
    "time": ("At {at}", "Um {at}"),
    "sunset": ("At sunset", "Bei Sonnenuntergang"),
    "sunrise": ("At sunrise", "Bei Sonnenaufgang"),
    "set_time": ("At a set time", "Zu einer festen Zeit"),
    "motion": ("When something moves,", "Wenn sich etwas bewegt,"),
    "arrive": ("When somebody comes home,", "Wenn jemand heimkommt,"),
    "leave": ("When somebody leaves,", "Wenn jemand geht,"),
    "presence": ("When somebody comes or goes,", "Wenn jemand kommt oder geht,"),
    "contact": ("When a door or window moves,", "Wenn sich eine Tür oder ein Fenster bewegt,"),
    "brightness": ("When the brightness changes,", "Wenn sich die Helligkeit ändert,"),
    "weather": ("Depending on the weather", "Je nach Wetter"),
    "calendar": ("With a calendar entry", "Bei einem Kalendereintrag"),
    "timer": ("When a timer ends,", "Wenn ein Timer abläuft,"),
    "hand": ("At the press of a button", "Auf Knopfdruck"),
    "several": ("On several occasions", "Bei mehreren Anlässen"),
    "other": ("When something changes,", "Wenn sich etwas ändert,"),
}

# What happens then
_WHAT: Final[dict[str, Pair]] = {
    "on": ("the light goes on", "geht das Licht an"),
    "off": ("the light goes off", "geht das Licht aus"),
    "on_off": ("the light goes on and off", "geht das Licht an und aus"),
    "ramp": ("the light slowly gets bright", "wird es langsam hell"),
    "toggle": ("the light switches over", "schaltet das Licht um"),
    "unsure": ("some light goes on or off", "geht irgendwo Licht an oder aus"),
}

_MOTION: Final[dict[str, Pair]] = {
    "after": (
        "Motion turns the light on, {minutes} min later it goes off.",
        "Bewegung macht Licht, {minutes} Min. danach geht es aus.",
    ),
    "on": ("Motion turns the light on.", "Bewegung macht Licht."),
    "on_off": ("Motion turns the light on and off.", "Bewegung macht das Licht an und aus."),
    "still": (
        "When nobody has moved for {minutes} min, the light goes off.",
        "{minutes} Min. ohne Bewegung geht das Licht aus.",
    ),
    "off": ("When nothing moves any more, the light goes off.", "Ohne Bewegung geht das Licht aus."),
}

_WORKDAYS: Final[Pair] = ("On workdays", "An Arbeitstagen")

_ALSO: Final[dict[str, Pair]] = {
    "cover_open": ("Open {name}", "{name} öffnen"),
    "cover_close": ("Close {name}", "{name} schließen"),
    "cover": ("Move {name}", "{name} bewegen"),
    "message": ("Message to {name}", "Meldung an {name}"),
    "spoken": ("Spoken message on {name}", "Ansage auf {name}"),
    "climate": ("Heating or cooling: {name}", "Heizen oder Kühlen: {name}"),
    "media": ("Music or TV: {name}", "Musik oder Fernseher: {name}"),
    "fan": ("Fan: {name}", "Lüfter: {name}"),
    "vacuum": ("Robot: {name}", "Roboter: {name}"),
    "switch_on": ("Switch on {name}", "{name} einschalten"),
    "switch_off": ("Switch off {name}", "{name} ausschalten"),
    "switch": ("Switch {name}", "{name} schalten"),
    "helper": ("Set {name}", "{name} setzen"),
    "press": ("Press {name}", "{name} drücken"),
    "timer": ("Run the timer {name}", "Timer {name} stellen"),
    "automation": ("Control the automation {name}", "Automation {name} steuern"),
    "hand": ("What {name} switches by hand", "Was {name} von Hand schaltet"),
    "other": ("Something else: {name}", "Noch etwas: {name}"),
}

_ALSO_UNNAMED: Final[dict[str, Pair]] = {
    "cover_open": ("Open a blind or gate", "Rollo oder Tor öffnen"),
    "cover_close": ("Close a blind or gate", "Rollo oder Tor schließen"),
    "cover": ("Move a blind or gate", "Rollo oder Tor bewegen"),
    "message": ("Send a message", "Eine Meldung schicken"),
    "spoken": ("A spoken message", "Eine Ansage"),
    "climate": ("Heating or cooling", "Heizen oder Kühlen"),
    "media": ("Music or TV", "Musik oder Fernseher"),
    "fan": ("A fan", "Ein Lüfter"),
    "vacuum": ("A robot", "Ein Roboter"),
    "switch_on": ("Switch something on", "Etwas einschalten"),
    "switch_off": ("Switch something off", "Etwas ausschalten"),
    "switch": ("Switch something", "Etwas schalten"),
    "helper": ("Remember a value", "Einen Wert merken"),
    "press": ("Press a button", "Eine Taste drücken"),
    "timer": ("Run a timer", "Einen Timer stellen"),
    "automation": ("Control another automation", "Eine andere Automation steuern"),
    "hand": ("What you switch by hand", "Was du von Hand schaltest"),
    "command": ("Run a command", "Einen Befehl ausführen"),
    "event": ("Tell other programs", "Anderen Programmen Bescheid geben"),
    "other": ("Something else", "Noch etwas anderes"),
}

_HUE: Final[Pair] = (
    "Home Assistant does not say which lamps this automation of the Hue app switches.",
    "Welche Lampen diese Automation der Hue-App schaltet, verrät Home Assistant nicht.",
)
_ADAPTIVE: Final[Pair] = (
    "Changes brightness and warmth of the light through the day.",
    "Ändert Helligkeit und Lichtfarbe im Lauf des Tages.",
)
# about one lamp: "it" in English, "sie" (die Lampe) in German
_OUTSIDE: Final[dict[bool | None, Pair]] = {
    True: ("It mostly goes on around {at}.", "Meist geht sie gegen {at} an."),
    False: ("It mostly goes off around {at}.", "Meist geht sie gegen {at} aus."),
    None: ("It mostly switches around {at}.", "Meist schaltet sie gegen {at} um."),
}
_OUTSIDE_ANY: Final[Pair] = ("Something else switches this lamp.", "Etwas anderes schaltet diese Lampe.")


def _pick(pair: Pair, language: str) -> str:
    return pair[LANGUAGES.index(language) if language in LANGUAGES else 0]


def clock(minutes: int) -> str:
    hour, minute = divmod(minutes % 1440, 60)
    return f"{hour:02d}:{minute:02d}"


def does(language: str, when: str, what: str, at: int | None = None, workdays: bool = False) -> str:
    """One sentence: when it happens, then what happens."""
    start = _pick(_WHEN.get(when, _WHEN["other"]), language).format(at=clock(at or 0))
    if workdays:
        lead = _pick(_WORKDAYS, language)
        if start.endswith(","):
            start = f"{lead}, {start[0].lower()}{start[1:]}"
        else:
            # a German noun keeps its capital, only the leading preposition gets small
            start = f"{lead} {start[0].lower()}{start[1:]}"
    return f"{start} {_pick(_WHAT[what], language)}."


def motion(language: str, kind: str, minutes: int | None = None, workdays: bool = False) -> str:
    """The sentence about light by motion."""
    sentence = _pick(_MOTION[kind], language).format(minutes=minutes)
    if not workdays:
        return sentence
    return f"{_pick(('On workdays:', 'An Arbeitstagen:'), language)} {sentence}"


def also(language: str, kind: str, name: str | None = None) -> str:
    """One thing that would stop as well."""
    if name and kind in _ALSO:
        return _pick(_ALSO[kind], language).format(name=name)
    return _pick(_ALSO_UNNAMED.get(kind, _ALSO_UNNAMED["other"]), language)


def hue(language: str) -> str:
    return _pick(_HUE, language)


def adaptive(language: str) -> str:
    return _pick(_ADAPTIVE, language)


def outside(language: str, at: int | None, on: bool | None) -> str:
    """What is known about something outside Home Assistant that switches a lamp."""
    if at is None:
        return _pick(_OUTSIDE_ANY, language)
    return _pick(_OUTSIDE[on], language).format(at=clock(at))
