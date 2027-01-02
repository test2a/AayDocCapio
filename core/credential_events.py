# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Process-wide hub for wrong-credentials notifications (F-76).

The desktop app and the web server both record portal password rejections
through :mod:`core.credential_health`. This hub fans those events out to any
interested listener (the web SSE stream and the desktop banner bridge) without
coupling the worker threads to Qt widgets or HTTP responses.

Events never contain passwords or dates of birth. A bounded history lets a
reconnecting web client catch up on recent failures.
"""

from __future__ import annotations

import datetime
import queue
import threading
from collections import deque
from typing import Any

MAX_HISTORY = 200


def _now_iso() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


class CredentialEventHub:
    """Thread-safe publish/subscribe with a bounded recent-event buffer."""

    def __init__(self, max_history: int = MAX_HISTORY):
        self._lock = threading.RLock()
        self._subscribers: list[queue.Queue] = []
        self._history: deque[dict[str, Any]] = deque(maxlen=max_history)
        self._revision = 0

    def subscribe(self) -> queue.Queue:
        subscriber: queue.Queue = queue.Queue(maxsize=100)
        with self._lock:
            self._subscribers.append(subscriber)
        return subscriber

    def unsubscribe(self, subscriber: queue.Queue) -> None:
        with self._lock:
            try:
                self._subscribers.remove(subscriber)
            except ValueError:
                pass

    def publish(self, event: dict[str, Any]) -> dict[str, Any]:
        payload = dict(event or {})
        payload.setdefault("timestamp", _now_iso())
        with self._lock:
            self._revision += 1
            payload["revision"] = self._revision
            self._history.append(payload)
            subscribers = list(self._subscribers)
        for subscriber in subscribers:
            try:
                subscriber.put_nowait(payload)
            except queue.Full:
                # Slow listener: drop its oldest item rather than block workers.
                try:
                    subscriber.get_nowait()
                except queue.Empty:
                    pass
                try:
                    subscriber.put_nowait(payload)
                except queue.Full:
                    pass
        return payload

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._history)
        if limit and limit > 0:
            items = items[-limit:]
        return items

    def revision(self) -> int:
        with self._lock:
            return self._revision

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    def reset(self) -> None:
        """Clear history, revision and subscribers (used by tests)."""
        with self._lock:
            self._history.clear()
            self._revision = 0
            self._subscribers.clear()


HUB = CredentialEventHub()


def subscribe() -> queue.Queue:
    return HUB.subscribe()


def unsubscribe(subscriber: queue.Queue) -> None:
    HUB.unsubscribe(subscriber)


def publish(event: dict[str, Any]) -> dict[str, Any]:
    return HUB.publish(event)


def recent(limit: int = 50) -> list[dict[str, Any]]:
    return HUB.recent(limit)


def revision() -> int:
    return HUB.revision()


def reset() -> None:
    HUB.reset()
