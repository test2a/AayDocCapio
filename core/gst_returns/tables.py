"""Turn portal return JSON into flat tables for the viewer and Excel writer."""

from __future__ import annotations

from typing import Any, Iterable

from core.gst_returns import gstr2b as _gstr2b
from core.gst_returns.model import ReportTable, money


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _num(value) -> float:
    try:
        return float(str(value).replace(",", "").strip() or 0)
    except (TypeError, ValueError):
        return 0.0


def _row(**kwargs) -> dict:
    return {key: value for key, value in kwargs.items()}


def _table(name: str, rows: list[dict], headers: list[str] | None = None) -> ReportTable:
    if headers is None:
        headers = []
        for row in rows:
            for key in row:
                if key not in headers:
                    headers.append(key)
    if str(name).strip().startswith(_STATEMENT_TABLE_PREFIXES):
        return ReportTable(name=name, headers=headers, rows=_drop_empty_rows(rows))
    return ReportTable(name=name, headers=headers, rows=rows)


#: Columns that name a thing rather than measure it.
_LABEL_COLUMNS = frozenset({
    "itc type", "paid through", "place of supply", "type", "description",
    "particulars", "supplier gstin", "document no", "document date",
    "document value", "document type", "reverse charge", "irn", "month",
    "table", "rows", "state", "note", "files", "section", "category",
})

#: Columns whose "0.00" is meaningful and must keep the row alive.
_KEEP_ZERO_COLUMNS = frozenset({"total"})

#: Only these tables are summary statements whose rows are portal boxes, where
#: a zero row is a box the client never used. Every other table holds one row
#: per document, note or ledger entry, and those are never dropped.
_STATEMENT_TABLE_PREFIXES = ("3.1", "3.2", "4", "5", "6")


def _is_zero(value) -> bool:
    """True for an amount that is exactly zero, in any portal spelling."""
    text = str(value).replace(",", "").replace("₹", "").strip()
    if not text:
        return True
    try:
        return float(text) == 0.0
    except ValueError:
        return False


def _empty_row(row: dict) -> bool:
    """A row is empty when every figure is zero and its label is only a code.

    The portal sends a row for every box of a statement, most of them zero for
    a given client, which buries the figures that matter.
    - Zero figures with a bare code ("IMPG", "ISD", "OTH"): a box never used.
      Dropped.
    - Zero figures with a sentence ("3.1(b) Outward taxable supplies (zero
      rated)"): a statutory line. Kept, because "this line is nil" is an answer.
    - Any non-zero figure: kept.
    """
    for key, value in row.items():
        if str(key).strip().lower() in _LABEL_COLUMNS:
            continue
        if not _is_zero(value):
            return False
    labels = [str(value).strip() for key, value in row.items()
              if str(key).strip().lower() in _LABEL_COLUMNS
              and str(value).strip() not in {"", "0", "0.00", "—", "-"}]
    if not labels:
        return True                      # nothing at all: drop
    return all(len(label.split()) == 1 for label in labels)


def _drop_empty_rows(rows: list[dict]) -> list[dict]:
    if not rows:
        return rows
    kept = [row for row in rows if not _empty_row(row)]
    if len(kept) == len(rows):
        return rows
    # Never hand back a table with nothing in it: an empty result reads as a
    # broken file, so a wholly-zero statement keeps one row to show the nil.
    return kept or rows[:1]


