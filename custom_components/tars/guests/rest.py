"""Night rest for the rooms next door, those without a door to the guest room: dark, and only a night light."""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import State, callback
from homeassistant.util import dt as dt_util

from .light import DIM, REST_LEVEL, Lamp, course, in_night, next_time, night_light, rest_ends
from .room import REASON

if TYPE_CHECKING:
    from ..features.guests import Guests

type Json = dict[str, Any]

# how long it has to be quiet next door: after their light went off, and after their time to switch off
QUIET: Final = {"light": timedelta(minutes=2), "time": timedelta(minutes=10)}
# so long after the time to switch off TARS waits for it to get quiet
PATIENCE: Final = timedelta(minutes=90)


def _at(moment: str) -> datetime:
    return dt_util.as_local(datetime.fromisoformat(moment))


class Rest:
    def __init__(self, house: Guests) -> None:
        self.house = house

    def open_rooms(self, room: str) -> list[str]:
        """The rooms that are one space with this one. Never the room of another guest."""
        if (settings := self.house.store.settings) is None:
            return []
        known = {each["id"] for each in settings["rooms"]}
        return [
            other
            for other in settings["options"]["guests"]["open"].get(room, [])
            if other in known and other != room and self.house.access.visit_in(other) is None
        ]

    def resting(self, room: str | None) -> bool:
        return any(
            stay["rest"]["on"] and room in self.open_rooms(stay["room"])
            for visit, stay in self.house.data["stays"].items()
            if self.house.live(visit)
        )

    def view(self, visit: str) -> str | None:
        """None: there are no rooms next door."""
        stay = self.house.stay(visit)
        if not self.open_rooms(stay["room"]):
            return None
        return "on" if stay["rest"]["on"] else "waits" if stay["rest"]["wait"] else "off"

    @callback
    def plan(self, visit: str) -> None:
        rest = self.house.stay(visit)["rest"]
        if rest["on"]:
            self.house.at(f"rest {visit}", _at(rest["until"]), partial(self.end, visit))
            for room in self.open_rooms(self.house.stay(visit)["room"]):
                self._night_off(room)
        elif rest["wait"]:
            self.check(visit)

    @callback
    def cancel(self, visit: str) -> None:
        self.house.forget(f"rest {visit}")

    # ------------------------------------------------------------------ when it begins

    @callback
    def dark(self, visit: str) -> None:
        """The guest's light has gone off."""
        self._wait(visit, "light")

    @callback
    def off_time(self, visit: str) -> None:
        """Their time to switch off has come."""
        self._wait(visit, "time")

    @callback
    def _wait(self, visit: str, what: str) -> None:
        stay = self.house.stay(visit)
        rest, now = stay["rest"], dt_util.now()
        held = rest["held"] and now < _at(rest["held"])
        if rest["on"] or held or not in_night(now) or not self.open_rooms(stay["room"]):
            return
        # the time to switch off keeps its patience, also when the light goes off with it
        if rest["wait"] == "time":
            return
        rest |= {"wait": what, "since": now.isoformat(), "limit": (now + PATIENCE).isoformat()}
        self.check(visit)

    @callback
    def check(self, visit: str) -> None:
        """Whether it has been quiet long enough next door."""
        stay = self.house.stay(visit)
        rest, now = stay["rest"], dt_util.now()
        if not rest["wait"] or not self.house.live(visit):
            return
        over = rest["wait"] == "time" and now >= _at(rest["limit"])
        lit_again = rest["wait"] == "light" and self.house.lights.level(stay["room"]) > DIM
        if over or lit_again or not in_night(now):
            rest["wait"] = None
            self.house.forget(f"rest {visit}")
            self.house.changed()
            return
        states = [
            state
            for entity in self.house.lights.sensors(self.open_rooms(stay["room"]))
            if (state := self.house.hass.states.get(entity)) and state.state in (STATE_ON, STATE_OFF)
        ]
        look: list[datetime] = [_at(rest["limit"])] if rest["wait"] == "time" else []
        # without a sensor that answers nobody can know that nobody is there, so it never begins by itself
        if states and not any(state.state == STATE_ON for state in states):
            quiet = max(state.last_changed for state in states) + QUIET[rest["wait"]]
            if now >= quiet:
                self.begin(visit)
                return
            look.append(quiet)
        if look:
            self.house.at(f"rest {visit}", min(look), partial(self.check, visit))

    @callback
    def begin(self, visit: str) -> None:
        stay = self.house.stay(visit)
        rest, wake, now = stay["rest"], stay["wake"], dt_util.now()
        rooms = self.open_rooms(stay["room"])
        if rest["on"] or not rooms or not in_night(now):
            return
        alarm = course(_at(wake["due"]), wake["kind"]).first if wake["on"] and wake["due"] else None
        rest |= {"on": now.isoformat(), "wait": None, "until": rest_ends(now, alarm).isoformat()}
        self.house.at(f"rest {visit}", _at(rest["until"]), partial(self.end, visit))
        hold, lights = self.house.tars.hold, self.house.lights
        # a room somebody asked to be left alone is left alone, one that is only held by hand goes dark
        lamps = [lamp for room in rooms if not hold.is_held(room) or hold.is_by_hand(room) for lamp in lights.lit(room)]
        self.house.do(lights.async_off(lamps, 3, person=False))
        self.house.rooms_changed()
        self.house.changed()

    # ------------------------------------------------------------------ when it ends

    @callback
    def end(self, visit: str) -> None:
        rest = self.house.stay(visit)["rest"]
        if not rest["on"] and not rest["wait"]:
            return
        rest |= {"on": None, "wait": None, "until": None}
        self.house.forget(f"rest {visit}")
        self.house.rooms_changed()
        self.house.changed()

    @callback
    def stop(self, visit: str) -> None:
        """A host ends it: not again this night."""
        self.end(visit)
        self.house.stay(visit)["rest"]["held"] = next_time("06:00", dt_util.now()).isoformat()

    # ------------------------------------------------------------------ somebody walks through

    @callback
    def sensor(self, visit: str, room: str, state: State) -> None:
        stay = self.house.stay(visit)
        if stay["rest"]["wait"]:
            self.check(visit)
        if not stay["rest"]["on"] or room not in self.open_rooms(stay["room"]):
            return
        hold, lights = self.house.tars.hold, self.house.lights
        if state.state == STATE_ON:
            if not lights.lit(room) and (not hold.is_held(room) or hold.is_by_hand(room)):
                lamps = lights.reachable(room)
                self.house.do(self._async_night_light(room, lamps))
        else:
            self._night_off(room)

    async def _async_night_light(self, room: str, lamps: list[Lamp]) -> None:
        await self.house.lights.async_shine(lamps, night_light(lamps), 1, person=False)
        self._night_off(room)

    @callback
    def _night_off(self, room: str) -> None:
        """The night light goes off once the room has been empty for a while, also when the rest is over by then."""
        if (settings := self.house.store.settings) is None:
            return
        lights, now = self.house.lights, dt_util.utcnow()
        # only what is still the night light: not what somebody made brighter
        lamps = [
            lamp
            for lamp in lights.lit(room)
            if self.house.tars.automatic.is_on_for(lamp, REASON)
            and (self.house.tars.automatic.asked(lamp) or {}).get("brightness_pct", 0) <= REST_LEVEL
        ]
        if not lamps:
            self.house.forget(f"night {room}")
            return
        states = [state for entity in lights.sensors([room]) if (state := self.house.hass.states.get(entity))]
        since = [now if state.state == STATE_ON else state.last_changed for state in states]
        due = max(since, default=now) + timedelta(minutes=settings["options"]["motion"]["minutes"])
        if now < due:
            self.house.at(f"night {room}", due, partial(self._night_off, room))
        else:
            self.house.do(lights.async_off(lamps, 3, person=False))
