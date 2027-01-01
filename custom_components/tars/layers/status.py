"""Layer 6: what matters now? One sentence."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import EVENT_STATE_CHANGED, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util import dt as dt_util

from . import Layer
from .automatic import lamp_entity

if TYPE_CHECKING:
    from ..settings import Settings
    from ..store import Memory, SettingsStore
    from .automatic import AutomaticLayer
    from .hold import HoldLayer
    from .messages import MessagesLayer
    from .mode import ModeLayer

# how long something that must not fail may be gone before TARS says so
GONE_AFTER = timedelta(minutes=5)
LONGEST_STATE = 255
LONGEST_ITEM = 100
MOST_ITEMS = 10

# key: (English, German). docs/voice.md applies.
TEXTS: Final[dict[str, tuple[str, str]]] = {
    "more": ("{first}, and {count} more", "{first}, und {count} weitere"),
    "unreachable": ("Not reachable: {names}", "Nicht erreichbar: {names}"),
    "held": ("By hand: {rooms}", "Von Hand: {rooms}"),
    "held_together": ("By hand: {rooms}, until {time}", "Von Hand: {rooms}, bis {time}"),
    "held_room": ("{room} until {time}", "{room} bis {time}"),
    "kept": ("{rooms}: left alone because of {name}", "{rooms}: Pause wegen {name}"),
    "away": ("Away", "Verreist"),
    "holiday": ("Holiday at home", "Urlaub zu Hause"),
    "guests": ("Guests", "Besuch"),
    "party": ("Party", "Party"),
    "guests_ask": ("Your guests ask for help", "Eure Gäste bitten um Hilfe"),
    "light": ("1 light on", "1 Lampe an"),
    "lights": ("{count} lights on", "{count} Lampen an"),
    "quiet": ("All quiet", "Alles ruhig"),
}


class StatusLayer(Layer):
    """Puts the most important thing into one sentence."""

    def __init__(
        self,
        hass: HomeAssistant,
        store: SettingsStore,
        memory: Memory,
        mode: ModeLayer,
        hold: HoldLayer,
        automatic: AutomaticLayer,
        messages: MessagesLayer,
    ) -> None:
        super().__init__(hass, store, memory)
        self.mode, self.hold, self.automatic, self.messages = mode, hold, automatic, messages
        # devices that must not fail. Whoever changes this calls async_tell().
        self.watched: set[str] = set()
        self._running = False
        self._stops: list[Callable[[], None]] = []
        self._lamps: dict[str, str] = {}
        self._gone: dict[str, datetime] = {}
        self._timer: CALLBACK_TYPE | None = None
        # set by features/modes.py: what is on in single rooms
        self.room_modes: Callable[[], list[str]] = list
        # set by extras/shelf.py: sentences of extras, those that are urgent or the others
        self.extras: Callable[[bool], list[str]] = silent

    async def async_start(self) -> None:
        self._running = True
        self._stops = [
            source.async_listen(self.async_tell)
            for source in (self.store, self.mode, self.hold, self.automatic, self.messages)
        ]

        @callback
        def concerns(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self.watched or data["entity_id"] in self._lamps

        self._stops.append(self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._async_changed, event_filter=concerns))
        self._stops.append(self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._async_changed))
        self._async_look()

    async def async_stop(self) -> None:
        self._running = False
        while self._stops:
            self._stops.pop()()
        self._async_drop_timer()

    @callback
    def async_tell(self) -> None:
        if self._running:
            self._async_look()
        super().async_tell()

    @callback
    def _async_changed(self, event: Event[Any]) -> None:
        self.async_tell()

    @callback
    def _async_look(self) -> None:
        """Note which lamps to listen to, and wake up when something has been gone long enough."""
        self._lamps = self._lamps_of(settings) if (settings := self.store.settings) else {}

        now = dt_util.utcnow()
        self._gone = {entity_id: since for entity_id in self.watched if (since := self._gone_since(entity_id, now))}
        self._async_drop_timer()
        if due := [since + GONE_AFTER for since in self._gone.values() if since + GONE_AFTER > now]:
            self._timer = async_track_point_in_utc_time(self.hass, self._async_due, min(due))

    @callback
    def _async_due(self, now: datetime) -> None:
        self._timer = None
        self.async_tell()

    @callback
    def _async_drop_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None

    def _gone_since(self, entity_id: str, now: datetime) -> datetime | None:
        """Since when it can't be reached. An entity that does not exist at all counts as well."""
        state = self.hass.states.get(entity_id)
        if state is not None and state.state != STATE_UNAVAILABLE:
            return None
        since = state.last_changed if state else now
        return min(since, self._gone.get(entity_id, since))

    @property
    def state(self) -> str | None:
        answer = self._answer()
        return answer[0] if answer else None

    @property
    def attributes(self) -> dict[str, Any]:
        answer = self._answer()
        return {"kind": answer[1], "items": answer[2]} if answer else {}

    def _answer(self) -> tuple[str, str, list[str]] | None:
        """The sentence, its kind and what is behind it: the first that applies."""
        if (settings := self.store.settings) is None:
            return None
        language = 1 if settings["language"] == "de" else 0

        def text(key: str, **values: Any) -> str:
            return TEXTS[key][language].format(**values)

        def answer(kind: str, sentence: str, items: list[str]) -> tuple[str, str, list[str]]:
            return _cut(sentence, LONGEST_STATE), kind, [_cut(item, LONGEST_ITEM) for item in items[:MOST_ITEMS]]

        def messages_of(level: str) -> tuple[str, str, list[str]] | None:
            # everybody can read this sensor, and its history: nothing in it says who the guests are
            found = [
                text("guests_ask")
                if m.get("admins")
                else " ".join((f"{m['title']}: {m['message']}" if m["title"] else m["message"]).split())
                for m in self.messages.items
                if m["level"] == level
            ]
            if not found:
                return None
            if len(found) == 1:
                return answer(level, found[0], found)
            # the count stays readable even if the message is long
            first = _cut(found[0], LONGEST_STATE - 30)
            return answer(level, text("more", first=first, count=len(found) - 1), found)

        if danger := messages_of("danger"):
            return danger
        if gone := self._unreachable(settings):
            return answer("device", text("unreachable", names=", ".join(gone)), gone)
        if urgent := messages_of("urgent"):
            return urgent
        if own := self.extras(True):
            return answer("extra", ", ".join(own), own)

        mode = self.mode.state
        # away ignores a hold, so it would be wrong to say that somebody's hand is in charge
        if mode != "away" and (held := self._held(settings)):
            each = [text("held_room", room=room, time=time) for room, time in held]
            if len({time for _, time in held}) == 1:
                rooms = ", ".join(room for room, _ in held)
                return answer("hold", text("held_together", rooms=rooms, time=held[0][1]), each)
            return answer("hold", text("held", rooms=", ".join(each)), each)

        if mode != "away" and (kept := self._kept(settings)):
            each = [text("kept", rooms=", ".join(rooms), name=name) for name, rooms in kept.items()]
            return answer("hold", ", ".join(each), each)

        modes = [mode] if mode in ("away", "holiday") else []
        modes += [name for name in ("guests", "party") if self.mode.is_on(name)]
        if words := [*(text(name) for name in modes), *(() if mode == "away" else self.room_modes())]:
            return answer("mode", ", ".join(words), words)
        if own := self.extras(False):
            return answer("extra", ", ".join(own), own)

        on = [
            self._name(settings, lamp, entity_id)
            for entity_id, lamp in self._lamps_of(settings).items()
            if (state := self.hass.states.get(entity_id)) and state.state == STATE_ON
        ]
        if on:
            return answer("light", text("light") if len(on) == 1 else text("lights", count=len(on)), on)
        return answer("quiet", text("quiet"), [])

    def _lamps_of(self, settings: Settings) -> dict[str, str]:
        """Entity id to lamp id of every lamp the person has not hidden."""
        return {
            entity_id: lamp
            for lamp, placed in settings["devices"].items()
            if not placed.get("hidden") and (entity_id := lamp_entity(self.hass, settings, lamp))
        }

    def _unreachable(self, settings: Settings) -> list[str]:
        now = dt_util.utcnow()
        registry = er.async_get(self.hass)
        names = []
        for entity_id in sorted(self.watched):
            if (since := self._gone_since(entity_id, now)) and now - since >= GONE_AFTER:
                entry = registry.async_get(entity_id)
                device = entry.id if entry and entry.id in settings["devices"] else entity_id
                names.append(self._name(settings, device, entity_id))
        return names

    def _held(self, settings: Settings) -> list[tuple[str, str]]:
        """Rooms set by hand with the local time at which that ends, in the order of the rooms."""
        holds = self.hold.holds
        now = dt_util.utcnow()
        return [
            (room["name"], dt_util.as_local(until).strftime("%H:%M"))
            for room in settings["rooms"]
            if (until := holds.get(room["id"])) and until > now
        ]

    def _kept(self, settings: Settings) -> dict[str, list[str]]:
        """What holds rooms for as long as it is on, and which ones."""
        kept = self.hold.kept
        found: dict[str, list[str]] = {}
        for room in settings["rooms"]:
            if room["id"] in kept:
                found.setdefault(kept[room["id"]][0], []).append(room["name"])
        return found

    def _name(self, settings: Settings, device: str, entity_id: str) -> str:
        """What people call it: the name in TARS, else the one in Home Assistant."""
        if name := settings["devices"].get(device, {}).get("name"):
            return name
        if state := self.hass.states.get(entity_id):
            return state.name
        entry = er.async_get(self.hass).async_get(entity_id)
        return (entry and (entry.name or entry.original_name)) or entity_id


def silent(urgent: bool) -> list[str]:
    return []


def _cut(sentence: str, longest: int) -> str:
    return sentence if len(sentence) <= longest else sentence[: longest - 1].rstrip() + "…"
