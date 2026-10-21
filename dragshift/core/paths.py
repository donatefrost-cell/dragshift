"""Имена выходных файлов: никогда не перезаписываем существующие."""

from __future__ import annotations

from pathlib import Path


def unique_path(path: Path) -> Path:
    """'photo.webp' → 'photo (2).webp', если имя занято."""
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def output_path(source: Path, folder: Path, ext: str, suffix: str = "") -> Path:
    """Путь результата: <folder>/<stem>[ suffix].<ext>, без коллизий.

    Без суффикса и в той же папке с тем же расширением имя совпало бы с оригиналом —
    unique_path это разведёт, оригинал не трогаем никогда.
    """
    stem = source.stem + (f" {suffix}" if suffix else "")
    return unique_path(folder / f"{stem}.{ext.lstrip('.')}")


def unique_dir(path: Path) -> Path:
    if not path.exists():
        return path
    n = 2
    while (path.with_name(f"{path.name} ({n})")).exists():
        n += 1
    return path.with_name(f"{path.name} ({n})")
