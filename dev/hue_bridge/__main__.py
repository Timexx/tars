"""python -m dev.hue_bridge --home dev/homes/house.yaml --lang en --port 8443"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import threading
from pathlib import Path

import yaml
from aiohttp import web

from .server import BRIDGE, DEMO_KEY, PAIRING_SECONDS, create_app
from .tls import server_context

HOST = "127.0.0.1"  # never anything else: this is a demo with a published key
LOCAL = Path(__file__).resolve().parents[2] / ".local" / "hue_bridge"


def _in_foreground() -> bool:
    """Reading the terminal from a background job would stop the whole process."""
    try:
        return sys.stdin.isatty() and os.getpgrp() == os.tcgetpgrp(sys.stdin.fileno())
    except (AttributeError, OSError):
        return False


async def _watch_keyboard(app: web.Application) -> None:
    if not _in_foreground():
        return
    loop = asyncio.get_running_loop()

    def press() -> None:
        app[BRIDGE].press_button()
        print(f"Link button pressed, pairing is open for {PAIRING_SECONDS:.0f} seconds.", flush=True)

    def read() -> None:
        for _ in sys.stdin:
            loop.call_soon_threadsafe(press)

    threading.Thread(target=read, daemon=True).start()
    print("Press Enter to press the link button.", flush=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m dev.hue_bridge", description="Simulated Philips Hue bridge.")
    parser.add_argument("--home", required=True, type=Path, help="demo home, a YAML file in dev/homes")
    parser.add_argument("--lang", choices=("en", "de"), default="en")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--realistic", action="store_true", help="answer as slowly as a real bridge")
    parser.add_argument("--queue-limit", type=int, default=20, help="waiting requests before 429 (realistic)")
    parser.add_argument("--light-ms", type=float, default=130, help="time per light command (realistic)")
    parser.add_argument("--scene-ms", type=float, default=120, help="time per scene recall (realistic)")
    args = parser.parse_args(argv)

    try:
        home = yaml.safe_load(args.home.read_text(encoding="utf-8"))
        app = create_app(
            home,
            args.lang,
            realistic=args.realistic,
            queue_limit=args.queue_limit,
            light_ms=args.light_ms,
            scene_ms=args.scene_ms,
            key_file=LOCAL / "app_keys.json",
        )
    except (OSError, ValueError, yaml.YAMLError) as error:
        parser.error(str(error))
    app.on_startup.append(_watch_keyboard)
    lamps = len(app[BRIDGE].bridge.lamps)
    ready = f"Simulated Hue bridge with {lamps} lamps on https://{HOST}:{args.port}, application key {DEMO_KEY}"
    web.run_app(
        app,
        host=HOST,
        port=args.port,
        ssl_context=server_context(LOCAL),
        access_log=None,
        shutdown_timeout=2,
        print=lambda *_: print(ready, flush=True),
    )


if __name__ == "__main__":
    main()
