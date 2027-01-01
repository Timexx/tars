"""Request bodies of the CLIP API, checked strictly: unknown fields and wrong ranges are errors.

The shapes follow the ``...Put`` and ``...Post`` models of aiohue. A checker is a function that takes a
value and its path and raises ``ClipError`` if the value does not fit.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

Checker = Callable[[Any, str], None]

ROOM_ARCHETYPES = (
    "living_room kitchen dining bedroom kids_bedroom bathroom nursery recreation office gym hallway toilet "
    "front_door garage terrace garden driveway carport home downstairs upstairs top_floor attic guest_room "
    "staircase lounge man_cave computer studio music tv reading closet storage laundry_room balcony porch "
    "barbecue pool other"
).split()
EFFECTS = "no_effect candle fire sparkle glisten opal prism underwater cosmos sunbeam enchant".split()
GRADIENT_MODES = ["interpolated_palette", "interpolated_palette_mirrored", "random_pixelated"]
MAX_DURATION = 6_000_000


class ClipError(Exception):
    """An error that is answered with the given HTTP status and an error document."""

    def __init__(self, description: str, status: int = 400) -> None:
        super().__init__(description)
        self.description = description
        self.status = status


def boolean(value: Any, path: str) -> None:
    if not isinstance(value, bool):
        raise ClipError(f"{path}: expected true or false")


def number(low: float, high: float) -> Checker:
    def check(value: Any, path: str) -> None:
        if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
            raise ClipError(f"{path}: expected a number")
        if not low <= value <= high:
            raise ClipError(f"{path}: {value} is outside {low} to {high}")

    return check


def integer(low: int, high: int) -> Checker:
    in_range = number(low, high)

    def check(value: Any, path: str) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ClipError(f"{path}: expected an integer")
        in_range(value, path)

    return check


def string(shortest: int = 0, longest: int = 255) -> Checker:
    def check(value: Any, path: str) -> None:
        if not isinstance(value, str) or not shortest <= len(value) <= longest:
            raise ClipError(f"{path}: expected a text of {shortest} to {longest} characters")

    return check


def one_of(*values: str) -> Checker:
    def check(value: Any, path: str) -> None:
        if value not in values:
            raise ClipError(f"{path}: expected one of {', '.join(values)}")

    return check


def array(item: Checker, shortest: int = 0, longest: int = 100) -> Checker:
    def check(value: Any, path: str) -> None:
        if not isinstance(value, list) or not shortest <= len(value) <= longest:
            raise ClipError(f"{path}: expected a list of {shortest} to {longest} entries")
        for index, entry in enumerate(value):
            item(entry, f"{path}[{index}]")

    return check


def obj(fields: dict[str, Checker], required: tuple[str, ...] = (), at_least_one: bool = False) -> Checker:
    def check(value: Any, path: str) -> None:
        if not isinstance(value, dict):
            raise ClipError(f"{path or 'body'}: expected an object")
        for key, entry in value.items():
            if key not in fields:
                raise ClipError(f"{path + '.' if path else ''}{key}: unknown property")
            fields[key](entry, f"{path}.{key}" if path else key)
        for key in required:
            if key not in value:
                raise ClipError(f"{path + '.' if path else ''}{key}: missing property")
        if at_least_one and not value:
            raise ClipError(f"{path or 'body'}: nothing to change")

    return check


ref = obj({"rid": string(1, 64), "rtype": string(1, 64)}, ("rid", "rtype"))
on = obj({"on": boolean}, ("on",))
dimming = obj({"brightness": number(0, 100)}, ("brightness",))
xy = obj({"x": number(0, 1), "y": number(0, 1)}, ("x", "y"))
colour = obj({"xy": xy}, ("xy",))
colour_temperature = obj({"mirek": integer(153, 500)}, ("mirek",))
dynamics = obj({"duration": integer(0, MAX_DURATION), "speed": number(0, 1)}, at_least_one=True)
gradient = obj(
    {"points": array(obj({"color": colour}, ("color",)), 2, 5), "mode": one_of(*GRADIENT_MODES)}, ("points",)
)
effects = obj({"effect": one_of(*EFFECTS)}, ("effect",))

_COMMON = {
    "on": on,
    "dimming": dimming,
    "dimming_delta": obj({"action": one_of("up", "down", "stop"), "brightness_delta": number(0, 100)}, ("action",)),
    "color": colour,
    "color_temperature": colour_temperature,
    "color_temperature_delta": obj({"action": one_of("up", "down", "stop"), "mirek_delta": integer(0, 347)}, ("action",)),
    "dynamics": dynamics,
    "alert": obj({"action": one_of("breathe")}, ("action",)),
}
LIGHT_PUT = obj({**_COMMON, "gradient": gradient, "effects": effects}, at_least_one=True)
GROUPED_LIGHT_PUT = obj(_COMMON, at_least_one=True)

_action = obj(
    {
        "on": on,
        "dimming": dimming,
        "color": colour,
        "color_temperature": colour_temperature,
        "gradient": gradient,
        "dynamics": dynamics,
    },
    at_least_one=True,
)
_actions = array(obj({"target": ref, "action": _action}, ("target", "action")), 0, 100)
_scene_metadata = {"name": string(1, 32), "appdata": string(1, 16), "image": ref}
_palette = obj(
    {
        "color": array(obj({"color": colour, "dimming": dimming}, ("color", "dimming")), 0, 9),
        "dimming": array(dimming, 0, 1),
        "color_temperature": array(
            obj({"color_temperature": colour_temperature, "dimming": dimming}, ("color_temperature", "dimming")), 0, 1
        ),
        "effects": array(effects, 0, 3),
        "effects_v2": array(obj({"action": effects}, ("action",)), 0, 3),
    },
    ("color", "dimming", "color_temperature"),
)
SCENE_PUT = obj(
    {
        "metadata": obj(_scene_metadata, at_least_one=True),
        "actions": _actions,
        "palette": _palette,
        "recall": obj(
            {
                "action": one_of("active", "static", "dynamic_palette"),
                "status": one_of("active", "dynamic_palette"),
                "duration": integer(0, MAX_DURATION),
                "dimming": dimming,
            },
            at_least_one=True,
        ),
        "speed": number(0, 1),
        "auto_dynamic": boolean,
        "type": one_of("scene"),
    },
    at_least_one=True,
)
SCENE_POST = obj(
    {
        "metadata": obj(_scene_metadata, ("name",)),
        "group": ref,
        "actions": _actions,
        "palette": _palette,
        "speed": number(0, 1),
        "auto_dynamic": boolean,
        "type": one_of("scene"),
    },
    ("metadata", "group", "actions"),
)

_group_metadata = {"name": string(1, 32), "archetype": one_of(*ROOM_ARCHETYPES)}
ZONE_PUT = obj(
    {"metadata": obj(_group_metadata, at_least_one=True), "children": array(ref), "type": one_of("zone")},
    at_least_one=True,
)
ZONE_POST = obj(
    {"metadata": obj(_group_metadata, ("name", "archetype")), "children": array(ref), "type": one_of("zone")},
    ("metadata", "children"),
)

DEVICE_PUT = obj(
    {
        "metadata": obj({"name": string(1, 32), "archetype": string(1, 40)}, at_least_one=True),
        "identify": obj({"action": one_of("identify")}, ("action",)),
    },
    at_least_one=True,
)
_geofence = {"name": string(1, 32), "is_at_home": boolean, "type": one_of("geofence_client")}
GEOFENCE_PUT = obj(_geofence, at_least_one=True)
GEOFENCE_POST = obj(_geofence, ("name",))
