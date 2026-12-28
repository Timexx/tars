"""Cameras and the rest of TARS: messages with a photo, the action tars.record, and what is left when TARS is removed."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from camera_home import Cameras, FakeEye, cameras, flat, watch  # noqa: F401, a fixture
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.components import persistent_notification
from homeassistant.components.persistent_notification import _async_get_or_create_notifications
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from house import House

from custom_components.tars import home, services
from custom_components.tars.features import camera as module
from custom_components.tars.layers import messages
from custom_components.tars.phones import Phone

HALL = "camera.hall_camera"


class Phones:
    """Who has which phones, and what arrived there."""

    def __init__(self, house: House, monkeypatch: pytest.MonkeyPatch) -> None:
        self.house, self.hass = house, house.hass
        self.owned: dict[str, list[str]] = {}
        self.arrived: dict[str, dict[str, Any]] = {}
        monkeypatch.setattr(
            messages, "phones_of", lambda hass, person: [Phone(f"mobile_app_{each}", "ios", each) for each in self.owned.get(person, ())]
        )

    async def person(self, name: str, *phones: str, admin: bool = False, told: bool = True) -> str:
        user = await self.hass.auth.async_create_user(name, group_ids=[GROUP_ID_ADMIN if admin else GROUP_ID_USER])
        entry = er.async_get(self.hass).async_get_or_create("person", "person", name.lower(), object_id_base=name.lower())
        self.hass.states.async_set(entry.entity_id, "not_home", {"user_id": user.id})
        self.owned[entry.id] = list(phones)
        for phone in phones:
            self.hass.services.async_register("notify", f"mobile_app_{phone}", self._receive)
        if told:
            self.house.settings["messages"]["people"][entry.id] = ["urgent", "danger", "normal"]
        return entry.id

    async def _receive(self, call: Any) -> None:
        self.arrived[call.service.removeprefix("mobile_app_")] = dict(call.data)

    def photos(self) -> dict[str, bool]:
        return {phone: "icon_url" in data.get("data", {}) for phone, data in self.arrived.items()}


@pytest.fixture
def phones(house: House, monkeypatch: pytest.MonkeyPatch) -> Phones:
    house.settings["messages"]["people"] = {}
    return Phones(house, monkeypatch)


# ------------------------------------------------------------------ messages


async def test_the_message_about_movement_has_the_photo(house: House, cameras: Cameras, clock, phones: Phones) -> None:
    await phones.person("Alex", "alex", admin=True)
    await flat(house, cameras)
    await watch(house, cameras, clock)
    await cameras.move()
    await cameras.until(lambda: phones.arrived)
    data = phones.arrived["alex"]["data"]
    assert phones.arrived["alex"]["title"] == "Movement: Hallway"
    assert data["url"] == f"/tars/camera/{cameras.report['id']}"
    assert data["icon_url"].startswith(f"/api/tars/camera/photo/{cameras.report['id']}/")


async def test_the_message_in_tars_opens_the_report_for_who_may_see_it(
    house: House, cameras: Cameras, clock, phones: Phones
) -> None:
    await phones.person("Alex", admin=True)
    sam = await phones.person("Sam")
    await flat(house, cameras)
    await watch(house, cameras, clock)
    await cameras.move()
    users = {user.name: user for user in await house.hass.auth.async_get_users()}

    def reports(name: str) -> list[str | None]:
        shown = home.home_of(house.tars, house.hass, users[name])["messages"]
        assert shown or name == "Sam"
        return [message.get("report") for message in shown if message["title"] == "Movement: Hallway"]

    await cameras.until(lambda: reports("Alex"))
    assert reports("Alex") == [cameras.report["id"]]
    assert not any(reports("Sam"))
    house.settings["options"]["camera"]["people"] = [sam]
    await house.save()
    assert cameras.report["id"] in str(home.home_of(house.tars, house.hass, users["Sam"])["messages"])


@pytest.mark.parametrize("why", ["it fails", "an error", "slow", "no camera there"])
async def test_the_message_goes_out_whatever_a_camera_does(
    house: House, cameras: Cameras, clock, phones: Phones, monkeypatch: pytest.MonkeyPatch, caplog, why: str
) -> None:
    await phones.person("Alex", "alex", admin=True)
    await flat(house, cameras)
    if why == "it fails":
        FakeEye.blind.add(HALL)
    elif why == "slow":
        FakeEye.slow[HALL] = asyncio.Event()
    elif why == "an error":

        async def fail(*_: object) -> None:
            raise RuntimeError("Hallway")

        monkeypatch.setattr(cameras.feature, "async_photo_of", fail)
    if why == "no camera there":
        house.settings["options"]["camera"]["cameras"] = []
        await house.save()
    await house.mode("away")
    await clock.on(minutes=11)
    before = house.hass.loop.time()
    # until the message is out: three seconds for a photo at most, and none for one that has failed already
    await house.set("hall_motion", "on")
    took = house.hass.loop.time() - before
    assert 2.9 < took < 4 if why == "slow" else took < 1
    # a tap opens the report all the same: the video may come
    url = phones.arrived["alex"]["data"]["url"]
    assert url == (f"/tars/camera/{cameras.report['id']}" if why in ("it fails", "slow") else "/tars")
    assert phones.photos() == {"alex": False} and phones.arrived["alex"]["title"] == "Movement: Hallway"
    if why == "an error":
        assert "without its photo: RuntimeError" in caplog.text and "Hallway" not in caplog.text
    for gate in FakeEye.slow.values():
        gate.set()
    await cameras.done(clock)


async def test_a_door_has_the_photo_of_its_own_report(house: House, cameras: Cameras, clock, phones: Phones) -> None:
    await phones.person("Alex", "alex", admin=True)
    await flat(house, cameras)
    await watch(house, cameras, clock)
    await house.set("front_door", "on")
    await cameras.until(lambda: phones.arrived)
    assert cameras.report["what"] == "door"
    assert phones.arrived["alex"]["data"]["url"] == f"/tars/camera/{cameras.report['id']}"


async def test_a_phone_of_two_people_gets_a_photo_only_if_both_may_see_it(
    house: House, cameras: Cameras, clock, phones: Phones
) -> None:
    """Also if the other one does not get this message at all: their eyes are on the same phone."""
    await phones.person("Alex", "alex", "tablet", admin=True)
    await phones.person("Kim", "kim", admin=True)
    await phones.person("Sam", "tablet", told=False)
    await flat(house, cameras)
    await watch(house, cameras, clock)
    await cameras.move()
    await cameras.until(lambda: len(phones.arrived) == 3)
    assert phones.photos() == {"alex": True, "tablet": False, "kim": True}
    assert phones.arrived["tablet"]["data"]["url"] == "/tars" and cameras.report["id"] not in str(phones.arrived["tablet"])


async def test_when_all_is_ticked_off_the_message_goes(house: House, cameras: Cameras, clock, phones: Phones) -> None:
    await phones.person("Alex", "alex", admin=True)
    await flat(house, cameras)
    await watch(house, cameras, clock)
    await cameras.move("hall_motion")
    await cameras.move("front_door")
    await cameras.until(lambda: phones.arrived)
    first, second = (report["id"] for report in cameras.reports)
    await cameras.feature.async_done([first], True, "Alex")
    await cameras.quiet()
    assert house.feature("guard")._data["seen"] and phones.arrived["alex"]["message"] != "clear_notification"  # type: ignore[attr-defined]
    await cameras.feature.async_done([second], True, "Alex")
    await cameras.until(lambda: phones.arrived["alex"]["message"] == "clear_notification")
    assert house.feature("guard")._data["seen"] == []  # type: ignore[attr-defined]


# ------------------------------------------------------------------ the action


@pytest.fixture
def record(house: House, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(services, "_running", lambda hass: house.tars)
    services.async_register(house.hass)

    async def call(**data: Any) -> str | None:
        """None, or the key of what is said."""
        try:
            await house.hass.services.async_call("tars", "record", data, blocking=True)
        except ServiceValidationError as error:
            return error.translation_key
        return None

    return call


async def test_the_action(house: House, cameras: Cameras, clock, record) -> None:
    await flat(house, cameras)
    house.camera("study_camera", "study")
    assert await record(place="Front door") is None
    assert (cameras.report["place"], cameras.report["why"]) == ("Front door", "asked")
    assert await record(place="Front door", camera=[HALL]) is None
    assert await record(place="Front door", camera=["camera.study_camera"]) == "unknown_camera"
    assert await record(place="Front door", camera=[HALL, "camera.nothing"]) == "unknown_camera"
    assert len(cameras.reports) == 2
    house.settings["features"]["camera"] = False
    await house.save()
    # that is why, not that the camera is unknown
    assert await record(place="Front door", camera=[HALL]) == "cameras_off"
    assert await record(place="Front door") == "cameras_off"
    await cameras.done(clock)


async def test_the_action_without_a_camera(house: House, cameras: Cameras, record) -> None:
    await house.begin("camera")
    assert await record(place="Front door") == "no_camera_now"


# ------------------------------------------------------------------ TARS is removed


@pytest.mark.parametrize(("language", "word"), [("de", "Aufnahmen eurer Kameras"), ("en", "recordings of your cameras")])
async def test_removed_with_recordings(house: House, cameras: Cameras, clock, language: str, word: str) -> None:
    await flat(house, cameras)
    await watch(house, cameras, clock)
    await cameras.move()
    await cameras.done(clock)
    await cameras.feature.async_export("Alex", [cameras.report["id"]])
    await house.stop()
    await module.async_remove(house.hass, language)
    assert sorted(name.partition("/")[0] for name in cameras.files()) == ["TARS recordings"] * 2
    assert sorted(name[-4:] for name in cameras.files()) == [".jpg", ".mp4"]
    [notification] = _async_get_or_create_notifications(house.hass).values()
    assert word in notification["message"] and "TARS recordings" in notification["message"]
    assert await Store(house.hass, 1, "tars.cameras").async_load() is None


async def test_removed_without_recordings(house: House, cameras: Cameras, clock) -> None:
    await flat(house, cameras)
    await house.stop()
    await module.async_remove(house.hass, "en")
    assert list(cameras.media.iterdir()) == []
    assert not _async_get_or_create_notifications(house.hass)
    # and where there never were any cameras
    await module.async_remove(house.hass, None)
    assert persistent_notification and list(cameras.media.iterdir()) == []


# ------------------------------------------------------------------ the log


async def test_the_log_has_no_names_and_no_paths(
    house: House, cameras: Cameras, clock, phones: Phones, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    await phones.person("Alex", "alex", admin=True)
    await flat(house, cameras)
    await watch(house, cameras, clock)
    caplog.clear()
    for broken in ({}, {HALL: "offline"}, {HALL: "changed"}, {"sound": "sound"}, {"join": "changed"}):
        FakeEye.broken = broken
        await cameras.move()
        await cameras.done(clock)
        await clock.on(minutes=2)
    await cameras.feature.async_export("Alex", [cameras.reports[0]["id"]])
    await cameras.quiet()
    await cameras.feature.async_delete([report["id"] for report in cameras.reports])
    ours = "\n".join(record.getMessage() for record in caplog.records if "tars" in record.name)
    keys = [take["key"] for report in cameras.reports for take in report["takes"]]
    for secret in ("Hall camera", HALL, "Hallway", cameras.feature.shelf.folder.name, str(cameras.media), *keys):
        assert secret not in ours, secret
