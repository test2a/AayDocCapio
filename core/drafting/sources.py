"""core/drafting/sources.py — shared case document scanner (Qt-free).

Collects the source documents attached to a litigation case into one flat,
deterministic shape that the drafting workspace, viewer and search index can
consume, regardless of whether the case came from Income Tax e-Proceedings,
GST proceedings or user-added filesystem paths.

The module deliberately has no Qt imports and imports the two UI *models*
lazily (they are pure Python): :mod:`ui.eproceedings_model` for ``module ==
"it"`` and :mod:`ui.gst_proceedings_model` for ``module == "gst"``.  The model
builders already enforce the vault client-presence filter (B-145), so passing
an assessee list that does not contain the client makes the scan return no
model documents; this scanner never bypasses that filter.

Unified document dict
---------------------
Each returned dict has::

    {
      "id": "doc-<sha1-prefix>",     # stable across rescans (case + identity)
      "case_uid": "it:PAN:01:AY_2025_26",
      "module": "it",
      "native_id": "PAN:01:AY_2025_26",
      "doc_id": "<model doc id or ''>",
      "kind": "notice|reply|order|pdf|image|text|...",
      "doc_type": "<same as kind>",
      "title": "Notice u/s 143(3)",
      "section": "143(3)",
      "issued": "01-Oct-2026",
      "filename": "notice.pdf",
      "path": "/abs/path/to/notice.pdf",
      "relative_path": "PAN-Sample Client/AY_2025_26/...",
      "format": "pdf|image|text|spreadsheet|document|other",
      "exists": True,
      "sha256": "<hex or None>",
      "size": 1234,
      "pages": 1,
      "status": "present|missing",
      "source": "it-model|gst-model|path|folder",
    }

IDs are derived from ``case_uid`` plus the model document id/relative path
(for model-scanned documents) or the normalised absolute path (for user
paths), never from the content hash, so a rescan after an edit or deletion
keeps the same ID and can surface a missing/changed warning.  Content is
tracked separately through ``sha256`` and :func:`duplicate_groups`.
"""

from __future__ import annotations

import hashlib
import os

__all__ = [
    "classify_file",
    "collect_case_documents",
    "collect_paths_documents",
    "document_issue",
    "duplicate_groups",
    "refresh_document_status",
    "scan_case_folder",
]

_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif",
               ".tiff")
_TEXT_EXTS = (".txt", ".md", ".csv", ".tsv", ".log", ".json", ".xml",
              ".html", ".htm")
_DOCUMENT_EXTS = (".doc", ".docx", ".odt", ".rtf")
_SPREADSHEET_EXTS = (".xls", ".xlsx", ".ods")

_FORMAT_BY_EXT = {".pdf": "pdf"}
_FORMAT_BY_EXT.update({ext: "image" for ext in _IMAGE_EXTS})
_FORMAT_BY_EXT.update({ext: "text" for ext in _TEXT_EXTS})
_FORMAT_BY_EXT.update({ext: "document" for ext in _DOCUMENT_EXTS})
_FORMAT_BY_EXT.update({ext: "spreadsheet" for ext in _SPREADSHEET_EXTS})


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _field(case, name, default=""):
    """Read *name* from a dict or an object (UnifiedCase or model case)."""
    if case is None:
        return default
    if isinstance(case, dict):
        value = case.get(name, default)
    else:
        value = getattr(case, name, default)
    return default if value is None else value


def _stable_document_id(case_uid: str, identity: str) -> str:
    digest = hashlib.sha1(
        f"{case_uid}\x00{identity}".encode("utf-8", errors="replace")
    ).hexdigest()[:16]
    return f"doc-{digest}"


def classify_file(path) -> str:
    """Classify a path by extension: pdf/image/text/spreadsheet/document/other."""
    ext = os.path.splitext(os.fspath(path))[1].lower()
    return _FORMAT_BY_EXT.get(ext, "other")


def _relative_path(path: str, base: str | None) -> str:
    """Relative POSIX path under *base* when possible, else the abs path."""
    if base:
        try:
            rel = os.path.relpath(path, base)
            if rel and not rel.startswith(".." + os.sep) and rel != "..":
                return rel.replace(os.sep, "/")
        except (OSError, ValueError):
            pass
    return path


