from pathlib import Path

import pymupdf
import pytest
from docx import Document
from PIL import Image

from dragshift.core import documents as docs
from dragshift.core import images as imgs
from dragshift.core.jobs import JobResult, convert
from dragshift.core.paths import output_path, unique_path
from dragshift.filetypes import (
    Kind, Mode, actions_for, describe_files, dominant_kind, is_noop, kind_of, normalized_ext,
)

beside = lambda p: p.parent  # noqa: E731


# ---------------------------------------------------------------- filetypes / paths

def test_kinds_and_actions(photo, pdf3, markdown_file):
    assert kind_of(photo) is Kind.IMAGE
    assert kind_of(pdf3) is Kind.PDF
    assert kind_of(markdown_file) is Kind.DOC
    assert kind_of("x.zip") is Kind.UNKNOWN
    assert normalized_ext("a.JPEG") == "jpg"
    assert [a.key for a in actions_for(Kind.PDF, Mode.CONVERT)] == ["jpg", "png", "docx", "txt"]
    assert [a.label for a in actions_for(Kind.PDF, Mode.TOOLS)][:2] == ["СЖАТЬ", "РАЗДЕЛИТЬ"]
    assert len(actions_for(Kind.IMAGE, Mode.TOOLS)) == 8
    assert actions_for(Kind.DOC, Mode.TOOLS) == []
    assert dominant_kind([Path("a.zip"), pdf3]) is Kind.PDF


def test_noop_and_description(photo):
    jpg = next(a for a in actions_for(Kind.IMAGE, Mode.CONVERT) if a.key == "jpg")
    pdf = next(a for a in actions_for(Kind.IMAGE, Mode.CONVERT) if a.key == "pdf")
    assert is_noop(jpg, [photo])
    assert not is_noop(pdf, [photo])
    assert describe_files([photo]).endswith("· 1 файл")
    assert describe_files([photo, photo]).endswith("· 2 файла")


def test_unique_paths(tmp_path):
    src = tmp_path / "a.png"
    src.write_bytes(b"x")
    assert unique_path(src).name == "a (2).png"
    assert output_path(src, tmp_path, "webp").name == "a.webp"
    assert output_path(src, tmp_path, "png", "обрезано").name == "a обрезано.png"


# ---------------------------------------------------------------- конвертация

@pytest.mark.parametrize("fmt", ["png", "webp", "heic", "tiff", "avif", "bmp", "ico", "gif", "jpg"])
def test_image_convert_all_formats(transparent_png, fmt):
    result = convert([transparent_png], fmt, beside)
    [out] = result.outputs
    assert out.exists() and out.suffix == f".{fmt}"
    assert transparent_png.exists()  # оригинал на месте
    with Image.open(out) as im:
        im.load()
        assert im.size[0] > 0


def test_same_format_does_not_overwrite(photo):
    before = photo.read_bytes()
    [out] = convert([photo], "jpg", beside).outputs
    assert out != photo and photo.read_bytes() == before


def test_images_to_single_pdf(photo, transparent_png):
    [out] = convert([photo, transparent_png], "pdf", beside).outputs
    with pymupdf.open(out) as d:
        assert d.page_count == 2


def test_pdf_conversions(pdf3):
    [folder] = convert([pdf3], "png", beside).outputs
    assert folder.is_dir() and len(list(folder.glob("*.png"))) == 3
    [txt] = convert([pdf3], "txt", beside).outputs
    assert "Body text on page 2" in txt.read_text(encoding="utf-8")
    [docx] = convert([pdf3], "docx", beside).outputs
    text = "\n".join(p.text for p in Document(docx).paragraphs)
    assert "Heading 1" in text and "Body text on page 3" in text


def test_markdown_conversions_keep_cyrillic(markdown_file):
    [pdf] = convert([markdown_file], "pdf", beside).outputs
    with pymupdf.open(pdf) as d:
        assert "Заголовок" in d[0].get_text()
    [docx] = convert([markdown_file], "docx", beside).outputs
    d = Document(docx)
    assert d.paragraphs[0].text == "Заголовок" and d.paragraphs[0].style.name.startswith("Heading")
    [txt] = convert([markdown_file], "txt", beside).outputs
    assert "**" not in txt.read_text(encoding="utf-8")


def test_docx_to_pdf_and_txt(tmp_path):
    d = Document()
    d.add_heading("Отчёт", 1)
    d.add_paragraph("Строка текста")
    src = tmp_path / "r.docx"
    d.save(src)
    [pdf] = convert([src], "pdf", beside).outputs
    with pymupdf.open(pdf) as doc:
        assert "Отчёт" in doc[0].get_text()
    [txt] = convert([src], "txt", beside).outputs
    assert "Строка текста" in txt.read_text(encoding="utf-8")


