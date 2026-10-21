"""Палитра, шрифты и QSS для тёмного стеклянного интерфейса."""

from __future__ import annotations

import sys
from dataclasses import dataclass

from PySide6.QtGui import QColor, QFont



@dataclass(frozen=True)
class Palette:
    title: str
    tint: tuple[float, float, float]  # цвет, которым «подкрашивается» стекло (0..1)
    panel: tuple[int, int, int]  # фон окон инструментов
    accent: tuple[int, int, int]  # подсветка сектора, ползунки, главные кнопки
    accent_2: tuple[int, int, int]  # второй цвет градиентов


PALETTES: dict[str, Palette] = {
    "violet": Palette("Фиолетовый", (0.15, 0.07, 0.26), (34, 20, 54), (176, 128, 255), (236, 120, 255)),
    "indigo": Palette("Сине-фиолетовый", (0.09, 0.08, 0.27), (24, 22, 62), (130, 136, 255), (190, 120, 255)),
    "blue": Palette("Синий", (0.04, 0.10, 0.27), (14, 28, 60), (90, 160, 255), (120, 210, 255)),
    "teal": Palette("Бирюзовый", (0.02, 0.15, 0.18), (10, 38, 46), (64, 214, 200), (110, 170, 255)),
    "rose": Palette("Розовый", (0.22, 0.06, 0.16), (54, 16, 40), (255, 120, 180), (190, 130, 255)),
    "graphite": Palette("Графит (без цвета)", (0.055, 0.062, 0.085), (18, 20, 27), (124, 156, 255), (178, 132, 255)),
}
DEFAULT_PALETTE = "violet"
glass_style = "liquid"  # текущий стиль стекла (liquid / frosted), ставит приложение

ACCENT = QColor(124, 156, 255)
ACCENT_2 = QColor(178, 132, 255)
PANEL = QColor(18, 20, 27)
_current = PALETTES["graphite"]


def current() -> Palette:
    return _current


def set_palette(key: str) -> Palette:
    """Меняет цвета всего интерфейса; виджеты берут их из модуля при отрисовке."""
    global _current, ACCENT, ACCENT_2, PANEL
    _current = PALETTES.get(key, PALETTES[DEFAULT_PALETTE])
    ACCENT, ACCENT_2, PANEL = QColor(*_current.accent), QColor(*_current.accent_2), QColor(*_current.panel)
    return _current


def _rgb(c: tuple[int, int, int]) -> str:
    return ",".join(str(v) for v in c)


def _lighter(c: tuple[int, int, int], k: float = 0.25) -> tuple[int, int, int]:
    return tuple(round(v + (255 - v) * k) for v in c)


def stylesheet() -> str:
    """QSS с цветами текущей палитры."""
    a, b = _current.accent, _current.accent_2
    return (STYLESHEET.replace("124,156,255", _rgb(a)).replace("178,132,255", _rgb(b))
            .replace("150,175,255", _rgb(_lighter(a))).replace("160,185,255", _rgb(_lighter(a)))
            .replace("140,170,255", _rgb(_lighter(a, 0.15))).replace("190,150,255", _rgb(_lighter(b, 0.15)))
            .replace("235,240,255", _rgb(_lighter(a, 0.85))))
TEXT = QColor(255, 255, 255)
TEXT_DIM = QColor(255, 255, 255, 150)
TEXT_FAINT = QColor(255, 255, 255, 90)
DANGER = QColor(255, 107, 107)
SUCCESS = QColor(110, 231, 160)

UI_FAMILY = "Segoe UI Variable Text" if sys.platform == "win32" else (
    "SF Pro Text" if sys.platform == "darwin" else "Inter")
SYMBOL_FAMILY = "Segoe UI Symbol" if sys.platform == "win32" else UI_FAMILY


def font(px: float, weight: QFont.Weight = QFont.Weight.Normal, family: str = UI_FAMILY, spacing: float = 0) -> QFont:
    f = QFont(family)
    f.setStyleHint(QFont.StyleHint.SansSerif)
    f.setPixelSize(max(1, round(px)))
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


