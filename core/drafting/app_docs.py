"""Pull related app documents for a draft case (Qt-free).

The Drafting workspace already pulls the documents attached to a case's
proceeding folder (notices, replies, orders, attachments).  This module adds
the *rest of the app*: client-year returns, annual statements, challans,
intimations, filed forms and GST returns / ledgers / reconciliation reports
that belong to the same client and the same financial/assessment year as the
case.

Collection rules
----------------
* Only the client folder(s) matching the case client's PAN / GST username /
  GSTIN are scanned (never another client's folder).
* Income Tax year folders (``AY_YYYY_YY`` / ``TY_YYYY_YY``) matching the case
  year are scanned recursively (e-Proceedings is handled by the case scanner).
* Client-level ``Filed IT Forms/<Form>/<year>/`` files are included only for a
  matching year.
* ``GST-Returns/<FY>/``, ``GST-Ledgers/<FY>/`` and ``GST-Reports/<FY>/`` are
  included for the case's related FY (AY - 1 for Income Tax; the case's own
  period/FY for GST, falling back to the issue-date FY and the previous FY).
* Internal files (``_meta.json``, ``_index.json``, hidden/temp files) are
  skipped.

Returned dictionaries use the same unified shape as
:mod:`core.drafting.sources` so the Drafting table, viewer, search index and
AI grounding read them without special cases.
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime

from core.drafting.sources import (
    _field,
    _make_document,
    _relative_path,
    _stable_document_id,
    _scan_gst_model,
    classify_file,
)

__all__ = ["collect_app_documents", "year_context"]

_YEAR_RE = re.compile(
    r"\b(?:(AY|TY|FY)\s*)?(20\d{2}|\d{2})\s*[-_/]\s*(\d{2,4})\b", re.I)
_DATE_RE = re.compile(r"(?<!\d)(\d{2})[-_/]?(\d{2})[-_/]?(20\d{2})(?!\d)")
_ISO_DATE_RE = re.compile(r"(20\d{2})(\d{2})(\d{2})-(\d{2})(\d{2})")
_EXT_FORM_RE = re.compile(r"form[_\s-]*([0-9A-Za-z]+(?:[-_][0-9A-Za-z]+)*)",
                          re.I)


def _year_end(value: str) -> str:
    digits = re.sub(r"\D", "", str(value or ""))
    return digits[-2:] if len(digits) >= 2 else ""


def _valid_year(start: int, end_part: str) -> str:
    """Return ``YYYY-YY`` when *end_part* is the consecutive year, else ''."""
    end2 = _year_end(end_part)
    if not end2:
        return ""
    if end2 != f"{(start + 1) % 100:02d}":
        return ""
    return f"{start}-{end2}"


def _prev_year(year: str) -> str:
    match = re.match(r"^(\d{4})-(\d{2})$", year or "")
    if not match:
        return ""
    start = int(match.group(1)) - 1
    return f"{start}-{start + 1 - 2000:02d}"


def _next_year(year: str) -> str:
    match = re.match(r"^(\d{4})-(\d{2})$", year or "")
    if not match:
        return ""
    start = int(match.group(1)) + 1
    return f"{start}-{(start + 1) % 100:02d}"


def _parse_years(text: str) -> list[tuple[str, str]]:
    """Extract ``(label, YYYY-YY)`` year tokens from free text."""
    out: list[tuple[str, str]] = []
    for match in _YEAR_RE.finditer(str(text or "")):
        label = (match.group(1) or "").upper()
        raw_start = match.group(2)
        if len(raw_start) == 2:
            start = 2000 + int(raw_start)
        else:
            start = int(raw_start)
        if not (2000 <= start <= 2099):
            continue
        year = _valid_year(start, match.group(3))
        if year:
            out.append((label, year))
    return out


def _fy_for_date(value) -> str:
    """Financial year (April-March) for a date/ date string."""
    parsed = value if isinstance(value, (date, datetime)) else None
    if parsed is None and value:
        text = str(value).strip()
        for fmt in ("%d-%b-%Y", "%d %b %Y", "%d-%m-%Y", "%d/%m/%Y",
                    "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return ""
    year = parsed.year if isinstance(parsed, datetime) else parsed.year
    if isinstance(parsed, datetime):
        month = parsed.month
    else:
        month = getattr(parsed, "month", 0)
    start = year if month >= 4 else year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def _year_from_name(name: str) -> str:
    """Read a year folder/file segment like ``AY_2025_26`` / ``2024-25``."""
    text = str(name or "").replace("_", "-")
    match = re.search(r"(20\d{2})-(\d{2,4})", text)
    if match:
        return _valid_year(int(match.group(1)), match.group(2))
    return ""


def _matches_year(name: str, years: set[str]) -> bool:
    if not years:
        return False
    year = _year_from_name(name)
    return bool(year and year in years)


def _identity_keys(case, assessees) -> tuple[set[str], str]:
    keys: set[str] = set()
    pan = str(_field(case, "client_pan", "") or "").strip().upper()
    if pan:
        keys.add(pan)
    name = str(_field(case, "client_name", "") or "").strip()
    name_low = name.lower()
    matched = False
    for assessee in assessees or []:
        if not isinstance(assessee, dict):
            continue
        af = {
            str(assessee.get(key) or "").strip().upper()
            for key in ("pan", "gst_username", "gstin", "tan")
            if str(assessee.get(key) or "").strip()
        }
        if pan and pan in af:
            keys |= af
            matched = True
    if not matched and name_low:
        for assessee in assessees or []:
            if not isinstance(assessee, dict):
                continue
            if str(assessee.get("name") or "").strip().lower() == name_low:
                keys |= {
                    str(assessee.get(key) or "").strip().upper()
                    for key in ("pan", "gst_username", "gstin", "tan")
                    if str(assessee.get(key) or "").strip()
                }
    return keys, name_low


def _client_folders(root: str, identities: set[str], client_name: str) -> list[str]:
    if not root or not os.path.isdir(root):
        return []
    out: list[str] = []
    try:
        entries = sorted(os.listdir(root))
    except OSError:
        return []
    root_base = os.path.basename(os.path.normpath(root))
    if "-" in root_base:
        ident = root_base.split("-", 1)[0].strip().upper()
        if ident and ident in identities:
            out.append(root)
            return out
    for entry in entries:
        if entry.startswith((".", "_")):
            continue
        path = os.path.join(root, entry)
        if not os.path.isdir(path):
            continue
        ident, sep, folder_name = entry.partition("-")
        if sep:
            if ident.strip().upper() in identities:
                out.append(path)
            elif (not identities and client_name
                  and folder_name.strip().lower() == client_name):
                out.append(path)
    return out


def _model_extra_text(case, root: str, assessees) -> list[str]:
    """Case fields from the module model that may carry the tax period/FY."""
    module = str(_field(case, "module", "") or "").lower()
    native_id = str(_field(case, "native_id", "") or "")
    texts: list[str] = []
    if module != "gst" or not native_id:
        return texts
    try:
        model_case = _scan_gst_model(root, assessees, native_id)
    except Exception:
        model_case = None
    if model_case is None:
        return texts
    for attr in ("description", "notice_type", "section", "issued", "due",
                 "period_from", "period_to", "order_date", "reply_due_date",
                 "case_type_name", "trade_name"):
        value = getattr(model_case, attr, "") or ""
        if value:
            texts.append(str(value))
    try:
        details = getattr(model_case, "details", None)
        siblings = getattr(model_case, "chains", None) or []
        for sibling in siblings:
            if sibling is model_case:
                continue
            for attr in ("description", "period_from", "period_to", "issued"):
                value = getattr(sibling, attr, "") or ""
                if value:
                    texts.append(str(value))
            sib_details = getattr(sibling, "details", None)
            if sib_details:
                details = list(details or []) + list(sib_details)
        if details:
            texts.append(json.dumps(details, ensure_ascii=False, default=str))
    except Exception:
        pass
    return texts


def year_context(case, root: str = "", assessees=None) -> dict:
    """Return ``{'it_years': set, 'fy_years': set, 'all_years': set}``.

    ``it_years`` are year values used by Income Tax year folders
    (``AY_2025_26`` -> ``2025-26``), ``fy_years`` are financial-year values
    used by GST return/report folders (``2024-25``).
    """
    module = str(_field(case, "module", "") or "").lower()
    fields = [str(_field(case, "assessment_year", "") or ""),
              str(_field(case, "title", "") or "")]
    model_texts = _model_extra_text(case, root, assessees)
    parsed: list[tuple[str, str]] = []
    for text in fields + model_texts:
        parsed.extend(_parse_years(text))

    it_years: set[str] = set()
    fy_years: set[str] = set()
    for label, year in parsed:
        if module == "gst":
            if label == "AY":
                it_years.add(year)
                prev = _prev_year(year)
                if prev:
                    fy_years.add(prev)
            elif label == "FY":
                fy_years.add(year)
                nxt = _next_year(year)
                if nxt:
                    it_years.add(nxt)
            elif label == "TY":
                it_years.add(year)
                fy_years.add(year)
            else:
                # GST model period fields carry bare FY values like 2024-25.
                fy_years.add(year)
                nxt = _next_year(year)
                if nxt:
                    it_years.add(nxt)
        else:
            if label == "TY":
                it_years.add(year)
                fy_years.add(year)
            elif label == "FY":
                fy_years.add(year)
                nxt = _next_year(year)
                if nxt:
                    it_years.add(nxt)
            else:  # AY or bare year (IT assessment-year convention)
                it_years.add(year)
                prev = _prev_year(year)
                if prev:
                    fy_years.add(prev)

    if not it_years and not fy_years:
        issued = _field(case, "issued_date", None) or _field(case, "issued", "")
        fy = _fy_for_date(issued)
        if fy:
            fy_years.add(fy)
            prev = _prev_year(fy)
            if prev:
                fy_years.add(prev)
            nxt = _next_year(fy)
            if nxt:
                it_years.add(nxt)
    if it_years and not fy_years:
        for year in list(it_years):
            prev = _prev_year(year)
            if prev:
                fy_years.add(prev)
    if fy_years and not it_years:
        for year in list(fy_years):
            nxt = _next_year(year)
            if nxt:
                it_years.add(nxt)
    return {
        "it_years": it_years,
        "fy_years": fy_years,
        "all_years": it_years | fy_years,
    }

def _skip_file(name: str) -> bool:
    low = name.lower()
    if not low or low.startswith((".", "_")):
        return True
    if low in {".ds_store", "thumbs.db", "desktop.ini"}:
        return True
    if low.startswith("~$"):
        return True
    return low.endswith((".tmp", ".part", ".partial", ".crdownload"))


def _skip_dir(name: str) -> bool:
    low = name.lower()
    if low.startswith((".", "_")):
        return True
    return low in {"e-proceedings", "gst-proceedings", "gst_proceedings"}


def _walk_files(folder: str, skip_dirs: set[str] | None = None):
    skip = {d.lower() for d in (skip_dirs or set())}
    for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames
            if not d.startswith((".", "_")) and d.lower() not in skip)
        for name in sorted(filenames):
            if not _skip_file(name):
                yield os.path.join(dirpath, name)


def _ext(filename: str) -> str:
    return os.path.splitext(filename)[1].lstrip(".").upper() or "FILE"


def _stem(filename: str) -> str:
    return os.path.splitext(filename)[0]


def _pretty_gst_code(code: str) -> str:
    raw = str(code or "").strip()
    upper = raw.upper().replace("_", "").replace("-", "")
    known = {
        "GSTR1": "GSTR-1", "GSTR1A": "GSTR-1A", "GSTR2A": "GSTR-2A",
        "GSTR2B": "GSTR-2B", "GSTR3B": "GSTR-3B", "GSTR4": "GSTR-4",
        "GSTR5": "GSTR-5", "GSTR6": "GSTR-6", "GSTR7": "GSTR-7",
        "GSTR8": "GSTR-8", "GSTR9": "GSTR-9", "GSTR9C": "GSTR-9C",
        "GSTR10": "GSTR-10", "GSTR11": "GSTR-11", "ITC04": "ITC-04",
        "CASH": "Cash Ledger", "CREDIT": "Credit Ledger",
        "LIABILITY": "Liability Ledger", "PMT06": "PMT-06",
        "RETURN": "Return", "LEDGER": "Ledger",
    }
    if upper in known:
        return known[upper]
    return raw.replace("_", " ").replace("-", " ").strip() or "GST"


def _date_from_text(text: str) -> str:
    raw = str(text or "")
    iso = _ISO_DATE_RE.search(raw)
    if iso:
        try:
            parsed = date(int(iso.group(1)), int(iso.group(2)),
                          int(iso.group(3)))
            return parsed.strftime("%d-%b-%Y")
        except ValueError:
            pass
    for match in _DATE_RE.finditer(raw):
        day, month, year = (int(match.group(1)), int(match.group(2)),
                            int(match.group(3)))
        if not (2000 <= year <= 2099):
            continue
        try:
            parsed = date(year, month, day)
        except ValueError:
            continue
        return parsed.strftime("%d-%b-%Y")
    return ""


_DOC_TYPE_LABELS = {
    "26as_pdf": ("26as", "Form 26AS (PDF)"),
    "26as_xlsx": ("26as", "Form 26AS (Excel)"),
    "168_itd_xlsx": ("168", "Form 168 — ITD Excel"),
    "168_pdf": ("168", "Form 168 (PDF)"),
    "168_xlsx": ("168", "Form 168 (Excel)"),
    "ais_pdf": ("ais", "AIS (PDF)"),
    "ais_xlsx": ("ais", "AIS (Excel)"),
    "tis_pdf": ("tis", "TIS (PDF)"),
    "itr_form": ("itr", "ITR Form"),
    "itr_receipt": ("itr", "ITR Receipt"),
    "itr_v": ("itr", "ITR-V"),
    "itr_json": ("itr", "ITR JSON"),
    "itr_status_xlsx": ("itr", "ITR Status"),
    "intimation": ("intim", "Intimation Order"),
    "challan_paid_pdf": ("challan", "Tax Challan (Paid)"),
    "challan_payable_pdf": ("challan", "Tax Challan (Payable)"),
    "e_proceedings_pdf": ("notice", "e-Proceedings Document"),
}


def _classify(rel_parts: list[str], filename: str) -> tuple[str, str]:
    """Return ``(kind, title)`` for one related app file."""
    upper = filename.upper()
    ext = _ext(filename)
    path_low = "/".join(rel_parts).lower()
    filename_low = filename.lower()

    try:
        from automation.doc_types import match_doc_type
        doc_type = match_doc_type(upper)
    except Exception:
        doc_type = None
    if doc_type and doc_type.get("key") in _DOC_TYPE_LABELS:
        return _DOC_TYPE_LABELS[doc_type["key"]]

    if "itr returns" in path_low or "itr-returns" in path_low:
        if upper.endswith(".JSON") or "-ITR-" in upper and ".JSON" in upper:
            return "itr", "ITR JSON"
        if "ITR-STATUS" in upper:
            return "itr", "ITR Status"
        if "ITR-V" in upper or "ITRV" in upper:
            return "itr", "ITR-V"
        if "RECEIPT" in upper:
            return "itr", "ITR Receipt"
        if "FORM" in upper or "ITR" in upper:
            return "itr", "ITR Form"
        return "itr", f"ITR Document ({ext})"
    if "/26as" in f"/{path_low}" or "26as" in filename_low:
        return "26as", f"Form 26AS ({ext})"
    if "/168" in f"/{path_low}" or re.search(r"(^|[-_])168([-_.]|$)",
                                             filename_low):
        return "168", f"Form 168 ({ext})"
    if "ais-tis" in path_low:
        if "TIS" in upper and "AIS" not in upper:
            return "tis", f"TIS ({ext})"
        if "TIS" in upper and "AIS" in upper:
            return "tis", f"AIS / TIS ({ext})"
        return "ais", f"AIS ({ext})"
    if "intimation" in path_low or "intimation" in filename_low:
        return "intim", "Intimation Order"
    if "filed it forms" in path_low:
        match = _EXT_FORM_RE.search(filename)
        if match:
            code = match.group(1).replace("_", "-").upper()
            return "form", f"Filed Form {code} ({ext})"
        # Fall back to the form folder name.
        parts = [p for p in rel_parts if p]
        if len(parts) >= 2:
            folder = parts[-2] if not re.match(r"^(AY|FY|TY)", parts[-2], re.I) else (
                parts[-3] if len(parts) >= 3 else parts[-2])
            if folder and "filed it forms" not in folder.lower():
                return "form", f"Filed Form {folder} ({ext})"
        return "form", f"Filed IT Form ({ext})"
    if "gst-returns" in path_low or "gst_returns" in path_low:
        parts = _parts_after(rel_parts, ("gst-returns", "gst_returns"))
        code = parts[0] if parts else ""
        return "return", f"{_pretty_gst_code(code)} ({ext})"
    if "gst-ledgers" in path_low:
        parts = _parts_after(rel_parts, ("gst-ledgers",))
        code = parts[0] if parts else ""
        return "ledger", f"{_pretty_gst_code(code)} ({ext})"
    if "gst-reports" in path_low:
        code = filename.split("_", 1)[0] if "_" in filename else _stem(filename)
        return "report", f"GST Report — {_pretty_gst_code(code)} ({ext})"
    if "challan" in path_low or "challan" in filename_low:
        if "payable" in path_low:
            return "challan", f"Tax Challan (Payable) — {ext}"
        if "paid" in path_low:
            return "challan", f"Tax Challan (Paid) — {ext}"
        return "challan", f"Tax Challan ({ext})"
    if "computation" in path_low or "computation" in filename_low:
        return "report", f"Computation of Income ({ext})"
    if "attachment" in path_low:
        return "attach", _stem(filename)
    if "reply" in filename_low or "response" in filename_low:
        return "reply", _stem(filename)
    if "notice" in filename_low:
        return "notice", _stem(filename)
    if "order" in filename_low:
        return "order", _stem(filename)

    low_ext = ext.lower()
    kind_map = {
        "pdf": "pdf", "xlsx": "sheet", "xls": "sheet", "ods": "sheet",
        "json": "json", "csv": "csv", "txt": "text", "html": "html",
        "htm": "html", "doc": "doc", "docx": "doc", "rtf": "doc",
        "png": "image", "jpg": "image", "jpeg": "image", "tif": "image",
        "tiff": "image", "webp": "image",
    }
    return kind_map.get(low_ext, classify_file(filename)), _stem(filename)


def _parts_after(rel_parts: list[str], markers: tuple[str, ...]) -> list[str]:
    lowered = [p.lower() for p in rel_parts]
    for marker in markers:
        if marker in lowered:
            idx = lowered.index(marker) + 1
            rest = [p for p in rel_parts[idx:] if p]
            # Skip the FY folder segment; return the category/file parts.
            if rest and _year_from_name(rest[0]):
                rest = rest[1:]
            return rest
    return []


def _source_for(rel_parts: list[str]) -> str:
    path_low = "/".join(rel_parts).lower()
    if "gst-returns" in path_low:
        return "app-gst-returns"
    if "gst-ledgers" in path_low:
        return "app-gst-ledgers"
    if "gst-reports" in path_low:
        return "app-gst-reports"
    if "filed it forms" in path_low:
        return "app-filed-forms"
    if any(p.startswith(("AY_", "TY_", "FY_")) for p in rel_parts) or any(
            _year_from_name(p) for p in rel_parts):
        return "app-year-folder"
    return "app-folder"


def _make_app_doc(case, root: str, path: str, *, include_pages: bool) -> dict:
    filename = os.path.basename(path)
    relative = _relative_path(os.path.abspath(path), root)
    rel_parts = relative.replace("\\", "/").split("/")[:-1]
    kind, title = _classify(rel_parts, filename)
    issued = _date_from_text(filename)
    if not issued:
        # Filing folders like Original-24072026-... carry the date.
        parent = os.path.basename(os.path.dirname(path))
        issued = _date_from_text(parent)
    case_uid = str(_field(case, "uid", "") or "")
    module = str(_field(case, "module", "") or "")
    native_id = str(_field(case, "native_id", "") or "")
    document = _make_document(
        case_uid=case_uid,
        module=module,
        native_id=native_id,
        doc_id="",
        kind=kind,
        title=title,
        section="",
        issued=issued,
        path=path,
        relative_path=relative,
        source=_source_for(rel_parts),
        include_pages=include_pages,
    )
    identity = f"app|{os.path.normcase(os.path.normpath(os.path.abspath(path)))}"
    document["id"] = _stable_document_id(case_uid, identity)
    return document


def _scan_folder_docs(case, root, folder, *, include_pages, existing_paths,
                      year_filter=None, skip_dirs=None):
    out = []
    for path in _walk_files(folder, skip_dirs=skip_dirs):
        abs_path = os.path.abspath(path)
        key = os.path.normcase(abs_path)
        if key in existing_paths:
            continue
        if year_filter is not None:
            rel = os.path.relpath(abs_path, folder).replace(os.sep, "/")
            parts = rel.split("/")[:-1]
            if not any(_matches_year(part, year_filter) for part in parts):
                continue
        existing_paths.add(key)
        out.append(_make_app_doc(case, root, abs_path,
                                 include_pages=include_pages))
    return out


def collect_app_documents(case, root, assessees=None, *,
                          include_pages: bool = True) -> list[dict]:
    """Collect related app documents for *case* (returns, reports, challans…)."""
    if case is None:
        return []
    try:
        root_str = os.fspath(root) if root not in (None, "") else ""
    except (TypeError, ValueError):
        root_str = ""
    if not root_str or not os.path.isdir(root_str):
        return []
    root_abs = os.path.abspath(root_str)

    ctx = year_context(case, root_abs, assessees)
    it_years = ctx["it_years"]
    fy_years = ctx["fy_years"]
    all_years = ctx["all_years"]
    identities, client_name = _identity_keys(case, assessees)
    folders = _client_folders(root_abs, identities, client_name)
    if not folders:
        return []

    seen: set[str] = set()
    out: list[dict] = []

    def add_folder(folder, *, year_filter=None, skip_dirs=None):
        out.extend(_scan_folder_docs(
            case, root_abs, folder, include_pages=include_pages,
            existing_paths=seen, year_filter=year_filter,
            skip_dirs=skip_dirs))

    for client_dir in folders:
        try:
            children = sorted(os.listdir(client_dir))
        except OSError:
            continue
        for name in children:
            if name.startswith((".", "_")):
                continue
            path = os.path.join(client_dir, name)
            low = name.lower()
            if os.path.isfile(path):
                # Loose file directly under the client folder: only when its
                # name carries a matching year.
                if _matches_year(name, all_years) and not _skip_file(name):
                    key = os.path.normcase(os.path.abspath(path))
                    if key not in seen:
                        seen.add(key)
                        out.append(_make_app_doc(
                            case, root_abs, os.path.abspath(path),
                            include_pages=include_pages))
                continue
            if not os.path.isdir(path):
                continue
            if low in {"e-proceedings", "gst-proceedings", "gst_proceedings"}:
                # Case/proceeding documents are collected by the case scanner.
                continue
            if low == "filed it forms":
                if all_years:
                    add_folder(path, year_filter=all_years)
                continue
            if low in {"gst-returns", "gst-ledgers", "gst-reports"}:
                if not fy_years:
                    continue
                try:
                    fy_dirs = sorted(os.listdir(path))
                except OSError:
                    continue
                for fy_name in fy_dirs:
                    fy_path = os.path.join(path, fy_name)
                    if not os.path.isdir(fy_path) or fy_name.startswith((".", "_")):
                        continue
                    if _matches_year(fy_name, fy_years):
                        add_folder(fy_path)
                continue
            if re.match(r"^(AY|TY|FY)[_-]?20\d{2}", name, re.I):
                year = _year_from_name(name)
                if year and year in it_years:
                    add_folder(path, skip_dirs={"e-proceedings"})
                continue
            if _matches_year(name, all_years):
                add_folder(path, skip_dirs={"e-proceedings",
                                            "gst-proceedings"})
    return out
