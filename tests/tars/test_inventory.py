"""What TARS reads from Home Assistant, rule by rule, with hand-made registries."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any

import pytest
from homeassistant.components.http.config import async_get_and_load_store
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.setup import async_setup_component
from pace import SLOWER

from custom_components.tars import inventory
from custom_components.tars.inventory import async_inventory


class Home:
    """Builds registries and states the way integrations leave them behind."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.entities = er.async_get(hass)
        self.devices = dr.async_get(hass)
        self._entries: dict[str, ConfigEntry] = {}
        self._number = 0

    def config_entry(
        self,
        domain: str,
        *,
        data: dict | None = None,
        options: dict | None = None,
        state: ConfigEntryState = ConfigEntryState.LOADED,
    ) -> ConfigEntry:
        entry = ConfigEntry(
            data=data or {},
            discovery_keys=MappingProxyType({}),
            domain=domain,
            minor_version=1,
            options=options or {},
            source=SOURCE_USER,
            subentries_data=None,
            title=domain,
            unique_id=None,
            version=1,
        )
        entry._async_set_state(self.hass, state, None)
        self.hass.config_entries._entries[entry.entry_id] = entry  # no setup, only the record
        return entry

    def area(self, name: str, floor: str | None = None, icon: str | None = None) -> str:
        return ar.async_get(self.hass).async_create(name, floor_id=floor, icon=icon).id

    def floor(self, name: str, level: int | None = None) -> str:
        return fr.async_get(self.hass).async_create(name, level=level).floor_id

    def device(
        self,
        name: str,
        *,
        area: str | None = None,
        domain: str = "demo",
        service: bool = False,
        **info: Any,
    ) -> dr.DeviceEntry:
        if domain not in self._entries:
            self._entries[domain] = self.config_entry(domain)
        self._number += 1
        device = self.devices.async_get_or_create(
            config_entry_id=self._entries[domain].entry_id,
            identifiers={(domain, f"{name}-{self._number}")},
            name=name,
            entry_type=dr.DeviceEntryType.SERVICE if service else None,
            **info,
        )
        if area:
            device = self.devices.async_update_device(device.id, area_id=area)
        return device

    def entity(
        self,
        wanted_id: str,
        device: dr.DeviceEntry | None = None,
        *,
        platform: str = "demo",
        unique_id: str | None = None,
        device_class: str | None = None,
        name: str | None = None,
        has_entity_name: bool = True,
        category: str | None = None,
        hidden: bool = False,
        disabled: bool = False,
        area: str | None = None,
        capabilities: dict | None = None,
        config_entry: ConfigEntry | None = None,
        translation_key: str | None = None,
        state: str | None = "off",
        **attributes: Any,
    ) -> er.RegistryEntry:
        domain, object_id = wanted_id.split(".")
        entry = self.entities.async_get_or_create(
            domain,
            platform,
            unique_id or object_id,
            suggested_object_id=object_id,
            device_id=device.id if device else None,
            original_device_class=device_class,
            original_name=name,
            has_entity_name=has_entity_name,
            entity_category=EntityCategory(category) if category else None,
            hidden_by=er.RegistryEntryHider.USER if hidden else None,
            disabled_by=er.RegistryEntryDisabler.USER if disabled else None,
            capabilities=capabilities,
            config_entry=config_entry,
            translation_key=translation_key,
        )
        if area:
            entry = self.entities.async_update_entity(entry.entity_id, area_id=area)
        if state is not None and not disabled:
            values = {"friendly_name": er.async_get_legacy_friendly_name(self.hass, entry) or object_id}
            if device_class:
                values["device_class"] = device_class
            self.hass.states.async_set(entry.entity_id, state, values | attributes)
        return entry

    def light(self, object_id: str, device=None, *, modes=("brightness",), **more: Any) -> er.RegistryEntry:
        return self.entity(f"light.{object_id}", device, supported_color_modes=list(modes), **more)

    def read(self) -> dict[str, Any]:
        return async_inventory(self.hass)


@pytest.fixture
def home(hass: HomeAssistant) -> Home:
    return Home(hass)


def by_main(result: dict) -> dict[str, dict]:
    return {device["entities"]["main"]: device for device in result["devices"]}


def kinds(result: dict) -> dict[str, str]:
    return {entity_id: device["kind"] for entity_id, device in by_main(result).items()}


def groups(result: dict) -> dict[str, dict]:
    return {group["name"]: group for group in result["groups"]}


# ---------------------------------------------------------------- the frame


def test_an_empty_home(hass):
    hass.config.location_name = "Somewhere"
    assert async_inventory(hass) == {
        "name": "Somewhere",
        "floors": [],
        "areas": [],
        "devices": [],
        "groups": [],
        "people": [],
        "found": [],
        "learned": [],
        "hue": False,
        "outside": {"https": False, "proxy": False},
    }


def test_floors_and_areas(home):
    upper, cellar, plain = home.floor("Upper", 1), home.floor("Cellar", -1), home.floor("Anywhere")
    attic = home.area("Attic", upper, "mdi:bed")
    wine = home.area("Wine", cellar)
    loose = home.area("Loose")
    result = home.read()
    assert result["floors"] == [
        {"id": upper, "name": "Upper", "level": 1},
        {"id": cellar, "name": "Cellar", "level": -1},
        {"id": plain, "name": "Anywhere", "level": 0},
    ]
    assert result["areas"] == [
        {"id": attic, "name": "Attic", "icon": "mdi:bed", "floor": upper},
        {"id": wine, "name": "Wine", "icon": "mdi:home-outline", "floor": cellar},
        {"id": loose, "name": "Loose", "icon": "mdi:home-outline"},
    ]


