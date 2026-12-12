"""Build check on macOS: does the self-update really work with hdiutil and ditto?

    python build/check_mac_update.py

Puts a copy of build/dist/Cutlery.app in a temporary "Applications" folder,
installs build/dist/Cutlery.dmg over it the same way an update does (only
the final "open the new app" is skipped), then runs the installed app's
self-test. Used by the GitHub Action after building.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from core import updater  # noqa: E402

with tempfile.TemporaryDirectory() as folder:
    applications = Path(folder) / "Applications"
    applications.mkdir()
    app = applications / "Cutlery.app"
    subprocess.run(["ditto", str(HERE / "dist" / "Cutlery.app"), str(app)], check=True)
    (app / "Contents" / "old-version-marker").write_text("old")
    dmg = Path(folder) / "update.dmg"
    shutil.copy(HERE / "dist" / "Cutlery.dmg", dmg)

    with mock.patch.object(updater, "running_app", lambda: app), \
            mock.patch.object(updater.subprocess, "Popen") as popen:
        updater.install_macos(dmg)

    assert not (app / "Contents" / "old-version-marker").exists(), "the app was not replaced"
    assert (applications / updater.OLD_APP_NAME / "Contents" / "old-version-marker").exists()
    assert not (applications / updater.NEW_APP_NAME).exists()
    assert not dmg.exists()
    assert popen.call_args.args[0] == ["open", "-n", str(app)]

    report = Path(folder) / "selftest.txt"
    subprocess.run([str(app / "Contents" / "MacOS" / "Cutlery")], check=True,
                   env=dict(os.environ, CUTLERY_SELFTEST=str(report)))
    print(report.read_text())
    assert "errors: 0" in report.read_text()
    print("Self-update check: OK")
