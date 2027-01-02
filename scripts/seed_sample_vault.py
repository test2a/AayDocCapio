#!/usr/bin/env python3
# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Seed a vault and download folder with synthetic sample data.

Everything written here is placeholder data for demos and manual testing. The
script is idempotent: re-running replaces its own sample files and records
but leaves any unrelated clients, matters, drafts, tribunal rows or files
alone.

Usage:
    python scripts/seed_sample_vault.py
    python scripts/seed_sample_vault.py --vault tax_vault.json \\
        --download-root Downloads-demo --app-dir .
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import config  # noqa: E402
from core.gst_returns import store as gst_store  # noqa: E402
from core.gst_returns.model import (  # noqa: E402
    LedgerWindow,
    Provenance,
    ReturnRecord,
    report_uid,
)
from core.litigation.store import LitigationStore  # noqa: E402
from vault import VaultManager  # noqa: E402

TODAY = date.today()
SAMPLE_PASSWORD = "testpass"
SAMPLE_DOB = "01-01-1990"
SEED_MARKER = "[seed-sample]"

# Pan/Tan/GSTIN values below are placeholders from the repository allowlist.
CLIENTS: list[dict[str, Any]] = [
    {
        "name": "Sample Enterprises",
        "pan": "AABCP1234F",
        "dob": SAMPLE_DOB,
        "password": SAMPLE_PASSWORD,
        "email": "accounts@example.test",
        "cc": "partner@example.test",
        "group": "Companies",
        "gst_username": "GSTLOGIN01",
        "gst_password": SAMPLE_PASSWORD,
        "gstin": "27AABCP1234F1Z5",
        "enable_income_tax": True,
        "enable_gst": True,
        "enable_tds": False,
    },
    {
        "name": "Sample Industries",
        "pan": "AAACP3456F",
        "dob": SAMPLE_DOB,
        "password": SAMPLE_PASSWORD,
        "email": "finance@example.test",
        "group": "Companies",
        "gst_username": "GSTLOGIN02",
        "gst_password": SAMPLE_PASSWORD,
        "gstin": "27AAACP3456F1Z9",
        "enable_income_tax": True,
        "enable_gst": True,
        "enable_tds": False,
    },
    {
        "name": "Sample Traders",
        "pan": "AABCP1235G",
        "dob": SAMPLE_DOB,
        "password": SAMPLE_PASSWORD,
        "email": "tax@example.test",
        "group": "Priority",
        "enable_income_tax": True,
        "enable_gst": False,
        "enable_tds": False,
    },
    {
        "name": "Sample Individual",
        "pan": "AABCP1236H",
        "dob": SAMPLE_DOB,
        "password": SAMPLE_PASSWORD,
        "email": "individual@example.test",
        "group": "Individuals",
        "enable_income_tax": True,
        "enable_gst": False,
        "enable_tds": False,
    },
    {
        "name": "Sample Services",
        "pan": "AABCP1237J",
        "dob": SAMPLE_DOB,
        "password": SAMPLE_PASSWORD,
        "email": "billing@example.test",
        "group": "Companies",
        "gst_username": "GSTLOGIN03",
        "gst_password": SAMPLE_PASSWORD,
        "gstin": "27AABCP1237J1Z2",
        "enable_income_tax": True,
        "enable_gst": True,
        "enable_tds": False,
    },
    {
        "name": "Sample Exports",
        "pan": "AABCP9876F",
        "dob": "",
        "password": "",
        "email": "exports@example.test",
        "group": "Companies",
        "gst_username": "GSTLOGIN04",
        "gst_password": SAMPLE_PASSWORD,
        "gstin": "24AABCP9876F1Z4",
        "enable_income_tax": False,
        "enable_gst": True,
        "enable_tds": False,
    },
    {
        "name": "Sample Deductors",
        "pan": "ABCD12345E",
        "dob": "",
        "password": "",
        "email": "payroll@example.test",
        "group": "Deductors",
        "tds_username": "ABCD12345E",
        "tds_password": SAMPLE_PASSWORD,
        "enable_income_tax": False,
        "enable_gst": False,
        "enable_tds": True,
    },
    {
        "name": "Sample Trust",
        "pan": "AAACT5678G",
        "dob": SAMPLE_DOB,
        "password": SAMPLE_PASSWORD,
        "email": "trust@example.test",
        "group": "Trusts",
        "enable_income_tax": True,
        "enable_gst": False,
        "enable_tds": False,
    },
]

AY_2025 = "AY 2025-26 (FY 2024-25)"
AY_2024 = "AY 2024-25 (FY 2023-24)"
AY_2023 = "AY 2023-24 (FY 2022-23)"
AY_2026 = "AY 2026-27 (FY 2025-26)"
TY_2026 = "TY 2026-27 (FY 2026-27)"


def fmt_date(value: date) -> str:
    return value.strftime("%d-%b-%Y")


def days_from_today(days: int) -> str:
    return fmt_date(TODAY + timedelta(days=days))


def _write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _pdf_bytes(label: str) -> bytes:
    text = (
        "%PDF-1.4\n"
        "% Synthetic sample document - not legal or official content\n"
        f"% {label}\n"
        "1 0 obj << /Type /Catalog >> endobj\n"
        "trailer << /Root 1 0 R >>\n"
        "%%EOF\n"
    )
    return text.encode("utf-8")


def _write_pdf(path: Path, label: str) -> None:
    _write_bytes(path, _pdf_bytes(label))


def _write_xlsx(path: Path, sheet: str, rows: list[list[Any]]) -> None:
    try:
        from openpyxl import Workbook

        book = Workbook()
        ws = book.active
        ws.title = sheet[:31]
        for row in rows:
            ws.append(list(row))
        path.parent.mkdir(parents=True, exist_ok=True)
        book.save(str(path))
    except Exception:
        # Placeholder content is enough if openpyxl is unavailable.
        lines = ["\t".join(str(cell) for cell in row) for row in rows]
        _write_bytes(path, ("\n".join(lines) + "\n").encode("utf-8"))


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def ensure_clients(vault: VaultManager) -> dict[str, dict[str, Any]]:
    for spec in CLIENTS:
        fields = {k: v for k, v in spec.items() if k != "gstin"}
        existing = next(
            (
                client
                for client in vault.get_all_assessees()
                if str(client.get("pan") or "").upper() == spec["pan"]
            ),
            None,
        )
        if existing is not None:
            # Keep the user's saved client record; only make sure the sample
            # group exists.
            continue
        vault.add_update_assessee(**fields)
    for group in ("Companies", "Individuals", "Priority", "Deductors", "Trusts"):
        vault.add_group(group)
    out: dict[str, dict[str, Any]] = {}
    for client in vault.get_all_assessees():
        key = str(client.get("pan") or "").upper()
        if key:
            out[key] = client
    return out


def seed_settings(vault: VaultManager, download_root: Path) -> None:
    vault.update_setting("download_root_dir", str(download_root))
    vault.update_setting("web_plugins", ["sample_notice"])
    vault.save_email_settings(
        {
            "smtp_host": "smtp.example.test",
            "smtp_port": 587,
            "smtp_user": "sender@example.test",
            "smtp_from": "sender@example.test",
            "smtp_encryption": "STARTTLS",
            "smtp_password": SAMPLE_PASSWORD,
            "firm_name": "Sample Tax Practice",
            "bcc_addresses": "filing@example.test",
        }
    )
    templates = vault.get_email_templates()
    names = {str(t.get("name") or "") for t in templates}
    if "Sample GST documents" not in names:
        templates.append(
            {
                "name": "Sample GST documents",
                "subject": "Your GST documents for {ay} | {client_name}",
                "body": (
                    "<p>Dear {client_name},</p>"
                    "<p>Please find attached your GST documents for "
                    "<b>{ay}</b>.</p><p>{documents}</p>"
                    "<p>Regards,<br><b>{firm_name}</b></p>"
                ),
                "docs": {
                    "26as_pdf": False,
                    "26as_xlsx": False,
                    "168_pdf": False,
                    "168_xlsx": False,
                    "ais_pdf": True,
                    "ais_xlsx": True,
                    "tis_pdf": True,
                    "itr_form": False,
                    "itr_receipt": False,
                    "itr_v": False,
                    "intimation": False,
                },
            }
        )
        vault.save_email_templates(templates)
    if not vault.get_active_template_name():
        vault.update_setting("active_template", "Legacy Template")
    for pan in ("AABCP1234F", "AAACP3456F", "AAACT5678G"):
        vault.set_audit_applicable(pan, AY_2025, True)
    vault.set_audit_applicable("AABCP1234F", AY_2024, True)


def seed_return_status(vault: VaultManager) -> None:
    rows = [
        ("AABCP1234F", AY_2025, "Processed", "03-Aug-2026", "10-Jul-2026",
         "AN12345678901235", True, "139(1)", False, "", False, True, "paid"),
        ("AABCP1234F", AY_2024, "Processed", "05-Sep-2025", "15-Jul-2025",
         "AN12345678901236", True, "139(1)", False, "", False, True, "paid"),
        ("AABCP1235G", AY_2025, "Filed - e-Verification pending", "20-Jul-2026",
         "20-Jul-2026", "AN12345678901237", True, "139(1)", False, "", False,
         False, ""),
        ("AABCP1236H", AY_2025, "Not Filed", "", "", "", False, "", False, "",
         False, False, ""),
        ("AAACT5678G", AY_2025, "Processed with demand", "12-Aug-2026",
         "18-Jul-2026", "AN12345678901238", True, "139(1)", False, "", False,
         True, ""),
        ("AAACP3456F", AY_2025, "Revised", "22-Oct-2026", "28-Jul-2026",
         "AN12345678901239", True, "139(5)", True, "139(5)", False, True,
         "pending"),
        ("AAACP3456F", AY_2024, "Processed", "02-Sep-2025", "12-Jul-2025",
         "AN12345678901240", True, "139(1)", False, "", False, True, "paid"),
    ]
    for (pan, year, status, status_date, filing_date, ack_no, filed,
         section, revised, revised_section, rectified, processed,
         refund_status) in rows:
        vault.record_return_status(
            pan,
            year,
            status=status,
            status_date=status_date,
            filing_date=filing_date,
            ack_no=ack_no,
            filed=filed,
            section=section,
            revised=revised,
            revised_section=revised_section,
            rectified=rectified,
            e_verified=filed and "pending" not in status.lower(),
            processed=processed,
            refund_status=refund_status,
            everify_pending="verification pending" in status.lower(),
        )


