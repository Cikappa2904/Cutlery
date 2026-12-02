"""Where Cutlery finds its own files and where it stores user settings.

Nothing here depends on a specific machine: paths are computed at runtime,
so the same code works for every editor on the team, on Windows and macOS.
"""
import os
import sys
from pathlib import Path

APP_NAME = "Cutlery"


def app_root() -> Path:
    """Folder that contains main.py (or the unpacked app when built with PyInstaller)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    """Path to a file shipped with the app, e.g. resource_path("locales", "it.json")."""
    return app_root().joinpath(*parts)


def config_dir() -> Path:
    """Per-user folder for settings.

    Windows: %APPDATA%\\Cutlery
    macOS:   ~/Library/Application Support/Cutlery
    """
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    folder = base / APP_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder
