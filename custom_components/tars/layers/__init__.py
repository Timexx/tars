"""The six layers, see docs/architecture.md. Each answers one question and only knows the ones above it."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback

if TYPE_CHECKING:
    from ..store import Memory, SettingsStore


class Layer:
    """An answer that others can read and listen to."""

    def __init__(self, hass: HomeAssistant, store: SettingsStore, memory: Memory) -> None:
        self.hass = hass
        self.store = store
        self.memory = memory
        self._listeners: dict[Callable[[], None], None] = {}

    async def async_start(self) -> None:
        """Begin. `store.settings` may still be None, and may change at any time."""

    async def async_stop(self) -> None:
        """Let go of everything that was started."""

    @property
    def state(self) -> str | None:
        """What the sensor shows. None: not known yet."""
        return None

    @property
    def attributes(self) -> dict[str, Any]:
        return {}

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call after every change of the answer. Returns how to stop."""
        self._listeners[listener] = None

        def stop() -> None:
            self._listeners.pop(listener, None)

        return stop

    @callback
    def async_tell(self) -> None:
        for listener in list(self._listeners):
            listener()
