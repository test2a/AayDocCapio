"""Reconciliation of ITR claimed credits against 26AS/168 and AIS (F-147).

TDS/TCS is matched on ``(TAN, section)`` with a small rounding tolerance; when
the statement has only deductor totals (no section rows) the match falls back
to the TAN alone. AIS TDS/TCS information codes are compared against the
statement totals as a second check.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from core.income_tax_computation.model import (
    DIFFERS,
    IN_ITR_NOT_IN_SOURCE,
    IN_SOURCE_NOT_IN_ITR,
    MATCHED,
    ROUNDING_TOLERANCE,
    AisData,
    FlagRow,
    ReturnData,
    StatementData,
    TdsEntry,
)

#: ITR JSON uses short codes for some sections (e.g. '4-IA' = 194I(a)).
_SECTION_CODES = {
    "92A": "192", "92B": "192", "92C": "192",
    "192A": "192A", "193": "193", "194": "194",
    "94A": "194A", "94B": "194B", "94BA": "194BA", "4BB": "194BB",
    "94C": "194C", "94D": "194D", "4DA": "194DA", "94E": "194E",
    "4EE": "194EE", "4F": "194F", "4G": "194G", "4H": "194H",
    "4-IA": "194I", "4-IB": "194I", "4IA": "194IA", "4IB": "194IB",
    "4IC": "194IC", "4J": "194J", "4LA": "194LA", "4LBA": "194LBA",
    "4LC": "194LC", "4LD": "194LD", "94M": "194M", "94O": "194O",
    "94P": "194P", "94Q": "194Q", "94R": "194R", "94S": "194S",
    "94T": "194T", "206C": "206C", "206C1": "206C(1)", "206C1H": "206C(1H)",
}


def normalise_section(raw: str) -> str:
    """Return a comparable section label, e.g. '4-IA'/'194I(a)' → '194I'."""
    text = str(raw or "").strip().upper().replace(" ", "")
    if not text:
        return ""
    if text in _SECTION_CODES:
        return _SECTION_CODES[text]
    # 26AS prints 194I(a) / 194J(b); drop the trailing sub-clause for matching.
    if "(" in text and text.endswith(")"):
        base = text[:text.index("(")]
        if base in _SECTION_CODES:
            return _SECTION_CODES[base]
        return base
    return text


def _key(kind: str, tan: str, section: str) -> tuple[str, str, str]:
    return (kind, (tan or "").strip().upper(), normalise_section(section))


def _aggregate_itr(return_data: ReturnData) -> dict[tuple[str, str, str], Decimal]:
    totals: dict[tuple[str, str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    for entry in return_data.tds_entries:
        group = "TDS_SALARY" if entry.kind == "TDS_SALARY" else "TDS"
        totals[_key(group, entry.tan, entry.section)] += entry.claimed
    for entry in return_data.tcs_entries:
        totals[_key("TCS", entry.tan, entry.section)] += entry.claimed
    return totals


def _aggregate_source(entries: list[TdsEntry]) -> dict[tuple[str, str, str], Decimal]:
    totals: dict[tuple[str, str, str], Decimal] = defaultdict(lambda: Decimal("0"))
    for entry in entries:
        group = "TCS" if entry.kind == "TCS" else (
            "TDS_SALARY" if entry.kind == "TDS_SALARY" else "TDS")
        totals[_key(group, entry.tan, entry.section)] += entry.claimed
    return totals


def _state(itr_amount: Decimal | None, source_amount: Decimal | None) -> tuple[Decimal, str]:
    if itr_amount is not None and source_amount is not None:
        diff = source_amount - itr_amount
        return diff, MATCHED if abs(diff) <= ROUNDING_TOLERANCE else DIFFERS
    if itr_amount is not None:
        return itr_amount, IN_ITR_NOT_IN_SOURCE
    return -(source_amount or Decimal("0")), IN_SOURCE_NOT_IN_ITR


def reconcile(return_data: ReturnData,
              statement: StatementData | None = None,
              ais: AisData | None = None) -> list[FlagRow]:
    """Produce Part C rows: ITR claimed vs 26AS/168 (or AIS TDS when no 26AS)."""
    rows: list[FlagRow] = []
    itr_totals = _aggregate_itr(return_data)

    if statement is not None and (statement.tds_entries or statement.tcs_entries):
        source_entries = list(statement.tds_entries) + list(statement.tcs_entries)
        source_label = statement.kind or "26AS"
    elif ais is not None:
        source_entries = list(ais.tds_entries) + list(ais.tcs_entries)
        source_label = "AIS"
    else:
        source_entries = []
        source_label = ""

    if source_entries:
        src_totals = _aggregate_source(source_entries)
        keys = set(itr_totals) | set(src_totals)
        for key in sorted(keys):
            kind, tan, section = key
            itr_amount = itr_totals.get(key)
            source_amount = src_totals.get(key)
            difference, state = _state(itr_amount, source_amount)
            label_parts = [p for p in (tan, section) if p]
            rows.append(FlagRow(
                kind="TCS" if kind == "TCS" else "TDS",
                key="/".join(label_parts) or "unidentified",
                label=f"{' / '.join(label_parts)} ({source_label})".strip(),
                itr_amount=itr_amount,
                source_amount=source_amount,
                difference=difference,
                state=state,
            ))
    else:
        # No statement at all: show the ITR claimed credits as unverified rows.
        for key, amount in sorted(itr_totals.items()):
            kind, tan, section = key
            rows.append(FlagRow(
                kind="TCS" if kind == "TCS" else "TDS",
                key="/".join(p for p in (tan, section) if p),
                label="No 26AS/AIS available to verify",
                itr_amount=amount,
                source_amount=None,
                difference=amount,
                state=IN_ITR_NOT_IN_SOURCE,
            ))

    # AIS TDS/TCS information codes compared against the statement totals.
    if ais is not None and ais.tds_entries and statement is not None:
        ais_by_code: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
        for entry in ais.tds_entries:
            code = entry.section.split(" ")[0].strip() or "TDS"
            ais_by_code[code] += entry.claimed
        stmt_total = sum((e.claimed for e in statement.tds_entries), Decimal("0"))
        for code, amount in sorted(ais_by_code.items()):
            difference, state = _state(stmt_total, amount)
            rows.append(FlagRow(
                kind="AIS",
                key=code,
                label=f"AIS {code} TDS vs 26AS total",
                itr_amount=stmt_total,
                source_amount=amount,
                difference=difference,
                state=state,
            ))
    return rows


def exceptions_first(rows: list[FlagRow]) -> list[FlagRow]:
    """Matched rows last — the UI/export shows exceptions first."""
    return sorted(rows, key=lambda r: 0 if r.state != MATCHED else 1)
