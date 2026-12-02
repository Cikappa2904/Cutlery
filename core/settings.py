"""Reads and writes the user's settings (a small JSON file in the user folder).

Structure of settings.json:
{
    "language": "it",
    "last_tool": "strip_c2pa",
    "tools": {
        "strip_c2pa": {"folder": "D:/Project/Images", "backup": true}
    }
}
"""
import json

from core.paths import config_dir


class Settings:
    def __init__(self):
        self.file = config_dir() / "settings.json"
        self.data = {}
        self.load()

    def load(self):
        try:
            self.data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # Missing or damaged file: start from empty settings.
            self.data = {}

    def save(self):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.file)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    # Per-tool options -------------------------------------------------------

    def tool_values(self, tool_id: str) -> dict:
        return dict(self.data.get("tools", {}).get(tool_id, {}))

    def set_tool_values(self, tool_id: str, values: dict):
        self.data.setdefault("tools", {})[tool_id] = values
