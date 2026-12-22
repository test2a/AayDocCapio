"""In-app document preview for the drafting workspace (Phase 1).

Renders PDF pages to an image off the UI thread boundary via
``core.drafting.index.render_page`` and supports page navigation, zoom/fit,
in-document search with hit cycling and highlight overlays anchored to a
citation bbox. Image files preview directly with scaled zoom.
"""

from __future__ import annotations

import os

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui._theme import _t
from ui.helpers import _btn, _lbl

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".webp")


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
        # Original pixmap for image files so zoom/fit can rescale it.
        self._image_pixmap = QPixmap()
        # In-document search state.
        self._hits = []
        self._hit_index = -1
        self._search_query = ""
        self._build()

    # -- shell -----------------------------------------------------------

    def _build(self):
        t = _t()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self._title = _lbl("No document selected", 11, bold=True,
                           color=t.text_muted)
        self._title.setSizePolicy(QSizePolicy.Policy.Expanding,
                                  QSizePolicy.Policy.Preferred)
        bar.addWidget(self._title, 1)

        self._prev_btn = _btn("Prev", "outline", height=26, min_width=48)
        self._prev_btn.setToolTip("Previous page (Alt+Left)")
        self._prev_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._prev_btn.clicked.connect(lambda: self.show_page(self._page - 1))
        bar.addWidget(self._prev_btn)
        self._page_lbl = _lbl("— / —", 11, color=t.text_muted)
        self._page_lbl.setMinimumWidth(54)
        self._page_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bar.addWidget(self._page_lbl)
        self._next_btn = _btn("Next", "outline", height=26, min_width=48)
        self._next_btn.setToolTip("Next page (Alt+Right)")
        self._next_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._next_btn.clicked.connect(lambda: self.show_page(self._page + 1))
        bar.addWidget(self._next_btn)

        self._zoom_out_btn = _btn("−", "outline", height=26, min_width=28)
        self._zoom_out_btn.setToolTip("Zoom out (Ctrl+-)")
        self._zoom_out_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._zoom_out_btn.clicked.connect(lambda: self._set_zoom(self._zoom - 0.25))
        bar.addWidget(self._zoom_out_btn)
        self._zoom_btn = _btn("150%", "outline", height=26, min_width=48)
        self._zoom_btn.setToolTip("Fit page width (Ctrl+0)")
        self._zoom_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._zoom_btn.clicked.connect(self._fit_width)
        bar.addWidget(self._zoom_btn)
        self._zoom_in_btn = _btn("+", "outline", height=26, min_width=28)
        self._zoom_in_btn.setToolTip("Zoom in (Ctrl+=)")
        self._zoom_in_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._zoom_in_btn.clicked.connect(lambda: self._set_zoom(self._zoom + 0.25))
        bar.addWidget(self._zoom_in_btn)
        outer.addLayout(bar)

        # Search row: query input, Find/Prev/Next/Clear and hit counter.
        search_row = QHBoxLayout()
        search_row.setSpacing(6)
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Search in document…")
        self._search_input.setToolTip("Search in document (Ctrl+F, Enter for next)")
        self._search_input.setClearButtonEnabled(False)
        self._search_input.setMinimumHeight(26)
        self._search_input.returnPressed.connect(self._on_search_returned)
        search_row.addWidget(self._search_input, 1)

        self._find_btn = _btn("Find", "outline", height=26, min_width=48)
        self._find_btn.setToolTip("Find matches (Enter)")
        self._find_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._find_btn.clicked.connect(lambda: self._on_search_returned())
        search_row.addWidget(self._find_btn)

        self._search_prev_btn = _btn("Prev", "outline", height=26, min_width=48)
        self._search_prev_btn.setToolTip("Previous match (Shift+Enter)")
        self._search_prev_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._search_prev_btn.clicked.connect(self.previous_hit)
        search_row.addWidget(self._search_prev_btn)

        self._search_next_btn = _btn("Next", "outline", height=26, min_width=48)
        self._search_next_btn.setToolTip("Next match (Enter)")
        self._search_next_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._search_next_btn.clicked.connect(self.next_hit)
        search_row.addWidget(self._search_next_btn)

        self._search_clear_btn = _btn("Clear", "outline", height=26, min_width=48)
        self._search_clear_btn.setToolTip("Clear search (Esc)")
        self._search_clear_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._search_clear_btn.clicked.connect(self.clear_search)
        search_row.addWidget(self._search_clear_btn)

        self._hit_lbl = _lbl("", 10, color=t.text_muted)
        self._hit_lbl.setMinimumWidth(72)
        self._hit_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        search_row.addWidget(self._hit_lbl)
        outer.addLayout(search_row)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._canvas = QLabel()
        self._canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._scroll.setWidget(self._canvas)
        outer.addWidget(self._scroll, 1)

        self._status = _lbl("", 10, color=t.text_muted)
        self._status.setWordWrap(True)
        outer.addWidget(self._status)

        self._install_shortcuts()
        self._apply_theme_styles(t)
        self._sync_controls()

    def _install_shortcuts(self):
        self._shortcut_find = QShortcut(QKeySequence("Ctrl+F"), self)
        self._shortcut_find.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_find.activated.connect(self._focus_search)

        self._shortcut_prev_page = QShortcut(QKeySequence("Alt+Left"), self)
        self._shortcut_prev_page.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_prev_page.activated.connect(
            lambda: self.show_page(self._page - 1))

        self._shortcut_next_page = QShortcut(QKeySequence("Alt+Right"), self)
        self._shortcut_next_page.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_next_page.activated.connect(
            lambda: self.show_page(self._page + 1))

        self._shortcut_zoom_in = QShortcut(QKeySequence("Ctrl+="), self)
        self._shortcut_zoom_in.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_zoom_in.activated.connect(
            lambda: self._set_zoom(self._zoom + 0.25))

        self._shortcut_zoom_out = QShortcut(QKeySequence("Ctrl+-"), self)
        self._shortcut_zoom_out.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_zoom_out.activated.connect(
            lambda: self._set_zoom(self._zoom - 0.25))

        self._shortcut_fit = QShortcut(QKeySequence("Ctrl+0"), self)
        self._shortcut_fit.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._shortcut_fit.activated.connect(self._fit_width)

        self._shortcut_clear_search = QShortcut(QKeySequence("Escape"),
                                                self._search_input)
        self._shortcut_clear_search.setContext(
            Qt.ShortcutContext.WidgetShortcut)
        self._shortcut_clear_search.activated.connect(self.clear_search)

    def _focus_search(self):
        if self._search_input.isEnabled():
            self._search_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self._search_input.selectAll()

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

    @property
    def hits(self) -> list[dict]:
        """Hits from the latest in-document search."""
        return list(self._hits)

    @property
    def hit_index(self) -> int:
        """Zero-based index of the active hit, or -1 when none is active."""
        return self._hit_index

    def _is_image(self) -> bool:
        return os.path.splitext(self._path)[1].lower() in IMAGE_EXTENSIONS

    def _reset_search_state(self):
        self._hits = []
        self._hit_index = -1
        self._search_query = ""
        self._hit_lbl.setText("")
        self._search_input.blockSignals(True)
        self._search_input.clear()
        self._search_input.blockSignals(False)

    def _has_text(self) -> bool:
        extracted = self._extracted
        if not isinstance(extracted, dict):
            return False
        if extracted.get("source") == "image":
            return False
        for page in extracted.get("pages") or []:
            for paragraph in page.get("paragraphs") or []:
                if (paragraph.get("text") or "").strip():
                    return True
        return False

    def clear(self, message: str = "No document selected"):
        self._path = ""
        self._extracted = None
        self._page = 1
        self._page_count = 0
        self._highlight = None
        self._image_pixmap = QPixmap()
        self._reset_search_state()
        self._title.setText(message)
        self._status.setText("")
        self._canvas.setPixmap(QPixmap())
        self._sync_controls()

    def load_document(self, path: str, page: int = 1, highlight_bbox=None):
        """Load ``path`` and render the requested page (PDF or image)."""
        self._path = path or ""
        self._highlight = None
        self._image_pixmap = QPixmap()
        self._reset_search_state()
        if not self._path or not os.path.isfile(self._path):
            self.clear("Document not found")
            self._status.setText(
                f"Document not found: {path}" if path
                else "No document selected")
            return
        ext = os.path.splitext(self._path)[1].lower()
        self._title.setText(os.path.basename(self._path))
        if ext in IMAGE_EXTENSIONS:
            pix = QPixmap(self._path)
            if pix.isNull():
                self._extracted = None
                self._page_count = 0
                self._page = 1
                self._canvas.setPixmap(QPixmap())
                self._status.setText("Could not read image")
                self._sync_controls()
                return
            self._image_pixmap = pix
            self._extracted = {
                "page_count": 1,
                "pages": [],
                "source": "image",
                "width": pix.width(),
                "height": pix.height(),
            }
            self._page_count = 1
            self._page = 1
            self._zoom = 1.0
            self.documentLoaded.emit(self._extracted)
            self.show_page(1, highlight_bbox)
            return
        try:
            from core.drafting.index import extract_document
            self._extracted = extract_document(self._path)
        except Exception as exc:
            # Show the failure in the panel instead of crashing.
            self._extracted = None
            self._page_count = 0
            self._page = 1
            self._canvas.setPixmap(QPixmap())
            self._status.setText(f"Could not read document: {exc}")
            self._sync_controls()
            return
        self._page_count = int(self._extracted.get("page_count") or 0)
        self.documentLoaded.emit(self._extracted)
        if self._page_count <= 0:
            self._canvas.setPixmap(QPixmap())
            self._status.setText("Document has no pages")
            self._sync_controls()
            return
        self.show_page(page, highlight_bbox)

    def set_highlight(self, page: int | None, bbox=None):
        """Jump to ``page`` and draw a highlight over ``bbox`` (PDF points)."""
        if page is None:
            self._highlight = None
            if self._page and self._extracted and self._page_count > 0:
                self.show_page(self._page)
            return
        self.show_page(page, bbox)

    def show_page(self, page: int, highlight_bbox=None):
        if not self._extracted or self._page_count <= 0:
            return
        page = max(1, min(int(page or 1), self._page_count))
        self._page = page
        self._highlight = highlight_bbox
        if self._is_image():
            pix = self._scaled_image_pixmap()
            if pix.isNull():
                self._canvas.setPixmap(QPixmap())
                self._status.setText(self._build_status(page))
                self._sync_controls()
                return
        else:
            try:
                from core.drafting.index import render_page
                rendered = render_page(self._path, page, zoom=self._zoom)
            except Exception as exc:
                self._canvas.setPixmap(QPixmap())
                self._status.setText(f"Could not render page {page}: {exc}")
                self._sync_controls()
                return
            png = rendered.get("png") if isinstance(rendered, dict) else rendered
            pix = QPixmap()
            if not png or not pix.loadFromData(png):
                self._canvas.setPixmap(QPixmap())
                self._status.setText("Could not render page image")
                self._sync_controls()
                return
        if highlight_bbox is not None and not pix.isNull():
            pix = pix.copy()
            self._draw_highlight(pix, page, highlight_bbox)
        self._canvas.setPixmap(pix)
        self._status.setText(self._build_status(page))
        self._sync_controls()
        self.pageChanged.emit(page)

    def _scaled_image_pixmap(self) -> QPixmap:
        if self._image_pixmap is None or self._image_pixmap.isNull():
            return QPixmap()
        width = max(1, int(round(self._image_pixmap.width() * self._zoom)))
        height = max(1, int(round(self._image_pixmap.height() * self._zoom)))
        return self._image_pixmap.scaled(
            width, height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)

    def _page_info(self, page: int | None = None):
        pages = (self._extracted or {}).get("pages") or []
        target = int(page if page is not None else self._page)
        return next(
            (p for p in pages if int(p.get("page_number", 0)) == target), None)

    def _source_label(self, page: int | None = None) -> str:
        if self._is_image():
            return "Image"
        info = self._page_info(page)
        source = (info or {}).get("source")
        if source is None and isinstance(self._extracted, dict):
            source = self._extracted.get("source")
        return {
            "embedded": "Embedded text",
            "ocr": "OCR text",
            "none": "Image only — no text layer",
        }.get(source or "embedded", "Embedded text")

    def _build_status(self, page: int | None = None) -> str:
        target = int(page if page is not None else self._page)
        zoom_pct = int(round(self._zoom * 100))
        parts = [f"Page {target} of {self._page_count}",
                 self._source_label(target)]
        if self._is_image() and self._image_pixmap is not None \
                and not self._image_pixmap.isNull():
            parts.append(
                f"{self._image_pixmap.width()}×{self._image_pixmap.height()}")
        parts.append(f"{zoom_pct}%")
        return " · ".join(parts)

    def _draw_highlight(self, pix: QPixmap, page: int, bbox):
        """Draw a translucent highlight rectangle scaled from PDF points."""
        x0, y0, x1, y1 = self._bbox_tuple(bbox)
        if x1 <= x0 and y1 <= y0:
            return
        info = self._page_info(page)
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

    # -- search ----------------------------------------------------------

    def search(self, query: str | None = None) -> list[dict]:
        """Search the extracted document text and jump to the first hit."""
        if query is None:
            query = self._search_input.text()
        query = (query or "").strip()
        if self._search_input.text().strip() != query:
            self._search_input.blockSignals(True)
            self._search_input.setText(query)
            self._search_input.blockSignals(False)
        self._hits = []
        self._hit_index = -1
        self._search_query = query
        if not self._extracted or self._page_count <= 0:
            self._hit_lbl.setText("")
            self._sync_search_controls()
            return []
        if not query:
            self._hit_lbl.setText("")
            self._sync_search_controls()
            return []
        if not self._has_text():
            self._hit_lbl.setText("No embedded text to search")
            self._sync_search_controls()
            return []
        try:
            from core.drafting.index import find_hits
            found = find_hits(self._extracted, query)
        except Exception:
            found = []
        self._hits = list(found or [])
        if not self._hits:
            self._hit_lbl.setText("No matches")
            self._sync_search_controls()
            return []
        self._hit_index = 0
        self._hit_lbl.setText(f"1 of {len(self._hits)}")
        first = self._hits[0]
        self.show_page(int(first.get("page") or 1), first.get("bbox"))
        self._sync_search_controls()
        return list(self._hits)

    def _on_search_returned(self):
        query = self._search_input.text().strip()
        if self._hits and query == self._search_query:
            self.next_hit()
        else:
            self.search(query)

    def next_hit(self):
        """Move to the next search hit, wrapping across pages."""
        if not self._hits:
            return None
        if self._hit_index < 0:
            self._hit_index = 0
        else:
            self._hit_index = (self._hit_index + 1) % len(self._hits)
        return self._activate_hit()

    def previous_hit(self):
        """Move to the previous search hit, wrapping across pages."""
        if not self._hits:
            return None
        if self._hit_index < 0:
            self._hit_index = len(self._hits) - 1
        else:
            self._hit_index = (self._hit_index - 1) % len(self._hits)
        return self._activate_hit()

    def _activate_hit(self):
        hit = self._hits[self._hit_index]
        self._hit_lbl.setText(
            f"{self._hit_index + 1} of {len(self._hits)}")
        self.show_page(int(hit.get("page") or 1), hit.get("bbox"))
        self._sync_search_controls()
        return hit

    def clear_search(self):
        """Clear the search query, hits, highlight and hit label."""
        self._reset_search_state()
        if self._extracted and self._page_count > 0:
            self.show_page(self._page)
        self._sync_search_controls()

    def _sync_search_controls(self):
        has_doc = bool(self._extracted) and self._page_count > 0
        has_text = has_doc and self._has_text()
        has_hits = has_text and bool(self._hits)
        self._search_input.setEnabled(has_text)
        self._find_btn.setEnabled(has_text)
        self._search_prev_btn.setEnabled(has_hits)
        self._search_next_btn.setEnabled(has_hits)
        self._search_clear_btn.setEnabled(
            has_text and (bool(self._hits)
                          or bool(self._search_input.text().strip())))

    # -- zoom ------------------------------------------------------------

    def _set_zoom(self, zoom: float):
        self._zoom = max(0.25, min(5.0, round(float(zoom), 2)))
        if self._path and self._page_count:
            self.show_page(self._page, self._highlight)
        else:
            self._sync_controls()

    def _fit_width(self):
        width = max(120, self._scroll.viewport().width() - 24)
        if self._is_image():
            base_width = (self._image_pixmap.width()
                          if self._image_pixmap is not None
                          and not self._image_pixmap.isNull() else 1)
            self._set_zoom(width / max(1.0, float(base_width)))
            return
        info = self._page_info(self._page)
        page_pt = float((info or {}).get("width") or 595.0)
        # render_page zoom is relative to 72 dpi points; pixmap px / zoom = pt.
        self._set_zoom(width / max(1.0, page_pt))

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
        self._sync_search_controls()

    # -- theme -----------------------------------------------------------

    @staticmethod
    def _outline_button_style(t) -> str:
        return (
            f"QPushButton {{ background:transparent; color:{t.text_primary}; "
            f"border:1px solid {t.border}; border-radius:6px; "
            f"padding:4px 10px; font-weight:bold; font-size:12px; }}"
            f"QPushButton:hover {{ background:{t.bg_table_alt}; }}"
            f"QPushButton:focus {{ border:2px solid {t.border_focus}; }}"
            f"QPushButton:disabled {{ background:{t.bg_table_alt}; "
            f"color:{t.text_muted}; }}"
        )

    def _apply_theme_styles(self, t):
        self._scroll.setStyleSheet(
            f"QScrollArea{{background:{t.bg_table};border:1px solid {t.border};"
            "border-radius:6px;}")
        self._canvas.setStyleSheet(f"background:{t.bg_table};")
        self._title.setStyleSheet(
            f"color:{t.text_muted}; font-size:11px; font-weight:bold;")
        self._page_lbl.setStyleSheet(f"color:{t.text_muted}; font-size:11px;")
        self._status.setStyleSheet(f"color:{t.text_muted}; font-size:10px;")
        self._hit_lbl.setStyleSheet(f"color:{t.text_muted}; font-size:10px;")
        self._search_input.setStyleSheet(
            f"QLineEdit {{ background:{t.bg_input}; color:{t.text_primary}; "
            f"border:1px solid {t.border}; border-radius:6px; "
            f"padding:4px 8px; font-size:12px; }}"
            f"QLineEdit:focus {{ border:1px solid {t.border_focus}; "
            f"background:{t.bg_input_focus}; }}"
            f"QLineEdit:disabled {{ color:{t.text_muted}; }}")
        button_style = self._outline_button_style(t)
        for button in (
            self._prev_btn, self._next_btn, self._zoom_out_btn,
            self._zoom_btn, self._zoom_in_btn, self._find_btn,
            self._search_prev_btn, self._search_next_btn,
            self._search_clear_btn,
        ):
            button.setStyleSheet(button_style)

    def repaint_theme(self, t=None):
        t = t or _t()
        self._apply_theme_styles(t)
