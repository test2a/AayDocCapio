# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 Phase 3 Computation of Income web API (synthetic data)."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import tempfile
from pathlib import Path

from openpyxl import load_workbook

from server.auth import ensure_access_token
from tests import income_tax_fixtures as fx

PAN = "AABCP1234F"
CLIENT_NAME = "Sample Client"
DOB = "01-01-1990"
PASSWORD = "testpass"
AY_VALUE = "2025-26"

CLIENT_FOLDER = f"{PAN}-{CLIENT_NAME}"


def _add_sample_client(
    vault,
    *,
    name: str = CLIENT_NAME,
    pan: str = PAN,
    dob: str = DOB,
    password: str = PASSWORD,
) -> str:
    return vault.add_update_assessee(
        name=name,
        pan=pan,
        dob=dob,
        password=password,
        enable_income_tax=True,
        enable_gst=False,
        enable_tds=False,
    )


def _encrypt_ais(data: dict, pan: str, dob: str) -> bytes:
    """Encrypt a decrypted AIS dict in the ITD file format the app decrypts."""
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    iv = os.urandom(16)
    salt = os.urandom(16)
    password = (pan.lower() + "GQ39%*g" + dob.replace("-", "")).encode("utf-8")
    key = hashlib.pbkdf2_hmac("sha256", password, salt, 1000, dklen=32)
    padder = padding.PKCS7(128).padder()
    padded = padder.update(json.dumps(data).encode("utf-8")) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    encryptor = cipher.encryptor()
    ciphertext = encryptor.update(padded) + encryptor.finalize()
    return (
        iv.hex().encode("ascii")
        + salt.hex().encode("ascii")
        + base64.b64encode(ciphertext)
    )


def _ay_dir(root: Path) -> Path:
    return root / CLIENT_FOLDER / "AY_2025_26"


def _seed_itr(ay_dir: Path, content: str | None = None) -> Path:
    folder = ay_dir / "ITR Returns" / "Original-01-01-2026-123"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "123456-ITR-1.json"
    path.write_text(
        content if content is not None else json.dumps(fx.itr1_data()),
        encoding="utf-8",
    )
    return path


def _seed_26as(ay_dir: Path) -> Path:
    folder = ay_dir / "26AS"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "26AS-2025_26.txt"
    path.write_text(fx.form_26as_txt(), encoding="utf-8")
    return path


def _seed_ais(ay_dir: Path) -> Path:
    folder = ay_dir / "AIS-TIS"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "AIS-2024_25.json"
    path.write_bytes(_encrypt_ais(fx.ais_decrypted_data(), PAN, DOB))
    return path


def _assert_no_secrets(text: str) -> None:
    for secret in (PASSWORD, DOB):
        assert secret not in text
    lowered = text.lower()
    assert "password" not in lowered
    assert "dob" not in lowered


def test_computation_options_and_validation(build_client, vault, tmp_path):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    client, _ctx = build_client()

    res = client.get("/api/income-tax/computation/options")
    assert res.status_code == 200, res.text
    body = res.json()
    assert isinstance(body["years"], list)
    assert body["years"]
    for item in body["years"]:
        assert set(item) == {"label", "year_type", "value"}
        assert item["year_type"] in ("AY", "TY")
        assert item["label"]
        assert item["value"]
    assert {
        "label": "AY 2025-26 (FY 2024-25)",
        "year_type": "AY",
        "value": AY_VALUE,
    } in body["years"]
    assert str(tmp_path) not in res.text
    _assert_no_secrets(res.text)

    bad_requests = (
        {"year_type": "FY", "value": AY_VALUE},
        {"year_type": "AY", "value": ""},
        {"year_type": "AY", "value": "1999-00"},
        {"year_type": "TY", "value": AY_VALUE},
    )
    for extra in bad_requests:
        bad = client.get(
            "/api/income-tax/computation",
            params={"client_id": client_id, **extra},
        )
        assert bad.status_code == 400, extra
        assert bad.json()["detail"] == "Choose a valid year."
        assert str(tmp_path) not in bad.text

    bad_download = client.get(
        "/api/income-tax/computation/download",
        params={"client_id": client_id, "year_type": "AY", "value": "1999-00"},
    )
    assert bad_download.status_code == 400
    assert bad_download.json()["detail"] == "Choose a valid year."

    unknown = client.get(
        "/api/income-tax/computation",
        params={
            "client_id": "missing",
            "year_type": "AY",
            "value": AY_VALUE,
        },
    )
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "Client not found."


