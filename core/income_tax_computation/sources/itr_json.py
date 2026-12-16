"""ITR JSON reader (F-147).

Reads the JSON exported from the ITD e-filing portal / offline utility for
ITR-1, ITR-2, ITR-3 and ITR-4. The shapes differ per form (ITR-1/4 use
``ITR1_IncomeDeductions``/``IncomeDeductions``, ITR-2/3 use ``ScheduleS`` +
``PartB-TI`` + ``PartB_TTI``), so the reader normalises them into one
``ReturnData``.

Field names are taken from the official ITD JSON schemas for AY 2026-27
(ITR-1 V1.1, ITR-2 V1.2, ITR-3 V1.1, ITR-4 V1.1). Unknown keys are ignored and
unexpected schedules are listed in ``gaps`` rather than failing.
"""

from __future__ import annotations

import json
import os
import re
from decimal import Decimal

from core.income_tax_computation.model import (
    Figure,
    ReturnData,
    SourceRef,
    TdsEntry,
    money,
    to_decimal,
)

ITR = "ITR JSON"

_RETURN_SECTION = {
    "11": "139(1)",
    "12": "139(4)",
    "13": "142(1)",
    "14": "148",
    "16": "153C",
    "17": "139(5)",
    "18": "139(9)",
    "20": "119(2)(b)",
}

_FORM_SCHEDULES = {
    "ITR1": {"CreationInfo", "Form_ITR1", "PersonalInfo", "FilingStatus",
             "ITR1_IncomeDeductions", "ITR1_TaxComputation", "TaxPaid", "Refund",
             "Schedule80G", "Schedule80GGA", "Schedule80GGC", "Schedule80D",
             "Schedule80DD", "Schedule80U", "Schedule80E", "Schedule80EE",
             "Schedule80EEA", "Schedule80EEB", "Schedule80C", "ScheduleEA10_13A",
             "TDSonSalaries", "TDSonOthThanSals", "ScheduleTDS3Dtls",
             "ScheduleTCS", "TaxPayments", "LTCG112A", "Verification",
             "TaxReturnPreparer"},
    "ITR2": {"CreationInfo", "Form_ITR2", "PartA_GEN1", "ScheduleS",
             "ScheduleHP", "ScheduleCGFor23", "Schedule112A", "Schedule115AD",
             "ScheduleVDA", "ScheduleOS", "ScheduleCYLA", "ScheduleBFLA",
             "ScheduleCFL", "ScheduleVIA", "Schedule80C", "Schedule80D",
             "Schedule80G", "Schedule80GGC", "Schedule80DD", "Schedule80U",
             "Schedule80E", "Schedule80EE", "Schedule80EEA", "Schedule80EEB",
             "Schedule80GGA", "ScheduleAMT", "ScheduleAMTC", "ScheduleSPI",
             "ScheduleSI", "ScheduleEI", "SchedulePTI", "ScheduleFSI",
             "ScheduleTR1", "ScheduleFA", "Schedule5A2014", "ScheduleAL",
             "PartB-TI", "PartB_TTI", "ScheduleIT", "ScheduleTDS1",
             "ScheduleTDS2", "ScheduleTDS3", "ScheduleTCS", "Verification",
             "TaxReturnPreparer", "ScheduleESOP"},
    "ITR3": {"CreationInfo", "Form_ITR3", "PartA_GEN1", "PartA_GEN2",
             "PARTA_BS", "ManufacturingAccount", "TradingAccount", "PARTA_PL",
             "PARTA_OI", "PARTA_QD", "ScheduleS", "ScheduleHP", "ITR3ScheduleBP",
             "ScheduleDPM", "ScheduleDOA", "ScheduleDEP", "ScheduleDCG",
             "ScheduleESR", "ScheduleCGFor23", "Schedule112A", "Schedule115AD",
             "ScheduleVDA", "ScheduleOS", "ScheduleCYLA", "ScheduleBFLA",
             "ScheduleCFL", "ITR3ScheduleUD", "ScheduleICDS", "Schedule10AA",
             "Schedule80G", "Schedule80GGA", "Schedule80GGC", "Schedule80C",
             "Schedule80D", "Schedule80DD", "Schedule80U", "Schedule80E",
             "Schedule80EE", "Schedule80EEA", "Schedule80EEB", "Schedule80RA",
             "Schedule80_IA", "Schedule80_IB", "Schedule80_IC", "ScheduleVIA",
             "ScheduleAMT", "ScheduleAMTC", "ScheduleSI", "ScheduleSPI",
             "ScheduleIF", "ScheduleEI", "SchedulePTI", "ScheduleTPSA",
             "ScheduleFSI", "ScheduleTR1", "ScheduleFA", "Schedule5A2014",
             "ScheduleAL", "ScheduleGST", "PartB-TI", "PartB_TTI",
             "TaxReturnPreparer", "ScheduleIT", "ScheduleTDS1", "ScheduleTDS2",
             "ScheduleTDS3", "ScheduleTCS", "Verification", "ScheduleESOP"},
    "ITR4": {"CreationInfo", "Form_ITR4", "PersonalInfo", "FilingStatus",
             "IncomeDeductions", "TaxComputation", "TaxPaid", "Refund",
             "Schedule80G", "Schedule80GGC", "Schedule80DD", "Schedule80U",
             "Schedule80E", "Schedule80EE", "Schedule80EEA", "Schedule80EEB",
             "Schedule80C", "ScheduleEA10_13A", "Schedule80D",
             "TaxExmpIntIncDtls", "LTCG112A", "Verification",
             "TaxReturnPreparer", "ScheduleBP", "ScheduleIT", "ScheduleTCS",
             "TDSonSalaries", "TDSonOthThanSals", "ScheduleTDS3Dtls"},
}

