"""Theme-aware line icons for the Drafting workspace (Phase 7 polish).

Drawn with QPainter using the current theme foreground so buttons/actions stay
legible in both light and dark themes without depending on bitmap assets.
"""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from ui._theme import _t

_CACHE: dict[tuple[str, str], QIcon] = {}


def _pen(color: str, width: float = 3.0):
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _draw(name: str, p: QPainter, color: str):
    p.setPen(_pen(color))
    p.setBrush(Qt.BrushStyle.NoBrush)
    if name == "new":
        p.drawRoundedRect(QRectF(11, 6, 18, 28), 3, 3)
        p.drawLine(QPointF(20, 15), QPointF(20, 25))
        p.drawLine(QPointF(15, 20), QPointF(25, 20))
    elif name == "duplicate":
        p.drawRoundedRect(QRectF(8, 10, 16, 22), 3, 3)
        p.drawRoundedRect(QRectF(16, 6, 16, 22), 3, 3)
    elif name == "delete":
        p.drawLine(QPointF(9, 12), QPointF(31, 12))
        p.drawLine(QPointF(16, 8), QPointF(24, 8))
        p.drawRoundedRect(QRectF(12, 12, 16, 22), 2, 2)
        p.drawLine(QPointF(17, 17), QPointF(17, 28))
        p.drawLine(QPointF(23, 17), QPointF(23, 28))
    elif name == "export":
        p.drawLine(QPointF(20, 6), QPointF(20, 24))
        p.drawLine(QPointF(14, 18), QPointF(20, 24))
        p.drawLine(QPointF(26, 18), QPointF(20, 24))
        p.drawLine(QPointF(8, 25), QPointF(8, 32))
        p.drawLine(QPointF(8, 32), QPointF(32, 32))
        p.drawLine(QPointF(32, 32), QPointF(32, 25))
    elif name == "template":
        p.drawRoundedRect(QRectF(9, 6, 22, 28), 3, 3)
        p.drawLine(QPointF(14, 13), QPointF(26, 13))
        p.drawLine(QPointF(14, 19), QPointF(26, 19))
        p.drawLine(QPointF(14, 25), QPointF(21, 25))
    elif name == "case_details":
        p.drawRoundedRect(QRectF(7, 8, 26, 24), 3, 3)
        p.drawEllipse(QRectF(12, 13, 7, 7))
        p.drawLine(QPointF(22, 15), QPointF(29, 15))
        p.drawLine(QPointF(22, 20), QPointF(29, 20))
        p.drawLine(QPointF(12, 26), QPointF(29, 26))
    elif name == "standards":
        for y in (13, 20, 27):
            p.drawLine(QPointF(9, y), QPointF(12, y))
            p.drawLine(QPointF(16, y), QPointF(31, y))
        p.setBrush(QColor(color))
        for y in (13, 20, 27):
            p.drawEllipse(QPointF(10.5, y), 1.4, 1.4)
    elif name == "registries":
        p.drawRoundedRect(QRectF(8, 12, 24, 20), 3, 3)
        p.drawLine(QPointF(8, 16), QPointF(15, 16))
        p.drawLine(QPointF(15, 16), QPointF(18, 12))
        p.drawLine(QPointF(18, 12), QPointF(31, 12))
        p.drawLine(QPointF(14, 22), QPointF(26, 22))
        p.drawLine(QPointF(14, 27), QPointF(23, 27))
    elif name == "cover":
        p.drawRoundedRect(QRectF(9, 6, 22, 28), 3, 3)
        p.drawLine(QPointF(14, 14), QPointF(26, 14))
        p.drawLine(QPointF(17, 21), QPointF(23, 21))
        p.drawLine(QPointF(14, 28), QPointF(26, 28))
    elif name == "precedent":
        p.drawLine(QPointF(12, 7), QPointF(12, 33))
        p.drawLine(QPointF(12, 7), QPointF(27, 7))
        p.drawLine(QPointF(27, 7), QPointF(27, 33))
        p.drawLine(QPointF(12, 22), QPointF(27, 22))
        p.drawLine(QPointF(8, 10), QPointF(8, 32))
    elif name == "ai":
        def star(cx, cy, r):
            path = QPainterPath()
            for i in range(8):
                import math
                angle = math.pi / 4 * i
                rr = r if i % 2 == 0 else r * 0.35
                x = cx + math.cos(angle) * rr
                y = cy + math.sin(angle) * rr
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            path.closeSubpath()
            p.drawPath(path)
        star(20, 20, 11)
        star(30, 11, 4)
    elif name == "bundle":
        p.drawRoundedRect(QRectF(10, 8, 20, 24), 2, 2)
        p.drawLine(QPointF(7, 13), QPointF(7, 31))
        p.drawLine(QPointF(33, 13), QPointF(33, 31))
        p.drawLine(QPointF(15, 14), QPointF(25, 14))
        p.drawLine(QPointF(15, 20), QPointF(25, 20))
        p.drawLine(QPointF(15, 26), QPointF(22, 26))
    elif name == "review":
        p.drawRoundedRect(QRectF(7, 8, 26, 19), 4, 4)
        p.drawLine(QPointF(13, 27), QPointF(13, 33))
        p.drawLine(QPointF(13, 33), QPointF(19, 27))
        p.drawLine(QPointF(14, 15), QPointF(26, 15))
        p.drawLine(QPointF(14, 21), QPointF(22, 21))
    elif name == "compare":
        p.drawRoundedRect(QRectF(8, 8, 10, 24), 2, 2)
        p.drawRoundedRect(QRectF(22, 8, 10, 24), 2, 2)
        p.drawLine(QPointF(11, 14), QPointF(15, 14))
        p.drawLine(QPointF(25, 18), QPointF(29, 18))
        p.drawLine(QPointF(25, 24), QPointF(29, 24))
    elif name == "add_files":
        p.drawRoundedRect(QRectF(9, 7, 19, 26), 2, 2)
        p.drawLine(QPointF(33, 18), QPointF(33, 28))
        p.drawLine(QPointF(28, 23), QPointF(38, 23))
        p.drawLine(QPointF(14, 15), QPointF(23, 15))
        p.drawLine(QPointF(14, 21), QPointF(20, 21))
    elif name == "refresh":
        p.drawArc(QRectF(9, 9, 22, 22), 30 * 16, 280 * 16)
        p.drawLine(QPointF(28, 10), QPointF(28, 17))
        p.drawLine(QPointF(28, 10), QPointF(21, 10))
    elif name == "up":
        p.drawLine(QPointF(12, 23), QPointF(20, 15))
        p.drawLine(QPointF(20, 15), QPointF(28, 23))
    elif name == "down":
        p.drawLine(QPointF(12, 17), QPointF(20, 25))
        p.drawLine(QPointF(20, 25), QPointF(28, 17))
    elif name == "add":
        p.drawLine(QPointF(20, 10), QPointF(20, 30))
        p.drawLine(QPointF(10, 20), QPointF(30, 20))
    elif name == "remove":
        p.drawLine(QPointF(10, 20), QPointF(30, 20))
    elif name == "snapshot":
        p.drawRoundedRect(QRectF(8, 12, 24, 19), 3, 3)
        p.drawEllipse(QRectF(15.5, 17, 9, 9))
        p.drawLine(QPointF(14, 12), QPointF(16, 8))
        p.drawLine(QPointF(16, 8), QPointF(24, 8))
        p.drawLine(QPointF(24, 8), QPointF(26, 12))
    elif name == "restore":
        p.drawArc(QRectF(9, 9, 22, 22), 120 * 16, 280 * 16)
        p.drawLine(QPointF(12, 10), QPointF(12, 17))
        p.drawLine(QPointF(12, 10), QPointF(19, 10))
    elif name == "settings":
        p.drawEllipse(QRectF(14, 14, 12, 12))
        import math
        for i in range(8):
            a = math.pi / 4 * i
            x1 = 20 + math.cos(a) * 8
            y1 = 20 + math.sin(a) * 8
            x2 = 20 + math.cos(a) * 13
            y2 = 20 + math.sin(a) * 13
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    elif name == "audit":
        p.drawRoundedRect(QRectF(10, 7, 20, 26), 2, 2)
        p.drawLine(QPointF(15, 14), QPointF(25, 14))
        p.drawLine(QPointF(15, 20), QPointF(25, 20))
        p.drawLine(QPointF(15, 26), QPointF(21, 26))
    elif name == "edit":
        path = QPainterPath()
        path.moveTo(9, 31)
        path.lineTo(12, 23)
        path.lineTo(26, 9)
        path.lineTo(31, 14)
        path.lineTo(17, 28)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(23, 12), QPointF(28, 17))
    elif name == "check":
        p.drawLine(QPointF(9, 21), QPointF(17, 29))
        p.drawLine(QPointF(17, 29), QPointF(31, 12))
    elif name == "close":
        p.drawLine(QPointF(12, 12), QPointF(28, 28))
        p.drawLine(QPointF(28, 12), QPointF(12, 28))
    elif name == "import":
        p.drawLine(QPointF(20, 7), QPointF(20, 24))
        p.drawLine(QPointF(14, 18), QPointF(20, 24))
        p.drawLine(QPointF(26, 18), QPointF(20, 24))
        p.drawLine(QPointF(8, 27), QPointF(8, 33))
        p.drawLine(QPointF(8, 33), QPointF(32, 33))
        p.drawLine(QPointF(32, 33), QPointF(32, 27))
    elif name == "search":
        p.drawEllipse(QRectF(9, 9, 16, 16))
        p.drawLine(QPointF(23, 23), QPointF(31, 31))
    elif name == "save":
        p.drawRoundedRect(QRectF(8, 8, 24, 24), 2, 2)
        p.drawRect(QRectF(14, 8, 12, 8))
        p.drawRoundedRect(QRectF(13, 20, 14, 12), 1, 1)
    elif name == "rich":
        p.drawLine(QPointF(11, 13), QPointF(29, 13))
        p.drawLine(QPointF(11, 20), QPointF(29, 20))
        p.drawLine(QPointF(11, 27), QPointF(23, 27))
        p.setPen(_pen(color, 4.0))
        p.drawLine(QPointF(12, 20), QPointF(18, 20))
    elif name == "markdown":
        p.drawRoundedRect(QRectF(7, 10, 26, 20), 3, 3)
        p.drawLine(QPointF(12, 25), QPointF(12, 16))
        p.drawLine(QPointF(12, 16), QPointF(16, 21))
        p.drawLine(QPointF(16, 21), QPointF(20, 16))
        p.drawLine(QPointF(20, 16), QPointF(20, 25))
        p.drawLine(QPointF(25, 16), QPointF(25, 24))
        p.drawLine(QPointF(22, 21), QPointF(25, 24))
        p.drawLine(QPointF(28, 21), QPointF(25, 24))
    else:
        p.drawEllipse(QRectF(10, 10, 20, 20))


def _render_pixmap(name: str, color: str, size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    try:
        scale = size / 40.0
        painter.scale(scale, scale)
        _draw(str(name), painter, str(color))
    finally:
        painter.end()
    return pm


def draft_icon(name: str, color: str = "#000000", size: int = 40,
               disabled_color: str | None = None) -> QIcon:
    """Return (cached) QIcon for ``name`` drawn in ``color``.

    When ``disabled_color`` is given, a muted pixmap is registered for the
    icon's Disabled state so disabled buttons look unmistakably inactive.
    """
    key = (str(name), str(color), int(size), str(disabled_color or ""))
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    icon = QIcon(_render_pixmap(str(name), str(color), int(size)))
    if disabled_color:
        icon.addPixmap(
            _render_pixmap(str(name), str(disabled_color), int(size)),
            QIcon.Mode.Disabled)
    _CACHE[key] = icon
    return icon


def themed_icon(name: str, style: str = "outline") -> QIcon:
    """Icon whose colour matches the active theme and button ``style``."""
    t = _t()
    color = (t.accent_text if style in
             ("primary", "secondary", "success", "danger", "edit", "delete")
             else t.text_primary)
    return draft_icon(name, color, 40, t.text_disabled)
