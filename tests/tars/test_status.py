"""Layer 6: one sentence, the most important first, in both languages."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.tars.layers.messages import MessagesLayer
from custom_components.tars.layers.status import TEXTS, StatusLayer
from custom_components.tars.store import Memory, SettingsStore


class Told:
    """The listening part of a layer."""

    def __init__(self) -> None:
        self._listeners: set[Callable[[], None]] = set()

    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def async_tell(self) -> None:
        for listener in list(self._listeners):
            listener()


class Mode(Told):
    def __init__(self) -> None:
        super().__init__()
        self.state: str | None = "normal"
        self.on: set[str] = set()

    def is_on(self, mode: str) -> bool:
        return mode in self.on or mode == self.state


class Hold(Told):
    def __init__(self) -> None:
        super().__init__()
        self.holds: dict[str, datetime] = {}
        self.kept: dict[str, tuple[str, str | None]] = {}


class Home:
    def __init__(self, hass: HomeAssistant, settings: dict[str, Any]) -> None:
        self.hass, self.settings = hass, settings
        self.store, self.memory = SettingsStore(hass), Memory(hass)
        self.mode, self.hold, self.automatic = Mode(), Hold(), Told()
        self.messages = MessagesLayer(hass, self.store, self.memory)
        self.layer = StatusLayer(hass, self.store, self.memory, self.mode, self.hold, self.automatic, self.messages)
        self.told: list[str | None] = []
        self.reader = self.add("light", "reader", "Reader strip")
        self.spot = self.add("light", "spot", "Spot")
        self.socket = self.add("switch", "string_lights", "String lights")
        self.other_socket = self.add("switch", "kettle", "Kettle")
        self.freezer = self.add("switch", "freezer", "Freezer", state="on")
        settings["devices"] = {
            self.reader: {"room": "living_room", "name": "Reader"},
            self.spot: {"room": "living_room"},
            self.socket: {"room": "terrace", "lamp": True},
            self.other_socket: {"room": "kitchen"},
            self.freezer: {"room": "kitchen"},
        }
        settings["messages"]["people"] = {}

    def add(self, domain: str, name: str, label: str, state: str = "off") -> str:
        entry = er.async_get(self.hass).async_get_or_create(domain, "test", name, object_id_base=name)
        self.hass.states.async_set(entry.entity_id, state, {"friendly_name": label})
        return entry.id

    def set(self, name: str, state: str) -> None:
        domain = "light" if name in ("reader", "spot") else "switch"
        entity_id = f"{domain}.{name}"
        self.hass.states.async_set(entity_id, state, self.hass.states.get(entity_id).attributes)

    async def save(self, language: str = "en") -> None:
        self.settings["language"] = language
        await self.store.async_save(self.settings, self.store.revision)

    async def message(self, level: str, message: str, title: str | None = None) -> None:
        await self.messages.async_notify(level, message, title=title)

    @property
    def now_says(self) -> tuple[str | None, str, list[str]]:
        return self.layer.state, self.layer.attributes["kind"], self.layer.attributes["items"]


@pytest.fixture
async def home(hass: HomeAssistant, settings: dict[str, Any]):
    home = Home(hass, settings)
    await home.layer.async_start()
    home.layer.async_listen(lambda: home.told.append(home.layer.state))
    yield home
    await home.layer.async_stop()


def timers(hass: HomeAssistant) -> int:
    return sum(1 for h in hass.loop._scheduled if not h.cancelled() and "TrackPointUTCTime" in repr(h))


async def test_nothing_before_the_first_settings(home: Home) -> None:
    home.set("reader", "on")
    assert home.layer.state is None
    assert home.layer.attributes == {}


@pytest.mark.parametrize(
    ("language", "quiet", "one", "three"),
    [("en", "All quiet", "1 light on", "3 lights on"), ("de", "Alles ruhig", "1 Lampe an", "3 Lampen an")],
)
async def test_lamps_or_quiet(home: Home, language: str, quiet: str, one: str, three: str) -> None:
    home.set("kettle", "on")  # a socket without a lamp does not count
    await home.save(language)
    assert home.now_says == (quiet, "quiet", [])

    home.set("reader", "on")
    assert home.now_says == (one, "light", ["Reader"])
    assert home.told[-1] == one

    home.set("spot", "on")
    home.set("string_lights", "on")
    assert home.now_says == (three, "light", ["Reader", "Spot", "String lights"])

    home.set("reader", "off")
    home.set("spot", "unavailable")
    assert home.now_says[0] == one


async def test_hidden_lamps_do_not_count(home: Home) -> None:
    home.settings["devices"][home.reader]["hidden"] = True
    await home.save()
    home.set("reader", "on")

    assert home.layer.state == "All quiet"


async def test_renamed_lamp_is_still_listened_to(hass: HomeAssistant, home: Home) -> None:
    await home.save()
    er.async_get(hass).async_update_entity("light.reader", new_entity_id="light.reading_lamp")
    await hass.async_block_till_done()
    hass.states.async_remove("light.reader")
    hass.states.async_set("light.reading_lamp", "off")
    home.told.clear()

    hass.states.async_set("light.reading_lamp", "on")

    assert home.told == ["1 light on"]


@pytest.mark.parametrize(
    ("language", "one", "together", "apart", "items"),
    [
        (
            "en",
            "By hand: Kitchen, until 23:00",
            "By hand: Living room, Kitchen, until 23:00",
            "By hand: Living room until 13:00, Kitchen until 23:00",
            ["Living room until 13:00", "Kitchen until 23:00"],
        ),
        (
            "de",
            "Von Hand: Kitchen, bis 23:00",
            "Von Hand: Living room, Kitchen, bis 23:00",
            "Von Hand: Living room bis 13:00, Kitchen bis 23:00",
            ["Living room bis 13:00", "Kitchen bis 23:00"],
        ),
    ],
)
async def test_holds(home: Home, clock, language: str, one: str, together: str, apart: str, items: list[str]) -> None:
    await home.save(language)
    late = clock.now.replace(hour=23, minute=0)
    home.set("reader", "on")
    home.hold.holds = {"kitchen": late.astimezone(UTC), "cellar": late, "study": clock.now - timedelta(minutes=1)}
    home.hold.async_tell()
    assert home.layer.state == one and home.told[-1] == one
    assert home.layer.attributes["kind"] == "hold"

    home.hold.holds = {"kitchen": late, "living_room": late}  # the order of the rooms counts
    assert home.layer.state == together

    home.hold.holds = {"kitchen": late, "living_room": clock.now + timedelta(hours=1)}
    assert home.now_says == (apart, "hold", items)


@pytest.mark.parametrize(
    ("language", "state", "on", "sentence"),
    [
        ("en", "holiday", set(), "Holiday at home"),
        ("de", "holiday", set(), "Urlaub zu Hause"),
        ("en", "away", {"holiday"}, "Away"),
        ("de", "away", set(), "Verreist"),
        ("en", "normal", {"guests"}, "Guests"),
        ("de", "normal", {"guests", "party"}, "Besuch, Party"),
        ("en", "holiday", {"party"}, "Holiday at home, Party"),
    ],
)
async def test_modes(home: Home, language: str, state: str, on: set[str], sentence: str) -> None:
    await home.save(language)
    home.set("reader", "on")
    home.mode.state, home.mode.on = state, on
    home.mode.async_tell()

    assert home.layer.state == sentence == home.told[-1]
    assert home.layer.attributes["kind"] == "mode"


async def test_away_ignores_holds(home: Home, clock) -> None:
    await home.save()
    home.hold.holds = {"kitchen": clock.now + timedelta(hours=1)}
    home.mode.state = "holiday"
    assert home.layer.attributes["kind"] == "hold"

    home.mode.state = "away"
    assert home.now_says == ("Away", "mode", ["Away"])


async def test_the_first_that_applies(hass: HomeAssistant, home: Home, clock) -> None:
    await home.save()
    home.set("reader", "on")
    assert home.layer.attributes["kind"] == "light"
    home.mode.on = {"guests"}
    assert home.layer.attributes["kind"] == "mode"
    home.hold.holds = {"kitchen": clock.now + timedelta(hours=1)}
    assert home.layer.attributes["kind"] == "hold"
    await home.message("normal", "Washing is done")
    await home.message("quiet", "Battery is low")
    assert home.layer.attributes["kind"] == "hold"
    await home.message("urgent", "Window is open")
    assert home.now_says == ("Window is open", "urgent", ["Window is open"])
    home.layer.watched.add("switch.freezer")
    home.set("freezer", "unavailable")
    await clock.on(minutes=5)
    assert home.now_says == ("Not reachable: Freezer", "device", ["Freezer"])
    await home.message("danger", "Motion in the hallway, 02:14")
    assert home.now_says == ("Motion in the hallway, 02:14", "danger", ["Motion in the hallway, 02:14"])
    assert home.told[-1] == "Motion in the hallway, 02:14"

    await home.messages.async_dismiss(home.messages.items[0]["id"])
    assert home.layer.attributes["kind"] == "device"
    assert home.told[-1] == "Not reachable: Freezer"


@pytest.mark.parametrize(
    ("language", "sentence"),
    [("en", "Smoke: Kitchen, and 1 more"), ("de", "Smoke: Kitchen, und 1 weitere")],
)
async def test_several_dangers(home: Home, language: str, sentence: str) -> None:
    await home.save(language)
    await home.message("danger", "Water in the cellar")
    await home.message("danger", "Kitchen", title="Smoke")

    assert home.now_says == (sentence, "danger", ["Smoke: Kitchen", "Water in the cellar"])


async def test_long_and_many(home: Home) -> None:
    await home.save()
    for number in range(12):
        await home.message("urgent", f"{number} " + "very long\ntext " * 40)

    sentence, _, items = home.now_says
    assert len(sentence) <= 255 and sentence.endswith("…, and 11 more")
    assert "\n" not in sentence
    assert len(items) == 10 and all(len(item) <= 100 for item in items)


@pytest.mark.parametrize(
    ("language", "sentence"),
    [("en", "Not reachable: Freezer"), ("de", "Nicht erreichbar: Freezer")],
)
async def test_gone_for_more_than_five_minutes(home: Home, clock, language: str, sentence: str) -> None:
    await home.save(language)
    home.layer.watched.add("switch.freezer")
    home.set("freezer", "unavailable")
    home.told.clear()

    await clock.on(minutes=4, seconds=59)
    assert home.layer.attributes["kind"] == "quiet" and home.told == []
    await clock.on(seconds=1)
    assert home.told == [sentence]
    assert home.layer.state == sentence

    home.set("freezer", "on")
    assert home.layer.attributes["kind"] == "quiet"


async def test_back_in_time_starts_over(home: Home, clock) -> None:
    await home.save()
    home.layer.watched.add("switch.freezer")
    home.set("freezer", "unavailable")
    await clock.on(minutes=4)
    home.set("freezer", "on")
    await clock.on(minutes=1)
    home.set("freezer", "unavailable")
    await clock.on(minutes=4)

    assert home.layer.attributes["kind"] == "quiet"
    await clock.on(minutes=1)
    assert home.layer.attributes["kind"] == "device"


async def test_several_gone_and_one_that_never_appeared(home: Home, clock) -> None:
    home.settings["devices"][home.freezer]["name"] = "Ice box"
    await home.save()
    home.set("freezer", "unavailable")
    home.layer.watched.update({"switch.freezer", "sensor.water_pump"})
    home.layer.async_tell()  # whoever fills the set says so

    await clock.on(minutes=5)

    assert home.now_says == ("Not reachable: sensor.water_pump, Ice box", "device", ["sensor.water_pump", "Ice box"])


async def test_nothing_is_left_after_stop(hass: HomeAssistant, settings: dict[str, Any], clock) -> None:
    home = Home(hass, settings)
    await home.save()
    before = dict(hass.bus.async_listeners()), timers(hass)
    await home.layer.async_start()
    home.layer.watched.add("switch.freezer")
    home.set("freezer", "unavailable")
    assert timers(hass) == before[1] + 1
    told: list[int] = []
    home.layer.async_listen(lambda: told.append(1))

    await home.layer.async_stop()

    assert (dict(hass.bus.async_listeners()), timers(hass)) == before
    home.set("reader", "on")
    home.mode.async_tell()
    home.hold.async_tell()
    await home.message("quiet", "x")
    await home.save("de")
    await clock.on(minutes=10)
    assert told == []
    assert not (home.mode._listeners or home.hold._listeners or home.automatic._listeners or home.messages._listeners)


async def test_after_a_restart(hass: HomeAssistant, home: Home, clock) -> None:
    await home.save("de")
    await home.message("danger", "Water in the cellar")
    await home.memory.async_flush()

    memory = Memory(hass)
    await memory.async_load()
    messages = MessagesLayer(hass, home.store, memory)
    fresh = StatusLayer(hass, home.store, memory, home.mode, home.hold, home.automatic, messages)
    await fresh.async_start()

    assert fresh.state == "Water in the cellar"
    await fresh.async_stop()


def test_every_sentence_in_both_languages() -> None:
    for english, german in TEXTS.values():
        assert english and german
        assert sorted(part.split("}")[0] for part in english.split("{")[1:]) == sorted(
            part.split("}")[0] for part in german.split("{")[1:]
        )
        assert "!" not in english + german


@pytest.mark.parametrize(
    ("language", "sentence"), [("en", "Your guests ask for help"), ("de", "Eure Gäste bitten um Hilfe")]
)
async def test_everybody_reads_that_guests_ask_and_nobody_their_name(home: Home, language: str, sentence: str) -> None:
    await home.save(language)
    await home.messages.async_notify("urgent", "Robin needs help", title="Study", admins=True)
    assert home.now_says == (sentence, "urgent", [sentence])
    assert "Robin" in home.messages.items[0]["message"]  # administrators still see who it is