def _invoice_rows(groups: Iterable[dict], *, supplier_key: str = "ctin",
                  invoice_key: str = "inv", note: bool = False) -> list[dict]:
    rows: list[dict] = []
    for group in groups:
        group = _dict(group)
        supplier = group.get(supplier_key, "")
        for invoice in _list(group.get(invoice_key)):
            invoice = _dict(invoice)
            number_key = "nt_num" if note else "inum"
            date_val = invoice.get("nt_dt" if note else "idt")
            if not date_val and not note:
                date_val = invoice.get("dt", "")
            kind = "Credit/Debit Note" if note else (
                invoice.get("inv_typ") or invoice.get("typ") or "")
            base = _row(
                **{"Supplier GSTIN": supplier,
                   "Document No": invoice.get(number_key, ""),
                   "Document Date": date_val or "",
                   "Document Value": money(invoice.get("val")),
                   "Document Type": kind,
                   "Place of Supply": invoice.get("pos", ""),
                   "Reverse Charge": invoice.get("rchrg", ""),
                   "IRN": invoice.get("irn", "")}
            )
            items = _list(invoice.get("itms"))
            if not items:
                if "txval" in invoice or any(
                        key in invoice for key in (
                            "igst", "cgst", "sgst", "cess",
                            "iamt", "camt", "samt", "csamt")):
                    base.update({
                        "Taxable Value": money(invoice.get("txval")),
                        "IGST": money(_gstr2b.head_value(invoice, "igst")),
                        "CGST": money(_gstr2b.head_value(invoice, "cgst")),
                        "SGST": money(_gstr2b.head_value(invoice, "sgst")),
                        "Cess": money(_gstr2b.head_value(invoice, "cess")),
                    })
                rows.append(base)
                continue
            for item in items:
                item = _dict(item)
                detail = _dict(item.get("itm_det"))
                row = dict(base)
                row.update({
                    "Item No": item.get("num", ""),
                    "Rate": detail.get("rt", ""),
                    "Taxable Value": money(detail.get("txval")),
                    "IGST": money(_gstr2b.head_value(detail, "igst")),
                    "CGST": money(_gstr2b.head_value(detail, "cgst")),
                    "SGST": money(_gstr2b.head_value(detail, "sgst")),
                    "Cess": money(_gstr2b.head_value(detail, "cess")),
                })
                rows.append(row)
    return rows


def _b2cs_rows(groups: Iterable[dict]) -> list[dict]:
    rows = []
    for group in groups:
        group = _dict(group)
        rows.append({
            "Type": group.get("typ", ""),
            "Place of Supply": group.get("pos", ""),
            "Supply Type": group.get("sply_ty", ""),
            "Rate": group.get("rt", ""),
            "Taxable Value": money(group.get("txval")),
            "IGST": money(group.get("iamt")),
            "CGST": money(group.get("camt")),
            "SGST": money(group.get("samt")),
            "Cess": money(group.get("csamt")),
        })
    return rows


def _hsn_rows(root: dict) -> list[dict]:
    hsn = _dict(root.get("hsn"))
    rows = []
    for key, kind in (("hsn_b2b", "B2B"), ("hsn_b2c", "B2C")):
        for item in _list(hsn.get(key)):
            item = _dict(item)
            rows.append({
                "Type": kind,
                "HSN/SAC": item.get("hsn_sc", ""),
                "Description": item.get("desc", item.get("user_desc", "")),
                "UQC": item.get("uqc", ""),
                "Quantity": item.get("qty", item.get("num", "")),
                "Rate": item.get("rt", ""),
                "Taxable Value": money(item.get("txval")),
                "IGST": money(item.get("iamt")),
                "CGST": money(item.get("camt")),
                "SGST": money(item.get("samt")),
                "Cess": money(item.get("csamt")),
                "Value": money(item.get("val")),
            })
    return rows


def _doc_rows(root: dict) -> list[dict]:
    rows = []
    for block in _list(_dict(root.get("doc_issue")).get("doc_det")):
        block = _dict(block)
        for doc in _list(block.get("docs")):
            doc = _dict(doc)
            rows.append({
                "Nature of Document": block.get("doc_num", ""),
                "Sr. No. From": doc.get("from", ""),
                "Sr. No. To": doc.get("to", ""),
                "Total Number": doc.get("totnum", ""),
                "Cancelled": doc.get("cancel", ""),
                "Net Issued": doc.get("net_issue", ""),
            })
    return rows


def _summary_table(rows: list[dict], name: str = "Summary") -> ReportTable:
    return _table(name, rows)


def _gstr1_root(payload: Any) -> dict:
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        return payload["data"]
    return _dict(payload)


