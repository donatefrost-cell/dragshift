"""«Заменить оригинал»: результат встаёт на место исходника, оригинал — в резерв, «Отменить» его возвращает."""

import os
import time

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QApplication, QDialog

from dragshift.core import backups


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def ctx():
    from dragshift.ui.dialogs import ToolContext

    return ToolContext(folder_for=lambda p: p.parent)


@pytest.fixture(autouse=True)
def backup_root(tmp_path, monkeypatch):
    root = tmp_path / "_backups"
    monkeypatch.setattr(backups, "backups_dir", lambda: root)
    return root


def _files(folder):
    return sorted(p.name for p in folder.iterdir() if p.is_file())


def test_replace_in_place_and_undo(qapp, ctx, photo, backup_root):
    from dragshift.ui.dialogs.redact import RedactDialog
    from dragshift.ui.toast import Toast

    before = photo.read_bytes()
    d = RedactDialog([photo], ctx)
    d.add_region(QRectF(0, 0, 80, 80))
    d._save_as(True, d._save)
    assert d.result() == QDialog.DialogCode.Accepted
    assert d.job.outputs == [photo]  # результат лёг на место оригинала
    assert photo.read_bytes() != before
    assert _files(photo.parent) == ["photo.jpg"]  # ни копий, ни временных файлов
    [rep] = d.job.replaced
    assert rep.backup.read_bytes() == before
    assert "оригинал заменён" in d.job.title

    t = Toast(glass_enabled=False)
    t.show_result(d.job)
    t._undo()
    assert photo.read_bytes() == before


def test_replace_with_format_change(qapp, ctx, transparent_png):
    from dragshift.ui.dialogs.compress import CompressDialog

    d = CompressDialog([transparent_png], ctx)
    d._save_as(True, d._save)
    [out] = d.job.outputs
    assert out.name == "logo.webp" and out.exists()
    assert not transparent_png.exists()  # PNG ушёл в резерв, рядом остался только WEBP
    backups.restore(d.job.replaced[0])
    assert transparent_png.exists() and not out.exists()


def test_copy_mode_keeps_original(qapp, ctx, photo):
    from dragshift.ui.dialogs.edit import EditDialog

    before = photo.read_bytes()
    d = EditDialog([photo], ctx)
    d.sliders["brightness"].setValue(30)
    d._save_as(False, d._save)
    assert photo.read_bytes() == before
    assert d.job.outputs[0].name == "photo изменено.jpg" and not d.job.replaced


def test_failed_save_leaves_original_and_no_temp(qapp, ctx, photo, monkeypatch):
    from dragshift.ui.dialogs import base
    from dragshift.ui.dialogs.crop import CropDialog

    before = photo.read_bytes()
    monkeypatch.setattr(base.QMessageBox, "warning", lambda *a, **k: None)
    d = CropDialog([photo], ctx)

    def broken():
        tmp = d.dest(photo, "jpg", "обрезано")
        tmp.write_bytes(b"half-written")
        raise OSError("disk full")

    d.replace_original = True
    d.run_safely(broken)
    assert d.result() != QDialog.DialogCode.Accepted
    assert photo.read_bytes() == before
    assert _files(photo.parent) == ["photo.jpg"]


def test_replace_pdf(qapp, ctx, pdf3):
    import pymupdf

    from dragshift.ui.dialogs.pdf_tools import PdfRotateDialog

    d = PdfRotateDialog([pdf3], ctx)
    d._save_as(True, d._save)
    with pymupdf.open(pdf3) as doc:
        assert all(p.rotation == 90 for p in doc)


def test_backup_cleanup(tmp_path):
    root = tmp_path / "b"
    old = root / "old"
    new = root / "new"
    old.mkdir(parents=True)
    new.mkdir()
    past = time.time() - 30 * 86400
    os.utime(old, (past, past))
    assert backups.cleanup(14, root) == 1
    assert not old.exists() and new.exists()


def test_merge_and_split_are_copy_only(qapp, ctx, pdf3):
    from dragshift.ui.dialogs.pdf_tools import PdfMergeDialog, PdfSplitDialog

    for d in (PdfMergeDialog([pdf3], ctx), PdfSplitDialog([pdf3], ctx)):
        assert not hasattr(d, "replace_button")


def test_glass_styles_render(qapp):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath

    from dragshift.ui.glass import STYLES, path_mask, render_glass

    path = QPainterPath()
    path.addEllipse(QPointF(60, 60), 50, 50)
    mask = path_mask(path, (120, 120), 1.0)
    for style in STYLES.values():
        res = render_glass(None, mask, style=style)
        assert res.image.pixelColor(60, 60).alpha() == 255
        assert res.image.pixelColor(2, 2).alpha() == 0


def test_light_background_switches_to_dark_ink(qapp):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QImage, QPainterPath

    from dragshift.ui.glass import STYLES, path_mask, render_glass

    white = QImage(120, 120, QImage.Format.Format_RGB32)
    white.fill(QColor(250, 250, 250))
    black = QImage(120, 120, QImage.Format.Format_RGB32)
    black.fill(QColor(10, 10, 10))
    path = QPainterPath()
    path.addEllipse(QPointF(60, 60), 50, 50)
    mask = path_mask(path, (120, 120), 1.0)
    assert render_glass(white, mask, style=STYLES["liquid"]).dark_ink
    assert not render_glass(black, mask, style=STYLES["liquid"]).dark_ink
    assert not render_glass(white, mask, style=STYLES["frosted"]).dark_ink  # матовое всегда тёмное
