"""The invented cameras of the test homes, in a Home Assistant started for real.

    .local/venv-ha/bin/python -m pytest tests/dev/test_real_cameras.py

The house with its three cameras, in a folder of its own ending in "-cameras". This part is about streams and photos.
"""

from __future__ import annotations

import asyncio
import io
import subprocess
import sys
from collections.abc import Iterator

import pytest

aiohttp = pytest.importorskip("aiohttp")
av = pytest.importorskip("av")
yaml = pytest.importorskip("yaml")
Image = pytest.importorskip("PIL.Image")

from test_demo_home import HOMES, REPO, RUN, Instance, free_port, wait_for

from custom_components.tars.cameras.eye import mute

STREAMING = ("camera.hallway_camera", "camera.terrace_camera")
PHOTOS_ONLY = "camera.landing_camera"


class CameraHome(Instance):
    """The house, in English and without Hue."""

    def __init__(self, output) -> None:
        self.lang, self.bridge_port = "en", None
        self.home = yaml.safe_load((REPO / "dev" / "homes" / "house.yaml").read_text(encoding="utf-8"))
        self.folder, self.output = HOMES / "house-en-cameras", output
        command = [sys.executable, str(RUN), "house", "--lang", "en", "--without-bridge", "--port", str(free_port()),
                   "--instance", "cameras", "--reset"]  # fmt: skip
        with output.open("w") as handle:
            self.process = subprocess.Popen(command, cwd=REPO, stdout=handle, stderr=subprocess.STDOUT)

    def fetch(self, path: str) -> bytes:
        async def run() -> bytes:
            headers = {"Authorization": f"Bearer {self.login['token']}"}
            async with aiohttp.ClientSession() as session, session.get(self.login["url"] + path, headers=headers) as got:
                assert got.status == 200, f"{path}: {got.status}"
                return await got.read()

        return asyncio.run(run())

    def ask(self, message: dict) -> dict:
        async def run() -> dict:
            url = self.login["url"].replace("http", "ws") + "/api/websocket"
            async with aiohttp.ClientSession() as session, session.ws_connect(url, max_msg_size=0) as socket:
                await socket.receive_json()
                await socket.send_json({"type": "auth", "access_token": self.login["token"]})
                assert (await socket.receive_json())["type"] == "auth_ok"
                await socket.send_json({"id": 1, **message})
                answer = await socket.receive_json()
                assert answer["success"], answer
                return answer["result"]

        return asyncio.run(run())

    def photo(self, entity_id: str):
        return Image.open(io.BytesIO(self.fetch(f"/api/camera_proxy/{entity_id}")))


@pytest.fixture(scope="module")
def cameras(tmp_path_factory) -> Iterator[CameraHome]:
    instance = CameraHome(tmp_path_factory.mktemp("cameras") / "run.out")
    try:
        instance.wait_until_ready()
        yield instance
    finally:
        code = instance.stop()
    log = (instance.folder / "home-assistant.log").read_text(encoding="utf-8")
    assert code == 0 and " ERROR " not in log, "a clean stop, also with streams that were running"


def kinds(data: bytes) -> list[tuple[str, str]]:
    with av.open(io.BytesIO(data)) as video:
        return [(stream.type, stream.codec_context.name) for stream in video.streams]


def test_three_cameras(cameras):
    states = cameras.states()
    assert sorted(each for each in states if each.startswith("camera.")) == sorted((*STREAMING, PHOTOS_ONLY))
    stream = 2  # CameraEntityFeature.STREAM
    assert [states[each]["attributes"]["supported_features"] for each in STREAMING] == [stream, stream]
    assert states[PHOTOS_ONLY]["attributes"]["supported_features"] == 0
    for entity_id in STREAMING:
        answer = cameras.ask({"type": "camera/capabilities", "entity_id": entity_id})
        assert answer["frontend_stream_types"] == ["hls"], "go2rtc is not needed"


def test_photos_show_who_is_there(cameras):
    for entity_id in (*STREAMING, PHOTOS_ONLY):
        picture = cameras.photo(entity_id)
        assert (picture.format, picture.size) == ("JPEG", (640, 360))

    def middle():  # where the figure is in a photo, away from the clock
        return cameras.photo("camera.hallway_camera").convert("L").crop((285, 160, 355, 245))

    def brightness() -> float:
        histogram = middle().histogram()
        return sum(value * count for value, count in enumerate(histogram)) / sum(histogram)

    empty = brightness()
    cameras.call("demo_home.set", {"device": "hallway_motion", "motion": True})
    try:
        wait_for(lambda: brightness() < empty / 2)
    finally:
        cameras.call("demo_home.set", {"device": "hallway_motion", "motion": False})
    wait_for(lambda: brightness() > empty * 0.8)


def test_the_live_stream_reaches_the_browser(cameras):
    url = cameras.ask({"type": "camera/stream", "entity_id": "camera.hallway_camera"})["url"]
    base = url.rsplit("/", 1)[0]
    assert b"#EXT-X-STREAM-INF" in cameras.fetch(url)

    def segments() -> list[str]:
        lines = cameras.fetch(f"{base}/playlist.m3u8").decode().splitlines()
        return [line.removeprefix("./") for line in lines if line.endswith(".m4s") and not line.startswith("#")]

    first = wait_for(segments, 30)[0]
    data = cameras.fetch(f"{base}/init.mp4") + cameras.fetch(f"{base}/{first}")
    assert kinds(data) == [("video", "h264"), ("audio", "aac")]


def test_home_assistant_records_it_with_sound_and_tars_takes_it_out(cameras, tmp_path):
    target = cameras.folder / "media" / "recorded.mp4"
    cameras.call("camera.record", {"entity_id": "camera.terrace_camera", "filename": str(target), "duration": 6})
    wait_for(lambda: target.is_file() and target.stat().st_size > 0, 30)
    assert kinds(target.read_bytes()) == [("video", "h264"), ("audio", "aac")]
    copy = tmp_path / "video"
    copy.write_bytes(target.read_bytes())
    mute(copy)
    assert kinds(copy.read_bytes()) == [("video", "h264")]


def test_nothing_left_the_computer(cameras):
    assert cameras.blocked() == cameras.blocked_at_start
