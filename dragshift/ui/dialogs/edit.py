"""Окно Edit: яркость, контраст, насыщенность, теплота, резкость, повороты, отражения, Ч/Б, Auto."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout, QWidget

from dragshift.core import images as imgs
from dragshift.ui.dialogs.base import (
    CanvasFrame, GlassDialog, ImageCanvas, ToolContext, pil_to_qimage, preview_copy, section,
    single_job,
)

SLIDERS = [("brightness", "Яркость"), ("contrast", "Контраст"), ("saturation", "Насыщенность"),
           ("warmth", "Теплота"), ("sharpness", "Резкость")]


class EditDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Цвет и свет", ctx, QSize(940, 640))
        self.src = paths[0]
        self.full = imgs.open_image(self.src)
        self.base, _ = preview_copy(self.full, 1000)
        self.base_q = pil_to_qimage(self.base)
        self.adj = imgs.Adjustments()
        self.subtitle.setText(f"{self.src.name} · {self.full.width} × {self.full.height}")

        row = QHBoxLayout()
        row.setSpacing(16)
        self.canvas = ImageCanvas()
        self.canvas.set_image(self.base_q)
        row.addWidget(CanvasFrame(self.canvas), 1)

        side = QVBoxLayout()
        side.setSpacing(6)
        side.addWidget(section("Настройки"))
        grid = QGridLayout()
        grid.setVerticalSpacing(4)
        self.sliders: dict[str, QSlider] = {}
        self.values: dict[str, QLabel] = {}
        for i, (key, title) in enumerate(SLIDERS):
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(-100, 100)
            s.valueChanged.connect(lambda v, k=key: self._slider(k, v))
            val = QLabel("0")
            val.setObjectName("stat")
            val.setAlignment(Qt.AlignmentFlag.AlignRight)
            grid.addWidget(QLabel(title), i * 2, 0)
            grid.addWidget(val, i * 2, 1)
            grid.addWidget(s, i * 2 + 1, 0, 1, 2)
            self.sliders[key] = s
            self.values[key] = val
        side.addLayout(grid)
        side.addStretch(1)
        self.compare = QPushButton("Зажмите — сравнить")
        self.compare.setCursor(Qt.CursorShape.PointingHandCursor)
        self.compare.pressed.connect(lambda: self.canvas.set_image(self.base_q))
        self.compare.released.connect(self._render)
        side.addWidget(self.compare)
        side_w = QWidget()
        side_w.setLayout(side)
        side_w.setFixedWidth(260)
        row.addWidget(side_w)
        self.body.addLayout(row, 1)

        quick = QHBoxLayout()
        quick.setSpacing(6)
        buttons = {}
        for key, text, slot, checkable in (
            ("auto", "✨ Авто", self._auto, False), ("left", "↺ -90°", lambda: self._turn(-1), False),
            ("right", "↻ +90°", lambda: self._turn(1), False), ("hflip", "⇆ Отразить", self._flip_h, True),
            ("vflip", "⇅ Перевернуть", self._flip_v, True), ("bw", "Ч/Б", self._bw, True),
        ):
            b = QPushButton(text)
            b.setObjectName("chip")
            b.setCheckable(checkable)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            quick.addWidget(b)
            buttons[key] = b
        self.bw_button, self.hflip_button, self.vflip_button = buttons["bw"], buttons["hflip"], buttons["vflip"]
        quick.addStretch(1)
        reset = QPushButton("Сбросить")
        reset.setObjectName("chip")
        reset.clicked.connect(self._reset)
        quick.addWidget(reset)
        self.body.addLayout(quick)

        self.standard_footer("Сохранить", self._save)
        self._debounce = QTimer(self, singleShot=True, interval=30)
        self._debounce.timeout.connect(self._render)

    def _slider(self, key: str, v: int) -> None:
        self.values[key].setText(f"{v:+d}" if v else "0")
        self.adj = replace(self.adj, **{key: v})
        self._debounce.start()

    def _set_sliders(self, adj: imgs.Adjustments) -> None:
        for key, s in self.sliders.items():
            s.blockSignals(True)
            s.setValue(getattr(adj, key))
            s.blockSignals(False)
            v = getattr(adj, key)
            self.values[key].setText(f"{v:+d}" if v else "0")

    def _auto(self) -> None:
        auto = imgs.auto_adjust(self.base)
        self.adj = replace(self.adj, **{k: getattr(auto, k) for k, _ in SLIDERS})
        self._set_sliders(self.adj)
        self._render()

    def _turn(self, t: int) -> None:
        self.adj = replace(self.adj, quarter_turns=(self.adj.quarter_turns + t) % 4)
        self._render()

    def _flip_h(self) -> None:
        self.adj = replace(self.adj, flip_h=self.hflip_button.isChecked())
        self._render()

    def _flip_v(self) -> None:
        self.adj = replace(self.adj, flip_v=self.vflip_button.isChecked())
        self._render()

    def _bw(self) -> None:
        self.adj = replace(self.adj, grayscale=self.bw_button.isChecked())
        self._render()

    def _reset(self) -> None:
        self.adj = imgs.Adjustments()
        self._set_sliders(self.adj)
        for b in (self.bw_button, self.hflip_button, self.vflip_button):
            b.setChecked(False)
        self._render()

    def _render(self) -> None:
        self.canvas.set_image(pil_to_qimage(imgs.apply_adjustments(self.base, self.adj)))

    def _save(self) -> None:
        def work():
            out = imgs.apply_adjustments(self.full, self.adj)
            dest = self.save_image(out, self.src, "изменено", icc=self.full.info.get("icc_profile"))
            return single_job("Изменено", self.src, dest)

        self.run_safely(work)
