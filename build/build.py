"""Builds the app for the system it runs on.

    python build/build.py

Windows -> build/dist/Cutlery.exe   (one file, no console window)
macOS   -> build/dist/Cutlery.app   (must be built on a Mac)

Needs: pip install -r build/requirements.txt
What goes in the build is described in cutlery.spec (next to this file).
"""
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).resolve().parent

PyInstaller.__main__.run([
    str(HERE / "cutlery.spec"),
    "--distpath", str(HERE / "dist"),   # the finished app
    "--workpath", str(HERE / "work"),   # PyInstaller's temporary files
    "--noconfirm", "--clean",
])
