"""Build the Computation of Income from the parsed source documents (F-147).

This is a presentation of the filed return cross-checked against an independent
slab calculation and the credit statements — not a re-assessment.
"""

from __future__ import annotations

from decimal import Decimal

from core.income_tax_computation import rates
from core.income_tax_computation.model import (
    AisData,
    Computation,
    Coverage,
    ReturnData,
    StatementData,
    money,
)
from core.income_tax_computation.reconcile import exceptions_first, reconcile


def _last_total(figures) -> Decimal | None:
    for figure in reversed(figures):
        if figure.kind == "total":
            return figure.amount
    return None


def _tax_cross_check(return_data: ReturnData, total_income: Decimal) -> dict:
    """Compare the return's own tax with the independent slab calculation."""
    if return_data.ay not in rates.AY_RATES:
        return {"status": "not_checked",
                "reason": f"No rate table for AY {return_data.ay}"}
    tax_lines = return_data.tax_sections[0][1] if return_data.tax_sections else []
    return_total = _last_total(tax_lines)
    try:
        computed = rates.compute_tax(return_data.ay, return_data.regime, total_income)
    except ValueError as exc:
        return {"status": "not_checked", "reason": str(exc)}
    result = {
        "computed_slab_tax": computed["slab_tax"],
        "computed_total": computed["total"],
        "return_total": return_total,
        "status": "not_checked",
    }
    if return_total is not None:
        difference = return_total - computed["total"]
        result["difference"] = difference
        result["status"] = "matched" if abs(difference) <= 1 else "differs"
    return result


def build_computation(
    client_key: str,
    ay: str,
    return_data: ReturnData,
    statement: StatementData | None = None,
    ais: AisData | None = None,
    coverage: Coverage | None = None,
) -> Computation:
    """Assemble a ``Computation`` from the available source documents."""
    coverage = coverage or Coverage(itr_json=return_data.meta.get("filename"))
    gaps: list[str] = []
    gaps.extend(return_data.gaps)
    if statement is not None:
        gaps.extend(statement.gaps)
    if ais is not None:
        gaps.extend(ais.gaps)
    gaps.extend(coverage.gaps)

    meta = dict(return_data.meta)
    meta["ay"] = ay or return_data.ay
    if statement is not None:
        meta["statement_kind"] = statement.kind
        meta["statement_name"] = statement.name
    if ais is not None:
        meta["ais_pan"] = ais.pan
        meta["ais_fy"] = ais.fy

    # Head totals should add up to the reported Gross Total Income.
    if return_data.gti is not None and return_data.head_totals:
        head_sum = sum(return_data.head_totals.values(), Decimal("0"))
        difference = return_data.gti.amount - head_sum
        meta["head_sum"] = head_sum
        if abs(difference) > 1:
            gaps.append(
                f"Head totals add to {head_sum:,.0f} but Gross Total Income is "
                f"{return_data.gti.amount:,.0f} (difference {difference:,.0f})")

    total_income = (return_data.total_income.amount
                    if return_data.total_income is not None else Decimal("0"))
    check = _tax_cross_check(return_data, total_income)
    meta["tax_cross_check"] = check
    if check.get("status") == "differs":
        gaps.append(
            f"Tax cross-check differs: independent calculation "
            f"{check['computed_total']:,.0f} vs return {check['return_total']:,.0f}")

    flags = exceptions_first(
        reconcile(return_data, statement=statement, ais=ais))

    return Computation(
        client_key=client_key,
        ay=ay or return_data.ay,
        meta=meta,
        income_sections=list(return_data.income_sections),
        head_totals=dict(return_data.head_totals),
        gti=return_data.gti,
        deductions=list(return_data.deductions),
        total_income=return_data.total_income,
        tax_sections=list(return_data.tax_sections),
        taxes_paid=list(return_data.taxes_paid),
        reconciliation=flags,
        ais_items=list(ais.records) if ais is not None else [],
        coverage=coverage,
        gaps=gaps,
        refund_due=(return_data.refund_due.amount
                    if return_data.refund_due is not None else None),
        balance_payable=(return_data.balance_payable.amount
                         if return_data.balance_payable is not None else None),
    )
