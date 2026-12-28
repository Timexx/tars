"""What it looks like outside, for the picture on the home page: how light it is, and whether it snows or will soon.

It only works while a picture is chosen and TARS has been started, and it only listens to the weather for a picture that
can show snow. Otherwise nothing is watched and nothing is asked.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta
from typing import Any, Final, NamedTuple

from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, EVENT_STATE_CHANGED, STATE_UNAVAILABLE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, State, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import DOMAIN, NATURE
from .features.things import Things
from .store import SettingsStore

_LOGGER = logging.getLogger(__name__)

type Json = dict[str, Any]

LOOK_UP: Final = timedelta(minutes=2)
ASK_AGAIN: Final = timedelta(hours=1)
# seconds a weather report gets to answer
WAIT: Final = 30
# degrees of the sun: up to the first it is dark, from the second on it is day
DARK: Final = -6
BRIGHT: Final = 6
SNOWY: Final = ("snowy", "snowy-rainy")
# "soon" is today and this many days after it
SOON: Final = timedelta(days=2)
# the kinds of forecast, best first, each with its number in `WeatherEntityFeature`. Written out here, so that TARS
# does not need the weather integration, which not every home has.
FORECASTS: Final = ((1, "daily"), (4, "twice_daily"), (2, "hourly"))


class _Seen(NamedTuple):
    """What the listeners were told last."""

    light: str = "day"
    snow: str | None = None
    report: str | None = None
    sun: Json | None = None


class Sky:
    def __init__(self, hass: HomeAssistant, store: SettingsStore, things: Things) -> None:
        self._hass, self._store, self._things = hass, store, things
        self._seen = _Seen()
        self._listeners: dict[Callable[[], None], None] = {}
        self._stop: CALLBACK_TYPE | None = None
        # what is only there while a picture is chosen, and only while it can show snow
        self._watching: list[CALLBACK_TYPE] = []
        self._weather: list[CALLBACK_TYPE] = []
        # the report and the kind of forecast it is asked for, and the days on which it expects snow
        self._question: tuple[str | None, str | None] = (None, None)
        self._days: frozenset[date] = frozenset()
        self._asking: asyncio.Task[None] | None = None
        self._again = False

    # ------------------------------------------------------------------ what it says

    @property
    def light(self) -> str:
        """By the height of the sun: day, dusk or dark."""
        return self._seen.light

    @property
    def snow(self) -> str | None:
        """`now`, `soon` or None."""
        return self._seen.snow

    @property
    def report(self) -> str | None:
        """The weather entity that `snow` comes from."""
        return self._seen.report

    @property
    def sun(self) -> Json | None:
        """The half of the day that is running: `up`, `from` and `until`. None where the sun does not rise or set."""
        return self._seen.sun

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call when it says something else than before. Returns how to stop."""
        self._listeners[listener] = None

        def stop() -> None:
            self._listeners.pop(listener, None)

        return stop

    # ------------------------------------------------------------------ start and stop

    async def async_start(self) -> None:
        self._stop = self._store.async_listen(self._review)
        self._review()

    async def async_stop(self) -> None:
        if self._stop:
            self._stop()
            self._stop = None
        # a question that is still open is cancelled, and not waited for
        self._watch_weather(False)
        self._watch(False)

    @callback
    def _review(self) -> None:
        """Settings have changed: take up or let go of what the chosen picture needs."""
        settings = self._store.settings
        picture = settings["look"]["picture"] if settings and self._store.started else "none"
        self._watch(picture != "none")
        self._watch_weather(picture in NATURE)
        self._look()

    @callback
    def _watch(self, wanted: bool) -> None:
        if wanted and not self._watching:
            self._watching = [
                async_track_time_interval(self._hass, self._look, LOOK_UP, cancel_on_shutdown=True),
                # the home may have moved
                self._hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, self._look),
            ]
        elif not wanted:
            while self._watching:
                self._watching.pop()()

    @callback
    def _watch_weather(self, wanted: bool) -> None:
        if wanted and not self._weather:
            self._weather = [
                self._hass.bus.async_listen(EVENT_STATE_CHANGED, self._look, event_filter=_is_news),
                async_track_time_interval(self._hass, self._ask_again, ASK_AGAIN, cancel_on_shutdown=True),
            ]
        elif not wanted:
            while self._weather:
                self._weather.pop()()
            self._question, self._days, self._again = (None, None), frozenset(), False
            if self._asking:
                self._asking.cancel()

    # ------------------------------------------------------------------ looking

    @callback
    def _look(self, _: Any = None) -> None:
        seen = _Seen()
        if self._watching:
            report, snow = self._weather_now() if self._weather else (None, None)
            seen = _Seen(_light(self._things.sun()), snow, report, self._half_of_the_day())
        if seen != self._seen:
            self._seen = seen
            for listener in list(self._listeners):
                listener()

    def _weather_now(self) -> tuple[str | None, str | None]:
        """The report, and what it says about snow. A new report, or one that is back, is asked for its forecast."""
        state = min(
            self._hass.states.async_all("weather"),
            key=lambda state: (_forecast_of(state) is None, state.entity_id),
            default=None,
        )
        question = (state.entity_id, _forecast_of(state)) if state else (None, None)
        if question != self._question:
            self._question, self._days = question, frozenset()
            if question[1]:
                self._ask()
        if state is None:
            return None, None
        if state.state in SNOWY:
            return state.entity_id, "now"
        # by today's date each time: what was expected for yesterday is over, also without a new answer
        today = dt_util.now().date()
        return state.entity_id, "soon" if any(today <= day <= today + SOON for day in self._days) else None

    def _half_of_the_day(self) -> Json | None:
        """From sunrise to sunset while the sun is up, else from the last sunset to the next sunrise."""
        now, today = dt_util.utcnow(), dt_util.now().date()
        turns = sorted(
            (at, up)
            for day in (today + timedelta(days=offset) for offset in range(-2, 3))
            for up, at in ((True, self._things.sunrise(day)), (False, self._things.sunset(day)))
            if at is not None
        )
        past = sum(at <= now for at, _ in turns)
        # in the far north the sun stays up or down for days, then there is no such half
        if not 0 < past < len(turns) or turns[past - 1][1] == turns[past][1]:
            return None
        (since, up), (until, _) = turns[past - 1], turns[past]
        return {"up": up, "from": _local(since), "until": _local(until)}

    # ------------------------------------------------------------------ asking for the forecast

    @callback
    def _ask_again(self, _: datetime) -> None:
        if self._question[1]:
            self._ask()

    @callback
    def _ask(self) -> None:
        self._again = True
        if self._asking is None or self._asking.done() or self._asking.cancelling():
            # not eager: a service that fails at once must not answer while we are still looking
            self._asking = self._hass.async_create_background_task(
                self._async_ask(), f"{DOMAIN} forecast", eager_start=False
            )

    async def _async_ask(self) -> None:
        """One question at a time: what becomes due while one is open is asked after it."""
        while self._again:
            self._again = False
            report, kind = question = self._question
            if kind is None:
                return
            days: frozenset[date] = frozenset()
            try:
                async with asyncio.timeout(WAIT):
                    answer = await self._hass.services.async_call(
                        "weather",
                        "get_forecasts",
                        {"entity_id": report, "type": kind},
                        blocking=True,
                        return_response=True,
                    )
                days = _snow_days(answer[report]["forecast"])
            except Exception as error:  # whatever another integration does: then no snow is known
                _LOGGER.debug("No forecast: %s", type(error).__name__)
            # the answer to a question that is no longer the one is of no use
            if question == self._question:
                self._days = days
                self._look()


