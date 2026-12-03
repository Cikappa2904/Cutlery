"""Tool: collect a Premiere project and its media.

A replacement for Premiere's Project Manager that never modifies anything.
Inside the chosen destination it creates exactly two things:

    Destination/
    ├── File di montaggio/     all the media, in one folder
    └── <Project>.prproj       the project, copied as it is

- paths inside the project are NOT rewritten;
- the original project and media are never touched;
- if the destination already contains either of the two, nothing is copied.

Files with the same name get a number (clip_001.mov). Premiere cannot find
those by itself: the log lists them so they can be relinked.
"""
import os
import shutil
from pathlib import Path

from core.base_tool import CheckOption, FileEntry, FileListOption, FileOption, FolderOption, Tool
from core.i18n import tr
from core.prproj import read_media
from core.util import format_size

CHUNK = 8 * 1024 * 1024  # copy in 8 MB pieces, so Cancel and progress stay responsive
MEDIA_FOLDER = "File di montaggio"  # same name in every language: it is the team's convention


class Cancelled(Exception):
    pass


def plan_names(paths: list) -> dict:
    """Destination name for each source path. Repeated names get _001, _002..."""
    taken = set()
    names = {}
    for path in sorted(paths, key=lambda p: Path(p).name.lower()):
        source = Path(path)
        name = source.name
        n = 1
        while name.lower() in taken:
            name = f"{source.stem}_{n:03d}{source.suffix}"
            n += 1
        taken.add(name.lower())
        names[path] = name
    return names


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
        project = Path(values["project"])
        if not values.get("destination") or not Path(values["destination"]).is_dir():
            return tr("collect.err_destination")
        return self._conflict(Path(values["destination"]), project)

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

        available = [e for e in entries if e.available]
        ctx.log(tr("collect.found", n=len(entries), size=format_size(sum(e.size for e in available)),
                   unused=sum("unused" in e.tags for e in entries)))
        missing = [e for e in entries if not e.available]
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
        if values.get("files") is None:
            # No analysis in the window: analyze now and take what the options say.
            entries = self.analyze(values, ctx)
            sources = [e.path for e in entries if self.is_selected(e, values)]
            ctx.log("")
        else:
            sources = [p for p in values["files"] if os.path.isfile(p)]

        sizes = {p: os.path.getsize(p) for p in sources}
        names = plan_names(sources)
        renamed = [p for p in sources if names[p] != Path(p).name]
        total = sum(sizes.values()) + project.stat().st_size
        destination = Path(values["destination"])
        free = shutil.disk_usage(destination).free
        media_folder = destination / MEDIA_FOLDER
        project_copy = destination / project.name

        conflict = self._conflict(destination, project)
        if conflict:
            ctx.log(conflict)
            return
        ctx.log(tr("collect.destination", project=project_copy, media=media_folder))
        ctx.log(tr("collect.plan", n=len(sources), size=format_size(total), free=format_size(free)))
        if total > free:
            ctx.log(tr("collect.no_space", size=format_size(total), free=format_size(free)))
            return

        if ctx.dry_run:
            for source in sorted(sources, key=lambda p: sizes[p], reverse=True):
                key = "collect.would_rename" if source in renamed else "collect.would_copy"
                ctx.log(tr(key, source=source, name=names[source], size=format_size(sizes[source])))
            self._log_renamed(renamed, names, ctx)
            ctx.log("")
            ctx.log(tr("collect.preview_done"))
            return

        media_folder.mkdir()
        done_bytes = 0
        last_step = -1

        def advance(n):
            nonlocal done_bytes, last_step
            done_bytes += n
            step = int(done_bytes * 1000 / max(total, 1))
            if step != last_step:  # only when the bar actually moves
                last_step = step
                ctx.progress(step, 1000)

        shutil.copy2(project, project_copy)  # byte for byte, nothing inside is changed
        advance(project.stat().st_size)

        copied, errors = 0, 0
        try:
            for source in sorted(sources, key=lambda p: names[p].lower()):
                dest = media_folder / names[source]
                try:
                    self._copy(Path(source), dest, ctx, advance)
                    if dest.stat().st_size != sizes[source]:
                        raise OSError(tr("collect.size_mismatch"))
                except Cancelled:
                    raise
                except Exception as e:
                    errors += 1
                    ctx.log(tr("collect.error", source=source, error=e))
                    continue
                copied += 1
                if source in renamed:
                    ctx.log(tr("collect.copied_renamed", name=names[source], source=Path(source).name))
                else:
                    ctx.log(tr("collect.copied", name=names[source]))
        except Cancelled:
            ctx.log(tr("collect.stopped"))
            return

        self._log_renamed(renamed, names, ctx)
        ctx.log("")
        ctx.log(tr("collect.done", n=copied, size=format_size(total), folder=destination))
        if errors:
            ctx.log(tr("collect.done_errors", errors=errors))

    def _copy(self, source: Path, dest: Path, ctx, advance):
        try:
            with open(source, "rb") as fin, open(dest, "wb") as fout:
                while chunk := fin.read(CHUNK):
                    if ctx.cancelled:
                        raise Cancelled()
                    fout.write(chunk)
                    advance(len(chunk))
            shutil.copystat(source, dest)
        except BaseException:
            dest.unlink(missing_ok=True)  # never leave half-copied files behind
            raise

    def _log_renamed(self, renamed, names, ctx):
        if renamed:
            ctx.log("")
            ctx.log(tr("collect.renamed_title", n=len(renamed)))
            for source in renamed:
                ctx.log(f"  {Path(source).name}  ->  {names[source]}   ({source})")

    def _conflict(self, destination: Path, project: Path):
        """Error message if the destination already holds what we would create."""
        for existing in (destination / MEDIA_FOLDER, destination / project.name):
            if existing.exists():
                return tr("collect.err_exists", name=existing.name)
        return None
