# PyInstaller recipe for Cutlery. Run it through build.py (same folder).
#
# The app only uses Qt Widgets: the parts of Qt below are left out to keep
# the download small (about half the size). If a future tool needs one of
# them (e.g. network access), remove it from the lists.
import os
import sys

from PyInstaller.utils.hooks import collect_submodules

APP = "Cutlery"
# The app's code is in ../src (SPECPATH is the folder of this file)
SRC = os.path.normpath(os.path.join(SPECPATH, "..", "src"))
sys.path.insert(0, SRC)  # lets collect_submodules find core and tools

from core.version import VERSION  # noqa: E402  (needs SRC in sys.path)

# Python modules never used by the app
EXCLUDE_MODULES = [
    "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtOpenGL",
    "PySide6.QtPdf", "PySide6.QtSvg", "tkinter", "unittest", "pydoc",
]

# Qt libraries and plugins never used by the app (matched by name)
EXCLUDE_BINARIES = (
    "opengl32sw",                         # software OpenGL renderer, 20 MB
    "Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6Network", "Qt6OpenGL", "Qt6VirtualKeyboard",
    "QtQuick", "QtQml", "QtPdf", "QtNetwork", "QtOpenGL", "QtVirtualKeyboard",
    "qdirect2d", "qoffscreen", "qminimal",
    "qpdf", "qtiff", "qwebp", "qgif", "qtga", "qwbmp", "qjpeg", "qicns",
)

a = Analysis(
    [os.path.join(SRC, "main.py")],
    pathex=[SRC],
    datas=[(os.path.join(SRC, "locales"), "locales")],
    # Tools are found at runtime, so PyInstaller cannot see them: include them all.
    hiddenimports=collect_submodules("tools") + collect_submodules("core"),
    excludes=EXCLUDE_MODULES,
)
a.binaries = [b for b in a.binaries
              if not any(name in os.path.basename(b[0]) for name in EXCLUDE_BINARIES)]
# Qt's own translations (the app has its own in locales/)
a.datas = [d for d in a.datas if "PySide6/translations" not in d[0].replace("\\", "/")]

pyz = PYZ(a.pure)

if sys.platform == "win32":
    # One single Cutlery.exe, easy to share
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name=APP, console=False)
else:
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name=APP, console=False)
    coll = COLLECT(exe, a.binaries, a.datas, name=APP)
    # macOS shows only numbers as the app's version (0.1.0-alpha.2 -> 0.1.0)
    app = BUNDLE(coll, name=f"{APP}.app", bundle_identifier="com.cutlery.app",
                 version=VERSION.split("-")[0] if VERSION != "dev" else "0.0.0")
