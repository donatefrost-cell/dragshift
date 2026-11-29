"""Сборка приложения: трей, глобальный детектор, радиальное меню, операции и уведомления."""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QPointF, Qt, QTimer
from PySide6.QtGui import (
    QAction, QActionGroup, QColor, QConicalGradient, QCursor, QGuiApplication, QIcon, QPainter, QPen, QPixmap,
)
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMenu, QSystemTrayIcon

from dragshift import APP_NAME, __version__, autostart
from dragshift.config import Settings, config_dir
from dragshift.core import backups
from dragshift.core.jobs import JobResult, convert
from dragshift.filetypes import Action, Kind, Mode, dominant_kind
from dragshift.hooks.input_monitor import DragShiftDetector
from dragshift.supervisor import ALREADY_RUNNING
from dragshift.ui import theme
from dragshift.ui.dialogs import TOOL_DIALOGS, ToolContext
from dragshift.ui.glass import DEFAULT_STYLE, STYLES
from dragshift.ui.pie_menu import PieMenu
from dragshift.ui.toast import Toast
from dragshift.ui.worker import run_async

TRIGGER_TITLES = {"shift": "Shift", "ctrl": "Ctrl", "alt": "Alt"}


def make_icon() -> QIcon:
    """Иконка трея: стеклянное кольцо из секторов с градиентом."""
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(size / 2, size / 2)
        grad = QConicalGradient(c, 90)
        grad.setColorAt(0.0, QColor(124, 156, 255))
        grad.setColorAt(0.5, QColor(178, 132, 255))
        grad.setColorAt(1.0, QColor(124, 156, 255))
        r = size * 0.46
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawEllipse(c, r, r)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.drawEllipse(c, r * 0.42, r * 0.42)
        pen = QPen(Qt.GlobalColor.transparent, max(1.0, size / 16))
        p.setPen(pen)
        for k in range(4):
            p.save()
            p.translate(c)
            p.rotate(45 + 90 * k)
            p.drawLine(QPointF(0, 0), QPointF(0, -r))
            p.restore()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawEllipse(c, r * 0.22, r * 0.22)
        p.end()
        icon.addPixmap(pm)
    return icon


