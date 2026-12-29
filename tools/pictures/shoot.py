#!/usr/bin/env python3
"""Make all pictures of the README again, from the invented house of dev/homes.

    python3 tools/pictures/shoot.py              all pictures, English into docs/pictures/, German into docs/pictures/de/
    python3 tools/pictures/shoot.py --lang de    only the German ones
    python3 tools/pictures/shoot.py --only room  only those whose name contains "room", several with a comma
    python3 tools/pictures/shoot.py --record     after looking at them: note them for the privacy check

It starts a test Home Assistant of its own (dev/run.py, instance "pictures"), sets TARS up as the tests do, stages an
evening, takes the pictures with the Google Chrome that is installed here (headless, with a profile of its own that is
deleted afterwards) and stops everything again. It takes the built interface as it is, so build it first
(`npm run build` in frontend/). CHROME may name another Chrome or Chromium.

The clock in the pictures is the one of the home: its time zone is chosen so that it is evening there right now.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import importlib.util
import io
import json
import math
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[2]
RUN = REPO / "dev" / "run.py"
PICTURES = REPO / "docs" / "pictures"
BINARIES = REPO / "tools" / "privacy" / "binaries.txt"
SHARED = REPO / "tests" / "shared" / "settings.json"
HOUSE = REPO / "dev" / "homes" / "house.yaml"
FONT = REPO / "frontend" / "node_modules" / "@fontsource-variable" / "geist" / "files" / "geist-latin-wght-normal.woff2"
INSTANCE = "pictures"
CHROMES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
    "chromium",
    "chromium-browser",
)
# an address that does not exist: the browser never asks the network for it, this script answers
HOST = "home.example.test"
# the hour of the home in the pictures
EVENING = 19
LARGEST = 400_000
# the one that moves
LARGEST_FILM, FRAMES, LIVE = 1_500_000, 10, 7
WORDS = {
    "en": {
        "browser": "en-GB", "corner": "Sofa corner", "bathroom": "Bathroom",
        "arriving": "Arriving", "film": "Film night", "low": "Below", "mid": "In the middle", "high": "Above",
        "claim": "Your home,<br>for everyone in it.", "for": "for Home Assistant", "connect": "Connect a phone",
        "home": ("Your home", "Everything on one page"), "guest": ("Guest access", "Only their own room"),
        "code": ("You show the code", "Name the guest, choose the room, done"),
        "scan": ("Your guest scans it", "No app, no account"),
        "overview": ("Overview", "What is on and what comes next"), "room": ("One room", "Every lamp, every scene"),
        "air": ("Climate", "Every room at a glance"), "damp": ("Bathroom", "Ten minutes of fresh air are enough"),
        "report": ("Somebody was in the hallway", "The report, with its video"),
        "ticked": ("The same on the phone", "Look at it, tick it off"),
        "found": ("Your rooms are already there", "You only change what doesn't fit"),
        "evening": ("First above, then below", "Each group of lamps goes down in its own time"),
        "covers": {
            "mountains": ("Mountains", "Freedom"), "sea": ("Sea", "Feeling safe"), "forest": ("Forest", "Cosy"),
            "dunes": ("Dunes", "Wanderlust"), "aurora": ("Northern lights", "Wonder"), "door": ("Open door", "Coming home"),
            "flow": ("Synapse", "Awake"), "arc": ("Arc of the day", "Confident"), "lights": ("String lights", "Summer evening"),
        },
        "moments": [
            ("In the afternoon", "Sun between the trees"), ("In the evening", "Lights on, the hut glows"),
            ("At night", "All lights off, the owl is awake"), ("When it snows", "The penguin comes to visit"),
        ],
        "live": ("Every bulb is a room", "A light goes on, and its bulb glows in the same colour"),
    },
    "de": {
        "browser": "de-DE", "corner": "Sofaecke", "bathroom": "Bad",
        "arriving": "Ankommen", "film": "Filmabend", "low": "Unten", "mid": "In der Mitte", "high": "Oben",
        "claim": "Euer Zuhause,<br>für alle, die da sind.", "for": "für Home Assistant", "connect": "Handy verbinden",
        "home": ("Euer Zuhause", "Alles auf einer Seite"), "guest": ("Gästezugang", "Nur das eigene Zimmer"),
        "code": ("Ihr zeigt den Code", "Gast eintragen, Zimmer wählen, fertig"),
        "scan": ("Euer Gast scannt ihn", "Ohne App, ohne Konto"),
        "overview": ("Übersicht", "Was an ist und was noch kommt"), "room": ("Ein Raum", "Jede Lampe, jede Szene"),
        "air": ("Klima", "Jeder Raum auf einen Blick"), "damp": ("Bad", "Zehn Minuten lüften reichen"),
        "report": ("Im Flur war jemand", "Die Meldung, mit Video"),
        "ticked": ("Am Handy genauso", "Nachsehen und abhaken"),
        "found": ("Eure Räume sind schon da", "Ihr ändert nur, was nicht passt"),
        "evening": ("Erst oben, dann unten", "Jede Gruppe von Lampen geht zu ihrer Zeit herunter"),
        "covers": {
            "mountains": ("Berge", "Freiheit"), "sea": ("Meer", "Geborgenheit"), "forest": ("Wald", "Gemütlich"),
            "dunes": ("Dünen", "Fernweh"), "aurora": ("Nordlicht", "Staunen"), "door": ("Offene Tür", "Heimkommen"),
            "flow": ("Synapse", "Hellwach"), "arc": ("Tagesbogen", "Zuversicht"), "lights": ("Lichterkette", "Sommerabend"),
        },
        "moments": [
            ("Am Nachmittag", "Sonne zwischen den Bäumen"), ("Am Abend", "Licht an, die Hütte leuchtet"),
            ("In der Nacht", "Licht aus, die Eule ist wach"), ("Wenn es schneit", "Der Pinguin kommt zu Besuch"),
        ],
        "live": ("Jede Birne ist ein Raum", "Geht dort Licht an, leuchtet sie in derselben Farbe"),
    },
}  # fmt: skip
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/26.0 Mobile/15E148 Safari/604.1"
)
WIDE, PHONE, FILM = (1280, 780), (390, 844), (1024, 680)
# the page on the tablet and on the phones: without the bar at the top of a phone, and a large one, so that no row is cut
TABLET, HELD = (1024, 768), (430, 876)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def use_environment() -> None:
    """Run again with the Python of the test environment, which has aiohttp and Pillow."""
    spec = importlib.util.spec_from_file_location("dev_run", RUN)
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    if Path(sys.prefix).resolve() == run.VENV.resolve():
        return
    python = run.ensure_venv()
    os.execv(str(python), [str(python), str(Path(__file__).resolve()), *sys.argv[1:]])


# --------------------------------------------------------------------------- the home


class Home:
    """The invented house with TARS in it."""

    def __init__(self, output: Path, lang: str) -> None:
        import aiohttp
        import yaml

        self.aiohttp, self.lang, self.words = aiohttp, lang, WORDS[lang]
        self.plan = yaml.safe_load(HOUSE.read_text(encoding="utf-8"))
        self.port, bridge = free_port(), free_port()
        command = [sys.executable, str(RUN), "house", "--lang", lang, "--instance", INSTANCE, "--reset",
                   "--port", str(self.port), "--bridge-port", str(bridge)]  # fmt: skip
        with output.open("w") as handle:
            self.process = subprocess.Popen(command, cwd=REPO, stdout=handle, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 600
        while "Login: " not in output.read_text():
            if self.process.poll() is not None or time.monotonic() > deadline:
                self.stop()
                sys.exit(f"the test home did not start:\n{output.read_text()}")
            time.sleep(0.3)
        folder = REPO / ".local" / "homes" / f"house-{lang}-{INSTANCE}"
        self.login = json.loads((folder / "login.json").read_text())
        self.url = self.login["url"]
        self.number = 0

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
        try:
            self.process.wait(timeout=40)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def clock(self) -> str:
        """What time it is there."""
        return datetime.now(ZoneInfo(self.zone)).strftime("%H:%M")

    async def __aenter__(self) -> Home:
        self.session = self.aiohttp.ClientSession(headers={"Authorization": f"Bearer {self.login['token']}"})
        self.ws = await self.session.ws_connect(self.url.replace("http", "ws") + "/api/websocket", max_msg_size=0)
        await self.ws.receive_json()
        await self.ws.send_json({"type": "auth", "access_token": self.login["token"]})
        assert (await self.ws.receive_json())["type"] == "auth_ok"
        return self

    async def __aexit__(self, *_) -> None:
        await self.ws.close()
        await self.session.close()

    async def ask(self, kind: str, **data):
        self.number += 1
        await self.ws.send_json({"id": self.number, "type": kind, **data})
        while True:
            answer = await asyncio.wait_for(self.ws.receive_json(), 60)
            if answer["type"] == "result" and answer["id"] == self.number:
                if not answer["success"]:
                    raise RuntimeError(f"{kind}: {answer['error']}")
                return answer["result"]

    async def read_messages(self) -> None:
        """Somebody has seen what there was to see."""
        self.number += 1
        number = self.number
        await self.ws.send_json({"id": number, "type": "tars/home"})
        while (answer := await asyncio.wait_for(self.ws.receive_json(), 60))["type"] != "event":
            pass
        for message in answer["event"]["messages"]:
            await self.ask("tars/home/dismiss", message_id=message["id"])
        await self.ask("unsubscribe_events", subscription=number)

    async def call(self, service: str, data: dict | None = None) -> None:
        async with self.session.post(f"{self.url}/api/services/{service.replace('.', '/')}", json=data or {}) as answer:
            if answer.status != 200:
                raise RuntimeError(f"{service}: {answer.status} {await answer.text()}")

    async def post(self, path: str, data: dict) -> dict:
        async with self.session.post(self.url + path, json=data) as answer:
            answer.raise_for_status()
            return await answer.json()


class Guest:
    """The phone of somebody who stays over. It keeps its cookie and says where it came in, as behind a proxy."""

    def __init__(self, home: Home) -> None:
        self.home, self.cookie = home, ""

    async def ask(self, method: str, path: str, body: bytes | None = None) -> tuple[int, dict[str, str], bytes]:
        headers = {"Host": HOST, "User-Agent": IPHONE} | ({"Cookie": self.cookie} if self.cookie else {})
        if body is not None:
            headers |= {"Origin": f"https://{HOST}", "Content-Type": "application/json", "X-Guest-Page": "1"}
        async with self.home.aiohttp.ClientSession(cookie_jar=self.home.aiohttp.DummyCookieJar()) as session:
            async with session.request(method, self.home.url + path, data=body, headers=headers) as answer:
                if "Set-Cookie" in answer.headers:
                    self.cookie = answer.headers["Set-Cookie"].partition(";")[0]
                return answer.status, dict(answer.headers), await answer.read()

    async def post(self, api: str, **data) -> dict:
        status, _, content = await self.ask("POST", f"/guest/api/{api}", json.dumps(data).encode())
        if status != 200:
            raise RuntimeError(f"guest {api}: {status}")
        return json.loads(content)


# --------------------------------------------------------------------------- the story


# where the lamps of the living room are, in percent from the left and from above
PLACES = {
    "living_spot_1": [30, 9], "living_spot_2": [70, 9], "reading_lamp": [17, 46], "arc_lamp": [80, 40],
    "sofa_strip": [50, 80], "tv_strip": [90, 78],
}  # fmt: skip


def step(key: str, track: str, at: int, length: int) -> dict:
    return {"id": key, "track": track, "at": at, "len": length, "to": "look"}


def moments(words: dict[str, str]) -> list[dict]:
    """Two light moments of the living room: one for coming home, one for a film."""
    groups = [("low", words["low"], ["sofa_strip", "tv_strip"]), ("mid", words["mid"], ["reading_lamp", "arc_lamp"]),
              ("high", words["high"], ["living_spot_1", "living_spot_2"])]  # fmt: skip
    tracks = [{"id": key, "name": name, "lamps": lamps} for key, name, lamps in groups]
    lamps = [lamp for _, _, members in groups for lamp in members]
    arriving = {
        "id": "arriving", "name": words["arriving"], "icon": "arrive", "room": "living_room", "plays": "room", "tracks": tracks,
        "on": [step("a1", "low", 0, 900), step("a2", "mid", 500, 1100), step("a3", "high", 1100, 1200)],
        "looks": {"all": {lamp: {"day": 90} for lamp in lamps}},
    }  # fmt: skip
    film = {
        "id": "film", "name": words["film"], "icon": "film", "room": "living_room", "plays": "button", "tracks": tracks,
        "on": [step("f1", "high", 0, 2000), step("f2", "mid", 1500, 3000), step("f3", "low", 3500, 3500)],
        "looks": {"all": {
            "living_spot_1": {"off": True},
            "living_spot_2": {"bri": 8, "kelvin": 2200},
            "reading_lamp": {"bri": 18, "kelvin": 2200},
            "arc_lamp": {"bri": 14, "rgb": [255, 122, 48]},
            "sofa_strip": {"bri": 35, "rgb": [255, 96, 40]},
            "tv_strip": {"bri": 40, "rgb": [66, 92, 255]},
        }},
    }  # fmt: skip
    return [arriving, film]


async def evening_there(home: Home) -> None:
    """A time zone in which it is evening right now, and a sun that fits to it."""
    ahead = (EVENING - datetime.now(UTC).hour + 11) % 24 - 11
    # the names of these zones count the other way round
    home.zone = f"Etc/GMT{-ahead:+d}"
    await home.ask("config/core/update", time_zone=home.zone, longitude=ahead * 15, external_url=f"https://{HOST}")


async def set_up(home: Home) -> None:
    """TARS with everything that makes sense in this house, saved but not yet started."""
    await evening_there(home)
    # the history ends with what is shown now
    await home.call("demo_home.set", {"device": "bathroom_air", "humidity": 71})
    await home.call("demo_home.past")
    flow = await home.post("/api/config/config_entries/flow", {"handler": "tars"})
    await home.post(f"/api/config/config_entries/flow/{flow['flow_id']}", {})

    home.real = {}
    for device in (await home.ask("tars/get"))["inventory"]["devices"]:
        key = device["entities"]["main"].partition(".")[2]
        home.real[key.removesuffix("_temperature") if device["kind"] == "air" else key] = device["id"]

    def real(value):
        if isinstance(value, dict):
            return {home.real.get(key, key): real(item) for key, item in value.items()}
        if isinstance(value, list):
            return [real(item) for item in value]
        return home.real.get(value, value) if isinstance(value, str) else value

    settings = json.loads(SHARED.read_text(encoding="utf-8"))
    settings["language"], settings["backup"] = home.lang, False
    names = {place["id"]: place["name"][home.lang] for part in ("floors", "areas") for place in home.plan[part]}
    for place in settings["floors"] + settings["rooms"]:
        place["name"] = names[place["id"]]
    for room in settings["rooms"]:
        for group in room.get("groups", []):
            group["name"] = home.words["corner"]
    for lamp, at in PLACES.items():
        settings["devices"][lamp]["at"] = at
    settings["house"]["modes"]["guests"] = True
    wanted = {"motion", "evening", "follow", "wake", "timer", "climate", "simulation", "guard", "choreo", "guests"}
    settings["features"] = {name: name in wanted for name in settings["features"]} | dict.fromkeys(wanted, True)
    settings["options"]["choreo"]["moments"] = moments(home.words)
    settings["options"]["guests"] = {"rooms": ["study"], "shared": ["bathroom"], "open": {}, "wifi": ""}
    await home.ask("tars/save", settings=real(settings), revision=0)


async def light(home: Home, lamp: str, percent: int, **colour) -> None:
    await home.call("light.turn_on", {"entity_id": f"light.{lamp}", "brightness_pct": percent, **colour})


async def stage(home: Home) -> None:
    """An ordinary evening: dinner is over, the living room is in use, somebody stays for the night."""
    made = await home.ask("tars/guests/invite", room="study", days=2, names=["Kim"], known=[], shared=["bathroom"])
    code = (await home.ask("tars/guests/code", visit=made["visit"]))["url"].partition("#c=")[2]
    home.guest = Guest(home)
    [person] = (await home.guest.post("connect", code=code, language=home.lang))["people"]
    await home.guest.post("connect", code=code, person=person["id"])
    await home.guest.post("do", what="scene", value="cosy")

    await home.call("demo_home.set", {"device": "living_presence", "occupied": True, "lux": 14})
    await home.call("demo_home.set", {"device": "kitchen_motion", "motion": True, "lux": 30})
    await light(home, "sofa_strip", 55, rgb_color=[255, 128, 46])
    await light(home, "tv_strip", 40, rgb_color=[126, 92, 255])
    await light(home, "reading_lamp", 70, color_temp_kelvin=2700)
    await light(home, "arc_lamp", 45, color_temp_kelvin=2200)
    await light(home, "living_spot_2", 30, color_temp_kelvin=2400)
    for pendant in ("pendant_1", "pendant_2"):
        await light(home, pendant, 60, color_temp_kelvin=2400)
    for spot in ("kitchen_spot_1", "kitchen_spot_2"):
        await light(home, spot, 45, color_temp_kelvin=2700)
    await light(home, "kitchen_counter", 55)
    # what was just switched counts as "by hand" after two seconds. Nobody wants to read that in the pictures.
    await asyncio.sleep(5)
    await home.call("tars.release")
    await home.read_messages()
    await asyncio.sleep(3)


# --------------------------------------------------------------------------- the browser


DEEP = """
window.__all = (selector) => {
  const found = [], walk = (root) => { for (const el of root.querySelectorAll("*")) { if (el.matches(selector)) found.push(el); if (el.shadowRoot) walk(el.shadowRoot); } };
  walk(document); return found;
};
window.__moving = () => {
  const roots = [document, ...window.__all("*").filter((el) => el.shadowRoot).map((el) => el.shadowRoot)];
  return roots.flatMap((r) => r.getAnimations()).filter((a) => a.playState === "running" && a.effect?.getComputedTiming().endTime !== Infinity).length;
};
"""


class Tab:
    def __init__(self, chrome: Chrome, target: dict, ws) -> None:
        self.chrome, self.target, self.ws = chrome, target, ws
        self.number, self.waiting, self.tasks = 0, {}, set()
        self.guest: Guest | None = None
        self.reader = asyncio.create_task(self.read())

    async def read(self) -> None:
        async for message in self.ws:
            answer = json.loads(message.data)
            if "id" in answer:
                self.waiting.pop(answer["id"]).set_result(answer)
            elif answer.get("method") == "Fetch.requestPaused":
                task = asyncio.create_task(self.answer(answer["params"]))
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)

    async def send(self, method: str, **params) -> dict:
        self.number += 1
        future = self.waiting[self.number] = asyncio.get_running_loop().create_future()
        await self.ws.send_json({"id": self.number, "method": method, "params": params})
        answer = await asyncio.wait_for(future, 60)
        if "error" in answer:
            raise RuntimeError(f"{method}: {answer['error']}")
        return answer["result"]

    async def answer(self, paused: dict) -> None:
        """A request of the guest page: passed on to the test home, as a proxy would."""
        request = paused["request"]
        path = "/" + request["url"].split("/", 3)[3].partition("#")[0]
        body = request.get("postData")
        status, headers, content = await self.guest.ask(request["method"], path, body and body.encode())
        skip = {"content-length", "content-encoding", "transfer-encoding", "set-cookie", "connection"}
        await self.send(
            "Fetch.fulfillRequest",
            requestId=paused["requestId"],
            responseCode=status,
            responseHeaders=[{"name": k, "value": v} for k, v in headers.items() if k.lower() not in skip],
            body=base64.b64encode(content).decode(),
        )

    async def js(self, expression: str):
        answer = await self.send("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in answer:
            raise RuntimeError(f"in the page: {answer['exceptionDetails'].get('exception', {}).get('description')} {expression[:80]}")
        return answer["result"].get("value")

    async def wait(self, expression: str, seconds: float = 40) -> None:
        deadline = time.monotonic() + seconds
        while True:
            try:
                if await self.js(expression):
                    return
            except RuntimeError:
                pass  # the page is just being replaced
            if time.monotonic() > deadline:
                raise RuntimeError(f"the page never showed: {expression}")
            await asyncio.sleep(0.2)

    async def settle(self, rest: float = 2.0) -> None:
        """Until fonts are there and everything that came in has arrived."""
        await self.js("document.fonts.ready.then(() => true)")
        await asyncio.sleep(0.5)
        await self.wait("window.__moving() === 0", 30)
        await asyncio.sleep(rest)
        await self.wait("window.__moving() === 0", 30)

    async def size(self, width: int, height: int, mobile: bool) -> None:
        await self.send(
            "Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2, mobile=mobile
        )

    async def tap(self, selector: str, text: str = "") -> None:
        """A real tap in the middle of the first element that matches and says this."""
        found = f"window.__all({json.dumps(selector)}).find((el) => el.textContent.includes({json.dumps(text)}))"
        await self.wait(f"!!({found})")
        await self.js(f"({found}).scrollIntoView({{block: 'nearest'}})")
        box = await self.js(f"(() => {{ const r = ({found}).getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }})()")
        for kind in ("mousePressed", "mouseReleased"):
            await self.send("Input.dispatchMouseEvent", type=kind, x=box[0], y=box[1], button="left", clickCount=1)
        # nothing should look pointed at
        await self.send("Input.dispatchMouseEvent", type="mouseMoved", x=1, y=1)

    async def close(self) -> None:
        self.reader.cancel()
        await self.ws.close()
        async with self.chrome.session.get(f"{self.chrome.url}/json/close/{self.target['id']}"):
            pass


class Chrome:
    def __init__(self) -> None:
        wanted = [os.environ["CHROME"]] if os.environ.get("CHROME") else CHROMES
        self.binary = next((found for name in wanted if (found := shutil.which(name))), None)
        if not self.binary:
            sys.exit("Google Chrome or Chromium is needed, or name it in CHROME")

    async def __aenter__(self) -> Chrome:
        import aiohttp

        self.profile = Path(tempfile.mkdtemp(prefix="tars-pictures-chrome-"))
        self.process = subprocess.Popen(
            [self.binary, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.profile}",
             "--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-sync",
             "--disable-component-update", "--disable-extensions", "--use-mock-keychain", "--password-store=basic",
             "--hide-scrollbars", "--mute-audio", "--lang=en-GB",
             # nothing but this computer
             "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", "about:blank"],  # fmt: skip
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        port = self.profile / "DevToolsActivePort"
        deadline = time.monotonic() + 30
        while not (port.is_file() and "\n" in port.read_text()):
            if self.process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Chrome did not start")
            await asyncio.sleep(0.1)
        self.url = f"http://127.0.0.1:{port.read_text().split()[0]}"
        self.session = aiohttp.ClientSession()
        return self

    async def __aexit__(self, *_) -> None:
        await self.session.close()
        self.process.terminate()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        shutil.rmtree(self.profile, ignore_errors=True)

    async def tab(self) -> Tab:
        async with self.session.put(f"{self.url}/json/new?about:blank") as answer:
            target = await answer.json(content_type=None)
        tab = Tab(self, target, await self.session.ws_connect(target["webSocketDebuggerUrl"], max_msg_size=0))
        await tab.send("Page.enable")
        await tab.send("Page.addScriptToEvaluateOnNewDocument", source=DEEP)
        return tab


# --------------------------------------------------------------------------- the pictures


async def open_panel(chrome: Chrome, home: Home, path: str, size: tuple[int, int], element: str) -> Tab:
    """A page of TARS inside Home Assistant, signed in without typing, `size` large without the bar on the left."""
    tab = await chrome.tab()
    phone = size[0] < 700
    width, height = size
    await tab.size(width, height, phone)
    if phone:
        await tab.send("Emulation.setTouchEmulationEnabled", enabled=True)
        await tab.send("Emulation.setUserAgentOverride", userAgent=IPHONE, acceptLanguage=home.words["browser"])
    await tab.send("Emulation.setTimezoneOverride", timezoneId=home.zone)
    tokens = {
        "access_token": home.login["token"], "token_type": "Bearer", "refresh_token": "", "expires_in": 864_000,
        "hassUrl": home.url, "clientId": f"{home.url}/", "expires": int((time.time() + 864_000) * 1000),
    }  # fmt: skip
    await tab.send(
        "Page.addScriptToEvaluateOnNewDocument",
        source=f"if (location.origin === {json.dumps(home.url)}) {{"
        f"localStorage.setItem('hassTokens', {json.dumps(json.dumps(tokens))});"
        f"localStorage.setItem('selectedLanguage', JSON.stringify('{home.lang}')); }}",
    )
    await tab.send("Page.navigate", url=home.url + path)
    await tab.wait(f"window.__all({json.dumps(element)}).length > 0")
    await tab.settle()
    # the bar of Home Assistant takes some width: make the window that much wider
    left = await tab.js(f"Math.round(window.__all({json.dumps(element)})[0].getBoundingClientRect().x)")
    if left:
        await tab.size(width + left, height, phone)
        await tab.settle()
    tab.element = element
    return tab


async def shot(tab: Tab, clip: dict | None = None):
    """What the tab shows now, or a part of it."""
    from PIL import Image

    taken = await tab.send("Page.captureScreenshot", format="png", **({"clip": {"scale": 1} | clip} if clip else {}))
    return Image.open(io.BytesIO(base64.b64decode(taken["data"])))


async def around(tab: Tab, *selectors: str) -> dict:
    """The part of the page that holds the first element of each of these."""
    # a page that is just being replaced has no size for a moment
    await tab.wait(f"{json.dumps(selectors)}.every((s) => window.__all(s)[0]?.getBoundingClientRect().width > 0)")
    x, y, right, bottom = await tab.js(
        f"(() => {{ const all = {json.dumps(selectors)}.map((s) => window.__all(s)[0].getBoundingClientRect());"
        "return [Math.min(...all.map((r) => r.x)), Math.min(...all.map((r) => r.y)),"
        "Math.min(innerWidth, ...[Math.max(...all.map((r) => r.right))]), Math.min(innerHeight, ...[Math.max(...all.map((r) => r.bottom))])]; })()"
    )
    return {"x": x, "y": y, "width": right - x, "height": bottom - y}


def save(image, out: Path, name: str) -> None:
    from PIL import Image

    for quality, scale in ((90, 1), (84, 1), (76, 1), (68, 1), (80, 0.75), (70, 0.66)):
        sized = image if scale == 1 else image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
        data = io.BytesIO()
        sized.save(data, "WEBP", quality=quality, method=6)
        if data.tell() < LARGEST:
            break
    else:
        raise RuntimeError(f"{name} stays larger than {LARGEST} bytes")
    (out / f"{name}.webp").write_bytes(data.getvalue())
    print(f"{out.name}/{name}.webp  {sized.width}x{sized.height}  {data.tell() // 1000} kB")


def data_url(image) -> str:
    held = io.BytesIO()
    image.save(held, "PNG")
    return f"data:image/png;base64,{base64.b64encode(held.getvalue()).decode()}"


async def compose(chrome: Chrome, size: tuple[int, int], style: str, body: str):
    """Several pictures and a few words as one picture. Where nothing is, one can see through it."""
    font = base64.b64encode(FONT.read_bytes()).decode()
    page = f"""<style>
      @font-face {{ font-family: G; src: url(data:font/woff2;base64,{font}); font-weight: 100 900; }}
      * {{ margin: 0; box-sizing: border-box; }} img {{ display: block; }}
      body {{ width: {size[0]}px; height: {size[1]}px; overflow: hidden; position: relative; font-family: G; }}
      {style}
    </style><body>{body}</body>"""
    tab = await chrome.tab()
    tab.element = ""
    try:
        await tab.size(*size, False)
        await tab.send("Emulation.setDefaultBackgroundColorOverride", color={"r": 0, "g": 0, "b": 0, "a": 0})
        await tab.js(f"document.documentElement.innerHTML = {json.dumps(page)}, true")
        await tab.js("Promise.all([document.fonts.load('500 20px G'), ...[...document.images].map((i) => i.decode())]).then(() => true)")
        return await shot(tab)
    finally:
        await tab.close()


# All pictures of the README belong together. Each is 1600 wide here and 900 there, so that corners, words and distances have
# the same size in every one of them. One ground, one grid, nothing covers anything, nothing is cut off, one line of words for
# each. Corners and gaps are clear, so that it looks the same on a light and on a dark page: no shadow leaves its field. A page is always shown on its device, with the words above it. Sand is the light of the guest, and only of the guest.
WIDTH, EDGE, GAP, WORDS_AT, TOP = 1600, 56, 24, 48, 168
CALM = """
  .field { position: absolute; overflow: hidden; border-radius: 32px; background: radial-gradient(120% 110% at 0 100%, #4a3018 0, #2a2018 38%, #1d1b18 70%); }
  .field.sand { background: #e9dcc8; }
  .at { position: absolute; }
  .words b { display: block; font-weight: 500; font-size: 28px; letter-spacing: -.015em; color: #f6f1ea; }
  .words span { display: block; margin-top: 6px; font-size: 21px; color: #f6f1ea99; }
  .sand .words b { color: #241a10; } .sand .words span { color: #241a10a6; }
  .tablet, .phone { background: #0b0a0a; box-shadow: 0 0 0 1.5px #5b554d, 0 30px 60px -20px #000000b0; }
  .tablet { border-radius: 20px; padding: 7px; } .tablet img { border-radius: 14px; width: 100%; }
  .phone { width: 406px; height: 860px; border-radius: 62px; padding: 8px; transform-origin: 0 0; }
  .glass { position: relative; width: 390px; height: 844px; border-radius: 54px; overflow: hidden; background: #1b1a18; }
  .glass img { position: absolute; left: 0; top: 50px; width: 390px; } .glass img.above { top: 0; height: 51px; }
  .bar { position: absolute; inset: 0 0 auto; height: 50px; padding: 6px 30px 0 44px; display: flex; justify-content: space-between;
    align-items: center; color: #f6f1ea; font-size: 16px; font-weight: 600; }
  .lens { position: absolute; left: 139px; top: 12px; width: 112px; height: 32px; border-radius: 16px; background: #000; }
  .grip { position: absolute; left: 128px; bottom: 8px; width: 134px; height: 5px; border-radius: 3px; background: #f6f1eacc; }
"""
SIGNS = """<svg viewBox="0 0 66 14" width="66" height="14" fill="#f6f1ea"><rect y="8" width="3" height="5" rx="1"/>
  <rect x="5" y="6" width="3" height="7" rx="1"/><rect x="10" y="3.5" width="3" height="9.5" rx="1"/><rect x="15" y="1" width="3" height="12" rx="1"/>
  <path d="M31.5 2.2c2.7 0 5.2 1 7 2.8l-1.4 1.5a8 8 0 0 0-11.2 0L24.5 5c1.8-1.8 4.3-2.8 7-2.8m0 4c1.6 0 3.1.6 4.2 1.7l-1.5 1.5a3.9 3.9 0 0 0-5.4 0L27.3 7.9a6 6 0 0 1 4.2-1.7m0 4 1.7 1.1-1.7 1.9-1.7-1.9z"/>
  <rect x="43.5" y="1.5" width="19" height="11" rx="3.2" fill="none" stroke="#f6f1ea" stroke-opacity=".5"/><rect x="45" y="3" width="14" height="8" rx="1.9"/>
  <rect x="63.7" y="5" width="1.5" height="4" rx=".7" opacity=".5"/></svg>"""
# how high a phone is for its width
TALL = 860 / 406


def tablet(image, width: int) -> str:
    return f'<div class="tablet" style="width:{width}px"><img src="{data_url(image)}"></div>'


def phone(image, width: int, clock: str) -> str:
    from PIL import Image

    # behind the clock the light of the page goes on, or there would be an edge. So few pixels, that no grain becomes a stripe
    above = image.crop((0, 0, image.width, 8)).resize((26, 1), Image.BOX)
    return (
        f'<div class="phone" style="transform:scale({width / 406})"><div class="glass"><img class="above" src="{data_url(above)}">'
        f'<div class="bar">{clock}{SIGNS}</div><div class="lens"></div><img src="{data_url(image)}"><div class="grip"></div></div></div>'
    )


def words_of(said: tuple[str, str]) -> str:
    return f'<div class="words"><b>{said[0]}</b><span>{said[1]}</span></div>'


def tall(image, width: int) -> int:
    """How high a tablet of this width is with this page on it."""
    return round((width - 14) * image.height / image.width) + 14


def standing(left: int, said: tuple[str, str], device: str) -> str:
    """A device, and its words above it."""
    return (
        f'<div class="at" style="left:{left}px;top:{WORDS_AT}px">{words_of(said)}</div>'
        f'<div class="at" style="left:{left}px;top:{TOP}px">{device}</div>'
    )


def field(left: int, width: int, height: int, inside: str, light: str = "") -> str:
    return f'<div class="field {light}" style="left:{left}px;top:0;width:{width}px;height:{height}px">{inside}</div>'


async def title_picture(chrome: Chrome, home: Home, wide, guest, clock: str):
    """Two fields: the whole home for those who live there, and beside it, in another light, what a guest has of it."""
    # both devices are equally high, and the field of the guest has a little more air at the sides
    large = next(w for w in range(1200, 700, -1) if w + tall(wide, w) / TALL + 4 * EDGE + GAP + 60 <= WIDTH)
    small, first = round(tall(wide, large) / TALL), large + 2 * EDGE
    second = WIDTH - GAP - first
    whole = TOP + tall(wide, large) + EDGE
    body = field(0, first, whole, standing(EDGE, home.words["home"], tablet(wide, large))) + field(
        first + GAP, second, whole, standing((second - small) // 2, home.words["guest"], phone(guest, small, clock)), "sand"
    )
    return await compose(chrome, (WIDTH, whole), CALM, body)


async def phones_picture(chrome: Chrome, home: Home, overview, room, guest, clock: str):
    """Three phones: two of those who live there, and in their own light the one of a guest."""
    small = (WIDTH - GAP - 5 * EDGE) // 3
    first, second, whole = 2 * small + 3 * EDGE, small + 2 * EDGE, TOP + round(small * TALL) + EDGE
    body = field(
        0, first, whole,
        standing(EDGE, home.words["overview"], phone(overview, small, clock))
        + standing(2 * EDGE + small, home.words["room"], phone(room, small, clock)),
    ) + field(first + GAP, second, whole, standing(EDGE, home.words["guest"], phone(guest, small, clock)), "sand")  # fmt: skip
    return await compose(chrome, (WIDTH, whole), CALM, body)


async def code_picture(chrome: Chrome, home: Home, code, guest, clock: str):
    """How a guest gets in: the code on one phone, and in the light of the guest their room on the other."""
    small, half = 360, (WIDTH - GAP) // 2
    left, whole = (half - small) // 2, TOP + round(small * TALL) + EDGE
    body = field(0, half, whole, standing(left, home.words["code"], phone(code, small, clock))) + field(
        half + GAP, half, whole, standing(left, home.words["scan"], phone(guest, small, clock)), "sand"
    )
    return await compose(chrome, (WIDTH, whole), CALM, body)


async def tablet_picture(chrome: Chrome, said: tuple[str, str], page):
    """One page on a tablet."""
    large = WIDTH - 2 * EDGE
    whole = TOP + tall(page, large) + EDGE
    return await compose(chrome, (WIDTH, whole), CALM, field(0, WIDTH, whole, standing(EDGE, said, tablet(page, large))))


async def pair_picture(chrome: Chrome, wide, said: tuple[str, str], held, beside: tuple[str, str], clock: str):
    """A page on a tablet, and one of it on a phone that is equally high."""
    large = next(w for w in range(1300, 700, -1) if w + tall(wide, w) / TALL + 3 * EDGE <= WIDTH)
    small, whole = round(tall(wide, large) / TALL), TOP + tall(wide, large) + EDGE
    body = standing(EDGE, said, tablet(wide, large)) + standing(WIDTH - EDGE - small, beside, phone(held, small, clock))
    return await compose(chrome, (WIDTH, whole), CALM, field(0, WIDTH, whole, body))


class Film:
    """A picture that moves: the tablet stays, and only the page on it changes."""

    WIDE = 1280

    def __init__(self, ground, page: tuple[int, int]) -> None:
        from PIL import Image, ImageDraw

        self.inner = (WIDTH - 2 * EDGE - 14, round((WIDTH - 2 * EDGE - 14) * page[1] / page[0]))
        self.ground = ground.resize((WIDTH, ground.height * WIDTH // ground.width), Image.LANCZOS)
        mask = Image.new("L", (self.inner[0] * 4, self.inner[1] * 4), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), 14 * 4, fill=255)
        self.mask = mask.resize(self.inner, Image.LANCZOS)
        self.frames: list = []

    @classmethod
    async def on(cls, chrome: Chrome, said: tuple[str, str], page: tuple[int, int]) -> Film:
        from PIL import Image

        return cls(await tablet_picture(chrome, said, Image.new("RGB", page, "#1b1a18")), page)

    def add(self, page) -> None:
        from PIL import Image

        whole = self.ground.copy()
        whole.paste(page.convert("RGB").resize(self.inner, Image.LANCZOS), (EDGE + 7, TOP + 7), self.mask)
        self.frames.append(whole.resize((self.WIDE, round(whole.height * self.WIDE / whole.width)), Image.LANCZOS))

    def save(self, out: Path, name: str, times: list[int]) -> None:
        """`times`: how long each frame stays, in thousandths of a second."""
        first, *others = self.frames
        # below 72 one sees patches in soft light, because only what has changed is kept of a frame
        for quality in (88, 84, 80, 76, 72):
            data = io.BytesIO()
            first.save(data, "WEBP", save_all=True, append_images=others, duration=times, loop=0, quality=quality, method=4)
            if data.tell() < LARGEST_FILM:
                break
        else:
            raise RuntimeError(f"{name} stays larger than {LARGEST_FILM} bytes")
        (out / f"{name}.webp").write_bytes(data.getvalue())
        print(f"{out.name}/{name}.webp  {first.width}x{first.height}  {len(times)} frames in {sum(times) / 1000:.1f} s  "
              f"quality {quality}  {data.tell() // 1000} kB")  # fmt: skip


async def moment_film(chrome: Chrome, home: Home, out: Path) -> None:
    """A light moment from its beginning to its end, on the page where people put it together."""
    film = await Film.on(chrome, home.words["evening"], FILM)
    tab = await open_panel(chrome, home, "/tars-settings", FILM, "tars-panel")
    try:
        await tab.wait("window.__all('tars-settings').length > 0")
        await tab.js(
            "window.__all('tars-settings')[0].dispatchEvent("
            "new CustomEvent('show', {detail: {page: 'moments', moment: 'film'}}))"
        )
        await tab.wait("window.__all('tars-moment-line').length > 0")
        await tab.settle()
        clip = await around(tab, tab.element)
        end, beat = await tab.js("window.__all('tars-moment-pic')[0].length"), 1000 // FRAMES
        for at in range(0, int(end) + beat, beat):
            await tab.js(f"(async () => {{ const e = window.__all('tars-moment')[0]; e.seek({at}); await e.updateComplete;"
                         "await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))); })()")  # fmt: skip
            film.add(await shot(tab, clip))
    finally:
        await tab.close()
    # a moment to look at the room before it begins and after it has ended
    film.save(out, "film", [1500] + [beat] * (len(film.frames) - 2) + [3000])


async def shared_picture(chrome: Chrome, home: Home, wide, guest, clock: str):
    """The one for shared links, often seen as small as a stamp: the claim, the home, and beside it what a guest has of it."""
    width, height, edge, small = 1280, 640, 56, 236
    second = small + 2 * 50
    first = width - second
    large = first - 3 * edge - 322
    high = round((large - 14) * wide.height / wide.width) + 14
    # up to the edge: a JPG has no corners one can see through, and whoever shows it rounds them
    style = CALM + """
      .field { border-radius: 0; }
      header { position: absolute; color: #f6f1ea; } header b { display: block; font-weight: 500; font-size: 22px; letter-spacing: .18em; }
      h1 { margin-top: 20px; font-weight: 500; font-size: 47px; line-height: 1.1; letter-spacing: -.03em; text-wrap: balance; } h1 br { display: none; }
      header p { margin-top: 20px; font-size: 23px; color: #f6f1eaa6; }"""
    body = f"""<div class="field" style="left:0;top:0;width:{first}px;height:{height}px">
        <header style="left:{edge}px;top:50%;width:322px;transform:translateY(-50%)"><b>TARS</b><h1>{home.words["claim"].replace("<br>", " ")}</h1><p>{home.words["for"]}</p></header>
        <div class="at" style="left:{first - edge - large}px;top:{(height - high) // 2}px">{tablet(wide, large)}</div></div>
      <div class="field sand" style="left:{first}px;top:0;width:{second}px;height:{height}px">
        <div class="at" style="left:{(second - small) // 2}px;top:{(height - round(small * TALL)) // 2}px">{phone(guest, small, clock)}</div></div>"""
    return await compose(chrome, (width, height), style, body)


# --------------------------------------------------------------------------- the cover pictures


# which light each one is shown in, so that all of them together show the whole day: when, and with which lamps
COVERS = {
    "mountains": ("dark", "warm"), "sea": ("dusk", "warm"), "forest": ("day", "warm"),
    "dunes": ("dusk", "warm"), "aurora": ("dark", "off"), "door": ("day", "warm"),
    "flow": ("dark", "colour"), "arc": ("day", "warm"), "lights": ("dusk", "colour"),
}  # fmt: skip
LAMPS = {
    "warm": (["rgb(240 163 94)", "rgb(233 143 74)", "", "rgb(255 191 128)", "", "rgb(255 170 104)"], "#9a5f33", "#83492f"),
    "colour": (["rgb(240 163 94)", "rgb(224 105 154)", "rgb(255 191 128)", "", "rgb(95 143 224)", "rgb(240 163 94)", "", "rgb(88 184 154)"], "#8f5636", "#7a3f52"),
    "off": ([""] * 6, "#33406f", "#262f58"),
}  # fmt: skip


async def look(home: Home, picture: str) -> None:
    now = await home.ask("tars/get")
    now["settings"]["look"] = {"picture": picture, "animals": True}
    await home.ask("tars/save", settings=now["settings"], revision=now["revision"])


async def features(home: Home, **wanted: bool) -> None:
    now = await home.ask("tars/get")
    now["settings"]["features"] |= wanted
    await home.ask("tars/save", settings=now["settings"], revision=now["revision"])


async def dark(home: Home) -> None:
    await home.call("light.turn_off", {"entity_id": "all"})
    await home.call("switch.turn_off", {"entity_id": "switch.terrace_string_lights"})


async def turn_sky(home: Home, hour: int, height: float) -> None:
    """Another time of the day: what the clock at home says, and how high the sun still stands there, in degrees."""
    now = datetime.now(UTC)
    ahead = (hour - now.hour + 11) % 24 - 11
    home.zone = f"Etc/GMT{-ahead:+d}"
    north, tilt = math.radians(48), math.radians(-23.44 * math.cos(math.tau * (now.timetuple().tm_yday + 10) / 365))
    side = (math.sin(math.radians(height)) - math.sin(north) * math.sin(tilt)) / (math.cos(north) * math.cos(tilt))
    turned = math.degrees(math.acos(max(-1.0, min(1.0, side))))
    east = (turned - (now.hour + now.minute / 60 - 12) * 15 + 180) % 360 - 180
    await home.ask("config/core/update", time_zone=home.zone, latitude=48.0, longitude=round(east, 3))
    await asyncio.sleep(2)


async def covers_picture(chrome: Chrome, home: Home):
    """All of them beside each other, each drawn by the interface itself."""
    size = (480, 317)
    tab = await open_panel(chrome, home, "/tars", (1600, 1100), "tars-app")
    try:
        looks = [
            {"picture": name, "sky": sky, "animals": True, "snow": None, "away": False, "rooms": LAMPS[lamps][0], "air": LAMPS[lamps][1:],
             "way": {"up": sky != "dark", "k": 0.62, "marks": [[0.87, "#ffb067"]]}}
            for name, (sky, lamps) in COVERS.items()
        ]  # fmt: skip
        await tab.js(f"""(() => {{
          const all = document.createElement('div'); all.id = 'covers';
          all.style.cssText = 'position:fixed;inset:0;z-index:99999;background:#1b1a18;display:grid;grid-template-columns:repeat(3,{size[0]}px);gap:20px;align-content:start';
          for (const {{ air, ...look }} of {json.dumps(looks)}) {{
            const el = document.createElement('tars-scenery'); el.look = look;
            el.style.cssText = `position:relative;width:{size[0]}px;height:{size[1]}px;background:#1b1a18;--sky-a:${{air[0]}};--sky-b:${{air[1]}}`; all.append(el);
          }}
          document.body.append(all); }})()""")
        # until the whale is up, the wolf looks at the moon, and the waves have found something to think about
        await asyncio.sleep(5)
        shown = await shot(tab)
        across = 2 * (size[0] + 20)
        tiles = [
            shown.crop((n % 3 * across, n // 3 * 2 * (size[1] + 20), n % 3 * across + 2 * size[0], n // 3 * 2 * (size[1] + 20) + 2 * size[1]))
            for n in range(len(COVERS))
        ]
    finally:
        await tab.close()
    width, edge, gap, below = 1600, 56, 32, 92
    large = (width - 2 * edge - 2 * gap) // 3
    high = round(large * size[1] / size[0])
    style = CALM + """
      .cover { overflow: hidden; border-radius: 22px; background: #1b1a18; box-shadow: 0 0 0 1.5px #ffffff14, 0 24px 44px -22px #000000b0; } .cover img { width: 100%; }
      .words b { font-size: 26px; } .words span { margin-top: 2px; font-size: 20px; }"""
    body = '<div class="field" style="inset:0"></div>' + "".join(
        f'<div class="at cover" style="left:{edge + n % 3 * (large + gap)}px;top:{edge + n // 3 * (high + below + gap)}px;width:{large}px;height:{high}px">'
        f'<img src="{data_url(tile)}"></div>'
        f'<div class="at" style="left:{edge + n % 3 * (large + gap) + 4}px;top:{edge + n // 3 * (high + below + gap) + high + 18}px">{words_of(home.words["covers"][name])}</div>'
        for n, (name, tile) in enumerate(zip(COVERS, tiles, strict=True))
    )
    return await compose(chrome, (width, 2 * edge + 3 * (high + below) + 2 * gap - 14), style, body)


async def moment(chrome: Chrome, home: Home):
    """The large statement on the left, as it looks right now."""
    tab = await open_panel(chrome, home, "/tars", WIDE, "tars-app")
    try:
        await asyncio.sleep(3)
        return (await shot(tab, await around(tab, ".left"))).convert("RGB")
    finally:
        await tab.close()


async def moments_picture(chrome: Chrome, home: Home):
    """One picture at four times. Nothing is staged in the picture itself: only the home, its clock, the sun and the weather are."""
    await look(home, "forest")
    shown = []
    await dark(home)
    await turn_sky(home, 14, 15)
    shown.append(await moment(chrome, home))
    await turn_sky(home, 18, 1)
    await evening_lamps(home)
    shown.append(await moment(chrome, home))
    await turn_sky(home, 23, -30)
    await dark(home)
    await asyncio.sleep(3)
    shown.append(await moment(chrome, home))
    await home.call("demo_home.set", {"device": "weather", "condition": "snowy"})
    await turn_sky(home, 15, 12)
    await light(home, "desk_lamp", 80, color_temp_kelvin=4500)
    for lamp in ("kitchen_spot_1", "kitchen_spot_2"):
        await light(home, lamp, 80, color_temp_kelvin=5000)
    await asyncio.sleep(3)
    shown.append(await moment(chrome, home))
    await home.call("demo_home.set", {"device": "weather", "condition": "cloudy"})
    width, edge, gap = 1600, 56, 32
    large = (width - 2 * edge - 3 * gap) // 4
    high = round(large * shown[0].height / shown[0].width)
    style = CALM + " .page { border-radius: 26px; overflow: hidden; box-shadow: 0 0 0 1.5px #ffffff1f, 0 30px 60px -24px #000000b0; } .page img { width: 100%; } .words b { font-size: 27px; } .words span { font-size: 20px; }"
    body = '<div class="field" style="inset:0"></div>' + "".join(
        f'<div class="at page" style="left:{edge + n * (large + gap)}px;top:{edge}px;width:{large}px;height:{high}px"><img src="{data_url(image)}"></div>'
        f'<div class="at" style="left:{edge + n * (large + gap)}px;width:{large}px;top:{edge + high + 28}px">{words_of(said)}</div>'
        for n, (image, said) in enumerate(zip(shown, home.words["moments"], strict=True))
    )
    return await compose(chrome, (width, edge + high + 28 + 66 + edge), style, body)


async def evening_lamps(home: Home) -> None:
    await light(home, "reading_lamp", 70, color_temp_kelvin=2700)
    await light(home, "arc_lamp", 45, color_temp_kelvin=2200)
    for lamp in ("pendant_1", "pendant_2"):
        await light(home, lamp, 60, color_temp_kelvin=2400)
    for lamp in ("kitchen_spot_1", "kitchen_spot_2"):
        await light(home, lamp, 45, color_temp_kelvin=2700)
    await light(home, "bedside_left", 40, color_temp_kelvin=2200)
    await asyncio.sleep(3)


async def live_film(chrome: Chrome, home: Home, out: Path) -> None:
    """Room after room gets light, and the picture shows it at once. Filmed as it happens, not put together."""
    await look(home, "lights")
    await features(home, motion=False, follow=False, evening=False, simulation=False)
    await turn_sky(home, 20, -12)
    await dark(home)
    # what the pictures before have switched is not by hand any more
    await asyncio.sleep(3)
    await home.call("tars.release")
    await asyncio.sleep(1)
    film = await Film.on(chrome, home.words["live"], WIDE)
    tab = await open_panel(chrome, home, "/tars", WIDE, "tars-app")
    try:
        await tab.settle(4)
        clip = await around(tab, tab.element)

        async def story() -> None:
            await asyncio.sleep(1.2)
            for lamps, colour in (
                (("reading_lamp", "arc_lamp"), {"color_temp_kelvin": 2200}),
                (("pendant_1", "pendant_2"), {"rgb_color": [255, 128, 84]}),
                (("kitchen_spot_1", "kitchen_spot_2"), {"color_temp_kelvin": 3600}),
                (("study_ceiling",), {"rgb_color": [255, 92, 138]}),
                (("terrace_wall",), {"rgb_color": [96, 132, 255]}),
            ):
                await asyncio.gather(*(home.call("light.turn_on", {"entity_id": f"light.{lamp}", "brightness_pct": 70, **colour}) for lamp in lamps))
                await asyncio.sleep(1.15)
            await asyncio.sleep(1.6)
            await dark(home)
            await asyncio.sleep(1.9)

        told, frames, times = asyncio.create_task(story()), [], []
        while not told.done():
            began = time.monotonic()
            frames.append(await shot(tab, clip | {"width": WIDE[0], "scale": 0.5}))
            times.append(began)
            await asyncio.sleep(max(0, 1 / LIVE - (time.monotonic() - began)))
        await told
    finally:
        await tab.close()
    for frame in frames:
        film.add(frame)
    film.save(out, "covers-live", [round((b - a) * 1000) for a, b in zip(times, times[1:], strict=False)] + [600])


async def somebody_comes(home: Home) -> str:
    """Everybody is away, TARS watches, and somebody walks through the hallway. Returns the report."""
    now = await home.ask("tars/get")
    settings = now["settings"]
    rooms = ("hallway", "terrace")
    settings["devices"] |= {home.real[f"{room}_camera"]: {"room": room} for room in rooms}
    settings["features"]["camera"] = True
    settings["options"]["camera"]["cameras"] = [
        {"id": home.real["hallway_camera"], "rooms": ["hallway"]},
        {"id": home.real["terrace_camera"], "rooms": ["terrace"]},
    ]
    settings["options"]["guard"] |= {"sensors": [home.real["hallway_motion"]], "calm": 1}
    await home.ask("tars/save", settings=settings, revision=now["revision"])
    await home.call("switch.turn_on", {"entity_id": "switch.tars_away"})
    # a minute of calm until it watches, and a little more for the seconds before
    for _ in range(15):
        await asyncio.sleep(5)
        await home.ask("get_config")  # or Home Assistant takes this connection for dead
    await home.call("demo_home.set", {"device": "hallway_motion", "motion": True})
    await asyncio.sleep(9)
    await home.call("demo_home.set", {"device": "hallway_motion", "motion": False})
    for _ in range(60):
        [report] = (await home.ask("tars/camera/list", count=1))["reports"]
        if report["takes"][0]["state"] == "there" and "video" in report["takes"][0]:
            return report["id"]
        await asyncio.sleep(1)
    raise RuntimeError("no recording came")


async def page_picture(chrome: Chrome, home: Home, size: tuple[int, int], before=None, path: str = "/tars", element: str = "tars-app"):
    """A page as it looks in this size, to be put into a picture."""
    tab = await open_panel(chrome, home, path, size, element)
    try:
        if before:
            await before(tab)
        await tab.settle()
        return (await shot(tab, await around(tab, tab.element))).convert("RGB")
    finally:
        await tab.close()


async def guest_picture(chrome: Chrome, home: Home):
    """The page of a guest, as far as the scenes, so that nothing is cut in the middle."""
    tab = await chrome.tab()
    tab.guest, tab.element = home.guest, ""
    try:
        await tab.size(*PHONE, True)
        await tab.send("Emulation.setTouchEmulationEnabled", enabled=True)
        await tab.send("Emulation.setUserAgentOverride", userAgent=IPHONE, acceptLanguage=home.words["browser"])
        await tab.send("Emulation.setTimezoneOverride", timezoneId=home.zone)
        await tab.send("Fetch.enable", patterns=[{"urlPattern": f"https://{HOST}/*"}])
        await tab.send("Page.navigate", url=f"https://{HOST}/guest")
        await tab.wait("window.__all('tars-guest').length > 0")
        await tab.settle(3)
        image = (await shot(tab)).convert("RGB")
        end = await tab.js("window.__all('.scenes')[0].getBoundingClientRect().bottom + 6")
        return image.crop((0, 0, image.width, min(image.height, round(end * image.width / PHONE[0]))))
    finally:
        await tab.close()


async def shoot(output: Path, out: Path, only: str, lang: str) -> None:
    out.mkdir(parents=True, exist_ok=True)

    def wanted(name: str) -> bool:
        return any(part in name for part in only.split(","))

    began = time.monotonic()
    home = Home(output, lang)
    try:
        async with home, Chrome() as chrome:
            await set_up(home)

            # before the start: the setup, on its page about rooms
            await home.ask("tars/place", page="rooms", way="self")
            if wanted("setup-rooms"):

                async def looked(tab: Tab) -> None:
                    # first TARS takes a moment to look around
                    await tab.wait("window.__all('.look').length === 0")

                page = await page_picture(chrome, home, WIDE, looked, "/tars-settings", "tars-panel")
                save(await tablet_picture(chrome, home.words["found"], page), out, "setup-rooms")

            await home.ask("tars/start")
            await home.ask("tars/start_page", on=False)
            await home.ask("tars/place", page="rooms")

            await stage(home)
            if wanted("hero"):
                wide = await page_picture(chrome, home, TABLET)
                # at once: the tablet shows the time as well, and both have to say the same
                clock = home.clock()
                guest = await guest_picture(chrome, home)
                save(await title_picture(chrome, home, wide, guest, clock), out, "hero")
            if wanted("guest-code"):

                async def show_code(tab: Tab) -> None:
                    await tab.tap("button", "Kim")
                    # the sheet comes up from below: a tap while it moves would miss
                    await tab.wait("window.__all('tars-sheet').length > 0")
                    await tab.settle()
                    await tab.tap("button", home.words["connect"])
                    await tab.wait("window.__all('tars-sheet svg path').some((p) => (p.getAttribute('d') ?? '').length > 2000)")

                code = await page_picture(chrome, home, HELD, show_code)
                guest = await guest_picture(chrome, home)
                save(await code_picture(chrome, home, code, guest, home.clock()), out, "guest-code")
            if wanted("share"):
                # GitHub takes it only by hand, in the settings of the project, and only as JPG or PNG
                wide = await page_picture(chrome, home, TABLET)
                clock = home.clock()
                image = await shared_picture(chrome, home, wide, await guest_picture(chrome, home), clock)
                image.convert("RGB").resize((1280, 640)).save(out / "share.jpg", quality=88, optimize=True)
                print(f"{out.name}/share.jpg  1280x640")
            if wanted("phones"):
                overview = await page_picture(chrome, home, HELD)
                room = await page_picture(chrome, home, HELD, path="/tars/room/living_room")
                guest = await guest_picture(chrome, home)
                save(await phones_picture(chrome, home, overview, room, guest, home.clock()), out, "phones")
            if wanted("climate"):

                async def open_bathroom(tab: Tab) -> None:
                    await tab.tap("button.row", home.words["bathroom"])
                    await tab.wait("window.__all('tars-sheet').length > 0")
                    await asyncio.sleep(1.5)

                wide = await page_picture(chrome, home, TABLET, path="/tars/climate")
                clock = home.clock()
                held = await page_picture(chrome, home, HELD, open_bathroom, "/tars/climate")
                save(await pair_picture(chrome, wide, home.words["air"], held, home.words["damp"], clock), out, "climate")
            if wanted("film"):
                await moment_film(chrome, home, out)
            if wanted("covers"):
                save(await covers_picture(chrome, home), out, "covers")
            if wanted("covers-moments"):
                save(await moments_picture(chrome, home), out, "covers-moments")
            if wanted("covers-live"):
                await live_film(chrome, home, out)
            if any(wanted(name) for name in ("covers-moments", "covers-live")):
                # back to the evening of all the others
                await look(home, "none")
                await features(home, motion=True, follow=True, evening=True, simulation=True)
                await evening_there(home)
            if wanted("cameras"):
                # the last one: with cameras every other page would look different
                report = await somebody_comes(home)

                async def in_the_middle(tab: Tab) -> None:
                    await tab.wait("window.__all('video')[0]?.readyState >= 3")
                    await tab.js("(() => { const v = window.__all('video')[0]; v.pause(); v.controls = false; v.currentTime = v.duration - 19.6; })()")
                    await asyncio.sleep(1.5)
                    # how much space there is on this computer is nobody's business
                    await tab.js("window.__all('small').forEach((s) => { if (/GB/.test(s.textContent)) s.textContent = s.textContent.replace(/[\\d.,]+(?=\\sGB)/, '61'); })")

                async def alone(tab: Tab) -> None:
                    await in_the_middle(tab)
                    # on a tablet the dialog lies over the bar of Home Assistant as well
                    tab.element = ".sheet"

                path = f"/tars/camera/{report}"
                wide = await page_picture(chrome, home, TABLET, alone, path)
                clock = home.clock()
                held = await page_picture(chrome, home, HELD, in_the_middle, path)
                save(await pair_picture(chrome, wide, home.words["report"], held, home.words["ticked"], clock), out, "cameras")
    finally:
        home.stop()
    print(f"{lang} done in {time.monotonic() - began:.0f} s")


def record() -> None:
    """Note the pictures in tools/privacy/binaries.txt. Only after somebody has looked at every one of them."""
    note(PICTURES, sorted(file for file in PICTURES.rglob("*") if file.suffix in {".webp", ".jpg"}))


def note(folder: Path, files: list[Path]) -> None:
    """Those that were there before stay on the list as earlier ones: they are still in the history, which is checked too."""
    here = f"  {folder.relative_to(REPO).as_posix()}/"
    now = {hashlib.sha256(file.read_bytes()).hexdigest(): file.relative_to(folder).as_posix() for file in files}
    kept = []
    for line in BINARIES.read_text(encoding="utf-8").splitlines():
        if here not in line:
            kept.append(line)
        elif line.split()[0] not in now:
            kept.append(line.replace(here, "  earlier: "))
    BINARIES.write_text("\n".join([*kept, *(f"{digest}{here}{name}" for digest, name in now.items())]) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Make the pictures of the README.")
    parser.add_argument("--only", default="", help="only pictures whose name contains this, or one of these: phones,climate")
    parser.add_argument("--lang", choices=sorted(WORDS), help="only this language, default: both")
    parser.add_argument("--out", type=Path, default=PICTURES, help="default: docs/pictures")
    parser.add_argument("--record", action="store_true", help="note the pictures for the privacy check, after looking")
    args = parser.parse_args()
    if args.record:
        record()
        return
    use_environment()
    if not (REPO / "custom_components" / "tars" / "www" / "tars.js").is_file():
        sys.exit("the interface is not built: run `npm ci && npm run build` in frontend/")
    for lang in [args.lang] if args.lang else WORDS:
        with tempfile.TemporaryDirectory(prefix="tars-pictures-") as folder:
            out = args.out.resolve() if lang == "en" else args.out.resolve() / lang
            asyncio.run(shoot(Path(folder) / "home.out", out, args.only, lang))
    if args.out.resolve() == PICTURES:
        print("Look at every picture, then: python3 tools/pictures/shoot.py --record")


if __name__ == "__main__":
    main()
