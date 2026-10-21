"""Автозапуск вместе с ОС: реестр Run (Windows), LaunchAgents (macOS), ~/.config/autostart (Linux)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dragshift import APP_NAME

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_PLIST_ID = "com.dragshift.app"


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def launch_command() -> list[str]:
    """Команда запуска под сторожем: exe в собранном виде, иначе pythonw + DragShift.pyw."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--watch"]
    exe = Path(sys.executable)
    if sys.platform == "win32":
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.exists():
            exe = pythonw
    return [str(exe), str(PROJECT_ROOT / "DragShift.pyw")]


def _win_command_line(args: list[str]) -> str:
    import subprocess

    return subprocess.list2cmdline(args)


def _plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{_PLIST_ID}.plist"


def _desktop_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "autostart" / "dragshift.desktop"


def is_enabled() -> bool:
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                winreg.QueryValueEx(key, APP_NAME)
                return True
        except OSError:
            return False
    if sys.platform == "darwin":
        return _plist_path().exists()
    return _desktop_path().exists()


def set_enabled(enabled: bool) -> None:
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _win_command_line(launch_command()))
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return

    if sys.platform == "darwin":
        path = _plist_path()
        if enabled:
            args = "".join(f"<string>{a.replace('&', '&amp;').replace('<', '&lt;')}</string>" for a in launch_command())
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                f'<plist version="1.0"><dict><key>Label</key><string>{_PLIST_ID}</string>'
                f"<key>ProgramArguments</key><array>{args}</array>"
                "<key>RunAtLoad</key><true/></dict></plist>\n",
                encoding="utf-8",
            )
        elif path.exists():
            path.unlink()
        return

    path = _desktop_path()
    if enabled:
        import shlex

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "[Desktop Entry]\nType=Application\n"
            f"Name={APP_NAME}\nExec={shlex.join(launch_command())}\n"
            "X-GNOME-Autostart-enabled=true\n",
            encoding="utf-8",
        )
    elif path.exists():
        path.unlink()
