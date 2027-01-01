"""The inventory of the two invented homes, read from a real test Home Assistant.

    .local/venv-ha/bin/python -m pytest tests/dev/test_real_inventory.py

The house (German, with the simulated Hue bridge) and the flat (English) are started by
dev/run.py, TARS is set up in both and asked over `tars/get`. Their folders end in
"-inventory". What is expected comes from the home files, the same way
frontend/preview/homes.ts reads them.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

import pytest

aiohttp = pytest.importorskip("aiohttp")
yaml = pytest.importorskip("yaml")

from test_demo_home import HOMES, REPO, RUN, Instance, free_port, wait_for

# entity domain of the main entity per kind
DOMAINS = {
    "light": "light", "plug": "switch", "cover": "cover", "motion": "binary_sensor", "presence": "binary_sensor",
    "contact": "binary_sensor", "air": "sensor", "climate": "climate", "vacuum": "vacuum", "media": "media_player",
    "button": "event", "camera": "camera",
}  # fmt: skip


class TarsInstance(Instance):
    """A running dev/run.py with TARS set up."""

    def __init__(self, home: str, lang: str, output: Path) -> None:
        self.lang = lang
        self.home = yaml.safe_load((REPO / "dev" / "homes" / f"{home}.yaml").read_text(encoding="utf-8"))
        self.folder = HOMES / f"{home}-{lang}-inventory"
        self.port = free_port()
        self.bridge_port = free_port() if home == "house" else None
        command = [sys.executable, str(RUN), home, "--lang", lang, "--port", str(self.port),
                   "--instance", "inventory", "--reset"]  # fmt: skip
        if self.bridge_port:
            command += ["--bridge-port", str(self.bridge_port)]
        self.output = output
        with output.open("w") as handle:
            self.process = subprocess.Popen(command, cwd=REPO, stdout=handle, stderr=subprocess.STDOUT)

    def set_up_tars(self) -> None:
        flow = self.request("/api/config/config_entries/flow", {"handler": "tars", "show_advanced_options": False})
        result = self.request(f"/api/config/config_entries/flow/{flow['flow_id']}", {})
        assert result["type"] == "create_entry", result
        wait_for(lambda: "switch.tars_holiday" in self.states() or "sensor.tars_status" in self.states())

    def inventory(self) -> dict:
        answer = self.websocket("tars/get")[0]
        assert answer["success"], answer
        return answer["result"]["inventory"]

    def update_entity(self, entity_id: str, **changes) -> None:
        async def run() -> None:
            url = self.login["url"].replace("http", "ws") + "/api/websocket"
            async with aiohttp.ClientSession() as session, session.ws_connect(url) as ws:
                await ws.receive_json()
                await ws.send_json({"type": "auth", "access_token": self.login["token"]})
                assert (await ws.receive_json())["type"] == "auth_ok"
                command = {"id": 1, "type": "config/entity_registry/update", "entity_id": entity_id}
                await ws.send_json(command | changes)
                assert (await ws.receive_json())["success"]

        asyncio.run(run())


@pytest.fixture(scope="module")
def instances(tmp_path_factory):
    output = tmp_path_factory.mktemp("inventory")
    started: dict[str, TarsInstance] = {}
    try:
        started["house"] = TarsInstance("house", "de", output / "house.out")
        started["flat"] = TarsInstance("flat", "en", output / "flat.out")
        for instance in started.values():
            instance.wait_until_ready()
            instance.set_up_tars()
        yield started
    finally:
        for instance in started.values():
            instance.stop()


@pytest.fixture(params=["house", "flat"])
def home(request, instances) -> TarsInstance:
    return instances[request.param]


def object_id(device: dict) -> str:
    """The invented ID of a device: the object ID of its main entity."""
    name = device["entities"]["main"].partition(".")[2]
    return name.removesuffix("_temperature") if device["kind"] == "air" else name


def devices_by_key(inventory: dict) -> dict[str, dict]:
    result = {object_id(device): device for device in inventory["devices"]}
    assert len(result) == len(inventory["devices"]), "one device twice"
    return result


def test_the_same_devices_as_the_preview(home):
    text = home.text
    found = {
        key: (d["name"], d["kind"], d.get("area"), d.get("can"), d.get("hue", False), d.get("power", False))
        for key, d in devices_by_key(home.inventory()).items()
    }
    assert found == {
        d["id"]: (text(d["name"]), d["kind"], d.get("area"), d.get("can"), d.get("via") == "hue", d.get("power", False))
        for d in home.home["devices"]
    }


def test_every_main_entity_fits_its_kind(home):
    states = home.states()
    for device in home.inventory()["devices"]:
        # Hue shows its sockets as lights
        domain = "light" if device["kind"] == "plug" and device.get("hue") else DOMAINS[device["kind"]]
        assert device["entities"]["main"].startswith(domain + "."), device
        assert set(device["entities"].values()) <= states.keys()


def test_what_else_a_device_measures(home):
    found = devices_by_key(home.inventory())
    for wanted in home.home["devices"]:
        key, kind = wanted["id"], wanted["kind"]
        extra = {role: entity_id for role, entity_id in found[key]["entities"].items() if role != "main"}
        expected: dict[str, str] = {}
        if kind in ("motion", "presence"):
            expected["lux"] = f"sensor.{key}_illuminance"
        if kind == "presence":
            expected["occupancy"] = f"binary_sensor.{key}"
        # a Hue button brings its battery from the bridge
        if kind in ("motion", "contact", "air", "vacuum", "button"):
            expected["battery"] = f"sensor.{key}_battery"
        if kind == "air":
            expected |= {"temperature": f"sensor.{key}_temperature", "humidity": f"sensor.{key}_humidity"}
        if wanted.get("power"):
            expected["power"] = f"sensor.{key}_power"
        if wanted.get("odd"):
            expected["lock"] = f"switch.{key}_lock"
        assert extra == expected, key


def test_floors_areas_and_name(home):
    inventory, text = home.inventory(), home.text
    assert inventory["name"] == text(home.home["name"])
    floors = home.home.get("floors", [])
    assert inventory["floors"] == [{"id": f["id"], "name": text(f["name"]), "level": f["level"]} for f in floors]
    assert inventory["areas"] == [
        {"id": a["id"], "name": text(a["name"]), "icon": a["icon"]} | ({"floor": a["floor"]} if "floor" in a else {})
        for a in home.home["areas"]
    ]


def test_groups_with_their_members(home):
    inventory = home.inventory()
    keys = {device["id"]: object_id(device) for device in inventory["devices"]}
    registry = {entry["id"]: entry["entity_id"] for entry in home.registry("entity")}
    found = {
        registry[g["id"]].partition(".")[2]: (
            g["name"],
            g["source"],
            g.get("area"),
            sorted(keys[member] for member in g["members"]),
        )
        for g in inventory["groups"]
    }
    assert found == {
        g["id"]: (home.text(g["name"]), g["source"], g.get("area"), sorted(g["members"])) for g in home.home["groups"]
    }


def test_people_without_a_companion_app_have_no_phone(home):
    people = home.inventory()["people"]
    registry = {entry["id"]: entry["entity_id"] for entry in home.registry("entity")}
    assert [(registry[p["id"]], p["name"]) for p in people] == sorted(
        ((f"person.{p['id']}", p["name"]) for p in home.home["persons"]), key=lambda pair: pair[1]
    )
    # homes.ts says ios or android, the test instance has no companion app
    assert all("phone" not in person for person in people)


def test_the_rest(home):
    inventory = home.inventory()
    found = {each["entity_id"]: (each["verdict"], each.get("match")) for each in inventory["found"]}
    # the flat has an automation of its own, as most homes do
    assert found == ({"automation.hallway_light": ("clash", {"by": "motion"})} if home.lang == "en" else {})
    assert inventory["hue"] is bool(home.home.get("hue_bridge"))
    # the test instance only has a local address and no proxy
    assert inventory["outside"] == {"https": False, "proxy": False}


def test_ids_are_registry_ids(home):
    registry = {entry["entity_id"]: entry["id"] for entry in home.registry("entity")}
    inventory = home.inventory()
    for device in inventory["devices"]:
        assert device["id"] == registry[device["entities"]["main"]]


def test_devices_follow_the_order_of_the_rooms(home):
    inventory = home.inventory()
    rooms = [area["id"] for area in home.home["areas"]]
    keys = [(rooms.index(d["area"]) if "area" in d else len(rooms), d["name"].casefold()) for d in inventory["devices"]]
    assert keys == sorted(keys)
    assert inventory == home.inventory()


def test_a_rename_keeps_the_id(instances):
    flat = instances["flat"]
    before = devices_by_key(flat.inventory())["kitchen_counter"]
    flat.update_entity("light.kitchen_counter", new_entity_id="light.worktop")
    try:
        after = devices_by_key(flat.inventory())["worktop"]
        assert after == before | {"entities": {"main": "light.worktop"}}
    finally:
        flat.update_entity("light.worktop", new_entity_id="light.kitchen_counter")


def test_unavailable_devices_stay(instances):
    flat = instances["flat"]
    before = devices_by_key(flat.inventory())
    for key in ("living_floor_lamp", "living_tv_plug", "kitchen_motion", "living_air"):
        flat.call("demo_home.unavailable", {"device": key})
    try:
        assert flat.state("light.living_floor_lamp")["state"] == "unavailable"
        assert devices_by_key(flat.inventory()) == before
    finally:
        for key in ("living_floor_lamp", "living_tv_plug", "kitchen_motion", "living_air"):
            flat.call("demo_home.unavailable", {"device": key, "unavailable": False})


def test_hidden_entities_leave(instances):
    house = instances["house"]
    house.update_entity("light.reading_lamp", hidden_by="user")
    try:
        inventory = house.inventory()
        assert "reading_lamp" not in devices_by_key(inventory)
        assert len(inventory["devices"]) == len(house.home["devices"]) - 1
    finally:
        house.update_entity("light.reading_lamp", hidden_by=None)


def test_nothing_in_the_log_and_nothing_off_the_computer(home):
    home.inventory()
    log = (home.folder / "home-assistant.log").read_text()
    assert "inventory.py" not in log
    assert " ERROR " not in log
    assert home.blocked() == []
