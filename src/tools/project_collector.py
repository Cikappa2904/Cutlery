"""Tool: collect a Premiere project and its media.

A replacement for Premiere's Project Manager that never modifies anything.
Inside the chosen destination it creates only these things:

    Destination/
    ├── File di montaggio/     all the media, in one folder
    ├── <Project> Masks/       the project's masks (only if it has any)
    └── <Project>.prproj       the project, copied as it is

- paths inside the project are NOT rewritten;
- the original project and media are never touched;
- if the destination already contains any of them, nothing is copied;
- masks are always copied, all of them: Premiere keeps them as .prmf files in
  "<Project> Masks" next to the project, so folder and file names stay the same;
- optionally, Content Credentials (C2PA) are removed from the copied PNGs and
  videos (only the copies: the originals stay as they are).

Files with the same name get a number (clip_001.mov). Premiere cannot find
those by itself: the log lists them so they can be relinked.
"""
import os
import shutil
from pathlib import Path

from core.base_tool import CheckOption, FileEntry, FileListOption, FileOption, FolderOption, Tool
from core.c2pa import remove_in_place
from core.i18n import tr
from core.prproj import masks_folder, read_media
from core.util import copy_file_info, copy_with_info, format_size

CHUNK_SIZE = 8 * 1024 * 1024  # copy in 8 MB pieces, so Cancel and progress stay responsive
MEDIA_FOLDER = "File di montaggio"  # same name in every language: it is the team's convention


class Cancelled(Exception):
    pass


def plan_names(paths: list) -> dict:
    """Name in the media folder for each source path. Repeated names get _001, _002..."""
    taken = set()
    names = {}
    for path in sorted(paths, key=lambda p: Path(p).name.lower()):
        source = Path(path)
        name = source.name
        number = 1
        while name.lower() in taken:
            name = f"{source.stem}_{number:03d}{source.suffix}"
            number += 1
        taken.add(name.lower())
        names[path] = name
    return names


def find_masks(project: Path) -> list:
    """All files in the project's masks folder; empty when there is no folder."""
    return sorted(path for path in masks_folder(project).rglob("*") if path.is_file())