class DragShiftApp:
    def __init__(self, app: QApplication, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.ctx = ToolContext(folder_for=settings.output_folder_for)
        self.busy = False  # открыт диалог инструмента

        self.pie = PieMenu(glass_enabled=settings.glass_effects)
        self.pie.trigger_label = TRIGGER_TITLES[settings.trigger_key]
        self.pie.action_chosen.connect(self.run_action)
        self.toast = Toast(glass_enabled=settings.glass_effects)
        self._apply_glass_style(settings.glass_style)

        self.detector = DragShiftDetector(settings.trigger_key)
        self.detector.triggered.connect(self._on_trigger)
        self.detector.toggled.connect(self._on_toggle)
        self.detector.released.connect(self.pie.schedule_dismiss)
        self.detector.escaped.connect(self.pie.dismiss)
        self.pie.closed.connect(lambda: self.detector.set_menu_open(False))

        self.tray = QSystemTrayIcon(make_icon(), app)
        self.tray.setToolTip(f"{APP_NAME} — тащите файл и нажмите {TRIGGER_TITLES[settings.trigger_key]}")
        self.tray.activated.connect(self._on_tray_activated)
        self._build_menu()

    def start(self) -> None:
        self.tray.show()
        self.detector.start()
        # Геометрия стекла считается заранее, пока пользователь ничего не тащит.
        QTimer.singleShot(1500, self.pie.warm_up)
        QTimer.singleShot(5000, backups.cleanup)  # резервные копии старше 14 дней
        if self.tray.supportsMessages():
            self.tray.showMessage(APP_NAME, f"Работает в фоне. Тащите файл и нажмите "
                                  f"{TRIGGER_TITLES[self.settings.trigger_key]}.",
                                  QSystemTrayIcon.MessageIcon.Information, 3000)

    def stop(self) -> None:
        self.detector.stop()
        self.tray.hide()

    # ------------------------------------------------------------ меню трея

    def _build_menu(self) -> None:
        menu = QMenu()
        title = menu.addAction(f"{APP_NAME} {__version__}")
        title.setEnabled(False)
        menu.addSeparator()
        menu.addAction("Выбрать файл вручную…", self.pick_files)
        menu.addSeparator()

        folder_menu = menu.addMenu("Папка сохранения")
        group = QActionGroup(folder_menu)
        self.act_beside = QAction("Рядом с оригиналом", folder_menu, checkable=True)
        self.act_folder = QAction("", folder_menu, checkable=True)
        for a in (self.act_beside, self.act_folder):
            group.addAction(a)
            folder_menu.addAction(a)
        self.act_beside.triggered.connect(self._use_beside)
        self.act_folder.triggered.connect(self._choose_folder)
        self._sync_folder_actions()

        key_menu = menu.addMenu("Клавиша-триггер")
        key_group = QActionGroup(key_menu)
        for key, label in TRIGGER_TITLES.items():
            a = QAction(label, key_menu, checkable=True)
            a.setChecked(self.settings.trigger_key == key)
            a.triggered.connect(lambda _=False, k=key: self._set_trigger(k))
            key_group.addAction(a)
            key_menu.addAction(a)

        color_menu = menu.addMenu("Цвет стекла")
        color_group = QActionGroup(color_menu)
        for key, pal in theme.PALETTES.items():
            a = QAction(pal.title, color_menu, checkable=True)
            a.setIcon(self._swatch(pal))
            a.setChecked(self.settings.palette == key)
            a.triggered.connect(lambda _=False, k=key: self._set_palette(k))
            color_group.addAction(a)
            color_menu.addAction(a)

        style_menu = menu.addMenu("Стиль стекла")
        style_group = QActionGroup(style_menu)
        for key, st in STYLES.items():
            a = QAction(st.title, style_menu, checkable=True)
            a.setChecked(self.settings.glass_style == key)
            a.triggered.connect(lambda _=False, k=key: self._set_glass_style(k))
            style_group.addAction(a)
            style_menu.addAction(a)

        self.act_autostart = QAction("Запускать вместе с ОС", menu, checkable=True)
        try:
            self.act_autostart.setChecked(autostart.is_enabled())
        except Exception:
            self.act_autostart.setChecked(self.settings.autostart)
        self.act_autostart.toggled.connect(self._set_autostart)
        menu.addAction(self.act_autostart)

        self.act_glass = QAction("Прозрачность (выкл. — для слабых ПК)", menu, checkable=True)
        self.act_glass.setChecked(self.settings.glass_effects)
        self.act_glass.toggled.connect(self._set_glass)
        menu.addAction(self.act_glass)

        menu.addSeparator()
        menu.addAction("Выход", self.app.quit)
        self.menu = menu
        self.tray.setContextMenu(menu)

    def _sync_folder_actions(self) -> None:
        folder = self.settings.output_dir
        self.act_folder.setText(f"Папка: {folder}" if folder else "Выбрать папку…")
        use_folder = self.settings.output_mode == "folder" and bool(folder)
        self.act_folder.setChecked(use_folder)
        self.act_beside.setChecked(not use_folder)

    def _use_beside(self) -> None:
        self.settings.output_mode = "beside"
        self.settings.save()
        self._sync_folder_actions()

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(None, "Папка для результатов", self.settings.output_dir or str(Path.home()))
        if folder:
            self.settings.output_dir = folder
            self.settings.output_mode = "folder"
            self.settings.save()
        self._sync_folder_actions()

    def _set_trigger(self, key: str) -> None:
        self.settings.trigger_key = key
        self.settings.save()
        self.detector.trigger_key = key
        self.pie.trigger_label = TRIGGER_TITLES[key]
        self.tray.setToolTip(f"{APP_NAME} — тащите файл и нажмите {TRIGGER_TITLES[key]}")

    @staticmethod
    def _swatch(pal: "theme.Palette") -> QIcon:
        pm = QPixmap(32, 32)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        grad = QConicalGradient(QPointF(16, 16), 90)
        grad.setColorAt(0.0, QColor(*pal.accent))
        grad.setColorAt(0.5, QColor(*pal.accent_2))
        grad.setColorAt(1.0, QColor(*pal.accent))
        p.setPen(QPen(QColor(255, 255, 255, 120), 1.5))
        p.setBrush(grad)
        p.drawEllipse(QPointF(16, 16), 13, 13)
        p.end()
        return QIcon(pm)

    def _set_palette(self, key: str) -> None:
        self.settings.palette = key
        self.settings.save()
        pal = theme.set_palette(key)
        self.app.setStyleSheet(theme.stylesheet())
        self.toast.show_info(f"Цвет стекла: {pal.title}", "Так теперь выглядят меню и окна")

    def _apply_glass_style(self, key: str) -> None:
        key = key if key in STYLES else DEFAULT_STYLE
        theme.glass_style = key
        self.pie.glass.style_key = key
        self.toast.glass.style_key = key

    def _set_glass_style(self, key: str) -> None:
        self.settings.glass_style = key
        self.settings.save()
        self._apply_glass_style(key)
        self.toast.show_info(f"Стиль: {STYLES[key].title}", "Так теперь выглядят меню и окна")
        QTimer.singleShot(2000, self.pie.warm_up)

    def _set_autostart(self, on: bool) -> None:
        try:
            autostart.set_enabled(on)
            self.settings.autostart = on
            self.settings.save()
        except Exception as exc:
            self.toast.show_error("Автозапуск не изменён", str(exc))
            self.act_autostart.blockSignals(True)
            self.act_autostart.setChecked(not on)
            self.act_autostart.blockSignals(False)

    def _set_glass(self, on: bool) -> None:
        self.settings.glass_effects = on
        self.settings.save()
        self.pie.glass.enabled = on
        self.toast.glass.enabled = on

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.pick_files()

    # ------------------------------------------------------------ вызов меню

    def pick_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(None, "Выберите файлы", str(Path.home()))
        if files:
            self.open_menu_for([Path(f) for f in files])

    def open_menu_for(self, paths: list[Path]) -> None:
        if dominant_kind(paths) is Kind.UNKNOWN:
            self.toast.show_error("Формат не поддерживается", paths[0].name)
            return
        self.detector.set_menu_open(True)
        self.pie.open_for_files(paths, QCursor.pos())

    def _on_trigger(self, pos) -> None:
        if self.busy or self.pie.isVisible():
            return
        self.detector.set_menu_open(True)
        self.pie.open_for_drag(pos)

    def _on_toggle(self) -> None:
        if self.pie.isVisible():
            self.pie.toggle_mode()

    # ------------------------------------------------------------ действия

    def run_action(self, action: Action, paths: list[Path]) -> None:
        if action.mode is Mode.CONVERT:
            self._convert(action, paths)
        else:
            self._open_tool(action, paths)

    def _convert(self, action: Action, paths: list[Path]) -> None:
        folder_for = self.settings.output_folder_for
        run_async(lambda: convert(paths, action.key, folder_for),
                  self.toast.show_result,
                  lambda msg: self.toast.show_error(f"Не получилось: {action.label}", msg))

    def _open_tool(self, action: Action, paths: list[Path]) -> None:
        cls = TOOL_DIALOGS.get(action.key)
        if cls is None:
            return
        self.busy = True
        try:
            dialog = cls(paths, self.ctx)
        except Exception as exc:
            self.busy = False
            self.toast.show_error(f"Не открывается: {action.label.title()}", str(exc))
            return
        try:
            if dialog.present() == QDialog.DialogCode.Accepted and isinstance(dialog.job, JobResult):
                self.toast.show_result(dialog.job)
        finally:
            self.busy = False
            dialog.deleteLater()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    flags = {a for a in argv[1:] if a.startswith("--")}
    args = [a for a in argv[1:] if not a.startswith("--")]

    from dragshift.logs import setup_logging

    setup_logging()
    log = logging.getLogger("dragshift")

    if "--install" in flags or "--uninstall" in flags:
        from dragshift import install

        steps = install.install() if "--install" in flags else install.uninstall()
        for step in steps:
            print("•", step)
        return 0
    if "--watch" in flags or (getattr(sys, "frozen", False) and not argv[1:]):
        from dragshift.supervisor import watch

        return watch()

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv[:1])
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    settings = Settings.load()
    theme.set_palette(settings.palette)
    app.setStyleSheet(theme.stylesheet())
    app.setWindowIcon(make_icon())

    lock = QLockFile(str(config_dir() / "dragshift.lock"))
    if not lock.tryLock(100):
        log.info("already running")
        print(f"{APP_NAME} уже запущен.", file=sys.stderr)
        return ALREADY_RUNNING

    # После входа в Windows трей (explorer) может появиться позже нас — подождём.
    for _ in range(60):
        if QSystemTrayIcon.isSystemTrayAvailable():
            break
        time.sleep(1)

    log.info("DragShift %s started", __version__)
    ds = DragShiftApp(app, settings)
    ds.start()
    files = [Path(a) for a in args if Path(a).is_file()]
    if files:
        ds.open_menu_for(files)
    code = app.exec()
    ds.stop()
    lock.unlock()
    log.info("DragShift stopped (code %s)", code)
    return code
