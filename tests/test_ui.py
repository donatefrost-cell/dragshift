from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, QRectF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QPainterPath
from PySide6.QtWidgets import QApplication, QDialog

from dragshift.filetypes import Kind, Mode
from dragshift.hooks.input_monitor import DragTriggerLogic, NullBackend


@pytest.fixture(scope="module")
def qapp():
    from dragshift.ui import theme

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(theme.STYLESHEET)
    return app


@pytest.fixture
def ctx():
    from dragshift.ui.dialogs import ToolContext

    return ToolContext(folder_for=lambda p: p.parent)


# ---------------------------------------------------------------- детектор

def test_trigger_requires_drag_and_key_edge():
    logic = DragTriggerLogic(threshold=10)
    assert not logic.step(False, False, (0, 0)).trigger
    assert not logic.step(True, False, (0, 0)).trigger  # нажали ЛКМ
    assert not logic.step(True, True, (3, 0)).trigger  # Shift, но мышь почти не двигалась — это клик
    logic.step(True, False, (3, 0))
    logic.step(True, False, (40, 0))  # пошло перетаскивание
    ev = logic.step(True, True, (42, 0))
    assert ev.trigger and not ev.toggle
    logic.menu_open = True
    assert not logic.step(True, True, (44, 0)).toggle  # Shift всё ещё держат — не фронт
    logic.step(True, False, (44, 0))
    assert logic.step(True, True, (44, 0)).toggle  # повторное нажатие — смена режима
    assert logic.step(False, False, (44, 0)).release


def test_shift_held_before_drag_does_not_trigger():
    logic = DragTriggerLogic()
    logic.step(False, True, (0, 0))
    logic.step(True, True, (0, 0))
    assert not logic.step(True, True, (50, 50)).trigger


# ---------------------------------------------------------------- геометрия меню

def test_hit_test_sectors():
    from dragshift.ui.pie_menu import R_IN, R_OUT, hit_test

    mid = (R_IN + R_OUT) / 2
    assert hit_test(0, 0, 8) == -1
    assert hit_test(0, -mid, 8) == 0  # верх
    assert hit_test(mid, 0, 8) == 2  # право — 90° по часовой
    assert hit_test(0, mid, 8) == 4
    assert hit_test(-mid, 0, 8) == 6
    assert hit_test(0, -(R_OUT + 200), 8) is None


def test_glass_render_shapes_and_alpha(qapp):
    from dragshift.ui.glass import path_mask, render_liquid_glass

    path = QPainterPath()
    path.addEllipse(QPointF(50, 50), 40, 40)
    mask = path_mask(path, (100, 100), 1.0)
    img = render_liquid_glass(None, mask)
    assert (img.width(), img.height()) == (100, 100)
    assert img.pixelColor(50, 50).alpha() == 255
    assert img.pixelColor(2, 2).alpha() == 0


# ---------------------------------------------------------------- радиальное меню и drop

def _mime(paths):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return m


