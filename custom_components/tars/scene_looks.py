"""What a scene makes of each lamp, so that it can be shown in the colours it has.

The state of a scene does not tell, but Home Assistant knows: it holds what the Hue Bridge says about its scenes, and
what its own scenes are made of. Both are read where they are kept. If that is ever somewhere else, scenes are shown
without colours, and nothing else happens.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final

from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import color as color_util

from .features.moments import Look

type Json = dict[str, Any]
# what one lamp shows: a strip can have several colours at once
type Looks = Mapping[str, list[Look]]

MOST_COLOURS: Final = 5
# a candle, and a lamp that says nothing about its colour
CANDLE, PLAIN = 2000, 2700
COLD: Final = 5000


@callback
def looks_of(hass: HomeAssistant, entity_id: str, entry: er.RegistryEntry | None) -> Looks:
    """By the entity of each lamp. Empty if nobody knows."""
    try:
        if entry and entry.platform == "hue":
            return _hue(hass, entry)
        return _own(hass, entity_id)
    except Exception:  # inner workings of Home Assistant, which may change with any version
        return {}


def _hue(hass: HomeAssistant, entry: er.RegistryEntry) -> Looks:
    config = hass.config_entries.async_get_entry(entry.config_entry_id or "")
    scene = config.runtime_data.api.scenes.scene.get(entry.unique_id) if config else None
    registry, found = er.async_get(hass), dict[str, list[Look]]()
    for each in scene.actions if scene else ():
        lamp, action = registry.async_get_entity_id("light", "hue", each.target.rid), each.action
        if lamp is None:
            continue
        if action.on and not action.on.on:
            found[lamp] = [Look(False)]
            continue
        level = action.dimming.brightness if action.dimming else 100
        points = [point.color.xy for point in action.gradient.points] if action.gradient else []
        if not points and action.color:
            points = [action.color.xy]
        if points:
            found[lamp] = [Look(True, level, rgb=color_util.color_xy_to_RGB(point.x, point.y)) for point in points]
        elif action.color_temperature and action.color_temperature.mirek:
            found[lamp] = [Look(True, level, round(1e6 / action.color_temperature.mirek))]
        else:
            effect = action.effects.effect.value if action.effects else None
            found[lamp] = [Look(True, level, effect=effect if effect not in (None, "no_effect") else None)]
    return found


def _own(hass: HomeAssistant, entity_id: str) -> Looks:
    scene = hass.data["homeassistant_scene"].entities[entity_id]  # type: ignore[attr-defined]
    return {
        lamp: [_look(state)]
        for lamp, state in scene.scene_config.states.items()
        if lamp.startswith(("light.", "switch."))
    }


def _look(state: State) -> Look:
    if state.state != "on":
        return Look(False)
    attributes = state.attributes
    level = attributes.get("brightness")
    level = 100 if level is None else round(level / 2.55, 1)
    if kelvin := attributes.get("color_temp_kelvin"):
        return Look(True, level, kelvin)
    if rgb := attributes.get("rgb_color"):
        return Look(True, level, rgb=(rgb[0], rgb[1], rgb[2]))
    if colour := attributes.get("hs_color"):
        return Look(True, level, rgb=color_util.color_hs_to_RGB(*colour))
    if point := attributes.get("xy_color"):
        return Look(True, level, rgb=color_util.color_xy_to_RGB(*point))
    return Look(True, level)


def colours(looks: Iterable[Look]) -> list[Json]:
    """The colours somebody sees, at most five, side by side as they are on the wheel. Twin: `SceneColour` in
    frontend/src/core/home.ts. `l`: how bright, in percent."""
    weight: dict[tuple[str, int, int], list[float]] = {}
    for look in looks:
        if not look.on:
            continue
        level = 100 if look.level is None else max(1, look.level)
        if look.rgb:
            hue, saturation = color_util.color_RGB_to_hs(*look.rgb)
            key = ("h", round(hue / 8) * 8 % 360, min(100, round(saturation / 10) * 10))
        else:
            kelvin = look.kelvin or (CANDLE if look.effect else PLAIN)
            key = ("k", round(kelvin / 200) * 200, 0)
        weight.setdefault(key, []).append(level)

    def place(key: tuple[str, int, int]) -> float:
        """Around the wheel: cold white, blue, violet, red, orange, warm white, green."""
        kind, value, _ = key
        if kind == "k":
            value = 205 if value >= COLD else 28 + value // 200
        return (value + 160) % 360

    # the largest part of the light first, and among equals always the same ones
    most = sorted(weight, key=lambda key: (-sum(weight[key]), key))[:MOST_COLOURS]
    found: list[Json] = []
    for key in sorted(most, key=lambda key: (place(key), key)):
        kind, value, saturation = key
        level = round(sum(weight[key]) / len(weight[key]))
        found.append({"k": value, "l": level} if kind == "k" else {"h": value, "s": saturation, "l": level})
    return found
