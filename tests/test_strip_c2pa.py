"""Tests for the strip_c2pa tool. Run with:  python -m unittest discover tests"""
import src_path  # noqa: F401  (makes ../src importable)
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from core import i18n
from core.base_tool import RunContext
from test_project_collector import make_project
from tools.strip_c2pa import PNG_SIGNATURE, StripC2PA, clean_png, short_names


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


class ProjectModeTest(unittest.TestCase):
    """PNGs taken from a project: only the ones imported in it are cleaned."""

    def setUp(self):
        i18n.load_app_strings()
        i18n.set_language("en")
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        job = base / "Job"
        (job / "gfx").mkdir(parents=True)
        (job / "stills").mkdir()
        self.used = job / "gfx" / "title.png"
        self.unused = job / "stills" / "frame.png"           # imported, not in a sequence
        self.not_imported = job / "gfx" / "other.png"        # same folder, not in the project
        self.video = job / "gfx" / "clip.mov"
        for path in (self.used, self.unused, self.not_imported):
            path.write_bytes(make_png([C2PA_CHUNK]))
        self.video.write_bytes(b"not a png")
        missing = job / "gfx" / "gone.png"
        self.project = make_project(base, used=[str(self.used), str(self.video)],
                                    unused=[str(self.unused), str(missing)])
        self.project_bytes = self.project.read_bytes()
        self.backup_root = base / f"{self.project.stem}_originali_c2pa"

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, dry_run=False):
        values = {"source": "project", "folder": "", "project": str(self.project),
                  "backup": True, "backup_folder": ""}
        tool = StripC2PA()
        self.assertIsNone(tool.validate(values))
        ctx = ListContext(dry_run)
        tool.run(values, ctx)
        return ctx

    def test_cleans_only_imported_pngs(self):
        ctx = self.run_tool()
        self.assertEqual(self.used.read_bytes(), make_png())
        self.assertEqual(self.unused.read_bytes(), make_png())
        self.assertEqual(self.not_imported.read_bytes(), make_png([C2PA_CHUNK]))  # untouched
        self.assertEqual(self.video.read_bytes(), b"not a png")
        self.assertEqual(self.project.read_bytes(), self.project_bytes)          # project unchanged
        # Backups keep the folders the PNGs share (gfx/, stills/)
        self.assertTrue((self.backup_root / "gfx" / "title_originale.png").is_file())
        self.assertTrue((self.backup_root / "stills" / "frame_originale.png").is_file())
        self.assertTrue(any("missing, skipped" in line and "gone.png" in line for line in ctx.lines))
        self.assertIn("Done: 2 PNG cleaned out of 2 found.", ctx.lines[-1])

    def test_preview_changes_nothing(self):
        self.run_tool(dry_run=True)
        self.assertEqual(self.used.read_bytes(), make_png([C2PA_CHUNK]))
        self.assertFalse(self.backup_root.exists())

    def test_needs_a_project(self):
        values = {"source": "project", "folder": str(self.used.parent), "project": "",
                  "backup": False, "backup_folder": ""}
        self.assertIsNotNone(StripC2PA().validate(values))

    def test_short_names(self):
        a, b = Path("/job/gfx/a.png").resolve(), Path("/job/stills/b.png").resolve()
        self.assertEqual(short_names([a, b]), {a: Path("gfx/a.png"), b: Path("stills/b.png")})
        self.assertEqual(short_names([a]), {a: Path("a.png")})


if __name__ == "__main__":
    unittest.main()
