"""Which page Home Assistant opens with: TARS, or its own overview as before.

Only after a yes, and there is always a way back: what was there before is remembered, nothing is deleted. It is the
same setting that Home Assistant has itself under "Dashboards", so whoever changes it there is right as well: what TARS
had hidden or put aside then comes back by itself.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Final

from homeassistant.components import frontend
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN

if TYPE_CHECKING:
    from .store import Memory

_LOGGER = logging.getLogger(__name__)

MEMORY: Final = "start_page"
TARS: Final = DOMAIN
# the overview Home Assistant brings along
OVERVIEW: Final = "home"
# where the interface of Home Assistant keeps the choice, for everybody and for each person
CORE, CHOICE, SHOWN = "core", "default_panel", "show_in_sidebar"

type Json = dict[str, Any]


class StartPage:
    def __init__(self, hass: HomeAssistant, memory: Memory) -> None:
        self._hass, self._memory = hass, memory
        self._system: Any = None
        self._listeners: list[Callable[[], None]] = []
        self._stop: Callable[[], None] | None = None
        # everything that changes the start page or what is remembered about it, one after the other
        self._lock = asyncio.Lock()

    async def async_load(self) -> None:
        """These parts of Home Assistant are not made for others. If they change one day, everything else goes on."""
        try:
            from homeassistant.components.frontend.storage import async_system_store

            self._system = await async_system_store(self._hass)
        except Exception as error:
            _LOGGER.warning("The start page can't be changed here: %s", type(error).__name__)

    async def async_start(self) -> None:
        if self._system is not None:
            self._stop = self._system.async_subscribe(CORE, self._changed)
            # it may have been changed while TARS was not running
            self._changed()

    async def async_stop(self) -> None:
        if self._stop:
            self._stop()
            self._stop = None
        # what is still on its way back finishes before the memory is written for the last time
        async with self._lock:
            pass

    # ------------------------------------------------------------------ how it is

    def _core(self) -> Json:
        return dict((self._system.data.get(CORE) if self._system else None) or {})

    @property
    def possible(self) -> bool:
        return self._system is not None

    @property
    def on(self) -> bool:
        return self._core().get(CHOICE) == TARS

    @property
    def asked(self) -> bool:
        """Whether somebody has answered already."""
        return self.on or bool((self._memory.get(MEMORY) or {}).get("asked"))

    def view(self) -> Json | None:
        return {"on": self.on, "asked": self.asked} if self.possible else None

    # ------------------------------------------------------------------ changing it

    async def async_set(self, on: bool, user: str) -> None:
        """For everybody. Who has chosen a page of their own keeps it, except the person who asks for this."""
        if not self.possible:
            raise RuntimeError("not possible here")
        async with self._lock:
            saved = self._memory.get(MEMORY) or {}
            if on:
                core = self._core()
                before = saved.get("before") if self.on else core.get(CHOICE)
                hidden = dict(saved.get("hidden", {}))
                for path in (OVERVIEW, before):
                    if path and self._there(path):
                        was = self._hide(path)
                        # hidden already: what is remembered from before TARS hid it stays
                        if was is not False or path not in hidden:
                            hidden[path] = was
                saved = {"before": before, "hidden": hidden, "own": saved.get("own", {})}
                if not self.on:
                    await self._system.async_set_item(CORE, core | {CHOICE: TARS})
                # an own choice of TARS is left alone, so it is still theirs after the way back
                if (own := await self._async_own(user)) and own != TARS:
                    await self._async_own(user, None)
                    saved["own"] = {**saved["own"], user: own}
            else:
                await self._async_back(saved)
                saved = {}
            self._memory.async_set(MEMORY, {**saved, "asked": True})
        self._panels_changed()
        self._tell()

    async def async_take_back(self) -> None:
        """TARS goes away: nobody may be left with a start page that does not exist."""
        if not self.possible:
            return
        async with self._lock:
            await self._async_back(self._memory.get(MEMORY) or {})
            for user in await self._hass.auth.async_get_users():
                if await self._async_own(user.id) == TARS:
                    await self._async_own(user.id, None)
            self._memory.async_set(MEMORY, {"asked": True})
        self._panels_changed()

    @callback
    def _changed(self) -> None:
        """The choice for everybody was written, by TARS or in Home Assistant itself."""
        self._tell()
        if not self.on:
            self._hass.async_create_task(self._async_follow())

    async def _async_follow(self) -> None:
        """Home Assistant no longer opens with TARS: what TARS had hidden or put aside comes back, the new choice stays.

        After that nothing is remembered, so it happens once, and what TARS changes itself does not start it again.
        """
        async with self._lock:
            saved = self._memory.get(MEMORY) or {}
            if self.on or not saved.keys() - {"asked"}:
                return
            await self._async_back(saved)
            self._memory.async_set(MEMORY, {"asked": True})
        self._panels_changed()

    async def _async_back(self, saved: Json) -> None:
        if self.on:
            core, before = self._core(), saved.get("before")
            core.pop(CHOICE)
            # what was there before may be gone by now
            await self._system.async_set_item(CORE, core | ({CHOICE: before} if before and self._there(before) else {}))
        for path, was in saved.get("hidden", {}).items():
            self._show(path, was)
        for user, own in saved.get("own", {}).items():
            if await self._hass.auth.async_get_user(user) and not await self._async_own(user):
                await self._async_own(user, own)

    async def _async_own(self, user: str, *new: str | None) -> str | None:
        """The page this person has chosen for themselves. With `new` it is changed. Returns what it was."""
        from homeassistant.components.frontend.storage import async_user_store

        store = await async_user_store(self._hass, user)
        core = dict(store.data.get(CORE) or {})
        was = core.pop(CHOICE, None)
        if new and new[0] != was:
            await store.async_set_item(CORE, core | ({CHOICE: new[0]} if new[0] else {}))
        return was

    # ------------------------------------------------------------------ the entries in the sidebar

    def _there(self, path: str) -> bool:
        return frontend.async_panel_exists(self._hass, path)

    def _choices(self) -> dict[str, Json]:
        """What administrators have changed about the entries, as Home Assistant keeps it."""
        return self._hass.data.get(frontend.DATA_PANELS_CONFIG, {})

    def _hide(self, path: str) -> bool | None:
        """Returns what had been chosen for it before. None: nothing."""
        was = self._choices().get(path, {}).get(SHOWN)
        self._choose(path, False)
        return was

    def _show(self, path: str, was: bool | None) -> None:
        # somebody may have brought it back already
        if self._choices().get(path, {}).get(SHOWN) is False:
            self._choose(path, was)

    def _choose(self, path: str, shown: bool | None) -> None:
        if frontend.DATA_PANELS_CONFIG not in self._hass.data:
            return
        choices = self._choices()
        choice = {key: value for key, value in choices.get(path, {}).items() if key != SHOWN}
        if shown is not None:
            choice[SHOWN] = shown
        if choice:
            choices[path] = choice
        else:
            choices.pop(path, None)

    @callback
    def _panels_changed(self) -> None:
        if store := self._hass.data.get(frontend.DATA_PANELS_STORE):
            store.async_delay_save(lambda: self._choices(), 1)
            self._hass.bus.async_fire(frontend.EVENT_PANELS_UPDATED)

    # ------------------------------------------------------------------ telling

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def stop() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return stop

    @callback
    def _tell(self) -> None:
        for listener in list(self._listeners):
            listener()