def seed_download_history(vault: VaultManager) -> None:
    ok = "\u2705 Downloaded"
    partial = "\u26a0 Partially completed \u2014 1 document pending"
    failed = "\u274c Failed \u2014 password needs update"
    queued = "\U0001f550 Requested"

    per_client: dict[str, list[tuple[str, str, str]]] = {
        "AABCP1234F": [
            (AY_2025, "26as", ok),
            (AY_2025, "ais_tis", ok),
            (AY_2025, "filed_returns", ok),
            (AY_2025, "filed_forms", ok),
            (AY_2025, "challans", ok),
            (AY_2025, "e_proceedings", ok),
            (AY_2025, "gst_proceedings", partial),
            (AY_2024, "26as", ok),
            (AY_2024, "filed_returns", ok),
            (TY_2026, "26as", queued),
        ],
        "AAACP3456F": [
            (AY_2025, "26as", ok),
            (AY_2025, "filed_returns", ok),
            (AY_2025, "e_proceedings", ok),
            (AY_2025, "gst_proceedings", ok),
        ],
        "AABCP1235G": [
            (AY_2025, "26as", ok),
            (AY_2025, "ais_tis", ok),
            (AY_2025, "e_proceedings", ok),
        ],
        "AABCP1236H": [
            (AY_2025, "26as", failed),
            (AY_2025, "e_proceedings", ok),
        ],
        "AABCP1237J": [
            (AY_2025, "26as", ok),
            (AY_2025, "filed_returns", partial),
            (AY_2025, "gst_proceedings", ok),
        ],
        "AABCP9876F": [
            (AY_2025, "gst_proceedings", ok),
            (AY_2025, "challans", ok),
        ],
        "ABCD12345E": [
            (TY_2026, "tds_challans", ok),
            (AY_2025, "tds_challans", ok),
        ],
        "AAACT5678G": [
            (AY_2025, "26as", ok),
            (AY_2025, "filed_returns", ok),
            (AY_2025, "e_proceedings", ok),
        ],
    }
    for pan, entries in per_client.items():
        for year, doc_type, status in entries:
            vault.record_download(pan, year, doc_type, status, "")


def client_folder(root: Path, client: dict[str, Any]) -> Path:
    ident = str(client.get("pan") or "").strip().upper()
    name = "".join(
        ch for ch in str(client.get("name") or "") if ch.isalnum() or ch in " _-"
    )
    return root / f"{ident}-{name}"


def write_it_documents(
    root: Path, client: dict[str, Any], year_label: str, *, full: bool = True
) -> None:
    pan = str(client["pan"])
    year_suffix = year_label.split()[1].replace("-", "-")
    year_folder = year_label.split()[0] + "_" + year_suffix.replace("-", "_")
    ay_dir = client_folder(root, client) / year_folder
    name = str(client.get("name") or "")

    if not full:
        return

    label_base = f"{name} - {year_label}"
    _write_pdf(ay_dir / "26AS" / f"{pan}-26AS-{year_suffix}.pdf",
               f"Form 26AS for {label_base}")
    _write_xlsx(
        ay_dir / "26AS" / f"{pan}-26AS-{year_suffix}.xlsx",
        "26AS",
        [["Section", "Deductor", "TDS", "TCS"],
         ["192", "Sample Employer", 12000, 0],
         ["194J", "Sample Customer", 8500, 0]],
    )
    _write_pdf(ay_dir / "AIS-TIS" / f"{pan}-AIS-{year_suffix}.pdf",
               f"AIS for {label_base}")
    _write_xlsx(
        ay_dir / "AIS-TIS" / f"{pan}-AIS-{year_suffix}.xlsx",
        "AIS",
        [["Category", "Amount"], ["Salary", 900000], ["Interest", 42000]],
    )
    _write_pdf(ay_dir / "AIS-TIS" / f"{pan}-TIS-{year_suffix}.pdf",
               f"TIS for {label_base}")

    itr_dir = ay_dir / "ITR Returns" / "Original-10072026"
    _write_pdf(itr_dir / f"{pan}-ITR-3-Form.pdf", f"ITR Form {label_base}")
    _write_pdf(itr_dir / f"{pan}-ITR-3-Receipt.pdf", f"ITR Receipt {label_base}")
    _write_pdf(itr_dir / f"{pan}-ITR-3-ITR-V.pdf", f"ITR-V {label_base}")
    _write_pdf(
        itr_dir / f"{pan}-ITR-3-Acknowledgement.pdf",
        f"ITR Acknowledgement {label_base}",
    )
    _write_json(
        itr_dir / f"{pan}-ITR-3-{year_suffix}.json",
        {
            "synthetic": True,
            "pan": pan,
            "assessment_year": year_suffix,
            "return_type": "ITR-3",
        },
    )
    _write_xlsx(
        ay_dir / "ITR Returns" / f"{pan}-ITR-Status-{year_suffix}.xlsx",
        "Status",
        [["PAN", "Year", "Status"], [pan, year_label, "Processed"]],
    )
    intimation_dir = ay_dir / "Intimation Orders" / "Original-10072026"
    _write_pdf(
        intimation_dir / f"{pan}-Intimation-{year_suffix}.pdf",
        f"Intimation for {label_base}",
    )
    _write_pdf(
        ay_dir / "Tax Challans (Paid)"
        / f"{pan}-Challan-{year_suffix.replace('-', '_')}-CIN123-Advance_Tax.pdf",
        f"Advance tax challan {label_base}",
    )
    _write_pdf(
        ay_dir / "Tax Challans (Paid)"
        / f"{pan}-Challan-{year_suffix.replace('-', '_')}-CIN124-Self_Assessment_Tax.pdf",
        f"Self assessment challan {label_base}",
    )
    _write_pdf(
        ay_dir / "Tax Challans (Payable)"
        / f"{pan}-Challan-AY_{year_suffix.replace('-', '_')}-Advance_Tax-123456.pdf",
        f"Payable advance tax challan {label_base}",
    )


def write_form168(root: Path, client: dict[str, Any], year_suffix: str) -> None:
    pan = str(client["pan"])
    ay_dir = client_folder(root, client) / f"TY_{year_suffix.replace('-', '_')}"
    _write_pdf(ay_dir / "168" / f"{pan}-168-{year_suffix}.pdf",
               f"Form 168 for {client['name']}")
    _write_xlsx(
        ay_dir / "168" / f"{pan}-168-{year_suffix}-ITD.xlsx",
        "168",
        [["Section", "Amount"], ["Salary", 950000]],
    )


def write_tds_documents(root: Path, client: dict[str, Any]) -> None:
    tan = str(client["pan"])
    ay_dir = client_folder(root, client) / "TY_2026_27"
    _write_pdf(
        ay_dir / "Tax Challans (Paid)"
        / f"{tan}-Challan-2026_27-CIN456-TDS_TCS_Payable_by_Taxpayer_200.pdf",
        "TDS challan section 200",
    )
    _write_pdf(
        ay_dir / "Tax Challans (Paid)"
        / f"{tan}-Challan-2026_27-CIN457-TDS_TCS_Payable_by_Taxpayer_194.pdf",
        "TDS challan section 194",
    )
    other_dir = client_folder(root, client) / "AY_2025_26"
    _write_pdf(
        other_dir / "Tax Challans (Paid)"
        / f"{tan}-Challan-2025_26-CIN458-TDS_TCS_Payable_by_Taxpayer_200.pdf",
        "TDS challan AY folder sample",
    )


def _eproc_dir(
    root: Path,
    client: dict[str, Any],
    year_folder: str,
    proc_folder: str,
) -> Path:
    return (
        client_folder(root, client)
        / year_folder
        / "e-Proceedings"
        / proc_folder
    )


def _write_eproc_meta(base: Path, meta: dict[str, Any]) -> None:
    _write_json(base / "_meta.json", meta)


