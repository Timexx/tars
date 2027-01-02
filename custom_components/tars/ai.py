"""Setting up TARS with an AI, see docs/ai.md: what it reads, what it proposes, and the entrance.

An AI can only propose. What it proposes waits next to the settings until an administrator says yes in TARS. Nothing
here switches, saves or removes anything on the word of an AI.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from importlib.util import find_spec
from typing import TYPE_CHECKING, Any, Final

import probatio as vol
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    SOURCE_USER,
    ConfigEntry,
    ConfigEntryChange,
    ConfigEntryState,
)
from homeassistant.const import CONF_LLM_HASS_API
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import llm
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.ulid import ulid_now

from . import proposal
from .const import DOMAIN, PICTURES
from .inventory import async_inventory
from .names import name
from .proposal_forms import MODE_ICONS, MOMENT_ICONS
from .settings import Settings
from .store import ConflictError

if TYPE_CHECKING:
    from .scenes import Scenes
    from .store import Memory, SettingsStore

_LOGGER = logging.getLogger(__name__)

API_ID: Final = DOMAIN
# takes the registered API away again
_API: HassKey[Callable[[], None]] = HassKey("tars_llm_api")
# the integration of Home Assistant through which an AI comes in
MCP: Final = "mcp_server"
# what an entrance TARS opens is limited to
NARROW: Final = {"all_llm_apis": False, CONF_LLM_HASS_API: [API_ID], "require_admin": True, "read_only": False}
# names in Memory
WAITING: Final = "proposal"
BECAME: Final = "proposal_became"
ENTRANCE: Final = "ai_entrance"
# whether an AI may also see and set people, guests and cameras
WHOLE: Final = "ai_whole"
# set only while TARS itself adds the entrance, and only for that task
_OPENING: ContextVar[bool] = ContextVar("tars_opening_entrance", default=False)

NOT_YET: Final = (
    "TARS is not set up yet. Ask the person to open TARS in Home Assistant and choose a language, then try again."
)
LANGUAGE_NAMES: Final = {"en": "English", "de": "German"}
# characters in one line of the home, for copying
WIDE: Final = 180

EXAMPLE: Final = """{
  "tars": 1,
  "say": "What this is and why, and what you had to guess, at most 500 characters",
  "rooms": [{"name": "Living room", "floor": "Ground floor", "kind": "living", "devices": ["<id>", "<id>"]}],
  "names": {"<id>": "Reading lamp"},
  "lamps": {"<id of a socket>": true},
  "hidden": ["<id>"],
  "day": {"work": {"waking": "06:30"}, "free": {"waking": "06:45"}, "free_days": ["sat", "sun"]},
  "modes": {"holiday": true, "party": false},
  "quiet": {"from": "22:00", "to": "07:00"},
  "features": {"motion": {"on": true, "rooms": ["Hallway"], "minutes": 5, "each": {"Kitchen": {"after": 60}}}, "follow": {"on": false}},
  "moments": {"Film night": {"room": "Living room", "icon": "film", "plays": "button",
    "groups": {"Above": ["<id>"], "Below": ["<id>"]},
    "steps": [{"group": "Above", "at": 0, "takes": 3}, {"group": "Below", "at": 2, "takes": 4}],
    "looks": {"all": {"<id>": "off", "<id>": {"brightness": 15, "kelvin": 2200}}}}},
  "room_modes": {"Bath": {"room": "Bathroom", "icon": "bath", "light": {"<id>": {"brightness": 20, "kelvin": 2000}},
    "candle": ["<id>"], "motion": "ignore", "empty": 15, "until": null}},
  "scenes": {"Living room": {"top": ["Cosy", "Reading"], "saved": {"Reading": {"light": {"<id>": {"brightness": 80, "kelvin": 3000}}}}}},
  "picture": {"name": "sea", "animals": true}
}"""

# the guide: for whom ("": everybody, "tools": the AI is connected, "copy": it is not, "whole" and "narrow": whether it may
# see and set people, guests and cameras), in English, in German
GUIDE: Final[tuple[tuple[str, str, str], ...]] = (
    (
        "",
        "Help me set up TARS for my home. TARS runs the light and a few other things in Home Assistant, by the "
        "time of day and by what happens.",
        "Hilf mir, TARS für mein Zuhause einzurichten. TARS steuert das Licht und ein paar andere Dinge in Home "
        "Assistant, nach der Tageszeit und nach dem, was passiert.",
    ),
    (
        "",
        "You can only propose. Nothing changes until I have looked at your proposal in TARS and accepted it, so "
        "never say that something is set up, saved or switched.",
        "Du kannst nur vorschlagen. Es ändert sich nichts, bis ich deinen Vorschlag in TARS angesehen und "
        "übernommen habe. Sag also nie, etwas sei eingerichtet, gespeichert oder geschaltet.",
    ),
    (
        "",
        "Talk with me in English, in everyday words, without technical terms and without ids. Ask about one topic "
        "at a time, in this order: rooms; devices (where they belong, other names, which ones I don't want to "
        "see); my day (getting up, evening, going to bed, days off, and when I want quiet from messages); "
        "features; and last what makes it special: light moments, room modes, scenes. If I already say what I want, do just that "
        "and ask about nothing else. Suggest an answer from what is there, so that I only have to correct it. Tell me what you had "
        "to guess. What works well without being set stays as it is.",
        "Sprich Deutsch mit mir, in Alltagsworten, ohne Fachbegriffe und ohne ids, und duze mich. Frag immer nur "
        "zu einem Thema, in dieser Reihenfolge: Räume; Geräte (wohin sie gehören, andere Namen, welche ich nicht "
        "sehen will); mein Tag (Aufstehen, Abend, Schlafen, freie Tage und wann ich Ruhe vor Meldungen will); "
        "Funktionen; und zuletzt, was es besonders macht: Lichtmomente, Raum-Modi, Szenen. Sage ich schon, was ich will, mach genau "
        "das und frag sonst nichts. Schlag aus dem, was da ist, eine Antwort vor, sodass ich nur noch korrigieren muss. Sag mir, "
        "was du raten musstest. Was auch ohne Einstellen gut läuft, bleibt, wie es ist.",
    ),
    (
        "",
        "Never ask for passwords or keys. You don't see who is at home or what devices do right now, and you don't need to. "
        "These things I do in TARS myself: starting it, pairing the Hue Bridge, inviting a guest, switching on an extra, and what "
        "happens to existing automations.",
        "Frag nie nach Passwörtern oder Schlüsseln. Du siehst nicht, wer zu Hause ist oder was die Geräte gerade tun, und "
        "brauchst das auch nicht. Das mache ich selbst in TARS: es starten, die Hue Bridge koppeln, einen Gast einladen, ein Extra "
        "einschalten, und was mit vorhandenen Automationen passiert.",
    ),
    (
        "narrow",
        'People, guests and cameras you neither see nor set. Only if I want something with them, tell me that I can allow it in '
        'TARS: settings, "AI access", "People, guests and cameras".',
        "Personen, Gäste und Kameras siehst du nicht und stellst du nicht ein. Nur wenn ich damit etwas will, sag mir, dass ich es in "
        "TARS erlauben kann: Einstellungen, „KI-Zugang“, „Personen, Gäste und Kameras“.",
    ),
    (
        "whole",
        "I have allowed you to see the names of people and cameras, and to propose who gets messages, how guest access works and "
        "which cameras film. Never suggest more of that than I ask for. You never see a picture.",
        "Ich habe dir erlaubt, die Namen von Personen und Kameras zu sehen und vorzuschlagen, wer welche Meldungen bekommt, wie der "
        "Gästezugang läuft und welche Kameras aufnehmen. Schlag davon nie mehr vor, als ich will. Bilder siehst du nie.",
    ),
    (
        "tools",
        "Read my home with tars_read first. Check a proposal with tars_check, then hand it over with "
        "tars_propose. Then tell me to open TARS in Home Assistant, where it waits. A new proposal takes the "
        "place of the one before.",
        "Lies zuerst mit tars_read mein Zuhause. Prüfe einen Vorschlag mit tars_check und übergib ihn dann mit "
        "tars_propose. Sag mir dann, dass ich TARS in Home Assistant öffne, dort wartet er. Ein neuer Vorschlag "
        "ersetzt den vorherigen.",
    ),
    (
        "copy",
        "At the end, answer with one proposal as a JSON object in a code block. I paste your whole answer into "
        "TARS, which tells me if something does not fit.",
        "Antworte zum Schluss mit genau einem Vorschlag als JSON-Objekt in einem Codeblock. Ich füge deine ganze "
        "Antwort in TARS ein, das mir sagt, falls etwas nicht passt.",
    ),
    (
        "",
        'A proposal is one JSON object like this. Everything except "tars" is optional. What is missing stays as '
        "it is, also inside of a feature. A list you give takes the place of the whole old list. null takes something away:",
        'Ein Vorschlag ist ein JSON-Objekt wie dieses. Alles außer "tars" ist freiwillig. Was fehlt, bleibt wie '
        "es ist, auch innerhalb einer Funktion. Eine Liste, die du angibst, ersetzt die ganze alte Liste. null nimmt etwas weg:",
    ),
    ("", EXAMPLE, EXAMPLE),
    (
        "",
        '- "now" is how TARS is set up today, in the form of a proposal.\n'
        '- "say" is for me: in English, what you suggest and why, without ids.\n'
        "- Say which device by its id, never by its name. Say rooms and floors by name.\n"
        '- "rooms" is the whole list, in the order I see: a room that is not in it is gone, a device in none of '
        'them has no room. A room without "devices" keeps those it has. To rename a room, give the new "name" and '
        'the present one as "was", then it keeps everything that is set for it.\n'
        '- "kind" is one of the room_kinds and gives a room its icon. None of them fits, or it is fine as it is: leave '
        'it out, there is no need to ask about it. "floor" is one of the floors, leave it out if there are none.\n'
        '- "names" gives devices another name. "lamps" says in which sockets there is a lamp, so that TARS treats '
        'them as light. "hidden" is the whole list of devices I don\'t want to see in TARS. "groups" in a room are lamps I see '
        'together, by the name of the group. "places" says where a lamp is in the picture of its room: [percent from the left, from above].\n'
        '- "day" holds the times that change, for workdays and for days off. In their order: early (dim light for '
        "whoever is up before the others), waking (getting up), active (bright light for bathroom and breakfast), "
        "day (daylight is enough), evening (cosy light), winddown (dimmer and calmer), night (going to bed). A "
        "time that passes the next one needs that one moved as well. A time after midnight belongs to the night "
        'before. "free_days" are written mon to sun. The evening before a day off already goes by the times for '
        "days off.\n"
        '- "modes" are what I can choose in TARS: holiday (at home with time off, every day like a day off), away '
        "(everybody is travelling), guests (somebody stays overnight), party. true: I can choose it. It switches "
        "nothing on.\n"
        '- "quiet": from when to when ordinary messages make no sound. Danger and urgent ones always do.\n'
        '- "features": "on" and the options listed for each feature.\n'
        '- More about "day": null as a time leaves it out, the one before goes on. "light" is how bright (percent) and how warm '
        '(kelvin) it is at each time. "hold": how long light somebody sets by hand stays, "hour", "night" or "morning". "power": '
        'whether a Hue lamp that gets power again goes on as "usual" or its light is to "stay". "dusk": true, cosy as soon as the sun sets. '
        '"up": whoever is in one of these rooms from this time on is up, and the day begins.\n'
        '- "moments" are light that comes step by step. Only those you name change, a new name is a new one, "name" inside gives another name, '
        'null deletes it. "plays": "room" is how the light of the room always goes on, one for each room, "button" is one to tap. '
        '"groups": lamps that go together. "steps": which group goes on "at" which second and how many seconds it "takes". "to" is "look", '
        '"off" or a light of its own. "stay": true only happens if somebody is still there, for late steps. "steps_off" is the way off, '
        'without it TARS finds one. "looks": how each lamp is afterwards, "all" always, and a time of the day such as "night" only for the '
        'lamps that are different then.\n'
        '- A light is "off" or {"brightness": percent, "kelvin": 2000 to 6500 or "rgb": [255, 120, 40]}. In moments and room modes '
        '"with_the_day": 90 instead of brightness means 90 percent of the light of the day, warmer in the evening by itself.\n'
        '- "room_modes" make a room different for a while, by their name as with moments. "light" is the whole list of its lamps, "candle" '
        'those that flicker, "motion": "ignore" or "use" for light on motion, "empty": minutes without anybody until it ends, "until": when it ends at the latest.\n'
        '- "scenes", room by room: "top" is the whole list of those on the page of the room, in their order, the others are under "more". '
        '"saved" are those made in TARS: a new name makes a new one from "light", null deletes one. Those of Hue and other apps you can only sort.\n'
        '- "picture" is the cover picture, one of the pictures. "language" is "en" or "de".',
        '- "now" ist, wie TARS heute eingestellt ist, in der Form eines Vorschlags.\n'
        '- "say" ist für mich: auf Deutsch, was du vorschlägst und warum, ohne ids.\n'
        "- Ein Gerät nennst du über seine id, nie über den Namen. Räume und Etagen nennst du beim Namen.\n"
        '- "rooms" ist die ganze Liste, in der Reihenfolge, die ich sehe: Ein Raum, der fehlt, ist weg, ein Gerät '
        'in keinem davon hat keinen Raum. Ein Raum ohne "devices" behält seine. Um einen Raum umzubenennen, gib '
        'den neuen Namen als "name" und den jetzigen als "was" an, dann behält er alles, was für ihn eingestellt '
        "ist.\n"
        '- "kind" ist eine der room_kinds und gibt einem Raum sein Symbol. Passt keine oder ist es gut, wie es ist, '
        'lass es weg, danach musst du nicht fragen. "floor" ist eine der Etagen, gibt es keine, lass es weg.\n'
        '- "names" gibt Geräten einen anderen Namen. "lamps" sagt, in welchen Steckdosen eine Lampe steckt, dann '
        'behandelt TARS sie als Licht. "hidden" ist die ganze Liste der Geräte, die ich in TARS nicht sehen will.\n'
        '- "day" enthält die Zeiten, die sich ändern, für Arbeitstage (work) und freie Tage (free). In ihrer '
        "Reihenfolge: early (gedämpftes Licht für alle, die früher wach sind), waking (Aufstehen), active (helles "
        "Licht für Bad und Frühstück), day (Tageslicht reicht), evening (gemütliches Licht), winddown (dunkler "
        "und ruhiger), night (Schlafen). Eine Zeit, die an der nächsten vorbeirückt, braucht auch für die nächste "
        'eine neue. Eine Zeit nach Mitternacht gehört zur Nacht davor. "free_days" schreibst du mon, tue, wed, '
        "thu, fri, sat, sun. Der Abend vor einem freien Tag läuft schon nach den Zeiten für freie Tage.\n"
        '- "modes" ist, was ich in TARS auswählen kann: holiday (zu Hause und frei, jeder Tag wie ein freier '
        "Tag), away (alle sind verreist), guests (jemand übernachtet), party. true heißt: Ich kann es auswählen. "
        "Eingeschaltet wird damit nichts.\n"
        '- "quiet": von wann bis wann normale Meldungen keinen Ton machen. Gefahr und Eiliges klingelt immer.\n'
        '- "features": "on" und die Optionen, die bei jeder Funktion stehen.\n'
        '- Mehr zu "day": null statt einer Zeit lässt sie weg, die davor geht weiter. "light" ist, wie hell (Prozent) und wie warm '
        '(Kelvin) es zu jeder Zeit ist. "hold": wie lange Licht bleibt, das jemand von Hand einstellt, "hour", "night" oder "morning". '
        '"power": ob eine Hue-Lampe, die wieder Strom hat, weitermacht wie gewohnt ("usual") oder ihr Licht bleibt ("stay"). "dusk": true, '
        'gemütlich, sobald die Sonne untergeht. "up": Wer ab dieser Zeit in einem dieser Räume ist, ist wach, und der Tag beginnt.\n'
        '- "moments" sind Lichtmomente: Licht, das Schritt für Schritt kommt. Nur die, die du nennst, ändern sich. Ein neuer Name ist ein neuer, '
        '"name" darin benennt um, null löscht. "plays": "room" ist, wie das Licht des Raums immer angeht, einer je Raum, "button" ist einer zum '
        'Antippen. "groups": Lampen, die zusammengehören. "steps": welche Gruppe nach wie vielen Sekunden ("at") beginnt und wie viele es dauert '
        '("takes"). "to" ist "look", "off" oder ein eigenes Licht. "stay": true nur, wenn dann noch jemand da ist, für späte Schritte. '
        '"steps_off" ist der Weg zurück, ohne ihn findet TARS selbst einen. "looks": wie jede Lampe danach ist, "all" immer, und eine '
        'Tageszeit wie "night" nur für die Lampen, die dann anders sind.\n'
        '- Ein Licht ist "off" oder {"brightness": Prozent, "kelvin": 2000 bis 6500 oder "rgb": [255, 120, 40]}. Bei Lichtmomenten und '
        'Raum-Modi heißt "with_the_day": 90 statt brightness: 90 Prozent vom Licht der Tageszeit, abends von allein wärmer.\n'
        '- "room_modes" machen einen Raum für eine Weile anders, mit Namen wie bei den Lichtmomenten. "light" ist die ganze Liste ihrer Lampen, '
        '"candle" die, die flackern, "motion": "ignore" oder "use" für Licht bei Bewegung, "empty": Minuten ohne jemanden, bis er endet, '
        '"until": wann er spätestens endet.\n'
        '- "scenes", Raum für Raum: "top" ist die ganze Liste der Szenen auf der Seite des Raums, in ihrer Reihenfolge, die anderen stehen unter '
        '"more". "saved" sind die in TARS gespeicherten: Ein neuer Name macht aus "light" eine neue, null löscht eine. Die von Hue und anderen '
        'Apps kannst du nur sortieren.\n'
        '- "picture" ist das Titelbild, eines der pictures. "language" ist "en" oder "de".',
    ),
)
HOME_HEADING: Final = {"en": "Here is my home:", "de": "Das ist mein Zuhause:"}


def guide(language: str, way: str = "tools", whole: bool = False) -> str:
    """How an AI helps, for one of the two ways. `whole`: with people, guests and cameras."""
    column = 2 if language == "de" else 1
    return "\n\n".join(part[column] for part in GUIDE if part[0] in ("", way, "whole" if whole else "narrow"))


def seal(settings: Settings) -> str:
    """Names exactly these settings, with what happens to the scenes. It is no secret, it only says "this result"."""
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()


class NothingWaiting(LookupError):
    """There is no proposal to say yes or no to."""


class Ai:
    """The waiting proposal, the tools and the entrance."""

    def __init__(self, hass: HomeAssistant, store: SettingsStore, memory: Memory) -> None:
        self.hass, self.store, self.memory = hass, store, memory
        # set by `Tars`: they are kept beside the settings
        self.scenes: Scenes | None = None
        self._possible = False
        self._lock = asyncio.Lock()
        # what the page was told last, and the proposal, the settings and the devices it was worked out for
        self._kept: tuple[tuple[str, int, dict[str, Any], bool, Any], dict[str, Any]] | None = None
        self._listeners: list[Callable[[], None]] = []
        self._stops: list[Callable[[], None]] = []
        self._unregister: Callable[[], None] | None = None

    async def async_load(self) -> None:
        # only whether it is there: loading it is up to Home Assistant, when the entrance is opened
        found = await self.hass.async_add_import_executor_job(find_spec, f"homeassistant.components.{MCP}")
        self._possible = found is not None

    async def async_start(self) -> None:
        # as with actions, who started last answers: the registry itself refuses a second one
        if previous := self.hass.data.pop(_API, None):
            previous()
        api = TarsApi(hass=self.hass, id=API_ID, name="TARS", ai=self)
        self._unregister = self.hass.data[_API] = llm.async_register_api(self.hass, api)
        self._stops = [async_dispatcher_connect(self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._entry_changed)]

    async def async_stop(self) -> None:
        while self._stops:
            self._stops.pop()()
        if self._unregister and self.hass.data.get(_API) is self._unregister:
            self.hass.data.pop(_API)()
        self._unregister = None

    # ------------------------------------------------------------------ who may

    async def async_allowed(self, llm_context: llm.LLMContext) -> bool:
        """An administrator in person, through the open entrance. No voice assistant, no request without a person."""
        context = llm_context.context
        if llm_context.platform != MCP or context is None or not context.user_id or self.entrance != "open":
            return False
        user = await self.hass.auth.async_get_user(context.user_id)
        return bool(user and user.is_active and user.is_admin and not user.system_generated)

    # ------------------------------------------------------------------ what it reads

    @property
    def language(self) -> str:
        return self.store.language or ("de" if self.hass.config.language.startswith("de") else "en")

    @property
    def whole(self) -> bool:
        """Whether a person has allowed an AI to see and set people, guests and cameras."""
        return self.memory.get(WHOLE) is True

    def async_allow(self, whole: bool) -> None:
        self.memory.async_set(WHOLE, whole or None)
        # a proposal that is waiting may fit no more, or fit again
        self._tell()

    def inventory(self, settings: Settings | None) -> dict[str, Any]:
        """The devices of the home, what an AI may know of them, and the scenes."""
        found = async_inventory(self.hass)
        scenes = self.scenes.told(settings, found) if self.scenes and settings else {}
        return {**found, "whole": self.whole, proposal.SCENES: scenes}

    def home(self, settings: Settings) -> dict[str, Any]:
        """The home as an AI may see it: names of rooms and devices, what is set, what can be set."""
        inventory, whole = self.inventory(settings), self.whole
        areas = {area["id"]: area["name"] for area in inventory["areas"]}
        home = {
            "language": LANGUAGE_NAMES[settings["language"]],
            "floors": [floor["name"] for floor in settings["floors"]],
            "room_kinds": {kind: label for kind, label, _ in proposal.ROOM_KINDS},
            "devices": [_device(device, settings, areas) for device in proposal.seen(inventory)],
            **({"people": [person["name"] for person in inventory["people"]]} if whole else {}),
            "now": proposal.present(settings, inventory),
            "features": {
                key: {"does": does, "options": {name: option.about for name, option in proposal.offered(key, whole).items()}}
                for key, (does, _) in proposal.FEATURE_HELP.items()
            },
            **({"messages": "danger, urgent, normal and quiet: which of them each person gets"} if whole else {}),
            "pictures": list(PICTURES),
            "icons": {"moments": list(MOMENT_ICONS), "room_modes": list(MODE_ICONS)},
            "last_proposal": self._last(),
        }
        return proposal.shorten(home, proposal.short_ids(inventory))

    def _last(self) -> dict[str, Any] | None:
        """What became of what was proposed last."""
        if waiting := self.waiting:
            return {"state": "waiting", "at": waiting["at"]}
        return self.memory.get(BECAME)

    def text(self, copy: bool) -> str:
        """What a person gives to their AI. With `copy` it brings the home along."""
        language = self.language
        if not copy:
            return guide(language, whole=self.whole)
        home = self.home(self.store.settings)
        del home["last_proposal"]
        return f"{guide(language, 'copy', self.whole)}\n\n{HOME_HEADING[language]}\n{lines(home)}"

    # ------------------------------------------------------------------ proposals

    @property
    def waiting(self) -> dict[str, Any] | None:
        return self.memory.get(WAITING)

    def check(self, changes: Any) -> tuple[list[str], list[str]]:
        """The problems, or what it would change in a few words. Nothing is stored."""
        if (settings := self.store.settings) is None:
            return [NOT_YET], []
        inventory = self.inventory(settings)
        try:
            after = proposal.apply(settings, inventory, changes)
        except proposal.Refused as refused:
            return refused.problems, []
        return [], proposal.words(settings, after, inventory, proposal.tidy(changes))

    def propose(self, changes: Any, way: str) -> tuple[list[str], list[str]]:
        """The same check. Without problems it waits for the person, in place of an earlier one."""
        problems, words = self.check(changes)
        if problems:
            _LOGGER.info("A proposal was refused")
            return problems, words
        waiting = {"id": ulid_now(), "changes": proposal.tidy(changes), "way": way, "at": dt_util.utcnow().isoformat()}
        self.memory.async_set(WAITING, waiting)
        _LOGGER.info("A proposal came")
        self._tell()
        return [], words

    def proposal_view(self) -> dict[str, Any] | None:
        """For the page: what it leads to, whole and for every choice of parts, each with its seal.

        Worked out once and kept until the proposal, the settings or the devices are others.
        """
        if (waiting := self.waiting) is None:
            self._kept = None
            return None
        settings = self.store.settings
        # the scenes only matter to a proposal that speaks of them
        speaks = isinstance(waiting["changes"], dict) and proposal.SCENES in waiting["changes"]
        found = async_inventory(self.hass)
        scenes = self.scenes.told(settings, found) if speaks and self.scenes and settings else None
        seen = (waiting["id"], self.store.revision, found, self.whole, scenes)
        if self._kept is None or self._kept[0] != seen:
            self._kept = (seen, self._view(waiting, {**found, "whole": self.whole, proposal.SCENES: scenes or {}}))
        return self._kept[1]

    def _view(self, waiting: dict[str, Any], inventory: dict[str, Any]) -> dict[str, Any]:
        shown = {key: waiting[key] for key in ("id", "way", "at")}
        shown |= {"say": proposal.said(waiting["changes"]), "settings": None, "parts": [], "seal": None, "fewer": []}
        if (settings := self.store.settings) is None:
            return shown
        try:
            results = proposal.ways(settings, inventory, waiting["changes"])
        except proposal.Refused:
            return shown
        # nothing in it: it changes nothing
        whole, *fewer = [
            {
                "parts": list(parts),
                "settings": {key: value for key, value in after.items() if key != proposal.SCENES},
                "scenes": proposal.scene_changes(settings, after, inventory),
                "seal": seal(after),
            }
            for parts, after in (results or {(): settings}).items()
        ]
        return shown | whole | {"fewer": fewer}

    async def async_back(self, proposal_id: str) -> bool:
        """The scenes as they were before this proposal was accepted. The page brings back the settings itself."""
        beside = self.store.beside(proposal_id)
        return bool(
            beside and self.scenes and await self.scenes.async_take_back(beside["scenes"]["before"], beside["scenes"]["after"])
        )

    async def async_accept(self, proposal_id: str, revision: int, parts: list[str], seen: str) -> None:
        """The yes of a person to the result they have seen, named by its seal. Saved like any change, with undo."""
        if (waiting := self.waiting) is None:
            raise NothingWaiting
        if waiting["id"] != proposal_id or revision != self.store.revision or self.store.settings is None:
            raise ConflictError
        settings = self.store.settings
        after = proposal.apply(settings, self.inventory(settings), waiting["changes"], parts)
        # a device or a scene that has come or gone since can lead to something else, without any news of it
        if seal(after) != seen:
            raise ConflictError
        changes, label = after.pop(proposal.SCENES, None), name("ai_accepted", after["language"])
        if not changes or self.scenes is None:
            await self.store.async_save(after, revision, label)
        else:
            before = self.scenes.copy()
            if (now := await self.scenes.async_take(changes, settings, async_inventory(self.hass))) is None:
                raise ConflictError
            try:
                await self.store.async_save(after, revision, label, {"proposal": proposal_id, "scenes": {"before": before, "after": now}})
            except BaseException:
                await self.scenes.async_take_back(before, now)
                raise
        self._done("accepted", proposal_id, parts=[part for part in proposal.PARTS if part in parts])

    def decline(self, proposal_id: str | None = None) -> None:
        if (waiting := self.waiting) is None:
            raise NothingWaiting
        if proposal_id is not None and waiting["id"] != proposal_id:
            raise ConflictError
        self._done("declined", waiting["id"])

    def _done(self, became: str, proposal_id: str, **more: Any) -> None:
        # one that came in the meantime keeps waiting
        if (waiting := self.waiting) and waiting["id"] == proposal_id:
            self.memory.async_set(WAITING, None)
        self.memory.async_set(BECAME, {"state": became, "at": dt_util.utcnow().isoformat(), **more})
        self._tell()

    # ------------------------------------------------------------------ the entrance

    @property
    def entrance(self) -> str:
        """An entrance that is there but not running is nothing TARS may change, so it can't be opened from here."""
        entries = self.hass.config_entries.async_entries(MCP)
        if any(entry.state is ConfigEntryState.LOADED for entry in entries):
            return "open"
        return "closed" if self._possible and not entries else "unavailable"

    def view(self) -> dict[str, Any]:
        return {"entrance": self.entrance, "ours": self._ours() is not None, "whole": self.whole}

    def _ours(self) -> ConfigEntry | None:
        """The entrance TARS opened, as long as nobody has changed it."""
        if not (saved := self.memory.get(ENTRANCE)):
            return None
        entry = self.hass.config_entries.async_get_entry(saved["entry"])
        return entry if entry is not None and _shape(entry) == saved else None

    async def async_open(self) -> bool:
        """An entrance that is there already stays exactly as it is."""
        async with self._lock:
            if self.entrance != "closed":
                return self.entrance == "open"
            try:
                opened = await self._async_add()
            except Exception as error:
                _LOGGER.warning("The entrance for an AI could not be opened: %s", type(error).__name__)
                opened = False
            self._tell()
            return opened

    async def _async_add(self) -> bool:
        """Through the config flow of Home Assistant, which would open every API to administrators. So the new entry
        is narrowed the moment it is added, which is before it is set up: there is no moment in which it serves more."""
        stop = async_dispatcher_connect(self.hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._narrow)
        token = _OPENING.set(True)
        try:
            result = await self.hass.config_entries.flow.async_init(MCP, context={"source": SOURCE_USER}, data={})
        finally:
            _OPENING.reset(token)
            stop()
        if result["type"] is not FlowResultType.CREATE_ENTRY:
            # it asks something TARS doesn't know: leave no half open dialog behind
            if result["type"] is not FlowResultType.ABORT:
                self.hass.config_entries.flow.async_abort(result["flow_id"])
            return False
        entry = result["result"]
        narrow = all(entry.data.get(key) == value for key, value in NARROW.items())
        if not narrow or entry.state is not ConfigEntryState.LOADED:
            await self.hass.config_entries.async_remove(entry.entry_id)
            return False
        self.memory.async_set(ENTRANCE, _shape(entry))
        await self.memory.async_flush()
        return True

    @callback
    def _narrow(self, change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if change is ConfigEntryChange.ADDED and entry.domain == MCP and _OPENING.get():
            self.hass.config_entries.async_update_entry(entry, data={**entry.data, **NARROW}, title="TARS")

    async def async_close(self) -> bool:
        """Takes away the entrance TARS opened and nobody has changed since. Never any other."""
        async with self._lock:
            if (entry := self._ours()) is None:
                return False
            await self.hass.config_entries.async_remove(entry.entry_id)
            self.memory.async_set(ENTRANCE, None)
            self._tell()
            return True

    # ------------------------------------------------------------------ telling

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def stop() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return stop

    @callback
    def _entry_changed(self, change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == MCP:
            self._tell()

    @callback
    def _tell(self) -> None:
        for listener in list(self._listeners):
            listener()


def lines(value: Any, depth: int = 0) -> str:
    """JSON a person can still look at, and short enough to be pasted: what fits stands in one line."""
    flat = json.dumps(value, ensure_ascii=False)
    if len(flat) <= WIDE or not isinstance(value, dict | list) or not value:
        return flat
    pad = " " * (depth + 1)
    if isinstance(value, dict):
        parts = [
            f"{pad}{json.dumps(key, ensure_ascii=False)}: {lines(item, depth + 1)}" for key, item in value.items()
        ]
        return "{\n" + ",\n".join(parts) + "\n" + " " * depth + "}"
    if all(isinstance(item, str) for item in value):
        return flat
    return "[\n" + ",\n".join(f"{pad}{lines(item, depth + 1)}" for item in value) + "\n" + " " * depth + "]"


def _shape(entry: ConfigEntry) -> dict[str, Any]:
    """Everything a person could change about an entrance."""
    return {
        "entry": entry.entry_id,
        "title": entry.title,
        "data": dict(entry.data),
        "options": dict(entry.options),
        "off": entry.disabled_by is not None,
    }


def _device(device: dict[str, Any], settings: Settings, areas: dict[str, str]) -> dict[str, Any]:
    """Name, kind and what it can. Never its entities or its state."""
    placed = settings["devices"].get(device["id"], {})
    shown = {"id": device["id"], "name": placed.get("name") or device["name"], "kind": device["kind"]}
    if device.get("area") in areas:
        shown["area"] = areas[device["area"]]
    if device.get("can"):
        shown["can"] = device["can"]
    return shown


# ------------------------------------------------------------------ the tools

_READS: Final = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True, open_world=False)
_PROPOSES: Final = llm.ToolAnnotations(read_only=False, destructive=False, idempotent=True, open_world=False)
_PROPOSAL: Final = vol.Schema(
    {vol.Required("proposal", description='The proposal as one JSON object with "tars": 1, see tars_read'): dict}
)


class _Tool(llm.Tool):
    integration = DOMAIN
    annotations = _READS

    def __init__(self, ai: Ai) -> None:
        self.ai = ai

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> llm.ToolResult:
        # once more: who was an administrator a moment ago may be none now
        if not await self.ai.async_allowed(llm_context):
            return llm.ToolResult(data={"problems": ["not allowed"]}, error=True)
        if (settings := self.ai.store.settings) is None:
            return llm.ToolResult(data={"problems": [NOT_YET]}, error=True)
        try:
            return self.run(settings, tool_input.tool_args)
        except proposal.Refused as refused:
            return llm.ToolResult(data={"problems": refused.problems}, error=True)

    def run(self, settings: Settings, args: dict[str, Any]) -> llm.ToolResult:
        raise NotImplementedError


def _given(args: dict[str, Any]) -> Any:
    if set(args) != {"proposal"}:
        raise proposal.Refused(['give one argument, "proposal", with the JSON object'])
    value = args["proposal"]
    return proposal.read(value) if isinstance(value, str) else value


class _Read(_Tool):
    name = "tars_read"
    description = (
        "Read the home before anything else: floors, rooms, devices, what is set now in the form of a proposal, "
        "every feature with its options, and what became of the last proposal."
    )

    def run(self, settings: Settings, args: dict[str, Any]) -> llm.ToolResult:
        return llm.ToolResult(data={"guide": guide(settings["language"], whole=self.ai.whole), **self.ai.home(settings)})


class _Check(_Tool):
    name = "tars_check"
    description = "Check a proposal without handing it over. Returns every problem, or what it would change."
    parameters = _PROPOSAL

    def run(self, settings: Settings, args: dict[str, Any]) -> llm.ToolResult:
        problems, changes = self.ai.check(_given(args))
        return llm.ToolResult(data={"problems": problems} if problems else {"problems": [], "changes": changes})


class _Propose(_Tool):
    name = "tars_propose"
    description = (
        "Hand a proposal to the person. It changes nothing: they look at it in TARS and say yes or no. "
        "A new one takes the place of the one before."
    )
    parameters = _PROPOSAL
    annotations = _PROPOSES

    def run(self, settings: Settings, args: dict[str, Any]) -> llm.ToolResult:
        problems, changes = self.ai.propose(_given(args), "mcp")
        if problems:
            return llm.ToolResult(data={"proposed": False, "problems": problems}, error=True)
        after = "Nothing has changed yet. Tell the person to open TARS in Home Assistant and look at it there."
        return llm.ToolResult(data={"proposed": True, "changes": changes, "next": after})


@dataclass(slots=True, kw_only=True)
class TarsApi(llm.API):
    """Registered without `requires_admin`: that raises, and would break the other APIs it is merged with."""

    ai: Ai

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        allowed = await self.ai.async_allowed(llm_context)
        return llm.APIInstance(
            api=self,
            api_prompt=guide(self.ai.language, whole=self.ai.whole) if allowed else "",
            llm_context=llm_context,
            tools=[_Read(self.ai), _Check(self.ai), _Propose(self.ai)] if allowed else [],
        )
