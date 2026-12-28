"""Who may see the cameras, cameras/who.py and everything that asks it besides the commands and the addresses.

`Household` is the invented family of these tests and of test_cameras_commands.py and test_cameras_views.py.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from camera_home import Cameras
from conftest import Clock
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.auth.models import RefreshToken, User
from homeassistant.components.websocket_api.connection import ActiveConnection
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import entity_registry as er
from house import House
from test_websocket import Panel

from custom_components.tars import home, services
from custom_components.tars.cameras import commands
from custom_components.tars.cameras.who import may_keep, may_watch, users_of
from custom_components.tars.layers import messages
from custom_components.tars.phones import Phone

# who is there, and whether they may watch and keep
PERSONAS: dict[str, tuple[bool, bool]] = {
    "owner": (True, True),  # the first user of a new Home Assistant
    "admin": (True, True),
    "alex": (True, False),  # chosen
    "reader": (True, False),  # chosen, may otherwise only look
    "outside": (True, False),  # chosen, may only sign in from home
    "sam": (False, False),  # a normal member of the household
    "looker": (False, False),  # may only look, not chosen
    "gone": (False, False),  # chosen, but the user is switched off
    "addon": (False, False),  # made by Home Assistant, chosen
    "addon_admin": (False, False),  # the same with the rights of an administrator
}
CHOSEN = ("alex", "reader", "outside", "gone", "addon")
NOT_ALLOWED = [name for name, (watches, _) in PERSONAS.items() if not watches]
MADE_BY_HA = {"addon": GROUP_ID_USER, "addon_admin": GROUP_ID_ADMIN}
# never part of anything that is logged or of a header
NAMES = ("Hall camera", "Study camera", "camera.hall_camera", "camera.study_camera")


class Page(Panel):
    """A signed-in browser: a sign-in of its own, so that addresses can be signed for it."""

    def __init__(self, hass: HomeAssistant, user: User, token: RefreshToken | None) -> None:
        self.hass, self.heard, self.id = hass, [], 0
        self.connection = ActiveConnection(
            logging.getLogger("test.websocket"), hass, self._hear, user, token, "127.0.0.1"
        )

    async def answer(self, command: str, **values: Any) -> dict[str, Any]:
        """All of the answer but the number of the message."""
        await self.ask(command, **values)
        found = next(each for each in self.heard if each["id"] == self.id and each["type"] == "result")
        return {key: value for key, value in found.items() if key != "id"}


class Household:
    def __init__(self, house: House, cameras: Cameras) -> None:
        self.house, self.cameras, self.hass = house, cameras, house.hass
        self.users: dict[str, User] = {}
        self.tokens: dict[str, RefreshToken] = {}
        # name -> registry id of the person, which is what the settings use
        self.people: dict[str, str] = {}

    async def user(self, name: str, group: str = GROUP_ID_USER, local_only: bool = False) -> User:
        made = await self.hass.auth.async_create_user(name.capitalize(), group_ids=[group], local_only=local_only)
        self.users[name] = made
        self.tokens[name] = await self.hass.auth.async_create_refresh_token(made, client_id="http://127.0.0.1/")
        return made

    def person(self, name: str, user: User | None) -> str:
        entry = er.async_get(self.hass).async_get_or_create("person", "person", name, object_id_base=name)
        self.people[name] = entry.id
        self.hass.states.async_set(entry.entity_id, "home", {"user_id": user.id} if user else {})
        return entry.id

    async def move_in(self, *features: str, **messages_of: list[str]) -> None:
        commands.async_register(self.hass)
        await self.user("owner", GROUP_ID_ADMIN)
        await self.user("admin", GROUP_ID_ADMIN)
        await self.user("alex")
        await self.user("reader", GROUP_ID_READ_ONLY)
        await self.user("outside", local_only=True)
        await self.user("sam")
        await self.user("looker", GROUP_ID_READ_ONLY)
        await self.user("gone")
        for name, group in MADE_BY_HA.items():
            made = await self.hass.auth.async_create_system_user(name, group_ids=[group])
            self.users[name] = made
            self.tokens[name] = await self.hass.auth.async_create_refresh_token(made)
        for name in (*CHOSEN, "sam"):
            self.person(name, self.users[name])
        self.person("kim", None)  # somebody who never signs in
        await self.hass.auth.async_update_user(self.users["gone"], is_active=False)

        sensor = self.house.sensor("hall_motion", "hallway")
        self.house.sensor("front_door", "hallway", "door")
        first = self.house.camera("hall_camera", "hallway")
        second = self.house.camera("study_camera", "study")
        chosen = [self.people[name] for name in (*CHOSEN, "kim")] + ["person.nobody"]
        self.house.settings["messages"]["people"] = {self.people[who]: levels for who, levels in messages_of.items()}
        await self.house.begin(
            "guard", "camera", *features,
            guard={"sensors": [sensor, self.house.ids["front_door"]], "calm": 10},
            camera={"cameras": [{"id": first, "rooms": []}, {"id": second, "rooms": ["study"]}], "people": chosen},
        )  # fmt: skip
        await self.cameras.ready()

    async def choose(self, *names: str) -> None:
        for name in names:
            if name not in self.people:
                self.person(name, self.users[name])
        self.house.settings["options"]["camera"]["people"] = [self.people[name] for name in names]
        await self.house.save()

    async def feature_off(self) -> None:
        self.house.settings["features"]["camera"] = False
        await self.house.save()

    async def not_started(self) -> None:
        assert self.house.tars
        await self.house.tars.store.async_set_place({"page": "done", "done": False})
        await self.hass.async_block_till_done()

    async def filmed(self, clock: Clock, place: str = "Hallway") -> dict[str, Any]:
        """A report with a photo and a video."""
        report = self.cameras.feature.book.get(self.cameras.feature.record(place))
        assert report
        await self.cameras.until(lambda: report["takes"][0]["photos"])
        await clock.on(seconds=40)
        await self.cameras.until(lambda: all(take["state"] == "there" for take in report["takes"]))
        await self.cameras.quiet()
        return report

    def page(self, name: str | None = None, user: User | None = None) -> Page:
        if name is not None:
            return Page(self.hass, self.users[name], self.tokens[name])
        assert user
        return Page(self.hass, user, None)

    def may(self, name: str) -> tuple[bool, bool]:
        assert self.house.tars
        store, user = self.house.tars.store, self.users[name]
        return may_watch(self.hass, store, user), may_keep(self.hass, store, user)


@pytest.fixture
def cameras(house: House, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Cameras:
    return Cameras(house, tmp_path / "media", monkeypatch)


@pytest_asyncio.fixture
async def family(house: House, cameras: Cameras) -> AsyncGenerator[Household]:
    yield Household(house, cameras)
    if home.DATA in house.hass.data:
        house.hass.data[home.DATA].follow(None)


# ====================================================================== the one place that decides


async def test_who_may_watch_and_keep(family: Household) -> None:
    await family.move_in()
    assert {name: family.may(name) for name in PERSONAS} == PERSONAS
    assert family.users["owner"].is_owner and not family.users["admin"].is_owner
    assert family.house.tars
    assert not may_watch(family.hass, family.house.tars.store, None)
    assert not may_keep(family.hass, family.house.tars.store, None)


async def test_persons_without_a_user_or_that_are_gone_open_nothing(family: Household) -> None:
    await family.move_in()
    assert users_of(family.hass, [family.people["kim"], "person.nobody", "0" * 32, "", "light.ceiling"]) == set()
    # something else that claims a user is no person
    family.hass.states.async_set("sensor.odd", "1", {"user_id": family.users["sam"].id})
    assert users_of(family.hass, ["sensor.odd"]) == set()
    family.hass.states.async_remove("person.alex")
    assert family.may("alex") == (False, False)


async def test_the_user_behind_a_person_is_exchanged(family: Household) -> None:
    await family.move_in()
    family.hass.states.async_set("person.alex", "home", {"user_id": family.users["sam"].id})
    await family.hass.async_block_till_done()
    assert (family.may("alex"), family.may("sam")) == ((False, False), (True, False))


@pytest.mark.parametrize("why", ["feature off", "not started", "stopped"])
async def test_nobody_while_there_are_no_cameras(family: Household, why: str) -> None:
    await family.move_in()
    store = family.house.tars.store  # type: ignore[union-attr]
    if why == "feature off":
        await family.feature_off()
    elif why == "not started":
        await family.not_started()
    else:
        await family.house.stop()
    for name in PERSONAS:
        user = family.users[name]
        if why == "stopped":
            # the settings stay readable, so commands and addresses also ask whether the feature still runs
            assert await family.page(name).ask("tars/camera/one", report="a") == "unknown_command", name
        else:
            assert not may_watch(family.hass, store, user) and not may_keep(family.hass, store, user), name


async def test_somebody_loses_the_right(family: Household) -> None:
    await family.move_in()
    await family.choose("reader")
    assert family.may("alex") == (False, False)
    await family.hass.auth.async_update_user(family.users["admin"], group_ids=[GROUP_ID_USER])
    assert family.may("admin") == (False, False)
    await family.hass.auth.async_update_user(family.users["reader"], is_active=False)
    assert family.may("reader") == (False, False)


# ====================================================================== cameras as devices


async def test_cameras_are_devices_only_for_who_may_see_them(family: Household) -> None:
    await family.move_in()
    tars = family.house.tars
    assert tars

    def shown(name: str) -> str:
        return str(home.home_of(tars, family.hass, family.users[name]))

    for name, (watches, _) in PERSONAS.items():
        if name == "gone":
            continue
        assert ("camera.hall_camera" in shown(name)) == watches, name
        if not watches:
            assert not any(word in shown(name) for word in (*NAMES, "'camera'")), name
    await family.feature_off()
    for name in ("owner", "alex", "sam"):
        assert not any(word in shown(name) for word in NAMES), name


async def test_an_open_page_loses_the_cameras(family: Household, clock: Clock) -> None:
    home.async_register(family.hass)
    await family.move_in()
    family.hass.data[home.DATA].follow(family.house.tars)
    page = family.page("alex")
    await page.ask(home.HOME)
    assert "camera.hall_camera" in str(page.events[-1])
    await family.choose("sam")
    await clock.on(seconds=2)
    assert not any(word in str(page.events[-1]) for word in NAMES)


# ====================================================================== the action


async def test_who_may_not_see_them_can_not_make_them_film(family: Household, monkeypatch: pytest.MonkeyPatch) -> None:
    await family.move_in()
    monkeypatch.setattr(services, "_running", lambda hass: family.house.tars)
    services.async_register(family.hass)
    for name in NOT_ALLOWED:
        with pytest.raises(Unauthorized):
            await family.hass.services.async_call(
                "tars", "record", {"place": "Hallway"}, blocking=True, context=Context(user_id=family.users[name].id)
            )
    assert not family.cameras.reports
    await family.hass.services.async_call(
        "tars", "record", {"place": "Hallway"}, blocking=True, context=Context(user_id=family.users["alex"].id)
    )
    assert len(family.cameras.reports) == 1
    await family.cameras.until(lambda: family.cameras.reports[0]["takes"][0]["photos"])


# ====================================================================== messages to phones


async def test_a_photo_only_for_the_phones_of_who_may_see_it(
    family: Household, clock: Clock, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sent: dict[str, list[dict[str, Any]]] = {}

    async def receive(call: Any) -> None:
        sent.setdefault(call.service, []).append(dict(call.data))

    everybody = ("alex", "sam", "gone", "addon", "kim")
    for name in everybody:
        family.hass.services.async_register("notify", f"mobile_app_{name}", receive)
    monkeypatch.setattr(
        messages,
        "phones_of",
        lambda hass, person: [
            Phone(f"mobile_app_{name}", "ios", name) for name, known in family.people.items() if known == person
        ],
    )
    await family.move_in(**{name: ["urgent"] for name in everybody})
    await family.house.mode("away")
    await clock.on(minutes=11)
    caplog.clear()
    await family.house.set("hall_motion", "on")
    await family.cameras.until(lambda: len(sent) == len(everybody))

    [report] = family.cameras.reports
    address = sent["mobile_app_alex"][0]["data"]["icon_url"]
    # nothing in it that opens anything: the phone signs in as its owner, see test_cameras_views.py
    assert address.startswith(f"/api/tars/camera/photo/{report['id']}/") and "authSig" not in address
    assert address.partition("?")[2].startswith("v=") and address.partition("?")[2][2:].isdigit()
    assert sent["mobile_app_alex"][0]["data"]["attachment"]["url"] == address
    assert report["takes"][0]["key"] not in str(sent)
    for name in everybody[1:]:
        assert "camera" not in str(sent[f"mobile_app_{name}"]), name
    assert "authSig" not in caplog.text
    await clock.on(seconds=40)
    await family.cameras.until(lambda: report["takes"][0]["state"] == "there")