_DEDUCTION_LABELS = {
    "Section80C": "80C",
    "Section80CCC": "80CCC",
    "Section80CCDEmployeeOrSE": "80CCD(1)",
    "Section80CCD1B": "80CCD(1B)",
    "Section80CCDEmployer": "80CCD(2)",
    "Section80D": "80D",
    "Section80DD": "80DD",
    "Section80DDB": "80DDB",
    "Section80E": "80E",
    "Section80EE": "80EE",
    "Section80EEA": "80EEA",
    "Section80EEB": "80EEB",
    "Section80G": "80G",
    "Section80GG": "80GG",
    "Section80GGA": "80GGA",
    "Section80GGC": "80GGC",
    "Section80U": "80U",
    "Section80QQB": "80QQB",
    "Section80RRB": "80RRB",
    "Section80TTA": "80TTA",
    "Section80TTB": "80TTB",
    "AnyOthSec80CCH": "80CCH",
}


# ── small helpers ────────────────────────────────────────────────────────────

def _dig(obj, *keys):
    cur = obj
    for key in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur


def _num(obj, *keys) -> Decimal | None:
    return to_decimal(_dig(obj, *keys))


def _amount_or_zero(obj, *keys) -> Decimal:
    return money(_dig(obj, *keys))


def _list(obj, *keys) -> list:
    value = _dig(obj, *keys)
    return value if isinstance(value, list) else []


def _text(obj, *keys) -> str:
    value = _dig(obj, *keys)
    return "" if value is None else str(value).strip()


def _figure(label: str, amount, location: str, kind: str = "line") -> Figure:
    return Figure(label=label, amount=money(amount),
                  ref=SourceRef(ITR, location), kind=kind)


def normalise_ay(raw) -> str:
    """'2026' or '2026-27' or '2026-2027' → '2026-27'."""
    digits = re.findall(r"20\d{2}", str(raw or ""))
    if not digits:
        return ""
    year = int(digits[0])
    return f"{year}-{str(year + 1)[-2:]}"


def unwrap_itr(data) -> dict:
    """Return the form node whether or not the outer 'ITR' wrapper exists."""
    if not isinstance(data, dict):
        raise ValueError("ITR JSON must be a JSON object")
    inner = data.get("ITR") if isinstance(data.get("ITR"), dict) else data
    for key, value in inner.items():
        if re.fullmatch(r"ITR[1-7]", str(key).upper()) and isinstance(value, dict):
            return {"_key": str(key).upper(), "_form": value}
    raise ValueError("No ITR1–ITR7 form node found in the JSON")


def _personal_and_filing(form_key: str, form: dict):
    if form_key in ("ITR2", "ITR3"):
        personal = _dig(form, "PartA_GEN1", "PersonalInfo") or {}
        filing = _dig(form, "PartA_GEN1", "FilingStatus") or {}
    else:
        personal = form.get("PersonalInfo") or {}
        filing = form.get("FilingStatus") or {}
    return personal, filing


def _assessee_name(personal: dict) -> str:
    name = personal.get("AssesseeName") or {}
    parts = [str(name.get(k) or "").strip()
             for k in ("FirstName", "MiddleName", "SurNameOrOrgName")]
    return " ".join(p for p in parts if p)


# ── public API ───────────────────────────────────────────────────────────────

