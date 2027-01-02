"""Hold: what people set by hand wins, room by room, until it ends."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest

pytest.importorskip("homeassistant")

import conftest
from conftest import BERLIN, Clock
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.tars.layers.day import DayLayer
from custom_components.tars.layers.hold import HoldLayer
from custom_components.tars.layers.mode import ModeLayer
from custom_components.tars.store import Memory, SettingsStore

PHASES = ("early", "waking", "active", "day", "evening", "winddown", "night")
WORK = dict(zip(PHASES, (330, 375, 420, 510, 1080, 1290, 1365), strict=True))
FREE = dict(zip(PHASES, (480, 525, 600, 720, 1140, 1380, 1500), strict=True))


def at(day: int, hour: int, minute: int = 0, month: int = 6) -> datetime:
    """A moment in Berlin in 2026. 2026-06-10 is a Wednesday, the 12th a Friday, the 15th a Monday."""
    return datetime(2026, month, day, hour, minute, tzinfo=BERLIN)


@pytest.fixture
def home(settings: dict[str, Any]) -> dict[str, Any]:
    house = settings["house"]
    house["plan"] = {"work": dict(WORK), "free": dict(FREE)}
    house["skip"] = {"work": [], "free": []}
    house["freeOwn"] = True
    house["modes"] = dict.fromkeys(("holiday", "away", "guests", "party"), True)
    return settings


class Running:
    """TARS up to the hold layer, as after a start of Home Assistant."""

    def __init__(self, store: SettingsStore, memory: Memory, mode: ModeLayer, day: DayLayer, hold: HoldLayer) -> None:
        self.store, self.memory, self.mode, self.day, self.hold = store, memory, mode, day, hold

    async def change(self, settings: dict[str, Any]) -> None:
        await self.store.async_save(settings, self.store.revision)

    async def stop(self) -> None:
        await self.hold.async_stop()
        await self.day.async_stop()
        await self.mode.async_stop()
        await self.memory.async_flush()


async def run(hass: HomeAssistant, settings: dict[str, Any] | None = None) -> Running:
    store, memory = SettingsStore(hass), Memory(hass)
    await store.async_load()
    await memory.async_load()
    if settings:
        await store.async_save(settings, store.revision)
    mode = ModeLayer(hass, store, memory)
    day = DayLayer(hass, store, memory, mode)
    hold = HoldLayer(hass, store, memory, day)
    await mode.async_start()
    await day.async_start()
    await hold.async_start()
    return Running(store, memory, mode, day, hold)


def handles(hass: HomeAssistant) -> list[Any]:
    """The timers that wait for a point in time."""
    return [
        handle
        for handle in hass.loop._scheduled  # type: ignore[attr-defined]
        if not handle.cancelled() and type(handle._callback).__name__ == "_TrackPointUTCTime"
    ]


@pytest.fixture
def waiting(hass: HomeAssistant) -> Callable[[], list[float]]:
    """When the timers of TARS will fire. Home Assistant has some of its own, which are there before."""
    own = set(handles(hass))
    return lambda: sorted(h._callback.expected_fire_timestamp for h in handles(hass) if h not in own)


@pytest.mark.parametrize(
    ("until", "end"),
    [
        ("hour", at(10, 13)),
        ("night", at(10, 22, 45)),
        ("morning", at(11, 5, 30)),
        (time(13, 0), at(10, 13)),
        (time(11, 0), at(11, 11)),
        (time(12, 0), at(11, 12)),
        (None, at(10, 22, 45)),  # the settings say "night"
    ],
)
async def test_how_long(hass: HomeAssistant, home: dict[str, Any], until: str | time | None, end: datetime) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], until)
    assert tars.hold.holds == {"kitchen": end}
    assert tars.hold.is_held("kitchen")
    assert not tars.hold.is_held("bedroom")
    await tars.stop()


@pytest.mark.parametrize("start", [at(12, 12)])
async def test_a_free_evening(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "night")
    await tars.hold.async_hold(["bedroom"], "morning")
    assert tars.hold.holds == {"kitchen": at(13, 1), "bedroom": at(13, 8)}
    await tars.stop()


@pytest.mark.parametrize("start", [at(10, 23)])
async def test_during_the_night(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "night")
    morning = tars.hold.holds["kitchen"]
    await tars.hold.async_hold(["bedroom"], "morning")
    # until the night, during the night: not a whole day longer, but until the morning
    assert morning < at(11, 12) and tars.hold.holds == {"kitchen": morning, "bedroom": morning}
    home["house"]["plan"]["work"]["night"] = 1410  # 23:30, still to come tonight, but this one waits for the morning
    await tars.change(home)
    assert tars.hold.holds["kitchen"] == morning
    await tars.stop()


async def test_when_night_is_left_out(hass: HomeAssistant, home: dict[str, Any]) -> None:
    home["house"]["skip"]["work"] = ["night"]
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "night")
    assert tars.hold.holds == {"kitchen": at(10, 21, 30)}
    home["house"]["skip"]["work"] = ["night", "winddown"]
    await tars.change(home)
    assert tars.hold.holds == {"kitchen": at(10, 18)}
    home["house"]["skip"] = {kind: ["night", "winddown", "evening"] for kind in ("work", "free")}
    await tars.change(home)  # no evening anywhere: the planned time of the night
    assert tars.hold.holds == {"kitchen": at(10, 22, 45)}
    await tars.stop()


@pytest.mark.parametrize("start", [at(12, 23)])
async def test_days_without_a_morning(hass: HomeAssistant, home: dict[str, Any]) -> None:
    home["house"]["skip"]["free"] = ["early", "waking", "active", "day"]
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "morning")
    # Saturday has none, but "until the morning" still means Saturday, at the time it would begin
    assert tars.hold.holds == {"kitchen": at(13, 8)}
    home["house"]["skip"]["free"] = ["early", "waking"]
    await tars.change(home)
    assert tars.hold.holds == {"kitchen": at(13, 10)}
    home["house"]["skip"] = {kind: ["early", "waking", "active", "day"] for kind in ("work", "free")}
    await tars.change(home)  # no morning anywhere: the planned time of "early" on Saturday
    assert tars.hold.holds == {"kitchen": at(13, 8)}
    await tars.stop()


async def test_the_end_moves_with_the_settings(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "night")
    await tars.hold.async_hold(["bedroom"], "morning")
    await tars.hold.async_hold(["study"], "hour")
    await tars.mode.async_set("holiday", True)
    assert tars.hold.holds == {"kitchen": at(11, 1), "bedroom": at(11, 8), "study": at(10, 13)}
    await tars.mode.async_set("holiday", False)
    assert tars.hold.holds == {"kitchen": at(10, 22, 45), "bedroom": at(11, 5, 30), "study": at(10, 13)}
    await tars.stop()


@pytest.mark.parametrize("start", [at(10, 22)])
async def test_a_night_that_has_begun_under_the_new_plan(
    hass: HomeAssistant, home: dict[str, Any], waiting: Callable[[], list[float]]
) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "night")
    told: list[int] = []
    tars.hold.async_listen(lambda: told.append(len(tars.hold.holds)))
    home["house"]["plan"]["work"].update(winddown=1260, night=1290)  # 21:30, half an hour ago
    await tars.change(home)
    assert tars.hold.holds == {}
    assert told == [0]
    assert len(waiting()) == 1  # only the day layer still waits
    await tars.stop()


async def test_begin_and_end_are_told(hass: HomeAssistant, clock: Clock, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    told: list[tuple[datetime, str, list[str]]] = []

    def note() -> None:
        minute = clock.now.replace(second=0, microsecond=0)  # the test clock overshoots by a hair
        told.append((minute, tars.hold.state, tars.hold.attributes["rooms"]))

    tars.hold.async_listen(note)
    await tars.hold.async_hold(["study", "kitchen"], "hour")
    await clock.on(minutes=30)
    await tars.hold.async_hold(["bedroom"], "hour")
    await clock.to(at(10, 14))
    assert told == [
        (at(10, 12), "2", ["kitchen", "study"]),
        (at(10, 12, 30), "3", ["bedroom", "kitchen", "study"]),
        (at(10, 13), "1", ["bedroom"]),
        (at(10, 13, 30), "0", []),
    ]
    assert not tars.hold.is_held("bedroom")
    await tars.stop()


async def test_a_new_hold_replaces_and_release_ends(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen", "bedroom", "study"], "night")
    await tars.hold.async_hold(["kitchen"], "hour")
    assert tars.hold.holds["kitchen"] == at(10, 13)
    assert tars.hold.state == "3"
    await tars.hold.async_release(["kitchen", "hallway"])
    assert tars.hold.attributes == {"rooms": ["bedroom", "study"]}
    told: list[None] = []
    tars.hold.async_listen(lambda: told.append(None))
    await tars.hold.async_release(["kitchen"])
    assert told == []
    await tars.hold.async_release()
    assert tars.hold.holds == {}
    assert told == [None]
    await tars.stop()


async def test_what_cannot_be_held(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass)
    with pytest.raises(ServiceValidationError):
        await tars.hold.async_hold(["kitchen"])
    await tars.change(home)
    with pytest.raises(ServiceValidationError) as error:
        await tars.hold.async_hold(["kitchen", "cellar"])
    assert error.value.translation_key == "unknown_room"
    with pytest.raises(ValueError):
        await tars.hold.async_hold(["kitchen"], "forever")
    assert tars.hold.holds == {}
    await tars.stop()


async def test_a_room_that_is_removed(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen", "terrace"])
    home["rooms"] = [room for room in home["rooms"] if room["id"] != "terrace"]
    home["devices"] = {key: value for key, value in home["devices"].items() if value.get("room") != "terrace"}
    await tars.change(home)
    assert list(tars.hold.holds) == ["kitchen"]
    await tars.stop()


async def test_survives_a_restart(
    hass: HomeAssistant, clock: Clock, home: dict[str, Any], waiting: Callable[[], list[float]]
) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "hour")
    await tars.hold.async_hold(["bedroom"], "night")
    await tars.hold.async_hold(["study"], time(20, 0))
    await tars.stop()
    assert waiting() == []

    await clock.to(at(10, 15))  # the hour ended while TARS was off
    again = await run(hass)
    assert again.hold.holds == {"bedroom": at(10, 22, 45), "study": at(10, 20)}
    home["house"]["plan"]["work"]["night"] = 1380  # what was chosen is still known
    await again.change(home)
    assert again.hold.holds == {"bedroom": at(10, 23), "study": at(10, 20)}
    await clock.to(at(11, 9))
    assert again.hold.holds == {}
    await again.stop()

    last = await run(hass)
    assert last.hold.holds == {}
    await last.stop()


@pytest.mark.parametrize("start", [at(25, 2, 50, month=10)])  # the first 02:50, summer time
async def test_when_the_clock_goes_back(
    hass: HomeAssistant, clock: Clock, home: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    # the test clock reads its time in Berlin, and freezegun forgets which of the two hours that is
    monkeypatch.setattr(conftest, "BERLIN", UTC)
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "hour")
    await tars.hold.async_hold(["bedroom"], time(2, 30))  # comes once more, in forty minutes
    assert tars.hold.holds == {
        "kitchen": datetime(2026, 10, 25, 1, 50, tzinfo=UTC),
        "bedroom": datetime(2026, 10, 25, 1, 30, tzinfo=UTC),
    }
    # moments in UTC: adding minutes to a local time would jump over the repeated hour
    await clock.to(datetime(2026, 10, 25, 1, 29, tzinfo=UTC))
    assert tars.hold.state == "2"
    await clock.to(datetime(2026, 10, 25, 1, 30, tzinfo=UTC))
    assert tars.hold.attributes == {"rooms": ["kitchen"]}
    await clock.to(datetime(2026, 10, 25, 1, 50, tzinfo=UTC))
    assert tars.hold.holds == {}
    await tars.stop()


@pytest.mark.parametrize("start", [at(29, 1, 30, month=3)])
async def test_when_the_clock_goes_forward(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "hour")
    await tars.hold.async_hold(["bedroom"], time(2, 30))  # this time does not exist tonight
    assert tars.hold.holds == {
        "kitchen": datetime(2026, 3, 29, 1, 30, tzinfo=UTC),
        "bedroom": datetime(2026, 3, 29, 1, 30, tzinfo=UTC),
    }
    assert tars.hold.holds["kitchen"] - datetime.now(UTC) == timedelta(hours=1)
    await tars.stop()


async def test_stopping_leaves_nothing(
    hass: HomeAssistant, home: dict[str, Any], waiting: Callable[[], list[float]]
) -> None:
    listening = hass.bus.async_listeners().get("core_config_updated", 0)
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "night")
    await tars.stop()
    assert waiting() == []
    assert hass.bus.async_listeners().get("core_config_updated", 0) == listening
    told: list[None] = []
    tars.hold.async_listen(lambda: told.append(None))
    home["house"]["plan"]["work"]["night"] = 1380
    await tars.change(home)
    await tars.mode.async_set("holiday", True)
    assert told == []
    assert waiting() == []


# ------------------------------------------------------------------ by hand


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (at(10, 22, 44), at(10, 22, 45)),  # a minute before the night
        (at(10, 22, 45), at(11, 5, 30)),  # it has begun
        (at(11, 1), at(11, 5, 30)),
        (at(11, 5, 29), at(11, 5, 30)),
        (at(11, 5, 30), at(11, 22, 45)),  # the morning
    ],
)
async def test_until_night_around_the_night(hass: HomeAssistant, home: dict[str, Any], end: datetime) -> None:
    tars = await run(hass, home)
    tars.hold.hold_by_hand("kitchen")
    assert tars.hold.holds == {"kitchen": end}
    await tars.stop()


async def test_by_hand_and_asked_for(hass: HomeAssistant, clock: Clock, home: dict[str, Any]) -> None:
    home["house"]["hold"] = "hour"
    tars = await run(hass, home)
    tars.hold.hold_by_hand("kitchen")
    assert tars.hold.is_by_hand("kitchen") and tars.hold.holds == {"kitchen": at(10, 13)}
    await clock.on(minutes=20)
    tars.hold.hold_by_hand("kitchen")  # used again: from now
    assert tars.hold.holds["kitchen"] >= at(10, 13, 20)
    await tars.hold.async_hold(["kitchen"], "morning")
    assert not tars.hold.is_by_hand("kitchen")
    tars.hold.hold_by_hand("kitchen")  # shorter than what was asked for
    assert not tars.hold.is_by_hand("kitchen") and tars.hold.holds == {"kitchen": at(11, 5, 30)}
    tars.hold.hold_by_hand("bedroom")
    await tars.stop()

    again = await run(hass)
    assert again.hold.is_by_hand("bedroom") and not again.hold.is_by_hand("kitchen")
    await clock.to(at(10, 14))
    assert not again.hold.is_by_hand("bedroom")
    await again.stop()


async def test_by_hand_before_the_first_settings(hass: HomeAssistant) -> None:
    tars = await run(hass)
    tars.hold.hold_by_hand("kitchen")
    assert tars.hold.holds == {}
    await tars.stop()


async def test_an_asked_hold_stays_asked_for_until_its_end(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "hour")
    tars.hold.hold_by_hand("kitchen")  # the settings say "until night", which is longer
    assert not tars.hold.is_by_hand("kitchen")  # until 13:00 it is still what somebody asked for
    await tars.stop()


async def test_a_room_is_lent_and_goes_on_as_if_nothing_had_been(
    hass: HomeAssistant, clock: Clock, home: dict[str, Any]
) -> None:
    tars = await run(hass, home)
    assert tars.hold.lend("kitchen") is None  # nobody is in charge there
    tars.hold.hold_by_hand("kitchen")
    lent = tars.hold.lend("kitchen")
    assert lent and not tars.hold.is_held("kitchen") and tars.hold.still(lent)
    await clock.to(at(10, 15))
    assert tars.hold.give_back("kitchen", lent)
    # until the same end as before, and still only because of what somebody did by hand
    assert tars.hold.holds == {"kitchen": at(10, 22, 45)} and tars.hold.is_by_hand("kitchen")
    await tars.stop()


async def test_what_somebody_asked_for_is_never_lent(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    await tars.hold.async_hold(["kitchen"], "morning")
    assert tars.hold.lend("kitchen") is None and tars.hold.holds == {"kitchen": at(11, 5, 30)}
    await tars.stop()


async def test_somebody_else_has_used_the_room_since(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    tars.hold.hold_by_hand("kitchen")
    lent = tars.hold.lend("kitchen")
    assert lent
    await tars.hold.async_hold(["kitchen"], "hour")
    assert not tars.hold.give_back("kitchen", lent)
    assert tars.hold.holds == {"kitchen": at(10, 13)} and not tars.hold.is_by_hand("kitchen")
    await tars.stop()


async def test_what_was_lent_for_too_long_does_not_come_back(
    hass: HomeAssistant, clock: Clock, home: dict[str, Any]
) -> None:
    tars = await run(hass, home)
    tars.hold.hold_by_hand("kitchen")
    lent = tars.hold.lend("kitchen")
    assert lent
    await clock.to(at(10, 22, 46))
    assert not tars.hold.still(lent) and not tars.hold.give_back("kitchen", lent)
    assert not tars.hold.is_held("kitchen")
    await tars.stop()


async def test_the_end_of_what_is_lent_moves_with_the_plan(hass: HomeAssistant, home: dict[str, Any]) -> None:
    tars = await run(hass, home)
    tars.hold.hold_by_hand("kitchen")
    lent = tars.hold.lend("kitchen")
    assert lent
    home["house"]["plan"]["work"]["night"] = 1410
    await tars.change(home)
    assert tars.hold.give_back("kitchen", lent) and tars.hold.holds == {"kitchen": at(10, 23, 30)}
    await tars.stop()
