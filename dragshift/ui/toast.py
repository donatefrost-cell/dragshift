"""Стеклянный тост в углу экрана с результатом операции и кнопками Open / Show in folder / Undo."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, QUrl, QVariantAnimation
from PySide6.QtGui import (
    QColor, QCursor, QDesktopServices, QFont, QGuiApplication, QImage, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from dragshift.core.jobs import JobResult
from dragshift.ui import theme
from dragshift.ui.glass import LiquidGlass

WIDTH, HEIGHT = 380, 132
RADIUS = 18
MARGIN = 22
LIFETIME_MS = 7000


def reveal_in_folder(path: Path) -> None:
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", str(path)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", str(path)])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


def open_path(path: Path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def _thumbnail(path: Path, side: int = 72) -> QImage | None:
    """Квадратная миниатюра картинки (HEIC/AVIF — через Pillow), иначе None."""
    from dragshift.filetypes import Kind, kind_of

    if path.is_dir() or kind_of(path) is not Kind.IMAGE:
        return None
    try:
        from PIL import ImageOps

        from dragshift.core import images as imgs
        from dragshift.ui.dialogs.base import pil_to_qimage

        img = ImageOps.fit(imgs.open_image(path).convert("RGBA"), (side, side))
        return pil_to_qimage(img)
    except Exception:
        return None


class Toast(QWidget):
    def __init__(self, glass_enabled: bool = True) -> None:
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(WIDTH, HEIGHT)
        self.glass = LiquidGlass()
        self.glass.enabled = glass_enabled
        self.job: JobResult | None = None
        self.error = False
        self.thumb: QImage | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(56, 14, 16, 14)
        lay.setSpacing(2)
        self.title = QLabel()
        self.title.setStyleSheet("font-size: 13.5px; font-weight: 600; color: white;")
        self.summary = QLabel()
        self.summary.setStyleSheet("font-size: 13px; color: rgba(255,255,255,0.85);")
        self.name = QLabel()
        self.name.setStyleSheet("font-size: 11.5px; color: rgba(255,255,255,0.5);")
        lay.addWidget(self.title)
        lay.addWidget(self.summary)
        lay.addWidget(self.name)
        lay.addStretch(1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.buttons = []
        for text, slot in (("Открыть", self._open), ("Показать в папке", self._reveal), ("Отменить", self._undo)):
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("QPushButton { padding: 4px 11px; border-radius: 8px; font-size: 12px; min-height: 0; }")
            b.clicked.connect(slot)
            row.addWidget(b)
            self.buttons.append(b)
        row.addStretch(1)
        lay.addLayout(row)

        self._timer = QTimer(self, singleShot=True, interval=LIFETIME_MS)
        self._timer.timeout.connect(self.fade_out)
        self._fade = QVariantAnimation(self, duration=160)
        self._fade.valueChanged.connect(lambda v: self.setWindowOpacity(float(v)))
        self._fade.finished.connect(self._fade_done)

    # ------------------------------------------------------------ показ

    def show_result(self, job: JobResult) -> None:
        self.job, self.error = job, False
        first = job.outputs[0] if job.outputs else None
        self.thumb = _thumbnail(first) if first else None
        self.title.setText(job.title)
        self.summary.setText(job.summary())
        extra = f" и ещё {len(job.outputs) - 1}" if len(job.outputs) > 1 else ""
        self.name.setText((first.name + extra) if first else "")
        for b in self.buttons:
            b.setVisible(bool(first))
            b.setEnabled(True)
        self._present()

    def show_info(self, title: str, message: str) -> None:
        self.show_error(title, message)
        self.error = False
        self.update()

    def show_error(self, title: str, message: str) -> None:
        self.job, self.error = None, True
        self.thumb = None
        self.title.setText(title)
        self.summary.setText(message[:90])
        self.name.setText("")
        for b in self.buttons:
            b.hide()
        self._present()

    def _present(self) -> None:
        self.hide()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)
        pos = QPoint(area.right() - WIDTH - MARGIN, area.bottom() - HEIGHT - MARGIN)
        self.move(pos)
        self.glass.capture(QRect(pos, self.size()))
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, WIDTH, HEIGHT), RADIUS, RADIUS)
        self.glass.render(path, (WIDTH, HEIGHT), screen.devicePixelRatio() if screen else 1.0,
                          cache_key="toast", bevel=14)
        self._apply_ink()
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self._fade.stop()
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()
        self._timer.start()

    def _apply_ink(self) -> None:
        """Тёмный текст на светлом стекле (как в iOS), белый — на тёмном."""
        ink = "24,20,38" if self.glass.dark_ink else "255,255,255"
        self.title.setStyleSheet(f"font-size: 13.5px; font-weight: 600; color: rgb({ink});")
        self.summary.setStyleSheet(f"font-size: 13px; color: rgba({ink},0.85);")
        self.name.setStyleSheet(f"font-size: 11.5px; color: rgba({ink},0.55);")
        for b in self.buttons:
            b.setStyleSheet("QPushButton { padding: 4px 11px; border-radius: 8px; font-size: 12px; min-height: 0;"
                            f" color: rgb({ink}); background: rgba({ink},0.10); border: 1px solid rgba({ink},0.18); }}"
                            f" QPushButton:hover {{ background: rgba({ink},0.20); }}")

    def fade_out(self) -> None:
        if not self.isVisible():
            return
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _fade_done(self) -> None:
        if self._fade.endValue() == 0.0:
            self.hide()

    def enterEvent(self, e) -> None:
        self._timer.stop()

    def leaveEvent(self, e) -> None:
        self._timer.start(2500)

    # ------------------------------------------------------------ кнопки

    def _first(self) -> Path | None:
        return self.job.outputs[0] if self.job and self.job.outputs else None

    def _open(self) -> None:
        if p := self._first():
            open_path(p)
        self.fade_out()

    def _reveal(self) -> None:
        if p := self._first():
            reveal_in_folder(p)
        self.fade_out()

    def _undo(self) -> None:
        from send2trash import send2trash

        if not self.job:
            return
        failed = 0
        if self.job.replaced:
            # Заменили оригинал — возвращаем его из резерва.
            from dragshift.core import backups

            for rep in self.job.replaced:
                try:
                    backups.restore(rep)
                except Exception:
                    failed += 1
            message = "Оригинал возвращён на место"
        else:
            for p in self.job.outputs:
                try:
                    if p.exists():
                        send2trash(str(p))
                except Exception:
                    failed += 1
            message = "Созданные файлы перемещены в Корзину"
        self.title.setText("Отменено" if not failed else "Отменено не полностью")
        self.summary.setText(message)
        self.thumb = None
        self.name.setText("")
        for b in self.buttons:
            b.hide()
        self.job = None
        self.update()
        self._timer.start(1800)

    # ------------------------------------------------------------ отрисовка

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, WIDTH - 1, HEIGHT - 1)
        if self.glass.image is not None:
            p.drawImage(QRectF(0, 0, WIDTH, HEIGHT), self.glass.image)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, RADIUS, RADIUS)

        # Миниатюра результата (для картинок) с галочкой в углу.
        if self.thumb is not None:
            box = QRectF(12, 14, 36, 36)
            clip = QPainterPath()
            clip.addRoundedRect(box, 8, 8)
            p.save()
            p.setClipPath(clip)
            p.drawImage(box, self.thumb)
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 120), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box, 8, 8)
            badge = QRectF(36, 38, 16, 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.SUCCESS))
            p.drawEllipse(badge)
            p.setPen(QColor(10, 40, 20))
            p.setFont(theme.font(10, QFont.Weight.Bold))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, "✓")
            p.end()
            return

        # Значок статуса.
        c = QRectF(16, 16, 28, 28)
        color = QColor(theme.DANGER) if self.error else QColor(theme.SUCCESS)
        if self.job is None and not self.error:
            color = QColor(theme.ACCENT)
        p.setPen(Qt.PenStyle.NoPen)
        fill = QColor(color)
        fill.setAlpha(60)
        p.setBrush(fill)
        p.drawEllipse(c)
        p.setPen(color)
        p.setFont(theme.font(15, QFont.Weight.Bold))
        p.drawText(c, Qt.AlignmentFlag.AlignCenter, "!" if self.error else ("✓" if self.job else "◆"))
        p.end()
