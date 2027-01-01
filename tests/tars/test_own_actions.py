"""What people's own automations and extras can ask TARS for: `tars.light`, `tars.home`, `tars.hold` with `while`, and
messages with buttons. See docs/build.md.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import probatio as vol
import pytest
import pytest_asyncio
from conftest import BERLIN, Clock
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.auth.permissions import PolicyPermissions
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from house import House
from test_home import Shape
from test_websocket import Panel

from custom_components.tars import home as page
from custom_components.tars import services
from custom_components.tars.const import EVENT_PRESSED
from custom_components.tars.layers.messages import OWN_BUTTON, TAPPED, Button, payload

TV = "media_player.film"


def at(hour: int, minute: int = 0, day: int = 10) -> datetime:
    return datetime(2026, 6, day, hour, minute, tzinfo=BERLIN)


@pytest.fixture
def start() -> datetime:
    return at(20)


@pytest_asyncio.fixture
async def flat(hass: HomeAssistant, house: House, monkeypatch: pytest.MonkeyPatch) -> House:
    await hass.auth.async_create_user("Owner", group_ids=[GROUP_ID_ADMIN])
    house.lamp("counter", "kitchen")
    house.lamp("spot", "kitchen")
    house.lamp("desk", "study")
    house.settings["house"]["hold"] = "hour"
    services.async_register(hass)
    monkeypatch.setattr(services, "_running", lambda _hass: house.tars)
    await house.begin()
    return house


async def person(flat: House, *names: str, control: bool = True, group: str = GROUP_ID_USER) -> Context:
    made = await flat.hass.auth.async_create_user("Somebody", group_ids=[group])
    if names:
        rights = {flat.entity(name): {"read": True, "control": control} for name in names}
        made.__dict__["permissions"] = PolicyPermissions({"entities": {"entity_ids": rights}}, made.perm_lookup)
    return Context(user_id=made.id)


async def act(flat: House, action: str, by: Context | None = None, **data: Any) -> Any:
    answer = action == "home"
    found = await flat.hass.services.async_call(
        "tars", action, data, blocking=True, context=by or Context(), return_response=answer
    )
    await flat.hass.async_block_till_done()
    return found


# ---------------------------------------------------------------- light


@pytest.mark.parametrize("how", ["entity", "id", "name"])
async def test_light_knows_lamps_by_every_name(flat: House, how: str) -> None:
    lamp = {"entity": flat.entity("counter"), "id": flat.ids["counter"], "name": "COUNTER"}[how]
    await act(flat, "light", lamps=lamp, level=30, kelvin=2400)
    assert flat.lit() == {"counter"} and flat.level("counter") == 30
    assert flat.why("counter") == "own"
    await act(flat, "light", lamps=[lamp], on=False)
    assert flat.lit() == set()


async def test_light_without_a_wish_is_the_light_of_the_day(flat: House) -> None:
    assert flat.tars
    await act(flat, "light", room="Kitchen")
    assert flat.lit() == {"counter", "spot"} and flat.level("counter") == flat.tars.day.light.level  # type: ignore[union-attr]
    # and it goes on with it
    assert flat.ids["counter"] in flat.tars.automatic.following


async def test_light_leaves_alone_what_somebody_has_set(flat: House) -> None:
    assert flat.tars
    await flat.tars.hold.async_hold(["kitchen"])
    await act(flat, "light", room="kitchen")
    assert flat.lit() == set()
    # a person may
    await act(flat, "light", await person(flat), room="kitchen", level=50)
    assert flat.lit() == {"counter", "spot"}


async def test_light_only_for_who_may_switch_it(flat: House) -> None:
    for by in (await person(flat, "desk"), await person(flat, "counter", control=False), await person(flat, group=GROUP_ID_READ_ONLY)):
        with pytest.raises(Unauthorized):
            await act(flat, "light", by, room="kitchen")
    assert flat.lit() == set()
    await act(flat, "light", await person(flat, "counter"), room="kitchen")
    assert flat.lit() == {"counter"}


async def test_light_says_what_it_does_not_know(flat: House) -> None:
    with pytest.raises(ServiceValidationError) as error:
        await act(flat, "light", lamps=["light.nothing"])
    assert error.value.translation_key == "unknown_lamp"
    for data in ({}, {"room": "kitchen", "level": 0}, {"room": "kitchen", "kelvin": 2400, "rgb": [1, 2, 3]}, {"room": "kitchen", "rgb": [1, 2]}):
        with pytest.raises(vol.Invalid):
            await act(flat, "light", **data)


# ---------------------------------------------------------------- home


async def test_home_answers_what_somebody_may_see(flat: House) -> None:
    assert flat.tars
    await flat.tars.hold.async_hold(["kitchen"])
    everything = await act(flat, "home")
    Shape().fits(everything, "Outline", "Outline")
    kitchen = next(room for room in everything["rooms"] if room["id"] == "kitchen")
    assert (kitchen["held"], kitchen["mode"]) == (True, None) and kitchen["until"]
    assert set(kitchen["lamps"]) == {flat.ids["counter"], flat.ids["spot"]}
    assert next(d["entity"] for d in everything["devices"] if d["id"] == flat.ids["desk"]) == flat.entity("desk")
    some = await act(flat, "home", await person(flat, "desk"))
    assert [device["id"] for device in some["devices"]] == [flat.ids["desk"]]


# ---------------------------------------------------------------- hold


async def test_a_room_is_left_alone_while_something_is_on(flat: House, clock: Clock) -> None:
    assert flat.tars
    hold = flat.tars.hold
    flat.hass.states.async_set(TV, "playing", {"friendly_name": "Television"})
    await act(flat, "hold", room=["kitchen", "study"], **{"while": TV})
    assert hold.kept == {"kitchen": ("Television", TV), "study": ("Television", TV)}
    assert hold.is_held("kitchen") and hold.holds == {} and hold.attributes == {"rooms": ["kitchen", "study"]}
    assert flat.tars.status.state == "Kitchen, Study: left alone because of Television"
    await act(flat, "light", room="kitchen")
    assert flat.lit() == set()
    # a pause is no end
    flat.hass.states.async_set(TV, "paused")
    await flat.hass.async_block_till_done()
    assert hold.is_held("kitchen")
    await act(flat, "release", room="study")
    assert not hold.is_held("study") and hold.is_held("kitchen")
    flat.hass.states.async_set(TV, "off")
    await flat.hass.async_block_till_done()
    assert not hold.is_held("kitchen") and hold.kept == {}


async def test_a_short_gap_ends_nothing_but_a_long_one_does(flat: House, clock: Clock) -> None:
    assert flat.tars
    hold = flat.tars.hold
    flat.hass.states.async_set(TV, "on")
    await act(flat, "hold", room="kitchen", **{"while": TV})
    flat.hass.states.async_set(TV, "unavailable")
    await clock.on(seconds=40)
    assert hold.is_held("kitchen")
    flat.hass.states.async_set(TV, "on")
    await clock.on(minutes=5)
    assert hold.is_held("kitchen")
    flat.hass.states.async_set(TV, "unavailable")
    await clock.on(seconds=70)
    assert not hold.is_held("kitchen")


async def test_it_survives_a_restart(flat: House, clock: Clock) -> None:
    flat.hass.states.async_set(TV, "on")
    await act(flat, "hold", room="kitchen", **{"while": TV})
    flat.hass.states.async_remove(TV)
    await flat.restart()
    assert flat.tars and flat.tars.hold.is_held("kitchen")
    # it takes its time until it is there again
    await clock.on(minutes=3)
    flat.hass.states.async_set(TV, "on")
    await clock.on(minutes=10)
    assert flat.tars.hold.is_held("kitchen")
    flat.hass.states.async_set(TV, "off")
    await flat.restart()
    assert not flat.tars.hold.is_held("kitchen")


async def test_nothing_to_wait_for(flat: House) -> None:
    flat.hass.states.async_set(TV, "off", {"friendly_name": "Television"})
    for entity in (TV, "switch.nothing"):
        with pytest.raises(ServiceValidationError) as error:
            await act(flat, "hold", room="kitchen", **{"while": entity})
        assert error.value.translation_key == "nothing_on"
    with pytest.raises(vol.Invalid):
        await act(flat, "hold", room="kitchen", until="hour", **{"while": TV})
    flat.hass.states.async_set(TV, "on")
    # somebody who can't see it does not learn whether it is on
    with pytest.raises(Unauthorized):
        await act(flat, "hold", await person(flat, "counter"), room="kitchen", **{"while": TV})


# ---------------------------------------------------------------- messages with buttons


@pytest.fixture
def pressed(hass: HomeAssistant) -> list[Event]:
    heard: list[Event] = []

    @callback
    def hear(event: Event) -> None:
        heard.append(event)

    hass.bus.async_listen(EVENT_PRESSED, hear)
    return heard


BUTTONS = [{"id": "out", "title": "Is outside"}, {"id": "later", "title": "Later", "locked": True}]


async def test_an_answer_from_the_phone(flat: House, pressed: list[Event]) -> None:
    assert flat.tars
    await act(flat, "notify", level="normal", message="Bins", tag="bins", open="/tars/extra/bins", buttons=BUTTONS)
    item = flat.tars.messages.items[0]
    assert (item["open"], item["buttons"]) == ("/tars/extra/bins", [{"id": "out", "title": "Is outside"}, {"id": "later", "title": "Later"}])
    by = Context(user_id="sam")
    for wrong in ("x_0", f"{item['id']}_7", f"{item['id']}_", item["id"], f"{item['id']}_-1"):
        flat.hass.bus.async_fire(TAPPED, {"action": OWN_BUTTON + wrong}, context=by)
    await flat.hass.async_block_till_done()
    assert pressed == [] and flat.tars.messages.items
    flat.hass.bus.async_fire(TAPPED, {"action": f"{OWN_BUTTON}{item['id']}_1"}, context=by)
    await flat.hass.async_block_till_done()
    assert [(event.data, event.context.user_id) for event in pressed] == [({"button": "later", "tag": "bins"}, "sam")]
    # answered: it is gone, and a second answer comes too late
    assert flat.tars.messages.items == []
    flat.hass.bus.async_fire(TAPPED, {"action": f"{OWN_BUTTON}{item['id']}_0"}, context=by)
    await flat.hass.async_block_till_done()
    assert len(pressed) == 1


async def test_an_answer_from_the_page(flat: House, pressed: list[Event]) -> None:
    assert flat.tars
    page.async_register(flat.hass)
    flat.hass.data[page.DATA].follow(flat.tars)
    await act(flat, "notify", level="quiet", message="Bins", buttons=BUTTONS)
    users = []
    for control in (True, False):
        made = await person(flat, "desk", control=control)
        users.append(Panel(flat.hass, await flat.hass.auth.async_get_user(made.user_id or "")))
    shown = page.home_of(flat.tars, flat.hass, users[0].connection.user)["messages"][0]
    Shape().fits(shown, "HomeMessage", "HomeMessage")
    assert await users[1].ask("tars/home/press", message_id=shown["id"], button=0) == "unauthorized"
    assert await users[0].ask("tars/home/press", message_id=shown["id"], button=5) == "not_found"
    assert await users[0].ask("tars/home/press", message_id=shown["id"], button=0) is None
    assert pressed[0].data["button"] == "out" and pressed[0].context.user_id == users[0].connection.user.id
    assert await users[0].ask("tars/home/press", message_id=shown["id"], button=0) == "not_found"
    flat.hass.data[page.DATA].follow(None)


def test_what_a_locked_phone_may_do() -> None:
    both = [Button("A", "Open first"), Button("B", "At once", True)]
    assert payload("normal", False, "ios", None, "Text", None, both)["data"]["actions"] == [
        {"action": "A", "title": "Open first", "authenticationRequired": True},
        {"action": "B", "title": "At once", "authenticationRequired": False},
    ]
    assert payload("normal", False, "android", None, "Text", None, both)["data"]["actions"] == [
        {"action": "URI", "title": "Open first", "uri": "/tars"},
        {"action": "B", "title": "At once"},
    ]


@pytest.mark.parametrize("open_", ["javascript:alert(1)", "//evil.example", "/\\evil.example", "data:text/html,x", "tars", ""])
async def test_a_message_opens_only_pages(flat: House, open_: str) -> None:
    with pytest.raises(vol.Invalid):
        await act(flat, "notify", level="normal", message="x", open=open_)
