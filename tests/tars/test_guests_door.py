"""The only door to the outside, guests/door.py, attacked through a real server in memory. See docs/guests.md."""

from __future__ import annotations

import ast
import asyncio
import gzip
import json
import logging
import re
import zlib
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from ipaddress import ip_network
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from aiohttp import DummyCookieJar, web
from aiohttp.test_utils import TestClient, TestServer

from custom_components.tars.guests.access import Access, Brake, Grant, nothing
from custom_components.tars.guests.door import COOKIE, FILES, OWN, PAGE, URL, Door

BERLIN = ZoneInfo("Europe/Berlin")
HOST = "home.example.org"
ADDRESS = f"https://{HOST}"
# the test server only listens here, so this is the one proxy that could be known
LOCAL = "127.0.0.1"
ROOMS = ("attic", "study")
SHARED = ("kitchen", "bath", "study")
WRITING = ("state", "connect", "move", "do")
NEUTRAL = ("index", "start", "camera", "font", "icon-180", "icon-192", "icon-512")
ONLY_KNOWN = ("app", "manifest-en", "manifest-de")
SECURITY = {
    "Content-Security-Policy",
    "Cross-Origin-Opener-Policy",
    "Cross-Origin-Resource-Policy",
    "Permissions-Policy",
    "Referrer-Policy",
    "X-Content-Type-Options",
    "X-Frame-Options",
    "X-Robots-Tag",
}


