"""Form 26AS / Form 168 reader adapter (F-147).

Thin adapter over ``automation.as26_converter._parse`` and ``PART_META``. The
existing parser already understands both the Form 26AS and Form 168 TXT
layouts (including the ``Section Code`` header and X(a)/X(b) sub-parts), so the
same code serves both; ``kind`` only labels the source.
"""

from __future__ import annotations

from decimal import Decimal

from automation.as26_converter import PART_META, _parse
from core.income_tax_computation.model import (
    Figure,
    SourceRef,
    StatementData,
    TdsEntry,
    money,
    to_decimal,
)

#: Parts whose rows are TDS credits (by roman numeral in this parser).
_TDS_PARTS = ("I", "II", "III", "IV", "V", "XI")
_TCS_PARTS = ("VI",)

_NAME_KEYS = ("Name of Deductor", "Name of Collector", "Name of Buyer",
              "Name of Deductee")
_TAN_KEYS = ("TAN of Deductor", "TAN of Collector", "PAN of Buyer",
             "PAN of Deductor", "PAN of Deductee")
_TDS_TOTAL_KEYS = ("Total Tax Deducted(Rs.)", "Total Tax Collected(Rs.)",
                   "Total TDS Deposited(Rs.)", "Total TCS Deposited(Rs.)",
                   "Total Tax Amount(Rs.)", "Total Amount Paid / Credited(Rs.)",
                   "Total Amount Paid / Debited(Rs.)")


def _first(row: dict, keys) -> str:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def _detail_amount(detail: dict, is_tcs: bool) -> Decimal:
    for key in ("Tax Deducted(Rs.)", "Tax Collected(Rs.)", "TDS Deposited(Rs.)",
                "TCS Deposited(Rs.)", "Total Tax Amount(Rs.)",
                "Amount Paid / Credited(Rs.)"):
        amount = to_decimal(detail.get(key))
        if amount is not None:
            return amount
    return Decimal("0")


def _summary_amount(row: dict, is_tcs: bool) -> Decimal:
    for key in ("Total Tax Deducted(Rs.)", "Total Tax Collected(Rs.)",
                "Total TDS Deposited(Rs.)", "Total TCS Deposited(Rs.)",
                "Total Tax Amount(Rs.)", "Total Amount Paid / Credited(Rs.)",
                "Total Amount Paid / Debited(Rs.)"):
        amount = to_decimal(row.get(key))
        if amount is not None:
            return amount
    return Decimal("0")


def normalise_statement(parsed: dict, kind: str = "26AS") -> StatementData:
    """Turn the output of ``as26_converter._parse`` into ``StatementData``."""
    header = parsed.get("header") or {}
    parts = parsed.get("parts") or {}
    out = StatementData(
        kind=kind,
        pan=str(header.get("Permanent Account Number (PAN)") or "").strip().upper(),
        name=str(header.get("Name of Assessee") or "").strip(),
    )
    location_prefix = kind

    for roman, pdata in parts.items():
        if not isinstance(pdata, dict) or pdata.get("empty"):
            continue
        if roman in ("X_A", "X_B"):
            out.gaps.append(
                f"{location_prefix} Part-{roman} (defaults / demands) is not part of "
                "the credit reconciliation")
            continue
        if roman == "VII":
            for row in pdata.get("rows") or []:
                amount = to_decimal(row.get("Amount of Refund(Rs.)"))
                if amount is not None and amount > 0:
                    nature = str(row.get("Nature of Refund") or "Refund").strip()
                    out.refunds.append(Figure(
                        label=f"Refund — {nature}", amount=amount,
                        ref=SourceRef(location_prefix, f"Part-{roman}")))
            continue

        is_tcs = roman in _TCS_PARTS
        if roman not in _TDS_PARTS and not is_tcs:
            continue

        for row in pdata.get("rows") or []:
            if not isinstance(row, dict):
                continue
            name = _first(row, _NAME_KEYS)
            tan = _first(row, _TAN_KEYS).upper()
            details = [d for d in (row.get("_details") or []) if isinstance(d, dict)]
            if details:
                by_section: dict[str, Decimal] = {}
                for detail in details:
                    section = str(detail.get("Section") or "").strip()
                    amount = _detail_amount(detail, is_tcs)
                    if amount == 0 and section == "":
                        continue
                    by_section[section] = by_section.get(section, Decimal("0")) + amount
                for section, amount in by_section.items():
                    if amount <= 0:
                        continue
                    if is_tcs:
                        out.tcs_entries.append(TdsEntry(
                            kind="TCS", tan=tan, name=name, section=section or "206C",
                            claimed=amount, deducted=amount, source=location_prefix))
                    else:
                        out.tds_entries.append(TdsEntry(
                            kind="TDS_SALARY" if section == "192" else "TDS_OTHER",
                            tan=tan, name=name, section=section, claimed=amount,
                            deducted=amount, source=location_prefix))
            else:
                amount = _summary_amount(row, is_tcs)
                if amount <= 0:
                    continue
                if is_tcs:
                    out.tcs_entries.append(TdsEntry(
                        kind="TCS", tan=tan, name=name, section="206C",
                        claimed=amount, deducted=amount, source=location_prefix))
                else:
                    out.tds_entries.append(TdsEntry(
                        kind="TDS_OTHER", tan=tan, name=name, section="",
                        claimed=amount, deducted=amount, source=location_prefix))

    return out


def parse_statement(path: str, kind: str = "26AS") -> StatementData:
    """Parse a downloaded 26AS / 168 TXT file into ``StatementData``."""
    parsed = _parse(path)
    return normalise_statement(parsed, kind=kind)
