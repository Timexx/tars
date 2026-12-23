"""Demo blinds that need a few seconds to move."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components.cover import (
    ATTR_POSITION,
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)

from .const import DOMAIN
from .entity import DemoEntity

STEP = 5
STEP_SECONDS = 0.2  # fully open to fully closed in four seconds


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoCover(device) for device in home.own_devices("cover"))


class DemoCover(DemoEntity, CoverEntity):
    _attr_name = None
    _attr_device_class = CoverDeviceClass.BLIND
    _attr_supported_features = (
        CoverEntityFeature.OPEN
        | CoverEntityFeature.CLOSE
        | CoverEntityFeature.STOP
        | CoverEntityFeature.SET_POSITION
    )

    def __init__(self, device) -> None:
        super().__init__("cover", device)
        self._task: asyncio.Task | None = None

    @property
    def current_cover_position(self) -> int:
        return self.values["position"]

    @property
    def is_closed(self) -> bool:
        return self.values["position"] == 0

    @property
    def is_opening(self) -> bool:
        return self.values["moving"] == "opening"

    @property
    def is_closing(self) -> bool:
        return self.values["moving"] == "closing"

    async def async_open_cover(self, **kwargs: Any) -> None:
        self._move_to(100)

    async def async_close_cover(self, **kwargs: Any) -> None:
        self._move_to(0)

    async def async_set_cover_position(self, **kwargs: Any) -> None:
        self._move_to(kwargs[ATTR_POSITION])

    async def async_stop_cover(self, **kwargs: Any) -> None:
        self._cancel()
        self.device.update(moving=None)

    async def async_will_remove_from_hass(self) -> None:
        self._cancel()

    def handle_update(self, changed: set[str]) -> None:
        # demo_home.set puts the blind somewhere at once.
        if "position" in changed and "moving" not in changed:
            self._cancel()
            self.values["moving"] = None
        super().handle_update(changed)

    def _cancel(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None

    def _move_to(self, target: int) -> None:
        self._cancel()
        if target == self.values["position"]:
            self.device.update(moving=None)
            return
        self.device.update(moving="opening" if target > self.values["position"] else "closing")
        self._task = self.hass.async_create_background_task(self._async_move(target), f"demo cover {self.device.id}")

    async def _async_move(self, target: int) -> None:
        position = self.values["position"]
        while position != target:
            await asyncio.sleep(STEP_SECONDS)
            position = min(position + STEP, target) if target > position else max(position - STEP, target)
            moving = self.values["moving"] if position != target else None
            self.device.update(position=position, moving=moving)
        self._task = None