def test_rooms_and_floors_keep_the_order_people_gave_them(home):
    ground, upper = home.floor("Ground", 0), home.floor("Upper", 1)
    hall, bath, den = home.area("Hall", ground), home.area("Bath", upper), home.area("Den", ground)
    for key, area in (("z", hall), ("a", hall), ("m", bath), ("k", den), ("b", None)):
        home.light(key, home.device(key, area=area))
    home.light("group_z", platform="group", entity_id=["light.z"], area=hall)
    home.light("group_m", platform="group", entity_id=["light.m"], area=bath)
    home.light("group_b", platform="group", entity_id=["light.b"])

    def order() -> tuple[list[str], list[str], list[str], list[str]]:
        result = home.read()
        return tuple([item["name"] for item in result[key]] for key in ("floors", "areas", "devices", "groups"))

    assert order() == (
        ["Ground", "Upper"],
        ["Hall", "Bath", "Den"],
        ["a", "z", "m", "k", "b"],
        ["group_z", "group_m", "group_b"],
    )
    ar.async_get(home.hass).async_reorder([den, bath, hall])
    fr.async_get(home.hass).async_reorder([upper, ground])
    assert order() == (
        ["Upper", "Ground"],
        ["Den", "Bath", "Hall"],
        ["k", "m", "a", "z", "b"],
        ["group_m", "group_z", "group_b"],
    )


def test_the_id_survives_a_rename(home):
    entry = home.light("old_name", home.device("Lamp"))
    before = home.read()["devices"][0]
    assert before["id"] == entry.id
    home.hass.states.async_remove("light.old_name")
    home.entities.async_update_entity("light.old_name", new_entity_id="light.new_name")
    after = home.read()["devices"][0]
    assert (after["id"], after["entities"]["main"]) == (entry.id, "light.new_name")


def test_without_registry_entry_the_entity_id_has_to_do(home):
    home.hass.states.async_set("light.yaml_lamp", "on", {"friendly_name": "Old lamp", "supported_color_modes": ["hs"]})
    home.hass.states.async_set("sensor.loose_temperature", "20", {"device_class": "temperature"})
    assert home.read()["devices"] == [
        {
            "id": "light.yaml_lamp",
            "name": "Old lamp",
            "kind": "light",
            "can": "color",
            "entities": {"main": "light.yaml_lamp"},
        }
    ]


def test_the_area_of_the_entity_counts_before_the_one_of_the_device(home):
    hall, study = home.area("Hall"), home.area("Study")
    device = home.device("Lamps", area=hall)
    home.light("stays", device, name="Stays")
    home.light("moved", device, name="Moved", area=study)
    home.light("nowhere", home.device("Nowhere"))
    found = by_main(home.read())
    assert (found["light.stays"]["area"], found["light.moved"]["area"]) == (hall, study)
    assert "area" not in found["light.nowhere"]


def test_names_are_those_home_assistant_shows(home):
    device = home.device("Kitchen")
    home.light("main", device)
    home.light("shelf", device, name="Shelf")
    renamed = home.device("Factory name")
    home.light("renamed", renamed)
    home.devices.async_update_device(renamed.id, name_by_user="Corner")
    home.hass.states.async_set("light.renamed", "off", {"friendly_name": "Corner"})
    found = by_main(home.read())
    assert [found[f"light.{key}"]["name"] for key in ("main", "shelf", "renamed")] == [
        "Kitchen",
        "Kitchen Shelf",
        "Corner",
    ]


# ---------------------------------------------------------------- lights


@pytest.mark.parametrize(
    ("modes", "can"),
    [
        (["onoff"], None),
        (["unknown"], None),
        (["brightness"], "dim"),
        (["color_temp"], "temp"),
        (["color_temp", "hs"], "color"),
        (["xy"], "color"),
        (["rgb"], "color"),
        (["rgbw"], "color"),
        (["rgbww"], "color"),
    ],
)
def test_what_a_lamp_can(home, modes, can):
    home.light("lamp", home.device("Lamp"), modes=modes)
    device = home.read()["devices"][0]
    assert device.get("can") == can
    assert ("can" in device) is (can is not None)


def test_a_lamp_that_is_unavailable_or_not_loaded_still_appears(home):
    xy, temp = {"supported_color_modes": ["xy"]}, {"supported_color_modes": ["color_temp"]}
    home.light("gone", home.device("Gone"), state="unavailable", modes=[], capabilities=xy)
    home.light("early", home.device("Early"), state=None, capabilities=temp)
    found = by_main(home.read())
    assert (found["light.gone"]["can"], found["light.early"]["can"]) == ("color", "temp")
    assert found["light.early"]["name"] == "Early"


@pytest.mark.parametrize(
    "why", [{"hidden": True}, {"disabled": True}, {"category": "config"}, {"category": "diagnostic"}]
)
def test_lights_that_are_not_lamps(home, why):
    home.light("kept", home.device("Kept"))
    home.light("left_out", home.device("Left out"), **why)
    assert list(by_main(home.read())) == ["light.kept"]


def test_hue_is_said_only_of_hue(home):
    home.light("bulb", home.device("Bulb", domain="hue"), platform="hue")
    home.light("other", home.device("Other"))
    found = by_main(home.read())
    assert found["light.bulb"]["hue"] is True
    assert "hue" not in found["light.other"]


@pytest.mark.parametrize("bridge_online", [True, False])
@pytest.mark.parametrize("segments", ["hidden", "shown", "disabled"])
def test_a_hue_gradient_lamp_counts_once(home, segments, bridge_online):
    device = home.device("Strip", domain="hue")
    ids = ["light.strip_segment_1", "light.strip_segment_2"]
    listed = {"group_entities": ids} if bridge_online else {}
    home.light("strip", device, platform="hue", unique_id="abc", modes=["color_temp", "xy"], **listed)
    for number, entity_id in enumerate(ids, 1):
        home.entity(
            entity_id,
            device,
            platform="hue",
            unique_id=f"abc_segment_{number}",
            name=f"Segment {number}",
            translation_key="gradient_segment",
            hidden=segments == "hidden",
            disabled=segments == "disabled",
            supported_color_modes=["xy"],
        )
    result = home.read()
    assert [(d["entities"]["main"], d["can"]) for d in result["devices"]] == [("light.strip", "gradient")]
    assert result["groups"] == []


