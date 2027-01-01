"""Layer 5: who is told what, how loud, and what happens when a phone fails."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.tars.layers import messages as module
from custom_components.tars.layers.messages import Button, MessagesLayer, is_quiet, payload
from custom_components.tars.phones import Phone
from custom_components.tars.store import Memory, SettingsStore

BERLIN = ZoneInfo("Europe/Berlin")


class Phones:
    """Invented persons, their phones and what arrived there."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.arrived: list[tuple[str, dict[str, Any]]] = []
        self.failing: set[str] = set()
        self.hanging: set[str] = set()

    def person(self, name: str, phones: int = 1) -> str:
        """Returns the registry id, which is what the settings use."""
        entry = er.async_get(self.hass).async_get_or_create("person", "person", name, object_id_base=name)
        trackers = []
        for number in range(phones):
            phone = name if number == 0 else f"{name}_{number}"
            trackers.append(f"device_tracker.{phone}")
            self.hass.states.async_set(trackers[-1], "home")
            self.hass.services.async_register("notify", f"mobile_app_{phone}", self._receive)
        self.hass.states.async_set(entry.entity_id, "home", {"device_trackers": trackers})
        return entry.id

    async def _receive(self, call: ServiceCall) -> None:
        phone = call.service.removeprefix("mobile_app_")
        if phone in self.failing:
            raise HomeAssistantError("not connected")
        if phone in self.hanging:
            await asyncio.Event().wait()
        self.arrived.append((phone, dict(call.data)))

    @property
    def who(self) -> list[str]:
        return sorted(phone for phone, _ in self.arrived)


class Home:
    def __init__(self, hass: HomeAssistant, settings: dict[str, Any]) -> None:
        self.hass, self.settings = hass, settings
        self.phones = Phones(hass)
        self.sam, self.robin = self.phones.person("sam"), self.phones.person("robin")
        settings["messages"]["people"] = {self.sam: ["danger", "urgent", "normal"], self.robin: ["danger", "urgent"]}
        self.store, self.memory = SettingsStore(hass), Memory(hass)
        self.layer = MessagesLayer(hass, self.store, self.memory)

    async def save(self) -> None:
        await self.store.async_save(self.settings, self.store.revision)

    async def notify(self, level: str, message: str = "Washing is done", **kwargs: Any) -> dict[str, list[str]]:
        return await self.layer.async_notify(level, message, **kwargs)


@pytest.fixture
async def home(hass: HomeAssistant, settings: dict[str, Any]):
    home = Home(hass, settings)
    await home.layer.async_start()
    await home.save()
    yield home
    await home.layer.async_stop()


def notes(hass: HomeAssistant) -> dict[str, Any]:
    return persistent_notification._async_get_or_create_notifications(hass)


async def test_nothing_before_the_first_settings(hass: HomeAssistant, settings: dict[str, Any]) -> None:
    home = Home(hass, settings)
    with pytest.raises(ServiceValidationError) as error:
        await home.notify("danger")
    assert (error.value.translation_domain, error.value.translation_key) == ("tars", "not_ready")
    assert home.phones.arrived == [] and home.layer.items == []


@pytest.mark.parametrize(
    ("level", "expected"),
    [("danger", ["robin", "sam"]), ("urgent", ["robin", "sam"]), ("normal", ["sam"]), ("quiet", [])],
)
async def test_each_person_chooses(home: Home, level: str, expected: list[str]) -> None:
    result = await home.notify(level)

    assert home.phones.who == expected
    assert result == {"sent": [getattr(home, name) for name in sorted(expected, reverse=True)], "failed": []}


async def test_message_without_a_phone_stays_in_tars(hass: HomeAssistant, home: Home, clock) -> None:
    await home.notify("quiet", "Battery is low", title="Door", tag="battery")

    [item] = home.layer.items
    assert datetime.fromisoformat(item.pop("at")) == clock.now
    assert item.pop("id")
    assert item == {
        "level": "quiet",
        "title": "Door",
        "message": "Battery is low",
        "tag": "battery",
        "failed": [],
        "sent": [],
    }
    assert home.layer.state == "1" and home.layer.attributes == {}
    assert notes(hass) == {}


