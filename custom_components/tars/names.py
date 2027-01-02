"""Names and sentences of TARS in Home Assistant. They follow the language of TARS, not the one of Home Assistant."""

from __future__ import annotations

from typing import Final

# key: (English, German). docs/voice.md applies.
NAMES: Final[dict[str, tuple[str, str]]] = {
    "day_phase": ("Time of day", "Tageszeit"),
    "light_level": ("Light through the day", "Tageskurve"),
    "light_warmth": ("Warmth through the day", "Tageskurve Lichtfarbe"),
    "house_mode": ("House mode", "Hausmodus"),
    "status": ("Status", "Status"),
    "holiday": ("Holiday at home", "Urlaub zu Hause"),
    "away": ("Away", "Verreist"),
    "guests": ("Guests", "Besuch"),
    "party": ("Party", "Party"),
    "night_now": ("Night now", "Nacht jetzt"),
    "up_now": ("We are up", "Wir sind wach"),
    "guests_resting": ("Night rest for guests", "Nachtruhe für Besuch"),
    # secure guest access: the welcome on a guest's phone, and messages to the hosts
    "guests_hello": ("Hello, {name}.", "Hallo, {name}."),
    "guests_welcome": ("Welcome.", "Willkommen."),
    "guests_remote": (
        "Your phone becomes the remote for your room.",
        "Dein Handy wird zur Fernbedienung für dein Zimmer.",
    ),
    "guests_who": ("Who are you?", "Wer bist du?"),
    "guests_go": ("Let's go", "Los geht's"),
    "guests_phone": ("{name}'s phone is connected.", "Das Handy von {name} ist verbunden."),
    "guests_help": ("Your guest would like help.", "Euer Besuch hätte gern Hilfe."),
    # the step that can be undone after a yes to what an AI proposed
    "ai_accepted": ("Proposal of your AI accepted", "Vorschlag deiner KI übernommen"),
    "test_message": ("This is how messages from TARS arrive.", "So kommen Meldungen von TARS an."),
}


def name(key: str, language: str | None) -> str:
    """The name in the language of TARS, English until one is chosen."""
    return NAMES[key][1 if language == "de" else 0]