def test_computation_view_and_download(
    build_client, vault, tmp_path, monkeypatch
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    ay_dir = _ay_dir(tmp_path)
    _seed_itr(ay_dir)
    _seed_26as(ay_dir)
    _seed_ais(ay_dir)

    client, _ctx = build_client()
    res = client.get(
        "/api/income-tax/computation",
        params={
            "client_id": client_id,
            "year_type": "AY",
            "value": AY_VALUE,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["available"] is True
    assert body["client_id"] == client_id
    assert body["client_name"] == CLIENT_NAME
    assert body["year_type"] == "AY"
    assert body["value"] == AY_VALUE
    assert body["label"] == "AY 2025-26 (FY 2024-25)"

    coverage = body["coverage"]
    assert coverage["itr_found"] is True
    assert coverage["itr_filings"]
    assert coverage["statement_found"] is True
    assert coverage["statement_kind"] == "26AS"
    assert coverage["ais_found"] is True
    assert coverage["tis_found"] is False
    assert isinstance(coverage["gaps"], list)
    assert "ITR JSON: found" in coverage["description"]
    assert "26AS: found" in coverage["description"]

    assert body["rows_a"]
    assert body["rows_b"]
    for row in body["rows_a"] + body["rows_b"]:
        assert set(row) == {"section", "label", "amount", "source"}
        assert isinstance(row["amount"], (int, float))
    labels_a = [row["label"] for row in body["rows_a"]]
    assert "Gross Total Income" in labels_a
    assert "Total Income" in labels_a
    assert any(row["section"] == "Chapter VI-A" for row in body["rows_a"])
    assert any(row["label"] == "Refund due" for row in body["rows_b"])

    reconciliation = body["reconciliation"]
    assert reconciliation
    for flag in reconciliation:
        assert set(flag) == {
            "kind", "key", "label", "itr_amount", "source_amount",
            "difference", "state",
        }
    states = {flag["state"] for flag in reconciliation}
    assert "differs" in states
    assert "matched" in states

    # One TDS info code and one SFT code in the synthetic AIS export.
    assert body["ais_item_count"] == 2
    assert isinstance(body["gaps"], list)
    assert body["message"] == coverage["description"]
    download_url = body["download_url"]
    assert download_url.startswith("/api/income-tax/computation/download?")
    assert "client_id=" in download_url
    assert "year_type=AY" in download_url
    assert "value=2025-26" in download_url

    response_text = res.text
    assert str(tmp_path) not in response_text
    assert "AIS-2024_25.json" not in response_text
    assert "123456-ITR-1.json" not in response_text
    _assert_no_secrets(response_text)

    # Download returns a real workbook and cleans its temporary folder.
    created: list[str] = []
    real_mkdtemp = tempfile.mkdtemp

    def tracking_mkdtemp(*args, **kwargs):
        path = real_mkdtemp(*args, **kwargs)
        created.append(path)
        return path

    monkeypatch.setattr(tempfile, "mkdtemp", tracking_mkdtemp)
    download = client.get(
        "/api/income-tax/computation/download",
        params={
            "client_id": client_id,
            "year_type": "AY",
            "value": AY_VALUE,
        },
    )
    assert download.status_code == 200, download.text
    assert download.content.startswith(b"PK")
    assert download.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    disposition = download.headers.get("content-disposition", "").lower()
    assert "attachment" in disposition
    assert f"computation_{PAN}_{AY_VALUE}.xlsx".lower() in disposition
    workbook = load_workbook(io.BytesIO(download.content))
    assert "Part A - Income" in workbook.sheetnames
    assert str(tmp_path) not in download.headers.get(
        "content-disposition", "")
    assert created
    assert not Path(created[-1]).exists()


def test_computation_missing_itr_returns_unavailable(build_client, vault, tmp_path):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    ay_dir = _ay_dir(tmp_path)
    _seed_26as(ay_dir)

    client, _ctx = build_client()
    params = {
        "client_id": client_id,
        "year_type": "AY",
        "value": AY_VALUE,
    }
    res = client.get("/api/income-tax/computation", params=params)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["available"] is False
    assert body["message"] == "ITR JSON is required to build the computation."
    assert body["rows_a"] == []
    assert body["rows_b"] == []
    assert body["reconciliation"] == []
    assert body["ais_item_count"] == 0
    assert body["coverage"]["itr_found"] is False
    assert body["coverage"]["statement_found"] is True
    assert any("ITR JSON" in gap for gap in body["gaps"])
    assert body["download_url"].startswith(
        "/api/income-tax/computation/download?")
    assert str(tmp_path) not in res.text
    _assert_no_secrets(res.text)

    download = client.get(
        "/api/income-tax/computation/download", params=params)
    assert download.status_code == 400
    assert download.json()["detail"] == (
        "ITR JSON is required to build the computation.")
    assert str(tmp_path) not in download.text


def test_computation_malformed_itr_returns_plain_400(build_client, vault, tmp_path):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    ay_dir = _ay_dir(tmp_path)
    _seed_itr(ay_dir, content="{not valid json at all")
    _seed_26as(ay_dir)

    client, _ctx = build_client()
    params = {
        "client_id": client_id,
        "year_type": "AY",
        "value": AY_VALUE,
    }
    res = client.get("/api/income-tax/computation", params=params)
    assert res.status_code == 400
    assert res.json()["detail"] == "Could not read the ITR JSON."
    assert str(tmp_path) not in res.text
    assert "Traceback" not in res.text
    assert "JSONDecodeError" not in res.text

    download = client.get(
        "/api/income-tax/computation/download", params=params)
    assert download.status_code == 400
    assert download.json()["detail"] == "Could not read the ITR JSON."
    assert str(tmp_path) not in download.text


def test_computation_unreadable_ais_is_a_gap_not_a_failure(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault)
    ay_dir = _ay_dir(tmp_path)
    _seed_itr(ay_dir)
    _seed_26as(ay_dir)
    folder = ay_dir / "AIS-TIS"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "AIS-2024_25.json").write_text("{}", encoding="utf-8")

    client, _ctx = build_client()
    res = client.get(
        "/api/income-tax/computation",
        params={
            "client_id": client_id,
            "year_type": "AY",
            "value": AY_VALUE,
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["available"] is True
    assert "Could not read AIS JSON." in body["gaps"]
    assert str(tmp_path) not in res.text
    _assert_no_secrets(res.text)


def test_computation_endpoints_require_auth_in_token_mode(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    ensure_access_token(vault)
    client_id = _add_sample_client(vault)
    ay_dir = _ay_dir(tmp_path)
    _seed_itr(ay_dir)
    _seed_26as(ay_dir)

    client, _ctx = build_client(auth_mode="token")
    requests = (
        ("/api/income-tax/computation/options", {}),
        (
            "/api/income-tax/computation",
            {"client_id": client_id, "year_type": "AY", "value": AY_VALUE},
        ),
        (
            "/api/income-tax/computation/download",
            {"client_id": client_id, "year_type": "AY", "value": AY_VALUE},
        ),
    )
    for url, params in requests:
        res = client.get(url, params=params)
        assert res.status_code == 401, url
        assert res.json()["detail"] == "Sign in required."
