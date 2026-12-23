"""Keep the test instance off the real network. TEST ONLY.

dev/run.py loads this file on its own (not as part of the demo_home package) and calls
``install()`` before Home Assistant is imported. Everything that is not loopback is
refused and written to a log file, which the tests expect to stay empty.

Layers, the first one is the one that also covers C code and child processes:

1. On macOS dev/run.py starts the whole process inside ``sandbox-exec`` with
   ``SANDBOX_PROFILE``.
2. A Python audit hook refuses socket calls that leave the computer and records them.
3. Libraries that talk to the network without Python sockets (c-ares) or look for
   devices (mDNS, adapter lists) are replaced before Home Assistant sees them.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import sys
import threading
from pathlib import Path

SANDBOX_PROFILE = """(version 1)
(allow default)
(deny network*)
(allow network-outbound (remote ip "localhost:*"))
(allow network-bind (local ip "localhost:*"))
(allow network-inbound (local ip "localhost:*"))
"""

_LOCAL_NAMES = {"localhost", "localhost.", "ip6-localhost"}
_lock = threading.Lock()
_log: Path | None = None
_installed = False


def is_loopback(host: object) -> bool:
    """Return True for 127.0.0.0/8, ::1 and localhost."""
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not isinstance(host, str):
        return False
    if host.lower() in _LOCAL_NAMES:
        return True
    try:
        address = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return (mapped or address).is_loopback


def _is_literal(host: object) -> bool:
    try:
        ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return False
    return True


def record(kind: str, target: object) -> None:
    """Write one refused attempt to the log file."""
    if _log is None:
        return
    with _lock, _log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"kind": kind, "target": str(target)}) + "\n")


def _refuse(kind: str, target: object, error: type[OSError] = ConnectionRefusedError) -> None:
    record(kind, target)
    raise error(f"test instance: {kind} to {target!r} is blocked, only loopback is allowed")


def _audit(event: str, args: tuple) -> None:
    if not event.startswith("socket."):
        return
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg", "socket.bind"):
        address = args[1]
        # None: sendmsg on a connected socket. str/bytes: a local unix socket.
        if isinstance(address, tuple) and not is_loopback(address[0]):
            _refuse(event[7:], address[:2])
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
        host = args[0]
        # An address literal needs no lookup; connecting to it is checked above.
        if host is not None and not is_loopback(host) and not _is_literal(host):
            _refuse("lookup", host, socket.gaierror)
    elif event == "socket.gethostbyaddr":
        if not is_loopback(args[0]):
            _refuse("reverse-lookup", args[0], socket.herror)
    elif event == "socket.getnameinfo":
        if not is_loopback(args[0][0]):
            _refuse("reverse-lookup", args[0][0], socket.gaierror)


def os_sandbox_active() -> bool:
    """Probe the operating system layer. Call before install().

    Connecting a UDP socket sends no packet, and 192.0.2.1 is reserved for documentation.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
        except PermissionError:
            return True
        except OSError:
            return False
    return False


def install(log_file: Path) -> None:
    """Block and record everything that is not loopback, for the rest of the process."""
    global _installed, _log
    _log = Path(log_file)
    _log.write_text("", encoding="utf-8")
    if _installed:
        return
    _installed = True
    sys.addaudithook(_audit)
    _patch_libraries()
    # demo_home refuses to load in a process without this.
    sys.tars_netguard = True


def _patch_libraries() -> None:
    import aiodns
    import aiohttp.connector
    import aiohttp.resolver
    import ifaddr
    import zeroconf

    # c-ares resolves names in C, past the audit hook.
    def _no_dns(self, *args, **kwargs):
        _refuse("dns", args[0] if args else "?", socket.gaierror)

    for name in ("query", "query_dns", "gethostbyname", "getaddrinfo", "gethostbyaddr", "getnameinfo"):
        if hasattr(aiodns.DNSResolver, name):
            setattr(aiodns.DNSResolver, name, _no_dns)
    aiohttp.connector.DefaultResolver = aiohttp.resolver.ThreadedResolver

    # No mDNS, not even by accident.
    def _no_zeroconf(self, *args, **kwargs):
        record("mdns", "zeroconf")
        raise RuntimeError("test instance: zeroconf is disabled")

    zeroconf.Zeroconf.__init__ = _no_zeroconf

    # Home Assistant must not even learn the addresses of this computer's networks.
    real_adapters = ifaddr.get_adapters

    def _loopback_adapters(*args, **kwargs):
        adapters = []
        for adapter in real_adapters(*args, **kwargs):
            # IPv4 addresses are strings, IPv6 addresses are (address, flow, scope).
            adapter.ips = [ip for ip in adapter.ips if is_loopback(ip.ip if isinstance(ip.ip, str) else ip.ip[0])]
            if adapter.ips:
                adapters.append(adapter)
        return adapters

    ifaddr.get_adapters = _loopback_adapters


def patch_homeassistant() -> None:
    """Replace the two places where the core itself reaches for the network."""
    from aiohttp.abc import AbstractResolver

    from homeassistant.components.network import util as network_util
    from homeassistant.helpers import aiohttp_client

    class LoopbackResolver(AbstractResolver):
        async def resolve(self, host, port=0, family=socket.AF_INET):
            if not is_loopback(host):
                _refuse("lookup", host, socket.gaierror)
            answer = {"hostname": host, "host": "127.0.0.1", "port": port}
            return [{**answer, "family": socket.AF_INET, "proto": 0, "flags": 0}]

        async def close(self):
            """Nothing to close."""

        async def real_close(self):
            """Nothing to close, Home Assistant calls this on shutdown."""

    # The original resolver starts zeroconf.
    aiohttp_client._async_make_resolver = lambda hass: LoopbackResolver()
    # The original connects a UDP socket towards the internet to find the own address.
    network_util.async_get_source_ip = lambda target_ip: "127.0.0.1"