def gstr1_tables(payload: Any) -> list[ReportTable]:
    root = _gstr1_root(payload)
    b2b = _invoice_rows(_list(root.get("b2b")))
    b2cl = _invoice_rows(_list(root.get("b2cl")))
    b2cs = _b2cs_rows(_list(root.get("b2cs")))
    cdnr = _invoice_rows(_list(root.get("cdnr")), invoice_key="nt", note=True)
    hsn = _hsn_rows(root)
    docs = _doc_rows(root)
    summary = _suite_summary(b2b + b2cl + b2cs + cdnr)
    return [table for table in (
        _table("Summary", summary),
        _table("B2B", b2b),
        _table("B2CL", b2cl),
        _table("B2CS", b2cs),
        _table("CDNR", cdnr),
        _table("HSN", hsn),
        _table("Documents", docs),
    ) if table.rows]


def _suite_summary(rows: list[dict], name: str = "Summary") -> list[dict]:
    if not rows:
        return []
    return [{
        "Table": name,
        "Rows": len(rows),
        "Taxable Value": money(sum(_num(row.get("Taxable Value")) for row in rows)),
        "IGST": money(sum(_num(row.get("IGST")) for row in rows)),
        "CGST": money(sum(_num(row.get("CGST")) for row in rows)),
        "SGST": money(sum(_num(row.get("SGST")) for row in rows)),
        "Cess": money(sum(_num(row.get("Cess")) for row in rows)),
    }]


def gstr2a_tables(payload: Any) -> list[ReportTable]:
    root = _gstr1_root(payload)
    b2b = _invoice_rows(_list(root.get("b2b")))
    b2ba = _invoice_rows(_list(root.get("b2ba")))
    cdn = _invoice_rows(_list(root.get("cdn")), invoice_key="nt", note=True)
    cdnra = _invoice_rows(_list(root.get("cdnra")), invoice_key="nt", note=True)
    impg = _table_rows(root.get("impg"), "Import of Goods")
    isd = _table_rows(root.get("isd"), "ISD Credits")
    summary = _suite_summary(b2b + b2ba + cdn + cdnra)
    return [table for table in (
        _table("Summary", summary),
        _table("B2B", b2b),
        _table("B2B Amendments", b2ba),
        _table("Credit/Debit Notes", cdn),
        _table("CDN Amendments", cdnra),
        _table("Import of Goods", impg),
        _table("ISD Credits", isd),
    ) if table.rows]


def _table_rows(value, name: str) -> list[dict]:
    if isinstance(value, dict):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        items = []
    rows = []
    for item in items:
        item = _dict(item)
        rows.append({_pretty(key): (money(val) if _is_amount(key) else val)
                     for key, val in item.items() if not isinstance(val, (dict, list))})
    return rows


def _pretty(key: str) -> str:
    return key.replace("_", " ").title()


def _is_amount(key: str) -> bool:
    return key.lower() in {"txval", "iamt", "camt", "samt", "csamt", "val",
                           "igst", "cgst", "sgst", "cess", "tot"}


def gstr2b_tables(payload: Any) -> list[ReportTable]:
    root = _gstr1_root(payload)
    doc_root = _gstr2b.docs_root(root)
    b2b = _invoice_rows(_list(doc_root.get("b2b")))
    cdn = _invoice_rows(_list(doc_root.get("cdn") or doc_root.get("cdnr")),
                        invoice_key="nt", note=True)
    impg = _table_rows(doc_root.get("impg"), "Import of Goods")
    summary = []
    heads = _gstr2b.itc_available(payload)
    if any(heads.values()):
        summary.append({
            "Head": "ITC Available",
            "IGST": money(heads["igst"]),
            "CGST": money(heads["cgst"]),
            "SGST": money(heads["sgst"]),
            "Cess": money(heads["cess"]),
        })
    return [table for table in (
        _table("Summary", summary),
        _table("B2B", b2b),
        _table("Credit/Debit Notes", cdn),
        _table("Import of Goods", impg),
    ) if table.rows]