class Time:
    def __init__(self) -> None:
        self.at = datetime(2026, 6, 10, 10, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.at.astimezone(BERLIN)

    def monotonic(self) -> float:
        return self.at.timestamp()

    def on(self, **more: float) -> None:
        self.at += timedelta(**more)


class FakeHouse:
    """The real Access and Brake, and a record of everything that was asked of the home."""

    def __init__(self, time: Time) -> None:
        self.access = Access(nothing(), time.now, lambda: ROOMS, lambda: SHARED)
        self.tries = Brake(10, 600, 900, time.monotonic)
        self.pace = Brake(80, 20, 20, time.monotonic)
        self.address: str | None = ADDRESS
        self.has: dict[str, set[str]] = {"attic": set(), "study": {"blind", "rest"}}
        self.done: list[tuple[Grant, str, Any]] = []
        self.connected: list[Grant] = []
        self.saved = 0
        # what happens while an action is being done
        self.meanwhile = None

    def special(self, room: str) -> set[str]:
        return self.has[room]

    def welcome(self, visit: str, language: str) -> dict:
        people = self.access.data["visits"][visit]["people"]
        names = [{"id": p, "text": self.access.data["people"][p]["name"], "here": False} for p in people]
        return {"title": "Welcome", "text": language, "question": "Who?", "go": "Go", "people": names}

    def state(self, grant: Grant, at_home: bool | None) -> dict:
        return {"state": "active", "me": grant.person, "visit": grant.visit, "at_home": at_home}

    async def async_connected(self, grant: Grant) -> None:
        self.connected.append(grant)

    async def async_save(self) -> None:
        self.saved += 1

    async def async_do(self, grant: Grant, what: str, value: Any) -> None:
        self.done.append((grant, what, value))
        if self.meanwhile:
            self.meanwhile()


@web.middleware
async def remote_from_header(request: web.Request, handler):
    """Stands for the proxy: who is asking."""
    if address := request.headers.get("X-Test-Remote"):
        request = request.clone(remote=address)
    return await handler(request)


class Answer:
    def __init__(self, status: int, headers, body: bytes) -> None:
        self.status, self.headers, self.body = status, headers, body

    @property
    def json(self) -> dict:
        return json.loads(self.body)

    @property
    def key(self) -> str:
        return SimpleCookie(self.headers["Set-Cookie"])[COOKIE].value


class Home:
    """A home with a door, and what strangers and phones can do with it."""

    def __init__(self) -> None:
        self.time = Time()
        self.house = FakeHouse(self.time)
        hass = SimpleNamespace(http=SimpleNamespace(trusted_proxies=[ip_network("198.51.100.0/24")]))
        files = {name: f"body of {name}".encode() for name in FILES}
        self.door = Door(hass, files)
        self.door.house = self.house
        self.client: TestClient

    @property
    def access(self) -> Access:
        return self.house.access

    # ------------------------------------------------------------------ what hosts do

    def invite(self, room: str = "attic", names=("Robin", "Kim"), days: int = 2, shared=("kitchen",)) -> str:
        return self.access.invite(room, list(names), days, list(shared))

    def people(self, visit: str) -> list[str]:
        return self.access.data["visits"][visit]["people"]

    def code(self, visit: str) -> str:
        return self.access.new_code(visit)[0]

    def phone(self, visit: str, who: int = 0) -> tuple[str, Grant]:
        """A connected phone, without going through the door."""
        return self.access.connect(self.code(visit), self.people(visit)[who])

    def close_door(self) -> None:
        self.time.on(minutes=31)
        assert not self.access.is_open()

    def saved(self) -> str:
        return json.dumps(self.access.data, sort_keys=True)

    # ------------------------------------------------------------------ what comes from outside

    async def ask(self, method: str, path: str, *, key=None, remote=None, headers=None, data=None, **more) -> Answer:
        head = {"Host": HOST} | (headers or {})
        if key is not None:
            head["Cookie"] = f"{COOKIE}={key}"
        if remote is not None:
            head["X-Test-Remote"] = remote
        head = {name: value for name, value in head.items() if value is not None}
        async with self.client.request(method, path, headers=head, data=data, allow_redirects=False, **more) as got:
            answer = Answer(got.status, got.headers, await got.read())
        # true for every single answer, so it is checked for every single answer
        assert answer.status != 401
        if answer.status == 404:
            assert not SECURITY & set(answer.headers), "they would give the address away"
        else:
            assert SECURITY <= set(answer.headers), (method, path, answer.status, answer.body)
            assert re.search(r"\b(no-store|private)\b", answer.headers["Cache-Control"])
        return answer

    async def get(self, path: str, **more) -> Answer:
        return await self.ask("GET", path, **more)

    async def post(self, api: str, body: Any = None, *, headers=None, **more) -> Answer:
        head = {"Origin": ADDRESS, OWN: "1", "Content-Type": "application/json"} | (headers or {})
        data = body if isinstance(body, bytes) or hasattr(body, "__aiter__") else json.dumps(body or {}).encode()
        return await self.ask("POST", f"{URL}/api/{api}", headers=head, data=data, **more)

    async def raw(self, method: str, path: str, headers: dict[str, str], body: bytes = b"") -> bytes:
        """Byte for byte what comes back, without the date."""
        lines = [f"{method} {path} HTTP/1.1", *(f"{name}: {value}" for name, value in headers.items())]
        if body:
            lines.append(f"Content-Length: {len(body)}")
        reader, writer = await asyncio.open_connection(self.client.server.host, self.client.server.port)
        writer.write("\r\n".join([*lines, "Connection: close", "", ""]).encode("latin-1") + body)
        answer = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        return re.sub(rb"\r\nDate: [^\r\n]*", b"", answer)


@pytest.fixture
async def home() -> AsyncGenerator[Home]:
    home = Home()
    app = web.Application(middlewares=[remote_from_header])
    home.door.register(app)
    async with TestClient(TestServer(app), cookie_jar=DummyCookieJar()) as home.client:
        yield home


# ====================================================================== invisible

PATHS = [URL, f"{URL}/", *(f"{URL}/{name}" for name in (*NEUTRAL[:4], *ONLY_KNOWN, "nothing", "api"))]
PATHS += [f"{URL}/api/{name}" for name in (*WRITING, "other")]
PATHS += [f"{URL}/api/state/", f"{URL}?x=1", f"{URL}/%61pp", f"{URL}/app/", f"{URL}//", f"{URL}/start%0A"]
METHODS = ["GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS", "PATCH", "TRACE", "PROPFIND", "REPORT"]
ODD_KEYS = [
    "",
    "a" * 43,
    "ä" * 43,
    '"unterminated',
    "a" * 8000,
    f"x; {COOKIE}=y",
    "{]}[\\,",
    "%00%ff",
    "a b c",
]


def writing(key: str | None = None, **more: str) -> dict[str, str]:
    """Everything a POST needs, so that nothing but the door itself can be the reason for a refusal."""
    head = {"Host": HOST, "Origin": ADDRESS, OWN: "1", "Content-Type": "application/json"} | more
    return head if key is None else head | {"Cookie": f"{COOKIE}={key}"}


async def looks_like_nothing(home: Home, asked, headers: dict[str, str], body: bytes = b"{}") -> None:
    """Every (method, path) answers exactly like an address that was never registered."""
    never: dict[str, bytes] = {}
    for method, path in asked:
        if method not in never:
            never[method] = await home.raw(method, "/never-there", headers, body)
            # not found, or what the server itself answers before it looks at any address
            assert never[method].split()[1] in (b"100", b"400", b"404", b"405", b"417"), never[method]
        got = await home.raw(method, path, headers, body)
        assert got == never[method], (method, path, headers, got)


EVERY = [(method, path) for method in METHODS for path in PATHS]
# for every further kind of stranger, the addresses that could answer
SOME = [("GET", URL), ("GET", f"{URL}/start"), ("GET", f"{URL}/app"), ("HEAD", URL), ("OPTIONS", URL)]
SOME += [("OPTIONS", f"{URL}/api/do"), *(("POST", f"{URL}/api/{name}") for name in WRITING)]


@pytest.mark.parametrize("why", ["never invited", "no code", "code too old", "visit over", "restart"])
async def test_a_closed_door_answers_like_an_address_that_does_not_exist(home: Home, why: str) -> None:
    visit, code = None, "a" * 43
    if why != "never invited":
        visit = home.invite()
    if why == "code too old":
        code = home.code(visit)
        home.close_door()
    if why == "visit over":
        code = home.code(visit)
        home.time.on(days=3)
    if why == "restart":
        code = home.code(visit)
        home.house.access = Access(home.access.data, home.time.now, lambda: ROOMS, lambda: SHARED)
    body = json.dumps({"code": code, "ticket": code, "person": "x"}).encode()
    await looks_like_nothing(home, EVERY, writing(), body)
    await looks_like_nothing(home, SOME, writing("a" * 43), body)


async def test_no_cookie_makes_a_closed_door_visible(home: Home) -> None:
    home.invite()
    for key in ODD_KEYS:
        await looks_like_nothing(home, SOME, writing(key))
    for cookie in ("=", ";;;", COOKIE, f"{COOKIE}[]=1", "$Version=1", f"__host-tars-guest={'a' * 43}"):
        await looks_like_nothing(home, SOME, writing(Cookie=cookie))


@pytest.mark.parametrize("extra", [{"Expect": "100-continue"}, {"Expect": "something"}, {"Content-Encoding": "gzip"}])
async def test_odd_headers_do_not_make_a_closed_door_visible(home: Home, extra: dict) -> None:
    body = gzip.compress(b"{}") if "Content-Encoding" in extra else b"{}"
    await looks_like_nothing(home, SOME, writing(**extra), body)


@pytest.mark.parametrize("encoding", ["gzip", "br"])
async def test_a_broken_body_does_not_make_a_closed_door_visible(home: Home, encoding: str) -> None:
    await looks_like_nothing(home, SOME[-4:], writing(**{"Content-Encoding": encoding}), b"nonsense")


WRONG_HOSTS = ["other.example.org", f"{HOST}:443", f"{HOST}:80", f"{HOST}:8123", f"{HOST}.", f"www.{HOST}"]
WRONG_HOSTS += [
    f"x{HOST}",
    f"{HOST}.example.net",
    "example.org",
    "203.0.113.7",
    "[2001:db8::1]",
    LOCAL,
    "localhost",
    "",
]


@pytest.mark.parametrize("host", WRONG_HOSTS, ids=repr)
async def test_under_another_name_there_is_nothing_even_for_a_known_phone(home: Home, host: str) -> None:
    visit = home.invite()
    key, _ = home.phone(visit)
    body = json.dumps({"code": home.code(visit), "person": home.people(visit)[1], "what": "light", "value": True})
    before = home.saved()
    head = writing(key, Host=host, Origin=f"https://{host}")
    await looks_like_nothing(home, SOME, head, body.encode())
    # nor with the right origin
    await looks_like_nothing(home, SOME[-4:], writing(key, Host=host), body.encode())
    assert home.saved() == before and not home.house.done and not home.house.connected


async def test_the_name_of_the_home_in_any_case(home: Home) -> None:
    home.code(home.invite())
    for host in (HOST.upper(), "Home.Example.ORG"):
        assert (await home.get(URL, headers={"Host": host})).status == 200
        answer = await home.post("state", headers={"Host": host, "Origin": f"https://{host}"})
        assert answer.json == {"state": "unknown"}


@pytest.mark.parametrize("what", ["no house", "no address", "empty address"])
async def test_nobody_home_and_not_even_a_known_phone_sees_anything(home: Home, what: str) -> None:
    visit = home.invite()
    key, _ = home.phone(visit)
    body = json.dumps({"code": home.code(visit)}).encode()
    if what == "no house":
        home.door.house = None
    else:
        home.house.address = None if what == "no address" else ""
    await looks_like_nothing(home, EVERY, writing(key), body)


async def test_the_door_can_get_and_lose_its_house(home: Home) -> None:
    home.code(home.invite())
    assert (await home.get(URL)).status == 200
    home.door.house = None
    assert (await home.get(URL)).status == 404
    home.door.house = home.house
    assert (await home.get(URL)).status == 200


async def test_while_a_code_is_shown_strangers_only_get_the_neutral_files(home: Home) -> None:
    visit = home.invite()
    code = home.code(visit)
    for name in NEUTRAL:
        answer = await home.get(URL if name == "index" else f"{URL}/{name}")
        assert (answer.status, answer.body) == (200, f"body of {name}".encode()), name
        assert answer.headers["Cache-Control"].startswith("private") and answer.headers["Vary"] == "Cookie"
    hidden = [
        ("GET", f"{URL}/{name}") for name in (*ONLY_KNOWN, "index", "nothing", "api", "App", "start.js", "app.js")
    ]
    hidden += [("GET", f"{URL}/api/{name}") for name in WRITING]
    hidden += [("GET", f"{URL}/"), ("GET", f"{URL}/..%2faccess.py"), ("GET", f"{URL}/%2e%2e%2f__init__.py")]
    others = [method for method in METHODS if method != "GET"]
    hidden += [(method, path) for method in others for path in (URL, f"{URL}/start", f"{URL}/app")]
    hidden += [(method, f"{URL}/api/{name}") for method in others if method != "POST" for name in WRITING]
    hidden += [("POST", f"{URL}/api/other"), ("POST", f"{URL}/api/state/")]
    body = json.dumps({"code": code}).encode()
    await looks_like_nothing(home, hidden, writing(), body)
    await looks_like_nothing(home, [("GET", f"{URL}/app"), ("GET", f"{URL}/manifest-de")], writing("a" * 43))

    home.time.on(minutes=29, seconds=59)
    assert (await home.get(URL)).status == 200
    home.time.on(seconds=1)
    await looks_like_nothing(home, EVERY, writing(), body)


async def test_the_app_is_only_for_known_phones_also_after_the_visit(home: Home) -> None:
    visit = home.invite()
    key, _ = home.phone(visit)
    home.time.on(days=30)
    for name in (*NEUTRAL, *ONLY_KNOWN):
        assert (await home.get(URL if name == "index" else f"{URL}/{name}", key=key)).status == 200
    assert (await home.get(f"{URL}/nothing", key=key)).status == 404
    assert (await home.ask("HEAD", f"{URL}/app", key=key)).status == 404
    # their own name, so that they can be greeted, and nothing about the visit
    assert (await home.post("state", key=key)).json == {"state": "resting", "me": home.access.name_of(key)}
    assert home.access.name_of(key) and not home.access.name_of("x" * 43) and not home.access.name_of(None)
    for api, body in (("do", {"what": "light", "value": True}), ("move", {})):
        assert (await home.post(api, body, key=key)).status == 403
    assert not home.house.done and not home.house.saved and not home.access.data["tickets"]


async def test_home_assistants_own_middlewares_change_nothing_about_it() -> None:
    """Its filter for attacks, its handling of proxies and its headers, as they are in front of every address."""
    pytest.importorskip("homeassistant")
    from homeassistant.components.http.forwarded import async_setup_forwarded
    from homeassistant.components.http.headers import setup_headers
    from homeassistant.components.http.security_filter import setup_security_filter

    for proxies in ([ip_network(LOCAL)], []):
        home = Home()
        app = web.Application()
        setup_security_filter(app)
        async_setup_forwarded(app, True, proxies)
        setup_headers(app, True)
        home.door.register(app)
        async with TestClient(TestServer(app)) as home.client:
            visit = home.invite()
            key, _ = home.phone(visit)
            home.close_door()
            forwarded = {"X-Forwarded-For": "203.0.113.9", "X-Forwarded-Proto": "https", "X-Forwarded-Host": HOST}
            # the filter answers a line break in an address by itself, whether the address exists or not
            await looks_like_nothing(home, [(m, p) for m, p in EVERY if "%0A" not in p], writing())
            # a proxy that is not known is refused by Home Assistant, the same way for every address
            for method, path in SOME:
                head = writing(key) | forwarded
                got = await home.raw(method, path, head, b"{}")
                if not proxies:
                    assert b" 400 " in got and got == await home.raw(method, "/never-there", head, b"{}")
            if proxies:
                got = await home.raw("POST", f"{URL}/api/state", writing(key, Host="internal") | forwarded, b"{}")
                assert b" 200 " in got and b"frame-ancestors 'none'" in got and b'"at_home": true' in got
                # the name the proxy was called by counts
                head = writing(key) | forwarded | {"X-Forwarded-Host": "other.example.org"}
                await looks_like_nothing(home, SOME, head)


# ====================================================================== only our own page may write


def effects(home: Home) -> tuple:
    return home.saved(), list(home.house.done), len(home.house.connected), home.house.saved


async def everything_that_would_work(home: Home) -> tuple[str, list[tuple[str, dict]]]:
    """A phone, a code and for each address a body that would have an effect."""
    visit = home.invite()
    key, _ = home.phone(visit)
    bodies = [
        ("state", {}),
        ("connect", {"code": home.code(visit), "person": home.people(visit)[1]}),
        ("move", {}),
        ("do", {"what": "light", "value": True}),
    ]
    return key, bodies


BAD_HEADERS = {
    "no origin": {"Origin": None},
    "other host": {"Origin": "https://other.example.org"},
    "http": {"Origin": f"http://{HOST}"},
    "null": {"Origin": "null"},
    "slash": {"Origin": f"{ADDRESS}/"},
    "path": {"Origin": f"{ADDRESS}{URL}"},
    "sub domain": {"Origin": f"https://evil.{HOST}"},
    "longer": {"Origin": f"{ADDRESS}.example.net"},
    "port": {"Origin": f"{ADDRESS}:444"},
    "two": {"Origin": f"{ADDRESS}, https://other.example.org"},
    "no own header": {OWN: None},
    "own header empty": {OWN: ""},
    "own header 0": {OWN: "0"},
    "own header 11": {OWN: "11"},
    "text": {"Content-Type": "text/plain"},
    "form": {"Content-Type": "application/x-www-form-urlencoded"},
    "multipart": {"Content-Type": "multipart/form-data; boundary=x"},
    "almost json": {"Content-Type": "application/jsonp"},
    "text json": {"Content-Type": "text/json"},
    "json as parameter": {"Content-Type": "text/plain; application/json"},
    "no type": {"Content-Type": None},
}


@pytest.mark.parametrize("bad", BAD_HEADERS)
async def test_writing_from_elsewhere_has_no_effect(home: Home, bad: str) -> None:
    key, bodies = await everything_that_would_work(home)
    before = effects(home)
    for api, body in bodies:
        head = {"Origin": ADDRESS, OWN: "1", "Content-Type": "application/json"} | BAD_HEADERS[bad]
        head = {name: value for name, value in head.items() if value is not None}
        skip = ["Content-Type"] if "Content-Type" not in head else []
        data = json.dumps(body).encode()
        answer = await home.ask("POST", f"{URL}/api/{api}", key=key, headers=head, data=data, skip_auto_headers=skip)
        assert (answer.status, answer.json) == (403, {"ok": False}), api
        assert "Set-Cookie" not in answer.headers
    assert effects(home) == before


async def test_the_same_bodies_do_work_from_our_own_page(home: Home) -> None:
    """So that the test above and the ones below really try something."""
    key, bodies = await everything_that_would_work(home)
    for api, body in bodies:
        assert (await home.post(api, body, key=None if api == "connect" else key)).status == 200, api
    assert home.house.done and len(home.house.connected) == 1 and home.house.saved == 1


def padded(body: dict, size: int) -> bytes:
    text = json.dumps(body).encode()
    return text + b" " * (size - len(text))


async def in_chunks(data: bytes):
    for start in range(0, len(data), 500):
        yield data[start : start + 500]


@pytest.mark.parametrize("size", [2049, 4096, 1_000_000])
@pytest.mark.parametrize("chunked", [False, True], ids=["declared", "chunked"])
async def test_a_body_that_is_too_large_has_no_effect(home: Home, size: int, chunked: bool) -> None:
    key, bodies = await everything_that_would_work(home)
    before = effects(home)
    for api, body in bodies:
        data = padded(body, size)
        answer = await home.post(api, in_chunks(data) if chunked else data, key=key)
        assert (answer.status, answer.json) == (403, {"ok": False}), api
    assert effects(home) == before


async def test_two_kilobytes_are_enough(home: Home) -> None:
    key, _ = await everything_that_would_work(home)
    assert (await home.post("state", padded({}, 2048), key=key)).status == 200
    assert (await home.post("state", in_chunks(padded({}, 2048)), key=key)).status == 200


@pytest.mark.parametrize("encoding", ["gzip", "deflate"])
async def test_a_small_body_that_unpacks_into_a_large_one_has_no_effect(home: Home, encoding: str) -> None:
    key, bodies = await everything_that_would_work(home)
    before = effects(home)
    pack = gzip.compress if encoding == "gzip" else zlib.compress
    for api, body in bodies:
        answer = await home.post(api, pack(padded(body, 1_000_000)), key=key, headers={"Content-Encoding": encoding})
        assert answer.status == 403, api
    assert effects(home) == before


@pytest.mark.parametrize("encoding", ["gzip", "deflate", "zstd"])
async def test_a_body_that_can_not_be_unpacked_is_refused_like_any_other(home: Home, encoding: str) -> None:
    home.code(home.invite())  # anybody at all, while a code is shown
    answer = await home.post("state", b"nonsense", headers={"Content-Encoding": encoding})
    assert answer.status in (400, 403)


BROKEN = [b"", b" ", b"{", b"}", b"{'a': 1}", b"{}{}", b"{},", b"[1]", b"[]", b'"text"', b"1", b"null", b"true"]
BROKEN += [b"NaN", b"\xff\xfe\x00", b"\x00", b"[" * 2048, b"{" * 2048, b"[" * 1000 + b"]" * 1000]
BROKEN += [b'{"a":' * 340, b'{"a":' + b"9" * 2000 + b"x}"]


@pytest.mark.parametrize("raw", BROKEN, ids=lambda raw: repr(raw)[:25])
async def test_a_body_that_is_no_json_object_has_no_effect(home: Home, raw: bytes) -> None:
    key, _ = await everything_that_would_work(home)
    before = effects(home)
    for api in WRITING:
        answer = await home.post(api, raw, key=key)
        assert (answer.status, answer.json) == (403, {"ok": False}), api
    assert effects(home) == before


@pytest.mark.parametrize(
    "body",
    [
        {"code": None},
        {"code": 5},
        {"code": ["a" * 43]},
        {"code": "\ud800" * 43},
        {"ticket": None},
        {"ticket": {"a": 1}},
        {"what": ["light"], "value": True},
        {"what": {"light": 1}},
        {"what": "light"},
        {"what": "level", "value": float("nan")},
        {"what": "level", "value": 10**400},
        {"what": "off", "value": {"on": True, "at": {"$gt": ""}}},
    ],
    ids=lambda body: repr(body)[:40],
)
async def test_odd_values_are_refused_without_an_error(home: Home, body: dict, caplog) -> None:
    visit = home.invite()
    key, _ = home.phone(visit)
    home.code(visit)
    for api in ("connect", "move", "do"):
        answer = await home.post(api, body, key=key)
        assert answer.status in (200, 403), (api, answer.status, answer.body)
    assert not home.house.done and not [r for r in caplog.records if r.levelno >= logging.ERROR]


# ====================================================================== codes and keys


async def test_the_way_of_a_guest(home: Home) -> None:
    visit = home.invite()
    code = home.code(visit)
    welcome = (await home.post("connect", {"code": code, "language": "de"})).json
    assert welcome["ok"] and welcome["text"] == "de" and [p["text"] for p in welcome["people"]] == ["Robin", "Kim"]
    assert (await home.post("connect", {"code": code, "language": "<script>"})).json["text"] == "en"
    connected = await home.post("connect", {"code": code, "person": welcome["people"][0]["id"]})
    key = connected.key
    assert connected.json == {"ok": True} and (await home.post("state", key=key)).json["state"] == "active"
    assert (await home.post("connect", {"code": code}, key=key)).json == {"ok": True, "here": True}


async def test_old_codes_and_codes_of_another_visit_connect_nobody(home: Home) -> None:
    attic, study = home.invite(), home.invite("study", ["Alex"])
    replaced, current, other = home.code(attic), home.code(attic), home.code(study)
    person = home.people(attic)[0]
    before = home.saved()
    for code, who in ((replaced, person), (other, person), (current, home.people(study)[0])):
        answer = await home.post("connect", {"code": code, "person": who})
        assert (answer.status, answer.json) == (403, {"ok": False})
    home.time.on(minutes=15)
    for body in ({"code": current}, {"code": current, "person": person}):
        assert (await home.post("connect", body)).status == 403
    home.access.end(study)
    assert (await home.post("connect", {"code": other})).status == 403
    assert not home.house.connected and home.people(attic)[0] == person and home.saved() != before


async def test_a_code_only_tells_the_names_of_its_own_visit(home: Home) -> None:
    home.invite()
    study = home.invite("study", ["Alex"])
    answer = await home.post("connect", {"code": home.code(study)})
    assert b"Alex" in answer.body and b"Robin" not in answer.body and b"Kim" not in answer.body


async def test_eight_phones_at_once_and_only_four_get_in(home: Home) -> None:
    visit = home.invite()
    body = {"code": home.code(visit), "person": home.people(visit)[0]}
    answers = await asyncio.gather(*(home.post("connect", body) for _ in range(8)))
    assert sorted(answer.status for answer in answers) == [200] * 4 + [403] * 4


async def test_the_hosts_hear_of_a_phone_once(home: Home) -> None:
    visit = home.invite()
    body = {"code": home.code(visit), "person": home.people(visit)[0]}
    key = (await home.post("connect", body)).key
    for _ in range(5):
        await home.post("connect", body, key=key)
    assert len(home.house.connected) == 1


async def test_to_the_home_screen_once(home: Home) -> None:
    visit = home.invite()
    key, grant = home.phone(visit)
    home.close_door()
    ticket = (await home.post("move", key=key)).json["ticket"]
    assert home.house.saved == 1
    # strangers see the neutral page now, not the app
    assert (await home.get(URL)).status == 200 and (await home.get(f"{URL}/app")).status == 404
    first, second = await asyncio.gather(*(home.post("move", {"ticket": ticket}) for _ in range(2)))
    # the loser is refused, or finds nothing any more: with the ticket the reason to be seen is gone
    assert sorted([first.status, second.status]) in ([200, 403], [200, 404])
    icon = (first if first.status == 200 else second).key
    assert icon != key and (await home.post("state", key=icon)).json["me"] == grant.person
    assert (await home.post("state", key=key)).status == 200
    assert (await home.get(URL)).status == 404


async def test_the_cookie_has_exactly_these_flags(home: Home) -> None:
    visit = home.invite()
    code = home.code(visit)
    connected = await home.post("connect", {"code": code, "person": home.people(visit)[0]})
    key = connected.key
    state = await home.post("state", key=key)
    ticket = (await home.post("move", key=key)).json["ticket"]
    moved = await home.post("move", {"ticket": ticket})
    for answer in (connected, state, moved):
        cookies = answer.headers.getall("Set-Cookie")
        assert len(cookies) == 1
        first, *flags = [part.strip() for part in cookies[0].split(";")]
        name, value = first.split("=", 1)
        assert name == "__Host-tars-guest" and re.fullmatch(r"[A-Za-z0-9_-]{43}", value)
        assert sorted(flag.lower() for flag in flags) == sorted(
            ["httponly", f"max-age={400 * 86400}", "path=/", "samesite=lax", "secure"]
        )


async def test_the_key_is_in_no_body_and_no_other_header(home: Home) -> None:
    visit = home.invite()
    code = home.code(visit)
    connected = await home.post("connect", {"code": code, "person": home.people(visit)[0]})
    key = connected.key
    answers = [
        connected,
        await home.post("connect", {"code": code}, key=key),
        await home.post("state", key=key),
        await home.post("do", {"what": "light", "value": True}, key=key),
        await home.post("move", key=key),
        await home.get(f"{URL}/app", key=key),
    ]
    moved = await home.post("move", {"ticket": answers[4].json["ticket"]})
    for answer in (*answers, moved):
        for secret in (key, moved.key):
            assert secret.encode() not in answer.body
            assert all(secret not in value for name, value in answer.headers.items() if name != "Set-Cookie")


async def test_nothing_secret_and_no_name_is_ever_logged(home: Home, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    visit = home.invite(names=["Quillon", "Marisela"])
    code = home.code(visit)
    person = home.people(visit)[0]
    await home.post("connect", {"code": code})
    key = (await home.post("connect", {"code": code, "person": person})).key
    ticket = (await home.post("move", key=key)).json["ticket"]
    icon = (await home.post("move", {"ticket": ticket})).key
    await home.post("state", key=key)
    await home.post("do", {"what": "Marisela", "value": code}, key=key)
    await home.post("do", {"what": "room", "value": {"id": "Marisela", "on": True}}, key=key)
    await home.post("do", code.encode(), key=key)
    await home.post("state", key=key, headers={"Origin": f"https://{code}.example.net"})
    await home.post("move", {"ticket": ticket})
    for number in range(12):  # up to the warning of the brake
        await home.post("connect", {"code": f"{number:043}", "person": person}, remote="203.0.113.5")
    home.access.drop_phones(visit, person)
    await home.post("state", key=key)

    said = "\n".join(f"{r.name} {r.getMessage()} {r.args} {r.exc_info} {r.exc_text}" for r in caplog.records)
    assert "Refused at /guest/api/do" in said and "too many wrong codes" in said  # it does listen
    for secret in (key, icon, code, ticket, "Quillon", "Marisela", person, "203.0.113.5", "000000000"):
        assert secret not in said
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


# ====================================================================== the brake by address


async def guess(home: Home, remote: str, times: int = 1, api: str = "connect") -> list[int]:
    field = "ticket" if api == "move" else "code"
    return [(await home.post(api, {field: "x" * 43}, remote=remote)).status for _ in range(times)]


async def right_code(home: Home, visit: str, remote: str, **more) -> int:
    return (await home.post("connect", {"code": home.code(visit)}, remote=remote, **more)).status


async def test_ten_wrong_codes_are_fifteen_minutes_of_silence(home: Home) -> None:
    visit = home.invite()
    home.code(visit)
    assert await guess(home, "203.0.113.5", 9) == [403] * 9
    assert await right_code(home, visit, "203.0.113.5") == 200
    assert await guess(home, "203.0.113.5") == [403]
    silent = await home.post("connect", {"code": home.code(visit)}, remote="203.0.113.5")
    assert (silent.status, silent.json) == (429, {"ok": False, "wait": True})
    assert await guess(home, "203.0.113.5", api="move") == [429]
    assert await right_code(home, visit, "203.0.113.6") == 200
    home.time.on(minutes=14, seconds=59)
    assert await right_code(home, visit, "203.0.113.5") == 429
    home.time.on(seconds=1)
    assert await right_code(home, visit, "203.0.113.5") == 200
    assert not home.house.connected


async def test_wrong_codes_and_tickets_are_counted_together_inside_ten_minutes(home: Home) -> None:
    visit = home.invite()
    home.code(visit)
    await guess(home, "203.0.113.5", 9)
    home.time.on(minutes=10)
    home.code(visit)
    assert await guess(home, "203.0.113.5", 5) == [403] * 5
    assert await guess(home, "203.0.113.5", 5, api="move") == [403] * 5
    assert await guess(home, "203.0.113.5") == [429]


async def test_guesses_at_the_same_time_count_as_well(home: Home) -> None:
    home.code(home.invite())
    answers = await asyncio.gather(*(guess(home, "203.0.113.5") for _ in range(40)))
    assert sorted(status for [status] in answers) == [403] * 10 + [429] * 30


@pytest.mark.parametrize(
    ("guessing", "silent", "free"),
    [
        (["2001:db8:1:2::1", "2001:db8:1:2:ffff:ffff:ffff:ffff"], "2001:db8:1:2:abcd::9", "2001:db8:1:3::1"),
        (["2001:0db8:0001:0002:0000:0000:0000:0001"], "2001:db8:1:2::", "2001:db8:2:2::1"),
        # IPv4 as IPv6 is one address each, not one network for all of them
        (["::ffff:203.0.113.5"], "::ffff:203.0.113.5", "::ffff:203.0.113.6"),
        (["203.0.113.5"], "203.0.113.5", "203.0.113.4"),
    ],
    ids=["one /64", "written long", "mapped", "IPv4"],
)
async def test_who_counts_as_the_same_address(home: Home, guessing: list, silent: str, free: str) -> None:
    visit = home.invite()
    home.code(visit)
    for number in range(10):
        await guess(home, guessing[number % len(guessing)])
    assert await right_code(home, visit, silent) == 429
    assert await right_code(home, visit, free) == 200


async def test_what_is_no_wrong_code_does_not_count(home: Home) -> None:
    visit = home.invite()
    code = home.code(visit)
    for _ in range(12):
        await home.post("connect", {"code": code, "person": "nobody"}, remote="203.0.113.5")
        await home.post("connect", {"code": "x" * 43}, remote="203.0.113.5", headers={"Origin": "null"})
        await home.post("state", remote="203.0.113.5")
    assert await right_code(home, visit, "203.0.113.5") == 200


async def test_a_connected_phone_keeps_working_from_a_silenced_address(home: Home) -> None:
    visit = home.invite()
    key, _ = home.phone(visit)
    home.code(visit)
    await guess(home, "203.0.113.5", 11)
    for api, body in (("state", {}), ("do", {"what": "light", "value": False}), ("move", {})):
        assert (await home.post(api, body, key=key, remote="203.0.113.5")).status == 200
    assert (await home.get(f"{URL}/app", key=key, remote="203.0.113.5")).status == 200


async def test_a_known_phone_can_scan_a_new_code_from_a_silenced_address(home: Home) -> None:
    first = home.invite()
    key, _ = home.phone(first)
    home.access.end(first)
    again = home.invite("study", ["Robin"])
    home.code(again)
    await guess(home, "203.0.113.5", 11)
    assert await right_code(home, again, "203.0.113.5", key=key) == 200


# ====================================================================== the pace of a phone


async def acts(home: Home, key: str, times: int, body: dict | None = None) -> list[int]:
    body = body or {"what": "light", "value": True}
    return [(await home.post("do", body, key=key)).status for _ in range(times)]


async def test_eighty_actions_in_twenty_seconds_are_fine(home: Home) -> None:
    key, _ = home.phone(home.invite())
    assert await acts(home, key, 80) == [200] * 80


async def test_the_81st_action_has_to_wait_and_only_that_phone(home: Home) -> None:
    visit = home.invite()
    key, _ = home.phone(visit)
    other, _ = home.phone(visit, 1)
    await acts(home, key, 80)
    done = len(home.house.done)
    over = await home.post("do", {"what": "light", "value": True}, key=key)
    assert (over.status, over.json) == (429, {"ok": False, "wait": True}) and len(home.house.done) == done
    assert await acts(home, other, 1) == [200]
    home.time.on(seconds=20)
    assert await acts(home, key, 1) == [200]


async def test_what_is_refused_counts_for_the_pace_too(home: Home) -> None:
    key, _ = home.phone(home.invite())
    assert set(await acts(home, key, 80, {"what": "nonsense"})) == {403}
    assert await acts(home, key, 2) == [429, 429] and not home.house.done


# ====================================================================== only their own room


@pytest.mark.parametrize(
    "body",
    [
        {"what": "room", "value": {"id": "study", "on": True}},
        {"what": "room", "value": {"id": "attic", "on": True}},
        {"what": "room", "value": {"id": "bath", "on": True}},
        {"what": "blind", "value": "up"},
        {"what": "rest", "value": True},
        {"what": "rest", "value": False},
        {"what": "light", "value": True, "room": "study", "visit": "x", "entity_id": "light.study"} | {"value": "on"},
        {"what": "light", "value": {"room": "study", "on": True}},
        {"what": "call_service", "value": "light.turn_on"},
    ],
    ids=lambda body: json.dumps(body)[:50],
)
async def test_nothing_in_a_room_that_is_not_theirs(home: Home, body: dict) -> None:
    attic = home.invite()
    home.invite("study", ["Alex"], shared=[])
    key, _ = home.phone(attic)
    answer = await home.post("do", body, key=key)
    assert (answer.status, answer.json) == (403, {"ok": False}) and not home.house.done


async def test_an_action_is_done_for_the_visit_of_the_key(home: Home) -> None:
    attic, study = home.invite(), home.invite("study", ["Alex"], shared=["kitchen", "bath"])
    robin, ours = home.phone(attic)
    alex, theirs = home.phone(study)
    for key, body in (
        (robin, {"what": "room", "value": {"id": "kitchen", "on": False}}),
        (alex, {"what": "blind", "value": "down"}),
        (alex, {"what": "room", "value": {"id": "bath", "on": True}}),
    ):
        assert (await home.post("do", body, key=key)).status == 200
    assert [grant for grant, _, _ in home.house.done] == [ours, theirs, theirs]
    home.access.change(attic, shared=[])
    assert (await home.post("do", {"what": "room", "value": {"id": "kitchen", "on": True}}, key=robin)).status == 403
    assert (await home.post("do", {"what": "room", "value": {"id": "kitchen", "on": True}}, key=alex)).status == 200


async def test_anything_next_to_what_and_value_is_refused(home: Home) -> None:
    key, _ = home.phone(home.invite())
    answer = await home.post("do", {"what": "light", "value": True, "room": "study", "entity_id": "x.y"}, key=key)
    assert answer.status == 403


@pytest.mark.parametrize("what", ["ended", "time", "dropped", "forgotten"])
async def test_rights_that_end_while_an_action_is_done(home: Home, what: str) -> None:
    visit = home.invite(days=1)
    key, grant = home.phone(visit)

    def gone() -> None:
        if what == "ended":
            home.access.end(visit)
        elif what == "time":
            home.time.on(days=3)
        elif what == "dropped":
            home.access.drop_phones(visit, grant.person)
        else:
            home.access.end(visit)
            home.access.forget(grant.person)

    home.house.meanwhile = gone
    answer = await home.post("do", {"what": "light", "value": True}, key=key)
    assert (answer.status, answer.json) == (403, {"ok": False})


async def test_a_removed_phone_is_told_so_and_can_do_nothing(home: Home) -> None:
    visit = home.invite()
    key, grant = home.phone(visit)
    home.access.drop_phones(visit, grant.person)
    assert not home.access.is_open()
    answer = await home.post("state", key=key)
    assert (answer.status, answer.json) == (403, {"state": "unknown"}) and "Set-Cookie" not in answer.headers
    for api, body in (("do", {"what": "light", "value": True}), ("move", {}), ("connect", {"code": "x" * 43})):
        assert (await home.post(api, body, key=key)).status == 403
    for name in (*NEUTRAL, *ONLY_KNOWN):
        assert (await home.get(URL if name == "index" else f"{URL}/{name}", key=key)).status == 404
    assert not home.house.done and not home.house.saved
    # nobody remembers it after a restart, and then there is nothing
    home.house.access = Access(home.access.data, home.time.now, lambda: ROOMS, lambda: SHARED)
    await looks_like_nothing(home, SOME, writing(key))


async def test_a_removed_phone_hears_it_until_home_assistant_restarts(home: Home) -> None:
    visit = home.invite()
    key, grant = home.phone(visit)
    home.access.drop_phones(visit, grant.person)
    home.time.on(days=10)
    answer = await home.post("state", key=key)
    assert (answer.status, answer.json) == (403, {"state": "unknown"})
    # only this phone: for everybody else nothing is here
    assert (await home.post("state", key="x" * 43)).status == 404


async def test_tickets_count_for_the_pace_as_well(home: Home) -> None:
    key, _ = home.phone(home.invite())
    assert [(await home.post("move", {}, key=key)).status for _ in range(81)] == [200] * 80 + [429]


@pytest.mark.parametrize("api", ["state", "connect", "move"])
async def test_what_nobody_knows_is_refused(home: Home, api: str) -> None:
    visit = home.invite()
    key, _ = home.phone(visit)
    body = {"state": {}, "connect": {"code": home.code(visit)}, "move": {}}[api]
    assert (await home.post(api, body, key=key)).status == 200
    assert (await home.post(api, body | {"room": "attic"}, key=key)).status == 403


# ====================================================================== the rest


@pytest.mark.parametrize(
    ("remote", "at_home"),
    [
        ("192.168.0.7", True),  # privacy: allow ip-address (invented)
        ("10.1.2.3", True),  # privacy: allow ip-address (invented)
        ("fd00::7", True),
        ("100.64.0.1", False),  # privacy: allow ip-address (invented)
        ("198.51.100.7", None),  # the known proxy
        ("127.0.0.1", None),
        ("::1", None),
        ("unknown", None),
    ],
)
async def test_at_home_only_if_that_is_certain(home: Home, remote: str, at_home: bool | None) -> None:
    key, _ = home.phone(home.invite())
    assert (await home.post("state", key=key, remote=remote)).json["at_home"] is at_home


async def test_the_policy_of_the_page_has_no_exception_for_scripts(home: Home) -> None:
    home.code(home.invite())
    headers = (await home.get(URL)).headers
    policy = dict(part.strip().split(" ", 1) for part in headers["Content-Security-Policy"].split(";"))
    assert policy["default-src"] == "'none'" and policy["script-src"] == "'self'"
    assert policy["frame-ancestors"] == "'none'" and policy["base-uri"] == "'none'" == policy["form-action"]
    assert headers["X-Content-Type-Options"] == "nosniff" and headers["Referrer-Policy"] == "no-referrer"
    assert "noindex" in headers["X-Robots-Tag"] and "camera=(self)" in headers["Permissions-Policy"]
    assert not any(name.lower().startswith("access-control-") for name in headers)


def test_no_address_has_a_file_name_ending() -> None:
    assert not [name for name in FILES if "." in name]


def test_the_word_unauthorized_is_nowhere_in_the_code() -> None:
    """Home Assistant would count it as a wrong login and could ban the guest."""
    for file in PAGE.parent.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            name = getattr(node, "id", getattr(node, "attr", getattr(node, "name", "")))
            assert "unauthorized" not in str(name).lower(), (file.name, node.lineno)
            assert not (isinstance(node, ast.Constant) and node.value == 401), (file.name, node.lineno)


# words that would tell a stranger what this is, in both languages of the page
TELLING = r"tars|home[ _-]?assistant|hass|light|lights|lamp|lamps|room|rooms|licht|lampe|lampen|zimmer|raum|r\u00e4ume"
# the rooms of the invented house and the names used in the tests
NAMED = r"attic|study|kitchen|bath|bedroom|living|hallway|robin|kim|alex"


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(name, marks=pytest.mark.skipif(not (PAGE / name).is_file(), reason=f"page/{name} is not built"))
        for name in ("index", "start", "camera")
    ],
)
def test_the_neutral_files_give_nothing_away(name: str) -> None:
    text = (PAGE / name).read_text(encoding="utf-8")
    found = re.findall(rf"(?<![a-z])(?:{TELLING}|{NAMED})(?![a-z])", text, re.IGNORECASE)
    assert not found, sorted(set(found))
