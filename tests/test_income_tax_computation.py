"""Tests for the Computation of Income core (F-147)."""

from __future__ import annotations

import json
import os
from decimal import Decimal

import pytest

from core.income_tax_computation import rates
from core.income_tax_computation.compute import build_computation
from core.income_tax_computation.discover import (
    ay_to_fy,
    describe_coverage,
    find_sources,
)
from core.income_tax_computation.model import (
    DIFFERS,
    IN_ITR_NOT_IN_SOURCE,
    IN_SOURCE_NOT_IN_ITR,
    MATCHED,
    Coverage,
)
from core.income_tax_computation.reconcile import (
    exceptions_first,
    normalise_section,
    reconcile,
)
from core.income_tax_computation.sources.ais_tis import normalise_ais
from core.income_tax_computation.sources.form_26as import normalise_statement
from core.income_tax_computation.sources.itr_json import (
    normalise_ay,
    parse_itr_data,
    unwrap_itr,
)
from core.income_tax_computation.workbook import write_workbook
from tests import income_tax_fixtures as fx


# ── ITR JSON reader ──────────────────────────────────────────────────────────

def test_itr1_reads_income_tax_credits_and_meta():
    data = parse_itr_data(fx.itr1_data())
    assert data.form == "ITR-1"
    assert data.ay == "2025-26"
    assert data.regime == "new"
    assert data.meta["pan"] == fx.PAN
    assert data.meta["name"] == "Sample Client"
    assert data.meta["filing_section"] == "139(1)"
    assert data.head_totals["salary"] == Decimal("1097600")
    assert data.head_totals["os"] == Decimal("30000")
    assert data.gti.amount == Decimal("1127600")
    assert data.total_income.amount == Decimal("967600")
    labels = {f.label: f.amount for f in data.deductions}
    assert labels["Section 80C"] == Decimal("150000")
    assert labels["Section 80TTA"] == Decimal("10000")
    assert labels["Total Chapter VI-A deductions"] == Decimal("160000")
    tax_total = data.tax_sections[0][1][-1]
    assert tax_total.amount == Decimal("48630")
    paid = {f.label: f.amount for f in data.taxes_paid}
    assert paid["TDS"] == Decimal("94000")
    assert paid["TCS"] == Decimal("10000")
    assert paid["Total taxes paid"] == Decimal("104000")
    assert len(data.tds_entries) == 2
    assert data.tds_entries[0].tan == fx.TAN_SALARY
    assert data.tds_entries[0].section == "192"
    assert data.tds_entries[0].claimed == Decimal("90000")
    assert data.tds_entries[1].section == "94A"
    assert len(data.tcs_entries) == 1
    assert data.tcs_entries[0].claimed == Decimal("10000")
    assert data.refund_due.amount == Decimal("55370")


def test_itr2_reads_schedules_and_challans():
    data = parse_itr_data(fx.itr2_data())
    assert data.form == "ITR-2"
    assert data.ay == "2026-27"
    assert data.head_totals["salary"] == Decimal("1722600")
    assert data.head_totals["cg"] == Decimal("100000")
    assert data.head_totals["os"] == Decimal("50000")
    assert data.gti.amount == Decimal("1872600")
    assert data.total_income.amount == Decimal("1672600")
    assert data.tax_sections[0][1][-1].amount == Decimal("139901")
    assert len(data.tds_entries) == 1
    assert data.tds_entries[0].claimed == Decimal("120000")
    assert len(data.challans) == 1
    assert data.challans[0].amount == Decimal("10000")


def test_itr4_reads_presumptive_business():
    data = parse_itr_data(fx.itr4_data())
    assert data.form == "ITR-4"
    assert data.ay == "2024-25"
    assert data.head_totals["bp"] == Decimal("800000")
    assert data.head_totals["os"] == Decimal("20000")
    assert data.gti.amount == Decimal("820000")
    assert data.total_income.amount == Decimal("820000")
    assert data.tax_sections[0][1][-1].amount == Decimal("38480")
    assert len(data.challans) == 1


