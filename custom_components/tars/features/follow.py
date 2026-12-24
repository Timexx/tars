"""The light follows the day: lamps that are on get warmer and calmer with it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from homeassistant.components.light import ColorMode
from homeassistant.const import ATTR_ENTITY_ID, EVENT_CALL_SERVICE, EVENT_STATE_CHANGED, STATE_ON
from homeassistant.core import Event, State, callback
from homeassistant.util.color import color_temperature_to_hs

from ..layers.automatic import NOTHING, near
from ..layers.curve import Glow
from . import Feature, Finding
from .by_hand import alike
from .moments import look_of

# only a difference somebody could see is worth a message to the lamps: points of brightness, and share of warmth
LEVEL: Final = 3
WARMTH: Final = 0.05
FADE: Final = 30
# a lamp somebody has just switched on gets the light of the day at once
FIRST_FADE: Final = 1
# who asks for one of these has chosen how the lamp looks
LOOKS: Final = ("brightness", "color", "rgb", "hs_", "xy_", "kelvin", "effect", "profile", "white", "flash")
SCENES: Final = frozenset(
    {("scene", "turn_on"), ("scene", "apply"), ("hue", "activate_scene"), ("hue", "hue_activate_scene")}
)
# seconds in which a lamp answers to a scene
SCENE_TAKES: Final = 5.0
# so long after a start, lamps answer for the first time without anybody having touched them
SETTLING: Final = 300.0
# what counts as white on a lamp that has only colours
WHITES: Final = (2000, 2700, 4000, 6500)
COLOURS: Final = frozenset({ColorMode.HS, ColorMode.XY, ColorMode.RGB, ColorMode.RGBW, ColorMode.RGBWW})


class Follow(Feature):
    """Always for what TARS switched on itself. For the lamps in the settings no matter who switched them on."""

    key = "follow"

    def begin(self) -> None:
        self._entities: dict[str, str] = {}
        # lamps whose look somebody has chosen, until they go off
        self._looks: set[str] = set()
        # lamp -> how it was when it last really changed. Small steps are compared with this, or they would never count.
        self._shown: dict[str, State] = {}
        self._began = self.hass.loop.time()
        self._calls: dict[str, None] = {}
        self._scene = float("-inf")
        self._known = False

        @callback
        def concerns(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._entities

        self.stops += [
            self.tars.day.async_listen(self._glide),
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._changed, event_filter=concerns),
            self.hass.bus.async_listen(EVENT_CALL_SERVICE, self._called, event_filter=_chooses_a_look),
        ]

    def serves(self, finding: Finding) -> bool:
        lamps = set(self.options["lamps"]) if self.active else set()
        return bool(finding["lamps"]) and all(lamp in lamps and self._can(lamp) for lamp in finding["lamps"])

    def async_review(self) -> None:
        lamps = self.options["lamps"] if self.active else []
        self._entities = {entity: lamp for lamp in lamps if self._can(lamp) and (entity := self.things.entity(lamp))}
        self._looks &= set(self._entities.values())
        if not self._known and self._entities and (light := self.tars.day.light):
            # after a restart nobody can tell who chose what. What looks like the light of the day belongs to it.
            self._known = True
            self._looks |= {
                lamp
                for entity, lamp in self._entities.items()
                if (state := self.hass.states.get(entity)) and state.state == STATE_ON and not _shows(state, light)
            }
        self._glide()

    def _can(self, lamp: str) -> bool:
        """Only lamps that can dim have a light of the day."""
        device = self.things.device(lamp)
        return device is not None and device["lamp"] and bool(device.get("can"))

    # ------------------------------------------------------------------ who chose how it looks

    @callback
    def _called(self, event: Event[Any]) -> None:
        if event.data["domain"] == "light":
            self._calls[event.context.id] = None
            if len(self._calls) > 100:
                del self._calls[next(iter(self._calls))]
        else:
            self._scene = self.hass.loop.time()

    @callback
    def _changed(self, event: Event[Any]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if (lamp := self._entities.get(event.data[ATTR_ENTITY_ID])) is None:
            return
        if new is None or new.state in NOTHING:
            return  # no answer changes nothing
        if new.state != STATE_ON:
            self._looks.discard(lamp)
            self._shown.pop(lamp, None)
            return
        shown, now = self._shown.get(lamp), self.hass.loop.time()
        if old is None or old.state in NOTHING:
            light = self.tars.day.light
            if shown is None and now - self._began < SETTLING and light and not _shows(new, light):
                self._looks.add(lamp)  # as after every start: nobody can tell who chose this
            elif shown is None or not alike(shown, new):
                # its power was gone for a while, so it begins anew
                self._looks.discard(lamp)
                self._first()
            self._shown[lamp] = new
            return
        if self.tars.automatic.who(lamp, old, new) in ("tars", "echo"):
            self._shown[lamp] = new
            return
        if old.state == STATE_ON:
            if not alike(self._shown.setdefault(lamp, old), new):
                self._shown[lamp] = new
                self._looks.add(lamp)
            return
        self._shown[lamp] = new
        chosen = {new.context.id, new.context.parent_id} & self._calls.keys()
        if chosen or _coloured(new) or now - self._scene < SCENE_TAKES:
            self._looks.add(lamp)
        else:
            self._first()

    @callback
    def _first(self) -> None:
        """A lamp has just gone on: it gets the light of the day at once."""
        if not self.waits("first"):
            self.after("first", 0.3, lambda: self._glide(FIRST_FADE))

    # ------------------------------------------------------------------ gliding

    @callback
    def _glide(self, fade: float = FADE) -> None:
        """Take every lamp that goes with the day to where the day is now."""
        if not self.running or not self.store.started or (light := self.tars.day.light) is None:
            return
        automatic = self.tars.automatic
        following, listed = automatic.following, set(self._entities.values()) - self._looks
        # by brightness: lamps with a share of the light of the day get a call of their own
        plain: dict[int, list[str]] = {}
        warm: dict[int, list[str]] = {}
        for lamp in dict.fromkeys([*following, *sorted(listed)]):
            if not self._goes_along(lamp, lamp in following, lamp in listed):
                continue
            state, device = self.things.state(lamp), self.things.device(lamp)
            if state is None or device is None or state.state != STATE_ON or not device.get("can"):
                continue
            share, coloured = automatic.light_share(lamp) if lamp in following else (100, False)
            goal = light if share == 100 else Glow(look_of({"day": share}, light).level, light.kelvin)
            if _shows(state, goal, automatic.asked(lamp), coloured):
                continue
            (plain if coloured or device["can"] == "dim" else warm).setdefault(goal.level, []).append(lamp)
        for level, lamps in plain.items():
            data = {"brightness_pct": level, "transition": fade}
            self.do(automatic.async_adjust(lamps, data, held=True))
        for level, lamps in warm.items():
            data = {"brightness_pct": level, "color_temp_kelvin": light.kelvin, "transition": fade}
            self.do(automatic.async_adjust(lamps, data, held=True))

    def _goes_along(self, lamp: str, following: bool, listed: bool) -> bool:
        """A room is held as soon as somebody uses a lamp there, but then only lamps of the list go on with the day.
        If somebody asked for it, TARS stays out."""
        room, hold = self.things.room_of(lamp), self.tars.hold
        # what TARS switched on without `follow` has a light of its own, such as the waking light
        if room is None or not (following or (listed and self.tars.automatic.why(lamp) is None)):
            return False
        if not hold.is_held(room):
            return True
        # what a person switched on through TARS goes on as well, unless somebody asked for the hold
        return hold.is_by_hand(room) and (listed or self.tars.automatic.by_person(lamp))


@callback
def _chooses_a_look(data: Mapping[str, Any]) -> bool:
    if (data["domain"], data["service"]) in SCENES:
        return True
    return data["domain"] == "light" and any(key.startswith(LOOKS) for key in data["service_data"])


def _shows(state: State, light: Glow, asked: dict[str, Any] | None = None, own_colour: bool = False) -> bool:
    """Whether a lamp has this light already, or was asked for it, near enough that nobody would see it change."""
    attributes, asked = state.attributes, asked or {}
    if not asked and not own_colour and _coloured(state):
        return True  # somebody's choice, whatever the day is like
    level = asked.get("brightness_pct")
    if level is None:
        level = (attributes.get("brightness") or 0) / 2.55
    if abs(level - light.level) >= LEVEL:
        return False
    if own_colour:
        return True
    kelvin = asked.get("color_temp_kelvin") or attributes.get("color_temp_kelvin")
    if kelvin is None:
        # a colour of TARS, such as that of the morning, gives way to white. Otherwise there is nothing to compare.
        return "rgb_color" not in asked
    return abs(1 - light.kelvin / kelvin) < WARMTH


def _coloured(state: State) -> bool:
    """In a colour, although it could be white."""
    attributes = state.attributes
    if attributes.get("color_mode") not in COLOURS:
        return False
    if ColorMode.COLOR_TEMP in (attributes.get("supported_color_modes") or ()):
        return True
    colour = attributes.get("hs_color")
    return colour is not None and not any(near(colour, color_temperature_to_hs(white)) for white in WHITES)