def gstr3b_tables(payload: Any) -> list[ReportTable]:
    root = _gstr1_root(payload)
    tables: list[ReportTable] = []

    # The portal nests the 3.1 boxes under sup_details; older fixtures put
    # osup_det at the root, so both shapes are read.
    sup = _dict(root.get("sup_details")) or root
    outward_boxes = (
        ("3.1(a) Outward taxable supplies (other than zero rated, nil rated and exempted)",
         "osup_det"),
        ("3.1(b) Outward taxable supplies (zero rated)", "osup_zero"),
        ("3.1(c) Other outward supplies (nil rated, exempted)", "osup_nil_exmp"),
        ("3.1(d) Inward supplies (liable to reverse charge)", "isup_rev"),
        ("3.1(e) Non-GST outward supplies", "osup_nongst"),
    )
    rows = []
    for label, key in outward_boxes:
        box = _dict(sup.get(key))
        if not box:
            continue
        rows.append({"Particulars": label,
                     "Taxable Value": money(box.get("txval")),
                     "IGST": money(box.get("iamt")),
                     "CGST": money(box.get("camt")),
                     "SGST": money(box.get("samt")),
                     "Cess": money(box.get("csamt"))})
    if rows:
        tables.append(_table("3.1 Outward Supplies", rows))

    inter = _dict(root.get("inter_sup"))
    if inter:
        rows = []
        for entry in _list(inter.get("unreg_details")):
            entry = _dict(entry)
            rows.append({"Place of Supply": entry.get("pos", ""),
                         "Taxable Value": money(entry.get("txval")),
                         "IGST": money(entry.get("iamt"))})
        if rows:
            tables.append(_table("3.2 Inter-State Supplies", rows))

    itc = _dict(root.get("itc_elg"))
    rows = []
    for entry in _list(itc.get("itc_avl")):
        entry = _dict(entry)
        rows.append({"ITC Type": entry.get("ty", ""),
                     "Taxable Value": "",
                     "IGST": money(entry.get("iamt")),
                     "CGST": money(entry.get("camt")),
                     "SGST": money(entry.get("samt")),
                     "Cess": money(entry.get("csamt"))})
    for entry in _list(itc.get("itc_rev")):
        entry = _dict(entry)
        rows.append({"ITC Type": f"Reversal: {entry.get('ty', '')}",
                     "Taxable Value": "",
                     "IGST": money(entry.get("iamt")),
                     "CGST": money(entry.get("camt")),
                     "SGST": money(entry.get("samt")),
                     "Cess": money(entry.get("csamt"))})
    if rows:
        tables.append(_table("4 Eligible ITC", rows))

    net = _dict(itc.get("itc_net"))
    if net:
        tables.append(_table("4(C) Net ITC Available", [{
            "IGST": money(net.get("iamt")),
            "CGST": money(net.get("camt")),
            "SGST": money(net.get("samt")),
            "Cess": money(net.get("csamt")),
        }]))

    inward = _dict(root.get("inward_sup"))
    if inward:
        details = _list(inward.get("isup_details"))
        if details:
            rows = [{"Type": _dict(entry).get("ty", ""),
                     "Inter-State": money(_dict(entry).get("inter")),
                     "Intra-State": money(_dict(entry).get("intra"))}
                    for entry in details]
            tables.append(_table("5 Exempt/Nil/Non-GST", rows))
        elif any(_dict(inward).get(key) for key in ("iamt", "camt", "samt", "csamt")):
            tables.append(_table("5 Exempt/Nil/Non-GST", [{
                "IGST": money(inward.get("iamt")),
                "CGST": money(inward.get("camt")),
                "SGST": money(inward.get("samt")),
                "Cess": money(inward.get("csamt")),
            }]))

    interest = _dict(root.get("intr_ltfee"))
    if interest:
        rows = []
        for key, label in (("intr_details", "Interest"), ("ltfee_details", "Late fee")):
            entry = _dict(interest.get(key))
            if not entry:
                continue
            rows.append({"Particulars": label,
                         "IGST": money(entry.get("iamt")),
                         "CGST": money(entry.get("camt")),
                         "SGST": money(entry.get("samt")),
                         "Cess": money(entry.get("csamt"))})
        if rows:
            tables.append(_table("5.1 Interest and Late Fee", rows))

    tables.extend(_payment_tables(root))
    return tables or [_table("Summary", [])]


