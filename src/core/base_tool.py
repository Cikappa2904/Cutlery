"""The shape every tool must have.

A tool is a class that extends Tool, saved as one file in the tools/ folder.
It describes its options as a list (folder, checkbox, choice...) and the app
builds the panel, remembers the values and runs the tool in the background.

Minimal example:

    class HelloTool(Tool):
        id = "hello"
        name_key = "hello.name"
        description_key = "hello.description"
        options = [FolderOption("folder", "hello.opt.folder")]

        def run(self, values, ctx):
            ctx.log(f"Hi from {values['folder']}")

Its texts ("hello.name", "hello.description", "hello.opt.folder") go in
locales/en.json and locales/it.json, like every other text of the app.
"""
from dataclasses import dataclass, field


# --- Options -----------------------------------------------------------------
# Each option becomes a row in the tool's panel. `key` is the name used in
# `values` passed to run(); `label_key` is the translation key of its label.
# `depends_on` hides the row unless a condition holds: "backup" = the CheckOption
# "backup" is ticked; "source=project" = the ChoiceOption "source" is set to "project".

@dataclass
class FolderOption:
    key: str
    label_key: str
    default: str = ""
    optional: bool = False       # if True, the field may be left empty
    accepts_drop: bool = True    # a folder dropped on the panel fills this field
    depends_on: str = ""


@dataclass
class FileOption:
    key: str
    label_key: str
    extensions: tuple = ()       # e.g. (".prproj",); empty = any file
    file_filter: str = ""        # filter shown in the file dialog, e.g. "Premiere (*.prproj)"
    default: str = ""
    accepts_drop: bool = True    # a matching file dropped on the panel fills this field
    depends_on: str = ""


@dataclass
class CheckOption:
    key: str
    label_key: str
    default: bool = False
    depends_on: str = ""


@dataclass
class ChoiceOption:
    key: str
    label_key: str
    choices: list = field(default_factory=list)  # [(value, label_key), ...]
    default: str = ""
    depends_on: str = ""


@dataclass
class FileListOption:
    """A list of files with checkboxes, filled by the tool's analyze() method.

    Its value is None until the user presses "Analyze", then the list of
    ticked paths. It is never saved in the settings.
    """
    key: str
    label_key: str
    depends_on: str = ""
    hint_key: str = "list.hint"  # text shown before Analyze: says what happens without it
    affected_by: tuple = ()      # options that reset the list when changed; empty = all of them


@dataclass
class FileEntry:
    """One row of a FileListOption."""
    path: str
    size: int | None = None      # bytes; None when the file is missing
    note: str = ""               # short text shown in the "Notes" column
    available: bool = True       # False = missing, cannot be ticked
    tags: set = field(default_factory=set)  # free labels the tool uses in is_selected()


# --- Run context ---------------------------------------------------------------

class RunContext:
    """What a tool receives while running.

    ctx.log("text")         writes a line in the log
    ctx.progress(3, 10)     moves the progress bar
    ctx.cancelled           True when the user pressed Cancel: stop as soon as possible
    ctx.dry_run             True in Preview mode: report what would happen, change nothing
    """

    dry_run = False

    def log(self, message: str):
        raise NotImplementedError

    def progress(self, done: int, total: int):
        pass

    @property
    def cancelled(self) -> bool:
        return False


class ConsoleContext(RunContext):
    """Used when a tool is run from the command line instead of the window."""

    def __init__(self, dry_run=False):
        self.dry_run = dry_run

    def log(self, message: str):
        print(message)


# --- Tool ------------------------------------------------------------------------

class Tool:
    id = ""               # unique, used for settings (never change it once released)
    name_key = ""         # translation key of the name shown in the tool list
    description_key = ""  # translation key of the short description
    options: list = []    # the options above, in the order they appear in the panel

    def validate(self, values: dict) -> str | None:
        """Return an error message to show before running, or None if all is fine."""
        return None

    def run(self, values: dict, ctx: RunContext):
        raise NotImplementedError

    def option_note(self, key: str, values: dict) -> str:
        """Optional small text shown under the option `key`, e.g. the full paths a
        checkbox acts on. Refreshed whenever an option changes. "" = no note."""
        return ""

    # Only for tools with a FileListOption -------------------------------------

    def validate_analyze(self, values: dict) -> str | None:
        """Like validate(), but before Analyze (some options may still be empty)."""
        return self.validate(values)

    def analyze(self, values: dict, ctx: RunContext) -> list:
        """Returns the list of FileEntry shown in the file list."""
        return []

    def is_selected(self, entry: FileEntry, values: dict) -> bool:
        """Whether a row starts ticked, given the other options.
        Called again when an option changes, without analyzing again."""
        return entry.available
