"""Everything of TARS that is running."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .layers import Layer
from .layers.automatic import AutomaticLayer
from .layers.day import DayLayer
from .layers.hold import HoldLayer
from .layers.messages import MessagesLayer
from .layers.mode import ModeLayer
from .layers.status import StatusLayer
from .store import Memory, SettingsStore
from .takeover.others import Others


@dataclass
class Tars:
    """The settings and the six layers, in the order in which they build on each other."""

    store: SettingsStore
    memory: Memory
    mode: ModeLayer
    day: DayLayer
    hold: HoldLayer
    automatic: AutomaticLayer
    messages: MessagesLayer
    status: StatusLayer
    others: Others

    @classmethod
    async def async_create(cls, hass: HomeAssistant) -> Tars:
        store, memory = SettingsStore(hass), Memory(hass)
        await store.async_load()
        await memory.async_load()
        mode = ModeLayer(hass, store, memory)
        day = DayLayer(hass, store, memory, mode)
        hold = HoldLayer(hass, store, memory, day)
        automatic = AutomaticLayer(hass, store, memory, mode, day, hold)
        messages = MessagesLayer(hass, store, memory)
        status = StatusLayer(hass, store, memory, mode, hold, automatic, messages)
        others = Others(hass, store, memory, automatic, messages)
        return cls(store, memory, mode, day, hold, automatic, messages, status, others)

    @property
    def layers(self) -> tuple[Layer, ...]:
        return (self.mode, self.day, self.hold, self.automatic, self.messages, self.status)

    async def async_start(self) -> None:
        for layer in self.layers:
            await layer.async_start()
        await self.others.async_start()

    async def async_stop(self) -> None:
        await self.others.async_stop()
        for layer in reversed(self.layers):
            await layer.async_stop()
        await self.memory.async_flush()


type TarsConfigEntry = ConfigEntry[Tars]
