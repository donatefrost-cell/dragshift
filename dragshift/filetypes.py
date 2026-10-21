"""Классификация файлов и набор секторов радиального меню для каждого типа и режима."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Kind(str, Enum):
    IMAGE = "image"
    PDF = "pdf"
    DOC = "doc"
    UNKNOWN = "unknown"


class Mode(str, Enum):
    CONVERT = "convert"
    TOOLS = "tools"


IMAGE_EXTS = {
    ".jpg", ".jpeg", ".jpe", ".png", ".webp", ".heic", ".heif", ".avif",
    ".tif", ".tiff", ".bmp", ".gif", ".ico",
}
PDF_EXTS = {".pdf"}
DOC_EXTS = {".docx", ".txt", ".md", ".markdown"}


@dataclass(frozen=True)
class Action:
    """Один сектор меню. key — идентификатор операции (формат или имя инструмента)."""

    key: str
    label: str
    hint: str
    mode: Mode

    @property
    def is_convert(self) -> bool:
        return self.mode is Mode.CONVERT


def _conv(key: str, hint: str) -> Action:
    return Action(key, key.upper(), hint, Mode.CONVERT)


def _tool(key: str, label: str, hint: str) -> Action:
    return Action(key, label, hint, Mode.TOOLS)


IMAGE_CONVERT = [
    _conv("png", "Без потерь, с прозрачностью"),
    _conv("webp", "Самый лёгкий для сайтов"),
    _conv("heic", "Формат iPhone"),
    _conv("tiff", "Для печати и архива"),
    _conv("avif", "Новое сильное сжатие"),
    _conv("bmp", "Без сжатия"),
    _conv("pdf", "Документ · несколько → один"),
    _conv("ico", "Значок Windows"),
    _conv("gif", "Анимация · 256 цветов"),
    _conv("jpg", "Открывается везде"),
]

PDF_CONVERT = [
    _conv("jpg", "Страницы картинками"),
    _conv("png", "Страницы без потерь"),
    _conv("docx", "Файл Word для правки"),
    _conv("txt", "Только текст"),
]

DOC_CONVERT = [
    _conv("pdf", "Готов к печати"),
    _conv("docx", "Файл Word для правки"),
    _conv("txt", "Только текст"),
]

IMAGE_TOOLS = [
    _tool("compress", "СЖАТЬ", "Уменьшить вес файла"),
    _tool("resize", "РАЗМЕР", "Изменить размер"),
    _tool("crop", "ОБРЕЗАТЬ", "Обрезать и повернуть"),
    _tool("edit", "ЦВЕТ", "Яркость и цвета"),
    _tool("annotate", "ПОМЕТКИ", "Стрелки, рамки, текст"),
    _tool("redact", "СКРЫТЬ", "Замазать лишнее"),
    _tool("add_bg", "ФОН", "Красивая подложка"),
    _tool("metadata", "СВЕДЕНИЯ", "Камера, дата, GPS"),
]

PDF_TOOLS = [
    _tool("pdf_compress", "СЖАТЬ", "Уменьшить вес файла"),
    _tool("pdf_split", "РАЗДЕЛИТЬ", "Страницы — отдельно"),
    _tool("pdf_rotate", "ПОВЕРНУТЬ", "Повернуть страницы"),
    _tool("pdf_merge", "СОБРАТЬ", "Объединить в один PDF"),
    _tool("pdf_protect", "ПАРОЛЬ", "Защитить паролем"),
    _tool("pdf_metadata", "СВЕДЕНИЯ", "Название, автор"),
]


def kind_of(path: str | Path) -> Kind:
    ext = Path(path).suffix.lower()
    if ext in IMAGE_EXTS:
        return Kind.IMAGE
    if ext in PDF_EXTS:
        return Kind.PDF
    if ext in DOC_EXTS:
        return Kind.DOC
    return Kind.UNKNOWN


def normalized_ext(path: str | Path) -> str:
    """Расширение без точки, приведённое к имени формата (jpeg → jpg, tif → tiff)."""
    ext = Path(path).suffix.lower().lstrip(".")
    return {"jpeg": "jpg", "jpe": "jpg", "tif": "tiff", "heif": "heic", "markdown": "md"}.get(ext, ext)


def dominant_kind(paths: list[Path]) -> Kind:
    """Тип набора файлов — по первому распознанному файлу."""
    for p in paths:
        k = kind_of(p)
        if k is not Kind.UNKNOWN:
            return k
    return Kind.UNKNOWN


def files_of_kind(paths: list[Path], kind: Kind) -> list[Path]:
    return [p for p in paths if kind_of(p) is kind]


def actions_for(kind: Kind, mode: Mode) -> list[Action]:
    table = {
        (Kind.IMAGE, Mode.CONVERT): IMAGE_CONVERT,
        (Kind.IMAGE, Mode.TOOLS): IMAGE_TOOLS,
        (Kind.PDF, Mode.CONVERT): PDF_CONVERT,
        (Kind.PDF, Mode.TOOLS): PDF_TOOLS,
        (Kind.DOC, Mode.CONVERT): DOC_CONVERT,
    }
    return list(table.get((kind, mode), []))


def has_tools(kind: Kind) -> bool:
    return bool(actions_for(kind, Mode.TOOLS))


def is_noop(action: Action, paths: list[Path]) -> bool:
    """Конвертация в тот же формат бессмысленна, если все файлы уже в нём."""
    if not action.is_convert or not paths:
        return False
    if action.key == "pdf" and len(paths) > 1:
        return False  # сборка нескольких файлов в один PDF
    return all(normalized_ext(p) == action.key for p in paths)


def human_size(n: float) -> str:
    """'178,4 КБ' — по-русски, с запятой."""
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if abs(n) < 1024 or unit == "ГБ":
            text = f"{n:.0f} {unit}" if unit == "Б" else f"{n:.1f} {unit}"
            return text.replace(".", ",")
        n /= 1024
    return f"{n:.1f} ГБ".replace(".", ",")


def plural(n: int, one: str, few: str, many: str) -> str:
    """plural(3, 'файл', 'файла', 'файлов') → 'файла'."""
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def describe_files(paths: list[Path]) -> str:
    """'178,4 КБ · 1 файл' — подпись центра меню."""
    total = 0
    for p in paths:
        try:
            total += p.stat().st_size
        except OSError:
            pass
    count = len(paths)
    return f"{human_size(total)} · {count} {plural(count, 'файл', 'файла', 'файлов')}"
