"""Cascade-delete tests: removing a client purges its linked vault data."""

import copy
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.litigation.store import LitigationStore, _native_ids_match
from ui.eproceedings_model import build_cases as build_eproc_cases
from ui.gst_proceedings_model import build_cases as build_gst_cases
from vault import VaultManager

PAN_1 = "AABCP1234F"
PAN_2 = "AABCP1235G"
GST_1 = "GSTLOGIN01"
GST_2 = "OTHERGST01"
UID_1 = "it:AABCP1234F:01:AY_2024_25"
UID_2 = "it:AABCP1235G:01:AY_2024_25"
DOC_1 = f"it:{UID_1}#n1"
DOC_2 = f"it:{UID_2}#n1"


def _vault():
    tmp = tempfile.TemporaryDirectory()
    vault = VaultManager(vault_path=os.path.join(tmp.name, "v.json"))
    return tmp, vault


def _add_client(vault, pan, gst=""):
    return vault.add_update_assessee(
        "Sample Client", pan, "01-01-1980", "TestPass123",
        gst_username=gst,
        gst_password=("TestPass123" if gst else ""),
        enable_income_tax=True,
        enable_gst=bool(gst),
    )


def test_delete_client_cascades_all_linked_data():
    tmp, vault = _vault()
    try:
        c1 = _add_client(vault, PAN_1, GST_1)
        c2 = _add_client(vault, PAN_2, GST_2)
        store = LitigationStore(vault)

        m1 = store.add_matter(PAN_1, "Sample Client", "Matter one")
        m2 = store.add_matter(PAN_2, "Sample Client", "Matter two")
        store.add_fee(m1.id, "fee", "Fee one", 1000, "agreed")
        store.add_fee(m2.id, "fee", "Fee two", 2000, "agreed")

        store.set_case_closed(UID_1, True)
        store.set_case_closed(UID_2, True)
        store.set_doc_ignored(DOC_1, True)
        store.set_doc_ignored(DOC_2, True)
        store.add_hearing(UID_1, "15-Dec-2026")
        store.add_hearing(UID_2, "16-Dec-2026")

        for pan in (PAN_1, PAN_2):
            vault.record_download(pan, "AY 2024-25", "26as_pdf", "Done", "")
            vault.record_return_status(pan, "AY 2024-25", "Processed")
            vault.set_audit_applicable(pan, "AY 2024-25", True)

        vault.delete_assessee(c1)

        assert c1 not in {a["id"] for a in vault._get_raw()["assessees"]}
        assert c2 in {a["id"] for a in vault._get_raw()["assessees"]}

        assert store.matter(m1.id) is None
        assert store.matter(m2.id) is not None
        assert store.fees(m1.id) == []
        assert len(store.fees(m2.id)) == 1

        data = store.get()
        assert UID_1 not in data["cases"] and UID_2 in data["cases"]
        assert DOC_1 not in data["docs"] and DOC_2 in data["docs"]
        assert UID_1 not in data["hearings"] and UID_2 in data["hearings"]

        state = vault.get_setting("eproc_case_state", {})
        assert "AABCP1234F:01:AY_2024_25" not in state
        assert "AABCP1235G:01:AY_2024_25" in state

        raw = vault._get_raw()
        assert PAN_1 not in raw["download_history"]
        assert PAN_2 in raw["download_history"]
        assert PAN_1 not in raw["return_status_history"]
        assert PAN_2 in raw["return_status_history"]
        assert PAN_1 not in raw["audit_applicable"]
        assert PAN_2 in raw["audit_applicable"]

        assert set(raw["assessees"][0])  # vault remains readable
    finally:
        tmp.cleanup()


def test_gst_username_keyed_case_uids_are_removed():
    tmp, vault = _vault()
    try:
        c1 = _add_client(vault, PAN_1, GST_1)
        _add_client(vault, PAN_2, GST_2)
        store = LitigationStore(vault)

        store.set_case_closed("gst:GSTLOGIN01:01", True)
        store.set_case_closed("gst:OTHERGST01:01", True)
        store.set_case_closed("gst:XXGSTLOGIN01:01", True)

        vault.delete_assessee(c1)

        cases = store.get()["cases"]
        assert "gst:GSTLOGIN01:01" not in cases
        assert "gst:OTHERGST01:01" in cases
        assert "gst:XXGSTLOGIN01:01" in cases
    finally:
        tmp.cleanup()


def test_delete_nonexistent_client_changes_nothing():
    tmp, vault = _vault()
    try:
        _add_client(vault, PAN_1, GST_1)
        store = LitigationStore(vault)
        matter = store.add_matter(PAN_1, "Sample Client", "Matter")
        store.add_fee(matter.id, "fee", "Fee", 1000, "agreed")
        store.set_case_closed(UID_1, True)
        vault.record_download(PAN_1, "AY 2024-25", "26as_pdf", "Done", "")

        before = copy.deepcopy(vault._get_raw())
        vault.delete_assessee("does-not-exist")
        assert vault._get_raw() == before
    finally:
        tmp.cleanup()