def test_segments_of_other_strips_are_recognised_by_the_lamp_that_lists_them(home):
    device = home.device("Strip", domain="wled")
    home.light("strip", device, platform="wled", group_entities=["light.strip_a", "light.strip_b"])
    home.light("strip_a", device, platform="wled", name="Segment 1", modes=["rgb"])
    home.light("strip_b", device, platform="wled", name="Segment 2", modes=["rgb"])
    result = home.read()
    assert [(d["entities"]["main"], d["can"]) for d in result["devices"]] == [("light.strip", "gradient")]
    assert result["groups"] == []


def test_segments_without_colour_are_no_gradient(home):
    device = home.device("White strip")
    home.light("strip", device, group_entities=["light.strip_a"])
    home.light("strip_a", device, name="Segment 1")
    assert [d["can"] for d in home.read()["devices"]] == ["dim"]


def test_two_lamps_on_one_device_are_two_lamps(home):
    device = home.device("Ceiling")
    home.light("ceiling", device)
    home.light("ambient", device, name="Ambient", modes=["hs"])
    assert kinds(home.read()) == {"light.ceiling": "light", "light.ambient": "light"}


def test_a_group_of_another_integration_is_not_a_lamp(home):
    home.light("one", home.device("One", domain="zha"), platform="zha")
    home.light("both", home.device("Both", domain="zha"), platform="zha", group_entities=["light.one"])
    home.light("old", platform="deconz", is_deconz_group=True)
    result = home.read()
    assert list(by_main(result)) == ["light.one"]
    assert list(groups(result)) == ["Both"]
    assert groups(result)["Both"]["source"] == "light_group"


def test_switch_as_x_turns_a_switch_into_a_lamp(home):
    area = home.area("Hall")
    device = home.device("Relay", area=area)
    switch = home.entity("switch.relay", device, device_class="outlet", hidden=True)
    home.entity("sensor.relay_power", device, device_class="power", name="Power")
    helper = home.config_entry("switch_as_x", options={"entity_id": switch.id, "target_domain": "light"})
    home.light("relay", device, platform="switch_as_x", modes=["onoff"], config_entry=helper)
    result = home.read()
    assert [(d["entities"]["main"], d["kind"]) for d in result["devices"]] == [("light.relay", "light")]
    assert result["devices"][0]["entities"]["power"] == "sensor.relay_power"
    assert result["devices"][0]["area"] == area
    # even when somebody shows the switch again, it is the same thing twice
    home.entities.async_update_entity("switch.relay", hidden_by=None)
    assert list(by_main(home.read())) == ["light.relay"]


# ---------------------------------------------------------------- plugs


def test_an_outlet_is_a_plug(home):
    home.entity("switch.coffee", home.device("Coffee"), device_class="outlet")
    found = home.read()["devices"][0]
    assert found["kind"] == "plug"
    assert "power" not in found


@pytest.mark.parametrize(
    ("model", "platform", "modes", "kind"),
    [
        ("Hue smart plug", "hue", ["onoff"], "plug"),
        ("On/Off plug", "hue", ["onoff"], "plug"),
        ("Smart outlet", "hue", ["onoff"], "plug"),
        ("On/Off light", "hue", ["onoff"], "light"),
        ("Hue plug-in lamp", "hue", ["brightness"], "light"),
        ("Hue smart plug", "other", ["onoff"], "light"),
        (None, "hue", ["onoff"], "light"),
    ],
)
def test_a_socket_of_hue_is_a_plug(home, model, platform, modes, kind):
    """Hue shows it as a light that is only on or off. What the maker calls it tells the two apart."""
    device = home.device("Printer", domain=platform, model=model)
    home.entity("light.printer", device, platform=platform, capabilities={"supported_color_modes": modes})
    found = home.read()["devices"][0]
    assert (found["kind"], found["entities"]["main"], "can" in found) == (kind, "light.printer", modes != ["onoff"])
    assert found.get("hue", False) is (platform == "hue")


@pytest.mark.parametrize(("measures", "power"), [("power", True), ("energy", False)])
def test_a_switch_with_a_meter_is_a_plug(home, measures, power):
    device = home.device("Desk")
    home.entity("switch.desk", device, name="Charging")
    home.entity("sensor.desk_meter", device, device_class=measures, name="Meter")
    found = home.read()["devices"][0]
    assert (found["kind"], found.get("power", False)) == ("plug", power)
    assert ("power" in found["entities"]) is power


@pytest.mark.parametrize(
    ("name", "relay"),
    [
        (None, True),
        ("Relay", True),
        ("Relay 2", True),
        ("Switch 1", True),
        ("L1", True),
        ("Left", True),
        ("Schalter 2", True),
        ("Child lock", False),
        ("LED indicator", False),
        ("Do not disturb", False),
        ("Guest Wi-Fi", False),
    ],
)
def test_the_relay_of_a_device_is_a_plug_its_settings_are_not(home, name, relay):
    home.entity("switch.thing", home.device("Thing"), name=name)
    assert kinds(home.read()) == ({"switch.thing": "plug"} if relay else {})


def test_old_style_names_that_start_with_the_device_name(home):
    device = home.device("Boiler")
    home.entity("switch.main", device, name="Boiler", has_entity_name=False)
    home.entity("switch.lock", device, name="Boiler Child lock", has_entity_name=False)
    home.entity("switch.loose", home.device("Box"), name="Something", has_entity_name=False)
    assert list(by_main(home.read())) == ["switch.main"]


def test_switches_that_are_software(home):
    home.entity("switch.hue_automation", home.device("Bridge", domain="hue"), platform="hue", category="config")
    home.entity("switch.adaptive", home.device("Adaptive", service=True))
    cloud = home.device("Cloud", service=True)
    home.entity("switch.cloud_meter", cloud)
    home.entity("sensor.cloud_energy", cloud, device_class="energy", name="Energy")
    home.entity("switch.helper")
    home.hass.states.async_set("switch.template", "on", {"friendly_name": "Template"})
    home.entity("switch.group", platform="group", device_class="outlet", entity_id=["switch.helper"])
    assert home.read()["devices"] == []


def test_a_setting_without_category_on_a_metered_plug(home):
    device = home.device("Washer plug")
    home.entity("switch.washer", device)
    home.entity("switch.washer_lock", device, name="Child lock")
    home.entity("sensor.washer_power", device, device_class="power", name="Power")
    assert list(by_main(home.read())) == ["switch.washer"]