@pytest.mark.parametrize("by", ["id", "entity_id"])
async def test_named_people(home: Home, by: str) -> None:
    robin = home.robin if by == "id" else "person.robin"

    assert await home.notify("urgent", people=[robin, robin]) == {"sent": [home.robin], "failed": []}
    assert home.phones.who == ["robin"]


async def test_named_people_still_choose_their_levels_except_danger(home: Home) -> None:
    assert await home.notify("normal", people=[home.robin]) == {"sent": [], "failed": []}
    assert home.phones.arrived == []

    home.settings["messages"]["people"][home.robin] = []
    await home.save()
    assert await home.notify("danger", people=["person.robin"]) == {"sent": [home.robin], "failed": []}
    assert home.phones.who == ["robin"]


@pytest.mark.parametrize("who", ["person.nobody", "light.lamp", "abc"])
async def test_unknown_person(home: Home, who: str) -> None:
    with pytest.raises(ServiceValidationError) as error:
        await home.notify("danger", people=[home.sam, who])
    assert error.value.translation_key == "unknown_person"
    assert error.value.translation_placeholders == {"person": who}
    assert home.phones.arrived == [] and home.layer.items == []


async def test_a_person_who_is_not_in_the_settings(home: Home) -> None:
    alex = home.phones.person("alex")

    assert await home.notify("normal", people=["person.alex"]) == {"sent": [], "failed": []}
    assert await home.notify("danger", people=["person.alex"]) == {"sent": [alex], "failed": []}


async def test_danger_that_nobody_chose_reaches_everybody_with_a_phone(hass: HomeAssistant, home: Home) -> None:
    alex = home.phones.person("alex")
    home.phones.person("kim", phones=0)
    home.settings["messages"]["people"] = {home.sam: [], home.robin: ["normal"]}
    await home.save()

    result = await home.notify("danger")

    assert home.phones.who == ["alex", "robin", "sam"]
    assert sorted(result["sent"]) == sorted([home.sam, home.robin, alex]) and result["failed"] == []
    assert notes(hass) == {}


async def test_danger_with_nobody_at_all_in_the_settings(home: Home) -> None:
    home.settings["messages"]["people"] = {}
    await home.save()

    await home.notify("danger")

    assert home.phones.who == ["robin", "sam"]


async def test_danger_when_the_chosen_one_has_no_phone(hass: HomeAssistant, home: Home) -> None:
    kim = home.phones.person("kim", phones=0)
    home.settings["messages"]["people"] = {kim: ["danger"], home.sam: []}
    await home.save()

    result = await home.notify("danger")

    assert home.phones.who == ["robin", "sam"]
    assert result["failed"] == [kim]
    assert home.layer.items[0]["failed"] == [kim]


async def test_danger_when_the_phone_of_the_chosen_one_fails(home: Home) -> None:
    home.settings["messages"]["people"] = {home.sam: ["danger"], home.robin: []}
    await home.save()
    home.phones.failing = {"sam"}

    assert await home.notify("danger") == {"sent": [home.robin], "failed": [home.sam]}


@pytest.mark.parametrize("why", ["no phones", "all fail"])
async def test_danger_that_reaches_no_phone_becomes_a_notification(hass: HomeAssistant, home: Home, why: str) -> None:
    if why == "no phones":
        for name in ("sam", "robin"):
            hass.services.async_remove("notify", f"mobile_app_{name}")
    else:
        home.phones.failing = {"sam", "robin"}

    result = await home.notify("danger", "Smoke in the hallway")

    assert result["sent"] == [] and sorted(result["failed"]) == sorted([home.sam, home.robin])
    [item] = home.layer.items
    [note] = notes(hass).values()
    assert (note["message"], note["title"]) == ("Smoke in the hallway", "TARS")

    await home.layer.async_dismiss(item["id"])
    assert notes(hass) == {} and home.layer.items == []


async def test_other_levels_never_become_a_notification(hass: HomeAssistant, home: Home) -> None:
    home.phones.failing = {"sam", "robin"}

    await home.notify("urgent")

    assert notes(hass) == {} and home.phones.arrived == []


async def test_one_phone_fails(home: Home, caplog: pytest.LogCaptureFixture) -> None:
    home.phones.failing = {"sam"}

    result = await home.notify("urgent", "Window is open", title="Kitchen")

    assert result == {"sent": [home.robin], "failed": [home.sam]}
    assert home.phones.who == ["robin"]
    assert home.layer.items[0]["failed"] == [home.sam]
    ours = [record.getMessage() for record in caplog.records if record.name == module.__name__]
    assert ours and "HomeAssistantError" in ours[0]
    for secret in ("sam", "robin", "Window", "Kitchen"):
        assert not any(secret in line for line in ours)


