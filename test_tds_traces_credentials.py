"""F-77 — TDS stores its ITD login and a separate TRACES login.

Synthetic placeholders only (Sample Client, testpass, etc.).
"""
import csv
import json
import os
import tempfile

from vault import VaultManager, portal_login


def _vault(tmp):
    return VaultManager(vault_path=os.path.join(tmp, "v.json"))


def test_tds_and_traces_logins_are_stored_separately_and_encrypted():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "v.json")
        v = VaultManager(vault_path=path)
        v.add_update_assessee(
            "Sample Client", "AABCP1234F", "01-01-1980", "testpass",
            tds_username="TDSUSER01", tds_password="tdspass1",
            traces_username="TRACESUSER01", traces_password="tracespass1",
            enable_income_tax=True, enable_tds=True)
        c = v.get_all_assessees()[0]
        assert (c["tds_username"], c["tds_password"]) == ("TDSUSER01", "tdspass1")
        assert (c["traces_username"], c["traces_password"]) == (
            "TRACESUSER01", "tracespass1")
        assert portal_login(c, "tds") == ("TDSUSER01", "tdspass1")
        assert portal_login(c, "traces") == ("TRACESUSER01", "tracespass1")
        raw = open(path, encoding="utf-8").read()
        assert "tracespass1" not in raw
        assert "traces_password_enc" in raw

    # Legacy record without TRACES fields still reads as blank.
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "v.json")
        v = VaultManager(vault_path=path)
        raw = json.load(open(path, encoding="utf-8"))
        raw["key_check"] = v.encrypt_password("automated_tax_app_key")
        raw["assessees"] = [{
            "id": "legacy-1", "name": "Sample Client", "pan": "AABCP1234F",
            "id_type": "PAN", "dob": "01-01-1980",
            "password_enc": v.encrypt_password("oldpass"),
            "tds_username": "TDSUSER01",
            "tds_password_enc": v.encrypt_password("tdspass1"),
            "email": "", "cc": "", "group": "", "credential_invalid": False,
            "enable_income_tax": False, "enable_gst": False, "enable_tds": True,
        }]
        json.dump(raw, open(path, "w", encoding="utf-8"))
        c = v.get_all_assessees()[0]
        assert (c["tds_username"], c["tds_password"]) == ("TDSUSER01", "tdspass1")
        assert (c["traces_username"], c["traces_password"]) == ("", "")


def test_traces_login_pair_must_be_complete():
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        for kwargs in (
            {"traces_username": "TRACESUSER01", "traces_password": ""},
            {"traces_username": "", "traces_password": "tracespass1"},
        ):
            try:
                v.add_update_assessee(
                    "Sample Client", "AABCP1234F", "01-01-1980", "testpass",
                    **kwargs)
            except ValueError as exc:
                assert "TRACES username and password" in str(exc)
            else:
                raise AssertionError("half a TRACES login should be refused")


def test_duplicate_traces_username_is_refused():
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        v.add_update_assessee(
            "Sample Client", "AABCP1234F", "01-01-1980", "testpass",
            traces_username="TRACESUSER01", traces_password="tracespass1",
            enable_income_tax=True, enable_tds=True)
        try:
            v.add_update_assessee(
                "Test User", "AABCP1235G", "01-01-1981", "testpass",
                traces_username=" tracesuser01 ", traces_password="tracespass2",
                enable_income_tax=True, enable_tds=True)
        except ValueError as exc:
            assert "TRACES username" in str(exc)
            assert "already exists" in str(exc)
            assert "Sample Client" in str(exc)
        else:
            raise AssertionError("duplicate TRACES username should be refused")


def test_resave_by_pan_with_blank_traces_keeps_stored_traces_login():
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        v.add_update_assessee(
            "Sample Client", "AABCP1234F", "01-01-1980", "testpass",
            tds_username="TDSUSER01", tds_password="tdspass1",
            traces_username="TRACESUSER01", traces_password="tracespass1",
            enable_income_tax=True, enable_tds=True)
        v.add_update_assessee(
            "Sample Client Renamed", "AABCP1234F", "01-01-1980", "newpass",
            tds_username="TDSUSER01", tds_password="tdspass1",
            enable_income_tax=True, enable_tds=True)
        c = v.get_all_assessees()[0]
        assert c["name"] == "Sample Client Renamed"
        assert (c["traces_username"], c["traces_password"]) == (
            "TRACESUSER01", "tracespass1")


def test_csv_import_reads_traces_columns():
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        path = os.path.join(tmp, "clients.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["Name", "PAN", "DOB", "Password",
                        "TDS Username", "TDS Password",
                        "TRACES Username", "TRACES Password",
                        "Enable Income Tax", "Enable GST", "Enable TDS"])
            w.writerow(["Sample Client", "AABCP1234F", "01-01-1980", "testpass",
                        "TDSUSER01", "tdspass1",
                        "TRACESUSER01", "tracespass1",
                        "Yes", "No", "Yes"])
        added, updated, errors = v.import_bulk(path)
        assert (added, updated, errors) == (1, 0, [])
        c = v.get_all_assessees()[0]
        assert (c["tds_username"], c["tds_password"]) == ("TDSUSER01", "tdspass1")
        assert (c["traces_username"], c["traces_password"]) == (
            "TRACESUSER01", "tracespass1")


def test_export_template_and_round_trip_include_traces_columns():
    with tempfile.TemporaryDirectory() as tmp:
        v = _vault(tmp)
        v.add_update_assessee(
            "Sample Client", "AABCP1234F", "01-01-1980", "testpass",
            tds_username="TDSUSER01", tds_password="tdspass1",
            traces_username="TRACESUSER01", traces_password="tracespass1",
            enable_income_tax=True, enable_tds=True)
        out = os.path.join(tmp, "export.csv")
        v.export_data(out)
        with open(out, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        assert rows[0]["TDS Username"] == "TDSUSER01"
        assert rows[0]["TRACES Username"] == "TRACESUSER01"
        assert rows[0]["TRACES Password"] == "tracespass1"

        v2dir = os.path.join(tmp, "two")
        os.makedirs(v2dir, exist_ok=True)
        v2 = _vault(v2dir)
        added, updated, errors = v2.import_bulk(out)
        assert errors == [] and added == 1 and updated == 0
        c = v2.get_all_assessees()[0]
        assert (c["tds_username"], c["tds_password"]) == ("TDSUSER01", "tdspass1")
        assert (c["traces_username"], c["traces_password"]) == (
            "TRACESUSER01", "tracespass1")

        template = os.path.join(tmp, "template.csv")
        v.generate_template(template)
        headers = next(csv.reader(open(template, encoding="utf-8")))
        assert "TRACES Username" in headers and "TRACES Password" in headers
        xlsx = os.path.join(tmp, "template.xlsx")
        v.generate_template(xlsx)
        from openpyxl import load_workbook
        wb = load_workbook(xlsx)
        sheet_headers = [cell.value for cell in wb["Clients"][1]]
        assert "TRACES Username" in sheet_headers
        assert "TRACES Password" in sheet_headers
