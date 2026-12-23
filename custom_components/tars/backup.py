"""A backup before something changes."""

from __future__ import annotations

from homeassistant.core import HomeAssistant


async def async_backup(hass: HomeAssistant) -> None:
    """Home Assistant without its history, encrypted like all other backups if a key is set. Raises if it fails."""
    from homeassistant.components.backup import async_get_manager

    manager = async_get_manager(hass)
    await manager.async_create_backup(
        agent_ids=[next(iter(manager.local_backup_agents))],
        include_addons=None,
        include_all_addons=False,
        include_database=False,
        include_folders=None,
        include_homeassistant=True,
        name="TARS",
        password=manager.config.data.create_backup.password,
    )
