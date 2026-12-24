"""A real Home Assistant object for the tests of the integration, without a server, a network or real waiting."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
import pytest_asyncio
from freezegun import freeze_time

pytest.importorskip("homeassistant")

from homeassistant import loader
from homeassistant.auth import auth_manager_from_config
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.config_entries import ConfigEntries
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.util import dt as dt_util

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO), str(Path(__file__).resolve().parent)]

from house import House  # noqa: E402, needs the paths above

BERLIN = ZoneInfo("Europe/Berlin")
WEDNESDAY_NOON = datetime(2026, 6, 10, 12, 0, tzinfo=BERLIN)


class Clock:
    """Time that only passes when a test says so. Everything that falls due on the way happens in order."""

    def __init__(self, hass: HomeAssistant, frozen: Any) -> None:
        self._hass, self._frozen, self._offset = hass, frozen, 0.0
        real = hass.loop.time
        hass.loop.time = lambda: real() + self._offset  # type: ignore[method-assign]

    @property
    def now(self) -> datetime:
        # by way of UTC: a frozen clock does not know which of the two hours it is when the clock goes back
        return datetime.now(UTC).astimezone(BERLIN)

    async def to(self, moment: datetime) -> None:
        """Pass until this moment."""
        target = moment.timestamp()
        while (left := target - datetime.now(UTC).timestamp()) > 0:
            loop = self._hass.loop
            for _ in range(20):  # what is just falling due is no longer scheduled, and must not be jumped over
                if not loop._ready:  # type: ignore[attr-defined]
                    due = [h.when() - loop.time() for h in loop._scheduled if not h.cancelled()]  # type: ignore[attr-defined]
                    break
                await asyncio.sleep(0)
            else:
                # Home Assistant sets a timer anew that is a hair too early, again and again while the time stands still
                due = [0.0]
            step = min([left, *(max(d, 0.001) for d in due)])
            self._offset += step
            self._frozen.tick(timedelta(seconds=step))
            await asyncio.sleep(0)
            await self._hass.async_block_till_done()
        await self._hass.async_block_till_done()

    async def on(self, seconds: float = 0, minutes: float = 0, hours: float = 0) -> None:
        """Pass this long."""
        await self.to(datetime.now(UTC) + timedelta(seconds=seconds, minutes=minutes, hours=hours))


@pytest.fixture
def start() -> datetime:
    """When a test begins. Override it with @pytest.mark.parametrize("start", [...])."""
    return WEDNESDAY_NOON


@pytest_asyncio.fixture
async def hass(tmp_path: Path, start: datetime) -> AsyncGenerator[HomeAssistant]:
    """Home Assistant in an empty folder, in Berlin, already running."""
    (tmp_path / "custom_components").mkdir()
    (tmp_path / "custom_components" / "tars").symlink_to(REPO / "custom_components" / "tars", target_is_directory=True)
    with (
        freeze_time(start, real_asyncio=True) as frozen,
        # Home Assistant ties utcnow to the real clock when it is loaded, which is before the test clock begins
        patch.object(dt_util, "utcnow", lambda: datetime.now(UTC)),
    ):
        home = HomeAssistant(str(tmp_path))
        loader.async_setup(home)
        home.config_entries = ConfigEntries(home, {})
        await async_load_base_functionality(home)
        home.auth = await auth_manager_from_config(home, [], [])
        await home.config.async_set_time_zone("Europe/Berlin")
        home.set_state(CoreState.running)
        home.data["test_clock"] = Clock(home, frozen)
        yield home
        await home.async_stop(force=True)


@pytest.fixture
def clock(hass: HomeAssistant) -> Clock:
    return hass.data["test_clock"]


@pytest.fixture
def settings() -> dict[str, Any]:
    """Valid settings of the invented house. Change them freely."""
    return json.loads((REPO / "tests" / "shared" / "settings.json").read_text(encoding="utf-8"))


@pytest_asyncio.fixture
async def house(hass: HomeAssistant, settings: dict[str, Any]) -> AsyncGenerator[House]:
    """An invented flat, not yet started: add lamps and sensors, then `await house.begin("motion", ...)`."""
    house = House(hass, settings)
    yield house
    await house.stop()
