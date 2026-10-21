"""Окно Crop: рамка с ручками и плашкой размера, пропорции, поворот на 90° и выравнивание горизонта."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSlider

from dragshift.core import images as imgs
from dragshift.ui import theme
from dragshift.ui.dialogs.base import (
    CanvasFrame, GlassDialog, ImageCanvas, Segmented, ToolContext, preview_copy, section,
    single_job,
)

RATIOS = [("free", "Свободно"), ("original", "Как было"), ("1:1", "1:1"), ("4:3", "4:3"), ("3:2", "3:2"),
          ("16:9", "16:9"), ("9:16", "9:16"), ("4:5", "4:5")]
HANDLE = 9
MIN_SIDE = 12


def fit_ratio(bounds: QRectF, ratio: float) -> QRectF:
    """Максимальный прямоугольник с пропорцией ratio (w/h), вписанный по центру в bounds."""
    w, h = bounds.width(), bounds.height()
    if w / h > ratio:
        w = h * ratio
    else:
        h = w / ratio
    c = bounds.center()
    return QRectF(c.x() - w / 2, c.y() - h / 2, w, h)


def resize_rect(start: QRectF, handle: str, delta: QPointF, ratio: float | None, bounds: QRectF) -> QRectF:
    """Новая рамка при перетаскивании ручки handle ('tl','t','tr','r','br','b','bl','l','move')."""
    r = QRectF(start)
    dx, dy = delta.x(), delta.y()
    if handle == "move":
        r.translate(dx, dy)
        r.moveLeft(min(max(r.left(), bounds.left()), bounds.right() - r.width()))
        r.moveTop(min(max(r.top(), bounds.top()), bounds.bottom() - r.height()))
        return r

    left, top, right, bottom = r.left(), r.top(), r.right(), r.bottom()
    if "l" in handle:
        left = min(max(bounds.left(), left + dx), right - MIN_SIDE)
    if "r" in handle:
        right = max(min(bounds.right(), right + dx), left + MIN_SIDE)
    if "t" in handle:
        top = min(max(bounds.top(), top + dy), bottom - MIN_SIDE)
    if "b" in handle:
        bottom = max(min(bounds.bottom(), bottom + dy), top + MIN_SIDE)
    r = QRectF(QPointF(left, top), QPointF(right, bottom))
    if ratio is None:
        return r

    # Фиксированная пропорция: ведущая ось — та, которую тянут; якорь — противоположная сторона/угол.
    if handle in ("l", "r"):
        w = r.width()
        h = w / ratio
        cy = start.center().y()
        r = QRectF(r.left(), cy - h / 2, w, h)
    elif handle in ("t", "b"):
        h = r.height()
        w = h * ratio
        cx = start.center().x()
        r = QRectF(cx - w / 2, r.top(), w, h)
    else:
        w = max(r.width(), r.height() * ratio)
        h = w / ratio
        x = r.right() - w if "l" in handle else r.left()
        y = r.bottom() - h if "t" in handle else r.top()
        r = QRectF(x, y, w, h)

    # Не вылезаем за изображение: ужимаем пропорционально к якорю.
    if not bounds.contains(r):
        k = 1.0
        if r.width() > 0 and r.height() > 0:
            if r.left() < bounds.left():
                k = min(k, (r.right() - bounds.left()) / r.width())
            if r.right() > bounds.right():
                k = min(k, (bounds.right() - r.left()) / r.width())
            if r.top() < bounds.top():
                k = min(k, (r.bottom() - bounds.top()) / r.height())
            if r.bottom() > bounds.bottom():
                k = min(k, (bounds.bottom() - r.top()) / r.height())
        w, h = r.width() * k, r.height() * k
        if "l" in handle:
            x = r.right() - w
        elif "r" in handle:
            x = r.left()
        else:
            x = r.center().x() - w / 2
        if "t" in handle:
            y = r.bottom() - h
        elif "b" in handle:
            y = r.top()
        else:
            y = r.center().y() - h / 2
        r = QRectF(x, y, w, h).intersected(bounds)
    return r


class CropCanvas(ImageCanvas):
    def __init__(self) -> None:
        super().__init__()
        self.crop = QRectF()  # в пикселях превью
        self.ratio: float | None = None
        self.full_scale = 1.0  # пиксели оригинала на пиксель превью
        self._drag: tuple[str, QPointF, QRectF] | None = None
        self.setMouseTracking(True)

    def bounds(self) -> QRectF:
        return QRectF(0, 0, self.image.width(), self.image.height()) if self.image else QRectF()

    def _widget_crop(self) -> QRectF:
        tl = self.to_widget(self.crop.topLeft())
        br = self.to_widget(self.crop.bottomRight())
        return QRectF(tl, br)

    def _handles(self) -> dict[str, QPointF]:
        r = self._widget_crop()
        c = r.center()
        return {"tl": r.topLeft(), "t": QPointF(c.x(), r.top()), "tr": r.topRight(), "r": QPointF(r.right(), c.y()),
                "br": r.bottomRight(), "b": QPointF(c.x(), r.bottom()), "bl": r.bottomLeft(),
                "l": QPointF(r.left(), c.y())}

    def _hit(self, pos: QPointF) -> str | None:
        for name, pt in self._handles().items():
            if abs(pos.x() - pt.x()) <= HANDLE + 3 and abs(pos.y() - pt.y()) <= HANDLE + 3:
                return name
        return "move" if self._widget_crop().contains(pos) else None

    _CURSORS = {"tl": Qt.CursorShape.SizeFDiagCursor, "br": Qt.CursorShape.SizeFDiagCursor,
                "tr": Qt.CursorShape.SizeBDiagCursor, "bl": Qt.CursorShape.SizeBDiagCursor,
                "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
                "l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
                "move": Qt.CursorShape.SizeAllCursor}

    def mousePressEvent(self, e) -> None:
        hit = self._hit(e.position())
        if hit:
            self._drag = (hit, e.position(), QRectF(self.crop))

    def mouseMoveEvent(self, e) -> None:
        if self._drag is None:
            self.setCursor(self._CURSORS.get(self._hit(e.position()), Qt.CursorShape.ArrowCursor))
            return
        handle, start_pos, start_rect = self._drag
        s = self.scale()
        delta = (e.position() - start_pos) / s
        self.crop = resize_rect(start_rect, handle, delta, self.ratio, self.bounds())
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        self._drag = None
        self.update()

    def paint_overlay(self, p: QPainter) -> None:
        if self.image is None or self.crop.isEmpty():
            return
        img_r = self.image_rect()
        r = self._widget_crop()
        shade = QPainterPath()
        shade.addRect(img_r)
        hole = QPainterPath()
        hole.addRect(r)
        p.fillPath(shade.subtracted(hole), QColor(0, 0, 0, 140))

        # Сетка третей — только во время перетаскивания.
        if self._drag is not None:
            p.setPen(QPen(QColor(255, 255, 255, 90), 1))
            for k in (1, 2):
                x = r.left() + r.width() * k / 3
                y = r.top() + r.height() * k / 3
                p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

        p.setPen(QPen(QColor(255, 255, 255, 235), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r)
        p.setBrush(QColor(255, 255, 255))
        p.setPen(QPen(QColor(0, 0, 0, 90), 1))
        for name, pt in self._handles().items():
            size = HANDLE if len(name) == 2 else HANDLE - 2
            p.drawRoundedRect(QRectF(pt.x() - size / 2, pt.y() - size / 2, size, size), 2, 2)

        # Считаем так же, как при сохранении: округляем края, а не ширину, и не выходим за кадр.
        k = self.full_scale
        fw, fh = round(self.image.width() * k), round(self.image.height() * k)
        w = min(fw, round(self.crop.right() * k)) - max(0, round(self.crop.left() * k))
        h = min(fh, round(self.crop.bottom() * k)) - max(0, round(self.crop.top() * k))
        text = f"{w} × {h}"
        p.setFont(theme.font(12, QFont.Weight.DemiBold))
        tw = p.fontMetrics().horizontalAdvance(text) + 18
        badge = QRectF(r.center().x() - tw / 2, r.center().y() - 13, tw, 26)
        if badge.width() < r.width() - 8 and badge.height() < r.height() - 8:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(badge, 8, 8)
            p.setPen(QColor(255, 255, 255))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)


class CropDialog(GlassDialog):
    def __init__(self, paths: list[Path], ctx: ToolContext) -> None:
        super().__init__("Обрезка", ctx, QSize(900, 660))
        self.src = paths[0]
        self.full = imgs.open_image(self.src)
        self.base, self.scale_to_full = preview_copy(self.full)
        self.quarter = 0
        self.angle = 0.0
        self.subtitle.setText(f"{self.src.name} · {self.full.width} × {self.full.height}")

        self.canvas = CropCanvas()
        self.canvas.full_scale = self.scale_to_full
        self.body.addWidget(CanvasFrame(self.canvas), 1)

        self.body.addWidget(section("Пропорции"))
        self.ratio = Segmented(RATIOS, "free")
        self.ratio.changed.connect(self._ratio_changed)
        self.body.addWidget(self.ratio)

        row = QHBoxLayout()
        row.setSpacing(8)
        for text, turn in (("↺  -90°", -1), ("↻  +90°", 1)):
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, t=turn: self._rotate(t))
            row.addWidget(b)
        row.addSpacing(14)
        row.addWidget(QLabel("Выровнять"))
        self.straighten = QSlider(Qt.Orientation.Horizontal)
        self.straighten.setRange(-450, 450)
        self.straighten.valueChanged.connect(self._straighten_changed)
        row.addWidget(self.straighten, 1)
        self.angle_label = QLabel("0.0°")
        self.angle_label.setObjectName("stat")
        self.angle_label.setMinimumWidth(48)
        row.addWidget(self.angle_label)
        self.body.addLayout(row)

        self.standard_footer("Сохранить", self._apply, extra_left=[("Сбросить", self._reset)])
        self._refresh(reset_crop=True)

    def _ratio_value(self) -> float | None:
        key = self.ratio.value()
        if key == "free":
            return None
        if key == "original":
            img = self.canvas.image
            return img.width() / img.height()
        a, b = (int(x) for x in key.split(":"))
        return a / b

    def _ratio_changed(self, _key: str) -> None:
        self.canvas.ratio = self._ratio_value()
        bounds = self.canvas.bounds()
        if self.canvas.ratio is not None:
            self.canvas.crop = fit_ratio(bounds, self.canvas.ratio)
        self.canvas.update()

    def _rotate(self, turn: int) -> None:
        self.quarter = (self.quarter + turn) % 4
        self._refresh(reset_crop=True)

    def _straighten_changed(self, v: int) -> None:
        self.angle = v / 10
        self.angle_label.setText(f"{self.angle:+.1f}°" if v else "0.0°")
        self._refresh(reset_crop=False)

    def _reset(self) -> None:
        self.quarter = 0
        self.straighten.blockSignals(True)
        self.straighten.setValue(0)
        self.straighten.blockSignals(False)
        self.angle = 0.0
        self.angle_label.setText("0.0°")
        self.ratio.set_value("free")
        self._refresh(reset_crop=True)

    def _refresh(self, reset_crop: bool) -> None:
        old = self.canvas.crop
        preview = imgs.rotate_straighten(self.base, self.quarter, self.angle)
        self.canvas.set_image(preview)
        self.canvas.ratio = self._ratio_value()
        bounds = self.canvas.bounds()
        if reset_crop or old.isEmpty() or not bounds.contains(old):
            self.canvas.crop = fit_ratio(bounds, self.canvas.ratio) if self.canvas.ratio else bounds
        self.canvas.update()

    def _apply(self) -> None:
        def work():
            full = imgs.rotate_straighten(self.full, self.quarter, self.angle)
            k = full.width / self.canvas.image.width()
            c = self.canvas.crop
            box = (round(c.left() * k), round(c.top() * k), round(c.right() * k), round(c.bottom() * k))
            out = imgs.crop(full, box)
            dest = self.save_image(out, self.src, "обрезано", icc=self.full.info.get("icc_profile"))
            return single_job("Обрезано", self.src, dest)

        self.run_safely(work)
