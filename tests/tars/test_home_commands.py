"""The commands of the page for what TARS does by itself. The page asks, the server decides who may do it."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
from conftest import Clock
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.auth.models import User
from homeassistant.auth.permissions import PolicyPermissions
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from house import House
from test_home import Shape
from test_inventory import Home as Registry
from test_websocket import Panel

from custom_components.tars import home

TIMER, WAKE, GUARD = f"{home.HOME}/timer", f"{home.HOME}/wake", f"{home.HOME}/guard"
AWAY = "switch.tars_away"


class Living(House):
    """The home of `house.py`, with the page of TARS and people who look at it."""

    async def open(self, *features: str) -> None:
        home.async_register(self.hass)
        tars = await self.begin(*features)
        self.hass.data[home.DATA].follow(tars)
        await self.hass.async_block_till_done()

    async def person(self, *entities: str, control: bool = True, group: str = GROUP_ID_USER) -> Panel:
        """Somebody who may see these entities and nothing else. Without any: everything the group may."""
        user = await self.hass.auth.async_create_user("Somebody", group_ids=[group])
        if entities:
            rights = {"entities": {"entity_ids": dict.fromkeys(entities, {"read": True, "control": control})}}
            user.__dict__["permissions"] = PolicyPermissions(rights, user.perm_lookup)
        return Panel(self.hass, user)

    def of(self, user: User) -> dict[str, Any]:
        return home.home_of(self.tars, self.hass, user)


@pytest_asyncio.fixture
async def living(hass: HomeAssistant, settings: dict[str, Any]) -> AsyncGenerator[Living]:
    er.async_get(hass).async_get_or_create("switch", "tars", "away", suggested_object_id="tars_away")
    made = Living(hass, settings)
    # the first person of a new Home Assistant is its owner and may do everything
    await hass.auth.async_create_user("Owner", group_ids=[GROUP_ID_ADMIN])
    yield made
    if home.DATA in hass.data:
        hass.data[home.DATA].follow(None)
    await made.stop()


@pytest_asyncio.fixture
async def box(living: Living) -> str:
    """A streaming box that may have a timer, and another socket that may not."""
    room = living.settings["rooms"][0]["id"]
    chosen, _ = living.socket("box", room, state="on"), living.socket("fridge", room, state="on")
    living.settings["options"]["timer"]["devices"] = [chosen]
    await living.open("timer")
    return chosen


# ---------------------------------------------------------------- timer


async def test_a_timer_and_who_hears_of_it(living: Living, clock: Clock, box: str) -> None:
    page = await living.person(living.entity("box"))
    assert await page.ask(TIMER, device=box, minutes=90) is None
    end = datetime.fromisoformat(living.of(page.connection.user)["timers"][box])
    assert abs(end - clock.now - timedelta(minutes=90)) < timedelta(seconds=2)
    other = await living.person(living.entity("fridge"))
    assert living.of(other.connection.user)["timers"] == {}

    assert await page.ask(TIMER, device=box, minutes=None) is None
    assert living.of(page.connection.user)["timers"] == {}
    await clock.on(hours=2)
    assert living.on("box")


async def test_only_chosen_devices_have_a_timer(living: Living, box: str) -> None:
    page = await living.person()
    timed = {device["id"]: device.get("timer") for device in living.of(page.connection.user)["devices"]}
    assert timed[box] is True and timed[living.ids["fridge"]] is None
    assert await page.ask(TIMER, device=living.ids["fridge"], minutes=30) == "not_found"
    assert await page.ask(TIMER, device="nothing", minutes=30) == "not_found"


async def test_a_timer_needs_the_right_to_the_device(living: Living, box: str) -> None:
    looking = await living.person(living.entity("box"), control=False)
    assert await looking.ask(TIMER, device=box, minutes=30) == "unauthorized"
    assert await (await living.person(group=GROUP_ID_READ_ONLY)).ask(TIMER, device=box, minutes=30) == "unauthorized"
    # for whoever may not see it, it does not exist. The answer is the same as for a device that nobody has.
    blind = await living.person(living.entity("fridge"))
    assert await blind.ask(TIMER, device=box, minutes=30) == "not_found"
    assert living.of((await living.person()).connection.user)["timers"] == {}


@pytest.mark.parametrize("minutes", [0, -5, 721, 1.5, True, "30", [30]])
async def test_a_timer_takes_only_sensible_minutes(living: Living, box: str, minutes: Any) -> None:
    assert await (await living.person()).ask(TIMER, device=box, minutes=minutes) == "invalid_format"


async def test_no_timer_while_the_feature_is_off(living: Living, box: str) -> None:
    living.settings["features"]["timer"] = False
    await living.save()
    page = await living.person()
    assert await page.ask(TIMER, device=box, minutes=30) == "not_found"
    assert not any("timer" in device for device in living.of(page.connection.user)["devices"])


# ---------------------------------------------------------------- waking light


@pytest_asyncio.fixture
async def bed(living: Living) -> str:
    room = living.settings["rooms"][1]["id"]
    lamp = living.lamp("bedside", room)
    living.lamp("ceiling", room)
    living.settings["options"]["wake"] = {"room": room, "lamps": [lamp]}
    await living.open("wake")
    return room


async def test_sleeping_in_once(living: Living, clock: Clock, bed: str) -> None:
    page = await living.person(living.entity("bedside"))
    first = living.of(page.connection.user)["wake"]
    assert (first["room"], first["skip"], first["now"]) == (bed, False, False)
    assert await page.ask(WAKE, skip=True) is None
    assert living.of(page.connection.user)["wake"] == {**first, "skip": True}
    await clock.to(datetime.fromisoformat(first["at"]))
    assert not living.on("bedside")


async def test_the_waking_light_needs_the_right_to_one_of_its_lamps(living: Living, bed: str) -> None:
    for page in (
        await living.person(living.entity("bedside"), control=False),
        await living.person(living.entity("ceiling")),
        await living.person(group=GROUP_ID_READ_ONLY),
    ):
        assert await page.ask(WAKE, skip=True) == "unauthorized"
    assert living.of((await living.person(living.entity("ceiling"))).connection.user)["wake"] is None
    assert living.of((await living.person()).connection.user)["wake"]["skip"] is False


# ---------------------------------------------------------------- watching over the house


@pytest_asyncio.fixture
async def watched(living: Living) -> str:
    room = living.settings["rooms"][0]["id"]
    sensor = living.sensor("hallway", room)
    living.settings["options"]["guard"] |= {"sensors": [sensor], "robot": False}
    living.settings["house"]["modes"]["away"] = True
    await living.open("guard")
    return sensor


async def _somebody_comes(living: Living, clock: Clock) -> None:
    await living.mode("away")
    await clock.on(hours=2)
    await living.set("hallway", "on")
    await living.set("hallway", "off")


async def test_all_is_well(living: Living, clock: Clock, watched: str) -> None:
    await _somebody_comes(living, clock)
    page = await living.person(living.entity("hallway"), AWAY)
    assert [seen["device"] for seen in living.of(page.connection.user)["guard"]["seen"]] == [watched]
    assert await page.ask(GUARD, do="empty") is None
    assert living.of(page.connection.user)["guard"]["seen"] == []
    assert await page.ask(GUARD, do="good") is None


async def test_ending_the_watch_needs_the_right_to_the_house_mode(living: Living, clock: Clock, watched: str) -> None:
    """Whoever could say `all is well` without it could silence the guard while somebody breaks in."""
    await _somebody_comes(living, clock)
    for page in (
        await living.person(living.entity("hallway")),
        await living.person(living.entity("hallway"), AWAY, control=False),
        await living.person(group=GROUP_ID_READ_ONLY),
    ):
        assert await page.ask(GUARD, do="good") == "unauthorized"
        assert await page.ask(GUARD, do="empty") == "unauthorized"
    assert len(living.of((await living.person()).connection.user)["guard"]["seen"]) == 1


async def test_nobody_hears_of_a_sensor_they_may_not_see(living: Living, clock: Clock, watched: str) -> None:
    await _somebody_comes(living, clock)
    guard = living.of((await living.person(AWAY)).connection.user)["guard"]
    assert guard is None or guard["seen"] == []


async def test_nothing_to_end_while_somebody_is_home(living: Living, watched: str) -> None:
    page = await living.person()
    assert await page.ask(GUARD, do="good") == "not_found"
    assert await page.ask(GUARD, do="nonsense") == "invalid_format"


# ---------------------------------------------------------------- all of them


async def test_both_sides_know_everything_tars_does_by_itself(living: Living, clock: Clock) -> None:
    """The document fits `Home` in frontend/src/core/home.ts, in the evening, in the morning and while away."""
    first, second = (room["id"] for room in living.settings["rooms"][:2])
    box, bedside, table = (
        living.socket("box", first, state="on"),
        living.lamp("bedside", second),
        living.lamp("table", first),
    )
    sensor, registry = living.sensor("hallway", first), Registry(living.hass)
    damp = registry.device("Damp")
    air = registry.entity(
        "sensor.damp_temperature", damp, device_class="temperature", name="Temperature", state="21"
    ).id
    registry.entity("sensor.damp_humidity", damp, device_class="humidity", name="Humidity", state="70")
    living.settings["devices"][air] = {"room": first}
    options = living.settings["options"]
    options["timer"]["devices"], options["climate"]["rooms"] = [box], [first]
    options["wake"], options["simulation"]["lamps"] = {"room": second, "lamps": [bedside]}, [table]
    options["guard"] |= {"sensors": [sensor], "robot": False}
    living.settings["house"]["modes"]["away"] = True
    await living.open("timer", "wake", "climate", "simulation", "guard")
    page = await living.person()
    shape = Shape()

    assert await page.ask(TIMER, device=box, minutes=30) is None
    await clock.on(hours=8)
    assert await page.ask(TIMER, device=box, minutes=30) is None
    document = living.of(page.connection.user)
    shape.fits(document, "Home", "Home")
    assert document["timers"] and document["wake"] and document["band"]
    assert (document["air"][first]["bad"], document["air"][first]["mean"]) == ("damp", 70)

    await _somebody_comes(living, clock)
    document = living.of(page.connection.user)
    shape.fits(document, "Home", "Home")
    assert document["away"]["simulation"] and document["guard"]["seen"] and document["wake"] is None
    mine = ("Home.timers", "Home.wake", "Home.air", "Home.band", "Home.away", "Home.guard", "HomeSight")
    assert {field for field in shape.declared - shape.seen if field.startswith(mine)} == set()


ASKED: list[tuple[str, dict[str, Any]]] = [
    (TIMER, {"device": "box", "minutes": 30}), (WAKE, {"skip": True}), (GUARD, {"do": "good"}),
]  # fmt: skip


@pytest.mark.parametrize(("command", "values"), ASKED)
async def test_without_tars_nothing_happens(living: Living, command: str, values: dict[str, Any]) -> None:
    home.async_register(living.hass)
    assert await (await living.person()).ask(command, **values) == "home_assistant_error"
