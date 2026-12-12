"""Looks on GitHub for a newer Cutlery, downloads it and installs it.

- find_update()            the newest release newer than this app, or None
- download_and_install()   downloads it (with progress), puts it in place of
                           the running app and starts it: Cutlery.exe on
                           Windows, Cutlery.app (from the .dmg) on macOS
- remove_leftovers()       at the next start, deletes the old version

Only a built app (exe / .app) with a real version updates itself: running
from the source code ("dev") never checks. Alpha and beta versions are
offered only to people already on an alpha or beta.
"""
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import certifi

from core.i18n import tr
from core.version import VERSION

REPOSITORY = "Cikappa2904/Cutlery"
RELEASES_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=20"
# The file of each release to download, by how its name ends (see .github/workflows/build.yml)
ASSET_ENDING = {"win32": "-windows.exe", "darwin": "-macos.dmg"}
OLD_EXE_SUFFIX = ".old.exe"      # Windows: the replaced exe, deleted at the next start
OLD_APP_NAME = ".Cutlery-old.app"  # macOS: the replaced app (hidden), deleted at the next start
NEW_APP_NAME = ".Cutlery-new.app"  # macOS: the new app while it is being copied
CHUNK_SIZE = 256 * 1024
TIMEOUT_SECONDS = 20


@dataclass
class Update:
    version: str        # e.g. "0.1.0-alpha.2"
    file_name: str      # e.g. "Cutlery-v0.1.0-alpha.2-windows.exe"
    file_url: str
    file_size: int


class Cancelled(Exception):
    pass


# --- Checking --------------------------------------------------------------------

def can_update() -> bool:
    """True for a built app with a real version, on a system we publish builds for."""
    return getattr(sys, "frozen", False) and VERSION != "dev" and sys.platform in ASSET_ENDING


def version_key(version: str) -> tuple:
    """Turns "v0.1.0-alpha.2" into something that sorts like versions do:
    0.1.0-alpha.2 < 0.1.0-alpha.10 < 0.1.0-beta.1 < 0.1.0 < 0.1.1.
    Raises ValueError for a version it cannot read."""
    numbers, _, label = version.lstrip("v").partition("-")
    release = tuple(int(number) for number in numbers.split("."))
    if not label:
        return release, (1,)  # a final release comes after all its alphas and betas
    parts = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in label.split("."))
    return release, (0, *parts)


def find_update(current: str = VERSION, platform: str = sys.platform):
    """The newest release newer than `current` that has a file for `platform`, or None."""
    with _open(RELEASES_URL) as response:
        releases = json.load(response)
    wants_prereleases = "-" in current
    current_key = version_key(current)
    best, best_key = None, current_key
    for release in releases:
        if release.get("draft") or (release.get("prerelease") and not wants_prereleases):
            continue
        try:
            key = version_key(release["tag_name"])
        except ValueError:
            continue
        file = next((asset for asset in release.get("assets", [])
                     if asset["name"].endswith(ASSET_ENDING[platform])), None)
        if key > best_key and file:
            best_key = key
            best = Update(release["tag_name"].lstrip("v"), file["name"],
                          file["browser_download_url"], file["size"])
    return best


# --- Downloading -----------------------------------------------------------------

def download_path(update: Update) -> Path:
    """Windows: next to the running exe (it will take its place).
    macOS: the temporary folder (the .dmg is deleted once installed)."""
    if sys.platform == "win32":
        return Path(sys.executable).with_name(update.file_name)
    return Path(tempfile.gettempdir()) / update.file_name


def download(update: Update, target: Path, ctx):
    """Downloads the update to `target`, reporting progress to ctx (a RunContext).
    A partial file is deleted if the download fails or is cancelled."""
    partial = target.with_name(target.name + ".part")
    try:
        with _open(update.file_url) as response, open(partial, "wb") as file:
            done = 0
            while chunk := response.read(CHUNK_SIZE):
                if ctx.cancelled:
                    raise Cancelled()
                file.write(chunk)
                done += len(chunk)
                ctx.progress(done, update.file_size)
        if partial.stat().st_size != update.file_size:
            raise OSError(f"incomplete download ({partial.stat().st_size} of {update.file_size} bytes)")
        os.replace(partial, target)
    except Cancelled:
        partial.unlink(missing_ok=True)  # cancelled: no error, nothing left behind
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def certificates_found() -> bool:
    """Build check: the HTTPS certificates made it into the app."""
    return Path(certifi.where()).is_file()


