"""Окно Redact: выделяем области мышью — пикселизация, размытие или чёрная плашка."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider

from dragshift.core import images as imgs
from dragshift.ui.dialogs.base import (
    CanvasFrame, GlassDialog, ImageCanvas, Segmented, ToolContext, pil_to_qimage, preview_copy,
    single_job,
)


class RedactCanvas(ImageCanvas):
    def __init__(self, dialog: "RedactDialog") -> None:
        super().__init__()
        self.dialog = dialog
        self.drag_from: QPointF | None = None
        self.drag_to: QPointF | None = None
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.drag_from = self.drag_to = self.to_image(e.position())

    def mouseMoveEvent(self, e) -> None:
        if self.drag_from is not None:
            self.drag_to = self.to_image(e.position())
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        if self.drag_from is not None and self.drag_to is not None:
            r = QRectF(self.drag_from, self.drag_to).normalized()
            if r.width() > 3 and r.height() > 3:
                self.dialog.add_region(r)
        self.drag_from = self.drag_to = None
        self.update()

    def paint_overlay(self, p: QPainter) -> None:
        if self.drag_from is None or self.drag_to is None:
            return
        a, b = self.to_widget(self.drag_from), self.to_widget(self.drag_to)
        p.setPen(QPen(QColor(255, 255, 255, 220), 1.5, Qt.PenStyle.DashLine))
        p.setBrush(QColor(255, 255, 255, 30))
        p.drawRect(QRectF(a, b).normalized())


class RedactDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Скрыть", ctx, QSize(900, 640))
        self.src = paths[0]
        self.full = imgs.open_image(self.src)
        self.base, self.scale_to_full = preview_copy(self.full)
        self.regions: list[QRectF] = []
        self.subtitle.setText(f"{self.src.name} · обведите мышью, что скрыть")

        row = QHBoxLayout()
        self.style_sel = Segmented([("pixelate", "▦ Пиксели"), ("blur", "◌ Размытие"), ("black", "■ Чёрная плашка")])
        self.style_sel.changed.connect(lambda _v: self._render())
        row.addWidget(self.style_sel)
        row.addSpacing(12)
        row.addWidget(QLabel("Сила"))
        self.strength = QSlider(Qt.Orientation.Horizontal)
        self.strength.setRange(6, 40)
        self.strength.setValue(14)
        self.strength.setFixedWidth(140)
        self.strength.valueChanged.connect(lambda _v: self._render())
        row.addWidget(self.strength)
        row.addStretch(1)
        undo = QPushButton("↶ Шаг назад")
        undo.setObjectName("chip")
        undo.clicked.connect(self._undo)
        row.addWidget(undo)
        self.body.addLayout(row)

        self.canvas = RedactCanvas(self)
        self.canvas.set_image(self.base)
        self.body.addWidget(CanvasFrame(self.canvas), 1)
        self.ok = self.standard_footer("Сохранить", self._save, extra_left=[("Очистить", self._clear)])
        self.ok.setEnabled(False)

    def add_region(self, r: QRectF) -> None:
        self.regions.append(r)
        self._render()

    def _undo(self) -> None:
        if self.regions:
            self.regions.pop()
            self._render()

    def _clear(self) -> None:
        self.regions.clear()
        self._render()

    def _boxes(self, k: float) -> list[tuple[int, int, int, int]]:
        return [(round(r.left() * k), round(r.top() * k), round(r.right() * k), round(r.bottom() * k))
                for r in self.regions]

    def _render(self) -> None:
        out = imgs.redact(self.base, self._boxes(1.0), self.style_sel.value(), self.strength.value())
        self.canvas.set_image(pil_to_qimage(out))
        self.ok.setEnabled(bool(self.regions))

    def _save(self) -> None:
        def work():
            k = self.scale_to_full
            out = imgs.redact(self.full, self._boxes(k), self.style_sel.value(), round(self.strength.value() * k))
            dest = self.save_image(out, self.src, "скрыто")
            return single_job("Скрыто", self.src, dest)

        self.run_safely(work)
