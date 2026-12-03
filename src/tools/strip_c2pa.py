"""Tool: remove Content Credentials (C2PA) from PNG files.

Pixels are not recompressed: only the C2PA metadata chunks are removed, so the
image stays bit-for-bit identical. Each cleaned file keeps its name and path,
so Premiere links stay valid.

Originals are moved (optional) to a folder next to the chosen one, named
"<FOLDER>_originali_c2pa", with the same subfolders and "_originale" added to
the file name. PNGs without C2PA are never touched.

Also usable from the command line (from the src folder):
    python -m tools.strip_c2pa FOLDER [--preview] [--no-backup]
"""
import os
import shutil
import struct
import zlib
from pathlib import Path

from core.base_tool import CheckOption, FolderOption, Tool
from core.i18n import tr

# Names kept from the original script, so existing backups look the same.
BACKUP_FOLDER_SUFFIX = "_originali_c2pa"
BACKUP_FILE_SUFFIX = "_originale"
TMP_SUFFIX = ".c2pa_tmp"

PNG_SIG = b"\x89PNG\r\n\x1a\n"

# caBX = official C2PA chunk in PNG files.
DROP_CHUNKS = {b"caBX"}
# Text/XMP chunks: removed only if they mention C2PA / provenance.
TEXT_CHUNKS = {b"iTXt", b"tEXt", b"zTXt"}
MARKERS = (b"c2pa", b"C2PA", b"jumbf", b"provenance", b"contentcredentials")


# --- PNG cleaning (same logic as pulisci_c2pa_png.py) ----------------------------

def text_has_c2pa(ctype: bytes, data: bytes) -> bool:
    payload = data
    if ctype == b"zTXt":
        try:
            sep = data.index(b"\x00")
            payload = data[:sep] + zlib.decompress(data[sep + 2:])
        except Exception:
            pass
    elif ctype == b"iTXt":
        try:
            # keyword\0 flag method lang\0 transkw\0 text
            kw_end = data.index(b"\x00")
            flag = data[kw_end + 1]
            rest = data[kw_end + 3:]
            rest = rest[rest.index(b"\x00") + 1:]
            rest = rest[rest.index(b"\x00") + 1:]
            payload = data[:kw_end] + (zlib.decompress(rest) if flag == 1 else rest)
        except Exception:
            pass
    return any(m in payload for m in MARKERS)


def clean_png(data: bytes):
    """Returns (cleaned bytes, list of removed chunk names)."""
    if not data.startswith(PNG_SIG):
        raise ValueError(tr("strip_c2pa.err_not_png"))
    out = bytearray(PNG_SIG)
    removed = []
    pos = len(PNG_SIG)
    while pos < len(data):
        if pos + 8 > len(data):
            break
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        end = pos + 12 + length
        chunk = data[pos:end]
        cdata = data[pos + 8:pos + 8 + length]
        if ctype in DROP_CHUNKS or (ctype in TEXT_CHUNKS and text_has_c2pa(ctype, cdata)):
            removed.append(ctype.decode("latin-1"))
        else:
            out += chunk
        pos = end
        if ctype == b"IEND":
            break
    return bytes(out), removed


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    i = 2
    while True:
        candidate = p.with_name(f"{p.stem}_{i}{p.suffix}")
        if not candidate.exists():
            return candidate
        i += 1


def is_inside(path: Path, folder: Path) -> bool:
    try:
        path.relative_to(folder)
        return True
    except ValueError:
        return False


# --- The tool ----------------------------------------------------------------------

