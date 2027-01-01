"""Hold: who is in charge? What people set by hand wins over the automatic, room by room, until it ends."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Any, NamedTuple

from homeassistant.const import EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.util import dt as dt_util

from ..const import DOMAIN, MORNING
from ..settings import Settings
from ..store import Memory, SettingsStore
from . import Layer
from .whiles import Kept, Whiles
from .day import DayLayer, EffectiveDay, effective_day, tars_date, wall_time


class _Hold(NamedTuple):
    until: str
    """What was chosen: "hour", "night", "morning" or "time"."""
    end: datetime
    """In UTC, so that comparing and subtracting stay right when the clock changes."""
    day: date | None = None
    """For "night" and "morning": the TARS day whose night or morning ends this hold."""
    asked: datetime | None = None
    """Until when somebody asked for it. After that, and with None, it only goes on because TARS saw that somebody used
    a lamp, see features/by_hand.py."""


def _turn(day: EffectiveDay, until: str) -> float:
    """When the night or the morning of a day begins. On a day that does without, when it would have begun:
    "until the morning" means the next one, also for people who left it out at the weekend.
    """
    phases = ("night", "winddown", "evening") if until == "night" else MORNING
    phase = next((phase for phase in phases if phase not in day.skip), phases[0])
    return wall_time(day.date, day.plan[phase])


def _first_day(settings: Settings, holiday: bool, until: str, now: datetime) -> date:
    """The first TARS day whose night or morning is still to come."""
    today = tars_date(now)
    for offset in (-1, 0):
        day = effective_day(settings, holiday, today + timedelta(days=offset))
        if _turn(day, until) > now.timestamp():
            return day.date
    return today + timedelta(days=1)


def _turn_of(settings: Settings, holiday: bool, until: str, day: date) -> datetime:
    """The night or morning of this TARS day."""
    return dt_util.utc_from_timestamp(_turn(effective_day(settings, holiday, day), until))


def next_clock(at: time, now: datetime) -> datetime:
    """The next moment the clock of the home shows this time."""
    zone = dt_util.get_default_time_zone()
    today = dt_util.as_local(now).date()
    found: list[float] = []
    for offset in range(3):
        first = datetime.combine(today + timedelta(days=offset), at.replace(tzinfo=None), zone)
        second = first.replace(fold=1)
        found.append(first.timestamp())
        if second.utcoffset() < first.utcoffset():  # the hour that comes twice
            found.append(second.timestamp())
    return dt_util.utc_from_timestamp(min(each for each in found if each > now.timestamp()))


class HoldLayer(Layer):
    """The rooms in which the automatic keeps its hands off, and until when."""

    def __init__(self, hass: HomeAssistant, store: SettingsStore, memory: Memory, day: DayLayer) -> None:
        super().__init__(hass, store, memory)
        self.day = day
        self._holds: dict[str, _Hold] = {}
        self._unsubscribe: list[CALLBACK_TYPE] = []
        self._timer: CALLBACK_TYPE | None = None
        # set by features/modes.py: rooms in which a mode is on. They count as held for everything else.
        self.taken: Callable[[str], bool] = nowhere
        # held for as long as something is as it is, by what wants it so: room -> what people call it, and its entity
        self._kept: dict[str, dict[str, Kept]] = {}
        # of these, what a person has ended. It counts again once it was over in between.
        self._ended: set[tuple[str, str]] = set()
        self.whiles = Whiles(hass, memory, self)

    async def async_start(self) -> None:
        self._holds = {
            room: _Hold(
                saved["until"],
                dt_util.parse_datetime(saved["end"], raise_on_error=True),
                date.fromisoformat(saved["day"]) if saved.get("day") else None,
                dt_util.parse_datetime(saved["asked"]) if saved.get("asked") else None,
            )
            for room, saved in (self.memory.get("hold") or {}).items()
        }
        self._unsubscribe = [
            self.store.async_listen(self._async_review),
            self.day.mode.async_listen(self._async_review),
            self.hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, self._async_config_changed),
        ]
        self.whiles.start()
        self._async_review()

    async def async_stop(self) -> None:
        while self._unsubscribe:
            self._unsubscribe.pop()()
        self.whiles.stop()
        self._async_cancel_timer()

    @property
    def holds(self) -> dict[str, datetime]:
        now = dt_util.utcnow()
        return {room: hold.end for room, hold in self._holds.items() if now < hold.end}

    def is_held(self, room: str) -> bool:
        """Whether TARS keeps its hands off: somebody is in charge, or a mode of the room is."""
        return self.taken(room) or self.is_paused(room)

    def is_paused(self, room: str) -> bool:
        """Only the hold itself, without the modes of a room."""
        return room in self.kept or self._timed(room)

    def _timed(self, room: str) -> bool:
        return (hold := self._holds.get(room)) is not None and dt_util.utcnow() < hold.end

    def is_by_hand(self, room: str) -> bool:
        """Whether a room is held only because somebody used a lamp, and not because somebody asked for it."""
        if self.taken(room) or room in self.kept or not self._timed(room):
            return False
        asked = self._holds[room].asked
        return asked is None or asked <= dt_util.utcnow()

    @property
    def state(self) -> str:
        return str(len(self.holds.keys() | self.kept.keys()))

    @property
    def attributes(self) -> dict[str, Any]:
        return {"rooms": sorted(self.holds.keys() | self.kept.keys())}

    @property
    def kept(self) -> dict[str, Kept]:
        """The rooms that are held for as long as something is as it is, and what that is."""
        return {
            room: kept
            for source, rooms in self._kept.items()
            for room, kept in rooms.items()
            if (source, room) not in self._ended
        }

    @callback
    def keep(self, source: str, rooms: Mapping[str, Kept]) -> None:
        """`source` wants these rooms to be left alone from now on, and no others."""
        before = self.kept
        self._ended = {(other, room) for other, room in self._ended if other != source or room in rooms}
        self._kept[source] = dict(rooms)
        if self.kept != before:
            self.async_tell()

    async def async_hold(self, rooms: list[str], until: str | time | None = None) -> None:
        """Hold these rooms. Without `until`, what is set in the settings applies."""
        if (settings := self.store.settings) is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_running")
        known = {room["id"] for room in settings["rooms"]}
        if unknown := [room for room in rooms if room not in known]:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unknown_room", translation_placeholders={"room": unknown[0]}
            )
        chosen = settings["house"]["hold"] if until is None else until
        hold = self._hold(settings, chosen)
        self._async_take(self._holds | dict.fromkeys(rooms, hold._replace(asked=hold.end)))

    @callback
    def hold_by_hand(self, room: str) -> None:
        """Somebody used a lamp here: as long as the settings say. What somebody asked for stays as it is until its
        end, and this only makes it longer."""
        if (settings := self.store.settings) is None or self.taken(room):
            return
        hold, old = self._hold(settings, settings["house"]["hold"]), self._holds.get(room)
        if old is None or self.is_by_hand(room) or old.end < hold.end:
            self._async_take(self._holds | {room: hold._replace(asked=old.asked if old else None)})

    @callback
    def release_by_hand(self, room: str) -> None:
        """What somebody did with a lamp no longer counts. What somebody asked for does."""
        if self.is_by_hand(room):
            self._async_take({other: hold for other, hold in self._holds.items() if other != room})

    def _hold(self, settings: Settings, chosen: str | time) -> _Hold:
        now = dt_util.utcnow()
        match chosen:
            case time():
                return _Hold("time", next_clock(chosen, now))
            case "hour":
                return _Hold("hour", now + timedelta(hours=1))
            case "night" | "morning":
                holiday = self.day.mode.is_on("holiday")
                # in the night "until the night" is over in the morning, and not a whole day later
                ends = []
                for until in ("morning", "night") if chosen == "night" else ("morning",):
                    first = _first_day(settings, holiday, until, now)
                    ends.append(_Hold(until, _turn_of(settings, holiday, until, first), first))
                return min(ends, key=lambda hold: hold.end)
            case _:
                raise ValueError(f"unknown end of a hold: {chosen}")

    async def async_release(self, rooms: list[str] | None = None) -> None:
        """End the hold of these rooms, without rooms of all of them."""
        before = self.kept
        for source, kept in self._kept.items():
            self._ended |= {(source, room) for room in kept if rooms is None or room in rooms}
        self.whiles.forget(rooms)
        if before and self.kept != before:
            self.async_tell()
        if rooms is None:
            self._async_take({})
        else:
            self._async_take({room: hold for room, hold in self._holds.items() if room not in rooms})

    @callback
    def _async_config_changed(self, event: Event) -> None:
        self._async_review()  # the time zone may be another one now

    @callback
    def _async_review(self, _: datetime | None = None) -> None:
        """Move the ends that depend on the plan, and drop what is over or has lost its room."""
        settings = self.store.settings
        known = {room["id"] for room in settings["rooms"]} if settings else set()
        holiday = self.day.mode.is_on("holiday")
        now = dt_util.utcnow()
        holds: dict[str, _Hold] = {}
        for room, hold in self._holds.items():
            if settings is None or room not in known:
                continue
            if hold.day is not None:
                end = _turn_of(settings, holiday, hold.until, hold.day)
                hold = hold._replace(end=end, asked=end if hold.asked == hold.end else hold.asked)
            if now < hold.end:
                holds[room] = hold
        self._async_take(holds)

    @callback
    def _async_take(self, holds: dict[str, _Hold]) -> None:
        """Remember, plan the next end and tell if anything changed."""
        changed = holds != self._holds
        self._holds = holds
        self._async_cancel_timer()
        if holds:
            self._timer = async_track_point_in_time(
                self.hass, self._async_review, min(hold.end for hold in holds.values())
            )
        if changed:
            self.memory.async_set(
                "hold",
                {
                    room: {
                        "until": hold.until,
                        "end": hold.end.isoformat(),
                        "day": hold.day.isoformat() if hold.day else None,
                        "asked": hold.asked.isoformat() if hold.asked else None,
                    }
                    for room, hold in holds.items()
                },
            )
            self.async_tell()

    @callback
    def _async_cancel_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None


def nowhere(room: str) -> bool:
    return False