def seed_eproc(root: Path, clients: dict[str, dict[str, Any]]) -> None:
    enterprise = clients["AABCP1234F"]
    industries = clients["AAACP3456F"]
    traders = clients["AABCP1235G"]
    individual = clients["AABCP1236H"]
    trust = clients["AAACT5678G"]

    def d(days: int) -> str:
        return days_from_today(days)

    def ddmmyyyy(days: int) -> str:
        return (TODAY + timedelta(days=days)).strftime("%d%m%Y")

    # 1. Open assessment with an upcoming reply deadline and a VC hearing.
    base = _eproc_dir(root, enterprise, "AY_2025_26",
                      "01-Assessment u s 143(2)")
    _write_pdf(base / "notice-01" / "notice_143_2.pdf",
               "Notice u s 143(2)")
    _write_pdf(base / "notice-02" / "notice_142_1.pdf",
               "Notice u s 142(1)")
    _write_pdf(base / "response-02" / f"reply_142_1_{ddmmyyyy(-25)}.pdf",
               "Reply to notice u s 142(1)")
    _write_pdf(base / "response-02" / "annexure_accounts.pdf",
               "Annexure accounts")
    _write_pdf(base / "response-02" / "acknowledgement.pdf",
               "Acknowledgement of response filed")
    _write_pdf(base / "hearing-01" / "hearing_notice.pdf",
               "Video conferencing hearing notice")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "Assessment u s 143(2)",
                "ay": "2025-26",
                "status": "Open",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-143-1",
                    "description": "Notice u s 143(2) - production of accounts",
                    "issued_on": d(-12),
                    "response_due": d(4),
                    "responded": False,
                    "section": "143(2)",
                    "viewed_by_ao": d(-2),
                    "is_order": False,
                    "files": ["notice-01/notice_143_2.pdf"],
                    "response_files": [],
                    "din": "ITDIN/SAMPLE/143/001",
                },
                {
                    "index": 2,
                    "ref_id": "SAMPLE-IT-142-1",
                    "description": "Notice u s 142(1) - details called for",
                    "issued_on": d(-40),
                    "response_due": d(-20),
                    "responded": True,
                    "response_submitted_on": d(-25),
                    "section": "142(1)",
                    "is_order": False,
                    "files": ["notice-02/notice_142_1.pdf"],
                    "response_files": [
                        f"response-02/reply_142_1_{ddmmyyyy(-25)}.pdf",
                        "response-02/annexure_accounts.pdf",
                        "response-02/acknowledgement.pdf",
                    ],
                    "din": "ITDIN/SAMPLE/142/001",
                },
            ],
            "hearings": [
                {
                    "notice_ref": "1",
                    "vc_datetime": f"{d(3)} 11:30 AM",
                    "status": "Scheduled",
                    "reason": "Video conferencing hearing",
                    "files": ["hearing-01/hearing_notice.pdf"],
                },
                {
                    "notice_ref": "2",
                    "vc_datetime": f"{d(-10)} 11:00 AM",
                    "status": "Completed",
                    "reason": "First hearing",
                    "files": [],
                },
            ],
        },
    )

    # 2. Penalty notice with a missed (overdue) response date.
    base = _eproc_dir(root, enterprise, "AY_2025_26",
                      "02-Penalty u s 271(1)(c)")
    _write_pdf(base / "notice-01" / "scn_penalty.pdf",
               "Penalty show cause notice u s 271(1)(c)")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "Penalty u s 271(1)(c)",
                "ay": "2025-26",
                "status": "Open",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-PEN-1",
                    "description": "Show cause notice for penalty u s 271(1)(c)",
                    "issued_on": d(-45),
                    "response_due": d(-5),
                    "responded": False,
                    "section": "271(1)(c)",
                    "is_order": False,
                    "files": ["notice-01/scn_penalty.pdf"],
                    "response_files": [],
                }
            ],
        },
    )

    # 3. First appeal where the CIT(A) order creates an upcoming ITAT window.
    base = _eproc_dir(root, enterprise, "AY_2025_26",
                      "03-First Appeal CIT(A)")
    appeal_order_date = TODAY - timedelta(days=55)
    order_file = f"appeal_order_{appeal_order_date.strftime('%d%m%Y')}.pdf"
    _write_pdf(base / "response-01" / f"appeal_memo_{ddmmyyyy(-80)}.pdf",
               "Appeal memorandum Form 35")
    _write_pdf(base / "order-01" / order_file,
               "Appellate order u s 250")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "First Appeal CIT(A)",
                "ay": "2025-26",
                "status": "Open",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-APL-1",
                    "description": "Appeal filed before CIT(A) u s 246A",
                    "issued_on": d(-80),
                    "response_due": "",
                    "responded": True,
                    "response_submitted_on": d(-80),
                    "section": "246A",
                    "is_order": False,
                    "files": [],
                    "response_files": [
                        f"response-01/appeal_memo_{ddmmyyyy(-80)}.pdf"
                    ],
                }
            ],
            "orders": [
                {
                    "title": "Appellate order u s 250",
                    "filename": order_file,
                    "files": [f"order-01/{order_file}"],
                }
            ],
        },
    )

    # 4. Rectification order with an overdue first-appeal window.
    base = _eproc_dir(root, enterprise, "AY_2025_26",
                      "04-Rectification u s 154")
    _write_pdf(base / "notice-01" / "rectification_order.pdf",
               "Rectification order u s 154")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "Rectification u s 154",
                "ay": "2025-26",
                "status": "Open",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-RECT-1",
                    "description": "Rectification order u s 154",
                    "issued_on": d(-70),
                    "responded": False,
                    "section": "154",
                    "is_order": True,
                    "files": ["notice-01/rectification_order.pdf"],
                    "response_files": [],
                }
            ],
        },
    )

    # 5. Older-year revision order.
    base = _eproc_dir(root, enterprise, "AY_2024_25",
                      "01-Revision u s 264")
    _write_pdf(base / "notice-01" / "revision_order.pdf",
               "Revision order u s 264")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "Revision u s 264",
                "ay": "2024-25",
                "status": "Closed",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-REV-1",
                    "description": "Revision order u s 264",
                    "issued_on": d(-120),
                    "responded": False,
                    "section": "264",
                    "is_order": True,
                    "files": ["notice-01/revision_order.pdf"],
                    "response_files": [],
                }
            ],
        },
    )

    # 6. Default assessment for the individual, with overdue notices.
    base = _eproc_dir(root, individual, "AY_2025_26",
                      "01-Default Assessment u s 144")
    _write_pdf(base / "notice-01" / "notice_142_1.pdf",
               "Notice u s 142(1)")
    _write_pdf(base / "notice-02" / "order_144.pdf",
               "Default assessment order u s 144")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "Default Assessment u s 144",
                "ay": "2025-26",
                "status": "Open",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-IND-1",
                    "description": "Notice u s 142(1) - why assessment not completed",
                    "issued_on": d(-70),
                    "response_due": d(-40),
                    "responded": False,
                    "section": "142(1)",
                    "is_order": False,
                    "files": ["notice-01/notice_142_1.pdf"],
                    "response_files": [],
                },
                {
                    "index": 2,
                    "ref_id": "SAMPLE-IT-IND-2",
                    "description": "Default assessment order u s 144",
                    "issued_on": d(-15),
                    "responded": False,
                    "section": "144",
                    "is_order": True,
                    "files": ["notice-02/order_144.pdf"],
                    "response_files": [],
                },
            ],
        },
    )

    base = _eproc_dir(root, individual, "AY_2025_26",
                      "02-Penalty u s 271A")
    _write_pdf(base / "notice-01" / "notice_271A.pdf",
               "Penalty notice u s 271A")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "Penalty u s 271A",
                "ay": "2025-26",
                "status": "Open",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-IND-3",
                    "description": "Show cause notice for penalty u s 271A",
                    "issued_on": d(-60),
                    "response_due": d(-20),
                    "responded": False,
                    "section": "271A",
                    "is_order": False,
                    "files": ["notice-01/notice_271A.pdf"],
                    "response_files": [],
                }
            ],
        },
    )

    # 7. Trust: a rectification order (closed manually later) and a pending appeal.
    base = _eproc_dir(root, trust, "AY_2025_26",
                      "01-Rectification u s 154")
    _write_pdf(base / "notice-01" / "rectification_order.pdf",
               "Rectification order u s 154")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "Rectification u s 154",
                "ay": "2025-26",
                "status": "Closed",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-TRUST-1",
                    "description": "Rectification order u s 154",
                    "issued_on": d(-100),
                    "responded": False,
                    "section": "154",
                    "is_order": True,
                    "files": ["notice-01/rectification_order.pdf"],
                    "response_files": [],
                }
            ],
        },
    )

    base = _eproc_dir(root, trust, "AY_2025_26",
                      "02-First Appeal CIT(A)")
    _write_pdf(base / "response-01" / f"appeal_memo_{ddmmyyyy(-30)}.pdf",
               "Appeal memorandum Form 35")
    _write_pdf(base / "hearing-01" / "hearing_notice.pdf",
               "CIT(A) hearing notice")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "First Appeal CIT(A)",
                "ay": "2025-26",
                "status": "Open",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-TRUST-2",
                    "description": "Appeal filed before CIT(A) u s 246A",
                    "issued_on": d(-45),
                    "response_due": "",
                    "responded": True,
                    "response_submitted_on": d(-30),
                    "section": "246A",
                    "is_order": False,
                    "files": [],
                    "response_files": [
                        f"response-01/appeal_memo_{ddmmyyyy(-30)}.pdf"
                    ],
                }
            ],
            "hearings": [
                {
                    "notice_ref": "1",
                    "vc_datetime": f"{d(4)} 10:30 AM",
                    "status": "Scheduled",
                    "reason": "First hearing before CIT(A)",
                    "files": ["hearing-01/hearing_notice.pdf"],
                }
            ],
        },
    )

    # 8. Traders: assessment order with an overdue appeal window.
    base = _eproc_dir(root, traders, "AY_2025_26",
                      "01-Assessment u s 143(3)")
    _write_pdf(base / "notice-01" / "notice_143_2.pdf",
               "Notice u s 143(2)")
    _write_pdf(base / "response-01" / f"reply_143_2_{ddmmyyyy(-70)}.pdf",
               "Reply to notice u s 143(2)")
    _write_pdf(base / "notice-02" / "assessment_order_143_3.pdf",
               "Assessment order u s 143(3)")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "Assessment u s 143(3)",
                "ay": "2025-26",
                "status": "Open",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-TRADE-1",
                    "description": "Notice u s 143(2) - production of accounts",
                    "issued_on": d(-90),
                    "response_due": d(-70),
                    "responded": True,
                    "response_submitted_on": d(-70),
                    "section": "143(2)",
                    "is_order": False,
                    "files": ["notice-01/notice_143_2.pdf"],
                    "response_files": [
                        f"response-01/reply_143_2_{ddmmyyyy(-70)}.pdf"
                    ],
                },
                {
                    "index": 2,
                    "ref_id": "SAMPLE-IT-TRADE-2",
                    "description": "Assessment order u s 143(3)",
                    "issued_on": d(-85),
                    "responded": False,
                    "section": "143(3)",
                    "is_order": True,
                    "files": ["notice-02/assessment_order_143_3.pdf"],
                    "response_files": [],
                },
            ],
        },
    )

    # 9. Industries: open notice with a reply deadline soon.
    base = _eproc_dir(root, industries, "AY_2025_26",
                      "01-Assessment u s 143(2)")
    _write_pdf(base / "notice-01" / "notice_143_2.pdf",
               "Notice u s 143(2)")
    _write_eproc_meta(
        base,
        {
            "proceeding": {
                "name": "Assessment u s 143(2)",
                "ay": "2025-26",
                "status": "Open",
            },
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": [
                {
                    "index": 1,
                    "ref_id": "SAMPLE-IT-INDUS-1",
                    "description": "Notice u s 143(2) - production of accounts",
                    "issued_on": d(-10),
                    "response_due": d(6),
                    "responded": False,
                    "section": "143(2)",
                    "is_order": False,
                    "files": ["notice-01/notice_143_2.pdf"],
                    "response_files": [],
                }
            ],
        },
    )


def _gst_base(root: Path, client: dict[str, Any]) -> Path:
    return client_folder(root, client) / "GST-Proceedings"


def _write_gst_proceedings(
    root: Path,
    client: dict[str, Any],
    notices: list[dict[str, Any]],
    files: dict[str, bytes | str],
) -> None:
    base = _gst_base(root, client)
    for rel, content in files.items():
        if isinstance(content, bytes):
            _write_bytes(base / rel, content)
        else:
            _write_pdf(base / rel, content)
    _write_json(
        base / "_meta.json",
        {
            "schema": 2,
            "module": "gst",
            "downloaded_at": "01-Jan-2027 10:00:00",
            "notices": notices,
        },
    )


