"""Find the three source documents for one client + AY (F-147).

Reads only the local folder layout the downloaders already use:

    <ay_dir>/ITR Returns/<filing>/<...>-ITR-*.json
    <ay_dir>/26AS/<...>26AS-<AY with _>.txt
    <ay_dir>/168/<...>168-<TY with _>.txt
    <ay_dir>/AIS-TIS/[Raw JSON/]<...>AIS-<FY with _>.json
    <ay_dir>/AIS-TIS/<...>TIS-<FY with _>.pdf

Never raises on a missing folder: what was not found is recorded in
``Coverage.gaps`` so the UI can offer to download it.
"""

from __future__ import annotations

import os
import re
from datetime import datetime

from core.income_tax_computation.model import Coverage


def ay_to_fy(ay: str) -> str:
    """'2024-25' → '2023-24'."""
    match = re.match(r"(\d{4})-(\d{2})", ay or "")
    if not match:
        return ""
    start = int(match.group(1))
    return f"{start - 1}-{str(start)[-2:]}"


def _underscore(value: str) -> str:
    return (value or "").replace("-", "_")


def _walk(root: str):
    if not os.path.isdir(root):
        return
    for base, _dirs, files in os.walk(root):
        for name in files:
            yield os.path.join(base, name)


def _latest(paths: list[str]) -> str | None:
    if not paths:
        return None
    return max(paths, key=lambda p: (os.path.getmtime(p), p))


def _find_itr_json(ay_dir: str) -> list[str]:
    root = os.path.join(ay_dir, "ITR Returns")
    found = []
    for path in _walk(root):
        upper = os.path.basename(path).upper()
        if upper.endswith(".JSON") and "-ITR-" in upper:
            found.append(path)
    return sorted(found, key=lambda p: (os.path.getmtime(p), p))


def _find_statement(ay_dir: str, ay: str) -> tuple[str | None, str]:
    ay_us = _underscore(ay)
    for sub, prefix, kind in (("26AS", "26AS", "26AS"), ("168", "168", "168")):
        folder = os.path.join(ay_dir, sub)
        for path in _walk(folder):
            upper = os.path.basename(path).upper()
            if upper.endswith(".TXT") and f"{prefix}-" in upper:
                if ay_us and ay_us in upper:
                    return path, kind
        # fall back to any TXT of that kind in the right folder
        candidates = [p for p in _walk(folder)
                      if os.path.basename(p).upper().endswith(".TXT")]
        if candidates:
            return _latest(candidates), kind
    return None, ""


def _find_ais(ay_dir: str, ay: str) -> tuple[str | None, str | None]:
    folder = os.path.join(ay_dir, "AIS-TIS")
    fy_us = _underscore(ay_to_fy(ay))
    ais_json = []
    tis_pdf = []
    for path in _walk(folder):
        base = os.path.basename(path)
        upper = base.upper()
        if upper.endswith(".JSON") and "AIS" in upper and not upper.endswith("_DECRYPTED.JSON"):
            ais_json.append(path)
        elif upper.endswith(".PDF") and "TIS" in upper:
            tis_pdf.append(path)
    ais_choice = None
    if ais_json:
        matching = [p for p in ais_json if fy_us and fy_us in os.path.basename(p).upper()]
        ais_choice = _latest(matching or ais_json)
    tis_choice = None
    if tis_pdf:
        matching = [p for p in tis_pdf if fy_us and fy_us in os.path.basename(p).upper()]
        tis_choice = _latest(matching or tis_pdf)
    return ais_choice, tis_choice


def find_sources(ay_dir: str, ay: str) -> Coverage:
    """Locate the ITR JSON, 26AS/168 TXT and AIS/TIS for one AY folder."""
    coverage = Coverage()
    filings = _find_itr_json(ay_dir)
    coverage.itr_filings = [os.path.basename(os.path.dirname(p)) or os.path.basename(p)
                            for p in filings]
    coverage.itr_json = _latest(filings)
    statement, kind = _find_statement(ay_dir, ay)
    coverage.annual_statement = statement
    coverage.annual_statement_kind = kind
    coverage.ais, coverage.tis = _find_ais(ay_dir, ay)

    if not coverage.itr_json:
        coverage.gaps.append("ITR JSON not found in ITR Returns")
    if not coverage.annual_statement:
        coverage.gaps.append("Form 26AS / Form 168 TXT not found")
    if not coverage.ais:
        coverage.gaps.append("AIS JSON not found in AIS-TIS")
    if coverage.tis:
        coverage.gaps.append(
            "TIS is available only as PDF — TIS figures are not read in v1")
    return coverage


def describe_coverage(coverage: Coverage) -> str:
    """One plain-language line for the coverage strip."""
    parts = []
    if coverage.itr_json:
        count = len(coverage.itr_filings)
        extra = f" ({count} filings)" if count > 1 else ""
        parts.append(f"ITR JSON: found{extra}")
    else:
        parts.append("ITR JSON: missing")
    if coverage.annual_statement:
        parts.append(f"{coverage.annual_statement_kind or '26AS'}: found")
    else:
        parts.append("26AS/168: missing")
    parts.append("AIS: found" if coverage.ais else "AIS: missing")
    return " · ".join(parts)
