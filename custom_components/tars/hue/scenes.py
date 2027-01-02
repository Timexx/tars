"""Which zones and scenes the light moments need, and whether one of them says what cues ask for.

"The bridge" in docs/moments.md describes it. No input and no output.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from homeassistant.util import color as color_util

from ..const import PHASES
from ..features.moments import Cue, Look, resolve
from ..layers.curve import Glow
from ..settings import Settings

# cues that begin this close to the first one go into one message
WINDOW: Final = 400
LONGEST_FADE: Final = 60_000
FEWEST: Final = 3
MOST_ZONES: Final = 20
MOST_SCENES: Final = 80
# what the bridge takes
NAME_LENGTH: Final = 32
MIREK: Final = (153, 500)

type Action = dict[str, Any]
type ZoneKey = tuple[str, ...]
# the zone and what every lamp does: looks that are the same share one scene
type SceneKey = tuple[ZoneKey, str]
# moment, on or off, time of day
type Slot = tuple[str, bool, str]


@dataclass(frozen=True, slots=True)
class Lamp:
    """A lamp of a paired bridge, as far as a scene needs to know it."""

    rid: str
    bridge: str
    entity: str
    dim: bool
    temp: bool
    colour: bool
    mirek: tuple[int, int] = MIREK


@dataclass(frozen=True, slots=True)
class Member:
    """What one lamp does in a scene, and what it was made from."""

    lamp: Lamp
    action: Action
    look: Look
    share: int | None
    own: bool


@dataclass(frozen=True, slots=True)
class Wanted:
    zone: ZoneKey
    name: str
    actions: dict[str, Action]  # by light


@dataclass(frozen=True, slots=True)
class Use:
    """A scene that can stand for some cues of a moment."""

    bridge: str
    scene: SceneKey
    members: dict[str, Member]  # by lamp of TARS


@dataclass(slots=True)
class Plan:
    zones: dict[str, dict[ZoneKey, str]] = field(default_factory=dict)  # by bridge: lamps and name
    scenes: dict[str, dict[SceneKey, Wanted]] = field(default_factory=dict)
    # which time of day of which moment each scene is for
    slots: dict[str, dict[SceneKey, list[str]]] = field(default_factory=dict)
    # what can be played: all lamps of the moment on paired bridges, and the scenes
    uses: dict[Slot, tuple[dict[str, Lamp], list[Use]]] = field(default_factory=dict)

    @property
    def signature(self) -> str:
        """Another one as soon as something else is wanted."""
        return repr(
            [
                (bridge, sorted(self.zones[bridge].items()), sorted((key, w.name) for key, w in wanted.items()))
                for bridge, wanted in sorted(self.scenes.items())
            ]
        )


def action_of(look: Look, lamp: Lamp, duration: int) -> Action:
    """The action of a scene that does what Home Assistant would have done with this look."""
    dynamics = {"duration": duration}
    if not look.on:
        return {"on": {"on": False}, "dynamics": dynamics}
    action: Action = {"on": {"on": True}}
    if look.level is not None and lamp.dim:
        action["dimming"] = {"brightness": round(float(min(100, max(1, look.level))), 2)}
    kelvin, xy = look.kelvin, None
    if look.rgb:
        xy = color_util.color_RGB_to_xy(*look.rgb)
        if not lamp.colour:
            kelvin = color_util.color_xy_to_temperature(*xy) if lamp.temp else None
    elif kelvin and lamp.colour and not lamp.temp:
        xy = color_util.color_RGB_to_xy(*(round(part) for part in color_util.color_temperature_to_rgb(kelvin)))
    if xy and lamp.colour:
        action["color"] = {"xy": {"x": xy[0], "y": xy[1]}}
    elif kelvin and lamp.temp:
        low, high = lamp.mirek
        mirek = color_util.color_temperature_kelvin_to_mired(kelvin)
        action["color_temperature"] = {"mirek": min(high, max(low, mirek))}
    action["dynamics"] = dynamics
    return action


def waves(cues: Sequence[Cue], lamps: Mapping[str, Lamp]) -> Iterator[tuple[str, list[tuple[Cue, int]]]]:
    """The cues one message could start, by bridge, each with the time from the message until it is done."""
    bridges: dict[str, list[Cue]] = {}
    for cue in sorted(cues, key=lambda cue: cue.at):
        # what depends on somebody being there by then can't be in one message with the others
        if (lamp := lamps.get(cue.lamp)) and not cue.stay:
            bridges.setdefault(lamp.bridge, []).append(cue)
    for bridge, mine in bridges.items():
        number = 0
        while number < len(mine):
            start, first = mine[number].at, {}
            while number < len(mine) and mine[number].at - start <= WINDOW:
                first.setdefault(mine[number].lamp, mine[number])  # what a lamp does next goes its own way
                number += 1
            wave = [cue for cue in first.values() if cue.len <= LONGEST_FADE]
            if len(wave) >= FEWEST:
                yield bridge, [(cue, cue.at - wave[0].at + cue.len) for cue in wave]


def _loose(action: Action, own: bool) -> Action:
    """Without what the light of the day decides."""
    varies = ("dimming",) if own else ("dimming", "color_temperature", "color")
    return {key: None if key in varies else value for key, value in action.items()}


def fits(member: Member, cue: Cue, duration: int) -> bool:
    """Whether the scene does what this cue asks of the lamp."""
    if (cue.share, cue.own) != (member.share, member.own):
        return False
    asked = action_of(cue.look, member.lamp, duration)
    if member.share is None:
        return asked == member.action
    # the light may still be on its way to what the scene holds, `follow` corrects it afterwards
    return _loose(asked, member.own) == _loose(member.action, member.own)


def _name(name: str) -> str:
    return name.strip()[:NAME_LENGTH].strip() or "TARS"


def plan_of(settings: Settings, lamps_of: Callable[[Mapping[str, Any]], dict[str, Lamp]]) -> Plan:
    """Every zone and scene there should be. `lamps_of`: the lamps of a moment that are on a paired bridge."""
    plan = Plan()
    house = settings["house"]
    phases = [p for p in PHASES if p not in house["skip"]["work"] or p not in house["skip"]["free"]]
    rooms = {room["id"]: room["name"] for room in settings["rooms"]}
    # the light of a room plays by itself and often, so it comes first if the bridge has no room for all
    for moment in sorted(settings["options"]["choreo"]["moments"], key=lambda moment: moment["plays"] != "room"):
        if not (lamps := lamps_of(moment)):
            continue
        for on in (True, False) if moment["plays"] == "room" else (True,):
            for phase in phases:
                light = Glow(house["curve"][phase]["level"], house["curve"][phase]["kelvin"])
                uses: list[Use] = []
                plan.uses[moment["id"], on, phase] = (lamps, uses)
                for bridge, wave in waves(resolve(moment, on, phase, light, lamps), lamps):
                    members = {
                        cue.lamp: Member(
                            lamps[cue.lamp], action_of(cue.look, lamps[cue.lamp], duration), cue.look,
                            cue.share, cue.own,
                        )
                        for cue, duration in wave
                    }  # fmt: skip
                    actions = {m.lamp.rid: m.action for m in sorted(members.values(), key=lambda m: m.lamp.rid)}
                    zone = tuple(actions)
                    key = (zone, json.dumps(actions, sort_keys=True))
                    zones, scenes = plan.zones.setdefault(bridge, {}), plan.scenes.setdefault(bridge, {})
                    if key not in scenes:
                        if len(scenes) >= MOST_SCENES or (zone not in zones and len(zones) >= MOST_ZONES):
                            continue
                        zones.setdefault(zone, _name(f"TARS {rooms.get(moment['room'], '')}"))
                        scenes[key] = Wanted(zone, _name(moment["name"]), actions)
                    plan.slots.setdefault(bridge, {}).setdefault(key, []).append(f"{moment['id']}|{int(on)}|{phase}")
                    uses.append(Use(bridge, key, members))
    return plan
