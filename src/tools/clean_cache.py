"""Tool: empty Premiere's media cache and peak files, and After Effects' disk cache.

Premiere and After Effects rebuild them when needed, so emptying them only
frees disk space (the next time a project opens, it takes a bit longer).

Only what is inside these folders is deleted, never the folders themselves:

    <cache location>/Media Cache Files   conformed audio and indexes (.cfa, .ims...)
    <cache location>/Media Cache         the database that lists them
    <cache location>/Peak Files          audio waveforms (.pek)
    After Effects' cache folder          rendered previews, one folder per version
        macOS:   ~/Library/Caches/Adobe/After Effects
        Windows: %LOCALAPPDATA%/Temp/Adobe/After Effects
        or the folder chosen in After Effects > Preferences > Media & Disk Cache

The cache location is Adobe's standard one, or the folder chosen in
Premiere > Preferences > Media Cache. Nothing outside those folders is ever
touched, whatever location is chosen. Close Premiere and After Effects first:
files they are using cannot be deleted.
"""
import os
import re
import sys
import tempfile
from pathlib import Path

from core.base_tool import CheckOption, FileEntry, FileListOption, FolderOption, Tool
from core.i18n import tr
from core.util import format_size

# Names Premiere gives these folders, in every language
PREMIERE_FOLDERS = {
    "media_cache": ("Media Cache Files", "Media Cache"),
    "peak_files": ("Peak Files",),
}
CACHE_OPTIONS = (*PREMIERE_FOLDERS, "after_effects")  # the checkboxes
VERSION_FOLDER = re.compile(r"\d+(\.\d+)*")  # After Effects' folders: "27.0"
MAX_ERROR_LINES = 10  # with Premiere open, every file can fail: don't flood the log


def standard_cache_location() -> Path:
    """Where Premiere keeps its cache when the preferences don't say otherwise."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Adobe" / "Common"
    roaming = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
    return Path(roaming) / "Adobe" / "Common"


def after_effects_cache() -> Path:
    """After Effects' disk cache (its default place), with one folder per version."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "Adobe" / "After Effects"
    return Path(tempfile.gettempdir()) / "Adobe" / "After Effects"


def is_disk_cache(folder: Path) -> bool:
    """After Effects calls it "Disk Cache - <computer name>.noindex"."""
    return "disk cache" in folder.name.lower()


def subfolders_of(folder: Path) -> list:
    try:
        return sorted(path for path in folder.iterdir() if path.is_dir() and not path.is_symlink())
    except OSError:
        return []  # missing or not readable


def after_effects_versions(location: Path) -> list:
    """The cache folders in After Effects' cache location, usually one per version.

    The location is chosen by the user and may hold anything (even a whole drive),
    so only folders that are clearly After Effects' are returned."""
    if is_disk_cache(location):
        return [location]
    is_standard = location == after_effects_cache()
    return [folder for folder in subfolders_of(location)
            if is_disk_cache(folder)
            or VERSION_FOLDER.fullmatch(folder.name)
            and (is_standard or any(is_disk_cache(inner) for inner in subfolders_of(folder)))]


def contents_of(folder: Path) -> tuple:
    """Everything inside a folder, at any depth: (files, subfolders).
    Links count as files: they are removed, never followed."""
    files, subfolders = [], []
    for parent, folder_names, file_names in os.walk(folder):
        files += [Path(parent, name) for name in file_names]
        for name in folder_names:
            path = Path(parent, name)
            (files if path.is_symlink() else subfolders).append(path)
    return files, subfolders


def size_of(file: Path) -> int:
    try:
        return file.lstat().st_size
    except OSError:
        return 0  # gone in the meantime


def remove_empty(subfolders: list):
    """Removes the subfolders left empty, the deepest first."""
    for subfolder in sorted(subfolders, key=lambda path: len(path.parts), reverse=True):
        try:
            subfolder.rmdir()
        except OSError:
            pass  # still has a file that could not be deleted


