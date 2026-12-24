"""The short way in. Everything else happens in the panel, step by step."""

from __future__ import annotations

from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.selector import BooleanSelector, TextSelector, TextSelectorConfig, TextSelectorType

from .const import DOMAIN
from .features.guests import PASSWORD, SIGNAL

# what WPA allows
SHORTEST, LONGEST = 8, 63
# only offered while a password is stored
REMOVE = "remove_wifi_password"


class TarsConfigFlow(ConfigFlow, domain=DOMAIN):
    """One click, no questions."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> TarsOptionsFlow:
        return TarsOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="TARS", data={})


class TarsOptionsFlow(OptionsFlow):
    """The password of the Wi-Fi for guests. It goes in and is never shown again.

    It is not a setting of TARS, so that `tars/get`, a backup of the settings and the history never hold it. The two
    steps differ only in their words: one says that a password is stored.
    """

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self._form("init", user_input)

    async def async_step_stored(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self._form("stored", user_input)

    def _form(self, step: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        stored = self.config_entry.options.get(PASSWORD)
        errors = {}
        if user_input is not None:
            password = user_input.get(PASSWORD) or ""
            if password and not SHORTEST <= len(password) <= LONGEST:
                errors[PASSWORD] = "wifi_password"
            else:
                options = dict(self.config_entry.options)
                if password:
                    options[PASSWORD] = password
                elif user_input.get(REMOVE):
                    options.pop(PASSWORD, None)
                # saved here, so that who has the view of the hosts open hears of it
                self.hass.config_entries.async_update_entry(self.config_entry, options=options)
                async_dispatcher_send(self.hass, SIGNAL)
                return self.async_create_entry(data=options)
        fields: dict[Any, Any] = {
            vol.Optional(PASSWORD): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
        }
        if stored:
            fields[vol.Optional(REMOVE, default=False)] = BooleanSelector()
        return self.async_show_form(step_id="stored" if stored else step, data_schema=vol.Schema(fields), errors=errors)
