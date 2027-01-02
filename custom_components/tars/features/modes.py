"""Room modes: a room that is different for a while, such as for a bath or a party. See "Room modes" in docs/features.md.

While one is on, the room belongs to it: everything else TARS does by itself stays out (`HoldLayer.taken`).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final, cast

from homeassistant.const import ATTR_ENTITY_ID, EVENT_STATE_CHANGED, STATE_OFF, STATE_ON
from homeassistant.core import Context, Event, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..layers.hold import next_clock
from . import Feature, Json
from .choreo import BACK_LASTS, SOFT, light_values
from .moments import Look, look_of
from .motion import SENSORS

if TYPE_CHECKING:
    from ..runtime import Tars
    from .choreo import Choreo
    from .motion import Motion

MEMORY: Final = "room_modes"
REASON: Final = "mode"
# after it, the light of the day is there again
AFTER: Final = "mode_over"
# seconds for the light to come and go
FADE: Final = 3
# a room that has been empty for so long is, whoever says otherwise from the sofa
EMPTY: Final = timedelta(minutes=2)
CANDLE: Final = "candle"

type Mode = Mapping[str, Any]


def unique_id(mode: str) -> str:
    """Of its switch."""
    return f"room_mode_{mode}"


@dataclass(slots=True)
class _On:
    """A mode that is on."""

    mode: str
    since: datetime
    # the end by the clock, if it has one
    until: datetime | None = None
    # TARS has switched the light off because nobody was there: whoever comes gets it again
    dark: bool = False


@dataclass(slots=True)
class _Tried:
    """How the lamps were before somebody tried a mode in the settings."""

    until: datetime
    looks: dict[str, Look] = field(default_factory=dict)


class RoomModes(Feature):
    """At most one is on in each room. It begins with a tap, its switch in Home Assistant or an automation."""

    key = "modes"
    always = True

    def __init__(self, tars: Tars) -> None:
        super().__init__(tars)
        self._on: dict[str, _On] = {}
        self._sensors: dict[str, str] = {}
        self._tried: _Tried | None = None

    async def async_start(self) -> None:
        # before anything else begins, so that nothing switches in a room that a restart has left with a mode
        self._on = {
            room: _On(saved["mode"], since, dt_util.parse_datetime(saved["until"] or ""), saved["dark"])
            for room, saved in (self.memory.get(MEMORY) or {}).items()
            if (since := dt_util.parse_datetime(saved["since"]))
        }
        self.tars.hold.taken = self.taken
        self.tars.status.room_modes = self.names
        await super().async_start()

    def begin(self) -> None:
        @callback
        def sensors(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._sensors

        self.stops.append(self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._moved, event_filter=sensors))

    # ------------------------------------------------------------------ what there is

    @property
    def options(self) -> Json:
        assert self.store.settings is not None
        return {"modes": self.store.settings["roomModes"]}

    def mode(self, mode: str) -> Mode | None:
        """The one with this id, if its room is there."""
        if not self.chosen:
            return None
        found = next((each for each in self.options["modes"] if each["id"] == mode), None)
        return found if found and self.things.room(found["room"]) else None

    def lamps_of(self, mode: str) -> list[str]:
        """The lamps of a mode that are in its room."""
        if (found := self.mode(mode)) is None:
            return []
        return [lamp for lamp in found["light"] if lamp in self.things.lamps(found["room"])]

    def is_on(self, mode: str) -> bool:
        return any(on.mode == mode for room, on in self._on.items() if self.taken(room))

    def taken(self, room: str) -> bool:
        """Whether a mode is on in this room. Asked by layer 3, also before this feature has begun."""
        return room in self._on and self.chosen and not self.away

    def names(self) -> list[str]:
        """What is on, for the one sentence of the home."""
        found = ((self.things.room(room), self.mode(on.mode)) for room, on in self._on.items() if self.taken(room))
        return [f"{mode['name']} ({room['name']})" for room, mode in found if room and mode]

    def shown(self, sees: Callable[[str], bool]) -> Json:
        if not self.chosen:
            return {}
        registry = er.async_get(self.hass)
        listed: list[Json] = []
        for mode in self.options["modes"]:
            lamps = [lamp for lamp in self.lamps_of(mode["id"]) if sees(self.things.entity(lamp) or "")]
            # in the room of a visit their own page says what the light does
            if not lamps or self.tars.automatic.guest_room(mode["room"]):
                continue
            found: Json = {key: mode[key] for key in ("id", "name", "icon", "room", "motion")}
            found |= {key: mode[key] for key in ("empty", "until") if key in mode}
            found["light"] = {lamp: mode["light"][lamp] for lamp in lamps}
            found["candle"] = [lamp for lamp in lamps if lamp in mode["candle"]]
            if entity := registry.async_get_entity_id("switch", DOMAIN, unique_id(mode["id"])):
                found["entity"] = entity
            if self.is_on(mode["id"]):
                found["on"] = dt_util.as_local(self._on[mode["room"]].since).isoformat()
            listed.append(found)
        return {"roomModes": listed}

    # ------------------------------------------------------------------ on

    @callback
    def begin_mode(self, mode: str, *, by: Context | None = None, lamps: Collection[str] | None = None) -> bool:
        """Switch a mode on. `by`: the person who asked for it. `lamps`: only those this person may switch. False:
        not possible now, such as while nobody is at home.
        """
        found = self.mode(mode)
        if found is None or not self.running or self.away or self.tars.automatic.guest_room(found["room"]):
            return False
        room, now = found["room"], dt_util.utcnow()
        # what somebody did with a lamp before is over. Before the room is taken: then nobody can tell any more.
        self.tars.hold.release_by_hand(room)
        self._choreo.leave(room)
        self._on[room] = _On(mode, now, self._end_by_clock(found, now))
        self._light(found, by=by, lamps=lamps)
        self._changed()
        return True

    def _end_by_clock(self, mode: Mode, since: datetime) -> datetime | None:
        if (until := mode.get("until")) is None:
            return None
        return next_clock(dt_util.parse_time(f"{until // 60:02}:{until % 60:02}"), since)

    @callback
    def _light(self, mode: Mode, *, by: Context | None = None, lamps: Collection[str] | None = None) -> None:
        """The light of a mode. Lamps that are asked the same go in one call."""
        wanted = [lamp for lamp in self.lamps_of(mode["id"]) if lamps is None or lamp in lamps]
        self._set({lamp: self._look(mode, lamp) for lamp in wanted}, FADE, by, set(mode["candle"]))

    def _look(self, mode: Mode, lamp: str) -> Look:
        glow = self._choreo.light()
        assert glow is not None  # there are settings, otherwise there would be no mode
        return look_of(mode["light"][lamp], glow)

    @callback
    def _set(
        self, looks: Mapping[str, Look], fade: float, by: Context | None = None, candles: Collection[str] = ()
    ) -> None:
        groups: dict[tuple[Look, bool], list[str]] = {}
        for lamp, look in looks.items():
            device = self.things.device(lamp)
            candle = look.on and lamp in candles and bool(device and device.get("candle"))
            groups.setdefault((look, candle), []).append(lamp)
        for (look, candle), lamps in groups.items():
            data: Json = {"transition": fade}
            if look.on:
                data |= light_values(look)
            if candle:
                # a candle has the colour of a candle
                data = {"transition": fade, "brightness_pct": data["brightness_pct"], "effect": CANDLE}
            # the room is taken, so everything here has to say that it may
            self.do(self.tars.automatic.async_switch(lamps, look.on, REASON, data, urgent=True, by=by))

    # ------------------------------------------------------------------ off

    @callback
    def end_mode(self, mode: str, *, by: Context | None = None) -> bool:
        """Somebody is done with it."""
        found = self.mode(mode)
        if found is None or not self.is_on(mode):
            return False
        self._end(found["room"], person=by is not None)
        return True

    @callback
    def _end(self, room: str, *, person: bool = False) -> None:
        """What comes after it: the light of the day for whoever is there, and darkness in an empty room.

        A person who ends it is there, even if no sensor says so: one for motion can't see somebody who lies still. One
        that knows who is there can, and then it was somebody on the sofa.
        """
        mode = self.mode(self._on.pop(room).mode)
        if mode is not None and not self.away:
            lit = not self._surely_empty(room) if person else self._somebody(room)
            # first its own lamps, as long as nothing else of TARS has heard that the room is free
            after = self._after(room) if lit else []
            dark = [lamp for lamp in self.lamps_of(mode["id"]) if lamp not in after and self._is_lit(lamp)]
            if dark:
                self.do(
                    self.tars.automatic.async_switch(dark, False, REASON, {"transition": FADE}, urgent=True)
                )
            if after and (light := self.tars.day.light):
                data = {"brightness_pct": light.level, "color_temp_kelvin": light.kelvin, "transition": FADE}
                self.do(self.tars.automatic.async_switch(after, True, AFTER, data, urgent=True, follow=True))
        self._changed()

    def _after(self, room: str) -> list[str]:
        """The lamps that light this room on a normal day, without what its light moment takes care of."""
        motion = self._motion
        lamps = motion.chosen_lamps(room) if motion.chosen and room in motion.rooms() else self.things.lamps(room)
        return self._choreo.room(room, True, reason=AFTER, lamps=lamps)

    def _is_lit(self, lamp: str) -> bool:
        return (state := self.things.state(lamp)) is not None and state.state == STATE_ON

    # ------------------------------------------------------------------ who is there?

    def _states(self, room: str) -> list[Any]:
        """What the sensors of a room say, those that say anything."""
        states = (self.things.state(sensor) for sensor in self.things.sensors(room, *SENSORS))
        return [state for state in states if state and state.state in (STATE_ON, STATE_OFF)]

    def _empty_since(self, room: str) -> datetime | None:
        """Since when nobody has been seen. None: somebody is there, or nobody can know."""
        states = self._states(room)
        if not states or any(state.state == STATE_ON for state in states):
            return None
        return max(self._on[room].since, *(state.last_changed for state in states)) if room in self._on else None

    def _surely_empty(self, room: str) -> bool:
        """Whether sensors that also see who sits still have seen nobody for a while."""
        states = [self.things.state(sensor) for sensor in self.things.sensors(room, "presence")]
        now = dt_util.utcnow()
        return bool(states) and all(
            state and state.state == STATE_OFF and now - state.last_changed >= EMPTY for state in states
        )

    def _somebody(self, room: str) -> bool:
        """Whether a sensor sees somebody, or did until a moment ago."""
        states = self._states(room)
        return any(
            state.state == STATE_ON or dt_util.utcnow() - state.last_changed < self._motion.behind(room)
            for state in states
        )

    @callback
    def _moved(self, event: Event[Any]) -> None:
        room = self._sensors.get(event.data[ATTR_ENTITY_ID])
        old, new = event.data["old_state"], event.data["new_state"]
        if room is None or (on := self._on.get(room)) is None:
            return
        if on.dark and old is not None and old.state == STATE_OFF and new is not None and new.state == STATE_ON:
            on.dark = False
            if mode := self.mode(on.mode):
                self._light(mode)
            self._keep()
        self._plan(room)

    # ------------------------------------------------------------------ what there is to do

    @callback
    def async_review(self) -> None:
        for room in list(self._on):
            mode = self.mode(self._on[room].mode)
            if mode is None or mode["room"] != room or self.away or self.tars.automatic.guest_room(room):
                # its room or the mode itself is gone, or nobody is at home: nothing to switch
                del self._on[room]
                self.forget(f"end {room}")
                self._changed()
            else:
                self._on[room].until = self._end_by_clock(mode, self._on[room].since)
        self._sensors = {
            entity: room
            for room in self._on
            for sensor in self.things.sensors(room, *SENSORS)
            if (entity := self.things.entity(sensor))
        }
        for room in list(self._on):
            self._plan(room)

    @callback
    def _plan(self, room: str) -> None:
        """Do what is due in this room, and wait for what comes next."""
        if (on := self._on.get(room)) is None or (mode := self.mode(on.mode)) is None:
            self.forget(f"end {room}")
            return
        now, empty = dt_util.utcnow(), self._empty_since(room)
        ends = [on.until] if on.until else []
        if empty and "empty" in mode:
            ends.append(empty + timedelta(minutes=mode["empty"]))
        if ends and min(ends) <= now:
            self._end(room)
            return
        if empty and mode["motion"] == "use" and not on.dark:
            goes_out = empty + self._motion.behind(room)
            if goes_out <= now:
                self._leave(room, mode)
            else:
                ends.append(goes_out)
        self.at(f"end {room}", min(ends, default=None), partial(self._plan, room))

    @callback
    def _leave(self, room: str, mode: Mode) -> None:
        """Nobody is there any more: the light goes off, and the mode stays."""
        self._on[room].dark = True
        if lamps := [lamp for lamp in self.lamps_of(mode["id"]) if self._is_lit(lamp)]:
            self.do(self.tars.automatic.async_switch(lamps, False, REASON, {"transition": FADE}, urgent=True))
        self._keep()

    @callback
    def _changed(self) -> None:
        """Another room is taken, or one is free again."""
        self._keep()
        self.tars.hold.async_tell()
        self.async_review()
        self.async_tell()

    @callback
    def _keep(self) -> None:
        kept = {
            room: {
                "mode": on.mode,
                "since": on.since.isoformat(),
                "until": on.until.isoformat() if on.until else None,
                "dark": on.dark,
            }
            for room, on in self._on.items()
        }
        if kept != (self.memory.get(MEMORY) or {}):
            self.memory.async_set(MEMORY, kept)

    # ------------------------------------------------------------------ trying it out, for the settings

    @callback
    def try_out(self, mode: Mode, by: Context) -> bool:
        """The light of a mode as it is in the settings right now, saved or not. It can be taken back for an hour."""
        if not self.active:
            return False
        glow, there = self._choreo.light(), self.things.lamps(mode["room"])
        if glow is None or not (lamps := [lamp for lamp in mode["light"] if lamp in there]):
            return False
        now = dt_util.utcnow()
        if self._tried is None or self._tried.until <= now:
            self._tried = _Tried(now + timedelta(seconds=BACK_LASTS))
        for lamp in lamps:
            if lamp not in self._tried.looks and (look := self._choreo.look_of_lamp(lamp, effects=True)):
                self._tried.looks[lamp] = look
        self._set({lamp: look_of(mode["light"][lamp], glow) for lamp in lamps}, SOFT, by, set(mode["candle"]))
        return True

    @callback
    def back(self, by: Context) -> bool:
        """The lamps as they were before the first try."""
        tried, self._tried = self._tried, None
        if not self.active or tried is None or tried.until <= dt_util.utcnow():
            return False
        self._set(tried.looks, SOFT, by)
        return True

    @property
    def _choreo(self) -> Choreo:
        return cast("Choreo", self.tars.features["choreo"])

    @property
    def _motion(self) -> Motion:
        return cast("Motion", self.tars.features["motion"])

