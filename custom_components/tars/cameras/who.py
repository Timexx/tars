"""Who may see the cameras. The one place that decides it: every command and every address asks here, every time."""

from __future__ import annotations

from collections.abc import Iterable

from homeassistant.auth.models import User
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from ..store import SettingsStore


class Refused(Exception):
    """Not possible right now. `why` is the code of the error the page gets."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


@callback
def users_of(hass: HomeAssistant, people: Iterable[str]) -> set[str]:
    """The users behind these persons, given by registry id or entity id as in the settings."""
    registry = er.async_get(hass)
    found: set[str] = set()
    for person in people:
        entry = registry.async_get(person)
        state = hass.states.get(entry.entity_id if entry else person)
        if state and state.domain == "person" and (user_id := state.attributes.get("user_id")):
            found.add(user_id)
    return found


@callback
def may_watch(hass: HomeAssistant, store: SettingsStore, user: User | None) -> bool:
    """Live pictures, reports and recordings: administrators, and the people chosen in the settings.

    Nobody while the cameras are off. And no user that Home Assistant has made for itself: an add-on is not a person.
    """
    if user is None or not user.is_active or user.system_generated:
        return False
    settings = store.settings
    if settings is None or not store.started or not settings["features"]["camera"]:
        return False
    return user.is_admin or user.id in users_of(hass, settings["options"]["camera"]["people"])


@callback
def may_keep(hass: HomeAssistant, store: SettingsStore, user: User | None) -> bool:
    """Delete, export, storage: administrators only."""
    return user is not None and user.is_admin and may_watch(hass, store, user)
