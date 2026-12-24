"""What else switches the light, while TARS runs: which lamps are in other hands, and doing what the person decided.

The decisions lie in the settings, one for each finding, with the fingerprint of what the person saw. After every
change of the settings this goes through them, one after the other, and lets switch.py do the switching. What did not
work is not tried again by itself, only after a new yes.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any, Final

from homeassistant.components.automation import EVENT_AUTOMATION_RELOADED
from homeassistant.const import ATTR_ENTITY_ID, EVENT_CALL_SERVICE, EVENT_COMPONENT_LOADED, EVENT_STATE_CHANGED
from homeassistant.core import CALLBACK_TYPE, CoreState, Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.start import async_at_started

from ..backup import async_backup
from ..const import DOMAIN
from ..inventory import async_inventory
from ..layers.automatic import AutomaticLayer
from ..layers.messages import MessagesLayer
from ..settings import Settings
from ..store import Memory, SettingsStore
from .decide import cover, lamps_in_other_hands, outcome
from .find import async_find
from .past import async_past
from .switch import Finding, Handover, Note

_LOGGER = logging.getLogger(__name__)

MEMORY: Final = "others"
SETTLE: Final = 2.0
# the past is read again after this long, and at the latest when somebody looks
LOOK_BACK: Final = timedelta(hours=6)
FRESH: Final = 600.0
# how long the interface waits for the past. Without it TARS knows less, so it offers less.
PATIENCE: Final = 5.0
BUSY_PAUSE: Final = 5.0

# key: (English, German). docs/voice.md applies.
TEXTS: Final[dict[str, tuple[str, str]]] = {
    "failed": (
        "“{name}” stays on. TARS couldn't take over, everything is as before.",
        "„{name}“ bleibt an. TARS konnte nicht übernehmen, alles ist wie vorher.",
    ),
    "back_on": (
        "“{name}” was switched on again. TARS leaves its lamps alone until you decide who switches them.",
        "„{name}“ wurde wieder eingeschaltet. TARS lässt ihre Lampen in Ruhe, bis du entscheidest, wer sie schaltet.",
    ),
    "changed": (
        "“{name}” has changed. Have another look at whether TARS should replace it.",
        "„{name}“ hat sich geändert. Sieh noch einmal nach, ob TARS sie ablösen soll.",
    ),
    "needed": (
        "“{name}” does something else now, so TARS has switched it on again.",
        "„{name}“ macht jetzt etwas anderes, darum hat TARS sie wieder eingeschaltet.",
    ),
    "new": (
        "“{name}” switches the light as well. TARS leaves its lamps alone.",
        "„{name}“ schaltet auch das Licht. TARS lässt ihre Lampen in Ruhe.",
    ),
}
# only what somebody should know now goes to the phone
LEVELS: Final = {"failed": "normal", "back_on": "normal", "changed": "normal", "needed": "normal", "new": "quiet"}

type Function = Callable[[Finding], bool]


class Others:
    """Keeps TARS away from lamps in other hands, and takes over what the person has given to it."""

    def __init__(
        self,
        hass: HomeAssistant,
        store: SettingsStore,
        memory: Memory,
        automatic: AutomaticLayer,
        messages: MessagesLayer,
    ) -> None:
        self.hass, self.store, self.memory = hass, store, memory
        self.automatic, self.messages = automatic, messages
        # the parts of TARS that can take something over, by the kind of `match`. They answer whether they really run
        # for these lamps. What nobody has registered here can't be taken over, and the old one stays on.
        self.functions: dict[str, Function] = {}
        self.handover = Handover(hass, store, memory, self._read, self._serve, self._tell, lambda: async_backup(hass))
        # whether everything could be read. If not, TARS switches nothing by itself.
        self.blind = False
        self._past: list[dict[str, Any]] | None = None
        self._past_at: float | None = None
        self._looking_back: asyncio.Task[None] | None = None
        self._names: dict[str, str] = {}
        # what switches light and is no automation of Home Assistant, but can be on or off just the same
        self._switches: set[str] = set()
        self._tried: dict[str, dict[str, Any]] = {}
        self._once_more: set[str] = set()
        self._by: str | None = None
        self._following: asyncio.Task[None] | None = None
        self._again = False
        self._stops: list[CALLBACK_TYPE] = []
        self._timer: CALLBACK_TYPE | None = None
        self._listeners: dict[Callable[[], None], None] = {}

    # ------------------------------------------------------------------ start and stop

    @callback
    def remember(self) -> None:
        """Until all automations are loaded, what was known before the restart counts."""
        saved = self.memory.get(MEMORY) or {}
        self._tried, self._by = saved.get("tried", {}), saved.get("by")
        self.automatic.kept = set(saved.get("kept", ()))
        self.automatic.by_hand = set(saved.get("by_hand", ()))

    async def async_start(self) -> None:
        self.remember()
        self._stops = [
            self.store.async_listen(self._soon),
            self.hass.bus.async_listen(EVENT_AUTOMATION_RELOADED, self._changed),
            self.hass.bus.async_listen(EVENT_COMPONENT_LOADED, self._changed),
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._turned, event_filter=self._is_turned),
            self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._changed),
            # scripts and scenes have no event of their own when they are read again
            self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._reloaded, event_filter=_is_reload),
            async_track_time_interval(self.hass, self._time_to_look_back, LOOK_BACK, cancel_on_shutdown=True),
        ]
        await self.handover.async_start()
        self._stops.append(async_at_started(self.hass, self._first_look))

    async def async_carry_on(self) -> None:
        """Go on with what was replaced before. Later than the start, so that whoever does the work is there."""
        self._stops.append(async_at_started(self.hass, self._carry_on))

    async def async_stop(self) -> None:
        while self._stops:
            self._stops.pop()()
        if self._timer:
            self._timer()
            self._timer = None
        for task in (self._following, self._looking_back):
            if task and not task.done():
                task.cancel()
                await asyncio.wait({task})
        await self.handover.async_stop()

    @callback
    def _first_look(self, hass: HomeAssistant) -> None:
        self._look_back()
        self.review()

    @callback
    def _carry_on(self, hass: HomeAssistant) -> None:
        if self.store.started and self._by:
            self.follow(self._by)

    async def async_give_back(self) -> list[str]:
        """TARS is being switched off or removed: everything it replaced comes back. Returns the names of what can't."""
        lost = []
        for finding_id, result in (await self.handover.async_restore_all()).items():
            if result["ok"]:
                self._tried[finding_id] = {"seen": self._seen(finding_id), "problem": "given_back"}
            elif note := self.handover.notes.get(finding_id):
                lost.append(note["name"])
        self._remember()
        return lost

    # ------------------------------------------------------------------ looking

    @callback
    def async_listen(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners[listener] = None

        def stop() -> None:
            self._listeners.pop(listener, None)

        return stop

    @callback
    def look(self, inventory: dict[str, Any]) -> dict[str, Any]:
        """What switches the light today and what can be learned from it. Before the first save there are no settings,
        then every device counts as one of the room it is in."""
        settings = self.store.settings or _provisional(self.hass, inventory)
        try:
            return async_find(self.hass, settings, self._past, self._replaced())
        except Exception as error:
            _LOGGER.warning("Reading what switches the light failed: %s", type(error).__name__)
            return {"found": [], "learned": [], "blind": True}

    async def async_look(self, inventory: dict[str, Any]) -> dict[str, Any]:
        """The same, with the past if it can be had soon."""
        self._look_back(FRESH)
        if self._past_at is None and self._looking_back:
            await asyncio.wait({self._looking_back}, timeout=PATIENCE)
        return self.look(inventory)

    def view(self) -> dict[str, dict[str, str]]:
        """Where each replacement stands, for the interface."""
        settings, notes = self.store.settings, self.handover.notes
        if settings is None:
            return {}
        result: dict[str, dict[str, str]] = {}
        for finding_id, tried in self._tried.items():
            result[finding_id] = {"now": "failed", "problem": str(tried["problem"])}
        for finding_id, note in notes.items():
            match note["phase"]:
                case "switching" | "serving":
                    result[finding_id] = {"now": "switching"}
                case "restoring" if not note["gone"]:
                    result[finding_id] = {"now": "restoring"}
                case "done":
                    result[finding_id] = {"now": self._standing(note)}
        return result

    @staticmethod
    def _standing(note: Note) -> str:
        if note["gone"]:
            return "gone"
        if note["changed"] is not None:
            return "changed"
        return "on_again" if note["on_again"] else "replaced"

    def _replaced(self) -> set[str]:
        """What is switched off because TARS did it, so that it doesn't read as "already off"."""
        return {
            note["entity_id"]
            for note in self.handover.notes.values()
            if note["phase"] in ("switching", "serving", "done", "restoring")
        }

    def _read(self) -> list[Finding]:
        """For switch.py. Raises if it can't be read, which counts as "don't touch"."""
        if (settings := self.store.settings) is None:
            return []
        found: list[Finding] = async_find(self.hass, settings, self._past, self._replaced())["found"]
        self._names = {each["id"]: each["name"] for each in found}
        self._switches = {each["entity_id"] for each in found if each["entity_id"]}
        return found

    @callback
    def _look_back(self, older_than: float = 0) -> None:
        now = self.hass.loop.time()
        if self._looking_back and not self._looking_back.done():
            return
        if self._past_at is not None and now - self._past_at < older_than:
            return
        self._looking_back = self.hass.async_create_background_task(self._async_look_back(), f"{DOMAIN} past")

    async def _async_look_back(self) -> None:
        lamps = {
            device["entities"]["main"]
            for device in async_inventory(self.hass)["devices"]
            if device["kind"] in ("light", "plug")
        }
        self._past = await async_past(self.hass, lamps)
        self._past_at = self.hass.loop.time()
        self._soon()

    @callback
    def _time_to_look_back(self, now: datetime) -> None:
        self._look_back()

    # ------------------------------------------------------------------ keeping away

    @callback
    def _changed(self, event: Event[Any]) -> None:
        if event.event_type == er.EVENT_ENTITY_REGISTRY_UPDATED:
            if event.data["entity_id"].partition(".")[0] not in ("automation", "script", "light", "switch", "scene"):
                return
        elif event.event_type == EVENT_COMPONENT_LOADED and event.data["component"] not in ("automation", "hue"):
            return
        self._soon()

    @callback
    def _is_turned(self, data: Mapping[str, Any]) -> bool:
        """Somebody switched one on or off in Home Assistant. That it has run is no news."""
        entity_id, old, new = data[ATTR_ENTITY_ID], data["old_state"], data["new_state"]
        if (old.state if old else None) == (new.state if new else None):
            return False
        return entity_id.startswith("automation.") or entity_id in self._switches

    @callback
    def _turned(self, event: Event[Any]) -> None:
        self._soon()

    @callback
    def _reloaded(self, event: Event[Any]) -> None:
        self._soon()
        self.handover.compare_soon()

    @callback
    def _soon(self) -> None:
        """Look again when things have settled, but never later than that."""
        if self._timer is None:
            self._timer = async_call_later(self.hass, SETTLE, self._due)

    @callback
    def _due(self, now: datetime) -> None:
        self._timer = None
        self.review()

    @callback
    def review(self) -> None:
        """Work out which lamps TARS must leave alone right now."""
        # while Home Assistant is still starting, what was known counts: automations may not be loaded yet
        if (settings := self.store.settings) is None or self.hass.state is not CoreState.running:
            return
        try:
            found = self._read()
            served = {
                key for key, note in self.handover.notes.items() if note["phase"] == "done" and not note["on_again"]
            }
            kept = lamps_in_other_hands(settings, found, served) | self.handover.lamps_given_back()
            by_hand = {each["entity_id"] for each in found if each["verdict"] == "hand"}
            self.blind = False
        except Exception as error:
            _LOGGER.warning("Reading what switches the light failed: %s", type(error).__name__)
            kept, by_hand, self.blind = set(settings["devices"]), self.automatic.by_hand, True
        if kept != self.automatic.kept or by_hand != self.automatic.by_hand:
            self.automatic.kept, self.automatic.by_hand = kept, by_hand
            self._remember()
        self._say()

    # ------------------------------------------------------------------ doing what was decided

    @callback
    def follow(self, user_id: str) -> None:
        """Go through the decisions in the name of the administrator who made them. Before the start nothing happens."""
        self.review()
        if not self.store.started:
            return
        self._by = user_id
        self._remember()
        if self._following and not self._following.done():
            self._again = True
            return
        self._following = self.hass.async_create_background_task(self._async_follow(), f"{DOMAIN} others")

    async def _async_follow(self) -> None:
        while True:
            self._again = False
            busy = False
            for finding_id in self._to_restore():
                result = await self.handover.async_restore(finding_id)
                if not result["ok"]:
                    self._failed(finding_id, None, result["problem"])
            for finding_id, seen in self._to_replace():
                again = finding_id in self._once_more
                self._once_more.discard(finding_id)
                if not self._is_wanted(finding_id, seen, again):
                    continue  # changed their mind while another one was under way
                alone = self._is_alone(finding_id)
                result = await self.handover.async_replace(finding_id, seen, self._by or "")
                if result["problem"] == "busy":
                    busy = True
                    if again:
                        self._once_more.add(finding_id)
                elif not result["ok"]:
                    self._failed(finding_id, seen, result["problem"], alone)
            self.review()
            if busy:
                await asyncio.sleep(BUSY_PAUSE)
            elif not self._again:
                self._by = None
                self._remember()
                return

    @callback
    def try_again(self, finding_id: str, user_id: str) -> bool:
        """A new yes to one that did not work, or that somebody switched on again. It waits for its turn."""
        found = next((each for each in self._read() if each["id"] == finding_id), None)
        if found is None or not self._is_wanted(finding_id, found["fingerprint"], again=True):
            return False
        self._once_more.add(finding_id)
        self._tried.pop(finding_id, None)
        self.follow(user_id)
        self._say()
        return True

    def _to_restore(self) -> list[str]:
        """Switched off by TARS, but the person wants it back."""
        settings = self.store.settings
        assert settings is not None
        return [
            finding_id
            for finding_id, note in self.handover.notes.items()
            if note["phase"] == "done"
            and settings["others"].get(finding_id, {}).get("do") != "replace"
            and finding_id not in self._tried
        ]

    def _to_replace(self) -> list[tuple[str, str]]:
        try:
            found = self._read()
        except Exception as error:
            _LOGGER.warning("Reading what switches the light failed: %s", type(error).__name__)
            return []
        return [
            (each["id"], each["fingerprint"])
            for each in found
            if each["verdict"] != "other"
            and self._is_wanted(each["id"], each["fingerprint"], each["id"] in self._once_more)
        ]

    def _is_wanted(self, finding_id: str, seen: str, again: bool = False) -> bool:
        """Whether there is a yes to exactly this one, and nothing that asks for another look first."""
        settings = self.store.settings
        if settings is None or not self.store.started:
            return False
        note = self.handover.notes.get(finding_id)
        if not again:
            tried = self._tried.get(finding_id)
            # "even if nobody does it any more" is a new yes, and stronger than the one before
            if tried and tried["seen"] == seen and tried.get("alone", False) == self._is_alone(finding_id):
                return False
            if note and note["phase"] != "restored" and note["fingerprint"] == seen:
                return False  # done, under way, or waiting for an answer
        found = next((each for each in self._read() if each["id"] == finding_id), None)
        kinds = _kinds(self.hass)
        return found is not None and found["verdict"] != "other" and outcome(settings, found, kinds) == "replace"

    def _is_alone(self, finding_id: str) -> bool:
        settings = self.store.settings
        return bool(settings and settings["others"].get(finding_id, {}).get("alone"))

    async def _serve(self, finding: Finding) -> bool:
        """Whether TARS really does the work now. If not, the old one is switched on again."""
        settings = self.store.settings
        decision = settings["others"].get(finding["id"]) if settings else None
        if settings is None or not decision or decision["do"] != "replace":
            return False
        if cover(settings, finding, _kinds(self.hass)) != "yes":
            return bool(decision.get("alone"))  # nobody does it any more, and the person said yes to that
        function = self.functions.get(finding["match"]["by"])
        return function is not None and function(finding)

    # ------------------------------------------------------------------ telling

    def _seen(self, finding_id: str) -> str | None:
        note = self.handover.notes.get(finding_id)
        return note["fingerprint"] if note else None

    @callback
    def _failed(self, finding_id: str, seen: str | None, problem: str | None, alone: bool | None = None) -> None:
        """`alone` is how the yes was that did not work. By now there may be another one."""
        alone = self._is_alone(finding_id) if alone is None else alone
        self._tried[finding_id] = {"seen": seen, "problem": problem, "alone": alone}
        self._remember()

    @callback
    def _tell(self, event: str, data: dict[str, Any]) -> None:
        """From switch.py: something happened to one of them."""
        finding_id = data["id"]
        if event in ("replaced", "restored"):
            self._tried.pop(finding_id, None)
            self._once_more.discard(finding_id)
        elif event == "failed":
            # without a problem it was a restart in the middle, which is taken back and not continued
            self._failed(finding_id, self._seen(finding_id), data.get("problem") or "interrupted")
        note = self.handover.notes.get(finding_id)
        name = note["name"] if note else self._names.get(finding_id)
        if event in TEXTS and name and (settings := self.store.settings):
            text = TEXTS[event][1 if settings["language"] == "de" else 0].format(name=name)
            # whoever is looking at the page sees it there
            level = "quiet" if event == "failed" and data.get("problem") else LEVELS[event]
            self.hass.async_create_task(
                self.messages.async_notify(level, text, title="TARS", tag=f"{DOMAIN}_other_{finding_id}"),
                f"{DOMAIN} message",
            )
        self._soon()
        self._say()

    @callback
    def _say(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def _remember(self) -> None:
        settings = self.store.settings
        if settings is not None:
            # a no takes back the yes, and with it what is known about trying
            self._tried = {
                key: tried
                for key, tried in self._tried.items()
                if settings["others"].get(key, {}).get("do") == "replace" or self._is_done(key)
            }
        saved = {"kept": sorted(self.automatic.kept), "by_hand": sorted(self.automatic.by_hand)}
        self.memory.async_set(MEMORY, {**saved, "tried": self._tried, "by": self._by})

    def _is_done(self, finding_id: str) -> bool:
        note = self.handover.notes.get(finding_id)
        return note is not None and note["phase"] == "done"


@callback
def _is_reload(data: Mapping[str, Any]) -> bool:
    return data["service"] in ("reload", "reload_all") and data["domain"] in ("script", "scene", "homeassistant")


@callback
def _kinds(hass: HomeAssistant) -> dict[str, str]:
    return {device["id"]: device["kind"] for device in async_inventory(hass)["devices"]}


def _provisional(hass: HomeAssistant, inventory: dict[str, Any]) -> Settings:
    """As much of the settings as reading needs."""
    return {
        "language": "de" if hass.config.language.startswith("de") else "en",
        "devices": {device["id"]: {"room": device.get("area")} for device in inventory["devices"]},
        "house": {"freeDays": [5, 6]},
        "others": {},
    }
