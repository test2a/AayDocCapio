"""F-139 — Download Notices Now on the Litigation dashboard.

Checks that the dashboard button asks the page, the page emits its signal,
and the host window starts the scheduled job (or explains why it cannot).
"""

import os
import sys
import tempfile
import types

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


class _Handlers:
    """Dashboard callback bundle; records the fetch request."""

    def __init__(self):
        self.matter_options = lambda: []
        self.fetch_requests = 0

    def run_auto_fetch(self):
        self.fetch_requests += 1

    def __getattr__(self, name):
        def _noop(*_args, **_kwargs):
            return None
        return _noop


def test_dashboard_button_asks_for_the_download(app):
    from ui.litigation.dashboard import LitigationDashboard

    handlers = _Handlers()
    dash = LitigationDashboard(handlers)
    assert dash._fetch_btn.text() == "Download Notices Now"

    dash._fetch_btn.click()
    assert handlers.fetch_requests == 1


def test_dashboard_button_tooltip_carries_next_run(app):
    from ui.litigation.dashboard import LitigationDashboard

    dash = LitigationDashboard(_Handlers())
    dash.set_fetch_status("Next scheduled run: 08 Dec 2026, 21:00.")
    tip = dash._fetch_btn.toolTip()
    assert "Runs the scheduled notice download now" in tip
    assert "08 Dec 2026, 21:00" in tip


def test_page_emits_auto_fetch_request(app):
    from vault import VaultManager
    from ui.litigation.page import LitigationPage

    tmp = tempfile.TemporaryDirectory()
    try:
        vault = VaultManager(vault_path=os.path.join(tmp.name, "v.json"))
        page = LitigationPage(vault, lambda: [])
        seen = []
        page.autoFetchRequested.connect(lambda: seen.append(True))

        page._dashboard._fetch_btn.click()
        assert seen == [True]
    finally:
        tmp.cleanup()


def test_page_shows_next_run_hint(app):
    from vault import VaultManager
    from ui.litigation.page import LitigationPage

    tmp = tempfile.TemporaryDirectory()
    try:
        vault = VaultManager(vault_path=os.path.join(tmp.name, "v.json"))
        cfg = vault.get_eproc_autofetch_config()
        cfg["enabled"] = True
        cfg["next_run_at"] = "2026-12-08T21:00:00"
        vault.save_eproc_autofetch_config(cfg)

        page = LitigationPage(vault, lambda: [])
        tip = page._dashboard._fetch_btn.toolTip()
        assert "Next scheduled run: 08 Dec 2026, 21:00." in tip
    finally:
        tmp.cleanup()


def _fake_window(**overrides):
    window = types.SimpleNamespace(
        _eproc_auto_running=False,
        is_running=False,
        _challan_running=False,
        _tds_challan_running=False,
        _retstatus_running=False,
        started=[],
        messages=[],
        log_messages=[],
        page_status=[],
    )
    window.vault = types.SimpleNamespace(
        get_eproc_autofetch_config=lambda: {"enabled": True})
    window._eproc_auto_start = lambda cfg: (window.started.append(cfg), True)[1]
    window.log = lambda text: window.log_messages.append(text)
    window._litigation_page = types.SimpleNamespace(
        set_fetch_status=lambda text="": window.page_status.append(text))
    for key, value in overrides.items():
        setattr(window, key, value)
    return window


def test_start_method_runs_the_saved_job(app, monkeypatch):
    import app as appmod

    monkeypatch.setattr(appmod.QMessageBox, "information",
                        lambda *a, **k: None)
    window = _fake_window()
    appmod.AayDocCapioApp._start_auto_fetch_from_ui(window)

    assert window.started == [{"enabled": True}]
    assert any("Litigation dashboard" in line for line in window.log_messages)
    assert window.page_status == ["A notice download is running…"]


def test_start_method_explains_an_active_run(app, monkeypatch):
    import app as appmod

    messages = []
    monkeypatch.setattr(appmod.QMessageBox, "information",
                        lambda *args, **kwargs: messages.append(args[2]))
    window = _fake_window(_eproc_auto_running=True)
    appmod.AayDocCapioApp._start_auto_fetch_from_ui(window)

    assert window.started == []
    assert messages and "already running" in messages[0]


def test_start_method_explains_another_portal_job(app, monkeypatch):
    import app as appmod

    messages = []
    monkeypatch.setattr(appmod.QMessageBox, "information",
                        lambda *args, **kwargs: messages.append(args[2]))
    window = _fake_window(is_running=True)
    appmod.AayDocCapioApp._start_auto_fetch_from_ui(window)

    assert window.started == []
    assert messages and "Another portal job" in messages[0]


def test_start_method_explains_nothing_in_scope(app, monkeypatch):
    import app as appmod

    titles = []
    monkeypatch.setattr(appmod.QMessageBox, "information",
                        lambda *args, **kwargs: titles.append(args[1]))
    window = _fake_window()
    window._eproc_auto_start = lambda cfg: False
    appmod.AayDocCapioApp._start_auto_fetch_from_ui(window)

    assert window.started == []
    assert titles == ["Nothing to download"]
