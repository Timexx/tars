"""Where settings live: in Home Assistant, not in a browser. Every step is saved at once."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Callable
from typing import Any

from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .settings import Settings, check

STATES_TO_KEEP = 20
type Place = dict[str, Any]
FIRST_PLACE: Place = {"page": "language", "done": False}


class ConflictError(Exception):
    """Somebody else saved in between."""


class SettingsStore:
    """The settings, the place in the assistant and the last states."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.settings", private=True, atomic_writes=True)
        # in the order in which they came: who reads something hears of it before those who ask them
        self._listeners: dict[Callable[[], None], None] = {}
        self._lock = asyncio.Lock()
        self.revision = 0
        self._settings: Settings | None = None
        self._place: Place = dict(FIRST_PLACE)
        self._past: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        """Read what was saved. Settings that no longer pass the check raise, they are never replaced in silence."""
        if (data := await self._store.async_load()) is None:
            return
        self.revision = data["revision"]
        self._settings = check(data["settings"]) if data["settings"] else None
        self._place = data["place"]
        self._past = data["past"]

    @property
    def settings(self) -> Settings | None:
        """None until the assistant has saved for the first time. Read only: a copy would be too slow for the layers."""
        return self._settings

    @property
    def place(self) -> Place:
        return dict(self._place)

    @property
    def started(self) -> bool:
        """Whether the person has started TARS. Before that, it switches nothing."""
        return self._settings is not None and bool(self._place.get("done"))

    @property
    def language(self) -> str | None:
        return self._settings["language"] if self._settings else None

    @property
    def undo_label(self) -> str | None:
        return self._past[-1]["label"] if self._past else None

    async def async_save(self, raw: Any, revision: int, label: str = "", beside: dict[str, Any] | None = None) -> int:
        """Check and save. `revision` is the state the change is based on. Steps with a label can be undone. `beside`: what
        else was changed in the same step and has to be taken back with it, see `async_undo`."""
        settings = check(copy.deepcopy(raw))
        async with self._lock:
            if revision != self.revision:
                raise ConflictError
            past = self._past
            if label and self._settings is not None:
                entry = {"settings": self._settings, "label": label, "at": dt_util.utcnow().isoformat()}
                if beside:
                    entry["beside"] = beside
                past = [*past, entry][-STATES_TO_KEEP:]
            await self._write(settings=settings, past=past, revision=self.revision + 1)
        self._tell()
        return self.revision

    def beside(self, proposal: str) -> dict[str, Any] | None:
        """What else this proposal has changed, as long as its step is still remembered."""
        steps = (step.get("beside") for step in self._past)
        return next((beside for beside in steps if beside and beside.get("proposal") == proposal), None)

    async def async_undo(self, revision: int) -> dict[str, Any] | None:
        """Back to the state before the last named step. Returns what else was changed in it."""
        async with self._lock:
            if revision != self.revision or not self._past:
                raise ConflictError
            beside = self._past[-1].get("beside")
            await self._write(
                settings=check(self._past[-1]["settings"]), past=self._past[:-1], revision=self.revision + 1
            )
        self._tell()
        return beside

    async def async_set_place(self, place: Place) -> None:
        async with self._lock:
            await self._write(place=dict(place))
        self._tell()

    async def async_remove(self) -> None:
        await self._store.async_remove()

    async def _write(self, **new: Any) -> None:
        """First on disk, then in memory: what TARS works with is always what survives a restart."""
        data = {
            "revision": new.get("revision", self.revision),
            "settings": new.get("settings", self._settings),
            "place": new.get("place", self._place),
            "past": new.get("past", self._past),
        }
        await self._store.async_save(data)
        # Home Assistant only logs a failed write, for example when the disk is full. Reading it back is the only way to
        # know. While it is stopping, it writes later, and nothing can be checked.
        if self._hass.state is not CoreState.stopping:
            on_disk = await Store[dict[str, Any]](self._hass, 1, self._store.key, private=True).async_load()
            if on_disk is None or on_disk["revision"] != data["revision"] or on_disk["place"] != data["place"]:
                raise HomeAssistantError("The settings could not be saved")
        self.revision, self._settings, self._place, self._past = (
            data["revision"], data["settings"], data["place"], data["past"],
        )  # fmt: skip

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call after every change. Returns how to stop."""
        self._listeners[listener] = None

        def stop() -> None:
            self._listeners.pop(listener, None)

        return stop

    @callback
    def _tell(self) -> None:
        for listener in list(self._listeners):
            listener()


class Memory:
    """Small things the layers have to know after a restart, each layer under its own name."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.state", private=True, atomic_writes=True)
        self._data: dict[str, Any] = {}

    async def async_load(self) -> None:
        self._data = await self._store.async_load() or {}

    def get(self, name: str, default: Any = None) -> Any:
        return copy.deepcopy(self._data.get(name, default))

    @callback
    def async_set(self, name: str, value: Any) -> None:
        """Saved within a second, and when Home Assistant stops."""
        self._data[name] = copy.deepcopy(value)
        self._store.async_delay_save(lambda: self._data, 1)

    async def async_flush(self) -> None:
        await self._store.async_save(self._data)

    async def async_remove(self) -> None:
        await self._store.async_remove()