async def test_one_phone_hangs(home: Home, clock) -> None:
    home.phones.hanging = {"sam"}
    # not a task of Home Assistant, or letting time pass would wait for it
    sending = asyncio.create_task(home.notify("urgent"))
    await clock.on(seconds=1)

    assert home.phones.who == ["robin"]  # the other one is not kept waiting
    assert [item["failed"] for item in home.layer.items] == [[]]  # already visible in TARS
    # the limit is ten seconds. The time a slow computer needs for this counts as well, so not up to the last moment
    await clock.on(seconds=6)
    assert not sending.done()
    await clock.on(seconds=4)

    assert await sending == {"sent": [home.robin], "failed": [home.sam]}
    assert home.layer.items[0]["failed"] == [home.sam]


async def test_one_of_two_phones_is_enough(home: Home) -> None:
    alex = home.phones.person("alex", phones=2)
    home.settings["messages"]["people"] = {alex: ["urgent"]}
    await home.save()
    home.phones.failing = {"alex"}

    assert await home.notify("urgent") == {"sent": [alex], "failed": []}
    assert home.phones.who == ["alex_1"]


async def test_a_shared_phone_rings_once(hass: HomeAssistant, home: Home) -> None:
    hass.states.async_set("person.robin", "home", {"device_trackers": ["device_tracker.sam"]})

    result = await home.notify("urgent")

    assert home.phones.who == ["sam"]
    assert result["sent"] == [home.sam, home.robin]


@pytest.mark.parametrize(
    ("start", "quiet"),
    [
        (datetime(2026, 6, 10, 22, 14, 59, tzinfo=BERLIN), False),
        (datetime(2026, 6, 10, 22, 15, 0, tzinfo=BERLIN), True),
        (datetime(2026, 6, 11, 0, 0, 0, tzinfo=BERLIN), True),
        (datetime(2026, 6, 11, 6, 29, 59, tzinfo=BERLIN), True),
        (datetime(2026, 6, 11, 6, 30, 0, tzinfo=BERLIN), False),
    ],
)
async def test_quiet_hours_of_the_home(monkeypatch: pytest.MonkeyPatch, home: Home, quiet: bool) -> None:
    """The local time of the home counts, to the second."""
    monkeypatch.setattr(module, "phones_of", lambda hass, person: [Phone("mobile_app_sam", "ios", "Sam")])
    assert home.settings["messages"]["quiet"] == {"from": 1335, "to": 390}

    await home.notify("normal")
    await home.notify("urgent")

    assert [data.get("data") for _, data in home.phones.arrived] == [HUSH if quiet else None, SOON]


@pytest.mark.parametrize(
    ("window", "time", "quiet"),
    [
        ((60, 120), "00:59", False),
        ((60, 120), "01:00", True),
        ((60, 120), "01:59", True),
        ((60, 120), "02:00", False),
        ((1335, 390), "22:14", False),
        ((1335, 390), "22:15", True),
        ((1335, 390), "23:59", True),
        ((1335, 390), "00:00", True),
        ((1335, 390), "06:29", True),
        ((1335, 390), "06:30", False),
        ((1335, 390), "12:00", False),
        ((0, 0), "00:00", False),
        ((600, 600), "10:00", False),
        ((0, 1439), "23:59", False),
        ((1439, 0), "23:59", True),
        ((1439, 0), "00:00", False),
    ],
)
def test_quiet_hours(window: tuple[int, int], time: str, quiet: bool) -> None:
    now = datetime.fromisoformat(f"2026-06-10T{time}:00")
    assert is_quiet({"from": window[0], "to": window[1]}, now) is quiet


