"""Looks on GitHub for a newer Cutlery, downloads it and installs it.

- find_update()     the newest release newer than this app, or None
- download()        saves the release's file for this system, with progress
- install_windows() swaps the running Cutlery.exe with the new one and starts it
- open_dmg()        macOS: opens the new .dmg, to drag the app into Applications

Only a built app (exe / .app) with a real version updates itself: running
from the source code ("dev") never checks. Alpha and beta versions are
offered only to people already on an alpha or beta.
"""
import json
import os
import ssl
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import certifi

from core.version import VERSION

REPOSITORY = "Cikappa2904/Cutlery"
RELEASES_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=20"
# The file of each release to download, by how its name ends (see .github/workflows/build.yml)
ASSET_ENDING = {"win32": "-windows.exe", "darwin": "-macos.dmg"}
OLD_EXE_SUFFIX = ".old.exe"      # Windows: the replaced exe, deleted at the next start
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
    macOS: the Downloads folder."""
    if sys.platform == "win32":
        return Path(sys.executable).with_name(update.file_name)
    return Path.home() / "Downloads" / update.file_name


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

def install_windows(new_exe: Path):
    """Puts new_exe in place of the running Cutlery.exe and starts it.
    Windows does not let a running exe be overwritten, but it can be renamed:
    the old one becomes "Cutlery.old.exe" and is deleted at the next start."""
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


def remove_old_exe():
    """Windows, at start: deletes the exe left by the last update, if any."""
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        current = Path(sys.executable)
        try:
            current.with_name(current.stem + OLD_EXE_SUFFIX).unlink(missing_ok=True)
        except OSError:
            pass  # still closing: it will go next time


def open_dmg(dmg: Path):
    """macOS: opens the disk image in Finder, where the app is dragged into Applications."""
    subprocess.Popen(["open", str(dmg)])
