"""What TARS does by itself, see docs/features.md."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, ClassVar

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..layers import Layer

if TYPE_CHECKING:
    from ..runtime import Tars

type Json = dict[str, Any]
type Finding = dict[str, Any]


class Feature(Layer):
    """One of them. It begins when Home Assistant has started, and leaves nothing behind when it stops.

    A subclass writes `begin` (listen to what it needs), `async_review` (work out anew what has to be done) and what it
    shows. Whatever it waits for is a named timer, whatever it switches goes through `do`.
    """

    # its name in the settings
    key: ClassVar[str]
    # True: there without a switch in the settings
    always: ClassVar[bool] = False

    def __init__(self, tars: Tars) -> None:
        super().__init__(tars.hass, tars.store, tars.memory)
        self.tars, self.things = tars, tars.things
        self.running = False
        self.stops: list[CALLBACK_TYPE] = []
        self._timers: dict[str, CALLBACK_TYPE] = {}

    # ------------------------------------------------------------------ what a subclass fills in

    @callback
    def begin(self) -> None:
        """Once, when Home Assistant has started. Whatever is added to `self.stops` ends with the feature."""

    @callback
    def async_review(self) -> None:
        """Settings, mode, hold, devices or what is in other hands have changed. Also right after `begin`.

        It is called often, and also while the feature is switched off: then it has to let go of everything.
        """

    def rooms(self) -> set[str]:
        """The rooms in which it switches lamps by itself, according to the settings."""
        return set()

    def serves(self, finding: Finding) -> bool:
        """Whether it really does for these lamps what an automation did that is to be replaced."""
        return False

    def shown(self, sees: Callable[[str], bool]) -> Json:
        """Its part of `Home` in frontend/src/core/home.ts. `sees` says whether somebody may see an entity."""
        return {}

    # ------------------------------------------------------------------ what a subclass may use

    @property
    def chosen(self) -> bool:
        """Whether the person wants it, and has started TARS."""
        settings = self.store.settings
        return self.store.started and settings is not None and (self.always or settings["features"][self.key])

    @property
    def active(self) -> bool:
        return self.running and self.chosen

    @property
    def options(self) -> Json:
        """Only while there are settings, so only if `chosen`."""
        assert self.store.settings is not None
        return self.store.settings["options"][self.key]

    @property
    def away(self) -> bool:
        return self.tars.mode.is_on("away")

    @callback
    def at(self, name: str, when: datetime | None, action: Callable[[], None]) -> None:
        """Call at this moment, or at once if it has passed. The name replaces an earlier timer, None only stops it."""
        self.forget(name)
        if when is None or not self.running:
            return

        @callback
        def due(_: datetime) -> None:
            self._timers.pop(name, None)
            action()

        self._timers[name] = async_track_point_in_utc_time(self.hass, due, max(when, dt_util.utcnow()))

    @callback
    def after(self, name: str, seconds: float, action: Callable[[], None]) -> None:
        self.at(name, dt_util.utcnow() + timedelta(seconds=seconds), action)

    @callback
    def forget(self, name: str) -> None:
        if stop := self._timers.pop(name, None):
            stop()

    def waits(self, name: str) -> bool:
        return name in self._timers

    @callback
    def do(self, work: Coroutine[Any, Any, Any]) -> None:
        """Switch or tell something without waiting for it."""
        self.hass.async_create_task(work, f"{DOMAIN} {self.key}")

    # ------------------------------------------------------------------ start and stop

    async def async_start(self) -> None:
        self.stops.append(async_at_started(self.hass, self._begin))

    async def async_stop(self) -> None:
        self.running = False
        while self.stops:
            self.stops.pop()()
        for name in list(self._timers):
            self.forget(name)

    @callback
    def _begin(self, hass: HomeAssistant) -> None:
        self.running = True
        tars = self.tars
        self.stops += [
            source.async_listen(self.async_review)
            for source in (self.store, tars.mode, tars.day.turns, tars.hold, self.things, tars.others)
        ]
        self.begin()
        self.async_review()