def test_a_setting_next_to_a_relay_that_became_a_lamp(home):
    device = home.device("Relay")
    switch = home.entity("switch.relay", device, hidden=True)
    home.entity("switch.relay_lock", device, name="Child lock")
    home.entity("sensor.relay_power", device, device_class="power", name="Power")
    helper = home.config_entry("switch_as_x", options={"entity_id": switch.id, "target_domain": "light"})
    home.light("relay", device, platform="switch_as_x", modes=["onoff"], config_entry=helper)
    assert kinds(home.read()) == {"light.relay": "light"}


@pytest.mark.parametrize("side", ["lock.child_lock", "light.indicator"])
def test_a_side_matter_does_not_change_what_a_device_is(home, side):
    device = climate_sensor(home, "plug")
    home.entity(side, device, category="config", name="Side")
    assert kinds(home.read()) == {"sensor.plug_temperature": "air"}
    home.entity("switch.plug", device)
    assert kinds(home.read())["switch.plug"] == "plug"


@pytest.mark.parametrize("other", ["climate.x", "vacuum.x", "media_player.x", "cover.x", "lock.x", "camera.x", "fan.x"])
def test_the_switches_of_an_appliance_are_settings(home, other):
    device = home.device("Appliance")
    home.entity(other, device, name="Thing")
    home.entity("switch.eco", device)
    home.entity("sensor.power", device, device_class="power", name="Power")
    assert "switch.eco" not in by_main(home.read())


def test_an_outlet_stays_one_even_on_an_appliance(home):
    device = home.device("Screen")
    home.entity("media_player.screen", device)
    home.entity("switch.socket", device, device_class="outlet", name="Socket")
    assert kinds(home.read()) == {"media_player.screen": "media", "switch.socket": "plug"}


def test_each_channel_gets_its_own_power_sensor(home):
    device = home.device("Strip")
    for number in (1, 2):
        home.entity(f"switch.strip_{number}", device, name=f"Relay {number}")
        home.entity(f"sensor.strip_{number}_power", device, device_class="power", name=f"Relay {number} Power")
    found = by_main(home.read())
    for number in (1, 2):
        device_found = found[f"switch.strip_{number}"]
        assert device_found["entities"]["power"] == f"sensor.strip_{number}_power"
        assert device_found["power"] is True


# ---------------------------------------------------------------- covers, climate, vacuum, media


@pytest.mark.parametrize(
    ("key", "name"),
    [("child_lock", "Child lock"), (None, "Kindersicherung"), ("button_lock", "Tasten"), (None, "Tastensperre")],
)
def test_the_lock_of_a_blind(home, key, name):
    device = home.device("Blind")
    home.entity("cover.blind", device, device_class="shutter", state="open")
    home.entity("switch.lock", device, name=name, state="off", translation_key=key, category="config")
    home.entity("switch.other", device, name="Calibration", state="off")
    [blind] = home.read()["devices"]
    assert blind["entities"] == {"main": "cover.blind", "lock": "switch.lock"}


def test_only_a_blind_has_a_lock(home):
    device = home.device("Plug")
    home.entity("switch.plug", device, device_class="outlet", state="on")
    home.entity("switch.lock", device, name="Child lock", translation_key="child_lock", state="off")
    assert all("lock" not in found["entities"] for found in home.read()["devices"])


@pytest.mark.parametrize(
    ("device_class", "counts"),
    [
        (None, True),
        ("blind", True),
        ("shutter", True),
        ("curtain", True),
        ("shade", True),
        ("awning", True),
        ("window", True),
        ("garage", False),
        ("gate", False),
        ("door", False),
        ("damper", False),
    ],
)
def test_covers(home, device_class, counts):
    home.entity("cover.one", home.device("One"), device_class=device_class, state="closed")
    assert kinds(home.read()) == ({"cover.one": "cover"} if counts else {})


def test_one_device_per_climate_vacuum_and_media_player(home):
    device = home.device("Living")
    home.entity("climate.radiator", device)
    home.entity("climate.floor", device, name="Floor")
    home.entity("vacuum.robot", home.device("Robot"), state="docked")
    home.entity("media_player.tv", home.device("TV"))
    home.entity("media_player.hidden", home.device("Old TV"), hidden=True)
    home.entity("media_player.all", platform="group", entity_id=["media_player.tv"])
    home.hass.states.async_set("cover.all", "open", {"entity_id": ["cover.a"]})
    assert kinds(home.read()) == {
        "climate.radiator": "climate",
        "climate.floor": "climate",
        "vacuum.robot": "vacuum",
        "media_player.tv": "media",
    }


def test_a_thermostat_that_names_its_heater_is_no_group(home):
    home.entity("climate.floor", home.device("Floor"), entity_id=["switch.heater"])
    assert kinds(home.read()) == {"climate.floor": "climate"}


# ---------------------------------------------------------------- sensors


@pytest.mark.parametrize(
    ("device_class", "kind"),
    [
        ("motion", "motion"),
        ("occupancy", "presence"),
        ("presence", "presence"),
        ("door", "contact"),
        ("window", "contact"),
        ("opening", "contact"),
        ("garage_door", "contact"),
        ("smoke", None),
        ("moisture", None),
        ("connectivity", None),
        (None, None),
    ],
)
def test_binary_sensors(home, device_class, kind):
    home.entity("binary_sensor.one", home.device("One"), device_class=device_class)
    assert kinds(home.read()) == ({"binary_sensor.one": kind} if kind else {})


def test_motion_and_occupancy_of_one_device_are_one_presence_sensor(home):
    device = home.device("Radar")
    home.entity("binary_sensor.radar_motion", device, device_class="motion", name="Motion")
    home.entity("binary_sensor.radar_occupancy", device, device_class="occupancy", name="Occupancy")
    home.entity("binary_sensor.pir", home.device("PIR"), device_class="motion")
    result = home.read()
    assert kinds(result) == {"binary_sensor.radar_occupancy": "presence", "binary_sensor.pir": "motion"}
    radar = by_main(result)["binary_sensor.radar_occupancy"]
    assert (radar["name"], radar["entities"]["occupancy"]) == ("Radar", "binary_sensor.radar_occupancy")
    assert "occupancy" not in by_main(result)["binary_sensor.pir"]["entities"]