# Глифы для секторов инструментов (Segoe UI Symbol / системные шрифты).
TOOL_GLYPHS = {
    "compress": "⇲", "resize": "⤢", "crop": "⌗", "edit": "◐", "annotate": "✎",
    "redact": "▦", "add_bg": "▣", "metadata": "ⓘ",
    "pdf_compress": "⇲", "pdf_split": "✂", "pdf_rotate": "↻", "pdf_merge": "⧉",
    "pdf_protect": "⚿", "pdf_metadata": "ⓘ",
}

STYLESHEET = f"""
* {{
    font-family: "{UI_FAMILY}";
    font-size: 13px;
    color: rgba(255,255,255,0.92);
}}
QInputDialog, QMessageBox {{ background: rgb(28,30,38); }}
QLabel#title {{ font-size: 15px; font-weight: 600; color: white; }}
QLabel#section {{ font-size: 10.5px; font-weight: 700; letter-spacing: 1.2px; color: rgba(255,255,255,0.45); }}
QLabel#dim {{ color: rgba(255,255,255,0.55); }}
QLabel#stat {{ font-size: 13px; font-weight: 600; color: white; }}
QLabel#good {{ color: rgb(110,231,160); font-weight: 600; }}
QLabel#warn {{ color: rgb(255,180,107); font-weight: 600; }}

QPushButton {{
    background: rgba(255,255,255,0.08);
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 9px;
    padding: 7px 14px;
    min-height: 18px;
}}
QPushButton:hover {{ background: rgba(255,255,255,0.15); border-color: rgba(255,255,255,0.22); }}
QPushButton:pressed {{ background: rgba(255,255,255,0.05); }}
QPushButton:checked {{
    background: rgba(124,156,255,0.32);
    border-color: rgba(150,175,255,0.65);
    color: white;
}}
QPushButton:disabled {{ color: rgba(255,255,255,0.3); }}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(124,156,255,0.95), stop:1 rgba(178,132,255,0.95));
    border: 1px solid rgba(255,255,255,0.35);
    color: white; font-weight: 600;
}}
QPushButton#primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgb(140,170,255), stop:1 rgb(190,150,255));
}}
QPushButton#danger {{ background: rgba(255,107,107,0.18); border-color: rgba(255,107,107,0.45); }}
QPushButton#danger:hover {{ background: rgba(255,107,107,0.32); }}
QPushButton#chip {{ padding: 5px 10px; border-radius: 8px; font-size: 12px; }}
QPushButton#close {{
    background: transparent; border: none; font-size: 15px; padding: 2px 8px; color: rgba(255,255,255,0.6);
}}
QPushButton#close:hover {{ color: white; background: rgba(255,255,255,0.12); }}

QSlider::groove:horizontal {{ height: 4px; background: rgba(255,255,255,0.14); border-radius: 2px; }}
QSlider::sub-page:horizontal {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 rgb(124,156,255), stop:1 rgb(178,132,255));
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: white; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px;
    border: 1px solid rgba(0,0,0,0.25);
}}
QSlider::handle:horizontal:hover {{ background: rgb(235,240,255); }}

QComboBox, QSpinBox, QLineEdit, QDoubleSpinBox {{
    background: rgba(255,255,255,0.07);
    border: 1px solid rgba(255,255,255,0.14);
    border-radius: 8px;
    padding: 5px 9px;
    selection-background-color: rgba(124,156,255,0.6);
}}
QComboBox:hover, QSpinBox:hover, QLineEdit:hover {{ border-color: rgba(255,255,255,0.28); }}
QLineEdit:focus, QSpinBox:focus {{ border-color: rgba(124,156,255,0.8); }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: rgb(32,34,42); border: 1px solid rgba(255,255,255,0.15);
    selection-background-color: rgba(124,156,255,0.45); outline: none; padding: 4px;
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid rgba(255,255,255,0.35); background: rgba(255,255,255,0.06);
}}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: rgb(124,156,255); border-color: rgb(160,185,255);
}}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,0.22); border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QToolTip {{ background: rgb(30,32,40); color: white; border: 1px solid rgba(255,255,255,0.2); padding: 4px; }}
QMenu {{
    background: rgb(28,30,38); border: 1px solid rgba(255,255,255,0.14); border-radius: 10px; padding: 6px;
}}
QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: rgba(124,156,255,0.35); }}
QMenu::separator {{ height: 1px; background: rgba(255,255,255,0.1); margin: 5px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; }}
"""
