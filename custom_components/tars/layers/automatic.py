"""Layer 4: what happens in a room, and why. The only way in which TARS switches something by itself."""

from __future__ import annotations

import asyncio
import cmath
import logging
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Literal

from homeassistant.components.automation import EVENT_AUTOMATION_TRIGGERED
from homeassistant.components.light import ColorMode
from homeassistant.components.script import EVENT_SCRIPT_STARTED
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Context, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util
from homeassistant.util.color import color_RGB_to_hs, color_temperature_to_hs

from ..const import EVENT_SWITCHED
from . import Layer

if TYPE_CHECKING:
    from ..settings import Settings
    from ..store import Memory, SettingsStore
    from .day import DayLayer
    from .hold import HoldLayer
    from .mode import ModeLayer

_LOGGER = logging.getLogger(__name__)

# what can be asked of a lamp. Home Assistant leaves out what a lamp can't do.
LIGHT_VALUES = ("brightness_pct", "color_temp_kelvin", "rgb_color")
# seconds in which light comes and goes, if nothing else is asked for
FADE_ON, FADE_OFF = 1, 3
# many lamps report their state once more a little later, rounded and without saying who it was: seconds after the end
# of the fade, percentage points of brightness, and by how much the warmth may differ
ECHO, ECHO_LEVEL, ECHO_WARMTH = 5, 10, 1.15
# how far two colours may be apart on the wheel, of 100 from its middle to its edge
ECHO_COLOUR = 30
# what a device that is no lamp may be, to be switched off by the timer
ENDABLE = frozenset({"switch", "media_player", "fan"})
MEMORY = "automatic"
# how many runs of automations and scripts are remembered, to know who is behind a change
RUNS = 500
NOTHING = (None, STATE_UNAVAILABLE, STATE_UNKNOWN)

type Who = Literal["tars", "echo", "hand", "other", "nobody"]
# what somebody sees of a lamp. Other attributes change without anybody touching it.
SEEN = ("brightness", "color_temp_kelvin", "hs_color", "effect")


def lamp_entity(hass: HomeAssistant, settings: Settings, lamp: str) -> str | None:
    """The entity behind a lamp of the settings. None if it is no lamp, or gone from the registry."""
    if (placed := settings["devices"].get(lamp)) is None:
        return None
    entry = er.async_get(hass).async_get(lamp)
    entity_id = entry.entity_id if entry else lamp
    domain = entity_id.partition(".")[0]
    # a socket counts only if the person said that there is a lamp in it
    if domain == "light" or (domain == "switch" and placed.get("lamp")):
        return entity_id
    return None


@dataclass(slots=True)
class _Deed:
    """What TARS did last with a lamp."""

    entity_id: str
    on: bool
    reason: str
    at: str
    # of this and the switches before: a slow lamp may still answer to an earlier one
    contexts: tuple[str, ...]
    asked: dict[str, Any]
    # how the lamp was before, and until when it is still on its way from there
    was: State | None
    fading: float
    follow: bool = False
    # False: somebody else switched it on, TARS only takes it through the day
    own: bool = True
    # how the lamp looked when it had arrived, for what was not asked for
    shown: State | None = None


