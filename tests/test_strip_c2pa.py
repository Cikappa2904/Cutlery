"""Tests for the strip_c2pa tool. Run with:  python -m unittest discover tests"""
import src_path  # noqa: F401  (makes ../src importable)
import errno
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from core import i18n
from core.base_tool import RunContext
from core.c2pa import C2PA_BOX_UUID, PNG_SIGNATURE, clean_png
from test_project_collector import make_project
from tools.project_collector import ProjectCollector
from tools.strip_c2pa import StripC2PA, short_names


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
        self.assertIn("1 files to clean out of 2", ctx.lines[-1])

    def test_clean_with_backup(self):
        original = self.dirty.read_bytes()
        self.run_tool()
        self.assertEqual(self.dirty.read_bytes(), make_png())
        backup = self.backup_root / "sub" / "shot_originale.png"
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(self.clean.read_bytes(), make_png())

    def test_backup_on_a_network_drive(self):
        """Another drive (rename impossible) that refuses dates and permissions, as on macOS."""
        originals = {p.read_bytes() for p in self.folder.rglob("*.png")}
        with mock.patch("os.rename", side_effect=OSError(errno.EXDEV, "Cross-device link")), \
                mock.patch("shutil.copystat", side_effect=OSError(errno.EINVAL, "Invalid argument")):
            ctx = self.run_tool()
        backups = list(self.folder.parent.glob("*_originali_c2pa/**/*.png"))
        self.assertTrue(backups)
        for backup in backups:
            self.assertIn(backup.read_bytes(), originals)
        for image in self.folder.rglob("*.png"):
            self.assertEqual(clean_png(image.read_bytes())[1], [])  # no C2PA left
        self.assertEqual(list(self.folder.rglob("*.c2pa_tmp")), [])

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
        self.video.write_bytes(make_video(c2pa=False))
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
        self.assertEqual(self.video.read_bytes(), make_video(c2pa=False))
        self.assertEqual(self.project.read_bytes(), self.project_bytes)          # project unchanged
        # Backups keep the folders the PNGs share (gfx/, stills/)
        self.assertTrue((self.backup_root / "gfx" / "title_originale.png").is_file())
        self.assertTrue((self.backup_root / "stills" / "frame_originale.png").is_file())
        self.assertTrue(any("missing, skipped" in line and "gone.png" in line for line in ctx.lines))
        self.assertIn("Done: 2 files cleaned out of 3 found.", ctx.lines[-1])  # the .mov has no C2PA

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


def box(box_type: bytes, content: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(content), box_type) + content


def make_video(c2pa=True) -> bytes:
    """A tiny MP4 shaped like Gemini's: ftyp, C2PA uuid box, moov, mdat."""
    parts = [box(b"ftyp", b"mp42\x00\x00\x00\x00isommp42")]
    if c2pa:
        parts.append(box(b"uuid", C2PA_BOX_UUID + b"\x00jumb jumd c2pa c2pa.claim.v2 c2pa.signature"))
    parts.append(box(b"uuid", bytes(16) + b"some other uuid box, kept"))
    parts.append(box(b"moov", box(b"mvhd", bytes(100))))
    parts.append(box(b"mdat", b"video and audio frames" * 50))
    return b"".join(parts)


class VideoTest(unittest.TestCase):
    def setUp(self):
        i18n.load_app_strings()
        i18n.set_language("en")
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / "Clips"
        self.folder.mkdir()
        self.video = self.folder / "veo.mp4"
        self.video.write_bytes(make_video())

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self):
        values = {"source": "folder", "folder": str(self.folder), "project": "",
                  "backup": True, "backup_folder": ""}
        ctx = ListContext()
        StripC2PA().run(values, ctx)
        return ctx

    def test_c2pa_box_becomes_free_and_nothing_moves(self):
        original = self.video.read_bytes()
        self.run_tool()
        cleaned = self.video.read_bytes()
        self.assertEqual(len(cleaned), len(original))
        self.assertNotIn(b"c2pa", cleaned)
        start = original.index(C2PA_BOX_UUID) - 8
        size = struct.unpack(">I", original[start:start + 4])[0]
        self.assertEqual(cleaned[start:start + 8], struct.pack(">I4s", size, b"free"))
        self.assertEqual(cleaned[start + 8:start + size], bytes(size - 8))
        self.assertEqual(cleaned[:start], original[:start])                 # before: identical
        self.assertEqual(cleaned[start + size:], original[start + size:])   # after: identical
        backup = Path(self.tmp.name) / "Clips_originali_c2pa" / "veo_originale.mp4"
        self.assertEqual(backup.read_bytes(), original)

    def test_video_without_c2pa_is_untouched(self):
        self.video.write_bytes(make_video(c2pa=False))
        before = self.video.read_bytes()
        ctx = self.run_tool()
        self.assertEqual(self.video.read_bytes(), before)
        self.assertIn("Done: 0 files cleaned out of 1 found.", ctx.lines[-1])

    def test_broken_video_is_reported_and_left_alone(self):
        broken = make_video()[:60]   # cut in the middle of the C2PA box
        self.video.write_bytes(broken)
        ctx = self.run_tool()
        self.assertEqual(self.video.read_bytes(), broken)
        self.assertTrue(any("not a valid MP4/MOV" in line for line in ctx.lines))
        self.assertEqual(list(self.folder.iterdir()), [self.video])   # no temporary files left


class ProjectManagerTest(unittest.TestCase):
    """Project Manager's "remove Content Credentials" option: only the copies change."""

    def setUp(self):
        i18n.load_app_strings()
        i18n.set_language("en")
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        (base / "media").mkdir()
        self.png = base / "media" / "title.png"
        self.png.write_bytes(make_png([C2PA_CHUNK]))
        self.video = base / "media" / "veo.mp4"
        self.video.write_bytes(make_video())
        self.audio = base / "media" / "music.wav"
        self.audio.write_bytes(b"RIFF audio")
        self.project = make_project(base, used=[str(self.png), str(self.video), str(self.audio)], unused=[])
        self.dest = base / "out"
        self.dest.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def collect(self, strip):
        values = {"project": str(self.project), "destination": str(self.dest), "include_unused": True,
                  "include_proxies": True, "strip_c2pa": strip, "files": None}
        ctx = ListContext()
        ProjectCollector().run(values, ctx)
        return ctx, self.dest / "File di montaggio"

    def test_copies_cleaned_originals_untouched(self):
        ctx, copies = self.collect(strip=True)
        self.assertEqual((copies / "title.png").read_bytes(), make_png())
        self.assertNotIn(b"c2pa", (copies / "veo.mp4").read_bytes())
        self.assertEqual((copies / "music.wav").read_bytes(), b"RIFF audio")
        self.assertEqual(self.png.read_bytes(), make_png([C2PA_CHUNK]))   # originals unchanged
        self.assertEqual(self.video.read_bytes(), make_video())
        self.assertIn("Content Credentials removed from 2 copied files (the originals are unchanged).", ctx.lines)

    def test_off_by_default_copies_as_they_are(self):
        ctx, copies = self.collect(strip=False)
        self.assertEqual((copies / "title.png").read_bytes(), make_png([C2PA_CHUNK]))
        self.assertEqual((copies / "veo.mp4").read_bytes(), make_video())


if __name__ == "__main__":
    unittest.main()
