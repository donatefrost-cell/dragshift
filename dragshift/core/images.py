"""Работа с изображениями: открытие любых поддерживаемых форматов, сохранение и операции инструментов."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import ExifTags, Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

_registered = False


def register_plugins() -> None:
    """Подключает HEIC/AVIF через pillow-heif (AVIF — если Pillow не умеет его сам)."""
    global _registered
    if _registered:
        return
    _registered = True
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
        if "AVIF" not in Image.registered_extensions().values() and hasattr(pillow_heif, "register_avif_opener"):
            pillow_heif.register_avif_opener()
    except ImportError:
        pass


register_plugins()

# Формат Pillow для каждого ключа сектора.
PIL_FORMATS = {
    "jpg": "JPEG", "png": "PNG", "webp": "WEBP", "heic": "HEIF", "avif": "AVIF",
    "tiff": "TIFF", "bmp": "BMP", "gif": "GIF", "ico": "ICO",
}
LOSSY = {"jpg", "webp", "heic", "avif"}
ALPHA_OK = {"png", "webp", "heic", "avif", "tiff", "gif", "ico"}


def open_image(path: str | Path, transpose: bool = True) -> Image.Image:
    img = Image.open(path)
    img.load()
    if transpose:
        # exif_transpose возвращает копию без тега ориентации; анимации не трогаем.
        if not getattr(img, "is_animated", False):
            img = ImageOps.exif_transpose(img)
    return img


def has_alpha(img: Image.Image) -> bool:
    return img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info)


def flatten(img: Image.Image, background=(255, 255, 255)) -> Image.Image:
    """Убирает прозрачность, подкладывая цвет — для форматов без альфы."""
    if has_alpha(img):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, background)
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return img.convert("RGB")


def _prepare(img: Image.Image, fmt: str) -> Image.Image:
    """Приводит режим кадра к тому, что умеет целевой формат."""
    if fmt not in ALPHA_OK:
        return flatten(img)
    if img.mode in ("RGB", "RGBA"):
        return img
    if fmt in ("png", "tiff") and img.mode in ("L", "LA", "P"):
        return img
    return img.convert("RGBA" if has_alpha(img) else "RGB")


def save_image(
    img: Image.Image,
    dest: Path | io.BytesIO,
    fmt: str,
    quality: int | None = None,
    exif: bytes | None = None,
    icc: bytes | None = None,
) -> None:
    """Сохраняет кадр в формат fmt ('png', 'webp', ...) с разумными настройками по умолчанию."""
    fmt = fmt.lower()
    pil_fmt = PIL_FORMATS[fmt]
    kw: dict = {}
    if exif:
        kw["exif"] = exif
    if icc:
        kw["icc_profile"] = icc

    if fmt == "gif":
        frames = _gif_frames(img)
        first, rest = frames[0], frames[1:]
        if rest:
            kw.update(save_all=True, append_images=rest, loop=img.info.get("loop", 0),
                      duration=img.info.get("duration", 100), disposal=2)
        kw.pop("exif", None)
        kw.pop("icc_profile", None)
        first.save(dest, "GIF", optimize=True, **kw)
        return

    if fmt == "ico":
        im = _prepare(img, fmt).convert("RGBA")
        side = max(im.size)
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
        sizes = [(s, s) for s in (16, 24, 32, 48, 64, 128, 256) if s <= max(side, 16)]
        square.save(dest, "ICO", sizes=sizes)
        return

    animated = getattr(img, "is_animated", False) and fmt == "webp"
    if animated:
        frames = [f.convert("RGBA") for f in iter_frames(img)]
        kw.update(save_all=True, append_images=frames[1:], loop=img.info.get("loop", 0),
                  duration=img.info.get("duration", 100))
        img = frames[0]
    else:
        img = _prepare(img, fmt)

    if fmt == "jpg":
        kw.update(quality=quality or 90, optimize=True, progressive=True, subsampling="4:2:0" if (quality or 90) < 90 else 0)
    elif fmt == "webp":
        kw.update(quality=quality or 82, method=6)
    elif fmt == "heic":
        kw.update(quality=quality or 85)
    elif fmt == "avif":
        kw.update(quality=quality or 70)
    elif fmt == "png":
        kw.update(optimize=True)
    elif fmt == "tiff":
        kw.update(compression="tiff_lzw")
    img.save(dest, pil_fmt, **kw)


def iter_frames(img: Image.Image):
    """Кадры анимированного изображения."""
    for i in range(getattr(img, "n_frames", 1)):
        img.seek(i)
        yield img.copy()
    img.seek(0)


def _gif_frames(img: Image.Image) -> list[Image.Image]:
    frames = list(iter_frames(img)) if getattr(img, "is_animated", False) else [img]
    out = []
    for f in frames:
        if has_alpha(f):
            rgba = f.convert("RGBA")
            alpha = rgba.getchannel("A")
            p = rgba.convert("RGB").quantize(colors=255, method=Image.Quantize.MEDIANCUT)
            # Индекс 255 — прозрачный цвет.
            mask = alpha.point(lambda a: 255 if a < 128 else 0)
            p.paste(255, mask=mask)
            p.info["transparency"] = 255
            out.append(p)
        else:
            out.append(f.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT))
    return out


def encode(img: Image.Image, fmt: str, quality: int | None = None) -> bytes:
    buf = io.BytesIO()
    save_image(img, buf, fmt, quality=quality)
    return buf.getvalue()


# ---------------------------------------------------------------- Compress

@dataclass
class CompressResult:
    data: bytes
    quality: int
    size: tuple[int, int]


def downscale(img: Image.Image, max_side: int | None) -> Image.Image:
    if not max_side or max(img.size) <= max_side:
        return img
    scale = max_side / max(img.size)
    new = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    return img.resize(new, Image.Resampling.LANCZOS)


def compress_format_for(src_ext: str) -> str:
    """Формат результата сжатия: lossy-оригинал остаётся в своём формате, остальное → WEBP."""
    return src_ext if src_ext in LOSSY else "webp"


def compress(img: Image.Image, fmt: str, quality: int = 75, max_side: int | None = None) -> CompressResult:
    img = downscale(img, max_side)
    if fmt not in LOSSY:
        return CompressResult(encode(img, fmt), 100, img.size)
    return CompressResult(encode(img, fmt, quality), quality, img.size)


def compress_to_size(img: Image.Image, fmt: str, target_bytes: int, max_side: int | None = None) -> CompressResult:
    """Двоичный поиск максимального качества, при котором файл не больше target_bytes."""
    img = downscale(img, max_side)
    if fmt not in LOSSY:
        fmt = "webp"
    lo, hi = 1, 95
    best: CompressResult | None = None
    while lo <= hi:
        mid = (lo + hi) // 2
        data = encode(img, fmt, mid)
        if len(data) <= target_bytes:
            best = CompressResult(data, mid, img.size)
            lo = mid + 1
        else:
            hi = mid - 1
    if best is None:
        # Даже качество 1 не влезает — уменьшаем разрешение ступенями.
        cur = img
        while max(cur.size) > 64:
            cur = cur.resize((max(1, cur.width * 3 // 4), max(1, cur.height * 3 // 4)), Image.Resampling.LANCZOS)
            data = encode(cur, fmt, 30)
            if len(data) <= target_bytes:
                return CompressResult(data, 30, cur.size)
        return CompressResult(encode(cur, fmt, 1), 1, cur.size)
    return best


# ---------------------------------------------------------------- Resize

def resize(img: Image.Image, width: int, height: int) -> Image.Image:
    width, height = max(1, int(width)), max(1, int(height))
    if (width, height) == img.size:
        return img.copy()
    return img.resize((width, height), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------- Crop / rotate / straighten

def straighten_scale(w: int, h: int, angle_deg: float) -> float:
    """Во сколько раз увеличить повёрнутый кадр, чтобы он целиком закрыл исходную рамку."""
    a = math.radians(abs(angle_deg))
    c, s = math.cos(a), math.sin(a)
    return max((w * c + h * s) / w, (w * s + h * c) / h)


def rotate_straighten(img: Image.Image, quarter_turns: int, angle_deg: float) -> Image.Image:
    """Поворот на кратное 90° (по часовой) и выравнивание горизонта без пустых углов."""
    q = quarter_turns % 4
    if q:
        img = img.transpose({1: Image.Transpose.ROTATE_270, 2: Image.Transpose.ROTATE_180,
                             3: Image.Transpose.ROTATE_90}[q])
    if abs(angle_deg) > 0.01:
        w, h = img.size
        k = straighten_scale(w, h, angle_deg)
        big = img.resize((max(1, round(w * k)), max(1, round(h * k))), Image.Resampling.BICUBIC)
        big = big.rotate(-angle_deg, resample=Image.Resampling.BICUBIC, expand=False)
        left, top = (big.width - w) // 2, (big.height - h) // 2
        img = big.crop((left, top, left + w, top + h))
    return img


def crop(img: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    x0, y0, x1, y1 = box
    x0, x1 = sorted((max(0, min(img.width, int(x0))), max(0, min(img.width, int(x1)))))
    y0, y1 = sorted((max(0, min(img.height, int(y0))), max(0, min(img.height, int(y1)))))
    if x1 - x0 < 1 or y1 - y0 < 1:
        return img.copy()
    return img.crop((x0, y0, x1, y1))


# ---------------------------------------------------------------- Edit (цветокоррекция)

@dataclass
class Adjustments:
    brightness: int = 0  # -100..100
    contrast: int = 0
    saturation: int = 0
    warmth: int = 0
    sharpness: int = 0
    quarter_turns: int = 0
    flip_h: bool = False
    flip_v: bool = False
    grayscale: bool = False

    def is_identity(self) -> bool:
        return self == Adjustments()


def _factor(v: int) -> float:
    return 1.0 + v / 100.0


def apply_adjustments(img: Image.Image, adj: Adjustments) -> Image.Image:
    alpha = img.getchannel("A") if has_alpha(img) else None
    out = img.convert("RGB")

    if adj.brightness:
        out = ImageEnhance.Brightness(out).enhance(_factor(adj.brightness))
    if adj.contrast:
        out = ImageEnhance.Contrast(out).enhance(_factor(adj.contrast))
    if adj.saturation:
        out = ImageEnhance.Color(out).enhance(_factor(adj.saturation))
    if adj.warmth:
        arr = np.asarray(out, dtype=np.float32)
        t = adj.warmth / 100.0
        arr[..., 0] *= 1 + 0.18 * t
        arr[..., 2] *= 1 - 0.18 * t
        arr[..., 1] *= 1 + 0.04 * t
        out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if adj.sharpness:
        out = ImageEnhance.Sharpness(out).enhance(1.0 + adj.sharpness / 50.0)
    if adj.grayscale:
        out = ImageOps.grayscale(out).convert("RGB")

    if alpha is not None:
        out.putalpha(alpha)

    if adj.flip_h:
        out = ImageOps.mirror(out)
    if adj.flip_v:
        out = ImageOps.flip(out)
    if adj.quarter_turns % 4:
        out = rotate_straighten(out, adj.quarter_turns, 0)
    return out


def auto_adjust(img: Image.Image) -> Adjustments:
    """Подбирает яркость/контраст/насыщенность по статистике кадра."""
    arr = np.asarray(img.convert("RGB").resize((256, 256)), dtype=np.float32) / 255.0
    lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    mean, std = float(lum.mean()), float(lum.std())
    sat = float((arr.max(axis=2) - arr.min(axis=2)).mean())
    r, b = float(arr[..., 0].mean()), float(arr[..., 2].mean())
    return Adjustments(
        brightness=int(np.clip((0.5 - mean) * 120, -40, 40)),
        contrast=int(np.clip((0.22 - std) * 200, -20, 40)),
        saturation=int(np.clip((0.28 - sat) * 120, -10, 35)),
        warmth=int(np.clip((b - r) * 150, -30, 30)),
        sharpness=10,
    )


# ---------------------------------------------------------------- Metadata

_GPS_TAG = 0x8825
_EXIF_IFD = 0x8769


def _dms_to_deg(dms, ref) -> float | None:
    try:
        d, m, s = (float(x) for x in dms)
        deg = d + m / 60 + s / 3600
        return -deg if ref in ("S", "W") else deg
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _clean_value(v) -> str:
    if isinstance(v, bytes):
        if len(v) > 64:
            return f"<{len(v)} bytes>"
        try:
            return v.decode("utf-8", "replace").strip("\x00 ")
        except Exception:
            return repr(v)
    if isinstance(v, tuple) and len(v) > 8:
        return f"<{len(v)} values>"
    return str(v)


def read_metadata(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """(основные поля, все поля) для окна Metadata."""
    img = Image.open(path)
    exif = img.getexif()
    all_fields: dict[str, str] = {}

    for tag, val in exif.items():
        all_fields[ExifTags.TAGS.get(tag, f"Tag 0x{tag:04X}")] = _clean_value(val)
    try:
        for tag, val in exif.get_ifd(_EXIF_IFD).items():
            all_fields[ExifTags.TAGS.get(tag, f"Tag 0x{tag:04X}")] = _clean_value(val)
    except Exception:
        pass
    gps = {}
    try:
        gps = exif.get_ifd(_GPS_TAG)
        for tag, val in gps.items():
            all_fields["GPS " + ExifTags.GPSTAGS.get(tag, str(tag))] = _clean_value(val)
    except Exception:
        pass
    for k, v in img.info.items():
        if k in ("exif", "icc_profile"):
            all_fields[k] = f"<{len(v)} bytes>" if isinstance(v, (bytes, bytearray)) else str(v)
        elif isinstance(v, (str, int, float)):
            all_fields.setdefault(k, str(v))

    from dragshift.filetypes import human_size

    basic: dict[str, str] = {
        "Размер файла": human_size(path.stat().st_size),
        "Разрешение": f"{img.width} × {img.height}",
        "Формат": f"{img.format or '?'} · {img.mode}",
    }
    make = all_fields.get("Make", "").strip()
    model = all_fields.get("Model", "").strip()
    if make or model:
        basic["Камера"] = model if make and model.startswith(make) else f"{make} {model}".strip()
    date = all_fields.get("DateTimeOriginal") or all_fields.get("DateTime")
    if date:
        basic["Дата съёмки"] = date
    if gps:
        lat = _dms_to_deg(gps.get(2), gps.get(1))
        lon = _dms_to_deg(gps.get(4), gps.get(3))
        if lat is not None and lon is not None:
            basic["Место (GPS)"] = f"{lat:.6f}, {lon:.6f}"
    lens = all_fields.get("LensModel")
    if lens:
        basic["Объектив"] = lens
    exposure = []
    if "FNumber" in all_fields:
        exposure.append(f"f/{all_fields['FNumber']}")
    if "ExposureTime" in all_fields:
        exposure.append(f"{all_fields['ExposureTime']} с")
    if "ISOSpeedRatings" in all_fields:
        exposure.append(f"ISO {all_fields['ISOSpeedRatings']}")
    if exposure:
        basic["Экспозиция"] = " · ".join(exposure)
    basic["Всего полей"] = str(len(all_fields))
    return basic, all_fields


def strip_metadata(src: Path, dest: Path, fmt: str) -> None:
    """Сохраняет копию без EXIF/XMP/ICC. Пиксели копируются в новый объект — метаданные не переносятся."""
    img = open_image(src)
    if getattr(img, "is_animated", False):
        save_image(img, dest, fmt)
        return
    clean = Image.frombytes(img.mode, img.size, img.tobytes())
    if img.mode == "P":
        clean.putpalette(img.getpalette())
        if "transparency" in img.info:
            clean.info["transparency"] = img.info["transparency"]
    save_image(clean, dest, fmt, quality=95 if fmt in LOSSY else None)


# ---------------------------------------------------------------- Redact

def redact(img: Image.Image, regions: list[tuple[int, int, int, int]], style: str = "pixelate", strength: int = 16) -> Image.Image:
    """Скрывает прямоугольные области: pixelate / blur / black."""
    out = img.copy()
    for x0, y0, x1, y1 in regions:
        box = (max(0, min(x0, x1)), max(0, min(y0, y1)), min(img.width, max(x0, x1)), min(img.height, max(y0, y1)))
        if box[2] - box[0] < 2 or box[3] - box[1] < 2:
            continue
        part = out.crop(box)
        if style == "black":
            part = Image.new(part.mode, part.size, "black" if part.mode != "RGBA" else (0, 0, 0, 255))
        elif style == "blur":
            part = part.filter(ImageFilter.GaussianBlur(max(4, strength)))
        else:
            block = max(4, strength)
            small = part.resize((max(1, part.width // block), max(1, part.height // block)), Image.Resampling.BILINEAR)
            part = small.resize(part.size, Image.Resampling.NEAREST)
        out.paste(part, box[:2])
    return out


# ---------------------------------------------------------------- Add background

@dataclass
class Backdrop:
    style: str = "gradient"  # color / gradient / blur
    color1: tuple[int, int, int] = (99, 102, 241)
    color2: tuple[int, int, int] = (236, 72, 153)
    padding: int = 10  # % от большей стороны
    radius: int = 4  # % от меньшей стороны
    shadow: bool = True
    aspect: str = "auto"  # auto / 1:1 / 16:9 / 4:5 / 9:16


def _canvas_size(w: int, h: int, pad: int, aspect: str) -> tuple[int, int]:
    cw, ch = w + 2 * pad, h + 2 * pad
    if aspect != "auto":
        a, b = (int(x) for x in aspect.split(":"))
        ratio = a / b
        if cw / ch < ratio:
            cw = round(ch * ratio)
        else:
            ch = round(cw / ratio)
    return cw, ch


def add_background(img: Image.Image, bd: Backdrop) -> Image.Image:
    src = img.convert("RGBA")
    w, h = src.size
    pad = round(max(w, h) * bd.padding / 100)
    cw, ch = _canvas_size(w, h, pad, bd.aspect)

    if bd.style == "color":
        canvas = Image.new("RGBA", (cw, ch), (*bd.color1, 255))
    elif bd.style == "blur":
        cover = ImageOps.fit(flatten(src), (cw, ch), Image.Resampling.BICUBIC)
        small = cover.resize((max(1, cw // 8), max(1, ch // 8)), Image.Resampling.BILINEAR)
        small = small.filter(ImageFilter.GaussianBlur(6))
        canvas = ImageEnhance.Brightness(small.resize((cw, ch), Image.Resampling.BICUBIC)).enhance(0.8).convert("RGBA")
    else:
        y, x = np.mgrid[0:ch, 0:cw].astype(np.float32)
        t = ((x / max(cw - 1, 1)) + (y / max(ch - 1, 1))) / 2
        c1, c2 = np.array(bd.color1, np.float32), np.array(bd.color2, np.float32)
        arr = c1 * (1 - t[..., None]) + c2 * t[..., None]
        canvas = Image.fromarray(arr.astype(np.uint8), "RGB").convert("RGBA")

    radius = round(min(w, h) * bd.radius / 100)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    if src.mode == "RGBA":
        mask = Image.fromarray(np.minimum(np.asarray(mask), np.asarray(src.getchannel("A"))))

    ox, oy = (cw - w) // 2, (ch - h) // 2
    if bd.shadow:
        blur = max(4, round(max(w, h) * 0.025))
        shadow = Image.new("L", (cw, ch), 0)
        shadow.paste(mask, (ox, oy + blur // 2))
        shadow = shadow.filter(ImageFilter.GaussianBlur(blur))
        shade = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        shade.putalpha(shadow.point(lambda a: int(a * 0.45)))
        canvas = Image.alpha_composite(canvas, shade)
    layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    layer.paste(src, (ox, oy), mask)
    return Image.alpha_composite(canvas, layer)
