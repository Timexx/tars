"""Cameras: what happens while nobody is there, a photo at once and a video a moment later. docs/cameras.md.

It listens to the sensors of the guard and decides whether a movement is worth a report (`films`). Then everything about
a recording is in the book (cameras/book.py) and on the shelf (cameras/shelf.py): the tasks here only bring the two
together, so that a crash in the middle loses nothing but the seconds that were just being filmed.

Never in the way: nothing here is waited for by anybody except `async_photo_of`, and that for three seconds at most.
"""

from __future__ import annotations

import asyncio
import copy
import errno
import logging
import math
import os
import secrets
import shutil
from collections import Counter, defaultdict
from collections.abc import Coroutine, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any, Final

from homeassistant.auth import EVENT_USER_REMOVED, EVENT_USER_UPDATED
from homeassistant.auth.models import User
from homeassistant.components import persistent_notification
from homeassistant.const import (
    EVENT_STATE_CHANGED,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, HassJob, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.importlib import async_import_module
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from ..cameras.book import BEFORE, ONE_GO, Book
from ..cameras.errors import Nothing, NotThere
from ..cameras.export import Files, Part, pack
from ..cameras.shelf import Shelf, Space
from ..cameras.views import photo_path
from ..cameras.who import Refused, may_watch
from ..const import DOMAIN
from . import Feature, Json

if TYPE_CHECKING:
    from ..cameras.eye import Eye
    from ..cameras.recorders import Recorder
    from ..runtime import Tars
    from .guard import Guard

_LOGGER = logging.getLogger(__name__)

STORE: Final = f"{DOMAIN}.cameras"
# the running feature, for commands and addresses
CAMERA: HassKey[Camera] = HassKey(f"{DOMAIN}_camera")
# something somebody may see is different
SIGNAL: Final = f"{DOMAIN}_cameras_changed"
# what works with video. Home Assistant only has the packages for it where there are cameras, so it is loaded late.
LIVE: Final = f"{__package__.rpartition('.')[0]}.cameras"
MEMORY: Final = "camera"
TAG: Final = "tars_camera"

# all in seconds
ALONE: Final = 10 * 60
# a timer may come a hair early
SLACK: Final = 0.01
PHOTO_WAIT: Final = 3.0
LOOK: Final = 0.1
# five photos of a camera that has nothing else
PHOTOS: Final = 5
BETWEEN: Final = 5
CLEAN: Final = 3600
# how long a recording gets to be written when TARS stops
FINISH: Final = 15
# an export is gone this long after it was made or loaded for the last time, and longer if it takes long to load
EXPORT_STAYS: Final = 5 * 60
SLOWEST: Final = 1_000_000
PIECE: Final = 5 * 60
LONGEST_STRETCH: Final = 3600
# bytes a second a recorder may give, to know before whether there is space for it
RICH: Final = 1_500_000
HALF: Final = ".part"
# what does not work, besides the cameras themselves: the disk, what was to be deleted, and video as such
DISK, LITTER, VIDEO = "", ":litter", ":video"

# (English, German). docs/voice.md applies.
TEXTS: Final[dict[str, tuple[str, str]]] = {
    "unreachable": ("These cameras can't be reached: {names}.", "Diese Kameras sind nicht erreichbar: {names}."),
    "left": (
        "TARS is gone, the recordings of your cameras are not: they are in the folder “{folder}” of your media. "
        "Delete it if nobody needs them any more.",
        "TARS ist weg, die Aufnahmen eurer Kameras nicht: Sie liegen im Ordner „{folder}“ bei euren Medien. "
        "Lösch ihn, wenn sie niemand mehr braucht.",
    ),
}


def _now() -> float:
    return dt_util.utcnow().timestamp()


def _put(part: Path, target: Path) -> int:
    """From half to whole, in one step."""
    part.replace(target)
    return target.stat().st_size


def _drop(*paths: Path) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


def _same(source: Path, target: Path) -> None:
    """The same video for another report. Without taking the space twice, where the disk can do that."""
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)


def _why(error: OSError) -> str:
    """What to tell of a disk that refuses. Never its message: that has the name of the file in it."""
    return "full" if error.errno in (errno.ENOSPC, errno.EDQUOT) else "place"


@dataclass(eq=False)
class _Film:
    """One recording of one camera, for every report that wants it. What happens at the same time shares it."""

    camera: str
    eye: Eye
    # up to when it goes, and since when. Before it runs: when it was asked for
    until: float
    began: float
    takes: list[tuple[Json, Json]]
    runs: bool = False
    # its end is fixed, and it is being written
    over: bool = False
    task: asyncio.Task[Any] | None = None


