"""TARS in the sidebar, and the reminder that leads back to a setup that isn't finished.

The files of the interface can be loaded without signing in, as with every integration. They never contain anything
about the home, that only comes over the signed-in connection (websocket.py and home.py).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from homeassistant.components import frontend, persistent_notification
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .store import SettingsStore

FILES = Path(__file__).parent / "www"
URL = f"/{DOMAIN}_files"
WEB_COMPONENT = "tars-panel"
# the settings for administrators, and the home for everybody
SETTINGS_PATH = f"{DOMAIN}-settings"
HOME_PATH = DOMAIN
HOME_COMPONENT = "tars-app"
NOTICE = f"{DOMAIN}_setup"
SERVED = f"{DOMAIN}_served"

# in the language of TARS: once it is set up, and before
SIDEBAR = {"en": ("TARS settings", "Set up TARS"), "de": ("TARS einstellen", "TARS einrichten")}
REMINDER = {
    "en": ("Continue setting up TARS", "TARS remembers every step. [Continue here](/tars-settings)"),
    "de": ("Einrichtung von TARS fortsetzen", "TARS merkt sich jeden Schritt. [Hier geht es weiter](/tars-settings)"),
}

LOST = {
    "en": ("Please have a look", "TARS had replaced these and couldn't switch them on again: {}"),
    "de": ("Bitte sieh kurz nach", "Diese hatte TARS abgelöst und konnte sie nicht wieder einschalten: {}"),
}


def _fingerprint() -> str:
    """Changes with every new build, so no browser and no proxy shows an old one."""
    return hashlib.sha256((FILES / "tars.js").read_bytes()).hexdigest()[:12]


async def async_serve(hass: HomeAssistant) -> str:
    """Make the files available. The address of a path can't be taken back, so it happens once."""
    if SERVED not in hass.data:
        await hass.http.async_register_static_paths([StaticPathConfig(URL, str(FILES), False)])
        hass.data[SERVED] = True
    return f"{URL}/tars.js?{await hass.async_add_executor_job(_fingerprint)}"


def _custom(component: str, module: str) -> dict[str, object]:
    return {
        "_panel_custom": {
            "name": component,
            "module_url": module,
            "embed_iframe": False,
            "trust_external": False,
            "handle_safe_area": True,
        }
    }


@callback
def async_show_home(hass: HomeAssistant, store: SettingsStore, module: str) -> None:
    """The home for everybody appears once TARS is started. Never changed afterwards, so an open one stays as it is."""
    if not store.started or frontend.async_panel_exists(hass, HOME_PATH):
        return
    frontend.async_register_built_in_panel(
        hass,
        component_name="custom",
        sidebar_title="TARS",
        sidebar_icon="mdi:home-lightbulb-outline",
        frontend_url_path=HOME_PATH,
        config=_custom(HOME_COMPONENT, module),
        require_admin=False,
    )


@callback
def async_show(hass: HomeAssistant, store: SettingsStore, module: str) -> None:
    """Show the settings in the sidebar, in the language of TARS and with the name that fits."""
    language = store.language or ("de" if hass.config.language.startswith("de") else "en")
    done = store.started
    frontend.async_register_built_in_panel(
        hass,
        component_name="custom",
        sidebar_title=SIDEBAR[language][0 if done else 1],
        sidebar_icon="mdi:home-edit-outline" if done else "mdi:home-lightbulb-outline",
        frontend_url_path=SETTINGS_PATH,
        config=_custom(WEB_COMPONENT, module),
        require_admin=True,
        update=True,
    )
    begun = store.settings is not None or store.place.get("page") != "language"
    if begun and not done:
        title, message = REMINDER[language]
        persistent_notification.async_create(hass, message, title, NOTICE)
    else:
        persistent_notification.async_dismiss(hass, NOTICE)


@callback
def async_hide(hass: HomeAssistant) -> None:
    for path in (SETTINGS_PATH, HOME_PATH):
        frontend.async_remove_panel(hass, path, warn_if_unknown=False)
    persistent_notification.async_dismiss(hass, NOTICE)


@callback
def async_tell_lost(hass: HomeAssistant, store: SettingsStore, names: list[str]) -> None:
    """Name what TARS had switched off and could not bring back, because somebody has to know."""
    if names:
        title, message = LOST[store.language or "en"]
        persistent_notification.async_create(hass, message.format(", ".join(names)), title, f"{DOMAIN}_lost")
