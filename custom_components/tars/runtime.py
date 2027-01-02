"""Everything of TARS that is running."""

from __future__ import annotations

from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .ai import Ai
from .blinds import Blinds
from .extras.shelf import Shelf
from .features import Feature
from .features.by_hand import ByHand
from .features.camera import Camera
from .features.choreo import Choreo
from .features.climate import Climate
from .features.evening import Evening
from .features.follow import Follow
from .features.guard import Guard
from .features.guests import Guests
from .features.leaving import Leaving
from .features.modes import RoomModes
from .features.motion import Motion
from .features.simulation import Simulation
from .features.things import Things
from .features.timer import Timer
from .features.up import Up
from .features.wake import Wake
from .hue import HueLink
from .layers import Layer
from .layers.automatic import AutomaticLayer
from .layers.day import DayLayer
from .layers.hold import HoldLayer
from .layers.messages import MessagesLayer
from .layers.mode import ModeLayer
from .layers.status import StatusLayer
from .scenes import Scenes
from .sky import Sky
from .start_page import StartPage
from .store import Memory, SettingsStore
from .takeover.others import Others

# by hand comes first: it has to know who used a lamp before anything else reacts to it. Then guests: which rooms
# belong to a visit has to be known before anything switches. And then the modes of a room, which keep the others out.
FEATURES: tuple[type[Feature], ...] = (
    ByHand, Guests, Up, RoomModes, Leaving, Simulation, Guard, Wake, Evening, Choreo, Motion, Follow, Timer, Climate, Camera,
)  # fmt: skip
# which of them does what an automation did, by the kind of `match`, see docs/features.md
SERVES = {"motion": "motion", "wake": "wake", "phase": "evening", "curve": "follow"}


@dataclass
class Tars:
    """The settings, the six layers in the order in which they build on each other, and what TARS does by itself."""

    hass: HomeAssistant
    store: SettingsStore
    memory: Memory
    mode: ModeLayer
    day: DayLayer
    hold: HoldLayer
    automatic: AutomaticLayer
    messages: MessagesLayer
    status: StatusLayer
    others: Others
    things: Things
    features: dict[str, Feature] = field(default_factory=dict)
    hue: HueLink = field(init=False)
    sky: Sky = field(init=False)
    blinds: Blinds = field(init=False)
    start_page: StartPage = field(init=False)
    ai: Ai = field(init=False)
    extras: Shelf = field(init=False)
    scenes: Scenes = field(init=False)

    @classmethod
    async def async_create(cls, hass: HomeAssistant) -> Tars:
        store, memory = SettingsStore(hass), Memory(hass)
        await store.async_load()
        await memory.async_load()
        mode = ModeLayer(hass, store, memory)
        day = DayLayer(hass, store, memory, mode)
        hold = HoldLayer(hass, store, memory, day)
        automatic = AutomaticLayer(hass, store, memory, mode, day, hold)
        messages = MessagesLayer(hass, store, memory)
        status = StatusLayer(hass, store, memory, mode, hold, automatic, messages)
        others = Others(hass, store, memory, automatic, messages)
        things = Things(hass, store)
        tars = cls(hass, store, memory, mode, day, hold, automatic, messages, status, others, things)
        tars.hue = HueLink(tars)
        tars.sky = Sky(hass, store, things)
        tars.blinds = Blinds(hass, things, memory)
        tars.start_page = StartPage(hass, memory)
        await tars.start_page.async_load()
        tars.ai = Ai(hass, store, memory)
        await tars.ai.async_load()
        tars.scenes = Scenes(tars)
        await tars.scenes.async_load()
        tars.ai.scenes = tars.scenes
        tars.extras = Shelf(tars)
        await tars.extras.async_load()
        tars.features = {feature.key: feature(tars) for feature in FEATURES}
        others.functions = {by: tars.features[key].serves for by, key in SERVES.items() if key in tars.features}
        return tars

    @property
    def layers(self) -> tuple[Layer, ...]:
        return (self.mode, self.day, self.hold, self.automatic, self.messages, self.status)

    def rooms(self) -> set[str]:
        """The rooms in which TARS switches lamps by itself."""
        return {room for feature in self.features.values() if feature.chosen for room in feature.rooms()}

    async def async_start(self) -> None:
        # `things` hears of new settings before those who ask it
        await self.things.async_start()
        # which lamps are in other hands, as far as known, before anything that could switch one
        self.others.remember()
        for layer in self.layers:
            await layer.async_start()
        # and how it really is before anything does something by itself
        await self.others.async_start()
        await self.hue.async_start()
        for feature in self.features.values():
            await feature.async_start()
        await self.others.async_carry_on()
        await self.sky.async_start()
        await self.blinds.async_start()
        await self.start_page.async_start()
        # what others have built comes when everything of TARS is there, and can hold nothing of it up
        await self.extras.async_start()
        # last: nothing may ask before everything is there
        await self.ai.async_start()

    async def async_stop(self) -> None:
        await self.ai.async_stop()
        await self.extras.async_stop()
        await self.start_page.async_stop()
        await self.blinds.async_stop()
        await self.sky.async_stop()
        for feature in reversed(self.features.values()):
            await feature.async_stop()
        await self.hue.async_stop()
        await self.others.async_stop()
        for layer in reversed(self.layers):
            await layer.async_stop()
        await self.things.async_stop()
        await self.memory.async_flush()


type TarsConfigEntry = ConfigEntry[Tars]
