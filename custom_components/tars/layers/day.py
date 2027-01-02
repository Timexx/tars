"""The day phase: what time is it for this home, and which light goes with it?

A TARS day begins at 03:00. Its morning follows the plan of the day itself, its evening the plan of the next day.

The phases of several days are laid out as one row of starting points in real time, and every answer is read from
that row. So nothing happens at 03:00 by itself: the last phase of yesterday just goes on, its light included. And
because real time only goes forward, a changing clock can't run a phase twice.

Somebody can begin the night or the day before its time ("Night now", "We are up"). That is a plan of its own for this one
TARS day, so whoever asks `plan_of` gets it without knowing of it.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Final, Literal, NamedTuple

from homeassistant.const import EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.util import dt as dt_util

from ..const import DAY_END, DAY_START, MORNING, PHASES
from ..settings import Settings
from ..store import Memory, SettingsStore
from . import Layer
from .curve import DUSK, Glow, light_at
from .mode import ModeLayer
from .sun import sunset

MEMORY: Final = "day"
# the phases in which people sleep
ASLEEP: Final = frozenset({"night", "early", "waking"})
# Days looked at before and after today. In every week at least one day has phases, so a week and one is enough.
REACH = 8


@dataclass(frozen=True, slots=True)
class EffectiveDay:
    """The plan in force on one TARS day, put together from its own morning and the evening before the next day."""

    date: date
    plan: Mapping[str, int]
    """Minutes after midnight of `date` for every phase. The phases that are used are in order."""
    skip: frozenset[str]
    free_morning: bool
    free_evening: bool

    def day_off(self, phase: str) -> bool:
        """Whether this phase comes from the plan of a day off."""
        return self.free_morning if phase in MORNING else self.free_evening


class Turn(NamedTuple):
    """The night, or the day, begins before its time. Only on this one TARS day."""

    to: Literal["night", "up"]
    day: date
    minute: int
    """Minutes after midnight of `day`."""
    everybody: bool = True
    """False: one of them is up, and others may still sleep."""
    keep: bool = False
    """Of a night: what is on stays on until its usual time."""


class Start(NamedTuple):
    """A phase begins."""

    at: float
    phase: str
    day_off: bool


class Moment(NamedTuple):
    """Where in the row of phases a point in time is."""

    phase: str
    day_off: bool
    before: str
    """The phase the light comes from."""
    since: float
    until: float
    """The next starting point, even if the same phase starts again there."""
    next_phase: str
    next_at: float | None
    """None if this home only ever has this one phase."""


def tars_date(now: datetime) -> date:
    """The TARS day a moment belongs to: everything before 03:00 belongs to the day before."""
    return (dt_util.as_local(now) - timedelta(minutes=DAY_START)).date()


def wall_time(day: date, minute: int) -> float:
    """The timestamp at which the clock of the home shows `minute` minutes after midnight of `day`.

    A time the clock jumps over counts as later by the length of the jump, a time that comes twice counts the first
    time. That is what Python does with fold=0.
    """
    midnight = datetime.combine(day, time(), dt_util.get_default_time_zone())
    return (midnight + timedelta(minutes=minute)).timestamp()


def effective_day(settings: Settings, holiday: bool, day: date, turn: Turn | None = None) -> EffectiveDay:
    house = settings["house"]
    free_morning, free_evening = (
        holiday or each.weekday() in house["freeDays"] for each in (day, day + timedelta(days=1))
    )
    plan: dict[str, int] = {}
    skip: set[str] = set()
    latest = DAY_START
    for phase in PHASES:
        kind = "free" if (free_morning if phase in MORNING else free_evening) else "work"
        minute = house["plan"][kind][phase]
        if phase in house["skip"][kind]:
            skip.add(phase)
        else:
            # a late morning of one plan may reach past an early evening of the other
            latest = minute = max(latest, minute)
        plan[phase] = minute
    if turn is not None and turn.day == day:
        # what would have come before it gets no time any more
        goal = "night" if turn.to == "night" else _up(skip)
        for phase in PHASES[: PHASES.index(goal) + 1]:
            plan[phase] = min(plan[phase], turn.minute)
        skip.discard(goal)
    return EffectiveDay(day, plan, frozenset(skip), free_morning, free_evening)


def _up(skip: Collection[str]) -> str:
    """The phase that begins once people are up."""
    return next((phase for phase in PHASES if phase not in ASLEEP and phase not in skip), "active")


def day_of(settings: Settings, holiday: bool, now: datetime) -> EffectiveDay:
    """The plan in force for the TARS day of this moment."""
    return effective_day(settings, holiday, tars_date(now))


def _row(settings: Settings, holiday: bool, today: date, turn: Turn | None = None) -> list[Start]:
    """Every start of a phase around today, in the order in which they happen."""
    row: list[Start] = []
    latest = float("-inf")
    for offset in range(-REACH, REACH + 1):
        day = effective_day(settings, holiday, today + timedelta(days=offset), turn)
        for phase in PHASES:
            if phase in day.skip:
                continue
            latest = max(latest, wall_time(day.date, day.plan[phase]))
            if row and row[-1].at == latest:
                row.pop()  # it never gets any time, so the light must not start from it either
            row.append(Start(latest, phase, day.day_off(phase)))
    return row


def moment_at(settings: Settings, holiday: bool, now: datetime, turn: Turn | None = None) -> Moment:
    row = _row(settings, holiday, tars_date(now), turn)
    index = bisect_right(row, now.timestamp(), key=lambda start: start.at) - 1
    current = row[index]
    following = next((start for start in row[index + 1 :] if start.phase != current.phase), None)
    return Moment(
        current.phase,
        current.day_off,
        row[index - 1].phase if index else current.phase,
        current.at,
        row[index + 1].at,
        following.phase if following else current.phase,
        following.at if following else None,
    )


def light_of(
    curve: Mapping[str, Mapping[str, int]], moment: Moment, at: float, mode: str, dusk: float | None = None
) -> Glow | None:
    """The light at a timestamp within a moment. `dusk`: when the sun sets, if the light goes by that as well.

    curve.light_at knows one plan for all days, but the phase before and the one after may belong to other days with
    other times. It therefore gets a plan of only the two phases that matter: the running one, beginning at minute 0,
    and the one the light comes from, placed so that the running one lasts exactly as long as it really does.
    """
    length = round((moment.until - moment.since) / 60)
    plan = {moment.phase: 0}
    if moment.before != moment.phase:
        later_in_the_day = PHASES.index(moment.before) > PHASES.index(moment.phase)
        plan[moment.before] = length if later_in_the_day else length - 1440
    skip = [phase for phase in PHASES if phase not in plan]
    return light_at(plan, skip, curve, (at - moment.since) / 60, mode, None if dusk is None else (dusk - moment.since) / 60)


class DayLayer(Layer):
    """The running phase and the light that goes with it."""

    def __init__(self, hass: HomeAssistant, store: SettingsStore, memory: Memory, mode: ModeLayer) -> None:
        super().__init__(hass, store, memory)
        self.mode = mode
        self._unsubscribe: list[CALLBACK_TYPE] = []
        self._timer: CALLBACK_TYPE | None = None
        self._told: tuple[Any, ...] | None = None
        self._turn: Turn | None = None
        # tells when the night or the day begins before its time, or after all with the plan
        self.turns = Layer(hass, store, memory)

    async def async_start(self) -> None:
        if (saved := self.memory.get(MEMORY)) and date.fromisoformat(saved["day"]) >= self._today() - timedelta(days=1):
            self._turn = Turn(
                saved["to"],
                date.fromisoformat(saved["day"]),
                saved["minute"],
                saved.get("everybody", True),
                saved.get("keep", False),
            )
        self._unsubscribe = [
            self.store.async_listen(self._async_update),
            self.mode.async_listen(self._async_update),
            self.hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, self._async_config_changed),
        ]
        self._async_update()

    async def async_stop(self) -> None:
        while self._unsubscribe:
            self._unsubscribe.pop()()
        self._async_cancel_timer()

    @property
    def state(self) -> str | None:
        return moment.phase if (moment := self._moment()) else None

    @property
    def phase(self) -> str | None:
        return self.state

    @property
    def day_off(self) -> bool:
        return bool((moment := self._moment()) and moment.day_off)

    @property
    def attributes(self) -> dict[str, Any]:
        if (moment := self._moment()) is None:
            return {}
        next_at = None
        if moment.next_at is not None:
            next_at = dt_util.as_local(dt_util.utc_from_timestamp(moment.next_at)).isoformat()
        return {"next": moment.next_phase, "next_at": next_at, "day_off": moment.day_off}

    @property
    def light(self) -> Glow | None:
        if (moment := self._moment()) is None:
            return None
        return self._light(moment, dt_util.utcnow().timestamp())

    def _moment(self) -> Moment | None:
        if (settings := self.store.settings) is None:
            return None
        return moment_at(settings, self.mode.is_on("holiday"), dt_util.utcnow(), self._turn)

    # ------------------------------------------------------------------ the plan, and what comes before its time

    def plan_of(self, day: date) -> EffectiveDay:
        """The plan in force on this TARS day. Only while there are settings."""
        assert self.store.settings is not None
        return effective_day(self.store.settings, self.mode.is_on("holiday"), day, self._turn)

    def planned(self, day: date) -> EffectiveDay:
        """The same as it would be had nobody begun the night or the day early. For whoever still sleeps."""
        assert self.store.settings is not None
        return effective_day(self.store.settings, self.mode.is_on("holiday"), day)

    def moment(self, now: datetime) -> Moment:
        """Where in the row of phases this is. Only while there are settings."""
        assert self.store.settings is not None
        return moment_at(self.store.settings, self.mode.is_on("holiday"), now, self._turn)

    def _today(self) -> date:
        return tars_date(dt_util.utcnow())

    def _planned(self, turn: Turn) -> float:
        """When it would have begun by the plan."""
        assert self.store.settings is not None
        plan = effective_day(self.store.settings, self.mode.is_on("holiday"), turn.day)
        if turn.to == "up":
            return wall_time(turn.day, plan.plan[_up(plan.skip)])
        # a day without a night ends with the next morning
        return wall_time(turn.day, DAY_END if "night" in plan.skip else plan.plan["night"])

    @property
    def turned(self) -> Literal["night", "up"] | None:
        """What has begun before its time, as long as it can be taken back."""
        if (turn := self._turn) is None or self.store.settings is None or turn.day != self._today():
            return None
        return turn.to if dt_util.utcnow().timestamp() < self._planned(turn) else None

    def is_early(self, day: date) -> bool:
        """Whether the night of this day has begun before its time."""
        return self._turn is not None and self._turn.to == "night" and self._turn.day == day

    def keeps_lights(self, day: date) -> bool:
        """Whether that night only began early, and what is on stays on until its usual time."""
        return self.is_early(day) and self._turn is not None and self._turn.keep

    def planned_night(self, day: date) -> int:
        """When everything would go off on this day had the night not begun early, in minutes after midnight."""
        plan = self.planned(day)
        return DAY_END if "night" in plan.skip else plan.plan["night"]

    def is_up(self, day: date) -> bool:
        """Whether everybody was up before their time on this day."""
        turn = self._turn
        return turn is not None and turn.to == "up" and turn.everybody and turn.day == day

    def may_turn(self, to: Literal["night", "up"]) -> bool:
        """Whether it is still to come today."""
        if (moment := self._moment()) is None or (moment.phase == "night" if to == "night" else moment.phase not in ASLEEP):
            return False
        now = dt_util.utcnow().timestamp()
        if now >= self._planned(Turn(to, self._today(), 0)):
            return False
        # whoever gets up during the evening of the day before only takes back "Night now"
        return to == "night" or self._today() == dt_util.now().date()

    @callback
    def turn(self, to: Literal["night", "up", "plan"], everybody: bool = True, keep: bool = False) -> bool:
        """Begin the night or the day now, or go on by the plan. False if there is nothing to do. `keep`: see `Turn`."""
        if to == "plan" or (to == "up" and self.turned == "night"):
            if self.turned is None:
                return False
            new = None
        elif not self.may_turn(to):
            return False
        else:
            today, clock = self._today(), dt_util.now()
            minute = (clock.date() - today).days * 1440 + clock.hour * 60 + clock.minute
            new = Turn(to, today, minute, everybody, keep and to == "night")
        self._turn = new
        saved = new._asdict() | {"day": new.day.isoformat()} if new else None
        self.memory.async_set(MEMORY, saved)
        self._async_update()
        self.turns.async_tell()
        # whether it can be taken back is shown as well, also when the phase stays the same
        self.async_tell()
        return True

    def _light(self, moment: Moment, at: float) -> Glow | None:
        assert self.store.settings is not None
        return light_of(self.store.settings["house"]["curve"], moment, at, self.mode.light_mode, self._dusk(at))

    def _dusk(self, at: float) -> float | None:
        """When the sun sets on the TARS day of this moment. None if the light only goes by the clock."""
        settings = self.store.settings
        if settings is None or not settings["house"]["dusk"]:
            return None
        day = tars_date(dt_util.utc_from_timestamp(at))
        if "evening" in self.plan_of(day).skip:
            return None  # there is no evening it could turn into
        return None if (at_sunset := sunset(self.hass, day)) is None else at_sunset.timestamp()

    @callback
    def _async_config_changed(self, event: Event) -> None:
        self._async_update()  # the time zone may be another one now

    @callback
    def _async_update(self, _: datetime | None = None) -> None:
        """Look again, plan the next look and tell if the answer is another one."""
        self._async_cancel_timer()
        answer = None
        if moment := self._moment():
            now = dt_util.utcnow().timestamp()
            light = self._light(moment, now)
            wake = moment.until
            if (dusk := self._dusk(now)) is not None and now < dusk - DUSK * 60 < wake:
                wake = dusk - DUSK * 60  # from here on it glides again
            # until then the light only glides one way, so once it shows what it will show at the end it stays there
            if light != self._light(moment, wake - 1):
                wake = min(wake, (now // 60 + 1) * 60)
            self._timer = async_track_point_in_time(self.hass, self._async_update, dt_util.utc_from_timestamp(wake))
            answer = (moment.phase, moment.day_off, moment.next_phase, moment.next_at, light)
        if answer != self._told:
            self._told = answer
            self.async_tell()

    @callback
    def _async_cancel_timer(self) -> None:
        if self._timer:
            self._timer()
            self._timer = None