def test_the_room_summary_of_hue_is_not_a_second_sensor(home):
    room = home.device("Room", domain="hue", service=True)
    home.entity("binary_sensor.room", room, platform="hue", device_class="motion", name="Motion")
    home.entity("binary_sensor.aware", room, platform="hue", device_class="motion", has_entity_name=False, name="Aware")
    sensor = home.device("Sensor", domain="hue")
    home.entity("binary_sensor.real", sensor, platform="hue", device_class="motion", name="Motion")
    assert sorted(by_main(home.read())) == ["binary_sensor.aware", "binary_sensor.real"]


def test_the_visible_sensor_of_the_room_wins_a_role(home):
    device = home.device("Sensor")
    home.entity("binary_sensor.motion", device, device_class="motion")
    home.entity("sensor.a_hidden", device, device_class="illuminance", hidden=True, name="A")
    home.entity("sensor.b_shown", device, device_class="illuminance", name="B")
    assert home.read()["devices"][0]["entities"]["lux"] == "sensor.b_shown"


def test_two_contacts_on_one_device_keep_their_own_names(home):
    device = home.device("Inputs")
    home.entity("binary_sensor.front", device, device_class="door", name="Front")
    home.entity("binary_sensor.back", device, device_class="door", name="Back")
    assert [d["name"] for d in home.read()["devices"]] == ["Inputs Back", "Inputs Front"]


def test_a_sensor_is_named_after_its_device(home):
    device = home.device("Hall sensor")
    home.entity("binary_sensor.hall", device, device_class="motion", name="Motion")
    home.entity("sensor.hall_lux", device, device_class="illuminance", name="Illuminance")
    home.entity("sensor.hall_battery", device, device_class="battery", name="Battery", category="diagnostic")
    found = home.read()["devices"][0]
    assert found["name"] == "Hall sensor"
    assert found["entities"] == {
        "main": "binary_sensor.hall",
        "lux": "sensor.hall_lux",
        "battery": "sensor.hall_battery",
    }


def test_phones_are_not_devices(home):
    phone = home.device("Phone", domain="mobile_app")
    home.entity("binary_sensor.phone_presence", phone, platform="mobile_app", device_class="presence")
    home.entity("sensor.phone_temperature", phone, platform="mobile_app", device_class="temperature")
    home.entity("sensor.phone_humidity", phone, platform="mobile_app", device_class="humidity")
    home.entity("device_tracker.phone", phone, platform="mobile_app")
    home.hass.states.async_set("person.sam", "home", {"friendly_name": "Sam"})
    assert home.read()["devices"] == []


# ---------------------------------------------------------------- room climate


def climate_sensor(home: Home, key: str, **more: Any) -> dr.DeviceEntry:
    device = home.device(f"{key} climate", **more)
    home.entity(f"sensor.{key}_temperature", device, device_class="temperature", name="Temperature")
    home.entity(f"sensor.{key}_humidity", device, device_class="humidity", name="Humidity")
    return device


def test_temperature_and_humidity_are_one_air_sensor(home):
    device = climate_sensor(home, "bath")
    home.entity("sensor.bath_battery", device, device_class="battery", category="diagnostic")
    home.entity("sensor.bath_pressure", device, device_class="atmospheric_pressure")
    home.entity("sensor.lonely", home.device("Lonely"), device_class="temperature")
    found = home.read()["devices"]
    assert [(d["name"], d["kind"]) for d in found] == [("bath climate", "air")]
    assert found[0]["entities"] == {
        "main": "sensor.bath_temperature",
        "temperature": "sensor.bath_temperature",
        "humidity": "sensor.bath_humidity",
        "battery": "sensor.bath_battery",
    }


@pytest.mark.parametrize(
    ("entity_id", "info", "kind"),
    [
        ("light.thing", {}, "light"),
        ("switch.thing", {"device_class": "outlet"}, "plug"),
        ("binary_sensor.thing", {"device_class": "motion"}, "motion"),
        ("climate.thing", {}, "climate"),
        ("binary_sensor.thing", {"device_class": "window"}, "contact"),
    ],
)
def test_on_another_device_the_values_belong_to_that_device(home, entity_id, info, kind):
    device = climate_sensor(home, "thing")
    home.entity(entity_id, device, **info)
    result = home.read()
    assert kinds(result) == {entity_id: kind}
    entities = result["devices"][0]["entities"]
    assert (entities["temperature"], entities["humidity"]) == ("sensor.thing_temperature", "sensor.thing_humidity")


MACHINE = {
    "coil": "Indoor coil temperature",
    "pipe": "Discharge pipe temperature",
    "outside": "Outdoor temperature",
}


@pytest.mark.parametrize(
    ("entity_id", "more", "air"),
    [
        # an air conditioner that tells all it knows
        ("climate.thing", {"inside": "Indoor temperature"}, "inside"),
        ("climate.thing", {"own": "Temperature"}, "own"),
        # it knows the warmth of the room by itself, so none is better than that of a pipe
        ("climate.thing", {}, None),
        ("climate.thing", {"one": "Zone A", "two": "Zone B"}, None),
        ("switch.thing", {"own": "Temperature"}, "own"),
        ("switch.thing", {}, "coil"),
    ],
)
def test_the_warmth_of_a_pipe_is_not_that_of_the_room(home, entity_id, more, air):
    device = home.device("Thing")
    home.entity(entity_id, device)
    for key, name in (MACHINE | more).items():
        home.entity(f"sensor.{key}", device, device_class="temperature", name=name)
    found = next(d for d in home.read()["devices"] if d["entities"]["main"] == entity_id)
    assert found["entities"].get("temperature") == (f"sensor.{air}" if air else None)