class Camera(Feature):
    """The only one who knows the book, the shelf and the cameras."""

    key = "camera"

    def __init__(self, tars: Tars) -> None:
        super().__init__(tars)
        self._store: Store[Json] = Store(self.hass, 1, STORE, private=True, atomic_writes=True)
        self._unsaved = False
        self.book = Book()
        # cameras/eye.py and cameras/recorders.py, None until they are needed
        self._live: tuple[ModuleType, ModuleType] | None = None
        self.shelf: Shelf | None = None
        # one at a time, or two of them would each make a folder
        self._opening = asyncio.Lock()
        self.space: Space | None = None
        self.exports: dict[str, Json] = {}
        # entity -> device and what it is: motion, door or window
        self._sensors: dict[str, tuple[str, str]] = {}
        # camera -> what is known of it, and its eye
        self._cameras: dict[str, Json] = {}
        self._eyes: dict[str, Eye] = {}
        # the recordings that are being made or written, in the order in which they began
        self._filming: list[_Film] = []
        self._films: set[asyncio.Task[Any]] = set()
        # (report, camera) of the photos that are being taken, and of those whose first one is still to come
        self._shooting: set[tuple[str, str]] = set()
        self._expected: set[tuple[str, str]] = set()
        # one at a time: recordings of a camera, questions to a recorder
        self._turns: defaultdict[tuple[str, str], asyncio.Lock] = defaultdict(asyncio.Lock)
        self._fetching: set[str] = set()
        self._ending = asyncio.Event()
        self._work: set[asyncio.Task[Any]] = set()
        # what does not work: camera -> code, and DISK, LITTER and VIDEO
        self._troubles: dict[str, str] = {}
        self._preparing = False
        # since when nobody is at home, when a room or camera belonged to a guest: its id -> [from, to or None], and
        # since when the watch is on of which people have been told that a camera can't be reached
        self._data: Json = {"left": None, "rests": {}, "told": None}

    # ------------------------------------------------------------------ start and stop

    async def async_start(self) -> None:
        self.book = Book(await self._store.async_load(), dt_util.get_default_time_zone())
        self._data |= self.memory.get(MEMORY) or {}
        self.hass.data[CAMERA] = self
        await super().async_start()

    async def async_stop(self) -> None:
        await super().async_stop()
        self.hass.data.pop(CAMERA, None)
        await self._async_finish()
        for task in list(self._work):
            task.cancel()
        await asyncio.gather(*self._work, return_exceptions=True)
        if self.shelf and self.exports:
            await self.hass.async_add_executor_job(self._drop_quietly, *map(self.shelf.export, self.exports))
        self.exports.clear()
        if self._unsaved:
            await self._async_save()

    async def _async_finish(self) -> None:
        """Every recording that runs ends now, and what there is of it goes into the book."""
        self._ending.set()
        if tasks := {*(self._background(eye.stop(), "stop") for eye in self._eyes.values()), *self._films}:
            await asyncio.wait(tasks, timeout=FINISH)
        self._eyes = {}

    @staticmethod
    def _drop_quietly(*paths: Path) -> None:
        try:
            _drop(*paths)
        except OSError as why:
            _LOGGER.warning("An export could not be deleted: %s", type(why).__name__)

    @callback
    def begin(self) -> None:
        @callback
        def sensors(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self._sensors

        @callback
        def people(data: Mapping[str, Any]) -> bool:
            return data["entity_id"].startswith("person.")

        @callback
        def rights(_: Event[Any]) -> None:
            self.async_tell()

        bus = self.hass.bus
        self.stops += [
            bus.async_listen(EVENT_STATE_CHANGED, self._sensor_changed, event_filter=sensors),
            bus.async_listen(EVENT_STATE_CHANGED, self._person_changed, event_filter=people),
            # whoever is no longer an administrator stops seeing it at once
            bus.async_listen(EVENT_USER_UPDATED, rights),
            bus.async_listen(EVENT_USER_REMOVED, rights),
            # Home Assistant waits for this one, and only then ends what runs in the background. When it says that it
            # stops, the recordings would be gone already
            self.hass.async_add_shutdown_job(HassJob(self._async_finish, "tars camera finish")),
            self._guard.async_listen(self.async_review),
            self.store.async_listen(self._saved_settings),
        ]
        self._clean()

    @callback
    def _saved_settings(self) -> None:
        # `things` may hear of new settings only after this feature: look once more when everybody has
        self.after("again", 0, self.async_review)

    @property
    def _guard(self) -> Guard:
        return self.tars.features["guard"]  # type: ignore[return-value]

    # ------------------------------------------------------------------ what there is

    @callback
    def async_review(self) -> None:
        if not self.running or self.store.settings is None:
            return
        self._look_at_people()
        self._remember_guests()
        if not self.chosen:
            self._sensors, self._cameras, self._troubles = {}, {}, {}
            self._let_go()
            for timer in ("alone", "fetch", "prepare"):
                self.forget(timer)
            self._tell_unreachable()
            self.async_tell()
            return
        if self.options["cameras"]:
            self._prepare()
        self._read_cameras()
        self._read_sensors()
        self._look()

    @callback
    def _read_cameras(self) -> None:
        self._cameras = {}
        for chosen in self.options["cameras"]:
            device = self.things.device(chosen["id"])
            if device is None or device["kind"] != "camera":
                continue
            room = device["room"]
            self._cameras[device["id"]] = {
                "id": device["id"],
                "name": device["name"],
                "room": room,
                "entity": device["entities"]["main"],
                "rooms": chosen["rooms"],
                "how": device["camera"]["how"],
                "by": device["camera"].get("by"),
                # nobody is filmed where they sleep: during a visit it does not exist
                "resting": bool(room and self.tars.automatic.guest_room(room)),
            }
        self._tell_apart()
        self._let_go()
        for camera in self._cameras.values() if self._live and not self._ending.is_set() else ():
            if camera["id"] not in self._eyes and not camera["resting"]:
                self._eyes[camera["id"]] = self._live[0].Eye(self.hass, camera["entity"])

    @callback
    def _tell_apart(self) -> None:
        """Many are just called "Camera". Those with the same name are called after their room, or else counted."""
        cameras = list(self._cameras.values())
        said = Counter(camera["name"] for camera in cameras)
        for camera in cameras:
            if said[camera["name"]] > 1 and camera["room"] and (room := self.things.room(camera["room"])):
                camera["name"] = room["name"]
        said, count = Counter(camera["name"] for camera in cameras), Counter[str]()
        for camera in cameras:
            if said[name := camera["name"]] > 1:
                count[name] += 1
                camera["name"] = f"{name} {count[name]}"

    @callback
    def _let_go(self) -> None:
        """Eyes nobody needs any more, whose camera has another entity now, or is in the room of a guest. Without an eye
        nothing can film: a recording that runs ends at once, and what there is of it stays.
        """
        for camera, eye in list(self._eyes.items()):
            known = self._cameras.get(camera)
            if known is None or known["entity"] != eye.entity_id or known["resting"]:
                del self._eyes[camera]
                self._background(eye.stop(), "stop")

    @callback
    def _remember_guests(self) -> None:
        """When a room belonged to a guest: a recorder has filmed on, and that is nobody's business later either.

        For good, for every room and every camera, also while the cameras are switched off: one may be chosen only
        later, or be in another room by then.
        """
        settings = self.store.settings
        assert settings is not None
        now, rests, theirs = _now(), copy.deepcopy(self._data["rests"]), {}
        guests: Any = self.tars.features["guests"]
        for room in settings["rooms"]:
            if self.tars.automatic.guest_room(room["id"]):
                theirs[room["id"]] = min(now, guests.since(room["id"]) or now)
        for device in self.things.devices.values():
            if device["kind"] == "camera" and device["room"] in theirs:
                theirs[device["id"]] = theirs[device["room"]]
        for each, since in theirs.items():
            times = rests.setdefault(each, [])
            if not times or times[-1][1] is not None:
                times.append([since, None])
        for each, times in rests.items():
            if each not in theirs and times[-1][1] is None:
                times[-1][1] = now
        if rests != self._data["rests"]:
            self._data["rests"] = rests
            self.memory.async_set(MEMORY, self._data)

    def _was_theirs(self, camera: str, since: float, until: float) -> bool:
        """Whether a guest lived in its room at that time."""
        return any(
            start < until and (end is None or end > since)
            for each in (camera, self.things.room_of(camera))
            for start, end in self._data["rests"].get(each, ())
        )

    @callback
    def _read_sensors(self) -> None:
        """The list of the guard, also while the guard itself is off. Nothing from a room with a visit."""
        self._sensors = {}
        settings = self.store.settings
        assert settings is not None
        for device in settings["options"]["guard"]["sensors"]:
            found, entity_id = self.things.device(device), self.things.entity(device)
            if not found or not entity_id or found["kind"] not in ("motion", "presence", "contact"):
                continue
            if self.tars.automatic.guest_room(found["room"]):
                continue
            what = "motion"
            if found["kind"] == "contact":
                state = self.hass.states.get(entity_id)
                what = "window" if state and state.attributes.get("device_class") == "window" else "door"
            self._sensors[entity_id] = (device, what)
        # shut while nobody was looking
        for report in self.book.ajar():
            state = self.hass.states.get(report["entity"])
            if state and state.state == STATE_OFF:
                self.book.closed(report["device"], state.last_changed.timestamp())
                self._keep()

    # ------------------------------------------------------------------ when it films

    def films(self) -> str | None:
        """Why something that moves right now is recorded: watch or empty. None: it is not."""
        if not self.active or not self._cameras:
            return None
        if self.options["watch"] and self._guard.watching:
            return "watch"
        alone = self._alone_since() if self.options["empty"] else None
        return "empty" if alone is not None and _now() >= alone - SLACK else None

    def _alone_since(self) -> float | None:
        """From when on the home counts as empty, may be soon. None: somebody is there, or may be."""
        if self._data["left"] is None or not self._people_gone():
            return None
        guests: Any = self.tars.features["guests"]
        if self.tars.mode.is_on("guests") or (guests.chosen and guests.access.running()):
            return None
        # whoever says that they are away does not have to wait
        return self._data["left"] + (0 if self.away else ALONE)

    def _people_gone(self) -> bool:
        """Every person is somewhere else for sure. A home without any person never counts as empty."""
        people = self.hass.states.async_all("person")
        return bool(people) and all(
            state.state not in ("home", STATE_UNKNOWN, STATE_UNAVAILABLE) for state in people
        )

    @callback
    def _look_at_people(self) -> None:
        people = self.hass.states.async_all("person")
        left = self._data["left"]
        if not people or any(state.state == "home" for state in people):
            left = None
        elif left is None and self._people_gone():
            left = _now()
        # somebody nobody knows anything of right now changes nothing: after a restart that is everybody for a moment
        if left != self._data["left"]:
            self._data["left"] = left
            self.memory.async_set(MEMORY, self._data)

    @callback
    def _person_changed(self, _: Event[Any]) -> None:
        self._look_at_people()
        if self.chosen:
            self._look()

    @callback
    def _look(self) -> None:
        """Keep the streams running while a reason holds, and set the timers for what comes next."""
        why = self.films()
        for eye in self._eyes.values():
            eye.watch(why is not None and not eye.saves)
        alone = self._alone_since() if self.options["empty"] else None
        self.at(
            "alone",
            dt_util.utc_from_timestamp(alone) if alone is not None and alone > _now() else None,
            self._look,
        )
        self._tell_unreachable()
        self._fetch()
        self.async_tell()

    @callback
    def _tell_unreachable(self) -> None:
        """Once when a watch begins. Only administrators: nobody else learns that there are cameras in TARS."""
        guard = self._guard
        since = guard.since if self.chosen and self.options["watch"] and guard.watching else None
        before = self._data["told"]
        if since == before:
            return
        self._data["told"] = since
        self.memory.async_set(MEMORY, self._data)
        if since is None:
            if before is not None:
                self.do(self.tars.messages.async_clear(TAG))
            return
        gone = [
            camera["name"]
            for camera in self._cameras.values()
            if not camera["resting"]
            and ((state := self.hass.states.get(camera["entity"])) is None or state.state == STATE_UNAVAILABLE)
        ]
        # only what is so from the beginning: somebody may switch the cameras on in the middle of it
        if gone and _now() - since < ALONE:
            text = TEXTS["unreachable"][self.store.language == "de"].format(names=", ".join(gone))
            self.do(self.tars.messages.async_notify("normal", text, "TARS", tag=TAG, admins=True))

    # ------------------------------------------------------------------ something happens

    @callback
    def _sensor_changed(self, event: Event[Any]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        before, after = old.state if old else None, new.state if new else None
        if not self.active or before == after:
            return
        device, what = self._sensors[event.data["entity_id"]]
        now = _now()
        if what != "motion" and after == STATE_OFF:
            if self.book.closed(device, now):
                self._keep()
                self.async_tell()
            return
        # only from off to on is movement: whatever comes back from being gone says nothing
        if before != STATE_OFF or after != STATE_ON or not self._guard.counts(device, what != "motion", now):
            return
        if (why := self.films()) is None:
            return
        room = self.things.room_of(device)
        found = self.things.room(room) if room and what == "motion" else None
        place = found["name"] if found else self.things.name(device)
        self._note(what, place, room, device, event.data["entity_id"], why, self._cameras_for(room))

    def _cameras_for(self, room: str | None) -> list[str]:
        return [
            camera["id"]
            for camera in self._cameras.values()
            if not camera["resting"] and (not camera["rooms"] or room in camera["rooms"])
        ]

    @callback
    def _note(
        self, what: str, place: str, room: str | None, device: str, entity: str, why: str, cameras: Iterable[str]
    ) -> str:
        names = [(camera, self._cameras[camera]["name"]) for camera in cameras]
        report, _ = self.book.note(what, place, room, device, entity, why, _now(), names)
        self._keep()
        for take in report["takes"]:
            # no eye: it has been taken out of the settings since, or is in the room of a guest now
            if take["state"] == "waiting" and (eye := self._eyes.get(take["camera"])):
                self._film(report, take, eye)
        self._fetch()
        self.async_tell()
        return report["id"]

    @callback
    def _film(self, report: Json, take: Json, eye: Eye) -> None:
        """A photo, and a video up to where the report goes now. One that runs already becomes longer."""
        spot = (report["id"], take["camera"])
        only_photos = eye.how == "photos"
        if spot not in self._shooting and not any(take["photos"]):
            self._shooting.add(spot)
            self._expected.add(spot)
            shot = self._background(self._async_shoot(report, take, eye, PHOTOS if only_photos else 1), "shot")
            self._films.add(shot)
            shot.add_done_callback(lambda task: self._shot(spot, task))
        now, end = _now(), self.book.span(report)[1]
        if only_photos or end - now <= 1:
            return
        for film in self._filming:
            if film.eye is eye and self._reaches(film, end):
                if not any(take is each for _, each in film.takes):
                    film.takes.append((report, take))
                return
        film = _Film(take["camera"], eye, end, now, [(report, take)])
        self._filming.append(film)
        film.task = self._background(self._async_film(film), "film")
        self._films.add(film.task)
        film.task.add_done_callback(lambda task: self._filmed(film, task))

    @callback
    def _reaches(self, film: _Film, end: float) -> bool:
        """Whether this recording goes up to there, or does so from now on. No: it is over, or would become too long."""
        if film.over or end > film.began + BEFORE + ONE_GO:
            return False
        until = max(film.until, end)
        if film.runs and not film.eye.longer(until - _now()):
            return False
        film.until = until
        return True

    @callback
    def _filmed(self, film: _Film, task: asyncio.Task[Any]) -> None:
        self._films.discard(task)
        self._filming.remove(film)
        self._fetch()

    @callback
    def _shot(self, spot: tuple[str, str], task: asyncio.Task[Any]) -> None:
        self._films.discard(task)
        self._shooting.discard(spot)
        self._expected.discard(spot)
        self._fetch()

    def _is_filming(self, report: Json, take: Json) -> bool:
        return (report["id"], take["camera"]) in self._shooting or any(
            take is each for film in self._filming for _, each in film.takes
        )

    @callback
    def record(self, place: str, cameras: list[str] | None = None, why: str = "asked") -> str:
        """Film now, because an automation or a person says so. Returns the report."""
        if not self.active:
            raise Refused("off")
        wanted = [
            camera["id"]
            for camera in self._cameras.values()
            if not camera["resting"] and (cameras is None or camera["id"] in cameras)
        ]
        if not wanted:
            raise Refused("none")
        return self._note("motion", place, None, "", "", why, wanted)

    # ------------------------------------------------------------------ recordings

    def _wanted(self, report: Json, take: Json) -> bool:
        """Whether it still is in the book, and not deleted."""
        return take["state"] != "deleted" and self.book.get(report["id"]) is report

    async def _async_shoot(self, report: Json, take: Json, eye: Eye, count: int) -> None:
        """A photo at once. A camera that has nothing else gives four more."""
        camera = take["camera"]
        for n in range(count):
            if n:
                with suppress(TimeoutError):
                    async with asyncio.timeout(BETWEEN):
                        await self._ending.wait()
                        break
            photo, problem = None, None
            if self._eyes.get(camera) is eye:
                try:
                    photo = await eye.photo()
                except NotThere as why:
                    problem = why.code
            # a guest may have moved in, also while the camera was still thinking
            if self._eyes.get(camera) is not eye:
                break
            if photo:
                await self._async_put_photo(report, take, n, photo)
            # with a video as well, only that says whether the camera works
            if count > 1:
                self._trouble(camera, problem)
            self._expected.discard((report["id"], camera))
        if count > 1:
            self.book.filmed(report, take, 0, self.book.span(report)[1], "own", self._may_ask(camera))
        self._keep()
        self.async_tell()

    async def _async_put_photo(self, report: Json, take: Json, n: int, data: bytes) -> None:
        if (shelf := self.shelf) is None or not self._wanted(report, take):
            return
        try:
            size = await self.hass.async_add_executor_job(shelf.write, shelf.photo(report, take, n), data)
        except OSError as why:
            self._trouble(DISK, _why(why))
            return
        if not self._wanted(report, take):
            await self._async_discard(report, take)
            return
        self.book.photo(take, n, size)
        self._keep()
        self.async_tell()

    async def _async_film(self, film: _Film) -> None:
        """One recording, then a copy of it for every report that wants it."""
        camera, eye, shelf = film.camera, film.eye, self.shelf
        report, take = film.takes[0]
        part: Path | None = None
        there = False
        try:
            if shelf is not None and await self._async_has_space():
                video = shelf.video(report, take)
                part = video.with_name(f"{video.name}.{secrets.token_hex(4)}{HALF}")
                await self.hass.async_add_executor_job(lambda: part.parent.mkdir(parents=True, exist_ok=True))
                async with self._turns["film", camera]:
                    # it had to wait for the one before: the seconds before make up for some of it
                    missed = _now() - film.began
                    film.runs, film.began = True, _now()
                    await eye.record(part, max(1.0, film.until - _now()), missed)
                film.over = True
                await self._async_silence(part)
                there = True
                self._trouble(camera, None)
        except NotThere as why:
            if why.code == "sound":
                self._lost([each for _, each in film.takes])
            if self._eyes.get(camera) is eye:
                # what is different here is Home Assistant, not a recorder
                self._trouble(camera, "video" if why.code == "changed" else why.code)
        except OSError as why:
            self._trouble(DISK, _why(why))
        finally:
            film.over = True
            if part and not there:
                await self._async_drop(part)
        try:
            # in the order in which they were filmed: one before it may take longer to lose its sound
            while (first := next(each for each in self._filming if each.camera == camera)) is not film and first.task:
                await asyncio.wait({first.task})
            for number, (report, take) in enumerate(film.takes, 1):
                await self._async_put_film(
                    report, take, film.until, part if there else None, number == len(film.takes)
                )
        finally:
            if part:
                await self._async_drop(part)
        self._keep()
        self.async_tell()

    async def _async_put_film(self, report: Json, take: Json, until: float, part: Path | None, last: bool) -> None:
        """What was filmed up to `until` becomes the video of this report. None: nothing was.

        `last`: nobody else needs it any more.
        """
        size, job, shelf = 0, self.hass.async_add_executor_job, self.shelf
        if part and shelf and self._live and self._wanted(report, take) and until > (take["upto"] or 0):
            video = shelf.video(report, take)
            whole = part.with_name(f"{part.name}{HALF}")
            try:
                if take["video"]:
                    # the movement went on after the first recording had ended: one behind the other
                    await job(self._live[0].join, [video, part], whole, until - take["upto"])
                else:
                    await job(_put if last else _same, part, whole)
                if self._wanted(report, take):
                    size = await job(_put, whole, video)
            except NotThere:
                pass  # they don't go together, so the first one stays
            except OSError as why:
                self._trouble(DISK, _why(why))
            finally:
                await self._async_drop(whole)
        if not self._wanted(report, take):
            await self._async_discard(report, take)
            return
        end = self.book.span(report)[1]
        more = self._may_ask(take["camera"]) and not (take["source"] == "recorder" and take["upto"] >= end)
        # it may have become longer since, then another recording has the rest
        self.book.filmed(report, take, size, min(until, end), "own", more)

    async def _async_drop(self, *paths: Path) -> None:
        """Also when TARS is just being stopped. What the disk refuses goes with the next start."""
        await asyncio.shield(self.hass.async_add_executor_job(self._drop_quietly, *paths))

    async def _async_silence(self, path: Path) -> None:
        """Before anybody can see it. If the sound can't be taken out there is no video."""
        settings, live = self.store.settings, self._live
        if live is None:
            raise NotThere("sound")
        if not (settings and settings["options"][self.key]["sound"]):
            await self.hass.async_add_executor_job(live[0].mute, path)

    @callback
    def _lost(self, takes: Iterable[Json]) -> None:
        """People have to know why there is no video, also later."""
        for take in takes:
            if not take["video"]:
                self.book.lost(take)

    def _recorder(self, camera: str) -> Recorder | None:
        known = self._cameras.get(camera)
        if known is None or known["how"] != "recorder" or self._live is None:
            return None
        try:
            return self._live[1].recorder_of(self.hass, known["entity"])
        except Exception:  # noqa: BLE001, whatever an integration does: TARS films by itself
            return None

    def _is_away(self, camera: str) -> bool:
        """There is a recorder, but its integration is just starting or has no connection."""
        known = self._cameras.get(camera)
        if known is None or known["how"] != "recorder" or self._live is None:
            return False
        return self._live[1].away(self.hass, known["entity"])

    def _may_ask(self, camera: str) -> bool:
        """Whether a recorder may still have something better."""
        return self._recorder(camera) is not None or self._is_away(camera)

    # ------------------------------------------------------------------ what a recorder still has to give

    @callback
    def _fetch(self) -> None:
        """Ask for the videos that are due, one after the other for each recorder, and wake up for the next one."""
        if not self.active or self.shelf is None:
            self.forget("fetch")
            return
        now, soonest = _now(), None
        for report, take in self.book.due(math.inf):
            if self._is_filming(report, take):
                continue
            if take["next"] > now:
                soonest = min(soonest or take["next"], take["next"])
            elif (recorder := self._recorder(take["camera"])) is None:
                if self._is_away(take["camera"]):
                    self.book.missed(report, take, now)
                else:
                    self.book.filmed(report, take, 0, self.book.span(report)[1], "own", False)
                self._keep()
                soonest = min(soonest or now + 60, now + 60)
            elif recorder.key not in self._fetching:
                key = recorder.key
                self._fetching.add(key)
                task = self._background(self._async_fetch(report, take, recorder), "fetch")
                task.add_done_callback(lambda _, key=key: self._fetched(key))
        self.at("fetch", dt_util.utc_from_timestamp(soonest) if soonest else None, self._fetch)

    @callback
    def _fetched(self, key: str) -> None:
        self._fetching.discard(key)
        self._fetch()

    async def _async_fetch(self, report: Json, take: Json, recorder: Recorder) -> None:
        shelf = self.shelf
        assert shelf is not None
        start, end = self.book.span(report)
        camera = take["camera"]
        if self._was_theirs(camera, start, end):
            self.book.filmed(report, take, 0, end, "own", False)
        elif not await self._async_has_space():
            self.book.missed(report, take, _now())
        else:
            video = shelf.video(report, take)
            part = video.with_name(f"{video.name}.recorder{HALF}")
            try:
                await self.hass.async_add_executor_job(lambda: video.parent.mkdir(parents=True, exist_ok=True))
                async with self._turns["ask", recorder.key]:
                    await recorder.video(start, end, part)
                await self._async_silence(part)
                if self._wanted(report, take):
                    size = await self.hass.async_add_executor_job(_put, part, video)
                    self.book.filmed(report, take, size, end, "recorder", False)
                self._trouble(camera, None)
            except Nothing:
                # that is an answer
                self._trouble(camera, None)
                self.book.nothing(report, take, _now())
            except NotThere as why:
                self._trouble(camera, why.code)
                if why.code == "sound":
                    # it would be the same every time
                    self._lost([take])
                    self.book.filmed(report, take, 0, end, "own", False)
                else:
                    self.book.missed(report, take, _now())
            except OSError as why:
                self._trouble(DISK, _why(why))
                self.book.missed(report, take, _now())
            except Exception as why:  # noqa: BLE001, whatever it is: later again, not at once and for ever
                _LOGGER.warning("A recorder could not be asked: %s", type(why).__name__)
                self._trouble(camera, "changed")
                self.book.missed(report, take, _now())
            finally:
                await self._async_drop(part)
            if not any(take["photos"]) and take["video"] and self._wanted(report, take):
                try:
                    async with self._turns["ask", recorder.key]:
                        photo = await recorder.photo(report["at"])
                    await self._async_put_photo(report, take, 0, photo)
                except Exception as why:  # noqa: BLE001, there is a video, that is what matters
                    _LOGGER.debug("A recorder has no photo: %s", type(why).__name__)
        if not self._wanted(report, take):
            await self._async_discard(report, take)
        self._keep()
        self.async_tell()

    # ------------------------------------------------------------------ the shelf

    @callback
    def _prepare(self) -> None:
        """What only a home with cameras needs: the folder, and everything that works with video."""
        if (self.shelf is None or self._live is None) and not self._preparing and not self.waits("prepare"):
            self._preparing = True
            self._background(self._async_prepare(), "start")

    async def _async_prepare(self) -> None:
        try:
            await self._async_open_shelf()
            if self._live is None:
                eye = await async_import_module(self.hass, f"{LIVE}.eye")
                self._live = eye, await async_import_module(self.hass, f"{LIVE}.recorders")
                self._trouble(VIDEO, None)
        except ImportError as why:
            _LOGGER.warning("Home Assistant can't work with video here: %s", type(why).__name__)
            self._trouble(VIDEO, "video")
        finally:
            self._preparing = False
        if self.shelf is None or self._live is None:
            self.after("prepare", CLEAN, self._prepare)
        self.async_review()

    async def _async_open_shelf(self) -> None:
        def prepare() -> tuple[Shelf, Space]:
            shelf = Shelf(self.hass.config.media_dirs, self.hass.config.path("www"))
            shelf.prepare()
            return shelf, shelf.space()

        async with self._opening:
            if self.shelf is not None:
                return
            try:
                shelf, self.space = await self.hass.async_add_executor_job(prepare)
            except (OSError, ValueError) as why:
                _LOGGER.warning("The folder for media can't be used for recordings: %s", type(why).__name__)
                self._trouble(DISK, "place")
                return
            self.shelf = shelf
            self._trouble(DISK, None)

    async def _async_has_space(self) -> bool:
        assert self.shelf is not None
        try:
            self.space = await self.hass.async_add_executor_job(self.shelf.space)
        except OSError:
            self._trouble(DISK, "place")
            return False
        self._trouble(DISK, "full" if self.space.low else None)
        return not self.space.low

    @callback
    def _clean(self) -> None:
        """Every hour. Also while the cameras are switched off: what was promised to go goes."""
        self.after("clean", CLEAN, self._clean)
        self._background(self._async_clean(), "clean")

    async def _async_clean(self) -> None:
        settings = self.store.settings
        if settings is None:
            return
        if self.shelf is None and (self.book.used()[0] or self.book.litter()):
            await self._async_open_shelf()
        if self.shelf is None:
            return
        if old := self.book.older(_now(), settings["options"][self.key]["months"]):
            self.book.delete(old, _now())
            await self._async_save()
        await self._async_sweep()
        await self._async_has_space()
        self.async_tell()

    async def _async_sweep(self) -> bool:
        """Remove the files of what has been deleted. False: the disk refuses, and it is tried again every hour."""
        if not (litter := self.book.litter()):
            return True
        if (shelf := self.shelf) is None:
            return False

        def sweep() -> tuple[list[str], str | None]:
            gone, problem = [], None
            for report, key in litter:
                try:
                    shelf.remove({"id": report}, [{"key": key}])
                    gone.append(key)
                except OSError as why:
                    problem = type(why).__name__
            return gone, problem

        gone, problem = await self.hass.async_add_executor_job(sweep)
        self.book.swept(gone)
        if gone:
            self._keep()
        if problem:
            _LOGGER.warning("Deleted recordings are still on the disk, it refuses: %s", problem)
        self._trouble(LITTER, "place" if problem else None)
        return not problem

    async def _async_discard(self, report: Json, take: Json) -> None:
        """It was deleted while its files were still being made."""
        self.book.discard(report, take)
        self._keep()
        await self._async_sweep()

    # ------------------------------------------------------------------ what people do

    async def async_done(self, reports: list[str] | None, on: bool, by: str) -> list[str]:
        """Tick off, or take it back. Returns what changed."""
        changed = self.book.done(reports, on, by, _now())
        if changed:
            await self._async_save()
            if on and not self.book.open():
                # everything has been seen: the list of the guard and its message have nothing to add
                self._guard.clear()
            self.async_tell()
        return changed

    @callback
    def all_seen(self, user: User | None) -> None:
        """Somebody has told the guard that all is well. Only who may see the reports can have seen them."""
        if not user or not self.active or not may_watch(self.hass, self.store, user):
            return
        if self.book.done(None, True, user.name or "", _now()):
            self._keep()
            self.async_tell()

    async def async_again(self, report: str) -> bool:
        if not self.book.again(report, _now()):
            return False
        await self._async_save()
        self._fetch()
        self.async_tell()
        return True

    async def async_delete(self, reports: list[str]) -> int:
        """Photos and videos. The lines stay. Raises Refused if files are still there: it is tried again every hour."""
        gone = self.book.delete(reports, _now())
        # first the book, which remembers what is still to be removed: also if Home Assistant is stopped right now
        await self._async_save()
        swept = await self._async_sweep()
        if self.shelf:
            await self._async_has_space()
        self.async_tell()
        if not swept:
            raise Refused("place")
        return len(gone)

    def test(self) -> str:
        """Every chosen camera at once."""
        german = self.store.language == "de"
        return self.record("Probeaufnahme" if german else "Test recording", why="test")

    # ------------------------------------------------------------------ export

    async def async_export(
        self, by: str, reports: list[str] | None = None, stretch: tuple[str, float, float] | None = None
    ) -> str:
        """Pack reports, or a video in one piece from a recorder. Returns its id, what becomes of it is in `exports`."""
        if not self.active or self.shelf is None:
            raise Refused("off")
        if any(export["state"] == "running" for export in self.exports.values()):
            raise Refused("busy")
        recorder, size = None, 0
        found = [copy.deepcopy(report) for each in reports or () if (report := self.book.get(each))]
        if stretch:
            camera, since, until = stretch
            if (recorder := self._recorder(camera)) is None:
                raise Refused("no_recorder")
            if not 0 < until - since <= LONGEST_STRETCH:
                raise Refused("long")
            if until > _now():
                raise Refused("future")
            if self._was_theirs(camera, since, until):
                raise Refused("guest")
            # once as it comes, once in the zip
            size = int((until - since) * RICH) * 2
        elif not found:
            raise Refused("none")
        size += sum(take["video"] + sum(take["photos"]) for report in found for take in report["takes"])
        await self._async_has_space()
        if self.space is None or self.space.free - size < self.space.keep:
            raise Refused("full")
        # asked again: looking at the disk took a moment
        if any(export["state"] == "running" for export in self.exports.values()):
            raise Refused("busy")
        key = secrets.token_hex(8)
        stamp = dt_util.as_local(dt_util.utc_from_timestamp(_now())).strftime("%Y-%m-%d_%H-%M")
        self.exports[key] = {
            "id": key, "state": "running", "name": f"TARS_{stamp}.zip", "bytes": 0, "at": _now(), "gone": None,
            "gaps": 0, "problem": None,
        }  # fmt: skip
        self._background(self._async_pack(key, by, found, stretch, recorder), "export")
        self.async_tell()
        return key

    async def _async_pack(
        self,
        key: str,
        by: str,
        reports: list[Json],
        stretch: tuple[str, float, float] | None,
        recorder: Recorder | None,
    ) -> None:
        export, shelf = self.exports[key], self.shelf
        assert shelf is not None
        target = shelf.export(key)
        parts: list[Part] = []
        pieces: list[Path] = []
        gaps: list[tuple[float, float]] = []
        try:
            if stretch and recorder:
                _, since, until = stretch
                while since < until:
                    end = min(since + PIECE, until)
                    path = target.with_name(f"{key}-{len(pieces)}{HALF}")
                    pieces.append(path)
                    try:
                        async with self._turns["ask", recorder.key]:
                            await recorder.video(since, end, path)
                        await self._async_silence(path)
                        parts.append(Part(since, end, path))
                    except Nothing:
                        gaps.append((since, end))
                    since = end
                if not parts:
                    raise Nothing("nothing")
            files = {
                take["key"]: Files(
                    [shelf.photo(report, take, n) for n, size in enumerate(take["photos"]) if size],
                    shelf.video(report, take) if take["video"] else None,
                )
                for report in reports
                for take in report["takes"]
                if take["state"] != "deleted"
            }
            settings = self.store.settings
            assert settings is not None
            name = self._cameras[stretch[0]]["name"] if stretch and stretch[0] in self._cameras else ""
            size = await self.hass.async_add_executor_job(
                pack, target, reports, files, parts, gaps, stretch[1:] if stretch else None, by, name,
                dt_util.get_default_time_zone(), settings["language"], settings["options"][self.key]["sound"],
            )  # fmt: skip
            export |= {"state": "ready", "bytes": size, "gaps": len(gaps)}
        except NotThere as why:
            export |= {"state": "failed", "problem": why.code}
        except OSError as why:
            export |= {"state": "failed", "problem": _why(why)}
        except Exception as why:  # noqa: BLE001, whatever it is: an export that never ends would block every other one
            _LOGGER.warning("An export did not work: %s", type(why).__name__)
            export |= {"state": "failed", "problem": "changed"}
        finally:
            await self._async_drop(*pieces)
        self._export_stays(key)
        self.async_tell()

    @callback
    def _export_stays(self, key: str) -> None:
        """From now on a while longer."""
        if export := self.exports.get(key):
            stays = max(EXPORT_STAYS, export["bytes"] / SLOWEST)
            self.after(f"export {key}", stays, lambda: self._export_goes(key))

    @callback
    def _export_goes(self, key: str) -> None:
        if self.exports.pop(key, None) and self.shelf:
            self._background(self._async_drop(self.shelf.export(key)), "export")
            self.async_tell()

    # ------------------------------------------------------------------ what the addresses ask, see cameras/views.py

    def photo_file(self, report: str, camera: str, n: int) -> Path | None:
        found, take = self.book.get(report), self.book.take(report, camera)
        if not self.shelf or not found or not take or len(take["photos"]) <= n or not take["photos"][n]:
            return None
        return self.shelf.photo(found, take, n)

    def video_file(self, report: str, camera: str) -> Path | None:
        found, take = self.book.get(report), self.book.take(report, camera)
        return self.shelf.video(found, take) if self.shelf and found and take and take["video"] else None

    def export_file(self, export: str) -> tuple[Path, str] | None:
        found = self.exports.get(export)
        ready = self.shelf is not None and found is not None and found["state"] == "ready"
        return (self.shelf.export(export), found["name"]) if ready else None

    @callback
    def export_fetched(self, export: str) -> None:
        self._export_stays(export)

    # ------------------------------------------------------------------ what others ask

    async def async_photo_of(self, device: str, contact: bool, since: float) -> tuple[str, str | None] | None:
        """The report about this sensor since then, and the address of its photo, without one after three seconds, or at
        once if there will be none. The address only works for who may see it: a phone signs in for it. None: no camera
        belongs to it.
        """
        # the same change of the sensor may still be on its way to this feature
        await asyncio.sleep(0)
        room = self.things.room_of(device)
        loop = self.hass.loop
        late = loop.time() + PHOTO_WAIT
        while self.active:
            report = next(
                (
                    each
                    for each in self.book.page(None, 20)[0]
                    if (each["device"] == device or (room and not contact and each["room"] == room))
                    and (each["what"] == "motion") != contact
                    and max(each["at"], each["until"] or 0) >= since - 1
                ),
                None,
            )
            if report is None or not report["takes"]:
                return None
            for take in report["takes"]:
                if take["photos"] and take["photos"][0]:
                    return report["id"], photo_path(report["id"], take["camera"], 0, take["photos"][0])
            coming = any((report["id"], take["camera"]) in self._expected for take in report["takes"])
            if not coming or loop.time() >= late:
                return report["id"], None
            await asyncio.sleep(LOOK)
        return None

    def view(self) -> list[Json]:
        """The chosen cameras, `Camera` of core/camera.ts."""
        found = []
        for camera in self._cameras.values():
            # a recorder that can't be asked is none, whatever its name is
            asks = self._recorder(camera["id"]) is not None
            shown = {key: camera[key] for key in ("id", "name", "entity")}
            if asks:
                shown["how"] = "recorder"
            elif self._live:
                shown["how"] = self._live[0].how_of(self.hass, camera["entity"])
            else:
                shown["how"] = "photos" if camera["how"] == "photos" else "video"
            if asks and camera["by"]:
                shown["by"] = camera["by"]
            if camera["room"]:
                shown["room"] = camera["room"]
            if camera["resting"]:
                shown["resting"] = True
            found.append(shown)
        return found

    def doors(self) -> list[Json]:
        """Doors and windows that can start it, and whether they are open."""
        found = []
        for entity_id, (device, what) in self._sensors.items():
            if what == "motion" or (state := self.hass.states.get(entity_id)) is None:
                continue
            found.append(
                {
                    "device": device,
                    "name": self.things.name(device),
                    "what": what,
                    "open": {STATE_ON: True, STATE_OFF: False}.get(state.state),
                    "since": dt_util.as_local(state.last_changed).isoformat(),
                }
            )
        return sorted(found, key=lambda door: door["name"].casefold())

    @property
    def problem(self) -> str | None:
        """One at a time, first what concerns all of them."""
        order = (DISK, LITTER, VIDEO, *self._cameras)
        return next((self._troubles[each] for each in order if each in self._troubles), None)

    @property
    def losing(self) -> list[str]:
        """The names of cameras whose videos can't be kept, because their sound can't be taken out."""
        found = self.book.losing()
        return [camera["name"] for camera in self._cameras.values() if camera["id"] in found]

    @callback
    def _trouble(self, camera: str, code: str | None) -> None:
        if code:
            self._troubles[camera] = code
        else:
            self._troubles.pop(camera, None)

    # ------------------------------------------------------------------ saving and telling

    @callback
    def _background(self, work: Coroutine[Any, Any, Any] | asyncio.Future[Any], what: str) -> asyncio.Task[Any]:
        """Nothing of Home Assistant waits for it, and it ends with the feature."""

        async def run() -> Any:
            try:
                return await work
            except Exception as why:  # noqa: BLE001, left to Home Assistant, the log would get names of files
                _LOGGER.warning("Something about the cameras did not work (%s): %s", what, type(why).__name__)

        task = self.hass.async_create_background_task(run(), f"{DOMAIN} camera {what}")
        self._work.add(task)
        task.add_done_callback(self._work.discard)
        return task

    @callback
    def _keep(self) -> None:
        """Saved within a second."""
        self._unsaved = True
        self._store.async_delay_save(self._saving, 1)

    @callback
    def _saving(self) -> Json:
        self._unsaved = False
        return self.book.data()

    async def _async_save(self) -> None:
        """At once. It is on the disk when this returns."""
        await self._store.async_save(self._saving())

    @callback
    def async_tell(self) -> None:
        super().async_tell()
        async_dispatcher_send(self.hass, SIGNAL)


async def async_remove(hass: HomeAssistant, language: str | None) -> None:
    """TARS is removed. Nothing hidden stays, and nothing somebody may still need goes without a word."""

    def give_up() -> Path | None:
        return Shelf(hass.config.media_dirs, hass.config.path("www")).give_up()

    try:
        folder = await hass.async_add_executor_job(give_up)
    except (OSError, ValueError) as why:
        _LOGGER.warning("The folder with recordings could not be renamed: %s", type(why).__name__)
        folder = None
    if folder:
        text = TEXTS["left"][language == "de"].format(folder=folder.name)
        persistent_notification.async_create(hass, text, "TARS", f"{DOMAIN}_recordings")
    await Store(hass, 1, STORE).async_remove()