class CleanCache(Tool):
    id = "clean_cache"
    name_key = "cache.name"
    description_key = "cache.description"

    options = [
        # Starts with the standard folder written in, so you can see where it looks
        FolderOption("location", "cache.opt.location", default=str(standard_cache_location()),
                     optional=True, accepts_drop=False),
        CheckOption("media_cache", "cache.opt.media_cache", default=True),
        CheckOption("peak_files", "cache.opt.peak_files", default=True),
        CheckOption("after_effects", "cache.opt.after_effects", default=True),
        FolderOption("ae_location", "cache.opt.ae_location", default=str(after_effects_cache()),
                     optional=True, accepts_drop=False, depends_on="after_effects"),
        # Only a new location resets the ticks: other options must not tick again
        # a version the user chose to keep.
        FileListOption("ae_versions", "cache.opt.ae_versions", depends_on="after_effects",
                       hint_key="cache.ae_hint", affected_by=("ae_location",)),
    ]

    def validate(self, values):
        if not any(values.get(key) for key in CACHE_OPTIONS):
            return tr("cache.err_nothing_ticked")
        location = values.get("location")  # used only by Premiere's caches
        if any(values.get(key) for key in PREMIERE_FOLDERS) and location and not Path(location).is_dir():
            return tr("cache.err_location")
        return self.validate_analyze(values) if values.get("after_effects") else None

    def validate_analyze(self, values):
        location = self.ae_location(values)
        # The standard folder may be missing: After Effects never used, nothing to clean
        if location != after_effects_cache() and not location.is_dir():
            return tr("cache.err_ae_location")
        return None

    def ae_location(self, values) -> Path:
        return Path(values.get("ae_location") or after_effects_cache())

    def analyze(self, values, ctx):
        """The After Effects versions found, with the space each one takes."""
        folders = after_effects_versions(self.ae_location(values))
        if not folders:
            ctx.log(tr("cache.ae_none", location=self.ae_location(values)))
        entries = []
        for done, folder in enumerate(folders, 1):
            if ctx.cancelled:
                break
            size = sum(size_of(file) for file in contents_of(folder)[0])
            ctx.log(tr("cache.folder", folder=folder, size=format_size(size)))
            entries.append(FileEntry(str(folder), size))
            ctx.progress(done, len(folders))
        return entries

    def option_note(self, key, values):
        """Under Premiere's checkboxes: the full path of the folders they empty."""
        if key not in PREMIERE_FOLDERS:
            return ""  # After Effects' path is already in the field below its checkbox
        return "\n".join(str(folder) for folder in self.folders_of(key, values))

    def folders_of(self, key, values) -> list:
        """The folders the checkbox `key` empties."""
        if key == "after_effects":
            chosen = values.get("ae_versions")  # None = not analyzed: every version
            return [folder for folder in after_effects_versions(self.ae_location(values))
                    if chosen is None or str(folder) in chosen]
        location = Path(values.get("location") or standard_cache_location())
        return [location / name for name in PREMIERE_FOLDERS.get(key, ())]

    def run(self, values, ctx):
        folders = [folder for key in CACHE_OPTIONS if values.get(key)
                   for folder in self.folders_of(key, values) if folder.is_dir()]
        if not folders:
            ctx.log(tr("cache.nothing_found"))
            return

        ae_folders = self.folders_of("after_effects", values)
        files, subfolders = [], []
        for folder in folders:
            folder_files, folder_subfolders = contents_of(folder)
            ctx.log(tr("cache.folder", folder=folder,
                       size=format_size(sum(size_of(file) for file in folder_files))))
            files += folder_files
            subfolders += folder_subfolders
            if folder in ae_folders:
                subfolders.append(folder)  # the version's folder goes too
        if not files and not subfolders:
            ctx.log(tr("cache.already_empty"))
            return
        if ctx.dry_run:
            ctx.log(tr("cache.preview_done"))
            return

        # One file at a time: a cache can be 100 GB, so progress and Cancel must
        # work, and a file in use must not stop the others from being deleted.
        freed = errors = 0
        for done, file in enumerate(files, 1):
            if ctx.cancelled:
                ctx.log(tr("cache.stopped"))
                break
            size = size_of(file)
            try:
                file.unlink()
                freed += size
            except OSError as error:
                errors += 1
                if errors <= MAX_ERROR_LINES:
                    ctx.log(tr("cache.error", path=file, error=error))
            ctx.progress(done, len(files))
        remove_empty(subfolders)

        ctx.log("")
        ctx.log(tr("cache.done", size=format_size(freed)))
        if errors:
            ctx.log(tr("cache.done_errors", errors=errors))