def _file_metadata(path: str, include_pages: bool = True) -> dict:
    """Existence, hash, size and cheap page count for one file path."""
    try:
        exists = os.path.isfile(path)
    except OSError:
        exists = False
    sha256 = None
    size = None
    pages = None
    if exists:
        try:
            size = os.path.getsize(path)
        except OSError:
            size = None
        try:
            from core.drafting.index import file_sha256
            sha256 = file_sha256(path)
        except Exception:
            sha256 = None
        if include_pages:
            pages = _page_count_if_cheap(path)
    return {
        "exists": exists,
        "sha256": sha256,
        "size": size,
        "pages": pages,
    }


def _page_count_if_cheap(path: str):
    fmt = classify_file(path)
    if fmt == "image":
        return 1
    if fmt != "pdf":
        return None
    try:
        from core.drafting.index import page_count
        return int(page_count(path))
    except Exception:
        return None


def _make_document(*, case_uid, module, native_id, doc_id, kind, title,
                   section, issued, path, relative_path, source,
                   include_pages=True, extra=None) -> dict:
    abs_path = os.path.abspath(path)
    meta = _file_metadata(abs_path, include_pages=include_pages)
    fmt = classify_file(abs_path)
    document = {
        "id": "",
        "case_uid": str(case_uid or ""),
        "module": str(module or ""),
        "native_id": str(native_id or ""),
        "doc_id": str(doc_id or ""),
        "kind": kind or fmt,
        "doc_type": kind or fmt,
        "title": title or os.path.basename(abs_path),
        "section": section or "",
        "issued": issued or "",
        "filename": os.path.basename(abs_path),
        "path": abs_path,
        "relative_path": relative_path,
        "format": fmt,
        "exists": bool(meta["exists"]),
        "sha256": meta["sha256"],
        "size": meta["size"],
        "pages": meta["pages"],
        "status": "present" if meta["exists"] else "missing",
        "source": source,
    }
    if extra:
        for key, value in extra.items():
            if key not in document:
                document[key] = value
    return document


# ---------------------------------------------------------------------------
# Model-backed scanners (IT e-Proceedings, GST)
# ---------------------------------------------------------------------------

def _scan_it_model(root: str, assessees, native_id: str):
    """Return the matching ``ui.eproceedings_model.Case`` or ``None``."""
    try:
        from ui.eproceedings_model import build_cases
        cases = build_cases(
            root,
            list(assessees or []),
            case_state={},
            doc_overrides={},
        )
    except Exception:
        return None
    for model_case in cases or []:
        if getattr(model_case, "id", None) == native_id:
            return model_case
    return None


def _collect_it(case_uid: str, module: str, native_id: str, root: str,
                assessees, include_pages: bool) -> list[dict]:
    model_case = _scan_it_model(root, assessees, native_id)
    if model_case is None:
        return []
    proc_dir = getattr(model_case, "proc_dir", "") or ""
    documents = []
    seen_files = set()
    for doc in getattr(model_case, "docs", []) or []:
        doc_id = getattr(doc, "id", "") or ""
        kind = getattr(doc, "kind", "") or ""
        title = getattr(doc, "title", "") or ""
        section = getattr(doc, "section", "") or ""
        issued = getattr(doc, "issued", "") or ""
        parent = getattr(doc, "parent", "") or ""
        for rel in getattr(doc, "files", []) or []:
            if not rel:
                continue
            candidate = rel if os.path.isabs(rel) else os.path.join(
                proc_dir, rel)
            abs_path = os.path.abspath(candidate)
            if abs_path in seen_files:
                continue
            seen_files.add(abs_path)
            relative = _relative_path(abs_path, root)
            identity = f"model|{doc_id}|{relative}"
            document = _make_document(
                case_uid=case_uid,
                module=module,
                native_id=native_id,
                doc_id=doc_id,
                kind=kind,
                title=title,
                section=section,
                issued=issued,
                path=abs_path,
                relative_path=relative,
                source="it-model",
                include_pages=include_pages,
                extra={"parent": parent},
            )
            document["id"] = _stable_document_id(case_uid, identity)
            documents.append(document)
    # Also pick up any extra files saved inside the proceeding folder that the
    # model did not list (e.g. an older reply, order or computation sheet), so
    # initiating drafting from the case imports everything related to it.
    if proc_dir and os.path.isdir(proc_dir):
        try:
            for document in scan_case_folder(
                    case_uid, proc_dir, module, native_id,
                    include_pages=include_pages):
                path = document.get("path") or ""
                if os.path.basename(path).startswith(("_", ".")):
                    continue
                if path in seen_files:
                    continue
                seen_files.add(path)
                documents.append(document)
        except Exception:
            pass
    return documents


