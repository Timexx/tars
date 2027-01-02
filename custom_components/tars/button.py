"""Buttons: the night, or the day, begins now instead of by the plan."""

from __future__ import annotations

from typing import Final, Literal

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import TarsEntity
from .layers.day import DayLayer
from .runtime import TarsConfigEntry

PARALLEL_UPDATES = 0
# by the name of the button
TURNS: Final[dict[str, Literal["night", "up"]]] = {"night_now": "night", "up_now": "up"}


async def async_setup_entry(
    hass: HomeAssistant, entry: TarsConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    tars = entry.runtime_data
    async_add_entities(TurnButton(key, tars.day, tars.store) for key in TURNS)


class TurnButton(TarsEntity, ButtonEntity):
    """Pressed when it is night, or when everybody is up, already, it does nothing."""

    _platform = "button"
    _layer: DayLayer

    async def async_press(self) -> None:
        self._layer.turn(TURNS[self._key])