def parse_itr_json(path: str) -> ReturnData:
    """Read and parse one ITR JSON file."""
    with open(path, encoding="utf-8-sig") as handle:
        data = json.load(handle)
    result = parse_itr_data(data)
    if not result.meta.get("filename"):
        result.meta["filename"] = os.path.basename(path)
    return result


def parse_itr_data(data) -> ReturnData:
    """Parse an already-loaded ITR JSON document."""
    wrapped = unwrap_itr(data)
    form_key = wrapped["_key"]
    form = wrapped["_form"]
    form_label = f"ITR-{form_key[-1]}"
    ay_raw = _dig(form, f"Form_{form_key}", "AssessmentYear")
    ay = normalise_ay(ay_raw)
    personal, filing = _personal_and_filing(form_key, form)
    opt_out = _text(filing, "OptOutNewTaxRegime").upper()
    regime = "old" if opt_out == "Y" else "new"
    section_code = _text(filing, "ReturnFileSec")

    result = ReturnData(
        form=form_label,
        ay=ay,
        regime=regime,
        meta={
            "form": form_label,
            "ay": ay,
            "name": _assessee_name(personal),
            "pan": _text(personal, "PAN").upper(),
            "filing_section": _RETURN_SECTION.get(section_code, section_code),
            "regime": "Old regime" if regime == "old" else "New regime (115BAC)",
            "residential_status": _text(filing, "ResidentialStatus"),
            "schema_version": _text(form, f"Form_{form_key}", "SchemaVer"),
        },
    )

    # Unknown / ignored schedules are surfaced, never silently dropped.
    known = _FORM_SCHEDULES.get(form_key)
    if known:
        ignored = [k for k in form.keys()
                   if k not in known and (k.startswith("Schedule") or k.startswith("Part"))]
        for key in ignored:
            result.gaps.append(f"Unrecognised schedule ignored: {key}")

    if form_key in ("ITR1", "ITR4"):
        _read_simple_form(form_key, form, result)
    elif form_key in ("ITR2", "ITR3"):
        _read_schedule_form(form_key, form, result)
    else:
        result.gaps.append(f"{form_label} is not supported yet; no figures read")

    return result


# ── ITR-1 / ITR-4 (simple forms) ─────────────────────────────────────────────

