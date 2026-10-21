"""Окна инструментов PDF: Compress, Split, Rotate, Merge, Protect, Metadata."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QTransform
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QAbstractItemView, QPushButton, QVBoxLayout,
)

from dragshift.core import documents as docs
from dragshift.core.jobs import JobResult
from dragshift.core.paths import output_path, unique_dir
from dragshift.filetypes import Kind, human_size, kind_of, plural
from dragshift.ui import theme
from dragshift.ui.dialogs.base import CanvasFrame, GlassDialog, ImageCanvas, Segmented, ToolContext, section


def _page_count(path: Path) -> int:
    with pymupdf.open(str(path)) as d:
        return d.page_count


def _thumbnail(path: Path, page: int = 0, dpi: int = 60) -> QImage:
    with pymupdf.open(str(path)) as d:
        pix = d[page].get_pixmap(dpi=dpi, alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
        return img.copy()


class PdfCompressDialog(GlassDialog):
    PRESETS = {"light": (80, 200), "balanced": (60, 150), "strong": (40, 96)}

    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Сжатие PDF", ctx, QSize(500, 330))
        self.paths = [p for p in paths if kind_of(p) is Kind.PDF]
        total = sum(p.stat().st_size for p in self.paths)
        self.subtitle.setText(f"{self.paths[0].name} · {human_size(total)}"
                              + (f" · файлов: {len(self.paths)}" if len(self.paths) > 1 else ""))
        self.body.addWidget(section("Степень"))
        self.level = Segmented([("light", "Слабо"), ("balanced", "Средне"), ("strong", "Сильно")], "balanced")
        self.level.changed.connect(self._describe)
        self.body.addWidget(self.level)
        self.info = QLabel()
        self.info.setObjectName("dim")
        self.info.setWordWrap(True)
        self.body.addWidget(self.info)
        self.body.addStretch(1)
        self.standard_footer("Сжать", self._save)
        self._describe(self.level.value())

    def _describe(self, level: str) -> None:
        q, dpi = self.PRESETS[level]
        self.info.setText(f"Картинки внутри пережимаются (качество {q}, до {dpi} DPI). "
                          "Текст и чертежи остаются чёткими, лишнее удаляется.")

    def _save(self) -> None:
        q, dpi = self.PRESETS[self.level.value()]

        def work():
            job = JobResult(title="PDF сжат")
            for src in self.paths:
                dest = self.dest(src, "pdf", "сжато")
                docs.pdf_compress(src, dest, quality=q, max_dpi=dpi)
                job.input_bytes += src.stat().st_size
                job.outputs.append(dest)
            return job

        self.run_safely(work)


class PdfSplitDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Разделить PDF", ctx, QSize(500, 330))
        self.src = paths[0]
        self.pages = _page_count(self.src)
        self.subtitle.setText(f"{self.src.name} · {self.pages} {plural(self.pages, 'страница', 'страницы', 'страниц')}")
        self.body.addWidget(section("Как делить"))
        self.mode = Segmented([("each", "Каждая страница отдельно"), ("ranges", "Свои диапазоны")])
        self.mode.changed.connect(lambda m: self.ranges.setEnabled(m == "ranges"))
        self.body.addWidget(self.mode)
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText(f"например: 1-3, 4, 5-{self.pages}")
        self.ranges.setEnabled(False)
        self.body.addWidget(self.ranges)
        hint = QLabel("Каждый диапазон станет отдельным PDF в новой папке.")
        hint.setObjectName("dim")
        self.body.addWidget(hint)
        self.body.addStretch(1)
        self.standard_footer("Разделить", self._save, replace=False)

    def _save(self) -> None:
        spec = self.ranges.text() if self.mode.value() == "ranges" else ""

        def work():
            out_dir = unique_dir(self.ctx.folder_for(self.src) / f"{self.src.stem} (по частям)")
            docs.pdf_split(self.src, out_dir, spec)
            return JobResult(outputs=[out_dir], input_bytes=self.src.stat().st_size, title="PDF разделён")

        self.run_safely(work)


class PdfRotateDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Повернуть PDF", ctx, QSize(560, 560))
        self.src = paths[0]
        self.degrees = 90
        self.thumb = _thumbnail(self.src)
        self.subtitle.setText(f"{self.src.name} · страниц: {_page_count(self.src)}")

        self.canvas = ImageCanvas()
        self.body.addWidget(CanvasFrame(self.canvas), 1)
        self.angle = Segmented([("270", "↺ Влево"), ("90", "↻ Вправо"), ("180", "180°")], "90")
        self.angle.changed.connect(self._angle)
        self.body.addWidget(self.angle)
        form = QFormLayout()
        self.pages = QLineEdit()
        self.pages.setPlaceholderText("Все страницы (или например: 1, 3-5)")
        form.addRow("Страницы", self.pages)
        self.body.addLayout(form)
        self.standard_footer("Повернуть", self._save)
        self._angle("90")

    def _angle(self, v: str) -> None:
        self.degrees = int(v)
        self.canvas.set_image(self.thumb.transformed(QTransform().rotate(self.degrees)))

    def _save(self) -> None:
        def work():
            dest = self.dest(self.src, "pdf", "повёрнуто")
            docs.pdf_rotate(self.src, dest, self.degrees, self.pages.text())
            return JobResult(outputs=[dest], input_bytes=self.src.stat().st_size, title="PDF повёрнут")

        self.run_safely(work)


class PdfMergeDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Собрать PDF", ctx, QSize(560, 480))
        self.subtitle.setText("Порядок меняется перетаскиванием")
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setStyleSheet(
            "QListWidget { background: rgba(0,0,0,0.25); border: 1px solid rgba(255,255,255,0.1);"
            " border-radius: 10px; padding: 6px; }"
            "QListWidget::item { padding: 8px; border-radius: 6px; }"
            "QListWidget::item:selected { background: rgba(%d,%d,%d,0.35); }" % theme.current().accent)
        for p in paths:
            self._add(p)
        self.body.addWidget(self.list, 1)
        row = QHBoxLayout()
        for text, slot in (("+ Добавить файлы…", self._browse), ("Убрать", self._remove), ("↑", lambda: self._shift(-1)),
                           ("↓", lambda: self._shift(1))):
            b = QPushButton(text)
            b.setObjectName("chip")
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        self.body.addLayout(row)
        self.standard_footer("Собрать", self._save, replace=False)

    def _add(self, p: Path) -> None:
        if kind_of(p) not in (Kind.PDF, Kind.IMAGE):
            return
        extra = f"страниц: {_page_count(p)}" if kind_of(p) is Kind.PDF else "картинка"
        item = QListWidgetItem(f"{p.name}   ·   {extra}")
        item.setData(Qt.ItemDataRole.UserRole, str(p))
        self.list.addItem(item)

    def _browse(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Добавить файлы", "", "PDF и картинки (*.pdf *.jpg *.jpeg *.png *.webp *.heic *.tif *.tiff *.bmp)")
        for f in files:
            self._add(Path(f))

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))

    def _shift(self, d: int) -> None:
        row = self.list.currentRow()
        if row < 0 or not (0 <= row + d < self.list.count()):
            return
        item = self.list.takeItem(row)
        self.list.insertItem(row + d, item)
        self.list.setCurrentRow(row + d)

    def ordered(self) -> list[Path]:
        return [Path(self.list.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.list.count())]

    def _save(self) -> None:
        files = self.ordered()
        if not files:
            return

        def work():
            first = files[0]
            dest = output_path(first, self.ctx.folder_for(first), "pdf", "собрано")
            docs.pdf_merge(files, dest)
            return JobResult(outputs=[dest], input_bytes=sum(f.stat().st_size for f in files), title="PDF собран")

        self.run_safely(work)


class PdfProtectDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Пароль на PDF", ctx, QSize(480, 360))
        self.src = paths[0]
        self.subtitle.setText(self.src.name)
        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Пароль", self.pw)
        form.addRow("Ещё раз", self.pw2)
        self.body.addLayout(form)
        self.allow_print = QCheckBox("Разрешить печать")
        self.allow_print.setChecked(True)
        self.allow_copy = QCheckBox("Разрешить копировать текст")
        self.body.addWidget(self.allow_print)
        self.body.addWidget(self.allow_copy)
        self.error = QLabel("")
        self.error.setObjectName("warn")
        self.body.addWidget(self.error)
        self.body.addStretch(1)
        self.standard_footer("Защитить", self._save)

    def _save(self) -> None:
        if len(self.pw.text()) < 1:
            self.error.setText("Введите пароль")
            return
        if self.pw.text() != self.pw2.text():
            self.error.setText("Пароли не совпадают")
            return
        pw, pr, cp = self.pw.text(), self.allow_print.isChecked(), self.allow_copy.isChecked()

        def work():
            dest = self.dest(self.src, "pdf", "с паролем")
            docs.pdf_protect(self.src, dest, pw, allow_print=pr, allow_copy=cp)
            return JobResult(outputs=[dest], input_bytes=self.src.stat().st_size, title="PDF защищён паролем")

        self.run_safely(work)


class PdfMetadataDialog(GlassDialog):
    EDITABLE = ("title", "author", "subject", "keywords")
    LABELS = {"title": "Название", "author": "Автор", "subject": "Тема", "keywords": "Ключевые слова",
              "creator": "Создано в", "producer": "Программа", "creationDate": "Создан", "modDate": "Изменён"}

    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Сведения о PDF", ctx, QSize(520, 470))
        self.src = paths[0]
        meta, pages = docs.pdf_read_metadata(self.src)
        self.subtitle.setText(f"{self.src.name} · страниц: {pages} · {human_size(self.src.stat().st_size)}")
        self.body.addWidget(section("О документе"))
        form = QFormLayout()
        form.setVerticalSpacing(8)
        self.fields: dict[str, QLineEdit] = {}
        for key in self.EDITABLE:
            e = QLineEdit(meta.get(key, ""))
            form.addRow(self.LABELS[key], e)
            self.fields[key] = e
        for key in ("creator", "producer", "creationDate", "modDate"):
            if meta.get(key):
                val = QLabel(meta[key])
                val.setObjectName("dim")
                form.addRow(self.LABELS[key], val)
        box = QVBoxLayout()
        box.addLayout(form)
        self.body.addLayout(box)
        self.body.addStretch(1)
        self.add_button("Удалить все сведения", self._clear, "danger")
        self.standard_footer("Сохранить", self._save)

    def _write(self, meta: dict | None, suffix: str, title: str) -> None:
        def work():
            dest = self.dest(self.src, "pdf", suffix)
            docs.pdf_write_metadata(self.src, dest, meta)
            return JobResult(outputs=[dest], input_bytes=self.src.stat().st_size, title=title)

        self.run_safely(work)

    def _save(self) -> None:
        self._write({k: e.text() for k, e in self.fields.items()}, "изменено", "Сведения обновлены")

    def _clear(self) -> None:
        self._write(None, "без метаданных", "Сведения удалены")
