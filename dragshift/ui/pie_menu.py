"""Радиальное меню: стеклянное кольцо секторов под курсором, принимает системный Drag-and-Drop.

Два способа вызова:
* drag-режим — пользователь тащит файлы из Проводника и жмёт триггер; файлы становятся
  известны только в dragEnterEvent, до этого меню показывает «ожидание»;
* ручной режим (из трея) — файлы известны сразу, выбор кликом, ПКМ/триггер меняет режим.
"""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve, QPoint, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from dragshift.filetypes import (
    Action, Kind, Mode, actions_for, describe_files, dominant_kind, has_tools, is_noop,
)
from dragshift.ui import theme
from dragshift.ui.glass import LiquidGlass

SIZE = 440
R_OUT = 196
R_IN = 92
R_CENTER = 80
GAP = 5.0
APPEAR_MS = 140


# ---------------------------------------------------------------- геометрия (чистые функции)

def sector_span(i: int, n: int) -> tuple[float, float]:
    """Начальный и конечный угол сектора в градусах по часовой от 12 часов; сектор 0 — сверху."""
    step = 360.0 / n
    start = i * step - step / 2
    return start, start + step


def polar(cx: float, cy: float, r: float, deg: float) -> QPointF:
    a = math.radians(deg)
    return QPointF(cx + r * math.sin(a), cy - r * math.cos(a))