def test_weather_and_system_values_are_not_a_room(home):
    climate_sensor(home, "forecast", service=True)
    station = climate_sensor(home, "station")
    home.entity("sensor.station_wind", station, device_class="wind_speed")
    garden = climate_sensor(home, "garden")
    home.entity("weather.garden", garden)
    server = home.device("Server")
    home.entity("sensor.cpu", server, device_class="temperature", category="diagnostic")
    home.entity("sensor.case", server, device_class="humidity", category="diagnostic")
    assert home.read()["devices"] == []


def test_the_warmth_of_electronics_is_not_the_room(home):
    device = home.device("Relay")
    home.entity("switch.relay", device)
    home.entity("sensor.chip", device, device_class="temperature", category="diagnostic", name="Chip")
    assert home.read()["devices"][0]["entities"] == {"main": "switch.relay"}


# ---------------------------------------------------------------- buttons


def test_one_button_per_device(home):
    remote = home.device("Remote")
    for number in (2, 1):
        home.entity(f"event.remote_{number}", remote, device_class="button", name=f"Button {number}", state="unknown")
    result = home.read()
    assert [(d["name"], d["kind"], d["entities"]["main"]) for d in result["devices"]] == [
        ("Remote", "button", "event.remote_1")
    ]


def test_events_that_are_not_buttons(home):
    home.entity("event.bell", home.device("Bell"), device_class="doorbell")
    door = home.device("Door station")
    home.entity("event.ring", door, device_class="doorbell", name="Ring")
    home.entity("event.call", door, device_class="button", name="Call")
    home.entity("event.movement", home.device("Camera"), device_class="motion")
    home.entity("event.update", home.device("Box"))
    assert home.read()["devices"] == []


# ---------------------------------------------------------------- groups


def test_groups_in_groups_and_circles(home):
    for key in ("a", "b"):
        home.light(key, home.device(key))
    home.light("off_limits", home.device("x"), hidden=True)
    home.light("inner", platform="group", entity_id=["light.b", "light.outer", "light.inner"])
    home.light("outer", platform="group", entity_id=["light.a", "light.inner", "light.off_limits", "light.ghost"])
    home.light("empty", platform="group", entity_id=["light.ghost", "light.off_limits"])
    home.light("off", platform="group", entity_id=["light.a"], disabled=True)
    result = home.read()
    found = groups(result)
    assert sorted(found) == ["inner", "outer"]
    ids = [by_main(result)[f"light.{key}"]["id"] for key in ("a", "b")]
    assert found["outer"]["members"] == ids
    assert found["inner"]["members"] == ids
    assert kinds(result) == {"light.a": "light", "light.b": "light"}


def test_lamps_that_only_a_group_hides(home):
    """A light group can hide its members. TARS still needs them: they are the lamps of the room."""
    for key in ("a", "b", "alone"):
        home.light(key, home.device(key))
        home.entities.async_update_entity(f"light.{key}", hidden_by=er.RegistryEntryHider.INTEGRATION)
    home.light("by_hand", home.device("c"), hidden=True)
    home.light("ceiling", platform="group", entity_id=["light.a", "light.b", "light.by_hand"])
    result = home.read()
    assert kinds(result) == {"light.a": "light", "light.b": "light"}
    assert len(groups(result)["ceiling"]["members"]) == 2


def test_a_group_without_registry_entry(home):
    home.light("a", home.device("a"))
    home.hass.states.async_set("light.all", "off", {"friendly_name": "All", "entity_id": ["light.a"]})
    result = home.read()
    assert list(by_main(result)) == ["light.a"]
    assert groups(result)["All"]["id"] == "light.all"


async def test_real_light_groups_keep_their_members_when_unavailable(home):
    hass = home.hass
    lamp = home.light("a", home.device("a"))
    config = {"platform": "group", "name": "Both", "unique_id": "both", "entities": ["light.a"]}
    unnamed = {"platform": "group", "name": "Loose", "entities": ["light.a"]}
    assert await async_setup_component(hass, "light", {"light": [config, unnamed]})
    await hass.async_block_till_done()
    hass.states.async_set("light.a", "unavailable", {"supported_color_modes": ["brightness"]})
    await hass.async_block_till_done()
    assert hass.states.get("light.both").state == "unavailable"
    result = home.read()
    assert [d["entities"]["main"] for d in result["devices"]] == ["light.a"]
    assert {name: group["members"] for name, group in groups(result).items()} == {
        "Both": [lamp.id],
        "Loose": [lamp.id],
    }


def hue_group(home: Home, key: str, members: list[str], *, model: str, area: str | None = None) -> None:
    device = home.device(key, domain="hue", service=True, model=model, area=area)
    home.light(
        key,
        device,
        platform="hue",
        translation_key="hue_grouped_light",
        is_hue_group=True,
        hue_type=model.lower(),
        entity_id=set(members),
    )


def test_hue_rooms_zones_and_light_groups(home):
    hall, study = home.area("Hall"), home.area("Study")
    for key, area in (("a", hall), ("b", hall), ("c", study)):
        home.light(key, home.device(key, domain="hue", area=area), platform="hue")
    hue_group(home, "room", ["light.a"], model="Room", area=study)
    hue_group(home, "unmapped", ["light.a", "light.b"], model="Room")
    hue_group(home, "mixed", ["light.a", "light.c"], model="Room")
    hue_group(home, "zone", ["light.a", "light.b"], model="Zone", area=hall)
    home.light("mine", platform="group", entity_id=["light.c"], area=study, icon="mdi:lamps")
    result = home.read()
    found = groups(result)
    assert {name: (group["source"], group.get("area")) for name, group in found.items()} == {
        "room": ("hue_room", study),
        "unmapped": ("hue_room", hall),
        "mixed": ("hue_room", None),
        "zone": ("hue_zone", None),
        "mine": ("light_group", study),
    }
    assert found["mine"]["icon"] == "mdi:lamps"
    assert "icon" not in found["room"]
    assert [d["entities"]["main"] for d in result["devices"]] == ["light.a", "light.b", "light.c"]
    assert [group["name"] for group in result["groups"]] == ["unmapped", "mine", "room", "mixed", "zone"]
    json.dumps(result)


# ---------------------------------------------------------------- people


