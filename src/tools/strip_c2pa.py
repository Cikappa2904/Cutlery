"""Tool: remove Content Credentials (C2PA) from PNG files.

The PNGs are taken from a folder (and its subfolders), or from a Premiere
project: every PNG imported in it, wherever it is on disk.

Pixels are not recompressed: only the C2PA metadata chunks are removed, so the
image stays bit-for-bit identical. Each cleaned file keeps its name and path,
so Premiere links stay valid.

Originals are moved (optional) to a folder next to the chosen folder or
project, named "<FOLDER>_originali_c2pa" / "<Project>_originali_c2pa", with
the same subfolders and "_originale" added to the file name. PNGs without
C2PA are never touched, and the project file itself is never changed.

Also usable from the command line (from the src folder):
    python -m tools.strip_c2pa FOLDER [--preview] [--no-backup]
"""
import os
import shutil
import struct
import zlib
from pathlib import Path

from core.base_tool import CheckOption, ChoiceOption, FileOption, FolderOption, Tool
from core.i18n import tr
from core.prproj import read_media
from core.util import unused_path

# Names kept from the original script, so existing backups look the same.
BACKUP_FOLDER_SUFFIX = "_originali_c2pa"
BACKUP_FILE_SUFFIX = "_originale"
TMP_SUFFIX = ".c2pa_tmp"

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

# caBX = official C2PA chunk in PNG files.
DROP_CHUNKS = {b"caBX"}
# Text/XMP chunks: removed only if they mention C2PA / provenance.
TEXT_CHUNKS = {b"iTXt", b"tEXt", b"zTXt"}
MARKERS = (b"c2pa", b"C2PA", b"jumbf", b"provenance", b"contentcredentials")


# --- PNG cleaning (same logic as pulisci_c2pa_png.py) ----------------------------

def text_has_c2pa(chunk_type: bytes, data: bytes) -> bool:
    """Whether a text chunk mentions C2PA (compressed text is unpacked first)."""
    text = data
    if chunk_type == b"zTXt":
        try:
            # keyword\0 method compressed-text
            keyword_end = data.index(b"\x00")
            text = data[:keyword_end] + zlib.decompress(data[keyword_end + 2:])
        except Exception:
            pass  # unreadable: search the raw bytes
    elif chunk_type == b"iTXt":
        try:
            # keyword\0 compressed-flag method language\0 translated-keyword\0 text
            keyword_end = data.index(b"\x00")
            compressed = data[keyword_end + 1] == 1
            rest = data[keyword_end + 3:]
            rest = rest[rest.index(b"\x00") + 1:]  # skip language
            rest = rest[rest.index(b"\x00") + 1:]  # skip translated keyword
            text = data[:keyword_end] + (zlib.decompress(rest) if compressed else rest)
        except Exception:
            pass
    return any(marker in text for marker in MARKERS)


def clean_png(data: bytes):
    """Returns (cleaned bytes, list of removed chunk names)."""
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError(tr("strip_c2pa.err_not_png"))
    cleaned = bytearray(PNG_SIGNATURE)
    removed = []
    position = len(PNG_SIGNATURE)
    # Each chunk: 4-byte length, 4-byte type, data, 4-byte CRC
    while position + 8 <= len(data):
        length, chunk_type = struct.unpack(">I4s", data[position:position + 8])
        chunk_end = position + 12 + length
        chunk_data = data[position + 8:position + 8 + length]
        if chunk_type in DROP_CHUNKS or (chunk_type in TEXT_CHUNKS and text_has_c2pa(chunk_type, chunk_data)):
            removed.append(chunk_type.decode("latin-1"))
        else:
            cleaned += data[position:chunk_end]
        position = chunk_end
        if chunk_type == b"IEND":
            break
    return bytes(cleaned), removed


# --- The tool ----------------------------------------------------------------------