def _head_row(head: dict) -> dict:
    """One payment debit, summed across the tax heads it carries.

    A debit carries either flat ``tx``/``intr``/``tot`` keys or one block per
    tax head (``igst``, ``cgst``, ``sgst``, ``cess``); both are summed.
    """
    head = _dict(head)
    if any(key in head for key in ("tx", "tot", "intr", "fee")):
        return {
            "Tax": money(head.get("tx")),
            "Interest": money(head.get("intr")),
            "Penalty": money(head.get("pen")),
            "Late Fee": money(head.get("fee")),
            "Total": money(head.get("tot")),
        }
    totals = {"Tax": 0.0, "Interest": 0.0, "Penalty": 0.0, "Late Fee": 0.0,
              "Total": 0.0}
    for name in ("igst", "cgst", "sgst", "cess"):
        block = _dict(head.get(name))
        if not block:
            continue
        totals["Tax"] += _num(block.get("tx"))
        totals["Interest"] += _num(block.get("intr"))
        totals["Penalty"] += _num(block.get("pen"))
        totals["Late Fee"] += _num(block.get("fee"))
        totals["Total"] += _num(block.get("tot"))
    return {key: money(value) for key, value in totals.items()}


def _payment_tables(root: dict) -> list[ReportTable]:
    """6.1 Payment of tax.

    The live portal nests this under ``taxpayble.bal.returnsDbCdredList`` and
    keys the amounts by tax head; the flat ``pdcash``/``pditc`` lists are the
    older shape. Both are read so a stored file of either vintage previews.
    """
    payable = _dict(root.get("taxpayble"))
    ledger = _dict(payable.get("returnsDbCdredList"))
    if not ledger:
        ledger = _dict(_dict(payable.get("bal")).get("returnsDbCdredList"))

    tables: list[ReportTable] = []
    paid = _dict(ledger.get("tax_paid"))
    for key, label in (("pd_by_cash", "6.1 Paid through cash"),
                       ("pd_by_itc", "6.1 Paid through ITC"),
                       ("pd_by_nls", "6.1 Paid by negative liability")):
        rows = [_head_row(entry) for entry in _list(paid.get(key))]
        if any(any(not _is_zero(value) for value in row.values()) for row in rows):
            tables.append(_table(label, rows))

    flat = []
    for key, label in (("pdcash", "Cash"), ("pditc", "ITC"),
                       ("pdcash_i", "Cash (interest)"), ("pditc_i", "ITC (interest)")):
        for entry in _list(payable.get(key)):
            entry = _dict(entry)
            flat.append({"Paid Through": label,
                         "IGST": money(entry.get("iamt")),
                         "CGST": money(entry.get("camt")),
                         "SGST": money(entry.get("samt")),
                         "Cess": money(entry.get("csamt")),
                         "Total": money(entry.get("tot"))})
    if flat:
        tables.append(_table("6.1 Payment of Tax", flat))

    net = _list(ledger.get("net_tax_pay"))
    if net:
        rows = []
        for entry in net:
            entry = _dict(entry)
            rows.append({"Tax Head": " · ".join(
                f"{head.upper()} {money(_dict(entry.get(head)).get('tot'))}"
                for head in ("igst", "cgst", "sgst", "cess")
                if not _is_zero(_dict(entry.get(head)).get("tot")))})
        rows = [row for row in rows if row["Tax Head"]]
        if rows:
            tables.append(_table("6.1 Net tax payable", rows))
    return tables


def tables_for(report_code: str, payload: Any) -> list[ReportTable]:
    code = (report_code or "").upper()
    if code == "GSTR1":
        return gstr1_tables(payload)
    if code == "GSTR2A":
        return gstr2a_tables(payload)
    if code == "GSTR2B":
        return gstr2b_tables(payload)
    if code == "GSTR3B":
        return gstr3b_tables(payload)
    return [_table("Data", _table_rows(payload, "Data"))]
