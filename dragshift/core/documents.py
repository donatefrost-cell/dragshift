"""Документы: PDF ↔ изображения/DOCX/TXT, DOCX/TXT/MD → PDF/DOCX/TXT и инструменты PDF."""

from __future__ import annotations

import html
import io
import re
import sys
from pathlib import Path

import pymupdf
from docx import Document as DocxDocument
from docx.enum.text import WD_BREAK
from docx.shared import Inches, Pt
from PIL import Image

from dragshift.core import images as imgs

PAGE_A4 = pymupdf.paper_rect("a4")

# ---------------------------------------------------------------- шрифты для PDF с кириллицей

_FONT_CANDIDATES = {
    "win32": ("C:/Windows/Fonts", ["arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf", "consola.ttf"]),
    "darwin": ("/System/Library/Fonts/Supplemental", ["Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf",
                                                       "Arial Bold Italic.ttf", "Courier New.ttf"]),
    "linux": ("/usr/share/fonts/truetype/dejavu", ["DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf",
                                                    "DejaVuSans-BoldOblique.ttf", "DejaVuSansMono.ttf"]),
}


def _font_setup() -> tuple[pymupdf.Archive | None, str]:
    """Archive с системными TTF + CSS @font-face. Без него Story берёт Base14 без кириллицы."""
    folder, names = _FONT_CANDIDATES.get(sys.platform, _FONT_CANDIDATES["linux"])
    base = Path(folder)
    if not (base / names[0]).exists():
        return None, ""
    css = []
    for name, weight, style in zip(names[:4], ("normal", "bold", "normal", "bold"), ("normal", "normal", "italic", "italic")):
        if (base / name).exists():
            css.append(f"@font-face {{font-family: Body; src: url('{name}'); font-weight: {weight}; font-style: {style};}}")
    if (base / names[4]).exists():
        css.append(f"@font-face {{font-family: Mono; src: url('{names[4]}');}}")
    return pymupdf.Archive(str(base)), "\n".join(css)


_BASE_CSS = """
* {font-family: Body, sans-serif;}
body {font-size: 11pt; line-height: 1.4;}
h1 {font-size: 20pt; margin: 0 0 8pt 0;} h2 {font-size: 16pt; margin: 10pt 0 6pt 0;}
h3 {font-size: 13pt; margin: 8pt 0 4pt 0;} h4, h5, h6 {font-size: 11pt;}
p {margin: 0 0 6pt 0;}
pre, code {font-family: Mono, monospace; font-size: 9.5pt;}
pre {background-color: #f2f2f2; padding: 6pt;}
blockquote {margin-left: 14pt; color: #555;}
table {border-collapse: collapse;} td, th {border: 1px solid #999; padding: 3pt;}
"""


def html_to_pdf(body_html: str, dest: Path) -> None:
    archive, font_css = _font_setup()
    story = pymupdf.Story(html=f"<body>{body_html}</body>", user_css=font_css + _BASE_CSS, archive=archive)
    writer = pymupdf.DocumentWriter(str(dest))
    margin = 56
    where = PAGE_A4 + (margin, margin, -margin, -margin)
    more = True
    while more:
        device = writer.begin_page(PAGE_A4)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()


# ---------------------------------------------------------------- Markdown / DOCX → HTML

def _md_inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<b>{m.group(1) or m.group(2)}</b>", text)
    text = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?!\*)|(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])",
                  lambda m: f"<i>{m.group(1) or m.group(2)}</i>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', text)
    return text


def markdown_to_html(md: str) -> str:
    """Минимальный Markdown: заголовки, списки, цитаты, код, жирный/курсив/ссылки."""
    out: list[str] = []
    lines = md.splitlines()
    i = 0
    list_tag: str | None = None
    para: list[str] = []

    def flush_para():
        if para:
            out.append(f"<p>{_md_inline(' '.join(para))}</p>")
            para.clear()

    def close_list():
        nonlocal list_tag
        if list_tag:
            out.append(f"</{list_tag}>")
            list_tag = None

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush_para(); close_list()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            out.append(f"<pre>{html.escape(chr(10).join(code))}</pre>")
        elif not stripped:
            flush_para(); close_list()
        elif m := re.match(r"(#{1,6})\s+(.*)", stripped):
            flush_para(); close_list()
            n = len(m.group(1))
            out.append(f"<h{n}>{_md_inline(m.group(2))}</h{n}>")
        elif m := re.match(r"([-*+]|\d+[.)])\s+(.*)", stripped):
            flush_para()
            tag = "ol" if m.group(1)[0].isdigit() else "ul"
            if list_tag != tag:
                close_list()
                out.append(f"<{tag}>")
                list_tag = tag
            out.append(f"<li>{_md_inline(m.group(2))}</li>")
        elif stripped.startswith(">"):
            flush_para(); close_list()
            out.append(f"<blockquote>{_md_inline(stripped.lstrip('> '))}</blockquote>")
        elif re.fullmatch(r"[-*_]{3,}", stripped):
            flush_para(); close_list()
            out.append("<hr/>")
        else:
            close_list()
            para.append(stripped)
        i += 1
    flush_para(); close_list()
    return "\n".join(out)