def _read_simple_form(form_key: str, form: dict, out: ReturnData) -> None:
    income_key = "ITR1_IncomeDeductions" if form_key == "ITR1" else "IncomeDeductions"
    tax_key = "ITR1_TaxComputation" if form_key == "ITR1" else "TaxComputation"
    inc = form.get(income_key) or {}
    if not inc:
        out.gaps.append(f"Missing {income_key} block; income figures not read")
    loc = income_key

    # Salary
    exempt = money(_dig(inc, "AllwncExemptUs10", "TotalAllwncExemptUs10"))
    ent_allow = _num(inc, "EntertainmntalwncUs16ii")
    if ent_allow is None:
        ent_allow = _num(inc, "EntertainmentAlw16ii")
    salary_lines = [
        _figure("Gross Salary", inc.get("GrossSalary"), loc),
        _figure("Less: Exemptions u/s 10", exempt, loc),
        _figure("Less: Standard deduction u/s 16(ia)", inc.get("DeductionUs16ia"), loc),
        _figure("Less: Entertainment allowance u/s 16(ii)", ent_allow, loc),
        _figure("Less: Professional tax u/s 16(iii)", inc.get("ProfessionalTaxUs16iii"), loc),
        _figure("Income from Salary", inc.get("IncomeFromSal"), loc, "total"),
    ]
    out.income_sections.append(("A. Income from Salary", salary_lines))
    out.head_totals["salary"] = money(inc.get("IncomeFromSal"))

    # House property
    hp_total = money(inc.get("TotalIncomeChargeableUnHP"))
    hp_lines = _hp_lines(inc.get("PropertyDetails"), hp_total, loc)
    out.income_sections.append(("B. Income from House Property", hp_lines))
    out.head_totals["hp"] = hp_total

    # Business / profession
    bp_lines = []
    if form_key == "ITR4":
        bp = form.get("ScheduleBP") or {}
        for label, path in (
            ("Presumptive income u/s 44AD", ("PersumptiveInc44AD", "TotPersumptiveInc44AD")),
            ("Presumptive income u/s 44ADA", ("PersumptiveInc44ADA", "TotPersumptiveInc44ADA")),
            ("Presumptive income u/s 44AE", ("PersumptiveInc44AE", "TotalPersumptiveInc")),
        ):
            amount = _num(bp, *path)
            if amount is not None:
                bp_lines.append(_figure(label, amount, "ScheduleBP"))
        bp_total = money(inc.get("IncomeFromBusinessProf"))
        bp_lines.append(_figure("Income from Business or Profession", bp_total,
                                loc, "total"))
        out.income_sections.append(("C. Profits and Gains of Business or Profession", bp_lines))
        out.head_totals["bp"] = bp_total

    # Capital gains
    cg_total = Decimal("0")
    cg_lines: list[Figure] = []
    ltcg = _num(form, "LTCG112A", "LongCap112A")
    if ltcg is not None:
        cg_lines.append(_figure("Long-term capital gains u/s 112A", ltcg, "LTCG112A"))
        cg_total += ltcg
    cg_lines.append(_figure("Income from Capital Gains", cg_total, "LTCG112A", "total"))
    out.income_sections.append(("D. Income from Capital Gains", cg_lines))
    out.head_totals["cg"] = cg_total

    # Other sources
    os_lines = []
    others = _list(inc, "OthersInc", "OthersIncDtlsOthSrc")
    for item in others:
        if not isinstance(item, dict):
            continue
        amount = to_decimal(item.get("OthSrcOthAmount"))
        if amount is None:
            continue
        nature = (item.get("OthSrcOthNatOfInc") or item.get("OthSrcNatureDesc") or "Other")
        os_lines.append(_figure(f"Other sources — {nature}", amount, loc))
    os_total = money(inc.get("IncomeOthSrc"))
    os_lines.append(_figure("Income from Other Sources", os_total, loc, "total"))
    out.income_sections.append(("E. Income from Other Sources", os_lines))
    out.head_totals["os"] = os_total

    # Gross total income
    out.gti = _figure("Gross Total Income", inc.get("GrossTotIncome"), loc, "total")

    # Chapter VI-A deductions
    _read_via(inc, loc, out)

    # Total income
    out.total_income = _figure("Total Income", inc.get("TotalIncome"), loc, "total")

    # Tax
    _read_simple_tax(form.get(tax_key) or {}, tax_key, out)

    # Taxes paid
    _read_simple_tax_paid(form, out)

    # TDS / TCS details
    _read_simple_tds(form_key, form, out)

    # Challans
    challan_block = form.get("TaxPayments") if form_key == "ITR1" else form.get("ScheduleIT")
    _read_challans(challan_block, "TaxPayments" if form_key == "ITR1" else "ScheduleIT", out)

    # Refund / balance
    refund = _num(form, "Refund", "RefundDue")
    if refund is not None:
        out.refund_due = _figure("Refund Due", refund, "Refund", "total")
    balance = _num(form, "TaxPaid", "BalTaxPayable")
    if balance is not None:
        out.balance_payable = _figure("Balance Tax Payable", balance, "TaxPaid", "total")


# ── ITR-2 / ITR-3 (schedule forms) ───────────────────────────────────────────