def test_itr_accepts_unwrapped_root():
    wrapped = unwrap_itr(fx.itr1_data())
    assert wrapped["_key"] == "ITR1"
    raw = fx.itr1_data()["ITR"]
    unwrapped = unwrap_itr(raw)
    assert unwrapped["_key"] == "ITR1"


def test_normalise_ay_variants():
    assert normalise_ay("2026") == "2026-27"
    assert normalise_ay("2024-25") == "2024-25"
    assert normalise_ay("2025-2026") == "2025-26"
    assert normalise_ay("") == ""


def test_unknown_schedule_is_reported_not_dropped():
    payload = fx.itr1_data()
    payload["ITR"]["ITR1"]["ScheduleZZZ"] = {"x": 1}
    data = parse_itr_data(payload)
    assert any("ScheduleZZZ" in g for g in data.gaps)


# ── rates ────────────────────────────────────────────────────────────────────

def test_rates_match_fixture_tax_totals():
    assert rates.compute_tax("2026-27", "new", 1672600)["total"] == Decimal("139901")
    assert rates.compute_tax("2025-26", "new", 967600)["total"] == Decimal("48630")
    assert rates.compute_tax("2024-25", "new", 820000)["total"] == Decimal("38480")


def test_rates_rebate_and_old_regime():
    low = rates.compute_tax("2025-26", "new", 700000)
    assert low["rebate"] == low["slab_tax"]
    assert low["total"] == Decimal("0")
    old = rates.compute_tax("2024-25", "old", 1000000)
    # 2.5-5L @5% = 12,500; 5-10L @20% = 100,000 → 112,500 + 4% cess
    assert old["slab_tax"] == Decimal("112500")
    assert old["total"] == Decimal("117000")


def test_rates_unsupported_ay_raises():
    with pytest.raises(ValueError):
        rates.compute_tax("2019-20", "new", 500000)


# ── 26AS / AIS adapters ──────────────────────────────────────────────────────

def test_26as_adapter_reads_tds_tcs(tmp_path):
    path = tmp_path / "26AS-2025_26.txt"
    path.write_text(fx.form_26as_txt(), encoding="utf-8")
    from core.income_tax_computation.sources.form_26as import parse_statement
    statement = parse_statement(str(path), kind="26AS")
    assert statement.pan == fx.PAN
    assert statement.name == fx.NAME
    assert len(statement.tds_entries) == 2
    by_tan = {e.tan: e for e in statement.tds_entries}
    assert by_tan[fx.TAN_SALARY].section == "192"
    assert by_tan[fx.TAN_SALARY].claimed == Decimal("90000")
    assert by_tan[fx.TAN_OTHER].section == "194A"
    assert by_tan[fx.TAN_OTHER].claimed == Decimal("5000")
    assert len(statement.tcs_entries) == 1
    assert statement.tcs_entries[0].claimed == Decimal("10000")
    assert statement.tcs_entries[0].section == "206C(1H)"


def test_ais_normalise_records_and_tds():
    ais = normalise_ais(fx.ais_decrypted_data())
    assert ais.pan == fx.PAN
    assert ais.fy == "2024-25"
    codes = {f.ref.location: f.amount for f in ais.records}
    assert codes["Part B / SFT-016"] == Decimal("30000")
    assert len(ais.tds_entries) == 1
    entry = ais.tds_entries[0]
    assert entry.tan == fx.TAN_SALARY
    assert entry.section == "TDS-192"
    assert entry.claimed == Decimal("90000")


# ── reconciliation ───────────────────────────────────────────────────────────

def test_normalise_section_variants():
    assert normalise_section("94A") == "194A"
    assert normalise_section("194I(a)") == "194I"
    assert normalise_section("4-IA") == "194I"
    assert normalise_section("194IA") == "194IA"
    assert normalise_section("206C(1H)") == "206C"