def _light(height: float) -> str:
    if height <= DARK:
        return "dark"
    return "dusk" if height < BRIGHT else "day"


def _local(moment: datetime) -> str:
    return dt_util.as_local(moment).isoformat(timespec="seconds")


def _forecast_of(state: State) -> str | None:
    """The kind of forecast to ask this report for. None if it offers none, or can't be reached."""
    offers = state.attributes.get("supported_features")
    if state.state == STATE_UNAVAILABLE or not isinstance(offers, int):
        return None
    return next((kind for number, kind in FORECASTS if offers & number), None)


def _snow_days(forecast: Any) -> frozenset[date]:
    """The days of the home on which snow is expected. What is no entry of a forecast is passed over."""
    days: set[date] = set()
    for entry in forecast:
        if not isinstance(entry, Mapping) or entry.get("condition") not in SNOWY:
            continue
        at = entry.get("datetime")
        if isinstance(at, str) and (moment := dt_util.parse_datetime(at)):
            # without a time zone it is meant as the time of the home
            days.add((dt_util.as_local(moment) if moment.tzinfo else moment).date())
    return frozenset(days)


@callback
def _is_news(data: Mapping[str, Any]) -> bool:
    """For events of new states: whether a weather report came, went, or says something else about the sky."""
    if not data["entity_id"].startswith("weather."):
        return False
    old, new = data["old_state"], data["new_state"]
    return (
        old is None
        or new is None
        or old.state != new.state
        or old.attributes.get("supported_features") != new.attributes.get("supported_features")
    )
