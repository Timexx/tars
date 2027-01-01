"""Where blinds are while they move, and how long they take. See "Blinds" in docs/features.md."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import Context, ServiceCall
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from house import House, listeners, timers


class Blind:
    """A blind that takes `seconds` for the whole way. `odd`: it reports its goal at once, and always says "opening"."""

    def __init__(self, house: House, seconds: float = 40, odd: bool = False, name: str = "blind") -> None:
        self.house, self.hass, self.seconds, self.odd, self.name = house, house.hass, seconds, odd, name
        self.id = house._add("cover", name, "living_room", "open", {"current_position": 100, "device_class": "shutter"})
        self.calls: list[ServiceCall] = []
        for service in ("open_cover", "close_cover", "set_cover_position", "stop_cover", "toggle"):
            self.hass.services.async_register("cover", service, self._note)

    async def _note(self, call: ServiceCall) -> None:
        self.calls.append(call)

    @property
    def entity(self) -> str:
        return self.house.entity(self.name)

    def says(self, state: str, position: int | None) -> None:
        attributes = dict(self.hass.states.get(self.entity).attributes) | {"current_position": position}
        self.hass.states.async_set(self.entity, state, attributes, context=Context())

    async def asks(self, service: str, **data: Any) -> None:
        await self.hass.services.async_call("cover", service, {"entity_id": self.entity} | data, blocking=True)

    async def goes(self, clock, service: str, to: int, way: int, **data: Any) -> None:
        """A journey over `way` percent, from the action until it says that it is there."""
        await self.asks(service, **data)
        if self.odd:
            self.says("opening", to)
        else:
            self.says("closing" if service == "close_cover" else "opening", self.now.attributes["current_position"])
        await clock.on(seconds=0.6 + way / 100 * self.seconds)
        self.says("open" if to else "closed", to)
        await self.hass.async_block_till_done()

    @property
    def now(self):
        return self.hass.states.get(self.entity)

    def journey(self) -> dict[str, Any] | None:
        return self.house.tars.blinds.journey(self.id)

    def takes(self) -> float | None:
        return self.house.tars.blinds.seconds(self.id)


@pytest.mark.parametrize("odd", [False, True])
async def test_the_right_way_and_how_long_it_takes(house: House, clock, odd: bool) -> None:
    blind = Blind(house, odd=odd)
    await house.begin()
    heard: list[None] = []
    house.tars.blinds.async_listen(lambda: heard.append(None))
    assert blind.journey() is None and blind.takes() is None
    await blind.asks("close_cover")
    assert heard and blind.journey() == {"from": 0, "to": 100, "seconds": 20.0, "passed": 0.0}
    blind.says("opening" if odd else "closing", 0 if odd else 100)
    # slower than expected: as long as it moves, TARS knows which way
    await clock.on(seconds=35)
    assert (blind.journey()["from"], blind.journey()["to"]) == (0, 100) and blind.journey()["passed"] >= 35
    await clock.on(seconds=5.6)
    blind.says("closed", 0)
    await house.hass.async_block_till_done()
    assert blind.journey() is None and blind.takes() == pytest.approx(40, abs=1)
    # from now on it is known
    await blind.asks("open_cover")
    assert blind.journey()["seconds"] == blind.takes() and blind.journey()["from"] == 100


async def test_half_of_the_way_tells_the_whole_and_a_short_one_nothing(house: House, clock) -> None:
    blind = Blind(house, seconds=30)
    await house.begin()
    await blind.goes(clock, "set_cover_position", 90, 10, position=90)
    assert blind.takes() is None
    await blind.goes(clock, "set_cover_position", 40, 50, position=40)
    assert blind.takes() == pytest.approx(30, abs=1)


async def test_the_last_three_count_and_a_restart_forgets_none(house: House, clock) -> None:
    blind = Blind(house, seconds=30)
    await house.begin()
    for seconds, service, to in ((90, "close_cover", 0), (30, "open_cover", 100), (32, "close_cover", 0)):
        blind.seconds = seconds
        await blind.goes(clock, service, to, 100)
    assert blind.takes() == pytest.approx(32, abs=1)
    blind.seconds = 28
    await blind.goes(clock, "open_cover", 100, 100)
    assert blind.takes() == pytest.approx(30, abs=1)
    await house.restart()
    assert blind.takes() == pytest.approx(30, abs=1)


async def test_stopped_on_the_way(house: House, clock) -> None:
    """It has said 0 all the time and only tells where it is a while after it has stopped."""
    blind = Blind(house, odd=True)
    await house.begin()
    house.tars.memory.async_set("blinds", {blind.id: [40.0]})
    await blind.asks("close_cover")
    blind.says("opening", 0)
    await clock.on(seconds=20.6)
    await blind.asks("stop_cover")
    run = blind.journey()
    assert run["stopped"] and run["from"] == run["to"] and run["from"] in (49, 50, 51)
    blind.says("open", 0)
    await house.hass.async_block_till_done()
    assert blind.journey() is not None
    await clock.on(seconds=1)
    blind.says("open", 48)
    await house.hass.async_block_till_done()
    assert blind.journey() is None and blind.takes() == 40
    await blind.asks("stop_cover")
    assert blind.journey() is None


async def test_sent_elsewhere_on_the_way(house: House, clock) -> None:
    blind = Blind(house, odd=True)
    await house.begin()
    house.tars.memory.async_set("blinds", {blind.id: [40.0]})
    await blind.asks("close_cover")
    blind.says("opening", 0)
    await clock.on(seconds=20.6)
    await blind.asks("set_cover_position", position=80)
    assert (blind.journey()["from"], blind.journey()["to"]) in ((49, 20), (50, 20), (51, 20))


async def test_one_that_never_says_that_it_moves(house: House, clock) -> None:
    blind = Blind(house)
    await house.begin()
    await blind.asks("close_cover")
    blind.says("closed", 0)
    await house.hass.async_block_till_done()
    assert blind.journey() is not None and blind.takes() is None
    await clock.on(seconds=25)
    assert blind.journey() is None and blind.takes() is None


async def test_one_that_is_never_there(house: House, clock) -> None:
    blind = Blind(house)
    await house.begin()
    await blind.asks("close_cover")
    blind.says("closing", 50)
    await clock.on(seconds=120)
    assert blind.journey() is not None
    await clock.on(seconds=70)
    assert blind.journey() is None and blind.takes() is None


async def test_it_can_not_be_reached_any_more(house: House, clock) -> None:
    blind = Blind(house)
    await house.begin()
    await blind.asks("close_cover")
    house.hass.states.async_set(blind.entity, "unavailable", {})
    await house.hass.async_block_till_done()
    assert blind.journey() is None
    await blind.asks("close_cover")
    assert blind.journey() is None


@pytest.mark.parametrize("position", [-1, 101, None, True, "half"])
async def test_what_makes_no_sense_is_passed_over(house: House, position: Any) -> None:
    blind = Blind(house)
    await house.begin()
    await blind.asks("set_cover_position", position=position)
    await blind.asks("toggle")
    await house.hass.services.async_call("cover", "close_cover", {"entity_id": "cover.another"}, blocking=True)
    assert blind.journey() is None


async def test_where_it_is_already(house: House) -> None:
    blind = Blind(house)
    await house.begin()
    await blind.asks("open_cover")
    assert blind.journey() is None


async def test_a_whole_room_is_sent(house: House) -> None:
    blind = Blind(house)
    area = ar.async_get(house.hass).async_create("Somewhere")
    er.async_get(house.hass).async_update_entity(blind.entity, area_id=area.id)
    await house.begin()
    await house.hass.services.async_call("cover", "close_cover", {"area_id": area.id}, blocking=True)
    assert blind.journey()["to"] == 100


async def test_nothing_is_left_behind(hass, house: House, clock) -> None:
    blind = Blind(house)
    before = listeners(hass), timers(hass)
    await house.begin()
    await blind.asks("close_cover")
    await house.stop()
    assert (listeners(hass), timers(hass)) == before

