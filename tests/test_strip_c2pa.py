"""Tests for the strip_c2pa tool. Run with:  python -m unittest discover tests"""
import src_path  # noqa: F401  (makes ../src importable)
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from core import i18n
from core.base_tool import RunContext
from tools.strip_c2pa import PNG_SIGNATURE, StripC2PA, clean_png


def chunk(ctype: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
    return struct.pack(">I4s", len(data), ctype) + data + struct.pack(">I", crc)


def make_png(extra_chunks=()) -> bytes:
    """A valid 1x1 grey PNG, with optional extra chunks before the image data."""
    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
    idat = chunk(b"IDAT", zlib.compress(b"\x00\x80"))
    return PNG_SIGNATURE + ihdr + b"".join(extra_chunks) + idat + chunk(b"IEND", b"")


C2PA_CHUNK = chunk(b"caBX", b"jumbf c2pa manifest bytes")
C2PA_XMP = chunk(b"iTXt", b"XML:com.adobe.xmp\x00\x00\x00\x00\x00<x c2pa:manifest/>")
NORMAL_TEXT = chunk(b"tEXt", b"Comment\x00made by a test")


class ListContext(RunContext):
    def __init__(self, dry_run=False):
        self.dry_run = dry_run
        self.lines = []

    def log(self, message):
        self.lines.append(message)


class CleanPngTest(unittest.TestCase):
    def test_removes_c2pa_and_keeps_the_rest(self):
        data = make_png([C2PA_CHUNK, C2PA_XMP, NORMAL_TEXT])
        cleaned, removed = clean_png(data)
        self.assertEqual(removed, ["caBX", "iTXt"])
        self.assertEqual(cleaned, make_png([NORMAL_TEXT]))

    def test_clean_file_is_unchanged(self):
        data = make_png([NORMAL_TEXT])
        cleaned, removed = clean_png(data)
        self.assertEqual(removed, [])
        self.assertEqual(cleaned, data)

    def test_rejects_non_png(self):
        with self.assertRaises(ValueError):
            clean_png(b"not a png")


class ToolRunTest(unittest.TestCase):
    def setUp(self):
        i18n.load_app_strings()
        i18n.set_language("en")
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.folder = base / "Images"
        (self.folder / "sub").mkdir(parents=True)
        self.dirty = self.folder / "sub" / "shot.png"
        self.clean = self.folder / "clean.png"
        self.dirty.write_bytes(make_png([C2PA_CHUNK]))
        self.clean.write_bytes(make_png())
        self.backup_root = base / "Images_originali_c2pa"

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, dry_run=False, backup=True):
        values = {"folder": str(self.folder), "backup": backup, "backup_folder": ""}
        tool = StripC2PA()
        self.assertIsNone(tool.validate(values))
        ctx = ListContext(dry_run)
        tool.run(values, ctx)
        return ctx

    def test_preview_changes_nothing(self):
        before = self.dirty.read_bytes()
        ctx = self.run_tool(dry_run=True)
        self.assertEqual(self.dirty.read_bytes(), before)
        self.assertFalse(self.backup_root.exists())
        self.assertIn("1 PNG to clean out of 2", ctx.lines[-1])

    def test_clean_with_backup(self):
        original = self.dirty.read_bytes()
        self.run_tool()
        self.assertEqual(self.dirty.read_bytes(), make_png())
        backup = self.backup_root / "sub" / "shot_originale.png"
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(self.clean.read_bytes(), make_png())

    def test_clean_without_backup(self):
        self.run_tool(backup=False)
        self.assertEqual(self.dirty.read_bytes(), make_png())
        self.assertFalse(self.backup_root.exists())


if __name__ == "__main__":
    unittest.main()
