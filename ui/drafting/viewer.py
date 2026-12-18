"""In-app document preview for the drafting workspace (Phase 0).

Renders PDF pages to an image off the UI thread boundary via
``core.drafting.index.render_page`` and supports page navigation, zoom and
highlight overlays anchored to a citation bbox. Image files preview directly.
"""

from __future__ import annotations

import os

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui._theme import _t
from ui.helpers import _btn, _lbl


class DocumentViewer(QWidget):
    """Page-by-page viewer for a single PDF or image document."""

    pageChanged = pyqtSignal(int)
    documentLoaded = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._path = ""
        self._extracted = None
        self._page = 1
        self._page_count = 0
        self._zoom = 1.5
        self._highlight = None
        self._build()

    # -- shell -----------------------------------------------------------

    def _build(self):
        t = _t()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self._title = _lbl("No document selected", 11, bold=True,
                           color=t.text_muted)
        self._title.setSizePolicy(QSizePolicy.Policy.Expanding,
                                  QSizePolicy.Policy.Preferred)
        bar.addWidget(self._title, 1)

        self._prev_btn = _btn("Prev", "outline", height=26, min_width=48)
        self._prev_btn.clicked.connect(lambda: self.show_page(self._page - 1))
        bar.addWidget(self._prev_btn)
        self._page_lbl = _lbl("— / —", 11, color=t.text_muted)
        self._page_lbl.setMinimumWidth(54)
        self._page_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bar.addWidget(self._page_lbl)
        self._next_btn = _btn("Next", "outline", height=26, min_width=48)
        self._next_btn.clicked.connect(lambda: self.show_page(self._page + 1))
        bar.addWidget(self._next_btn)

        self._zoom_out_btn = _btn("−", "outline", height=26, min_width=28)
        self._zoom_out_btn.setToolTip("Zoom out")
        self._zoom_out_btn.clicked.connect(lambda: self._set_zoom(self._zoom - 0.25))
        bar.addWidget(self._zoom_out_btn)
        self._zoom_btn = _btn("100%", "outline", height=26, min_width=48)
        self._zoom_btn.setToolTip("Fit width")
        self._zoom_btn.clicked.connect(self._fit_width)
        bar.addWidget(self._zoom_btn)
        self._zoom_in_btn = _btn("+", "outline", height=26, min_width=28)
        self._zoom_in_btn.setToolTip("Zoom in")
        self._zoom_in_btn.clicked.connect(lambda: self._set_zoom(self._zoom + 0.25))
        bar.addWidget(self._zoom_in_btn)
        outer.addLayout(bar)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet(
            f"QScrollArea{{background:{t.bg_table};border:1px solid {t.border};"
            "border-radius:6px;}")
        self._canvas = QLabel()
        self._canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._canvas.setStyleSheet(f"background:{t.bg_table};")
        self._scroll.setWidget(self._canvas)
        outer.addWidget(self._scroll, 1)

        self._status = _lbl("", 10, color=t.text_muted)
        self._status.setWordWrap(True)
        outer.addWidget(self._status)
        self._sync_controls()

    # -- data ------------------------------------------------------------

    @property
    def current_path(self) -> str:
        return self._path

    @property
    def page(self) -> int:
        return self._page

    @property
    def page_count(self) -> int:
        return self._page_count

    def clear(self, message: str = "No document selected"):
        self._path = ""
        self._extracted = None
        self._page = 1
        self._page_count = 0
        self._highlight = None
        self._title.setText(message)
        self._status.setText("")
        self._canvas.setPixmap(QPixmap())
        self._sync_controls()

    def load_document(self, path: str, page: int = 1, highlight_bbox=None):
        """Load ``path`` and render the requested page (PDF or image)."""
        self._path = path or ""
        self._highlight = None
        if not self._path or not os.path.isfile(self._path):
            self.clear("Document not found")
            self._status.setText(path or "No document selected")
            return
        ext = os.path.splitext(self._path)[1].lower()
        self._title.setText(os.path.basename(self._path))
        if ext in (".png", ".jpg", ".jpeg", ".bmp", ".webp"):
            pix = QPixmap(self._path)
            self._extracted = {"page_count": 1 if not pix.isNull() else 0,
                               "pages": [], "source": "image"}
            self._page_count = self._extracted["page_count"]
            self._page = 1
            self._canvas.setPixmap(pix)
            self._status.setText(
                f"Image · {pix.width()}×{pix.height()}" if not pix.isNull()
                else "Could not read image")
            self._sync_controls()
            self.documentLoaded.emit(self._extracted)
            return
        try:
            from core.drafting.index import extract_document
            self._extracted = extract_document(self._path)
        except Exception as exc:  # shown in the panel instead of crashing
            self._extracted = None
            self._page_count = 0
            self._canvas.setPixmap(QPixmap())
            self._status.setText(f"Could not read document: {exc}")
            self._sync_controls()
            return
        self._page_count = int(self._extracted.get("page_count") or 0)
        self.documentLoaded.emit(self._extracted)
        self.show_page(page, highlight_bbox)

    def set_highlight(self, page: int | None, bbox=None):
        """Jump to ``page`` and draw a highlight over ``bbox`` (PDF points)."""
        if page is None:
            self._highlight = None
            if self._page:
                self.show_page(self._page)
            return
        self.show_page(page, bbox)

    def show_page(self, page: int, highlight_bbox=None):
        if not self._extracted or self._page_count <= 0:
            return
        page = max(1, min(int(page or 1), self._page_count))
        self._page = page
        self._highlight = highlight_bbox
        if not self._path.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp")):
            try:
                from core.drafting.index import render_page
                rendered = render_page(self._path, page, zoom=self._zoom)
            except Exception as exc:
                self._status.setText(f"Could not render page {page}: {exc}")
                self._sync_controls()
                return
            png = rendered.get("png") if isinstance(rendered, dict) else rendered
            pix = QPixmap()
            if png and not pix.loadFromData(png):
                self._status.setText("Could not render page image")
                self._sync_controls()
                return
            self._status.setText(
                f"Page {page} of {self._page_count} · "
                f"{self._extracted.get('source', 'embedded')} text")
        else:
            pix = QPixmap(self._path)
        if highlight_bbox is not None and not pix.isNull():
            self._draw_highlight(pix, page, highlight_bbox)
        self._canvas.setPixmap(pix)
        self._sync_controls()
        self.pageChanged.emit(page)

    def _draw_highlight(self, pix: QPixmap, page: int, bbox):
        """Draw a translucent highlight rectangle scaled from PDF points."""
        x0, y0, x1, y1 = self._bbox_tuple(bbox)
        if x1 <= x0 and y1 <= y0:
            return
        pages = (self._extracted or {}).get("pages") or []
        info = next((p for p in pages if int(p.get("page_number", 0)) == int(page)), None)
        if not info:
            return
        pw = float(info.get("width") or 0) or float(pix.width())
        ph = float(info.get("height") or 0) or float(pix.height())
        if pw <= 0 or ph <= 0:
            return
        sx = pix.width() / pw
        sy = pix.height() / ph
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(202, 138, 4), 2))
        painter.setBrush(QColor(250, 204, 21, 100))
        painter.drawRect(QRectF(x0 * sx, y0 * sy,
                                max(2.0, (x1 - x0) * sx),
                                max(2.0, (y1 - y0) * sy)))
        painter.end()

    @staticmethod
    def _bbox_tuple(bbox):
        if isinstance(bbox, dict):
            return (float(bbox.get("x0", 0)), float(bbox.get("y0", 0)),
                    float(bbox.get("x1", 0)), float(bbox.get("y1", 0)))
        try:
            values = list(bbox)
            if len(values) >= 4:
                return tuple(float(v) for v in values[:4])
        except (TypeError, ValueError):
            pass
        return (0.0, 0.0, 0.0, 0.0)

    def _set_zoom(self, zoom: float):
        self._zoom = max(0.5, min(3.5, round(float(zoom), 2)))
        if self._path and self._page_count:
            self.show_page(self._page, self._highlight)

    def _fit_width(self):
        width = max(200, self._scroll.viewport().width() - 24)
        pages = (self._extracted or {}).get("pages") or []
        info = next((p for p in pages
                     if int(p.get("page_number", 0)) == int(self._page)), None)
        page_pt = float((info or {}).get("width") or 595.0)
        # render_page zoom is relative to 72 dpi points; pixmap px / zoom = pt.
        self._set_zoom(max(0.5, width / max(1.0, page_pt) * 1.0))

    def _sync_controls(self):
        has_doc = bool(self._extracted) and self._page_count > 0
        self._prev_btn.setEnabled(has_doc and self._page > 1)
        self._next_btn.setEnabled(has_doc and self._page < self._page_count)
        self._zoom_out_btn.setEnabled(has_doc)
        self._zoom_in_btn.setEnabled(has_doc)
        self._zoom_btn.setEnabled(has_doc)
        self._page_lbl.setText(
            f"{self._page if has_doc else '—'} / "
            f"{self._page_count if has_doc else '—'}")
        self._zoom_btn.setText(f"{int(round(self._zoom * 100))}%")

    def repaint_theme(self, t=None):
        t = t or _t()
        self._scroll.setStyleSheet(
            f"QScrollArea{{background:{t.bg_table};border:1px solid {t.border};"
            "border-radius:6px;}")
        self._canvas.setStyleSheet(f"background:{t.bg_table};")
        self._title.setStyleSheet(
            f"color:{t.text_muted}; font-size:11px; font-weight:bold;")
        self._page_lbl.setStyleSheet(f"color:{t.text_muted}; font-size:11px;")
        self._status.setStyleSheet(f"color:{t.text_muted}; font-size:10px;")
