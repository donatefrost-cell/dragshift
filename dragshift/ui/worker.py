"""Запуск функции в пуле потоков с колбэками в GUI-потоке."""

from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

_alive: set["_Bridge"] = set()


class _Bridge(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, fn: Callable[[], Any], bridge: _Bridge) -> None:
        super().__init__()
        self.fn = fn
        self.bridge = bridge

    def run(self) -> None:
        try:
            result = self.fn()
        except Exception as exc:
            traceback.print_exc()
            self.bridge.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.bridge.done.emit(result)


def run_async(fn: Callable[[], Any], on_done: Callable[[Any], None],
              on_error: Callable[[str], None] | None = None) -> None:
    # Мост создаётся в GUI-потоке, поэтому сигналы из пула приходят через очередь событий.
    bridge = _Bridge()
    _alive.add(bridge)

    def finish_ok(res):
        _alive.discard(bridge)
        on_done(res)

    def finish_err(msg):
        _alive.discard(bridge)
        if on_error:
            on_error(msg)

    bridge.done.connect(finish_ok)
    bridge.failed.connect(finish_err)
    QThreadPool.globalInstance().start(_Task(fn, bridge))
