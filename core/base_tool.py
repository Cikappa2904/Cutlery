"""The shape every tool must have.

A tool is a class that extends Tool, saved as one file in the tools/ folder.
It describes its options as a list (folder, checkbox, choice...) and the app
builds the panel, remembers the values and runs the tool in the background.

Minimal example:

    class HelloTool(Tool):
        id = "hello"
        name_key = "hello.name"
        description_key = "hello.description"
        TEXT = {
            "en": {"hello.name": "Hello", "hello.description": "Says hi.",
                   "hello.opt.folder": "Folder"},
            "it": {"hello.name": "Ciao", "hello.description": "Saluta.",
                   "hello.opt.folder": "Cartella"},
        }
        options = [FolderOption("folder", "hello.opt.folder")]

        def run(self, values, ctx):
            ctx.log(f"Hi from {values['folder']}")
"""
from dataclasses import dataclass, field


# --- Options -----------------------------------------------------------------
# Each option becomes a row in the tool's panel. `key` is the name used in
# `values` passed to run(); `label_key` is the translation key of its label.

@dataclass
class FolderOption:
    key: str
    label_key: str
    default: str = ""
    optional: bool = False       # if True, the field may be left empty
    accepts_drop: bool = True    # a folder dropped on the panel fills this field
    depends_on: str = ""         # key of a CheckOption that enables this field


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
    name_key = ""         # translation key of the name shown in the menu
    description_key = ""  # translation key of the short description
    TEXT: dict = {}       # this tool's translations: {"en": {...}, "it": {...}}
    options: list = []    # list of FolderOption / CheckOption / ChoiceOption

    def validate(self, values: dict) -> str | None:
        """Return an error message to show before running, or None if all is fine."""
        return None

    def run(self, values: dict, ctx: RunContext):
        raise NotImplementedError