def _read_schedule_form(form_key: str, form: dict, out: ReturnData) -> None:
    # Salary
    sal = form.get("ScheduleS") or {}
    salary_lines = [
        _figure("Gross Salary", sal.get("TotalGrossSalary"), "ScheduleS"),
        _figure("Less: Exemptions u/s 10", sal.get("AllwncExtentExemptUs10"), "ScheduleS"),
        _figure("Net Salary", sal.get("NetSalary"), "ScheduleS"),
        _figure("Less: Standard deduction u/s 16(ia)",
                sal.get("DeductionUnderSection16ia"), "ScheduleS"),
        _figure("Less: Entertainment allowance u/s 16(ii)",
                sal.get("EntertainmntalwncUs16ii"), "ScheduleS"),
        _figure("Less: Professional tax u/s 16(iii)",
                sal.get("ProfessionalTaxUs16iii"), "ScheduleS"),
        _figure("Income from Salary", sal.get("TotIncUnderHeadSalaries"),
                "ScheduleS", "total"),
    ]
    out.income_sections.append(("A. Income from Salary", salary_lines))
    out.head_totals["salary"] = money(sal.get("TotIncUnderHeadSalaries"))

    # House property
    hp = form.get("ScheduleHP") or {}
    hp_total = money(hp.get("TotalIncomeChargeableUnHP"))
    hp_lines = _hp_lines(hp.get("PropertyDetails"), hp_total, "ScheduleHP")
    out.income_sections.append(("B. Income from House Property", hp_lines))
    out.head_totals["hp"] = hp_total

    # Business / profession (ITR-3 only)
    if form_key == "ITR3":
        prof = _dig(form, "PartB-TI", "ProfBusGain") or {}
        bp_lines = [
            _figure("Profits from non-speculative business",
                    prof.get("ProfGainNoSpecBus"), "PartB-TI"),
            _figure("Profits from speculative business",
                    prof.get("ProfGainSpecBus"), "PartB-TI"),
            _figure("Profits from specified business",
                    prof.get("ProfGainSpecifiedBus"), "PartB-TI"),
            _figure("Profits u/s 115BBF", prof.get("ProfIncome115BBF"), "PartB-TI"),
            _figure("Income from Business or Profession",
                    prof.get("TotProfBusGain"), "PartB-TI", "total"),
        ]
        out.income_sections.append(("C. Profits and Gains of Business or Profession", bp_lines))
        out.head_totals["bp"] = money(prof.get("TotProfBusGain"))

    # Capital gains
    cg = _dig(form, "PartB-TI", "CapGain") or {}
    st = _dig(cg, "ShortTerm") or {}
    lt = _dig(cg, "LongTerm") or {}
    cg_lines = [
        _figure("Short-term capital gains", st.get("TotalShortTerm"), "PartB-TI"),
        _figure("Long-term capital gains", lt.get("TotalLongTerm"), "PartB-TI"),
        _figure("Capital gains u/s 115BBH", cg.get("CapGains30Per115BBH"), "PartB-TI"),
        _figure("Income from Capital Gains", cg.get("TotalCapGains"),
                "PartB-TI", "total"),
    ]
    out.income_sections.append(("D. Income from Capital Gains", cg_lines))
    out.head_totals["cg"] = money(cg.get("TotalCapGains"))

    # Other sources
    os_block = _dig(form, "PartB-TI", "IncFromOS") or {}
    os_lines = [
        _figure("Other sources (excluding race horses)",
                os_block.get("OtherSrcThanOwnRaceHorse"), "PartB-TI"),
        _figure("Income chargeable at special rate",
                os_block.get("IncChargblSplRate"), "PartB-TI"),
        _figure("Income from owning race horses",
                os_block.get("FromOwnRaceHorse"), "PartB-TI"),
        _figure("Income from Other Sources", os_block.get("TotIncFromOS"),
                "PartB-TI", "total"),
    ]
    out.income_sections.append(("E. Income from Other Sources", os_lines))
    out.head_totals["os"] = money(os_block.get("TotIncFromOS"))

    # Gross total income
    out.gti = _figure("Gross Total Income",
                      _dig(form, "PartB-TI", "GrossTotalIncome"), "PartB-TI", "total")

    # Chapter VI-A
    via = form.get("ScheduleVIA") or {}
    _read_via(via, "ScheduleVIA", out)

    # Total income
    out.total_income = _figure("Total Income",
                               _dig(form, "PartB-TI", "TotalIncome"),
                               "PartB-TI", "total")

    # Tax
    _read_schedule_tax(form.get("PartB_TTI") or {}, out)

    # Taxes paid
    _read_schedule_tax_paid(form, out)

    # TDS / TCS
    _read_schedule_tds(form, out)

    # Challans
    _read_challans(form.get("ScheduleIT"), "ScheduleIT", out)

    # Refund / balance
    refund = _num(form, "PartB_TTI", "Refund", "RefundDue")
    if refund is not None:
        out.refund_due = _figure("Refund Due", refund, "PartB_TTI", "total")
    balance = _num(form, "PartB_TTI", "TaxPaid", "BalTaxPayable")
    if balance is not None:
        out.balance_payable = _figure("Balance Tax Payable", balance,
                                      "PartB_TTI", "total")


# ── shared pieces ────────────────────────────────────────────────────────────

def _hp_lines(properties, hp_total: Decimal, location: str) -> list[Figure]:
    lines: list[Figure] = []
    if isinstance(properties, list):
        for index, prop in enumerate(properties, start=1):
            rent = _dig(prop, "Rentdetails") or {}
            if not rent:
                continue
            label = f"Property {index}: income from house property"
            lines.append(_figure(label, rent.get("IncomeOfHP"), location))
    lines.append(_figure("Income from House Property", hp_total, location, "total"))
    return lines