class StripC2PA(Tool):
    id = "strip_c2pa"
    name_key = "strip_c2pa.name"
    description_key = "strip_c2pa.description"

    TEXT = {
        "en": {
            "strip_c2pa.name": "Remove Content Credentials",
            "strip_c2pa.description": (
                "Removes C2PA metadata from PNG files that can break renders. "
                "Pixels stay identical and Premiere links stay valid."
            ),
            "strip_c2pa.opt.folder": "Folder",
            "strip_c2pa.opt.backup": "Keep a backup of the originals",
            "strip_c2pa.opt.backup_folder": "Backup in",
            "strip_c2pa.err_no_folder": "Choose an existing folder.",
            "strip_c2pa.err_no_backup_folder": "The backup folder does not exist.",
            "strip_c2pa.err_not_png": "not a valid PNG",
            "strip_c2pa.start": "Folder: {folder}",
            "strip_c2pa.backup_at": "Originals backup: {folder}",
            "strip_c2pa.no_backup": "Backup disabled: originals will be overwritten.",
            "strip_c2pa.nothing": "  ok, nothing to remove: {file}",
            "strip_c2pa.would_clean": "  TO CLEAN: {file}  (C2PA found: {chunks})",
            "strip_c2pa.cleaned": "  CLEANED: {file}  (removed: {chunks})",
            "strip_c2pa.cleaned_backup": "  CLEANED: {file}  (removed: {chunks}; original -> {dest})",
            "strip_c2pa.error": "  ERROR on {file}: {error}",
            "strip_c2pa.summary": "Done: {n} PNG cleaned out of {total} found.",
            "strip_c2pa.summary_preview": "Preview: {n} PNG to clean out of {total} found. Nothing was changed.",
            "strip_c2pa.summary_errors": "{errors} errors.",
            "strip_c2pa.stopped": "Stopped by the user.",
        },
        "it": {
            "strip_c2pa.name": "Rimuovi Content Credentials",
            "strip_c2pa.description": (
                "Toglie dai PNG i metadati C2PA che possono bloccare il render. "
                "I pixel restano identici e i link di Premiere restano validi."
            ),
            "strip_c2pa.opt.folder": "Cartella",
            "strip_c2pa.opt.backup": "Tieni un backup degli originali",
            "strip_c2pa.opt.backup_folder": "Backup in",
            "strip_c2pa.err_no_folder": "Scegli una cartella esistente.",
            "strip_c2pa.err_no_backup_folder": "La cartella di backup non esiste.",
            "strip_c2pa.err_not_png": "non è un PNG valido",
            "strip_c2pa.start": "Cartella: {folder}",
            "strip_c2pa.backup_at": "Backup originali: {folder}",
            "strip_c2pa.no_backup": "Backup disattivato: gli originali verranno sovrascritti.",
            "strip_c2pa.nothing": "  ok, niente da togliere: {file}",
            "strip_c2pa.would_clean": "  DA PULIRE: {file}  (C2PA trovato: {chunks})",
            "strip_c2pa.cleaned": "  PULITO: {file}  (rimossi: {chunks})",
            "strip_c2pa.cleaned_backup": "  PULITO: {file}  (rimossi: {chunks}; originale -> {dest})",
            "strip_c2pa.error": "  ERRORE su {file}: {error}",
            "strip_c2pa.summary": "Fatto: {n} PNG puliti su {total} trovati.",
            "strip_c2pa.summary_preview": "Anteprima: {n} PNG da pulire su {total} trovati. Nessun file modificato.",
            "strip_c2pa.summary_errors": "{errors} errori.",
            "strip_c2pa.stopped": "Interrotto dall'utente.",
        },
    }

    options = [
        FolderOption("folder", "strip_c2pa.opt.folder"),
        CheckOption("backup", "strip_c2pa.opt.backup", default=True),
        FolderOption("backup_folder", "strip_c2pa.opt.backup_folder",
                     optional=True, accepts_drop=False, depends_on="backup"),
    ]

    def validate(self, values):
        if not values.get("folder") or not Path(values["folder"]).is_dir():
            return tr("strip_c2pa.err_no_folder")
        if values.get("backup") and values.get("backup_folder") \
                and not Path(values["backup_folder"]).is_dir():
            return tr("strip_c2pa.err_no_backup_folder")
        return None

    def run(self, values, ctx):
        root = Path(values["folder"]).resolve()
        backup = values.get("backup", True)
        # Default: next to the chosen folder. Otherwise inside the chosen backup folder.
        backup_parent = Path(values["backup_folder"]).resolve() if values.get("backup_folder") else root.parent
        backup_root = backup_parent / f"{root.name}{BACKUP_FOLDER_SUFFIX}"

        files = sorted(
            f for f in root.rglob("*")
            if f.is_file() and f.suffix.lower() == ".png" and not is_inside(f, backup_root)
        )

        ctx.log(tr("strip_c2pa.start", folder=root))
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
                cleaned += self.process(path, root, backup_root if backup else None, ctx)
            except Exception as e:
                errors += 1
                ctx.log(tr("strip_c2pa.error", file=path.relative_to(root), error=e))
        else:
            ctx.progress(len(files), len(files))

        ctx.log("")
        key = "strip_c2pa.summary_preview" if ctx.dry_run else "strip_c2pa.summary"
        summary = tr(key, n=cleaned, total=len(files))
        if errors:
            summary += " " + tr("strip_c2pa.summary_errors", errors=errors)
        ctx.log(summary)

    def process(self, path: Path, root: Path, backup_root, ctx) -> int:
        """Cleans one file. Returns 1 if it had C2PA, 0 otherwise."""
        rel = path.relative_to(root)
        cleaned, removed = clean_png(path.read_bytes())
        if not removed:
            ctx.log(tr("strip_c2pa.nothing", file=rel))
            return 0
        chunks = ", ".join(removed)

        if ctx.dry_run:
            ctx.log(tr("strip_c2pa.would_clean", file=rel, chunks=chunks))
            return 1

        # 1) write the cleaned version to a temporary file next to the original
        tmp = path.with_name(path.name + TMP_SUFFIX)
        tmp.write_bytes(cleaned)

        if backup_root is None:
            # 2) no backup: replace the original directly
            os.replace(tmp, path)
            ctx.log(tr("strip_c2pa.cleaned", file=rel, chunks=chunks))
            return 1

        # 2) move the original to the backup folder, renamed
        dest_dir = backup_root / rel.parent
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = unique_path(dest_dir / f"{path.stem}{BACKUP_FILE_SUFFIX}{path.suffix}")
        try:
            shutil.move(str(path), str(dest))
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        # 3) put the cleaned version in place of the original (same name)
        os.replace(tmp, path)
        ctx.log(tr("strip_c2pa.cleaned_backup", file=rel, chunks=chunks,
                   dest=dest.relative_to(backup_root.parent)))
        return 1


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

    i18n.add_strings(StripC2PA.TEXT)
    i18n.set_language(args.lang)
    tool = StripC2PA()
    values = {"folder": args.folder, "backup": not args.no_backup, "backup_folder": ""}
    problem = tool.validate(values)
    if problem:
        raise SystemExit(problem)
    tool.run(values, ConsoleContext(dry_run=args.preview))
