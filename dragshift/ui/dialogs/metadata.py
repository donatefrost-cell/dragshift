"""Окно Metadata: основные поля EXIF, переключатель «все поля», полная очистка метаданных."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QCheckBox, QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from dragshift.core import images as imgs
from dragshift.core.jobs import JobResult
from dragshift.filetypes import normalized_ext, plural
from dragshift.ui.dialogs.base import GlassDialog, ToolContext, section


def _grid(rows: dict[str, str]) -> QWidget:
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(0, 0, 0, 0)
    g.setHorizontalSpacing(18)
    g.setVerticalSpacing(7)
    for i, (k, v) in enumerate(rows.items()):
        key = QLabel(k)
        key.setObjectName("dim")
        val = QLabel(v)
        val.setWordWrap(True)
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        g.addWidget(key, i, 0, Qt.AlignmentFlag.AlignTop)
        g.addWidget(val, i, 1)
    g.setColumnStretch(1, 1)
    return w


class MetadataDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Сведения о фото", ctx, QSize(560, 560))
        self.paths = paths
        self.src = paths[0]
        basic, self.all_fields = imgs.read_metadata(self.src)
        many = f" · {len(paths)} {plural(len(paths), 'файл', 'файла', 'файлов')}" if len(paths) > 1 else ""
        self.subtitle.setText(self.src.name + many)

        self.body.addWidget(section("Главное"))
        self.body.addWidget(_grid(basic))
        if "Место (GPS)" in basic:
            warn = QLabel("⚠  В фото записано место съёмки (GPS)")
            warn.setObjectName("warn")
            self.body.addWidget(warn)

        self.show_all = QCheckBox("Показать все поля")
        self.show_all.toggled.connect(self._toggle)
        self.body.addWidget(self.show_all)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.addWidget(_grid(self.all_fields) if self.all_fields else QLabel("Сведений нет"))
        lay.addStretch(1)
        self.scroll.setWidget(inner)
        self.scroll.hide()
        self.body.addWidget(self.scroll, 1)
        self.body.addStretch(0)

        self.add_button("Закрыть", self.reject)
        self.footer.addStretch(1)
        many = f" ({len(paths)} {plural(len(paths), 'файл', 'файла', 'файлов')})" if len(paths) > 1 else ""
        clean = self.add_button("Очистить оригинал" + many, lambda: self._save_as(True, self._strip))
        clean.setToolTip("Сведения удаляются прямо в исходном файле.\nСтарая версия сохранится в резерве.")
        copy = self.add_button("Сохранить чистую копию", lambda: self._save_as(False, self._strip), "danger")
        copy.setDefault(True)

    def _toggle(self, on: bool) -> None:
        self.scroll.setVisible(on)

    def _strip(self) -> None:
        def work():
            job = JobResult(title="Сведения удалены")
            for src in self.paths:
                fmt = normalized_ext(src)
                if fmt not in imgs.PIL_FORMATS:
                    fmt = "png"
                dest = self.dest(src, fmt, "без метаданных")
                imgs.strip_metadata(src, dest, fmt)
                job.input_bytes += src.stat().st_size
                job.outputs.append(dest)
            return job

        self.run_safely(work)
