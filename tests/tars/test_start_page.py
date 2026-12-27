"""TARS as the page Home Assistant opens with, and the way back."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from typing import Any

import pytest
import pytest_asyncio
from homeassistant.components import frontend
from homeassistant.components.frontend.storage import async_system_store, async_user_store
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from custom_components.tars.start_page import StartPage
from custom_components.tars.store import Memory


class Interface:
    """What the interface of Home Assistant would show."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    async def opens(self, user: str) -> str:
        own = (await async_user_store(self.hass, user)).data.get("core") or {}
        everybody = (await async_system_store(self.hass)).data.get("core") or {}
        return own.get("default_panel") or everybody.get("default_panel") or "home"

    async def choose(self, page: str | None, user: str | None = None, **more: Any) -> None:
        store = await (async_user_store(self.hass, user) if user else async_system_store(self.hass))
        await store.async_set_item("core", {**more, **({"default_panel": page} if page else {})})

    @property
    def choices(self) -> dict[str, dict[str, Any]]:
        return self.hass.data[frontend.DATA_PANELS_CONFIG]

    def sidebar(self) -> set[str]:
        return {path for path in self.hass.data[frontend.DATA_PANELS] if self.choices.get(path, {}).get("show_in_sidebar", True)}


@pytest.fixture
def interface(hass: HomeAssistant) -> Interface:
    hass.data[frontend.DATA_PANELS_CONFIG] = {}
    hass.data[frontend.DATA_PANELS_STORE] = Store(hass, 1, "frontend_panels")
    for path in ("home", "history", "tars", "my-dashboard"):
        frontend.async_register_built_in_panel(hass, "custom", path, "mdi:home", frontend_url_path=path)
    return Interface(hass)


@pytest_asyncio.fixture
async def page(hass: HomeAssistant, interface: Interface) -> AsyncGenerator[StartPage]:
    memory = Memory(hass)
    await memory.async_load()
    page = StartPage(hass, memory)
    await page.async_load()
    await page.async_start()
    yield page
    await page.async_stop()


@pytest_asyncio.fixture
async def ann(hass: HomeAssistant) -> str:
    return (await hass.auth.async_create_user("Ann")).id


@pytest_asyncio.fixture
async def bob(hass: HomeAssistant) -> str:
    return (await hass.auth.async_create_user("Bob")).id


async def test_nothing_happens_without_an_answer(page: StartPage, interface: Interface, ann: str) -> None:
    assert page.view() == {"on": False, "asked": False}
    assert await interface.opens(ann) == "home" and "home" in interface.sidebar()


async def test_yes_and_back(page: StartPage, interface: Interface, ann: str, bob: str) -> None:
    await interface.choose(None, theme="dark")
    await page.async_set(True, ann)
    assert page.view() == {"on": True, "asked": True}
    assert [await interface.opens(user) for user in (ann, bob)] == ["tars", "tars"]
    assert interface.sidebar() == {"tars", "history", "my-dashboard"}
    await page.async_set(False, bob)
    assert page.view() == {"on": False, "asked": True}
    assert [await interface.opens(user) for user in (ann, bob)] == ["home", "home"]
    assert interface.sidebar() == {"tars", "home", "history", "my-dashboard"} and interface.choices == {}
    # what else Home Assistant keeps there is not touched
    assert (await async_system_store(interface.hass)).data["core"] == {"theme": "dark"}


async def test_no_is_an_answer_and_changes_nothing(page: StartPage, interface: Interface, ann: str) -> None:
    await interface.choose("my-dashboard")
    await page.async_set(False, ann)
    assert page.view() == {"on": False, "asked": True}
    assert await interface.opens(ann) == "my-dashboard" and interface.choices == {}


async def test_the_page_from_before_comes_back(page: StartPage, interface: Interface, ann: str) -> None:
    await interface.choose("my-dashboard")
    interface.choices["home"] = {"show_in_sidebar": False, "icon": "mdi:cat"}
    await page.async_set(True, ann)
    assert interface.sidebar() == {"tars", "history"}
    await page.async_set(True, ann)  # twice is the same as once
    await page.async_set(False, ann)
    assert await interface.opens(ann) == "my-dashboard"
    # the overview had been hidden by somebody before, so it stays hidden
    assert interface.choices == {"home": {"show_in_sidebar": False, "icon": "mdi:cat"}}


async def test_a_page_that_is_gone_does_not_come_back(
    hass: HomeAssistant, page: StartPage, interface: Interface, ann: str
) -> None:
    await interface.choose("my-dashboard")
    await page.async_set(True, ann)
    frontend.async_remove_panel(hass, "my-dashboard")
    await page.async_set(False, ann)
    assert await interface.opens(ann) == "home"


async def test_own_choices(page: StartPage, interface: Interface, ann: str, bob: str) -> None:
    """Who asks for it gets it, even with a page of their own. Everybody else keeps theirs."""
    await interface.choose("history", ann)
    await interface.choose("history", bob)
    await page.async_set(True, ann)
    assert [await interface.opens(user) for user in (ann, bob)] == ["tars", "history"]
    await page.async_set(False, bob)
    assert [await interface.opens(user) for user in (ann, bob)] == ["history", "history"]


