"""Настройки приложения: хранятся в JSON в пользовательской папке конфигурации."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from dragshift import APP_NAME

TRIGGER_KEYS = ("shift", "ctrl", "alt")


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_NAME


@dataclass
class Settings:
    output_mode: str = "beside"  # "beside" — рядом с оригиналом, "folder" — в output_dir
    output_dir: str = ""
    trigger_key: str = "shift"
    autostart: bool = False
    glass_effects: bool = True
    palette: str = "violet"  # ключ из ui.theme.PALETTES
    glass_style: str = "liquid"  # ключ из ui.glass.STYLES: liquid (iPhone) или frosted (Windows)
    _path: Path | None = field(default=None, repr=False, compare=False)

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or config_dir() / "settings.json"
        s = cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for k, v in data.items():
                if k in cls.__dataclass_fields__ and not k.startswith("_"):
                    setattr(s, k, v)
        except (OSError, ValueError):
            pass
        if s.trigger_key not in TRIGGER_KEYS:
            s.trigger_key = "shift"
        if s.output_mode not in ("beside", "folder"):
            s.output_mode = "beside"
        s._path = path
        return s

    def save(self) -> None:
        path = self._path or config_dir() / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {k: v for k, v in asdict(self).items() if not k.startswith("_")}
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def output_folder_for(self, source: Path) -> Path:
        if self.output_mode == "folder" and self.output_dir:
            folder = Path(self.output_dir)
            if folder.is_dir():
                return folder
        return source.parent