def _scan_gst_model(root: str, assessees, native_id: str):
    """Return the matching ``ui.gst_proceedings_model.GstCase`` or ``None``."""
    try:
        from ui.gst_proceedings_model import build_cases
        cases = build_cases(
            root,
            list(assessees or []),
            case_state={},
            doc_overrides={},
        )
    except Exception:
        return None
    for model_case in cases or []:
        if getattr(model_case, "id", None) == native_id:
            return model_case
    return None


def _collect_gst(case_uid: str, module: str, native_id: str, root: str,
                 assessees, include_pages: bool) -> list[dict]:
    model_case = _scan_gst_model(root, assessees, native_id)
    if model_case is None:
        return []
    section = getattr(model_case, "section", "") or ""
    issued = (getattr(model_case, "display_issued", "")
              or getattr(model_case, "issued", "") or "")
    documents = []
    seen_files = set()
    # Include sibling notices/replies/orders in the same GST proceeding chain
    # (e.g. a notice with its later order or appeal order) as related sources.
    related_cases = [model_case]
    for sibling in getattr(model_case, "chains", []) or []:
        if sibling is not model_case and sibling not in related_cases:
            related_cases.append(sibling)
    for current_case in related_cases:
        case_root = getattr(current_case, "root", "") or root
        for doc in getattr(current_case, "docs", []) or []:
            doc_id = getattr(doc, "id", "") or ""
            kind = getattr(doc, "kind", "") or ""
            title = (getattr(doc, "label", "") or getattr(doc, "title", "")
                     or "")
            for rel in getattr(doc, "files", []) or []:
                if not rel:
                    continue
                candidate = rel if os.path.isabs(rel) else os.path.join(
                    case_root, rel)
                abs_path = os.path.abspath(candidate)
                if abs_path in seen_files:
                    continue
                seen_files.add(abs_path)
                relative = _relative_path(abs_path, root)
                identity = f"model|{doc_id}|{relative}"
                document = _make_document(
                    case_uid=case_uid,
                    module=module,
                    native_id=native_id,
                    doc_id=doc_id,
                    kind=kind,
                    title=title,
                    section=section,
                    issued=issued,
                    path=abs_path,
                    relative_path=relative,
                    source="gst-model",
                    include_pages=include_pages,
                )
                document["id"] = _stable_document_id(case_uid, identity)
                documents.append(document)
    # Pick up any extra attachments saved beside the model's files inside a
    # notice/reply/order subfolder (never the shared GST-Proceedings root, so
    # other notices stay out).
    base_dirs = set()
    for current_case in related_cases:
        root_path = getattr(current_case, "root", "") or root
        try:
            base_dirs.add(os.path.abspath(root_path))
        except (TypeError, ValueError):
            pass
    extra_dirs = []
    for doc in documents:
        path = doc.get("path") or ""
        parent = os.path.dirname(path) if path else ""
        if not parent:
            continue
        abs_parent = os.path.abspath(parent)
        if abs_parent in base_dirs or abs_parent in extra_dirs:
            continue
        if os.path.isdir(abs_parent):
            extra_dirs.append(abs_parent)
    for folder in extra_dirs:
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = sorted(d for d in dirnames
                                 if not d.startswith((".", "_")))
            for name in sorted(filenames):
                if name.startswith((".", "_")):
                    continue
                abs_path = os.path.abspath(os.path.join(dirpath, name))
                if abs_path in seen_files:
                    continue
                seen_files.add(abs_path)
                low = name.lower()
                if "reply" in low or "response" in low:
                    kind = "reply"
                elif "order" in low:
                    kind = "order"
                elif "notice" in low:
                    kind = "notice"
                else:
                    kind = classify_file(abs_path)
                relative = _relative_path(abs_path, root)
                identity = f"attachment|{relative}"
                document = _make_document(
                    case_uid=case_uid,
                    module=module,
                    native_id=native_id,
                    doc_id="",
                    kind=kind,
                    title=os.path.splitext(name)[0],
                    section=section,
                    issued=issued,
                    path=abs_path,
                    relative_path=relative,
                    source="gst-attachment",
                    include_pages=include_pages,
                )
                document["id"] = _stable_document_id(case_uid, identity)
                documents.append(document)
    return documents


