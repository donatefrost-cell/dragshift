"""Детектор «тащу файл + нажал триггер».

Состояние ЛКМ и клавиш опрашивается каждые ~15 мс: на Windows через GetAsyncKeyState
(работает даже во время OLE drag-and-drop Проводника, когда хуки клавиатуры молчат),
на macOS/Linux — через слушатели pynput. Логика переходов вынесена в DragTriggerLogic,
чтобы её можно было тестировать без железа.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QCursor

DRAG_THRESHOLD = 10  # px — меньше этого считаем кликом, а не перетаскиванием


class InputBackend:
    def lbutton_down(self) -> bool:
        raise NotImplementedError

    def key_down(self, name: str) -> bool:
        """name: 'shift' | 'ctrl' | 'alt' | 'esc'."""
        raise NotImplementedError

    def close(self) -> None:
        pass


class WindowsBackend(InputBackend):
    _VK = {"shift": 0x10, "ctrl": 0x11, "alt": 0x12, "esc": 0x1B}

    def __init__(self) -> None:
        import ctypes

        self._user32 = ctypes.windll.user32
        self._user32.GetAsyncKeyState.restype = ctypes.c_short
        # При «левша»-раскладке основная кнопка — физически правая.
        self._lbutton = 0x02 if self._user32.GetSystemMetrics(23) else 0x01

    def _down(self, vk: int) -> bool:
        return bool(self._user32.GetAsyncKeyState(vk) & 0x8000)

    def lbutton_down(self) -> bool:
        return self._down(self._lbutton)

    def key_down(self, name: str) -> bool:
        return self._down(self._VK[name])


class PynputBackend(InputBackend):
    def __init__(self) -> None:
        from pynput import keyboard, mouse

        self._keys: set[str] = set()
        self._lb = False
        k = keyboard.Key
        self._map = {
            k.shift: "shift", k.shift_l: "shift", k.shift_r: "shift",
            k.ctrl: "ctrl", k.ctrl_l: "ctrl", k.ctrl_r: "ctrl",
            k.alt: "alt", k.alt_l: "alt", k.alt_r: "alt", k.esc: "esc",
        }
        if hasattr(k, "cmd"):
            self._map[k.cmd] = "ctrl"  # на macOS ⌘ работает как Ctrl
        self._kb = keyboard.Listener(on_press=self._press, on_release=self._release)
        self._ms = mouse.Listener(on_click=self._click)
        self._kb.daemon = self._ms.daemon = True
        self._kb.start()
        self._ms.start()
        self._button_left = mouse.Button.left

    def _press(self, key) -> None:
        if key in self._map:
            self._keys.add(self._map[key])

    def _release(self, key) -> None:
        if key in self._map:
            self._keys.discard(self._map[key])

    def _click(self, _x, _y, button, pressed) -> None:
        if button == self._button_left:
            self._lb = pressed

    def lbutton_down(self) -> bool:
        return self._lb

    def key_down(self, name: str) -> bool:
        return name in self._keys

    def close(self) -> None:
        self._kb.stop()
        self._ms.stop()


class NullBackend(InputBackend):
    def lbutton_down(self) -> bool:
        return False

    def key_down(self, name: str) -> bool:
        return False


def default_backend() -> InputBackend:
    if sys.platform == "win32":
        return WindowsBackend()
    try:
        return PynputBackend()
    except Exception:
        return NullBackend()


# ---------------------------------------------------------------- логика

@dataclass
class Events:
    trigger: bool = False  # открыть меню (тащим + нажали триггер)
    toggle: bool = False  # меню открыто, триггер нажат снова — сменить режим
    release: bool = False  # ЛКМ отпущена
    escape: bool = False


class DragTriggerLogic:
    """Чистый конечный автомат: на вход — снимок ввода, на выход — события."""

    def __init__(self, threshold: int = DRAG_THRESHOLD) -> None:
        self.threshold = threshold
        self.menu_open = False
        self._lb = False
        self._key = False
        self._esc = False
        self._press_pos: tuple[int, int] | None = None
        self.dragging = False

    def step(self, lb: bool, key: bool, pos: tuple[int, int], esc: bool = False) -> Events:
        ev = Events()
        if lb and not self._lb:
            self._press_pos = pos
            self.dragging = False
        if lb and self._press_pos is not None and not self.dragging:
            if math.dist(pos, self._press_pos) >= self.threshold:
                self.dragging = True

        if key and not self._key:
            if self.menu_open:
                ev.toggle = True
            elif lb and self.dragging:
                ev.trigger = True

        if not lb and self._lb:
            ev.release = True
            self.dragging = False
            self._press_pos = None

        if esc and not self._esc:
            ev.escape = True

        self._lb, self._key, self._esc = lb, key, esc
        return ev


class DragShiftDetector(QObject):
    triggered = Signal(QPoint)
    toggled = Signal()
    released = Signal()
    escaped = Signal()

    def __init__(self, trigger_key: str = "shift", backend: InputBackend | None = None, parent=None) -> None:
        super().__init__(parent)
        self.trigger_key = trigger_key
        self.backend = backend or default_backend()
        self.logic = DragTriggerLogic()
        self._timer = QTimer(self)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._poll)

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.backend.close()

    def set_menu_open(self, value: bool) -> None:
        self.logic.menu_open = value

    def _poll(self) -> None:
        pos = QCursor.pos()
        b = self.backend
        ev = self.logic.step(b.lbutton_down(), b.key_down(self.trigger_key), (pos.x(), pos.y()), b.key_down("esc"))
        if ev.trigger:
            self.triggered.emit(pos)
        if ev.toggle:
            self.toggled.emit()
        if ev.release:
            self.released.emit()
        if ev.escape:
            self.escaped.emit()
