"""Room air: says when a room has been too damp or too dry for long, see docs/features.md. It switches nothing."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final

from homeassistant.const import EVENT_HOMEASSISTANT_STOP, EVENT_STATE_CHANGED
from homeassistant.core import Event, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import Feature, Json

MEMORY: Final = "climate"
HOUR: Final = 3600
# whole hours kept besides the running one, and how much must be known of a sensor before it counts
KEPT: Final = 24
ENOUGH: Final = 6 * HOUR
# points it has to be inside of what is good before all is right again
INSIDE: Final = 2

# English and German, docs/voice.md applies. Day and time, because the message may stay for days.
TEXTS: Final = {
    "damp": (
        "Too damp since {day}, {time}: {mean} % on average. Good is {low} to {high} %.",
        "Seit {day}, {time} Uhr, zu feucht: im Schnitt {mean} %. Gut sind {low} bis {high} %.",
    ),
    "dry": (
        "Too dry since {day}, {time}: {mean} % on average. Good is {low} to {high} %.",
        "Seit {day}, {time} Uhr, zu trocken: im Schnitt {mean} %. Gut sind {low} bis {high} %.",
    ),
}
DAYS: Final = (
    ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"),
)


def _humidity(state: State | None) -> float | None:
    """What a sensor says, or None if that is no answer."""
    try:
        value = float(state.state) if state else None
    except ValueError:
        return None
    return value if value is not None and 0 <= value <= 100 else None


def _verdict(bad: str | None, mean: int, low: int, high: int) -> str | None:
    """It begins outside and ends well inside, so a mean at the limit does not come and go."""
    if (bad == "damp" and mean > high - INSIDE) or mean > high:
        return "damp"
    if (bad == "dry" and mean < low + INSIDE) or mean < low:
        return "dry"
    return None


class Climate(Feature):
    """Keeps one mean per clock hour and sensor, and judges each room by the mean of the last day."""

    key = "climate"

    def begin(self) -> None:
        saved = self.memory.get(MEMORY) or {}
        # sensor -> clock hour -> [value times seconds, seconds]
        self._hours: dict[str, dict[int, list[float]]] = {
            sensor: {int(hour): sums for hour, sums in hours.items()}
            for sensor, hours in saved.get("hours", {}).items()
        }
        # room -> {"bad", "since"}
        self._bad: dict[str, dict[str, str]] = saved.get("bad", {})
        # room -> its sensors, entity -> sensor, sensor -> what it says and since when
        self._rooms: dict[str, list[str]] = {}
        self._entities: dict[str, str] = {}
        self._last: dict[str, tuple[float | None, float]] = {}
        self._told: Json | None = None

        @callback
        def watched(data: Mapping[str, Any]) -> bool:
            return data["entity_id"] in self._entities

        self.stops += [
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._changed, event_filter=watched),
            # Home Assistant stops without stopping TARS
            self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._stopping),
        ]

    async def async_stop(self) -> None:
        if self.running:
            self._stopping()
        await super().async_stop()

    def shown(self, sees: Callable[[str], bool]) -> Json:
        if not self.active:
            return {}
        seen = {sensor for entity, sensor in self._entities.items() if sees(entity)}
        view = self._view()
        view["air"] = {room: air for room, air in view["air"].items() if seen.intersection(self._rooms[room])}
        return view

    @callback
    def async_review(self) -> None:
        self._count()
        entities: dict[str, str] = {}
        self._rooms = {}
        for room, found in self._find().items():
            self._rooms[room] = list(found.values())
            entities |= found
        if entities != self._entities:
            now = dt_util.utcnow().timestamp()
            # also read anew when a sensor goes by another name now
            self._last = {
                sensor: self._last[sensor]
                if self._entities.get(entity) == sensor
                else (_humidity(self.hass.states.get(entity)), now)
                for entity, sensor in entities.items()
            }
            self._entities = entities
        if not self.active:
            self.forget("hour")
        elif not self.waits("hour"):
            self._wait_for_the_hour()
        if self._judge():
            self._save()
        self._tell_if_new()

    def _find(self) -> dict[str, dict[str, str]]:
        """The watched rooms that can measure, each with entity -> sensor."""
        if not self.active:
            return {}
        registry = er.async_get(self.hass)
        rooms: dict[str, dict[str, str]] = {}
        counted: set[str] = set()
        for room in self.options["rooms"]:
            if self.things.room(room) is None:
                continue
            for device, found in self.things.devices.items():
                entity = self.things.entity(device, "humidity")
                if found["room"] != room or entity is None or entity in counted:
                    continue
                counted.add(entity)
                entry = registry.async_get(entity)
                # the id in the registry stays when somebody renames the entity
                rooms.setdefault(room, {})[entity] = entry.id if entry else entity
        return rooms

    # ------------------------------------------------------------------ measuring

    @callback
    def _count(self) -> None:
        """Note how long every sensor has said what it says, hour by hour."""
        now = dt_util.utcnow().timestamp()
        for sensor, (value, since) in self._last.items():
            while value is not None and since < now:
                hour = int(since // HOUR)
                until = min(now, (hour + 1) * HOUR)
                sums = self._hours.setdefault(sensor, {}).setdefault(hour, [0.0, 0.0])
                sums[0] += value * (until - since)
                sums[1] += until - since
                since = until
            self._last[sensor] = (value, now)
        oldest = int(now // HOUR) - KEPT
        self._hours = {
            sensor: kept
            for sensor, hours in self._hours.items()
            if (kept := {hour: sums for hour, sums in hours.items() if hour >= oldest})
        }

    @callback
    def _changed(self, event: Event[Any]) -> None:
        if (sensor := self._entities.get(event.data["entity_id"])) is None:
            return
        self._count()
        self._last[sensor] = (_humidity(event.data["new_state"]), dt_util.utcnow().timestamp())
        if self._judge():
            self._save()
        self._tell_if_new()

    @callback
    def _wait_for_the_hour(self) -> None:
        now = dt_util.utcnow().timestamp()
        self.at("hour", dt_util.utc_from_timestamp((now // HOUR + 1) * HOUR), self._hour)

    @callback
    def _hour(self) -> None:
        self._count()
        self._judge()
        self._save()
        self._wait_for_the_hour()
        self._tell_if_new()

    @callback
    def _stopping(self, _: Event[Any] | None = None) -> None:
        self._count()
        self._save()

    @callback
    def _save(self) -> None:
        if self._hours or self._bad or self.memory.get(MEMORY):
            self.memory.async_set(
                MEMORY,
                {
                    "hours": {
                        sensor: {str(hour): sums for hour, sums in hours.items()}
                        for sensor, hours in self._hours.items()
                    },
                    "bad": self._bad,
                },
            )

    # ------------------------------------------------------------------ judging

    def _mean(self, sensors: list[str]) -> int | None:
        """Of the last day: the mean of the sensors of which enough is known, in whole percent."""
        means = []
        for sensor in sensors:
            hours = self._hours.get(sensor, {}).values()
            # a second of grace: many small pieces don't add up exactly
            if (seconds := sum(known for _, known in hours)) >= ENOUGH - 1:
                means.append(sum(total for total, _ in hours) / seconds)
        return int(sum(means) / len(means) + 0.5) if means else None

    def _since(self, sensors: list[str], bad: str, low: int, high: int) -> float:
        """The beginning of the latest stretch of hours that were outside of what is good."""
        hours: dict[int, list[float]] = {}
        for sensor in sensors:
            for hour, (total, known) in self._hours.get(sensor, {}).items():
                hours.setdefault(hour, []).append(total / known)
        start = None
        for hour in sorted(hours, reverse=True):
            mean = sum(hours[hour]) / len(hours[hour])
            if mean > high if bad == "damp" else mean < low:
                start = hour
            elif start is not None:
                break
        return dt_util.utcnow().timestamp() if start is None else start * HOUR

    @callback
    def _judge(self) -> bool:
        """Say what begins, take back what is over. True if a verdict has changed."""
        changed = False
        for room in list(self._bad):
            if room not in self._rooms:
                del self._bad[room]
                self.do(self.tars.messages.async_clear(_tag(room)))
                changed = True
        for room, sensors in self._rooms.items():
            if (mean := self._mean(sensors)) is None:
                continue  # no answer changes nothing
            low, high = self.options["from"], self.options["to"]
            before = self._bad.get(room, {}).get("bad")
            if (bad := _verdict(before, mean, low, high)) == before:
                continue
            changed = True
            if bad is None:
                del self._bad[room]
                self.do(self.tars.messages.async_clear(_tag(room)))
                continue
            since = dt_util.as_local(dt_util.utc_from_timestamp(self._since(sensors, bad, low, high)))
            self._bad[room] = {"bad": bad, "since": since.isoformat()}
            german = self.store.language == "de"
            message = TEXTS[bad][german].format(
                day=DAYS[german][since.weekday()], time=f"{since:%H:%M}", mean=mean, low=low, high=high
            )
            found = self.things.room(room)
            assert found
            self.do(self.tars.messages.async_notify("normal", message, found["name"], tag=_tag(room)))
        return changed

    def _view(self) -> Json:
        air: Json = {}
        for room, sensors in self._rooms.items():
            mean = self._mean(sensors)
            air[room] = ({} if mean is None else {"mean": mean}) | self._bad.get(room, {})
        return {"air": air, "band": {"from": self.options["from"], "to": self.options["to"]}}

    @callback
    def _tell_if_new(self) -> None:
        view = self._view() if self.active else None
        if view != self._told:
            self._told = view
            self.async_tell()


def _tag(room: str) -> str:
    return f"tars_air_{room}"
