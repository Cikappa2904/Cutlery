"""Translations.

All visible text goes through tr("some.key"). The app's own strings live in
locales/<language>.json; each tool brings its own strings in its TEXT dict,
so a tool stays a single self-contained file.

To add a language: add it to LANGUAGES, create locales/<code>.json and add
the same code to the TEXT dict of each tool. Missing strings fall back to English.
"""
import json

from core.paths import resource_path

LANGUAGES = {
    "en": "English",
    "it": "Italiano",
}

_current = "en"
_strings: dict[str, dict[str, str]] = {}


def load_app_strings():
    for code in LANGUAGES:
        file = resource_path("locales", f"{code}.json")
        if file.exists():
            add_strings({code: json.loads(file.read_text(encoding="utf-8"))})


def add_strings(table: dict):
    """table = {"en": {"key": "text"}, "it": {...}}"""
    for code, entries in table.items():
        _strings.setdefault(code, {}).update(entries)


def set_language(code: str):
    global _current
    _current = code if code in LANGUAGES else "en"


def current_language() -> str:
    return _current


def tr(key: str, **values) -> str:
    """Translated text for key; {placeholders} are filled from values."""
    text = _strings.get(_current, {}).get(key) or _strings.get("en", {}).get(key) or key
    return text.format(**values) if values else text
