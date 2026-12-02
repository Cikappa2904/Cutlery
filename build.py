"""Builds the app for the system it runs on.

    python build.py

Windows -> dist/Cutlery.exe   (one file, no console window)
macOS   -> dist/Cutlery.app   (must be built on a Mac)

Needs: pip install -r requirements-dev.txt
"""
import os
import sys

import PyInstaller.__main__

args = [
    "main.py",
    "--name", "Cutlery",
    "--windowed",                     # no console window
    "--noconfirm",
    "--clean",
    "--add-data", f"locales{os.pathsep}locales",
    # Tools are found at runtime, so PyInstaller cannot see them: include them all.
    "--collect-submodules", "tools",
    "--collect-submodules", "core",
]

if sys.platform == "win32":
    args.append("--onefile")          # a single Cutlery.exe, easy to share
elif sys.platform == "darwin":
    args += ["--osx-bundle-identifier", "com.cutlery.app"]

PyInstaller.__main__.run(args)