def hit_test(dx: float, dy: float, n: int, r_center: float = R_CENTER, r_out: float = R_OUT,
             slack: float = 40) -> int | None:
    """Индекс сектора под точкой (смещение от центра); -1 — центр; None — мимо меню."""
    d = math.hypot(dx, dy)
    if d <= r_center + (R_IN - r_center) / 2:
        return -1
    if n == 0 or d > r_out + slack:
        return None
    ang = (math.degrees(math.atan2(dx, -dy)) + 360) % 360
    step = 360.0 / n
    return int(((ang + step / 2) % 360) // step)


def sector_path(cx: float, cy: float, i: int, n: int, r_in: float = R_IN, r_out: float = R_OUT,
                gap: float = GAP) -> QPainterPath:
    """Кольцевой сектор с постоянным зазором gap пикселей между соседями."""
    a0, a1 = sector_span(i, n)
    path = QPainterPath()
    if n == 1:
        path.addEllipse(QPointF(cx, cy), r_out, r_out)
        inner = QPainterPath()
        inner.addEllipse(QPointF(cx, cy), r_in, r_in)
        return path.subtracted(inner)
    go = math.degrees(math.asin(min(1.0, gap / 2 / r_out)))
    gi = math.degrees(math.asin(min(1.0, gap / 2 / r_in)))
    steps = 28
    outer = [polar(cx, cy, r_out, a0 + go + (a1 - a0 - 2 * go) * t / steps) for t in range(steps + 1)]
    inner = [polar(cx, cy, r_in, a1 - gi - (a1 - a0 - 2 * gi) * t / steps) for t in range(steps + 1)]
    path.moveTo(outer[0])
    for p in outer[1:] + inner:
        path.lineTo(p)
    path.closeSubpath()
    return path


# ---------------------------------------------------------------- виджет

class PieMenu(QWidget):
    action_chosen = Signal(object, list)  # Action, list[Path]
    closed = Signal()

    def __init__(self, glass_enabled: bool = True) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFixedSize(SIZE, SIZE)

        self.glass = LiquidGlass()
        self.glass.enabled = glass_enabled
        self.paths: list[Path] = []
        self.kind = Kind.UNKNOWN
        self.mode = Mode.CONVERT
        self.actions: list[Action] = []
        self.hover: int | None = None
        self.manual = False
        self.waiting = False  # drag-режим, файлы ещё не пришли
        self.flash_text = ""
        self.trigger_label = "Shift"

        self._progress = 0.0  # анимация появления 0..1
        self._hover_glow: dict[int, float] = {}
        self._anim = QVariantAnimation(self, duration=APPEAR_MS, startValue=0.0, endValue=1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self._anim.valueChanged.connect(self._on_progress)
        self._glow_timer = QTimer(self, interval=16)
        self._glow_timer.timeout.connect(self._tick_glow)
        self._flash_timer = QTimer(self, singleShot=True, interval=1400)
        self._flash_timer.timeout.connect(self._clear_flash)
        self._close_timer = QTimer(self, singleShot=True, interval=350)
        self._close_timer.timeout.connect(self.dismiss)

    # ------------------------------------------------------------ открытие / закрытие

    @property
    def center(self) -> QPointF:
        return QPointF(SIZE / 2, SIZE / 2)

    def open_for_drag(self, global_pos: QPoint) -> None:
        self.manual = False
        self.waiting = True
        self.paths, self.kind = [], Kind.UNKNOWN
        self.mode = Mode.CONVERT
        self.actions = actions_for(Kind.IMAGE, Mode.CONVERT)  # плейсхолдер-кольцо до dragEnter
        self._show_at(global_pos)

    def open_for_files(self, paths: list[Path], global_pos: QPoint, mode: Mode = Mode.CONVERT) -> None:
        self.manual = True
        self.waiting = False
        self._set_files(paths)
        self.mode = mode if mode is Mode.CONVERT or has_tools(self.kind) else Mode.CONVERT
        self.actions = actions_for(self.kind, self.mode)
        self._show_at(global_pos)
        self.activateWindow()
        self.setFocus()

    def _show_at(self, global_pos: QPoint) -> None:
        self._close_timer.stop()
        self.hover = None
        self._hover_glow.clear()
        screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        x = min(max(global_pos.x() - SIZE // 2, avail.left()), avail.right() - SIZE + 1)
        y = min(max(global_pos.y() - SIZE // 2, avail.top()), avail.bottom() - SIZE + 1)
        self.move(x, y)
        # Снимок фона — до показа окна, иначе меню попадёт в собственный кадр.
        self.glass.capture(QRect(x, y, SIZE, SIZE))
        self._dpr = screen.devicePixelRatio() if screen else 1.0
        self._rebuild_glass()
        self._progress = 0.0
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.start()
        self._glow_timer.start()

    def warm_up(self) -> None:
        """Заранее считает геометрию стекла для всех вариантов числа секторов,
        чтобы первое открытие меню было таким же быстрым, как следующие."""
        screen = QGuiApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        c = self.center
        saved = self.glass.backdrop
        self.glass.backdrop = None
        for n in sorted({len(actions_for(k, m)) for k in (Kind.IMAGE, Kind.PDF, Kind.DOC)
                         for m in (Mode.CONVERT, Mode.TOOLS)} - {0}):
            shape = QPainterPath()
            for i in range(n):
                shape = shape.united(sector_path(c.x(), c.y(), i, n))
            disk = QPainterPath()
            disk.addEllipse(c, R_CENTER, R_CENTER)
            self.glass.render(shape.united(disk), (SIZE, SIZE), dpr, cache_key=("pie", n))
        self.glass.backdrop = saved

    def dismiss(self) -> None:
        if not self.isVisible():
            return
        self._anim.stop()
        self._glow_timer.stop()
        self.hide()
        self.closed.emit()

    def schedule_dismiss(self) -> None:
        """ЛКМ отпущена: если dropEvent не пришёл (бросили мимо) — закрываемся."""
        if self.isVisible() and not self.manual:
            self._close_timer.start()

    # ------------------------------------------------------------ состояние

    def _set_files(self, paths: list[Path]) -> None:
        self.paths = paths
        self.kind = dominant_kind(paths)

    def toggle_mode(self) -> None:
        if self.waiting:
            return
        if not has_tools(self.kind):
            self._flash("Для этого типа файлов нет инструментов")
            return
        self.mode = Mode.TOOLS if self.mode is Mode.CONVERT else Mode.CONVERT
        self.actions = actions_for(self.kind, self.mode)
        self.hover = None
        self._hover_glow.clear()
        self._rebuild_glass()
        self._progress = 0.6
        self._anim.stop()
        self._anim.setStartValue(0.6)
        self._anim.start()
        self._anim.setStartValue(0.0)

    def _flash(self, text: str) -> None:
        self.flash_text = text
        self._flash_timer.start()
        self.update()

    def _clear_flash(self) -> None:
        self.flash_text = ""
        self.update()

    def _rebuild_glass(self) -> None:
        shape = QPainterPath()
        n = len(self.actions)
        c = self.center
        for i in range(n):
            shape = shape.united(sector_path(c.x(), c.y(), i, n))
        disk = QPainterPath()
        disk.addEllipse(c, R_CENTER, R_CENTER)
        shape = shape.united(disk)
        self._shape = shape
        self.glass.render(shape, (SIZE, SIZE), getattr(self, "_dpr", 1.0), cache_key=("pie", n))

    def _on_progress(self, v: float) -> None:
        self._progress = float(v)
        self.setWindowOpacity(min(1.0, max(0.0, float(v)) * 1.25))
        self.update()

    def _tick_glow(self) -> None:
        changed = False
        for i in range(len(self.actions)):
            target = 1.0 if i == self.hover else 0.0
            cur = self._hover_glow.get(i, 0.0)
            if abs(cur - target) > 0.01:
                self._hover_glow[i] = cur + (target - cur) * 0.35
                changed = True
            elif cur != target:
                self._hover_glow[i] = target
                changed = True
        if changed:
            self.update()

    def _index_at(self, pos: QPointF) -> int | None:
        return hit_test(pos.x() - self.center.x(), pos.y() - self.center.y(), len(self.actions))

    def _set_hover(self, idx: int | None) -> None:
        if idx is not None and idx >= 0 and idx < len(self.actions):
            new = idx
        else:
            new = None
        if new != self.hover:
            self.hover = new
            self.update()

    def _enabled(self, i: int) -> bool:
        return not self.waiting and not is_noop(self.actions[i], self.paths)

    # ------------------------------------------------------------ drag & drop

    @staticmethod
    def _local_paths(mime) -> list[Path]:
        if not mime.hasUrls():
            return []
        return [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and Path(u.toLocalFile()).is_file()]

    def _force_copy(self, event) -> None:
        # Shift в Проводнике означает «переместить» — принимаем строго копией,
        # иначе Проводник удалит исходный файл после дропа.
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dragEnterEvent(self, event) -> None:
        paths = self._local_paths(event.mimeData())
        if not paths:
            event.ignore()
            return
        self._close_timer.stop()
        if self.waiting or paths != self.paths:
            self.waiting = False
            self._set_files(paths)
            self.mode = Mode.CONVERT
            self.actions = actions_for(self.kind, Mode.CONVERT)
            if not self.actions:
                self._flash("Этот тип файлов не поддерживается")
            self._rebuild_glass()
        self._force_copy(event)
        self._update_drag_hover(event)

    def dragMoveEvent(self, event) -> None:
        self._update_drag_hover(event)

    def _update_drag_hover(self, event) -> None:
        idx = self._index_at(event.position())
        self._set_hover(idx)
        if self.hover is not None and self._enabled(self.hover):
            self._force_copy(event)
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_hover(None)

    def dropEvent(self, event) -> None:
        idx = self._index_at(event.position())
        paths = self._local_paths(event.mimeData()) or self.paths
        if idx is None or idx < 0 or idx >= len(self.actions) or not self._enabled(idx):
            event.ignore()
            self.dismiss()
            return
        self._force_copy(event)
        action = self.actions[idx]
        # Сначала закрываемся, потом запускаем действие — чтобы диалог не оказался под меню.
        self.dismiss()
        QTimer.singleShot(0, lambda: self.action_chosen.emit(action, paths))

    # ------------------------------------------------------------ мышь (ручной режим)

    def mouseMoveEvent(self, event) -> None:
        if self.manual:
            self._set_hover(self._index_at(event.position()))

    def mousePressEvent(self, event) -> None:
        if not self.manual:
            return
        if event.button() == Qt.MouseButton.RightButton:
            self.toggle_mode()
            return
        idx = self._index_at(event.position())
        if idx is None or idx < 0:
            self.dismiss()
            return
        if self._enabled(idx):
            action, paths = self.actions[idx], self.paths
            self.dismiss()
            QTimer.singleShot(0, lambda: self.action_chosen.emit(action, paths))

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
        elif event.key() == Qt.Key.Key_Tab:
            self.toggle_mode()

    def focusOutEvent(self, event) -> None:
        if self.manual:
            QTimer.singleShot(120, lambda: self.dismiss() if not self.isActiveWindow() else None)

    # ------------------------------------------------------------ отрисовка

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        c = self.center
        s = 0.86 + 0.14 * self._progress
        p.translate(c)
        p.scale(s, s)
        p.translate(-c)

        if self.glass.image is not None:
            p.drawImage(QRectF(0, 0, SIZE, SIZE), self.glass.image)

        n = len(self.actions)
        for i, action in enumerate(self.actions):
            self._paint_sector(p, i, n, action)
        self._paint_center(p)
        p.end()

    def _paint_sector(self, p: QPainter, i: int, n: int, action: Action) -> None:
        c = self.center
        path = sector_path(c.x(), c.y(), i, n)
        glow = self._hover_glow.get(i, 0.0)
        enabled = self._enabled(i)

        if glow > 0.01:
            a0, a1 = sector_span(i, n)
            mid = polar(c.x(), c.y(), (R_IN + R_OUT) / 2, (a0 + a1) / 2)
            grad = QRadialGradient(mid, R_OUT * 0.75)
            accent = QColor(theme.ACCENT)
            # На светлом стекле заливка плотнее, иначе белая подпись сектора теряется.
            accent.setAlphaF((0.85 if self.glass.dark_ink else 0.55) * glow)
            hi = QColor(accent) if self.glass.dark_ink else QColor(255, 255, 255, int(70 * glow))
            grad.setColorAt(0.0, hi)
            grad.setColorAt(0.45, accent)
            accent2 = QColor(theme.ACCENT_2)
            accent2.setAlphaF((0.7 if self.glass.dark_ink else 0.22) * glow)
            grad.setColorAt(1.0, accent2)
            p.fillPath(path, grad)

        # Rim highlight: светлый сверху-слева, гаснет книзу.
        rim = QLinearGradient(0, 0, SIZE * 0.6, SIZE)
        rim.setColorAt(0.0, QColor(255, 255, 255, 90 + int(110 * glow)))
        rim.setColorAt(0.5, QColor(255, 255, 255, 18 + int(60 * glow)))
        rim.setColorAt(1.0, QColor(255, 255, 255, 40 + int(70 * glow)))
        p.setPen(QPen(rim, 0.8 + 0.8 * glow))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

        if self.waiting:
            return
        a0, a1 = sector_span(i, n)
        mid_r = (R_IN + R_OUT) / 2 + 4
        pos = polar(c.x(), c.y(), mid_r, (a0 + a1) / 2)
        alpha = 255 if enabled else 90
        lift = 1.0 + 0.08 * glow
        light = glow > 0.5  # на акцентной заливке наведённого сектора текст всегда белый

        p.save()
        p.translate(pos)
        p.scale(lift, lift)
        glyph = theme.TOOL_GLYPHS.get(action.key)
        label = action.label
        label_font = theme.font(14.5 if action.is_convert else 11.5, QFont.Weight.Bold,
                                spacing=0.6 if action.is_convert else 0.8)
        if glyph:
            p.setFont(theme.font(22, QFont.Weight.Normal, theme.SYMBOL_FAMILY))
            p.setPen(self._ink(alpha, light))
            p.drawText(QRectF(-40, -30, 80, 30), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, glyph)
            p.setFont(label_font)
            self._shadow_text(p, QRectF(-50, 2, 100, 18), label, alpha, light)
        else:
            p.setFont(label_font)
            self._shadow_text(p, QRectF(-50, -11, 100, 22), label, alpha, light)
        p.restore()

    def _ink(self, alpha: int = 255, force_light: bool = False) -> QColor:
        """Цвет текста: тёмный на светлом стекле (как в iOS), иначе белый."""
        if self.glass.dark_ink and not force_light:
            return QColor(24, 20, 38, alpha)
        return QColor(255, 255, 255, alpha)

    def _shadow_text(self, p: QPainter, rect: QRectF, text: str, alpha: int, light: bool = False) -> None:
        flags = Qt.AlignmentFlag.AlignCenter
        dark = self.glass.dark_ink and not light
        p.setPen(QColor(255, 255, 255, int(alpha * 0.35)) if dark else QColor(0, 0, 0, int(alpha * 0.45)))
        p.drawText(rect.translated(0, 1), flags, text)
        p.setPen(self._ink(alpha, light))
        p.drawText(rect, flags, text)

    def _paint_center(self, p: QPainter) -> None:
        c = self.center
        disk = QRectF(c.x() - R_CENTER, c.y() - R_CENTER, 2 * R_CENTER, 2 * R_CENTER)
        rim = QLinearGradient(disk.topLeft(), disk.bottomRight())
        rim.setColorAt(0.0, QColor(255, 255, 255, 110))
        rim.setColorAt(0.6, QColor(255, 255, 255, 18))
        rim.setColorAt(1.0, QColor(255, 255, 255, 50))
        p.setPen(QPen(rim, 0.8))
        p.setBrush(QColor(255, 255, 255, 34) if self.glass.dark_ink else QColor(0, 0, 0, 30))
        p.drawEllipse(disk)

        inner = disk.adjusted(14, 0, -14, 0)
        hovered = self.actions[self.hover] if self.hover is not None and not self.waiting else None
        center_flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap

        if self.flash_text:
            p.setFont(theme.font(13, QFont.Weight.DemiBold))
            p.setPen(QColor(150, 60, 20) if self.glass.dark_ink else QColor(255, 200, 150))
            p.drawText(inner, center_flags, self.flash_text)
            return

        if self.waiting:
            p.setFont(theme.font(13, QFont.Weight.DemiBold))
            p.setPen(self._ink(160))
            p.drawText(inner, center_flags, "Наведите\nфайл на меню")
            return

        if hovered:
            title = hovered.label if hovered.is_convert else hovered.label.title()
            enabled = self._enabled(self.hover)
            p.setFont(theme.font(22 if len(title) <= 6 else 17, QFont.Weight.Bold))
            p.setPen(self._ink(255 if enabled else 110))
            p.drawText(QRectF(inner.x(), c.y() - 30, inner.width(), 30),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, title)
            p.setFont(theme.font(11.5))
            p.setPen(self._ink(170))
            hint = hovered.hint if enabled else "Файл уже в этом формате"
            p.drawText(QRectF(inner.x(), c.y() + 4, inner.width(), 40),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, hint)
            return

        # Неактивное состояние: режим, размер файлов, подсказка переключения.
        p.setFont(theme.font(10, QFont.Weight.Bold, spacing=1.4))
        tools_ok = has_tools(self.kind)
        conv_c = self._ink(235 if self.mode is Mode.CONVERT else 100)
        tool_c = self._ink(235 if self.mode is Mode.TOOLS else (100 if tools_ok else 45))
        top = QRectF(inner.x(), c.y() - 44, inner.width(), 16)
        fm = p.fontMetrics()
        w1, w2, sep = fm.horizontalAdvance("ФОРМАТ"), fm.horizontalAdvance("ПРАВКА"), 14
        x0 = c.x() - (w1 + w2 + sep) / 2
        p.setPen(conv_c)
        p.drawText(QRectF(x0, top.y(), w1 + 2, 16), Qt.AlignmentFlag.AlignLeft, "ФОРМАТ")
        p.setPen(self._ink(80))
        p.drawText(QRectF(x0 + w1, top.y(), sep, 16), Qt.AlignmentFlag.AlignHCenter, "·")
        p.setPen(tool_c)
        p.drawText(QRectF(x0 + w1 + sep, top.y(), w2 + 2, 16), Qt.AlignmentFlag.AlignLeft, "ПРАВКА")

        p.setFont(theme.font(14, QFont.Weight.DemiBold))
        p.setPen(self._ink())
        p.drawText(QRectF(inner.x(), c.y() - 18, inner.width(), 36), center_flags,
                   describe_files(self.paths) if self.paths else "")

        if tools_ok:
            p.setFont(theme.font(10))
            p.setPen(self._ink(120))
            other = "правка" if self.mode is Mode.CONVERT else "форматы"
            hint = f"Правый клик — {other}" if self.manual else f"{self.trigger_label} ещё раз — {other}"
            p.drawText(QRectF(inner.x(), c.y() + 22, inner.width(), 16), Qt.AlignmentFlag.AlignHCenter, hint)
