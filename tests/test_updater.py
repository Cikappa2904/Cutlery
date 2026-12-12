"""Tests for core.updater, with fake GitHub answers (no network).
Run with:  python -m unittest discover tests"""
import src_path  # noqa: F401  (makes ../src importable)
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import updater
from core.base_tool import RunContext


def release(tag, prerelease=False, draft=False, platforms=("windows", "macos")):
    endings = {"windows": "-windows.exe", "macos": "-macos.dmg"}
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "assets": [
        {"name": f"Cutlery-{tag}{endings[p]}", "size": 10,
         "browser_download_url": f"https://example.invalid/{tag}/{p}"} for p in platforms]}


def fake_github(answer):
    """Replaces updater._open: every request gets `answer` (bytes or a JSON-able object)."""
    data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
    return mock.patch.object(updater, "_open", lambda url: io.BytesIO(data))


class ProgressContext(RunContext):
    def __init__(self, cancel_at=None):
        self.steps = []
        self.cancel_at = cancel_at

    def log(self, message):
        pass

    def progress(self, done, total):
        self.steps.append((done, total))

    @property
    def cancelled(self):
        return self.cancel_at is not None and len(self.steps) >= self.cancel_at


class VersionTest(unittest.TestCase):
    def test_order(self):
        ordered = ["0.1.0-alpha.1", "0.1.0-alpha.2", "0.1.0-alpha.10", "0.1.0-beta.1",
                   "0.1.0-rc.1", "0.1.0", "v0.1.1", "0.2.0", "1.0.0"]
        keys = [updater.version_key(v) for v in ordered]
        self.assertEqual(keys, sorted(keys))

    def test_unreadable(self):
        with self.assertRaises(ValueError):
            updater.version_key("latest")


class FindUpdateTest(unittest.TestCase):
    RELEASES = [release("v0.1.0-alpha.3", prerelease=True, platforms=("macos",)),
                release("v0.1.0-alpha.2", prerelease=True),
                release("v0.1.0-alpha.9", draft=True),
                release("nightly"),
                release("v0.1.0-alpha.1", prerelease=True)]

    def find(self, current, platform="win32", releases=RELEASES):
        with fake_github(releases):
            return updater.find_update(current, platform)

    def test_newest_with_a_file_for_this_system(self):
        update = self.find("0.1.0-alpha.1")
        self.assertEqual(update.version, "0.1.0-alpha.2")  # alpha.3 has no Windows file, alpha.9 is a draft
        self.assertEqual(update.file_name, "Cutlery-v0.1.0-alpha.2-windows.exe")
        self.assertEqual(self.find("0.1.0-alpha.1", "darwin").version, "0.1.0-alpha.3")

    def test_nothing_newer(self):
        self.assertIsNone(self.find("0.1.0-alpha.2"))

    def test_stable_versions_ignore_alphas(self):
        self.assertIsNone(self.find("0.0.9"))
        newer = self.RELEASES + [release("v0.2.0")]
        self.assertEqual(self.find("0.0.9", releases=newer).version, "0.2.0")


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target = Path(self.tmp.name) / "new.exe"
        self.update = updater.Update("0.2.0", "new.exe", "https://example.invalid", 600_000)

    def tearDown(self):
        self.tmp.cleanup()

    def test_download(self):
        ctx = ProgressContext()
        with fake_github(b"x" * 600_000):
            updater.download(self.update, self.target, ctx)
        self.assertEqual(self.target.stat().st_size, 600_000)
        self.assertEqual(ctx.steps[-1], (600_000, 600_000))

    def test_incomplete_download_leaves_nothing(self):
        with fake_github(b"x" * 100), self.assertRaises(OSError):
            updater.download(self.update, self.target, ProgressContext())
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_cancel_leaves_nothing(self):
        with fake_github(b"x" * 600_000):
            updater.download(self.update, self.target, ProgressContext(cancel_at=1))
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])


