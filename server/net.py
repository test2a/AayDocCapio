# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LAN address discovery and bind resolution for the web interface (F-74)."""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass, field

DEFAULT_PORT = 8765
MIN_PORT = 1024
MAX_PORT = 65535
BIND_MODES = ("lan", "localhost")


@dataclass(frozen=True)
class BindPlan:
    mode: str
    host: str
    port: int
    urls: list[str] = field(default_factory=list)
    lan_urls: list[str] = field(default_factory=list)
    local_urls: list[str] = field(default_factory=list)
    lan: bool = False

    @property
    def primary_url(self) -> str:
        return self.urls[0] if self.urls else ""


def validate_port(value) -> int:
    """Return a usable port number or raise ValueError with a plain message."""
    try:
        port = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError("Port must be a whole number between 1024 and 65535.") from None
    if port < MIN_PORT or port > MAX_PORT:
        raise ValueError("Port must be a whole number between 1024 and 65535.")
    return port


def normalize_bind_mode(value) -> str:
    mode = str(value or "").strip().lower()
    if mode in ("lan", "network", "local_network"):
        return "lan"
    if mode in ("localhost", "local", "loopback", "this_device"):
        return "localhost"
    raise ValueError("Choose either Local network (LAN) or This device only.")


def _usable_ipv4(value: str) -> bool:
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        return False
    return (
        addr.version == 4
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_unspecified
        and not addr.is_multicast
    )


_RFC1918_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)


def _private_rank(value: str) -> int:
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        return 9
    if any(addr in network for network in _RFC1918_NETWORKS):
        return 0
    return 1


def detect_lan_ips() -> list[str]:
    """Return candidate non-loopback IPv4 addresses, most likely primary first.

    Uses the UDP connect trick (no packets are sent) plus hostname lookup as a
    fallback for machines with no default route. Private RFC1918 addresses are
    preferred over other routable addresses.
    """
    found: list[str] = []

    def _add(value: str) -> None:
        if value and _usable_ipv4(value) and value not in found:
            found.append(value)

    for target in (("10.255.255.255", 1), ("192.168.0.1", 1), ("8.8.8.8", 80)):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.25)
            sock.connect(target)
            _add(sock.getsockname()[0])
        except OSError:
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            try:
                _add(info[4][0])
            except (IndexError, TypeError):
                continue
    except OSError:
        pass

    return sorted(found, key=lambda ip: (_private_rank(ip), found.index(ip)))


def format_url(host: str, port: int) -> str:
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{port}"


def resolve_bind(mode: str, port, ips: list[str] | None = None) -> BindPlan:
    """Resolve the settings into a concrete host/port and reachable URLs.

    LAN mode binds the machine's primary LAN IPv4 address when one exists and
    falls back to 127.0.0.1 otherwise. Localhost mode always binds loopback.
    """
    port_num = validate_port(port)
    normalized = normalize_bind_mode(mode)

    if normalized == "localhost":
        url = format_url("127.0.0.1", port_num)
        return BindPlan(
            mode="localhost",
            host="127.0.0.1",
            port=port_num,
            urls=[url],
            lan_urls=[],
            local_urls=[url],
            lan=False,
        )

    candidates = [ip for ip in (ips if ips is not None else detect_lan_ips()) if _usable_ipv4(ip)]
    if not candidates:
        url = format_url("127.0.0.1", port_num)
        return BindPlan(
            mode="lan",
            host="127.0.0.1",
            port=port_num,
            urls=[url],
            lan_urls=[],
            local_urls=[url],
            lan=False,
        )

    host = candidates[0]
    url = format_url(host, port_num)
    return BindPlan(
        mode="lan",
        host=host,
        port=port_num,
        urls=[url],
        lan_urls=[url],
        local_urls=[],
        lan=True,
    )