def _open(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": "Cutlery-updater"})
    context = ssl.create_default_context(cafile=certifi.where())
    return urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=context)


# --- Installing ----------------------------------------------------------------------
# Both systems let a running app be renamed (not overwritten): the old one is
# renamed out of the way, the new one takes its name and is started, and the
# old one is deleted at the next start (remove_leftovers).

def download_and_install(update: Update, ctx) -> bool:
    """Run in the background with the progress window. Returns True when the new
    version has been installed and started (this one should now close), False
    when cancelled or when the user must finish by hand (see can_replace_itself)."""
    downloaded = download_path(update)
    download(update, downloaded, ctx)
    if ctx.cancelled:
        return False
    if not can_replace_itself():
        open_dmg(downloaded)
        return False
    ctx.log(tr("update.installing", version=update.version))
    if sys.platform == "win32":
        install_windows(downloaded)
    else:
        install_macos(downloaded)
    return True


def can_replace_itself() -> bool:
    """macOS: False when the app's folder cannot be written (e.g. the app was opened
    straight from the .dmg or from Downloads, where macOS runs it from a read-only copy)."""
    if sys.platform == "win32":
        return True
    app = running_app()
    return app is not None and os.access(app.parent, os.W_OK)


def install_windows(new_exe: Path):
    """Puts new_exe in place of the running Cutlery.exe and starts it."""
    current = Path(sys.executable)
    old = current.with_name(current.stem + OLD_EXE_SUFFIX)
    old.unlink(missing_ok=True)
    os.replace(current, old)
    try:
        os.replace(new_exe, current)
    except OSError:
        os.replace(old, current)  # put the running one back
        raise
    # The new exe must not reuse this one's unpacked files (PyInstaller)
    environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([str(current)], env=environment, close_fds=True)


def install_macos(dmg: Path):
    """Copies Cutlery.app out of the .dmg (mounted out of sight), puts it in place
    of the running app and starts it."""
    app = running_app()
    new_app = app.with_name(NEW_APP_NAME)
    shutil.rmtree(new_app, ignore_errors=True)
    mount_point = Path(tempfile.mkdtemp(prefix="cutlery-update-"))
    _run(["hdiutil", "attach", str(dmg), "-nobrowse", "-readonly", "-mountpoint", str(mount_point)])
    try:
        # ditto copies an app exactly (links, permissions, signature)
        _run(["ditto", str(mount_point / "Cutlery.app"), str(new_app)])
    finally:
        subprocess.run(["hdiutil", "detach", str(mount_point), "-quiet"], capture_output=True)
        mount_point.rmdir()

    old_app = app.with_name(OLD_APP_NAME)
    shutil.rmtree(old_app, ignore_errors=True)
    os.replace(app, old_app)
    try:
        os.replace(new_app, app)
    except OSError:
        os.replace(old_app, app)  # put the running one back
        raise
    dmg.unlink(missing_ok=True)
    open_app(app)


def open_app(app: Path):
    """macOS: starts the app; -n opens a new copy even though this one is still open."""
    subprocess.Popen(["open", "-n", str(app)])


def running_app():
    """macOS: the .app this program runs from (…/Cutlery.app/Contents/MacOS/Cutlery), or None."""
    bundle = Path(sys.executable).resolve().parents[2]
    return bundle if bundle.suffix == ".app" else None


def remove_leftovers():
    """At start: deletes the old version left by the last update, if any."""
    if not getattr(sys, "frozen", False):
        return
    try:
        if sys.platform == "win32":
            current = Path(sys.executable)
            current.with_name(current.stem + OLD_EXE_SUFFIX).unlink(missing_ok=True)
        elif running_app():
            shutil.rmtree(running_app().with_name(OLD_APP_NAME), ignore_errors=True)
    except OSError:
        pass  # still closing: it will go next time


def open_dmg(dmg: Path):
    """macOS, when the app cannot replace itself: opens the disk image in Finder,
    where the app is dragged into Applications."""
    subprocess.Popen(["open", str(dmg)])


def _run(command: list):
    """Runs a system command; if it fails, raises OSError with its message."""
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise OSError(f"{command[0]}: {(result.stderr or result.stdout).strip()}")
