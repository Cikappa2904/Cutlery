"""Small helpers shared by tools."""
import shutil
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


def copy_file_info(source: Path, target: Path):
    """Copies the dates and permissions, when the destination accepts them.
    Network drives on macOS can refuse them ("Invalid argument") even though the
    content was copied fine, so a refusal must not stop the copy."""
    try:
        shutil.copystat(source, target)
    except OSError:
        pass


def copy_with_info(source: Path, target: Path):
    """Like shutil.copy2, but works on drives that refuse dates and permissions."""
    shutil.copyfile(source, target)
    copy_file_info(source, target)


def unused_path(path: Path, separator: str = " ") -> Path:
    """`path` itself if free, otherwise the first free 'name 2.ext', 'name 3.ext'...
    (with separator "_": 'name_2.ext')."""
    candidate, number = path, 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}{separator}{number}{path.suffix}")
        number += 1
    return candidate
