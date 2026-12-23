"""Demo vacuum robot."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components.vacuum import StateVacuumEntity, VacuumActivity, VacuumEntityFeature

from .const import DOMAIN
from .entity import DemoEntity

RETURN_SECONDS = 3


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoVacuum(device) for device in home.own_devices("vacuum"))


class DemoVacuum(DemoEntity, StateVacuumEntity):
    _attr_name = None
    _attr_supported_features = (
        VacuumEntityFeature.STATE
        | VacuumEntityFeature.START
        | VacuumEntityFeature.PAUSE
        | VacuumEntityFeature.STOP
        | VacuumEntityFeature.RETURN_HOME
    )

    def __init__(self, device) -> None:
        super().__init__("vacuum", device)

    @property
    def activity(self) -> VacuumActivity:
        return VacuumActivity(self.values["status"])

    async def async_start(self) -> None:
        self.device.update(status="cleaning")

    async def async_pause(self) -> None:
        self.device.update(status="paused")

    async def async_stop(self, **kwargs: Any) -> None:
        self.device.update(status="idle")

    async def async_return_to_base(self, **kwargs: Any) -> None:
        self.device.update(status="returning")
        self.hass.async_create_background_task(self._async_dock(), f"demo vacuum {self.device.id}")

    async def _async_dock(self) -> None:
        await asyncio.sleep(RETURN_SECONDS)
        if self.values["status"] == "returning":
            self.device.update(status="docked")
