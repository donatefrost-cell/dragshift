"""Сторож: держит DragShift запущенным и перезапускает его после падения.

Выход из приложения через Quit (код 0) или «уже запущен» (код ALREADY_RUNNING) сторож
уважает и завершается сам. Если приложение падает слишком часто — сдаётся, чтобы не крутиться
в бесконечном цикле.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import time
from pathlib import Path

ALREADY_RUNNING = 3
MAX_CRASHES = 5
CRASH_WINDOW = 300  # секунд
RESTART_DELAY = 2

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def child_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--child"]
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    if sys.platform == "win32" and pythonw.exists():
        exe = pythonw
    return [str(exe), "-m", "dragshift", "--child"]


def watch() -> int:
    log = logging.getLogger("dragshift.supervisor")
    crashes: list[float] = []
    while True:
        started = time.time()
        log.info("starting DragShift")
        code = subprocess.call(child_command(), cwd=str(PROJECT_ROOT))
        if code == 0:
            log.info("DragShift quit normally")
            return 0
        if code == ALREADY_RUNNING:
            log.info("DragShift is already running — supervisor exits")
            return 0
        now = time.time()
        crashes = [t for t in crashes if now - t < CRASH_WINDOW] + [now]
        log.error("DragShift exited with code %s after %.0f s", code, now - started)
        if len(crashes) >= MAX_CRASHES:
            log.error("too many crashes in %d s — giving up", CRASH_WINDOW)
            return code
        time.sleep(RESTART_DELAY)
