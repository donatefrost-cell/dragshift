"""Установка «в один клик»: автозапуск, ярлыки в «Пуске» и на рабочем столе, запуск в фоне."""

from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

from dragshift import APP_NAME, autostart
from dragshift.config import Settings, config_dir


def _desktop() -> Path:
    """Настоящая папка рабочего стола (может быть перенесена в OneDrive или на другой диск)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        # CSIDL_DESKTOPDIRECTORY = 0x10
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    return Path.home() / "Desktop"


def shortcut_paths() -> list[Path]:
    start_menu = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return [start_menu / f"{APP_NAME}.lnk", _desktop() / f"{APP_NAME}.lnk"]


def write_icon() -> Path:
    """Иконка приложения в .ico (рисуется той же функцией, что и иконка трея)."""
    from PIL import Image
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication

    from dragshift.app import make_icon

    app = QApplication.instance() or QApplication([])  # нужен для QPixmap
    app.processEvents()
    pm = make_icon().pixmap(256, 256)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pm.save(buf, "PNG")
    img = Image.open(io.BytesIO(bytes(buf.data())))
    path = config_dir() / "dragshift.ico"
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return path


def create_shortcut(link: Path, target: str, args: str, workdir: str, icon: Path) -> None:
    link.parent.mkdir(parents=True, exist_ok=True)
    # Пути передаём через переменные окружения — так не мучаемся с кавычками и кириллицей.
    env = dict(os.environ, DS_LINK=str(link), DS_TARGET=target, DS_ARGS=args, DS_DIR=workdir, DS_ICON=str(icon))
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:DS_LINK);"
        "$s.TargetPath = $env:DS_TARGET; $s.Arguments = $env:DS_ARGS;"
        "$s.WorkingDirectory = $env:DS_DIR; $s.IconLocation = $env:DS_ICON;"
        "$s.Description = 'DragShift — drag a file and press Shift'; $s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env, check=True,
                   capture_output=True, timeout=30)


def start_detached() -> None:
    cmd = autostart.launch_command()
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(cmd, creationflags=flags, close_fds=True, cwd=str(autostart.PROJECT_ROOT))
    else:
        subprocess.Popen(cmd, start_new_session=True, close_fds=True, cwd=str(autostart.PROJECT_ROOT))


def install(start: bool = True) -> list[str]:
    done = []
    autostart.set_enabled(True)
    settings = Settings.load()
    settings.autostart = True
    settings.save()
    done.append("автозапуск при входе в систему включён")

    if sys.platform == "win32":
        icon = write_icon()
        cmd = autostart.launch_command()
        for link in shortcut_paths():
            try:
                create_shortcut(link, cmd[0], subprocess.list2cmdline(cmd[1:]), str(autostart.PROJECT_ROOT), icon)
                done.append(f"ярлык: {link}")
            except Exception as exc:
                done.append(f"ярлык не создан ({link}): {exc}")

    if start:
        start_detached()
        done.append("DragShift запущен в трее")
    return done


def uninstall() -> list[str]:
    autostart.set_enabled(False)
    settings = Settings.load()
    settings.autostart = False
    settings.save()
    done = ["автозапуск выключен"]
    if sys.platform == "win32":
        for link in shortcut_paths():
            if link.exists():
                link.unlink()
                done.append(f"удалён ярлык: {link}")
    return done
