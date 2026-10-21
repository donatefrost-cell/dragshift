"""Окно Add BG: подложка (градиент, цвет или размытая копия), отступы, скругление, тень, формат кадра."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from dragshift.core import images as imgs
from dragshift.ui.dialogs.base import (
    CanvasFrame, GlassDialog, ImageCanvas, Segmented, ToolContext, pil_to_qimage, preview_copy,
    section, single_job,
)

PRESETS = [
    ((99, 102, 241), (236, 72, 153)),
    ((14, 165, 233), (34, 197, 94)),
    ((251, 146, 60), (244, 63, 94)),
    ((30, 41, 59), (71, 85, 105)),
    ((250, 250, 250), (226, 232, 240)),
    ((17, 17, 17), (17, 17, 17)),
]


class AddBgDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Фон", ctx, QSize(940, 620))
        self.src = paths[0]
        self.full = imgs.open_image(self.src)
        self.base, _ = preview_copy(self.full, 700)
        self.bd = imgs.Backdrop()
        self.subtitle.setText(f"{self.src.name} · {self.full.width} × {self.full.height}")

        row = QHBoxLayout()
        row.setSpacing(16)
        self.canvas = ImageCanvas()
        row.addWidget(CanvasFrame(self.canvas), 1)

        side = QVBoxLayout()
        side.setSpacing(8)
        side.addWidget(section("Вид"))
        self.style_sel = Segmented([("gradient", "Градиент"), ("color", "Цвет"), ("blur", "Размытие")])
        self.style_sel.changed.connect(lambda v: self._set(style=v))
        side.addWidget(self.style_sel)

        sw = QHBoxLayout()
        sw.setSpacing(6)
        self.swatches = []
        for c1, c2 in PRESETS:
            b = QPushButton()
            b.setFixedSize(30, 30)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { border-radius: 9px; padding: 0; min-height: 0; border: 2px solid rgba(255,255,255,0.2);"
                f" background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgb{c1}, stop:1 rgb{c2}); }}"
                "QPushButton:checked { border: 2px solid white; }")
            b.clicked.connect(lambda _=False, a=c1, z=c2, btn=b: self._preset(a, z, btn))
            sw.addWidget(b)
            self.swatches.append(b)
        self.swatches[0].setChecked(True)
        sw.addStretch(1)
        side.addLayout(sw)

        side.addSpacing(4)
        side.addWidget(section("Расположение"))
        grid = QGridLayout()
        self.padding = self._slider(0, 40, self.bd.padding, lambda v: self._set(padding=v))
        self.radius = self._slider(0, 20, self.bd.radius, lambda v: self._set(radius=v))
        grid.addWidget(QLabel("Отступ"), 0, 0)
        grid.addWidget(self.padding, 0, 1)
        grid.addWidget(QLabel("Скругление"), 1, 0)
        grid.addWidget(self.radius, 1, 1)
        side.addLayout(grid)
        self.shadow = QCheckBox("Тень")
        self.shadow.setChecked(True)
        self.shadow.toggled.connect(lambda v: self._set(shadow=v))
        side.addWidget(self.shadow)

        side.addSpacing(4)
        side.addWidget(section("Формат"))
        self.aspect = Segmented([("auto", "Авто"), ("1:1", "1:1"), ("4:5", "4:5"), ("16:9", "16:9"), ("9:16", "9:16")])
        self.aspect.changed.connect(lambda v: self._set(aspect=v))
        side.addWidget(self.aspect)
        side.addStretch(1)
        side_w = QWidget()
        side_w.setLayout(side)
        side_w.setFixedWidth(300)
        row.addWidget(side_w)
        self.body.addLayout(row, 1)

        self.standard_footer("Сохранить", self._save)
        self._debounce = QTimer(self, singleShot=True, interval=40)
        self._debounce.timeout.connect(self._render)
        self._render()

    @staticmethod
    def _slider(lo: int, hi: int, value: int, slot) -> QSlider:
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(lo, hi)
        s.setValue(value)
        s.valueChanged.connect(slot)
        return s

    def _preset(self, c1, c2, btn) -> None:
        for b in self.swatches:
            b.setChecked(b is btn)
        self._set(color1=c1, color2=c2)

    def _set(self, **kw) -> None:
        self.bd = replace(self.bd, **kw)
        self._debounce.start()

    def _render(self) -> None:
        self.canvas.set_image(pil_to_qimage(imgs.add_background(self.base, self.bd)))

    def _save(self) -> None:
        def work():
            out = imgs.add_background(self.full, self.bd)
            # Подложка непрозрачна — JPEG-исходник остаётся JPEG, остальное в PNG.
            fmt = "jpg" if self.src.suffix.lower() in (".jpg", ".jpeg") else "png"
            dest = self.save_image(out, self.src, "с фоном", fmt=fmt)
            return single_job("Фон добавлен", self.src, dest)

        self.run_safely(work)