class InstallWindowsTest(unittest.TestCase):
    def test_swaps_the_exe_and_starts_the_new_one(self):
        with tempfile.TemporaryDirectory() as folder:
            current = Path(folder) / "Cutlery.exe"
            new = Path(folder) / "Cutlery-v0.2.0-windows.exe"
            current.write_bytes(b"old")
            new.write_bytes(b"new")
            with mock.patch.object(sys, "executable", str(current)), \
                    mock.patch.object(updater.subprocess, "Popen") as popen:
                updater.install_windows(new)
            self.assertEqual(current.read_bytes(), b"new")
            self.assertEqual((Path(folder) / "Cutlery.old.exe").read_bytes(), b"old")
            self.assertFalse(new.exists())
            started = popen.call_args
            self.assertEqual(started.args[0], [str(current)])
            self.assertEqual(started.kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")



class InstallMacTest(unittest.TestCase):
    """hdiutil and ditto exist only on macOS: here they are simulated
    (attach = a folder with Cutlery.app inside, ditto = a copy)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.applications = Path(self.tmp.name) / "Applications"
        self.app = self.applications / "Cutlery.app"
        (self.app / "Contents").mkdir(parents=True)
        (self.app / "Contents" / "version.txt").write_text("old")
        self.dmg = Path(self.tmp.name) / "Cutlery-v0.2.0-macos.dmg"
        self.dmg.write_bytes(b"disk image")
        self.commands = []

    def tearDown(self):
        self.tmp.cleanup()

    def fake_run(self, command):
        self.commands.append(command[0])
        if command[0] == "hdiutil":  # attach: the mount point gets the new app
            mounted = Path(command[command.index("-mountpoint") + 1]) / "Cutlery.app" / "Contents"
            mounted.mkdir(parents=True)
            (mounted / "version.txt").write_text("new")
        elif command[0] == "ditto":
            shutil.copytree(command[1], command[2])
            shutil.rmtree(Path(command[1]).parent / "Cutlery.app")  # as if detached

    def test_swaps_the_app_and_opens_the_new_one(self):
        with mock.patch.object(updater, "_run", self.fake_run),                 mock.patch.object(updater, "running_app", lambda: self.app),                 mock.patch.object(updater.subprocess, "run"),                 mock.patch.object(updater.subprocess, "Popen") as popen:
            updater.install_macos(self.dmg)
        self.assertEqual(self.commands, ["hdiutil", "ditto"])
        self.assertEqual((self.app / "Contents" / "version.txt").read_text(), "new")
        old = self.applications / updater.OLD_APP_NAME
        self.assertEqual((old / "Contents" / "version.txt").read_text(), "old")
        self.assertFalse((self.applications / updater.NEW_APP_NAME).exists())
        self.assertFalse(self.dmg.exists())
        self.assertEqual(popen.call_args.args[0], ["open", "-n", str(self.app)])

        # At the next start the old version is deleted
        with mock.patch.object(updater, "running_app", lambda: self.app),                 mock.patch.object(sys, "frozen", True, create=True),                 mock.patch.object(sys, "platform", "darwin"):
            updater.remove_leftovers()
        self.assertFalse(old.exists())
        self.assertTrue(self.app.exists())

    def test_read_only_folder_opens_the_dmg_instead(self):
        update = updater.Update("0.2.0", self.dmg.name, "https://example.invalid", 10)
        with mock.patch.object(updater, "download_path", lambda u: self.dmg),                 mock.patch.object(updater, "download"),                 mock.patch.object(updater, "can_replace_itself", lambda: False),                 mock.patch.object(updater, "install_macos") as install,                 mock.patch.object(updater, "open_dmg") as open_dmg:
            installed = updater.download_and_install(update, ProgressContext())
        self.assertFalse(installed)
        install.assert_not_called()
        open_dmg.assert_called_once_with(self.dmg)


if __name__ == "__main__":
    unittest.main()