def test_reconcile_matched_differs_and_missing(tmp_path):
    path = tmp_path / "26AS-2025_26.txt"
    path.write_text(fx.form_26as_txt(), encoding="utf-8")
    from core.income_tax_computation.sources.form_26as import parse_statement
    statement = parse_statement(str(path))
    data = parse_itr_data(fx.itr1_data())
    rows = reconcile(data, statement=statement)
    by_key = {r.key: r for r in rows}

    salary = by_key[f"{fx.TAN_SALARY}/192"]
    assert salary.state == MATCHED
    assert salary.difference == Decimal("0")

    other = by_key[f"{fx.TAN_OTHER}/194A"]
    assert other.state == DIFFERS
    assert other.itr_amount == Decimal("4000")
    assert other.source_amount == Decimal("5000")
    assert other.difference == Decimal("1000")

    tcs = by_key[f"{fx.TAN_OTHER}/206C"]
    assert tcs.state == MATCHED

    ordered = exceptions_first(rows)
    assert ordered[-1].state == MATCHED


def test_reconcile_source_only_entry(tmp_path):
    path = tmp_path / "26AS-2025_26.txt"
    path.write_text(fx.form_26as_txt(), encoding="utf-8")
    from core.income_tax_computation.sources.form_26as import parse_statement
    statement = parse_statement(str(path))
    data = parse_itr_data(fx.itr1_data())
    data.tcs_entries = []  # ITR did not claim TCS
    rows = reconcile(data, statement=statement)
    tcs = [r for r in rows if r.kind == "TCS"][0]
    assert tcs.state == IN_SOURCE_NOT_IN_ITR
    assert tcs.source_amount == Decimal("10000")


def test_reconcile_without_statement_marks_claimed_only():
    data = parse_itr_data(fx.itr1_data())
    rows = reconcile(data, statement=None, ais=None)
    assert rows
    assert all(r.state == IN_ITR_NOT_IN_SOURCE for r in rows)


# ── computation assembly ─────────────────────────────────────────────────────

def test_build_computation_cross_check_and_gaps(tmp_path):
    path = tmp_path / "26AS-2025_26.txt"
    path.write_text(fx.form_26as_txt(), encoding="utf-8")
    from core.income_tax_computation.sources.form_26as import parse_statement
    statement = parse_statement(str(path))
    ais = normalise_ais(fx.ais_decrypted_data())
    data = parse_itr_data(fx.itr1_data())
    coverage = Coverage(itr_json="ITR-ITR1.json", annual_statement=str(path),
                        annual_statement_kind="26AS", ais="AIS-2024_25.json")
    comp = build_computation("AABCP1234F", "2025-26", data,
                             statement=statement, ais=ais, coverage=coverage)
    assert comp.meta["tax_cross_check"]["status"] == "matched"
    assert comp.refund_due == Decimal("55370")
    assert comp.ais_items
    assert any(r.kind == "AIS" for r in comp.reconciliation)
    assert not any("Head totals" in g for g in comp.gaps)


def test_build_computation_flags_tax_mismatch():
    data = parse_itr_data(fx.itr1_data())
    # Tamper the return's tax figure so the independent check disagrees.
    data.tax_sections[0][1][-1].amount = Decimal("60000")
    comp = build_computation("AABCP1234F", "2025-26", data)
    assert comp.meta["tax_cross_check"]["status"] == "differs"
    assert any("Tax cross-check differs" in g for g in comp.gaps)


# ── discovery ────────────────────────────────────────────────────────────────