async def test_changed_in_home_assistant_itself(page: StartPage, interface: Interface, ann: str) -> None:
    told: list[bool] = []
    page.async_listen(lambda: told.append(page.on))
    await page.async_set(True, ann)
    await interface.choose("history")
    assert told[-1] is False and not page.on
    await page.async_set(True, ann)
    await page.async_set(False, ann)
    assert await interface.opens(ann) == "history" and interface.choices == {}


async def test_changed_in_home_assistant_brings_back_what_was_put_aside(
    hass: HomeAssistant, page: StartPage, interface: Interface, ann: str, bob: str
) -> None:
    await interface.choose("my-dashboard")
    await interface.choose("history", ann)
    await page.async_set(True, ann)
    await interface.choose("home")
    await hass.async_block_till_done()
    assert [await interface.opens(user) for user in (ann, bob)] == ["history", "home"]
    assert interface.choices == {} and page.view() == {"on": False, "asked": True}
    # once only: what is hidden or chosen from now on is nobody's business
    interface.choices["home"] = {"show_in_sidebar": False}
    await interface.choose(None, ann)
    await interface.choose("history")
    await hass.async_block_till_done()
    assert interface.choices == {"home": {"show_in_sidebar": False}} and await interface.opens(ann) == "history"


async def test_changed_while_tars_was_not_running(
    hass: HomeAssistant, page: StartPage, interface: Interface, ann: str
) -> None:
    await interface.choose("history", ann)
    await page.async_set(True, ann)
    await page.async_stop()
    await interface.choose("my-dashboard")
    await page._memory.async_flush()
    memory = Memory(hass)
    await memory.async_load()
    again = StartPage(hass, memory)
    await again.async_load()
    await again.async_start()
    await hass.async_block_till_done()
    assert await interface.opens(ann) == "history" and interface.choices == {}
    await again.async_stop()


async def test_a_second_yes_hides_again(hass: HomeAssistant, page: StartPage, interface: Interface, ann: str) -> None:
    await interface.choose("my-dashboard")
    await page.async_set(True, ann)
    # somebody brings both back in the sidebar, TARS stays the start page
    interface.choices.clear()
    await page.async_set(True, ann)
    assert interface.sidebar() == {"tars", "history"}
    await page.async_set(False, ann)
    assert await interface.opens(ann) == "my-dashboard" and interface.choices == {}
    # the same with the start page taken back in Home Assistant in between
    await page.async_set(True, ann)
    await interface.choose(None)
    await hass.async_block_till_done()
    await page.async_set(True, ann)
    assert interface.sidebar() == {"tars", "history", "my-dashboard"}
    await page.async_set(False, ann)
    assert await interface.opens(ann) == "home" and interface.choices == {}


async def test_an_own_choice_of_tars_stays(page: StartPage, interface: Interface, ann: str) -> None:
    await interface.choose("tars", ann)
    await page.async_set(True, ann)
    await page.async_set(False, ann)
    assert await interface.opens(ann) == "tars"
    await page.async_set(True, ann)
    await page.async_take_back()
    assert await interface.opens(ann) == "home"


async def test_two_at_the_same_time_do_not_mix(
    hass: HomeAssistant, page: StartPage, interface: Interface, ann: str, bob: str
) -> None:
    # neither has been seen yet, so reading their own choice takes a moment
    await asyncio.gather(page.async_set(True, ann), page.async_set(False, ann))
    await hass.async_block_till_done()
    assert await interface.opens(ann) == "home" and interface.choices == {}
    # somebody chooses in Home Assistant while a yes is still on its way
    await asyncio.gather(page.async_set(True, bob), interface.choose("history"))
    await hass.async_block_till_done()
    assert await interface.opens(bob) == "history" and interface.choices == {}


async def test_the_way_back_survives_a_restart(hass: HomeAssistant, page: StartPage, interface: Interface, ann: str) -> None:
    await interface.choose("my-dashboard")
    await page.async_set(True, ann)
    await page._memory.async_flush()
    memory = Memory(hass)
    await memory.async_load()
    again = StartPage(hass, memory)
    await again.async_load()
    assert again.on
    await again.async_set(False, ann)
    assert await interface.opens(ann) == "my-dashboard" and interface.choices == {}


async def test_without_tars_nobody_is_left_with_a_page_that_does_not_exist(
    page: StartPage, interface: Interface, ann: str, bob: str
) -> None:
    await page.async_set(True, ann)
    await interface.choose("tars", bob)
    await page.async_take_back()
    assert [await interface.opens(user) for user in (ann, bob)] == ["home", "home"] and interface.choices == {}


async def test_if_home_assistant_changes_inside_everything_else_goes_on(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(hass: HomeAssistant) -> None:
        raise AttributeError

    monkeypatch.setattr("homeassistant.components.frontend.storage.async_system_store", broken)
    page = StartPage(hass, Memory(hass))
    await page.async_load()
    await page.async_start()
    assert page.view() is None and not page.on
    await page.async_take_back()
