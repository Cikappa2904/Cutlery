"""Builds the app for the system it runs on.

    python build.py

Windows -> dist/Cutlery.exe   (one file, no console window)
macOS   -> dist/Cutlery.app   (must be built on a Mac)

Needs: pip install -r requirements-dev.txt
What goes in the build is described in cutlery.spec.
"""
import PyInstaller.__main__

PyInstaller.__main__.run(["cutlery.spec", "--noconfirm", "--clean"])
