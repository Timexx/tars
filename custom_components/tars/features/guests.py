"""Secure guest access, what happens inside the home: the rooms during a visit, see docs/guests.md.

It is the house behind the door (guests/door.py). guests/stay.py has what happens by itself in a room, guests/rest.py
the night rest next door, guests/hosts.py what those who live here may ask.
"""

from __future__ import annotations

import copy
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from functools import partial
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, EVENT_STATE_CHANGED, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import Context, Event, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from ..const import DOMAIN
from ..guests.access import Access, Brake, Grant, Refused, nothing
from ..guests.light import DIM, Shine, percent, scene
from ..guests.rest import Rest
from ..guests.room import REASON, Rooms
from ..guests.stay import Stays, new
from ..layers.automatic import nowhere
from ..names import name as named
from . import Feature, Json

if TYPE_CHECKING:
    from ..runtime import Tars

STORE: Final = f"{DOMAIN}.guests"
# the running feature, for the commands of those who live here
GUESTS: HassKey[Guests] = HassKey(f"{DOMAIN}_guests")
# whether the files of the page for guests are there, see __init__.py
PAGE: HassKey[bool] = HassKey(f"{DOMAIN}_guest_page")
# something a host may see is different
SIGNAL: Final = f"{DOMAIN}_guests_changed"
# the key in the options of the integration
PASSWORD: Final = "wifi_password"
# seconds between two looks for an address, while there is none: the cloud may connect later
LOOK_AGAIN: Final = 60
HELPING: Final = timedelta(minutes=5)
# how often a guest can call for help
ASKS_EVERY: Final = timedelta(minutes=2)
# seconds
FADE: Final = 1