def person(home: Home, name: str, trackers: list[str]) -> er.RegistryEntry:
    return home.entity(f"person.{name}", platform="person", name=name, state="home", device_trackers=trackers)


def tracker(home: Home, key: str, *, system: str | None = None, manufacturer: str | None = None) -> str:
    entry = home.config_entry("mobile_app", data={"os_name": system} if system else {})
    device = home.devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("mobile_app", key)}, name=key, manufacturer=manufacturer
    )
    home.entity(f"device_tracker.{key}", device, platform="mobile_app", config_entry=entry, state="home")
    return f"device_tracker.{key}"


def test_people_and_their_phones(home):
    ada = person(home, "Ada", [tracker(home, "ada", system="iOS", manufacturer="Apple")])
    person(home, "Bo", [tracker(home, "bo", system="Android")])
    # the companion app on a computer says nothing about a phone
    person(home, "Cy", [tracker(home, "cy_mac", system="macOS", manufacturer="Apple")])
    person(home, "Di", [tracker(home, "di_mac", system="macOS"), tracker(home, "di", manufacturer="Google")])
    person(home, "Ed", [tracker(home, "ed", manufacturer="Apple")])
    router = home.entity("device_tracker.router", platform="unifi", state="home")
    person(home, "Fay", [router.entity_id])
    person(home, "Gus", [])
    people = home.read()["people"]
    assert [(p["name"], p.get("phone")) for p in people] == [
        ("Ada", "ios"),
        ("Bo", "android"),
        ("Cy", None),
        ("Di", "android"),
        ("Ed", "ios"),
        ("Fay", None),
        ("Gus", None),
    ]
    assert people[0] == {"id": ada.id, "name": "Ada", "phone": "ios", "tracked": True}
    assert "phone" not in people[-1]


# ---------------------------------------------------------------- hue and the way outside


@pytest.mark.parametrize(("state", "hue"), [(ConfigEntryState.LOADED, True), (ConfigEntryState.SETUP_RETRY, False)])
def test_hue_needs_a_loaded_bridge(home, state, hue):
    home.config_entry("hue", state=state)
    home.config_entry("emulated_hue")
    assert home.read()["hue"] is hue


@pytest.mark.parametrize(
    ("url", "https"), [(None, False), ("http://home.invalid", False), ("https://home.invalid", True)]
)
def test_https_from_the_external_address(hass, url, https):
    hass.config.external_url = url
    hass.config.internal_url = "https://inside.invalid"
    result = async_inventory(hass)
    assert result["outside"]["https"] is https
    assert "invalid" not in json.dumps(result)


def test_https_from_the_cloud(hass, monkeypatch):
    asked: list[dict] = []
    monkeypatch.setattr(inventory, "get_url", lambda hass, **how: asked.append(how) or "https://cloud.invalid")
    result = async_inventory(hass)
    assert (result["outside"]["https"], asked) == (True, [{"require_cloud": True}])
    assert "invalid" not in json.dumps(result)


def http_config(**changes: Any) -> dict[str, Any]:
    return {
        "server_port": 8123,
        "ssl_profile": "intermediate_v6",
        "cors_allowed_origins": [],
        "login_attempts_threshold": -1,
        "ip_ban_enabled": False,
        "use_x_frame_options": True,
        "error": None,
        "error_message": None,
    } | changes


PROXY = {"use_x_forwarded_for": True, "trusted_proxies": ["192.0.2.10/32"]}


@pytest.mark.parametrize(
    ("stable", "pending", "on_trial", "proxy"),
    [
        (PROXY, None, False, True),
        ({"use_x_forwarded_for": True}, None, False, False),
        ({"trusted_proxies": ["192.0.2.10/32"]}, None, False, False),
        ({}, PROXY, False, False),  # saved but not running yet
        ({}, PROXY, True, True),
        (PROXY, {}, True, False),
    ],
)
async def test_the_proxy_settings_that_are_running(hass, tmp_path: Path, stable, pending, on_trial, proxy):
    content = {
        "version": 3,
        "minor_version": 2,
        "key": "http",
        "data": {
            "stable": http_config(**stable),
            "pending": None if pending is None else http_config(**pending),
            "yaml_migration_done": True,
        },
    }
    (tmp_path / ".storage").mkdir(exist_ok=True)
    (tmp_path / ".storage" / "http").write_text(json.dumps(content))
    store = await async_get_and_load_store(hass)
    if on_trial:
        await store.async_activate_config()
    result = async_inventory(hass)
    assert result["outside"]["proxy"] is proxy
    assert "192.0.2" not in json.dumps(result)


# ---------------------------------------------------------------- size


def test_five_thousand_entities_are_read_quickly(home):
    areas = [home.area(f"Room {number}", home.floor(f"Floor {number}", number)) for number in range(10)]
    for number in range(250):
        area = areas[number % 10]
        lamp = home.device(f"Lamp {number}", area=area)
        home.light(f"lamp_{number}", lamp, modes=["color_temp", "xy"])
        home.entity(f"update.lamp_{number}", lamp, name="Firmware", category="config")
        plug = home.device(f"Plug {number}", area=area)
        home.entity(f"switch.plug_{number}", plug, device_class="outlet")
        home.entity(f"sensor.plug_{number}_power", plug, device_class="power", name="Power")
        home.entity(f"switch.plug_{number}_lock", plug, name="Child lock", category="config")
        motion = home.device(f"Motion {number}", area=area)
        home.entity(f"binary_sensor.motion_{number}", motion, device_class="motion", name="Motion")
        home.entity(f"sensor.motion_{number}_lux", motion, device_class="illuminance", name="Illuminance")
        home.entity(f"sensor.motion_{number}_battery", motion, device_class="battery", name="Battery")
        climate_sensor(home, f"air_{number}", area=area)
        remote = home.device(f"Remote {number}")
        home.entity(f"event.remote_{number}", remote, device_class="button", name="Button")
        for extra in range(9):
            home.entity(f"sensor.extra_{number}_{extra}", remote, name=f"Value {extra}")
    for number in range(40):
        members = [f"light.lamp_{other}" for other in range(number, number + 30)]
        home.light(f"group_{number}", platform="group", entity_id=members)
    assert len(home.entities.entities) >= 5000

    def now() -> float:
        return time.clock_gettime(time.CLOCK_MONOTONIC)  # freezegun stops the other clocks

    times = []
    for _ in range(5):
        start = now()
        result = home.read()
        times.append(now() - start)
    assert (len(result["devices"]), len(result["groups"])) == (1250, 40)
    print(f"\n{len(home.entities.entities)} entities: {min(times) * 1000:.0f} ms, worst {max(times) * 1000:.0f} ms")
    assert 0 < min(times)
    assert max(times) < 0.2 * SLOWER


