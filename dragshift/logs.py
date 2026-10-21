"""Лог в %APPDATA%/DragShift/dragshift.log.

Под pythonw.exe нет консоли: sys.stdout/sys.stderr равны None, и любой traceback.print_exc()
сам падает с AttributeError. Поэтому перенаправляем потоки в лог и ловим необработанные исключения.
"""

from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from dragshift.config import config_dir


class _LogStream:
    def __init__(self, logger: logging.Logger, level: int) -> None:
        self.logger, self.level, self._buf = logger, level, ""

    def write(self, text: str) -> int:
        self._buf += text
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                self.logger.log(self.level, line)
        return len(text)

    def flush(self) -> None:
        pass


def log_path():
    return config_dir() / "dragshift.log"


def setup_logging() -> None:
    config_dir().mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_path(), maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)

    out = logging.getLogger("stdout")
    if sys.stdout is None:
        sys.stdout = _LogStream(out, logging.INFO)
    if sys.stderr is None:
        sys.stderr = _LogStream(out, logging.ERROR)

    def excepthook(exc_type, exc, tb):
        logging.getLogger("dragshift").error("unhandled exception", exc_info=(exc_type, exc, tb))

    # Исключение в слоте Qt не должно ронять приложение — пишем в лог и живём дальше.
    sys.excepthook = excepthook
    threading.excepthook = lambda args: excepthook(args.exc_type, args.exc_value, args.exc_traceback)