def test_find_sources_and_coverage(tmp_path):
    ay_dir = tmp_path / "AY_2025_26"
    (ay_dir / "ITR Returns" / "Original-01-01-2026-123").mkdir(parents=True)
    (ay_dir / "ITR Returns" / "Original-01-01-2026-123" / "123456-ITR-1.json").write_text("{}")
    (ay_dir / "26AS").mkdir()
    (ay_dir / "26AS" / "26AS-2025_26.txt").write_text("x")
    (ay_dir / "AIS-TIS").mkdir()
    (ay_dir / "AIS-TIS" / "AIS-2024_25.json").write_text("{}")
    (ay_dir / "AIS-TIS" / "TIS-2024_25.pdf").write_text("x")

    coverage = find_sources(str(ay_dir), "2025-26")
    assert coverage.itr_json and coverage.itr_json.endswith("123456-ITR-1.json")
    assert coverage.annual_statement.endswith("26AS-2025_26.txt")
    assert coverage.annual_statement_kind == "26AS"
    assert coverage.ais.endswith("AIS-2024_25.json")
    assert coverage.tis.endswith("TIS-2024_25.pdf")
    assert any("TIS" in g for g in coverage.gaps)
    assert "ITR JSON: found" in describe_coverage(coverage)


def test_find_sources_missing_everything(tmp_path):
    coverage = find_sources(str(tmp_path / "nothing"), "2025-26")
    assert coverage.itr_json is None
    assert len(coverage.gaps) >= 3
    assert "missing" in describe_coverage(coverage)


def test_ay_to_fy():
    assert ay_to_fy("2025-26") == "2024-25"
    assert ay_to_fy("2026-27") == "2025-26"
    assert ay_to_fy("bad") == ""


# ── workbook export ──────────────────────────────────────────────────────────

def test_write_workbook_sheets_and_cells(tmp_path):
    from openpyxl import load_workbook
    data = parse_itr_data(fx.itr1_data())
    comp = build_computation("AABCP1234F", "2025-26", data,
                             coverage=Coverage(itr_json="ITR-ITR1.json"))
    out = write_workbook(comp, str(tmp_path / "computation.xlsx"))
    wb = load_workbook(out)
    assert wb.sheetnames == ["Cover", "Part A - Income", "Part B - Taxes",
                             "Part C - Reconciliation", "ReadMe"]
    part_a = wb["Part A - Income"]
    values = [part_a.cell(row=r, column=2).value
              for r in range(1, part_a.max_row + 1)]
    assert "Income from Salary" in values
    assert "Total Income" in values
    cover = wb["Cover"]
    assert cover["A1"].value == "Computation of Income"
    assert cover["B4"].value == "Sample Client"
    assert cover["B6"].value == "2025-26"


# ── UI dialog smoke ──────────────────────────────────────────────────────────

def test_computation_dialog_generates_from_fixture_folder(tmp_path, qapp):
    from ui.income_tax_computation import ComputationDialog, client_year_dir
    client = {"pan": fx.PAN, "name": fx.NAME, "dob": "01-01-1990"}
    entry = {"label": "AY 2025-26 (FY 2024-25)", "enabled": True,
             "year": {"AY": "2025-26", "FY": "2024-25"}}
    from pathlib import Path
    ay_dir = Path(client_year_dir(str(tmp_path), client, entry))
    (ay_dir / "ITR Returns" / "Original-01-01-2026-123").mkdir(parents=True)
    (ay_dir / "ITR Returns" / "Original-01-01-2026-123" / "123456-ITR-1.json").write_text(
        json.dumps(fx.itr1_data()), encoding="utf-8")
    (ay_dir / "26AS").mkdir()
    (ay_dir / "26AS" / "26AS-2025_26.txt").write_text(fx.form_26as_txt(), encoding="utf-8")

    dialog = ComputationDialog(None, [client], [entry], download_root=str(tmp_path))
    assert dialog.generate() is True
    assert dialog.part_a.rowCount() > 0
    assert dialog.part_c.rowCount() > 0
    assert dialog._computation.meta["tax_cross_check"]["status"] == "matched"
    assert "26AS" in dialog.coverage_label.text()
