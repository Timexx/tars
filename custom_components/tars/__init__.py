"""TARS: one calm place for the whole home. How it is built: docs/architecture.md."""

from __future__ import annotations

from functools import partial

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.hass_dict import HassKey

from . import home, hue, panel, services, websocket
from .cameras import commands, views
from .const import DOMAIN
from .extras import async_register_extra
from .extras import commands as extra_commands
from .extras import views as extra_views
from .features import camera
from .features.guests import PAGE, STORE
from .guests import door, hosts
from .runtime import Tars, TarsConfigEntry
from .scenes import STORE as SCENES
from .store import Memory, SettingsStore

__all__ = ["async_register_extra"]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SCENE, Platform.SENSOR, Platform.SWITCH]
# the door for guests. Registered once, who is behind it changes with every reload.
DOOR: HassKey[door.Door] = HassKey(f"{DOMAIN}_door")
# the same for photos and videos of the cameras
FILES: HassKey[views.Files] = HassKey(f"{DOMAIN}_camera_files")
# and for the files of extras
EXTRAS: HassKey[extra_views.Files] = HassKey(f"{DOMAIN}_extra_files")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Actions and commands exist for as long as Home Assistant runs, even while TARS is being reloaded."""
    services.async_register(hass)
    websocket.async_register(hass)
    home.async_register(hass)
    hue.async_register(hass)
    hosts.async_register(hass)
    commands.async_register(hass)
    extra_commands.async_register(hass)
    files = await hass.async_add_executor_job(door.load_files)
    hass.data[PAGE] = "index" in files and "app" in files
    # None only where there is no web server at all, as in tests
    if hass.http is not None:
        hass.data[DOOR] = guest_door = door.Door(hass, files)
        guest_door.register(hass.http.app)
        hass.data[FILES] = files_of_cameras = views.Files(hass)
        files_of_cameras.register(hass.http.app)
        hass.data[EXTRAS] = files_of_extras = extra_views.Files(hass)
        files_of_extras.register(hass.http.app)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: TarsConfigEntry) -> bool:
    entry.runtime_data = tars = await Tars.async_create(hass)
    module = await panel.async_serve(hass)
    await tars.async_start()
    entry.async_on_unload(tars.async_stop)
    # only now, with the store of the guests read, may the door open
    if guest_door := hass.data.get(DOOR):
        guest_door.house = tars.features["guests"]  # type: ignore[assignment]
        entry.async_on_unload(partial(setattr, guest_door, "house", None))
    if files := hass.data.get(FILES):
        files.camera = tars.features["camera"]  # type: ignore[assignment]
        entry.async_on_unload(partial(setattr, files, "camera", None))
    if extras := hass.data.get(EXTRAS):
        extras.shelf = tars.extras
        entry.async_on_unload(partial(setattr, extras, "shelf", None))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # who has the home open stays subscribed, and hears that TARS is gone while it is reloaded
    hass.data[home.DATA].follow(tars)
    entry.async_on_unload(partial(hass.data[home.DATA].follow, None))

    shown: tuple[bool, bool, str | None] | None = None

    @callback
    def show() -> None:
        """Only when something in the sidebar changes, and never in the middle of a page.

        Home Assistant builds an open panel anew when its entry in the sidebar changes. So the first page and the
        last one of the setup stay as they are until the person moves on. The entry for everybody is a second one,
        it can appear with the start without touching the open page.
        """
        nonlocal shown
        store, page = tars.store, tars.store.place["page"]
        panel.async_show_home(hass, store, module)
        if shown is not None and page in ("language", "done"):
            return
        now = (store.started, page == "language", store.language)
        if now != shown:
            shown = now
            panel.async_show(hass, store, module)

    show()
    entry.async_on_unload(tars.store.async_listen(show))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TarsConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        panel.async_hide(hass)
        if entry.disabled_by:  # switched off by a person, not just reloaded
            tars = entry.runtime_data
            await tars.start_page.async_take_back()
            panel.async_tell_lost(hass, tars.store, await tars.others.async_give_back())
            await tars.memory.async_flush()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: TarsConfigEntry) -> None:
    """Switch on again what TARS had replaced, then leave nothing behind."""
    tars = await Tars.async_create(hass)
    panel.async_tell_lost(hass, tars.store, await tars.others.async_give_back())
    await tars.start_page.async_take_back()
    await tars.ai.async_close()
    await tars.extras.async_remove()
    await tars.hue.async_remove()
    await tars.memory.async_flush()
    await SettingsStore(hass).async_remove()
    await Memory(hass).async_remove()
    await camera.async_remove(hass, tars.store.language)
    await Store(hass, 1, STORE).async_remove()
    await Store(hass, 1, SCENES).async_remove()
