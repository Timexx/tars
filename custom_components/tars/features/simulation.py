"""Looks lived in: light at believable times while everybody is away, see docs/features.md.

What happens when is worked out in evening_plan.py. Here it is only followed: at every change of the plan exactly the
lamps that change are switched, so that nothing fights with a neighbour in between.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple, cast

from homeassistant.const import EVENT_STATE_CHANGED, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, callback
from homeassistant.util import dt as dt_util

from ..layers.day import effective_day, light_of, moment_at, wall_time
from . import Feature
from .evening_plan import Block, Room, Times, kind_of, plan

if TYPE_CHECKING:
    from .evening import Evening
    from .leaving import Leaving

MEMORY: Final = "simulation"
REASON: Final = "simulation"
FADE: Final = 2
# seconds after which TARS looks whether the lamps have understood
CHECK: Final = 15.0
# a lamp that has just come back often is not ready yet
SETTLE: Final = 1.0

type Plan = dict[str, list[Block]]
# the chosen lamps that are there, each with its room
type Lamps = tuple[tuple[str, str], ...]


class Followed(NamedTuple):
    """What the lamps were brought to last."""

    day: date
    plan: Plan
    chosen: set[str]


class Simulation(Feature):
    key = "simulation"

    def begin(self) -> None:
        self._plan: Plan = {}
        # what the plan was made from: it is only worked out anew when one of these changes
        self._made: tuple[Any, ...] | None = None
        self._followed: Followed | None = None
        # the lamps the plan has on right now
        self._lit: set[str] = set()
        # entity -> lamp, while the plan is followed
        self._entities: dict[str, str] = {}
        # lamps that could not be reached when they should have gone on
        self._missed: set[str] = set()
        self._checks = 0

        @callback
        def concerns(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self._entities

        self.stops += [
            cast("Leaving", self.tars.features["leaving"]).async_listen(self.async_review),
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._came_back, event_filter=concerns),
        ]

    # ------------------------------------------------------------------ what others ask

    def wanted(self) -> set[str]:
        """The lamps that should be on now. Empty unless everybody is gone and this is switched on."""
        return _lit_at(self._tonight(), dt_util.utcnow().timestamp()) if self._showing else set()

    def span(self) -> tuple[datetime, datetime] | None:
        """The first and the last moment with light in the plan from this noon to the next."""
        if not self.active or not (blocks := [block for found in self._tonight().values() for block in found]):
            return None
        return (
            dt_util.utc_from_timestamp(min(block.start for block in blocks)),
            dt_util.utc_from_timestamp(max(block.end for block in blocks)),
        )

    def entities(self) -> list[str]:
        """What is behind the plan: the chosen lamps."""
        return [entity for lamp, _ in self._usable() if (entity := self.things.entity(lamp))] if self.active else []

    @property
    def _showing(self) -> bool:
        return self.active and cast("Leaving", self.tars.features["leaving"]).gone

    # ------------------------------------------------------------------ the plan

    def _usable(self) -> Lamps:
        kept = self.tars.automatic.kept
        return tuple(
            (lamp, device["room"])
            for lamp in sorted(set(self.options["lamps"]))
            if lamp not in kept and (device := self.things.device(lamp)) and device["lamp"]
        )

    def _tonight(self) -> Plan:
        """The plan from the last noon on."""
        now = dt_util.now()
        day = now.date() if now.hour >= 12 else now.date() - timedelta(days=1)
        config = self.hass.config
        made = (
            day,
            self.store.revision,
            self.tars.mode.is_on("holiday"),
            self._usable(),
            (config.time_zone, config.latitude, config.longitude, config.elevation),
        )
        if made != self._made:
            self._made, self._plan = made, self._work_out(day, made[3])
        return self._plan

    def _work_out(self, day: date, lamps: Lamps) -> Plan:
        settings = self.store.settings
        assert settings
        by_room: dict[str, list[str]] = {}
        for lamp, room in lamps:
            by_room.setdefault(room, []).append(lamp)
        rooms = {
            room: Room(kind_of(found["icon"]), tuple(there))
            for room, there in by_room.items()
            if (found := self.things.room(room))
        }

        holiday = self.tars.mode.is_on("holiday")
        today, tomorrow = (effective_day(settings, holiday, each) for each in (day, day + timedelta(days=1)))

        def morning(phase: str) -> float | None:
            return None if phase in tomorrow.skip else wall_time(tomorrow.date, tomorrow.plan[phase])

        noon = wall_time(day, 12 * 60)
        sunset, sunrise = self.things.sunset(day), self.things.sunrise(tomorrow.date)
        times = Times(
            noon,
            wall_time(day, today.plan["night"]),
            morning("waking"),
            morning("active"),
            self.things.sun(dt_util.utc_from_timestamp(noon)),
        )
        return plan(
            day,
            self._secret(),
            rooms,
            sunset.timestamp() if sunset else None,
            sunrise.timestamp() if sunrise else None,
            times,
        )

    def _secret(self) -> str:
        """Made up once. With the code public, only this keeps others from working out the evenings of this home."""
        if not (saved := self.memory.get(MEMORY)):
            saved = {"secret": secrets.token_hex(16)}
            self.memory.async_set(MEMORY, saved)
        return saved["secret"]

    # ------------------------------------------------------------------ following it

    def async_review(self) -> None:
        if not self._showing:
            self._let_go()
            return
        tonight = self._tonight()
        assert self._made
        day, lamps = self._made[0], self._made[3]
        chosen = {lamp for lamp, _ in lamps}
        now = dt_util.utcnow().timestamp()
        wanted = _lit_at(tonight, now)

        before, followed = self._lit, self._followed
        self._lit, self._followed = wanted, Followed(day, tonight, chosen)
        self._entities = {entity: lamp for lamp, _ in lamps if (entity := self.things.entity(lamp))}
        # just gone, just started, or the settings have made another plan of this evening
        if followed is None or (followed.day == day and (followed.plan, followed.chosen) != (tonight, chosen)):
            self._bring(wanted, chosen, before)
        else:
            self._switch(sorted(wanted - before), True)
            self._switch(sorted(before - wanted), False)

        edges = [edge for blocks in tonight.values() for block in blocks for edge in (block.start, block.end)]
        next_noon = wall_time(day + timedelta(days=1), 12 * 60)
        self.at(
            "next",
            dt_util.utc_from_timestamp(min([next_noon, *(edge for edge in edges if edge > now)])),
            self.async_review,
        )
        if followed is None or followed.plan != tonight:
            self.async_tell()

    @callback
    def _bring(self, wanted: set[str], chosen: set[str], before: set[str]) -> None:
        """Every chosen lamp to what the plan says now."""
        automatic = self.tars.automatic
        self._switch(sorted(lamp for lamp in wanted if not automatic.is_on_for(lamp, REASON)), True)
        off = [
            lamp
            for lamp in sorted(chosen - wanted)
            if (state := self.things.state(lamp))
            and state.state == STATE_ON
            # leaving may have asked for it a moment ago
            and (automatic.why(lamp) or {}).get("on", True)
        ]
        # and what the plan had on, but is not one of its lamps any more
        off += sorted(lamp for lamp in before - chosen if automatic.is_on_for(lamp, REASON))
        self._switch(off, False)

    @callback
    def _let_go(self) -> None:
        """`away` is over, or this is switched off: what is on because of the plan goes off."""
        self.forget("next")
        automatic = self.tars.automatic
        followed, self._followed = self._followed, None
        self._lit, self._entities, self._missed = set(), {}, set()
        evening = cast("Evening", self.tars.features["evening"]).wanted()
        lamps = [lamp for lamp in self.things.lamps() if automatic.is_on_for(lamp, REASON) and lamp not in evening]
        self._switch(lamps, False)
        if followed:
            self.async_tell()

    # ------------------------------------------------------------------ the lamps

    @callback
    def _switch(self, lamps: list[str], on: bool) -> None:
        """Switch, and look once afterwards."""
        if not lamps:
            return
        asked = dt_util.utcnow()
        self.do(self._send(lamps, on))
        self._checks += 1
        self.after(f"check {self._checks}", CHECK, partial(self._check, lamps, on, asked))

    async def _send(self, lamps: list[str], on: bool) -> None:
        data: dict[str, Any] = {"transition": FADE}
        if on:
            data |= self._light()
        done = await self.tars.automatic.async_switch(lamps, on, REASON, data)
        self._missed.difference_update(lamps)
        if on:
            self._missed.update(set(lamps) - set(done))

    def _light(self) -> dict[str, int]:
        """The light of the day as if somebody were at home. While away the day itself has none."""
        settings = self.store.settings
        assert settings
        now = dt_util.utcnow()
        moment = moment_at(settings, self.tars.mode.is_on("holiday"), now)
        light = light_of(settings["house"]["curve"], moment, now.timestamp(), "normal")
        assert light
        return {"brightness_pct": light.level, "color_temp_kelvin": light.kelvin}

    @callback
    def _check(self, lamps: list[str], on: bool, asked: datetime) -> None:
        """Ask once more what has not arrived. Not what somebody has touched since."""
        again = []
        for lamp in lamps:
            why = self.tars.automatic.why(lamp)
            if (
                (lamp in self._lit) == on
                and (state := self.things.state(lamp))
                and (state.state == STATE_ON) != on
                and state.last_changed <= asked
                # another part of TARS has taken it over
                and (why is None or why["reason"] == REASON)
            ):
                again.append(lamp)
        if again:
            self.do(self._send(again, on))

    @callback
    def _came_back(self, event: Event[Any]) -> None:
        """A lamp that could not be reached when it was its turn."""
        lamp = self._entities.get(event.data["entity_id"])
        old, new = event.data["old_state"], event.data["new_state"]
        gone = (None, STATE_UNAVAILABLE, STATE_UNKNOWN)
        if lamp in self._missed and new and new.state not in gone and (old is None or old.state in gone):
            # not from within this very change: layer 4 would hear it too and take it for somebody else
            self.after(f"back {lamp}", SETTLE, partial(self._catch_up, lamp))

    @callback
    def _catch_up(self, lamp: str) -> None:
        if lamp in self._missed and lamp in self._lit:
            self._switch([lamp], True)


def _lit_at(tonight: Plan, at: float) -> set[str]:
    return {
        lamp for blocks in tonight.values() for block in blocks if block.start <= at < block.end for lamp in block.lamps
    }