def _read_via(container: dict, location: str, out: ReturnData) -> None:
    via = container.get("DeductUndChapVIA") or {}
    if not any(isinstance(v, (int, float, str)) and to_decimal(v)
               for k, v in via.items() if k != "TotalChapVIADeductions"):
        via = container.get("UsrDeductUndChapVIA") or via
    if not via:
        out.gaps.append("No Chapter VI-A deduction schedule found")
        return
    for key, value in via.items():
        if key == "TotalChapVIADeductions" or key.startswith("Form") or key.endswith("AckNum"):
            continue
        amount = to_decimal(value)
        if amount is None or amount <= 0:
            continue
        label = _DEDUCTION_LABELS.get(key)
        if label is None:
            continue
        out.deductions.append(_figure(f"Section {label}", amount, location))
    total = to_decimal(via.get("TotalChapVIADeductions"))
    if total is not None:
        out.deductions.append(_figure("Total Chapter VI-A deductions", total,
                                      location, "total"))


def _read_simple_tax(block: dict, location: str, out: ReturnData) -> None:
    if not block:
        out.gaps.append("Tax computation block missing; tax figures not read")
        return
    lines = [
        _figure("Tax on total income", block.get("TotalTaxPayable"), location),
        _figure("Less: Rebate u/s 87A", block.get("Rebate87A"), location),
        _figure("Tax after rebate", block.get("TaxPayableOnRebate"), location),
        _figure("Add: Health and education cess", block.get("EducationCess"), location),
        _figure("Gross tax liability", block.get("GrossTaxLiability"), location),
        _figure("Less: Relief u/s 89", block.get("Section89"), location),
        _figure("Net tax liability", block.get("NetTaxLiability"), location),
    ]
    intr = block.get("IntrstPay") or {}
    for key, label in (
        ("IntrstPayUs234A", "Interest u/s 234A"),
        ("IntrstPayUs234B", "Interest u/s 234B"),
        ("IntrstPayUs234C", "Interest u/s 234C"),
        ("LateFilingFee234F", "Late fee u/s 234F"),
        ("FeeFurnish234I", "Fee u/s 234I"),
    ):
        amount = to_decimal(intr.get(key))
        if amount is not None:
            lines.append(_figure(label, amount, f"{location} / IntrstPay"))
    if block.get("TotalIntrstPay") is not None:
        lines.append(_figure("Total interest and fee", block.get("TotalIntrstPay"),
                             location))
    if block.get("TotTaxPlusIntrstPay") is not None:
        lines.append(_figure("Total tax, interest and fee",
                             block.get("TotTaxPlusIntrstPay"), location, "total"))
    out.tax_sections.append(("Tax on Total Income", lines))


def _read_schedule_tax(tti: dict, out: ReturnData) -> None:
    comp = tti.get("ComputationOfTaxLiability") or {}
    if not comp:
        out.gaps.append("PartB_TTI tax computation missing; tax figures not read")
        return
    lines = [
        _figure("Tax on total income", comp.get("TaxPayableOnTI"), "PartB_TTI"),
        _figure("Less: Rebate u/s 87A", comp.get("Rebate87A"), "PartB_TTI"),
        _figure("Tax after rebate", comp.get("TaxPayableOnRebate"), "PartB_TTI"),
        _figure("Add: Surcharge", comp.get("TotalSurcharge"), "PartB_TTI"),
        _figure("Add: Health and education cess", comp.get("EducationCess"), "PartB_TTI"),
        _figure("Gross tax liability", comp.get("GrossTaxLiability"), "PartB_TTI"),
        _figure("Less: Relief", comp.get("TaxRelief"), "PartB_TTI"),
        _figure("Net tax liability", comp.get("NetTaxLiability"), "PartB_TTI"),
    ]
    intr = comp.get("IntrstPay") or {}
    for key, label in (
        ("IntrstPayUs234A", "Interest u/s 234A"),
        ("IntrstPayUs234B", "Interest u/s 234B"),
        ("IntrstPayUs234C", "Interest u/s 234C"),
        ("LateFilingFee234F", "Late fee u/s 234F"),
        ("FeeFurnish234I", "Fee u/s 234I"),
    ):
        amount = to_decimal(intr.get(key))
        if amount is not None:
            lines.append(_figure(label, amount, "PartB_TTI / IntrstPay"))
    if intr.get("TotalIntrstPay") is not None:
        lines.append(_figure("Total interest and fee", intr.get("TotalIntrstPay"),
                             "PartB_TTI"))
    if comp.get("AggregateTaxInterestLiability") is not None:
        lines.append(_figure("Total tax, interest and fee",
                             comp.get("AggregateTaxInterestLiability"),
                             "PartB_TTI", "total"))
    out.tax_sections.append(("Tax on Total Income", lines))


