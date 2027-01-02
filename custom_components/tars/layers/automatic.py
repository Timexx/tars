"""Layer 4: what happens in a room, and why. The only way in which TARS switches something by itself."""

from __future__ import annotations

import asyncio
import cmath
import logging
import math
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import TYPE_CHECKING, Any, Literal

from homeassistant.components.automation import EVENT_AUTOMATION_TRIGGERED
from homeassistant.components.light import ColorMode
from homeassistant.components.script import EVENT_SCRIPT_STARTED
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_RESTORED,
    EVENT_STATE_CHANGED,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CALLBACK_TYPE, Context, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.util import dt as dt_util
from homeassistant.util.color import color_RGB_to_hs, color_temperature_to_hs

from ..const import EVENT_SWITCHED, SETTLES
from . import Layer
from .curve import Glow

if TYPE_CHECKING:
    from ..settings import Settings
    from ..store import Memory, SettingsStore
    from .day import DayLayer
    from .hold import HoldLayer
    from .mode import ModeLayer

_LOGGER = logging.getLogger(__name__)

# what can be asked of a lamp. Home Assistant leaves out what a lamp can't do.
LIGHT_VALUES = ("brightness_pct", "color_temp_kelvin", "rgb_color", "effect")
# seconds in which light comes and goes, if nothing else is asked for
FADE_ON, FADE_OFF = 1, 3
# many lamps report their state once more a little later, rounded and without saying who it was: seconds after the end
# of the fade, percentage points of brightness, and by how much the warmth may differ
ECHO, ECHO_LEVEL, ECHO_WARMTH = 5, 10, 1.15
# An effect such as a candle begins with a brightness and a colour of its own, and a colour ends it. So it goes first,
# alone, and so many seconds later the brightness follows.
EFFECT_FIRST = 1.0
# how far two colours may be apart on the wheel, of 100 from its middle to its edge
ECHO_COLOUR = 30
# what a device that is no lamp may be, to be switched off by the timer
ENDABLE = frozenset({"switch", "media_player", "fan", "light"})
MEMORY = "automatic"
# how many runs of automations and scripts are remembered, to know who is behind a change
RUNS = 500
NOTHING = (None, STATE_UNAVAILABLE, STATE_UNKNOWN)

type Who = Literal["tars", "echo", "hand", "other", "nobody"]
# what somebody sees of a lamp. Other attributes change without anybody touching it.
SEEN = ("brightness", "color_temp_kelvin", "hs_color", "effect")


def counts_as_lamp(entity_id: str, placed: Mapping[str, Any]) -> bool:
    """Whether what the person has placed is a lamp. What they said about a socket counts first. Otherwise one that
    Home Assistant shows as a light, as it does with those of Hue, is one, and any other is not."""
    domain = entity_id.partition(".")[0]
    return domain in ("light", "switch") and bool(placed.get("lamp", domain == "light"))


def lamp_entity(hass: HomeAssistant, settings: Settings, lamp: str) -> str | None:
    """The entity behind a lamp of the settings. None if it is no lamp, or gone from the registry."""
    if (placed := settings["devices"].get(lamp)) is None:
        return None
    entry = er.async_get(hass).async_get(lamp)
    entity_id = entry.entity_id if entry else lamp
    return entity_id if counts_as_lamp(entity_id, placed) else None


@dataclass(frozen=True, slots=True)
class Order:
    """What one lamp of `async_together` is asked to do. The fields are those of `async_switch`."""

    on: bool
    data: dict[str, Any] | None = None
    follow: bool = False
    share: int = 100
    own: bool = False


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
    # of the light of the day it gets so many percent of the brightness, and it may keep a colour of its own
    share: int = 100
    coloured: bool = False
    # a person asked for it
    hand: bool = False
    # names a run of switches that belong together, so that whoever made them can tell whether the lamp is still theirs
    ticket: str = ""


