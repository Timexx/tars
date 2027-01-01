"""The simulated Hue bridge, driven by aiohue (the library of Home Assistant's hue integration) over HTTPS.

    uv venv .local/venv-hue
    uv pip install --python .local/venv-hue/bin/python aiohue==4.9.3 aiohttp pyyaml cryptography pytest
    .local/venv-hue/bin/python -m pytest tests/dev/test_hue_bridge.py

Everything stays on 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

aiohttp = pytest.importorskip("aiohttp")
aiohue = pytest.importorskip("aiohue")

from aiohttp import web  # noqa: E402
from aiohue.discovery import discover_bridge  # noqa: E402
from aiohue.v2 import HueBridgeV2  # noqa: E402
from aiohue.v2.controllers.events import EventType  # noqa: E402
from aiohue.v2.models.feature import (  # noqa: E402
    ColorFeatureBase,
    ColorPoint,
    DimmingFeatureBase,
    GradientMode,
    OnFeature,
)
from aiohue.v2.models.geofence_client import GeofenceClientPost, GeofenceClientPut  # noqa: E402
from aiohue.v2.models.resource import ResourceIdentifier, ResourceTypes  # noqa: E402
from aiohue.v2.models.room import RoomArchetype, RoomMetaData, RoomMetaDataPut  # noqa: E402
from aiohue.v2.models.scene import (  # noqa: E402
    Action,
    ActionAction,
    SceneActiveStatus,
    SceneMetadata,
    ScenePost,
    ScenePut,
)
from aiohue.v2.models.zone import ZonePost, ZonePut  # noqa: E402

from dev.hue_bridge import BRIDGE, create_app  # noqa: E402
from dev.hue_bridge.tls import server_context  # noqa: E402

HOME = yaml.safe_load((ROOT / "dev/homes/house.yaml").read_text(encoding="utf-8"))
KEY = "demo-app-key"


@pytest.fixture(scope="module")
def tls():
    with tempfile.TemporaryDirectory() as folder:
        yield server_context(Path(folder))


@pytest.fixture(autouse=True)
def quiet_aiohue(caplog):
    """aiohue only logs when it cannot parse a resource or an event, so that must fail the test."""
    yield
    bad = [
        record.getMessage()
        for when in ("setup", "call")
        for record in caplog.get_records(when)
        if record.name.startswith("aiohue") and record.levelno >= logging.WARNING
    ]
    assert not bad


@asynccontextmanager
async def serve(tls, **options):
    app = create_app(HOME, options.pop("lang", "en"), **options)
    runner = web.AppRunner(app, shutdown_timeout=1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0, ssl_context=tls)
    await site.start()
    try:
        yield f"127.0.0.1:{runner.addresses[0][1]}", app[BRIDGE]
    finally:
        await runner.cleanup()


@asynccontextmanager
async def connected(tls, **options):
    async with serve(tls, **options) as (host, state):
        api = HueBridgeV2(host, KEY)
        await api.initialize()
        try:
            await until(lambda: api.events.connected)
            yield api, host, state
        finally:
            await api.close()


async def until(condition, seconds: float = 3.0) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "the expected state never arrived"
        await asyncio.sleep(0.01)


async def raw(host: str, method: str, path: str, body=None, key: str | None = KEY, data: str | None = None):
    headers = {"hue-application-key": key} if key else {}
    async with aiohttp.ClientSession() as session:
        async with session.request(
            method, f"https://{host}{path}", json=body, data=data, headers=headers, ssl=False
        ) as r:
            return r.status, await r.json()


def lamp(api, state, key: str):
    """The aiohue light of a device in the home file."""
    return api.lights[next(x.rid for x in state.bridge.lamps.values() if x.key == key)]


def by_name(items, name: str):
    return next(x for x in items if x.metadata.name == name)


def run(coroutine):
    return asyncio.run(coroutine)


# --------------------------------------------------------------------------- reading


def test_all_controllers_are_filled(tls):
    async def main():
        async with connected(tls) as (api, _, state):
            hue = [d for d in HOME["devices"] if d.get("via") == "hue"]
            lamps = [d for d in hue if d["kind"] in ("light", "plug")]  # Hue shows a socket as a light
            assert len(api.lights.items) == len(lamps)
            assert len(api.devices.items) == len(hue) + 1
            assert len(api.groups.room.items) == sum(g["source"] == "hue_room" for g in HOME["groups"])
            assert len(api.groups.zone.items) == 2
            assert len(api.groups.grouped_light.items) == len(api.groups.room.items) + 3
            assert len(api.scenes.scene.items) == len(HOME["scenes"])
            assert len(api.sensors.button.items) == 1
            assert len(api.sensors.device_power.items) == 1
            assert len(api.sensors.zigbee_connectivity.items) == len(hue) + 1
            assert len(api.config.bridge_home.items) == 1
            assert api.config.entertainment_configuration.items == []
            assert api.config.name == "Demo Bridge"
            assert api.config.bridge.id == HOME["hue_bridge"]["id"]
            assert api.config.model_id == "BSB002"
            assert api.config.check_version("1.50.1950111030")

            strip = lamp(api, state, "sofa_strip")
            assert strip.gradient.points_capable == 5 and strip.gradient.mode_values
            assert (strip.color.xy.x, strip.color.xy.y) == (0.55, 0.40)
            assert strip.dimming.brightness == 45 and not strip.color_temperature.mirek_valid
            spot = lamp(api, state, "kitchen_spot_1")
            assert spot.color is None and spot.color_temperature.mirek == 333
            assert lamp(api, state, "sofa_strip").color_temperature.mirek_schema.mirek_maximum == 500
            assert api.devices.get_room(api.lights.get_device(strip.id).id).metadata.name == "Living room"
            for item in api.scenes:
                assert api.scenes.get_group(item.id) is not None
            for item in api.lights:
                assert api.devices.get_zigbee_connectivity(api.lights.get_device(item.id).id) is not None
            sofa = by_name(api.groups.zone, "Sofa corner")
            assert [light.metadata.name for light in api.groups.zone.get_lights(sofa.id)] == [
                "Sofa strip",
                "Reading lamp",
                "Arc lamp",
            ]

    run(main())


def test_ids_are_invented_and_stable(tls):
    async def ids(lang):
        async with serve(tls, lang=lang) as (host, _):
            status, body = await raw(host, "GET", "/clip/v2/resource")
            assert status == 200
            return [item["id"] for item in body["data"]]

    first = run(ids("en"))
    assert first == run(ids("de"))
    assert len(first) == len(set(first))
    assert all(rid.startswith("00000000-0000-4000-8000-") and len(rid) == 36 for rid in first)


def test_single_resources_and_unknown_ones(tls):
    async def main():
        async with serve(tls) as (host, _):
            _, body = await raw(host, "GET", "/clip/v2/resource/light")
            rid = body["data"][0]["id"]
            status, body = await raw(host, "GET", f"/clip/v2/resource/light/{rid}")
            assert status == 200 and body["data"][0]["id"] == rid
            assert (await raw(host, "GET", "/clip/v2/resource/light/nothing"))[0] == 404
            assert (await raw(host, "GET", "/clip/v2/resource/nonsense"))[0] == 404
            assert (await raw(host, "GET", "/clip/v2/resource/motion"))[1]["data"] == []

    run(main())


# --------------------------------------------------------------------------- pairing and keys


def test_pairing_needs_the_button(tls):
    async def main():
        async with serve(tls) as (host, state):
            found = await discover_bridge(host)
            assert found.id == "00005e005301" and found.supports_v2

            with pytest.raises(aiohue.LinkButtonNotPressed):
                await aiohue.create_app_key(host, "test#one")
            status, body = await raw(host, "POST", "/demo/press-button", key=None)
            assert status == 200 and body["valid_for"] == 30
            assert 29 < state.pressed_until - time.monotonic() <= 30
            key = await aiohue.create_app_key(host, "test#one")
            assert len(key) >= 32
            api = HueBridgeV2(host, key)
            try:
                await api.fetch_full_state()
                assert api.lights.items
            finally:
                await api.close()

            state.pressed_until = time.monotonic() - 0.1  # the 30 seconds are over
            with pytest.raises(aiohue.LinkButtonNotPressed):
                await aiohue.create_app_key(host, "test#two")

    run(main())


def test_wrong_and_missing_key(tls):
    async def main():
        async with serve(tls) as (host, _):
            api = HueBridgeV2(host, "wrong-key")
            try:
                with pytest.raises(aiohue.Unauthorized):
                    await api.fetch_full_state()
            finally:
                await api.close()
            for key in (None, "wrong-key"):
                assert (await raw(host, "GET", "/clip/v2/resource", key=key))[0] == 403
                assert (await raw(host, "GET", "/eventstream/clip/v2", key=key))[0] == 403
            assert (await raw(host, "GET", "/api/config", key=None))[0] == 200

    run(main())


# --------------------------------------------------------------------------- lights and events


def test_switch_a_light_and_hear_about_it(tls):
    async def main():
        async with connected(tls) as (api, _, state):
            spot = lamp(api, state, "living_spot_1")
            room = by_name(api.groups.room, "Living room")
            heard = []
            api.lights.subscribe(lambda kind, item: heard.append((kind, item.id)), spot.id)
            groups = []
            api.groups.grouped_light.subscribe(lambda kind, item: groups.append(item.id), room.grouped_light)
            assert not spot.is_on and lamp(api, state, "living_spot_2").is_on  # as the home file says

            await api.lights.set_state(spot.id, on=True, brightness=70, color_temp=250)
            await until(lambda: api.lights[spot.id].is_on and groups)
            assert heard[0] == (EventType.RESOURCE_UPDATED, spot.id)
            assert api.lights[spot.id].dimming.brightness == 70
            assert api.lights[spot.id].color_temperature.mirek == 250

            await api.lights.turn_off(spot.id, transition_time=200)
            await until(lambda: not api.lights[spot.id].is_on)
            assert api.lights[spot.id].dimming.brightness == 70

            await api.groups.grouped_light.set_state(room.grouped_light, on=False)
            await until(lambda: not any(x.is_on for x in api.groups.room.get_lights(room.id)))
            await until(lambda: not api.groups.grouped_light[room.grouped_light].on.on)

    run(main())


def test_gradient_with_several_points(tls):
    async def main():
        async with connected(tls) as (api, _, state):
            strip = lamp(api, state, "tv_strip")
            points = [(0.68, 0.31), (0.45, 0.45), (0.17, 0.70), (0.15, 0.05)]
            await api.lights.set_state(
                strip.id, on=True, gradient_points=points, gradient_mode=GradientMode.INTERPOLATED_PALETTE_MIRRORED
            )
            await until(lambda: len(api.lights[strip.id].gradient.points) == 4)
            got = api.lights[strip.id]
            assert [(p.color.xy.x, p.color.xy.y) for p in got.gradient.points] == points
            assert got.gradient.mode == GradientMode.INTERPOLATED_PALETTE_MIRRORED
            await api.lights.set_color(strip.id, 0.3, 0.3)
            await until(lambda: not api.lights[strip.id].gradient.points)

    run(main())


def test_transition_can_be_asked_halfway(tls):
    async def main():
        async with connected(tls) as (api, host, state):
            rid = lamp(api, state, "reading_lamp").id

            async def now():
                return (await raw(host, "GET", f"/clip/v2/resource/light/{rid}"))[1]["data"][0]

            await api.lights.set_state(rid, on=True, brightness=100, color_temp=200, transition_time=0)
            await api.lights.set_state(rid, brightness=10, color_temp=400, transition_time=1600)
            await asyncio.sleep(0.8)
            halfway = await now()
            assert 35 < halfway["dimming"]["brightness"] < 75
            assert 260 < halfway["color_temperature"]["mirek"] < 340
            await until(lambda: api.lights[rid].dimming.brightness == 10)  # events name the target
            await asyncio.sleep(0.9)
            done = await now()
            assert done["dimming"]["brightness"] == 10 and done["color_temperature"]["mirek"] == 400

    run(main())


def test_invalid_values(tls):
    async def main():
        async with connected(tls) as (api, host, state):
            strip = lamp(api, state, "sofa_strip").id
            spot = lamp(api, state, "kitchen_spot_1").id
            before = (await raw(host, "GET", "/clip/v2/resource/light"))[1]["data"]
            for rid, body in (
                (strip, {"dimming": {"brightness": 150}}),
                (strip, {"dimming": {"brightness": "50"}}),
                (strip, {"color": {"xy": {"x": 1.4, "y": 0.2}}}),
                (strip, {"color_temperature": {"mirek": 90}}),
                (strip, {"on": {"on": "yes"}}),
                (strip, {"on": {"on": True}, "sparkles": 1}),
                (strip, {"dynamics": {"duration": -5}}),
                (strip, {"gradient": {"points": [{"color": {"xy": {"x": 0.2, "y": 0.2}}}]}}),
                (strip, {"gradient": {"points": [{"color": {"xy": {"x": 0.2, "y": 0.2}}}] * 6}}),
                (strip, {}),
                (spot, {"color": {"xy": {"x": 0.2, "y": 0.2}}}),
                (spot, {"color_temperature": {"mirek": 500}}),
            ):
                status, answer = await raw(host, "PUT", f"/clip/v2/resource/light/{rid}", body)
                assert status == 400 and answer["errors"][0]["description"], body
            status, _ = await raw(host, "PUT", f"/clip/v2/resource/light/{strip}", data="{")
            assert status == 400
            with pytest.raises(aiohue.AiohueException, match="brightness"):
                await api.lights.set_brightness(strip, 101)
            assert (await raw(host, "PUT", "/clip/v2/resource/light/nothing", {"on": {"on": True}}))[0] == 404
            bridge = HOME["hue_bridge"]["id"]
            assert (await raw(host, "PUT", f"/clip/v2/resource/bridge/{bridge}", {}))[0] == 405
            assert (await raw(host, "GET", "/clip/v2/resource/light"))[1]["data"] == before
            assert (await raw(host, "GET", "/demo/timeline"))[1]["events"] == []

    run(main())


# --------------------------------------------------------------------------- scenes and zones


def test_recall_a_scene_with_a_duration(tls):
    async def main():
        async with connected(tls) as (api, host, state):
            room = by_name(api.groups.room, "Living room")
            cosy = by_name(api.groups.room.get_scenes(room.id), "Cosy")
            bright = by_name(api.groups.room.get_scenes(room.id), "Bright")
            heard = []
            api.lights.subscribe(lambda kind, item: heard.append(item.id))

            await api.scenes.recall(cosy.id, duration=1500)
            await until(lambda: api.scenes.scene[cosy.id].status.active == SceneActiveStatus.STATIC)
            assert api.scenes.scene[cosy.id].status.last_recall is not None
            await until(lambda: len(set(heard)) == 6)
            assert not lamp(api, state, "tv_strip").is_on
            assert lamp(api, state, "reading_lamp").dimming.brightness == 30
            assert lamp(api, state, "reading_lamp").color_temperature.mirek == 455

            _, body = await raw(host, "GET", "/demo/timeline", key=None)
            assert len(body["events"]) == 6
            assert {e["start"] for e in body["events"]} == {0}
            assert {e["duration"] for e in body["events"]} == {1500}
            assert {e["source"] for e in body["events"]} == {"scene"}
            reading = next(e for e in body["events"] if e["lamp"] == "reading_lamp")
            assert reading["target"] == {"on": True, "brightness": 30, "mirek": 455}

            await api.scenes.scene.recall(bright.id, dynamic=True, brightness=40)
            await until(lambda: api.scenes.scene[cosy.id].status.active == SceneActiveStatus.INACTIVE)
            assert api.scenes.scene[bright.id].status.active == SceneActiveStatus.DYNAMIC_PALETTE
            await until(lambda: lamp(api, state, "sofa_strip").is_dynamic)
            assert lamp(api, state, "arc_lamp").dimming.brightness == 40

            # changing one lamp by hand ends the scene
            await api.lights.set_brightness(lamp(api, state, "arc_lamp").id, 80)
            await until(lambda: api.scenes.scene[bright.id].status.active == SceneActiveStatus.INACTIVE)

            assert (await raw(host, "DELETE", "/demo/timeline", key=None))[1] == {"events": []}

    run(main())


def action(rid: str, brightness: float, xy=(0.5, 0.4)) -> Action:
    return Action(
        target=ResourceIdentifier(rid, ResourceTypes.LIGHT),
        action=ActionAction(
            on=OnFeature(on=True),
            dimming=DimmingFeatureBase(brightness=brightness),
            color=ColorFeatureBase(xy=ColorPoint(*xy)),
        ),
    )


def test_zones_and_scenes_can_be_created_edited_and_deleted(tls):
    async def main():
        async with connected(tls) as (api, host, state):
            first, second = lamp(api, state, "bedside_left").id, lamp(api, state, "terrace_wall").id
            seen = []
            api.groups.zone.subscribe(lambda kind, item: seen.append(("zone", kind)))
            api.groups.grouped_light.subscribe(lambda kind, item: seen.append(("grouped", kind)))
            api.scenes.subscribe(lambda kind, item: seen.append(("scene", kind)))

            await api.groups.zone.create(
                ZonePost(
                    children=[ResourceIdentifier(first, ResourceTypes.LIGHT)],
                    metadata=RoomMetaData(archetype=RoomArchetype.LOUNGE, name="Evening"),
                )
            )
            await until(lambda: ("zone", EventType.RESOURCE_ADDED) in seen)
            await until(lambda: ("grouped", EventType.RESOURCE_ADDED) in seen)
            zone = by_name(api.groups.zone, "Evening")
            assert api.groups.grouped_light.get_zone(zone.grouped_light).id == zone.id

            group = ResourceIdentifier(zone.id, ResourceTypes.ZONE)
            await api.scenes.scene.create(
                ScenePost(metadata=SceneMetadata(name="Glow"), group=group, actions=[action(first, 20)])
            )
            await until(lambda: ("scene", EventType.RESOURCE_ADDED) in seen)
            glow = by_name(api.scenes.scene, "Glow")

            await api.groups.zone.update(
                zone.id,
                ZonePut(
                    children=[ResourceIdentifier(x, ResourceTypes.LIGHT) for x in (first, second)],
                    metadata=RoomMetaDataPut(archetype=None, name="Late evening"),
                ),
            )
            await until(lambda: api.groups.zone[zone.id].metadata.name == "Late evening")
            await until(lambda: len(api.scenes.scene[glow.id].actions) == 2)  # the new lamp joins the scene

            await api.scenes.scene.update(glow.id, ScenePut(actions=[action(first, 33), action(second, 66)]))
            await until(lambda: api.scenes.scene[glow.id].actions[0].action.dimming.brightness == 33)
            await api.scenes.scene.recall(glow.id, duration=0)
            await until(lambda: api.lights[second].dimming.brightness == 66 and api.lights[second].is_on)

            stranger = lamp(api, state, "desk_lamp").id
            with pytest.raises(aiohue.AiohueException, match="not a light of the group"):
                await api.scenes.scene.update(glow.id, ScenePut(actions=[action(stranger, 10)]))
            status, _ = await raw(host, "POST", "/clip/v2/resource/zone", {"metadata": {"name": "x"}, "children": []})
            assert status == 400

            await api.request("delete", f"clip/v2/resource/scene/{glow.id}")
            await until(lambda: glow.id not in api.scenes.scene)
            await api.scenes.scene.create(
                ScenePost(metadata=SceneMetadata(name="Other"), group=group, actions=[action(first, 20)])
            )
            await until(lambda: any(s.metadata.name == "Other" for s in api.scenes))
            await api.request("delete", f"clip/v2/resource/zone/{zone.id}")
            await until(lambda: zone.id not in api.groups.zone and zone.grouped_light not in api.groups.grouped_light)
            await until(lambda: len(api.scenes.scene.items) == len(HOME["scenes"]))

    run(main())


def test_keepalive_of_aiohue_and_reconnect_replay(tls):
    async def main():
        async with connected(tls) as (api, host, state):
            clients = api.sensors.geofence_client
            await clients.create(GeofenceClientPost(name="aiohue_", is_at_home=False))
            await until(lambda: clients.items)
            await clients.update(clients.items[0].id, GeofenceClientPut(name="aiohue_abc", is_at_home=False))
            await until(lambda: clients.items[0].name == "aiohue_abc")

            history = state.events.history
            assert state.events.after(history[0][0]) == [history[1][1]]

    run(main())


# --------------------------------------------------------------------------- timing


def test_one_recall_starts_together_where_single_commands_queue_up(tls):
    async def main():
        async with connected(tls, realistic=True) as (api, host, _):
            lamps = [x.id for x in api.lights.items][:10]
            began = time.monotonic()
            await asyncio.gather(*(api.lights.set_brightness(rid, 50) for rid in lamps))
            assert time.monotonic() - began > 1.2
            singles = (await raw(host, "GET", "/demo/timeline"))[1]["events"]
            starts = sorted(e["start"] for e in singles)
            assert len(singles) == 10 and starts[-1] - starts[0] > 1000

            await raw(host, "DELETE", "/demo/timeline")
            room = by_name(api.groups.room, "Living room")
            began = time.monotonic()
            await api.scenes.recall(by_name(api.groups.room.get_scenes(room.id), "Bright").id, duration=800)
            assert 0.11 < time.monotonic() - began < 0.6
            together = (await raw(host, "GET", "/demo/timeline"))[1]["events"]
            assert len(together) == 6 and {e["start"] for e in together} == {0}

    run(main())


def test_flooding_is_answered_with_429(tls):
    async def main():
        async with serve(tls, realistic=True, queue_limit=4) as (host, state):
            rid = next(iter(state.bridge.lamps))
            answers = await asyncio.gather(
                *(raw(host, "PUT", f"/clip/v2/resource/light/{rid}", {"on": {"on": True}}) for _ in range(12))
            )
            statuses = [status for status, _ in answers]
            assert statuses.count(429) >= 6 and statuses.count(200) >= 4
            assert set(statuses) == {200, 429}

    run(main())


def test_without_realistic_nothing_waits(tls):
    async def main():
        async with serve(tls) as (host, state):
            began = time.monotonic()
            answers = await asyncio.gather(
                *(
                    raw(host, "PUT", f"/clip/v2/resource/light/{rid}", {"on": {"on": True}})
                    for rid in state.bridge.lamps
                )
            )
            assert {status for status, _ in answers} == {200}
            assert time.monotonic() - began < 1.0

    run(main())


def test_a_home_without_bridge_is_refused():
    flat = yaml.safe_load((ROOT / "dev/homes/flat.yaml").read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="hue_bridge"):
        create_app(flat, "en")