def seed_gst_proceedings(root: Path, clients: dict[str, dict[str, Any]]) -> None:
    def d(days: int) -> str:
        return days_from_today(days)

    enterprise = clients["AABCP1234F"]
    gstin = "27AABCP1234F1Z5"
    files = {
        "notice-01/drc01.pdf": "DRC-01 show cause notice u s 73",
        "order-01/drc07_73.pdf": "DRC-07 demand order u s 73",
        "order-02/drc07_74.pdf": "DRC-07 demand order u s 74",
        "notice-03/asmt10_001.pdf": "ASMT-10 scrutiny notice",
        "notice-04/asmt05_001.pdf": "ASMT-05 notice",
        "notice-05/reg17.pdf": "REG-17 registration cancellation show cause",
        "reply-06/apl01.pdf": "APL-01 appeal filed",
        "order-03/apl04.pdf": "APL-04 appeal order",
        "reply-07/reply_drc01c_01012027.pdf": "Reply to DRC-01C",
        "notice-08/drc01c.pdf": "DRC-01C notice",
        "notice-09/asmt10_002.pdf": "ASMT-10 closed notice",
        "notice-10/drc01_10.pdf": "DRC-01 notice",
    }
    notices = [
        {
            "index": 1,
            "notice_type": "DRC-01",
            "ref_id": "GST-DRC01-001",
            "section": "73",
            "description": "Show cause notice u s 73 for tax short paid",
            "issued_on": d(-8),
            "due_date": d(5),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "amount": "185000.00",
            "period_from": "2024-04-01",
            "period_to": "2025-03-31",
            "case_id": "GSTCASE-1001",
            "app_def_id": "GSTAPP-1001",
            "arn": "AA2700000000001",
            "gstin": gstin,
            "files": ["notice-01/drc01.pdf"],
            "reply_files": [],
            "order_files": [],
            "hearing_date": d(2),
            "details": [
                {
                    "doc_type": "DRC-01",
                    "bucket": "notice",
                    "notice_date": d(-8),
                    "reply_due_date": d(5),
                    "section": "73",
                    "period_from": "2024-04-01",
                    "period_to": "2025-03-31",
                }
            ],
        },
        {
            "index": 2,
            "notice_type": "DRC-07",
            "ref_id": "ORD-1003",
            "section": "73",
            "description": "Demand order u s 73 confirming the demand",
            "issued_on": d(-6),
            "order_date": d(-6),
            "status": "Pending",
            "responded": False,
            "is_order": True,
            "amount": "185000.00",
            "period_from": "2024-04-01",
            "period_to": "2025-03-31",
            "case_id": "GSTCASE-1001",
            "order_id": "ORD-1003",
            "arn": "AA2700000000002",
            "gstin": gstin,
            "files": [],
            "reply_files": [],
            "order_files": ["order-01/drc07_73.pdf"],
            "details": [
                {
                    "doc_type": "DRC-07",
                    "bucket": "order",
                    "order_date": d(-6),
                    "order_number": "ORD-1003",
                    "section": "73",
                    "period_from": "2024-04-01",
                    "period_to": "2025-03-31",
                }
            ],
        },
        {
            "index": 3,
            "notice_type": "DRC-07",
            "ref_id": "GST-DRC07-002",
            "section": "74",
            "description": "Demand order u s 74 - appeal window expired",
            "issued_on": d(-120),
            "order_date": d(-120),
            "status": "Pending",
            "responded": False,
            "is_order": True,
            "amount": "425000.00",
            "period_from": "2023-04-01",
            "period_to": "2024-03-31",
            "case_id": "GSTCASE-1002",
            "order_id": "ORD-1004",
            "arn": "AA2700000000003",
            "gstin": gstin,
            "files": [],
            "reply_files": [],
            "order_files": ["order-02/drc07_74.pdf"],
            "details": [
                {
                    "doc_type": "DRC-07",
                    "bucket": "order",
                    "order_date": d(-120),
                    "order_number": "ORD-1004",
                    "section": "74",
                    "period_from": "2023-04-01",
                    "period_to": "2024-03-31",
                    "amount": "425000.00",
                }
            ],
        },
        {
            "index": 4,
            "notice_type": "ASMT-10",
            "ref_id": "GST-ASMT10-001",
            "section": "61",
            "description": "Scrutiny notice u s 61 - discrepancy in GSTR-3B",
            "issued_on": d(-20),
            "due_date": d(-2),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "case_id": "GSTCASE-1007",
            "arn": "AA2700000000004",
            "gstin": gstin,
            "files": ["notice-03/asmt10_001.pdf"],
            "reply_files": [],
            "order_files": [],
            "details": [
                {
                    "doc_type": "ASMT-10",
                    "bucket": "notice",
                    "notice_date": d(-20),
                    "reply_due_date": d(-2),
                    "section": "61",
                }
            ],
        },
        {
            "index": 5,
            "notice_type": "ASMT-05",
            "ref_id": "GST-ASMT05-001",
            "section": "61",
            "description": "Intimation for difference in tax paid",
            "issued_on": d(-3),
            "due_date": d(6),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "case_id": "GSTCASE-1008",
            "arn": "AA2700000000005",
            "gstin": gstin,
            "files": ["notice-04/asmt05_001.pdf"],
            "reply_files": [],
            "order_files": [],
            "reply_due_date": d(6),
        },
        {
            "index": 6,
            "notice_type": "REG-17",
            "ref_id": "GST-REG17-001",
            "section": "29",
            "description": "Show cause notice for cancellation of registration",
            "issued_on": d(-16),
            "due_date": d(3),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "case_tpe_cd": "CNREG",
            "case_type_name": "Registration Cancellation",
            "case_id": "GSTCASE-1004",
            "arn": "AA2700000000006",
            "gstin": gstin,
            "files": ["notice-05/reg17.pdf"],
            "reply_files": [],
            "order_files": [],
        },
        {
            "index": 7,
            "notice_type": "APL-01",
            "ref_id": "GST-APL01-001",
            "section": "107",
            "description": "Appeal filed against demand order ORD-1003",
            "issued_on": d(-4),
            "due_date": "",
            "status": "Filed",
            "responded": True,
            "is_order": False,
            "case_tpe_cd": "APPEL",
            "case_type_name": "Appeal",
            "case_id": "GSTCASE-1005",
            "arn": "AA2700000000007",
            "gstin": gstin,
            "files": [],
            "reply_files": ["reply-06/apl01.pdf"],
            "order_files": [],
            "details": [
                {
                    "doc_type": "APL-01",
                    "bucket": "reply",
                    "reply_date": d(-4),
                    "appealed_order": "ORD-1003",
                }
            ],
        },
        {
            "index": 8,
            "notice_type": "APL-04",
            "ref_id": "ORD-APL-04",
            "section": "107",
            "description": "Appeal order u s 107 dismissing the appeal",
            "issued_on": d(-35),
            "order_date": d(-35),
            "status": "Pending",
            "responded": False,
            "is_order": True,
            "case_tpe_cd": "APPEL",
            "case_type_name": "Appeal",
            "case_id": "GSTCASE-1006",
            "order_id": "ORD-APL-04",
            "arn": "AA2700000000008",
            "gstin": gstin,
            "files": [],
            "reply_files": [],
            "order_files": ["order-03/apl04.pdf"],
            "details": [
                {
                    "doc_type": "APL-04",
                    "bucket": "order",
                    "order_date": d(-35),
                    "order_number": "ORD-APL-04",
                    "section": "107",
                }
            ],
        },
        {
            "index": 9,
            "notice_type": "DRC-01C",
            "ref_id": "GST-DRC01C-001",
            "section": "61",
            "description": "ITC mismatch notice u s 61 - replied",
            "issued_on": d(-18),
            "due_date": d(-8),
            "status": "Submitted",
            "responded": True,
            "is_order": False,
            "case_id": "GSTCASE-1009",
            "arn": "AA2700000000009",
            "gstin": gstin,
            "files": ["notice-08/drc01c.pdf"],
            "reply_files": ["reply-07/reply_drc01c_01012027.pdf"],
            "order_files": [],
        },
        {
            "index": 10,
            "notice_type": "DRC-01C",
            "ref_id": "GST-DRC01C-002",
            "section": "61",
            "description": "ITC mismatch notice u s 61 - reply due",
            "issued_on": d(-2),
            "due_date": d(8),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "case_id": "GSTCASE-1010",
            "arn": "AA2700000000010",
            "gstin": gstin,
            "files": ["notice-09/asmt10_002.pdf"],
            "reply_files": [],
            "order_files": [],
        },
        {
            "index": 11,
            "notice_type": "DRC-01",
            "ref_id": "GST-DRC01-011",
            "section": "73",
            "description": "Show cause notice u s 73 - closed after reply",
            "issued_on": d(-50),
            "due_date": d(-35),
            "status": "Closed",
            "responded": True,
            "is_order": False,
            "case_id": "GSTCASE-1011",
            "arn": "AA2700000000011",
            "gstin": gstin,
            "files": ["notice-10/drc01_10.pdf"],
            "reply_files": [],
            "order_files": [],
        },
    ]
    _write_gst_proceedings(root, enterprise, notices, files)

    industries = clients["AAACP3456F"]
    industry_files = {
        "notice-01/drc01_74.pdf": "DRC-01 show cause u s 74",
        "order-01/apl04.pdf": "APL-04 appeal order",
        "notice-02/mov10.pdf": "MOV-10 movement verification notice",
    }
    industry_notices = [
        {
            "index": 1,
            "notice_type": "DRC-01",
            "ref_id": "GST-IND-DRC01-001",
            "section": "74",
            "description": "Show cause notice u s 74 for fraudulent ITC",
            "issued_on": d(-9),
            "due_date": d(6),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "amount": "310000",
            "period_from": "2024-04-01",
            "period_to": "2025-03-31",
            "case_id": "GSTCASE-2001",
            "arn": "AA2700000000101",
            "gstin": "27AAACP3456F1Z9",
            "files": ["notice-01/drc01_74.pdf"],
            "reply_files": [],
            "order_files": [],
        },
        {
            "index": 2,
            "notice_type": "APL-04",
            "ref_id": "GST-IND-APL04-001",
            "section": "107",
            "description": "Appeal order u s 107 - partly allowed",
            "issued_on": d(-20),
            "order_date": d(-20),
            "status": "Pending",
            "responded": False,
            "is_order": True,
            "case_tpe_cd": "APPEL",
            "case_type_name": "Appeal",
            "case_id": "GSTCASE-2002",
            "order_id": "ORD-IND-APL04",
            "arn": "AA2700000000102",
            "gstin": "27AAACP3456F1Z9",
            "files": [],
            "reply_files": [],
            "order_files": ["order-01/apl04.pdf"],
        },
        {
            "index": 3,
            "notice_type": "MOV-10",
            "ref_id": "GST-IND-MOV10-001",
            "section": "68",
            "description": "Movement verification notice for suspended e-way bill",
            "issued_on": d(-1),
            "due_date": d(4),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "case_id": "GSTCASE-2003",
            "arn": "AA2700000000103",
            "gstin": "27AAACP3456F1Z9",
            "files": ["notice-02/mov10.pdf"],
            "reply_files": [],
            "order_files": [],
        },
    ]
    _write_gst_proceedings(root, industries, industry_notices, industry_files)

    services = clients["AABCP1237J"]
    service_notices = [
        {
            "index": 1,
            "notice_type": "DRC-01",
            "ref_id": "GST-SVC-DRC01-001",
            "section": "73",
            "description": "Show cause notice u s 73 for output tax difference",
            "issued_on": d(-5),
            "due_date": d(4),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "amount": "96000",
            "period_from": "2024-04-01",
            "period_to": "2025-03-31",
            "case_id": "GSTCASE-3001",
            "arn": "AA2700000000201",
            "gstin": "27AABCP1237J1Z2",
            "files": ["notice-01/drc01.pdf"],
            "reply_files": [],
            "order_files": [],
        }
    ]
    _write_gst_proceedings(
        root,
        services,
        service_notices,
        {"notice-01/drc01.pdf": "DRC-01 show cause u s 73"},
    )

    exports = clients["AABCP9876F"]
    export_files = {
        "notice-01/asmt10.pdf": "ASMT-10 scrutiny notice",
        "notice-02/drc01_74.pdf": "DRC-01 show cause u s 74",
        "order-01/drc07_74.pdf": "DRC-07 demand order u s 74",
    }
    export_notices = [
        {
            "index": 1,
            "notice_type": "ASMT-10",
            "ref_id": "GST-EXP-ASMT10-001",
            "section": "61",
            "description": "Scrutiny notice u s 61 on export turnover",
            "issued_on": d(-14),
            "due_date": d(5),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "case_id": "GSTCASE-4001",
            "arn": "AA2700000000301",
            "gstin": "24AABCP9876F1Z4",
            "files": ["notice-01/asmt10.pdf"],
            "reply_files": [],
            "order_files": [],
        },
        {
            "index": 2,
            "notice_type": "DRC-01",
            "ref_id": "GST-EXP-DRC01-001",
            "section": "74",
            "description": "Show cause notice u s 74 on refund claim",
            "issued_on": d(-75),
            "due_date": d(-60),
            "status": "Pending",
            "responded": False,
            "is_order": False,
            "amount": "540000",
            "period_from": "2024-04-01",
            "period_to": "2025-03-31",
            "case_id": "GSTCASE-4002",
            "arn": "AA2700000000302",
            "gstin": "24AABCP9876F1Z4",
            "files": ["notice-02/drc01_74.pdf"],
            "reply_files": [],
            "order_files": [],
        },
        {
            "index": 3,
            "notice_type": "DRC-07",
            "ref_id": "GST-EXP-DRC07-001",
            "section": "74",
            "description": "Demand order u s 74 rejecting the refund claim",
            "issued_on": d(-60),
            "order_date": d(-60),
            "status": "Pending",
            "responded": False,
            "is_order": True,
            "amount": "540000",
            "case_id": "GSTCASE-4002",
            "order_id": "ORD-EXP-4002",
            "arn": "AA2700000000303",
            "gstin": "24AABCP9876F1Z4",
            "files": [],
            "reply_files": [],
            "order_files": ["order-01/drc07_74.pdf"],
            "details": [
                {
                    "doc_type": "DRC-07",
                    "bucket": "order",
                    "order_date": d(-60),
                    "section": "74",
                    "period_from": "2024-04-01",
                    "period_to": "2025-03-31",
                }
            ],
        },
    ]
    _write_gst_proceedings(root, exports, export_notices, export_files)


