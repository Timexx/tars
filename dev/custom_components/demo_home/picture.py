"""What the invented cameras see: a drawn room with the time in a corner, and somebody walking through.

Everything is drawn here, there is no photo and no file. The video is MPEG-TS with H.264 and a quiet tone, like a
camera with a microphone. Nothing of Home Assistant is needed, so tests use it on their own.
"""

from __future__ import annotations

import io
import math
from datetime import datetime
from fractions import Fraction
from functools import lru_cache

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, FPS = 640, 360, 10
RATE, SAMPLES, TONE = 16000, 1024, 440  # the tone: quiet, but there, so that taking the sound out can be checked
# the first that this computer has. Both builds of PyAV for macOS and Linux bring libx264, the others are a fallback
CODECS = ("libx264", "libopenh264", "h264_videotoolbox", "mpeg4")

# the evening colours of the drawings in the interface, frontend/src/ui/art.ts
WALL, FLOOR, DARK, LIGHT, PAPER = "#6d3f1e", "#46280f", "#2a170a", "#ffb765", "#efe2cc"
SKY, GROUND = "#1c1f33", "#12131f"


def _rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i : i + 2], 16) for i in (1, 3, 5))


def _glow(image: Image.Image, x: int, y: int, radius: int, color: str = LIGHT, strength: float = 0.6) -> Image.Image:
    """Light around a lamp, without an edge."""
    ys, xs = np.mgrid[0:HEIGHT, 0:WIDTH]
    amount = (strength * np.exp(-(((xs - x) ** 2 + (ys - y) ** 2) / (radius / 1.8) ** 2)))[..., None]
    pixels = np.asarray(image, dtype=np.float32)
    mixed = pixels + (np.array(_rgb(color), dtype=np.float32) - pixels) * amount
    return Image.fromarray(mixed.astype(np.uint8))


def _hallway() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), WALL)
    draw = ImageDraw.Draw(image)
    draw.polygon([(0, 300), (WIDTH, 300), (WIDTH, HEIGHT), (0, HEIGHT)], fill=FLOOR)
    for x in range(-200, WIDTH + 200, 110):  # boards
        draw.line([(x * 0.6 + 128, 300), (x, HEIGHT)], fill=DARK, width=2)
    image = _glow(image, 210, 80, 260)
    draw = ImageDraw.Draw(image)
    draw.rectangle([430, 80, 540, 300], fill=DARK)  # the front door
    draw.ellipse([445, 190, 455, 200], fill=LIGHT)
    draw.line([(210, 0), (210, 46)], fill=DARK, width=4)
    draw.pieslice([172, 40, 248, 108], 180, 360, fill=DARK)
    draw.ellipse([190, 68, 230, 82], fill="#fff6e2")
    draw.rectangle([52, 120, 122, 128], fill=DARK)  # coats
    for x in (60, 88):
        draw.polygon([(x, 126), (x + 22, 126), (x + 30, 220), (x - 8, 220)], fill=DARK)
    draw.rectangle([290, 250, 380, 262], fill=DARK)  # a bench
    draw.rectangle([298, 260, 306, 300], fill=DARK)
    draw.rectangle([364, 260, 372, 300], fill=DARK)
    return image


def _terrace() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), SKY)
    draw = ImageDraw.Draw(image)
    draw.ellipse([520, 36, 560, 76], fill=PAPER)
    draw.polygon([(0, 240), (130, 205), (300, 232), (470, 198), (WIDTH, 228), (WIDTH, 280), (0, 280)], fill="#1a251c")
    draw.rectangle([0, 270, WIDTH, HEIGHT], fill=GROUND)
    for x in range(0, WIDTH, 80):
        draw.line([(x, 270), (x * 1.5 - 160, HEIGHT)], fill=SKY, width=2)
    bulbs = [(40 + i * 93, int(70 + 36 * math.sin((i + 0.5) * math.pi / 7))) for i in range(7)]
    draw.line([(0, 60), *bulbs, (WIDTH, 60)], fill="#120d14", width=2)
    for x, y in bulbs:
        image = _glow(image, x, y + 8, 70, strength=0.45)
    draw = ImageDraw.Draw(image)
    for x, y in bulbs:
        draw.ellipse([x - 7, y + 2, x + 7, y + 16], fill="#fff1d6")
    draw.rectangle([240, 252, 400, 264], fill="#1a1013")  # table and chairs
    draw.rectangle([316, 262, 324, 320], fill="#1a1013")
    for x, way in ((170, 1), (450, -1)):
        draw.rectangle([x, 232, x + 12 * way, 322] if way > 0 else [x - 12, 232, x, 322], fill="#1a1013")
        draw.rectangle([x, 276, x + 56, 286] if way > 0 else [x - 56, 276, x, 286], fill="#1a1013")
    return image


