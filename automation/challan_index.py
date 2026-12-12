"""
automation/challan_index.py
===========================
Read-only index of challans already saved on disk.

The vault tracks one download status per (client, year, doc type), and the
Generate Challans / Generate TDS Challans flows do not record their artifacts
at all — so the filesystem is the only reliable source for "what challans do I
already have?". This module walks the configured download root and returns one
record per saved PDF/PNG, classified as Paid or Unpaid from the folder it lives
in:

    {PAN|TAN}-{Name}/{AY|TY}_{year}/Tax Challans (Paid)/...
    {PAN|TAN}-{Name}/{AY|TY}_{year}/Tax Challans (Payable)/...

Legacy folder names ("Challans", "Tax Challans", "Tax Challans (Generated)")
are recognised so older installs still show their files.

Since B-145 a challan is listed only while its client is in the vault (see
:func:`scan_saved_challans`), and the ``_Deleted Clients`` archive is never
walked.

No Qt, no network, no writes.
"""
import os
import re
from datetime import datetime

from core.client_presence import identities_from_clients
from vault import identify_type

# Folder name (lower-case) -> display status. Oldest layouts map to Paid
# because the very first flat "Challans" folder only ever held downloaded
# (already-paid) challans; F-64 later split generated ones out.
_STATUS_FOLDERS = {
    "tax challans (paid)": "Paid",
    "tax challans": "Paid",
    "challans": "Paid",
    "tax challans (payable)": "Unpaid",
    "tax challans (generated)": "Unpaid",
}

_ARTIFACT_EXTS = {".pdf", ".png", ".jpg", ".jpeg"}

_YEAR_SEGMENT_RE = re.compile(r"^(AY|TY)_(\d{4})_(\d{2})$", re.IGNORECASE)
_YEAR_ANY_RE = re.compile(r"\b(AY|TY)[_\s-]?(\d{4})[_\s-](\d{2})\b", re.IGNORECASE)
_YEAR_BARE_RE = re.compile(r"(?<!\d)(\d{4})[_-](\d{2})(?!\d)")


def classify_status(folder_name: str) -> str | None:
    """Return "Paid", "Unpaid", or None for a folder name."""
    return _STATUS_FOLDERS.get((folder_name or "").strip().lower())


def format_size(num_bytes: int) -> str:
    """Human-readable file size (decimal units, matching the rest of the UI)."""
    try:
        n = float(num_bytes)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            if unit == "B":
                return f"{int(n)} B"
            return f"{n:.0f} {unit}" if n >= 10 else f"{n:.1f} {unit}"
        n /= 1000.0
    return f"{n:.1f} GB"


def parse_year(*texts: str) -> str:
    """Return a display year like "AY 2026-27" from path/filename text.

    Prefers an AY/TY-prefixed token (the folder convention); falls back to a
    bare "2026_27" (portal-downloaded challan filenames). Returns "" when no
    year can be found.
    """
    for text in texts:
        if not text:
            continue
        m = _YEAR_ANY_RE.search(text)
        if m:
            return f"{m.group(1).upper()} {m.group(2)}-{m.group(3)}"
    for text in texts:
        if not text:
            continue
        m = _YEAR_BARE_RE.search(text)
        if m:
            return f"{m.group(1)}-{m.group(2)}"
    return ""


def _folder_identity(folder_name: str) -> str:
    """Identity is the part before the first "-" in "{PAN|TAN}-{Name}"."""
    head = (folder_name or "").split("-", 1)[0].strip().upper()
    return head if identify_type(head) else ""


def _filename_identity(filename: str) -> str:
    """Downloaded/generated filenames begin with "{PAN|TAN}-"."""
    head = (filename or "").split("-", 1)[0].strip().upper()
    return head if identify_type(head) else ""


def parse_identity(folder_name: str, filename: str = "") -> str:
    """Resolve a client identity from the client folder, then the filename."""
    return _folder_identity(folder_name) or _filename_identity(filename)


def _is_hidden_client_tree(root_dir: str, dirpath: str) -> bool:
    """True when ``dirpath`` sits inside a hidden client folder at the root.

    ``_Deleted Clients`` (B-40 quarantine) and any other folder starting with
    an underscore are the app's own archives, never a live client: their
    challans must not be listed (the client is absent, the files survive the
    quarantine on purpose). A challan folder sitting directly under the root
    is not affected.
    """
    rel_parts = os.path.relpath(dirpath, root_dir).split(os.sep)
    first = rel_parts[0] if rel_parts and rel_parts[0] not in (".", "") else ""
    return bool(first) and first.startswith("_")


def _pretty_slug(slug: str) -> str:
    text = (slug or "").replace("_", " ").strip()
    return re.sub(r"\s+", " ", text)


def _is_generated_name(upper: str) -> bool:
    # Same rule doc_types.match_doc_type uses to tell a payable (generated)
    # challan from a paid one: the year segment is prefixed with AY_/TY_.
    return "-CHALLAN-AY_" in upper or "-CHALLAN-TY_" in upper


