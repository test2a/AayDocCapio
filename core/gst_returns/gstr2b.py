"""GSTR-2B payload shape helpers.

The portal's GSTR-2B JSON puts documents under ``data.docdata`` and the ITC
summary under ``data.itcsumm.itcavl.<bucket>`` (for example ``nonrevsup``),
with tax heads named ``igst/cgst/sgst/cess``. Older fixtures and some
responses keep documents directly under ``data`` and the summary heads
directly under ``itcavl`` as ``iamt/camt/samt/csamt``. Both shapes are read
here so the viewer, normaliser and reconciliation reports agree.
"""

from __future__ import annotations

from typing import Any

HEADS = ("igst", "cgst", "sgst", "cess")

_HEAD_ALIASES = {
    "igst": ("igst", "iamt"),
    "cgst": ("cgst", "camt"),
    "sgst": ("sgst", "samt"),
    "cess": ("cess", "csamt"),
}


def data_root(payload: Any) -> dict:
    """The ``data`` object of a portal payload (or the payload itself)."""
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        return payload["data"]
    return payload if isinstance(payload, dict) else {}


def docs_root(root: dict) -> dict:
    """The object holding b2b/cdnr document groups."""
    docdata = root.get("docdata") if isinstance(root, dict) else None
    return docdata if isinstance(docdata, dict) else root


def _number(value: Any) -> float:
    try:
        return float(str(value).replace(",", "").strip() or 0)
    except (TypeError, ValueError):
        return 0.0


def head_value(container: Any, head: str) -> float:
    """One tax head from either portal naming style (igst or iamt)."""
    if not isinstance(container, dict):
        return 0.0
    for key in _HEAD_ALIASES.get(head, (head,)):
        if key in container and container[key] not in (None, ""):
            return _number(container[key])
    return 0.0


def itc_available(payload: Any) -> dict[str, float]:
    """ITC available from ``itcsumm.itcavl`` in either portal shape."""
    root = data_root(payload)
    summary = root.get("itcsumm") if isinstance(root.get("itcsumm"), dict) else {}
    available = summary.get("itcavl") if isinstance(summary.get("itcavl"), dict) else {}
    if not available:
        return {head: 0.0 for head in HEADS}
    # Older/fixture shape: heads sit directly on itcavl.
    direct_keys = {key for head in HEADS for key in _HEAD_ALIASES[head]}
    if direct_keys & set(available):
        return {head: head_value(available, head) for head in HEADS}
    # Portal shape: one bucket per ITC category (nonrevsup, revsup, isdc,
    # imports, othersup ...), each carrying its own head totals plus nested
    # per-table detail that must not be counted again.
    totals = {head: 0.0 for head in HEADS}
    for bucket in available.values():
        if not isinstance(bucket, dict):
            continue
        for head in HEADS:
            totals[head] += head_value(bucket, head)
    return totals
