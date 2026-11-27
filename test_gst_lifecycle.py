"""GST e-Proceedings lifecycle, timeline and KPI tests (headless)."""
import json
import os
import sys
import tempfile
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.litigation.store import LitigationStore
from ui.gst_proceedings_model import (
    GstCase,
    build_cases,
    case_state_from_overrides,
    case_timeline,
    kpis,
)
from vault import VaultManager

PAN = "AABCP1234F"
GST_USER = "GSTLOGIN01"
CLIENT_FOLDER = f"{GST_USER}-Sample Client"


def _write_meta(root, notices, downloaded_at="2026-02-02 10:00:00"):
    base = os.path.join(root, CLIENT_FOLDER, "GST-Proceedings")
    os.makedirs(base, exist_ok=True)
    with open(os.path.join(base, "_meta.json"), "w", encoding="utf-8") as handle:
        json.dump({"schema": 1, "module": "gst",
                   "downloaded_at": downloaded_at,
                   "notices": notices}, handle)
    return base


def _notice(**overrides):
    entry = {
        "index": 1,
        "notice_type": "DRC-01",
        "ref_id": "A",
        "section": "61",
        "issued_on": "01-Jan-2026",
        "due_date": "01-Feb-2026",
        "status": "Pending",
        "responded": False,
        "is_order": False,
        "files": ["notice-01/a.pdf"],
        "reply_files": [],
        "order_files": [],
    }
    entry.update(overrides)
    return entry


def _case(**overrides):
    data = {
        "id": "GSTLOGIN01:01",
        "client_key": GST_USER,
        "client_name": "Sample Client",
        "gstin": "",
        "trade_name": "",
        "notice_type": "DRC-01",
        "ref_id": "A",
        "description": "",
        "section": "",
        "issued": "",
        "due": "",
        "raw_status": "",
        "status": "Open",
        "responded": False,
        "is_order": False,
    }
    data.update(overrides)
    return GstCase(**data)


def test_build_cases_applies_closed_case_state():
    with tempfile.TemporaryDirectory() as tmp:
        _write_meta(tmp, [_notice()])

        overridden = build_cases(
            tmp, [], today=date(2026, 3, 1),
            case_state={"GSTLOGIN01:01": True})
        assert len(overridden) == 1
        assert overridden[0].case_open is False
        assert overridden[0].status == "Closed"

        mapping = build_cases(
            tmp, [], today=date(2026, 3, 1),
            case_state={"GSTLOGIN01:01": {"closed": True}})
        assert mapping[0].case_open is False
        assert mapping[0].status == "Closed"

        untouched = build_cases(
            tmp, [], today=date(2026, 3, 1),
            case_state={"GSTLOGIN01:01": False})
        assert untouched[0].case_open is True
        assert untouched[0].status == "Overdue"


def test_case_timeline_open_replied_and_order():
    open_case = _case(issued="01-Jan-2026", due="15-Jan-2026")
    assert [(e.title, e.kind, e.date) for e in case_timeline(open_case)] == [
        ("Notice issued", "notice", date(2026, 1, 1)),
        ("Reply due", "due", date(2026, 1, 15)),
    ]

    replied = _case(issued="01-Jan-2026", due="15-Jan-2026",
                    responded=True, status="Replied",
                    downloaded_at="2026-02-02 10:00:00")
    assert [(e.title, e.kind, e.date) for e in case_timeline(replied)] == [
        ("Notice issued", "notice", date(2026, 1, 1)),
        ("Reply due", "due", date(2026, 1, 15)),
        ("Reply filed", "reply", date(2026, 2, 2)),
    ]

    order = _case(issued="01-Jan-2026", due="15-Jan-2026", is_order=True,
                  status="Closed", downloaded_at="2026-03-03 09:00:00")
    assert [(e.title, e.kind, e.date) for e in case_timeline(order)] == [
        ("Notice issued", "notice", date(2026, 1, 1)),
        ("Reply due", "due", date(2026, 1, 15)),
        ("Order passed", "order", date(2026, 3, 3)),
    ]


def test_case_timeline_undated_events_sort_last_stably():
    case = _case(issued="not-a-date", due="15-Jan-2026",
                 responded=True, downloaded_at="")
    events = case_timeline(case)
    assert [e.kind for e in events] == ["due", "notice", "reply"]
    assert events[0].date == date(2026, 1, 15)
    assert events[1].date is None and events[2].date is None


def test_kpis_lifecycle_keys_with_fixed_today():
    today = date(2026, 3, 1)
    cases = [
        _case(id="GSTLOGIN01:01", status="Open", due="05-Mar-2026",
              amount="1,000"),
        _case(id="GSTLOGIN01:02", status="Overdue", due="01-Feb-2026",
              amount="500"),
        _case(id="GSTLOGIN01:03", status="Replied", due="01-Apr-2026",
              responded=True, amount="250.50"),
        _case(id="GSTLOGIN01:04", status="Closed", case_open=False,
              amount="NA"),
    ]
    counts = kpis(cases, today=today)
    assert counts["total"] == 4
    assert counts["closed"] == 1
    assert counts["overdue"] == 1
    assert counts["due_soon"] == 1
    assert counts["demand"] == 1750.5


def test_case_state_from_overrides_filters_prefix():
    overrides = {
        "gst:GSTLOGIN01:01": True,
        "gst:GSTLOGIN01:02": False,
        "it:AABCP1234F:01:AY_2024_25": True,
        "gst:": True,
    }
    assert case_state_from_overrides(overrides) == {
        "GSTLOGIN01:01": True,
        "GSTLOGIN01:02": False,
    }
    assert case_state_from_overrides(
        {"x:1": {"closed": True}}, prefix="x:") == {"1": True}
    assert case_state_from_overrides(None) == {}


def test_workspace_refresh_smoke_offscreen():
    from PyQt6.QtWidgets import QApplication
    from ui.gst_proceedings import GstProceedingsWorkspace

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        vault = VaultManager(vault_path=os.path.join(tmp, "v.json"))
        root = os.path.join(tmp, "downloads")
        _write_meta(root, [_notice()])
        vault.update_setting("download_root_dir", root)
        LitigationStore(vault).set_case_closed("gst:GSTLOGIN01:01", True)

        workspace = GstProceedingsWorkspace(
            vault,
            lambda: [{"pan": PAN, "gst_username": GST_USER,
                      "name": "Sample Client"}],
        )
        workspace.refresh()
        assert [case.id for case in workspace._cases] == ["GSTLOGIN01:01"]
        assert workspace._cases[0].status == "Closed"
        assert workspace._cases[0].case_open is False

        workspace.goto_case("GSTLOGIN01:01")
        assert workspace._selected_case() is not None
        workspace._toggle_case_closed()
        assert workspace._case_by_id["GSTLOGIN01:01"].case_open is True
        workspace.deleteLater()
        app.processEvents()


if __name__ == "__main__":
    tests = [value for key, value in sorted(globals().items())
             if key.startswith("test_")]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"PASS {test.__name__}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {test.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
