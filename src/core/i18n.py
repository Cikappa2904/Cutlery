"""Translations.

All visible text goes through tr("some.key"). Every text of the app, tools
included, lives in locales/<language>.json; a tool's keys start with its
prefix (e.g. "collect." for the Project Manager).

To add a language: add it to LANGUAGES and create locales/<code>.json.
Missing strings fall back to English.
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
    """Reads locales/<code>.json for every language."""
    for code in LANGUAGES:
        file = resource_path("locales", f"{code}.json")
        if file.exists():
            _strings[code] = json.loads(file.read_text(encoding="utf-8"))


def set_language(code: str):
    global _current
    _current = code if code in LANGUAGES else "en"


def current_language() -> str:
    return _current


def tr(key: str, **values) -> str:
    """Translated text for key; {placeholders} are filled from values."""
    text = _strings.get(_current, {}).get(key) or _strings.get("en", {}).get(key) or key
    return text.format(**values) if values else text
