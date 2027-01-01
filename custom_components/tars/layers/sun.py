"""When the sun rises and sets at this home."""

from __future__ import annotations

from datetime import date, datetime, time

from homeassistant.const import SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET
from homeassistant.core import HomeAssistant
from homeassistant.helpers.sun import get_astral_observer
from homeassistant.util import dt as dt_util


def sunrise(hass: HomeAssistant, day: date) -> datetime | None:
    return _event(hass, SUN_EVENT_SUNRISE, day)


def sunset(hass: HomeAssistant, day: date) -> datetime | None:
    """The sunset of this calendar day of the home, or None where the sun does not set that day."""
    return _event(hass, SUN_EVENT_SUNSET, day)


def _event(hass: HomeAssistant, event: str, day: date) -> datetime | None:
    from astral import sun

    zone = dt_util.get_default_time_zone()
    try:
        return (sun.sunrise if event == SUN_EVENT_SUNRISE else sun.sunset)(
            get_astral_observer(hass), datetime.combine(day, time(12), zone).date(), tzinfo=zone
        ).astimezone(dt_util.UTC)
    except ValueError:  # in the far north, in summer and in winter
        return None
