"""Per-assessment-year tax rates for the computation cross-check (F-147).

The computation engine presents the return's own figures; this module gives an
independent slab calculation so a disagreement with the return can be flagged.
Tables are data keyed by AY, never code, because rates change every Budget.

Scope: individual / HUF below 60 years, resident. Surcharge is the simple
slab-wise rate (marginal relief and the special-rate caps are not modelled —
the return's own figure is used for the final display and only the cross-check
uses this module).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from core.income_tax_computation.model import money

CESS_RATE = Decimal("0.04")


@dataclass(frozen=True)
class Slab:
    upper: Decimal | None  # None = no upper limit
    rate: Decimal


@dataclass(frozen=True)
class RegimeRates:
    slabs: tuple[Slab, ...]
    standard_deduction: Decimal
    rebate_limit: Decimal
    rebate_max: Decimal
    surcharge: tuple[tuple[Decimal, Decimal], ...]  # (income threshold, rate)


def _slabs(*rows: tuple[int | None, str]) -> tuple[Slab, ...]:
    return tuple(Slab(Decimal(u) if u is not None else None, Decimal(r)) for u, r in rows)


_OLD = RegimeRates(
    slabs=_slabs((250000, "0"), (500000, "0.05"), (1000000, "0.20"), (None, "0.30")),
    standard_deduction=Decimal("50000"),
    rebate_limit=Decimal("500000"),
    rebate_max=Decimal("12500"),
    surcharge=(
        (Decimal("5000000"), Decimal("0.10")),
        (Decimal("10000000"), Decimal("0.15")),
        (Decimal("20000000"), Decimal("0.25")),
        (Decimal("50000000"), Decimal("0.37")),
    ),
)

_NEW_SURCHARGE = (
    (Decimal("5000000"), Decimal("0.10")),
    (Decimal("10000000"), Decimal("0.15")),
    (Decimal("20000000"), Decimal("0.25")),
)

AY_RATES: dict[str, dict[str, RegimeRates]] = {
    "2024-25": {
        "new": RegimeRates(
            slabs=_slabs((300000, "0"), (600000, "0.05"), (900000, "0.10"),
                         (1200000, "0.15"), (1500000, "0.20"), (None, "0.30")),
            standard_deduction=Decimal("50000"),
            rebate_limit=Decimal("700000"),
            rebate_max=Decimal("25000"),
            surcharge=_NEW_SURCHARGE,
        ),
        "old": _OLD,
    },
    "2025-26": {
        "new": RegimeRates(
            slabs=_slabs((300000, "0"), (700000, "0.05"), (1000000, "0.10"),
                         (1200000, "0.15"), (1500000, "0.20"), (None, "0.30")),
            standard_deduction=Decimal("75000"),
            rebate_limit=Decimal("700000"),
            rebate_max=Decimal("25000"),
            surcharge=_NEW_SURCHARGE,
        ),
        "old": _OLD,
    },
    "2026-27": {
        "new": RegimeRates(
            slabs=_slabs((400000, "0"), (800000, "0.05"), (1200000, "0.10"),
                         (1600000, "0.15"), (2000000, "0.20"), (2400000, "0.25"),
                         (None, "0.30")),
            standard_deduction=Decimal("75000"),
            rebate_limit=Decimal("1200000"),
            rebate_max=Decimal("60000"),
            surcharge=_NEW_SURCHARGE,
        ),
        "old": _OLD,
    },
}


def supported_ays() -> list[str]:
    return sorted(AY_RATES)


def slab_tax(ay: str, regime: str, taxable_income) -> Decimal:
    """Tax at slab rates before rebate, surcharge and cess."""
    table = AY_RATES.get(ay)
    if table is None:
        raise ValueError(f"No rate table for AY {ay}")
    rates = table.get(regime)
    if rates is None:
        raise ValueError(f"Unknown regime {regime!r}")
    income = money(taxable_income)
    if income <= 0:
        return Decimal("0")
    tax = Decimal("0")
    lower = Decimal("0")
    for slab in rates.slabs:
        if income <= lower:
            break
        upper = income if slab.upper is None else min(income, slab.upper)
        tax += (upper - lower) * slab.rate
        lower = slab.upper if slab.upper is not None else income
        if slab.upper is None:
            break
    return tax.quantize(Decimal("1"))


def surcharge_rate(ay: str, regime: str, total_income) -> Decimal:
    table = AY_RATES.get(ay)
    if table is None:
        return Decimal("0")
    income = money(total_income)
    rate = Decimal("0")
    for threshold, value in table[regime].surcharge:
        if income > threshold:
            rate = value
    return rate


def compute_tax(ay: str, regime: str, taxable_income) -> dict[str, Decimal]:
    """Slab tax, 87A rebate, surcharge, cess and total for one AY/regime.

    Raises ValueError when the AY has no rate table (callers degrade visibly).
    """
    table = AY_RATES.get(ay)
    if table is None:
        raise ValueError(f"No rate table for AY {ay}")
    rates = table[regime]
    income = money(taxable_income)
    tax = slab_tax(ay, regime, income)
    rebate = Decimal("0")
    if income > 0 and income <= rates.rebate_limit:
        rebate = min(tax, rates.rebate_max)
    after_rebate = max(Decimal("0"), tax - rebate)
    surcharge = (after_rebate * surcharge_rate(ay, regime, income)).quantize(Decimal("1"))
    cess = ((after_rebate + surcharge) * CESS_RATE).quantize(Decimal("1"))
    return {
        "slab_tax": tax,
        "rebate": rebate,
        "after_rebate": after_rebate,
        "surcharge": surcharge,
        "cess": cess,
        "total": after_rebate + surcharge + cess,
    }
