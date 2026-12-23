"""The phones of a person: where a message can be sent."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import slugify

type Platform = Literal["ios", "android", "other"]

COMPANION = "mobile_app"


@dataclass(frozen=True, slots=True)
class Phone:
    """A phone that can be reached. `service` is its name among the notify actions."""

    service: str
    platform: Platform
    name: str


@callback
def phones_of(hass: HomeAssistant, person: str) -> list[Phone]:
    """The phones of a person, given by registry id or entity id. Only those with a notify action."""
    entry = er.async_get(hass).async_get(person)
    state = hass.states.get(entry.entity_id if entry else person)
    if state is None or state.domain != "person":
        return []
    phones: dict[str, Phone] = {}
    for tracker in state.attributes.get("device_trackers") or []:
        if phone := _phone(hass, tracker):
            phones.setdefault(phone.service, phone)
    return list(phones.values())


@callback
def _phone(hass: HomeAssistant, tracker: str) -> Phone | None:
    entry = er.async_get(hass).async_get(tracker)
    device = dr.async_get(hass).async_get(entry.device_id) if entry and entry.device_id else None
    state = hass.states.get(tracker)
    label = (device and (device.name_by_user or device.name)) or (state.name if state else tracker)
    # which registration the companion app's integration has behind each of its actions
    notify = (hass.data.get(COMPANION) or {}).get("notify")
    targets: dict[str, str] | None = getattr(notify, "registered_targets", None)

    app = hass.config_entries.async_get_entry(entry.config_entry_id) if entry and entry.config_entry_id else None
    if app is not None and app.domain == COMPANION:
        # Home Assistant builds the action from the name the app registered with, not from a name given later
        service = slugify(f"{COMPANION}_{app.data.get('device_name') or app.title}")
        # Two registrations with one name share one action, and it reaches only one of them. Never send to the other.
        if targets is not None and targets.get(service) != app.data.get("webhook_id"):
            return None
        if not hass.services.has_service("notify", service):
            return None
        return Phone(service, _platform(app.data), label)

    names = (device.name if device else None, tracker.partition(".")[2], state.name if state else None)
    for name in filter(None, names):
        service = slugify(f"{COMPANION}_{name}")
        # an action of the companion app belongs to its own registration, not to a tracker that shares the name
        if hass.services.has_service("notify", service) and service not in (targets or {}):
            return Phone(service, "other", label)
    return None


def _platform(registration: Mapping[str, Any]) -> Platform:
    app_id = str(registration.get("app_id", ""))
    system = str(registration.get("os_name", "")).lower()
    if app_id.startswith("io.homeassistant.companion") or system == "android":
        return "android"
    if app_id.startswith("io.robbie.") or registration.get("manufacturer") == "Apple":
        return "ios"
    return "ios" if system in ("ios", "ipados", "macos") else "other"
