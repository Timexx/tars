"""The shelf with all extras: what was found, what is switched on, how it is set, and what it remembers.

None of this is a part of the settings of TARS. An AI that may suggest settings never sees or changes it.
"""

from __future__ import annotations

import asyncio
import copy
import hmac
import json
import logging
import secrets
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from functools import partial
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import probatio as vol
from homeassistant.auth.models import RefreshToken, User
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..rights import may
from . import BROUGHT
from .gives import Given, Gives
from .manifest import FOLDER, PLACES, Found, Json, look, minute
from .views import URL

if TYPE_CHECKING:
    from ..runtime import Tars

_LOGGER = logging.getLogger(__name__)
STORE: Final = f"{DOMAIN}.extras"
# what TARS itself shows in a place. Extras stand above or below it.
OURS: Final = "*"
LARGEST_MEMORY: Final = 64 * 1024
MOST_KEYS: Final = 200
# seconds between two looks at the folders, however many pages are opened
PAUSE: Final = 2
# how often what is coming up is looked at, without anything else happening
MINUTE: Final = 60


class Keys:
    """A key for the files, made from a sign-in. It is worth something for exactly as long as that lasts."""

    def __init__(self, hass: HomeAssistant, secret: str) -> None:
        self._hass, self._secret = hass, secret.encode()

    def _mark(self, sign_in: str) -> str:
        return hmac.new(self._secret, sign_in.encode(), sha256).hexdigest()[:40]

    def of(self, sign_in: str) -> str:
        return f"{sign_in}.{self._mark(sign_in)}"

    @callback
    def sign_in(self, key: str) -> RefreshToken | None:
        sign_in, _, mark = key.partition(".")
        if not mark.isascii() or not sign_in.isascii() or not hmac.compare_digest(mark, self._mark(sign_in)):
            return None
        return self._hass.auth.async_get_refresh_token(sign_in)


class WrongError(Exception):
    """What was asked for does not fit to the extra."""


