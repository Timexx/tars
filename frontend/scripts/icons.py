"""Draws the icon of the page for guests: light that comes up, and nothing else. Strangers can get it while a code is
shown, so it must not say what it belongs to.

    python3.14 scripts/icons.py      writes src/guest/icons/icon-*.png

Afterwards somebody looks at the pictures and adds them to tools/privacy/binaries.txt.
"""

import math
import struct
import zlib
from pathlib import Path

GROUND, GLOW, CORE = (27, 26, 24), (255, 150, 72), (255, 226, 188)
OUT = Path(__file__).parent.parent / "src" / "guest" / "icons"


def bell(x: float) -> float:
    """1 in the middle, 0 from 1 on, without an edge anywhere."""
    return 0.5 + 0.5 * math.cos(math.pi * min(1.0, x))


def mix(a: tuple[float, ...], b: tuple[float, ...], share: float) -> tuple[float, ...]:
    return tuple(x + (y - x) * share for x, y in zip(a, b, strict=True))


def pixel(x: float, y: float) -> tuple[float, ...]:
    """x and y from 0 to 1. The light sits a little below the middle and is wider than high."""
    wide = bell(math.hypot((x - 0.5) / 0.66, (y - 0.62) / 0.58))
    near = bell(math.hypot((x - 0.5) / 0.36, (y - 0.62) / 0.30))
    heart = bell(math.hypot((x - 0.5) / 0.20, (y - 0.62) / 0.15))
    colour = mix(GROUND, GLOW, 0.62 * wide**1.4)
    colour = mix(colour, GLOW, 0.75 * near)
    return mix(colour, CORE, 0.95 * heart**0.8)


def noise(x: int, y: int) -> float:
    """Half a step up or down, or dark colours would show rings."""
    return ((x * 7919 + y * 104729 + (x * y) % 257 * 31) % 64) / 64 - 0.5


def png(size: int) -> bytes:
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            rows += bytes(
                max(0, min(255, round(part + noise(x, y)))) for part in pixel((x + 0.5) / size, (y + 0.5) / size)
            )

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")


if __name__ == "__main__":
    for size in (180, 192, 512):
        (OUT / f"icon-{size}.png").write_bytes(png(size))
