"""Tool: empty Premiere's media cache and peak files, and After Effects' disk cache.

Premiere and After Effects rebuild them when needed, so emptying them only
frees disk space (the next time a project opens, it takes a bit longer).

Only the *contents* of these folders are deleted, never the folders themselves:

    <cache location>/Media Cache Files   conformed audio and indexes (.cfa, .ims...)
    <cache location>/Media Cache         the database that lists them
    <cache location>/Peak Files          audio waveforms (.pek)
    After Effects' cache folder          rendered previews, one folder per version
        macOS:   ~/Library/Caches/Adobe/After Effects
        Windows: %LOCALAPPDATA%/Temp/Adobe/After Effects

The cache location is Adobe's standard one, or the folder chosen in
Premiere > Preferences > Media Cache. Nothing outside those folders is ever
touched, whatever location is chosen. Close Premiere and After Effects first:
files they are using cannot be deleted.
"""
import os
import sys
import tempfile
from pathlib import Path

from core.base_tool import CheckOption, FolderOption, Tool
from core.i18n import tr
from core.util import format_size

# Names Premiere gives these folders, in every language
PREMIERE_FOLDERS = {
    "media_cache": ("Media Cache Files", "Media Cache"),
    "peak_files": ("Peak Files",),
}
CACHE_OPTIONS = (*PREMIERE_FOLDERS, "after_effects")  # the checkboxes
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
    ]

    def validate(self, values):
        if not any(values.get(key) for key in CACHE_OPTIONS):
            return tr("cache.err_nothing_ticked")
        location = values.get("location")  # used only by Premiere's caches
        if any(values.get(key) for key in PREMIERE_FOLDERS) and location and not Path(location).is_dir():
            return tr("cache.err_location")
        return None

    def option_note(self, key, values):
        """Under each checkbox: the full path of the folders it empties."""
        return "\n".join(str(folder) for folder in self.folders_of(key, values))

    def folders_of(self, key, values) -> list:
        """The folders the checkbox `key` empties."""
        if key == "after_effects":
            return [after_effects_cache()]
        location = Path(values.get("location") or standard_cache_location())
        return [location / name for name in PREMIERE_FOLDERS.get(key, ())]

    def run(self, values, ctx):
        folders = [folder for key in CACHE_OPTIONS if values.get(key)
                   for folder in self.folders_of(key, values) if folder.is_dir()]
        if not folders:
            ctx.log(tr("cache.nothing_found"))
            return

        files, subfolders = [], []
        for folder in folders:
            folder_files, folder_subfolders = contents_of(folder)
            ctx.log(tr("cache.folder", folder=folder,
                       size=format_size(sum(size_of(file) for file in folder_files))))
            files += folder_files
            subfolders += folder_subfolders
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
