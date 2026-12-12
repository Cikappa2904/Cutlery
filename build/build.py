"""Builds the app for the system it runs on.

    python build/build.py

Windows -> build/dist/Cutlery.exe   (one file, no console window)
macOS   -> build/dist/Cutlery.app   (must be built on a Mac)
           build/dist/Cutlery.dmg   (the app + a shortcut to Applications, to drag it there)

Needs: pip install -r build/requirements.txt
What goes in the build is described in cutlery.spec (next to this file).
"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"   # the finished app
WORK = HERE / "work"   # temporary files


def make_dmg():
    """Cutlery.dmg: when opened it shows Cutlery.app next to a shortcut to
    Applications, the usual "drag here to install" window."""
    contents = WORK / "dmg"
    shutil.rmtree(contents, ignore_errors=True)
    contents.mkdir(parents=True)
    shutil.copytree(DIST / "Cutlery.app", contents / "Cutlery.app", symlinks=True)
    (contents / "Applications").symlink_to("/Applications")

    dmg = DIST / "Cutlery.dmg"
    command = ["hdiutil", "create", "-volname", "Cutlery", "-srcfolder", str(contents),
               "-format", "UDZO", "-ov", str(dmg)]
    for attempt in range(3):  # hdiutil sometimes fails with "Resource busy": try again
        if subprocess.run(command).returncode == 0:
            return
        time.sleep(5)
    sys.exit("Could not create Cutlery.dmg")


PyInstaller.__main__.run([
    str(HERE / "cutlery.spec"),
    "--distpath", str(DIST),
    "--workpath", str(WORK),
    "--noconfirm", "--clean",
])
if sys.platform == "darwin":
    make_dmg()
