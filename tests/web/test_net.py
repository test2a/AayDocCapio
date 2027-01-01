# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for LAN discovery and bind resolution (F-74)."""

from __future__ import annotations

import pytest

import server.net as net


def test_validate_port_accepts_range():
    assert net.validate_port(8765) == 8765
    assert net.validate_port(" 1024 ") == 1024
    assert net.validate_port(65535) == 65535


@pytest.mark.parametrize("value", [None, "", "abc", 1023, 0, -1, 65536])
def test_validate_port_rejects_bad_values(value):
    with pytest.raises(ValueError, match="1024 and 65535"):
        net.validate_port(value)


def test_normalize_bind_mode_aliases():
    assert net.normalize_bind_mode("lan") == "lan"
    assert net.normalize_bind_mode("network") == "lan"
    assert net.normalize_bind_mode("localhost") == "localhost"
    assert net.normalize_bind_mode("This_device") == "localhost"
    with pytest.raises(ValueError, match="Local network"):
        net.normalize_bind_mode("something-else")


def test_resolve_bind_localhost_is_loopback_only():
    plan = net.resolve_bind("localhost", 8765, ips=["192.168.1.20"])
    assert plan.host == "127.0.0.1"
    assert plan.primary_url == "http://127.0.0.1:8765"
    assert plan.urls == ["http://127.0.0.1:8765"]
    assert plan.local_urls == ["http://127.0.0.1:8765"]
    assert plan.lan_urls == []
    assert plan.lan is False


def test_resolve_bind_lan_uses_primary_ip_and_marks_lan():
    plan = net.resolve_bind("lan", 8765, ips=["192.168.1.20"])
    assert plan.host == "192.168.1.20"
    assert plan.urls == ["http://192.168.1.20:8765"]
    assert plan.lan_urls == ["http://192.168.1.20:8765"]
    assert plan.local_urls == []
    assert plan.lan is True


def test_resolve_bind_lan_falls_back_to_loopback_without_lan_ip():
    plan = net.resolve_bind("lan", 8765, ips=[])
    assert plan.host == "127.0.0.1"
    assert plan.urls == ["http://127.0.0.1:8765"]
    assert plan.lan_urls == []
    assert plan.lan is False


def test_resolve_bind_lan_ignores_bad_candidates():
    plan = net.resolve_bind("lan", 8765, ips=["not-an-ip", "127.0.0.1", "192.168.5.9"])
    assert plan.host == "192.168.5.9"


def test_detect_lan_ips_prefers_private_and_deduplicates(monkeypatch):
    answers = []

    class FakeSock:
        def __init__(self, result):
            self._result = result

        def settimeout(self, _timeout):
            pass

        def connect(self, _target):
            if isinstance(self._result, OSError):
                raise self._result

        def getsockname(self):
            return (self._result, 50000)

        def close(self):
            pass

    results = iter(["203.0.113.9", "192.168.1.20", OSError("no route")])
    monkeypatch.setattr(net.socket, "socket", lambda *a, **k: FakeSock(next(results)))
    monkeypatch.setattr(net.socket, "getaddrinfo",
                        lambda *a, **k: [(2, 1, 6, "", ("192.168.1.20", 0))])
    ips = net.detect_lan_ips()
    assert ips[0] == "192.168.1.20"
    assert "203.0.113.9" in ips
    assert len(ips) == len(set(ips))


def test_detect_lan_ips_handles_no_network(monkeypatch):
    monkeypatch.setattr(net.socket, "socket",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(net.socket, "getaddrinfo",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    assert net.detect_lan_ips() == []