# ---------------------------------------------------------------------------
# Filesystem paths scanner
# ---------------------------------------------------------------------------

def _expand_paths(paths) -> list[str]:
    """Flatten files/directories into a deterministic list of absolute paths."""
    if paths is None:
        return []
    if isinstance(paths, (str, bytes, os.PathLike)):
        paths = [paths]
    expanded: list[str] = []
    seen = set()

    def _add(path: str):
        key = os.path.normcase(os.path.normpath(path))
        if key in seen:
            return
        seen.add(key)
        expanded.append(path)

    for raw in paths:
        if raw is None or raw == "":
            continue
        try:
            path = os.path.abspath(os.fspath(raw))
        except (TypeError, ValueError, OSError):
            continue
        if os.path.isdir(path):
            try:
                for dirpath, dirnames, filenames in os.walk(path):
                    dirnames[:] = sorted(
                        name for name in dirnames
                        if not name.startswith("."))
                    for name in sorted(filenames):
                        if name.startswith("."):
                            continue
                        _add(os.path.join(dirpath, name))
            except OSError:
                continue
        else:
            # Existing files and missing paths are both kept so a missing
            # user-added file stays visible with its stable id.
            _add(path)
    return expanded


def collect_paths_documents(case_uid, paths, module="", native_id="", *,
                            base_dir=None, include_pages=True) -> list[dict]:
    """Build unified document dicts for user-added filesystem paths.

    Files and directories are accepted; directories are walked recursively
    (hidden files/dirs are skipped).  Every regular file is included and
    classified by extension (``pdf``, ``image``, ``text``, ``spreadsheet``,
    ``document``, ``other``).  A path that does not exist is still returned
    with ``status = "missing"`` so callers can surface a missing-file warning.
    Stable ids are derived from ``case_uid`` + normalised absolute path.
    """
    case_uid = str(case_uid or "")
    base = os.fspath(base_dir) if base_dir else None
    documents = []
    for abs_path in _expand_paths(paths):
        relative = _relative_path(abs_path, base)
        identity = f"path|{os.path.normcase(os.path.normpath(abs_path))}"
        fmt = classify_file(abs_path)
        document = _make_document(
            case_uid=case_uid,
            module=module,
            native_id=native_id,
            doc_id="",
            kind=fmt,
            title=os.path.basename(abs_path),
            section="",
            issued="",
            path=abs_path,
            relative_path=relative,
            source="path",
            include_pages=include_pages,
        )
        document["id"] = _stable_document_id(case_uid, identity)
        documents.append(document)
    return documents


def scan_case_folder(case_uid, folder, module="", native_id="",
                     include_pages=True) -> list[dict]:
    """Scan an explicit case folder recursively into unified documents."""
    if not folder:
        return []
    folder_path = os.fspath(folder)
    try:
        if not os.path.isdir(folder_path):
            return []
    except OSError:
        return []
    documents = collect_paths_documents(
        case_uid,
        [folder_path],
        module,
        native_id,
        base_dir=folder_path,
        include_pages=include_pages,
    )
    for document in documents:
        document["source"] = "folder"
    return documents


# ---------------------------------------------------------------------------
# Public case scanner
# ---------------------------------------------------------------------------

