"""Resources of the simulated bridge, built from a demo home, and the commands that change them."""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

from .colour import kelvin_to_xy
from .lights import CAPABILITIES, DEFAULT_DURATION_MS, MIN_DIM, Lamp, Values
from .validate import (
    DEVICE_PUT,
    GEOFENCE_POST,
    GEOFENCE_PUT,
    GROUPED_LIGHT_PUT,
    LIGHT_PUT,
    SCENE_POST,
    SCENE_PUT,
    ZONE_POST,
    ZONE_PUT,
    ClipError,
)

# Invented identity; the MAC address comes from the range reserved for documentation.
BRIDGE_ID = "00005efffe005301"
BRIDGE_MAC = "00:00:5e:00:53:01"
SOFTWARE_VERSION = 1970000000
API_VERSION = "1.70.0"
MANUFACTURER = "Demo Lighting"

# types the bridge knows; those without items answer with an empty list
RESOURCE_TYPES = (
    "bridge bridge_home device light grouped_light room zone scene smart_scene button device_power "
    "zigbee_connectivity geofence_client motion temperature light_level relative_rotary contact tamper "
    "entertainment entertainment_configuration behavior_script behavior_instance homekit matter "
    "matter_fabric service_group grouped_motion grouped_light_level"
).split()

ROOM_TYPES = {
    "living_room": "living_room",
    "dining_room": "dining",
    "kitchen": "kitchen",
    "hallway": "hallway",
    "bedroom": "bedroom",
    "study": "office",
    "bathroom": "bathroom",
    "landing": "staircase",
    "terrace": "terrace",
}
LAMP_PRODUCTS = {
    "onoff": ("DEMO-PL1", "Demo smart plug"),
    "dim": ("DEMO-WH1", "Demo White Lamp"),
    "temp": ("DEMO-AM1", "Demo Ambiance Lamp"),
    "color": ("DEMO-CL1", "Demo Colour Lamp"),
    "gradient": ("DEMO-GS1", "Demo Gradient Strip"),
}
# first word of the device id that fits decides the shape
ARCHETYPES = (
    ("tv_strip", "hue_lightstrip_tv"),
    ("strip", "hue_lightstrip"),
    ("spot", "recessed_ceiling"),
    ("pendant", "pendant_round"),
    ("ceiling", "ceiling_round"),
    ("bedside", "table_shade"),
    ("desk", "table_shade"),
    ("reading", "floor_shade"),
    ("arc", "floor_lantern"),
    ("wall", "wall_lantern"),
)
STATE_KEYS = ("on", "brightness", "mirek", "xy", "points", "mode", "effect", "brightness_delta", "mirek_delta")


def uid(kind: int, number: int) -> str:
    """An invented, stable resource id: two digits for the kind, ten for the number."""
    return f"00000000-0000-4000-8000-{kind:02d}{number:010d}"


def ref(rid: str, rtype: str) -> dict[str, str]:
    return {"rid": rid, "rtype": rtype}


def switched(state: dict[Any, Any], default: bool) -> bool:
    """The ``on`` of a state in a home file. YAML 1.1 reads an unquoted ``on:`` key as ``True:``."""
    return bool(state.get("on", state.get(True, default)))


def timestamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def command_from(body: dict[str, Any]) -> dict[str, Any]:
    """Flatten a validated light, grouped light or scene action body."""
    command: dict[str, Any] = {}
    if "on" in body:
        command["on"] = body["on"]["on"]
    if "dimming" in body:
        command["brightness"] = float(body["dimming"]["brightness"])
    if "color" in body:
        command["xy"] = (body["color"]["xy"]["x"], body["color"]["xy"]["y"])
    if "color_temperature" in body:
        command["mirek"] = body["color_temperature"]["mirek"]
    if "gradient" in body:
        command["points"] = [(p["color"]["xy"]["x"], p["color"]["xy"]["y"]) for p in body["gradient"]["points"]]
        command["mode"] = body["gradient"].get("mode", "interpolated_palette")
    if "effects" in body:
        command["effect"] = body["effects"]["effect"]
    if "duration" in body.get("dynamics", {}):
        command["duration"] = body["dynamics"]["duration"]
    for feature, amount, key in (
        ("dimming_delta", "brightness_delta", "brightness_delta"),
        ("color_temperature_delta", "mirek_delta", "mirek_delta"),
    ):
        if feature in body:
            action = body[feature]["action"]
            sign = {"up": 1, "down": -1, "stop": 0}[action]
            command[key] = sign * body[feature].get(amount, 0)
    return command


