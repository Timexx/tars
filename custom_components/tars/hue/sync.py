"""Making a bridge hold what TARS wants there, one small step after the other.

What is ours is what is in the record of the bridge, `{"zones": {id: {lamps, grouped}}, "scenes": {id: {zone, name,
actions, slots}}}`. Nothing else is ever changed or deleted.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from .client import Client, Refused
from .scenes import MOST_SCENES, MOST_ZONES, Action, SceneKey, Wanted, ZoneKey

type Record = dict[str, Any]


class Interrupted(Exception):
    """Something has changed in between: the next run takes over."""


@dataclass(slots=True)
class Gate:
    """What the link does around every write."""

    # waits while a moment plays, leaves a pause, raises Interrupted
    wait: Callable[[], Awaitable[None]]
    save: Callable[[], Awaitable[None]]
    # a scene is about to change or has gone: nobody may recall it
    forget: Callable[[str], None]
    # runs to its end even if TARS stops, so that nothing is made on the bridge without being written down
    hold: Callable[[Coroutine[Any, Any, None]], Awaitable[None]]


def _rid(rid: str, rtype: str) -> dict[str, str]:
    return {"rid": rid, "rtype": rtype}


def _actions(actions: dict[str, Action]) -> list[dict[str, Any]]:
    return [{"target": _rid(light, "light"), "action": action} for light, action in actions.items()]


def _key(zones: Record, scene: Record) -> SceneKey:
    lamps = zones.get(scene["zone"], {}).get("lamps", ())
    return (tuple(sorted(lamps)), json.dumps(scene["actions"], sort_keys=True))


def _value(action: dict[str, Any], *path: str) -> Any:
    for part in path:
        if not isinstance(action := action.get(part), dict) and part != path[-1]:
            return None
    return action


def edited(there: dict[str, Any], written: dict[str, Action]) -> bool:
    """Whether somebody has changed a scene. A bridge may round what it was told, that is no change."""
    now = {each["target"]["rid"]: each["action"] for each in there.get("actions", ())}
    if now.keys() != written.keys():
        return True
    for light, want in written.items():
        have = now[light]
        if _value(have, "on", "on") != _value(want, "on", "on"):
            return True
        for path, near in (
            (("dimming", "brightness"), 0.5),
            (("color_temperature", "mirek"), 1),
            (("color", "xy", "x"), 0.005),
            (("color", "xy", "y"), 0.005),
        ):
            if (value := _value(want, *path)) is None:
                continue
            if (found := _value(have, *path)) is None or abs(found - value) > near:
                return True
        # not every bridge says how long, and missing is no reason to write again and again
        length = _value(have, "dynamics", "duration")
        if length is not None and abs(length - want["dynamics"]["duration"]) > 100:
            return True
    return False


def _foreign(record: Record, scenes: dict[str, dict[str, Any]]) -> set[str]:
    """Zones in which somebody has made a scene of their own. Deleting such a zone would take it along."""
    return {scene.get("group", {}).get("rid") for rid, scene in scenes.items() if rid not in record["scenes"]}


async def reconcile(
    client: Client,
    record: Record,
    zones: dict[ZoneKey, str],
    scenes: dict[SceneKey, Wanted],
    slots: dict[SceneKey, list[str]],
    gate: Gate,
    ready: Callable[[SceneKey, str], None],
) -> bool:
    """Create, change and delete what is different. `ready` hears of every scene that is as wanted. Returns whether
    something was refused; a bridge that does not answer, or a lost pairing, raises."""
    there_zones, there = await client.get("zone"), await client.get("scene")
    refused = False

    def grouped(zone: dict[str, Any]) -> str | None:
        return next((s["rid"] for s in zone.get("services", ()) if s["rtype"] == "grouped_light"), None)

    # what is gone from the bridge is forgotten, and made anew further down
    for rid in [rid for rid in record["scenes"] if rid not in there]:
        gate.forget(rid)
        del record["scenes"][rid]
    for rid in [rid for rid in record["zones"] if rid not in there_zones]:
        del record["zones"][rid]
    for rid, zone in record["zones"].items():
        zone["grouped"] = grouped(there_zones[rid])
    await gate.save()
    keep = _foreign(record, there)  # now, while all of ours are still in the record

    zone_of: dict[ZoneKey, str] = {}
    for rid, zone in record["zones"].items():
        if (lamps := tuple(sorted(zone["lamps"]))) in zones:
            zone_of.setdefault(lamps, rid)

    # which scene that is there serves which wanted one: first those that fit, then those to be changed
    claimed: dict[SceneKey, str] = {}
    free = {rid: scene for rid, scene in record["scenes"].items() if scene["zone"] in zone_of.values()}
    for key in scenes:
        if rid := next((rid for rid, scene in free.items() if _key(record["zones"], scene) == key), None):
            claimed[key] = rid
            del free[rid]
    for key, wanted in scenes.items():
        same = [rid for rid, scene in free.items() if scene["zone"] == zone_of.get(wanted.zone)]
        if key not in claimed and same:
            claimed[key] = max(same, key=lambda rid: len(set(free[rid]["slots"]) & set(slots[key])))
            del free[claimed[key]]

    async def attempt(work: Coroutine[Any, Any, None]) -> None:
        nonlocal refused
        try:
            await gate.wait()
        except BaseException:
            work.close()
            raise
        try:
            await gate.hold(work)
        except Refused:  # this one thing: the others may still work
            refused = True

    async def drop(kind: str, rid: str) -> None:
        await client.delete(kind, rid)
        record[f"{kind}s"].pop(rid, None)
        if kind == "zone":  # its scenes go with it
            for scene in [s for s, each in record["scenes"].items() if each["zone"] == rid]:
                gate.forget(scene)
                del record["scenes"][scene]
        await gate.save()

    for rid in [rid for rid in record["scenes"] if rid not in claimed.values()]:
        gate.forget(rid)
        await attempt(drop("scene", rid))
    for rid in [rid for rid in record["zones"] if rid not in zone_of.values() and rid not in keep]:
        await attempt(drop("zone", rid))

    async def make_zone(lamps: ZoneKey, name: str) -> None:
        body = {
            "metadata": {"name": name, "archetype": "other"},
            "children": [_rid(light, "light") for light in lamps],
        }
        rid = await client.post("zone", body)
        record["zones"][rid] = {"lamps": list(lamps), "grouped": None}
        zone_of[lamps] = rid
        await gate.save()  # written down at once, whatever comes next
        record["zones"][rid]["grouped"] = grouped((await client.get("zone"))[rid])
        await gate.save()

    async def set_zone(rid: str, lamps: ZoneKey, name: str) -> None:
        body = {"metadata": {"name": name}, "children": [_rid(light, "light") for light in lamps]}
        await client.put("zone", rid, body)

    changed = False
    for lamps, name in zones.items():
        if (rid := zone_of.get(lamps)) is None:
            if len(record["zones"]) < MOST_ZONES:
                await attempt(make_zone(lamps, name))
                changed = True
            continue
        zone = there_zones[rid]
        if {child["rid"] for child in zone["children"]} != set(lamps) or zone["metadata"]["name"] != name:
            await attempt(set_zone(rid, lamps, name))
            changed = True
    if changed:
        there = await client.get("scene")  # the scenes of a zone follow its lamps

    async def make_scene(key: SceneKey, wanted: Wanted, zone: str) -> None:
        body = {"metadata": {"name": wanted.name}, "group": _rid(zone, "zone"), "actions": _actions(wanted.actions)}
        rid = await client.post("scene", body)
        record["scenes"][rid] = {"zone": zone, "name": wanted.name, "actions": wanted.actions, "slots": slots[key]}
        await gate.save()
        ready(key, rid)

    async def set_scene(key: SceneKey, rid: str, wanted: Wanted, body: dict[str, Any]) -> None:
        await client.put("scene", rid, body)
        record["scenes"][rid] |= {"name": wanted.name, "actions": wanted.actions, "slots": slots[key]}
        await gate.save()
        ready(key, rid)

    for key, wanted in scenes.items():
        if (zone := zone_of.get(wanted.zone)) is None:
            continue
        if (rid := claimed.get(key)) is None:
            if len(record["scenes"]) < MOST_SCENES:
                await attempt(make_scene(key, wanted, zone))
            continue
        if (found := there.get(rid)) is None:
            continue
        written = record["scenes"][rid]
        body: dict[str, Any] = {}
        if written["actions"] != wanted.actions or edited(found, written["actions"]):
            body["actions"] = _actions(wanted.actions)
        if written["name"] != wanted.name or found["metadata"]["name"] != written["name"]:
            body["metadata"] = {"name": wanted.name}
        if body:
            gate.forget(rid)
            await attempt(set_scene(key, rid, wanted, body))
        else:
            written["slots"] = slots[key]
            ready(key, rid)
    await gate.save()
    return refused


async def clear(client: Client, record: Record, pause: Callable[[], Awaitable[None]]) -> None:
    """Everything of TARS goes from this bridge."""
    if not record["zones"] and not record["scenes"]:
        return
    keep = _foreign(record, await client.get("scene"))
    for rid in [rid for rid in record["zones"] if rid not in keep]:
        await client.delete("zone", rid)  # takes its scenes along
        del record["zones"][rid]
        await pause()
    left = await client.get("scene")
    for rid in list(record["scenes"]):
        if rid in left:
            await client.delete("scene", rid)
            await pause()
        del record["scenes"][rid]
    record["zones"].clear()
