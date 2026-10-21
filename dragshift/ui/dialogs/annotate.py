"""Окно Annotate: стрелки, рамки, текст и маркер поверх изображения."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QInputDialog, QPushButton, QSlider, QLabel

from dragshift.core import images as imgs
from dragshift.ui import theme
from dragshift.ui.dialogs.base import (
    CanvasFrame, GlassDialog, ImageCanvas, Segmented, ToolContext, pil_to_qimage, preview_copy, qimage_to_pil,
    single_job,
)

COLORS = ["#ff4d4f", "#ffb020", "#3ddc84", "#4c8dff", "#ffffff", "#111111"]


@dataclass
class Shape:
    kind: str  # arrow / rect / text / marker
    color: QColor
    width: float  # в пикселях превью
    points: list[QPointF] = field(default_factory=list)
    text: str = ""


def draw_shape(p: QPainter, s: Shape) -> None:
    """Рисует фигуру в координатах изображения (масштаб задаёт вызывающий)."""
    if not s.points:
        return
    pen = QPen(s.color, s.width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    if s.kind == "marker":
        c = QColor(s.color)
        c.setAlpha(110)
        pen = QPen(c, s.width * 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath(s.points[0])
        for pt in s.points[1:]:
            path.lineTo(pt)
        p.drawPath(path)
        return
    if s.kind == "text":
        p.setFont(theme.font(max(10.0, s.width * 6), QFont.Weight.Bold))
        p.setPen(QColor(0, 0, 0, 160) if s.color.lightness() > 100 else QColor(255, 255, 255, 160))
        p.drawText(s.points[0] + QPointF(1, 1), s.text)
        p.setPen(s.color)
        p.drawText(s.points[0], s.text)
        return
    if len(s.points) < 2:
        return
    a, b = s.points[0], s.points[-1]
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if s.kind == "rect":
        p.drawRoundedRect(QRectF(a, b).normalized(), s.width, s.width)
    elif s.kind == "arrow":
        ang = math.atan2(b.y() - a.y(), b.x() - a.x())
        head = max(10.0, s.width * 4)
        back = QPointF(b.x() - head * 0.8 * math.cos(ang), b.y() - head * 0.8 * math.sin(ang))
        p.drawLine(a, back)
        left = QPointF(b.x() - head * math.cos(ang - 0.45), b.y() - head * math.sin(ang - 0.45))
        right = QPointF(b.x() - head * math.cos(ang + 0.45), b.y() - head * math.sin(ang + 0.45))
        p.setBrush(s.color)
        p.setPen(QPen(s.color, 1))
        p.drawPolygon(QPolygonF([b, left, right]))


class AnnotateCanvas(ImageCanvas):
    def __init__(self, dialog: "AnnotateDialog") -> None:
        super().__init__()
        self.dialog = dialog
        self.shapes: list[Shape] = []
        self.current: Shape | None = None
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton or self.image is None:
            return
        pt = self.to_image(e.position())
        d = self.dialog
        if d.tool.value() == "text":
            text, ok = QInputDialog.getText(self, "Текст", "Что написать:")
            if ok and text.strip():
                self.shapes.append(Shape("text", QColor(d.color), d.stroke.value(), [pt], text.strip()))
                self.update()
            return
        self.current = Shape(d.tool.value(), QColor(d.color), d.stroke.value(), [pt, pt])

    def mouseMoveEvent(self, e) -> None:
        if self.current is None:
            return
        pt = self.to_image(e.position())
        if self.current.kind == "marker":
            self.current.points.append(pt)
        else:
            self.current.points[-1] = pt
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if self.current is not None:
            a, b = self.current.points[0], self.current.points[-1]
            if self.current.kind == "marker" or math.dist((a.x(), a.y()), (b.x(), b.y())) > 3:
                self.shapes.append(self.current)
            self.current = None
            self.update()

    def paint_overlay(self, p: QPainter) -> None:
        r = self.image_rect()
        p.save()
        p.setClipRect(r)
        p.translate(r.topLeft())
        p.scale(self.scale(), self.scale())
        for s in self.shapes + ([self.current] if self.current else []):
            draw_shape(p, s)
        p.restore()


class AnnotateDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Пометки", ctx, QSize(940, 660))
        self.src = paths[0]
        self.full = imgs.open_image(self.src)
        self.base, self.scale_to_full = preview_copy(self.full)
        self.color = QColor(COLORS[0])
        self.subtitle.setText(f"{self.src.name} · {self.full.width} × {self.full.height}")

        tools = QHBoxLayout()
        self.tool = Segmented([("arrow", "➔  Стрелка"), ("rect", "▢  Рамка"), ("text", "T  Текст"),
                               ("marker", "▬  Маркер")])
        tools.addWidget(self.tool)
        tools.addSpacing(10)
        self.swatches: list[QPushButton] = []
        for c in COLORS:
            b = QPushButton()
            b.setFixedSize(24, 24)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                f"QPushButton {{ background: {c}; border-radius: 12px; border: 2px solid rgba(255,255,255,0.25);"
                f" padding: 0; min-height: 0; }} QPushButton:checked {{ border: 2px solid white; }}")
            b.clicked.connect(lambda _=False, col=c, btn=b: self._pick(col, btn))
            tools.addWidget(b)
            self.swatches.append(b)
        self.swatches[0].setChecked(True)
        tools.addSpacing(10)
        tools.addWidget(QLabel("Толщина"))
        self.stroke = QSlider(Qt.Orientation.Horizontal)
        self.stroke.setRange(2, 16)
        self.stroke.setValue(4)
        self.stroke.setFixedWidth(110)
        tools.addWidget(self.stroke)
        tools.addStretch(1)
        undo = QPushButton("↶ Шаг назад")
        undo.setObjectName("chip")
        undo.clicked.connect(self._undo)
        tools.addWidget(undo)
        self.body.addLayout(tools)

        self.canvas = AnnotateCanvas(self)
        self.canvas.set_image(self.base)
        self.body.addWidget(CanvasFrame(self.canvas), 1)
        self.standard_footer("Сохранить", self._save, extra_left=[("Очистить", self._clear)])

    def _pick(self, color: str, btn: QPushButton) -> None:
        self.color = QColor(color)
        for b in self.swatches:
            b.setChecked(b is btn)

    def _undo(self) -> None:
        if self.canvas.shapes:
            self.canvas.shapes.pop()
            self.canvas.update()

    def _clear(self) -> None:
        self.canvas.shapes.clear()
        self.canvas.update()

    def render_full(self) -> QImage:
        q = pil_to_qimage(self.full).convertToFormat(QImage.Format.Format_ARGB32)
        p = QPainter(q)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.scale(self.scale_to_full, self.scale_to_full)
        for s in self.canvas.shapes:
            draw_shape(p, s)
        p.end()
        return q

    def _save(self) -> None:
        def work():
            out = qimage_to_pil(self.render_full())
            if not imgs.has_alpha(self.full):
                out = out.convert("RGB")
            dest = self.save_image(out, self.src, "с пометками", icc=self.full.info.get("icc_profile"))
            return single_job("Пометки сохранены", self.src, dest)

        self.run_safely(work)
