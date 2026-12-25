"""Portable configuration: everything lives next to the exe when possible."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

APP_NAME = "DevPro Voice"
APP_FOLDER = "DevProVoice"

DEFAULTS = {
    "hotkey": "ctrl+space",
    "model_dir": "models/vosk-model-small-ar-tn-0.1-linto",
    "engine": "vosk",
    "use_grammar": True,
    "search_folders": [],
    "search_depth": 3,
    "scan_limit": 8000,
    "tts": "auto",
    "phase2_enabled": False,
    "groq_key": "",
    "groq_model": "meta-llama/llama-4-scout-17b-16e-instruct",
    "confirm_power": True,
    "start_minimized": False,
    "speak_confirmations": True,
    "log_level": "info",
}


def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("1", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def data_dir() -> Path:
    portable = app_root() / "data"
    if _writable(portable):
        return portable
    base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
    fallback = base / APP_FOLDER
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def resource_root() -> Path:
    """Where bundled read-only resources live (PyInstaller unpacks to _MEIPASS)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def asset_path(*parts: str) -> Path:
    return resource_root().joinpath("assets", *parts)


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "settings.json")
        self._data = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, value in raw.items():
                    if key in DEFAULTS:
                        self._data[key] = value
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2),
                           encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def __getitem__(self, key):
        return self._data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key, value):
        self._data[key] = value

    def get(self, key, default=None):
        return self._data.get(key, DEFAULTS.get(key, default))

    def update(self, **kwargs) -> None:
        for key, value in kwargs.items():
            if key in DEFAULTS:
                self._data[key] = value

    def as_dict(self) -> dict:
        return dict(self._data)

    def model_path(self) -> Path:
        raw = Path(str(self.get("model_dir")))
        return raw if raw.is_absolute() else (app_root() / raw)