def collect_case_documents(case, root, assessees=None, extra_paths=None, *,
                           include_pages=True) -> list[dict]:
    """Collect all source documents for one unified case.

    ``case`` is a :class:`core.litigation.model.UnifiedCase` (or any dict /
    object exposing ``uid``, ``module``, ``native_id``, ``client_pan``,
    ``client_name``, ``title`` and ``assessment_year``).  ``root`` is the
    download root passed to the module model builders; ``assessees`` is the
    vault client list used by their B-145 client-presence filter.  If the
    client is not present, or the case is not found in the scan, only
    ``extra_paths`` documents are returned.  Missing/non-directory roots are
    handled gracefully by returning no model documents.

    ``extra_paths`` are user-added files/directories appended through
    :func:`collect_paths_documents`.
    """
    case_uid = str(_field(case, "uid", "") or "")
    module = str(_field(case, "module", "") or "")
    native_id = str(_field(case, "native_id", "") or "")
    if not case_uid and module and native_id:
        case_uid = f"{module}:{native_id}"

    root_str = ""
    if root not in (None, ""):
        try:
            root_str = os.fspath(root)
        except (TypeError, ValueError):
            root_str = ""
    root_ok = bool(root_str) and os.path.isdir(root_str)

    documents: list[dict] = []
    module_key = module.lower()
    if root_ok and module_key == "it":
        documents.extend(_collect_it(
            case_uid, module, native_id, root_str, assessees, include_pages))
    elif root_ok and module_key == "gst":
        documents.extend(_collect_gst(
            case_uid, module, native_id, root_str, assessees, include_pages))
    else:
        # Generic modules (or a case carrying an explicit folder): only use
        # an explicit folder attribute, never a guessed folder for IT/GST
        # where the model's B-145 presence filter is authoritative.
        folder = _field(case, "folder", "") or _field(case, "case_folder", "")
        if folder and module_key not in ("it", "gst"):
            documents.extend(scan_case_folder(
                case_uid, folder, module, native_id, include_pages))

    if extra_paths:
        documents.extend(collect_paths_documents(
            case_uid,
            extra_paths,
            module,
            native_id,
            base_dir=root_str if root_ok else None,
            include_pages=include_pages,
        ))
    return documents


# ---------------------------------------------------------------------------
# Change / duplicate helpers
# ---------------------------------------------------------------------------

def duplicate_groups(documents) -> list[list[dict]]:
    """Group documents that share a non-empty SHA-256 (duplicate content).

    Returns a list of groups, each a list of document dicts, sorted by hash
    and then document id.  Singletons are omitted.
    """
    by_sha: dict[str, list[dict]] = {}
    for document in documents or []:
        if not isinstance(document, dict):
            continue
        sha = (document.get("sha256") or "").strip().lower()
        if not sha:
            continue
        by_sha.setdefault(sha, []).append(document)
    groups = []
    for sha in sorted(by_sha):
        group = by_sha[sha]
        if len(group) > 1:
            groups.append(sorted(group, key=lambda item: str(item.get("id", ""))))
    return groups


def refresh_document_status(document, *, include_pages=True) -> dict:
    """Re-check one document dict against disk and return an updated copy.

    Recomputes ``exists``, ``status``, ``sha256``, ``size`` and ``pages``.
    Adds ``changed`` (True when the path existed before and its hash changed),
    ``previous_sha256`` and ``issue`` (``\"missing\"``, ``\"changed\"`` or
    ``\"\"``).  The input dict is not mutated.
    """
    if not isinstance(document, dict):
        return {}
    updated = dict(document)
    path = updated.get("path") or ""
    old_sha = (updated.get("sha256") or "").strip().lower()
    if not path:
        meta = {"exists": False, "sha256": None, "size": None, "pages": None}
    else:
        try:
            abs_path = os.path.abspath(os.fspath(path))
        except (TypeError, ValueError, OSError):
            abs_path = ""
        meta = (_file_metadata(abs_path, include_pages=include_pages)
                if abs_path else
                {"exists": False, "sha256": None, "size": None, "pages": None})
    new_sha = meta["sha256"]
    changed = bool(old_sha and new_sha
                   and old_sha != str(new_sha).strip().lower())
    updated.update({
        "exists": bool(meta["exists"]),
        "sha256": new_sha,
        "size": meta["size"],
        "pages": meta["pages"] if include_pages else updated.get("pages"),
        "status": "present" if meta["exists"] else "missing",
        "previous_sha256": old_sha,
        "changed": changed,
    })
    updated["issue"] = ("missing" if not meta["exists"]
                        else ("changed" if changed else ""))
    return updated


def document_issue(document, previous_sha256=None) -> str:
    """Return ``\"missing\"``, ``\"changed\"`` or ``\"\"`` for a document dict."""
    if not isinstance(document, dict):
        return "missing"
    if document.get("status") == "missing" or document.get("exists") is False:
        return "missing"
    if document.get("changed"):
        return "changed"
    if previous_sha256:
        current = (document.get("sha256") or "").strip().lower()
        previous = str(previous_sha256).strip().lower()
        if current and previous and current != previous:
            return "changed"
    return ""
