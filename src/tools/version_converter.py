"""Tool: convert a Premiere project so an older Premiere can open it.

The original is never touched: a converted copy is saved next to it (or in
the chosen folder) as "<name> (Premiere 2025).prproj".
The conversion itself is in core/prproj_downgrade.py.
"""
from pathlib import Path

from core.base_tool import ChoiceOption, FileOption, FolderOption, Tool
from core.i18n import tr
from core.prproj_downgrade import RELEASES, ConversionError, downgrade, read_version, release_name

# Releases offered as targets; their names are "convert.release.<version>" in locales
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

