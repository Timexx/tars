"""The one config entry of the demo home, created from configuration.yaml."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow

from .const import DOMAIN


class DemoHomeFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_import(self, import_data: dict[str, Any]):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=import_data["title"], data={})

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        return self.async_abort(reason="only_yaml")
