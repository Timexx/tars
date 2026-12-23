"""Invented users with random passwords, stored only in login.json (mode 600)."""

from __future__ import annotations

import json
import os
import secrets
from datetime import timedelta
from pathlib import Path

from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.auth.models import TOKEN_TYPE_LONG_LIVED_ACCESS_TOKEN
from homeassistant.components.frontend import storage as frontend_storage
from homeassistant.core import HomeAssistant

USERS = (("admin", "demo", GROUP_ID_ADMIN), ("visitor", "visitor", GROUP_ID_USER))


def _write_private(path: Path, content: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.unlink(missing_ok=True)
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as stream:
        stream.write(content)
    temporary.replace(path)


async def async_ensure_users(hass: HomeAssistant, login_file: Path, url: str, language: str) -> dict[str, str]:
    """Create both users once. Returns their Home Assistant user IDs by role."""
    existing = {user.name: user for user in await hass.auth.async_get_users() if not user.system_generated}
    stored = None
    if await hass.async_add_executor_job(login_file.is_file):
        stored = json.loads(await hass.async_add_executor_job(login_file.read_text, "utf-8"))
    if stored and all(name in existing for _, name, _ in USERS):
        if stored["url"] != url:  # another --port than last time
            stored["url"] = url
            await hass.async_add_executor_job(_write_private, login_file, json.dumps(stored, indent=2) + "\n")
        return {role: existing[name].id for role, name, _ in USERS}

    provider = next(p for p in hass.auth.auth_providers if p.type == "homeassistant")
    await provider.async_initialize()
    for _, name, _ in USERS:  # an interrupted first start
        if name in existing:
            await hass.auth.async_remove_user(existing[name])

    login: dict = {"url": url}
    ids: dict[str, str] = {}
    for role, name, group in USERS:
        password = secrets.token_urlsafe(18)
        user = await hass.auth.async_create_user(name, group_ids=[group])
        await provider.async_add_auth(name, password)
        credentials = await provider.async_get_or_create_credentials({"username": name})
        await hass.auth.async_link_user(user, credentials)
        refresh = await hass.auth.async_create_refresh_token(
            user,
            client_name="demo home tests",
            token_type=TOKEN_TYPE_LONG_LIVED_ACCESS_TOKEN,
            access_token_expiration=timedelta(days=3650),
        )
        login[role] = {"username": name, "password": password, "token": hass.auth.async_create_access_token(refresh)}
        ids[role] = user.id

        # The interface follows --lang, whatever the browser asks for.
        store = await frontend_storage.async_user_store(hass, user.id)
        await store.async_set_item(
            "language",
            {
                "language": language,
                "number_format": "language",
                "time_format": "language",
                "date_format": "language",
                "first_weekday": "language",
                "time_zone": "server",
            },
        )
    login["token"] = login["admin"]["token"]
    await hass.async_add_executor_job(_write_private, login_file, json.dumps(login, indent=2) + "\n")
    return ids
