"""Drafting workspace backup/restore dialog (Phase 11)."""

from __future__ import annotations

import os
from datetime import datetime

from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
)

from ui._theme import _t
from ui.drafting.template_ui import (
    _INPUT_QSS,
    _apply_dialog_theme,
    _balanced_qss,
)
from ui.helpers import _btn, _lbl
from ui.drafting.icons import themed_icon


class WorkspaceBackupDialog(QDialog):
    """Back up or restore the local drafting workspace archive."""

    def __init__(self, page, parent=None):
        super().__init__(parent)
        self._page = page
        self._last_backup = None
        self._last_restore = None
        self.setWindowTitle("Drafting Workspace Backup & Restore")
        self.setMinimumSize(760, 480)
        self._build()
        self.refresh_info()
        _apply_dialog_theme(self)

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)
        outer.addWidget(_lbl("Drafting Workspace Backup & Restore", 14,
                             bold=True))
        outer.addWidget(_lbl(
            "A workspace archive (.adcws.zip) carries drafts, snapshots, "
            "source-document metadata, templates, precedents, citations, "
            "audit rows and settings as a consistent local database snapshot. "
            "The rebuildable preview cache is not included.",
            10, color=_t().text_muted))
        self._info_lbl = _lbl("", 10, color=_t().text_muted)
        self._info_lbl.setWordWrap(True)
        outer.addWidget(self._info_lbl)

        row = QHBoxLayout()
        row.addWidget(_lbl("Archive file", 10, color=_t().text_muted))
        self._path_edit = QLineEdit()
        self._path_edit.setStyleSheet(_balanced_qss(_INPUT_QSS, _t()))
        self._path_edit.setPlaceholderText(
            "Choose a .adcws.zip workspace archive")
        row.addWidget(self._path_edit, 1)
        browse_btn = _btn("Browse…", "outline", height=26,
                          icon=themed_icon("add_files"))
        browse_btn.clicked.connect(self._browse_clicked)
        row.addWidget(browse_btn)
        outer.addLayout(row)

        btns = QHBoxLayout()
        backup_btn = _btn("Back Up Workspace…", "primary", height=30,
                          icon=themed_icon("export", "primary"))
        backup_btn.clicked.connect(self._backup_clicked)
        btns.addWidget(backup_btn)
        restore_btn = _btn("Restore Workspace…", "outline", height=30,
                           icon=themed_icon("import"))
        restore_btn.clicked.connect(self._restore_clicked)
        btns.addWidget(restore_btn)
        btns.addStretch(1)
        close_btn = _btn("Close", "secondary", height=30,
                         icon=themed_icon("close", "secondary"))
        close_btn.clicked.connect(self.accept)
        btns.addWidget(close_btn)
        outer.addLayout(btns)

        self._log = QPlainTextEdit()
        self._log.setReadOnly(True)
        self._log.setStyleSheet(_balanced_qss(_INPUT_QSS, _t()))
        outer.addWidget(self._log, 1)

    # -- programmatic API -------------------------------------------------

    def refresh_info(self) -> dict:
        try:
            info = self._page.workspace_info()
        except Exception as exc:
            info = {"exists": False, "counts": {}, "error": str(exc)}
        counts = info.get("counts") or {}
        if info.get("exists"):
            self._info_lbl.setText(
                f"Workspace database: {info.get('path')}\n"
                f"Drafts: {counts.get('drafts', 0)} · "
                f"Snapshots: {counts.get('draft_snapshots', 0)} · "
                f"Source documents: {counts.get('source_documents', 0)} · "
                f"Templates: {counts.get('templates', 0)} · "
                f"Precedents: {counts.get('precedent_items', 0)}")
        else:
            self._info_lbl.setText(
                "No drafting workspace database yet — create a draft first.")
        return info

    def backup(self, output_path: str) -> dict:
        result = self._page.backup_drafting_workspace(output_path)
        self._last_backup = result
        self._path_edit.setText(result.get("path") or output_path)
        manifest = result.get("manifest") or {}
        counts = manifest.get("counts") or {}
        lines = [
            f"Backed up workspace to {result.get('path')}",
            f"Archive: {result.get('bytes', 0)} bytes · "
            f"sha256 {str(result.get('sha256') or '')[:16]}…",
            f"Contents: {counts.get('drafts', 0)} draft(s), "
            f"{counts.get('draft_snapshots', 0)} snapshot(s), "
            f"{counts.get('source_documents', 0)} source document(s)",
        ]
        self._log.setPlainText("\n".join(lines))
        self.refresh_info()
        return result

    def restore(self, input_path: str) -> dict:
        result = self._page.restore_drafting_workspace(input_path)
        self._last_restore = result
        counts = result.get("counts") or {}
        lines = [
            f"Restored workspace from {input_path}",
            f"Contents: {counts.get('drafts', 0)} draft(s), "
            f"{counts.get('draft_snapshots', 0)} snapshot(s), "
            f"{counts.get('source_documents', 0)} source document(s)",
        ]
        if result.get("safety_backup"):
            lines.append(
                f"Previous workspace saved to {result['safety_backup']}")
        self._log.setPlainText("\n".join(lines))
        self.refresh_info()
        return result

    def last_backup(self):
        return dict(self._last_backup) if self._last_backup else None

    def last_restore(self):
        return dict(self._last_restore) if self._last_restore else None

    # -- UI handlers ------------------------------------------------------

    def _browse_clicked(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Workspace archive", self._path_edit.text().strip() or "",
            "Drafting workspace archives (*.adcws.zip *.zip);;All files (*)")
        if path:
            self._path_edit.setText(path)

    def _backup_clicked(self):
        start = self._page._download_root() or self._page._data_dir()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        default = os.path.join(
            start, f"AayDocCapio-drafting-workspace-{stamp}.adcws.zip")
        path, _ = QFileDialog.getSaveFileName(
            self, "Back up drafting workspace", default,
            "Drafting workspace archives (*.adcws.zip)")
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".adcws.zip"
        try:
            self.backup(path)
        except Exception as exc:
            QMessageBox.warning(self, "Backup failed", str(exc))

    def _restore_clicked(self):
        path = self._path_edit.text().strip()
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Restore drafting workspace", "",
                "Drafting workspace archives (*.adcws.zip *.zip);;All files (*)")
        if not path:
            return
        answer = QMessageBox.question(
            self, "Restore drafting workspace",
            "Restore will replace the current drafting workspace database "
            "with this archive. A safety backup of the current workspace is "
            "made first. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.restore(path)
        except Exception as exc:
            QMessageBox.warning(self, "Restore failed", str(exc))

    def repaint_theme(self, t=None):
        t = t or _t()
        _apply_dialog_theme(self, t)
        self._path_edit.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
        self._log.setStyleSheet(_balanced_qss(_INPUT_QSS, t))
