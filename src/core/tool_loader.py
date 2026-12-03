"""Finds every tool in the tools/ folder.

Any .py file in tools/ that defines a subclass of Tool with an `id` is added
to the menu automatically. A tool that fails to load is skipped and its error
is reported, so one broken tool never stops the whole app.
"""
import importlib
import inspect
import pkgutil
import traceback

import tools
from core import i18n
from core.base_tool import Tool


def load_tools():
    """Returns (list of tool instances, list of error messages)."""
    found, errors = [], []
    for module_info in sorted(pkgutil.iter_modules(tools.__path__), key=lambda m: m.name):
        if module_info.name.startswith("_"):
            continue
        try:
            module = importlib.import_module(f"tools.{module_info.name}")
        except Exception:
            errors.append(f"tools/{module_info.name}.py\n{traceback.format_exc()}")
            continue
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if issubclass(cls, Tool) and cls is not Tool and cls.id and cls.__module__ == module.__name__:
                i18n.add_strings(cls.TEXT)
                found.append(cls())
    return found, errors