def test_unrelated_client_data_is_untouched():
    tmp, vault = _vault()
    try:
        c1 = _add_client(vault, PAN_1, GST_1)
        _add_client(vault, PAN_2, GST_2)
        store = LitigationStore(vault)

        m1 = store.add_matter(PAN_1, "Sample Client", "Matter one")
        m2 = store.add_matter(PAN_2, "Sample Client", "Matter two")
        f1 = store.add_fee(m1.id, "fee", "Fee one", 1000, "agreed")
        f2 = store.add_fee(m2.id, "fee", "Fee two", 2000, "agreed")
        store.set_case_closed(UID_1, True)
        store.set_case_closed(UID_2, True)

        vault.delete_assessee(c1)

        assert store.matter(m2.id) is not None
        assert [f.id for f in store.fees(m2.id)] == [f2.id]
        assert store.matter(m1.id) is None
        assert store.fees(m1.id) == []
        assert store.case_closed(UID_2) is True
        assert store.case_closed(UID_1) is False
        assert UID_2 in store.get()["cases"]
        assert UID_1 not in store.get()["cases"]
    finally:
        tmp.cleanup()


def _write_gst_client(root, pan, name, notice_id="A"):
    base = os.path.join(root, f"{pan}-{name}", "GST-Proceedings")
    os.makedirs(base, exist_ok=True)
    meta = {
        "schema": 1,
        "module": "gst",
        "downloaded_at": "2026-02-02 10:00:00",
        "notices": [{
            "index": 1, "notice_type": "DRC-01", "ref_id": notice_id,
            "section": "61", "issued_on": "01-Jan-2026",
            "due_date": "01-Feb-2026", "status": "Pending",
            "responded": False, "is_order": False,
            "files": ["notice-01/a.pdf"],
        }],
    }
    with open(os.path.join(base, "_meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh)


def _write_eproc_client(root, pan, name, proc="1 - Scrutiny"):
    proc_dir = os.path.join(root, f"{pan}-{name}", "AY_2024_25",
                            "e-Proceedings", proc)
    os.makedirs(proc_dir, exist_ok=True)
    with open(os.path.join(proc_dir, "notice.pdf"), "wb") as fh:
        fh.write(b"%PDF-1.4\n")


def test_gst_tab_hides_clients_missing_from_vault():
    with tempfile.TemporaryDirectory() as tmp:
        _write_gst_client(tmp, PAN_1, "Sample Client")
        _write_gst_client(tmp, PAN_2, "Sample Two")

        only = build_gst_cases(tmp, [{"pan": PAN_1, "name": "Sample Client"}])
        assert {case.client_key for case in only} == {PAN_1}

        both = build_gst_cases(tmp, [])
        assert {case.client_key for case in both} == {PAN_1, PAN_2}


def test_eproc_tab_hides_clients_missing_from_vault():
    with tempfile.TemporaryDirectory() as tmp:
        _write_eproc_client(tmp, PAN_1, "Sample Client")
        _write_eproc_client(tmp, PAN_2, "Sample Two")

        only = build_eproc_cases(tmp, [{"pan": PAN_1, "name": "Sample Client"}])
        assert {case.pan for case in only} == {PAN_1}

        both = build_eproc_cases(tmp, [])
        assert {case.pan for case in both} == {PAN_1, PAN_2}


def test_deleting_client_hides_its_gst_and_eproc_cases():
    tmp, vault = _vault()
    try:
        c1 = _add_client(vault, PAN_1, GST_1)
        _add_client(vault, PAN_2, GST_2)
        root = tmp.name
        for pan, name in ((PAN_1, "Sample Client"), (PAN_2, "Sample Two")):
            _write_gst_client(root, pan, name)
            _write_eproc_client(root, pan, name)

        before = vault.get_all_assessees()
        assert {c.client_key for c in build_gst_cases(root, before)} == {
            PAN_1, PAN_2}
        assert {c.pan for c in build_eproc_cases(root, before)} == {
            PAN_1, PAN_2}

        vault.delete_assessee(c1)

        after = vault.get_all_assessees()
        assert {c.client_key for c in build_gst_cases(root, after)} == {PAN_2}
        assert {c.pan for c in build_eproc_cases(root, after)} == {PAN_2}
    finally:
        tmp.cleanup()


def test_uid_identifier_matching_is_segment_based():
    assert _native_ids_match("AABCP1234F:01:AY_2024_25", {PAN_1})
    assert _native_ids_match("AABCP1234F:01:AY_2024_25#n1", {PAN_1})
    assert _native_ids_match("GSTLOGIN01:01", {GST_1})
    assert not _native_ids_match("XAABCP1234F:01", {PAN_1})
    assert not _native_ids_match("AABCP1234F2:01", {PAN_1})
    assert not _native_ids_match("OTHER:01", {PAN_1})