def text_to_html(text: str) -> str:
    return "\n".join(f"<p>{html.escape(line) or '&#160;'}</p>" for line in text.splitlines())


def _docx_runs_html(paragraph) -> str:
    parts = []
    for run in paragraph.runs:
        t = html.escape(run.text)
        if not t:
            continue
        if run.bold:
            t = f"<b>{t}</b>"
        if run.italic:
            t = f"<i>{t}</i>"
        if run.underline:
            t = f"<u>{t}</u>"
        parts.append(t)
    return "".join(parts)


def docx_to_html(path: Path) -> str:
    doc = DocxDocument(str(path))
    out: list[str] = []
    in_list = False
    body = doc.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            from docx.text.paragraph import Paragraph

            p = Paragraph(child, doc)
            style = (p.style.name if p.style is not None else "") or ""
            content = _docx_runs_html(p)
            if style.startswith("List"):
                if not in_list:
                    out.append("<ul>")
                    in_list = True
                out.append(f"<li>{content}</li>")
                continue
            if in_list:
                out.append("</ul>")
                in_list = False
            if m := re.match(r"Heading (\d)", style):
                n = min(int(m.group(1)), 6)
                out.append(f"<h{n}>{content}</h{n}>")
            elif style == "Title":
                out.append(f"<h1>{content}</h1>")
            else:
                out.append(f"<p>{content or '&#160;'}</p>")
        elif tag == "tbl":
            from docx.table import Table

            if in_list:
                out.append("</ul>")
                in_list = False
            table = Table(child, doc)
            rows = []
            for row in table.rows:
                cells = "".join(f"<td>{html.escape(c.text)}</td>" for c in row.cells)
                rows.append(f"<tr>{cells}</tr>")
            out.append(f"<table>{''.join(rows)}</table>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def docx_to_text(path: Path) -> str:
    doc = DocxDocument(str(path))
    lines = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            lines.append("\t".join(c.text for c in row.cells))
    return "\n".join(lines)


def markdown_to_text(md: str) -> str:
    text = re.sub(r"^```.*$", "", md, flags=re.M)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.M)
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return text


