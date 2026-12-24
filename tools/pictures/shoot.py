#!/usr/bin/env python3
"""Make all pictures of the README again, from the invented house of dev/homes.

    python3 tools/pictures/shoot.py              all pictures into docs/pictures/
    python3 tools/pictures/shoot.py --only room  only those whose name contains "room"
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
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RUN = REPO / "dev" / "run.py"
PICTURES = REPO / "docs" / "pictures"
BINARIES = REPO / "tools" / "privacy" / "binaries.txt"
SHARED = REPO / "tests" / "shared" / "settings.json"
INSTANCE = "pictures"
FOLDER = REPO / ".local" / "homes" / f"house-en-{INSTANCE}"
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
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/26.0 Mobile/15E148 Safari/604.1"
)
WIDE, PHONE = (1280, 780), (390, 844)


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

    def __init__(self, output: Path) -> None:
        import aiohttp

        self.aiohttp = aiohttp
        self.port, bridge = free_port(), free_port()
        command = [sys.executable, str(RUN), "house", "--lang", "en", "--instance", INSTANCE, "--reset",
                   "--port", str(self.port), "--bridge-port", str(bridge)]  # fmt: skip
        with output.open("w") as handle:
            self.process = subprocess.Popen(command, cwd=REPO, stdout=handle, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 600
        while "Login: " not in output.read_text():
            if self.process.poll() is not None or time.monotonic() > deadline:
                self.stop()
                sys.exit(f"the test home did not start:\n{output.read_text()}")
            time.sleep(0.3)
        self.login = json.loads((FOLDER / "login.json").read_text())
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


def step(key: str, track: str, at: int, length: int) -> dict:
    return {"id": key, "track": track, "at": at, "len": length, "to": "look"}


def moments() -> list[dict]:
    """Two light moments of the living room: one for coming home, one for a film."""
    groups = [("low", "Below", ["sofa_strip", "tv_strip"]), ("mid", "In the middle", ["reading_lamp", "arc_lamp"]),
              ("high", "Above", ["living_spot_1", "living_spot_2"])]  # fmt: skip
    tracks = [{"id": key, "name": name, "lamps": lamps} for key, name, lamps in groups]
    lamps = [lamp for _, _, members in groups for lamp in members]
    arriving = {
        "id": "arriving", "name": "Arriving", "icon": "arrive", "room": "living_room", "plays": "room", "tracks": tracks,
        "on": [step("a1", "low", 0, 900), step("a2", "mid", 500, 1100), step("a3", "high", 1100, 1200)],
        "looks": {"all": {lamp: {"day": 90} for lamp in lamps}},
    }  # fmt: skip
    film = {
        "id": "film", "name": "Film night", "icon": "film", "room": "living_room", "plays": "button", "tracks": tracks,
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
    ahead = (EVENING - datetime.now(timezone.utc).hour + 11) % 24 - 11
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
    settings["language"], settings["backup"] = "en", False
    settings["house"]["modes"]["guests"] = True
    wanted = {"motion", "evening", "follow", "wake", "timer", "climate", "simulation", "guard", "choreo", "guests"}
    settings["features"] = {name: name in wanted for name in settings["features"]} | dict.fromkeys(wanted, True)
    settings["options"]["choreo"]["moments"] = moments()
    settings["options"]["guests"] = {"rooms": ["study"], "shared": ["bathroom"], "open": {}, "wifi": ""}
    await home.ask("tars/save", settings=real(settings), revision=0)


async def light(home: Home, lamp: str, percent: int, **colour) -> None:
    await home.call("light.turn_on", {"entity_id": f"light.{lamp}", "brightness_pct": percent, **colour})


async def stage(home: Home) -> None:
    """An ordinary evening: dinner is over, the living room is in use, somebody stays for the night."""
    made = await home.ask("tars/guests/invite", room="study", days=2, names=["Kim"], known=[], shared=["bathroom"])
    code = (await home.ask("tars/guests/code", visit=made["visit"]))["url"].partition("#c=")[2]
    home.guest = Guest(home)
    [person] = (await home.guest.post("connect", code=code, language="en"))["people"]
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
            raise RuntimeError(f"in the page: {answer['exceptionDetails'].get('text')} {expression[:80]}")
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
        await tab.send("Emulation.setUserAgentOverride", userAgent=IPHONE, acceptLanguage="en-GB")
    await tab.send("Emulation.setTimezoneOverride", timezoneId=home.zone)
    tokens = {
        "access_token": home.login["token"], "token_type": "Bearer", "refresh_token": "", "expires_in": 864_000,
        "hassUrl": home.url, "clientId": f"{home.url}/", "expires": int((time.time() + 864_000) * 1000),
    }  # fmt: skip
    await tab.send(
        "Page.addScriptToEvaluateOnNewDocument",
        source=f"if (location.origin === {json.dumps(home.url)}) {{"
        f"localStorage.setItem('hassTokens', {json.dumps(json.dumps(tokens))});"
        "localStorage.setItem('selectedLanguage', JSON.stringify('en')); }",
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


async def take(tab: Tab, name: str, out: Path) -> None:
    from PIL import Image

    await tab.settle()
    clip = None
    if tab.element:
        x, y, width, height = await tab.js(
            f"(() => {{ const r = window.__all({json.dumps(tab.element)})[0].getBoundingClientRect();"
            "return [r.x, r.y, Math.min(r.width, innerWidth - r.x), Math.min(r.height, innerHeight - r.y)]; })()"
        )
        clip = {"x": x, "y": y, "width": width, "height": height, "scale": 1}
    shot = await tab.send("Page.captureScreenshot", format="png", **({"clip": clip} if clip else {}))
    image = Image.open(io.BytesIO(base64.b64decode(shot["data"]))).convert("RGB")
    for quality, scale in ((90, 1), (84, 1), (76, 1), (68, 1), (80, 0.75), (70, 0.66)):
        sized = image if scale == 1 else image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
        data = io.BytesIO()
        sized.save(data, "WEBP", quality=quality, method=6)
        if data.tell() < LARGEST:
            break
    else:
        raise RuntimeError(f"{name} stays larger than {LARGEST} bytes")
    (out / f"{name}.webp").write_bytes(data.getvalue())
    print(f"{name}.webp  {sized.width}x{sized.height}  {data.tell() // 1000} kB")


async def panel_picture(chrome, home, out, name, path, size, element="tars-app", before=None) -> None:
    tab = await open_panel(chrome, home, path, size, element)
    try:
        if before:
            await before(tab)
        await take(tab, name, out)
    finally:
        await tab.close()


async def guest_picture(chrome: Chrome, home: Home, out: Path, name: str) -> None:
    tab = await chrome.tab()
    tab.guest, tab.element = home.guest, ""
    try:
        await tab.size(*PHONE, True)
        await tab.send("Emulation.setTouchEmulationEnabled", enabled=True)
        await tab.send("Emulation.setUserAgentOverride", userAgent=IPHONE, acceptLanguage="en-GB")
        await tab.send("Emulation.setTimezoneOverride", timezoneId=home.zone)
        await tab.send("Fetch.enable", patterns=[{"urlPattern": f"https://{HOST}/*"}])
        await tab.send("Page.navigate", url=f"https://{HOST}/guest")
        await tab.wait("window.__all('tars-guest').length > 0")
        await tab.settle(3)
        await take(tab, name, out)
    finally:
        await tab.close()


async def shoot(output: Path, out: Path, only: str) -> None:
    out.mkdir(parents=True, exist_ok=True)

    def wanted(name: str) -> bool:
        return only in name

    began = time.monotonic()
    home = Home(output)
    try:
        async with home, Chrome() as chrome:
            await set_up(home)

            # before the start: the setup, on its page about rooms
            await home.ask("tars/place", page="rooms", way="self")
            if wanted("setup-rooms"):

                async def looked(tab: Tab) -> None:
                    # first TARS takes a moment to look around
                    await tab.wait("window.__all('.look').length === 0")

                await panel_picture(chrome, home, out, "setup-rooms", "/tars-settings", WIDE, "tars-panel", looked)

            # right after the start: the last page of the setup asks about the start page
            await home.ask("tars/start")
            if wanted("start-page"):
                await panel_picture(chrome, home, out, "start-page", "/tars-settings", WIDE, "tars-panel")
            await home.ask("tars/start_page", on=False)
            await home.ask("tars/place", page="rooms")

            await stage(home)
            if wanted("overview-wide"):
                await panel_picture(chrome, home, out, "overview-wide", "/tars", WIDE)
            if wanted("overview-phone"):
                await panel_picture(chrome, home, out, "overview-phone", "/tars", (390, 842))
            if wanted("room"):
                await panel_picture(chrome, home, out, "room", "/tars/room/living_room", (1280, 1130))
            if wanted("climate"):

                async def open_bathroom(tab: Tab) -> None:
                    await tab.tap("button.row", "Bathroom")
                    await tab.wait("window.__all('tars-sheet').length > 0")
                    await asyncio.sleep(1.5)

                await panel_picture(chrome, home, out, "climate", "/tars/climate", (1280, 830), "tars-app", open_bathroom)
            if wanted("light-moments"):

                async def open_editor(tab: Tab) -> None:
                    await tab.js(
                        "window.__all('tars-settings')[0].dispatchEvent("
                        "new CustomEvent('show', {detail: {page: 'moments', moment: 'film'}}))"
                    )
                    await asyncio.sleep(1.5)
                    # the editor alone, without the list of topics beside it
                    tab.element = ".slim > section"

                await panel_picture(chrome, home, out, "light-moments", "/tars-settings", (1360, 668), "tars-panel", open_editor)
            if wanted("guest-phone"):
                await guest_picture(chrome, home, out, "guest-phone")
    finally:
        home.stop()
    print(f"done in {time.monotonic() - began:.0f} s")


def record() -> None:
    """Note the pictures in tools/privacy/binaries.txt. Only after somebody has looked at every one of them."""
    lines = [line for line in BINARIES.read_text(encoding="utf-8").splitlines() if "docs/pictures/" not in line]
    for file in sorted(PICTURES.glob("*.webp")):
        lines.append(f"{hashlib.sha256(file.read_bytes()).hexdigest()}  docs/pictures/{file.name}")
    BINARIES.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Make the pictures of the README.")
    parser.add_argument("--only", default="", help="only pictures whose name contains this")
    parser.add_argument("--out", type=Path, default=PICTURES, help="default: docs/pictures")
    parser.add_argument("--record", action="store_true", help="note the pictures for the privacy check, after looking")
    args = parser.parse_args()
    if args.record:
        record()
        return
    use_environment()
    if not (REPO / "custom_components" / "tars" / "www" / "tars.js").is_file():
        sys.exit("the interface is not built: run `npm ci && npm run build` in frontend/")
    with tempfile.TemporaryDirectory(prefix="tars-pictures-") as folder:
        asyncio.run(shoot(Path(folder) / "home.out", args.out.resolve(), args.only))
    if args.out.resolve() == PICTURES:
        print("Look at every picture, then: python3 tools/pictures/shoot.py --record")


if __name__ == "__main__":
    main()
