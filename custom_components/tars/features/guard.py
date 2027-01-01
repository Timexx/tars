"""Watch over the house: says when something moves while everybody is away.

Off, waiting until it is calm, or watching. All of it is in Memory with its times, so a restart at any moment goes on
where it would be now. One look (`_look`) does whatever is due and sets the one timer for what comes next.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import secrets
from collections.abc import Callable, Coroutine, Mapping
from typing import TYPE_CHECKING, Any, Final

from homeassistant.auth.models import User
from homeassistant.const import EVENT_STATE_CHANGED, STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from ..const import DOMAIN
from ..layers.messages import Button, Buttons
from ..rights import may_control
from . import Feature, Json

if TYPE_CHECKING:
    from ..runtime import Tars
    from .camera import Camera

_LOGGER = logging.getLogger(__name__)

# key: (English, German). docs/voice.md applies.
TEXTS: Final[dict[str, tuple[str, str]]] = {
    "begun": ("The watch has begun.", "Ab jetzt passt TARS auf."),
    "open": ("Open: {names}.", "Offen: {names}."),
    "unreachable": ("Not reachable: {names}.", "Nicht erreichbar: {names}."),
    "there": (
        "Is somebody still there? It has not been calm for 2 hours, so the watch has not begun.",
        "Ist noch jemand da? Seit 2 Stunden ist keine Ruhe, darum passt TARS noch nicht auf.",
    ),
    "moved": ("Movement: {place}", "Bewegung: {place}"),
    "opened": ("Opened: {place}", "Geöffnet: {place}"),
    "time": ("{time}.", "{time} Uhr."),
    "before": ("Before: {places}.", "Davor: {places}."),
    "somebody": ("Somebody is in your home", "Jemand ist in eurem Zuhause"),
    "since": ("Since {time}.", "Seit {time} Uhr."),
    "last": ("Last: {places}.", "Zuletzt: {places}."),
    "off": ("Switch off", "Ausschalten"),
    "good": ("All good", "Alles in Ordnung"),
}

MEMORY: Final = "guard"
# the tags of its messages: about the watch itself, what moved, and somebody in the home
BEGUN: Final = "tars_guard"
SEEN: Final = "tars_guard_seen"
DANGER: Final = "tars_guard_danger"
TAGS: Final = (BEGUN, SEEN, DANGER)
# the event of the companion app for a button, and how the buttons of the guard begin
PRESSED: Final = "mobile_app_notification_action"
BUTTON: Final = "TARS_GUARD_"

KINDS: Final = ("motion", "presence", "contact")
DRIVING: Final = ("cleaning", "returning", "paused")
RESTING: Final = ("docked", "idle", "error")

# all in seconds
STUCK: Final = 45 * 60
NOT_BEGUN: Final = 2 * 3600
# the same device or place again so soon is nothing new
SAME: Final = 5 * 60
# between two messages about movement
SPACE: Final = 10
# time to get to the phone when coming home, then how long further movement still means somebody stays
GRACE: Final = 2 * 60
WINDOW: Final = 10 * 60
# an incident is over after this long without anything
OVER: Final = 30 * 60
AGAIN: Final = 15 * 60
DRIVES_AT_MOST: Final = 2 * 3600
ROBOT_AFTER: Final = 3 * 60
# how far back a message tells where it was
PAST: Final = 30 * 60
# a timer may come a hair early
SLACK: Final = 0.01

UPDATES: Final = 4
KEPT: Final = 50
NAMED: Final = 3


def _now() -> float:
    return dt_util.utcnow().timestamp()


def _local(moment: float) -> str:
    return dt_util.as_local(dt_util.utc_from_timestamp(moment)).isoformat()


def _clock(moment: float) -> str:
    return dt_util.as_local(dt_util.utc_from_timestamp(moment)).strftime("%H:%M")


class Guard(Feature):
    """Watches the chosen sensors while everybody is away. It never switches anything in the home."""

    key = "guard"

    def __init__(self, tars: Tars) -> None:
        super().__init__(tars)
        # entity -> device and whether it is a door or window, empty while off
        self._sensors: dict[str, tuple[str, bool]] = {}
        # what it has put among the devices that must not fail
        self._mine: set[str] = set()

    def begin(self) -> None:
        self._data: Json = {
            "state": "off",
            "since": 0.0,
            # since when the home has been `away`, to know the next time
            "away": None,
            # the last unrest while waiting
            "stirred": 0.0,
            "asked": False,
            # sensors that were on already when the watch began: that is no movement
            "stuck": [],
            # of the buttons
            "number": None,
            "incident": None,
            "seen": [],
            # vacuum -> since when it has been driving, and when it stopped
            "robots": {},
        } | (self.memory.get(MEMORY) or {})
        self._saved = copy.deepcopy(self._data)
        self._told: Any = None
        # one message after the other for each tag, so that taking one away never overtakes sending it
        self._locks = {tag: asyncio.Lock() for tag in TAGS}
        for entity_id in self.hass.states.async_entity_ids("vacuum"):
            self._follow_robot(entity_id, live=False)

        @callback
        def sensors(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self._sensors

        @callback
        def robots(data: Mapping[str, Any]) -> bool:
            return data["entity_id"].startswith("vacuum.")

        @callback
        def buttons(data: Mapping[str, Any]) -> bool:
            return str(data.get("action", "")).startswith(BUTTON)

        self.stops += [
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._sensor_changed, event_filter=sensors),
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._robot_changed, event_filter=robots),
            self.hass.bus.async_listen(PRESSED, self._pressed, event_filter=buttons),
            self.store.async_listen(self._saved_settings),
        ]

    async def async_stop(self) -> None:
        await super().async_stop()
        self._must_not_fail(set())

    @callback
    def _saved_settings(self) -> None:
        # `things` may hear of new settings only after this feature: look once more when everybody has
        self.after("again", 0, self.async_review)

    @callback
    def async_review(self) -> None:
        data = self._data
        if not (self.active and self.away):
            self._switch_off()
        else:
            self._sensors = {
                entity_id: (device, found["kind"] == "contact")
                for device in self.options["sensors"]
                if (found := self.things.device(device))
                and found["kind"] in KINDS
                # nothing is reported from a room with a visit
                and not self.tars.automatic.guest_room(found["room"])
                and (entity_id := self.things.entity(device))
            }
            since = self.tars.mode.attributes["since"]
            if data["state"] == "off" or data["away"] != since:
                if data["away"] != since:
                    data["away"], data["seen"] = since, []
                self._wait_anew()
        self._look()

    # ------------------------------------------------------------------ what the cameras ask

    @property
    def watching(self) -> bool:
        return self._is_on() and self._data["state"] == "watching"

    @property
    def since(self) -> float:
        """Since when it has been waiting or watching."""
        return self._data["since"]

    # ------------------------------------------------------------------ what people say

    @callback
    def all_good(self, by: User | None = None) -> bool:
        """Somebody says that everything is all right: wait for calm again. False if it is not on."""
        if not self._is_on():
            return False
        self._camera.all_seen(by)
        self._data["seen"] = []
        self._wait_anew()
        self._look()
        return True

    @callback
    def empty(self, by: User | None = None) -> bool:
        """Empty the list and take the movement message away. The watching goes on."""
        if not self.clear():
            return False
        self._camera.all_seen(by)
        return True

    @callback
    def clear(self) -> bool:
        """The same, when the reports of the cameras have all been ticked off."""
        if not self._is_on():
            return False
        self._data["seen"] = []
        if incident := self._data["incident"]:
            incident["pending"], incident["place"] = False, None
        self._clear(SEEN)
        self._look()
        return True

    async def _pressed(self, event: Event[Any]) -> None:
        """A button in a message. Only the number of now counts, and only from somebody who may switch `away` off."""
        what, _, number = str(event.data["action"]).removeprefix(BUTTON).partition("_")
        if what not in ("OFF", "GOOD") or not self._current(number):
            return
        user_id = event.context.user_id
        user = await self.hass.auth.async_get_user(user_id) if user_id else None
        switch = er.async_get(self.hass).async_get_entity_id("switch", DOMAIN, "away")
        if user is None or not user.is_active or not may_control(user, [switch] if switch else []):
            _LOGGER.warning("A button in a message was not accepted: no right to switch")
            return
        # it may have been answered while the person was looked up
        if not self._current(number):
            return
        if what == "OFF":
            await self.tars.mode.async_set("away", False)
        else:
            self.all_good(user)

    @property
    def _camera(self) -> Camera:
        return self.tars.features["camera"]  # type: ignore[return-value]

    def _is_on(self) -> bool:
        return self.active and self.away and self._data["state"] != "off"

    def _current(self, number: str) -> bool:
        return self._is_on() and number == self._data["number"]

    def shown(self, sees: Callable[[str], bool]) -> Json:
        if not self._is_on() or not any(sees(entity_id) for entity_id in self._sensors):
            return {}
        seen: list[Json] = []
        for entry in self._data["seen"]:
            if not sees(self.things.entity(entry["device"]) or entry["entity"]):
                continue
            shown = {key: entry[key] for key in ("id", "device", "name")}
            if entry["room"]:
                shown["room"] = entry["room"]
            seen.append(shown | {"at": _local(entry["at"]), "until": _local(entry["until"])})
        return {"guard": {"state": self._data["state"], "since": _local(self._data["since"]), "seen": seen}}

    # ------------------------------------------------------------------ on and off

    @callback
    def _switch_off(self) -> None:
        """`away` is over, or the guard is not wanted. The list stays until the next time."""
        self._sensors = {}
        if self._data["state"] == "off":
            return
        self._data |= {"state": "off", "since": 0.0, "stuck": [], "number": None, "incident": None}
        self._clear(*TAGS)

    @callback
    def _wait_anew(self) -> None:
        now = _now()
        self._data |= {"state": "waiting", "since": now, "stirred": now, "asked": False}
        self._data |= {"stuck": [], "number": None, "incident": None}
        self._clear(*TAGS)

    # ------------------------------------------------------------------ what is due

    @callback
    def _look(self, rose: bool = False) -> None:
        """Do what is due and set the timer for what comes next. `rose`: a motion sensor has just seen something."""
        now = _now()
        later: list[float] = []
        state = self._data["state"]
        if state == "waiting":
            self._wait(now, later)
        elif state == "watching":
            self._keep_watch(now, later, rose)
        if state != "off":
            later += [
                found.last_changed.timestamp() + STUCK
                for entity_id, (_, contact) in self._sensors.items()
                if not contact and (found := self.hass.states.get(entity_id)) and found.state == STATE_ON
            ]
            later += [
                robot["stopped"] + ROBOT_AFTER if robot["stopped"] else robot["since"] + DRIVES_AT_MOST
                for robot in self._data["robots"].values()
            ]
        due = min((moment for moment in later if moment > now + SLACK), default=None)
        self.at("look", None if due is None else dt_util.utc_from_timestamp(due), self._look)
        self._publish()

    @callback
    def _wait(self, now: float, later: list[float]) -> None:
        data = self._data
        ready = data["stirred"] + self.options["calm"] * 60
        moving = self._moving(now)
        if not moving and now >= ready - SLACK:
            self._begin_watch(now)
            return
        if not moving:
            later.append(ready)
        if data["asked"]:
            return
        if now >= data["since"] + NOT_BEGUN - SLACK:
            data["asked"] = True
            self._send("normal", BEGUN, "TARS", self._text("there"))
        else:
            later.append(data["since"] + NOT_BEGUN)

    @callback
    def _begin_watch(self, now: float) -> None:
        found = {entity_id: self.hass.states.get(entity_id) for entity_id in self._sensors}
        self._data |= {"state": "watching", "since": now, "incident": None}
        self._data["stuck"] = [
            entity_id
            for entity_id, (_, contact) in self._sensors.items()
            if not contact and (state := found[entity_id]) and state.state == STATE_ON
        ]
        if not self._sensors:
            return
        still_open = [
            self.things.name(device)
            for entity_id, (device, contact) in self._sensors.items()
            if contact and (state := found[entity_id]) and state.state == STATE_ON
        ]
        gone = [
            self.things.name(device)
            for entity_id, (device, _) in self._sensors.items()
            if (state := found[entity_id]) is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        ]
        parts = [self._text("begun")]
        if still_open:
            parts.append(self._text("open", names=", ".join(still_open)))
        if gone:
            parts.append(self._text("unreachable", names=", ".join(gone)))
        # the question whether somebody is still there is answered: a quiet note would leave it on the phones
        if self._data["asked"]:
            self._clear(BEGUN)
        self._send("normal" if still_open or gone else "quiet", BEGUN, "TARS", " ".join(parts))

    @callback
    def _keep_watch(self, now: float, later: list[float], rose: bool) -> None:
        if not (incident := self._data["incident"]):
            return
        if now >= incident["last"] + OVER - SLACK and not self._moving(now):
            self._data["incident"] = None
            return
        if not incident["danger"]:
            start = incident["first"] + GRACE
            if start - SLACK <= now <= start + WINDOW + SLACK and (rose or self._moving(now)):
                self._alarm(incident, now)
            else:
                later.append(start)
        if incident["pending"] and (incident["told"] is None or now >= incident["told"] + SPACE - SLACK):
            self._report(incident, now)
        if (
            incident["danger"]
            and incident["updates"] < UPDATES
            and now >= incident["told"] + AGAIN - SLACK
            and (incident["moved"] or self._moving(now))
            and self._report(incident, now)
        ):
            incident["updates"] += 1
        later.append(incident["last"] + OVER)
        if incident["pending"]:
            later.append(incident["told"] + SPACE)
        if incident["danger"] and incident["updates"] < UPDATES:
            later.append(incident["told"] + AGAIN)

    @callback
    def _publish(self) -> None:
        """Keep it, and tell whoever listens if it shows something else."""
        data = self._data
        on = data["state"] != "off"
        self._must_not_fail(set(self._sensors) if on else set())
        if data != self._saved:
            self._saved = copy.deepcopy(data)
            self.memory.async_set(MEMORY, data)
        view = (data["state"], data["since"], data["seen"], sorted(self._sensors)) if on else None
        if view != self._told:
            self._told = copy.deepcopy(view)
            self.async_tell()

    @callback
    def _must_not_fail(self, wanted: set[str]) -> None:
        watched = self.tars.status.watched
        gone, new = self._mine - wanted, wanted - watched
        if gone or new:
            watched -= gone
            watched |= new
            self._mine = self._mine - gone | new
            self.tars.status.async_tell()

    # ------------------------------------------------------------------ sensors

    @callback
    def _sensor_changed(self, event: Event[Any]) -> None:
        data = self._data
        old, new = event.data["old_state"], event.data["new_state"]
        before, after = old.state if old else None, new.state if new else None
        # a sensor that is taken away has not seen anything
        if data["state"] == "off" or new is None or before == after:
            return
        entity_id = event.data["entity_id"]
        device, contact = self._sensors[entity_id]
        now = _now()
        counts = self.counts(device, contact, now)
        stuck = entity_id in data["stuck"]
        if stuck and after != STATE_ON:
            data["stuck"].remove(entity_id)
        # only from off to on is movement: whatever comes back from being gone says nothing
        rose = before == STATE_OFF and after == STATE_ON and counts
        if data["state"] == "waiting":
            if counts and ({before, after} == {STATE_ON, STATE_OFF} or (before == STATE_ON and not contact)):
                data["stirred"] = now
        else:
            if before == STATE_ON:
                self._ended(device, now)
                # it has seen something until this moment, unless it was stuck
                seeing = not (contact or stuck) and counts and now - old.last_changed.timestamp() < STUCK
                if seeing and data["incident"]:
                    data["incident"]["last"] = now
            incident = data["incident"]
            if incident and now >= incident["last"] + OVER - SLACK and not self._moving(now, but=entity_id):
                data["incident"] = None
            if rose:
                self._sight(entity_id, device, contact, now)
        self._look(rose=rose and not contact)

    @callback
    def _sight(self, entity_id: str, device: str, contact: bool, now: float) -> None:
        """Something moved or opened while watching."""
        data = self._data
        incident = data["incident"]
        entry = next((each for each in data["seen"] if each["device"] == device), None)
        longer = incident is not None and entry is not None and now - entry["until"] <= SAME
        if incident is None:
            data["number"] = secrets.token_hex(4)
            incident = data["incident"] = {
                "first": now,
                "danger": False,
                "updates": 0,
                # when the last message went out, and whether one is waiting to go
                "told": None,
                "pending": False,
                # where it was last, and when
                "place": None,
                "placed": 0.0,
            }
        room = self.things.room_of(device)
        # a door or window is called by its name, movement by its room
        key = device if contact else room
        if longer:
            entry |= {"until": now, "open": True}
        else:
            name = self.things.name(device)
            found = self.things.room(room) if room and not contact else None
            entry = {
                "id": ulid_now(),
                "device": device,
                "entity": entity_id,
                "name": name,
                "room": room,
                "place": found["name"] if found else name,
                "contact": contact,
                "at": now,
                "until": now,
                "open": True,
            }
            data["seen"] = [entry, *data["seen"]][:KEPT]
            # after the danger message only the updates follow
            if not incident["danger"] and (incident["place"] != key or now - incident["placed"] > SAME):
                incident["pending"] = True
        incident |= {"place": key, "placed": now, "last": now, "moved": True, "newest": [entry["id"], now]}

    @callback
    def _ended(self, device: str, now: float) -> None:
        for entry in self._data["seen"]:
            if entry["device"] == device and entry["open"]:
                entry |= {"until": now, "open": False}

    def _moving(self, now: float, but: str | None = None) -> bool:
        """Whether a motion or presence sensor is on that counts and is not stuck."""
        return any(
            entity_id != but
            and not contact
            and entity_id not in self._data["stuck"]
            and (state := self.hass.states.get(entity_id)) is not None
            and state.state == STATE_ON
            and now - state.last_changed.timestamp() < STUCK - SLACK
            and self.counts(device, contact, now)
            for entity_id, (device, contact) in self._sensors.items()
        )

    # ------------------------------------------------------------------ the robot

    @callback
    def _robot_changed(self, event: Event[Any]) -> None:
        self._follow_robot(event.data["entity_id"], live=True)
        self._look()

    @callback
    def _follow_robot(self, entity_id: str, live: bool) -> None:
        """`live`: it has just changed. Otherwise TARS has just started and can't know when it stopped."""
        state = self.hass.states.get(entity_id)
        robots = self._data["robots"]
        robot = robots.get(entity_id)
        if state is None:
            return
        if state.state in DRIVING:
            if robot is None or robot["stopped"]:
                robots[entity_id] = {"since": state.last_changed.timestamp(), "stopped": None}
        elif state.state in RESTING and robot and not robot["stopped"]:
            if live:
                robot["stopped"] = _now()
            else:
                del robots[entity_id]

    def _drives(self, entity_id: str, now: float) -> bool:
        robot, state = self._data["robots"].get(entity_id), self.hass.states.get(entity_id)
        if robot is None or state is None:
            return False
        if state.state in DRIVING:
            # longer than this and it is stuck: better one false alarm than none
            return not robot["stopped"] and now - robot["since"] < DRIVES_AT_MOST - SLACK
        if state.state in RESTING:
            return bool(robot["stopped"]) and now - robot["stopped"] < ROBOT_AFTER - SLACK
        return False

    def counts(self, device: str, contact: bool, now: float) -> bool:
        """Doors and windows always count. A motion sensor does not while a robot is out on its floor."""
        if contact or not self.options["robot"]:
            return True
        floor = self._floor(self.things.room_of(device))
        for robot in self.hass.states.async_entity_ids("vacuum"):
            if not self._drives(robot, now):
                continue
            known = next((each for each in self.things.devices if self.things.entity(each) == robot), None)
            there = self._floor(self.things.room_of(known)) if known else None
            # a floor nobody knows counts as the same one
            if floor is None or there is None or there == floor:
                return False
        return True

    def _floor(self, room: str | None) -> str | None:
        found = self.things.room(room) if room else None
        return found.get("floor") if found else None

    # ------------------------------------------------------------------ messages

    @callback
    def _report(self, incident: Json, now: float) -> bool:
        """Say where it is now. False if there is nothing left to tell of."""
        incident["pending"] = False
        newest, when = incident["newest"]
        entry = next((each for each in self._data["seen"] if each["id"] == newest), None)
        if incident["danger"] and not incident["moved"]:
            # an update with nothing new: somebody is still moving, say where and that it is now
            on = self.hass.states.is_state
            here = (each for each in self._data["seen"] if not each["contact"] and on(each["entity"], STATE_ON))
            entry, when = next(here, entry), now
        if entry is None:
            return False
        incident["told"], incident["moved"] = now, False
        title = self._text("opened" if entry["contact"] else "moved", place=entry["place"])
        message = self._text("time", time=_clock(when))
        if places := self._places(when - PAST, when, entry):
            message += " " + self._text("before", places=places)
        self._in_turn(SEEN, self._async_say(title, message, entry["device"], entry["contact"], when))
        return True

    async def _async_say(self, title: str, message: str, device: str, contact: bool, when: float) -> None:
        """What moved, with a photo if a camera has one within three seconds."""
        buttons, photo = self._buttons(), None
        try:
            photo = await self._camera.async_photo_of(device, contact, when)
        except Exception as why:  # noqa: BLE001, whatever is wrong with a camera: the message goes out
            _LOGGER.warning("A message goes out without its photo: %s", type(why).__name__)
        await self.tars.messages.async_notify("urgent", message, title, tag=SEEN, buttons=buttons, photo=photo)

    @callback
    def _alarm(self, incident: Json, now: float) -> None:
        incident |= {"danger": True, "told": now, "pending": False, "moved": False}
        message = self._text("since", time=_clock(incident["first"]))
        if places := self._places(incident["first"], now):
            message += " " + self._text("last", places=places)
        self._send("danger", DANGER, self._text("somebody"), message, self._buttons())

    def _places(self, since: float, until: float, told: Json | None = None) -> str:
        """Where it was, the newest first, each place once in a row. `told`: the sight the title names already."""
        last = told["place"] if told else None
        found: list[str] = []
        for entry in sorted(self._data["seen"], key=lambda each: min(each["until"], until), reverse=True):
            if len(found) == NAMED or entry is told or entry["until"] < since or entry["place"] == last:
                continue
            last = entry["place"]
            found.append(f"{last} {_clock(min(entry['until'], until))}")
        return ", ".join(found)

    def _buttons(self) -> Buttons:
        number = self._data["number"]
        return [
            Button(f"{BUTTON}OFF_{number}", self._text("off")),
            Button(f"{BUTTON}GOOD_{number}", self._text("good")),
        ]

    def _text(self, key: str, **values: Any) -> str:
        return TEXTS[key][1 if self.store.language == "de" else 0].format(**values)

    @callback
    def _send(self, level: str, tag: str, title: str, message: str, buttons: Buttons = ()) -> None:
        self._in_turn(tag, self.tars.messages.async_notify(level, message, title, tag=tag, buttons=buttons))

    @callback
    def _clear(self, *tags: str) -> None:
        for tag in tags:
            self._in_turn(tag, self.tars.messages.async_clear(tag))

    @callback
    def _in_turn(self, tag: str, work: Coroutine[Any, Any, Any]) -> None:
        async def wait_and_do() -> None:
            async with self._locks[tag]:
                await work

        self.do(wait_and_do())
