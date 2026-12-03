"""Tool: convert a Premiere project so an older Premiere can open it.

The original is never touched: a converted copy is saved next to it (or in
the chosen folder) as "<name> (Premiere 2025).prproj".
The conversion itself is in core/prproj_downgrade.py.
"""
from pathlib import Path

from core.base_tool import ChoiceOption, FileOption, FolderOption, Tool
from core.i18n import tr
from core.prproj_downgrade import RELEASES, ConversionError, downgrade, read_version, release_name

# Releases offered as targets (project version -> name shown in the list)
TARGETS = [45, 43, 42, 41, 40, 39, 37]


def unique_file(path: Path) -> Path:
    """'Edit.prproj' -> 'Edit 2.prproj' if it already exists."""
    candidate, n = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} {n}{path.suffix}")
        n += 1
    return candidate


class VersionConverter(Tool):
    id = "version_converter"
    name_key = "convert.name"
    description_key = "convert.description"

    TEXT = {
        "en": {
            "convert.name": "Convert to older version",
            "convert.description": (
                "Saves a copy of the project that an older Premiere can open. "
                "The original is never touched."
            ),
            "convert.opt.project": "Project",
            "convert.opt.target": "Convert to",
            "convert.opt.output": "Save in",
            "convert.err_project": "Choose an existing .prproj file.",
            "convert.err_output": "The folder to save in does not exist.",
            "convert.err.invalid": "This file is not a readable Premiere Pro project.",
            "convert.err.no_version": "The project version could not be found in the file.",
            "convert.err.not_older": "The project is already Premiere {target} or older: nothing to convert.",
            "convert.err.check_failed": "The converted project did not pass the checks: nothing was saved.",
            "convert.source": "Project: {file}\nSaved by: Premiere {release} (version {version})",
            "convert.target": "Converted to: Premiere {release} (version {version})",
            "convert.fields": "Effect parameters completed for older versions: {params} ({fields} fields added).",
            "convert.saved": "Saved: {file}",
            "convert.would_save": "Would be saved as: {file}",
            "convert.preview_done": "Preview: nothing was saved.",
            "convert.masks": "Note: the \"{folder}\" folder holds Object Masks, which older versions cannot use.",
            "convert.check": "Open it in Premiere and check the edit: features that exist only in newer versions are lost.",
        },
        "it": {
            "convert.name": "Converti a versione precedente",
            "convert.description": (
                "Salva una copia del progetto che si apre con una versione di Premiere più vecchia. "
                "L'originale non viene mai toccato."
            ),
            "convert.opt.project": "Progetto",
            "convert.opt.target": "Converti in",
            "convert.opt.output": "Salva in",
            "convert.err_project": "Scegli un file .prproj esistente.",
            "convert.err_output": "La cartella in cui salvare non esiste.",
            "convert.err.invalid": "Questo file non è un progetto Premiere Pro leggibile.",
            "convert.err.no_version": "Non trovo la versione del progetto nel file.",
            "convert.err.not_older": "Il progetto è già Premiere {target} o precedente: non c'è niente da convertire.",
            "convert.err.check_failed": "Il progetto convertito non ha superato i controlli: non è stato salvato nulla.",
            "convert.source": "Progetto: {file}\nSalvato con: Premiere {release} (versione {version})",
            "convert.target": "Convertito in: Premiere {release} (versione {version})",
            "convert.fields": "Parametri degli effetti completati per le versioni vecchie: {params} ({fields} campi aggiunti).",
            "convert.saved": "Salvato: {file}",
            "convert.would_save": "Verrebbe salvato come: {file}",
            "convert.preview_done": "Anteprima: non è stato salvato nulla.",
            "convert.masks": "Nota: la cartella \"{folder}\" contiene Object Mask, che le versioni vecchie non possono usare.",
            "convert.check": "Aprilo in Premiere e controlla il montaggio: le funzioni esistenti solo nelle versioni nuove vanno perse.",
        },
    }
    # Release names are the same in every language
    for _strings in TEXT.values():
        _strings.update({f"convert.release.{v}": f"Premiere Pro {RELEASES[v]}" for v in TARGETS})
    del _strings

    options = [
        FileOption("project", "convert.opt.project", extensions=(".prproj",),
                   file_filter="Premiere Pro (*.prproj)"),
        ChoiceOption("target", "convert.opt.target",
                     choices=[(v, f"convert.release.{v}") for v in TARGETS], default=45),
        FolderOption("output", "convert.opt.output", optional=True, accepts_drop=False),
    ]

    def validate(self, values):
        project = Path(values.get("project") or "")
        if not project.is_file() or project.suffix.lower() != ".prproj":
            return tr("convert.err_project")
        if values.get("output") and not Path(values["output"]).is_dir():
            return tr("convert.err_output")
        return None

    def run(self, values, ctx):
        project = Path(values["project"])
        target = int(values["target"])
        folder = Path(values["output"]) if values.get("output") else project.parent
        output = unique_file(folder / f"{project.stem} (Premiere {RELEASES[target]}).prproj")

        data = project.read_bytes()
        try:
            source = read_version(data)
            ctx.log(tr("convert.source", file=project, release=release_name(source), version=source))
            result = downgrade(data, target)
        except ConversionError as e:
            ctx.log(tr(f"convert.err.{e.args[0]}", target=RELEASES[target]))
            return

        ctx.log(tr("convert.target", release=release_name(target), version=target))
        if result.fields_added:
            ctx.log(tr("convert.fields", params=result.params_fixed, fields=result.fields_added))
        masks = project.with_name(f"{project.stem} Masks")
        if masks.is_dir():
            ctx.log(tr("convert.masks", folder=masks.name))
        ctx.log("")

        if ctx.dry_run:
            ctx.log(tr("convert.would_save", file=output))
            ctx.log(tr("convert.preview_done"))
            return
        with open(output, "xb") as f:  # "x": never overwrite an existing file
            f.write(result.data)
        ctx.log(tr("convert.saved", file=output))
        ctx.log(tr("convert.check"))