def test_job_summary():
    r = JobResult(input_bytes=2_500_000)
    assert r.summary() == "Ничего не создано"


# ---------------------------------------------------------------- инструменты изображений

def test_compress_quality_and_target(photo):
    img = imgs.open_image(photo)
    big = imgs.compress(img, "jpg", 95)
    small = imgs.compress(img, "jpg", 20)
    assert len(small.data) < len(big.data)
    target = imgs.compress_to_size(img, "webp", 4000)
    assert len(target.data) <= 4000
    scaled = imgs.compress(img, "jpg", 80, max_side=100)
    assert max(scaled.size) == 100


def test_straighten_and_crop(photo):
    img = imgs.open_image(photo)
    rotated = imgs.rotate_straighten(img, 1, 0)
    assert rotated.size == (240, 320)
    tilted = imgs.rotate_straighten(img, 0, 7.5)
    assert tilted.size == img.size
    assert imgs.crop(img, (10, 10, 110, 60)).size == (100, 50)
    assert imgs.crop(img, (500, 500, 600, 600)).size == img.size  # некорректная рамка — без изменений


def test_adjustments(photo):
    img = imgs.open_image(photo)
    adj = imgs.Adjustments(brightness=30, contrast=-10, saturation=20, warmth=50, sharpness=40,
                           quarter_turns=1, flip_h=True, grayscale=True)
    out = imgs.apply_adjustments(img, adj)
    assert out.size == (240, 320)
    r, g, b = out.convert("RGB").getpixel((5, 5))
    assert r == g == b
    assert isinstance(imgs.auto_adjust(img), imgs.Adjustments)


def test_metadata_read_and_strip(photo, tmp_path):
    basic, full = imgs.read_metadata(photo)
    assert basic["Камера"] == "TestMake Cam 1"
    assert basic["Место (GPS)"].startswith("55.75")
    clean = tmp_path / "clean.jpg"
    imgs.strip_metadata(photo, clean, "jpg")
    with Image.open(clean) as im:
        assert len(im.getexif()) == 0


def test_redact_and_background(transparent_png):
    img = imgs.open_image(transparent_png)
    red = imgs.redact(img, [(20, 10, 80, 50)], "black")
    assert red.getpixel((50, 30))[:3] == (0, 0, 0)
    out = imgs.add_background(img, imgs.Backdrop(style="gradient", padding=10, aspect="1:1"))
    assert out.width == out.height and out.width > img.width


# ---------------------------------------------------------------- инструменты PDF

def test_pdf_tools(pdf3, tmp_path, photo):
    parts = docs.pdf_split(pdf3, tmp_path / "split", "1-2, 3")
    assert [p.name for p in parts] == ["report - стр. 1-2.pdf", "report - стр. 3.pdf"]

    rotated = tmp_path / "rot.pdf"
    docs.pdf_rotate(pdf3, rotated, 90)
    with pymupdf.open(rotated) as d:
        assert all(p.rotation == 90 for p in d)

    merged = tmp_path / "merged.pdf"
    docs.pdf_merge([pdf3, photo, pdf3], merged)
    with pymupdf.open(merged) as d:
        assert d.page_count == 7

    locked = tmp_path / "locked.pdf"
    docs.pdf_protect(pdf3, locked, "secret")
    with pymupdf.open(locked) as d:
        assert d.needs_pass and d.authenticate("secret")

    meta = tmp_path / "meta.pdf"
    docs.pdf_write_metadata(pdf3, meta, {"title": "Hello", "author": "Me"})
    m, pages = docs.pdf_read_metadata(meta)
    assert m["title"] == "Hello" and pages == 3

    small = tmp_path / "small.pdf"
    docs.pdf_compress(pdf3, small)
    assert small.exists()


def test_parse_ranges():
    assert docs.parse_ranges("", 2) == [[0], [1]]
    assert docs.parse_ranges("2-", 4) == [[1, 2, 3]]
    with pytest.raises(ValueError):
        docs.parse_ranges("9", 3)


def test_russian_sizes_and_plurals():
    from dragshift.filetypes import human_size, plural

    assert human_size(2_500_000) == "2,4 МБ"
    assert human_size(500) == "500 Б"
    assert [plural(n, "файл", "файла", "файлов") for n in (1, 2, 5, 11, 21, 22, 112)] == \
        ["файл", "файла", "файлов", "файлов", "файл", "файла", "файлов"]
    r = JobResult(input_bytes=2_500_000)
    r.outputs = []
    assert "Ничего" in r.summary()


def test_palettes_apply():
    from dragshift.ui import theme

    for key in theme.PALETTES:
        pal = theme.set_palette(key)
        assert theme.ACCENT.red() == pal.accent[0]
        css = theme.stylesheet()
        assert ",".join(map(str, pal.accent)) in css
    theme.set_palette("graphite")
