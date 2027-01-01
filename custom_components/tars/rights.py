"""Who may see and switch what. The rights are those of Home Assistant, TARS has none of its own."""

from __future__ import annotations

from collections.abc import Iterable

from homeassistant.auth.models import User
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ


# an automation, which has nobody behind it and may see everything but the cameras
EVERYTHING = User(None, None, is_owner=True, is_active=True, system_generated=True)  # type: ignore[arg-type]


def may(user: User, entity_id: str, policy: str = POLICY_READ) -> bool:
    return user.is_admin or user.permissions.check_entity(entity_id, policy)


def may_control(user: User, entity_ids: Iterable[str]) -> bool:
    """Whether this person may control at least one of these. Administrators may in any case."""
    return user.is_admin or any(may(user, entity_id, POLICY_CONTROL) for entity_id in entity_ids)
