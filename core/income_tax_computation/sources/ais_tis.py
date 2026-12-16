"""AIS (and optional TIS) reader adapter (F-147).

AIS is the encrypted JSON saved by the app; it is decrypted with the existing
``decrypt_ais_json`` and normalised to per-information-code figures plus
TDS/TCS lines. TIS is saved by the app as a PDF only — reading it needs a PDF
text-extraction dependency and is deliberately deferred (reported as a gap).
"""

from __future__ import annotations

from decimal import Decimal

from automation.ais_json_decryptor import decrypt_ais_json
from core.income_tax_computation.model import (
    AisData,
    Figure,
    SourceRef,
    TdsEntry,
    to_decimal,
)

AIS = "AIS"


def _l2(elem: dict) -> dict:
    l2 = elem.get("l2") or {}
    rows = l2.get("columnData") or []
    if not rows:
        return {}
    r = rows[0]
    return {
        "category": r[0] if len(r) > 0 else "",
        "info_code": r[1] if len(r) > 1 else "",
        "description": r[2] if len(r) > 2 else "",
        "source": r[3] if len(r) > 3 else "",
        "count": r[4] if len(r) > 4 else "",
        "amount": r[5] if len(r) > 5 else "",
    }


def _l1(elem: dict) -> tuple[list[str], list[list]]:
    l1 = elem.get("l1") or {}
    labels = l1.get("columnLabel") or []
    cols = [c.get("name", "") if isinstance(c, dict) else str(c) for c in labels]
    rows = l1.get("columnData") or []
    return cols, [row[:len(cols)] for row in rows if isinstance(row, list)]


def _split_source(raw: str) -> tuple[str, str]:
    """'NAME (TAN)' → (name, tan)."""
    if raw.endswith(")") and "(" in raw:
        index = raw.rfind("(")
        return raw[:index].strip(), raw[index + 1:-1].strip().upper()
    return raw.strip(), ""


def normalise_ais(data: dict) -> AisData:
    """Normalise a decrypted AIS JSON dict into ``AisData``."""
    out = AisData()
    meta = data.get("metadata") or {}
    out.pan = str(meta.get("loggedInPan") or "").strip().upper()
    if not out.pan:
        part_a = data.get("partA") or {}
        labels = part_a.get("columnLabel") or []
        values = part_a.get("columnData") or []
        for i, label in enumerate(labels):
            if "PAN" in str(label).upper() and i < len(values):
                out.pan = str(values[i] or "").strip().upper()
                break
    header_labels = (data.get("header") or {}).get("columnLabel") or []
    header_values = (data.get("header") or {}).get("columnData") or []
    for i, label in enumerate(header_labels):
        if "Financial" in str(label) and i < len(header_values):
            out.fy = str(header_values[i] or "").strip()
            break

    sections = (data.get("partB") or {}).get("sections") or []
    for section in sections:
        if not isinstance(section, dict):
            continue
        section_key = str(section.get("sectionKey") or "").strip()
        elements = section.get("elements") or []
        for elem in elements:
            if not isinstance(elem, dict):
                continue
            l2 = _l2(elem)
            info_code = str(l2.get("info_code") or elem.get("info_code") or "").strip()
            description = str(l2.get("description") or "").strip()
            amount = to_decimal(l2.get("amount"))
            if info_code or description:
                if amount is not None and (info_code or amount != 0):
                    label = f"{info_code} — {description}".strip(" —") or "AIS item"
                    out.records.append(Figure(
                        label=label,
                        amount=amount,
                        ref=SourceRef(AIS, f"Part B / {info_code or section_key}")))
            if section_key == "tdsTcs":
                _collect_tds_tcs(out, elem, l2, info_code, description)
    return out


def _collect_tds_tcs(out: AisData, elem: dict, l2: dict, info_code: str,
                     description: str) -> None:
    source_name, source_tan = _split_source(str(l2.get("source") or ""))
    cols, rows = _l1(elem)
    idx = {name: i for i, name in enumerate(cols)}

    def cell(row: list, *names) -> str:
        for name in names:
            i = idx.get(name)
            if i is not None and i < len(row) and str(row[i]).strip() != "":
                return str(row[i]).strip()
        return ""

    is_tcs = info_code.upper().startswith("TCS") or "tcs" in section_hint(info_code, description)
    if not rows:
        amount = to_decimal(l2.get("amount")) or Decimal("0")
        if amount <= 0:
            return
        entry = TdsEntry(
            kind="TCS" if is_tcs else "TDS_OTHER",
            tan=source_tan, name=source_name, section=info_code,
            claimed=amount, deducted=amount, source=AIS)
        (out.tcs_entries if is_tcs else out.tds_entries).append(entry)
        return

    for row in rows:
        tan = cell(row, "TAN") or source_tan
        name = source_name or cell(row, "Deductor / Source")
        info = cell(row, "Info Code") or info_code
        if is_tcs:
            amount = to_decimal(cell(row, "Tax Collected", "TDS/TCS Deducted"))
        else:
            amount = to_decimal(cell(row, "TDS Deducted", "TDS/TCS Deducted",
                                     "Tax Collected"))
        if amount is None or amount <= 0:
            continue
        section = info or description
        entry = TdsEntry(
            kind="TCS" if is_tcs else ("TDS_SALARY" if "SAL" in info.upper() else "TDS_OTHER"),
            tan=tan, name=name, section=section,
            claimed=amount, deducted=amount, source=AIS)
        (out.tcs_entries if is_tcs else out.tds_entries).append(entry)


def section_hint(info_code: str, description: str) -> str:
    return f"{info_code} {description}"


def parse_ais_json(path: str, pan: str, dob: str) -> AisData:
    """Decrypt and normalise one AIS JSON file."""
    data = decrypt_ais_json(path, pan, dob)
    return normalise_ais(data)