CRITICAL = {"push": {"sound": {"name": "default", "critical": 1, "volume": 1.0}, "interruption-level": "critical"}}
SOON = {"push": {"interruption-level": "time-sensitive"}}
HUSH = {"push": {"sound": "none", "interruption-level": "passive"}}
ALARM = {"channel": "alarm_stream", "importance": "high", "ttl": 0, "priority": "high"}
URGENT = {"channel": "TARS: Urgent", "importance": "high", "ttl": 0, "priority": "high"}
NORMAL = {"channel": "TARS: Messages", "importance": "default"}
SILENT = {"channel": "TARS: Quiet hours", "importance": "low"}
EXPECTED: dict[tuple[str, bool, str], dict[str, Any]] = {
    ("danger", False, "ios"): CRITICAL,
    ("danger", True, "ios"): CRITICAL,
    ("urgent", False, "ios"): SOON,
    ("urgent", True, "ios"): SOON,
    ("normal", False, "ios"): {},
    ("normal", True, "ios"): HUSH,
    ("quiet", False, "ios"): HUSH,
    ("quiet", True, "ios"): HUSH,
    ("danger", False, "android"): ALARM,
    ("danger", True, "android"): ALARM,
    ("urgent", False, "android"): URGENT,
    ("urgent", True, "android"): URGENT,
    ("normal", False, "android"): NORMAL,
    ("normal", True, "android"): SILENT,
    ("quiet", False, "android"): SILENT,
    ("quiet", True, "android"): SILENT,
    **{(level, quiet, "other"): {} for level in ("danger", "urgent", "normal", "quiet") for quiet in (False, True)},
}


@pytest.mark.parametrize("title", [None, "Title"])
@pytest.mark.parametrize("tag", [None, "washer"])
@pytest.mark.parametrize(("level", "quiet", "platform"), list(EXPECTED))
def test_payload(level: str, quiet: bool, platform: str, title: str | None, tag: str | None) -> None:
    expected: dict[str, Any] = {"message": "Text"}
    if title:
        expected["title"] = title
    data = EXPECTED[level, quiet, platform] | ({"tag": tag} if tag else {})
    if data:
        expected["data"] = data

    assert payload(level, quiet, platform, title, "Text", tag) == expected


def test_every_combination_is_listed() -> None:
    assert len(EXPECTED) == 4 * 2 * 3


async def test_same_tag_replaces(hass: HomeAssistant, home: Home) -> None:
    home.phones.failing = {"sam", "robin"}
    await home.notify("danger", "Water", tag="leak")
    await home.notify("quiet", "Something else")
    home.phones.failing = set()

    await home.notify("normal", "Dry again", tag="leak")

    assert [item["message"] for item in home.layer.items] == ["Dry again", "Something else"]
    assert notes(hass) == {}
    assert home.phones.arrived[-1][1]["data"] == {"tag": "leak"}


async def test_without_tag_nothing_is_replaced(home: Home) -> None:
    await home.notify("quiet")
    await home.notify("quiet")

    assert len(home.layer.items) == 2
    assert len({item["id"] for item in home.layer.items}) == 2


async def test_the_last_fifty(home: Home) -> None:
    for number in range(55):
        await home.notify("quiet", str(number))

    assert [item["message"] for item in home.layer.items] == [str(number) for number in range(54, 4, -1)]
    assert home.layer.state == "50"


async def test_dismiss_and_listeners(home: Home) -> None:
    seen: list[str] = []
    stop = home.layer.async_listen(lambda: seen.append(home.layer.state))
    await home.notify("quiet")

    await home.layer.async_dismiss("no such message")
    await home.layer.async_dismiss(home.layer.items[0]["id"])

    assert seen == ["1", "0"]
    stop()


async def test_survives_a_restart(hass: HomeAssistant, home: Home, clock) -> None:
    home.phones.failing = {"sam"}
    await home.notify("urgent", tag="window")
    await clock.on(seconds=2)

    memory = Memory(hass)
    await memory.async_load()
    fresh = MessagesLayer(hass, home.store, memory)
    await fresh.async_start()

    assert fresh.items == home.layer.items
    assert fresh.items[0]["failed"] == [home.sam]
    await fresh.async_stop()


async def test_log_holds_no_content(home: Home, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="custom_components.tars")
    home.phones.failing = {"sam"}
    await home.notify("danger", "Secret text", title="Secret title", tag="secret-tag")

    ours = [record.getMessage() for record in caplog.records if record.name.startswith("custom_components.tars")]
    assert ours
    assert not any(word in line for line in ours for word in ("Secret", "secret", "sam", "person."))


# ------------------------------------------------------------------ buttons


BUTTONS = [Button("TARS_OFF_7", "Switch off"), Button("TARS_GOOD_7", "All good")]