def _gstr1_payload(taxable: str, igst: str) -> dict[str, Any]:
    return {
        "b2b": [
            {
                "ctin": "11BBBBB1111B1Z1",
                "inv": [
                    {
                        "inum": "INV-1",
                        "idt": "01-04-2025",
                        "val": str(float(taxable) + float(igst)),
                        "pos": "11",
                        "rchrg": "N",
                        "itms": [
                            {
                                "num": 1,
                                "itm_det": {
                                    "rt": 18,
                                    "txval": taxable,
                                    "iamt": igst,
                                    "camt": "0",
                                    "samt": "0",
                                    "csamt": "0",
                                },
                            }
                        ],
                    }
                ],
            }
        ],
        "b2cs": [
            {
                "typ": "OE",
                "pos": "11",
                "rt": 18,
                "txval": "2500",
                "camt": "225",
                "samt": "225",
            }
        ],
    }


def _gstr3b_payload(taxable: str, igst: str, itc_igst: str) -> dict[str, Any]:
    return {
        "data": {
            "osup_det": {
                "txval": taxable,
                "iamt": igst,
                "camt": "0",
                "samt": "0",
                "csamt": "0",
            },
            "itc_elg": {
                "itc_avl": [
                    {
                        "ty": "OTH",
                        "iamt": itc_igst,
                        "camt": "450",
                        "samt": "450",
                        "csamt": "0",
                    }
                ]
            },
            "taxpayble": {
                "pdcash": [{"iamt": str(max(float(igst) - float(itc_igst), 0))}]
            },
        }
    }


def _gstr2b_payload(itc_igst: str) -> dict[str, Any]:
    return {
        "data": {
            "fc": 1,
            "itcsumm": {
                "itcavl": {
                    "iamt": itc_igst,
                    "camt": "450",
                    "samt": "450",
                    "csamt": "0",
                }
            },
            "b2b": [],
        }
    }


def _gstr2a_payload(itc_igst: str) -> dict[str, Any]:
    return {
        "itcsumm": {
            "itcavl": {
                "iamt": itc_igst,
                "camt": "450",
                "samt": "450",
                "csamt": "0",
            }
        },
        "b2b": [],
    }


GST_MONTHS = (
    "042025", "052025", "062025", "072025", "082025", "092025",
    "102025", "112025", "122025", "012026", "022026", "032026",
)


def _seed_gst_return(
    client_dir: Path,
    code: str,
    period: str,
    payload: dict[str, Any],
    *,
    gstin: str,
    fy: str,
    arn: str,
    filed_on: str,
    status: str = "ok",
) -> None:
    path = Path(
        gst_store.report_path(
            str(client_dir), fy, code, gstin, period, ext="json"
        )
    )
    if status == "ok":
        _write_json(path, payload)
    record = ReturnRecord(
        report_uid=report_uid(client_dir.name, gstin, code, period),
        client_key=client_dir.name,
        gstin=gstin,
        fy_key=fy,
        period_key=period,
        report_code=code,
        status=status,
        arn=arn if status == "ok" else "",
        filed_on=filed_on if status == "ok" else "",
        fetched_at="2027-01-01T10:00:00+00:00",
        provenance=Provenance(host="return.gst.gov.in"),
    )
    if status == "ok":
        gst_store.attach_file(str(client_dir), record.files, str(path),
                              format="json")
    gst_store.upsert_return(str(client_dir), record)


def _seed_gst_ledger(
    client_dir: Path,
    *,
    ledger_code: str,
    gstin: str,
    fy: str,
    start: str,
    end: str,
    payload: dict[str, Any],
) -> None:
    path = Path(
        gst_store.ledger_path(
            str(client_dir), fy, ledger_code, gstin, start, end, ext="json"
        )
    )
    _write_json(path, payload)
    window = LedgerWindow(
        ledger_code=ledger_code,
        gstin=gstin,
        start=start,
        end=end,
        status="ok",
        fetched_at="2027-01-01T10:00:00+00:00",
    )
    gst_store.attach_file(str(client_dir), window.files, str(path),
                          format="json")
    gst_store.upsert_ledger_window(str(client_dir), window)


def _ledger_payload(
    ledger_code: str, *, opening: str, credit: str, debit: str, closing: str
) -> dict[str, Any]:
    if ledger_code == "CASH":
        head = "igst"
        bal = "igstbal"
    else:
        head = "igst"
        bal = "igstbal"
    return {
        "data": {
            "tr": [
                {
                    "dpt_dt": "01-04-2025",
                    "desc": "Opening Balance",
                    bal: {"tot": opening},
                },
                {
                    "dpt_dt": "15-04-2025",
                    "desc": "Inward supplies / credit",
                    "ref_no": f"{ledger_code}-CR-001",
                    "tr_typ": "Cr",
                    head: {"tx": credit, "tot": credit},
                    bal: {"tot": str(float(opening) + float(credit))},
                },
                {
                    "dpt_dt": "25-04-2025",
                    "desc": "Utilisation / payment",
                    "ref_no": f"{ledger_code}-DR-001",
                    "tr_typ": "Dr",
                    head: {"tx": debit, "tot": debit},
                    bal: {
                        "tot": str(
                            float(opening) + float(credit) - float(debit)
                        )
                    },
                },
                {
                    "dpt_dt": "31-03-2026",
                    "desc": "Closing Balance",
                    bal: {"tot": closing},
                },
            ]
        }
    }


def seed_gst_returns(root: Path, clients: dict[str, dict[str, Any]]) -> None:
    enterprise = clients["AABCP1234F"]
    enterprise_dir = client_folder(root, enterprise)
    gstin = "27AABCP1234F1Z5"
    for index, period in enumerate(GST_MONTHS):
        taxable = str(100000 + index * 15000)
        igst = str(int(float(taxable) * 0.18))
        itc = str(int(float(igst) * 0.6))
        filed = f"{period[:2]}-{period[2:]}"
        _seed_gst_return(
            enterprise_dir, "GSTR1", period, _gstr1_payload(taxable, igst),
            gstin=gstin, fy="2025-26",
            arn=f"AA27000000{index:04d}", filed_on=filed,
        )
        _seed_gst_return(
            enterprise_dir, "GSTR3B", period,
            _gstr3b_payload(taxable, igst, itc),
            gstin=gstin, fy="2025-26",
            arn=f"AA27000001{index:04d}", filed_on=filed,
        )
        _seed_gst_return(
            enterprise_dir, "GSTR2A", period, _gstr2a_payload(itc),
            gstin=gstin, fy="2025-26",
            arn=f"AA27000002{index:04d}", filed_on=filed,
        )
        _seed_gst_return(
            enterprise_dir, "GSTR2B", period, _gstr2b_payload(itc),
            gstin=gstin, fy="2025-26",
            arn=f"AA27000003{index:04d}", filed_on=filed,
        )
    _seed_gst_ledger(
        enterprise_dir,
        ledger_code="CREDIT",
        gstin=gstin,
        fy="2025-26",
        start="2025-04-01",
        end="2026-03-31",
        payload=_ledger_payload(
            "CREDIT", opening="1000.00", credit="25000.00",
            debit="12000.00", closing="14000.00",
        ),
    )
    _seed_gst_ledger(
        enterprise_dir,
        ledger_code="CASH",
        gstin=gstin,
        fy="2025-26",
        start="2025-04-01",
        end="2026-03-31",
        payload=_ledger_payload(
            "CASH", opening="5000.00", credit="8000.00",
            debit="6000.00", closing="7000.00",
        ),
    )

    industries = clients["AAACP3456F"]
    industries_dir = client_folder(root, industries)
    gstin_ind = "27AAACP3456F1Z9"
    for index, period in enumerate(GST_MONTHS[:9]):
        taxable = str(80000 + index * 9000)
        igst = str(int(float(taxable) * 0.18))
        itc = str(int(float(igst) * 0.5))
        _seed_gst_return(
            industries_dir, "GSTR1", period,
            _gstr1_payload(taxable, igst),
            gstin=gstin_ind, fy="2025-26",
            arn=f"AA27000010{index:04d}", filed_on="20-05-2025",
        )
        if period == "012026":
            _seed_gst_return(
                industries_dir, "GSTR3B", period,
                _gstr3b_payload(taxable, igst, itc),
                gstin=gstin_ind, fy="2025-26", arn="", filed_on="",
                status="not_filed",
            )
        else:
            _seed_gst_return(
                industries_dir, "GSTR3B", period,
                _gstr3b_payload(taxable, igst, itc),
                gstin=gstin_ind, fy="2025-26",
                arn=f"AA27000011{index:04d}", filed_on="20-05-2025",
            )
        if index % 2 == 0:
            _seed_gst_return(
                industries_dir, "GSTR2B", period,
                _gstr2b_payload(itc),
                gstin=gstin_ind, fy="2025-26",
                arn=f"AA27000012{index:04d}", filed_on="20-05-2025",
            )

    exports = clients["AABCP9876F"]
    exports_dir = client_folder(root, exports)
    gstin_exp = "24AABCP9876F1Z4"
    for index, period in enumerate(GST_MONTHS):
        taxable = str(150000 + index * 20000)
        igst = str(int(float(taxable) * 0.18))
        _seed_gst_return(
            exports_dir, "GSTR1", period,
            _gstr1_payload(taxable, igst),
            gstin=gstin_exp, fy="2025-26",
            arn=f"AA27000020{index:04d}", filed_on="20-05-2025",
        )
        _seed_gst_return(
            exports_dir, "GSTR3B", period,
            _gstr3b_payload(taxable, igst, "0"),
            gstin=gstin_exp, fy="2025-26",
            arn=f"AA27000021{index:04d}", filed_on="20-05-2025",
        )
    _seed_gst_ledger(
        exports_dir,
        ledger_code="CREDIT",
        gstin=gstin_exp,
        fy="2025-26",
        start="2025-04-01",
        end="2025-09-30",
        payload=_ledger_payload(
            "CREDIT", opening="0.00", credit="18000.00",
            debit="5000.00", closing="13000.00",
        ),
    )

