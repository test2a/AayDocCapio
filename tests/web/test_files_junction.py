# Copyright (C) 2026 Deepak Bholusaria
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Windows junction escape tests for the Phase 2 file browser."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from core.files import (
    FileAccessError,
    create_zip,
    download_file,
    list_files,
)


@pytest.mark.skipif(os.name != "nt", reason="Windows junction test")
def test_windows_junction_is_not_listed_zipped_or_downloaded(tmp_path):
    root = tmp_path / "downloads"
    client_folder = root / "AABCP1234F-Sample Client"
    year = client_folder / "AY_2024_25"
    year.mkdir(parents=True)
    (year / "real.txt").write_text("sample real file", encoding="utf-8")

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("sample outside file", encoding="utf-8")

    junction = year / "jdir"
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction), str(outside)],
        capture_output=True, text=True,
    )
    if result.returncode != 0 or not junction.exists():
        pytest.skip("could not create a Windows junction in this environment")
    try:
        client = {"id": "c1", "name": "Sample Client", "pan": "AABCP1234F"}
        listing = list_files(str(root), client, "AABCP1234F-Sample Client/AY_2024_25")
        paths = [entry["relative_path"] for entry in listing["files"]]
        assert "real.txt" in paths
        assert "jdir/secret.txt" not in paths

        zip_path, _name = create_zip(str(root), client, "AABCP1234F-Sample Client/AY_2024_25")
        try:
            import zipfile
            with zipfile.ZipFile(zip_path) as zf:
                names = zf.namelist()
            assert "real.txt" in names
            assert "jdir/secret.txt" not in names
        finally:
            os.unlink(zip_path)

        with pytest.raises(FileAccessError):
            download_file(str(root), client, "AABCP1234F-Sample Client/AY_2024_25",
                          "jdir/secret.txt")
        with pytest.raises(FileAccessError):
            list_files(str(root), client, "AABCP1234F-Sample Client/AY_2024_25/jdir")
    finally:
        # Remove the junction itself without following it, then temp cleanup.
        try:
            os.rmdir(junction)
        except OSError:
            pass
