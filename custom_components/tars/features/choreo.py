"""Light moments: lamps come on one group after the other, each with its own light. docs/moments.md describes them.

What each lamp does when is worked out in features/moments.py. Here it happens: through layer 4, step by step, for as
long as nobody else wants the lamp.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import ATTR_ENTITY_ID, EVENT_STATE_CHANGED, STATE_OFF, STATE_ON
from homeassistant.core import Context, Event, callback
from homeassistant.util import dt as dt_util
from homeassistant.util.color import color_hs_to_RGB
from homeassistant.util.ulid import ulid_now

from ..layers.automatic import Order, seen
from ..layers.curve import Glow
from ..layers.day import light_of
from ..scene_looks import colours
from . import Feature, Json
from .by_hand import alike
from .follow import COLOURS
from .moments import DARK, Cue, Goal, Look, Moment, length_of, look_of, packed, resolve, unpacked, value

if TYPE_CHECKING:
    from ..hue import Wave
    from ..runtime import Tars

MEMORY: Final = "choreo"
REASON: Final = "choreo"
# an extra or an automation of the person wanted it, with `tars.light`
OWN: Final = "own"
# milliseconds. A longer fade is cut into pieces, so that a hand is noticed and a restart does no harm.
PIECE: Final = 60_000
# a run that is shorter is over before Home Assistant is back
WORTH_KEEPING: Final = 60_000
# from this length on the interface says that a moment is running
SHOWN_RUNNING: Final = 10_000
# a timer is never later than this
SLACK: Final = 20
# seconds, for what makes up for lost time
SOFT: Final = 1.0
# seconds in which a moment turns into how it looks at the next time of day
TURN: Final = 60.0
# who has left so shortly before may only be out of sight
OUT_OF_SIGHT: Final = timedelta(seconds=10)
# seconds for which the lamps of before the first try can be brought back
BACK_LASTS: Final = 3600


@dataclass(slots=True)
class _Track:
    """One lamp of a running moment."""

    cues: list[Cue]
    # what `automatic.mark` may say for the lamp as long as nobody else has switched it
    marks: set[str]
    # "on" or "off" when the moment began, None if nobody could know
    was: str | None = None
    # how many of its cues have begun
    next: int = 0
    # when the next piece of a long fade begins
    more: float | None = None
    # how the lamp was when the long fade began that is running
    before: Look | None = None
    switched: bool = False


@dataclass(slots=True, eq=False)
class _Run:
    """A moment that is playing."""

    # names its timer, and is the ticket of everything it switches
    key: str
    moment: str
    room: str
    on: bool
    reason: str
    by: Context | None
    away: bool
    start: float
    length: float
    phase: str | None
    tracks: dict[str, _Track]
    # out of the editor: not saved, not shown, never goes on with the light of the day
    tried: bool = False
    # loaded from memory, not yet taken up again
    resume: bool = False
    # messages to a Hue Bridge that are still to be sent
    waves: list[Wave] = field(default_factory=list)
    # calls that have not been answered yet. The run does not end before they are.
    waiting: int = 0


@dataclass(slots=True)
class _Stand:
    """A moment somebody chose, as long as the lamps are as it left them."""

    key: str
    lamps: set[str]
    lit: bool


class Choreo(Feature):
    """Plays light moments. It switches nothing by itself, so it has no rooms of its own."""

    key = "choreo"

    def __init__(self, tars: Tars) -> None:
        super().__init__(tars)
        self._runs: dict[str, _Run] = {}
        self._stands: dict[str, _Stand] = {}
        # until when the lamps can be brought back, and how they were
        self._back: tuple[datetime, dict[str, Look]] | None = None
        # entity -> lamp, of everything that is watched
        self._entities: dict[str, str] = {}
        # by moment: lamps that would have got brighter had somebody stayed
        self._missed: dict[str, set[str]] = {}
        self._phase: str | None = None

    def begin(self) -> None:
        self._load()

        @callback
        def concerns(data: Mapping[str, Any]) -> bool:
            return data[ATTR_ENTITY_ID] in self._entities

        self.stops += [
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._lamp_changed, event_filter=concerns),
            self.tars.automatic.async_listen(self._verify),
            self.tars.day.async_listen(self._day_changed),
        ]

    async def async_stop(self) -> None:
        await super().async_stop()
        # what memory holds is what goes on after the next start
        self._runs.clear()
        self._stands.clear()
        self._entities.clear()
        self._back = None

    @callback
    def async_review(self) -> None:
        if not self.running:
            return
        if not self.active:
            for run in list(self._runs.values()):
                self._end(run)
            self._stands.clear()
            self._missed.clear()
            self._forget_back()
        else:
            for run in list(self._runs.values()):
                gone = not run.tried and self.moment(run.moment) is None
                # who is away switches nothing on by a moment that was started at home
                if gone or not self.things.room(run.room) or (self.away and not run.away):
                    self._end(run)
                elif run.resume:
                    run.resume = False
                    self._resume(run)
            for moment in list(self._stands):
                if (found := self.moment(moment)) is None or not self.things.room(found["room"]):
                    del self._stands[moment]
            self._verify()
            # it may have become another time of day before the last start
            self._day_changed()
        self._changed()

    # ------------------------------------------------------------------ what there is

    def moment(self, moment: str) -> Moment | None:
        """The moment with this id, while the feature is switched on."""
        if not self.active:
            return None
        return next((found for found in self.options["moments"] if found["id"] == moment), None)

    def lamps_of(self, moment: str) -> list[str]:
        """The lamps of a moment that are there."""
        return self._usable(found) if (found := self.moment(moment)) else []

    def of_room(self, room: str) -> str | None:
        """The moment that plays whenever the light of this room goes on or off as a whole."""
        if not self.active:
            return None
        return next(
            (
                moment["id"]
                for moment in self.options["moments"]
                if moment["plays"] == "room" and moment["room"] == room and self._usable(moment)
            ),
            None,
        )

    def coming_on(self, room: str) -> bool:
        """Whether the light of this room is on its way on."""
        moment = self.of_room(room)
        return any(run.moment == moment and run.on and not run.tried for run in self._runs.values())

    def going_out(self, lamp: str) -> bool:
        """Whether this lamp lights nobody: a running moment is about to switch it off, or the way off of a moment has
        left it on, such as a night light, and nobody has changed it since.
        """
        if self.tars.automatic.mark(lamp).rsplit("/", 2)[1:-1] == ["off"]:
            return True
        return any((track := run.tracks.get(lamp)) and not track.cues[-1].look.on for run in self._runs.values())

    def _usable(self, moment: Moment) -> list[str]:
        if not self.things.room(moment["room"]):
            return []
        return [
            lamp
            for track in moment["tracks"]
            for lamp in track["lamps"]
            if (found := self.things.device(lamp))
            and found["lamp"]
            # the light of a room never reaches into another one
            and (moment["plays"] != "room" or found["room"] == moment["room"])
        ]

    def shown(self, sees: Callable[[str], bool]) -> Json:
        if not self.active or (light := self.light()) is None:
            return {}
        phase = self.tars.day.phase
        listed: list[Json] = []
        for moment in self.options["moments"]:
            lamps = [lamp for lamp in self._usable(moment) if (entity := self.things.entity(lamp)) and sees(entity)]
            if not lamps:
                continue
            found: Json = {key: moment[key] for key in ("id", "name", "icon", "room", "plays")}
            found["on"] = _starts(resolve(moment, True, phase, light, lamps), lit=True)
            if moment["plays"] == "room":
                found["off"] = _starts(resolve(moment, False, phase, light, lamps), lit=False)
            else:
                if (stand := self._stands.get(moment["id"])) and stand.lamps:
                    found["now"] = True
                # how it looks at its end, or on the way there if it ends in the dark
                cues = resolve(moment, True, phase, light, lamps)
                last = {cue.lamp: cue.look for cue in cues}
                if seen_as := colours(last.values()) or colours(cue.look for cue in cues):
                    found["colors"] = seen_as
            ends = [
                run.start + run.length / 1000
                for run in self._runs.values()
                if run.moment == moment["id"] and not run.tried and run.length > SHOWN_RUNNING
            ]
            if ends:
                found["until"] = dt_util.as_local(dt_util.utc_from_timestamp(max(ends))).isoformat()
            listed.append(found)
        listed.sort(key=lambda found: (found["plays"] != "room", found["name"].casefold(), found["id"]))
        return {"moments": listed}

    # ------------------------------------------------------------------ playing

    @callback
    def play(
        self,
        moment: str,
        on: bool = True,
        *,
        by: Context | None = None,
        reason: str = REASON,
        lamps: Collection[str] | None = None,
    ) -> bool:
        """Play a moment, or only its part for these lamps. `by`: the context of the person who asked for it. Without
        one a hold counts, and nothing happens while nobody is at home. False: there is nothing to do.
        """
        if (found := self.moment(moment)) is None or (by is None and self.away):
            return False
        if (light := self.light()) is None:
            return False
        usable = [lamp for lamp in self._usable(found) if lamps is None or lamp in lamps]
        phase = self.tars.day.phase
        if not (cues := resolve(found, on, phase, light, usable)):
            return False
        if by is not None:
            # as if every lamp had been switched one by one
            by_hand = self.tars.features["by_hand"]
            for room in dict.fromkeys(self.things.room_of(cue.lamp) for cue in cues):
                if room:
                    by_hand.used(room, on)
        # The same moment again begins anew, and a lamp is in one moment at a time. A person who asks for some lamps
        # only, as somebody who may not switch all of them, leaves the others as they are.
        if lamps is None or by is None:
            for run in [run for run in self._runs.values() if run.moment == moment and not run.tried]:
                self._end(run)
        self._take({cue.lamp for cue in cues})
        self._missed.pop(moment, None)
        run = self._run(found, on, cues, phase, by=by, reason=reason, start=dt_util.utcnow().timestamp())
        if found["plays"] == "button" and on:
            self._stands[moment] = _Stand(run.key, set(), False)
        else:
            self._stands.pop(moment, None)
        self._runs[run.key] = run
        self._watch()
        # once, with everything that is to come. A tried moment is not saved, so a bridge has no scenes of it.
        run.waves = self.tars.hue.waves(run.moment, on, phase, cues)
        self._tick(run)
        self._changed()
        return True

    @callback
    def room(
        self,
        room: str,
        on: bool,
        *,
        by: Context | None = None,
        reason: str = REASON,
        lamps: Collection[str] | None = None,
    ) -> list[str]:
        """Play the moment of a room for these lamps, or for all of the room. Returns the lamps it does not take care
        of. On the way on the moment decides what the whole room looks like, so it takes care of all of them.
        """
        given = list(lamps) if lamps is not None else self.things.lamps(room)
        if (moment := self.of_room(room)) is None:
            return given
        if not on and (by is not None or not self.away):
            # nothing is to come on any more, also if the way off concerns none of these lamps
            for run in [run for run in self._runs.values() if run.moment == moment and run.on and not run.tried]:
                for lamp in [lamp for lamp in run.tracks if by is None or lamp in given]:
                    self._drop(run, lamp)
            self._changed()
        if not self.play(moment, on, by=by, reason=reason, lamps=given):
            return given
        if on:
            return []
        taken = {cue.lamp for cue in resolve(self.moment(moment), on, self.tars.day.phase, self.light(), given)}
        return [lamp for lamp in given if lamp not in taken]

    @callback
    def whole_room(
        self,
        room: str,
        on: bool,
        *,
        by: Context | None,
        reason: str = REASON,
        lamps: Collection[str],
    ) -> bool:
        """The light of a room as a whole: its moment if it has one, and whatever that leaves, the plain way."""
        if (by is None and self.away) or not lamps:
            return False
        if not (rest := self.room(room, on, by=by, reason=reason, lamps=lamps)):
            return True
        if by is not None and len(rest) == len(lamps):  # otherwise the moment has said so already
            self.tars.features["by_hand"].used(room, on)
        data = None
        if on and (light := self.light()):
            data = {"brightness_pct": light.level, "color_temp_kelvin": light.kelvin}
        self._take(set(rest))
        self._changed()
        self.do(self.tars.automatic.async_switch(rest, on, reason, data, urgent=by is not None, follow=on, by=by))
        return True

    def light_up(
        self, lamps: Collection[str], on: bool, goal: Goal | None, seconds: float | None, *, by: Context | None
    ) -> bool:
        """`tars.light`: these lamps, as an extra or an automation of the person wants them. Without a goal they get
        the light of the day and go with it."""
        if (by is None and self.away) or not lamps or (glow := self.light()) is None:
            return False
        data: Json = {} if seconds is None else {"transition": seconds}
        if on:
            data |= light_values(look_of(goal or {"day": 100}, glow))
        if by is not None:
            for room in {room for lamp in lamps if (room := self.things.room_of(lamp))}:
                self.tars.features["by_hand"].used(room, on)
        self._take(set(lamps))
        self._changed()
        follow = on and goal is None
        self.do(
            self.tars.automatic.async_switch(list(lamps), on, OWN, data, urgent=by is not None, follow=follow, by=by)
        )
        return True

    def goals(self, room: str, lamps: Collection[str]) -> dict[str, Look]:
        """What the light of a room makes of these lamps when somebody comes."""
        if (light := self.light()) is None:
            return {}
        if (moment := self.moment(self.of_room(room) or "")) is None:
            return dict.fromkeys(lamps, Look(True, light.level, light.kelvin))
        usable = [lamp for lamp in self._usable(moment) if lamp in lamps]
        return {cue.lamp: cue.look for cue in resolve(moment, True, self.tars.day.phase, light, usable)}

    def _somebody(self, room: str) -> bool:
        """Whether somebody is there. Where no sensor answers, nobody knows that the room is empty."""
        states = [self.things.state(sensor) for sensor in self.things.sensors(room, "motion", "presence")]
        seen = [state for state in states if state]
        now = dt_util.utcnow()
        return not seen or any(state.state == STATE_ON or now - state.last_changed < OUT_OF_SIGHT for state in seen)

    @callback
    def again(self, room: str) -> None:
        """Somebody is back before the light has gone off: what waited for somebody to stay begins anew."""
        moment = self.of_room(room)
        if moment is None or not self._missed.get(moment) or any(run.moment == moment for run in self._runs.values()):
            return
        found, light, missed = self.moment(moment), self.light(), self._missed.pop(moment)
        if found is None or light is None:
            return
        phase = self.tars.day.phase
        mine = [lamp for lamp in missed if self._is_of(lamp, moment)]
        if cues := [cue for cue in resolve(found, True, phase, light, mine) if cue.stay]:
            start = dt_util.utcnow().timestamp()
            run = self._run(found, True, cues, phase, by=None, reason="motion", start=start)
            self._runs[run.key] = run
            self._watch()
            self._tick(run)
            self._changed()

    def _is_of(self, lamp: str, moment: str) -> bool:
        """Whether the lamp is as this moment has left it on its way on."""
        return self.tars.automatic.mark(lamp).rsplit("/", 2)[:-1] == [moment, "on"]

    # ------------------------------------------------------------------ with the time of day

    @callback
    def _day_changed(self) -> None:
        if (phase := self.tars.day.phase) != self._phase:
            self._phase = phase
            self._turn()

    @callback
    def _turn(self) -> None:
        """Another time of day: the light of a room slowly becomes what its moment looks like now. Not where somebody
        has changed it, and not a moment that somebody has started: it stays what they have chosen."""
        if not self.active or self.away or (light := self.light()) is None:
            return
        automatic, hold, phase = self.tars.automatic, self.tars.hold, self.tars.day.phase
        for moment in self.options["moments"]:
            # one that is playing is looked at once more at its end
            if moment["plays"] != "room" or any(run.moment == moment["id"] for run in self._runs.values()):
                continue
            mine = [lamp for lamp in self._usable(moment) if self._is_of(lamp, moment["id"])]
            lit = [lamp for lamp in mine if (state := self.things.state(lamp)) and state.state == STATE_ON]
            # who has asked TARS for this light still has it, also in the room that is held because of that
            person, held = any(map(automatic.by_person, lit)), hold.is_held(moment["room"])
            if not lit or (held and not (person and hold.is_by_hand(moment["room"]))):
                continue
            there = self._somebody(moment["room"])
            last = {cue.lamp: cue for cue in resolve(moment, True, phase, light, mine) if there or not cue.stay}
            groups: dict[str, tuple[Order, str, str, list[str]]] = {}
            for lamp, cue in last.items():
                if (why := automatic.why(lamp)) is None or self._is_so(lamp, cue):
                    continue
                values = light_values(cue.look) if cue.look.on else {}
                follow = cue.look.on and cue.share is not None
                order = Order(cue.look.on, {"transition": TURN, **values}, follow, cue.share or 100, follow and cue.own)
                mark = automatic.mark(lamp)
                groups.setdefault(repr((order, mark, why["reason"])), (order, mark, why["reason"], []))[3].append(lamp)
            for order, mark, reason, lamps in groups.values():
                self.do(
                    automatic.async_switch(
                        lamps, order.on, reason, order.data, urgent=held, follow=order.follow, share=order.share,
                        own=order.own, ticket=mark, person=person,
                    )
                )  # fmt: skip

    def _is_so(self, lamp: str, cue: Cue) -> bool:
        """Whether a lamp has been asked for just this already."""
        state, automatic = self.things.state(lamp), self.tars.automatic
        if state is None or (state.state == STATE_ON) != cue.look.on:
            return state is None
        if not cue.look.on:
            return True
        values, asked = light_values(cue.look), automatic.asked(lamp) or {}
        if cue.share is not None:
            if lamp not in automatic.following or automatic.light_share(lamp) != (cue.share, cue.own):
                return False
            # the light of the day takes care of the rest
            values = {key: value for key, value in values.items() if cue.own and key != "brightness_pct"}
        elif lamp in automatic.following:
            return False
        return all(asked.get(key) == value for key, value in values.items())

    @callback
    def let_go(self, lamps: Iterable[str]) -> None:
        """Something else switches these lamps now."""
        self._take(set(lamps))
        self._changed()

    @callback
    def show(self, looks: Mapping[str, Look], *, by: Context | None, seconds: float = SOFT) -> bool:
        """A scene that somebody has saved: each lamp as it was then."""
        if (by is None and self.away) or not looks:
            return False
        if by is not None:
            lit: dict[str, bool] = {}
            for lamp, look in looks.items():
                if room := self.things.room_of(lamp):
                    lit[room] = lit.get(room, False) or look.on
            for room, on in lit.items():
                self.tars.features["by_hand"].used(room, on)
        self._take(set(looks))
        self._changed()
        self._ask(looks, OWN, seconds, by=by, urgent=by is not None)
        return True

    @callback
    def _ask(self, looks: Mapping[str, Look], reason: str, seconds: float, *, by: Context | None, urgent: bool) -> None:
        """Lamps that are to look the same go in one call."""
        groups: dict[Look, list[str]] = {}
        for lamp, look in looks.items():
            groups.setdefault(look if look.on else DARK, []).append(lamp)
        for look, lamps in groups.items():
            data: Json = {"transition": seconds, **(light_values(look) if look.on else {})}
            self.do(self.tars.automatic.async_switch(lamps, look.on, reason, data, urgent=urgent, by=by))

    def _run(
        self,
        moment: Moment,
        on: bool,
        cues: Sequence[Cue],
        phase: str | None,
        *,
        by: Context | None,
        reason: str,
        start: float,
        tried: bool = False,
    ) -> _Run:
        tracks: dict[str, _Track] = {}
        for cue in cues:
            if (track := tracks.get(cue.lamp)) is None:
                state = self.things.state(cue.lamp)
                was = state.state if state else None
                track = tracks[cue.lamp] = _Track([], {self.tars.automatic.mark(cue.lamp)}, was)
            track.cues.append(cue)
        key = f"{moment['id']}/{'on' if on else 'off'}/{ulid_now()}"
        length = length_of(cues)
        return _Run(
            key, moment["id"], moment["room"], on, reason, by, self.away, start, length, phase, tracks, tried=tried
        )

    def _elapsed(self, run: _Run) -> float:
        return (dt_util.utcnow().timestamp() - run.start) * 1000

    @callback
    def _tick(self, run: _Run) -> None:
        """Do what is due, then wait for what comes next."""
        self._check(run)
        if self._runs.get(run.key) is not run:
            return
        now = self._elapsed(run) + SLACK
        self._leave_out(run, now)
        if self._runs.get(run.key) is not run:
            self._changed()
            return
        begun: dict[str, Cue] = {}
        pieces: dict[str, float] = {}
        for lamp, track in run.tracks.items():
            index = track.next
            while index < len(track.cues) and track.cues[index].at <= now:
                index += 1
            if index > track.next:
                track.next, track.more = index, None
                begun[lamp] = track.cues[index - 1]
            elif track.more is not None and track.more <= now:
                cue = track.cues[track.next - 1]
                # whole pieces that were missed are not made up for
                pieces[lamp] = max(track.more, cue.at + (now - cue.at) // PIECE * PIECE)
        together = self._bridge(run, begun)
        orders = {lamp: self._first(run, lamp, cue) for lamp, cue in begun.items()}
        orders |= {lamp: self._piece(run, lamp, at) for lamp, at in pieces.items()}
        self._send(run, orders)
        for wave, scene, plain in together:
            self.do(self._play_together(run, wave, scene, plain))
        self._plan(run)

    @callback
    def _leave_out(self, run: _Run, now: float) -> None:
        """Nobody is there any more: what only whoever stays was to see does not happen."""
        waiting = {
            lamp: cues
            for lamp, track in run.tracks.items()
            if (cues := [cue for cue in track.cues[track.next :] if cue.stay and cue.at <= now])
        }
        if not waiting or run.tried or self._somebody(run.room):
            return
        self._missed.setdefault(run.moment, set()).update(waiting)
        for lamp, cues in waiting.items():
            track = run.tracks[lamp]
            track.cues = [cue for cue in track.cues if cue not in cues]
            if not track.cues:
                self._drop(run, lamp)

    @callback
    def _plan(self, run: _Run) -> None:
        if self._runs.get(run.key) is not run:
            return
        tracks = run.tracks.values()
        coming = [track.more for track in tracks if track.more is not None]
        coming += [track.cues[track.next].at for track in tracks if track.next < len(track.cues)]
        if not coming:
            if self._elapsed(run) + SLACK >= run.length:
                if not run.waiting:  # what is not answered yet may still need the run
                    self._end(run)
                    self._verify()
                    self._changed()
                    if run.phase != self.tars.day.phase:
                        self._turn()
                return
            coming = [run.length]
        when = dt_util.utc_from_timestamp(run.start + min(coming) / 1000)
        self.at(f"run {run.key}", when, partial(self._tick, run))

    def _first(self, run: _Run, lamp: str, cue: Cue) -> Order:
        """What a lamp is asked when a cue begins."""
        track = run.tracks[lamp]
        if cue.len > PIECE:
            track.before = self.look_of_lamp(lamp) or DARK
            return self._piece(run, lamp, cue.at)
        return _order(run, cue, cue.look, cue.len / 1000, last=track.next == len(track.cues))

    def _piece(self, run: _Run, lamp: str, at: float, until: float | None = None) -> Order:
        """The next part of a long fade, from `at` on."""
        track = run.tracks[lamp]
        cue = track.cues[track.next - 1]
        end = cue.at + cue.len
        to = min(until if until is not None else at + PIECE, end)
        final = to >= end
        track.more = None if final else to
        look = cue.look if final else value([cue], lamp, to, track.before or DARK)
        return _order(run, cue, look, max(0.0, to - at) / 1000, last=final and track.next == len(track.cues))

    # ------------------------------------------------------------------ switching

    @callback
    def _send(self, run: _Run, orders: Mapping[str, Order]) -> None:
        """Lamps that are asked the same go in one call."""
        groups: dict[str, tuple[Order, list[str]]] = {}
        for lamp, order in orders.items():
            groups.setdefault(repr(order), (order, []))[1].append(lamp)
        before = self._expect(run, orders)
        run.waiting += len(groups)  # all of them first: one may be answered before the next is sent
        for order, lamps in groups.values():
            self.do(self._switch(run, order, lamps, before))

    def _expect(self, run: _Run, lamps: Iterable[str]) -> dict[str, str]:
        """Note that these lamps are about to be switched. Returns what `mark` said before."""
        before = {lamp: self.tars.automatic.mark(lamp) for lamp in lamps}
        for lamp, mark in before.items():
            if track := run.tracks.get(lamp):
                track.marks = {mark, run.key}
        return before

    async def _switch(self, run: _Run, order: Order, lamps: list[str], before: Mapping[str, str]) -> None:
        done: list[str] = []
        try:
            done = await self.tars.automatic.async_switch(
                lamps,
                order.on,
                run.reason,
                order.data,
                urgent=run.by is not None,
                follow=order.follow,
                by=run.by,
                share=order.share,
                own=order.own,
                ticket=run.key,
            )
        finally:
            run.waiting -= 1
        self._sent(run, dict.fromkeys(lamps, order), done, before)
        self._plan(run)

    @callback
    def _sent(self, run: _Run, orders: Mapping[str, Order], done: Collection[str], before: Mapping[str, str]) -> None:
        if not self.running:
            return
        if self._runs.get(run.key) is run:
            for lamp in orders:
                if track := run.tracks.get(lamp):
                    if lamp in done:
                        track.marks, track.switched = {run.key}, True
                    else:
                        track.marks.add(before[lamp])
        if (stand := self._stands.get(run.moment)) and stand.key == run.key:
            mine = {lamp for lamp in done if lamp in run.tracks}
            stand.lamps |= mine
            stand.lit = stand.lit or any(orders[lamp].on for lamp in mine)
        self._watch()
        self._verify()
        self._changed()

    def _bridge(self, run: _Run, begun: dict[str, Cue]) -> list[tuple[Wave, dict[str, Order], dict[str, Order]]]:
        """Take out of `begun` what a Hue Bridge starts with one message. Each entry: the message, what it asks of its
        lamps, and what each of them is asked instead if it fails.
        """
        found: list[tuple[Wave, dict[str, Order], dict[str, Order]]] = []
        for wave in list(run.waves):
            if not any((cue := begun.get(told.lamp)) and cue.at == told.at for told in wave.cues):
                continue
            run.waves.remove(wave)
            # what is about to begin leaves with the same message
            mine: dict[str, Cue] = {}
            for told in wave.cues:
                track = run.tracks.get(told.lamp)
                cue = begun.get(told.lamp)
                if cue is None and track and track.next < len(track.cues):
                    cue = track.cues[track.next]
                if track is None or cue is None or cue.at != told.at:
                    break  # a lamp is not with us any more: the others go the normal way
                mine[told.lamp] = cue
            if len(mine) != len(wave.cues):
                continue
            start = min(cue.at for cue in wave.cues)
            scene: dict[str, Order] = {}
            plain: dict[str, Order] = {}
            for told in wave.cues:
                track, cue = run.tracks[told.lamp], mine[told.lamp]
                if begun.pop(told.lamp, None) is None:
                    track.next, track.more = track.next + 1, None
                last = track.next == len(track.cues)
                scene[told.lamp] = _order(run, told, told.look, (told.at - start + told.len) / 1000, last)
                plain[told.lamp] = _order(run, cue, cue.look, cue.len / 1000, last)
            found.append((wave, scene, plain))
        run.waiting += len(found)
        return found

    async def _play_together(
        self, run: _Run, wave: Wave, scene: Mapping[str, Order], plain: Mapping[str, Order]
    ) -> None:
        cues = {lamp: run.tracks[lamp].next for lamp in scene if lamp in run.tracks}
        before = self._expect(run, scene)
        done = False
        try:
            done = await self.tars.automatic.async_together(
                scene, run.reason, wave.play, urgent=run.by is not None, by=run.by, ticket=run.key
            )
        finally:
            run.waiting -= 1
        if not self.running:
            return
        if done:
            self._sent(run, scene, set(scene), before)
        elif self._runs.get(run.key) is run:
            # the normal way, at once, for those that are still with this cue
            self._send(
                run,
                {
                    lamp: order
                    for lamp, order in plain.items()
                    if (track := run.tracks.get(lamp)) and track.next == cues.get(lamp)
                },
            )
        self._plan(run)

    # ------------------------------------------------------------------ whose lamp is it?

    @callback
    def _lamp_changed(self, event: Event[Any]) -> None:
        if (lamp := self._entities.get(event.data[ATTR_ENTITY_ID])) is None:
            return
        old, new = event.data["old_state"], event.data["new_state"]
        if old is not None and new is not None and seen(old) != seen(new):
            automatic = self.tars.automatic
            # without anything of TARS to compare with, a lamp that only rounds anew has not been touched
            if (automatic.mark(lamp) or not alike(old, new)) and automatic.who(lamp, old, new) in ("hand", "other"):
                self._touched(lamp, dark=new.state == STATE_OFF)
        self._verify()

    @callback
    def _touched(self, lamp: str, dark: bool) -> None:
        """Somebody else has this lamp now. `dark`: they have switched it off."""
        ended: set[str] = set()
        for run in list(self._runs.values()):
            if lamp in run.tracks:
                ended.add(run.key)
                self._drop(run, lamp)
                # Whoever switches off all that has come on so far wants it dark. Nothing comes on minutes later.
                if dark and run.on and not any(track.switched for track in run.tracks.values()):
                    self._end(run)
        for moment, stand in list(self._stands.items()):
            if lamp in stand.lamps or stand.key in ended:
                del self._stands[moment]
        self._changed()

    @callback
    def _take(self, lamps: set[str]) -> None:
        """These lamps are wanted for something newer."""
        ended: set[str] = set()
        for run in list(self._runs.values()):
            for lamp in lamps & run.tracks.keys():
                ended.add(run.key)
                self._drop(run, lamp)
        for moment, stand in list(self._stands.items()):
            if stand.lamps & lamps or stand.key in ended:
                del self._stands[moment]

    @callback
    def leave(self, room: str) -> None:
        """Something else decides about this room now: no moment of it goes on."""
        for run in [run for run in self._runs.values() if run.room == room]:
            self._end(run)
        for moment in [moment for moment in self._stands if (found := self.moment(moment)) and found["room"] == room]:
            del self._stands[moment]
        self._changed()

    @callback
    def _drop(self, run: _Run, lamp: str) -> None:
        del run.tracks[lamp]
        if not run.tracks:
            self._end(run)

    @callback
    def _end(self, run: _Run) -> None:
        self._runs.pop(run.key, None)
        self.forget(f"run {run.key}")

    @callback
    def _check(self, run: _Run) -> bool:
        """Let go of lamps that something else of TARS has switched in the meantime, or that have been touched."""
        lost = [lamp for lamp, track in run.tracks.items() if self.tars.automatic.mark(lamp) not in track.marks]
        for lamp in lost:
            self._drop(run, lamp)
        if lost and (stand := self._stands.get(run.moment)) and stand.key == run.key:
            del self._stands[run.moment]
        return bool(lost)

    @callback
    def _verify(self) -> None:
        """Whether everything that runs or stands is still ours."""
        if not self.running:
            return
        changed = False
        for run in list(self._runs.values()):
            changed |= not run.resume and self._check(run)
        for moment, stand in list(self._stands.items()):
            states = [self.things.state(lamp) for lamp in stand.lamps]
            if any(self.tars.automatic.mark(lamp) != stand.key for lamp in stand.lamps):
                del self._stands[moment]
            elif any(state and state.state == STATE_ON for state in states):
                stand.lit = True
                continue
            elif stand.key not in self._runs and (not stand.lamps or (stand.lit and all(states))):
                del self._stands[moment]  # the last of them went off
            else:
                continue
            changed = True
        if changed:
            self._changed()

    @callback
    def _watch(self) -> None:
        lamps = {lamp for run in self._runs.values() for lamp in run.tracks}
        lamps.update(lamp for stand in self._stands.values() for lamp in stand.lamps)
        self._entities = {entity: lamp for lamp in lamps if (entity := self.things.entity(lamp))}

    @callback
    def _changed(self) -> None:
        if not self.running:
            return
        self._watch()
        self._keep()
        self.async_tell()

    # ------------------------------------------------------------------ after a restart

    @callback
    def _resume(self, run: _Run) -> None:
        for lamp, track in list(run.tracks.items()):
            state = self.things.state(lamp)
            # a lamp that was still to come must be as it was when the moment began
            touched = not track.switched and track.was and state and state.state != track.was
            if touched or self.tars.automatic.mark(lamp) not in track.marks:
                self._drop(run, lamp)
                if (stand := self._stands.get(run.moment)) and stand.key == run.key:
                    del self._stands[run.moment]
        if self._runs.get(run.key) is not run:
            return
        self._watch()
        now = self._elapsed(run)
        if now < run.length:
            self._catch_up(run, now)
            return
        # its time is over: only what should have gone off still does
        orders: dict[str, Order] = {}
        for lamp, track in run.tracks.items():
            track.next, track.more = len(track.cues), None
            if not track.cues[-1].look.on and (state := self.things.state(lamp)) and state.state == STATE_ON:
                orders[lamp] = Order(False, {"transition": SOFT})
        self._send(run, orders)
        self._plan(run)

    @callback
    def _catch_up(self, run: _Run, now: float) -> None:
        """Bring the lamps to where they would be by now, and go on from there."""
        orders: dict[str, Order] = {}
        self._leave_out(run, now + SLACK)
        for lamp, track in run.tracks.items():
            index = sum(1 for cue in track.cues if cue.at <= now + SLACK)
            if not index:
                continue
            cue = track.cues[index - 1]
            new = index > track.next
            owed = new or track.more is not None
            track.next, track.more = index, None
            if now < cue.at + cue.len:
                if new or track.before is None:
                    real = self.look_of_lamp(lamp) or DARK
                    track.before = value(track.cues[: index - 1], lamp, cue.at, real)
                until = cue.at + ((max(now, cue.at) - cue.at) // PIECE + 1) * PIECE
                orders[lamp] = self._piece(run, lamp, max(now, cue.at), until)
            elif owed:
                orders[lamp] = _order(run, cue, cue.look, SOFT, last=index == len(track.cues))
        self._send(run, orders)
        self._plan(run)

    @callback
    def _keep(self) -> None:
        kept: Json = {}
        runs = [_saved(run) for run in self._runs.values() if not run.tried and run.length > WORTH_KEEPING]
        if runs:
            kept["runs"] = runs
        if self._stands:
            kept["stands"] = {
                moment: {"key": stand.key, "lamps": sorted(stand.lamps), "lit": stand.lit}
                for moment, stand in self._stands.items()
            }
        if self._back:
            until, looks = self._back
            kept["back"] = {
                "until": until.isoformat(),
                "lamps": {lamp: packed(look) for lamp, look in looks.items()},
            }
        if kept != (self.memory.get(MEMORY) or {}):
            self.memory.async_set(MEMORY, kept)

    @callback
    def _load(self) -> None:
        saved = self.memory.get(MEMORY) or {}
        for each in saved.get("runs", ()):
            run = _loaded(each)
            self._runs[run.key] = run
        self._stands = {
            moment: _Stand(stand["key"], set(stand["lamps"]), stand["lit"])
            for moment, stand in saved.get("stands", {}).items()
        }
        if (back := saved.get("back")) and (until := dt_util.parse_datetime(back["until"])):
            if until > dt_util.utcnow():
                self._back = until, {lamp: unpacked(look) for lamp, look in back["lamps"].items()}
                self.at("back", until, self._forget_back)
        self._watch()

    # ------------------------------------------------------------------ trying it out, for the editor

    @callback
    def try_out(
        self,
        moment: Moment,
        on: bool,
        start_ms: float,
        by: Context,
        phase: str | None = None,
    ) -> bool:
        """Play what is in the editor, saved or not, from `start_ms` on. `phase`: as it looks at that time of the day
        instead of now. Nothing that is tried stays: it goes on with no light of the day, and it can be taken back.
        """
        if not self.active or (settings := self.store.settings) is None:
            return False
        light = self.light() if phase is None else Glow(**settings["house"]["curve"][phase])
        phase = phase or self.tars.day.phase
        if light is None or not (cues := resolve(moment, on, phase, light, self._usable(moment))):
            return False
        lamps = {cue.lamp for cue in cues}
        self._remember_back(lamps)
        for run in [run for run in self._runs.values() if run.tried]:
            self._end(run)
        self._take(lamps)
        start = dt_util.utcnow().timestamp() - start_ms / 1000
        run = self._run(moment, on, cues, phase, by=by, reason=REASON, start=start, tried=True)
        self._runs[run.key] = run
        self._watch()
        if start_ms > 0:
            self._catch_up(run, start_ms)
        else:
            self._tick(run)
        self._changed()
        return True

    @callback
    def back(self, by: Context | None = None) -> bool:
        """The lamps as they were before the first try."""
        if not self.active or self._back is None or self._back[0] <= dt_util.utcnow():
            return False
        looks = self._back[1]
        self._forget_back()
        for run in [run for run in self._runs.values() if run.tried]:
            self._end(run)
        self._take(set(looks))
        self._ask(looks, REASON, SOFT, by=by, urgent=True)
        self._changed()
        return True

    def look(self, lamps: Collection[str]) -> dict[str, dict[str, Any]]:
        """How these lamps look right now, as goals of a moment. Lamps nobody can see are left out."""
        found: dict[str, dict[str, Any]] = {}
        for lamp in lamps:
            device = self.things.device(lamp)
            if not device or not device["lamp"] or (look := self.look_of_lamp(lamp)) is None:
                continue
            if not look.on:
                found[lamp] = {"off": True}
                continue
            goal: dict[str, Any] = {"bri": min(100, max(1, int((look.level or 0) + 0.5)))}
            if look.rgb:
                goal["rgb"] = list(look.rgb)
            elif look.kelvin:
                goal["kelvin"] = min(12000, max(1000, look.kelvin))
            found[lamp] = goal
        return found

    @callback
    def _remember_back(self, lamps: Iterable[str]) -> None:
        now = dt_util.utcnow()
        if self._back is None or self._back[0] <= now:
            self._back = now + timedelta(seconds=BACK_LASTS), {}
            self.at("back", self._back[0], self._forget_back)
        looks = self._back[1]
        for lamp in lamps:
            if lamp not in looks and (look := self.look_of_lamp(lamp, effects=True)):
                looks[lamp] = look

    @callback
    def _forget_back(self) -> None:
        if self._back is None:
            return
        self._back = None
        self.forget("back")
        self._keep()

    # ------------------------------------------------------------------ how things are

    def light(self) -> Glow | None:
        """The light of the day. While nobody is at home there is none, and a person who asks gets the normal one."""
        if light := self.tars.day.light:
            return light
        if (settings := self.store.settings) is None:
            return None
        now = dt_util.utcnow()
        moment = self.tars.day.moment(now)
        return light_of(settings["house"]["curve"], moment, now.timestamp(), "normal")

    def look_of_lamp(self, lamp: str, *, effects: bool = False) -> Look | None:
        """How a lamp looks, or None if nobody can know. `effects`: as what it shows by itself, such as a candle, and
        not only as the colour it has at this moment."""
        if (state := self.things.state(lamp)) is None:
            return None
        if state.state != STATE_ON:
            return DARK
        attributes = state.attributes
        level = attributes.get("brightness")
        level = 100 if level is None else round(level / 2.55, 2)
        if effects and (effect := attributes.get("effect")) and effect.lower() not in ("off", "none"):
            return Look(True, level, effect=effect)
        if attributes.get("color_mode") in COLOURS:
            rgb = attributes.get("rgb_color")
            if not rgb and (colour := attributes.get("hs_color")):
                rgb = color_hs_to_RGB(*colour)
            if rgb:
                return Look(True, level, rgb=(rgb[0], rgb[1], rgb[2]))
        return Look(True, level, attributes.get("color_temp_kelvin"))


def _starts(cues: Sequence[Cue], *, lit: bool) -> dict[str, float]:
    """When each lamp first goes on, or first goes out."""
    return {cue.lamp: cue.at for cue in reversed(cues) if cue.look.on == lit}


def light_values(look: Look) -> dict[str, Any]:
    values: dict[str, Any] = {}
    if look.level is not None:
        values["brightness_pct"] = min(100, max(1, int(look.level + 0.5)))
    if look.effect:
        values["effect"] = look.effect
    elif look.rgb:
        values["rgb_color"] = list(look.rgb)
    elif look.kelvin:
        values["color_temp_kelvin"] = look.kelvin
    return values


def _order(run: _Run, cue: Cue, look: Look, seconds: float, last: bool) -> Order:
    """What layer 4 is asked for: `look` on the way to what `cue` asks, within these seconds."""
    data: dict[str, Any] = {"transition": seconds}
    if not look.on:
        return Order(False, data)
    values = light_values(look)
    if not (cue.look.on and cue.look.coloured):  # going out, a lamp keeps its colour
        values.pop("rgb_color", None)
        values.pop("color_temp_kelvin", None)
    # only at the end of its way a lamp begins to go with the day
    follow = last and not run.tried and cue.share is not None and cue.look.on
    share = cue.share if follow and cue.share is not None else 100
    return Order(True, data | values, follow, share, follow and cue.own)


def _saved(run: _Run) -> Json:
    return {
        "key": run.key,
        "moment": run.moment,
        "room": run.room,
        "on": run.on,
        "reason": run.reason,
        "by": [run.by.user_id, run.by.id] if run.by else None,
        "away": run.away,
        "start": run.start,
        "length": run.length,
        "phase": run.phase,
        "tracks": {
            lamp: {
                "cues": [[cue.at, cue.len, packed(cue.look), cue.share, cue.own, cue.stay] for cue in track.cues],
                "marks": sorted(track.marks),
                "was": track.was,
                "next": track.next,
                "more": track.more,
                "before": packed(track.before) if track.before else None,
                "switched": track.switched,
            }
            for lamp, track in run.tracks.items()
        },
    }


def _loaded(saved: Mapping[str, Any]) -> _Run:
    tracks = {
        lamp: _Track(
            # without `stay` until version 1.2
            [Cue(lamp, at, len_, unpacked(look), *how) for at, len_, look, *how in track["cues"]],
            set(track["marks"]),
            track["was"],
            track["next"],
            track["more"],
            unpacked(track["before"]) if track["before"] else None,
            track["switched"],
        )
        for lamp, track in saved["tracks"].items()
    }
    by = Context(user_id=saved["by"][0], id=saved["by"][1]) if saved["by"] else None
    return _Run(
        saved["key"],
        saved["moment"],
        saved["room"],
        saved["on"],
        saved["reason"],
        by,
        saved["away"],
        saved["start"],
        saved["length"],
        saved["phase"],
        tracks,
        resume=True,
    )
