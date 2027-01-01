# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the F-74 Phase 2 files API and core helpers (synthetic data only)."""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest

from core.files import (
    FileAccessError,
    client_folders,
    convert_file,
    create_zip,
    download_file,
    list_files,
    list_folders,
)
from server.auth import ensure_access_token

REQUEST_HEADERS = {"X-Requested-With": "AayDocCapioWeb"}

PAN = "AABCP1234F"
OTHER_PAN = "AABCP9876F"
GST_USERNAME = "GSTUSER01"
CLIENT_NAME = "Sample Client"
DOB = "01-01-1990"
PASSWORD = "testpass"

PAN_FOLDER = f"{PAN}-{CLIENT_NAME}"
GST_FOLDER = f"{GST_USERNAME}-{CLIENT_NAME}"


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _require_symlink(src: Path, dst: Path) -> None:
    try:
        os.symlink(src, dst, target_is_directory=src.is_dir())
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlinks are not available on this platform: {exc}")


def _add_sample_client(
    vault,
    *,
    name: str = CLIENT_NAME,
    pan: str = PAN,
    dob: str = DOB,
    password: str = PASSWORD,
    gst_username: str = "",
    enable_income_tax: bool = True,
) -> str:
    return vault.add_update_assessee(
        name=name,
        pan=pan,
        dob=dob,
        password=password,
        gst_username=gst_username,
        gst_password=PASSWORD if gst_username else "",
        enable_income_tax=enable_income_tax,
        enable_gst=bool(gst_username),
        enable_tds=False,
    )


def _client_record(vault, client_id: str) -> dict:
    return next(
        c for c in vault.get_all_assessees() if str(c.get("id")) == str(client_id)
    )


def _assert_no_secrets(text: str) -> None:
    for secret in (PASSWORD, DOB):
        assert secret not in text
    lowered = text.lower()
    assert "password" not in lowered
    assert "dob" not in lowered
    assert "_enc" not in lowered


# ---------------------------------------------------------------------------
# Core files helpers
# ---------------------------------------------------------------------------

