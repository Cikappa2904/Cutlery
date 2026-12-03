"""Tool: empty Premiere's media cache and peak files.

Premiere rebuilds both by itself when it needs them, so emptying them only
frees disk space (the next time a project opens, it takes a bit longer).

Only the *contents* of these folders are deleted, never the folders themselves:

    <cache location>/Media Cache Files   conformed audio and indexes (.cfa, .ims...)
    <cache location>/Media Cache         the database that lists them
    <cache location>/Peak Files          audio waveforms (.pek)

The cache location is Adobe's standard one, or the folder chosen in
Premiere > Preferences > Media Cache. Nothing outside those three folders is
ever touched, whatever location is chosen. Close Premiere first: files it is
using cannot be deleted.
"""
import os
import shutil
import sys
from pathlib import Path

from core.base_tool import CheckOption, FolderOption, Tool
from core.i18n import tr
from core.util import format_size

# Names Premiere gives these folders, in every language
FOLDERS_BY_OPTION = {
    "media_cache": ("Media Cache Files", "Media Cache"),
    "peak_files": ("Peak Files",),
}
MAX_ERROR_LINES = 10  # with Premiere open, every file can fail: don't flood the log


def standard_cache_location() -> Path:
    """Where Premiere keeps its cache when the preferences don't say otherwise."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Adobe" / "Common"
    roaming = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
    return Path(roaming) / "Adobe" / "Common"


def size_of(path: Path) -> int:
    """Bytes of a file, or of everything inside a folder."""
    if not path.is_dir() or path.is_symlink():
        return path.lstat().st_size
    return sum(file.lstat().st_size for file in path.rglob("*") if not file.is_dir())


def delete(path: Path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()  # a link is removed, never what it points to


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
    ]

    def validate(self, values):
        if not values.get("media_cache") and not values.get("peak_files"):
            return tr("cache.err_nothing_ticked")
        location = values.get("location")
        if location and not Path(location).is_dir():
            return tr("cache.err_location")
        return None

    def option_note(self, key, values):
        """Under each checkbox: the full path of the folders it empties."""
        return "\n".join(str(folder) for folder in self.folders_of(key, values))

    def folders_of(self, key, values) -> list:
        """The folders the checkbox `key` empties, in the chosen location."""
        location = Path(values.get("location") or standard_cache_location())
        return [location / name for name in FOLDERS_BY_OPTION.get(key, ())]

    def run(self, values, ctx):
        folders = [folder for key in FOLDERS_BY_OPTION if values.get(key)
                   for folder in self.folders_of(key, values) if folder.is_dir()]
        if not folders:
            location = values.get("location") or standard_cache_location()
            ctx.log(tr("cache.nothing_found", location=location))
            return

        # What will be deleted: everything directly inside each folder
        items = []
        for folder in folders:
            contents = list(folder.iterdir())
            ctx.log(tr("cache.folder", folder=folder,
                       size=format_size(sum(size_of(item) for item in contents))))
            items += contents
        if not items:
            ctx.log(tr("cache.already_empty"))
            return
        if ctx.dry_run:
            ctx.log(tr("cache.preview_done"))
            return

        freed = errors = 0
        for done, item in enumerate(items, 1):
            if ctx.cancelled:
                ctx.log(tr("cache.stopped"))
                break
            size = size_of(item)
            try:
                delete(item)
                freed += size
            except OSError as error:
                errors += 1
                if errors <= MAX_ERROR_LINES:
                    ctx.log(tr("cache.error", path=item, error=error))
            ctx.progress(done, len(items))

        ctx.log("")
        ctx.log(tr("cache.done", size=format_size(freed)))
        if errors:
            ctx.log(tr("cache.done_errors", errors=errors))
