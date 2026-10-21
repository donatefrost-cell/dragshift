"""Описание операций (конвертация и сохранение из инструментов) и их результат для тоста."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from dragshift.core import documents as docs
from dragshift.core import images as imgs
from dragshift.core.paths import output_path, unique_dir
from dragshift.filetypes import Kind, files_of_kind, human_size, kind_of, normalized_ext, plural


@dataclass
class JobResult:
    outputs: list[Path] = field(default_factory=list)
    input_bytes: int = 0
    title: str = "Готово"
    errors: list[str] = field(default_factory=list)
    # Заменённые оригиналы (core.backups.Replacement): «Отменить» вернёт их из резерва.
    replaced: list = field(default_factory=list)

    @property
    def output_bytes(self) -> int:
        total = 0
        for p in self.outputs:
            try:
                total += sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size
            except OSError:
                pass
        return total

    def summary(self) -> str:
        """'2,4 МБ → 610 КБ · на 75% меньше'."""
        if not self.outputs:
            return self.errors[0] if self.errors else "Ничего не создано"
        a, b = self.input_bytes, self.output_bytes
        text = f"{human_size(a)} → {human_size(b)}"
        if a > 0 and b > 0:
            diff = round((1 - b / a) * 100)
            if diff > 0:
                text += f" · на {diff}% меньше"
            elif diff < 0:
                text += f" · на {-diff}% больше"
        if len(self.outputs) > 1:
            n = len(self.outputs)
            text += f" · {n} {plural(n, 'файл', 'файла', 'файлов')}"
        if self.errors:
            text += f" · ошибок: {len(self.errors)}"
        return text


def _size(paths: list[Path]) -> int:
    total = 0
    for p in paths:
        try:
            total += p.stat().st_size
        except OSError:
            pass
    return total


FolderFor = Callable[[Path], Path]


def convert(paths: list[Path], target: str, folder_for: FolderFor) -> JobResult:
    """Конвертирует файлы в target ('png', 'pdf', 'docx', ...). Исходники не изменяются."""
    kind = kind_of(paths[0])
    sources = files_of_kind(paths, kind)
    result = JobResult(input_bytes=_size(sources), title=f"Готово: {target.upper()}")

    if kind is Kind.IMAGE and target == "pdf":
        dest = output_path(sources[0], folder_for(sources[0]), "pdf", "" if len(sources) == 1 else "+ картинки")
        docs.images_to_pdf(sources, dest)
        result.outputs.append(dest)
        return result

    for src in sources:
        try:
            result.outputs.extend(_convert_one(src, kind, target, folder_for(src)))
        except Exception as exc:  # одна битая картинка не должна ронять пакет
            result.errors.append(f"{src.name}: {exc}")
    if not result.outputs and result.errors:
        raise RuntimeError(result.errors[0])
    return result


def _convert_one(src: Path, kind: Kind, target: str, folder: Path) -> list[Path]:
    same = normalized_ext(src) == target
    suffix = "копия" if same else ""
    if kind is Kind.IMAGE:
        img = imgs.open_image(src)
        dest = output_path(src, folder, target, suffix)
        exif = img.info.get("exif") if target in ("jpg", "webp", "heic", "avif", "png", "tiff") else None
        icc = img.info.get("icc_profile")
        imgs.save_image(img, dest, target, exif=_strip_orientation(exif), icc=icc)
        return [dest]
    if kind is Kind.PDF:
        if target in ("jpg", "png"):
            import pymupdf

            with pymupdf.open(str(src)) as d:
                pages = d.page_count
            if pages == 1:
                tmp_dir = unique_dir(folder / f".{src.stem}-render")
                [single] = docs.pdf_to_images(src, tmp_dir, target)
                dest = output_path(src, folder, target)
                single.replace(dest)
                tmp_dir.rmdir()
                return [dest]
            out_dir = unique_dir(folder / f"{src.stem} ({target.upper()})")
            docs.pdf_to_images(src, out_dir, target)
            return [out_dir]
        dest = output_path(src, folder, target)
        {"docx": docs.pdf_to_docx, "txt": docs.pdf_to_txt}[target](src, dest)
        return [dest]
    if kind is Kind.DOC:
        dest = output_path(src, folder, target, suffix)
        {"pdf": docs.doc_to_pdf, "docx": docs.doc_to_docx, "txt": docs.doc_to_txt}[target](src, dest)
        return [dest]
    raise ValueError(f"Формат не поддерживается: {src.name}")


def _strip_orientation(exif: bytes | None) -> bytes | None:
    """После exif_transpose пиксели уже повёрнуты — тег Orientation надо сбросить."""
    if not exif:
        return None
    try:
        from PIL import Image

        e = Image.Exif()
        e.load(exif)
        e.pop(0x0112, None)
        return e.tobytes()
    except Exception:
        return None