def test_pie_drop_forces_copy_and_emits_action(qapp, photo):
    from dragshift.ui.pie_menu import R_IN, R_OUT, SIZE, PieMenu

    pie = PieMenu(glass_enabled=False)
    pie.open_for_drag(QPoint(500, 500))
    assert pie.waiting
    mime = _mime([photo])
    top = QPointF(SIZE / 2, SIZE / 2 - (R_IN + R_OUT) / 2)  # верхний сектор: PNG
    enter = QDragEnterEvent(top.toPoint(), Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, mime,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
    enter.setDropAction(Qt.DropAction.MoveAction)  # Shift в Проводнике = перемещение
    pie.dragEnterEvent(enter)
    assert enter.isAccepted()
    assert enter.dropAction() == Qt.DropAction.CopyAction
    assert pie.kind is Kind.IMAGE and not pie.waiting

    chosen = []
    pie.action_chosen.connect(lambda a, p: chosen.append((a.key, p)))
    drop = QDropEvent(top, Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, mime,
                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
    pie.dropEvent(drop)
    assert drop.dropAction() == Qt.DropAction.CopyAction
    qapp.processEvents()
    assert chosen == [("png", [photo])]
    assert not pie.isVisible()


def test_pie_toggle_modes(qapp, photo, markdown_file):
    from dragshift.ui.pie_menu import PieMenu

    pie = PieMenu(glass_enabled=False)
    pie.open_for_files([photo], QPoint(400, 400))
    assert pie.mode is Mode.CONVERT and len(pie.actions) == 10
    pie.toggle_mode()
    assert pie.mode is Mode.TOOLS and pie.actions[0].key == "compress"
    pie.dismiss()
    pie.open_for_files([markdown_file], QPoint(400, 400))
    pie.toggle_mode()  # у документов нет инструментов
    assert pie.mode is Mode.CONVERT and pie.flash_text
    pie.grab()  # отрисовка не падает
    pie.dismiss()


# ---------------------------------------------------------------- диалоги

def _accept(dlg) -> Path:
    assert dlg.result() == QDialog.DialogCode.Accepted, "диалог не принят"
    assert dlg.job and dlg.job.outputs
    out = dlg.job.outputs[0]
    assert out.exists()
    return out


def test_compress_dialog(qapp, ctx, photo):
    from dragshift.ui.dialogs.compress import CompressDialog

    d = CompressDialog([photo], ctx)
    import time

    deadline = time.time() + 10
    while d.estimate is None and time.time() < deadline:
        qapp.processEvents()
    assert d.estimate is not None and "→" in d.stats.text()
    d._save()
    out = _accept(d)
    assert out.name == "photo сжато.jpg"


def test_crop_dialog(qapp, ctx, photo):
    from dragshift.ui.dialogs.crop import CropDialog

    d = CropDialog([photo], ctx)
    d.ratio.buttons["1:1"].click()
    d._rotate(1)
    d.canvas.crop = QRectF(10, 10, 100, 100)
    d._apply()
    from PIL import Image

    with Image.open(_accept(d)) as im:
        assert im.size == (100, 100)


def test_crop_resize_rect_keeps_ratio():
    from dragshift.ui.dialogs.crop import resize_rect

    bounds = QRectF(0, 0, 400, 300)
    r = resize_rect(QRectF(100, 100, 100, 100), "br", QPointF(80, 10), 1.0, bounds)
    assert abs(r.width() - r.height()) < 0.01 and bounds.contains(r)
    moved = resize_rect(QRectF(0, 0, 100, 100), "move", QPointF(-50, 900), None, bounds)
    assert moved.top() == 200 and moved.left() == 0


def test_edit_dialog(qapp, ctx, photo):
    from dragshift.ui.dialogs.edit import EditDialog

    d = EditDialog([photo], ctx)
    d.sliders["brightness"].setValue(40)
    d._auto()
    d.bw_button.click()
    d._turn(1)
    d._save()
    assert _accept(d).name == "photo изменено.jpg"


def test_metadata_dialog_strips(qapp, ctx, photo):
    from dragshift.ui.dialogs.metadata import MetadataDialog

    d = MetadataDialog([photo], ctx)
    d.show_all.setChecked(True)
    d._strip()
    assert _accept(d).name == "photo без метаданных.jpg"


def test_resize_annotate_redact_addbg(qapp, ctx, photo, transparent_png):
    from PySide6.QtGui import QColor

    from dragshift.ui.dialogs.add_bg import AddBgDialog
    from dragshift.ui.dialogs.annotate import AnnotateDialog, Shape
    from dragshift.ui.dialogs.redact import RedactDialog
    from dragshift.ui.dialogs.resize import ResizeDialog

    r = ResizeDialog([photo], ctx)
    r.percent.setValue(50)
    r._save()
    from PIL import Image

    with Image.open(_accept(r)) as im:
        assert im.size == (160, 120)

    a = AnnotateDialog([photo], ctx)
    a.canvas.shapes.append(Shape("arrow", QColor("red"), 4, [QPointF(10, 10), QPointF(100, 80)]))
    a.canvas.shapes.append(Shape("marker", QColor("yellow"), 4, [QPointF(10, 100), QPointF(50, 120)]))
    a.canvas.grab()
    a._save()
    assert _accept(a).name == "photo с пометками.jpg"

    red = RedactDialog([photo], ctx)
    red.add_region(QRectF(0, 0, 50, 50))
    red._save()
    _accept(red)

    bg = AddBgDialog([transparent_png], ctx)
    bg.style_sel.buttons["blur"].click()
    bg._render()
    bg._save()
    assert _accept(bg).suffix == ".png"


def test_pdf_dialogs(qapp, ctx, pdf3, photo):
    from dragshift.ui.dialogs import pdf_tools as pt

    c = pt.PdfCompressDialog([pdf3], ctx)
    c._save()
    _accept(c)

    s = pt.PdfSplitDialog([pdf3], ctx)
    s._save()
    assert _accept(s).is_dir()

    r = pt.PdfRotateDialog([pdf3], ctx)
    r.angle.buttons["180"].click()
    r._save()
    _accept(r)

    m = pt.PdfMergeDialog([pdf3, photo], ctx)
    assert len(m.ordered()) == 2
    m._save()
    _accept(m)

    p = pt.PdfProtectDialog([pdf3], ctx)
    p.pw.setText("a")
    p.pw2.setText("b")
    p._save()
    assert p.result() != QDialog.DialogCode.Accepted and p.error.text()
    p.pw2.setText("a")
    p._save()
    _accept(p)

    md = pt.PdfMetadataDialog([pdf3], ctx)
    md.fields["title"].setText("T")
    md._save()
    _accept(md)


def test_toast_and_undo(qapp, tmp_path):
    from dragshift.core.jobs import JobResult
    from dragshift.ui.toast import Toast

    f = tmp_path / "out.txt"
    f.write_text("x")
    t = Toast(glass_enabled=False)
    t.show_result(JobResult(outputs=[f], input_bytes=1000, title="Converted"))
    assert "→" in t.summary.text()
    t._undo()
    assert not f.exists()
    t.show_error("Oops", "bad")


def test_app_wires_up(qapp, tmp_path, monkeypatch):
    from dragshift import app as app_mod
    from dragshift.config import Settings

    s = Settings.load(tmp_path / "s.json")
    monkeypatch.setattr(app_mod, "DragShiftDetector", lambda key: _FakeDetector())
    ds = app_mod.DragShiftApp(qapp, s)
    ds._set_trigger("ctrl")
    assert Settings.load(tmp_path / "s.json").trigger_key == "ctrl"
    assert ds.pie.trigger_label == "Ctrl"
    assert app_mod.make_icon().availableSizes()


class _FakeDetector:
    def __init__(self):
        from PySide6.QtCore import QObject, Signal

        class S(QObject):
            triggered = Signal(object)
            toggled = Signal()
            released = Signal()
            escaped = Signal()

        self._s = S()
        self.triggered, self.toggled = self._s.triggered, self._s.toggled
        self.released, self.escaped = self._s.released, self._s.escaped
        self.backend = NullBackend()
        self.trigger_key = "shift"

    def set_menu_open(self, v):
        pass

    def start(self):
        pass

    def stop(self):
        pass
