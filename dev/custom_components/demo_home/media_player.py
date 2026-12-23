"""Demo television."""

from __future__ import annotations

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)

from .const import DOMAIN
from .entity import DemoEntity


async def async_setup_entry(hass, entry, async_add_entities):
    home = hass.data[DOMAIN].home
    async_add_entities(DemoTv(device) for device in home.own_devices("media"))


class DemoTv(DemoEntity, MediaPlayerEntity):
    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.TV
    _attr_source_list = ["TV", "Streaming", "HDMI"]
    _attr_supported_features = (
        MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.PLAY
        | MediaPlayerEntityFeature.PAUSE
        | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.SELECT_SOURCE
    )

    def __init__(self, device) -> None:
        super().__init__("media_player", device)

    @property
    def state(self) -> MediaPlayerState:
        if not self.values["on"]:
            return MediaPlayerState.OFF
        if self.values["playing"] is None:
            return MediaPlayerState.ON
        return MediaPlayerState.PLAYING if self.values["playing"] else MediaPlayerState.PAUSED

    @property
    def volume_level(self) -> float:
        return self.values["volume"]

    @property
    def is_volume_muted(self) -> bool:
        return self.values["muted"]

    @property
    def source(self) -> str:
        return self.values["source"]

    async def async_turn_on(self) -> None:
        self.device.update(on=True, playing=None)

    async def async_turn_off(self) -> None:
        self.device.update(on=False, playing=None)

    async def async_media_play(self) -> None:
        self.device.update(on=True, playing=True)

    async def async_media_pause(self) -> None:
        self.device.update(playing=False)

    async def async_media_stop(self) -> None:
        self.device.update(playing=None)

    async def async_set_volume_level(self, volume: float) -> None:
        self.device.update(volume=volume)

    async def async_mute_volume(self, mute: bool) -> None:
        self.device.update(muted=mute)

    async def async_select_source(self, source: str) -> None:
        self.device.update(source=source)
