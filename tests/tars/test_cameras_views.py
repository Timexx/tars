"""Photos, videos and exports, cameras/views.py, attacked through a real server in memory with the real sign-in of Home
Assistant. See docs/cameras.md, "Who may see it".

A refusal has to be, byte for byte, what Home Assistant says about an address that does not exist.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from collections.abc import AsyncGenerator
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from aiohttp import DummyCookieJar, TCPConnector, web
from aiohttp.test_utils import TestClient, TestServer
from camera_home import Cameras
from conftest import Clock
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components import media_source
from homeassistant.components.http.auth import async_setup_auth, async_sign_path
from homeassistant.components.http.cors import setup_cors
from homeassistant.components.http.headers import setup_headers
from homeassistant.components.http.request_context import setup_request_context
from homeassistant.components.http.security_filter import setup_security_filter
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers.http import KEY_HASS, current_request
from house import House
from test_cameras_who import NAMES, NOT_ALLOWED, PERSONAS, Household, cameras, family  # noqa: F401, fixtures

from custom_components.tars.cameras import views
from custom_components.tars.guests.door import COOKIE

LOCAL = "media-source://media_source/local"
# an address nobody has ever registered
NOWHERE = "/api/never-there"
OUTSIDE = "203.0.113.7"
CAST = "https://cast.home-assistant.io"
METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "PROPFIND", "REPORT"]
# headers somebody might hope to learn something with
ODD_HEADERS: list[dict[str, str]] = [
    {"Range": "bytes=0-1"},
    {"Range": "bytes=999999999-"},
    {"If-None-Match": "*"},
    {"If-Match": '"x"'},
    {"If-Modified-Since": "Mon, 28 Dec 2099 10:00:00 GMT"},
    {"Expect": "100-continue"},
    {"Expect": "something"},
    {"Origin": "https://evil.example"},
    {"Origin": CAST, "Access-Control-Request-Method": "GET"},
    {"Authorization": "Bearer " + "a" * 16},
    {"Authorization": "Basic " + "a" * 16},
]


@web.middleware
async def remote_from_header(request: web.Request, handler):
    """Stands for the proxy: who is asking."""
    if address := request.headers.get("X-Test-Remote"):
        request = request.clone(remote=address)
    return await handler(request)


class Answer:
    def __init__(self, status: int, headers: Any, body: bytes) -> None:
        self.status, self.headers, self.body = status, headers, body


class Web:
    """The family, a server with the checks Home Assistant has in front of every address, and one report."""

    def __init__(self, family: Household, app: web.Application) -> None:
        self.family, self.hass, self.app = family, family.hass, app
        self.files = views.Files(family.hass)
        self.files.register(app)
        self.files.camera = family.cameras.feature
        self.client: TestClient
        self.report: dict[str, Any]
        self.export = ""

    @property
    def feature(self):
        return self.family.cameras.feature

    @property
    def camera(self) -> str:
        return self.report["takes"][0]["camera"]

    def headers(self, who: str | None, headers: dict[str, str] | None = None) -> dict[str, str]:
        head = dict(headers or {})
        if who:
            head["Authorization"] = f"Bearer {self.hass.auth.async_create_access_token(self.family.tokens[who])}"
        return head

    async def ask(
        self, method: str, path: str, who: str | None = None, headers: dict[str, str] | None = None
    ) -> Answer:
        async with self.client.request(method, path, headers=self.headers(who, headers), allow_redirects=False) as got:
            return Answer(got.status, got.headers, await got.read())

    async def raw(self, method: str, path: str, headers: dict[str, str]) -> bytes:
        """Byte for byte what comes back, without the date."""
        head = {"Host": "home.example.org"} | headers
        lines = [f"{method} {path} HTTP/1.1", *(f"{name}: {value}" for name, value in head.items())]
        reader, writer = await asyncio.open_connection(self.client.server.host, self.client.server.port)
        writer.write("\r\n".join([*lines, "Connection: close", "", ""]).encode("latin-1"))
        answer = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        return re.sub(rb"\r\nDate: [^\r\n]*", b"", answer)

    async def nothing(
        self,
        path: str,
        who: str | None = None,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        nowhere: str = NOWHERE,
    ) -> None:
        """This is answered exactly like an address that was never registered."""
        head = self.headers(who, headers)
        got, never = await self.raw(method, path, head), await self.raw(method, nowhere, head)
        assert got == never, (method, path, who, headers, got, never)
        assert got.split()[1] not in (b"200", b"206", b"304", b"401", b"403", b"500", b"503"), (method, path, got)

    def addresses(self) -> list[str]:
        """Photo, video and export, without a signature."""
        take = self.report["takes"][0]
        found = [
            views.photo_path(self.report["id"], take["camera"], 0, take["photos"][0]),
            views.video_path(self.report["id"], take["camera"], take["video"]),
        ]
        return [*found, views.export_path(self.export)] if self.export else found

    async def signed(self, who: str) -> list[str]:
        """The addresses as the page of this person gets them: photo, video, and for administrators the export."""
        page = self.family.page(who)
        shown = await page.ask("tars/camera/one", report=self.report["id"])
        found = [shown["takes"][0]["photos"][0], shown["takes"][0]["video"]]
        if self.export and PERSONAS[who][1]:
            exports = (await page.ask("tars/camera/space"))["exports"]
            found.append(next(each["url"] for each in exports if each["id"] == self.export))
        return found

    def own_signature(self, who: str, path: str, hours: float = 1) -> str:
        """What anybody who is signed in can have Home Assistant make, with `auth/sign_path`."""
        token = self.family.tokens[who]
        return async_sign_path(self.hass, path, timedelta(hours=hours), refresh_token_id=token.id)

    async def make_export(self) -> str:
        key = (await self.family.page("admin").ask("tars/camera/export", ids=[self.report["id"]]))["export"]
        await self.family.cameras.until(lambda: self.feature.exports[key]["state"] == "ready")
        await self.family.cameras.quiet()
        self.export = key
        return key

    def on_disk(self, n: int) -> bytes:
        """What is on the shelf: the photo (0) or the video (1) of the report."""
        take = self.report["takes"][0]
        shelf = self.feature.shelf
        return (shelf.photo(self.report, take, 0) if n == 0 else shelf.video(self.report, take)).read_bytes()


def server(hass: HomeAssistant) -> web.Application:
    return web.Application(middlewares=[remote_from_header])


async def checks_of_home_assistant(hass: HomeAssistant, app: web.Application) -> None:
    """In the order in which Home Assistant puts them."""
    app[KEY_HASS] = hass
    setup_request_context(app, current_request)
    setup_security_filter(app)
    await async_setup_auth(hass, app)
    setup_headers(app, True)
    setup_cors(app, [CAST])


def client(app: web.Application) -> TestClient:
    # a new connection each time: hours pass in between, and a server does not keep one that long
    return TestClient(TestServer(app), connector=TCPConnector(force_close=True), cookie_jar=DummyCookieJar())


@pytest_asyncio.fixture
async def site(family: Household, clock: Clock) -> AsyncGenerator[Web]:
    await family.move_in()
    app = server(family.hass)
    await checks_of_home_assistant(family.hass, app)
    made = Web(family, app)
    made.report = await family.filmed(clock)
    async with client(app) as made.client:
        yield made


# ====================================================================== who may, gets it


@pytest.mark.parametrize("who", [name for name, (watches, _) in PERSONAS.items() if watches])
async def test_who_may_see_it_gets_it(site: Web, who: str) -> None:
    take = site.report["takes"][0]
    for signed, path in zip(
        [False, False, True, True], [*site.addresses(), *(await site.signed(who))[:2]], strict=True
    ):
        video = "/video/" in path
        got = await site.ask("GET", path, who=None if signed else who, headers={"Origin": "https://evil.example"})
        assert got.status == 200 and got.body == site.on_disk(int(video))
        assert got.headers["Content-Type"] == ("video/mp4" if video else "image/jpeg")
        assert got.headers["Cache-Control"] == ("private, no-store" if video else "private, no-cache")
        assert got.headers["Content-Security-Policy"] == "default-src 'none'; sandbox"
        assert got.headers["Cross-Origin-Resource-Policy"] == "same-origin"
        assert got.headers["X-Content-Type-Options"] == "nosniff"
        assert got.headers["Referrer-Policy"] == "no-referrer"
        assert "Access-Control-Allow-Origin" not in got.headers
        head = str(dict(got.headers))
        for secret in (*NAMES, "Hallway", take["key"], take["camera"], site.report["id"], ".jpg", ".mp4", "tars-", "/"):
            # the only slashes are those of types
            assert secret not in head.replace("video/mp4", "").replace("image/jpeg", ""), secret


async def test_range_requests_and_asking_again(site: Web) -> None:
    photo, video = await site.signed("alex")
    whole = site.on_disk(1)
    for wanted, part, where in (
        ("bytes=0-3", whole[:4], f"bytes 0-3/{len(whole)}"),
        ("bytes=2-", whole[2:], f"bytes 2-{len(whole) - 1}/{len(whole)}"),
        ("bytes=-3", whole[-3:], f"bytes {len(whole) - 3}-{len(whole) - 1}/{len(whole)}"),
    ):
        got = await site.ask("GET", video, headers={"Range": wanted})
        assert (got.status, got.body, got.headers["Content-Range"]) == (206, part, where)
        assert got.headers["Cache-Control"] == "private, no-store"
    head = await site.ask("HEAD", video)
    assert (head.status, head.body, head.headers["Content-Length"]) == (200, b"", str(len(whole)))

    first = await site.ask("GET", photo)
    again = await site.ask("GET", photo, headers={"If-None-Match": first.headers["ETag"]})
    assert (again.status, again.body, again.headers["Cache-Control"]) == (304, b"", "private, no-cache")


async def test_an_address_stays_the_same_until_half_its_time_is_over(site: Web, clock: Clock) -> None:
    first = await site.signed("alex")
    assert await site.signed("alex") == first
    assert await site.signed("reader") != first
    await clock.on(hours=6, minutes=1)
    later = await site.signed("alex")
    assert later != first
    assert (await site.ask("GET", later[0])).status == (await site.ask("GET", first[0])).status == 200


async def test_an_export_is_for_administrators(site: Web) -> None:
    await site.make_export()
    address = (await site.signed("admin"))[2]
    for who in ("admin", "owner", None):
        got = await site.ask("GET", address if who is None else views.export_path(site.export), who=who)
        assert got.status == 200 and got.body.startswith(b"PK")
        assert got.headers["Cache-Control"] == "private, no-store" and got.headers["Content-Type"] == "application/zip"
        assert re.fullmatch(r'attachment; filename="TARS_[0-9_-]+\.zip"', got.headers["Content-Disposition"])
        assert not any(name in str(dict(got.headers)) for name in (*NAMES, "Hallway", site.export, "tars-"))
    # somebody who may watch, but not keep
    for who in ("alex", "reader", "outside"):
        for method in ("GET", "HEAD"):
            await site.nothing(views.export_path(site.export), who=who, method=method)
            await site.nothing(site.own_signature(who, views.export_path(site.export)), method=method)


async def test_only_fetching_keeps_an_export(site: Web, clock: Clock) -> None:
    await site.make_export()
    address = (await site.signed("admin"))[2]
    for _ in range(2):
        await clock.on(minutes=2)
        assert (await site.ask("HEAD", address)).status == 200
    # five minutes after it was made, however often somebody only looked
    await clock.on(minutes=2)
    await site.family.cameras.quiet()
    assert not site.feature.exports
    await site.nothing(address)
    await site.nothing(views.export_path(site.export), who="admin")


async def test_an_export_that_is_not_ready_is_not_there(site: Web) -> None:
    await site.make_export()
    for state in ("running", "failed"):
        site.feature.exports[site.export]["state"] = state
        await site.nothing(views.export_path(site.export), who="admin")
    site.feature.exports[site.export]["state"] = "ready"
    site.feature.shelf.export(site.export).unlink()
    await site.nothing(views.export_path(site.export), who="admin")


# ====================================================================== who may not


@pytest.mark.parametrize("who", [None, *NOT_ALLOWED])
async def test_everybody_else_is_told_there_is_nothing(site: Web, who: str | None) -> None:
    await site.make_export()
    for path in site.addresses():
        for method in ("GET", "HEAD"):
            await site.nothing(path, who=who, method=method)
            if who:
                await site.nothing(site.own_signature(who, path), method=method)
        for headers in ODD_HEADERS:
            await site.nothing(path, who=who, headers=headers)


async def test_who_may_only_sign_in_from_home_gets_nothing_outside(site: Web) -> None:
    away = {"X-Test-Remote": OUTSIDE}
    for path in await site.signed("outside"):
        assert (await site.ask("GET", path)).status == 200
        await site.nothing(path, headers=away)
    for path in site.addresses():
        assert (await site.ask("GET", path, who="outside")).status == 200
        await site.nothing(path, who="outside", headers=away)


async def test_every_method_but_get_and_head(site: Web) -> None:
    await site.make_export()
    signed = await site.signed("admin")
    for method in METHODS:
        if method in ("GET", "HEAD"):
            continue
        for path, with_signature in zip(site.addresses(), signed, strict=True):
            for who, address in ((None, path), (None, with_signature), ("owner", path), ("sam", with_signature)):
                await site.nothing(address, who=who, method=method)
    # and nothing was done by any of it
    assert site.on_disk(0) and site.feature.exports[site.export]["state"] == "ready"


async def test_a_signature_opens_one_thing_only(site: Web, clock: Clock) -> None:
    other = await site.family.filmed(clock)
    await site.make_export()
    photo, video, export = await site.signed("admin")
    report, camera = site.report["id"], site.camera
    size, take = site.report["takes"][0]["photos"][0], other["takes"][0]
    for signature, paths in (
        (
            photo.partition("authSig=")[2],
            [
                views.photo_path(other["id"], camera, 0, take["photos"][0]),
                views.photo_path(report, "0" * 32, 0, size),
                views.photo_path(report, camera, 1, size),
                views.photo_path(report, camera, 0, size + 1),
                f"{views.URL}/photo/{report}/{camera}/0",
                f"{views.URL}/photo/{report}/{camera}/0?v={size}&w=1",
                f"{views.URL}/photo/{report}/{camera}/0?w=1&v={size}",
                f"{views.URL}/photo/{report}/{camera}/0?v={size}&v={size}",
                views.video_path(report, camera, site.report["takes"][0]["video"]),
                views.export_path(site.export),
            ],
        ),
        (video.partition("authSig=")[2], [views.export_path(site.export), site.addresses()[0]]),
        (export.partition("authSig=")[2], site.addresses()[:2]),
    ):
        for path in paths:
            joined = f"{path}{'&' if '?' in path else '?'}authSig={signature}"
            await site.nothing(joined)
    # a changed, cut or invented signature
    start, _, signature = photo.partition("authSig=")
    header, body, seal = signature.split(".")
    for wrong in (signature[:-4], f"{header}.{body}.{'A' * len(seal)}", "a" * 16, "", "null", f"{header}.{body}."):
        await site.nothing(f"{start}authSig={wrong}")
    # the first one counts, so a good one behind a bad one does not help
    await site.nothing(f"{start}authSig=x&authSig={signature}")


async def test_an_old_address_ends_after_twelve_hours(site: Web, clock: Clock) -> None:
    addresses = await site.signed("alex")
    await clock.on(hours=11, minutes=59)
    for path in addresses:
        assert (await site.ask("GET", path)).status == 200
    await clock.on(minutes=2)
    for path in addresses:
        await site.nothing(path)


async def test_signed_out_is_gone_at_once(site: Web) -> None:
    await site.make_export()
    addresses = await site.signed("admin")
    other = await site.signed("alex")
    site.hass.auth.async_remove_refresh_token(site.family.tokens["admin"])
    for path in addresses:
        await site.nothing(path)
        await site.nothing(path, method="HEAD")
    assert (await site.ask("GET", other[0])).status == 200


async def test_a_signature_of_one_while_another_one_is_signed_in(site: Web) -> None:
    """The sign-in that comes with the request counts, not the one in the address."""
    for path in await site.signed("alex"):
        await site.nothing(path, who="sam")
    # a sign-in that is worth nothing changes nothing
    path = (await site.signed("alex"))[0]
    assert (await site.ask("GET", path, headers={"Authorization": "Bearer " + "a" * 16})).status == 200


async def test_an_address_in_other_hands(site: Web) -> None:
    """A browser loads <img> and <video> without signing in, so whoever has a copy of the address has the one file, for as
    long as that sign-in lasts and its person may see it. That is all they have.
    """
    photo, video = await site.signed("alex")
    assert (await site.ask("GET", photo, headers={"X-Test-Remote": OUTSIDE})).status == 200
    await site.nothing(photo.partition("?")[0])
    await site.nothing(video.partition("authSig=")[0])


@pytest.mark.parametrize("why", ["taken off the list", "a normal user", "removed", "switched off", "another user"])
async def test_an_address_that_is_still_valid_ends_with_the_right(site: Web, why: str) -> None:
    family = site.family
    who = "admin" if why == "a normal user" else "alex"
    addresses = await site.signed(who)
    assert (await site.ask("GET", addresses[1], headers={"Range": "bytes=0-1"})).status == 206
    if why == "taken off the list":
        await family.choose("reader")
    elif why == "a normal user":
        await site.hass.auth.async_update_user(family.users[who], group_ids=[GROUP_ID_USER])
    elif why == "removed":
        await site.hass.auth.async_remove_user(family.users[who])
    elif why == "switched off":
        await site.hass.auth.async_update_user(family.users[who], is_active=False)
    else:
        site.hass.states.async_set("person.alex", "home", {"user_id": family.users["sam"].id})
    for path in addresses:
        for headers in ({}, {"Range": "bytes=0-1"}, {"If-None-Match": "*"}):
            await site.nothing(path, headers=headers)


@pytest.mark.parametrize("why", ["feature off", "not started", "reloaded", "stopped", "Home Assistant stopping"])
async def test_without_cameras_there_is_no_address(site: Web, why: str) -> None:
    await site.make_export()
    addresses = await site.signed("admin")
    if why == "feature off":
        await site.family.feature_off()
    elif why == "not started":
        await site.family.not_started()
    elif why == "reloaded":
        site.files.camera = None  # what __init__.py does before TARS stops
    elif why == "stopped":
        await site.family.house.stop()  # and if nothing had taken the feature away
    else:
        site.hass.set_state(CoreState.stopping)
    for path, signed in zip(site.addresses(), addresses, strict=True):
        for method in ("GET", "HEAD", "POST", "OPTIONS"):
            await site.nothing(signed, method=method)
            await site.nothing(path, who="owner", method=method)
    site.hass.set_state(CoreState.running)


# ====================================================================== what is not there


async def test_odd_names_and_numbers(site: Web) -> None:
    report, camera = site.report["id"], site.camera
    photo, video = f"{views.URL}/photo", f"{views.URL}/video"
    export = f"{views.URL}/export"
    odd = [
        f"{photo}/{report}/{camera}/{n}"
        for n in ("5", "9", "-1", "-0", "00", "01", "+0", "1_0", "%200", "0%20", "0.0", "%D9%A0", "%EF%BC%90", "%C2%B2")
    ]
    odd += [
        f"{photo}/{report}/{camera}/1",
        f"{photo}/{report}/{camera}",
        f"{photo}/{report}/{camera}/0/",
        f"{photo}/{report}/{camera}/0.jpg",
        f"{photo}/{report}/{camera}//0",
        f"{photo}//{camera}/0",
        f"{photo}/20260610-120000-000000/{camera}/0",
        f"{photo}/{report.upper()}X/{camera}/0",
        f"{photo}/{report}/{'0' * 32}/0",
        f"{photo}/{report}%00/{camera}/0",
        f"{photo}/{report}/{camera}%00/0",
        f"{photo}/{'a' * 4000}/{camera}/0",
        f"{photo}/{report}/{'a' * 4000}/0",
        f"{photo}/{report}/{camera}/{'9' * 4000}",
        f"{photo}/{site.feature.shelf.folder.name}/{camera}/0",
        f"{video}/{report}",
        f"{video}/{report}/{camera}/0",
        f"{video}/{report}%2F{camera}",
        f"{video}/{report}/{camera}.mp4",
        f"{export}/{'a' * 16}",
        f"{export}/{report}",
        f"{export}/%00",
        f"{views.URL}",
        f"{views.URL}/",
        f"{views.URL}/photo",
        f"{views.URL}/other/{report}/{camera}/0",
    ]
    for path in odd:
        for who in ("owner", None):
            await site.nothing(path, who=who)


async def test_dots_and_slashes_lead_nowhere(site: Web) -> None:
    """Home Assistant refuses some of them before anything else: the same for an address that does not exist."""
    for trick in (
        "../../secrets.yaml",
        "%2e%2e%2f%2e%2e%2fsecrets.yaml",
        "%252e%252e%252fsecrets.yaml",
        "..%5c..%5csecrets.yaml",
        "%2Fetc%2Fpasswd",
        "%09",
        "%0d%0a",
        "a" * 9000,
    ):
        for path in (f"photo/{trick}/x/0", f"video/x/{trick}", f"export/{trick}"):
            for who in ("owner", None):
                got = await site.raw("GET", f"{views.URL}/{path}", site.headers(who))
                assert got.split()[1] in (b"400", b"404"), (path, got)
                assert b"secrets" not in got and b"root:" not in got and b"film" not in got


async def test_what_is_deleted_or_missing_is_not_there(site: Web, clock: Clock) -> None:
    paths = site.addresses()
    take = site.report["takes"][0]
    shelf = site.feature.shelf
    photo, video = shelf.photo(site.report, take, 0), shelf.video(site.report, take)
    kept = photo.read_bytes()

    if os.geteuid() != 0:  # a file that can't be read is none either, not a 403
        photo.chmod(0)
        video.chmod(0)
        for path in paths:
            await site.nothing(path, who="alex")
        photo.chmod(0o600)
        video.chmod(0o600)
    photo.unlink()
    video.unlink()
    for path in paths:
        await site.nothing(path, who="alex")
        await site.nothing(path, who="alex", method="HEAD")
    photo.write_bytes(kept)
    video.write_bytes(kept)

    assert await site.family.page("admin").ask("tars/camera/delete", ids=[site.report["id"]]) == {"count": 1}
    for path in paths:
        await site.nothing(path, who="owner")


async def test_what_is_still_coming_is_not_there(site: Web) -> None:
    report = site.feature.book.get(site.feature.record("Hallway"))
    camera = report["takes"][0]["camera"]
    # half written files are on the shelf, the book does not know of a video yet
    await site.nothing(views.video_path(report["id"], camera, 1), who="owner")
    await site.nothing(views.photo_path(report["id"], camera, 1, 1), who="owner")
    await site.family.cameras.until(lambda: report["takes"][0]["photos"])


async def test_nothing_is_looked_up_before_the_rights_are_checked(site: Web, monkeypatch: pytest.MonkeyPatch) -> None:
    """So a refusal takes no longer for something that exists."""
    await site.make_export()
    looked: list[str] = []
    for name in ("photo_file", "video_file", "export_file", "export_fetched"):
        monkeypatch.setattr(site.feature, name, lambda *args, name=name: looked.append(name))
    signed = await site.signed("admin")
    for path in site.addresses():
        for who in (None, *NOT_ALLOWED):
            await site.ask("GET", path, who=who)
            await site.ask("HEAD", path, who=who)
        await site.ask("POST", path, who="owner")
    for path in signed:
        await site.ask("GET", path, who="sam")
    for who in ("alex", "reader"):
        await site.ask("GET", views.export_path(site.export), who=who)
    assert not looked


# ====================================================================== the rest


async def test_the_log_says_nothing(site: Web, caplog: pytest.LogCaptureFixture) -> None:
    await site.make_export()
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    signed = await site.signed("admin")
    for path in [*signed, *site.addresses()]:
        for who in (None, "admin", "sam"):
            await site.ask("GET", path, who=who)
            await site.ask("POST", path, who=who)
    take = site.report["takes"][0]
    for secret in ("authSig", take["key"], *NAMES, "Hallway", "TARS_", ".jpg", ".mp4"):
        assert secret not in caplog.text, secret


async def test_a_guest_and_a_page_elsewhere(site: Web) -> None:
    """A guest is not signed in to Home Assistant, whatever cookie the page of TARS has set. A page of somebody else has no
    sign-in to send along: nothing here works with a cookie, so there is nothing to forge.
    """
    cookie = {"Cookie": f"{COOKIE}={'a' * 43}"}
    for path in site.addresses():
        await site.nothing(path, headers=cookie)
        for origin in (CAST, "https://evil.example"):
            asks = {"Origin": origin, "Access-Control-Request-Method": "GET"}
            await site.nothing(path, method="OPTIONS", headers=asks)
    # with a leaked address another origin still can't show it in a page of its own
    for path in await site.signed("alex"):
        got = await site.ask("GET", path, headers={"Origin": CAST})
        assert got.headers["Cross-Origin-Resource-Policy"] == "same-origin"
        assert "Access-Control-Allow-Origin" not in got.headers


# ====================================================================== the other way in: the media of Home Assistant


@pytest_asyncio.fixture
async def media(family: Household, clock: Clock) -> AsyncGenerator[Web]:
    """The same family with the media browser of Home Assistant, which everybody has who is signed in."""
    await family.move_in()
    app = server(family.hass)
    await checks_of_home_assistant(family.hass, app)

    def register(view: Any) -> None:
        (view() if isinstance(view, type) else view).register(family.hass, app, app.router)

    family.hass.http = SimpleNamespace(register_view=register, supervisor_unix_socket_path=None)
    assert await media_source.async_setup(family.hass, {})
    family.hass.config.components.add("media_source")
    made = Web(family, app)
    made.report = await family.filmed(clock)
    async with client(app) as made.client:
        yield made


async def test_the_media_browser_does_not_show_the_folder_by_itself(media: Web) -> None:
    page = media.family.page("sam")
    (media.family.cameras.media / "holiday.jpg").write_bytes(b"holiday")
    root = await page.ask("media_source/browse_media", media_content_id=LOCAL)
    # it works for what is meant to be seen
    assert "holiday.jpg" in str(root) and "tars" not in str(root)
    assert (await media.ask("GET", "/media/local/holiday.jpg", who="sam")).body == b"holiday"
    key = media.report["takes"][0]["key"]
    for where in ("media-source://media_source", LOCAL, f"{LOCAL}/{media.feature.shelf.folder.name}"):
        for query in ("2026", "tars", key, "video", ""):
            found = await page.ask("media_source/search_media", media_content_id=where, search_query=query)
            assert isinstance(found, dict)
            assert key not in str(found) and media.report["id"] not in str(found)


async def test_the_media_browser_does_not_say_that_there_is_a_folder(media: Web) -> None:
    page = media.family.page("sam")
    never = await page.answer("media_source/browse_media", media_content_id=f"{LOCAL}/never-there")
    assert not never["success"]
    for guess in (".tars", ".tars-", ".tars/2026-06", ".tars-" + "0" * 16, "TARS recordings", "2026-06", "export"):
        assert await page.answer("media_source/browse_media", media_content_id=f"{LOCAL}/{guess}") == never


async def test_the_media_browser_gives_nothing_to_who_knows_every_name(media: Web, caplog: pytest.LogCaptureFixture) -> None:
    """No browser is ever told the name of the folder or of a file. Not even that would help."""
    await media.make_export()
    page, feature, folder = media.family.page("sam"), media.feature, media.feature.shelf.folder
    report = feature.book.get(feature.record("Hallway"))
    await media.family.cameras.until(lambda: report["takes"][0]["photos"])
    # what is just being written, with every name that it has in between
    video = feature.shelf.video(report, report["takes"][0])
    for ending in (".own.part", ".own.part.part", ".own.part.live.part", ".own.part.live.part.tmp", ".both.part"):
        video.with_name(video.name + ending).write_bytes(b"half a video")
    names = [str(file.relative_to(folder.parent)) for file in folder.rglob("*") if file.is_file()]
    assert len(names) >= 9 and any("/export/" in name for name in names)

    for where in (folder.name, f"{folder.name}/2026-06", f"{folder.name}/export"):
        found = await page.ask("media_source/browse_media", media_content_id=f"{LOCAL}/{where}")
        assert not [child for child in found["children"] if child["can_play"]], where
    for name in names:
        for method in ("GET", "HEAD"):
            assert (await media.ask(method, f"/media/local/{name}", who="sam")).status == 404, name
            assert (await media.ask(method, f"/media/local/{name}")).status == 401, name
        for command in ("browse_media", "resolve_media"):
            answer = await page.answer(f"media_source/{command}", media_content_id=f"{LOCAL}/{name}")
            assert not answer["success"], (command, name)
    for ending in (".jpg", ".mp4", "%00.jpg", "/.jpg", "?x=.jpg", "#.jpg", ";.jpg"):
        got = await media.ask("GET", f"/media/local/{names[0]}{ending}", who="sam")
        assert got.status in (400, 404), ending
