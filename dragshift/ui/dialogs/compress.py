"""Окно Compress: качество или целевой размер, даунскейл, превью «до/после» с оценкой веса."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QSlider, QSpinBox, QVBoxLayout, QWidget

from dragshift.core import images as imgs
from dragshift.core.jobs import JobResult
from dragshift.filetypes import human_size, normalized_ext, plural
from dragshift.ui import theme
from dragshift.ui.dialogs.base import (
    CanvasFrame, GlassDialog, ImageCanvas, Segmented, ToolContext, pil_to_qimage, preview_copy, section,
)
from dragshift.ui.worker import run_async

MAX_SIDES = [("Исходный размер", None), ("До 3840 px", 3840), ("До 2560 px", 2560), ("До 1920 px", 1920),
             ("До 1280 px", 1280), ("До 800 px", 800)]


class CompareCanvas(ImageCanvas):
    """Слева оригинал, справа результат; разделитель тянется мышью."""

    def __init__(self) -> None:
        super().__init__()
        self.after = None
        self.split = 0.5
        self.setCursor(Qt.CursorShape.SizeHorCursor)

    def mousePressEvent(self, e) -> None:
        self._move(e.position())

    def mouseMoveEvent(self, e) -> None:
        if e.buttons() & Qt.MouseButton.LeftButton:
            self._move(e.position())

    def _move(self, pos: QPointF) -> None:
        r = self.image_rect()
        if r.width() > 0:
            self.split = min(1.0, max(0.0, (pos.x() - r.x()) / r.width()))
            self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = self.image_rect()
        self.paint_image(p)
        if self.after is not None and r.width() > 0:
            x = r.x() + r.width() * self.split
            p.save()
            p.setClipRect(QRectF(x, r.y(), r.right() - x, r.height()))
            self.paint_image(p, self.after)
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 230), 2))
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setBrush(QColor(255, 255, 255))
            p.drawEllipse(QPointF(x, r.center().y()), 9, 9)
            p.setPen(QColor(30, 30, 40))
            p.setFont(theme.font(10, QFont.Weight.Bold))
            p.drawText(QRectF(x - 9, r.center().y() - 9, 18, 18), Qt.AlignmentFlag.AlignCenter, "⇆")
            self._tag(p, QPointF(r.left() + 10, r.top() + 10), "ДО", left=True)
            self._tag(p, QPointF(r.right() - 10, r.top() + 10), "ПОСЛЕ", left=False)
        p.end()

    @staticmethod
    def _tag(p: QPainter, at: QPointF, text: str, left: bool) -> None:
        p.setFont(theme.font(10, QFont.Weight.Bold, spacing=1))
        w = p.fontMetrics().horizontalAdvance(text) + 16
        rect = QRectF(at.x() if left else at.x() - w, at.y(), w, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(rect, 6, 6)
        p.setPen(QColor(255, 255, 255))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


class CompressDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Сжатие", ctx, QSize(900, 620))
        self.paths = paths
        self.src = paths[0]
        self.image = imgs.open_image(self.src)
        self.src_bytes = self.src.stat().st_size
        self.fmt = imgs.compress_format_for(normalized_ext(self.src))
        self.estimate: imgs.CompressResult | None = None
        self._generation = 0
        many = f" · {len(paths)} {plural(len(paths), 'файл', 'файла', 'файлов')}" if len(paths) > 1 else ""
        self.subtitle.setText(f"{self.src.name} · {self.image.width} × {self.image.height}{many}")

        row = QHBoxLayout()
        row.setSpacing(16)
        self.preview, _ = preview_copy(self.image)
        self.canvas = CompareCanvas()
        self.canvas.set_image(self.preview)
        row.addWidget(CanvasFrame(self.canvas), 1)

        side = QVBoxLayout()
        side.setSpacing(10)
        side.addWidget(section("Режим"))
        self.mode = Segmented([("quality", "Качество"), ("target", "Нужный вес")])
        self.mode.changed.connect(self._mode_changed)
        side.addWidget(self.mode)

        self.quality_box = QWidget()
        q = QGridLayout(self.quality_box)
        q.setContentsMargins(0, 4, 0, 0)
        self.quality = QSlider(Qt.Orientation.Horizontal)
        self.quality.setRange(1, 100)
        self.quality.setValue(75)
        self.quality_label = QLabel("75%")
        self.quality_label.setObjectName("stat")
        self.quality_label.setMinimumWidth(42)
        q.addWidget(QLabel("Качество"), 0, 0)
        q.addWidget(self.quality_label, 0, 1, Qt.AlignmentFlag.AlignRight)
        q.addWidget(self.quality, 1, 0, 1, 2)
        side.addWidget(self.quality_box)

        self.target_box = QWidget()
        t = QHBoxLayout(self.target_box)
        t.setContentsMargins(0, 4, 0, 0)
        self.target = QSpinBox()
        self.target.setRange(5, 100_000)
        self.target.setSuffix(" КБ")
        self.target.setValue(max(5, int(self.src_bytes / 1024 * 0.5)))
        t.addWidget(QLabel("Не больше"))
        t.addWidget(self.target, 1)
        self.target_box.hide()
        side.addWidget(self.target_box)

        side.addSpacing(6)
        side.addWidget(section("Разрешение"))
        self.max_side = QComboBox()
        for text, value in MAX_SIDES:
            if value is None or value < max(self.image.size):
                self.max_side.addItem(text, value)
        side.addWidget(self.max_side)

        side.addSpacing(6)
        side.addWidget(section("Результат"))
        self.stats = QLabel("Считаю…")
        self.stats.setObjectName("stat")
        self.stats.setWordWrap(True)
        self.delta = QLabel("")
        self.delta.setObjectName("good")
        self.details = QLabel("")
        self.details.setObjectName("dim")
        self.details.setWordWrap(True)
        side.addWidget(self.stats)
        side.addWidget(self.delta)
        side.addWidget(self.details)
        side.addStretch(1)
        side_w = QWidget()
        side_w.setLayout(side)
        side_w.setFixedWidth(250)
        row.addWidget(side_w)
        self.body.addLayout(row, 1)

        self.ok = self.standard_footer("Сжать", self._save)

        self._debounce = QTimer(self, singleShot=True, interval=220)
        self._debounce.timeout.connect(self._estimate)
        self.quality.valueChanged.connect(lambda v: (self.quality_label.setText(f"{v}%"), self._debounce.start()))
        self.target.valueChanged.connect(lambda _v: self._debounce.start())
        self.max_side.currentIndexChanged.connect(lambda _i: self._debounce.start())
        self._estimate()

    def _mode_changed(self, mode: str) -> None:
        self.quality_box.setVisible(mode == "quality")
        self.target_box.setVisible(mode == "target")
        self._estimate()

    def _params(self):
        return self.mode.value(), self.quality.value(), self.target.value() * 1024, self.max_side.currentData()

    def _estimate(self) -> None:
        self._generation += 1
        gen = self._generation
        mode, quality, target, max_side = self._params()
        image, fmt = self.image, self.fmt
        self.stats.setText(f"{human_size(self.src_bytes)} → …")
        self.ok.setEnabled(False)

        def work():
            if mode == "target":
                return imgs.compress_to_size(image, fmt, target, max_side)
            return imgs.compress(image, fmt, quality, max_side)

        run_async(work, lambda res: self._estimated(gen, res), lambda msg: self.stats.setText(msg))

    def _estimated(self, gen: int, res: imgs.CompressResult) -> None:
        if gen != self._generation:
            return  # пользователь уже сдвинул ползунок
        self.estimate = res
        new = len(res.data)
        pct = round((1 - new / self.src_bytes) * 100) if self.src_bytes else 0
        self.stats.setText(f"{human_size(self.src_bytes)} → ~{human_size(new)}")
        if pct >= 0:
            self.delta.setObjectName("good")
            self.delta.setText(f"на {pct}% меньше")
        else:
            self.delta.setObjectName("warn")
            self.delta.setText(f"на {-pct}% больше — уменьшите качество")
        self.delta.style().unpolish(self.delta)
        self.delta.style().polish(self.delta)
        q = f"качество {res.quality}" if self.fmt in imgs.LOSSY else "без потерь"
        self.details.setText(f"{res.size[0]} × {res.size[1]} · {self.fmt.upper()} · {q}")
        with Image.open(io.BytesIO(res.data)) as im:
            im.load()
            after = im.convert("RGBA").resize(self.preview.size, Image.Resampling.LANCZOS)
        self.canvas.after = pil_to_qimage(after)
        self.canvas.update()
        self.ok.setEnabled(True)

    def _save(self) -> None:
        mode, quality, target, max_side = self._params()
        first_data = self.estimate.data if self.estimate else None

        def work() -> JobResult:
            job = JobResult(title="Сжато")
            for i, src in enumerate(self.paths):
                job.input_bytes += src.stat().st_size
                fmt = imgs.compress_format_for(normalized_ext(src))
                if i == 0 and first_data is not None:
                    data = first_data
                else:
                    img = imgs.open_image(src)
                    res = (imgs.compress_to_size(img, fmt, target, max_side) if mode == "target"
                           else imgs.compress(img, fmt, quality, max_side))
                    data = res.data
                dest = self.dest(src, fmt, "сжато")
                dest.write_bytes(data)
                job.outputs.append(dest)
            return job

        self.run_safely(work)
