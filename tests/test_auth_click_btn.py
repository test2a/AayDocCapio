"""ITD login Continue-button click discipline (B-148).

The portal keeps hidden modal-dismiss buttons labelled "Continue" mounted
before the real login button. `_click_btn` must skip hidden/disabled matches
and click the visible one, waiting for it to render when needed.
"""

from __future__ import annotations

import asyncio

from automation.auth import _click_btn


class FakeButton:
    def __init__(self, page, visible=True, enabled=True):
        self.page = page
        self.visible = visible
        self.enabled = enabled
        self.clicks = 0

    async def is_visible(self):
        return self.visible

    async def is_enabled(self):
        return self.enabled

    async def click(self, timeout=None):
        self.clicks += 1
        self.page.clicked.append(self)


class FakeLocator:
    def __init__(self, buttons):
        self.buttons = buttons

    async def count(self):
        return len(self.buttons)

    def nth(self, i):
        return self.buttons[i]


class FakePage:
    def __init__(self, selector_buttons):
        self.selector_buttons = selector_buttons
        self.clicked = []

    def locator(self, selector):
        return FakeLocator(self.selector_buttons.get(selector, []))


def test_click_btn_skips_hidden_continue_and_clicks_visible():
    page = FakePage({})
    hidden = FakeButton(page, visible=False)
    visible = FakeButton(page)
    page.selector_buttons["xpath=//button[normalize-space(.)='Continue']"] = [hidden, visible]
    logs = []

    ok = asyncio.run(_click_btn(page, logs.append, timeout=500))

    assert ok is True
    assert hidden.clicks == 0
    assert visible.clicks == 1
    assert any("clicking:" in line for line in logs)


def test_click_btn_skips_disabled_match():
    page = FakePage({})
    disabled = FakeButton(page, enabled=False)
    visible = FakeButton(page)
    page.selector_buttons["xpath=//button[normalize-space(.)='Continue']"] = [disabled, visible]

    ok = asyncio.run(_click_btn(page, lambda _m: None, timeout=500))

    assert ok is True
    assert disabled.clicks == 0
    assert visible.clicks == 1


def test_click_btn_waits_for_late_rendered_button():
    page = FakePage({})
    late = FakeButton(page)
    buttons = []
    page.selector_buttons["xpath=//button[normalize-space(.)='Continue']"] = buttons
    original_locator = page.locator

    def locator(selector):
        loc = original_locator(selector)
        if selector == "xpath=//button[normalize-space(.)='Continue']":
            loc.buttons = buttons
            return loc
        return loc

    page.locator = locator

    async def run():
        async def add_later():
            await asyncio.sleep(0.2)
            buttons.append(late)

        task = asyncio.create_task(add_later())
        ok = await _click_btn(page, lambda _m: None, timeout=2000)
        await task
        return ok

    assert asyncio.run(run()) is True
    assert late.clicks == 1


def test_click_btn_reports_when_nothing_clickable():
    page = FakePage({})
    page.selector_buttons["xpath=//button[normalize-space(.)='Continue']"] = [
        FakeButton(page, visible=False)
    ]
    logs = []

    ok = asyncio.run(_click_btn(page, logs.append, timeout=200))

    assert ok is False
    assert any("no clickable" in line for line in logs)