class StripC2PA(Tool):
    id = "strip_c2pa"
    name_key = "strip_c2pa.name"
    description_key = "strip_c2pa.description"

    options = [
        ChoiceOption("source", "strip_c2pa.opt.source", default="folder", choices=[
            ("folder", "strip_c2pa.source.folder"),
            ("project", "strip_c2pa.source.project"),
        ]),
        FolderOption("folder", "strip_c2pa.opt.folder", depends_on="source=folder"),
        FileOption("project", "strip_c2pa.opt.project", extensions=(".prproj",),
                   file_filter="Premiere Pro (*.prproj)", depends_on="source=project"),
        CheckOption("backup", "strip_c2pa.opt.backup", default=True),
        FolderOption("backup_folder", "strip_c2pa.opt.backup_folder",
                     optional=True, accepts_drop=False, depends_on="backup"),
    ]

    def validate(self, values):
        if values.get("source") == "project":
            project = Path(values.get("project") or "")
            if not project.is_file() or project.suffix.lower() != ".prproj":
                return tr("strip_c2pa.err_no_project")
        elif not values.get("folder") or not Path(values["folder"]).is_dir():
            return tr("strip_c2pa.err_no_folder")
        if values.get("backup") and values.get("backup_folder") \
                and not Path(values["backup_folder"]).is_dir():
            return tr("strip_c2pa.err_no_backup_folder")
        return None

    def run(self, values, ctx):
        # names: the short name of each file, used in the log and inside the backup folder
        if values.get("source") == "project":
            files, names, backup_root = self.project_pngs(values, ctx)
        else:
            files, names, backup_root = self.folder_pngs(values, ctx)
        backup = values.get("backup", True)
        if not ctx.dry_run:
            ctx.log(tr("strip_c2pa.backup_at", folder=backup_root) if backup else tr("strip_c2pa.no_backup"))
        ctx.log("")

        cleaned = errors = 0
        for index, path in enumerate(files):
            if ctx.cancelled:
                ctx.log(tr("strip_c2pa.stopped"))
                break
            ctx.progress(index, len(files))
            try:
                if self.clean_file(path, names[path], backup_root if backup else None, ctx):
                    cleaned += 1
            except Exception as error:
                errors += 1
                ctx.log(tr("strip_c2pa.error", file=names[path], error=error))
        else:
            ctx.progress(len(files), len(files))

        ctx.log("")
        key = "strip_c2pa.summary_preview" if ctx.dry_run else "strip_c2pa.summary"
        summary = tr(key, n=cleaned, total=len(files))
        if errors:
            summary += " " + tr("strip_c2pa.summary_errors", errors=errors)
        ctx.log(summary)

    # --- Which PNGs --------------------------------------------------------------

    def folder_pngs(self, values, ctx):
        """Every PNG in the folder and its subfolders.
        Backup: "<FOLDER>_originali_c2pa" next to the folder."""
        root = Path(values["folder"]).resolve()
        backup_root = self.backup_parent(values, root.parent) / f"{root.name}{BACKUP_FOLDER_SUFFIX}"
        files = sorted(
            path for path in root.rglob("*")
            if path.is_file() and path.suffix.lower() == ".png" and not path.is_relative_to(backup_root)
        )
        ctx.log(tr("strip_c2pa.start", folder=root))
        return files, {path: path.relative_to(root) for path in files}, backup_root

    def project_pngs(self, values, ctx):
        """Every PNG imported in the project, wherever it is.
        Backup: "<Project>_originali_c2pa" next to the project."""
        project = Path(values["project"]).resolve()
        backup_root = self.backup_parent(values, project.parent) / f"{project.stem}{BACKUP_FOLDER_SUFFIX}"
        pngs = [media for media in read_media(project) if media.path.lower().endswith(".png")]
        files = sorted(Path(media.path) for media in pngs if media.exists)
        ctx.log(tr("strip_c2pa.start_project", project=project, n=len(files)))
        for media in pngs:
            if not media.exists:
                ctx.log(tr("strip_c2pa.missing", file=media.path))
        return files, short_names(files), backup_root

    def backup_parent(self, values, default: Path) -> Path:
        """The folder chosen for backups, or `default` if none was chosen."""
        return Path(values["backup_folder"]).resolve() if values.get("backup_folder") else default

    # --- One file ------------------------------------------------------------------

    def clean_file(self, path: Path, name: Path, backup_root, ctx) -> bool:
        """Cleans one file. Returns True if it had C2PA.
        `name` is its short name, also its place inside backup_root."""
        cleaned, removed = clean_png(path.read_bytes())
        if not removed:
            ctx.log(tr("strip_c2pa.nothing", file=name))
            return False
        chunks = ", ".join(removed)

        if ctx.dry_run:
            ctx.log(tr("strip_c2pa.would_clean", file=name, chunks=chunks))
            return True

        # 1) write the cleaned version to a temporary file next to the original
        tmp = path.with_name(path.name + TMP_SUFFIX)
        tmp.write_bytes(cleaned)

        if backup_root is None:
            # 2) no backup: replace the original directly
            os.replace(tmp, path)
            ctx.log(tr("strip_c2pa.cleaned", file=name, chunks=chunks))
            return True

        # 2) move the original to the backup folder, renamed
        backup_dir = backup_root / name.parent
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = unused_path(backup_dir / f"{path.stem}{BACKUP_FILE_SUFFIX}{path.suffix}", separator="_")
        try:
            shutil.move(str(path), str(backup))
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        # 3) put the cleaned version in place of the original (same name)
        os.replace(tmp, path)
        ctx.log(tr("strip_c2pa.cleaned_backup", file=name, chunks=chunks,
                   dest=backup.relative_to(backup_root.parent)))
        return True


def short_names(files: list) -> dict:
    """Each file's path from the folder all of them share:
    D:/Job/gfx/a.png and D:/Job/stills/b.png -> gfx/a.png and stills/b.png.
    When the files are on different drives, the name starts with the drive (D/gfx/a.png)."""
    by_drive = {}
    for path in files:
        by_drive.setdefault(path.anchor, []).append(path)
    names = {}
    for drive, group in by_drive.items():
        shared = Path(os.path.commonpath(group)) if len(group) > 1 else group[0].parent
        prefix = Path(drive.strip("\\/:") or "root") if len(by_drive) > 1 else Path()
        for path in group:
            names[path] = prefix / path.relative_to(shared)
    return names


# --- Command line -------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    from core import i18n
    from core.base_tool import ConsoleContext

    parser = argparse.ArgumentParser(description="Remove C2PA metadata from PNG files.")
    parser.add_argument("folder")
    parser.add_argument("--preview", action="store_true", help="report only, change nothing")
    parser.add_argument("--no-backup", action="store_true", help="overwrite originals")
    parser.add_argument("--lang", default="it", choices=list(i18n.LANGUAGES))
    args = parser.parse_args()

    i18n.load_app_strings()
    i18n.set_language(args.lang)
    tool = StripC2PA()
    values = {"source": "folder", "folder": args.folder, "backup": not args.no_backup, "backup_folder": ""}
    problem = tool.validate(values)
    if problem:
        raise SystemExit(problem)
    tool.run(values, ConsoleContext(dry_run=args.preview))
