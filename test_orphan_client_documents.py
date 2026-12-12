"""B-145 — documents of a client that is not in the vault stay hidden.

Every view that lists downloaded documents reads the folders on disk. When a
client's folder outlives the client (quarantine switched off, a failed move,
folders copied in, a restored backup) the notices, orders and challans must
not appear — and must come back, untouched, once the client is added again
with the same PAN / GST username / TAN.

Synthetic placeholders only (``Sample Client``, ``AABCP1234F``,
``GSTLOGIN01``, ``ABCD12345E``).
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from automation.challan_index import scan_saved_challans
from core.client_presence import (
    VaultIdentities,
    has_client,
    identities_from_clients,
    normalise,
)


PAN = "AABCP1234F"
PAN_B = "AABCP1235G"
GST_USER = "GSTLOGIN01"
TAN = "ABCD12345E"


def _client(pan=PAN, name="Sample Client", **extra):
    record = {"pan": pan, "name": name}
    record.update(extra)
    return record


def _write_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


def _touch(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(b"%PDF-1.4\n")


def _it_case(root: str, pan: str = PAN, name: str = "Sample Client") -> None:
    _write_json(os.path.join(
        root, f"{pan}-{name}", "AY_2024_25", "e-Proceedings", "01_Scrutiny",
        "_meta.json"), {
        "proceeding": {"name": "Scrutiny Assessment", "ay": "2024-25",
                       "status": "Open"},
        "downloaded_at": "2026-12-01 10:00:00",
        "notices": [{"index": 1, "ref_id": "NT-1", "description": "Notice",
                     "issued_on": "01-Nov-2026", "response_due": "30-Nov-2026",
                     "responded": False, "section": "143(2)",
                     "files": ["notice-01/notice.pdf"]}],
    })


def _gst_case(root: str, key: str = GST_USER,
              name: str = "Sample Client") -> None:
    _write_json(os.path.join(
        root, f"{key}-{name}", "GST-Proceedings", "_meta.json"), {
        "schema": 2,
        "downloaded_at": "2026-12-01 10:00:00",
        "notices": [{"index": 1, "notice_type": "DRC-01", "ref_id": "R-1",
                     "issued_on": "01-Nov-2026", "due_date": "30-Nov-2026",
                     "status": "Pending", "responded": False,
                     "is_order": False, "files": ["notice-01/a.pdf"]}],
    })


def _challan(root: str, identity: str, folder: str = "Tax Challans (Paid)") -> None:
    _touch(os.path.join(
        root, f"{identity}-Sample Client", "TY_2026_27", folder,
        f"{identity}-Challan-2026_27-CIN123-Advance_Tax.pdf"))


# ---------------------------------------------------------------------------
# The shared rule
# ---------------------------------------------------------------------------

def test_normalise_and_identity_set():
    assert normalise(" aabcp1234f ") == PAN
    assert normalise(None) == ""
    identities = identities_from_clients([
        _client(), _client(PAN_B, "Second Client", gst_username="gstlogin01"),
        _client("", "Deductor", tds_username=TAN),
        None, {"pan": ""},
    ])
    assert isinstance(identities, VaultIdentities)
    assert identities.keys == frozenset({PAN, PAN_B, "GSTLOGIN01", TAN})
    assert identities.present is True
    assert has_client(identities, PAN.lower()) is True
    assert has_client(identities, PAN) is True
    assert has_client(identities, "AABCP1234Z") is False
    assert has_client(identities, "") is False


def test_identity_set_from_mapping_and_empty():
    assert identities_from_clients({PAN: "Sample Client"}).keys == frozenset()
    empty = identities_from_clients([])
    assert empty.present is False
    assert has_client(None, PAN) is True     # no list supplied → no filtering


# ---------------------------------------------------------------------------
# Income Tax e-Proceedings
# ---------------------------------------------------------------------------

def test_it_proceedings_hidden_until_client_added_back(tmp_path):
    from ui.eproceedings_model import build_cases

    root = str(tmp_path)
    _it_case(root)
    assessees = [{"pan": PAN, "name": "Sample Client"}]

    assert len(build_cases(root, assessees)) == 1
    # Client deleted: the folder is still on disk, nothing may show.
    assert build_cases(root, []) == []
    assert build_cases(root, [{"pan": PAN_B, "name": "Second Client"}]) == []
    # Added back with the same PAN: the notice returns, file untouched.
    assert len(build_cases(root, assessees)) == 1


def test_it_proceedings_keep_only_present_clients(tmp_path):
    from ui.eproceedings_model import build_cases

    root = str(tmp_path)
    _it_case(root, PAN, "Sample Client")
    _it_case(root, PAN_B, "Second Client")

    cases = build_cases(root, [{"pan": PAN, "name": "Sample Client"}])
    assert {case.pan for case in cases} == {PAN}
    both = build_cases(root, [{"pan": PAN, "name": "Sample Client"},
                              {"pan": PAN_B, "name": "Second Client"}])
    assert {case.pan for case in both} == {PAN, PAN_B}


def test_other_pan_runs_need_only_the_owner(tmp_path):
    """F-55 "Of Other PAN/TAN" runs belong to the login client (owner)."""
    from ui.eproceedings_model import build_cases

    root = str(tmp_path)
    other = os.path.join(
        root, f"{PAN_B}-Representative", "AY_2025_26", "e-Proceedings",
        "of-other-pan", f"{PAN}-Sample_Pvt_Ltd", "01_Assessment_Proceeding")
    os.makedirs(other)
    assessees = [{"pan": PAN_B, "name": "Representative"}]

    assert len(build_cases(root, assessees)) == 1
    assert build_cases(root, []) == []


# ---------------------------------------------------------------------------
# GST Proceedings
# ---------------------------------------------------------------------------

def test_gst_proceedings_hidden_until_client_added_back(tmp_path):
    from ui.gst_proceedings_model import build_cases

    root = str(tmp_path)
    _gst_case(root)
    assessees = [{"pan": "", "name": "Sample Client", "gst_username": GST_USER}]

    assert len(build_cases(root, assessees)) == 1
    assert build_cases(root, []) == []
    assert build_cases(root, [{"pan": PAN, "name": "Sample Client"}]) == []
    assert len(build_cases(root, assessees)) == 1


def test_gst_proceedings_match_a_pan_keyed_folder(tmp_path):
    from ui.gst_proceedings_model import build_cases

    root = str(tmp_path)
    _gst_case(root, PAN, "Sample Client")

    assert len(build_cases(root, [{"pan": PAN, "name": "Sample Client"}])) == 1
    assert build_cases(root, []) == []


# ---------------------------------------------------------------------------
# View Challans
# ---------------------------------------------------------------------------

def test_challans_hidden_until_client_added_back(tmp_path):
    root = str(tmp_path)
    _challan(root, PAN)
    clients = [{"pan": PAN, "name": "Sample Client"}]

    assert len(scan_saved_challans(root, clients)) == 1
    assert scan_saved_challans(root, []) == []
    assert scan_saved_challans(root, [{"pan": PAN_B, "name": "Other"}]) == []
    assert len(scan_saved_challans(root, clients)) == 1


def test_tds_challans_need_the_deductor_login(tmp_path):
    root = str(tmp_path)
    _challan(root, TAN)
    deductor = [{"pan": "", "name": "Deductor", "tds_username": TAN}]

    assert len(scan_saved_challans(root, deductor)) == 1
    assert scan_saved_challans(root, []) == []
    # The TDS login is the identity, so a different client's PAN is no help.
    assert scan_saved_challans(root, [{"pan": PAN, "name": "Sample Client"}]) == []


def test_challans_inside_an_underscore_folder_are_never_listed(tmp_path):
    root = str(tmp_path)
    _challan(root, PAN)
    _touch(os.path.join(
        root, "_Deleted Clients", f"{PAN}-Sample Client-20261212-101010",
        "TY_2026_27", "Tax Challans (Paid)",
        f"{PAN}-Challan-2026_27-CIN123-Advance_Tax.pdf"))
    rows = scan_saved_challans(root, [{"pan": PAN, "name": "Sample Client"}])
    assert len(rows) == 1
    assert "_Deleted Clients" not in rows[0]["path"]


def test_loose_challan_folder_without_identity_still_listed(tmp_path):
    root = str(tmp_path)
    _touch(os.path.join(root, "Challans",
                        "AABCP1234F-Challan-2025_26-CIN9-Self.pdf"))
    rows = scan_saved_challans(root, [{"pan": PAN, "name": "Sample Client"}])
    assert len(rows) == 1

    _touch(os.path.join(root, "Challans", "scan-copy.pdf"))
    loose = [r for r in scan_saved_challans(root, []) if r["filename"] == "scan-copy.pdf"]
    assert len(loose) == 1


# ---------------------------------------------------------------------------
# End to end — the real delete cascade, then the real readers
# ---------------------------------------------------------------------------

def test_delete_archive_is_hidden_in_every_view_then_restored(tmp_path):
    from core.client_delete import delete_clients
    from ui.eproceedings_model import build_cases as it_cases
    from ui.gst_proceedings_model import build_cases as gst_cases
    from vault import VaultManager

    root = str(tmp_path / "downloads")
    os.makedirs(root)
    vault = VaultManager(vault_path=str(tmp_path / "v.json"))
    assessee_id = vault.add_update_assessee(
        "Sample Client", PAN, "01-01-1990", "testpass",
        gst_username=GST_USER, gst_password="testpass",
        enable_income_tax=True, enable_gst=True, enable_tds=False)
    _it_case(root)
    _gst_case(root)
    _challan(root, PAN)

    clients = vault.get_all_assessees()
    assert len(it_cases(root, clients)) == 1
    assert len(gst_cases(root, clients)) == 1
    assert len(scan_saved_challans(root, clients)) == 1

    # The normal delete: the client's folders move to "_Deleted Clients".
    # The files survive there on purpose, so nothing may list them while the
    # client is gone — and they come back if the same folders are restored.
    delete_clients(vault, [assessee_id], root=root)
    assert os.path.isdir(os.path.join(root, "_Deleted Clients"))

    after = vault.get_all_assessees()
    assert after == []
    assert it_cases(root, after) == []
    assert gst_cases(root, after) == []
    assert scan_saved_challans(root, after) == []
    # Even walked as the download root itself, the archive yields nothing.
    archive = os.path.join(root, "_Deleted Clients")
    assert it_cases(archive, after) == []
    assert gst_cases(archive, after) == []
    assert scan_saved_challans(archive, after) == []

    # The client is added back by hand (and the folders put back, as a
    # restore from backup would): everything returns, files untouched.
    archived = [name for name in os.listdir(archive)
                if not name.startswith("_")]
    for name in archived:
        os.rename(os.path.join(archive, name),
                  os.path.join(root, name.rsplit("-", 2)[0]))
    vault.add_update_assessee(
        "Sample Client", PAN, "01-01-1990", "testpass",
        gst_username=GST_USER, gst_password="testpass",
        enable_income_tax=True, enable_gst=True, enable_tds=False)
    again = vault.get_all_assessees()
    assert len(it_cases(root, again)) == 1
    assert len(gst_cases(root, again)) == 1
    assert len(scan_saved_challans(root, again)) == 1


if __name__ == "__main__":
    import inspect
    import tempfile
    from pathlib import Path

    for name, func in sorted(globals().items()):
        if name.startswith("test_") and callable(func):
            params = inspect.signature(func).parameters
            if params:
                with tempfile.TemporaryDirectory() as tmp:
                    func(Path(tmp))
            else:
                func()
            print(f"ok  {name}")
