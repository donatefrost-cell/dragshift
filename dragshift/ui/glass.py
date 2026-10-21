"""Стекло для окон DragShift.

Два стиля:

* ``liquid`` — как Liquid Glass в iOS: фон почти не размыт и хорошо виден, а у края
  стекло работает как выпуклая линза — изгибает картинку, раскладывает её на цвета
  (хроматическая аберрация) и даёт тонкий яркий блик. Цвет текста подбирается под фон:
  на светлом фоне текст тёмный, на тёмном — белый, поэтому тонировать стекло почти не нужно.
* ``frosted`` — как Acrylic в Windows: сильное размытие, плотная тонировка и лёгкое зерно.

Пайплайн для неподвижных окон (радиальное меню, тост):
1. снимок экрана под окном (до показа окна, иначе попадём в кадр сами);
2. поле расстояний до края формы (SDF) → круглый профиль бортика и его нормаль;
3. выборка фона со смещением вдоль нормали (преломление), по каналу на цвет;
4. лёгкое размытие, тонировка цветом палитры, блик и свечение края.

Для подвижных окон (диалоги) — ScreenBackdrop: размытый снимок всего экрана,
из которого рисуется кусок под текущим положением окна.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath

LUMA = np.array([0.299, 0.587, 0.114], dtype=np.float32)


# ---------------------------------------------------------------- QImage ↔ numpy

def qimage_to_rgba(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=bpl * h).reshape(h, bpl)
    return buf[:, : w * 4].reshape(h, w, 4).copy()


def rgba_to_qimage(arr: np.ndarray) -> QImage:
    arr = np.ascontiguousarray(arr, dtype=np.uint8)
    h, w = arr.shape[:2]
    img = QImage(arr.data, w, h, w * 4, QImage.Format.Format_RGBA8888)
    return img.copy()  # отвязываемся от буфера numpy


def _blur(arr: np.ndarray, radius: float, downscale: int = 2) -> np.ndarray:
    """Гауссово размытие float-массива [H,W] или [H,W,C] через PIL (быстро даже на 4K)."""
    h, w = arr.shape[:2]
    if radius <= 0.3:
        return arr
    chans = [arr] if arr.ndim == 2 else [arr[..., i] for i in range(arr.shape[2])]
    out = []
    for c in chans:
        im = Image.fromarray(np.clip(c * 255, 0, 255).astype(np.uint8), "L")
        if downscale > 1 and min(w, h) > 64 and radius > 2 * downscale:
            small = im.resize((max(1, w // downscale), max(1, h // downscale)), Image.Resampling.BILINEAR)
            small = small.filter(ImageFilter.GaussianBlur(radius / downscale))
            im = small.resize((w, h), Image.Resampling.BILINEAR)
        else:
            im = im.filter(ImageFilter.GaussianBlur(radius))
        out.append(np.asarray(im, dtype=np.float32) / 255.0)
    return out[0] if arr.ndim == 2 else np.stack(out, axis=-1)


def _saturate(rgb: np.ndarray, k: float) -> np.ndarray:
    grey = (rgb @ LUMA)[..., None]
    return np.clip(grey + (rgb - grey) * k, 0, 1)


# ---------------------------------------------------------------- поле расстояний

def _smooth3(a: np.ndarray) -> np.ndarray:
    """Сепарабельный фильтр [1 2 1]/4 по обеим осям (Pillow не размывает float-картинки)."""
    p = np.pad(a, 1, mode="edge")
    a = (p[:, :-2] + 2 * p[:, 1:-1] + p[:, 2:]) / 4
    return (a[:-2] + 2 * a[1:-1] + a[2:]) / 4


def inner_distance(mask: np.ndarray, limit: float) -> np.ndarray:
    """Расстояние (в пикселях) от точек внутри формы до её края, обрезанное сверху limit.

    Шамферное приближение (шаги 1 и √2), посчитанное на половинном разрешении и
    сглаженное: для бортика стекла этого достаточно, а в numpy это ~10 мс.
    """
    h, w = mask.shape
    half = max(1, min(h, w) // 2) > 32
    m = mask
    if half:
        m = np.asarray(Image.fromarray((mask * 255).astype(np.uint8), "L")
                       .resize((w // 2, h // 2), Image.Resampling.BILINEAR), np.float32) / 255.0
    scale = 2.0 if half else 1.0
    lim = limit / scale + 2
    # Сантипиксельная стартовая точка: полупрозрачный край маски уже «внутри» на долю пикселя.
    d = np.where(m > 0.5, lim, np.clip(m * 2 - 0.5, 0, 0.5)).astype(np.float32)
    r2 = np.float32(np.sqrt(2))
    for _ in range(int(np.ceil(lim))):
        nd = d.copy()
        np.minimum(nd[1:, :], d[:-1, :] + 1, out=nd[1:, :])
        np.minimum(nd[:-1, :], d[1:, :] + 1, out=nd[:-1, :])
        np.minimum(nd[:, 1:], d[:, :-1] + 1, out=nd[:, 1:])
        np.minimum(nd[:, :-1], d[:, 1:] + 1, out=nd[:, :-1])
        np.minimum(nd[1:, 1:], d[:-1, :-1] + r2, out=nd[1:, 1:])
        np.minimum(nd[:-1, :-1], d[1:, 1:] + r2, out=nd[:-1, :-1])
        np.minimum(nd[1:, :-1], d[:-1, 1:] + r2, out=nd[1:, :-1])
        np.minimum(nd[:-1, 1:], d[1:, :-1] + r2, out=nd[:-1, 1:])
        if np.array_equal(nd, d):
            break
        d = nd
    d = np.minimum(d, lim) * scale
    if half:
        d = np.asarray(Image.fromarray(d, "F").resize((w, h), Image.Resampling.BILINEAR), np.float32)
    # Лёгкое сглаживание убирает «восьмиугольные» грани шамфера.
    for _ in range(2):
        d = _smooth3(d)
    return np.where(mask > 0.02, np.minimum(d, limit), 0).astype(np.float32)


# ---------------------------------------------------------------- стили

@dataclass(frozen=True)
class GlassStyle:
    title: str
    blur: float  # радиус размытия фона, логические px
    saturation: float  # «вибрантность» — сколько цвета возвращаем фону
    bevel: float  # ширина скруглённого бортика, px
    refraction: float  # сдвиг выборки у самого края, px
    aberration: float  # разнос каналов R/B относительно G
    tint_min: float  # плотность тонировки на тёмном фоне
    tint_max: float  # … и на светлом
    grain: float  # зерно (Acrylic), 0 — нет
    adaptive_ink: bool  # тёмный текст на светлом фоне, как в iOS


STYLES: dict[str, GlassStyle] = {
    "liquid": GlassStyle("Жидкое стекло (как на iPhone)", blur=5, saturation=1.35, bevel=20, refraction=16,
                         aberration=0.45, tint_min=0.14, tint_max=0.32, grain=0.0, adaptive_ink=True),
    "frosted": GlassStyle("Матовое стекло (как в Windows)", blur=26, saturation=1.6, bevel=12, refraction=5,
                          aberration=0.2, tint_min=0.42, tint_max=0.72, grain=0.022, adaptive_ink=False),
}
DEFAULT_STYLE = "liquid"


@dataclass
class GlassResult:
    image: QImage
    mean_lum: float  # средняя яркость фона под стеклом (до тонировки)
    dark_ink: bool  # рисовать текст тёмным


@dataclass
class GlassGeometry:
    """Всё, что зависит только от формы: кэшируется, пока форма та же (например, 8 секторов)."""

    alpha: np.ndarray  # [H,W] прозрачность формы
    inside: np.ndarray  # [H,W] bool
    taps: list[np.ndarray]  # плоские индексы выборки фона для R, G, B (преломление + аберрация)
    light: np.ndarray  # [H,W,1] блик + свечение бортика
    shade: np.ndarray  # [H,W,1] множитель тени на внутренней стороне бортика


def glass_geometry(mask: np.ndarray, style: GlassStyle, dpr: float = 1.0,
                   light_dir: tuple[float, float] = (-0.55, -0.83), bevel: float | None = None) -> GlassGeometry:
    h, w = mask.shape
    # Бортик: круглый профиль высоты h(t) = sqrt(1 - (1 - t)^2), t — доля ширины бортика.
    B = (bevel or style.bevel) * dpr
    d = inner_distance(mask, B)
    t = np.clip(d / B, 0, 1)
    height = np.sqrt(np.clip(1 - (1 - t) ** 2, 0, 1))
    gy, gx = np.gradient(d)
    gn = np.sqrt(gx * gx + gy * gy) + 1e-6
    rim_zone = (t < 1).astype(np.float32)
    nx, ny = gx / gn * rim_zone, gy / gn * rim_zone  # нормаль внутрь формы

    # Преломление: у края выборка берётся снаружи — картинка «затягивается» в бортик.
    bend = (1 - height) ** 1.25 * style.refraction * dpr
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    taps = []
    for k in (1 + style.aberration, 1.0, 1 - style.aberration):
        sx = np.clip(np.rint(xx - nx * bend * k), 0, w - 1).astype(np.int32)
        sy = np.clip(np.rint(yy - ny * bend * k), 0, h - 1).astype(np.int32)
        taps.append((sy * w + sx).ravel())

    # Свет: тонкий блик у самой кромки (сильнее со стороны света и чуть — с противоположной),
    # мягкое свечение бортика и едва заметная тень на внутренней стороне.
    lx, ly = light_dir
    facing = -(nx * lx + ny * ly)  # нормаль наружу · свет
    edge = np.exp(-d / (1.3 * dpr)) * (mask > 0.02)
    spec = edge * (0.30 + 0.55 * np.clip(facing, 0, 1) + 0.30 * np.clip(-facing, 0, 1))
    glow = (1 - height) * 0.10 * rim_zone
    shade = 1 - np.clip(-facing, 0, 1) * (1 - height) * 0.10
    return GlassGeometry(np.clip(mask, 0, 1), mask > 0.5, taps,
                         (spec + glow).astype(np.float32)[..., None], shade.astype(np.float32)[..., None])


def shade_glass(backdrop: QImage | None, geo: GlassGeometry, style: GlassStyle, palette,
                dpr: float = 1.0) -> GlassResult:
    """Освещение и тонировка конкретного фона по готовой геометрии."""
    h, w = geo.alpha.shape
    if backdrop is not None and (backdrop.width(), backdrop.height()) != (w, h):
        backdrop = backdrop.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
    if backdrop is not None:
        rgb = qimage_to_rgba(backdrop)[..., :3].astype(np.float32) / 255.0
    else:
        y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
        rgb = np.broadcast_to(0.20 + 0.08 * (1 - y) * np.ones((1, w, 3), np.float32), (h, w, 3)).copy()

    mean_lum = float((rgb @ LUMA)[geo.inside].mean()) if geo.inside.any() else 0.3
    dark_ink = style.adaptive_ink and mean_lum > 0.62

    base = _saturate(_blur(rgb, style.blur * dpr, downscale=3), style.saturation)
    flat = base.reshape(-1, 3)
    out = np.stack([np.take(flat[:, ch], geo.taps[ch]) for ch in range(3)], axis=-1).reshape(h, w, 3)

    # Тонировка цветом палитры. На светлом фоне при тёмном тексте — светлая «изморозь».
    if dark_ink:
        frost = np.clip(np.array(palette.accent, np.float32) / 255 * 0.25 + 0.75, 0, 1)
        out = out * 0.70 + frost * 0.30
    else:
        a = float(np.clip(style.tint_min + (mean_lum - 0.15) * 0.55, style.tint_min, style.tint_max))
        local = np.clip((out @ LUMA - 0.55) * 0.5, 0, 0.22)[..., None]  # светлые пятна гасим сильнее
        out = out * (1 - a - local) + np.array(palette.tint, np.float32) * (a + local)

    out = (out + geo.light) * geo.shade
    if style.grain:
        out = out + np.random.default_rng(7).normal(0, style.grain, (h, w, 1)).astype(np.float32)

    rgba = np.concatenate([np.clip(out, 0, 1), geo.alpha[..., None]], axis=-1)
    return GlassResult(rgba_to_qimage((rgba * 255).astype(np.uint8)), mean_lum, dark_ink)


def render_glass(backdrop: QImage | None, mask: np.ndarray, *, dpr: float = 1.0, style: GlassStyle | None = None,
                 palette=None, light_dir: tuple[float, float] = (-0.55, -0.83),
                 bevel: float | None = None) -> GlassResult:
    """Стекло формы mask (float [H,W] 0..1, физические пиксели) поверх снимка backdrop."""
    from dragshift.ui import theme

    style = style or STYLES[DEFAULT_STYLE]
    geo = glass_geometry(mask, style, dpr, light_dir, bevel)
    return shade_glass(backdrop, geo, style, palette or theme.current(), dpr)


def render_liquid_glass(backdrop: QImage | None, mask: np.ndarray, **kw) -> QImage:
    """Совместимость: только картинка стекла."""
    return render_glass(backdrop, mask, **kw).image


def path_mask(path: QPainterPath, size_px: tuple[int, int], dpr: float) -> np.ndarray:
    """Растеризует путь (логические координаты) в float-маску физического размера."""
    w, h = size_px
    img = QImage(w, h, QImage.Format.Format_Grayscale8)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(dpr, dpr)
    p.fillPath(path, QColor(255, 255, 255))
    p.end()
    bpl = img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=bpl * h).reshape(h, bpl)[:, :w]
    return buf.astype(np.float32) / 255.0


class LiquidGlass:
    """Снимок фона + кэш геометрии формы; перерисовывает стекло при смене формы или фона."""

    def __init__(self) -> None:
        self.backdrop: QImage | None = None
        self.image: QImage | None = None
        self.enabled = True
        self.style_key = DEFAULT_STYLE
        self.dark_ink = False
        self.mean_lum = 0.3
        self._geo_cache: dict = {}

    def capture(self, global_rect: QRect) -> None:
        self.backdrop = grab_region(global_rect) if self.enabled else None

    def render(self, path: QPainterPath, logical_size: tuple[int, int], dpr: float, cache_key=None,
               bevel: float | None = None) -> QImage:
        from dragshift.ui import theme

        # Не выше 1.5×: на 4K-экранах (2×) экономим время, а кромка остаётся резкой.
        scale = min(dpr, 1.5)
        w, h = round(logical_size[0] * scale), round(logical_size[1] * scale)
        style = STYLES.get(self.style_key, STYLES[DEFAULT_STYLE])
        key = (cache_key, w, h, self.style_key, bevel) if cache_key is not None else None
        geo = self._geo_cache.get(key) if key else None
        if geo is None:
            geo = glass_geometry(path_mask(path, (w, h), scale), style, scale, bevel=bevel)
            if key:
                self._geo_cache[key] = geo
        res = shade_glass(self.backdrop, geo, style, theme.current(), scale)
        self.image, self.dark_ink, self.mean_lum = res.image, res.dark_ink, res.mean_lum
        self.image.setDevicePixelRatio(scale)
        return self.image


# ---------------------------------------------------------------- захват экрана

def grab_region(rect: QRect) -> QImage | None:
    """Снимок прямоугольника экрана в глобальных логических координатах (в физических пикселях)."""
    screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
    if screen is None:
        return None
    geo = screen.geometry()
    pm = screen.grabWindow(0, rect.x() - geo.x(), rect.y() - geo.y(), rect.width(), rect.height())
    if pm.isNull() or pm.width() == 0:
        return None
    img = pm.toImage()
    img.setDevicePixelRatio(1.0)
    return img


# ---------------------------------------------------------------- фон для подвижных окон

class ScreenBackdrop:
    """Размытый снимок всего экрана; рисует фрагмент под окном в его текущем положении."""

    def __init__(self) -> None:
        self.image: QImage | None = None
        self.screen_geo = QRect()
        self.mean_lum = 0.3

    def capture(self, at: QPoint, blur: float = 28.0, grain: float = 0.0) -> None:
        screen = QGuiApplication.screenAt(at) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        pm = screen.grabWindow(0)
        if pm.isNull():
            return
        self.screen_geo = screen.geometry()
        img = pm.toImage()
        # Достаточно 1/4 разрешения — после сильного размытия деталей всё равно нет.
        small = img.scaled(max(1, img.width() // 4), max(1, img.height() // 4),
                           Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        rgb = qimage_to_rgba(small)[..., :3].astype(np.float32) / 255.0
        rgb = _saturate(_blur(rgb, blur / 4 * screen.devicePixelRatio(), downscale=1), 1.4)
        self.mean_lum = float((rgb @ LUMA).mean())
        alpha = np.ones(rgb.shape[:2] + (1,), np.float32)
        self.image = rgba_to_qimage((np.concatenate([rgb, alpha], -1) * 255).astype(np.uint8))

    def draw(self, painter: QPainter, target: QRectF, global_top_left: QPoint) -> bool:
        if self.image is None or self.screen_geo.isEmpty():
            return False
        sx = self.image.width() / self.screen_geo.width()
        sy = self.image.height() / self.screen_geo.height()
        src = QRectF(
            (global_top_left.x() - self.screen_geo.x() + target.x()) * sx,
            (global_top_left.y() - self.screen_geo.y() + target.y()) * sy,
            target.width() * sx,
            target.height() * sy,
        )
        painter.drawImage(target, self.image, src)
        return True