@dataclass(slots=True)
class _Return:
    """A lamp that can be reached again since a moment ago, and what it says until `stop` is due."""

    # How it was before it was gone, or, if nobody knows, what it said first. None: only what TARS did is known.
    before: State | None
    stop: CALLBACK_TYPE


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
        # set by features/guests.py: rooms that belong to a visit, and rooms next door that rest for the night
        self.guest_room: Callable[[str | None], bool] = nowhere
        self.resting: Callable[[str | None], bool] = nowhere
        # set by features/by_hand.py: rooms with a sensor for motion or presence
        self.sensed: Callable[[str | None], bool] = nowhere
        # set by features/evening.py: what lamps that are on for this reason make of the light of the day
        self.shine: dict[str, Callable[[Glow], Glow]] = {}
        self._deeds: dict[str, _Deed] = {}
        self._watching: dict[str, CALLBACK_TYPE] = {}
        self._mine: dict[str, None] = {}
        self._ran: dict[str, Who] = {}
        # lamp -> its last change and who it was. Whoever asks later gets the same answer, although by then it may be
        # known no longer.
        self._said: dict[str, tuple[State, Who]] = {}
        # lamps that can't be reached, and how they were before. Not those that Home Assistant only waits for itself.
        self._gone: dict[str, State] = {}
        self._returns: dict[str, _Return] = {}
        # lamps that shine by themselves since they have power again, and are to stay like this
        self._staying: set[str] = set()
        # the second half of an effect that has just begun, by the context of the first
        self._effects: dict[str, CALLBACK_TYPE] = {}
        self._stops: list[CALLBACK_TYPE] = []

    async def async_start(self) -> None:
        # first of all, so that whoever asks `who` hears of a lamp after this layer has
        self._stops = [self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._async_power, event_filter=_may_be_lamp)]
        for lamp, saved in (self.memory.get(MEMORY) or {}).items():
            settings = self.store.settings
            if settings is None or (entity_id := lamp_entity(self.hass, settings, lamp)) is None:
                continue
            deed = _Deed(entity_id, contexts=(), was=None, fading=0, **saved)
            state = self.hass.states.get(entity_id)
            if state is None or state.state in NOTHING or self._is_as_asked(deed, state):
                self._remember(lamp, deed)
        self._stops += [
            self.hass.bus.async_listen(event, self._async_ran)
            for event in (EVENT_AUTOMATION_TRIGGERED, EVENT_SCRIPT_STARTED)
        ]

    async def async_stop(self) -> None:
        while self._stops:
            self._stops.pop()()
        while self._watching:
            self._watching.popitem()[1]()
        while self._effects:
            self._effects.popitem()[1]()
        for lamp in list(self._returns):
            self._end_return(lamp)
        self._gone.clear()
        self._staying.clear()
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

    def left_by_tars(self, lamp: str) -> bool:
        """Whether the lamp is as TARS has left it by itself, and not because a person asked for it."""
        return self.why(lamp) is not None and not self._deeds[lamp].hand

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

    def mark(self, lamp: str) -> str:
        """The ticket of what TARS did last with this lamp. Empty as soon as somebody else has changed it."""
        return deed.ticket if (deed := self._deeds.get(lamp)) else ""

    def light_share(self, lamp: str) -> tuple[int, bool]:
        """What a lamp that goes with the day gets of it: percent of the brightness, and whether its colour stays."""
        deed = self._deeds.get(lamp)
        return (deed.share, deed.coloured) if deed else (100, False)

    def own_light(self, lamp: str, light: Glow) -> tuple[Glow, bool]:
        """The light such a lamp gets while that of the day is like this, and whether its colour stays."""
        deed = self._deeds.get(lamp)
        return (self._share(deed, light), deed.coloured) if deed else (light, False)

    def _share(self, deed: _Deed, light: Glow) -> Glow:
        if own := self.shine.get(deed.reason):
            light = own(light)
        if deed.share == 100:
            return light
        return Glow(min(100, max(1, math.floor(light.level * deed.share / 100 + 0.5))), light.kelvin)

    def by_person(self, lamp: str) -> bool:
        """Whether the lamp is on because a person asked TARS for it."""
        return (deed := self._deeds.get(lamp)) is not None and deed.on and deed.own and deed.hand

    async def async_switch(
        self,
        lamps: list[str],
        on: bool,
        reason: str,
        data: dict[str, Any] | None = None,
        *,
        urgent: bool = False,
        follow: bool = False,
        by: Context | None = None,
        share: int = 100,
        own: bool = False,
        ticket: str | None = None,
        person: bool = False,
    ) -> list[str]:
        """Switch what may be switched and return it. `urgent` ignores a hold. `follow`: from now on the lamps go with
        the light of the day, with `share` percent of its brightness, and with `own` they keep their colour. `by`: the
        context of the person behind it. `data` may hold LIGHT_VALUES and `transition` in seconds. `ticket`: see `mark`.
        `person`: a guest asked for it, or a host who helps them: a person without a Home Assistant user. A room that
        belongs to a visit is only for what somebody asked for, with `by` or `person`. In one that rests next door
        nothing else goes on.
        """
        wanted: dict[str, str] = {}
        for lamp in dict.fromkeys(lamps):
            asked = person or by is not None
            if on and not asked and reason != "guests" and self._rests(lamp):
                continue
            if entity_id := self._may_switch(lamp, urgent, asked=asked, person=person):
                wanted[lamp] = entity_id
        if not wanted:
            return []
        order = Order(on, data, follow, share, own)
        return await self._async_do(wanted, order, reason, by=by, ticket=ticket, hand=person)

    async def async_together(
        self,
        orders: Mapping[str, Order],
        reason: str,
        how: Callable[[], Awaitable[bool]],
        *,
        urgent: bool = False,
        by: Context | None = None,
        ticket: str | None = None,
    ) -> bool:
        """For lamps that one message sets going: the same checks, the same memory and the same event, but `how` does
        the switching. All of them or none: if one may not be switched, or `how` fails, nothing has been switched and
        nothing is remembered.
        """
        wanted: dict[str, str] = {}
        for lamp, order in orders.items():
            if order.on and by is None and self._rests(lamp):
                return False
            if not (entity_id := self._may_switch(lamp, urgent, asked=by is not None)):
                return False
            wanted[lamp] = entity_id
        if not wanted:
            return False
        context = _context(by)
        before, deeds = self._note(wanted, orders, reason, context, hand=by is not None, ticket=ticket)
        for on in (True, False):
            if entity_ids := [entity_id for lamp, entity_id in wanted.items() if orders[lamp].on == on]:
                self._sign(entity_ids, on, reason, context)
        try:
            done = await how()
        except Exception as error:  # whatever it raises, the caller still has the normal way
            _LOGGER.warning("Switching %d lamps together failed: %s", len(wanted), type(error).__name__)
            done = False
        if not done:
            self._take_back(before, deeds, ())
        self.async_tell()
        return done

    async def async_adjust(self, lamps: list[str], data: dict[str, Any], *, held: bool = False) -> list[str]:
        """Take lamps that are on through the day. Who switched them on, when and why stays as it is.
        `held`: also in a room that is held.
        """
        wanted: dict[str, str] = {}
        for lamp in dict.fromkeys(lamps):
            if lamp in self._staying or self._gets_its_light_back(lamp):
                continue
            if (entity_id := self._may_switch(lamp, held)) and self.hass.states.is_state(entity_id, STATE_ON):
                wanted[lamp] = entity_id
        order = Order(True, data)
        return await self._async_do(wanted, order, "follow", adjust=True) if wanted else []

    async def async_end(self, device: str, reason: str) -> bool:
        """Switch off a device that is no lamp. Only what the person has chosen for the timer."""
        settings = self.store.settings
        if not self.store.started or settings is None or device not in settings["options"]["timer"]["devices"]:
            return False
        placed = settings["devices"].get(device)
        entry = er.async_get(self.hass).async_get(device)
        entity_id = entry.entity_id if entry else device
        if placed and counts_as_lamp(entity_id, placed):
            return False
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
        order: Order,
        reason: str,
        *,
        adjust: bool = False,
        by: Context | None = None,
        ticket: str | None = None,
        hand: bool = False,
    ) -> list[str]:
        context = _context(by)
        orders = dict.fromkeys(wanted, order)
        hand = hand or by is not None
        before, deeds = self._note(wanted, orders, reason, context, adjust=adjust, hand=hand, ticket=ticket)
        self._sign(list(wanted.values()), order.on, reason, context)
        domains: dict[str, dict[str, str]] = {}
        for lamp, entity_id in wanted.items():
            domains.setdefault(entity_id.partition(".")[0], {})[lamp] = entity_id
        values = {**_asked(order), "transition": _fade(order)}
        results = await asyncio.gather(
            *(self._async_switch_domain(domain, group, order.on, values, context) for domain, group in domains.items())
        )
        done = {lamp for result in results for lamp in result}
        self._take_back(before, deeds, done)
        self.async_tell()
        return [lamp for lamp in wanted if lamp in done]

    @callback
    def _note(
        self,
        wanted: dict[str, str],
        orders: Mapping[str, Order],
        reason: str,
        context: Context,
        *,
        adjust: bool = False,
        hand: bool = False,
        ticket: str | None = None,
    ) -> tuple[dict[str, _Deed | None], dict[str, _Deed]]:
        """Before the call: the lamps report their new state while it is running. Returns what was there before."""
        at = dt_util.utcnow().isoformat()
        before: dict[str, _Deed | None] = {}
        deeds: dict[str, _Deed] = {}
        for lamp, entity_id in wanted.items():
            order = orders[lamp]
            before[lamp] = old = self._deeds.get(lamp)
            contexts = (context.id, *(old.contexts[:2] if old else ()))
            was = self.hass.states.get(entity_id)
            fading = self.hass.loop.time() + _fade(order) + ECHO
            deed = _Deed(entity_id, order.on, reason, at, contexts, _asked(order), was, fading, order.follow)
            deed.share, deed.coloured, deed.hand = order.share, order.own, hand
            deed.ticket = ticket or context.id
            if not adjust:
                self._staying.discard(lamp)
            else:
                # taking a lamp through the day changes neither who switched it on nor whose it is
                deed.own = old is not None and old.on and old.own
                deed.ticket = old.ticket if old else ""
                if old is not None and deed.own:
                    deed.reason, deed.at, deed.follow = old.reason, old.at, old.follow
                    deed.share, deed.coloured, deed.hand = old.share, old.coloured, old.hand
            deeds[lamp] = deed
            self._remember(lamp, deed)
        self._save()
        return before, deeds

    @callback
    def _take_back(self, before: dict[str, _Deed | None], deeds: dict[str, _Deed], done: Collection[str]) -> None:
        for lamp, deed in deeds.items():
            # still ours means nobody touched it while the call was running
            if lamp not in done and self._deeds.get(lamp) is deed:
                self._remember(lamp, before[lamp])
                self._save()

    def _rests(self, lamp: str) -> bool:
        """Whether its room rests for the night: then only its night light goes on by itself (guests/rest.py)."""
        settings = self.store.settings
        return settings is not None and self.resting((settings["devices"].get(lamp) or {}).get("room"))

    def _may_switch(self, lamp: str, urgent: bool, *, asked: bool = False, person: bool = False) -> str | None:
        """The entity to switch, or None if anything speaks against it. `asked`: somebody asked for it. `person`: a
        guest or a host did, whom no automation can be in the way of.
        """
        if not self.store.started or (settings := self.store.settings) is None:
            return None
        if (placed := settings["devices"].get(lamp)) is None:
            return None
        room = placed.get("room")
        if placed.get("hidden") or not any(known["id"] == room for known in settings["rooms"]):
            return None
        if (lamp in self.kept and not person) or (not asked and self.guest_room(room)):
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
        """One call for all of them, or two if they get an effect. Returns which lamps work."""
        values = data if data and domain == "light" else {}
        if not on or not (effect := values.get("effect")):
            return await self._async_call(domain, group, on, values, context)
        begun = await self._async_call(domain, group, on, {"effect": effect}, context)
        rest = {key: value for key, value in values.items() if key in ("brightness_pct", "transition")}

        @callback
        def follow(_: datetime) -> None:
            self._effects.pop(context.id, None)
            # whoever has used a lamp in the meantime has it
            deeds = self._deeds
            still = {lamp: group[lamp] for lamp in begun if lamp in deeds and deeds[lamp].contexts[0] == context.id}
            if still:
                self.hass.async_create_task(self._async_call(domain, still, on, rest, context), "tars effect")

        if begun and "brightness_pct" in rest:
            self._effects[context.id] = async_call_later(self.hass, EFFECT_FIRST, follow)
        return begun

    async def _async_call(
        self, domain: str, group: dict[str, str], on: bool, values: Mapping[str, Any], context: Context
    ) -> list[str]:
        """One call for all of them. If it fails, one by one, to learn which lamps work."""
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
            if old is not None and seen(old) == seen(new):
                return
            who = self.who(lamp, old, new)
            if new.state in NOTHING:
                self.async_tell()
                return
            if old is None or old.state in NOTHING:
                # it was gone for a while. If it is as TARS left it, nobody has touched it.
                ours = self._is_as_asked(deed, new)
            else:
                ours = who in ("tars", "echo")
            coming_back = who in ("nobody", "echo") and new.state == STATE_ON and self._goes_on(lamp)
            if ours or (coming_back and lamp in self._returns):
                if (deed.shown is None or self._is_fading(deed)) and not self._gets_its_light_back(lamp):
                    deed.shown = new
                self.async_tell()
                return
        self._let_go(lamp)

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
                "share": deed.share,
                "coloured": deed.coloured,
                "hand": deed.hand,
                "ticket": deed.ticket,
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

    def behind(self, context: Context) -> Who | None:
        """Who is behind the automation or script this context comes from. None if it is not known to come from one."""
        return self._ran.get(context.id) or self._ran.get(context.parent_id or "")

    @callback
    def who(self, lamp: str, old: State | None, new: State | None) -> Who:
        """Who is behind this change of a lamp?"""
        if new is None:
            return "nobody"
        if (said := self._said.get(lamp)) is None or said[0] is not new:
            said = self._said[lamp] = (new, self._judge(lamp, old, new))
        return said[1]

    @callback
    def shines_by_itself(self, lamp: str) -> bool:
        """Whether it has power again since a moment ago, and a light that neither TARS nor anybody has asked for."""
        if (back := self._returns.get(lamp)) is None or (settings := self.store.settings) is None:
            return False
        entity_id = lamp_entity(self.hass, settings, lamp)
        state = self.hass.states.get(entity_id) if entity_id else None
        return state is not None and state.state == STATE_ON and not self._is_as_it_was(lamp, back.before, state)

    @callback
    def _judge(self, lamp: str, old: State | None, new: State) -> Who:
        """`who`, asked for the first time: also notices when a lamp goes and comes back."""
        # of a change that is history by now nothing new can be learned
        current = self.hass.states.get(new.entity_id) is new
        if new.state in NOTHING:
            if current:
                self._left(lamp, old, new)
            return "nobody"
        if old is None or old.state in NOTHING:
            return self._came_back(lamp, old, new) if current else "nobody"
        who = self._who(lamp, old, new)
        if lamp not in self._returns or not current:
            return who
        if self._has_name(new.context) or (who == "hand" and new.state != STATE_ON):
            # Somebody's, whatever it looks like. And power makes light, so in the dark it was somebody as well.
            self._end_return(lamp)
            return who
        if who != "hand" or (not self._goes_on(lamp) and self._is_as_it_was(lamp, self._returns[lamp].before, new)):
            return who
        return self._shines(lamp, "echo")

    def _who(self, lamp: str, old: State, new: State) -> Who:
        deed, context = self._deeds.get(lamp), new.context
        # an automation that reacts to what TARS did has the context of TARS as its parent, and yet it is somebody else
        if self._is_mine(context):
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

    def _is_mine(self, context: Context) -> bool:
        return context.id in self._mine or (context.parent_id in self._mine and context.id not in self._ran)

    def _has_name(self, context: Context) -> bool:
        """Whether somebody in Home Assistant, an automation or a script is behind it. TARS is none of them."""
        return not self._is_mine(context) and bool(context.user_id or context.parent_id or self.behind(context))

    # ------------------------------------------------------------------ a lamp has power again

    @callback
    def _async_power(self, event: Event[EventStateChangedData]) -> None:
        """Any light or socket. Lamps that TARS has never switched count as well."""
        entity_id, old, new = event.data["entity_id"], event.data["old_state"], event.data["new_state"]
        entry = er.async_get(self.hass).async_get(entity_id)
        lamp = entry.id if entry else entity_id
        if (settings := self.store.settings) is None or lamp_entity(self.hass, settings, lamp) != entity_id:
            return
        if new is None:
            self._end_return(lamp)
            self._gone.pop(lamp, None)
            return
        if new.state == STATE_OFF:
            self._staying.discard(lamp)
        if lamp in self._returns or new.state in NOTHING or old is None or old.state in NOTHING:
            self.who(lamp, old, new)

    @callback
    def _left(self, lamp: str, old: State | None, new: State) -> None:
        """It can't be reached. Whether it has no power will show when it comes back."""
        back = self._end_return(lamp)
        if new.attributes.get(ATTR_RESTORED):
            # Home Assistant has just started, or loads the integration anew: this says nothing about the lamp
            self._gone.pop(lamp, None)
        elif old is not None and old.state not in NOTHING:
            self._gone[lamp] = (back and back.before) or old

    @callback
    def _came_back(self, lamp: str, old: State | None, new: State) -> Who:
        """It answers again. If it is not as it was, it had no power, and whoever gave it power has chosen no light."""
        before = self._gone.pop(lamp, None)
        # Unseen, such as over a restart: some integrations say for a moment that they can't reach a lamp they have not
        # heard of yet. Then nobody can tell power from somebody who used the lamp meanwhile, and people win.
        was_gone = before is not None or (
            old is not None
            and old.state == STATE_UNAVAILABLE
            and not old.attributes.get(ATTR_RESTORED)
            and dt_util.utcnow() - old.last_updated >= SETTLES
        )
        # in the room of a visit their page asks what they want
        if not was_gone or lamp in self.kept or self.guest_room(self._room(lamp)):
            return "nobody"
        known = before or (None if lamp in self._deeds else new)
        strange = new.state == STATE_ON and not self._is_as_it_was(lamp, known, new)
        if strange and self._has_name(new.context):
            return self._who(lamp, old or new, new)
        settled = partial(self._async_settled, lamp)
        stop = async_track_point_in_utc_time(self.hass, settled, dt_util.utcnow() + SETTLES)
        self._returns[lamp] = _Return(known, stop)
        return self._shines(lamp, "nobody") if strange else "nobody"

    @callback
    def _shines(self, lamp: str, nobody: Who) -> Who:
        """A lamp that is just coming back has a light of its own. That is nobody's, or it counts as by hand."""
        if self._goes_on(lamp):
            return nobody
        self._end_return(lamp)
        self._staying.add(lamp)
        return "hand"

    def _is_as_it_was(self, lamp: str, before: State | None, now: State) -> bool:
        """As TARS has left it, or as it was before it was gone."""
        deed = self._deeds.get(lamp)
        return (deed is not None and self._is_as_asked(deed, now)) or (before is not None and alike(before, now))

    def _room(self, lamp: str) -> str | None:
        return (settings["devices"].get(lamp) or {}).get("room") if (settings := self.store.settings) else None

    def _goes_on(self, lamp: str) -> bool:
        """Whether TARS goes on as usual when this lamp has power again. Otherwise its light stays."""
        settings = self.store.settings
        return settings is not None and settings["house"]["power"] == "usual" and self.sensed(self._room(lamp))

    def _gets_its_light_back(self, lamp: str) -> bool:
        """Whether it has just come back with another light than the one of TARS, which it will get in a moment."""
        deed = self._deeds.get(lamp)
        if lamp not in self._returns or deed is None or not deed.on or not self._goes_on(lamp):
            return False
        state = self.hass.states.get(deed.entity_id)
        return state is not None and state.state == STATE_ON and not self._is_as_asked(deed, state)

    @callback
    def _end_return(self, lamp: str) -> _Return | None:
        if back := self._returns.pop(lamp, None):
            back.stop()
        return back

    @callback
    def _async_settled(self, lamp: str, _: datetime) -> None:
        """By now the lamp has said how it is."""
        wants_light = self._gets_its_light_back(lamp)
        back, deed = self._returns.pop(lamp), self._deeds.get(lamp)
        if deed is None or (state := self.hass.states.get(deed.entity_id)) is None:
            return
        if wants_light:
            self.hass.async_create_task(self._async_give_back(lamp, deed, back.before), "tars power again")
        elif not self._is_as_asked(deed, state) and not self._is_fading(deed):
            self._let_go(lamp)

    async def _async_give_back(self, lamp: str, deed: _Deed, before: State | None) -> None:
        """The light it should have now. Who switched it on, when and why stays as it is."""
        room = self._room(lamp)
        # A room is held as soon as somebody uses a lamp there. What somebody asked TARS for goes on in it, and so do
        # the night light and a lamp that only goes with the day. If somebody asked for the hold, TARS stays out.
        theirs = deed.hand or not deed.own or deed.reason == "guests"
        urgent = theirs and room is not None and self.hold.is_held(room) and self.hold.is_by_hand(room)
        # in a room with a mode only its own light comes back
        urgent = urgent or (deed.reason == "mode" and room is not None and self.hold.taken(room))
        done: list[str] = []
        if (deed.hand or deed.reason == "guests" or not self._rests(lamp)) and (
            entity_id := self._may_switch(lamp, urgent)
        ):
            order = Order(True, self._light_now(deed, before))
            done = await self._async_do({lamp: entity_id}, order, deed.reason, adjust=True)
        if not done and self._deeds.get(lamp) is deed:
            self._let_go(lamp)

    def _light_now(self, deed: _Deed, before: State | None) -> dict[str, Any]:
        """With the day if it follows it, otherwise what was asked for, and for the rest how the lamp was."""
        data = dict(deed.asked)
        if deed.follow and (light := self.day.light):
            light = self._share(deed, light)
            data["brightness_pct"] = light.level
            if not deed.coloured:
                data.pop("rgb_color", None)
                data["color_temp_kelvin"] = light.kelvin
        if before is None or before.state != STATE_ON:
            return data
        was = before.attributes
        if "brightness_pct" not in data and (level := was.get("brightness")):
            data["brightness_pct"] = max(1, round(level / 2.55))
        if "rgb_color" not in data and "color_temp_kelvin" not in data:
            if kelvin := was.get("color_temp_kelvin"):
                data["color_temp_kelvin"] = kelvin
            elif rgb := was.get("rgb_color"):
                data["rgb_color"] = list(rgb)
        return data

    @callback
    def _let_go(self, lamp: str) -> None:
        """What TARS did with this lamp no longer counts."""
        self._remember(lamp, None)
        self._save()
        self.async_tell()

    # ------------------------------------------------------------------ what a lamp looks like

    def _is_as_asked(self, deed: _Deed, state: State) -> bool:
        """Whether a lamp shows what TARS asked for, or something on the way there."""
        if state.state != (STATE_ON if deed.on else STATE_OFF):
            return False
        if not deed.on:
            return True
        attributes, asked = state.attributes, deed.asked
        was = deed.was.attributes if deed.was and self._is_fading(deed) else None
        effect = attributes.get("effect")
        if wish := asked.get("effect"):
            if was is not None:
                return True  # it begins with a brightness of its own
            if effect != wish:
                return False
        elif effect not in (None, "off", "none", "None"):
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
        if wish:
            return True  # its colour is the one of the effect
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