def _read_simple_tax_paid(form: dict, out: ReturnData) -> None:
    taxes = _dig(form, "TaxPaid", "TaxesPaid") or {}
    if not taxes:
        out.gaps.append("TaxPaid block missing; taxes paid not read")
        return
    loc = "TaxPaid"
    for key, label in (
        ("AdvanceTax", "Advance tax"),
        ("TDS", "TDS"),
        ("TCS", "TCS"),
        ("SelfAssessmentTax", "Self-assessment tax"),
        ("TotalTaxesPaid", "Total taxes paid"),
    ):
        kind = "total" if key == "TotalTaxesPaid" else "line"
        out.taxes_paid.append(_figure(label, taxes.get(key), loc, kind))


def _read_schedule_tax_paid(form: dict, out: ReturnData) -> None:
    taxes = _dig(form, "PartB_TTI", "TaxPaid", "TaxesPaid") or {}
    if not taxes:
        out.gaps.append("PartB_TTI TaxPaid block missing; taxes paid not read")
        return
    loc = "PartB_TTI"
    for key, label in (
        ("AdvanceTax", "Advance tax"),
        ("TDS", "TDS"),
        ("TCS", "TCS"),
        ("SelfAssessmentTax", "Self-assessment tax"),
        ("TotalTaxesPaid", "Total taxes paid"),
    ):
        kind = "total" if key == "TotalTaxesPaid" else "line"
        out.taxes_paid.append(_figure(label, taxes.get(key), loc, kind))


def _deductor_tan(block) -> str:
    if not isinstance(block, dict):
        return ""
    tan = block.get("TAN") or block.get("TANOfDeductor") or block.get("TANofDeductor")
    return str(tan or "").strip().upper()


def _deductor_name(block) -> str:
    if not isinstance(block, dict):
        return ""
    return str(block.get("EmployerOrDeductorOrCollecterName")
               or block.get("TDSCreditName") or "").strip()


def _sum_credit(details) -> tuple[Decimal, Decimal]:
    """Sum TaxClaimed* and TaxDeducted* from a TaxDeductCreditDtls block."""
    if not isinstance(details, dict):
        return Decimal("0"), Decimal("0")
    claimed = sum((to_decimal(details.get(k)) or Decimal("0")
                   for k in ("TaxClaimedOwnHands", "TaxClaimedIncome", "TaxClaimedTDS")),
                  Decimal("0"))
    deducted = sum((to_decimal(details.get(k)) or Decimal("0")
                    for k in ("TaxDeductedOwnHands", "TaxDeductedIncome", "TaxDeductedTDS")),
                   Decimal("0"))
    return claimed, deducted


def _read_simple_tds(form_key: str, form: dict, out: ReturnData) -> None:
    # TDS on salary
    for item in _list(form, "TDSonSalaries", "TDSonSalary"):
        if not isinstance(item, dict):
            continue
        detl = item.get("EmployerOrDeductorOrCollectDetl") or {}
        out.tds_entries.append(TdsEntry(
            kind="TDS_SALARY",
            tan=_deductor_tan(detl),
            name=_deductor_name(detl),
            section="192",
            claimed=money(item.get("TotalTDSSal")),
            deducted=money(item.get("TotalTDSSal")),
            source="ITR",
        ))

    # TDS on other than salary
    if form_key == "ITR1":
        items = _list(form, "TDSonOthThanSals", "TDSonOthThanSal")
        for item in items:
            if not isinstance(item, dict):
                continue
            detl = item.get("EmployerOrDeductorOrCollectDetl") or {}
            out.tds_entries.append(TdsEntry(
                kind="TDS_OTHER",
                tan=_deductor_tan(detl),
                name=_deductor_name(detl),
                section=str(item.get("TDSSection") or "").strip(),
                claimed=money(item.get("ClaimOutOfTotTDSOnAmtPaid")),
                deducted=money(item.get("TotTDSOnAmtPaid")),
                source="ITR",
            ))
    else:  # ITR-4
        for item in _list(form, "TDSonOthThanSals", "TDSonOthThanSalDtls"):
            if not isinstance(item, dict):
                continue
            out.tds_entries.append(TdsEntry(
                kind="TDS_OTHER",
                tan=str(item.get("TANOfDeductor") or "").strip().upper(),
                name=_deductor_name(item),
                section=str(item.get("TDSSection") or "").strip(),
                claimed=money(item.get("TDSClaimed")),
                deducted=money(item.get("TDSDeducted")),
                source="ITR",
            ))

    # TDS u/s 194IA/IB etc. (tenant/buyer side)
    for item in _list(form, "ScheduleTDS3Dtls", "TDS3Details"):
        if not isinstance(item, dict):
            continue
        out.tds_entries.append(TdsEntry(
            kind="TDS_OTHER",
            tan="",
            name=str(item.get("NameOfTenant") or "").strip(),
            section=str(item.get("TDSSection") or "").strip(),
            claimed=money(item.get("TDSClaimed")),
            deducted=money(item.get("TDSDeducted")),
            source="ITR",
        ))

    # TCS
    for item in _list(form, "ScheduleTCS", "TCS"):
        if not isinstance(item, dict):
            continue
        detl = item.get("EmployerOrDeductorOrCollectDetl") or {}
        out.tcs_entries.append(TdsEntry(
            kind="TCS",
            tan=_deductor_tan(detl),
            name=_deductor_name(detl),
            section="206C",
            claimed=money(item.get("AmtTCSClaimedThisYear")),
            deducted=money(item.get("TotalTCS")),
            source="ITR",
        ))


