"""Removing Content Credentials (C2PA) from files, without recompressing anything.

Used by the "Remove Content Credentials" tool and by Project Manager (on the
copies it makes).

- PNG: the C2PA chunks are dropped; the pixels stay bit-for-bit identical.
- MP4/MOV: the C2PA box (a top-level "uuid" box, e.g. in Gemini/Veo videos)
  becomes an empty "free" box of the same size: nothing else in the file
  moves, so video and audio stay bit-for-bit identical at the same offsets.
"""
import struct
import zlib
from pathlib import Path

from core.i18n import tr
from core.util import format_size

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
VIDEO_EXTENSIONS = (".mp4", ".mov", ".m4v")
CLEANABLE_EXTENSIONS = (".png", *VIDEO_EXTENSIONS)

# caBX = official C2PA chunk in PNG files.
DROP_CHUNKS = {b"caBX"}
# Text/XMP chunks: removed only if they mention C2PA / provenance.
TEXT_CHUNKS = {b"iTXt", b"tEXt", b"zTXt"}
MARKERS = (b"c2pa", b"C2PA", b"jumbf", b"provenance", b"contentcredentials")


# --- PNG -----------------------------------------------------------------------------

def text_has_c2pa(chunk_type: bytes, data: bytes) -> bool:
    """Whether a text chunk mentions C2PA (compressed text is unpacked first)."""
    text = data
    if chunk_type == b"zTXt":
        try:
            # keyword\0 method compressed-text
            keyword_end = data.index(b"\x00")
            text = data[:keyword_end] + zlib.decompress(data[keyword_end + 2:])
        except Exception:
            pass  # unreadable: search the raw bytes
    elif chunk_type == b"iTXt":
        try:
            # keyword\0 compressed-flag method language\0 translated-keyword\0 text
            keyword_end = data.index(b"\x00")
            compressed = data[keyword_end + 1] == 1
            rest = data[keyword_end + 3:]
            rest = rest[rest.index(b"\x00") + 1:]  # skip language
            rest = rest[rest.index(b"\x00") + 1:]  # skip translated keyword
            text = data[:keyword_end] + (zlib.decompress(rest) if compressed else rest)
        except Exception:
            pass
    return any(marker in text for marker in MARKERS)


def clean_png(data: bytes):
    """Returns (cleaned bytes, list of removed chunk names)."""
    if not data.startswith(PNG_SIGNATURE):
        raise ValueError(tr("c2pa.err_not_png"))
    cleaned = bytearray(PNG_SIGNATURE)
    removed = []
    position = len(PNG_SIGNATURE)
    # Each chunk: 4-byte length, 4-byte type, data, 4-byte CRC
    while position + 8 <= len(data):
        length, chunk_type = struct.unpack(">I4s", data[position:position + 8])
        chunk_end = position + 12 + length
        chunk_data = data[position + 8:position + 8 + length]
        if chunk_type in DROP_CHUNKS or (chunk_type in TEXT_CHUNKS and text_has_c2pa(chunk_type, chunk_data)):
            removed.append(chunk_type.decode("latin-1"))
        else:
            cleaned += data[position:chunk_end]
        position = chunk_end
        if chunk_type == b"IEND":
            break
    return bytes(cleaned), removed


# --- MP4 / MOV ---------------------------------------------------------------------
# A video is a list of "boxes": 4-byte size, 4-byte type, content. C2PA lives in
# a top-level "uuid" box whose first 16 bytes are the C2PA identifier below.

C2PA_BOX_UUID = bytes.fromhex("d8fec3d61b0e483c92975828877ec481")
ZEROS_CHUNK = 1024 * 1024


def find_c2pa_boxes(path: Path) -> list:
    """The top-level C2PA boxes of an MP4/MOV, as (offset, size) pairs.
    Only the box headers are read, so even huge videos are quick."""
    found = []
    file_size = path.stat().st_size
    with open(path, "rb") as file:
        offset = 0
        while offset + 8 <= file_size:
            file.seek(offset)
            header = file.read(32)
            size, box_type = struct.unpack(">I4s", header[:8])
            header_size = 8
            if size == 1:      # 64-bit size follows the type
                size = struct.unpack(">Q", header[8:16])[0]
                header_size = 16
            elif size == 0:    # box runs to the end of the file
                size = file_size - offset
            if size < header_size or offset + size > file_size:
                raise ValueError(tr("c2pa.err_not_video"))
            if box_type == b"uuid" and header[header_size:header_size + 16] == C2PA_BOX_UUID:
                found.append((offset, size))
            offset += size
    return found


def blank_boxes(path: Path, boxes: list):
    """Turns each (offset, size) box into a "free" box of the same size, full of
    zeros: players skip it, and nothing else in the file moves."""
    with open(path, "r+b") as file:
        for offset, size in boxes:
            file.seek(offset)
            if size <= 0xFFFFFFFF:
                header = struct.pack(">I4s", size, b"free")
            else:
                header = struct.pack(">I4sQ", 1, b"free", size)
            file.write(header)
            remaining = size - len(header)
            while remaining:
                count = min(remaining, ZEROS_CHUNK)
                file.write(bytes(count))
                remaining -= count


# --- Any supported file ------------------------------------------------------------

def remove_in_place(path: Path) -> list:
    """Removes C2PA from a file that may be changed directly (e.g. a fresh copy).
    Returns what was removed ([] = nothing, or not a PNG/video).
    Raises ValueError for a damaged file."""
    suffix = path.suffix.lower()
    if suffix == ".png":
        cleaned, removed = clean_png(path.read_bytes())
        if removed:
            path.write_bytes(cleaned)
        return removed
    if suffix in VIDEO_EXTENSIONS:
        boxes = find_c2pa_boxes(path)
        blank_boxes(path, boxes)
        return [f"uuid C2PA ({format_size(size)})" for _, size in boxes]
    return []