def nowhere(room: str | None) -> bool:
    return False


@callback
def _may_be_lamp(data: EventStateChangedData) -> bool:
    return data["entity_id"].startswith(("light.", "switch."))


def alike(one: State, other: State) -> bool:
    """Whether two states of a lamp look the same to people. Lamps round what they were told."""
    if one.state != other.state:
        return False
    if one.state != STATE_ON:
        return True
    a, b = one.attributes, other.attributes
    if abs((a.get("brightness") or 0) - (b.get("brightness") or 0)) > 12:
        return False
    if (a.get("effect") or "off").lower() != (b.get("effect") or "off").lower():
        return False
    if (mode := a.get("color_mode")) and (other_mode := b.get("color_mode")) and mode != other_mode:
        return False
    if (warm := a.get("color_temp_kelvin")) and (cold := b.get("color_temp_kelvin")):
        return 0.95 <= warm / cold <= 1.05
    if (left := a.get("hs_color")) and (right := b.get("hs_color")):
        return abs((left[0] - right[0] + 180) % 360 - 180) <= 5 and abs(left[1] - right[1]) <= 5
    return True


def _context(by: Context | None) -> Context:
    """A new one for every call. With a person behind it, history shows who it was."""
    return Context() if by is None else Context(user_id=by.user_id, parent_id=by.id)


def _asked(order: Order) -> dict[str, Any]:
    """The light an order asks for."""
    data = order.data or {}
    return {key: data[key] for key in LIGHT_VALUES if data.get(key) is not None} if order.on else {}


def _fade(order: Order) -> float:
    if (fade := (order.data or {}).get("transition")) is None:
        fade = FADE_ON if order.on else FADE_OFF
    return fade


def _dimmer(state: State, was: State | None) -> bool:
    level, before = state.attributes.get("brightness"), was.attributes.get("brightness") if was else None
    return level is not None and before is not None and level <= before


def near(one: Sequence[float], other: Sequence[float]) -> bool:
    """Whether two colours, as hue and saturation, lie close together on the wheel. Near white the hue says little."""
    points = [cmath.rect(saturation, math.radians(hue)) for hue, saturation in (one, other)]
    return abs(points[0] - points[1]) <= ECHO_COLOUR


def seen(state: State) -> tuple[Any, ...]:
    """What somebody sees of a lamp, to compare two states."""
    return (state.state, *(state.attributes.get(key) for key in SEEN))