def test_buttons_on_each_kind_of_phone() -> None:
    assert payload("urgent", False, "ios", None, "Text", "guard", BUTTONS) == {
        "message": "Text",
        "data": {
            "tag": "guard",
            "push": {"interruption-level": "time-sensitive"},
            "url": "/tars",
            "actions": [
                {"action": "TARS_OFF_7", "title": "Switch off", "authenticationRequired": True},
                {"action": "TARS_GOOD_7", "title": "All good", "authenticationRequired": True},
            ],
        },
    }
    assert payload("normal", False, "android", "Title", "Text", None, BUTTONS) == {
        "message": "Text",
        "title": "Title",
        "data": {
            **NORMAL,
            "clickAction": "/tars",
            "actions": [
                {"action": "URI", "title": "Switch off", "uri": "/tars"},
                {"action": "URI", "title": "All good", "uri": "/tars"},
            ],
        },
    }
    assert payload("urgent", False, "other", None, "Text", None, BUTTONS) == {"message": "Text"}
    assert payload("normal", False, "ios", None, "Text", None, []) == {"message": "Text"}


# ------------------------------------------------------------------ taking a message away


def cleared(home: Home) -> list[str]:
    return sorted(phone for phone, data in home.phones.arrived if data["message"] == "clear_notification")


async def test_clear_reaches_only_those_who_may_have_got_it(hass: HomeAssistant, home: Home) -> None:
    home.phones.person("alex")
    home.phones.failing = {"sam"}
    await home.notify("urgent", tag="window")
    await home.notify("quiet", "Something else", tag="other")
    home.phones.failing = set()
    home.phones.arrived.clear()

    await home.layer.async_clear("window")

    # sam as well: a phone that did not answer in time may have it all the same
    clear = {"message": "clear_notification", "data": {"tag": "window"}}
    assert sorted(home.phones.arrived, key=lambda each: each[0]) == [("robin", clear), ("sam", clear)]
    assert [item["tag"] for item in home.layer.items] == ["other"]
    home.phones.arrived.clear()
    await home.layer.async_clear("window")
    await home.layer.async_clear("never was")
    assert home.phones.arrived == [] and len(home.layer.items) == 1


async def test_clear_after_a_restart(hass: HomeAssistant, home: Home, clock) -> None:
    await home.notify("normal", tag="washer")
    await clock.on(seconds=2)
    memory = Memory(hass)
    await memory.async_load()
    fresh = MessagesLayer(hass, home.store, memory)
    home.phones.arrived.clear()

    await fresh.async_clear("washer")

    assert cleared(home) == ["sam"] and fresh.items == []


@pytest.mark.parametrize("second", ["normal", "quiet"])
async def test_clear_reaches_whoever_got_an_earlier_one(home: Home, second: str) -> None:
    await home.notify("urgent", "Somebody is at the door", tag="door")  # sam and robin
    await home.notify(second, "They have left", tag="door")  # not robin
    home.phones.arrived.clear()

    await home.layer.async_clear("door")

    assert cleared(home) == ["robin", "sam"]


async def test_clear_while_the_message_is_still_on_its_way(hass: HomeAssistant, home: Home, clock) -> None:
    home.settings["messages"]["people"] = {home.sam: ["urgent"], home.robin: ["urgent"]}
    await home.save()
    home.phones.hanging = {"robin"}
    # not a task of Home Assistant, or letting time pass would wait for it
    sending = asyncio.create_task(home.notify("urgent", tag="guard"))
    await clock.on(seconds=1)  # sam has it
    assert home.phones.who == ["sam"]

    await home.layer.async_clear("guard")
    await clock.on(seconds=15)
    await sending

    assert cleared(home) == ["sam"]


@pytest.mark.parametrize("how", ["dismissed in TARS", "fifty newer ones"])
async def test_clear_takes_it_from_the_phone_even_if_the_list_forgot(home: Home, how: str) -> None:
    await home.notify("normal", "The cellar is damp", tag="air")
    if how == "dismissed in TARS":
        await home.layer.async_dismiss(home.layer.items[0]["id"])
    else:
        for number in range(50):
            await home.notify("quiet", str(number))
    home.phones.arrived.clear()

    await home.layer.async_clear("air")

    assert cleared(home) == ["sam"]