def test_client_folder_matching_and_list_folders(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    pan_dir = tmp_path / PAN_FOLDER
    pan_year = pan_dir / "AY_2024-25"
    _write(pan_year / "a.txt", b"hello")
    _write(pan_year / "nested" / "b.pdf", b"123456")

    gst_dir = tmp_path / GST_FOLDER
    gst_year = gst_dir / "FY-2025-26"
    _write(gst_year / "gst.txt", b"gst")

    # Unrelated folders and a folder with merely a similar prefix must not match.
    (tmp_path / f"{PAN}2-{CLIENT_NAME}").mkdir()
    (tmp_path / "UNRELATED-Folder").mkdir()

    matched = client_folders(str(tmp_path), client)
    assert {p.name for p in matched} == {PAN_FOLDER, GST_FOLDER}
    assert len(matched) == 2

    folders = list_folders(str(tmp_path), client)
    by_id = {entry["id"]: entry for entry in folders}
    assert set(by_id) == {
        f"{PAN_FOLDER}/AY_2024-25",
        f"{GST_FOLDER}/FY-2025-26",
    }
    assert by_id[f"{PAN_FOLDER}/AY_2024-25"] == {
        "id": f"{PAN_FOLDER}/AY_2024-25",
        "label": "AY 2024-25",
        "folder_name": "AY_2024-25",
        "client_folder": PAN_FOLDER,
        "file_count": 2,
        "total_size": 11,
        "total_size_label": "11 B",
    }
    gst_entry = by_id[f"{GST_FOLDER}/FY-2025-26"]
    assert gst_entry["label"] == "FY 2025-26"
    assert gst_entry["folder_name"] == "FY-2025-26"
    assert gst_entry["client_folder"] == GST_FOLDER
    assert gst_entry["file_count"] == 1
    assert gst_entry["total_size"] == 3
    assert gst_entry["total_size_label"] == "3 B"

    # Client with no matching folder gets an empty list.
    no_folder_id = _add_sample_client(vault, pan=OTHER_PAN, gst_username="")
    no_folder_client = _client_record(vault, no_folder_id)
    assert client_folders(str(tmp_path), no_folder_client) == []
    assert list_folders(str(tmp_path), no_folder_client) == []


def test_list_files_returns_nested_relative_paths(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "top.txt", b"top")
    _write(folder / "empty.bin", b"")
    _write(folder / "sub" / "deep" / "report.pdf", b"pdfdata")

    folder_id = f"{PAN_FOLDER}/AY_2024-25"
    result = list_files(str(tmp_path), client, folder_id)
    assert result["folder"] == folder_id

    files = {item["relative_path"]: item for item in result["files"]}
    assert set(files) == {"empty.bin", "top.txt", "sub/deep/report.pdf"}
    assert all("\\" not in path for path in files)
    assert files["top.txt"]["name"] == "top.txt"
    assert files["top.txt"]["size"] == 3
    assert files["top.txt"]["size_label"] == "3 B"
    assert files["top.txt"]["ext"] == "txt"
    assert files["top.txt"]["can_convert"] is True
    assert files["sub/deep/report.pdf"]["ext"] == "pdf"
    assert files["sub/deep/report.pdf"]["can_convert"] is False
    assert files["sub/deep/report.pdf"]["size"] == 7
    assert files["empty.bin"]["size"] == 0
    assert files["empty.bin"]["size_label"] == "0 B"
    for item in result["files"]:
        assert set(item) == {
            "name",
            "relative_path",
            "size",
            "size_label",
            "modified",
            "ext",
            "can_convert",
        }
        assert isinstance(item["can_convert"], bool)


def test_list_files_skips_symlinks(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "real.txt", b"real")
    outside_file = tmp_path / "outside.txt"
    _write(outside_file, b"outside")
    outside_dir = tmp_path / "outside-dir"
    _write(outside_dir / "hidden.txt", b"hidden")

    _require_symlink(outside_file, folder / "link.txt")
    _require_symlink(outside_dir, folder / "linked-dir")

    result = list_files(str(tmp_path), client, f"{PAN_FOLDER}/AY_2024-25")
    paths = {item["relative_path"] for item in result["files"]}
    assert paths == {"real.txt"}


def test_download_file_returns_file_inside_folder(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "sub" / "report.pdf", b"pdfdata")
    folder_id = f"{PAN_FOLDER}/AY_2024-25"

    target = download_file(str(tmp_path), client, folder_id, "sub/report.pdf")
    assert target == (folder / "sub" / "report.pdf").resolve()
    assert target.read_bytes() == b"pdfdata"

    # Backslash separators from the browser are normalised.
    target_backslash = download_file(
        str(tmp_path), client, folder_id, "sub\\report.pdf"
    )
    assert target_backslash == target

    with pytest.raises(FileAccessError):
        download_file(str(tmp_path), client, folder_id, "missing.txt")
    with pytest.raises(FileAccessError):
        download_file(str(tmp_path), client, folder_id, "")


def test_download_file_rejects_path_traversal(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "inside.txt", b"inside")
    _write(tmp_path / "outside.txt", b"outside")

    folder_id = f"{PAN_FOLDER}/AY_2024-25"
    bad_paths = (
        "../outside.txt",
        "sub/../../outside.txt",
        "..\\outside.txt",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "C:\\Windows\\win.ini",
        "bad\x00name.txt",
    )
    for bad_path in bad_paths:
        with pytest.raises(FileAccessError):
            download_file(str(tmp_path), client, folder_id, bad_path)

    bad_folders = (
        "../",
        "..",
        "/etc",
        "C:/Windows",
        f"../{PAN_FOLDER}/AY_2024-25",
        f"{PAN_FOLDER}/AY_2024-25/../..",
        "bad\x00folder",
    )
    for bad_folder in bad_folders:
        with pytest.raises(FileAccessError):
            list_files(str(tmp_path), client, bad_folder)


def test_download_file_rejects_symlink_escaping_folder(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "inside.txt", b"inside")
    outside = tmp_path / "outside.txt"
    _write(outside, b"outside")
    _require_symlink(outside, folder / "escape.txt")

    with pytest.raises(FileAccessError):
        download_file(
            str(tmp_path), client, f"{PAN_FOLDER}/AY_2024-25", "escape.txt"
        )


def test_cross_client_folder_access_rejected(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_a_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client_b_id = _add_sample_client(vault, pan=OTHER_PAN, gst_username="")
    client_b = _client_record(vault, client_b_id)

    _write(tmp_path / PAN_FOLDER / "AY_2024-25" / "a.txt", b"a")
    _write(
        tmp_path / f"{OTHER_PAN}-{CLIENT_NAME}" / "AY_2024-25" / "b.txt",
        b"b",
    )

    own = list_files(
        str(tmp_path), client_b, f"{OTHER_PAN}-{CLIENT_NAME}/AY_2024-25"
    )
    assert [item["name"] for item in own["files"]] == ["b.txt"]

    with pytest.raises(FileAccessError):
        list_files(str(tmp_path), client_b, f"{PAN_FOLDER}/AY_2024-25")
    with pytest.raises(FileAccessError):
        download_file(
            str(tmp_path), client_b, f"{PAN_FOLDER}/AY_2024-25", "a.txt"
        )
    _ = client_a_id


def test_create_zip_contains_folder_files_and_empty_folder_raises(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "a.txt", b"hello")
    _write(folder / "sub" / "b.pdf", b"123456")
    folder_id = f"{PAN_FOLDER}/AY_2024-25"

    zip_path, suggested = create_zip(str(tmp_path), client, folder_id)
    try:
        assert suggested == f"{CLIENT_NAME}-AY_2024-25.zip"
        assert os.path.isfile(zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            assert sorted(zf.namelist()) == ["a.txt", "sub/b.pdf"]
            assert zf.read("a.txt") == b"hello"
            assert zf.read("sub/b.pdf") == b"123456"
    finally:
        try:
            os.unlink(zip_path)
        except OSError:
            pass

    empty_folder = tmp_path / PAN_FOLDER / "FY-2024-25"
    empty_folder.mkdir(parents=True)
    with pytest.raises(FileAccessError):
        create_zip(str(tmp_path), client, f"{PAN_FOLDER}/FY-2024-25")


def test_convert_file_unsupported_extension_raises_value_error(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "document.pdf", b"pdf")
    with pytest.raises(ValueError) as excinfo:
        convert_file(
            str(tmp_path), client, f"{PAN_FOLDER}/AY_2024-25", "document.pdf"
        )
    assert "Only 26AS TXT and AIS JSON files can be converted." in str(excinfo.value)


def test_convert_file_json_without_dob_or_pan_raises_value_error(tmp_path, vault):
    vault.update_setting("download_root_dir", str(tmp_path))

    # PAN present but date of birth missing.
    no_dob_id = _add_sample_client(
        vault,
        pan=OTHER_PAN,
        dob="",
        password="",
        enable_income_tax=False,
    )
    no_dob_client = _client_record(vault, no_dob_id)
    no_dob_folder = f"{OTHER_PAN}-{CLIENT_NAME}"
    _write(tmp_path / no_dob_folder / "AY_2024-25" / "ais.json", b"{}")

    with pytest.raises(ValueError) as excinfo:
        convert_file(
            str(tmp_path),
            no_dob_client,
            f"{no_dob_folder}/AY_2024-25",
            "ais.json",
        )
    assert "PAN and date of birth" in str(excinfo.value)

    # No PAN at all (GST-only client), no date of birth either.
    gst_only_id = _add_sample_client(
        vault,
        pan="",
        dob="",
        password="",
        gst_username="GSTONLY01",
        enable_income_tax=False,
    )
    gst_only_client = _client_record(vault, gst_only_id)
    gst_only_folder = "GSTONLY01-Sample Client"
    _write(tmp_path / gst_only_folder / "AY_2024-25" / "ais.json", b"{}")

    with pytest.raises(ValueError) as excinfo2:
        convert_file(
            str(tmp_path),
            gst_only_client,
            f"{gst_only_folder}/AY_2024-25",
            "ais.json",
        )
    assert "PAN and date of birth" in str(excinfo2.value)


def test_convert_file_txt_calls_converter_and_returns_created_names(
    tmp_path, vault, monkeypatch
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "26as.txt", b"sample 26as text")
    folder_id = f"{PAN_FOLDER}/AY_2024-25"

    calls = []

    def fake_convert(txt_path, log_callback=None):
        calls.append((txt_path, log_callback))
        if log_callback:
            log_callback("[26AS] converted")
        target = Path(txt_path)
        xlsx = target.with_suffix(".xlsx")
        html = target.with_suffix(".html")
        xlsx.write_bytes(b"xlsx")
        html.write_text("<html></html>", encoding="utf-8")
        return str(xlsx), str(html)

    import automation.as26_converter as as26_converter

    monkeypatch.setattr(as26_converter, "convert_26as_txt", fake_convert)

    logs = []

    def log_cb(message: str) -> None:
        logs.append(message)

    created = convert_file(
        str(tmp_path), client, folder_id, "26as.txt", log=log_cb
    )
    assert created == ["26as.xlsx", "26as.html"]
    assert len(calls) == 1
    assert Path(calls[0][0]) == (folder / "26as.txt").resolve()
    assert calls[0][1] is log_cb
    assert logs == ["[26AS] converted"]


def test_convert_file_json_with_pan_and_dob_calls_converter(
    tmp_path, vault, monkeypatch
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    client = _client_record(vault, client_id)

    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "ais.json", b"{}")
    folder_id = f"{PAN_FOLDER}/AY_2024-25"
    calls = []

    def fake_convert(json_path, log_callback=None, pan=None, dob=None):
        calls.append((json_path, pan, dob))
        xlsx = Path(json_path).with_suffix(".xlsx")
        xlsx.write_bytes(b"xlsx")
        return str(xlsx)

    import automation.ais_converter as ais_converter

    monkeypatch.setattr(ais_converter, "convert_ais_json", fake_convert)

    created = convert_file(str(tmp_path), client, folder_id, "ais.json")
    assert created == ["ais.xlsx"]
    assert len(calls) == 1
    assert Path(calls[0][0]) == (folder / "ais.json").resolve()
    assert calls[0][1] == PAN
    assert calls[0][2] == DOB


# ---------------------------------------------------------------------------
# HTTP API
# ---------------------------------------------------------------------------

def test_files_http_endpoints_list_download_and_zip(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    folder_id = f"{PAN_FOLDER}/AY_2024-25"
    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "report.txt", b"hello bytes")
    _write(folder / "sub" / "data.pdf", b"pdf bytes")

    client, _ctx = build_client()

    folders_res = client.get("/api/files/folders", params={"client_id": client_id})
    assert folders_res.status_code == 200, folders_res.text
    folders_body = folders_res.json()
    assert folders_body["client_id"] == client_id
    assert folders_body["root_configured"] is True
    by_id = {entry["id"]: entry for entry in folders_body["folders"]}
    assert folder_id in by_id
    entry = by_id[folder_id]
    assert entry["label"] == "AY 2024-25"
    assert entry["folder_name"] == "AY_2024-25"
    assert entry["client_folder"] == PAN_FOLDER
    assert entry["file_count"] == 2
    assert entry["total_size"] == 20
    assert entry["total_size_label"] == "20 B"
    _assert_no_secrets(folders_res.text)

    list_res = client.get(
        "/api/files/list",
        params={"client_id": client_id, "folder": folder_id},
    )
    assert list_res.status_code == 200, list_res.text
    list_body = list_res.json()
    assert list_body["folder"] == folder_id
    assert {f["relative_path"] for f in list_body["files"]} == {
        "report.txt",
        "sub/data.pdf",
    }
    _assert_no_secrets(list_res.text)

    download_res = client.get(
        "/api/files/download",
        params={
            "client_id": client_id,
            "folder": folder_id,
            "path": "report.txt",
        },
    )
    assert download_res.status_code == 200, download_res.text
    assert download_res.content == b"hello bytes"
    assert download_res.headers["content-type"].startswith("text/plain")
    disposition = download_res.headers.get("content-disposition", "").lower()
    assert "attachment" in disposition
    assert "report.txt" in disposition

    zip_res = client.get(
        "/api/files/zip",
        params={"client_id": client_id, "folder": folder_id},
    )
    assert zip_res.status_code == 200, zip_res.text
    assert zip_res.headers["content-type"].startswith("application/zip")
    zip_disposition = zip_res.headers.get("content-disposition", "").lower()
    assert "attachment" in zip_disposition
    assert ".zip" in zip_disposition
    assert zip_res.content.startswith(b"PK")
    with zipfile.ZipFile(io.BytesIO(zip_res.content)) as zf:
        assert sorted(zf.namelist()) == ["report.txt", "sub/data.pdf"]
        assert zf.read("report.txt") == b"hello bytes"
        assert zf.read("sub/data.pdf") == b"pdf bytes"


def test_files_http_errors_for_unknown_client_bad_path_and_empty_zip(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    folder_id = f"{PAN_FOLDER}/AY_2024-25"
    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "a.txt", b"a")
    (tmp_path / PAN_FOLDER / "FY-2024-25").mkdir(parents=True)

    client, _ctx = build_client()

    unknown = client.get("/api/files/folders", params={"client_id": "missing"})
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "Client not found."

    for endpoint in ("list", "download", "zip"):
        res = client.get(
            f"/api/files/{endpoint}",
            params={
                "client_id": "missing",
                "folder": folder_id,
                "path": "a.txt",
            },
        )
        assert res.status_code == 404, endpoint
        assert res.json()["detail"] == "Client not found."

    convert_unknown = client.post(
        "/api/files/convert",
        json={
            "client_id": "missing",
            "folder": folder_id,
            "path": "a.txt",
        },
        headers=REQUEST_HEADERS,
    )
    assert convert_unknown.status_code == 404
    assert convert_unknown.json()["detail"] == "Client not found."

    bad_list = client.get(
        "/api/files/list",
        params={"client_id": client_id, "folder": "../escape"},
    )
    assert bad_list.status_code in (400, 404)
    assert isinstance(bad_list.json().get("detail"), str)
    assert bad_list.json()["detail"]
    assert "Traceback" not in bad_list.text

    bad_download = client.get(
        "/api/files/download",
        params={
            "client_id": client_id,
            "folder": folder_id,
            "path": "../outside.txt",
        },
    )
    assert bad_download.status_code in (400, 404)
    assert isinstance(bad_download.json().get("detail"), str)
    assert bad_download.json()["detail"]

    bad_convert = client.post(
        "/api/files/convert",
        json={
            "client_id": client_id,
            "folder": folder_id,
            "path": "../outside.txt",
        },
        headers=REQUEST_HEADERS,
    )
    assert bad_convert.status_code in (400, 404)
    assert isinstance(bad_convert.json().get("detail"), str)

    empty_zip = client.get(
        "/api/files/zip",
        params={"client_id": client_id, "folder": f"{PAN_FOLDER}/FY-2024-25"},
    )
    assert empty_zip.status_code in (400, 404)
    assert isinstance(empty_zip.json().get("detail"), str)
    assert "no files" in empty_zip.json()["detail"].lower()


def test_files_convert_requires_csrf_header(build_client, vault, tmp_path):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    folder_id = f"{PAN_FOLDER}/AY_2024-25"
    _write(tmp_path / PAN_FOLDER / "AY_2024-25" / "26as.txt", b"sample")

    client, _ctx = build_client()
    res = client.post(
        "/api/files/convert",
        json={"client_id": client_id, "folder": folder_id, "path": "26as.txt"},
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "Missing or invalid request header."


def test_files_convert_endpoint_success_and_json_missing_dob(
    build_client, vault, tmp_path, monkeypatch
):
    vault.update_setting("download_root_dir", str(tmp_path))
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    folder_id = f"{PAN_FOLDER}/AY_2024-25"
    folder = tmp_path / PAN_FOLDER / "AY_2024-25"
    _write(folder / "26as.txt", b"sample")

    def fake_convert(txt_path, log_callback=None):
        target = Path(txt_path)
        xlsx = target.with_suffix(".xlsx")
        html = target.with_suffix(".html")
        xlsx.write_bytes(b"xlsx")
        html.write_text("<html></html>", encoding="utf-8")
        return str(xlsx), str(html)

    import automation.as26_converter as as26_converter

    monkeypatch.setattr(as26_converter, "convert_26as_txt", fake_convert)

    client, _ctx = build_client()
    res = client.post(
        "/api/files/convert",
        json={"client_id": client_id, "folder": folder_id, "path": "26as.txt"},
        headers=REQUEST_HEADERS,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True
    assert body["created"] == ["26as.xlsx", "26as.html"]
    assert "Converted 26as.txt" in body["message"]
    assert {f["relative_path"] for f in body["files"]} >= {
        "26as.txt",
        "26as.xlsx",
        "26as.html",
    }
    _assert_no_secrets(res.text)

    # JSON conversion without DOB maps ValueError to a plain 400 detail.
    no_dob_id = _add_sample_client(
        vault,
        pan=OTHER_PAN,
        dob="",
        password="",
        enable_income_tax=False,
    )
    no_dob_folder = f"{OTHER_PAN}-{CLIENT_NAME}"
    _write(tmp_path / no_dob_folder / "AY_2024-25" / "ais.json", b"{}")
    json_res = client.post(
        "/api/files/convert",
        json={
            "client_id": no_dob_id,
            "folder": f"{no_dob_folder}/AY_2024-25",
            "path": "ais.json",
        },
        headers=REQUEST_HEADERS,
    )
    assert json_res.status_code == 400
    detail = json_res.json()["detail"]
    assert isinstance(detail, str)
    assert "PAN and date of birth" in detail
    _assert_no_secrets(json_res.text)


def test_files_endpoints_require_auth_in_token_mode(
    build_client, vault, tmp_path
):
    vault.update_setting("download_root_dir", str(tmp_path))
    ensure_access_token(vault)
    client_id = _add_sample_client(vault, gst_username=GST_USERNAME)
    folder_id = f"{PAN_FOLDER}/AY_2024-25"
    _write(tmp_path / PAN_FOLDER / "AY_2024-25" / "a.txt", b"a")

    client, _ctx = build_client(auth_mode="token")

    for endpoint in ("folders", "list", "download", "zip"):
        res = client.get(
            f"/api/files/{endpoint}",
            params={
                "client_id": client_id,
                "folder": folder_id,
                "path": "a.txt",
            },
        )
        assert res.status_code == 401, endpoint
        assert res.json()["detail"] == "Sign in required."

    convert_res = client.post(
        "/api/files/convert",
        json={"client_id": client_id, "folder": folder_id, "path": "a.txt"},
        headers=REQUEST_HEADERS,
    )
    assert convert_res.status_code == 401
    assert convert_res.json()["detail"] == "Sign in required."
