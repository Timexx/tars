"""The state of one lamp, including a running transition."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from .colour import kelvin_to_xy
from .validate import EFFECTS, GRADIENT_MODES

XY = tuple[float, float]

MIN_DIM = 0.2
DEFAULT_DURATION_MS = 400  # what a command without dynamics.duration takes
# warmest and coldest mirek per capability
MIREK_RANGE = {"temp": (153, 454), "color": (153, 500), "gradient": (153, 500)}
CAPABILITIES = {
    "onoff": set(),
    "dim": {"dim"},
    "temp": {"dim", "temp"},
    "color": {"dim", "temp", "color"},
    "gradient": {"dim", "temp", "color", "gradient"},
}
# what a lamp shows once an effect begins, as measured with a real one
EFFECT_START = {"brightness": 33.0, "mirek": 428}
GAMUT = {"red": {"x": 0.6915, "y": 0.3083}, "green": {"x": 0.17, "y": 0.7}, "blue": {"x": 0.1532, "y": 0.0475}}


@dataclass(frozen=True)
class Values:
    """Everything that can move during a transition."""

    bri: float
    xy: XY
    mirek: int | None  # None while the lamp shows a colour
    points: tuple[XY, ...] = ()  # empty while no gradient is active


def _mix(a: float, b: float, share: float, digits: int = 4) -> float:
    return round(a + (b - a) * share, digits)


def _mix_xy(a: XY, b: XY, share: float) -> XY:
    return (_mix(a[0], b[0], share), _mix(a[1], b[1], share))


def _xy(point: XY) -> dict[str, float]:
    return {"x": point[0], "y": point[1]}


@dataclass
class Lamp:
    rid: str
    key: str  # id of the device in the home file
    device_rid: str
    can: str
    name: str
    archetype: str
    on: bool
    target: Values
    points_capable: int = 0
    mode: str = GRADIENT_MODES[0]
    dynamic: bool = False
    effect: str = EFFECTS[0]
    start: Values = field(init=False)
    started: float = field(init=False, default=0.0)
    duration: float = field(init=False, default=0.0)  # seconds

    def __post_init__(self) -> None:
        self.start = self.target

    def has(self, capability: str) -> bool:
        return capability in CAPABILITIES[self.can]

    @property
    def mirek_range(self) -> tuple[int, int]:
        return MIREK_RANGE[self.can]

    def clamp_mirek(self, mirek: int) -> int:
        low, high = self.mirek_range
        return min(max(mirek, low), high)

    def at(self, now: float) -> Values:
        """The values the lamp shows at this moment."""
        share = 1.0 if self.duration <= 0 else min(max((now - self.started) / self.duration, 0.0), 1.0)
        if share >= 1.0:
            return self.target
        a, b = self.start, self.target
        points = b.points
        if a.points and len(a.points) == len(b.points):
            points = tuple(_mix_xy(p, q, share) for p, q in zip(a.points, b.points, strict=True))
        mirek = b.mirek
        if a.mirek is not None and b.mirek is not None:
            mirek = round(_mix(a.mirek, b.mirek, share))
        # A lamp that is switching off keeps reporting its configured brightness.
        bri = _mix(a.bri, b.bri, share, 2) if self.on else b.bri
        return Values(bri, _mix_xy(a.xy, b.xy, share), mirek, points)

    def apply(self, command: dict[str, Any], now: float) -> int:
        """Start moving to the state a command asks for. Returns the duration in milliseconds.

        ``command`` may hold on, brightness, mirek, xy, points, mode and duration. Features the lamp
        does not have are ignored, so one command can be sent to a mixed group.
        """
        current = self.at(now)
        if not self.on:
            current = replace(current, bri=MIN_DIM)
        # an effect brings its own light, and a colour ends it
        if self.has("color") and command.get("effect", EFFECTS[0]) != EFFECTS[0]:
            command = {**command, **EFFECT_START}
            self.effect = command["effect"]
        elif "effect" in command or any(key in command for key in ("xy", "points", "mirek")) or command.get("on") is False:
            self.effect = EFFECTS[0]
        target = self.target
        if "brightness" in command:
            target = replace(target, bri=round(max(command["brightness"], MIN_DIM), 2))
        if "xy" in command and self.has("color"):
            target = replace(target, xy=command["xy"], mirek=None, points=())
        if "points" in command and self.has("gradient"):
            points = tuple(command["points"])
            target = replace(target, xy=points[0], mirek=None, points=points)
        if "mirek" in command and self.has("temp"):
            mirek = self.clamp_mirek(command["mirek"])
            target = replace(target, mirek=mirek, xy=kelvin_to_xy(1_000_000 / mirek), points=())
        if "mode" in command and self.has("gradient"):
            self.mode = command["mode"]
        self.on = command.get("on", self.on)
        duration = command.get("duration", DEFAULT_DURATION_MS)
        self.start, self.target, self.started, self.duration = current, target, now, duration / 1000
        return duration

    def changes(self, now: float) -> dict[str, Any]:
        """The changeable part of the light resource."""
        values = self.at(now)
        data: dict[str, Any] = {
            "on": {"on": self.on},
            **({"dimming": {"brightness": values.bri, "min_dim_level": MIN_DIM}} if self.has("dim") else {}),
            "dynamics": {
                "status": "dynamic_palette" if self.dynamic else "none",
                "status_values": ["none", "dynamic_palette"],
                "speed": 0.5 if self.dynamic else 0.0,
                "speed_valid": self.dynamic,
            },
        }
        if self.has("temp"):
            low, high = self.mirek_range
            data["color_temperature"] = {
                "mirek": values.mirek,
                "mirek_valid": values.mirek is not None,
                "mirek_schema": {"mirek_minimum": low, "mirek_maximum": high},
            }
        if self.has("color"):
            data["color"] = {"xy": _xy(values.xy), "gamut": GAMUT, "gamut_type": "C"}
            data["effects"] = {"status": self.effect, "status_values": EFFECTS, "effect_values": EFFECTS}
        if self.has("gradient"):
            data["gradient"] = {
                "points": [{"color": {"xy": _xy(p)}} for p in values.points],
                "mode": self.mode,
                "mode_values": GRADIENT_MODES,
                "points_capable": self.points_capable,
                "pixel_count": self.points_capable * 6,
            }
        return data

    def resource(self, now: float) -> dict[str, Any]:
        return {
            "id": self.rid,
            "type": "light",
            "owner": {"rid": self.device_rid, "rtype": "device"},
            "metadata": {"name": self.name, "archetype": self.archetype, "function": "mixed"},
            "product_data": {"function": "mixed"},
            "service_id": 0,
            "identify": {},
            "alert": {"action_values": ["breathe"]},
            "mode": "normal",
            **self.changes(now),
        }
