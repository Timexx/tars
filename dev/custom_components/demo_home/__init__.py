"""An invented home for testing. Only for the local instance that dev/run.py starts."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from . import hue, places, services, users
from .const import CONF_BRIDGE, CONF_HOME_FILE, CONF_LANGUAGE, CONF_LOGIN_FILE, CONF_URL, DOMAIN, PLATFORMS
from .model import Home

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Required(CONF_HOME_FILE): cv.isfile,
                vol.Required(CONF_LANGUAGE): vol.In(["en", "de"]),
                vol.Required(CONF_LOGIN_FILE): cv.string,
                vol.Required(CONF_URL): cv.url,
                vol.Optional(CONF_BRIDGE): cv.string,
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


class Runtime:
    """What the platforms and services share."""

    def __init__(self, home: Home, url: str) -> None:
        self.home = home
        self.url = url  # of this instance, for the streams of the cameras
        self.notifications: deque[dict[str, Any]] = deque(maxlen=100)
        self.notification_count = 0
        self._notification_listeners: list[Callable[[], None]] = []

    @callback
    def listen_notifications(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._notification_listeners.append(listener)
        return lambda: self._notification_listeners.remove(listener)

    async def async_notify(self, call: ServiceCall) -> None:
        self.notification_count += 1
        self.notifications.append(
            {
                "service": call.service,
                "person": call.service.removeprefix("mobile_app_").removesuffix("_phone"),
                "title": call.data.get("title"),
                "message": call.data["message"],
                "data": dict(call.data.get("data", {})),
                "time": dt_util.now().isoformat(),
            }
        )
        for listener in self._notification_listeners:
            listener()


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    if DOMAIN not in config:
        return True
    if not getattr(sys, "tars_netguard", False):
        # Invented users and patched integrations have no place in a real installation.
        _LOGGER.error("demo_home only runs inside dev/run.py, which keeps it off the network")
        return False
    conf = config[DOMAIN]
    home = await hass.async_add_executor_job(
        Home, Path(conf[CONF_HOME_FILE]), conf[CONF_LANGUAGE], conf.get(CONF_BRIDGE)
    )
    hass.data[DOMAIN] = Runtime(home, conf[CONF_URL])

    await hue.async_restrict_discovery(hass, home.bridge)
    places.async_create_floors_and_areas(hass, home)
    services.async_register(hass)
    user_ids = await users.async_ensure_users(
        hass, Path(conf[CONF_LOGIN_FILE]), conf[CONF_URL], home.language
    )
    await places.async_create_persons(hass, home, user_ids["admin"])

    if not hass.config_entries.async_entries(DOMAIN):
        hass.async_create_task(
            hass.config_entries.flow.async_init(
                DOMAIN, context={"source": SOURCE_IMPORT}, data={"title": home.name}
            )
        )

    async def finish(hass: HomeAssistant) -> None:
        """Everything is loaded: add the bridge, fix IDs and report to dev/run.py."""
        missing: list[str] = []
        try:
            if home.bridge:
                missing += await hue.async_setup_bridge(hass, home)
            # Registry changes reach the entities a moment later, and Assist has just
            # marked what it may see. Renaming before that arrived trips Home Assistant.
            await asyncio.sleep(0.1)
            missing += places.async_adopt_yaml_entities(hass, home)
            entries = hass.config_entries.async_entries(DOMAIN)
            if not entries or entries[0].state is not ConfigEntryState.LOADED:
                missing.append("demo_home config entry")
        except Exception as error:  # dev/run.py has to hear about it
            _LOGGER.exception("The demo home is incomplete")
            missing.append(f"{type(error).__name__}: {error}")
        report = {"missing": missing, "bridge": home.bridge}
        ready = Path(hass.config.path("ready.json"))
        temporary = ready.with_suffix(".tmp")
        await hass.async_add_executor_job(temporary.write_text, json.dumps(report), "utf-8")
        await hass.async_add_executor_job(temporary.replace, ready)

    async_at_started(hass, finish)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    places.async_create_devices(hass, hass.data[DOMAIN].home, entry.entry_id)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
