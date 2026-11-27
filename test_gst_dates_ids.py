"""Focused tests for GST date mapping/normalisation and case-id handling."""
import os
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from automation.gst.notices import (
    _field_for_header,
    normalise_rows,
    merge_api_rows,
    merge_meta,
    notice_key,
)
from ui.gst_proceedings_model import _parse_date, _display_date, build_cases


def _row(**cells):
    headers = {
        "notice_type": "Notice/Order Type",
        "ref_id": "Reference No",
        "gstin": "GSTIN",
        "trade_name": "Trade Name",
        "section": "Section",
        "description": "Description",
        "issued_on": "Notice/Order Date",
        "due_date": "Due Date",
        "status": "Status",
    }
    mapped = {headers[key]: value for key, value in cells.items()}
    return {"cells": mapped, "actions": [], "table_index": 0, "row_index": 0}


def _write_meta(root, client_folder, notices):
    import json
    base = os.path.join(root, client_folder, "GST-Proceedings")
    os.makedirs(base, exist_ok=True)
    with open(os.path.join(base, "_meta.json"), "w", encoding="utf-8") as handle:
        json.dump({"schema": 1, "module": "gst",
                   "downloaded_at": "2026-02-02 10:00:00",
                   "notices": notices}, handle)


def test_due_date_headers_map_to_due():
    assert _field_for_header("Notice/Order Due Date") == "due_date"
    assert _field_for_header("Notice/Order Reply Due Date") == "due_date"
    assert _field_for_header("Reply Due Date") == "due_date"


def test_issue_date_headers_map_to_issued():
    assert _field_for_header("Notice Date") == "issued_on"
    assert _field_for_header("Order Date") == "issued_on"
    assert _field_for_header("Date of Issue") == "issued_on"


def test_parse_date_space_and_iso_forms():
    assert _parse_date("17 Nov 2025") == date(2025, 11, 17)
    assert _parse_date("17 Nov 2025 10:00") == date(2025, 11, 17)
    assert _parse_date("2025-11-17T10:00:00") == date(2025, 11, 17)


def test_display_date_normalises_to_dd_mon_yyyy():
    assert _display_date("17 Nov 2025") == "17-Nov-2025"
    assert _display_date("2025-11-17T10:00:00") == "17-Nov-2025"
    assert _display_date("garbage") == "garbage"


def test_due_header_does_not_populate_issued():
    rows = normalise_rows([{
        "cells": {
            "Notice/Order Type": "DRC-01",
            "Reference No": "AA1",
            "Notice/Order Due Date": "17 Nov 2025",
        },
        "actions": [],
    }])
    notice = rows[0]
    assert notice["due_date"] == "17 Nov 2025"
    assert notice["issued_on"] == ""


def test_overdue_with_space_separated_due():
    with tempfile.TemporaryDirectory() as tmp:
        _write_meta(tmp, "GSTLOGIN01-Sample Client", [
            {"index": 1, "notice_type": "DRC-01", "ref_id": "A",
             "issued_on": "01 Jan 2026", "due_date": "17 Jan 2026",
             "status": "Pending", "responded": False, "is_order": False,
             "files": ["notice-01/a.pdf"]},
        ])
        cases = build_cases(tmp, [], today=date(2026, 3, 1))
        assert cases[0].status == "Overdue"
        assert cases[0].issued == "01-Jan-2026"
        assert cases[0].due == "17-Jan-2026"


def test_merge_meta_keeps_real_case_id():
    notices = [{"noticeOrderId": "NOTICE1", "type": "Notice", "descr": "x",
                "dtOfIssue": "01/01/2026", "dueDate": "10/01/2026",
                "amount": "NA", "appDefId": None, "addtnlDocs": None}]
    cases = [{"refId": "CASE-REF-1", "taskDesc": "Appeal order uploaded",
              "caseTypeName": "First Appeal", "assignmentDt": "2026-02-01",
              "caseId": "123456", "caseFolderItemId": 456, "caseTpeCd": "APLAC"}]
    merged = merge_api_rows([], notices, cases)
    case_row = next(r for r in merged if r["ref_id"] == "CASE-REF-1")
    meta = merge_meta({}, [case_row], {}, "2026-02-02 10:00:00")
    entry = meta["notices"][0]
    assert entry["case_id"] == "123456"
    assert entry["case_id"] != "CASE-REF-1"
    assert entry["app_def_id"] == ""


def test_merge_meta_dom_only_has_empty_case_id():
    rows = normalise_rows([_row(notice_type="DRC-01", ref_id="CASE-REF-1",
                                issued_on="01-Jan-2026")])
    meta = merge_meta({}, rows, {notice_key(rows[0]): {"files": []}},
                      "2026-02-02 10:00:00")
    entry = meta["notices"][0]
    assert entry["case_id"] == ""
    assert entry["case_id"] != "CASE-REF-1"


def test_normalise_rows_emits_case_id_column():
    rows = normalise_rows([{
        "cells": {
            "Notice/Order Type": "Order",
            "Reference No": "REF-1",
            "Case ID": "999",
        },
        "actions": [],
    }])
    assert rows[0]["ref_id"] == "REF-1"
    assert rows[0]["case_id"] == "999"