def read_text_file(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1251"):
        try:
            text = raw.decode(enc)
            if enc == "utf-16" and not raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                continue
            return text
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


# ---------------------------------------------------------------- DOC (DOCX/TXT/MD) → *

def doc_to_pdf(src: Path, dest: Path) -> None:
    ext = src.suffix.lower()
    if ext == ".docx":
        body = docx_to_html(src)
    elif ext in (".md", ".markdown"):
        body = markdown_to_html(read_text_file(src))
    else:
        body = text_to_html(read_text_file(src))
    html_to_pdf(body, dest)


def doc_to_docx(src: Path, dest: Path) -> None:
    doc = DocxDocument()
    text = read_text_file(src)
    if src.suffix.lower() in (".md", ".markdown"):
        in_code = False
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                run = doc.add_paragraph().add_run(line)
                run.font.name = "Consolas"
                run.font.size = Pt(9.5)
            elif m := re.match(r"(#{1,6})\s+(.*)", s):
                doc.add_heading(markdown_to_text(m.group(2)), level=min(len(m.group(1)), 4))
            elif m := re.match(r"([-*+])\s+(.*)", s):
                _add_md_paragraph(doc, m.group(2), "List Bullet")
            elif m := re.match(r"\d+[.)]\s+(.*)", s):
                _add_md_paragraph(doc, m.group(1), "List Number")
            elif s:
                _add_md_paragraph(doc, s)
    else:
        for line in text.splitlines():
            doc.add_paragraph(line)
    doc.save(str(dest))


def _add_md_paragraph(doc, text: str, style: str | None = None) -> None:
    p = doc.add_paragraph(style=style)
    # Разбиваем на куски **жирный** / *курсив* / обычный.
    for piece in re.split(r"(\*\*.+?\*\*|\*[^*]+?\*)", text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            p.add_run(markdown_to_text(piece[2:-2])).bold = True
        elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2:
            p.add_run(markdown_to_text(piece[1:-1])).italic = True
        else:
            p.add_run(markdown_to_text(piece))


def doc_to_txt(src: Path, dest: Path) -> None:
    ext = src.suffix.lower()
    if ext == ".docx":
        text = docx_to_text(src)
    elif ext in (".md", ".markdown"):
        text = markdown_to_text(read_text_file(src))
    else:
        text = read_text_file(src)
    dest.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------- изображения ↔ PDF

def images_to_pdf(paths: list[Path], dest: Path) -> None:
    """Собирает картинки в один PDF. JPEG вставляется без перекодирования (img2pdf)."""
    import img2pdf

    chunks: list[bytes] = []
    for p in paths:
        img = imgs.open_image(p)
        if (img.format or "").upper() == "JPEG" and img.mode in ("RGB", "L") and p.suffix.lower() in (".jpg", ".jpeg"):
            chunks.append(p.read_bytes())
            continue
        # У анимаций берём первый кадр; без альфы — img2pdf её не принимает.
        buf = io.BytesIO()
        lossless = p.suffix.lower() in (".png", ".gif", ".bmp", ".ico", ".tif", ".tiff")
        imgs.flatten(img).save(buf, "PNG" if lossless else "JPEG", quality=92)
        chunks.append(buf.getvalue())
    try:
        dest.write_bytes(img2pdf.convert(chunks))
    except Exception:
        # Запасной путь через PyMuPDF (img2pdf строг к некоторым EXIF).
        out = pymupdf.open()
        for data in chunks:
            with Image.open(io.BytesIO(data)) as im:
                w, h = im.size
            page = out.new_page(width=w * 0.75, height=h * 0.75)
            page.insert_image(page.rect, stream=data)
        out.save(str(dest), garbage=3, deflate=True)
        out.close()


def pdf_to_images(src: Path, out_dir: Path, fmt: str, dpi: int = 150) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    with pymupdf.open(str(src)) as doc:
        width = len(str(doc.page_count))
        for i, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            dest = out_dir / f"{src.stem} - стр. {str(i).zfill(width)}.{fmt}"
            if fmt == "jpg":
                pix.save(str(dest), jpg_quality=90)
            else:
                pix.save(str(dest))
            results.append(dest)
    return results


def pdf_to_txt(src: Path, dest: Path) -> None:
    with pymupdf.open(str(src)) as doc:
        text = "\n\n".join(page.get_text("text").rstrip() for page in doc)
    dest.write_text(text, encoding="utf-8")


def pdf_to_docx(src: Path, dest: Path) -> None:
    """Текст (с заголовками/жирным по размеру и флагам шрифта) и картинки, постранично."""
    doc = DocxDocument()
    with pymupdf.open(str(src)) as pdf:
        for index, page in enumerate(pdf):
            data = page.get_text("dict")
            sizes = [s["size"] for b in data["blocks"] if b["type"] == 0 for l in b["lines"] for s in l["spans"]]
            body_size = sorted(sizes)[len(sizes) // 2] if sizes else 11
            for block in data["blocks"]:
                if block["type"] == 1:
                    try:
                        img_bytes = block["image"]
                        width_pt = block["bbox"][2] - block["bbox"][0]
                        doc.add_picture(io.BytesIO(img_bytes), width=Inches(min(6.3, max(0.5, width_pt / 72))))
                    except Exception:
                        pass
                    continue
                spans = [s for line in block["lines"] for s in line["spans"] if s["text"].strip()]
                if not spans:
                    continue
                text = " ".join(" ".join(s["text"] for s in line["spans"]).strip() for line in block["lines"]).strip()
                max_size = max(s["size"] for s in spans)
                if max_size >= body_size * 1.6 and len(text) < 200:
                    doc.add_heading(text, level=1)
                elif max_size >= body_size * 1.25 and len(text) < 200:
                    doc.add_heading(text, level=2)
                else:
                    p = doc.add_paragraph()
                    for line in block["lines"]:
                        for s in line["spans"]:
                            run = p.add_run(s["text"])
                            run.bold = bool(s["flags"] & 16) or None
                            run.italic = bool(s["flags"] & 2) or None
                        p.add_run(" ")
            if index < pdf.page_count - 1:
                doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    doc.save(str(dest))


# ---------------------------------------------------------------- инструменты PDF

def pdf_compress(src: Path, dest: Path, quality: int = 60, max_dpi: int = 150) -> None:
    """Пережимает картинки (JPEG quality, даунсемпл выше max_dpi) и чистит структуру."""
    with pymupdf.open(str(src)) as doc:
        try:
            doc.rewrite_images(dpi_threshold=max_dpi + 1, dpi_target=max_dpi, quality=quality, lossy=True, lossless=True)
        except Exception:
            pass
        try:
            doc.subset_fonts()
        except Exception:
            pass
        doc.save(str(dest), garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True)


def parse_ranges(spec: str, page_count: int) -> list[list[int]]:
    """'1-3, 5, 7-' → [[0,1,2],[4],[6..last]] (0-based). Пусто → каждая страница отдельно."""
    spec = spec.strip()
    if not spec:
        return [[i] for i in range(page_count)]
    groups = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            start = int(a) if a.strip() else 1
            end = int(b) if b.strip() else page_count
        else:
            start = end = int(part)
        start, end = max(1, start), min(page_count, end)
        if start <= end:
            groups.append(list(range(start - 1, end)))
    if not groups:
        raise ValueError("Не найдено ни одной страницы в диапазоне")
    return groups


def pdf_split(src: Path, out_dir: Path, spec: str = "") -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    with pymupdf.open(str(src)) as doc:
        for group in parse_ranges(spec, doc.page_count):
            part = pymupdf.open()
            for pno in group:
                part.insert_pdf(doc, from_page=pno, to_page=pno)
            label = f"{group[0] + 1}" if len(group) == 1 else f"{group[0] + 1}-{group[-1] + 1}"
            dest = out_dir / f"{src.stem} - стр. {label}.pdf"
            part.save(str(dest), garbage=3, deflate=True)
            part.close()
            results.append(dest)
    return results


def pdf_rotate(src: Path, dest: Path, degrees: int, pages: str = "") -> None:
    with pymupdf.open(str(src)) as doc:
        selected = {p for g in parse_ranges(pages, doc.page_count) for p in g}
        for page in doc:
            if page.number in selected:
                page.set_rotation((page.rotation + degrees) % 360)
        doc.save(str(dest), garbage=3, deflate=True)


def pdf_merge(paths: list[Path], dest: Path) -> None:
    """PDF и картинки в один документ в заданном порядке."""
    out = pymupdf.open()
    for p in paths:
        if p.suffix.lower() == ".pdf":
            with pymupdf.open(str(p)) as doc:
                out.insert_pdf(doc)
        else:
            tmp = io.BytesIO()
            imgs.flatten(imgs.open_image(p)).save(tmp, "JPEG", quality=92)
            with Image.open(tmp) as im:
                w, h = im.size
            scale = min(PAGE_A4.width / w, PAGE_A4.height / h, 0.75)
            page = out.new_page(width=w * scale, height=h * scale)
            page.insert_image(page.rect, stream=tmp.getvalue())
    out.save(str(dest), garbage=3, deflate=True)
    out.close()


def pdf_protect(src: Path, dest: Path, user_password: str, owner_password: str = "", allow_print: bool = True,
                allow_copy: bool = False) -> None:
    perm = pymupdf.PDF_PERM_ACCESSIBILITY
    if allow_print:
        perm |= pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ
    if allow_copy:
        perm |= pymupdf.PDF_PERM_COPY
    with pymupdf.open(str(src)) as doc:
        doc.save(str(dest), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=user_password,
                 owner_pw=owner_password or user_password, permissions=perm, garbage=3, deflate=True)


PDF_META_FIELDS = ("title", "author", "subject", "keywords", "creator", "producer", "creationDate", "modDate")


def pdf_read_metadata(src: Path) -> tuple[dict[str, str], int]:
    with pymupdf.open(str(src)) as doc:
        meta = {k: (doc.metadata or {}).get(k) or "" for k in PDF_META_FIELDS}
        return meta, doc.page_count


def pdf_write_metadata(src: Path, dest: Path, meta: dict[str, str] | None) -> None:
    """meta=None — полная очистка (Info + XMP)."""
    with pymupdf.open(str(src)) as doc:
        if meta is None:
            doc.set_metadata({})
            doc.del_xml_metadata()
        else:
            current = dict(doc.metadata or {})
            current.update({k: v for k, v in meta.items() if k in PDF_META_FIELDS})
            current.pop("format", None)
            current.pop("encryption", None)
            doc.set_metadata(current)
        doc.save(str(dest), garbage=3, deflate=True)