class ProjectCollector(Tool):
    id = "project_collector"
    name_key = "collect.name"
    description_key = "collect.description"

    options = [
        FileOption("project", "collect.opt.project", extensions=(".prproj",),
                   file_filter="Premiere Pro (*.prproj)"),
        FolderOption("destination", "collect.opt.destination", accepts_drop=False),
        CheckOption("include_unused", "collect.opt.unused", default=True),
        CheckOption("include_proxies", "collect.opt.proxies", default=True),
        CheckOption("strip_c2pa", "collect.opt.strip_c2pa", default=False),
        FileListOption("files", "collect.opt.files"),
    ]

    def validate_analyze(self, values):
        project = Path(values.get("project") or "")
        if not project.is_file() or project.suffix.lower() != ".prproj":
            return tr("collect.err_project")
        return None

    def validate(self, values):
        problem = self.validate_analyze(values)
        if problem:
            return problem
        if not values.get("destination") or not Path(values["destination"]).is_dir():
            return tr("collect.err_destination")
        return self._conflict(Path(values["destination"]), Path(values["project"]))

    # --- Analysis ----------------------------------------------------------------------

    def analyze(self, values, ctx):
        entries = []
        for media in read_media(values["project"]):
            tags, notes = set(), []
            if not media.exists:
                notes.append(tr("collect.note_missing"))
            if not media.used:
                tags.add("unused")
                notes.append(tr("collect.note_unused"))
            if media.proxy:
                tags.add("proxy")
                notes.append(tr("collect.note_proxy"))
            entries.append(FileEntry(media.path, media.size, ", ".join(notes), media.exists, tags))

        found_size = sum(entry.size for entry in entries if entry.available)
        unused = sum("unused" in entry.tags for entry in entries)
        ctx.log(tr("collect.found", n=len(entries), size=format_size(found_size), unused=unused))
        missing = [entry for entry in entries if not entry.available]
        if missing:
            ctx.log(tr("collect.missing_title", n=len(missing)))
            for entry in missing:
                ctx.log(f"  {entry.path}")
        return entries

    def is_selected(self, entry, values):
        if not entry.available:
            return False
        if "unused" in entry.tags and not values.get("include_unused", True):
            return False
        if "proxy" in entry.tags and not values.get("include_proxies", True):
            return False
        return True

    # --- Copy ----------------------------------------------------------------------------

    def run(self, values, ctx):
        project = Path(values["project"])
        destination = Path(values["destination"])
        conflict = self._conflict(destination, project)
        if conflict:
            ctx.log(conflict)
            return

        if values.get("files") is None:
            # No analysis in the window: analyze now and take what the options say.
            entries = self.analyze(values, ctx)
            sources = [entry.path for entry in entries if self.is_selected(entry, values)]
            ctx.log("")
        else:
            sources = [path for path in values["files"] if os.path.isfile(path)]

        sizes = {source: os.path.getsize(source) for source in sources}
        names = plan_names(sources)
        renamed = {source for source in sources if names[source] != Path(source).name}
        project_size = project.stat().st_size
        masks = find_masks(project)
        masks_size = sum(mask.stat().st_size for mask in masks)
        total_size = sum(sizes.values()) + masks_size + project_size
        free_space = shutil.disk_usage(destination).free
        media_folder = destination / MEDIA_FOLDER
        project_copy = destination / project.name

        ctx.log(tr("collect.destination", project=project_copy, media=media_folder))
        ctx.log(tr("collect.plan", n=len(sources), size=format_size(total_size),
                   free=format_size(free_space)))
        if masks:
            ctx.log(tr("collect.masks_plan", n=len(masks), size=format_size(masks_size),
                       folder=masks_folder(project).name))
        if total_size > free_space:
            ctx.log(tr("collect.no_space", size=format_size(total_size), free=format_size(free_space)))
            return

        if ctx.dry_run:
            for source in sorted(sources, key=lambda s: sizes[s], reverse=True):
                key = "collect.would_rename" if source in renamed else "collect.would_copy"
                ctx.log(tr(key, source=source, name=names[source], size=format_size(sizes[source])))
            self._log_renamed(sources, renamed, names, ctx)
            ctx.log("")
            ctx.log(tr("collect.preview_done"))
            return

        progress = _ByteProgress(total_size, ctx)
        media_folder.mkdir()
        copy_with_info(project, project_copy)  # byte for byte, nothing inside is changed
        progress.add(project_size)

        copied = errors = c2pa_removed = 0
        try:
            masks_copied = self._copy_masks(project, masks, destination, ctx, progress)
            errors += len(masks) - masks_copied
            for source in sorted(sources, key=lambda s: names[s].lower()):
                target = media_folder / names[source]
                try:
                    _copy_file(Path(source), target, ctx, progress)
                except Cancelled:
                    raise
                except Exception as error:
                    errors += 1
                    ctx.log(tr("collect.error", source=source, error=error))
                    continue
                copied += 1
                if source in renamed:
                    ctx.log(tr("collect.copied_renamed", name=names[source], source=Path(source).name))
                else:
                    ctx.log(tr("collect.copied", name=names[source]))
                if values.get("strip_c2pa") and self._strip_c2pa(target, ctx):
                    c2pa_removed += 1
        except Cancelled:
            ctx.log(tr("collect.stopped"))
            return

        self._log_renamed(sources, renamed, names, ctx)
        ctx.log("")
        ctx.log(tr("collect.done", n=copied, size=format_size(total_size), folder=destination))
        if masks:
            ctx.log(tr("collect.masks_done", n=masks_copied))
        if values.get("strip_c2pa"):
            ctx.log(tr("collect.c2pa_done", n=c2pa_removed))
        if errors:
            ctx.log(tr("collect.done_errors", errors=errors))

    def _copy_masks(self, project: Path, masks: list, destination: Path, ctx, progress) -> int:
        """Copies the masks next to the project copy. Returns how many were copied."""
        source_folder = masks_folder(project)
        copied = 0
        for mask in masks:
            target = destination / source_folder.name / mask.relative_to(source_folder)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                _copy_file(mask, target, ctx, progress)
            except Cancelled:
                raise
            except Exception as error:
                ctx.log(tr("collect.error", source=mask, error=error))
                continue
            copied += 1
        return copied

    def _strip_c2pa(self, copy: Path, ctx) -> bool:
        """Removes C2PA from a copied file (never from the original).
        A problem here is only reported: the copy itself is fine."""
        try:
            removed = remove_in_place(copy)
        except (OSError, ValueError) as error:
            ctx.log(tr("collect.c2pa_error", name=copy.name, error=error))
            return False
        if removed:
            ctx.log(tr("collect.c2pa_removed", name=copy.name, chunks=", ".join(removed)))
        return bool(removed)

    def _log_renamed(self, sources, renamed, names, ctx):
        if renamed:
            ctx.log("")
            ctx.log(tr("collect.renamed_title", n=len(renamed)))
            for source in sources:
                if source in renamed:
                    ctx.log(f"  {Path(source).name}  ->  {names[source]}   ({source})")

    def _conflict(self, destination: Path, project: Path):
        """Error message if the destination already holds what we would create."""
        created = [destination / MEDIA_FOLDER, destination / project.name]
        if find_masks(project):
            created.append(destination / masks_folder(project).name)
        for existing in created:
            if existing.exists():
                return tr("collect.err_exists", name=existing.name)
        return None


class _ByteProgress:
    """Turns copied bytes into progress bar steps (per mille), updating
    the bar only when it actually moves."""

    def __init__(self, total_bytes: int, ctx):
        self.total_bytes = max(total_bytes, 1)
        self.done_bytes = 0
        self.last_step = -1
        self.ctx = ctx

    def add(self, byte_count: int):
        self.done_bytes += byte_count
        step = self.done_bytes * 1000 // self.total_bytes
        if step != self.last_step:
            self.last_step = step
            self.ctx.progress(step, 1000)


def _copy_file(source: Path, target: Path, ctx, progress: _ByteProgress):
    """Copies in chunks, so it can stop on Cancel. A half-copied file is deleted."""
    try:
        with open(source, "rb") as source_file, open(target, "wb") as target_file:
            while chunk := source_file.read(CHUNK_SIZE):
                if ctx.cancelled:
                    raise Cancelled()
                target_file.write(chunk)
                progress.add(len(chunk))
        if target.stat().st_size != source.stat().st_size:
            raise OSError(tr("collect.size_mismatch"))
    except BaseException:
        target.unlink(missing_ok=True)  # never leave half-copied files behind
        raise
    copy_file_info(source, target)
