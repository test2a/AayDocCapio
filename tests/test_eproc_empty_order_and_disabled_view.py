"""e-Proceedings: empty Closure Order popup and disabled View button (B-149).

Some Issue Letter cards expose a 'Download Closure Order' button whose popup
opens with no document rows, and their 'View Notices/Orders (0)' button is
disabled. The sync must not treat these as warnings or spend minutes retrying
a disabled click.
"""

from __future__ import annotations

import asyncio

from automation.downloader_e_proceedings import (
    _view_notices_state,
    _wait_visible_download_button,
)


class FakeButton:
    def __init__(self, text="", disabled=False):
        self.text = text
        self.disabled = disabled

    @property
    def first(self):
        return self

    def nth(self, _i):
        return self

    async def count(self):
        return 1

    async def inner_text(self):
        return self.text

    async def is_disabled(self):
        return self.disabled

    async def is_visible(self, timeout=None):
        return True


class FakePage:
    def __init__(self, button, empty_modal=False):
        self.button = button
        self.empty_modal = empty_modal
        self.evaluate_calls = 0

    def locator(self, selector):
        return self.button

    async def evaluate(self, script, arg=None):
        self.evaluate_calls += 1
        if "querySelectorAll(roots" in script:
            return False
        if "downloadClosurePopup" in script and "marginTopModel" in script:
            return self.empty_modal
        return None


def test_disabled_view_notices_button_is_reported_empty():
    page = FakePage(FakeButton("View Notices/Orders (0)", disabled=True))
    state, text = asyncio.run(_view_notices_state(page, 0))
    assert state == "empty"
    assert "(0)" in text


def test_zero_view_notices_button_is_reported_empty():
    page = FakePage(FakeButton("View Notices/Orders (0)", disabled=False))
    state, _text = asyncio.run(_view_notices_state(page, 0))
    assert state == "empty"


def test_ready_view_notices_button_is_reported_ready():
    page = FakePage(FakeButton("View Notices/Orders (1)", disabled=False))
    state, _text = asyncio.run(_view_notices_state(page, 0))
    assert state == "ready"


def test_empty_closure_order_popup_stops_waiting_early():
    page = FakePage(FakeButton(), empty_modal=True)
    btn = asyncio.run(_wait_visible_download_button(page, timeout=12))
    assert btn is None
    # Two empty polls then stop — not the full 12-second timeout.
    assert page.evaluate_calls <= 6
