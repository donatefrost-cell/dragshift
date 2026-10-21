"""Окно Resize: проценты или точные размеры с замком пропорций; несколько файлов — вписывание."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QSlider, QSpinBox, QWidget

from dragshift.core import images as imgs
from dragshift.core.jobs import JobResult
from dragshift.ui.dialogs.base import GlassDialog, Segmented, ToolContext, section


class ResizeDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Размер", ctx, QSize(520, 400))
        self.paths = paths
        with Image.open(paths[0]) as im:
            self.orig = ImageOps.exif_transpose(im).size
        many = f" · файлов: {len(paths)}" if len(paths) > 1 else ""
        self.subtitle.setText(f"{paths[0].name} · {self.orig[0]} × {self.orig[1]}{many}")

        self.body.addWidget(section("Как менять"))
        self.mode = Segmented([("percent", "В процентах"), ("pixels", "В пикселях")])
        self.mode.changed.connect(self._mode)
        self.body.addWidget(self.mode)

        self.percent_box = QWidget()
        pr = QHBoxLayout(self.percent_box)
        pr.setContentsMargins(0, 0, 0, 0)
        self.percent = QSlider(Qt.Orientation.Horizontal)
        self.percent.setRange(5, 200)
        self.percent.setValue(50)
        self.percent_label = QLabel("50%")
        self.percent_label.setObjectName("stat")
        self.percent_label.setMinimumWidth(48)
        pr.addWidget(self.percent, 1)
        pr.addWidget(self.percent_label)
        self.body.addWidget(self.percent_box)
        presets = Segmented([("25", "25%"), ("50", "50%"), ("75", "75%"), ("150", "150%"), ("200", "200%")], "50")
        presets.changed.connect(lambda v: self.percent.setValue(int(v)))
        self.presets = presets
        self.body.addWidget(presets)

        self.pixel_box = QWidget()
        px = QHBoxLayout(self.pixel_box)
        px.setContentsMargins(0, 0, 0, 0)
        self.w = QSpinBox()
        self.h = QSpinBox()
        for s, v in ((self.w, self.orig[0]), (self.h, self.orig[1])):
            s.setRange(1, 30000)
            s.setValue(v)
            s.setSuffix(" px")
        self.lock = QCheckBox("Сохранять пропорции")
        self.lock.setChecked(True)
        px.addWidget(QLabel("Ширина"))
        px.addWidget(self.w, 1)
        px.addWidget(QLabel("Высота"))
        px.addWidget(self.h, 1)
        px.addWidget(self.lock)
        self.pixel_box.hide()
        self.body.addWidget(self.pixel_box)

        self.result_label = QLabel("")
        self.result_label.setObjectName("stat")
        self.body.addWidget(self.result_label)
        self.body.addStretch(1)

        self._syncing = False
        self.percent.valueChanged.connect(self._update)
        self.w.valueChanged.connect(lambda v: self._linked("w", v))
        self.h.valueChanged.connect(lambda v: self._linked("h", v))
        self.standard_footer("Изменить", self._save)
        self._update()

    def _mode(self, mode: str) -> None:
        self.percent_box.setVisible(mode == "percent")
        self.presets.setVisible(mode == "percent")
        self.pixel_box.setVisible(mode == "pixels")
        self._update()

    def _linked(self, which: str, v: int) -> None:
        if self._syncing or not self.lock.isChecked():
            self._update()
            return
        self._syncing = True
        ow, oh = self.orig
        if which == "w":
            self.h.setValue(max(1, round(v * oh / ow)))
        else:
            self.w.setValue(max(1, round(v * ow / oh)))
        self._syncing = False
        self._update()

    def target_for(self, size: tuple[int, int]) -> tuple[int, int]:
        w, h = size
        if self.mode.value() == "percent":
            k = self.percent.value() / 100
            return max(1, round(w * k)), max(1, round(h * k))
        tw, th = self.w.value(), self.h.value()
        if len(self.paths) == 1:
            return tw, th
        # Для пачки — вписываем каждый файл в рамку tw × th без искажения.
        k = min(tw / w, th / h)
        return max(1, round(w * k)), max(1, round(h * k))

    def _update(self) -> None:
        self.percent_label.setText(f"{self.percent.value()}%")
        w, h = self.target_for(self.orig)
        self.result_label.setText(f"{self.orig[0]} × {self.orig[1]}  →  {w} × {h}")

    def _save(self) -> None:
        def work():
            job = JobResult(title="Размер изменён")
            for src in self.paths:
                img = imgs.open_image(src)
                out = imgs.resize(img, *self.target_for(img.size))
                job.outputs.append(self.save_image(out, src, "новый размер", icc=img.info.get("icc_profile")))
                job.input_bytes += src.stat().st_size
            return job

        self.run_safely(work)
