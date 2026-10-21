import os
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def photo(tmp_path) -> Path:
    """JPEG с EXIF (камера, дата, GPS) и градиентом."""
    import numpy as np

    y, x = np.mgrid[0:240, 0:320]
    arr = np.stack([x * 255 // 320, y * 255 // 240, (x + y) % 256], axis=-1).astype("uint8")
    img = Image.fromarray(arr, "RGB")
    exif = Image.Exif()
    exif[0x010F] = "TestMake"
    exif[0x0110] = "TestMake Cam 1"
    exif[0x0132] = "2026:10:21 12:00:00"
    gps = exif.get_ifd(0x8825)
    gps.update({1: "N", 2: (55.0, 45.0, 0.0), 3: "E", 4: (37.0, 37.0, 0.0)})
    path = tmp_path / "photo.jpg"
    img.save(path, "JPEG", quality=95, exif=exif)
    return path


@pytest.fixture
def transparent_png(tmp_path) -> Path:
    img = Image.new("RGBA", (100, 60), (0, 0, 0, 0))
    img.paste((255, 0, 0, 255), (20, 10, 80, 50))
    path = tmp_path / "logo.png"
    img.save(path)
    return path


@pytest.fixture
def pdf3(tmp_path) -> Path:
    import pymupdf

    doc = pymupdf.open()
    for i in range(3):
        page = doc.new_page()
        page.insert_text((72, 72), f"Heading {i + 1}", fontsize=24)
        page.insert_text((72, 120), f"Body text on page {i + 1}", fontsize=11)
    path = tmp_path / "report.pdf"
    doc.save(path)
    doc.close()
    return path


@pytest.fixture
def markdown_file(tmp_path) -> Path:
    path = tmp_path / "notes.md"
    path.write_text(
        "# Заголовок\n\nОбычный текст с **жирным** и *курсивом*.\n\n- пункт один\n- пункт два\n\n```\ncode()\n```\n",
        encoding="utf-8",
    )
    return path
