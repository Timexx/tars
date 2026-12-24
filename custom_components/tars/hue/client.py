"""What TARS says to a Hue Bridge: the pairing and CLIP v2, over HTTPS.

A bridge signs its own certificate, so there is nothing to check it against. The one it shows while pairing is
remembered, and after that the key is only ever sent to whoever shows the same one.
"""

from __future__ import annotations

import asyncio
import hashlib
import ssl
from typing import Any, Final

import aiohttp
from yarl import URL

TIMEOUT: Final = 5.0
# a lamp must not wait for a bridge that is slow
RECALL_TIMEOUT: Final = 1.0
NOT_PRESSED: Final = 101
DEVICE_TYPE: Final = "tars#home_assistant"


class HueError(Exception):
    """The bridge did not do it. No text ever holds a host, a key or a name: it could end up in a log."""


class Unreachable(HueError):
    """No answer."""


class Refused(HueError):
    """An answer that says no."""


class Missing(Refused):
    """What was asked about is not there."""


class Lost(HueError):
    """Another certificate, or the key is no longer accepted: the pairing does not hold."""


def base_url(host: str) -> URL:
    if host.count(":") > 1 and not host.startswith("["):  # a bare IPv6 address
        host = f"[{host}]"
    return URL(f"https://{host}")


async def async_fingerprint(host: str, timeout: float = TIMEOUT) -> bytes:
    """SHA-256 of the certificate that is shown right now. Nothing is sent."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        url = base_url(host)
        async with asyncio.timeout(timeout):
            _, writer = await asyncio.open_connection(url.host, url.port, ssl=context)
        try:
            certificate = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
        finally:
            writer.transport.abort()
    except OSError, TimeoutError, ValueError:
        raise Unreachable from None
    return hashlib.sha256(certificate).digest()


async def _ask(
    session: aiohttp.ClientSession,
    method: str,
    url: URL,
    pin: aiohttp.Fingerprint,
    timeout: float,
    body: Any = None,
    key: str | None = None,
) -> Any:
    try:
        async with asyncio.timeout(timeout):
            async with session.request(
                method,
                url,
                json=body,
                headers={"hue-application-key": key} if key else {},
                ssl=pin,
                allow_redirects=False,  # the key stays with whoever showed the certificate
            ) as response:
                if response.status == 403:
                    raise Lost
                if response.status == 404:
                    raise Missing
                if response.status >= 500:
                    raise Unreachable
                if response.status != 200:
                    raise Refused
                return await response.json(content_type=None)
    except aiohttp.ServerFingerprintMismatch:
        raise Lost from None
    except aiohttp.ClientError, OSError, TimeoutError:
        raise Unreachable from None
    except ValueError:
        raise Refused from None


async def async_pair(
    session: aiohttp.ClientSession, host: str, fingerprint: bytes, timeout: float = TIMEOUT
) -> str | None:
    """A key of its own, or None while the button of the bridge has not been pressed."""
    body = {"devicetype": DEVICE_TYPE, "generateclientkey": True}
    answer = await _ask(session, "POST", base_url(host) / "api", aiohttp.Fingerprint(fingerprint), timeout, body)
    first = answer[0] if isinstance(answer, list) and answer and isinstance(answer[0], dict) else {}
    if isinstance(success := first.get("success"), dict) and isinstance(key := success.get("username"), str):
        return key
    if isinstance(error := first.get("error"), dict) and error.get("type") == NOT_PRESSED:
        return None
    raise Refused


class Client:
    """One paired bridge."""

    def __init__(self, session: aiohttp.ClientSession, host: str, key: str, fingerprint: bytes) -> None:
        self.about = (host, key, fingerprint)
        self._session, self._key, self._base = session, key, base_url(host) / "clip/v2/resource"
        # one object for all requests: a connection is only used again for the very same one
        self._pin = aiohttp.Fingerprint(fingerprint)

    async def _request(self, method: str, path: str, body: Any = None, timeout: float = TIMEOUT) -> list[Any]:
        answer = await _ask(self._session, method, self._base / path, self._pin, timeout, body, self._key)
        if not isinstance(answer, dict) or answer.get("errors") or not isinstance(answer.get("data"), list):
            raise Refused
        return answer["data"]

    async def get(self, kind: str) -> dict[str, dict[str, Any]]:
        """Everything of one kind, by id."""
        return {item["id"]: item for item in await self._request("GET", kind)}

    async def post(self, kind: str, body: dict[str, Any]) -> str:
        """Returns the id of what has been made."""
        data = await self._request("POST", kind, body)
        if not data or not isinstance(rid := data[0].get("rid"), str):
            raise Refused
        return rid

    async def put(self, kind: str, rid: str, body: dict[str, Any]) -> None:
        await self._request("PUT", f"{kind}/{rid}", body)

    async def delete(self, kind: str, rid: str) -> None:
        """What is gone already is fine."""
        try:
            await self._request("DELETE", f"{kind}/{rid}")
        except Missing:
            pass

    async def recall(self, scene: str) -> None:
        await self._request("PUT", f"scene/{scene}", {"recall": {"action": "active"}}, RECALL_TIMEOUT)