# ---------------------------------------------------------------------------
# Litigation, drafting, sync history and activity
# ---------------------------------------------------------------------------

SAMPLE_MATTER_IT = "sample_matter_it"
SAMPLE_MATTER_GST = "sample_matter_gst"
SAMPLE_MATTER_APPEAL = "sample_matter_appeal"
SAMPLE_MATTER_TRUST = "sample_matter_trust"
SAMPLE_MATTER_INDUSTRIES = "sample_matter_industries"
SAMPLE_MATTER_IDS = (
    SAMPLE_MATTER_IT,
    SAMPLE_MATTER_GST,
    SAMPLE_MATTER_APPEAL,
    SAMPLE_MATTER_TRUST,
    SAMPLE_MATTER_INDUSTRIES,
)
SAMPLE_FEE_IDS = (
    "sample_fee_it_1",
    "sample_fee_it_2",
    "sample_fee_it_3",
    "sample_fee_gst_1",
    "sample_fee_gst_2",
    "sample_fee_appeal_1",
    "sample_fee_trust_1",
    "sample_fee_industries_1",
)
SAMPLE_TRIBUNAL_IDS = (
    "sample_it_1",
    "sample_it_2",
    "sample_gstat_1",
    "sample_cestat_1",
)


def _mask_pan(pan: str) -> str:
    value = str(pan or "").strip().upper()
    return value[:3] + "XXXXXXX" if len(value) >= 3 else ""


def _timestamp_label(days_ago: int, hour: int = 10) -> str:
    when = TODAY - timedelta(days=days_ago)
    return when.strftime(f"%d-%b-%Y {hour:02d}:00")


