"""Data model for the Computation of Income (F-147).

Pure data only: no Qt, no Playwright, no file access. The source readers turn
an ITR JSON, a Form 26AS/168 statement and an AIS export into these records;
the computation and reconciliation engines work only on these records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

#: Reconciliation states for one key (TAN/section or AIS information code).
MATCHED = "matched"
DIFFERS = "differs"
IN_SOURCE_NOT_IN_ITR = "in_source_not_in_itr"
IN_ITR_NOT_IN_SOURCE = "in_itr_not_in_source"

#: TDS/TCS differences up to this many rupees are treated as rounding noise.
ROUNDING_TOLERANCE = Decimal("10")


def to_decimal(value) -> Decimal | None:
    """Best-effort conversion of a JSON/text amount to Decimal, else None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    text = str(value).strip().replace(",", "").replace("₹", "").replace("â¹", "")
    if not text or text in {"-", "—", "NA", "N/A", "null", "None"}:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def money(value) -> Decimal:
    """Decimal amount, or 0 when absent."""
    amount = to_decimal(value)
    return amount if amount is not None else Decimal("0")


@dataclass(frozen=True)
class SourceRef:
    """Where a figure came from — shown beside every line in the export."""

    document: str  # "ITR JSON" | "26AS" | "168" | "AIS" | "TIS"
    location: str  # "Schedule S / Salary", "Part I", "TDS-194IA(P)"
    filename: str = ""


@dataclass
class Figure:
    """One line of the computation."""

    label: str
    amount: Decimal
    ref: SourceRef | None = None
    kind: str = "line"  # "line" | "sub" | "total"


@dataclass
class TdsEntry:
    """A TDS or TCS credit line, normalised from either the return or a source."""

    kind: str  # "TDS_SALARY" | "TDS_OTHER" | "TCS"
    tan: str = ""
    name: str = ""
    section: str = ""
    claimed: Decimal = Decimal("0")
    deducted: Decimal | None = None
    source: str = ""  # "ITR" | "26AS" | "AIS"


@dataclass
class FlagRow:
    """One reconciliation line in Part C."""

    kind: str  # "TDS" | "TCS" | "AIS"
    key: str
    label: str
    itr_amount: Decimal | None = None
    source_amount: Decimal | None = None
    difference: Decimal = Decimal("0")
    state: str = MATCHED


@dataclass
class Coverage:
    """Which of the three source documents were found for one client + AY."""

    itr_json: str | None = None
    itr_filings: list[str] = field(default_factory=list)
    annual_statement: str | None = None
    annual_statement_kind: str = ""  # "26AS" | "168"
    ais: str | None = None
    tis: str | None = None
    gaps: list[str] = field(default_factory=list)

    @property
    def has_itr(self) -> bool:
        return bool(self.itr_json)


@dataclass
class ReturnData:
    """Everything the ITR JSON reader could pull out of one filed return."""

    meta: dict = field(default_factory=dict)
    form: str = ""
    ay: str = ""
    regime: str = "new"  # "new" | "old"
    income_sections: list[tuple[str, list[Figure]]] = field(default_factory=list)
    head_totals: dict[str, Decimal] = field(default_factory=dict)
    gti: Figure | None = None
    deductions: list[Figure] = field(default_factory=list)
    total_income: Figure | None = None
    tax_sections: list[tuple[str, list[Figure]]] = field(default_factory=list)
    taxes_paid: list[Figure] = field(default_factory=list)
    tds_entries: list[TdsEntry] = field(default_factory=list)
    tcs_entries: list[TdsEntry] = field(default_factory=list)
    challans: list[Figure] = field(default_factory=list)
    refund_due: Figure | None = None
    balance_payable: Figure | None = None
    gaps: list[str] = field(default_factory=list)


@dataclass
class StatementData:
    """Normalised Form 26AS / 168 credits and challans."""

    kind: str = "26AS"  # "26AS" | "168"
    pan: str = ""
    name: str = ""
    tds_entries: list[TdsEntry] = field(default_factory=list)
    tcs_entries: list[TdsEntry] = field(default_factory=list)
    refunds: list[Figure] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)


@dataclass
class AisData:
    """Normalised AIS information-code summary and TDS/TCS lines."""

    pan: str = ""
    name: str = ""
    fy: str = ""
    records: list[Figure] = field(default_factory=list)  # one per info code
    tds_entries: list[TdsEntry] = field(default_factory=list)
    tcs_entries: list[TdsEntry] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)


@dataclass
class Computation:
    """The finished computation rendered on screen and exported."""

    client_key: str
    ay: str
    meta: dict = field(default_factory=dict)
    income_sections: list[tuple[str, list[Figure]]] = field(default_factory=list)
    head_totals: dict[str, Decimal] = field(default_factory=dict)
    gti: Figure | None = None
    deductions: list[Figure] = field(default_factory=list)
    total_income: Figure | None = None
    tax_sections: list[tuple[str, list[Figure]]] = field(default_factory=list)
    taxes_paid: list[Figure] = field(default_factory=list)
    reconciliation: list[FlagRow] = field(default_factory=list)
    ais_items: list[Figure] = field(default_factory=list)
    coverage: Coverage = field(default_factory=Coverage)
    gaps: list[str] = field(default_factory=list)
    refund_due: Decimal | None = None
    balance_payable: Decimal | None = None