def _read_schedule_tds(form: dict, out: ReturnData) -> None:
    # TDS on salary
    for item in _list(form, "ScheduleTDS1", "TDSonSalary"):
        if not isinstance(item, dict):
            continue
        detl = item.get("EmployerOrDeductorOrCollectDetl") or {}
        out.tds_entries.append(TdsEntry(
            kind="TDS_SALARY",
            tan=_deductor_tan(detl),
            name=_deductor_name(detl),
            section="192",
            claimed=money(item.get("TotalTDSSal")),
            deducted=money(item.get("TotalTDSSal")),
            source="ITR",
        ))

    # TDS on other than salary (ScheduleTDS2)
    for item in _list(form, "ScheduleTDS2", "TDSOthThanSalaryDtls"):
        if not isinstance(item, dict):
            continue
        claimed, deducted = _sum_credit(item.get("TaxDeductCreditDtls"))
        out.tds_entries.append(TdsEntry(
            kind="TDS_OTHER",
            tan=str(item.get("TANOfDeductor") or "").strip().upper(),
            name=str(item.get("TDSCreditName") or "").strip(),
            section=str(item.get("TDSSection") or "").strip(),
            claimed=claimed,
            deducted=deducted,
            source="ITR",
        ))

    # TDS u/s 194IA/IB etc. (ScheduleTDS3)
    for item in _list(form, "ScheduleTDS3", "TDS3onOthThanSalDtls"):
        if not isinstance(item, dict):
            continue
        claimed, deducted = _sum_credit(item.get("TaxDeductCreditDtls"))
        out.tds_entries.append(TdsEntry(
            kind="TDS_OTHER",
            tan="",
            name=str(item.get("TDSCreditName") or "").strip(),
            section=str(item.get("TDSSection") or "").strip(),
            claimed=claimed,
            deducted=deducted,
            source="ITR",
        ))

    # TCS
    for item in _list(form, "ScheduleTCS", "TCS"):
        if not isinstance(item, dict):
            continue
        claimed_block = item.get("TCSClaimedThisYearDtls") or {}
        claimed = sum((to_decimal(claimed_block.get(k)) or Decimal("0")
                       for k in ("TCSAmtCollOwnHand", "TCSAmtCollSpouseOrOthrHand")),
                      Decimal("0"))
        curr_block = item.get("TCSCurrFYDtls") or {}
        deducted = sum((to_decimal(curr_block.get(k)) or Decimal("0")
                        for k in ("TCSAmtCollOwnHand", "TCSAmtCollSpouseOrOthrHand")),
                       Decimal("0"))
        out.tcs_entries.append(TdsEntry(
            kind="TCS",
            tan=str(item.get("EmployerOrDeductorOrCollectTAN") or "").strip().upper(),
            name=str(item.get("TCSCreditOwner") or "").strip(),
            section="206C",
            claimed=claimed,
            deducted=deducted,
            source="ITR",
        ))


def _read_challans(block, location: str, out: ReturnData) -> None:
    if not isinstance(block, dict):
        return
    for item in block.get("TaxPayment") or []:
        if not isinstance(item, dict):
            continue
        amount = to_decimal(item.get("Amt"))
        if amount is None:
            continue
        date = str(item.get("DateDep") or "").strip()
        bsr = str(item.get("BSRCode") or "").strip()
        serial = str(item.get("SrlNoOfChaln") or "").strip()
        label = "Challan"
        if date:
            label += f" {date}"
        if serial:
            label += f" / {serial}"
        if bsr:
            label += f" / {bsr}"
        out.challans.append(_figure(label, amount, location))