def _payment_type(filename: str) -> str:
    stem = os.path.splitext(filename or "")[0]
    parts = stem.split("-")
    upper = stem.upper()
    if _is_tds_name(upper):
        return "TDS/TCS"
    if _is_generated_name(upper):
        # ...-Challan-{AY|TY}_{year}-{payment_type}-{crn}
        return _pretty_slug(parts[-2]) if len(parts) >= 3 else ""
    # Downloaded paid challan: ...-Challan-{year}-{cin}-{payment_type}
    return _pretty_slug(parts[-1]) if len(parts) >= 2 else ""


def _is_tds_name(upper: str) -> bool:
    """True when any part of the name says TDS.

    Generated (payable) challans carry a "-TDS-Challan-" segment, but a
    *downloaded* paid challan is "{TAN}-Challan-{year}-{CIN}-{payment_type}"
    whose name only mentions TDS in the payment type
    ("...-26120900081506RBIS-TDS_TCS_Payable_by_Taxpayer_200.pdf"). Matching
    one exact segment labelled those as Income Tax and the TDS view hid them
    (B-143), so any "TDS" token — as a whole word or inside an underscored
    payment type — counts.
    """
    return bool(re.search(r"(?:^|[^A-Z0-9])TDS(?:[^A-Z0-9]|$)", upper or ""))


def _doc_type(filename: str) -> str:
    upper = (filename or "").upper()
    if _is_tds_name(upper):
        return "TDS/TCS"
    return "Income Tax"


def scan_saved_challans(root_dir: str, clients=None) -> list[dict]:
    """Walk `root_dir` and return saved challan records, newest first.

    `clients` may be a list of vault client dicts ({"pan", "gst_username",
    "tds_username", "name"}) or a {identity: name} mapping. It supplies the
    current client name and, since B-145, decides which files are listed: a
    challan whose PAN/TAN is in no client was downloaded while that client
    still existed, so it is hidden until the client is added back — a file
    that names no client identity at all (legacy loose folder) is still
    listed.
    """
    if not root_dir or not os.path.isdir(root_dir):
        return []

    if isinstance(clients, dict):
        client_records = [{"pan": key, "name": value}
                          for key, value in clients.items()]
        name_by_id = {str(k).upper(): v for k, v in clients.items()}
    else:
        client_records = list(clients or [])
        name_by_id = {
            str(c.get("pan", "")).upper(): c.get("name", "")
            for c in client_records
        }
    present = identities_from_clients(client_records)

    records: list[dict] = []
    seen_paths: set[str] = set()

    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        if _is_hidden_client_tree(root_dir, dirpath):
            dirnames[:] = []
            continue
        status = classify_status(os.path.basename(dirpath))
        if status is None:
            continue

        rel_parts = os.path.relpath(dirpath, root_dir).split(os.sep)
        # The folder being scanned is the last part of its own path — compare
        # the single path segment, never the whole relative path (B-142: a
        # client folder "AAMRE12345E-Sample Name" was compared with the
        # challan folder "Tax Challans (Paid)", so every such file lost its
        # client and dropped out of the TDS view).
        challan_folder = rel_parts[-1] if rel_parts else ""
        client_folder = rel_parts[0] if len(rel_parts) > 1 else ""
        if len(rel_parts) == 1:
            # A challan folder directly under the root has no client folder.
            year = parse_year(os.path.basename(dirpath))
        else:
            year = parse_year(*rel_parts[1:-1], challan_folder)

        for filename in filenames:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in _ARTIFACT_EXTS:
                continue
            path = os.path.join(dirpath, filename)
            if path in seen_paths:
                continue
            seen_paths.add(path)
            try:
                stat = os.stat(path)
            except OSError:
                continue

            client_id = parse_identity(client_folder, filename)
            # B-145: a challan keyed by a PAN/TAN that is no client's belongs
            # to a deleted client and stays hidden until it is added back.
            if client_id and client_id not in present:
                continue
            display_id = client_id or client_folder.split("-", 1)[0].strip()
            client_name = name_by_id.get(display_id.upper(), "")
            if not client_name and "-" in client_folder:
                client_name = client_folder.split("-", 1)[1].strip()
            if not client_name and not display_id:
                client_label = os.path.basename(dirpath)
            else:
                client_label = display_id

            file_year = year or parse_year(filename)
            records.append({
                "client_id": display_id,
                "client_name": client_name,
                "client_label": client_label,
                "year": file_year,
                "status": status,
                "doc_type": _doc_type(filename),
                "payment_type": _payment_type(filename),
                "filename": filename,
                "path": path,
                "folder": dirpath,
                "mtime": stat.st_mtime,
                "size": stat.st_size,
            })

    records.sort(key=lambda r: r["mtime"], reverse=True)
    return records


def format_timestamp(mtime: float) -> str:
    """Short local timestamp used in the dialog's Date column."""
    try:
        return datetime.fromtimestamp(mtime).strftime("%d-%b-%Y %H:%M")
    except (TypeError, ValueError, OSError):
        return ""
