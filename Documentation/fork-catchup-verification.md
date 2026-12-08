# Fork catch-up — verification and changes

This document records the verification pass behind the fork catch-up PR
(`dkbholusaria/AayDocCapio#130`, head `test2a/AayDocCapio:main`) and the
small fixes that pass produced. It is written for maintainers reviewing the
PR; none of it contains real client data.

## 1. Scope

The PR carries the fork's accumulated work: return status, GST returns and
ledgers, e-Proceedings, TDS/TCS challans, litigation (ITAT/GSTAT/CESTAT), the
GST case hub, backup/restore, calendar sync, sorting, dark mode/shortcuts and
the scheduled auto-fetch. This pass did not add a new product module; it
verified that surface and fixed the defects found while testing it.

## 2. What changed in this pass

### Client import error handling

`VaultManager.import_bulk()` documents `(added, updated, errors)`, and every
caller (the app and the tests) unpacks three values. Six early error paths
returned only `(0, errors)`, so a missing file, an empty file, an unsupported
extension or a file without the required columns raised `ValueError` in the
caller instead of showing the import warning. All early paths now return
`(0, 0, errors)`.

Regression coverage: `test_import_bulk_errors.py`.

### Export honours saved portal flags

`VaultManager.export_data()` now writes Enable Income Tax / Enable GST /
Enable TDS from the record's stored flags, falling back to credential
inference only for older records that have no flag. A CSV round-trip keeps
the flags even when that portal's login is blank.

Regression coverage: `test_import_bulk_errors.py`.

### PII clean-up and guard hardening

- `test_filed_forms.py` used a transcribed 15CA response (acknowledgement
  number, remittee name, country). It now uses `Sample Remittee Pvt Ltd`,
  `Sampleland`, `123456789012345` and a placeholder PAN.
- `AGENT.md` used a real PAN + DOB as the PDF-password example. It now uses
  `aabcp1234f01011990`.
- `docs/ais_consolidated_mockup.html` used real corporate names and PANs as
  realistic samples. It now uses `Sample`-prefixed names and placeholder
  PANs/TANs.
- `test_no_real_identifiers.py` no longer stores real identifiers in
  plaintext: forbidden literals are SHA-256 hashes, matched against word
  n-grams. PAN/TAN checks are case-insensitive, absolute home paths are
  rejected, and `.csv`, `.xml` and `.log` are scanned. The real corporate PAN
  allowlist was removed.

Run the guard with:

```bash
QT_QPA_PLATFORM=offscreen python3 -m pytest test_no_real_identifiers.py -q
```

### UI smoke and resizing coverage

New `test_ui_smoke_resize.py` covers:

- `ui.litigation.cestat_view.CESTATCasesView` imports (it previously broke on a
  missing `_table_qss` import);
- `ui.eproceedings.EProceedingsWorkspace` imports;
- the Settings hub is wrapped in a `QScrollArea` with `setWidgetResizable`, so
  Backup & Restore stays reachable (B-138);
- a 25-row progress table resizes at 800×600, 1100×720 and 1400×900.

This is a smoke/resizing guard, not full UI automation.

### GST offline-generation state

Already present on `main` as `d799b47` and included here: a portal reply that
says a file is already being generated is treated as `generating`, polled
without sending a second generate request, and reported as pending only if it
is still building at the end of the poll window.

## 3. Verification performed

All commands run offscreen; no live portal login is used.

| Command | Result |
|---|---|
| `QT_QPA_PLATFORM=offscreen python3 -m pytest -q` | 1148 passed, 0 failed |
| `test_client_delete_cascade.py test_gst_credentials.py` + `tests/test_backup_*` | 373 passed |
| Notices / returns / litigation / e-Proceedings / dialogs (71 suites) | 833 passed |
| `test_ui_smoke_resize.py` | 4 passed |
| `test_import_bulk_errors.py` | 2 passed |
| `test_theme_contrast.py test_no_real_identifiers.py` (CI guards) | 6 passed |
| `python -c "from automation.ais_converter import convert_ais_json"` | OK |
| `QT_QPA_PLATFORM=offscreen timeout 20 python3 app.py` | Reached `app.exec()` (startup step 8), no traceback |

