"""Tool: collect a Premiere project and its media in one folder.

A replacement for Premiere's Project Manager that never modifies anything:
- the project file is copied as it is (paths inside it are NOT rewritten);
- all media go in the same folder as the project copy, where Premiere
  finds them by itself when it opens the project;
- the original project and media are never touched.

Files with the same name get a number (clip_001.mov). Premiere cannot find
those by itself: the log and the report list them so they can be relinked.
"""
import os
import shutil
from pathlib import Path

from core.base_tool import CheckOption, FileEntry, FileListOption, FileOption, FolderOption, Tool
from core.i18n import tr
from core.prproj import read_media
from core.util import format_size

CHUNK = 8 * 1024 * 1024  # copy in 8 MB pieces, so Cancel and progress stay responsive


class Cancelled(Exception):
    pass


def unique_folder(folder: Path) -> Path:
    """'Project' -> 'Project (2)' if it already exists."""
    candidate, n = folder, 2
    while candidate.exists():
        candidate = folder.with_name(f"{folder.name} ({n})")
        n += 1
    return candidate


def plan_names(paths: list, reserved: set) -> dict:
    """Destination name for each source path. Repeated names get _001, _002..."""
    taken = {name.lower() for name in reserved}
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

    TEXT = {
        "en": {
            "collect.name": "Collect project",
            "collect.description": (
                "Copies a project and all its media into one folder, without changing "
                "anything inside the project. The original is never touched."
            ),
            "collect.opt.project": "Project",
            "collect.opt.destination": "Destination",
            "collect.opt.unused": "Include files imported but not used in the timeline",
            "collect.opt.proxies": "Include proxies",
            "collect.opt.files": "Files",
            "collect.err_project": "Choose an existing .prproj file.",
            "collect.err_destination": "Choose an existing destination folder.",
            "collect.note_missing": "missing",
            "collect.note_unused": "not in timeline",
            "collect.note_proxy": "proxy",
            "collect.found": "Files in the project: {n} ({size}), of which not in timeline: {unused}.",
            "collect.missing_title": "Missing files (they will not be copied): {n}",
            "collect.destination": "Destination folder: {folder}",
            "collect.plan": "To copy: {n} files + project, {size}. Free space: {free}.",
            "collect.no_space": "Not enough space at the destination: {size} needed, {free} free.",
            "collect.would_copy": "  {name}  ({size})",
            "collect.would_rename": "  {source}  ->  {name}  ({size})  RENAMED",
            "collect.copied": "  OK  {name}",
            "collect.copied_renamed": "  OK  {name}  (renamed, was {source})",
            "collect.error": "  ERROR on {source}: {error}",
            "collect.size_mismatch": "copy incomplete (size differs)",
            "collect.renamed_title": "Renamed because the name was already used ({n}): relink them by hand in Premiere.",
            "collect.preview_done": "Preview: nothing was copied.",
            "collect.done": "Done: {n} files copied ({size}) to {folder}",
            "collect.done_errors": "{errors} errors: see above.",
            "collect.stopped": "Stopped by the user: the destination folder is incomplete.",
            "collect.report_name": "Cutlery - collect report.txt",
            "collect.report_source": "Project: {project}",
        },
        "it": {
            "collect.name": "Raccogli progetto",
            "collect.description": (
                "Copia un progetto e tutti i suoi media in un'unica cartella, senza modificare "
                "nulla dentro il progetto. L'originale non viene mai toccato."
            ),
            "collect.opt.project": "Progetto",
            "collect.opt.destination": "Destinazione",
            "collect.opt.unused": "Includi i file importati ma non usati in timeline",
            "collect.opt.proxies": "Includi i proxy",
            "collect.opt.files": "File",
            "collect.err_project": "Scegli un file .prproj esistente.",
            "collect.err_destination": "Scegli una cartella di destinazione esistente.",
            "collect.note_missing": "mancante",
            "collect.note_unused": "non in timeline",
            "collect.note_proxy": "proxy",
            "collect.found": "File nel progetto: {n} ({size}), di cui non in timeline: {unused}.",
            "collect.missing_title": "File mancanti (non verranno copiati): {n}",
            "collect.destination": "Cartella di destinazione: {folder}",
            "collect.plan": "Da copiare: {n} file + progetto, {size}. Spazio libero: {free}.",
            "collect.no_space": "Spazio insufficiente nella destinazione: servono {size}, liberi {free}.",
            "collect.would_copy": "  {name}  ({size})",
            "collect.would_rename": "  {source}  ->  {name}  ({size})  RINOMINATO",
            "collect.copied": "  OK  {name}",
            "collect.copied_renamed": "  OK  {name}  (rinominato, era {source})",
            "collect.error": "  ERRORE su {source}: {error}",
            "collect.size_mismatch": "copia incompleta (dimensione diversa)",
            "collect.renamed_title": "Rinominati perché il nome era già usato ({n}): vanno ricollegati a mano in Premiere.",
            "collect.preview_done": "Anteprima: non è stato copiato nulla.",
            "collect.done": "Fatto: {n} file copiati ({size}) in {folder}",
            "collect.done_errors": "{errors} errori: vedi sopra.",
            "collect.stopped": "Interrotto dall'utente: la cartella di destinazione è incompleta.",
            "collect.report_name": "Cutlery - report raccolta.txt",
            "collect.report_source": "Progetto: {project}",
        },
    }

    options = [
        FileOption("project", "collect.opt.project", extensions=(".prproj",),
                   file_filter="Premiere Pro (*.prproj)"),
        FolderOption("destination", "collect.opt.destination", accepts_drop=False),
        CheckOption("include_unused", "collect.opt.unused", default=True),
        CheckOption("include_proxies", "collect.opt.proxies", default=True),
        FileListOption("files", "collect.opt.files"),
    ]

    def validate(self, values):
        project = Path(values.get("project") or "")
        if not project.is_file() or project.suffix.lower() != ".prproj":
            return tr("collect.err_project")
        if not values.get("destination") or not Path(values["destination"]).is_dir():
            return tr("collect.err_destination")
        return None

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
        names = plan_names(sources, reserved={project.name})
        renamed = [p for p in sources if names[p] != Path(p).name]
        total = sum(sizes.values()) + project.stat().st_size
        destination = Path(values["destination"])
        free = shutil.disk_usage(destination).free
        target = unique_folder(destination / project.stem)

        ctx.log(tr("collect.destination", folder=target))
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

        target.mkdir(parents=True)
        done_bytes = 0
        last_step = -1

        def advance(n):
            nonlocal done_bytes, last_step
            done_bytes += n
            step = int(done_bytes * 1000 / max(total, 1))
            if step != last_step:  # only when the bar actually moves
                last_step = step
                ctx.progress(step, 1000)

        shutil.copy2(project, target / project.name)
        advance(project.stat().st_size)

        copied, errors, report = 0, 0, []
        try:
            for source in sorted(sources, key=lambda p: names[p].lower()):
                dest = target / names[source]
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
                report.append(f"{source}  ->  {names[source]}")
                if source in renamed:
                    ctx.log(tr("collect.copied_renamed", name=names[source], source=Path(source).name))
                else:
                    ctx.log(tr("collect.copied", name=names[source]))
        except Cancelled:
            ctx.log(tr("collect.stopped"))
            return

        self._log_renamed(renamed, names, ctx)
        self._write_report(target, project, report, renamed, names)
        ctx.log("")
        ctx.log(tr("collect.done", n=copied, size=format_size(total), folder=target))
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

    def _write_report(self, target, project, report, renamed, names):
        lines = [tr("collect.report_source", project=project), ""]
        lines += report
        if renamed:
            lines += ["", tr("collect.renamed_title", n=len(renamed))]
            lines += [f"  {Path(s).name}  ->  {names[s]}" for s in renamed]
        (target / tr("collect.report_name")).write_text("\n".join(lines) + "\n", encoding="utf-8")
