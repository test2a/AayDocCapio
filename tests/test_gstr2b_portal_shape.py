"""GSTR-2B live portal shape in reconciliation and viewers (synthetic data).

Live GSTR-2B JSON keeps documents under ``data.docdata`` with invoice-level
``igst/cgst/sgst/cess`` and the ITC summary under
``data.itcsumm.itcavl.nonrevsup``. The older fixture shape puts ``b2b`` at the
data root and ``iamt`` directly under ``itcavl``; both must work.
"""

from __future__ import annotations

from core.gst_reports import common
from core.gst_reports.context import ReportContext
from core.gst_reports.registry import get_report
from core.gst_returns.normalise import normalise_gstr2b
from core.gst_returns.tables import gstr2b_tables
from tests.gst_report_fixtures import (
    FY,
    GSTIN,
    SUPPLIER_A,
    gstr1_payload,
    gstr2a_payload,
    gstr3b_payload,
    write_record,
)


def portal_gstr2b_payload(*, itc_igst="180", invoices=None):
    return {"data": {
        "docdata": {"b2b": invoices or []},
        "itcsumm": {"itcavl": {
            "nonrevsup": {
                "igst": itc_igst, "cgst": "0", "sgst": "0", "cess": "0",
                "b2b": {"igst": itc_igst, "txval": "1000"},
            },
        }},
    }}


def portal_invoice(number="INV-1", date="01-04-2025", *,
                   taxable="1000", igst="180") -> dict:
    return {
        "inum": number, "dt": date, "val": "1180", "txval": taxable,
        "igst": igst, "cgst": "0", "sgst": "0", "cess": "0",
        "pos": "11", "typ": "R",
    }


def test_normalise_gstr2b_reads_docdata_and_nonrevsup():
    payload = portal_gstr2b_payload(invoices=[
        {"ctin": SUPPLIER_A, "trdnm": "Sample Supplier",
         "inv": [portal_invoice()]},
    ])
    result = normalise_gstr2b(payload)
    assert result["counts"]["b2b"] == 1
    assert result["summary"]["itc_available_igst"] == "180.00"


def test_gstr2b_tables_show_invoice_level_tax_and_itc_summary():
    payload = portal_gstr2b_payload(invoices=[
        {"ctin": SUPPLIER_A, "trdnm": "Sample Supplier",
         "inv": [portal_invoice()]},
    ])
    tables = {table.name: table for table in gstr2b_tables(payload)}
    summary = tables["Summary"].rows[0]
    assert summary["IGST"] == "180.00"
    row = tables["B2B"].rows[0]
    assert row["Taxable Value"] == "1000.00"
    assert row["IGST"] == "180.00"
    assert row["Document Date"] == "01-04-2025"


def test_common_totals_and_documents_read_portal_gstr2b():
    payload = portal_gstr2b_payload(invoices=[
        {"ctin": SUPPLIER_A, "trdnm": "Sample Supplier",
         "inv": [portal_invoice()]},
    ])
    heads = common.gstr2_itc_totals(payload, source="GSTR2B")
    assert heads["igst"] == common.dec("180")
    docs = common.documents(payload, source="GSTR2B", period_key="042025")
    assert len(docs) == 1
    assert docs[0].taxable == common.dec("1000")
    assert docs[0].heads["igst"] == common.dec("180")


def test_reconciliation_reports_populate_2b_figures(tmp_path):
    client_dir = str(tmp_path)
    invoices = [{"ctin": SUPPLIER_A, "trdnm": "Sample Supplier",
                 "inv": [portal_invoice()]}]
    write_record(client_dir, "GSTR1", "042025", gstr1_payload())
    write_record(client_dir, "GSTR2A", "042025",
                 gstr2a_payload(invoices=invoices))
    write_record(client_dir, "GSTR2B", "042025",
                 portal_gstr2b_payload(invoices=invoices))
    write_record(client_dir, "GSTR3B", "042025",
                 gstr3b_payload(itc_igst="180"))
    context = ReportContext(client_dir, GSTIN, FY)

    three_way = get_report("THREE_WAY").build(context)
    april = three_way.sections[0].rows[0]
    assert april["2B: ITC"] == "180.00"

    p3b = get_report("P3B_VS_P2B").build(context)
    april = p3b.sections[0].rows[0]
    assert april["2B: Total"] == "180.00"
    assert april["3B: Claimed"] == "180.00"
    assert april["Excess / (Short)"] == "0.00"

    p2a = get_report("P2A_VS_P2B").build(context)
    assert p2a.sections[0].rows[0]["Bucket"] == "Matched"


def test_gstr3b_totals_reads_sup_details_and_elg_reversals():
    payload = {"data": {
        "sup_details": {"osup_det": {
            "txval": "1000", "iamt": "180", "camt": "0", "samt": "0",
            "csamt": "0"}},
        "itc_elg": {
            "itc_avl": [{"ty": "OTH", "iamt": "90", "camt": "0",
                         "samt": "0", "csamt": "0"}],
            "itc_rev": [{"ty": "OTH", "iamt": "10", "camt": "0",
                         "samt": "0", "csamt": "0"}],
        },
    }}
    totals = common.gstr3b_totals(payload)
    assert totals["taxable"] == common.dec("1000")
    assert totals["heads"]["igst"] == common.dec("180")
    assert totals["itc_heads"]["igst"] == common.dec("90")
    assert totals["itc_reversed"]["igst"] == common.dec("10")