class AutomaticLayer(Layer):
    """Switches lamps, unless something says no, and remembers why.

    After a restart the reason still counts for every lamp that is as TARS left it. Any other was touched in between.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        store: SettingsStore,
        memory: Memory,
        mode: ModeLayer,
        day: DayLayer,
        hold: HoldLayer,
    ) -> None:
        super().__init__(hass, store, memory)
        self.mode, self.day, self.hold = mode, day, hold
        # lamps in other hands, and automations that only pass on what somebody pressed, both from takeover/others.py
        self.kept: set[str] = set()
        self.by_hand: set[str] = set()
        self._deeds: dict[str, _Deed] = {}
        self._watching: dict[str, CALLBACK_TYPE] = {}
        self._mine: dict[str, None] = {}
        self._ran: dict[str, Who] = {}
        # lamp -> its last change and who it was. Whoever asks later gets the same answer, although by then it may be
        # known no longer.
        self._said: dict[str, tuple[State, Who]] = {}
        self._stops: list[CALLBACK_TYPE] = []

    async def async_start(self) -> None:
        for lamp, saved in (self.memory.get(MEMORY) or {}).items():
            settings = self.store.settings
            if settings is None or (entity_id := lamp_entity(self.hass, settings, lamp)) is None:
                continue
            deed = _Deed(entity_id, contexts=(), was=None, fading=0, **saved)
            state = self.hass.states.get(entity_id)
            if state is None or state.state in NOTHING or self._is_as_asked(deed, state):
                self._remember(lamp, deed)
        self._stops = [
            self.hass.bus.async_listen(event, self._async_ran)
            for event in (EVENT_AUTOMATION_TRIGGERED, EVENT_SCRIPT_STARTED)
        ]

    async def async_stop(self) -> None:
        while self._stops:
            self._stops.pop()()
        while self._watching:
            self._watching.popitem()[1]()
        self._deeds.clear()
        self._said.clear()

    @property
    def state(self) -> str:
        """How many lamps are on because of TARS."""
        return str(
            sum(
                1
                for deed in self._deeds.values()
                if deed.own and deed.on and (now := self.hass.states.get(deed.entity_id)) and now.state == STATE_ON
            )
        )

    def why(self, lamp: str) -> dict[str, Any] | None:
        """What TARS did last with this lamp, as long as nobody else has changed it since."""
        if (deed := self._deeds.get(lamp)) is None or not deed.own:
            return None
        if (state := self.hass.states.get(deed.entity_id)) is None or state.state in NOTHING:
            return None  # nobody can see how it is. If it comes back as it was, the reason is still true.
        return {"reason": deed.reason, "on": deed.on, "at": deed.at}

    def is_on_for(self, lamp: str, *reasons: str) -> bool:
        """Whether the lamp is on because of one of these."""
        return (why := self.why(lamp)) is not None and why["on"] and why["reason"] in reasons

    def asked(self, lamp: str) -> dict[str, Any] | None:
        """The light TARS asked for last, as long as nobody else has changed it since."""
        return dict(deed.asked) if (deed := self._deeds.get(lamp)) and deed.on else None

    @property
    def following(self) -> list[str]:
        """Lamps that TARS switched on and that go with the light of the day."""
        return [lamp for lamp, deed in self._deeds.items() if deed.on and deed.own and deed.follow]

    async def async_switch(
        self,
        lamps: list[str],
        on: bool,
        reason: str,
        data: dict[str, Any] | None = None,
        *,
        urgent: bool = False,
        follow: bool = False,
    ) -> list[str]:
        """Switch what may be switched and return it. `urgent` ignores a hold. `follow`: from now on the lamps go with
        the light of the day. `data` may hold LIGHT_VALUES and `transition` in seconds.
        """
        wanted: dict[str, str] = {}
        for lamp in dict.fromkeys(lamps):
            if entity_id := self._may_switch(lamp, urgent):
                wanted[lamp] = entity_id
        return await self._async_do(wanted, on, reason, data, follow=follow) if wanted else []

    async def async_adjust(self, lamps: list[str], data: dict[str, Any], *, held: bool = False) -> list[str]:
        """Take lamps that are on through the day. Who switched them on, when and why stays as it is.
        `held`: also in a room that is held.
        """
        wanted: dict[str, str] = {}
        for lamp in dict.fromkeys(lamps):
            if (entity_id := self._may_switch(lamp, held)) and self.hass.states.is_state(entity_id, STATE_ON):
                wanted[lamp] = entity_id
        return await self._async_do(wanted, True, "follow", data, adjust=True) if wanted else []

    async def async_end(self, device: str, reason: str) -> bool:
        """Switch off a device that is no lamp. Only what the person has chosen for the timer."""
        settings = self.store.settings
        if not self.store.started or settings is None or device not in settings["options"]["timer"]["devices"]:
            return False
        placed = settings["devices"].get(device)
        if placed and placed.get("lamp"):
            return False
        entry = er.async_get(self.hass).async_get(device)
        entity_id = entry.entity_id if entry else device
        domain = entity_id.partition(".")[0]
        state = self.hass.states.get(entity_id)
        if placed is None or placed.get("hidden") or domain not in ENDABLE or state is None or state.state in NOTHING:
            return False
        context = Context()
        self._sign([entity_id], False, reason, context)
        return bool(await self._async_switch_domain(domain, {device: entity_id}, False, None, context))

    @callback
    def _sign(self, entity_ids: list[str], on: bool, reason: str, context: Context) -> None:
        """So that history shows who it was, to people and to TARS itself."""
        self._mine[context.id] = None
        if len(self._mine) > RUNS:
            del self._mine[next(iter(self._mine))]
        self.hass.bus.async_fire(
            EVENT_SWITCHED, {ATTR_ENTITY_ID: entity_ids, "on": on, "reason": reason}, context=context
        )

    async def _async_do(
        self,
        wanted: dict[str, str],
        on: bool,
        reason: str,
        data: dict[str, Any] | None,
        *,
        follow: bool = False,
        adjust: bool = False,
    ) -> list[str]:
        context = Context()
        at = dt_util.utcnow().isoformat()
        asked = {key: data[key] for key in LIGHT_VALUES if data.get(key) is not None} if on and data else {}
        fade = data.get("transition") if data else None
        if fade is None:
            fade = FADE_ON if on else FADE_OFF
        fading = self.hass.loop.time() + fade + ECHO
        before: dict[str, _Deed | None] = {}
        deeds: dict[str, _Deed] = {}
        # noted before the call: the lamps report their new state while it is still running
        for lamp, entity_id in wanted.items():
            before[lamp] = old = self._deeds.get(lamp)
            contexts = (context.id, *(old.contexts[:2] if old else ()))
            was = self.hass.states.get(entity_id)
            deed = _Deed(entity_id, on, reason, at, contexts, asked, was, fading, follow)
            if adjust:
                deed.own = old is not None and old.on and old.own
                if old is not None and deed.own:
                    deed.reason, deed.at, deed.follow = old.reason, old.at, old.follow
            deeds[lamp] = deed
            self._remember(lamp, deed)
        self._save()

        self._sign(list(wanted.values()), on, reason, context)
        domains: dict[str, dict[str, str]] = {}
        for lamp, entity_id in wanted.items():
            domains.setdefault(entity_id.partition(".")[0], {})[lamp] = entity_id
        results = await asyncio.gather(
            *(
                self._async_switch_domain(domain, group, on, {**asked, "transition": fade}, context)
                for domain, group in domains.items()
            )
        )
        done = {lamp for result in results for lamp in result}

        for lamp, deed in deeds.items():
            # still ours means nobody touched it while the call was running
            if lamp not in done and self._deeds.get(lamp) is deed:
                self._remember(lamp, before[lamp])
                self._save()
        self.async_tell()
        return [lamp for lamp in wanted if lamp in done]

    def _may_switch(self, lamp: str, urgent: bool) -> str | None:
        """The entity to switch, or None if anything speaks against it."""
        if not self.store.started or (settings := self.store.settings) is None:
            return None
        if (placed := settings["devices"].get(lamp)) is None:
            return None
        room = placed.get("room")
        if placed.get("hidden") or not any(known["id"] == room for known in settings["rooms"]):
            return None
        if lamp in self.kept:
            return None
        if not urgent and self.mode.state != "away" and self.hold.is_held(room):
            return None
        if (entity_id := lamp_entity(self.hass, settings, lamp)) is None:
            return None
        # Home Assistant skips what it can't reach without a word, so it must not count as switched
        if (state := self.hass.states.get(entity_id)) is None or state.state == STATE_UNAVAILABLE:
            return None
        return entity_id

    async def _async_switch_domain(
        self, domain: str, group: dict[str, str], on: bool, data: dict[str, Any] | None, context: Context
    ) -> list[str]:
        """One call for all of them. If it fails, one by one, to learn which lamps work."""
        values = data if data and domain == "light" else {}
        service = "turn_on" if on else "turn_off"

        async def call(entity_ids: list[str]) -> bool:
            try:
                await self.hass.services.async_call(
                    domain, service, {ATTR_ENTITY_ID: entity_ids, **values}, blocking=True, context=context
                )
            except Exception as error:  # whatever an integration raises must not stop the other lamps
                _LOGGER.warning("Switching %d of %s failed: %s", len(entity_ids), domain, type(error).__name__)
                return False
            return True

        if await call(list(group.values())):
            return list(group)
        if len(group) == 1:
            return []
        worked = await asyncio.gather(*(call([entity_id]) for entity_id in group.values()))
        return [lamp for lamp, ok in zip(group, worked, strict=True) if ok]

    @callback
    def _remember(self, lamp: str, deed: _Deed | None) -> None:
        """Keep or forget a deed, and listen to exactly the lamps that have one."""
        if stop := self._watching.pop(lamp, None):
            stop()
        self._deeds.pop(lamp, None)
        if deed is None:
            return
        self._deeds[lamp] = deed
        listener: Callable[[Event[EventStateChangedData]], None] = partial(self._async_lamp_changed, lamp)
        self._watching[lamp] = async_track_state_change_event(self.hass, deed.entity_id, listener)

    @callback
    def _async_lamp_changed(self, lamp: str, event: Event[EventStateChangedData]) -> None:
        # None: forgotten by an earlier listener of this very change
        if (deed := self._deeds.get(lamp)) is None:
            return
        old, new = event.data["old_state"], event.data["new_state"]
        if new is not None and new is deed.was:
            return  # what made TARS switch it. The answer is still to come.
        if new is not None:
            if old is not None and _seen(old) == _seen(new):
                return
            if new.state in NOTHING:
                self.async_tell()
                return
            if old is None or old.state in NOTHING:
                # it was gone for a while. If it is as TARS left it, nobody has touched it.
                ours = self._is_as_asked(deed, new)
            else:
                ours = self.who(lamp, old, new) in ("tars", "echo")
            if ours:
                if deed.shown is None or self._is_fading(deed):
                    deed.shown = new
                self.async_tell()
                return
        self._remember(lamp, None)
        self._save()
        self.async_tell()

    @callback
    def _save(self) -> None:
        saved = {
            lamp: {
                "on": deed.on,
                "reason": deed.reason,
                "at": deed.at,
                "asked": deed.asked,
                "follow": deed.follow,
                "own": deed.own,
            }
            for lamp, deed in self._deeds.items()
        }
        self.memory.async_set(MEMORY, saved)

    # ------------------------------------------------------------------ who was it?

    @callback
    def _async_ran(self, event: Event[Any]) -> None:
        """An automation or a script begins. Whatever it changes carries this context, or one that comes from it."""
        context = event.context
        if event.event_type == EVENT_AUTOMATION_TRIGGERED:
            who: Who = "hand" if event.data.get(ATTR_ENTITY_ID) in self.by_hand else "other"
        elif context.user_id:
            who = "hand"
        else:
            # started by another one, or by a voice assistant, which has nobody's name but somebody's voice
            known = self._ran.get(context.id) or self._ran.get(context.parent_id or "")
            who = known or ("other" if context.parent_id else "hand")
        self._ran.pop(context.id, None)
        self._ran[context.id] = who
        if len(self._ran) > RUNS:
            del self._ran[next(iter(self._ran))]

    @callback
    def who(self, lamp: str, old: State | None, new: State | None) -> Who:
        """Who is behind this change of a lamp?"""
        if old is None or new is None or old.state in NOTHING or new.state in NOTHING:
            return "nobody"
        if (said := self._said.get(lamp)) is None or said[0] is not new:
            said = self._said[lamp] = (new, self._who(lamp, old, new))
        return said[1]

    def _who(self, lamp: str, old: State, new: State) -> Who:
        deed, context = self._deeds.get(lamp), new.context
        # an automation that reacts to what TARS did has the context of TARS as its parent, and yet it is somebody else
        if context.id in self._mine or (context.parent_id in self._mine and context.id not in self._ran):
            # A wall switch used seconds after TARS can carry the context of TARS, so the direction has to fit too.
            # An older one than the last is the answer to the switch before.
            fits = deed is None or new.state == old.state or new.state == (STATE_ON if deed.on else STATE_OFF)
            fits = fits or context.id in deed.contexts[1:]
            return "tars" if fits else "hand"
        if context.user_id:
            return "hand"
        if who := self._ran.get(context.id) or self._ran.get(context.parent_id or ""):
            return who
        if context.parent_id or lamp in self.kept:
            return "other"
        if deed is None:
            return "hand"
        if not deed.on and old.state == new.state == STATE_ON:  # going out, but not dark yet
            return "echo" if self._is_fading(deed) and _dimmer(new, deed.was) else "hand"
        return "echo" if self._is_as_asked(deed, new) else "hand"

    def _is_as_asked(self, deed: _Deed, state: State) -> bool:
        """Whether a lamp shows what TARS asked for, or something on the way there."""
        if state.state != (STATE_ON if deed.on else STATE_OFF):
            return False
        if not deed.on:
            return True
        attributes, asked = state.attributes, deed.asked
        was = deed.was.attributes if deed.was and self._is_fading(deed) else None
        if (effect := attributes.get("effect")) not in (None, "off", "none", "None"):
            return was is not None and effect == was.get("effect")

        level, wanted = attributes.get("brightness"), asked.get("brightness_pct")
        shown = deed.shown.attributes if deed.shown and was is None else {}
        if wanted is None and (then := shown.get("brightness")) is not None:
            wanted = then / 2.55
        if level is not None and wanted is not None:
            goals = [wanted] if was is None else [wanted, (was.get("brightness") or 0) / 2.55]
            if not min(goals) - ECHO_LEVEL <= level / 2.55 <= max(goals) + ECHO_LEVEL:
                return False
        if was is not None:
            return True  # on its way, colours may be anything in between
        now, colour = attributes.get("color_temp_kelvin"), attributes.get("hs_color")
        if rgb := asked.get("rgb_color"):
            return colour is None or near(colour, color_RGB_to_hs(*rgb))
        if kelvin := asked.get("color_temp_kelvin") or shown.get("color_temp_kelvin"):
            if now:
                # as warm as the lamp can be
                kelvin = max(kelvin, attributes.get("min_color_temp_kelvin") or 0)
                kelvin = min(kelvin, attributes.get("max_color_temp_kelvin") or kelvin)
                return 1 / ECHO_WARMTH <= now / kelvin <= ECHO_WARMTH
            if ColorMode.COLOR_TEMP in (attributes.get("supported_color_modes") or ()):
                return False  # somebody has chosen a colour
            return colour is None or near(colour, color_temperature_to_hs(kelvin))
        then = shown.get("hs_color")
        return colour is None or then is None or near(colour, then)

    def _is_fading(self, deed: _Deed) -> bool:
        return self.hass.loop.time() < deed.fading


def _dimmer(state: State, was: State | None) -> bool:
    level, before = state.attributes.get("brightness"), was.attributes.get("brightness") if was else None
    return level is not None and before is not None and level <= before


def near(one: Sequence[float], other: Sequence[float]) -> bool:
    """Whether two colours, as hue and saturation, lie close together on the wheel. Near white the hue says little."""
    points = [cmath.rect(saturation, math.radians(hue)) for hue, saturation in (one, other)]
    return abs(points[0] - points[1]) <= ECHO_COLOUR


def _seen(state: State) -> tuple[Any, ...]:
    return (state.state, *(state.attributes.get(key) for key in SEEN))