class Guests(Feature):
    """It switches for guests only, so it has no rooms of its own in the sense of `rooms()`."""

    key = "guests"

    def __init__(self, tars: Tars) -> None:
        super().__init__(tars)
        self._store: Store[Json] = Store(self.hass, 1, STORE, private=True, atomic_writes=True)
        # what is saved: people, visits and tickets of guests/access.py, what is set in each room, the mode, and by
        # room the night lights that are still to be put out, see guests/rest.py
        self.data: Json = nothing() | {"stays": {}, "mode": {"had": False, "ours": False}, "night": {}}
        self.access = Access(self.data, dt_util.now, self._guest_rooms, self._shared_rooms)
        self.tries = Brake(10, 600, 900, time.monotonic)
        self.pace = Brake(80, 20, 20, time.monotonic)
        self.lights = Rooms(tars)
        self.stays = Stays(self)
        self.rest = Rest(self)
        # visit -> until when somebody helps. Not saved: after a restart nobody has the view open.
        self._helping: dict[str, datetime] = {}
        self._watched: set[str] = set()
        self._taken: frozenset[tuple[str, str]] = frozenset()
        self._address: str | None = None
        self._looked: float | None = None
        self._unsaved = False

    async def async_start(self) -> None:
        if saved := await self._store.async_load():
            self.data.update(saved)
        # before anything can switch a lamp
        self.tars.automatic.guest_room = self._theirs
        self.tars.automatic.resting = self.rest.resting
        self.hass.data[GUESTS] = self
        await super().async_start()

    async def async_stop(self) -> None:
        await super().async_stop()
        self.tars.automatic.guest_room = self.tars.automatic.resting = nowhere
        self.hass.data.pop(GUESTS, None)
        if self._unsaved:
            await self._store.async_save(copy.deepcopy(self.data))

    @callback
    def begin(self) -> None:
        @callback
        def watched(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self._watched

        @callback
        def night(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self.rest.watched

        self.stops += [
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._state_changed, event_filter=watched),
            # apart from the visits: a night light may outlast them
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self.rest.night_changed, event_filter=night),
            self.hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, self._config_changed),
        ]

    # ------------------------------------------------------------------ rooms and visits

    def _rooms_of_settings(self, key: str) -> list[str]:
        if (settings := self.store.settings) is None:
            return []
        known = {room["id"] for room in settings["rooms"]}
        return [room for room in settings["options"]["guests"][key] if room in known]

    def _guest_rooms(self) -> list[str]:
        return self._rooms_of_settings("rooms")

    def _shared_rooms(self) -> list[str]:
        return self._rooms_of_settings("shared")

    def _theirs(self, room: str | None) -> bool:
        """Whether a room belongs to a visit right now."""
        return room is not None and self.chosen and self.access.visit_in(room) is not None

    def since(self, room: str) -> float | None:
        """Since when the visit lasts that is in this room."""
        visit = self.access.visit_in(room)
        return datetime.fromisoformat(self.data["visits"][visit]["from"]).timestamp() if visit else None

    def shared_now(self, visit: str) -> list[str]:
        """The other rooms they may switch. A room with a visit of its own belongs to that guest."""
        return [room for room in self.access.shared_with(visit) if self.access.visit_in(room) is None]

    @property
    def resting(self) -> bool:
        """Whether rooms next to guests rest for the night right now."""
        return any(stay["rest"]["on"] for visit, stay in self.data["stays"].items() if self.live(visit))

    def live(self, visit: str) -> bool:
        return self.chosen and self.access.runs(visit)

    def stay(self, visit: str) -> Json:
        stays = self.data["stays"]
        if visit not in stays:
            stays[visit] = new(self.data["visits"][visit]["room"])
        return stays[visit]

    @callback
    def async_review(self) -> None:
        if not self.running or self.store.settings is None:
            return
        before = copy.deepcopy(self.data)
        # a visit that is over, or whose room was taken out of the settings, is gone for good
        self.access.tidy()
        if self.away:
            self.access.close()  # nobody new gets in
        for visit in [visit for visit in self.data["stays"] if visit not in self.data["visits"]]:
            self._forget_stay(visit)
        running = self.access.running() if self.chosen else []
        for visit in self.data["stays"]:
            if visit not in running:
                self.stays.cancel(visit)
                self.rest.cancel(visit)
        for visit in running:
            self.stay(visit)
            self.stays.plan(visit)
            self.rest.plan(visit)
        ends = [datetime.fromisoformat(self.data["visits"][visit]["until"]) for visit in running]
        self.at("ends", min(ends, default=None), self.async_review)
        self._watch(running)
        self._sync_mode(bool(running) and not self.away)
        self.rooms_changed()
        self.rest.review()
        if self.data != before:
            self._keep()
        self.async_tell()

    @callback
    def _forget_stay(self, visit: str) -> None:
        """The visit is over: everything set in the room is gone, the light stays as it is."""
        self.stays.cancel(visit)
        self.rest.cancel(visit)
        self.forget(f"help {visit}")
        self._helping.pop(visit, None)
        del self.data["stays"][visit]
        self.do(self.tars.messages.async_clear(_help_tag(visit)))

    @callback
    def rooms_changed(self) -> None:
        """Which rooms belong to guests or rest: the other features have to hear of it."""
        settings = self.store.settings
        taken = frozenset(
            (kind, room["id"])
            for room in (settings["rooms"] if settings else [])
            for kind, is_so in (("guest", self._theirs(room["id"])), ("rest", self.rest.resting(room["id"])))
            if is_so
        )
        if taken == self._taken:
            return
        self._taken = taken
        for feature in self.tars.features.values():
            if feature is not self and feature.running:
                feature.async_review()

    @callback
    def _sync_mode(self, running: bool) -> None:
        """The house mode `guests` is on as long as a visit runs, if TARS switched it on. Never while `away`."""
        mode = self.data["mode"]
        if mode["ours"] and not self.tars.mode.is_on("guests"):
            mode["ours"] = False  # somebody has switched it off, so it is theirs again
        if running and not mode["had"]:
            mode["had"] = True
            assert self.store.settings is not None
            if self.store.settings["house"]["modes"]["guests"] and not self.tars.mode.is_on("guests"):
                self.do(self._async_mode(True))
        elif not running and mode["had"]:
            mode["had"] = False
            if mode["ours"]:
                mode["ours"] = False
                self.do(self._async_mode(False))

    async def _async_mode(self, on: bool) -> None:
        if on and self.away:
            return  # just now, and the next look has seen it
        await self.tars.mode.async_set("guests", on)
        if on:
            self.data["mode"]["ours"] = True
            self._keep()

    # ------------------------------------------------------------------ what happens in the home

    @callback
    def _watch(self, running: list[str]) -> None:
        entities: set[str] = set()
        for visit in running:
            room = self.data["visits"][visit]["room"]
            for each in (room, *self.shared_now(visit)):
                entities.update(entity for lamp in self.things.lamps(each) if (entity := self.things.entity(lamp)))
            entities.update(self.lights.sensors(self.rest.open_rooms(room)))
            entities.update(self.lights.blinds(room))
        self._watched = entities

    @callback
    def _state_changed(self, event: Event[Any]) -> None:
        entity = event.data["entity_id"]
        old, new_state = event.data["old_state"], event.data["new_state"]
        if old is None or new_state is None or not self.chosen:
            return
        for visit in self.access.running():
            room = self.data["visits"][visit]["room"]
            lamp = next((lamp for lamp in self.things.lamps(room) if self.things.entity(lamp) == entity), None)
            if lamp:
                self._lamp_changed(visit, room, lamp, old, new_state)
            for other in self.rest.open_rooms(room):
                if entity in self.lights.sensors([other]):
                    self.rest.sensor(visit, other, new_state)
        self.async_tell()

    @callback
    def _lamp_changed(self, visit: str, room: str, lamp: str, old: Any, new_state: Any) -> None:
        if new_state.state == STATE_UNAVAILABLE:
            # after a minute it counts as without power, and then the hosts should see it
            self.after(f"dead {lamp}", 61, self.async_tell)
        if old.state not in (STATE_ON, STATE_OFF) or new_state.state not in (STATE_ON, STATE_OFF):
            return
        who = self.tars.automatic.who(lamp, old, new_state)
        self.stays.lamp_changed(visit, lamp, old, new_state, who)
        if who == "hand" and new_state.state == STATE_ON and percent(new_state.attributes.get("brightness")) > DIM:
            self.rest.end(visit)
        if old.state == STATE_ON and new_state.state == STATE_OFF and not self.lights.lit(room):
            self.stays.dark(visit)
            self.rest.dark(visit)

    @callback
    def _config_changed(self, _: Event[Any]) -> None:
        self._looked = None
        self.async_tell()

    # ------------------------------------------------------------------ saving and telling

    @callback
    def _keep(self) -> None:
        """Saved within a second."""
        self._unsaved = True
        self._store.async_delay_save(lambda: copy.deepcopy(self.data), 1)

    @callback
    def changed(self) -> None:
        self._keep()
        self.async_tell()

    @callback
    def async_tell(self) -> None:
        super().async_tell()
        async_dispatcher_send(self.hass, SIGNAL)

    async def async_save(self) -> None:
        """At once. It is on the disk when this returns."""
        self._unsaved = False
        await self._store.async_save(copy.deepcopy(self.data))
        self.async_tell()

    # ------------------------------------------------------------------ what the door needs, see guests/door.py

    @property
    def address(self) -> str | None:
        """https://… without a path. None: no door."""
        if not self.chosen or not self.hass.data.get(PAGE):
            return None
        now = time.monotonic()
        if self._looked is None or (self._address is None and now - self._looked >= LOOK_AGAIN):
            self._looked = now
            try:
                self._address = get_url(
                    self.hass, allow_internal=False, allow_ip=True, require_ssl=True, prefer_external=True
                )
            except NoURLAvailableError:
                self._address = None
        return self._address

    def special(self, room: str) -> set[str]:
        found = set()
        if self.lights.blinds(room):
            found.add("blind")
        if self.rest.open_rooms(room):
            found.add("rest")
        return found

    def welcome(self, visit: str, language: str) -> Json:
        people = self.data["visits"][visit]["people"]
        waiting = [person for person in people if not self.data["people"][person]["phones"]]
        # one person who is still to come is greeted by name
        greeted = waiting if len(waiting) == 1 else people
        names = [{"id": person, "text": self.data["people"][person]["name"]} for person in greeted]
        one = len(names) == 1
        title = named("guests_hello", language).format(name=names[0]["text"]) if one else None
        return {
            "title": title or named("guests_welcome", language),
            "text": named("guests_remote", language),
            "question": "" if one else named("guests_who", language),
            "go": named("guests_go", language),
            "people": names,
        }

    def state(self, grant: Grant, at_home: bool | None) -> Json:
        person = self.data["people"][grant.person]
        phone = person["phones"][grant.phone]
        wifi = self.wifi()
        was = phone["wifi"]
        if at_home and not was:
            phone["wifi"] = True
            self._keep()
        return {
            **self._view(grant.visit),
            "state": "active",
            "me": person["name"],
            "wifi": {"name": wifi[0], "password": wifi[1], "connected": at_home, "was": was} if wifi else None,
            "home": phone["home"],
        }

    def wifi(self) -> tuple[str, str] | None:
        """Name and password of the Wi-Fi for guests. None: there is nothing to connect to."""
        if (settings := self.store.settings) is None:
            return None
        entry = next(iter(self.hass.config_entries.async_entries(DOMAIN)), None)
        name, password = settings["options"]["guests"]["wifi"], entry and entry.options.get(PASSWORD)
        return (name, password) if name and password else None

    async def async_connected(self, grant: Grant) -> None:
        stay = self.stay(grant.visit)
        stay["steps"][grant.person] = "home"
        await self.async_save()
        self._message("normal", "guests_phone", stay["room"], grant.person, f"{DOMAIN}_guest_{grant.person}")

    @callback
    def _message(self, level: str, key: str, room: str, person: str, tag: str) -> None:
        language = self.store.language or "en"
        found = self.things.room(room)
        self.do(
            self.tars.messages.async_notify(
                level,
                named(key, language).format(name=self.data["people"][person]["name"]),
                found["name"] if found else None,
                tag=tag,
                url=f"/{DOMAIN}/room/{room}",
                admins=True,
            )
        )

    def _need(self, grant: Grant) -> None:
        """Whether this phone still has the right to switch: asked before every switch."""
        visit = self.data["visits"].get(grant.visit)
        if (
            visit is None
            or not self.live(grant.visit)
            or grant.person not in visit["people"]
            or grant.phone not in self.data["people"][grant.person]["phones"]
        ):
            raise Refused("visit")

    async def async_do(self, grant: Grant, what: str, value: Any) -> None:
        self._need(grant)
        by = self.data["people"][grant.person]["name"]
        await self._act(grant.visit, what, value, by, partial(self._need, grant), grant)
        self.changed()

    async def async_host_do(self, visit: str, what: str, value: Any) -> None:
        def need() -> None:
            if not self.live(visit):
                raise Refused("visit")

        need()
        await self._act(visit, what, value, "", need, None)
        self.changed()

    async def _act(
        self, visit: str, what: str, value: Any, by: str, need: Callable[[], None], grant: Grant | None
    ) -> None:
        """One checked action of actions.py, in their room. `need` raises if the right to do it is gone."""
        stay = self.stay(visit)
        room, lights = stay["room"], self.lights
        match what:
            case "scene" | "level" | "light" if what != "light" or value:
                await self._make_light(visit, what, value, need)
            case "light":
                stay["scene"] = None
                await lights.async_off(self.things.lamps(room), FADE)
                need()
                self.stays.person(visit, lit=False)
            case "off":
                self.stays.set_off(visit, value, by)
            case "wake":
                self.stays.set_wake(visit, value, by)
            case "waking":
                self.stays.waking(visit, value)
            case "blind":
                lights.move_blinds(room, value)
            case "rest":
                if value:
                    self.rest.begin(visit)
                else:
                    self.rest.stop(visit)
            case "room":
                if value["id"] not in self.shared_now(visit):
                    raise Refused("not_shared")
                # like a person's tap on the room: its light moment, and a hold so that nothing takes it back
                self.tars.features["choreo"].whole_room(  # type: ignore[attr-defined]
                    value["id"], value["on"], by=Context(), reason=REASON, lamps=self.things.lamps(value["id"])
                )
            case "help" if grant:
                asked = stay["asked"]
                if not asked or dt_util.utcnow() - datetime.fromisoformat(asked) >= ASKS_EVERY:
                    stay["asked"] = dt_util.utcnow().isoformat()
                    self._message("urgent", "guests_help", room, grant.person, _help_tag(visit))
            case "step" if grant:
                if value == "home_done":
                    self.data["people"][grant.person]["phones"][grant.phone]["home"] = True
                else:
                    stay["steps"][grant.person] = value

    async def _make_light(self, visit: str, what: str, value: Any, need: Callable[[], None]) -> None:
        stay = self.stay(visit)
        chosen, lamps = stay["chosen"], self.lights.reachable(stay["room"])
        if what == "scene":
            chosen |= {"scene": value, "level": None}
            shines = scene(value, lamps)
        elif what == "level":
            chosen["level"] = value
            lit = [lamp for lamp in lamps if self.lights.is_on(lamp.id)]
            # nothing is on: the scene they chose last, as bright as they ask
            shines = (
                {lamp.id: Shine(True, value) for lamp in lit}
                if lit
                else {
                    lamp: Shine(True, value, one.kelvin, one.rgb)
                    for lamp, one in scene(chosen["scene"], lamps).items()
                    if one.on
                }
            )
        else:
            shines = scene(chosen["scene"], lamps)
            if level := chosen["level"]:
                shines = {
                    lamp: Shine(True, level, one.kelvin, one.rgb) if one.on else one for lamp, one in shines.items()
                }
        stay["scene"] = None if chosen["level"] else chosen["scene"]
        await self.lights.async_shine(lamps, shines, FADE)
        need()
        self.stays.person(visit, lit=True)
        # more than a night light: they are up, and the rooms next door are normal again
        if max((one.level or 100 for one in shines.values() if one.on), default=0) > DIM:
            self.rest.end(visit)

    # ------------------------------------------------------------------ what people see

    def _room(self, room: str) -> Json:
        found = self.things.room(room)
        return {"id": room, "name": found["name"] if found else room, "icon": found["icon"] if found else "mdi:bed"}

    def _view(self, visit: str) -> Json:
        """`Stay` of types.ts."""
        stay = self.stay(visit)
        room, lights = stay["room"], self.lights
        lit = set(lights.lit(room))
        chosen = stay["scene"]
        if chosen and lit != {lamp for lamp, one in scene(chosen, lights.reachable(room)).items() if one.on}:
            chosen = None
        helped = self._helping.get(visit)
        view = {
            "room": self._room(room),
            "now": dt_util.now().replace(microsecond=0).isoformat(),
            "until": dt_util.as_local(datetime.fromisoformat(self.data["visits"][visit]["until"])).isoformat(),
            "light": {"on": bool(lit), "level": lights.level(room), "scene": chosen, "colour": lights.colour(room)},
            **self.stays.view(visit),
            "rooms": [
                {**self._room(other), "on": bool(lights.lit(other))}
                for other in self.shared_now(visit)
                if self.things.lamps(other)
            ],
            "helped": helped is not None and dt_util.utcnow() < helped,
            "dead": lights.dead(room),
        }
        if (rest := self.rest.view(visit)) is not None:
            view["rest"] = rest
        if lights.blinds(room):
            view["blind"] = lights.blind(room)
        return view

    def visits(self) -> Json:
        """`Visits` of types.ts."""
        people = self.data["people"]
        found = []
        for visit in self.access.running():
            about, steps = self.data["visits"][visit], self.stay(visit)["steps"]
            found.append(
                {
                    **self._view(visit),
                    "id": visit,
                    "days": about["days"],
                    "from": about["from"],
                    "shared": about["shared"],
                    "people": [
                        {
                            "id": person,
                            "name": people[person]["name"],
                            "phones": len(people[person]["phones"]),
                            "step": steps.get(person, "done") if people[person]["phones"] else None,
                        }
                        for person in about["people"]
                    ],
                }
            )
        return {
            "visits": found,
            "known": [{"id": person, "name": name} for person, name in self.access.known()],
            "rooms": [self._room(room) for room in self._guest_rooms()],
            "shared": [self._room(room) for room in self._shared_rooms()],
            "why": "away" if self.away else None if self.address else "address",
            "wifi": self.wifi() is not None,
        }

    def shown(self, sees: Callable[[str], bool]) -> Json:
        """Whose room it is right now, without any name."""
        if not self.chosen:
            return {}
        return {
            "guests": [
                {
                    "room": about["room"],
                    "until": dt_util.as_local(datetime.fromisoformat(about["until"])).isoformat(),
                }
                for visit in self.access.running()
                if (about := self.data["visits"][visit])
                and any(
                    (entity := self.things.entity(lamp)) and sees(entity) for lamp in self.things.lamps(about["room"])
                )
            ]
        }

    @callback
    def help(self, visit: str, on: bool) -> None:
        """Somebody who lives here has their view open."""
        if on:
            self._helping[visit] = dt_util.utcnow() + HELPING
            self.after(f"help {visit}", HELPING.total_seconds(), self.async_tell)
        else:
            self._helping.pop(visit, None)
            self.forget(f"help {visit}")
        self.async_tell()


def _help_tag(visit: str) -> str:
    return f"{DOMAIN}_guest_help_{visit}"
