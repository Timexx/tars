"""The test Home Assistant of dev/run.py, started for real.

    .local/venv-ha/bin/python -m pytest tests/dev/test_demo_home.py

Three instances run side by side, once per test session: the flat in English, the house
in German with the simulated Hue bridge, and the house in English without it. Their
folders end in "-test", so an instance that is open in the browser is left alone.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import shutil
import signal
import socket
import ssl
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

aiohttp = pytest.importorskip("aiohttp")
yaml = pytest.importorskip("yaml")

REPO = Path(__file__).resolve().parents[2]
RUN = REPO / "dev" / "run.py"
HOMES = REPO / ".local" / "homes"
START_SECONDS = 90

INSTANCES = {
    "flat": ("flat", "en", []),
    "house": ("house", "de", []),
    "plain": ("house", "en", ["--without-bridge"]),
}
ENTITIES_PER_KIND = {
    "light": 1, "plug": 1, "cover": 1, "motion": 3, "presence": 2, "contact": 2,
    "air": 3, "climate": 1, "vacuum": 2, "media": 1, "button": 1, "camera": 1,
}  # fmt: skip
FORBIDDEN = {
    "analytics", "bluetooth", "brands", "cloud", "default_config", "dhcp", "go2rtc", "marketplace",
    "mobile_app", "network", "ssdp", "updater", "usb", "zeroconf",
}  # fmt: skip


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(check, seconds: float = 10.0):
    """Repeat a check until it returns something true."""
    deadline = time.monotonic() + seconds
    while True:
        result = check()
        if result or time.monotonic() > deadline:
            assert result, "the expected change did not happen"
            return result
        time.sleep(0.1)


class Instance:
    """One running dev/run.py."""

    def __init__(self, key: str, output: Path) -> None:
        home, self.lang, extra = INSTANCES[key]
        self.home = yaml.safe_load((REPO / "dev" / "homes" / f"{home}.yaml").read_text(encoding="utf-8"))
        self.folder = HOMES / f"{home}-{self.lang}-test"
        self.port = free_port()
        self.bridge_port = free_port() if home == "house" and not extra else None
        command = [sys.executable, str(RUN), home, "--lang", self.lang, "--port", str(self.port),
                   "--instance", "test", "--reset", *extra]  # fmt: skip
        if self.bridge_port:
            command += ["--bridge-port", str(self.bridge_port)]
        self.output = output
        with output.open("w") as handle:
            self.process = subprocess.Popen(command, cwd=REPO, stdout=handle, stderr=subprocess.STDOUT)

    def wait_until_ready(self) -> None:
        deadline = time.monotonic() + START_SECONDS
        while "Login: " not in self.output.read_text():
            log = self.folder / "home-assistant.log"
            assert self.process.poll() is None, f"run.py stopped:\n{self.output.read_text()}"
            assert time.monotonic() < deadline, f"not ready in {START_SECONDS} s, see {log}"
            time.sleep(0.2)
        self.login = json.loads((self.folder / "login.json").read_text())
        self.ready = json.loads((self.folder / "ready.json").read_text())
        self.blocked_at_start = self.blocked()

    def stop(self) -> int:
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
        try:
            return self.process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise

    # ------------------------------------------------------------ talking to it

    def request(self, path: str, body=None, token: str | None = None):
        request = urllib.request.Request(
            self.login["url"] + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {token or self.login['token']}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)

    def call(self, service: str, data: dict | None = None, response: bool = False):
        path = f"/api/services/{service.replace('.', '/')}" + ("?return_response" if response else "")
        return self.request(path, data or {})

    def states(self) -> dict[str, dict]:
        return {state["entity_id"]: state for state in self.request("/api/states")}

    def state(self, entity_id: str) -> dict:
        return self.request(f"/api/states/{entity_id}")

    def wait_state(self, entity_id: str, value: str, seconds: float = 10.0) -> dict:
        wait_for(lambda: self.state(entity_id)["state"] == value, seconds)
        return self.state(entity_id)

    def websocket(self, *commands: str, token: str | None = None) -> list[dict]:
        async def run() -> list[dict]:
            url = self.login["url"].replace("http", "ws") + "/api/websocket"
            async with aiohttp.ClientSession() as session, session.ws_connect(url, max_msg_size=0) as ws:
                await ws.receive_json()
                await ws.send_json({"type": "auth", "access_token": token or self.login["token"]})
                assert (await ws.receive_json())["type"] == "auth_ok"
                results = []
                for number, command in enumerate(commands, 1):
                    await ws.send_json({"id": number, "type": command})
                    results.append(await ws.receive_json())
                return results

        return asyncio.run(run())

    def registry(self, name: str) -> list[dict]:
        return self.websocket(f"config/{name}_registry/list")[0]["result"]

    def blocked(self) -> list[dict]:
        text = (self.folder / "blocked-network.jsonl").read_text()
        return [json.loads(line) for line in text.splitlines()]

    def timeline(self) -> list[dict]:
        context = ssl._create_unverified_context()  # the self-signed certificate of the demo bridge
        url = f"https://127.0.0.1:{self.bridge_port}/demo/timeline"
        with urllib.request.urlopen(url, context=context, timeout=10) as response:
            data = json.load(response)
        return data if isinstance(data, list) else next(v for v in data.values() if isinstance(v, list))

    # ------------------------------------------------------------ the home file

    def text(self, value) -> str:
        return value if isinstance(value, str) else value[self.lang]

    def devices(self, via_hue: bool | None = None) -> list[dict]:
        devices = self.home["devices"]
        return devices if via_hue is None else [d for d in devices if (d.get("via") == "hue") == via_hue]

    def socket_domain(self, device: dict) -> str:
        """Hue shows its sockets as lights."""
        return "light" if self.bridge_port and device.get("via") == "hue" else "switch"

    def own_devices(self) -> list[dict]:
        return self.devices(via_hue=False) if self.bridge_port else self.devices()


@pytest.fixture(scope="session")
def instances(tmp_path_factory):
    output = tmp_path_factory.mktemp("demo_home")
    started = {key: Instance(key, output / f"{key}.out") for key in INSTANCES}
    try:
        for instance in started.values():
            instance.wait_until_ready()
        yield started
    finally:
        codes = {key: instance.stop() for key, instance in started.items()}
    assert codes == dict.fromkeys(INSTANCES, 0), "Ctrl-C has to stop every instance cleanly"


@pytest.fixture(params=list(INSTANCES))
def any_home(request, instances) -> Instance:
    return instances[request.param]


@pytest.fixture
def flat(instances) -> Instance:
    return instances["flat"]


@pytest.fixture
def house(instances) -> Instance:
    return instances["house"]


@pytest.fixture
def plain(instances) -> Instance:
    return instances["plain"]


# ---------------------------------------------------------------- off the network


def test_nothing_tried_to_leave_the_computer_during_start(any_home):
    assert any_home.blocked_at_start == []


def test_no_discovery_and_no_cloud_integrations(any_home):
    components = set(any_home.request("/api/config")["components"])
    assert not components & FORBIDDEN
    assert not any(name.split(".")[0] in FORBIDDEN for name in components)


def test_the_guard_refuses_every_way_out(flat):
    result = flat.call("demo_home.network_selftest", response=True)["service_response"]
    assert result == dict.fromkeys(["tcp", "udp", "listen", "lookup", "http"], "blocked")
    assert {entry["kind"] for entry in flat.blocked()} >= {"connect", "sendto", "bind", "lookup"}


def test_big_files_arrive_whole_at_a_slow_browser(flat):
    """In the sandbox of macOS a file could arrive with a piece missing. See launch() in dev/run.py."""
    hass_frontend = pytest.importorskip("hass_frontend")
    folder = Path(hass_frontend.__file__).parent / "frontend_latest"
    biggest = max(folder.glob("*.js"), key=lambda path: path.stat().st_size)
    right = biggest.read_bytes()

    async def fetch(turn: int) -> bool:
        reader, writer = await asyncio.open_connection("127.0.0.1", flat.port, limit=4096)
        address = f"/frontend_latest/{biggest.name}?{turn}"
        writer.write(f"GET {address} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n".encode())
        got = bytearray()
        while piece := await reader.read(9000):
            got += piece
            if len(got) % 7 == 0:
                await asyncio.sleep(0.01)
        writer.close()
        return bytes(got).partition(b"\r\n\r\n")[2] == right

    async def fetch_all() -> list[bool]:
        return [whole for _ in range(4) for whole in await asyncio.gather(*(fetch(turn) for turn in range(8)))]

    assert asyncio.run(fetch_all()).count(False) == 0


def test_the_operating_system_sandbox_is_used_where_it_works(flat):
    sandbox = Path("/usr/bin/sandbox-exec")
    usable = sys.platform == "darwin" and sandbox.is_file()
    if usable:
        allow_all = [str(sandbox), "-p", "(version 1)(allow default)", "/usr/bin/true"]
        usable = subprocess.run(allow_all, capture_output=True).returncode == 0
    if not usable:
        pytest.skip("no usable sandbox-exec here")
    assert json.loads((flat.folder / "sandbox.json").read_text())["os_sandbox"] is True


def test_listens_on_loopback_only(any_home):
    lsof = shutil.which("lsof")
    if not lsof:
        pytest.skip("lsof is not installed")
    command = [lsof, "-nP", "-a", "-p", str(any_home.process.pid), "-iTCP", "-sTCP:LISTEN", "-Fn"]
    listening = [line[1:] for line in subprocess.run(command, capture_output=True, text=True).stdout.split()
                 if line.startswith("n")]  # fmt: skip
    assert listening == [f"127.0.0.1:{any_home.port}"]


@pytest.mark.parametrize("key", ["house", "plain"])
def test_the_hue_dialog_cannot_find_a_real_bridge(instances, key):
    instance = instances[key]
    before = instance.blocked()
    flow = instance.request("/api/config/config_entries/flow", {"handler": "hue", "show_advanced_options": False})
    # The cloud lookup is replaced: at most the simulated bridge, which is set up already.
    assert flow["step_id"] == "manual"
    assert instance.blocked() == before


# ---------------------------------------------------------------- what is there


def test_start_is_complete(any_home):
    assert any_home.ready["missing"] == []
    output = any_home.output.read_text()
    assert f"Home Assistant: http://127.0.0.1:{any_home.port}" in output
    assert any_home.login["admin"]["password"] not in output
    assert any_home.login["token"] not in output
    assert stat.S_IMODE((any_home.folder / "login.json").stat().st_mode) == 0o600
    log = (any_home.folder / "home-assistant.log").read_text()
    assert " ERROR " not in log


def test_floors_areas_and_their_names(any_home):
    home = any_home.home
    floors = {f["floor_id"]: f["name"] for f in any_home.registry("floor")}
    assert floors == {f["id"]: any_home.text(f["name"]) for f in home.get("floors", [])}
    areas = {a["area_id"]: (a["name"], a["floor_id"]) for a in any_home.registry("area")}
    assert areas == {a["id"]: (any_home.text(a["name"]), a.get("floor")) for a in home["areas"]}


def test_devices_with_names_and_areas(any_home):
    devices = any_home.registry("device")
    own = {
        identifier[1]: (device["name"], device["area_id"])
        for device in devices
        for identifier in device["identifiers"]
        if identifier[0] == "demo_home"
    }
    assert own == {d["id"]: (any_home.text(d["name"]), d.get("area")) for d in any_home.own_devices()}

    hue = [
        (device["name"], device["area_id"])
        for device in devices
        if any(i[0] == "hue" for i in device["identifiers"])
        and device["entry_type"] is None
        and device["model"] != "Demo Bridge"
        and device["name"] != "Demo Bridge"
    ]
    wanted = any_home.devices(via_hue=True) if any_home.bridge_port else []
    assert sorted(hue, key=str) == sorted(((any_home.text(d["name"]), d.get("area")) for d in wanted), key=str)


def test_entities_of_demo_home(any_home):
    entities = [e for e in any_home.registry("entity") if e["platform"] == "demo_home"]
    expected = sum(ENTITIES_PER_KIND[d["kind"]] + bool(d.get("power")) + bool(d.get("odd")) for d in any_home.own_devices())
    expected += len(any_home.home["persons"]) + 1  # one phone each, and the list of notifications
    expected += "weather" in any_home.home
    assert len(entities) == expected


def test_entity_ids_do_not_depend_on_the_language(any_home):
    states = any_home.states()
    domains = {"light": "light", "plug": "switch", "cover": "cover", "motion": "binary_sensor",
               "presence": "binary_sensor", "contact": "binary_sensor", "climate": "climate",
               "vacuum": "vacuum", "media": "media_player", "button": "event", "camera": "camera"}  # fmt: skip
    for device in any_home.devices():
        kind, key = device["kind"], device["id"]
        if kind in domains:
            domain = any_home.socket_domain(device) if kind == "plug" else domains[kind]
            assert f"{domain}.{key}" in states
        if kind == "air":
            assert {f"sensor.{key}_{s}" for s in ("temperature", "humidity", "battery")} <= states.keys()
        if kind in ("motion", "presence"):
            assert f"sensor.{key}_illuminance" in states
    for item in any_home.home.get("groups", []):
        assert f"light.{item['id']}" in states
    for item in any_home.home.get("scenes", []):
        assert f"scene.{item['id']}" in states
    for item in any_home.home.get("automations", []):
        assert f"automation.{item['id']}" in states
    for person in any_home.home["persons"]:
        assert states[f"person.{person['id']}"]["state"] == "home"


def test_devices_start_as_the_home_file_says(any_home):
    states = any_home.states()
    switched_on = 0
    for device in any_home.devices():
        if device["kind"] not in ("light", "plug"):
            continue
        domain = "light" if device["kind"] == "light" else any_home.socket_domain(device)
        state = states[f"{domain}.{device['id']}"]
        wanted = device["state"]
        assert state["state"] == ("on" if wanted["on"] else "off"), device["id"]
        switched_on += wanted["on"]
        if wanted["on"] and "bri" in wanted:
            assert state["attributes"]["brightness"] == pytest.approx(wanted["bri"] * 255 / 100, abs=2)
        if wanted["on"] and "kelvin" in wanted:
            assert state["attributes"]["color_temp_kelvin"] == pytest.approx(wanted["kelvin"], rel=0.02)
    assert switched_on >= 5


def test_names_are_in_the_language_of_the_instance(flat, house):
    assert flat.state("sensor.living_air_temperature")["attributes"]["friendly_name"] == "Climate sensor Temperature"
    assert house.state("sensor.living_air_temperature")["attributes"]["friendly_name"] == "Klimasensor Temperatur"
    assert flat.state("light.living_all")["attributes"]["friendly_name"] == "Living room lights"
    assert house.state("light.sofa_strip")["attributes"]["friendly_name"] == "Sofa-Streifen"
    assert house.state("scene.cosy")["attributes"]["friendly_name"] == "Wohnzimmer Gemütlich"
    assert (flat.request("/api/config")["language"], house.request("/api/config")["language"]) == ("en", "de")


def test_the_visitor_is_not_an_administrator(flat):
    token = flat.login["visitor"]["token"]
    admin_only = flat.websocket("config/auth/list", token=token)[0]
    assert admin_only["success"] is False
    assert admin_only["error"]["code"] == "unauthorized"
    assert flat.websocket("config/auth/list")[0]["success"] is True


# ---------------------------------------------------------------- using it


def test_switching_a_light(flat):
    flat.call("light.turn_on", {"entity_id": "light.living_floor_lamp", "brightness": 200,
                                "xy_color": [0.3, 0.3], "transition": 3})  # fmt: skip
    state = flat.state("light.living_floor_lamp")
    assert (state["state"], state["attributes"]["brightness"]) == ("on", 200)
    assert state["attributes"]["color_mode"] == "xy"
    assert state["attributes"]["last_transition"] == 3
    flat.call("light.turn_on", {"entity_id": "light.living_floor_lamp", "color_temp_kelvin": 5000})
    assert flat.state("light.living_floor_lamp")["attributes"]["color_temp_kelvin"] == 5000
    flat.call("light.turn_off", {"entity_id": "light.living_floor_lamp", "transition": 1.5})
    assert flat.state("light.living_floor_lamp")["state"] == "off"
    assert flat.state("light.living_floor_lamp")["attributes"]["last_transition"] == 1.5


def test_lights_support_exactly_what_they_can(flat, plain):
    modes = {"dim": ["brightness"], "temp": ["color_temp"], "color": ["color_temp", "xy"],
             "gradient": ["color_temp", "xy"]}  # fmt: skip
    for instance in (flat, plain):
        states = instance.states()
        for device in instance.devices():
            if device["kind"] == "light":
                attributes = states[f"light.{device['id']}"]["attributes"]
                assert sorted(attributes["supported_color_modes"]) == modes[device["can"]], device["id"]


def test_group_scene_and_automation(flat):
    flat.call("light.turn_off", {"entity_id": "light.living_all"})
    flat.wait_state("light.living_ceiling", "off")
    flat.call("scene.turn_on", {"entity_id": "scene.movie"})
    lamp = flat.wait_state("light.living_floor_lamp", "on")
    assert lamp["attributes"]["brightness"] == pytest.approx(38, abs=1)
    assert flat.state("light.living_ceiling")["state"] == "off"

    assert flat.state("light.hallway_ceiling")["state"] == "off"
    flat.call("demo_home.set", {"device": "hallway_motion", "motion": True})
    flat.wait_state("light.hallway_ceiling", "on")
    flat.call("demo_home.set", {"device": "hallway_motion", "motion": False})


def test_notifications_are_recorded(house):
    data = {"push": {"interruption-level": "time-sensitive"}, "tag": "tars-door"}
    house.call("notify.mobile_app_sam_phone", {"title": "Haustür", "message": "Steht offen", "data": data})
    house.call("notify.mobile_app_robin_phone", {"message": "Hallo"})
    state = house.state("sensor.demo_notifications")
    first, second = state["attributes"]["messages"][-2:]
    assert (first["person"], first["title"], first["message"], first["data"]) == ("sam", "Haustür", "Steht offen", data)
    assert (second["service"], second["title"], second["data"]) == ("mobile_app_robin_phone", None, {})
    assert int(state["state"]) >= 2


def test_staging_a_situation(flat):
    flat.call("demo_home.set", {"device": "kitchen_motion", "motion": True, "lux": 3, "battery": 9})
    assert flat.state("binary_sensor.kitchen_motion")["state"] == "on"
    assert flat.state("sensor.kitchen_motion_illuminance")["state"] == "3.0"
    assert flat.state("sensor.kitchen_motion_battery")["state"] == "9"
    flat.call("demo_home.set", {"device": "bedroom_window", "open": True})
    assert flat.state("binary_sensor.bedroom_window")["state"] == "on"
    flat.call("demo_home.set", {"device": "bathroom_air", "humidity": 91, "temperature": 25.5})
    assert flat.state("sensor.bathroom_air_humidity")["state"] == "91"
    flat.call("demo_home.set", {"device": "alex_phone", "home": False})
    flat.wait_state("person.alex", "not_home")
    flat.call("demo_home.set", {"device": "alex_phone", "home": True})
    flat.call("demo_home.unavailable", {"device": "kitchen_ceiling"})
    assert flat.state("light.kitchen_ceiling")["state"] == "unavailable"
    flat.call("demo_home.unavailable", {"device": "kitchen_ceiling", "unavailable": False})
    assert flat.state("light.kitchen_ceiling")["state"] == "off"
    with pytest.raises(urllib.error.HTTPError):
        flat.call("demo_home.set", {"device": "kitchen_motion", "open": True})


def test_covers_take_a_few_seconds(flat):
    flat.call("cover.set_cover_position", {"entity_id": "cover.living_blind", "position": 50})
    assert flat.state("cover.living_blind")["state"] == "closing"
    wait_for(lambda: flat.state("cover.living_blind")["attributes"]["current_position"] == 50, 8)
    assert flat.state("cover.living_blind")["state"] == "open"


def test_an_odd_blind_says_at_once_that_it_is_there(plain):
    blind = lambda: plain.state("cover.living_blind")  # noqa: E731
    plain.call("demo_home.set", {"device": "living_blind", "position": 30})
    assert blind()["attributes"]["current_position"] == 30
    plain.call("cover.close_cover", {"entity_id": "cover.living_blind"})
    assert (blind()["state"], blind()["attributes"]["current_position"]) == ("opening", 0)
    wait_for(lambda: blind()["state"] == "closed", 8)
    plain.call("switch.turn_on", {"entity_id": "switch.living_blind_lock"})
    assert plain.state("switch.living_blind_lock")["state"] == "on"


def test_climate_vacuum_television_and_button(plain):
    wish = {"entity_id": "climate.living_climate", "temperature": 19, "hvac_mode": "cool"}
    plain.call("climate.set_temperature", wish)
    climate = plain.state("climate.living_climate")
    assert (climate["state"], climate["attributes"]["hvac_action"]) == ("cool", "cooling")
    plain.call("vacuum.start", {"entity_id": "vacuum.vacuum"})
    assert plain.state("vacuum.vacuum")["state"] == "cleaning"
    plain.call("vacuum.return_to_base", {"entity_id": "vacuum.vacuum"})
    plain.wait_state("vacuum.vacuum", "docked")
    plain.call("media_player.turn_on", {"entity_id": "media_player.living_tv"})
    plain.call("media_player.media_play", {"entity_id": "media_player.living_tv"})
    assert plain.state("media_player.living_tv")["state"] == "playing"
    plain.call("demo_home.set", {"device": "wall_button", "press": "long_press"})
    assert plain.state("event.wall_button")["attributes"]["event_type"] == "long_press"


def test_without_the_bridge_demo_home_has_rooms_zones_and_scenes(plain):
    plain.call("light.turn_off", {"entity_id": "light.zone_open_space"})
    plain.wait_state("light.pendant_1", "off")
    plain.call("scene.turn_on", {"entity_id": "scene.dinner"})
    plain.wait_state("light.pendant_1", "on")
    assert not any(e["platform"] == "hue" for e in plain.registry("entity"))


# ---------------------------------------------------------------- the simulated Hue bridge


def test_hue_entities(house):
    entities = [e for e in house.registry("entity") if e["platform"] == "hue"]
    lamps = [d for d in house.devices(via_hue=True) if d["kind"] in ("light", "plug")]
    segments = sum(d["points"] for d in lamps if d.get("can") == "gradient")
    groups = house.home["groups"]
    by_domain = {domain: {e["entity_id"] for e in entities if e["entity_id"].startswith(domain + ".")}
                 for domain in ("light", "scene", "select", "event")}  # fmt: skip
    assert len(by_domain["light"]) == len(lamps) + len(groups) + segments
    assert by_domain["light"] >= {f"light.sofa_strip_segment_{n}" for n in range(1, 6)}
    assert by_domain["light"] >= {f"light.tv_strip_segment_{n}" for n in range(1, 6)}
    assert by_domain["scene"] == {f"scene.{s['id']}" for s in house.home["scenes"]}
    assert by_domain["select"] == {f"select.{g['id']}_scene" for g in groups}
    assert by_domain["event"] == {"event.wall_button"}
    areas = {e["entity_id"]: e["area_id"] for e in entities}
    assert areas["light.sofa_strip_segment_1"] is None  # inherited from the lamp


def test_switching_a_hue_lamp_reaches_the_bridge(house):
    before = len(house.timeline())
    house.call("light.turn_on", {"entity_id": "light.reading_lamp", "brightness_pct": 80,
                                 "color_temp_kelvin": 4000, "transition": 2})  # fmt: skip
    change = wait_for(lambda: [c for c in house.timeline()[before:] if c["lamp"] == "reading_lamp"])[0]
    assert (change["source"], change["duration"]) == ("light", 2000)
    wait_for(lambda: house.state("light.reading_lamp")["attributes"].get("color_temp_kelvin") == 4000)
    house.call("light.turn_off", {"entity_id": "light.reading_lamp"})
    house.wait_state("light.reading_lamp", "off")


@pytest.mark.parametrize("group_id", ["hue_dining", "zone_sofa"])
def test_hue_rooms_and_zones_switch_their_lamps(house, group_id):
    members = next(g for g in house.home["groups"] if g["id"] == group_id)["members"]
    house.call("light.turn_off", {"entity_id": f"light.{group_id}"})
    for member in members:
        house.wait_state(f"light.{member}", "off")
    before = len(house.timeline())
    house.call("light.turn_on", {"entity_id": f"light.{group_id}", "brightness_pct": 50})
    for member in members:
        house.wait_state(f"light.{member}", "on")
    changes = house.timeline()[before:]
    assert {c["lamp"] for c in changes} == set(members)
    assert {c["source"] for c in changes} == {"grouped_light"}


def test_a_segment_of_a_gradient_lamp(house):
    house.call("light.turn_on", {"entity_id": "light.tv_strip_segment_2", "xy_color": [0.6, 0.35]})

    def colour_of(number: int):
        return house.state(f"light.tv_strip_segment_{number}")["attributes"].get("xy_color")

    wait_for(lambda: colour_of(2) == pytest.approx([0.6, 0.35], abs=0.01))
    assert colour_of(1) != pytest.approx([0.6, 0.35], abs=0.01)


def test_a_hue_scene(house):
    house.call("light.turn_off", {"entity_id": "light.hue_living"})
    house.wait_state("light.arc_lamp", "off")
    before = len(house.timeline())
    house.call("scene.turn_on", {"entity_id": "scene.cosy"})
    lamp = house.wait_state("light.arc_lamp", "on")
    wait_for(lambda: house.state("light.arc_lamp")["attributes"]["brightness"] == pytest.approx(89, abs=2))
    assert lamp["state"] == "on"
    assert house.state("light.tv_strip")["state"] == "off"
    assert "scene" in {c["source"] for c in house.timeline()[before:]}


def test_still_nothing_but_loopback_after_all_of_this(house, plain):
    assert house.blocked() == []
    assert plain.blocked() == []


# ---------------------------------------------------------------- run.py itself


def test_reset_only_deletes_instance_folders(tmp_path):
    spec = importlib.util.spec_from_file_location("demo_run", RUN)
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    outside = tmp_path / "keep"
    outside.mkdir()
    with pytest.raises(SystemExit):
        run.reset_folder(outside)
    HOMES.mkdir(parents=True, exist_ok=True)
    link = HOMES / "link-out-test"
    link.unlink(missing_ok=True)
    link.symlink_to(outside, target_is_directory=True)
    try:
        with pytest.raises(SystemExit):
            run.reset_folder(link)
    finally:
        link.unlink()
    assert outside.is_dir()
