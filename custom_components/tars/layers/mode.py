"""The house mode: what is going on here? Holiday or away, and besides that guests and party.

Guests and away never go together: while nobody is there TARS watches over the home and makes it look lived in.
"""

from __future__ import annotations

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from ..const import DOMAIN, MODES
from ..store import Memory, SettingsStore
from . import Layer


class ModeLayer(Layer):
    """Which modes are on. Only a mode that is chosen in the settings can be on."""

    def __init__(self, hass: HomeAssistant, store: SettingsStore, memory: Memory) -> None:
        super().__init__(hass, store, memory)
        self._on: set[str] = set()
        self._last_state: str | None = None
        self._since: str | None = None
        self._unsubscribe: CALLBACK_TYPE | None = None

    async def async_start(self) -> None:
        saved = self.memory.get("mode") or {}
        self._on = set(saved.get("on", ())) & set(MODES)
        self._last_state, self._since = saved.get("state"), saved.get("since")
        self._unsubscribe = self.store.async_listen(self._async_settings_changed)
        self._async_settings_changed()

    async def async_stop(self) -> None:
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None

    @property
    def state(self) -> str | None:
        if self.store.settings is None:
            return None
        return next((mode for mode in ("away", "holiday") if self.is_on(mode)), "normal")

    @property
    def attributes(self) -> dict[str, bool | str | None]:
        return {"guests": self.is_on("guests"), "party": self.is_on("party"), "since": self._since}

    def is_on(self, mode: str) -> bool:
        # asking the settings too: other listeners may ask before this layer has heard of a change
        return mode in self._on and mode in self._chosen()

    @property
    def light_mode(self) -> str:
        """The one mode that decides about the light."""
        return next((mode for mode in ("away", "party", "guests", "holiday") if self.is_on(mode)), "normal")

    async def async_set(self, mode: str, on: bool) -> None:
        if mode not in MODES:
            raise ValueError(f"unknown mode: {mode}")
        if on and mode not in self._chosen():
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="mode_not_chosen", translation_placeholders={"mode": mode}
            )
        if on and mode == "guests" and self.is_on("away"):
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="guests_while_away")
        self._async_take(self._on | {mode} if on else self._on - {mode})

    def _chosen(self) -> set[str]:
        if (settings := self.store.settings) is None:
            return set()
        return {mode for mode in MODES if settings["house"]["modes"][mode]}

    @callback
    def _async_settings_changed(self) -> None:
        if self.store.settings is not None:
            self._async_take(self._on & self._chosen())

    @callback
    def _async_take(self, on: set[str]) -> None:
        """Remember and tell, if anything really changed."""
        if "away" in on & self._chosen():
            on = on - {"guests"}
        changed = on != self._on
        self._on = on
        if (state := self.state) is not None and state != self._last_state:
            self._last_state, self._since = state, dt_util.now().isoformat()
            changed = True
        if changed:
            self.memory.async_set("mode", {"on": sorted(on), "state": self._last_state, "since": self._since})
            self.async_tell()
