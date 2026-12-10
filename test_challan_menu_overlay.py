"""B-141 — an open row menu must never block the next click on Payment History.

Live failure (2026-12-10): a row's ⋮ menu was left open with its transparent
CDK backdrop, the next menu click and then the next-page click each waited out
a 30 s "intercepts pointer events" timeout, and the scan stopped after one
page — so later challans were never downloaded.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from automation.downloader_challans import _dismiss_open_menu


class _FakeKeyboard:
    def __init__(self, page):
        self._page = page

    async def press(self, key):
        self._page.presses.append(key)
        if self._page.escape_closes:
            self._page.backdrops = 0


class _FakeBackdrops:
    def __init__(self, page):
        self._page = page

    async def count(self):
        return self._page.backdrops

    @property
    def first(self):
        return _FakeBackdrop(self._page)


class _FakeBackdrop:
    def __init__(self, page):
        self._page = page

    async def click(self, force=False, timeout=None, position=None):
        self._page.backdrop_clicks += 1
        # A forced click on the backdrop is what dismisses it.
        self._page.backdrops = 0


class _FakePage:
    def __init__(self, backdrops=1, escape_closes=False):
        self.backdrops = backdrops
        self.escape_closes = escape_closes
        self.presses = []
        self.backdrop_clicks = 0
        self.keyboard = _FakeKeyboard(self)

    async def wait_for_timeout(self, ms):
        pass

    def locator(self, selector):
        assert selector == ".cdk-overlay-backdrop"
        return _FakeBackdrops(self)


def test_escape_closing_the_menu_needs_no_extra_click():
    page = _FakePage(backdrops=1, escape_closes=True)
    assert asyncio.run(_dismiss_open_menu(page)) is True
    assert page.presses == ["Escape"]
    assert page.backdrop_clicks == 0


def test_backdrop_left_behind_is_cleared_even_if_escape_fails():
    page = _FakePage(backdrops=1, escape_closes=False)
    assert asyncio.run(_dismiss_open_menu(page)) is True
    assert page.backdrop_clicks >= 1
    assert page.backdrops == 0


def test_nothing_open_is_a_no_op():
    page = _FakePage(backdrops=0)
    assert asyncio.run(_dismiss_open_menu(page)) is True
    assert page.backdrop_clicks == 0


def test_never_raises_when_the_page_is_gone():
    class _Dead:
        class keyboard:
            @staticmethod
            async def press(key):
                raise RuntimeError("target closed")

        @staticmethod
        def locator(selector):
            raise RuntimeError("target closed")

        @staticmethod
        async def wait_for_timeout(ms):
            raise RuntimeError("target closed")

    assert asyncio.run(_dismiss_open_menu(_Dead())) is False


def test_download_flow_clears_the_menu_before_paging():
    """The next-page click (and each row) must go through the cleanup first."""
    import inspect
    from automation import downloader_challans as mod
    src = inspect.getsource(mod._download_challans_for_year)
    body = src.split("next_page_btn = ")  # after the scan setup
    assert len(body) == 2
    tail = body[1]
    assert tail.count("_dismiss_open_menu(") >= 3
    next_click = tail.index("await next_page_btn.click()")
    assert tail.rindex("_dismiss_open_menu(", 0, next_click) > tail.rindex(
        "if await _pager_next_enabled(next_page_btn, step):", 0, next_click)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("PASS")
