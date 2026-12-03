"""Small helpers shared by tools."""
from pathlib import Path


def format_size(size_bytes) -> str:
    """1536 -> '1.5 KB'. None -> '-'."""
    if size_bytes is None:
        return "-"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    size = size_bytes / 1024
    for unit in ("KB", "MB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def unused_path(path: Path, separator: str = " ") -> Path:
    """`path` itself if free, otherwise the first free 'name 2.ext', 'name 3.ext'...
    (with separator "_": 'name_2.ext')."""
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}{separator}{number}{path.suffix}")
        number += 1
    return candidate
