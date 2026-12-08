"""Regression: bulk import always returns (added, updated, errors).

Callers (app.bulk_import and every test) unpack three values. Early error
paths used to return a 2-tuple, which raised ValueError instead of showing the
warning dialog. Also covers that stored portal flags survive a CSV round-trip
even when the matching login is blank.
"""
import csv
import os
import tempfile

from vault import VaultManager


def _new_vault(tmp):
    return VaultManager(vault_path=os.path.join(tmp, "tax_vault.json"))


def _write(path, text):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        fh.write(text)


def test_import_bulk_error_paths_return_three_tuple():
    with tempfile.TemporaryDirectory() as tmp:
        v = _new_vault(tmp)

        missing = v.import_bulk(os.path.join(tmp, "nope.csv"))
        assert isinstance(missing, tuple) and len(missing) == 3
        assert missing[0] == 0 and missing[1] == 0 and missing[2]

        empty_path = os.path.join(tmp, "empty.csv")
        _write(empty_path, "")
        empty = v.import_bulk(empty_path)
        assert len(empty) == 3 and empty[2]

        missing_cols_path = os.path.join(tmp, "missing_cols.csv")
        _write(missing_cols_path, "Name\nSample Client\n")
        missing_cols = v.import_bulk(missing_cols_path)
        assert len(missing_cols) == 3 and missing_cols[2]

        bad_ext_path = os.path.join(tmp, "clients.txt")
        _write(bad_ext_path, "Name\nSample Client\n")
        bad_ext = v.import_bulk(bad_ext_path)
        assert len(bad_ext) == 3 and bad_ext[2]


def test_import_export_round_trips_stored_flags_without_login():
    with tempfile.TemporaryDirectory() as tmp:
        v = _new_vault(tmp)
        src = os.path.join(tmp, "clients.csv")
        _write(
            src,
            "Name,PAN,DOB,Password,Enable Income Tax,Enable GST,Enable TDS\n"
            "Sample Client,AABCP1234F,01-01-1990,testpass,Yes,Yes,No\n",
        )
        added, updated, errors = v.import_bulk(src)
        assert (added, updated, errors) == (1, 0, [])

        out = os.path.join(tmp, "export.csv")
        v.export_data(out)
        with open(out, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        assert len(rows) == 1
        row = rows[0]
        assert row["Enable Income Tax"] == "Yes"
        assert row["Enable GST"] == "Yes"
        assert row["Enable TDS"] == "No"