def check_support(lamp: Lamp, body: dict[str, Any]) -> None:
    """Refuse a feature the lamp does not have, or a value it cannot take."""
    for feature, capability in (
        ("color", "color"),
        ("color_temperature", "temp"),
        ("color_temperature_delta", "temp"),
        ("gradient", "gradient"),
    ):
        if feature in body and not lamp.has(capability):
            raise ClipError(f"{feature}: not supported by the light {lamp.rid}")
    if "color_temperature" in body:
        low, high = lamp.mirek_range
        mirek = body["color_temperature"]["mirek"]
        if not low <= mirek <= high:
            raise ClipError(f"color_temperature.mirek: {mirek} is outside {low} to {high}")
    if "gradient" in body and len(body["gradient"]["points"]) > lamp.points_capable:
        raise ClipError(f"gradient.points: this light takes at most {lamp.points_capable}")


class Bridge:
    """The whole resource tree. ``publish`` receives (event type, list of resources)."""

    def __init__(self, home: dict[str, Any], lang: str) -> None:
        if "hue_bridge" not in home:
            raise ValueError(f"the home {home.get('id')!r} has no hue_bridge")
        if lang not in ("en", "de"):
            raise ValueError("lang must be 'en' or 'de'")
        self.publish: Callable[[str, list[dict[str, Any]]], None] = lambda kind, data: None
        self.timeline: list[dict[str, Any]] = []
        self.lamps: dict[str, Lamp] = {}
        self.devices: dict[str, dict[str, Any]] = {}
        self.static: dict[str, dict[str, dict[str, Any]]] = {t: {} for t in RESOURCE_TYPES}
        self.rooms: dict[str, dict[str, Any]] = {}
        self.zones: dict[str, dict[str, Any]] = {}
        self.grouped: dict[str, dict[str, str]] = {}  # grouped_light id -> owner
        self.scenes: dict[str, dict[str, Any]] = {}
        self.geofences: dict[str, dict[str, Any]] = {}
        self._build(home, lang)

    # ----------------------------------------------------------------- building

    def _build(self, home: dict[str, Any], lang: str) -> None:
        name = home["hue_bridge"]["name"]
        bridge_rid = home["hue_bridge"]["id"]
        device_rid, zigbee_rid = uid(1, 1), uid(1, 2)
        self.static["bridge"][bridge_rid] = {
            "id": bridge_rid,
            "type": "bridge",
            "bridge_id": BRIDGE_ID,
            "owner": ref(device_rid, "device"),
            "time_zone": {"time_zone": home.get("location", {}).get("time_zone", "UTC")},
        }
        self._add_device(device_rid, name, "bridge_v2", "BSB002", "Demo Bridge")
        self.devices[device_rid]["services"] = [ref(bridge_rid, "bridge"), ref(zigbee_rid, "zigbee_connectivity")]
        self._add_zigbee(zigbee_rid, device_rid, 1)
        self.static["zigbee_connectivity"][zigbee_rid]["channel"] = {"value": "channel_15", "status": "set"}

        by_key: dict[str, str] = {}  # device id in the home file -> device rid
        lamp_of: dict[str, Lamp] = {}
        hue_devices = [d for d in home.get("devices", []) if d.get("via") == "hue"]
        for number, device in enumerate(hue_devices, 1):
            rid, zigbee_rid = uid(10, number), uid(12, number)
            key, title = device["id"], device["name"][lang]
            by_key[key] = rid
            self._add_zigbee(zigbee_rid, rid, number + 1)
            # Hue shows a socket as a light that can only be on or off
            if device["kind"] in ("light", "plug"):
                lamp = lamp_of[key] = self._build_lamp(uid(11, number), rid, {"can": "onoff", **device}, title)
                self.lamps[lamp.rid] = lamp
                model, product = LAMP_PRODUCTS[lamp.can]
                self._add_device(rid, title, lamp.archetype, model, product)
                services = [ref(lamp.rid, "light")]
            elif device["kind"] == "button":
                button_rid, power_rid = uid(13, number), uid(14, number)
                self._add_device(rid, title, "unknown_archetype", "DEMO-BT1", "Demo Button")
                self.static["button"][button_rid] = {
                    "id": button_rid,
                    "type": "button",
                    "owner": ref(rid, "device"),
                    "metadata": {"control_id": 1},
                    "button": {
                        "repeat_interval": 800,
                        "event_values": ["initial_press", "repeat", "short_release", "long_press", "long_release"],
                    },
                }
                self.static["device_power"][power_rid] = {
                    "id": power_rid,
                    "type": "device_power",
                    "owner": ref(rid, "device"),
                    "power_state": {"battery_level": 100, "battery_state": "normal"},
                }
                services = [ref(button_rid, "button"), ref(power_rid, "device_power")]
            else:
                raise ValueError(f"{key}: the bridge cannot simulate a device of kind {device['kind']!r}")
            self.devices[rid]["services"] = [*services, ref(zigbee_rid, "zigbee_connectivity")]

        group_of: dict[str, str] = {}  # group id in the home file -> room or zone rid
        in_a_room: set[str] = set()
        for group in home.get("groups", []):
            if group["source"] not in ("hue_room", "hue_zone"):
                continue
            unknown = [m for m in group["members"] if m not in lamp_of]
            if unknown:
                raise ValueError(f"group {group['id']}: not a lamp of the bridge: {', '.join(unknown)}")
            if group["source"] == "hue_room":
                number = len(self.rooms) + 1
                rid = uid(20, number)
                children = [ref(by_key[m], "device") for m in group["members"]]
                in_a_room.update(by_key[m] for m in group["members"])
                archetype = ROOM_TYPES.get(group.get("area", ""), "other")
                self._add_group(self.rooms, "room", rid, uid(22, number), group["name"][lang], archetype, children)
            else:
                number = len(self.zones) + 1
                rid = uid(21, number)
                children = [ref(lamp_of[m].rid, "light") for m in group["members"]]
                self._add_group(self.zones, "zone", rid, uid(22, 1000 + number), group["name"][lang], "other", children)
            group_of[group["id"]] = rid
        self._zone_number = len(self.zones)

        self.home_rid = uid(1, 3)
        self.home_grouped = uid(22, 0)
        self.grouped[self.home_grouped] = ref(self.home_rid, "bridge_home")
        self.home_children = [ref(rid, "room") for rid in self.rooms]
        self.home_children += [ref(rid, "device") for rid in by_key.values() if rid not in in_a_room]

        number = 0
        for scene in home.get("scenes", []):
            if scene["group"] not in group_of:
                continue
            number += 1
            rid, group_rid = uid(30, number), group_of[scene["group"]]
            actions = [self._action(lamp_of[key], state) for key, state in scene["lights"].items()]
            self._add_scene(rid, ref(group_rid, self._group_type(group_rid)), {"name": scene["name"][lang]}, actions)
        self._scene_number = number
        self._geofence_number = 0

    def _build_lamp(self, rid: str, device_rid: str, device: dict[str, Any], title: str) -> Lamp:
        can, state, key = device["can"], device.get("state", {}), device["id"]
        if can not in CAPABILITIES:
            raise ValueError(f"{key}: unknown capability {can!r}")
        archetype = next((shape for word, shape in ARCHETYPES if word in key), "plug" if can == "onoff" else "classic_bulb")
        lamp = Lamp(
            rid, key, device_rid, can, title, archetype,
            on=switched(state, False),
            target=Values(float(state.get("bri", 100)), kelvin_to_xy(2732), 366),
            points_capable=int(device.get("points", 5)) if can == "gradient" else 0,
        )  # fmt: skip
        if "xy" in state and lamp.has("color"):
            lamp.target = Values(lamp.target.bri, tuple(state["xy"]), None)
        elif "kelvin" in state and lamp.has("temp"):
            mirek = lamp.clamp_mirek(round(1_000_000 / state["kelvin"]))
            lamp.target = Values(lamp.target.bri, kelvin_to_xy(1_000_000 / mirek), mirek)
        lamp.start = lamp.target
        return lamp

    def _add_device(self, rid: str, name: str, archetype: str, model: str, product: str) -> None:
        self.devices[rid] = {
            "id": rid,
            "type": "device",
            "metadata": {"name": name, "archetype": archetype},
            "product_data": {
                "model_id": model,
                "manufacturer_name": MANUFACTURER,
                "product_name": product,
                "product_archetype": archetype,
                "certified": True,
                "software_version": f"{API_VERSION[:-2]}.{SOFTWARE_VERSION}",
            },
            "identify": {},
            "services": [],
        }

    def _add_zigbee(self, rid: str, device_rid: str, number: int) -> None:
        self.static["zigbee_connectivity"][rid] = {
            "id": rid,
            "type": "zigbee_connectivity",
            "owner": ref(device_rid, "device"),
            "status": "connected",
            "mac_address": f"00:00:5e:00:53:00:{number >> 8:02x}:{number & 255:02x}",
        }

    def _add_group(self, store, rtype, rid, grouped_rid, name, archetype, children) -> None:
        store[rid] = {
            "id": rid,
            "type": rtype,
            "metadata": {"name": name, "archetype": archetype},
            "children": children,
            "services": [ref(grouped_rid, "grouped_light")],
        }
        self.grouped[grouped_rid] = ref(rid, rtype)

    def _action(self, lamp: Lamp, state: dict[str, Any]) -> dict[str, Any]:
        action: dict[str, Any] = {"on": {"on": switched(state, True)}}
        if "bri" in state:
            action["dimming"] = {"brightness": float(state["bri"])}
        if "xy" in state and lamp.has("color"):
            action["color"] = {"xy": {"x": state["xy"][0], "y": state["xy"][1]}}
        elif "kelvin" in state and lamp.has("temp"):
            action["color_temperature"] = {"mirek": lamp.clamp_mirek(round(1_000_000 / state["kelvin"]))}
        return {"target": ref(lamp.rid, "light"), "action": action}

    def _add_scene(self, rid, group, metadata, actions, palette=None, speed=0.5, auto_dynamic=False) -> None:
        self.scenes[rid] = {
            "id": rid,
            "type": "scene",
            "metadata": metadata,
            "group": group,
            "actions": actions,
            "palette": palette or {"color": [], "dimming": [], "color_temperature": []},
            "speed": speed,
            "auto_dynamic": auto_dynamic,
            "status": {"active": "inactive"},
        }

    # ----------------------------------------------------------------- reading

    def _group_type(self, rid: str) -> str:
        return "room" if rid in self.rooms else "zone"

    def lamps_of(self, group_rid: str) -> list[Lamp]:
        if group_rid == self.home_rid:
            return list(self.lamps.values())
        if group_rid in self.zones:
            return [self.lamps[c["rid"]] for c in self.zones[group_rid]["children"]]
        devices = {c["rid"] for c in self.rooms[group_rid]["children"]}
        return [lamp for lamp in self.lamps.values() if lamp.device_rid in devices]

    def _grouped_state(self, rid: str, now: float) -> dict[str, Any]:
        lamps = self.lamps_of(self.grouped[rid]["rid"])
        lit = [lamp.at(now).bri for lamp in lamps if lamp.on]
        return {
            "id": rid,
            "type": "grouped_light",
            "owner": self.grouped[rid],
            "on": {"on": bool(lit)},
            "dimming": {"brightness": round(sum(lit) / len(lit), 2) if lit else 0.0},
        }

    def _grouped_resource(self, rid: str, now: float) -> dict[str, Any]:
        return {
            **self._grouped_state(rid, now),
            "dimming_delta": {},
            "color": {},
            "color_temperature": {},
            "color_temperature_delta": {},
            "alert": {"action_values": ["breathe"]},
            "dynamics": {},
        }

    def collection(self, rtype: str) -> list[dict[str, Any]]:
        now = time.monotonic()
        if rtype == "light":
            return [lamp.resource(now) for lamp in self.lamps.values()]
        if rtype == "grouped_light":
            return [self._grouped_resource(rid, now) for rid in self.grouped]
        if rtype == "bridge_home":
            services = [ref(self.home_grouped, "grouped_light")]
            home = {"id": self.home_rid, "type": rtype, "children": self.home_children, "services": services}
            return deepcopy([home])
        stores = {
            "device": self.devices,
            "room": self.rooms,
            "zone": self.zones,
            "scene": self.scenes,
            "geofence_client": self.geofences,
        }
        return deepcopy(list(stores.get(rtype, self.static.get(rtype, {})).values()))

    def everything(self) -> list[dict[str, Any]]:
        return [item for rtype in RESOURCE_TYPES for item in self.collection(rtype)]

    def find(self, rtype: str, rid: str) -> dict[str, Any]:
        for item in self.collection(rtype):
            if item["id"] == rid:
                return item
        raise ClipError(f"Not Found: {rtype} {rid}", 404)

    # ----------------------------------------------------------------- changing

    def put(self, rtype: str, rid: str, body: Any) -> None:
        self.find(rtype, rid)
        handler = {
            "light": self._put_light,
            "grouped_light": self._put_grouped_light,
            "scene": self._put_scene,
            "zone": self._put_zone,
            "device": self._put_device,
            "geofence_client": self._put_geofence,
        }.get(rtype)
        if handler is None:
            raise ClipError(f"{rtype} cannot be changed here", 405)
        handler(rid, body)

    def post(self, rtype: str, body: Any) -> str:
        handler = {"scene": self._post_scene, "zone": self._post_zone, "geofence_client": self._post_geofence}
        if rtype not in handler:
            raise ClipError(f"{rtype} cannot be created here", 405)
        return handler[rtype](body)

    def delete(self, rtype: str, rid: str) -> None:
        self.find(rtype, rid)
        if rtype == "scene":
            del self.scenes[rid]
            self.publish("delete", [{"id": rid, "type": "scene"}])
        elif rtype == "zone":
            self._delete_zone(rid)
        elif rtype == "geofence_client":
            del self.geofences[rid]
            self.publish("delete", [{"id": rid, "type": rtype}])
        else:
            raise ClipError(f"{rtype} cannot be deleted here", 405)

    # lamps ------------------------------------------------------------

    def _lamp_event(self, lamp: Lamp) -> dict[str, Any]:
        """What the event stream says about a lamp: where it is going, not where it is."""
        owner = ref(lamp.device_rid, "device")
        return {"id": lamp.rid, "type": "light", "owner": owner, **lamp.changes(math.inf)}

    def _grouped_events(self, lamps: list[Lamp]) -> list[dict[str, Any]]:
        changed = {lamp.rid for lamp in lamps}
        return [
            self._grouped_state(rid, math.inf)
            for rid, owner in self.grouped.items()
            if changed.intersection(lamp.rid for lamp in self.lamps_of(owner["rid"]))
        ]

    def _command(self, targets: list[tuple[Lamp, dict[str, Any]]], source: str) -> list[dict[str, Any]]:
        """Start the transitions of one command, all at the same instant. Returns the events."""
        now = time.monotonic()
        changed: list[Lamp] = []
        for lamp, command in targets:
            if not any(key in command for key in STATE_KEYS):
                continue
            current = lamp.at(now)
            if "brightness_delta" in command:
                delta = command["brightness_delta"]
                command["brightness"] = min(max(current.bri + delta, MIN_DIM), 100)
                if not delta:
                    command["duration"] = 0
            if "mirek_delta" in command and current.mirek is not None:
                command["mirek"] = current.mirek + command["mirek_delta"]
            lamp.dynamic = command.pop("dynamic", False)
            duration = lamp.apply(command, now)
            changed.append(lamp)
            self._record(lamp, now, duration, source)
            if duration > 1000:
                self._settle_later(lamp, duration)
        if not changed:
            return []
        return [self._lamp_event(lamp) for lamp in changed] + self._grouped_events(changed)

    def _settle_later(self, lamp: Lamp, duration: int) -> None:
        """Report a long transition once more when it ends, for clients that read it halfway."""
        started = lamp.started

        def settle() -> None:
            if lamp.started == started:
                self.publish("update", [self._lamp_event(lamp), *self._grouped_events([lamp])])

        asyncio.get_running_loop().call_later(duration / 1000, settle)

    def _record(self, lamp: Lamp, now: float, duration: int, source: str) -> None:
        values = lamp.target
        target: dict[str, Any] = {"on": lamp.on, "brightness": values.bri}
        if values.mirek is not None and lamp.has("temp"):
            target["mirek"] = values.mirek
        elif lamp.has("color"):
            target["xy"] = list(values.xy)
        if values.points:
            target["gradient"] = [list(p) for p in values.points]
        self.timeline.append(
            {"lamp": lamp.key, "light": lamp.rid, "at": now, "duration": duration, "target": target, "source": source}
        )
        del self.timeline[:-5000]

    def _deactivate(self, lamps: set[str], keep: str | None = None) -> list[dict[str, Any]]:
        """Scenes that touch these lamps are no longer what the room shows."""
        events = []
        for rid, scene in self.scenes.items():
            if rid == keep or scene["status"]["active"] == "inactive":
                continue
            if lamps.intersection(a["target"]["rid"] for a in scene["actions"]):
                scene["status"]["active"] = "inactive"
                events.append({"id": rid, "type": "scene", "status": dict(scene["status"])})
        return events

    def _direct(self, targets: list[tuple[Lamp, dict[str, Any]]], source: str) -> None:
        events = self._command(targets, source)
        if events:
            events += self._deactivate({e["id"] for e in events if e["type"] == "light"})
            self.publish("update", events)

    def _put_light(self, rid: str, body: Any) -> None:
        LIGHT_PUT(body, "")
        lamp = self.lamps[rid]
        check_support(lamp, body)
        self._direct([(lamp, command_from(body))], "light")

    def _put_grouped_light(self, rid: str, body: Any) -> None:
        GROUPED_LIGHT_PUT(body, "")
        lamps = self.lamps_of(self.grouped[rid]["rid"])
        self._direct([(lamp, command_from(body)) for lamp in lamps], "grouped_light")

    # scenes -----------------------------------------------------------

    def _check_actions(self, group_rid: str, actions: list[dict[str, Any]]) -> None:
        members = {lamp.rid: lamp for lamp in self.lamps_of(group_rid)}
        seen: set[str] = set()
        for action in actions:
            target = action["target"]
            if target["rtype"] != "light" or target["rid"] not in members:
                raise ClipError(f"actions: {target['rid']} is not a light of the group of this scene")
            if target["rid"] in seen:
                raise ClipError(f"actions: {target['rid']} appears twice")
            seen.add(target["rid"])
            check_support(members[target["rid"]], action["action"])

    def _scene_group(self, group: dict[str, str]) -> None:
        store = {"room": self.rooms, "zone": self.zones}.get(group["rtype"], {})
        if group["rid"] not in store:
            raise ClipError(f"group: no {group['rtype']} {group['rid']}")

    def _put_scene(self, rid: str, body: Any) -> None:
        SCENE_PUT(body, "")
        scene = self.scenes[rid]
        if "actions" in body:
            self._check_actions(scene["group"]["rid"], body["actions"])
        edit = {key: body[key] for key in ("actions", "palette", "speed", "auto_dynamic") if key in body}
        if "metadata" in body:
            edit["metadata"] = {**scene["metadata"], **body["metadata"]}
        if edit:
            scene.update(deepcopy(edit))
            self.publish("update", [{"id": rid, "type": "scene", **deepcopy(edit)}])
        if "recall" in body:
            self._recall(rid, body["recall"])

    def _recall(self, rid: str, recall: dict[str, Any]) -> None:
        scene = self.scenes[rid]
        mode = recall.get("action") or recall.get("status")
        if mode is None:
            raise ClipError("recall.action: missing property")
        dynamic = mode == "dynamic_palette"
        targets = []
        for action in scene["actions"]:
            command = command_from(action["action"])
            command["duration"] = recall.get("duration", command.get("duration", DEFAULT_DURATION_MS))
            if "dimming" in recall and command.get("on", True):
                command["brightness"] = float(recall["dimming"]["brightness"])
            command["dynamic"] = dynamic
            targets.append((self.lamps[action["target"]["rid"]], command))
        events = self._command(targets, "scene")
        scene["status"] = {"active": "dynamic_palette" if dynamic else "static", "last_recall": timestamp()}
        events += self._deactivate({lamp.rid for lamp, _ in targets}, keep=rid)
        events.append({"id": rid, "type": "scene", "status": dict(scene["status"])})
        self.publish("update", events)

    def _post_scene(self, body: Any) -> str:
        SCENE_POST(body, "")
        self._scene_group(body["group"])
        self._check_actions(body["group"]["rid"], body["actions"])
        self._scene_number += 1
        rid = uid(30, self._scene_number)
        extra = {key: deepcopy(body[key]) for key in ("palette", "speed", "auto_dynamic") if key in body}
        self._add_scene(rid, deepcopy(body["group"]), deepcopy(body["metadata"]), deepcopy(body["actions"]), **extra)
        self.publish("add", [deepcopy(self.scenes[rid])])
        return rid

    # zones ------------------------------------------------------------

    def _zone_children(self, children: list[dict[str, str]]) -> list[dict[str, str]]:
        for child in children:
            if child["rtype"] != "light" or child["rid"] not in self.lamps:
                raise ClipError(f"children: no light {child['rid']}")
        return [ref(rid, "light") for rid in dict.fromkeys(c["rid"] for c in children)]

    def _post_zone(self, body: Any) -> str:
        ZONE_POST(body, "")
        children = self._zone_children(body["children"])
        self._zone_number += 1
        rid, grouped_rid = uid(21, self._zone_number), uid(22, 1000 + self._zone_number)
        meta = body["metadata"]
        self._add_group(self.zones, "zone", rid, grouped_rid, meta["name"], meta["archetype"], children)
        self.publish("add", [deepcopy(self.zones[rid])])
        self.publish("add", [self._grouped_resource(grouped_rid, math.inf)])
        return rid

    def _put_zone(self, rid: str, body: Any) -> None:
        ZONE_PUT(body, "")
        zone = self.zones[rid]
        children = self._zone_children(body["children"]) if "children" in body else None
        zone["metadata"].update(body.get("metadata", {}))
        if children is not None:
            zone["children"] = children
        events = [deepcopy({k: zone[k] for k in ("id", "type", "metadata", "children", "services")})]
        if children is not None:
            events.append(self._grouped_state(zone["services"][0]["rid"], math.inf))
            events += self._follow_members(rid)
        self.publish("update", events)

    def _follow_members(self, zone_rid: str) -> list[dict[str, Any]]:
        """Like the real bridge, scenes of a zone follow the lamps that join or leave it."""
        now = time.monotonic()
        members = {lamp.rid: lamp for lamp in self.lamps_of(zone_rid)}
        events = []
        for rid, scene in self.scenes.items():
            if scene["group"]["rid"] != zone_rid:
                continue
            actions = [a for a in scene["actions"] if a["target"]["rid"] in members]
            listed = {a["target"]["rid"] for a in actions}
            for lamp_rid, lamp in members.items():
                if lamp_rid not in listed:
                    state = lamp.changes(now)
                    keys = ["on", "dimming"]
                    keys += ["color_temperature"] if lamp.at(now).mirek is not None else ["color"]
                    action = {k: state[k] for k in keys if k in state}
                    if "dimming" in action:
                        action["dimming"] = {"brightness": action["dimming"]["brightness"]}
                    if "color" in action:
                        action["color"] = {"xy": action["color"]["xy"]}
                    if "color_temperature" in action:
                        action["color_temperature"] = {"mirek": action["color_temperature"]["mirek"]}
                    actions.append({"target": ref(lamp_rid, "light"), "action": action})
            if actions != scene["actions"]:
                scene["actions"] = actions
                events.append({"id": rid, "type": "scene", "actions": deepcopy(actions)})
        return events

    def _delete_zone(self, rid: str) -> None:
        gone = []
        for scene_rid in [r for r, s in self.scenes.items() if s["group"]["rid"] == rid]:
            del self.scenes[scene_rid]
            gone.append({"id": scene_rid, "type": "scene"})
        grouped_rid = self.zones[rid]["services"][0]["rid"]
        del self.grouped[grouped_rid]
        del self.zones[rid]
        gone += [{"id": grouped_rid, "type": "grouped_light"}, {"id": rid, "type": "zone"}]
        self.publish("delete", gone)

    # other ------------------------------------------------------------

    def _put_device(self, rid: str, body: Any) -> None:
        DEVICE_PUT(body, "")
        if "metadata" not in body:  # identify changes nothing that can be read
            return
        device = self.devices[rid]
        device["metadata"].update(body["metadata"])
        events = [{"id": rid, "type": "device", "metadata": dict(device["metadata"])}]
        for lamp in self.lamps.values():
            if lamp.device_rid == rid:
                lamp.name = device["metadata"]["name"]
                lamp.archetype = device["metadata"]["archetype"]
                metadata = {"name": lamp.name, "archetype": lamp.archetype}
                events.append({"id": lamp.rid, "type": "light", "metadata": metadata})
        self.publish("update", events)

    # aiohue keeps the event stream alive by renaming a geofence client every minute

    def _post_geofence(self, body: Any) -> str:
        GEOFENCE_POST(body, "")
        if len(self.geofences) >= 16:
            raise ClipError("geofence_client: no room for another one")
        self._geofence_number += 1
        rid = uid(40, self._geofence_number)
        self.geofences[rid] = {"id": rid, "type": "geofence_client", "name": body["name"]}
        self.publish("add", [dict(self.geofences[rid])])
        return rid

    def _put_geofence(self, rid: str, body: Any) -> None:
        GEOFENCE_PUT(body, "")
        if "name" in body:
            self.geofences[rid]["name"] = body["name"]
        self.publish("update", [dict(self.geofences[rid])])

    # timeline ---------------------------------------------------------

    def timeline_view(self) -> list[dict[str, Any]]:
        """Every change of a lamp, times in milliseconds after the first one."""
        if not self.timeline:
            return []
        first = self.timeline[0]["at"]
        return [
            {
                "lamp": e["lamp"],
                "light": e["light"],
                "start": round((e["at"] - first) * 1000),
                "duration": e["duration"],
                "target": e["target"],
                "source": e["source"],
            }
            for e in self.timeline
        ]
