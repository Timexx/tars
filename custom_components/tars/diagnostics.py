"""The report for the place where Home Assistant offers one: Settings, Devices & services, TARS, Download diagnostics.

Home Assistant adds what it says about itself to that file, such as the other integrations from the store.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .report import async_report
from .runtime import TarsConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: TarsConfigEntry) -> dict[str, Any]:
    # also for a TARS that did not start: then what went wrong is all there is
    return async_report(hass, getattr(entry, "runtime_data", None))
