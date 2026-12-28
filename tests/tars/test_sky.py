"""What the picture on the home page knows of the sky: how light it is, and whether it snows or will soon."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from typing import Any

import pytest
import pytest_asyncio
from conftest import BERLIN, Clock
from homeassistant.components.weather import WeatherEntityFeature
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError

from custom_components.tars import sky as sky_module
from custom_components.tars.features.things import Things
from custom_components.tars.sky import Sky
from custom_components.tars.store import SettingsStore

HOME = "weather.home"
DAILY, HOURLY, TWICE = 1, 2, 4


def at(day: int, hour: int = 12, minute: int = 0, month: int = 6) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=BERLIN)


def expects(day: int, condition: str = "snowy", hour: int = 12) -> dict[str, Any]:
    """An entry of a forecast for this day of June."""
    return {"datetime": at(day, hour).isoformat(), "condition": condition}


async def settle(hass: HomeAssistant) -> None:
    """A question to the weather report runs beside everything else, so it has to be given its turns."""
    for _ in range(20):
        await asyncio.sleep(0)
    await hass.async_block_till_done()


class Outside:
    """A sky over an invented town, with a weather service that says what the test wants."""

    def __init__(self, hass: HomeAssistant, store: SettingsStore, settings: dict[str, Any]) -> None:
        self.hass, self.store, self.settings = hass, store, settings
        self.sky = Sky(hass, store, Things(hass, store))
        self.told: list[tuple[str, str | None, str | None, dict[str, Any] | None]] = []
        self.sky.async_listen(lambda: self.told.append(self.says()))
        # every question: which report, which kind of forecast
        self.asked: list[tuple[str, str]] = []
        self.forecast: list[dict[str, Any]] = []
        self.answer: Any = None  # instead of the usual answer
        self.fails: Exception | None = None
        self.waits: asyncio.Event | None = None
        self.open = self.most_open = self.cancelled = 0

    def says(self) -> tuple[str, str | None, str | None, dict[str, Any] | None]:
        return self.sky.light, self.sky.snow, self.sky.report, self.sky.sun

    async def _forecasts(self, call: ServiceCall) -> Any:
        report = call.data["entity_id"]
        self.asked.append((report, call.data["type"]))
        self.open += 1
        self.most_open = max(self.most_open, self.open)
        try:
            if self.waits:
                await self.waits.wait()
            if self.fails:
                raise self.fails
            return {report: {"forecast": self.forecast}} if self.answer is None else self.answer
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        finally:
            self.open -= 1

    def service(self) -> None:
        self.hass.services.async_register(
            "weather", "get_forecasts", self._forecasts, supports_response=SupportsResponse.ONLY
        )

    async def report(
        self, condition: str = "cloudy", entity: str = HOME, offers: int | None = DAILY, **more: Any
    ) -> None:
        attributes = dict(more) if offers is None else {"supported_features": offers, **more}
        self.hass.states.async_set(entity, condition, attributes)
        await settle(self.hass)

    async def save(self) -> None:
        await self.store.async_save(self.settings, self.store.revision)
        await settle(self.hass)

    async def choose(self, picture: str) -> None:
        self.settings["look"] = {"picture": picture, "animals": True}
        await self.save()

    async def begin(self, picture: str = "mountains", done: bool = True) -> None:
        self.settings["look"] = {"picture": picture, "animals": True}
        await self.save()
        await self.store.async_set_place({"page": "done", "done": done})
        await self.sky.async_start()
        await settle(self.hass)


@pytest_asyncio.fixture
async def outside(hass: HomeAssistant, settings: dict[str, Any]) -> AsyncGenerator[Outside]:
    await hass.config.async_update(latitude=52.5, longitude=13.4, elevation=40)
    store = SettingsStore(hass)
    made = Outside(hass, store, settings)
    made.service()
    yield made
    await made.sky.async_stop()


def test_the_numbers_are_those_of_home_assistant() -> None:
    assert dict((kind, number) for number, kind in sky_module.FORECASTS) == {
        "daily": WeatherEntityFeature.FORECAST_DAILY,
        "twice_daily": WeatherEntityFeature.FORECAST_TWICE_DAILY,
        "hourly": WeatherEntityFeature.FORECAST_HOURLY,
    }


# ---------------------------------------------------------------- only while it is needed


@pytest.mark.parametrize(("picture", "done"), [("none", True), ("mountains", False), ("none", False)])
async def test_without_a_picture_nothing_is_done(
    outside: Outside, clock: Clock, picture: str, done: bool
) -> None:
    await outside.report("snowy")
    await outside.begin(picture, done=done)
    await outside.report("cloudy")
    await clock.to(at(10, 23, 30))
    assert (outside.asked, outside.told, outside.says()) == ([], [], ("day", None, None, None))


@pytest.mark.parametrize("picture", ["door", "flow", "arc", "lights"])
async def test_a_picture_without_land_asks_no_weather(outside: Outside, clock: Clock, picture: str) -> None:
    await outside.report("snowy")
    await outside.begin(picture)
    await clock.on(hours=2)
    assert (outside.asked, outside.sky.snow, outside.sky.report) == ([], None, None)
    assert outside.sky.sun and outside.sky.light == "day"


async def test_tars_has_to_be_started(outside: Outside) -> None:
    await outside.report()
    await outside.begin(done=False)
    assert outside.asked == []
    await outside.store.async_set_place({"page": "done", "done": True})
    await settle(outside.hass)
    assert outside.asked == [(HOME, "daily")]


async def test_choosing_another_picture_stops_and_starts_at_once(outside: Outside, clock: Clock) -> None:
    outside.waits = asyncio.Event()
    await outside.report()
    await outside.begin("sea")
    assert outside.open == 1
    await outside.choose("none")
    assert (outside.open, outside.cancelled, outside.says()) == (0, 1, ("day", None, None, None))
    told = len(outside.told)
    await outside.report("snowy")
    await clock.to(at(11, 1))
    assert (len(outside.asked), len(outside.told)) == (1, told)

    outside.waits = None
    await outside.choose("sea")
    assert (outside.sky.light, outside.sky.snow, len(outside.asked)) == ("dark", "now", 2)
    await outside.choose("arc")
    await clock.on(hours=2)
    assert (outside.sky.snow, outside.sky.report, len(outside.asked)) == (None, None, 2)


async def test_stopping_cancels_an_open_question(outside: Outside, clock: Clock) -> None:
    outside.waits = asyncio.Event()
    await outside.report()
    await outside.begin()
    await outside.sky.async_stop()
    await settle(outside.hass)
    assert (outside.open, outside.cancelled) == (0, 1)
    told = len(outside.told)
    await outside.report("snowy")
    await outside.choose("forest")
    await clock.to(at(11, 1))
    assert (len(outside.asked), len(outside.told)) == (1, told)


# ---------------------------------------------------------------- the light


@pytest.mark.parametrize(
    ("moment", "light"),
    [
        (at(10, 12), "day"), (at(10, 20), "day"), (at(10, 21), "dusk"), (at(10, 22), "dusk"), (at(10, 23), "dark"),
        (at(11, 1), "dark"), (at(11, 4), "dusk"), (at(11, 7), "day"),
    ],
)  # fmt: skip
async def test_how_light_it_is(outside: Outside, clock: Clock, moment: datetime, light: str) -> None:
    await outside.begin("door")
    await clock.to(moment)
    assert outside.sky.light == light


async def test_told_once_for_each_change(outside: Outside, clock: Clock) -> None:
    await outside.begin("door")
    outside.told.clear()
    await clock.to(at(10, 23, 45))
    # dusk, then the sun goes down, which is another half of the day, then dark
    assert [(light, sun["up"]) for light, _, _, sun in outside.told if sun] == [
        ("dusk", True), ("dusk", False), ("dark", False),
    ]  # fmt: skip


# ---------------------------------------------------------------- the two halves of a day


@pytest.mark.parametrize(
    ("moment", "up", "since", "until"),
    [
        (at(10, 12), True, (10, 4), (10, 21)),
        (at(10, 23), False, (10, 21), (11, 4)),
        (at(11, 0, 2), False, (10, 21), (11, 4)),
        (at(11, 4, 30), False, (10, 21), (11, 4)),
        (at(11, 5), True, (11, 4), (11, 21)),
    ],
)
async def test_the_half_of_the_day(
    outside: Outside, clock: Clock, moment: datetime, up: bool, since: tuple[int, int], until: tuple[int, int]
) -> None:
    await outside.begin("arc")
    await clock.to(moment)
    sun = outside.sky.sun
    assert sun
    ends = [datetime.fromisoformat(sun[key]) for key in ("from", "until")]
    assert (sun["up"], [(end.day, end.hour) for end in ends]) == (up, [since, until])
    assert all(end.utcoffset() == timedelta(hours=2) for end in ends)
    assert ends[0] <= clock.now < ends[1]


async def test_the_times_of_a_half_stay_as_they_are(outside: Outside, clock: Clock) -> None:
    await outside.begin("arc")
    first = outside.sky.sun
    outside.told.clear()
    await clock.to(at(10, 20))
    assert (outside.sky.sun, outside.told) == (first, [])


@pytest.mark.parametrize(("start", "light"), [(at(20, 0, 30), "day"), (at(20, 12, month=12), "dark")])
async def test_far_north_the_sun_neither_rises_nor_sets(hass: HomeAssistant, outside: Outside, light: str) -> None:
    await hass.config.async_update(latitude=80.0)
    await outside.begin("arc")
    assert (outside.sky.sun, outside.sky.light) == (None, light)


async def test_the_home_may_move(hass: HomeAssistant, outside: Outside) -> None:
    await outside.begin("arc")
    await hass.config.async_update(latitude=80.0)
    await settle(hass)
    assert outside.sky.sun is None


# ---------------------------------------------------------------- snow


@pytest.mark.parametrize(
    ("condition", "snow"),
    [("snowy", "now"), ("snowy-rainy", "now"), ("rainy", None), ("hail", None), ("unknown", None)],
)
async def test_snow_now(outside: Outside, condition: str, snow: str | None) -> None:
    await outside.report(condition)
    await outside.begin()
    assert (outside.sky.snow, outside.sky.report) == (snow, HOME)


@pytest.mark.parametrize(
    ("offers", "kind"),
    [
        (DAILY, "daily"), (TWICE, "twice_daily"), (HOURLY, "hourly"), (DAILY | HOURLY | TWICE, "daily"),
        (HOURLY | TWICE, "twice_daily"),
    ],
)  # fmt: skip
async def test_snow_soon_by_each_kind_of_forecast(outside: Outside, offers: int, kind: str) -> None:
    outside.forecast = [expects(10, "cloudy"), expects(11, "snowy-rainy")]
    await outside.report(offers=offers)
    await outside.begin()
    assert (outside.asked, outside.sky.snow) == ([(HOME, kind)], "soon")


@pytest.mark.parametrize(("day", "snow"), [(9, None), (10, "soon"), (11, "soon"), (12, "soon"), (13, None)])
async def test_soon_is_today_and_two_days_more(outside: Outside, day: int, snow: str | None) -> None:
    outside.forecast = [expects(day)]
    await outside.report()
    await outside.begin()
    assert outside.sky.snow == snow


@pytest.mark.parametrize(
    ("moment", "snow"),
    [
        # half past midnight here, still the day before in London
        ("2026-06-12T22:30:00+00:00", None),
        ("2026-06-12T21:30:00+00:00", "soon"),
        ("2026-06-09T22:30:00+00:00", "soon"),
        ("2026-06-09T21:30:00+00:00", None),
        # without a time zone it is the time of the home
        ("2026-06-12T23:30:00", "soon"),
        ("2026-06-12", "soon"),
    ],
)
async def test_the_days_are_those_of_the_home(outside: Outside, moment: str, snow: str | None) -> None:
    outside.forecast = [{"datetime": moment, "condition": "snowy"}]
    await outside.report()
    await outside.begin()
    assert outside.sky.snow == snow


@pytest.mark.parametrize("start", [at(10, 23, 30)])
async def test_after_midnight_without_a_new_answer(outside: Outside, clock: Clock) -> None:
    outside.forecast = [expects(10)]
    await outside.report()
    await outside.begin()
    assert outside.sky.snow == "soon"
    await clock.to(at(11, 0, 3))
    assert (outside.sky.snow, len(outside.asked)) == (None, 1)


@pytest.mark.parametrize("start", [at(10, 23, 30)])
async def test_a_day_comes_into_sight_after_midnight(outside: Outside, clock: Clock) -> None:
    outside.forecast = [expects(13)]
    await outside.report()
    await outside.begin()
    assert outside.sky.snow is None
    await clock.to(at(11, 0, 3))
    assert (outside.sky.snow, len(outside.asked)) == ("soon", 1)


async def test_asked_once_an_hour(outside: Outside, clock: Clock) -> None:
    await outside.report(temperature=4)
    await outside.begin()
    outside.forecast = [expects(11)]
    await outside.report(temperature=5)
    await outside.report("sunny", temperature=5)
    await clock.on(minutes=59)
    assert (len(outside.asked), outside.sky.snow) == (1, None)
    await clock.on(minutes=2)
    await settle(outside.hass)
    assert (len(outside.asked), outside.sky.snow) == (2, "soon")


async def test_only_the_sky_of_a_report_counts(outside: Outside) -> None:
    await outside.report(temperature=4)
    await outside.begin()
    outside.told.clear()
    await outside.report(temperature=-4)
    assert outside.told == []
    await outside.report("snowy", temperature=-4)
    assert [snow for _, snow, _, _ in outside.told] == ["now"]


async def test_without_a_report(outside: Outside) -> None:
    await outside.begin()
    assert (outside.sky.snow, outside.sky.report, outside.asked) == (None, None, [])
    outside.forecast = [expects(11)]
    await outside.report()
    assert (outside.sky.snow, outside.sky.report, outside.asked) == ("soon", HOME, [(HOME, "daily")])
    outside.hass.states.async_remove(HOME)
    await settle(outside.hass)
    assert (outside.sky.snow, outside.sky.report) == (None, None)


async def test_a_report_that_is_away_and_back(outside: Outside) -> None:
    outside.forecast = [expects(11)]
    await outside.report()
    await outside.begin()
    await outside.report("unavailable")
    assert (outside.sky.snow, len(outside.asked)) == (None, 1)
    await outside.report()
    assert (outside.sky.snow, len(outside.asked)) == ("soon", 2)


@pytest.mark.parametrize("offers", [0, None, "1", 8])
async def test_a_report_without_a_forecast(outside: Outside, offers: Any) -> None:
    await outside.report("snowy", offers=offers)
    await outside.begin()
    assert (outside.sky.snow, outside.asked) == ("now", [])


async def test_a_report_that_learns_to_forecast(outside: Outside) -> None:
    outside.forecast = [expects(11)]
    await outside.report(offers=0)
    await outside.begin()
    await outside.report(offers=HOURLY)
    assert (outside.sky.snow, outside.asked) == ("soon", [(HOME, "hourly")])


async def test_two_reports(outside: Outside) -> None:
    """One that can be reached and looks ahead comes first, then by name. Always the same one."""
    await outside.report("snowy", entity="weather.alpha", offers=0)
    await outside.report("unavailable", entity="weather.beta")
    await outside.report(entity="weather.delta")
    await outside.report(entity="weather.gamma")
    await outside.begin()
    assert (outside.sky.report, outside.sky.snow) == ("weather.delta", None)
    await outside.report(entity="weather.beta")
    assert (outside.sky.report, outside.asked[-1]) == ("weather.beta", ("weather.beta", "daily"))
    for entity in ("weather.beta", "weather.delta", "weather.gamma"):
        await outside.report("unavailable", entity=entity)
    assert (outside.sky.report, outside.sky.snow) == ("weather.alpha", "now")


# ---------------------------------------------------------------- when the question goes wrong


async def test_without_the_service(outside: Outside) -> None:
    outside.hass.services.async_remove("weather", "get_forecasts")
    await outside.report()
    await outside.begin()
    assert (outside.sky.snow, outside.sky.report) == (None, HOME)


@pytest.mark.parametrize("failure", [HomeAssistantError("gone"), ValueError("odd"), KeyError("x"), TimeoutError()])
async def test_a_failing_service_means_no_snow(outside: Outside, clock: Clock, failure: Exception) -> None:
    outside.forecast = [expects(11)]
    await outside.report()
    await outside.begin()
    assert outside.sky.snow == "soon"
    outside.fails = failure
    await clock.on(minutes=61)
    await settle(outside.hass)
    assert (len(outside.asked), outside.sky.snow) == (2, None)


@pytest.mark.parametrize(
    "answer",
    [
        {}, {HOME: None}, {HOME: {}}, {HOME: {"forecast": None}}, {HOME: {"forecast": 3}}, {HOME: {"forecast": "snowy"}},
        {"weather.other": {"forecast": [expects(11)]}},
        {HOME: {"forecast": [None, "snowy", {}, {"condition": "snowy"}, {"datetime": 5, "condition": "snowy"}]}},
        {HOME: {"forecast": [{"datetime": "tomorrow", "condition": "snowy"}, {"datetime": "2026-06-11"}]}},
        {HOME: {"forecast": [{"datetime": "2026-13-41T00:00:00", "condition": "snowy"}]}},
        {HOME: {"forecast": [{"datetime": "2026-06-11", "condition": ["snowy"]}]}},
    ],
)  # fmt: skip
async def test_a_strange_answer_means_no_snow(outside: Outside, answer: Any) -> None:
    outside.answer = answer
    await outside.report()
    await outside.begin()
    assert (len(outside.asked), outside.sky.snow) == (1, None)


async def test_a_slow_service_is_given_up(outside: Outside, clock: Clock) -> None:
    outside.waits, outside.forecast = asyncio.Event(), [expects(11)]
    await outside.report()
    # starting does not wait for the answer
    await outside.begin()
    assert (outside.open, outside.sky.snow, outside.sky.light) == (1, None, "day")
    await clock.on(seconds=29)
    assert outside.open == 1
    await clock.on(seconds=2)
    await settle(outside.hass)
    assert (outside.open, outside.cancelled, outside.sky.snow) == (0, 1, None)
    outside.waits = None
    await clock.on(hours=1)
    await settle(outside.hass)
    assert outside.sky.snow == "soon"


async def test_never_two_questions_at_once(outside: Outside) -> None:
    outside.waits, outside.forecast = asyncio.Event(), [expects(11)]
    await outside.report()
    await outside.begin()
    # another report is chosen while the first is still thinking, and then once more
    await outside.report(entity="weather.alpha")
    await outside.report(entity="weather.aaa", offers=HOURLY)
    assert outside.asked == [(HOME, "daily")]
    outside.waits.set()
    await settle(outside.hass)
    assert outside.asked == [(HOME, "daily"), ("weather.aaa", "hourly")]
    assert (outside.most_open, outside.sky.snow, outside.sky.report) == (1, "soon", "weather.aaa")