def test_an_unknown_home_assistant_costs_only_the_proxy(hass, monkeypatch):
    """The proxy setting has no official way to ask for it. If it moves, everything else still works."""
    monkeypatch.setitem(sys.modules, "homeassistant.components.http.config", None)
    assert async_inventory(hass)["outside"]["proxy"] is False


# ------------------------------------------------------------------ cameras


def cameras(found: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (device["name"], device["entities"]["main"], device["camera"])
        for device in found["devices"]
        if device["kind"] == "camera"
    ]


def test_one_camera_for_each_device_the_first_that_can_send_video(hass: HomeAssistant) -> None:
    home = Home(hass)
    hall = home.area("Hallway")
    door = home.device("Front door", area=hall)
    # by unique id: the first without a stream, then two with one, a disabled and a hidden one before them
    home.entity("camera.a_still", door, unique_id="1")
    home.entity("camera.b_stream", door, unique_id="3", supported_features=2)
    home.entity("camera.c_stream", door, unique_id="4", supported_features=2)
    home.entity("camera.d_disabled", door, unique_id="0", disabled=True)
    home.entity("camera.e_hidden", door, unique_id="2", hidden=True, supported_features=2)
    home.entity("binary_sensor.door_motion", door, device_class="motion")
    home.entity("sensor.door_lux", door, device_class="illuminance", name="Lux")
    home.entity("camera.f_photos", home.device("Shed"))
    found = home.read()
    assert cameras(found) == [
        ("Front door", "camera.b_stream", {"how": "video", "saves": False}),
        ("Shed", "camera.f_photos", {"how": "photos", "saves": False}),
    ]
    camera = next(device for device in found["devices"] if device["kind"] == "camera")
    assert camera["area"] == hall and camera["entities"] == {"main": "camera.b_stream"}
    # the motion sensor of the same thing stays one
    motion = next(device for device in found["devices"] if device["kind"] == "motion")
    assert motion["entities"] == {"main": "binary_sensor.door_motion", "lux": "sensor.door_lux"}


def test_a_camera_without_a_device_or_without_a_state(hass: HomeAssistant) -> None:
    home = Home(hass)
    home.entity("camera.restarting", home.device("Garden"), state=None, capabilities=None)
    home.entities.async_update_entity("camera.restarting", supported_features=2)
    home.entity("camera.one", unique_id="one")
    hass.states.async_set("camera.by_hand", "idle", {"friendly_name": "By hand", "supported_features": 2})
    hass.states.async_set("camera.by_hand_too", "idle", {"friendly_name": "By hand too"})
    assert [(name, camera["how"]) for name, _, camera in cameras(home.read())] == [
        ("By hand", "video"),
        ("By hand too", "photos"),
        ("Garden", "video"),
        ("one", "photos"),
    ]


@pytest.mark.parametrize(
    ("platform", "by"), [("unifiprotect", "UniFi Protect"), ("reolink", "Reolink"), ("frigate", "Frigate")]
)
def test_a_camera_with_a_recorder(hass: HomeAssistant, platform: str, by: str) -> None:
    home = Home(hass)
    home.entity("camera.yard", home.device("Yard"), platform=platform, supported_features=2)
    assert cameras(home.read()) == [("Yard", "camera.yard", {"how": "recorder", "by": by, "saves": False})]


def test_pictures_that_are_no_camera(hass: HomeAssistant) -> None:
    home = Home(hass)
    home.entity("camera.birdseye", platform="frigate", unique_id="abc:camera:birdseye", supported_features=2)
    home.entity("camera.yard_person", platform="frigate", unique_id="abc:camera_snapshots:yard_person")
    robot = home.device("Robot")
    home.entity("vacuum.robot", robot)
    home.entity("camera.robot_map", robot)
    home.entity("image.yard", home.device("Yard"))
    home.entity("camera.own", platform="tars")
    # TARS's own are none either
    assert cameras(home.read()) == []


@pytest.mark.parametrize(
    ("iot_class", "saves"),
    [("local_push", False), ("local_polling", False), ("calculated", False), (None, False),
     ("cloud_push", True), ("cloud_polling", True)],
)  # fmt: skip
def test_a_camera_that_goes_through_a_cloud_saves(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, iot_class: str | None, saves: bool
) -> None:
    monkeypatch.setattr(inventory, "async_get_loaded_integration", lambda _, domain: SimpleNamespace(iot_class=iot_class))
    home = Home(hass)
    home.entity("camera.yard", home.device("Yard"))
    assert cameras(home.read())[0][2]["saves"] is saves


def test_a_camera_with_a_battery_saves_it(hass: HomeAssistant) -> None:
    home = Home(hass)
    bell = home.device("Bell")
    home.entity("camera.bell", bell, supported_features=2)
    home.entity("sensor.bell_battery", bell, device_class="battery", category="diagnostic")
    found = home.read()
    assert cameras(found) == [("Bell", "camera.bell", {"how": "video", "saves": True})]
    assert found["devices"][0]["entities"] == {"main": "camera.bell", "battery": "sensor.bell_battery"}


def test_a_camera_that_learns_to_stream_is_read_anew() -> None:
    def changed(entity_id: str, old: int, new: int) -> bool:
        states = [State(entity_id, "idle", {"supported_features": features}) for features in (old, new)]
        return inventory.matters({"entity_id": entity_id, "old_state": states[0], "new_state": states[1]})

    assert changed("camera.yard", 0, 2)
    assert not changed("camera.yard", 1, 0) and not changed("media_player.tv", 0, 2)
