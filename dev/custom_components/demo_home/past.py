"""An invented past, so that a home that was started a minute ago has something to look back on."""

from __future__ import annotations

import json
import math
import random
from datetime import datetime, timedelta

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.db_schema import StateAttributes, States, StatesMeta
from homeassistant.components.recorder.util import session_scope
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .model import Home

DAYS, STEP = 8, timedelta(minutes=10)


def _around(hour: float, warmest: float = 16) -> float:
    return math.cos((hour - warmest) / 24 * 2 * math.pi)


def _values(kind: str, wet: bool, now: float, name: str, times: list[datetime]) -> list[float]:
    """Ends with what is shown now. The same on every computer, warmest in the afternoon, damp after a shower."""
    dice, drift, values = random.Random(name), 0.0, []
    outside = name.startswith("weather")

    def wave(at: datetime) -> float:
        local = dt_util.as_local(at)
        hour = local.hour + local.minute / 60
        if kind == "temperature":
            return (3.2 if outside else 0.8) * _around(hour) + (0.6 * math.sin(at.timestamp() / 170_000) * (3 if outside else 1))
        shower = 19 * math.exp(-(hour - 7) * 1.4) if wet and hour >= 7 else 0
        return (-9 if outside else -3) * _around(hour) + shower

    for left, at in zip(range(len(times) - 1, -1, -1), times, strict=True):
        drift = drift * 0.92 + (dice.random() - 0.5) * (0.16 if kind == "temperature" else 1.4)
        value = now + wave(at) - wave(times[-1]) + drift * min(1, left / 12)
        values.append(round(value, 1) if kind == "temperature" else float(round(min(99, max(12, value)))))
    return values


async def async_invent(hass: HomeAssistant, home: Home) -> int:
    """Write the last days of all thermometers into the history. Returns how many values."""
    instance = get_instance(hass)
    end = dt_util.utcnow() - STEP
    times = [end - STEP * i for i in range(int(timedelta(days=DAYS) / STEP), -1, -1)]
    plain: dict[str, list[str]] = {}
    for device in home.own_devices("air"):
        for kind in ("temperature", "humidity"):
            entity, wet = f"sensor.{device.id}_{kind}", (device.area or "").startswith("bathroom")
            values = _values(kind, wet, device.values[kind], entity, times)
            plain[entity] = [f"{value:.1f}" if kind == "temperature" else f"{value:.0f}" for value in values]
    report: list[str] = []
    if home.weather:
        both = [
            _values(kind, False, home.weather.values[kind], f"weather {kind}", times)
            for kind in ("temperature", "humidity")
        ]
        report = [json.dumps({"temperature": t, "humidity": h, "temperature_unit": "°C"}) for t, h in zip(*both, strict=True)]

    def write() -> int:
        written = 0
        with session_scope(session=instance.get_session()) as session:
            known = {row.entity_id: row.metadata_id for row in session.query(StatesMeta).all()}
            for entity, states in plain.items():
                if entity in known:
                    session.add_all(
                        States(metadata_id=known[entity], state=state, last_updated_ts=at.timestamp())
                        for at, state in zip(times, states, strict=True)
                    )
                    written += len(states)
            if report and "weather.home" in known:
                for at, shared in zip(times, report, strict=True):
                    attributes = StateAttributes(shared_attrs=shared, hash=0)
                    session.add(attributes)
                    session.flush()
                    session.add(
                        States(
                            metadata_id=known["weather.home"],
                            state="cloudy",
                            last_updated_ts=at.timestamp(),
                            attributes_id=attributes.attributes_id,
                        )
                    )
                written += len(report)
        return written

    # the recorder knows an entity once it has written it down
    await instance.async_block_till_done()
    return await instance.async_add_executor_job(write)
