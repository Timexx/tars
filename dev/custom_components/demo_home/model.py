"""The invented home from dev/homes/<home>.yaml and the current values of its devices."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .const import MAX_KELVIN, MIN_KELVIN

# What demo_home.set may change, per kind of device.
SETTABLE: dict[str, set[str]] = {
    "light": {"on", "bri", "kelvin", "xy"},
    "plug": {"on", "watts"},
    "cover": {"position"},
    "motion": {"motion", "lux", "battery"},
    "presence": {"occupied", "lux"},
    "contact": {"open", "battery"},
    "air": {"temperature", "humidity", "battery"},
    "climate": {"mode", "target", "temperature", "humidity"},
    "vacuum": {"status", "battery"},
    "media": {"on", "playing", "volume", "muted", "source"},
    "button": {"press"},
    "camera": {"motion"},
    "phone": {"home"},
    "weather": {"temperature", "humidity", "condition", "forecast"},
}
# what a weather report of Home Assistant can say
CONDITIONS = (
    "clear-night", "cloudy", "exceptional", "fog", "hail", "lightning", "lightning-rainy", "partlycloudy", "pouring",
    "rainy", "snowy", "snowy-rainy", "sunny", "windy", "windy-variant",
)  # fmt: skip
# days of the invented forecast, if the home file does not list its own
FORECAST_DAYS = 5


@dataclass
class Device:
    """One device with its current values."""

    id: str
    kind: str
    name: str
    area: str | None = None
    can: str | None = None
    via_hue: bool = False
    power: bool = False
    stream: bool = False  # a camera with a live picture
    odd: bool = False  # a blind that reports its goal as soon as it sets off, and has a lock for its switch at the wall
    points: int = 0  # colour points of a gradient lamp
    values: dict[str, Any] = field(default_factory=dict)
    listeners: list[Callable[[set[str]], None]] = field(default_factory=list)

    def update(self, **changes: Any) -> None:
        """Change values and let the entities of this device write their state."""
        self.values.update(changes)
        for listener in list(self.listeners):
            listener(set(changes))


def percent_to_brightness(percent: float) -> int:
    """Turn 1..100 into the 1..255 of Home Assistant."""
    return max(1, min(255, round(percent * 255 / 100)))


def initial_values(kind: str, can: str | None, state: dict[str, Any]) -> dict[str, Any]:
    """The values after a start, from the ``state`` of a device."""
    values: dict[str, Any] = {"available": True}
    if kind == "light":
        xy = state.get("xy")
        values.update(
            on=state.get("on", False),
            brightness=percent_to_brightness(state.get("bri", 100)),
            kelvin=max(MIN_KELVIN, min(MAX_KELVIN, state.get("kelvin", 2700))),
            xy=tuple(xy) if xy else (0.46, 0.41),
            mode="xy" if xy and can in ("color", "gradient") else "temp",
            last_transition=None,
        )
    elif kind == "plug":
        values.update(on=state.get("on", False), watts=state.get("watts", 0))
    elif kind == "cover":
        position = state.get("position", 100)
        values.update(position=position, told=position, moving=None, locked=False)
    elif kind == "climate":
        values.update(
            mode=state.get("mode", "off"),
            target=state.get("target", 21),
            temperature=state.get("temperature", 21.0),
            humidity=state.get("humidity", 45),
        )
    elif kind == "camera":
        values.update(motion=state.get("motion", False))
    elif kind == "vacuum":
        values.update(status=state.get("status", "docked"), battery=state.get("battery", 100))
    elif kind == "media":
        values.update(on=state.get("on", False), playing=None, volume=0.25, muted=False, source="TV")
    elif kind == "motion":
        values.update(motion=state.get("motion", False), lux=state.get("lux", 0), battery=state.get("battery", 100))
    elif kind == "presence":
        values.update(occupied=state.get("occupied", False), lux=state.get("lux", 0))
    elif kind == "contact":
        values.update(open=state.get("open", False), battery=state.get("battery", 100))
    elif kind == "air":
        values.update(
            temperature=state.get("temperature", 21.0),
            humidity=state.get("humidity", 45),
            battery=state.get("battery", 100),
        )
    return values


class Home:
    """A parsed home file in one language."""

    def __init__(self, path: Path, language: str, bridge: str | None) -> None:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        self.data: dict[str, Any] = data
        self.language = language
        self.bridge = bridge if data.get("hue_bridge") else None
        self.name: str = self.text(data["name"])
        self.location: dict[str, Any] = data["location"]
        self.floors: list[dict] = data.get("floors", [])
        self.areas: list[dict] = data.get("areas", [])
        self.persons: list[dict] = data.get("persons", [])
        self.groups: list[dict] = data.get("groups", [])
        self.scenes: list[dict] = data.get("scenes", [])
        self.automations: list[dict] = data.get("automations", [])
        self.devices: dict[str, Device] = {}
        for raw in data["devices"]:
            kind, can = raw["kind"], raw.get("can")
            via_hue = raw.get("via") == "hue"
            self.devices[raw["id"]] = Device(
                id=raw["id"],
                kind=kind,
                name=self.text(raw["name"]),
                area=raw.get("area"),
                can=can,
                via_hue=via_hue,
                power=raw.get("power", False),
                stream=raw.get("stream", False),
                odd=raw.get("odd", False),
                points=raw.get("points", 5) if can == "gradient" else 0,
                values=initial_values(kind, can, raw.get("state", {})),
            )
        self.weather: Device | None = None
        if weather := data.get("weather"):
            name = "Wetter" if language == "de" else "Weather"
            values = {"available": True, "condition": "cloudy", "forecast": ["cloudy"] * FORECAST_DAYS, **weather}
            self.weather = Device(id="weather", kind="weather", name=name, values=values)
        self.phones: dict[str, Device] = {
            person["id"]: Device(
                id=f"{person['id']}_phone",
                kind="phone",
                name=f"{person['name']}s Handy" if language == "de" else f"{person['name']}'s phone",
                values={"available": True, "home": True},
            )
            for person in self.persons
        }

    def text(self, value: str | dict[str, str]) -> str:
        """Pick the language of an ``{en, de}`` name."""
        return value if isinstance(value, str) else value[self.language]

    def own_devices(self, *kinds: str) -> list[Device]:
        """Devices that demo_home itself provides (all others come from the bridge)."""
        return [
            device
            for device in self.devices.values()
            if (not kinds or device.kind in kinds) and not (device.via_hue and self.bridge)
        ]

    def group(self, group_id: str) -> dict | None:
        return next((group for group in self.groups if group["id"] == group_id), None)

    def from_bridge(self, group_id: str | None) -> bool:
        """Whether the bridge provides this group (and the scenes of it)."""
        group = self.group(group_id) if group_id else None
        return bool(self.bridge and group and group["source"].startswith("hue_"))
