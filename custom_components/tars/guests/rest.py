"""Night rest for the rooms next door, those without a door to the guest room: dark, and only a night light.

Whoever switches a night light on has to put it out again. That is a matter of the room, saved under `night`: it
outlasts the rest, the visit and a restart, and ends when the lamp is off or somebody else has made it theirs.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import Event, State, callback
from homeassistant.util import dt as dt_util

from ..layers.automatic import NOTHING, lamp_entity
from .light import DIM, REST_LEVEL, course, in_night, next_time, night_light, rest_ends
from .room import REASON

if TYPE_CHECKING:
    from ..features.guests import Guests

type Json = dict[str, Any]

# how long it has to be quiet next door: after their light went off, and after their time to switch off
QUIET: Final = {"light": timedelta(minutes=2), "time": timedelta(minutes=10)}
# so long after the time to switch off TARS waits for it to get quiet
PATIENCE: Final = timedelta(minutes=90)
# how often a night light that should be out and is not gets looked at again
RETRY: Final = timedelta(minutes=1)
# a lamp that has power again first says how it was, and only then how it is
SETTLES: Final = timedelta(seconds=30)


def _at(moment: str) -> datetime:
    return dt_util.as_local(datetime.fromisoformat(moment))


class Rest:
    def __init__(self, house: Guests) -> None:
        self.house = house
        # lamps and sensors of the rooms whose night light is still to be put out
        self.watched: set[str] = set()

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
        if state.state != STATE_ON or not stay["rest"]["on"] or room not in self.open_rooms(stay["room"]):
            return
        hold, lights = self.house.tars.hold, self.house.lights
        if lights.lit(room) or (hold.is_held(room) and not hold.is_by_hand(room)):
            return
        lamps = lights.reachable(room)
        if shines := night_light(lamps):
            # before the call: whatever happens during it, the night light is not forgotten
            self._take_on(room, list(shines))
            self.house.do(lights.async_shine(lamps, shines, 1, person=False))

    # ------------------------------------------------------------------ and the night light goes off again

    @callback
    def _take_on(self, room: str, lamps: list[str]) -> None:
        nights = self.house.data["night"]
        night = nights.get(room, {"lamps": [], "sent": {}})
        nights[room] = {
            # one that could not be reached so far is still to be put out as well
            "lamps": list(dict.fromkeys([*night["lamps"], *lamps])),
            "since": dt_util.utcnow().isoformat(),
            # these go on anew
            "sent": {lamp: level for lamp, level in night["sent"].items() if lamp not in lamps},
        }
        self.watch()
        self.house.changed()
        self.night_off(room)

    @callback
    def review(self) -> None:
        """Every night light that is still to be put out, after a start too and also when guest access is off."""
        for room in list(self.house.data["night"]):
            self.night_off(room)
        self.watch()

    @callback
    def watch(self) -> None:
        self.watched = {
            entity
            for room, night in self.house.data["night"].items()
            for entity in (*(self._entity(room, lamp) for lamp in night["lamps"]), *self.house.lights.sensors([room]))
            if entity
        }

    @callback
    def night_changed(self, event: Event[Any]) -> None:
        """One of these lamps or sensors: it came back, went out, or somebody came or went."""
        entity, old, new = event.data["entity_id"], event.data["old_state"], event.data["new_state"]
        if old is not None and new is not None and old.state == new.state:
            return
        out = old is not None and new is not None and (old.state, new.state) == (STATE_ON, STATE_OFF)
        for room, night in list(self.house.data["night"].items()):
            # a lamp that goes out is done with: whoever switches it on again has chosen that
            if out:
                self._still_owed(room, [lamp for lamp in night["lamps"] if self._entity(room, lamp) != entity])
            # a moment later: by then layer 4 has heard of this too and knows whether a lamp is still ours. One that
            # had no power and comes back with a light of its own is no night light any more, and stays on.
            back = new is not None and new.state == STATE_ON and (old is None or old.state in NOTHING)
            if room in self.house.data["night"]:
                look = dt_util.utcnow() + (SETTLES if back else timedelta())
                self.house.at(f"night {room}", look, partial(self.night_off, room))

    @callback
    def night_off(self, room: str) -> None:
        """Once the room has been empty for a while, its night light goes out. Until it has, this comes again."""
        nights, settings = self.house.data["night"], self.house.store.settings
        if (night := nights.get(room)) is None or settings is None:
            return
        now = dt_util.utcnow()
        states = [
            state
            for entity in self.house.lights.sensors([room])
            if (state := self.house.hass.states.get(entity)) and state.state in (STATE_ON, STATE_OFF)
        ]
        # without a sensor that answers it counts from when the light went on, or it would never go off
        since = [now if state.state == STATE_ON else state.last_changed for state in states]
        since.append(datetime.fromisoformat(night["since"]))
        due = max(since) + timedelta(minutes=settings["options"]["motion"]["minutes"])
        left: list[str] = []
        out: list[str] = []
        before = dict(night["sent"])
        for lamp in night["lamps"]:
            if (entity := self._entity(room, lamp)) is None:
                continue
            if now >= due:
                # one that can't be reached stays on the list
                state = self.house.hass.states.get(entity)
                if state and state.state == STATE_OFF:
                    continue
                if state and state.state == STATE_ON:
                    level = state.attributes.get("brightness")
                    if not self._still_night_light(lamp, level, night["sent"]):
                        continue
                    out.append(lamp)
                    night["sent"][lamp] = level
            left.append(lamp)
        if night["sent"] != before:
            self.house.changed()
        self._still_owed(room, left)
        if left:
            self.house.at(f"night {room}", due if now < due else now + RETRY, partial(self.night_off, room))
        if out:
            # layer 4 keeps away from a room that belongs to a guest by now
            self.house.do(self.house.lights.async_off(out, 3, person=False))

    @callback
    def _still_owed(self, room: str, lamps: list[str]) -> None:
        """What is left to put out in this room. Nothing: the duty has ended."""
        night = self.house.data["night"][room]
        if lamps == night["lamps"]:
            return
        night["lamps"] = lamps
        if not lamps:
            del self.house.data["night"][room]
            self.house.forget(f"night {room}")
        self.watch()
        self.house.changed()

    def _entity(self, room: str, lamp: str) -> str | None:
        """None: the room or the lamp has been taken out of TARS."""
        if (settings := self.house.store.settings) is None:
            return None
        known = {each["id"] for each in settings["rooms"]}
        placed = settings["devices"].get(lamp)
        if room not in known or placed is None or placed.get("hidden") or placed.get("room") not in known:
            return None
        return lamp_entity(self.house.hass, settings, lamp)

    def _still_night_light(self, lamp: str, level: int | None, sent: Json) -> bool:
        """Nobody has made it brighter or used it by hand, and it is not light that somebody asked TARS for.
        `sent`: how bright each lamp was that has been asked to go out and has not been out since.
        """
        automatic = self.house.tars.automatic
        if automatic.by_person(lamp):
            return False
        if (why := automatic.why(lamp)) is None:
            # gone just as it was asked to go out, it comes back as it was: layer 4 expects it dark and forgets it
            return lamp in sent and sent[lamp] == level
        # asked to be off and still on: putting it out has not arrived
        return why["reason"] == REASON and (
            not why["on"] or (automatic.asked(lamp) or {}).get("brightness_pct", 0) <= REST_LEVEL
        )
