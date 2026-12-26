"""Tests for the clean_cache tool. Run with:  python -m unittest discover tests"""
import src_path  # noqa: F401  (makes ../src importable)
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import i18n
from core.base_tool import RunContext
from tools import clean_cache
from tools.clean_cache import CleanCache


class ListContext(RunContext):
    def __init__(self, dry_run=False):
        self.dry_run = dry_run
        self.lines = []

    def log(self, message):
        self.lines.append(message)


def make_cache(root: Path):
    """A fake cache location, plus things that must never be touched."""
    for folder, files in {
        "Media Cache Files": ["clip 48000.cfa", "clip.ims"],
        "Media Cache": ["Media Cache.mcdb"],
        "Peak Files": ["clip.pek"],
        "Auto Save": ["Project--12-03.prproj"],   # autosaves: never deleted
    }.items():
        (root / folder).mkdir()
        for name in files:
            (root / folder / name).write_bytes(b"x" * 100)
    (root / "Peak Files" / "sub").mkdir()
    (root / "Peak Files" / "sub" / "more.pek").write_bytes(b"x" * 50)
    (root / "notes.txt").write_text("keep me")


class CleanCacheTest(unittest.TestCase):
    def setUp(self):
        i18n.load_app_strings()
        i18n.set_language("en")
        self.tool = CleanCache()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        make_cache(self.root)
        # Never the real After Effects cache of whoever runs the tests
        self.ae_cache = self.root / "Caches" / "After Effects"
        patch = mock.patch.object(clean_cache, "after_effects_cache", return_value=self.ae_cache)
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        self.temp.cleanup()

    def values(self, **changes):
        values = {"media_cache": True, "peak_files": True, "location": str(self.root)}
        values.update(changes)
        return values

    def test_empties_both_and_keeps_the_rest(self):
        ctx = ListContext()
        self.tool.run(self.values(), ctx)
        for name in ("Media Cache Files", "Media Cache", "Peak Files"):
            self.assertTrue((self.root / name).is_dir(), name)       # the folder stays
            self.assertEqual(list((self.root / name).iterdir()), [], name)
        self.assertTrue((self.root / "Auto Save" / "Project--12-03.prproj").exists())
        self.assertTrue((self.root / "notes.txt").exists())
        self.assertIn("Done: freed 450 B.", ctx.lines)

    def test_only_peak_files(self):
        self.tool.run(self.values(media_cache=False), ListContext())
        self.assertEqual(list((self.root / "Peak Files").iterdir()), [])
        self.assertEqual(len(list((self.root / "Media Cache Files").iterdir())), 2)

    def test_preview_deletes_nothing(self):
        self.tool.run(self.values(), ListContext(dry_run=True))
        self.assertEqual(len(list((self.root / "Media Cache Files").iterdir())), 2)

    def test_validation(self):
        self.assertIsNotNone(self.tool.validate(self.values(media_cache=False, peak_files=False)))
        self.assertIsNotNone(self.tool.validate(self.values(location=str(self.root / "missing"))))
        self.assertIsNone(self.tool.validate(self.values(location="")))

    def test_location_without_cache(self):
        empty = self.root / "Media Cache Files"   # has no cache folders inside
        ctx = ListContext()
        self.tool.run(self.values(location=str(empty)), ctx)
        self.assertTrue(any("None of the ticked" in line for line in ctx.lines))
        self.assertEqual(len(list(empty.iterdir())), 2)

    def make_ae_cache(self) -> list:
        files = [self.ae_cache / version / "Disk Cache - Mac.noindex" / "a1" / "frame.aecache"
                 for version in ("26.0", "27.0")]
        for file in files:
            file.parent.mkdir(parents=True)
            file.write_bytes(b"x" * 100)
        return files

    def test_after_effects_only(self):
        self.make_ae_cache()
        ctx = ListContext()
        values = self.values(media_cache=False, peak_files=False, after_effects=True,
                             location=str(self.root / "missing"))  # Premiere's: not needed here
        self.assertIsNone(self.tool.validate(values))
        self.tool.run(values, ctx)
        self.assertEqual(list(self.ae_cache.iterdir()), [])
        self.assertEqual(len(list((self.root / "Media Cache Files").iterdir())), 2)
        self.assertIn("Done: freed 200 B.", ctx.lines)

    def test_after_effects_not_ticked(self):
        files = self.make_ae_cache()
        self.tool.run(self.values(after_effects=False), ListContext())
        self.assertTrue(all(file.exists() for file in files))

    def test_file_in_use_does_not_stop_the_others(self):
        locked, other = self.make_ae_cache()
        real_unlink = Path.unlink

        def unlink(path, *args, **kwargs):
            if path == locked:
                raise PermissionError("in use")
            real_unlink(path, *args, **kwargs)

        ctx = ListContext()
        with mock.patch.object(Path, "unlink", unlink):
            self.tool.run(self.values(after_effects=True), ctx)
        self.assertTrue(locked.exists())
        self.assertFalse(other.exists())
        self.assertTrue(any("1 files could not be deleted" in line for line in ctx.lines))


if __name__ == "__main__":
    unittest.main()