def _landing() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), "#5a3a26")
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 300, WIDTH, HEIGHT], fill=FLOOR)
    draw.rectangle([250, 60, 360, 170], fill=SKY)  # a window at night
    draw.ellipse([320, 80, 342, 102], fill=PAPER)
    draw.line([(305, 60), (305, 170)], fill=PAPER, width=4)
    draw.line([(250, 115), (360, 115)], fill=PAPER, width=4)
    for step in range(7):  # the stairs down
        draw.rectangle([420 + step * 32, 300 - 26 * (6 - step), 452 + step * 32, 300], fill=DARK)
    draw.line([(420, 110), (WIDTH, 260)], fill=DARK, width=8)
    image = _glow(image, 110, 130, 220)
    draw = ImageDraw.Draw(image)
    draw.polygon([(84, 112), (136, 112), (150, 150), (70, 150)], fill="#ffdba6")
    draw.rectangle([106, 150, 114, 300], fill=DARK)
    return image


SCENES = {"hallway": _hallway, "terrace": _terrace, "landing": _landing}


@lru_cache(maxsize=None)
def background(scene: str) -> Image.Image:
    return SCENES.get(scene, _hallway)()


@lru_cache(maxsize=None)
def _font() -> ImageFont.ImageFont:
    return ImageFont.load_default(size=20)


def _figure(draw: ImageDraw.ImageDraw, at: float) -> None:
    """A plain drawn figure that crosses the picture in six seconds."""
    x = -40 + (at % 6) / 6 * (WIDTH + 80)
    swing = math.sin(at * 2 * math.pi * 1.4)
    colour = "#0b0705"
    draw.ellipse([x - 18, 116, x + 18, 154], fill=colour)
    draw.rounded_rectangle([x - 24, 156, x + 24, 252], radius=20, fill=colour)
    for side in (1, -1):
        draw.line([(x, 242), (x + side * 30 * swing, 332)], fill=colour, width=18)
        draw.line([(x, 174), (x - side * 30 * swing, 236)], fill=colour, width=11)


def draw(scene: str, now: datetime, walking: bool, at: float) -> Image.Image:
    """The picture at a moment. `at` in seconds drives the figure."""
    image = background(scene).copy()
    canvas = ImageDraw.Draw(image)
    if walking:
        _figure(canvas, at)
    stamp = now.strftime("%d.%m.%Y %H:%M:%S")
    canvas.rectangle([8, HEIGHT - 36, 8 + canvas.textlength(stamp, font=_font()) + 16, HEIGHT - 8], fill="#000000")
    canvas.text((16, HEIGHT - 33), stamp, font=_font(), fill=PAPER)
    return image


def jpeg(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=80)
    return buffer.getvalue()


def codec() -> str:
    for name in CODECS:
        try:
            av.Codec(name, "w")
        except ValueError:  # PyAV raises a subclass of it for what it does not have
            continue
        return name
    raise RuntimeError("this computer has no video encoder for the demo cameras")


class _Sink:
    """Where the muxer writes, and from where the server takes it."""

    def __init__(self) -> None:
        self.buffer = bytearray()

    def write(self, data: bytes) -> int:
        self.buffer += data
        return len(data)

    def take(self) -> bytes:
        data = bytes(self.buffer)
        self.buffer.clear()
        return data


class Encoder:
    """Pictures into a stream, one at a time. A keyframe every second."""

    def __init__(self) -> None:
        self._sink = _Sink()
        self._output = av.open(self._sink, "w", format="mpegts", options={"flush_packets": "1"})
        name = codec()
        self._video = self._output.add_stream(name, rate=FPS)
        self._video.width, self._video.height, self._video.pix_fmt = WIDTH, HEIGHT, "yuv420p"
        self._video.codec_context.gop_size = FPS
        self._video.codec_context.max_b_frames = 0
        self._video.bit_rate = 600_000
        if name == "libx264":
            self._video.options = {"preset": "ultrafast", "tune": "zerolatency", "x264-params": "scenecut=0"}
        self._audio = self._output.add_stream("aac", rate=RATE)
        self._audio.layout = "mono"
        self._frames = self._samples = 0

    def frame(self, image: Image.Image) -> bytes:
        picture = av.VideoFrame.from_image(image)
        picture.pts, picture.time_base = self._frames, Fraction(1, FPS)
        self._frames += 1
        for packet in self._video.encode(picture):
            self._output.mux(packet)
        while self._samples < self._frames * RATE // FPS:
            times = (np.arange(SAMPLES) + self._samples) / RATE
            wave = (0.02 * np.sin(2 * np.pi * TONE * times)).astype(np.float32)[None]
            sound = av.AudioFrame.from_ndarray(wave, format="fltp", layout="mono")
            sound.sample_rate, sound.pts, sound.time_base = RATE, self._samples, Fraction(1, RATE)
            self._samples += SAMPLES
            for packet in self._audio.encode(sound):
                self._output.mux(packet)
        return self._sink.take()

    def close(self) -> None:
        self._output.close()
        self._sink.take()