class Shelf:
    """Everything about extras."""

    def __init__(self, tars: Tars) -> None:
        self._tars, self.hass = tars, tars.hass
        self._store: Store[Json] = Store(self.hass, 1, STORE, private=True, atomic_writes=True)
        self._data: Json = {"secret": "", "extras": {}, "order": {}}
        self._lock = asyncio.Lock()
        self._looked = float("-inf")
        self._listeners: dict[Callable[[], None], None] = {}
        self._gives: dict[str, tuple[str, Gives]] = {}
        self._stops: list[Callable[[], None]] = []
        self.found: dict[str, Found] = {}
        self.keys = Keys(self.hass, "")
        self.running = False

    @property
    def folder(self) -> Path:
        return Path(self.hass.config.path(FOLDER))

    async def async_load(self) -> None:
        if data := await self._store.async_load():
            self._data = data
        if not self._data["secret"]:
            # saved together with the first extra that is switched on. Until then it is only worth something until
            # the next start, and there is nothing to load anyway.
            self._data["secret"] = secrets.token_hex(32)
        self.keys = Keys(self.hass, self._data["secret"])

    async def async_start(self) -> None:
        self.running = True
        self._tars.status.extras = lambda urgent: [one.text for _, one in self.given("status") if one.urgent == urgent]

        @callback
        def renamed(data: Mapping[str, Any]) -> bool:
            return "old_entity_id" in data

        @callback
        def review(_event: Event[er.EventEntityRegistryUpdatedData]) -> None:
            self._review()

        self._stops = [
            # the language and the rooms come from the settings
            self._tars.store.async_listen(self._review),
            self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, review, event_filter=renamed),
            self._tick(),
        ]
        await self.async_look(force=True)

    async def async_stop(self) -> None:
        self.running = False
        while self._stops:
            self._stops.pop()()
        for _, gives in self._gives.values():
            gives.stop()
        self._gives = {}
        self._hold()

    async def async_remove(self) -> None:
        """TARS is taken out. The folders belong to the person and stay."""
        await self._store.async_remove()

    def _tick(self) -> Callable[[], None]:
        """Something that was coming up is over, or comes near enough, without anything else changing."""
        stop: list[Callable[[], None]] = []

        @callback
        def again(_: datetime) -> None:
            stop[0] = async_call_later(self.hass, MINUTE, again)
            for _, gives in self._gives.values():
                gives.look()

        stop.append(async_call_later(self.hass, MINUTE, again))
        return lambda: stop[0]()

    # ------------------------------------------------------------------ what there is

    async def async_look(self, *, force: bool = False) -> None:
        """Look at the folders. Any page that is opened asks for it, so a change is there after loading it anew."""
        async with self._lock:
            now = self.hass.loop.time()
            if not force and now < self._looked + PAUSE:
                return
            brought = dict(self.hass.data.get(BROUGHT, {}))
            found = await self.hass.async_add_executor_job(look, self.folder, brought)
            self._looked = self.hass.loop.time()
        if found != self.found:
            self.found = found
            self._review()

    def _mine(self, extra: str) -> Json:
        return self._data["extras"].get(extra, {})

    def is_on(self, extra: str) -> bool:
        """Switched on by an administrator, there, and fine."""
        found = self.found.get(extra)
        return bool(found and not found.problem and self._mine(extra).get("on"))

    def _values(self, found: Found) -> Json:
        """How it is set, with entities by the name they have now. What is not set is left out."""
        assert found.about is not None
        given, values = self._mine(found.id).get("settings", {}), {}
        for key, field in found.about["settings"].items():
            value = given.get(key, field.get("default"))
            if value is not None:
                try:
                    value = self._fits(field, value)
                except (vol.Invalid, WrongError):
                    value = field.get("default")  # the extra wants something else since an update
            if field["type"] == "entity" and value:
                named = [self._entity(each) for each in (value if field["many"] else [value])]
                value = named if field["many"] else named[0]
            if field["type"] == "time" and value is not None:
                value = f"{value // 60:02}:{value % 60:02}"
            if value is not None and value != []:
                values[key] = value
        return values

    def _entity(self, saved: str) -> str:
        entry = er.async_get(self.hass).async_get(saved)
        return entry.entity_id if entry else saved

    def missing(self, found: Found) -> list[str]:
        """The settings without which it can't begin."""
        assert found.about is not None
        values = self._values(found)
        return [key for key, field in found.about["settings"].items() if key not in values and not field["optional"]]

    # ------------------------------------------------------------------ what it gives

    @callback
    def _review(self) -> None:
        """Begin and end what single extras give, and tell everybody."""
        language = self._tars.store.language or "en"
        wanted: dict[str, tuple[str, Found, Json]] = {}
        for extra, found in self.found.items():
            if self.running and self.is_on(extra) and found.about and found.about["gives"] and not self.missing(found):
                values = self._values(found)
                mark = json.dumps([found.stamp, language, values], sort_keys=True)
                wanted[extra] = mark, found, values
        for extra in [each for each, (mark, _) in self._gives.items() if wanted.get(each, ("",))[0] != mark]:
            self._gives.pop(extra)[1].stop()
        for extra, (mark, found, values) in wanted.items():
            if extra not in self._gives:
                # a template that names a setting without a value finds nothing there, and no mistake
                every = dict.fromkeys(found.about["settings"], "") | values  # type: ignore[index]
                gives = Gives(self.hass, extra, found.about, every, language, self._changed)  # type: ignore[arg-type]
                self._gives[extra] = mark, gives
                gives.start()
        self._changed()

    @callback
    def _changed(self) -> None:
        self._hold()
        self._tars.status.async_tell()
        for listener in list(self._listeners):
            listener()

    @callback
    def _hold(self) -> None:
        """The rooms that extras want to be left alone."""
        settings = self._tars.store.settings
        rooms = settings["rooms"] if settings else []
        known = {room["id"]: room["id"] for room in rooms} | {room["name"].casefold(): room["id"] for room in rooms}
        kept: dict[str, str] = {}
        for extra, given in self.given("hold"):
            if room := known.get(given.room) or known.get(given.room.casefold()):
                kept.setdefault(room, self.name(extra))
        self._tars.hold.keep("extras", {room: (name, None) for room, name in kept.items()})

    def counted(self) -> Json:
        """For the report about a mistake: how many there are. Not one of them is named."""
        found = list(self.found.values())
        return {
            "found": len(found),
            "on": sum(self.is_on(one.id) for one in found),
            "problems": sorted({one.problem for one in found if one.problem}),
        }

    def given(self, kind: str) -> list[tuple[str, Given]]:
        """What all extras together give of one kind right now."""
        return [(extra, one) for extra, (_, gives) in self._gives.items() for one in gives.now if one.kind == kind]

    def name(self, extra: str) -> str:
        found = self.found.get(extra)
        language = self._tars.store.language or "en"
        return found.about["name"][language] if found and found.about else extra

    # ------------------------------------------------------------------ for pages

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners[listener] = None
        return lambda: self._listeners.pop(listener, None) and None

    def _address(self, found: Found, file: str, sign_in: str) -> str:
        return f"{URL}/{self.keys.of(sign_in)}/{found.id}/{found.stamp}/{file}"

    def places(self, found: Found) -> dict[str, bool]:
        """Where it can be, and whether people want it there."""
        assert found.about is not None
        hidden = self._mine(found.id).get("hidden", [])
        return {place: place not in hidden for place in PLACES if place in found.about["places"]}

    def order(self, place: str) -> list[str]:
        """Every extra that can be there, and OURS. What is new comes last, and so below what TARS shows."""
        here = [found.id for found in self.found.values() if found.about and place in found.about["places"]]
        saved = [each for each in self._data["order"].get(place, []) if each == OURS or each in here]
        if OURS not in saved:
            saved.append(OURS)
        return saved + [extra for extra in here if extra not in saved]

    def shown(self, user: User, sign_in: str | None) -> Json:
        """`Extras` of extras.ts: what this person gets to see of them."""
        language = self._tars.store.language or "en"
        listed: list[Json] = []
        for extra, found in self.found.items():
            if not self.is_on(extra) or not found.main or found.about is None or not sign_in:
                continue
            about, missing = found.about, self.missing(found)
            # nobody has to know of something they can neither use nor set up
            if missing and not user.is_admin:
                continue
            one: Json = {
                "id": extra,
                "name": about["name"][language],
                "icon": about["icon"],
                "places": {
                    place: about["places"][place]["size"] for place, wanted in self.places(found).items() if wanted
                },
                "settings": self._seen(found, user),
                "memory": self._mine(extra).get("memory", {}),
            }
            if missing:
                one["missing"] = True
            else:
                one["main"] = self._address(found, "main.js", sign_in)
            if "dialog" in about["places"]:
                one["dialog"] = "wide" if about["places"]["dialog"]["wide"] else "plain"
            if rooms := about["places"].get("room", {}).get("rooms"):
                chosen = self._values(found).get(rooms[1:], [])
                one["rooms"] = chosen if isinstance(chosen, list) else [chosen]
            listed.append(one)
        return {
            "extras": listed,
            # nobody hears here of one that is not switched on
            "order": {
                place: [each for each in self.order(place) if each == OURS or each in [one["id"] for one in listed]]
                for place in PLACES
            },
            "status": [
                {"text": given.text, **({"urgent": True} if given.urgent else {})}
                for _, given in self.given("status")
                if _may_hear(user, given)
            ],
            "next": [
                {"text": given.text, "at": dt_util.as_local(given.at).isoformat()}
                for _, given in self.given("next")
                if given.at and _may_hear(user, given)
            ],
            "warn": [
                {"text": given.text, "extra": self.name(extra)}
                for extra, given in self.given("warn")
                if _may_hear(user, given)
            ],
        }

    def _seen(self, found: Found, user: User) -> Json:
        """The settings, without entities this person may not see."""
        assert found.about is not None
        values = self._values(found)
        for key, field in found.about["settings"].items():
            if field["type"] != "entity" or key not in values:
                continue
            if field["many"]:
                values[key] = [each for each in values[key] if may(user, each)]
            elif not may(user, values[key]):
                del values[key]
        return values

    def listed(self, sign_in: str | None) -> list[Json]:
        """`FoundExtra` of extras.ts: everything about all of them, for the settings."""
        language = self._tars.store.language or "en"

        def said(value: Json) -> Json:
            """In the language of TARS."""
            return {
                key: each[language]
                if isinstance(each, dict) and set(each) == {"en", "de"}
                else [said(one) for one in each]
                if key == "options"
                else each
                for key, each in value.items()
            }

        result: list[Json] = []
        for extra, found in self.found.items():
            one: Json = {"id": extra, "new": "on" not in self._mine(extra), "on": bool(self._mine(extra).get("on"))}
            if found.problem:
                one |= {"problem": found.problem, "detail": found.detail}
            if (about := found.about) is None:
                result.append(one | {"name": extra, "about": "", "icon": "mdi:puzzle-outline", "by": "", "version": ""})
                continue
            one |= {key: about[key] for key in ("icon", "by", "version")}
            one |= {"name": about["name"][language], "about": about["about"][language]}
            one |= {"fields": [{"key": key, **said(field)} for key, field in about["settings"].items()]}
            one |= {"values": self._values(found), "missing": self.missing(found)}
            one |= {"places": self.places(found), "dialog": "dialog" in about["places"]}
            one |= {"gives": list(about["gives"]), "reads": [each[language] for each in about["reads"]]}
            one |= {"does": [each[language] for each in about["does"]]}
            if found.picture and sign_in:
                one["picture"] = self._address(found, found.picture, sign_in)
            if (gives := self._gives.get(extra)) and gives[1].problem:
                one["detail"] = gives[1].problem
            result.append(one)
        return result

    # ------------------------------------------------------------------ what administrators decide

    async def _save(self, change: Callable[[Json], None]) -> None:
        """First on disk, then in memory."""
        async with self._lock:
            data = copy.deepcopy(self._data)
            change(data)
            await self._store.async_save(data)
            # and not the copy: an extra may have remembered something in the meantime
            change(self._data)
        self._review()

    def _known(self, extra: str) -> Found:
        found = self.found.get(extra)
        if found is None:
            raise WrongError("There is no such extra")
        return found

    async def async_turn(self, extra: str, on: bool) -> None:
        found = self._known(extra)
        if on and found.problem:
            raise WrongError("There is something wrong with this extra")
        await self._save(lambda data: data["extras"].setdefault(extra, {}).update(on=on))

    async def async_set(self, extra: str, key: str, value: Any) -> None:
        """One setting. None: as the extra has it by itself."""
        found = self._known(extra)
        field = found.about["settings"].get(key) if found.about else None
        if field is None:
            raise WrongError("There is no such setting")
        if value is not None:
            try:
                value = self._fits(field, value)
            except vol.Invalid as error:
                raise WrongError(str(error)) from None

        def change(data: Json) -> None:
            settings = data["extras"].setdefault(extra, {}).setdefault("settings", {})
            if value is None:
                settings.pop(key, None)
            else:
                settings[key] = value

        await self._save(change)

    def _fits(self, field: Json, value: Any) -> Any:
        """The value as it is saved. Entities by their id in the registry, so that a new name changes nothing."""
        kind = field["type"]
        settings = self._tars.store.settings
        match kind:
            case "entity":
                registry = er.async_get(self.hass)

                def entity(one: Any) -> str:
                    entry = registry.async_get(one) if isinstance(one, str) else None
                    named = entry.entity_id if entry else one
                    if not isinstance(named, str) or "." not in named or len(named) > 255:
                        raise vol.Invalid("is no entity")
                    if field["domain"] and named.partition(".")[0] not in field["domain"]:
                        raise vol.Invalid("is an entity of another kind")
                    return entry.id if entry else named

                return _several(value, entity) if field["many"] else entity(value)
            case "room" | "lamps":
                known: Iterable[str] = ()
                if settings:
                    known = {room["id"] for room in settings["rooms"]} if kind == "room" else settings["devices"]

                def one_of(one: Any) -> str:
                    if one not in known:
                        raise vol.Invalid("is not there")
                    return str(one)

                several = kind == "lamps" or field["many"]
                return _several(value, one_of) if several else one_of(value)
            case "time":
                return minute(value)
            case "number":
                number = vol.Schema(vol.All(vol.Any(int, float), vol.Range(min=field["min"], max=field["max"])))(value)
                if isinstance(number, bool):
                    raise vol.Invalid("has to be a number")
                return number
            case "toggle":
                return vol.Schema(bool)(value)
            case "choice":
                return vol.Schema(vol.In([option["value"] for option in field["options"]]))(value)
        return vol.Schema(vol.All(str, vol.Length(max=500)))(value)

    async def async_place(self, extra: str, place: str, shown: bool) -> None:
        found = self._known(extra)
        if found.about is None or place not in self.places(found):
            raise WrongError("It can't be there")

        def change(data: Json) -> None:
            mine = data["extras"].setdefault(extra, {})
            mine["hidden"] = [each for each in mine.get("hidden", []) if each != place] + ([] if shown else [place])

        await self._save(change)

    async def async_sort(self, place: str, order: list[str]) -> None:
        """Only what was named changes places, everything else keeps its own."""
        now = self.order(place)
        if len(set(order)) != len(order) or not set(order) <= set(now):
            raise WrongError("There is something else now")
        rest, named = iter(order), set(order)
        new = [next(rest) if each in named else each for each in now]
        await self._save(lambda data: data["order"].update({place: list(new)}))

    # ------------------------------------------------------------------ what it remembers

    @callback
    def remember(self, extra: str, key: str, value: Any) -> None:
        """A small thing for the extra, the same on every screen. None takes it away. Saved within a second."""
        if not self.is_on(extra):
            raise WrongError("There is no such extra")
        mine = self._data["extras"][extra]
        memory = {other: kept for other, kept in mine.get("memory", {}).items() if other != key}
        if value is not None:
            memory[key] = value
        if len(memory) > MOST_KEYS or len(json.dumps(memory).encode()) > LARGEST_MEMORY:
            raise WrongError("That is too much to remember")
        mine["memory"] = memory
        self._store.async_delay_save(lambda: self._data, 1)
        self._changed()


def _several(value: Any, each: Callable[[Any], str]) -> list[str]:
    if not isinstance(value, list) or len(value) > 100:
        raise vol.Invalid("has to be a list")
    return list(dict.fromkeys(each(one) for one in value))


def _may_hear(user: User, given: Given) -> bool:
    """Whether this person may see everything this was made from."""
    if user.is_admin or (given.entities is not None and all(map(partial(may, user), given.entities))):
        return True
    return given.entities is None and user.permissions.access_all_entities(POLICY_READ)
