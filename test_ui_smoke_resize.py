"""UI smoke + resizing guards.

These do not need a live portal or a real vault. They catch the classes of
regressions found during the fork audit: a view module that no longer imports,
the Settings hub losing its scroll wrapper, and progress/long tables failing to
resize.
"""
import inspect
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

_QAPP = None


def _qapp():
    global _QAPP
    _QAPP = QApplication.instance() or QApplication([])
    return _QAPP


def test_cestat_view_imports():
    from ui.litigation.cestat_view import CESTATCasesView

    assert CESTATCasesView is not None


def test_eproceedings_workspace_imports():
    import ui.eproceedings as eproc

    assert hasattr(eproc, "EProceedingsWorkspace")


def test_settings_page_is_wrapped_in_a_scroll_area():
    import app

    source = inspect.getsource(app.AayDocCapioApp._mk_settings_page)
    assert "QScrollArea" in source
    assert "setWidgetResizable" in source


def test_batch_progress_resizes_with_a_long_table():
    _qapp()
    from ui.dialogs import BatchProgressDialog

    clients = [
        {"name": f"Sample Client {i:02d}", "pan": f"AABCP{i:04d}F"}
        for i in range(25)
    ]
    dialog = BatchProgressDialog(
        clients,
        {"26as"},
        year_specs=[{"ay_label": "2026-27"}],
        ay="Resize Test",
    )
    try:
        assert dialog._total == len(clients)
        for width, height in ((800, 600), (1100, 720), (1400, 900)):
            dialog.resize(width, height)
            _qapp().processEvents()
            assert dialog.width() > 0 and dialog.height() > 0
    finally:
        dialog.close()
