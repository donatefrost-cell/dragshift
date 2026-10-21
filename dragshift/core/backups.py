"""Резервные копии оригиналов при «Заменить оригинал».

Перед заменой файл копируется в %APPDATA%/DragShift/backups/<время>/<имя>. «Отменить» в
уведомлении возвращает его обратно. Копии старше KEEP_DAYS удаляются при запуске.
"""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dragshift.config import config_dir

KEEP_DAYS = 14


def backups_dir() -> Path:
    return config_dir() / "backups"


@dataclass
class Replacement:
    original: Path  # где лежал оригинал
    backup: Path  # его резервная копия
    result: Path  # что теперь лежит на его месте (может отличаться расширением)


def backup_file(src: Path, root: Path | None = None) -> Path:
    stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S-%f")
    folder = (root or backups_dir()) / stamp
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / src.name
    shutil.copy2(src, dest)
    return dest


def commit_replacement(src: Path, tmp: Path, final: Path, root: Path | None = None) -> Replacement:
    """Ставит готовый результат tmp на место оригинала src (или рядом, если сменился формат)."""
    backup = backup_file(src, root)
    os.replace(tmp, final)
    if final != src and src.exists():
        src.unlink()
    return Replacement(src, backup, final)


def restore(rep: Replacement) -> None:
    """Отмена замены: убираем результат и возвращаем оригинал из резерва."""
    if rep.result.exists() and rep.result != rep.original:
        rep.result.unlink()
    shutil.copy2(rep.backup, rep.original)


def cleanup(days: int = KEEP_DAYS, root: Path | None = None) -> int:
    root = root or backups_dir()
    if not root.is_dir():
        return 0
    limit = time.time() - days * 86400
    removed = 0
    for folder in root.iterdir():
        try:
            if folder.is_dir() and folder.stat().st_mtime < limit:
                shutil.rmtree(folder)
                removed += 1
        except OSError:
            pass
    return removed