def _sample_case_uids(root: Path, clients: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Resolve the seeded case ids from the same Qt-free models the web uses."""
    from ui.eproceedings_model import build_cases as build_eproc_cases
    from ui.gst_proceedings_model import build_cases as build_gst_cases

    assessees = list(clients.values())
    it_cases = build_eproc_cases(str(root), assessees, {}, today=TODAY)
    gst_cases = build_gst_cases(str(root), assessees, today=TODAY)

    def it_uid(case) -> str:
        return f"it:{case.id}"

    def is_enterprise_it_2025(case) -> bool:
        return (
            (case.pan or "").upper() == "AABCP1234F"
            and str(case.id or "").endswith(":AY_2025_26")
        )

    def find_it(proc_word: str) -> str:
        for case in it_cases:
            if is_enterprise_it_2025(case) and proc_word in (case.proc_name or "").lower():
                return it_uid(case)
        return ""

    enterprise_it_cases = [
        it_uid(case)
        for case in it_cases
        if is_enterprise_it_2025(case)
    ]
    enterprise_gst = [
        f"gst:{case.id}"
        for case in gst_cases
        if (case.client_key or "").upper() == "AABCP1234F"
    ]
    industries_gst = [
        f"gst:{case.id}"
        for case in gst_cases
        if (case.client_key or "").upper() == "AAACP3456F"
    ]
    enterprise_gst_notice = ""
    for case in gst_cases:
        if (
            (case.client_key or "").upper() == "AABCP1234F"
            and not case.is_order
            and not case.responded
        ):
            enterprise_gst_notice = f"gst:{case.id}"
            break

    return {
        "enterprise_it_all": enterprise_it_cases,
        "enterprise_it_assessment": find_it("assessment"),
        "enterprise_it_penalty": find_it("penalty"),
        "enterprise_it_appeal": find_it("appeal"),
        "trust_it": [
            it_uid(case)
            for case in it_cases
            if (case.pan or "").upper() == "AAACT5678G"
        ],
        "enterprise_gst": enterprise_gst,
        "industries_gst": industries_gst,
        "enterprise_gst_notice": enterprise_gst_notice,
    }


def seed_litigation(
    vault: VaultManager,
    root: Path,
    clients: dict[str, dict[str, Any]],
) -> None:
    store = LitigationStore(vault)
    data = store.get()
    uids = _sample_case_uids(root, clients)

    data["matters"] = [
        matter
        for matter in data.get("matters", [])
        if matter.get("id") not in SAMPLE_MATTER_IDS
    ]
    data["matters"].extend(
        [
            {
                "id": SAMPLE_MATTER_IT,
                "client_pan": "AABCP1234F",
                "client_name": "Sample Enterprises",
                "title": "AY 2025-26 income tax proceedings",
                "description": (
                    "Sample matter covering the open assessment, penalty, "
                    "rectification and appeal proceedings."
                ),
                "created": _timestamp_label(22),
            },
            {
                "id": SAMPLE_MATTER_APPEAL,
                "client_pan": "AABCP1234F",
                "client_name": "Sample Enterprises",
                "title": "CIT(A) and ITAT appeal bundle",
                "description": "Sample appellate matter linked to the CIT(A) and ITAT tracker rows.",
                "created": _timestamp_label(18),
            },
            {
                "id": SAMPLE_MATTER_GST,
                "client_pan": "AABCP1234F",
                "client_name": "Sample Enterprises",
                "title": "GST notices and demand orders - FY 2025-26",
                "description": "Sample GST notice, reply, appeal and demand order matter.",
                "created": _timestamp_label(16),
            },
            {
                "id": SAMPLE_MATTER_INDUSTRIES,
                "client_pan": "AAACP3456F",
                "client_name": "Sample Industries",
                "title": "GST and tribunal matters - FY 2025-26",
                "description": "Sample GST notices and appellate tribunal matters.",
                "created": _timestamp_label(14),
            },
            {
                "id": SAMPLE_MATTER_TRUST,
                "client_pan": "AAACT5678G",
                "client_name": "Sample Trust",
                "title": "Trust assessments and CIT(A) appeal",
                "description": "Sample trust assessment, rectification and appeal matter.",
                "created": _timestamp_label(12),
            },
        ]
    )

    data["fee"] = [
        entry for entry in data.get("fee", [])
        if entry.get("id") not in SAMPLE_FEE_IDS
    ]
    data["fee"].extend(
        [
            {
                "id": "sample_fee_it_1",
                "matter_id": SAMPLE_MATTER_IT,
                "kind": "fee",
                "label": "Assessment reply and hearing fee",
                "amount": 75000.0,
                "status": "outstanding",
                "date": days_from_today(-10),
                "note": "Sample billed fee.",
            },
            {
                "id": "sample_fee_it_2",
                "matter_id": SAMPLE_MATTER_IT,
                "kind": "fee",
                "label": "Initial consultation",
                "amount": 25000.0,
                "status": "received",
                "date": days_from_today(-30),
                "note": "Sample received fee.",
            },
            {
                "id": "sample_fee_it_3",
                "matter_id": SAMPLE_MATTER_IT,
                "kind": "billing",
                "label": "Document compilation charges",
                "amount": 12000.0,
                "status": "received",
                "date": days_from_today(-25),
                "note": "Sample billing entry.",
            },
            {
                "id": "sample_fee_gst_1",
                "matter_id": SAMPLE_MATTER_GST,
                "kind": "fee",
                "label": "Show cause notice reply fee",
                "amount": 60000.0,
                "status": "outstanding",
                "date": days_from_today(-8),
                "note": "Sample billed fee.",
            },
            {
                "id": "sample_fee_gst_2",
                "matter_id": SAMPLE_MATTER_GST,
                "kind": "reimbursement",
                "label": "Filing expenses",
                "amount": 15000.0,
                "status": "billed",
                "date": days_from_today(-5),
                "note": "Sample reimbursement.",
            },
            {
                "id": "sample_fee_appeal_1",
                "matter_id": SAMPLE_MATTER_APPEAL,
                "kind": "fee",
                "label": "Appeal drafting and hearing fee",
                "amount": 90000.0,
                "status": "outstanding",
                "date": days_from_today(-15),
                "note": "Sample appellate fee.",
            },
            {
                "id": "sample_fee_trust_1",
                "matter_id": SAMPLE_MATTER_TRUST,
                "kind": "fee",
                "label": "Trust rectification fee",
                "amount": 30000.0,
                "status": "received",
                "date": days_from_today(-20),
                "note": "Sample received fee.",
            },
            {
                "id": "sample_fee_industries_1",
                "matter_id": SAMPLE_MATTER_INDUSTRIES,
                "kind": "fee",
                "label": "GST appellate retainer",
                "amount": 45000.0,
                "status": "outstanding",
                "date": days_from_today(-6),
                "note": "Sample retainer.",
            },
        ]
    )

    for key in ("itat_cases", "gstat_cases", "cestat_cases"):
        data[key] = [
            row for row in data.get(key, [])
            if str(row.get("id") or "") not in SAMPLE_TRIBUNAL_IDS
        ]
    data["itat_cases"].extend(
        [
            {
                "id": "sample_it_1",
                "appeal_number_raw": "001",
                "appeal_number": "ITA 001/DEL/2027",
                "bench": "201",
                "bench_label": "Delhi",
                "appeal_type": "ITA",
                "appeal_type_label": "Income Tax Appeal",
                "year": "2027",
                "assessment_year": "2025-26",
                "client_name": "Sample Enterprises",
                "client_pan": "AABCP1234F",
                "notes": "Sample ITAT appeal against the CIT(A) order.",
                "case_status": "Pending",
                "next_hearing": days_from_today(2),
                "parties_raw": "Sample Enterprises vs. Assessing Officer",
                "appellant": "Sample Enterprises",
                "respondent": "Assessing Officer",
                "alpha_bench": "D",
                "last_fetched": fmt_date(TODAY),
                "details_url": "https://example.invalid/itat/sample-it-1",
            },
            {
                "id": "sample_it_2",
                "appeal_number_raw": "002",
                "appeal_number": "ITA 002/DEL/2026",
                "bench": "201",
                "bench_label": "Delhi",
                "appeal_type": "ITA",
                "appeal_type_label": "Income Tax Appeal",
                "year": "2026",
                "assessment_year": "2024-25",
                "client_name": "Sample Trust",
                "client_pan": "AAACT5678G",
                "notes": "Sample disposed ITAT appeal.",
                "case_status": "Disposed",
                "next_hearing": "",
                "parties_raw": "Sample Trust vs. Assessing Officer",
                "appellant": "Sample Trust",
                "respondent": "Assessing Officer",
                "alpha_bench": "D",
                "last_fetched": fmt_date(TODAY),
                "details_url": "https://example.invalid/itat/sample-it-2",
            },
        ]
    )
    data["gstat_cases"].append(
        {
            "id": "sample_gstat_1",
            "bench": "7",
            "bench_label": "Delhi",
            "case_type": "1",
            "case_type_label": "Appeal",
            "search_type": "1",
            "search_type_label": "Filing No",
            "search_value": "GSTAT-FILE-001",
            "year": "2026",
            "assessment_year": "2025-26",
            "client_name": "Sample Industries",
            "client_pan": "AAACP3456F",
            "notes": "Sample GSTAT appeal against the GST appellate order.",
            "name": "Sample Industries vs. Commissioner of GST",
            "court": "GSTAT Delhi",
            "filing_no": "GSTAT-FILE-001",
            "filing_number": "GSTAT-FILE-001",
            "case_no": "APPEAL-001-2026",
            "stage": "Hearing",
            "case_status": "Pending",
            "next_hearing": days_from_today(5),
            "last_fetched": fmt_date(TODAY),
        }
    )
    data["cestat_cases"].append(
        {
            "id": "sample_cestat_1",
            "bench": "delhi",
            "bench_label": "Delhi",
            "search_by": "dno",
            "search_by_label": "Diary No",
            "case_type": "1",
            "case_type_label": "Customs",
            "number": "12345",
            "year": "2026",
            "assessment_year": "2025-26",
            "client_name": "Sample Industries",
            "client_pan": "AAACP3456F",
            "notes": "Sample customs appeal before CESTAT.",
            "name": "Sample Industries vs. Commissioner of Customs",
            "respondent": "Commissioner of Customs",
            "bench_type": "Regional Bench",
            "court": "CESTAT Delhi",
            "case_status": "Pending",
            "next_hearing": days_from_today(7),
            "diary_no": "12345/2026",
            "case_no": "C/12345/2026",
            "case_type_text": "Customs",
            "case_year": "2026",
            "filed_on": days_from_today(-45),
            "impugned_type": "Order-in-Original",
            "impugned_no": "OIO/SAMPLE/2026",
            "impugned_date": days_from_today(-60),
            "petitioner_advocate": "Sample Advocate",
            "respondent_advocate": "Sample Department Counsel",
            "details_url": "https://example.invalid/cestat/sample-ce-1",
            "last_fetched": fmt_date(TODAY),
        }
    )

    links: dict[str, str] = {}
    for uid in uids["enterprise_it_all"]:
        if uid == uids["enterprise_it_appeal"]:
            links[uid] = SAMPLE_MATTER_APPEAL
        else:
            links[uid] = SAMPLE_MATTER_IT
    for uid in uids["enterprise_gst"]:
        links[uid] = SAMPLE_MATTER_GST
    for uid in uids["industries_gst"]:
        links[uid] = SAMPLE_MATTER_INDUSTRIES
    for uid in uids["trust_it"]:
        links[uid] = SAMPLE_MATTER_TRUST
    links["itat:sample_it_1"] = SAMPLE_MATTER_APPEAL
    links["itat:sample_it_2"] = SAMPLE_MATTER_TRUST
    links["gstat:sample_gstat_1"] = SAMPLE_MATTER_INDUSTRIES
    links["cestat:sample_cestat_1"] = SAMPLE_MATTER_INDUSTRIES

    for uid, matter_id in links.items():
        if not uid:
            continue
        entry = data["cases"].setdefault(uid, {})
        entry["matter_id"] = matter_id

    sample_uids = {uid for uid in links if uid}
    data["history"] = {
        key: value
        for key, value in (data.get("history") or {}).items()
        if key not in sample_uids
    }
    data["hearings"] = {
        key: value
        for key, value in (data.get("hearings") or {}).items()
        if key not in sample_uids
    }

    def add_history(uid: str, entries: list[tuple[int, str, str, int]]) -> None:
        if not uid:
            return
        data["history"][uid] = [
            {"ts": _timestamp_label(days_ago, hour), "action": action, "label": label}
            for days_ago, action, label, hour in entries
        ]

    if uids["enterprise_it_assessment"]:
        add_history(
            uids["enterprise_it_assessment"],
            [
                (12, "note", "Sample note: notice received and added to tracker.", 9),
                (8, "linked", "Sample Enterprises - AY 2025-26 income tax proceedings", 11),
                (3, "note", "Sample note: request ledger annexures from client.", 15),
            ],
        )
        data["hearings"][uids["enterprise_it_assessment"]] = [days_from_today(12)]
    if uids["enterprise_it_penalty"]:
        add_history(
            uids["enterprise_it_penalty"],
            [
                (10, "note", "Sample note: penalty show cause notice under review.", 10),
                (2, "note", "Sample note: draft reply pending partner approval.", 16),
            ],
        )
    if uids["enterprise_gst_notice"]:
        add_history(
            uids["enterprise_gst_notice"],
            [
                (5, "note", "Sample note: reconcile GSTR-3B with books before reply.", 10),
                (4, "linked", "GST notices and demand orders - FY 2025-26", 12),
            ],
        )
    add_history(
        "itat:sample_it_1",
        [
            (9, "linked", "CIT(A) and ITAT appeal bundle", 10),
            (4, "hearing_added", days_from_today(2), 12),
            (1, "note", "Sample note: keep paper book and citations ready.", 17),
        ],
    )
    add_history(
        "gstat:sample_gstat_1",
        [(3, "note", "Sample note: check certified copy of the appellate order.", 11)],
    )
    add_history(
        "cestat:sample_cestat_1",
        [(2, "note", "Sample note: confirm cause list listing before travel.", 14)],
    )

    store.save(data)


def seed_drafting(
    vault: VaultManager,
    root: Path,
    clients: dict[str, dict[str, Any]],
) -> None:
    existing_raw = vault.get_setting("web_drafting", {}) or {}
    existing = existing_raw.get("drafts") if isinstance(existing_raw, dict) else []
    kept = [
        draft
        for draft in (existing if isinstance(existing, list) else [])
        if isinstance(draft, dict)
        and not str(draft.get("id") or "").startswith("sample_draft_")
    ]
    uids = _sample_case_uids(root, clients)
    today_label = fmt_date(TODAY)
    updated_label = datetime.now().strftime("%d-%b-%Y %H:%M")
    gst_uid = uids["enterprise_gst_notice"] or "gst:AABCP1234F:01"

    drafts = [
        {
            "id": "sample_draft_gst_reply",
            "title": "Reply to DRC-01 - Sample Enterprises",
            "case_uid": gst_uid,
            "matter_id": SAMPLE_MATTER_GST,
            "template_code": "reply_scn",
            "content": (
                "# Reply to Show Cause Notice\n\n"
                "**To:** The Adjudicating Authority\n\n"
                "**Name of Noticee / Assessee:** Sample Enterprises  \n"
                "**PAN / GSTIN:** AABCP1234F  \n"
                "**Reference:** GST-DRC01-001 dated [notice date]  \n"
                f"**Date:** {today_label}\n\n"
                "## 1. Notice under reply\n\n"
                "The show cause notice dated [notice date] under section 73 has been examined.\n\n"
                "## 2. Brief facts\n\n"
                "The reconciliation of GSTR-3B with the books of account is summarised in the annexure.\n\n"
                "## 3. Submissions\n\n"
                "3.1 The difference in output tax is explained by credit notes issued in the next tax period.\n\n"
                "## 4. Prayer\n\n"
                "It is respectfully submitted that no demand may be confirmed.\n\n"
                "**Filed by:** {{firm_name}}  \n"
                f"**Date:** {today_label}\n\n"
                "**Verification:** I declare that the facts stated above are true to the best of my knowledge.\n"
            ),
            "created": _timestamp_label(6, 10),
            "updated": updated_label,
            "snapshots": [
                {
                    "id": "sample_snapshot_gst_1",
                    "label": "Initial outline",
                    "content": (
                        "# Reply to Show Cause Notice\n\n"
                        "**Name of Noticee / Assessee:** Sample Enterprises\n\n"
                        "Draft outline pending facts and annexures.\n"
                    ),
                    "created": _timestamp_label(6, 9),
                }
            ],
        },
        {
            "id": "sample_draft_itat_grounds",
            "title": "Grounds of appeal - ITAT - Sample Enterprises",
            "case_uid": "itat:sample_it_1",
            "matter_id": SAMPLE_MATTER_APPEAL,
            "template_code": "grounds_itat",
            "content": (
                "# Memo of Grounds before the Income Tax Appellate Tribunal\n\n"
                "**Before:** The Income Tax Appellate Tribunal\n\n"
                "**Appellant:** Sample Enterprises  \n"
                "**PAN:** AABCP1234F  \n"
                "**Assessment Year:** 2025-26  \n"
                "**Appeal against:** CIT(A) order  \n"
                "**Date:** [date of filing]\n\n"
                "## Grounds\n\n"
                "1. That the learned CIT(A) erred in confirming the addition without considering the ledger evidence.\n\n"
                "2. That the Appellant craves leave to add, alter, amend or withdraw any ground of appeal.\n\n"
                "## Prayer\n\n"
                "It is prayed that the impugned order be set aside and the grounds be allowed.\n\n"
                "**Appellant / Authorised Representative:** Sample Tax Practice\n"
            ),
            "created": _timestamp_label(4, 12),
            "updated": updated_label,
            "snapshots": [],
        },
        {
            "id": "sample_draft_penalty_submissions",
            "title": "Written submissions - penalty proceedings",
            "case_uid": uids["enterprise_it_penalty"] or "it:AABCP1234F:02:AY_2025_26",
            "matter_id": SAMPLE_MATTER_IT,
            "template_code": "written_submissions",
            "content": (
                "# Written Submissions\n\n"
                "**Before:** The Assessing Officer\n\n"
                "**Matter:** Penalty proceedings under section 271(1)(c)  \n"
                "**Client:** Sample Enterprises  \n"
                "**PAN:** AABCP1234F  \n"
                "**Assessment Year:** 2025-26  \n"
                f"**Date:** {today_label}\n\n"
                "## 1. Facts\n\n"
                "The assessee has explained the nature and source of the impugned entries with supporting documents.\n\n"
                "## 2. Submissions\n\n"
                "2.1 The charge of concealment is not supported by any incriminating material.\n\n"
                "## 3. Conclusion and prayer\n\n"
                "It is respectfully submitted that the penalty proceedings may be dropped.\n\n"
                "**Submitted by:** Sample Tax Practice\n\n"
                "**Verification:** I declare that the facts stated above are true to the best of my knowledge.\n"
            ),
            "created": _timestamp_label(2, 15),
            "updated": updated_label,
            "snapshots": [],
        },
    ]
    vault.update_setting(
        "web_drafting",
        {"schema": 1, "drafts": kept + drafts},
    )


def seed_sync_history(
    vault: VaultManager,
    root: Path,
    clients: dict[str, dict[str, Any]],
) -> None:
    uids = _sample_case_uids(root, clients)
    raw = vault.get_setting("proceedings_web_sync_history", {}) or {}
    existing = raw if isinstance(raw, dict) else {}

    def kept(module: str) -> list[dict[str, Any]]:
        rows = existing.get(module)
        return [
            row
            for row in (rows if isinstance(rows, list) else [])
            if isinstance(row, dict)
            and not str(row.get("id") or "").startswith("sample-sync-")
        ]

    now = datetime.now(timezone.utc)

    def iso(days_ago: int, minutes_ago: int = 0) -> str:
        stamp = now - timedelta(days=days_ago, minutes=minutes_ago)
        return stamp.isoformat(timespec="seconds")

    enterprise_id = str(clients["AABCP1234F"].get("id") or "")
    industries_id = str(clients["AAACP3456F"].get("id") or "")
    trust_id = str(clients["AAACT5678G"].get("id") or "")
    it_updates = []
    for index, word in enumerate(("assessment", "penalty"), start=1):
        uid = (
            uids["enterprise_it_assessment"]
            if word == "assessment"
            else uids["enterprise_it_penalty"]
        )
        if uid:
            native = uid.split(":", 1)[1]
            it_updates.append(
                {
                    "id": native,
                    "label": f"Sample Enterprises - {word.title()} proceeding",
                    "change": "new" if index == 1 else "updated",
                    "changes": (
                        ["New proceeding found"]
                        if index == 1
                        else ["Notice status changed"]
                    ),
                }
            )
    gst_updates = []
    for index, uid in enumerate(uids["enterprise_gst"][:2]):
        native = uid.split(":", 1)[1]
        gst_updates.append(
            {
                "id": native,
                "label": f"Sample Enterprises - GST notice {native}",
                "change": "new" if index == 0 else "updated",
                "changes": (
                    ["New proceeding found"]
                    if index == 0
                    else ["Reply status changed"]
                ),
            }
        )

    it_runs = [
        {
            "id": "sample-sync-it-1",
            "job_id": "sample-sync-it-1",
            "module": "it",
            "started_at": iso(1, 30),
            "finished_at": iso(1, 22),
            "status": "completed",
            "year_label": AY_2025,
            "counts": {
                "clients": 3,
                "success": 2,
                "partial": 0,
                "empty": 0,
                "failed": 1,
                "updates": len(it_updates),
                "new_cases": 1,
                "updated_cases": max(len(it_updates) - 1, 0),
            },
            "clients": [
                {
                    "client_id": enterprise_id,
                    "name": "Sample Enterprises",
                    "pan_masked": _mask_pan("AABCP1234F"),
                    "outcome": "success",
                    "message": "2 cases checked, 2 updates found.",
                },
                {
                    "client_id": industries_id,
                    "name": "Sample Industries",
                    "pan_masked": _mask_pan("AAACP3456F"),
                    "outcome": "success",
                    "message": "1 case checked, no change.",
                },
                {
                    "client_id": trust_id,
                    "name": "Sample Trust",
                    "pan_masked": _mask_pan("AAACT5678G"),
                    "outcome": "failed",
                    "message": "Sign-in details could not be verified.",
                },
            ],
            "updates": it_updates,
            "errors": [
                {
                    "client_id": trust_id,
                    "name": "Sample Trust",
                    "message": "Sign-in details could not be verified.",
                }
            ],
            "successes": [
                {
                    "client_id": enterprise_id,
                    "name": "Sample Enterprises",
                    "message": "2 cases checked, 2 updates found.",
                },
                {
                    "client_id": industries_id,
                    "name": "Sample Industries",
                    "message": "1 case checked, no change.",
                },
            ],
        },
        {
            "id": "sample-sync-it-2",
            "job_id": "sample-sync-it-2",
            "module": "it",
            "started_at": iso(3, 60),
            "finished_at": iso(3, 55),
            "status": "stopped",
            "year_label": AY_2024,
            "counts": {
                "clients": 1,
                "success": 0,
                "partial": 0,
                "empty": 0,
                "failed": 0,
                "updates": 0,
                "new_cases": 0,
                "updated_cases": 0,
            },
            "clients": [],
            "updates": [],
            "errors": [],
            "successes": [],
        },
    ]
    gst_runs = [
        {
            "id": "sample-sync-gst-1",
            "job_id": "sample-sync-gst-1",
            "module": "gst",
            "started_at": iso(2, 40),
            "finished_at": iso(2, 32),
            "status": "completed",
            "year_label": AY_2025,
            "counts": {
                "clients": 2,
                "success": 2,
                "partial": 0,
                "empty": 0,
                "failed": 0,
                "updates": len(gst_updates),
                "new_cases": 1,
                "updated_cases": max(len(gst_updates) - 1, 0),
            },
            "clients": [
                {
                    "client_id": enterprise_id,
                    "name": "Sample Enterprises",
                    "pan_masked": _mask_pan("AABCP1234F"),
                    "outcome": "success",
                    "message": "3 cases checked, 2 updates found.",
                },
                {
                    "client_id": industries_id,
                    "name": "Sample Industries",
                    "pan_masked": _mask_pan("AAACP3456F"),
                    "outcome": "success",
                    "message": "3 cases checked, no change.",
                },
            ],
            "updates": gst_updates,
            "errors": [],
            "successes": [
                {
                    "client_id": enterprise_id,
                    "name": "Sample Enterprises",
                    "message": "3 cases checked, 2 updates found.",
                },
                {
                    "client_id": industries_id,
                    "name": "Sample Industries",
                    "message": "3 cases checked, no change.",
                },
            ],
        }
    ]
    vault.update_setting(
        "proceedings_web_sync_history",
        {"it": it_runs + kept("it"), "gst": gst_runs + kept("gst")},
    )


def seed_activity_logs(app_dir: Path) -> None:
    day = (TODAY - timedelta(days=1)).strftime("%Y-%m-%d")
    email_lines = [
        f"[{day} 09:15:00] {SEED_MARKER} Session started for sample firm",
        (
            f"[{day} 09:15:05] {SEED_MARKER} To: accounts@example.test | "
            "Subject: Your documents for AY 2025-26 | Client: Sample Enterprises | "
            "Attachments: 26AS_Sample.pdf, ITR-V_Sample.pdf"
        ),
        f"[{day} 09:15:06] {SEED_MARKER} SMTP accepted message for accounts@example.test",
        (
            f"[{day} 09:16:10] {SEED_MARKER} To: finance@example.test | "
            "Subject: GST documents for FY 2025-26 | Client: Sample Industries | "
            "Attachments: GSTR-3B_2025-26.json"
        ),
    ]
    app_lines = [
        f"{day} 09:00:00,000 INFO {SEED_MARKER} Web interface ready in sample demo mode.",
        (
            f"{day} 09:05:00,000 INFO {SEED_MARKER} Download job completed for "
            "Sample Enterprises (AY 2025-26)."
        ),
        (
            f"{day} 09:10:00,000 WARNING {SEED_MARKER} Sample Industries: "
            "one document pending, retry later."
        ),
        f"{day} 09:20:00,000 INFO {SEED_MARKER} Notice sync completed for 2 clients.",
    ]

    def replace_marked(path: Path, lines: list[str]) -> None:
        kept: list[str] = []
        if path.exists():
            try:
                kept = [
                    line
                    for line in path.read_text(
                        encoding="utf-8", errors="ignore"
                    ).splitlines()
                    if SEED_MARKER not in line
                ]
            except OSError:
                kept = []
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(kept + lines) + "\n", encoding="utf-8")

    replace_marked(app_dir / "email_log.txt", email_lines)
    replace_marked(app_dir / "app.log", app_lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Seed a vault and download folder with synthetic sample data."
    )
    parser.add_argument(
        "--vault",
        default=str(REPO_ROOT / "tax_vault.json"),
        help="Vault file to create or update (default: repo root tax_vault.json).",
    )
    parser.add_argument(
        "--download-root",
        default=str(REPO_ROOT / "Downloads-demo"),
        help="Sample download folder (default: repo root Downloads-demo).",
    )
    parser.add_argument(
        "--app-dir",
        default=str(REPO_ROOT),
        help="Folder for sample app.log and email_log.txt (default: repo root).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    vault_path = Path(args.vault).resolve()
    download_root = Path(args.download_root).resolve()
    app_dir = Path(args.app_dir).resolve()
    download_root.mkdir(parents=True, exist_ok=True)
    app_dir.mkdir(parents=True, exist_ok=True)

    vault = VaultManager(str(vault_path))
    clients = ensure_clients(vault)
    seed_settings(vault, download_root)
    seed_return_status(vault)
    seed_download_history(vault)

    for spec in CLIENTS:
        pan = spec["pan"]
        client = clients.get(pan)
        if not client:
            continue
        if spec.get("enable_income_tax"):
            write_it_documents(download_root, client, AY_2025, full=True)
            if pan in ("AABCP1234F", "AAACP3456F", "AAACT5678G"):
                write_it_documents(download_root, client, AY_2024, full=True)
            if pan in ("AABCP1234F", "AAACP3456F"):
                write_form168(download_root, client, "2026-27")
        if spec.get("enable_tds"):
            write_tds_documents(download_root, client)

    seed_eproc(download_root, clients)
    seed_gst_proceedings(download_root, clients)
    seed_gst_returns(download_root, clients)
    seed_litigation(vault, download_root, clients)
    seed_drafting(vault, download_root, clients)
    seed_sync_history(vault, download_root, clients)
    seed_activity_logs(app_dir)

    print(f"Sample vault ready: {vault_path}")
    print(f"Sample documents ready: {download_root}")
    print(f"Clients: {len(clients)}, drafts: 3, tribunal rows: 4, matters: 5")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
