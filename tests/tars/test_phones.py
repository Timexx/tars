"""The phones of a person. The notify actions of the companion app are built with Home Assistant's own code."""

from __future__ import annotations

from typing import Any

import pytest

from homeassistant.components.notify.legacy import BaseNotificationService
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.tars.phones import Phone, phones_of

ANDROID = {"app_id": "io.homeassistant.companion.android", "os_name": "Android", "manufacturer": "Invented"}
IPHONE = {"app_id": "io.robbie.HomeAssistant", "os_name": "iOS", "manufacturer": "Apple"}


class Companion(BaseNotificationService):
    """Home Assistant's notify base with the registrations as targets, as the companion app's integration does it."""

    def __init__(self) -> None:
        self.registrations: dict[str, str] = {}

    @property
    def targets(self) -> dict[str, str]:
        return self.registrations

    async def async_send_message(self, message: str, **kwargs: Any) -> None:
        """Nothing leaves the test."""


class App:
    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.notify = Companion()
        hass.data["mobile_app"] = {"notify": self.notify}

    async def async_setup(self) -> None:
        await self.notify.async_setup(self.hass, "mobile_app", "mobile_app")

    async def register(self, name: str, kind: dict[str, str], *, push: bool = True) -> str:
        """A registration as the integration stores it. Returns its device tracker."""
        hook = f"hook_{len(self.hass.config_entries.async_entries('mobile_app'))}"
        entry = ConfigEntry(
            data={**kind, "device_name": name, "webhook_id": hook},
            discovery_keys={},
            domain="mobile_app",
            minor_version=1,
            options={},
            source="registration",
            subentries_data=(),
            title=name,
            unique_id=hook,
            version=1,
        )
        self.hass.config_entries._entries[entry.entry_id] = entry
        device = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("mobile_app", hook)},
            manufacturer=kind["manufacturer"],
            name=name,
        )
        tracker = er.async_get(self.hass).async_get_or_create(
            "device_tracker", "mobile_app", hook, config_entry=entry, device_id=device.id, object_id_base=name
        )
        if push:
            self.notify.registrations[name] = hook
        await self.notify.async_register_services()
        return tracker.entity_id


def person(hass: HomeAssistant, name: str, *trackers: str) -> str:
    """A person as Home Assistant shows one. Returns its registry id."""
    entry = er.async_get(hass).async_get_or_create("person", "person", name, object_id_base=name)
    hass.states.async_set(entry.entity_id, "home", {"device_trackers": list(trackers)})
    return entry.id


@pytest.fixture
async def app(hass: HomeAssistant) -> App:
    app = App(hass)
    await app.async_setup()
    return app


@pytest.mark.parametrize(
    ("kind", "platform"),
    [
        (IPHONE, "ios"),
        (ANDROID, "android"),
        ({"app_id": "io.robbie.HomeAssistant", "os_name": "macOS", "manufacturer": "Apple"}, "ios"),
        ({"app_id": "other.app", "os_name": "Sailfish", "manufacturer": "Invented"}, "other"),
    ],
)
async def test_companion_phone(hass: HomeAssistant, app: App, kind: dict[str, str], platform: str) -> None:
    tracker = await app.register("Sam's Phone", kind)
    sam = person(hass, "sam", tracker)

    expected = [Phone("mobile_app_sam_s_phone", platform, "Sam's Phone")]
    assert phones_of(hass, sam) == expected
    assert phones_of(hass, "person.sam") == expected
    assert hass.services.has_service("notify", "mobile_app_sam_s_phone")


async def test_a_new_name_in_home_assistant_does_not_change_the_action(hass: HomeAssistant, app: App) -> None:
    tracker = await app.register("Robin phone", IPHONE)
    robin = person(hass, "robin", tracker)
    device_id = er.async_get(hass).async_get(tracker).device_id
    dr.async_get(hass).async_update_device(device_id, name_by_user="Old faithful")

    assert phones_of(hass, robin) == [Phone("mobile_app_robin_phone", "ios", "Old faithful")]


async def test_only_actions_that_exist(hass: HomeAssistant, app: App) -> None:
    no_push = await app.register("Tablet", ANDROID, push=False)
    sam = person(hass, "sam", no_push, "device_tracker.gone", "device_tracker.router_thing")

    assert phones_of(hass, sam) == []


async def test_two_phones_with_one_name_never_get_each_others_messages(hass: HomeAssistant, app: App) -> None:
    first = await app.register("Phone", IPHONE)
    # the integration keys its targets by name: the later registration takes the action over
    second = await app.register("Phone", IPHONE)
    sam, robin = person(hass, "sam", first), person(hass, "robin", second)

    assert phones_of(hass, sam) == []
    assert [phone.service for phone in phones_of(hass, robin)] == ["mobile_app_phone"]


async def test_a_tracker_that_shares_the_name_gets_no_companion_action(hass: HomeAssistant, app: App) -> None:
    await app.register("Phone", IPHONE)
    router = er.async_get(hass).async_get_or_create("device_tracker", "router", "aa", object_id_base="phone")
    robin = person(hass, "robin", router.entity_id)

    assert phones_of(hass, robin) == []


async def test_several_phones_and_twice_the_same(hass: HomeAssistant, app: App) -> None:
    one, two = await app.register("Phone one", IPHONE), await app.register("Phone two", ANDROID)
    sam = person(hass, "sam", one, two, one)

    assert [phone.platform for phone in phones_of(hass, sam)] == ["ios", "android"]


@pytest.mark.parametrize("registry", [True, False])
async def test_tracker_of_another_integration(hass: HomeAssistant, registry: bool) -> None:
    """The invented home has notify actions without the companion app's integration."""

    async def nothing(call: ServiceCall) -> None:
        pass

    hass.services.async_register("notify", "mobile_app_sam_phone", nothing)
    if registry:
        er.async_get(hass).async_get_or_create("device_tracker", "demo_home", "sam_phone", object_id_base="sam_phone")
    hass.states.async_set("device_tracker.sam_phone", "home", {"friendly_name": "Sam phone"})
    hass.states.async_set("person.sam", "home", {"device_trackers": ["device_tracker.sam_phone"]})

    assert phones_of(hass, "person.sam") == [Phone("mobile_app_sam_phone", "other", "Sam phone")]


async def test_action_named_after_the_device(hass: HomeAssistant) -> None:
    async def nothing(call: ServiceCall) -> None:
        pass

    hass.services.async_register("notify", "mobile_app_phone_for_travel", nothing)
    entry = ConfigEntry(
        data={}, discovery_keys={}, domain="other", minor_version=1, options={}, source="user",
        subentries_data=(), title="Other", unique_id="other", version=1,
    )  # fmt: skip
    hass.config_entries._entries[entry.entry_id] = entry
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("other", "1")}, name="Phone for travel"
    )
    tracker = er.async_get(hass).async_get_or_create(
        "device_tracker", "other", "1", config_entry=entry, device_id=device.id
    )
    sam = person(hass, "sam", tracker.entity_id)

    assert phones_of(hass, sam) == [Phone("mobile_app_phone_for_travel", "other", "Phone for travel")]


@pytest.mark.parametrize("who", ["person.nobody", "device_tracker.x", "abc123", ""])
async def test_nobody(hass: HomeAssistant, who: str) -> None:
    hass.states.async_set("device_tracker.x", "home", {"device_trackers": ["device_tracker.x"]})
    assert phones_of(hass, who) == []


async def test_person_without_phones(hass: HomeAssistant) -> None:
    hass.states.async_set("person.sam", "home")
    assert phones_of(hass, "person.sam") == []