The startup probe writes `startup_diag.log`; a healthy run ends with
`Step 8: app.exec() — entering event loop`. The offscreen platform prints
`This plugin does not support setting window opacity`, which is harmless.

## 4. Flows reviewed

| Flow | Verdict |
|---|---|
| Add client (income tax / GST-only / TDS-only / all three) | Pass |
| Edit client (keeps own login, rejects another client's) | Pass |
| Delete client (cascade, quarantine/permanent, bulk) | Pass |
| Import CSV/XLSX, template round-trip | Pass; error paths fixed |
| Export CSV/XLSX and flags | Pass |
| Backup, incremental, restore, verify, retention | Pass |
| GST notices, returns and ledgers, return status | Pass |
| ITAT / GSTAT / CESTAT tabs and fetches | Pass |
| e-Proceedings workspace and scheduler | Pass (model/automation); UI smoke only |
| UI dialogs, sorting, Settings scroll, long-table resize | Pass for smoke/resizing guards |

## 5. Install and packaging check

Reviewed `requirements.txt`, `scripts/setup.sh`, `scripts/build_win.bat`,
`scripts/setup_and_build.ps1`, `scripts/installer.iss`, `scripts/installer.wxs`,
and both build workflows.

Fixed:

- `requirements.txt` gained `imageio-ffmpeg`, and `automation/audio_captcha.py`
  now finds ffmpeg in this order: `FFMPEG_BINARY`, `PATH`, bundled
  `imageio-ffmpeg` binary. The ITAT audio captcha therefore works on Windows
  and macOS without a system ffmpeg.
- Nuitka flags in `build_win.bat`, `setup_and_build.ps1` and
  `build-windows.yml` now include `automation/gst/model.onnx`,
  `ddddocr` data, `imageio_ffmpeg` data and `onnxruntime` data.
- PyInstaller in `build-macos.yml` now adds the same model and collects the
  ddddocr, imageio-ffmpeg and onnxruntime data.
- `installer.iss` installs Playwright browsers as the original user (not the
  elevated admin) and silently installs Google Chrome for AIS/TIS when absent.
- `setup.sh` warns when Google Chrome is missing.
- `setup_and_build.ps1` no longer hardcodes a developer WSL path; it reads
  `AAYDOC_WSL_SRC` or auto-detects the WSL home.

Still true:

- The `.msi` does not run the post-install browser/Chrome steps. Chromium is
  installed on first launch if missing; Google Chrome must be installed
  manually for AIS/TIS on MSI-only installs.
- `faster-whisper` downloads its speech model on first use, so the first ITAT
  audio-captcha run needs internet; later runs use the cached model.
- A live portal run was not part of this pass.

## 6. Known gaps

- No live portal run was performed in this pass; it needs real credentials and
  must never be committed.
- `ui.eproceedings.EProceedingsWorkspace` is imported and smoke-checked but not
  driven through every tab interaction in a test.
- Several dialogs in `ui/dialogs.py` (e-Proceedings viewer, auto-fetch settings,
  email/shortcut editors, many table dialogs) are not construction-tested.
- Resize coverage is representative, not exhaustive: the Settings scroll
  wrapper and one long progress table are covered; other panes are not.
- `CESTATCasesView` is import-checked only; its interactions are not automated.

## 7. Reproducing

```bash
cd AayDocCapio
pip install -r requirements.txt
QT_QPA_PLATFORM=offscreen python3 -m pytest -q
QT_QPA_PLATFORM=offscreen python3 -m pytest test_no_real_identifiers.py -q
QT_QPA_PLATFORM=offscreen timeout 20 python3 app.py
```

Use placeholder data only. The identifier guard and `AGENT.md` rules apply to
code, tests, fixtures, docs, changelogs, commits and PR text.
