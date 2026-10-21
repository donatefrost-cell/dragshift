"""База для модальных окон инструментов: стеклянная панель, заголовок с перетаскиванием,
холст превью изображения и конвертеры PIL ↔ QImage."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush, QColor, QCursor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from dragshift.core import backups
from dragshift.core.jobs import JobResult
from dragshift.core.paths import output_path, unique_path
from dragshift.ui import theme
from dragshift.ui.glass import ScreenBackdrop

SHADOW = 22
RADIUS = 18


@dataclass
class ToolContext:
    """То, что нужно инструменту от приложения."""

    folder_for: Callable[[Path], Path]


# ---------------------------------------------------------------- PIL ↔ Qt

def pil_to_qimage(img: Image.Image) -> QImage:
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "A" in img.getbands() or "transparency" in img.info else "RGB")
    if img.mode == "RGB":
        data = img.tobytes("raw", "RGB")
        q = QImage(data, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888)
    else:
        data = img.tobytes("raw", "RGBA")
        q = QImage(data, img.width, img.height, img.width * 4, QImage.Format.Format_RGBA8888)
    return q.copy()


def qimage_to_pil(q: QImage) -> Image.Image:
    q = q.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = q.constBits()
    return Image.frombuffer("RGBA", (q.width(), q.height()), bytes(ptr)[: q.bytesPerLine() * q.height()],
                            "raw", "RGBA", q.bytesPerLine(), 1).copy()


def preview_copy(img: Image.Image, max_side: int = 1100) -> tuple[Image.Image, float]:
    """Уменьшенная копия для интерактивного превью и коэффициент (полный / превью)."""
    if max(img.size) <= max_side:
        return img.copy(), 1.0
    scale = max_side / max(img.size)
    small = img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.Resampling.LANCZOS)
    return small, img.width / small.width


def single_job(title: str, src: Path, dest: Path) -> JobResult:
    return JobResult(outputs=[dest], input_bytes=src.stat().st_size, title=title)


# ---------------------------------------------------------------- холст

class ImageCanvas(QWidget):
    """Рисует изображение вписанным с отступом, на шахматке для прозрачности.
    Даёт отображение координат виджет ↔ пиксели изображения для оверлеев."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.image: QImage | None = None
        self.padding = 14
        self.setMinimumSize(360, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_image(self, img: QImage | Image.Image | None) -> None:
        self.image = pil_to_qimage(img) if isinstance(img, Image.Image) else img
        self.update()

    def image_rect(self) -> QRectF:
        if self.image is None or self.image.isNull():
            return QRectF()
        area = QRectF(self.rect()).adjusted(self.padding, self.padding, -self.padding, -self.padding)
        iw, ih = self.image.width(), self.image.height()
        s = min(area.width() / iw, area.height() / ih)
        w, h = iw * s, ih * s
        return QRectF(area.center().x() - w / 2, area.center().y() - h / 2, w, h)

    def scale(self) -> float:
        r = self.image_rect()
        return r.width() / self.image.width() if self.image is not None and r.width() else 1.0

    def to_image(self, pt: QPointF) -> QPointF:
        r = self.image_rect()
        s = self.scale()
        return QPointF((pt.x() - r.x()) / s, (pt.y() - r.y()) / s)

    def to_widget(self, pt: QPointF) -> QPointF:
        r = self.image_rect()
        s = self.scale()
        return QPointF(r.x() + pt.x() * s, r.y() + pt.y() * s)

    def paint_image(self, p: QPainter, img: QImage | None = None) -> None:
        img = img or self.image
        if img is None:
            return
        r = self.image_rect()
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.save()
        p.setClipPath(path)
        if img.hasAlphaChannel():
            cell = 10
            p.fillRect(r, QColor(70, 72, 80))
            light = QColor(100, 102, 110)
            y = r.top()
            row = 0
            while y < r.bottom():
                x = r.left() + (cell if row % 2 else 0)
                while x < r.right():
                    p.fillRect(QRectF(x, y, cell, cell).intersected(r), light)
                    x += cell * 2
                y += cell
                row += 1
        p.drawImage(r, img)
        p.restore()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.paint_image(p)
        self.paint_overlay(p)
        p.end()

    def paint_overlay(self, p: QPainter) -> None:
        pass


class CanvasFrame(QWidget):
    """Тёмная подложка под холст."""

    def __init__(self, child: QWidget, parent=None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(child)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.end()


# ---------------------------------------------------------------- диалог

class GlassDialog(QDialog):
    def __init__(self, title: str, ctx: ToolContext, size: QSize = QSize(820, 600), parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.job: JobResult | None = None
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog
                            | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(size.width() + 2 * SHADOW, size.height() + 2 * SHADOW)
        self.backdrop = ScreenBackdrop()
        self._drag_from: QPoint | None = None
        self.replace_original = False  # нажали «Заменить оригинал»
        self._pending: list[tuple[Path, Path, Path]] = []  # (оригинал, временный файл, итоговый путь)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(SHADOW + 18, SHADOW + 12, SHADOW + 18, SHADOW + 18)
        outer.setSpacing(12)

        head = QHBoxLayout()
        self.title_label = QLabel(title)
        self.title_label.setObjectName("title")
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("dim")
        close = QPushButton("✕")
        close.setObjectName("close")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.reject)
        head.addWidget(self.title_label)
        head.addSpacing(8)
        head.addWidget(self.subtitle, 1)
        head.addWidget(close)
        outer.addLayout(head)

        self.body = QVBoxLayout()
        self.body.setSpacing(12)
        outer.addLayout(self.body, 1)

        self.footer = QHBoxLayout()
        self.footer.setSpacing(8)
        outer.addLayout(self.footer)

    # ------------------------------------------------------------ показ

    def present(self) -> int:
        """Снимает фон, центрирует окно на экране курсора и открывает модально."""
        at = QCursor.pos()
        self.backdrop.capture(at)
        screen = QGuiApplication.screenAt(at) or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(geo.center() - self.rect().center())
        self.activateWindow()
        return self.exec()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.raise_()
        self.activateWindow()

    # ------------------------------------------------------------ кнопки

    def add_button(self, text: str, slot, kind: str = "", stretch_before: bool = False) -> QPushButton:
        if stretch_before:
            self.footer.addStretch(1)
        b = QPushButton(text)
        if kind:
            b.setObjectName(kind)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(slot)
        self.footer.addWidget(b)
        return b

    def standard_footer(self, ok_text: str, on_ok, extra_left: list[tuple[str, Callable]] | None = None,
                        replace: bool = True) -> QPushButton:
        """Подвал окна. replace=True — две кнопки: «Сохранить копию» и «Заменить оригинал»."""
        for text, slot in extra_left or []:
            self.add_button(text, slot)
        self.footer.addStretch(1)
        self.add_button("Отмена", self.reject)
        if replace:
            self.replace_button = self.add_button("Заменить оригинал", lambda: self._save_as(True, on_ok))
            self.replace_button.setToolTip("Результат встанет на место исходного файла.\n"
                                           "Старая версия сохранится в резерве — «Отменить» в уведомлении вернёт её.")
            ok_text = "Сохранить копию"
        ok = self.add_button(ok_text, lambda: self._save_as(False, on_ok), "primary")
        ok.setDefault(True)
        ok.setToolTip("Оригинал не меняется, рядом появится новый файл")
        return ok

    def _save_as(self, replace: bool, on_ok) -> None:
        self.replace_original = replace
        on_ok()

    # ------------------------------------------------------------ куда сохранять

    def dest(self, src: Path, fmt: str, suffix: str) -> Path:
        """Путь для записи результата.

        Копия: '<name> <suffix>.<fmt>' рядом с оригиналом (или в папке из настроек).
        Замена: временный файл рядом с оригиналом; на место оригинала он встанет
        только после успешной записи (см. run_safely), а оригинал уйдёт в резерв.
        """
        if not self.replace_original:
            return output_path(src, self.ctx.folder_for(src), fmt, suffix)
        from dragshift.filetypes import normalized_ext

        final = src if normalized_ext(src) == fmt else unique_path(src.with_suffix(f".{fmt}"))
        tmp = src.with_name(f".{src.stem}.dragshift-tmp.{fmt}")
        self._pending.append((src, tmp, final))
        return tmp

    def save_image(self, img: Image.Image, src: Path, suffix: str, icc: bytes | None = None,
                   fmt: str | None = None) -> Path:
        """Сохраняет картинку в формате оригинала (или fmt) через dest()."""
        from dragshift.core import images as imgs
        from dragshift.filetypes import normalized_ext

        fmt = fmt or normalized_ext(src)
        if fmt not in imgs.PIL_FORMATS:
            fmt = "png"
        dest = self.dest(src, fmt, suffix)
        imgs.save_image(img, dest, fmt, quality=92 if fmt in imgs.LOSSY else None, icc=icc)
        return dest

    def finish(self, job: JobResult) -> None:
        self.job = job
        self.accept()

    def run_safely(self, fn: Callable[[], JobResult]) -> None:
        """Выполняет сохранение с курсором ожидания; ошибку показывает, окно не закрывает."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._pending.clear()
        try:
            job = fn()
            if self._pending:
                self._commit_replacements(job)
        except Exception as exc:
            for _src, tmp, _final in self._pending:
                tmp.unlink(missing_ok=True)
            self._pending.clear()
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "DragShift", f"Не удалось сохранить:\n{exc}")
            return
        QApplication.restoreOverrideCursor()
        self.finish(job)

    def _commit_replacements(self, job: JobResult) -> None:
        moved = {}
        for src, tmp, final in self._pending:
            rep = backups.commit_replacement(src, tmp, final)
            job.replaced.append(rep)
            moved[tmp] = final
        job.outputs = [moved.get(p, p) for p in job.outputs]
        job.title = f"{job.title} · оригинал заменён"
        self._pending.clear()

    # ------------------------------------------------------------ перетаскивание за шапку

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() < SHADOW + 48:
            self._drag_from = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:
        if self._drag_from is not None:
            self.move(e.globalPosition().toPoint() - self._drag_from)
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        self._drag_from = None

    def moveEvent(self, e) -> None:
        super().moveEvent(e)
        self.update()

    # ------------------------------------------------------------ отрисовка панели

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)

        # Мягкая тень слоями.
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(SHADOW, 0, -2):
            alpha = int(46 * (1 - i / SHADOW) ** 2)
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawRoundedRect(panel.adjusted(-i, -i + 6, i, i + 6), RADIUS + i, RADIUS + i)

        path = QPainterPath()
        path.addRoundedRect(panel, RADIUS, RADIUS)
        p.save()
        p.setClipPath(path)
        has_bg = self.backdrop.draw(p, panel, self.mapToGlobal(QPoint(0, 0)))
        # Затемнение подбираем под яркость экрана: на белом фоне плотнее.
        if theme.glass_style == "liquid":
            tint = 0.82 if not has_bg else min(0.82, max(0.50, 0.50 + (self.backdrop.mean_lum - 0.3) * 0.6))
        else:
            tint = 0.84 if not has_bg else min(0.92, max(0.66, 0.66 + (self.backdrop.mean_lum - 0.3) * 0.5))
        bg = QColor(theme.PANEL)
        bg.setAlpha(int(255 * tint))
        p.fillRect(panel, bg)
        gloss = QLinearGradient(panel.topLeft(), panel.bottomLeft())
        gloss.setColorAt(0.0, QColor(255, 255, 255, 22))
        gloss.setColorAt(0.25, QColor(255, 255, 255, 6))
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(panel, gloss)
        p.restore()

        rim = QLinearGradient(panel.topLeft(), panel.bottomRight())
        rim.setColorAt(0.0, QColor(255, 255, 255, 110))
        rim.setColorAt(0.5, QColor(255, 255, 255, 25))
        rim.setColorAt(1.0, QColor(255, 255, 255, 55))
        p.setPen(QPen(QBrush(rim), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(panel.adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
        p.end()


# ---------------------------------------------------------------- мелкие виджеты

class Segmented(QWidget):
    """Группа взаимоисключающих кнопок-чипов."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str | None = None, parent=None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = QPushButton(text)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
        lay.addStretch(1)
        self.set_value(current or options[0][0])

    def set_value(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def value(self) -> str:
        for k, b in self.buttons.items():
            if b.isChecked():
                return k
        return next(iter(self.buttons))


def section(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setObjectName("section")
    return lbl
