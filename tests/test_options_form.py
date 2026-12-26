"""The form's file list: which options reset its ticks, with clean_cache's options."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no real window needed

import src_path  # noqa: F401  (makes ../src importable)
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from core import i18n
from core.base_tool import FileEntry
from core.widgets import OptionsForm
from tools.clean_cache import CleanCache

app = QApplication.instance() or QApplication([])


class VersionListTest(unittest.TestCase):
    def setUp(self):
        i18n.load_app_strings()
        i18n.set_language("en")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folders = [Path(temp.name) / name for name in ("26.0", "27.0")]
        for folder in self.folders:
            folder.mkdir()
        self.form = OptionsForm(CleanCache(), {})
        self.form.set_file_list("ae_versions", [FileEntry(str(f), 100) for f in self.folders])
        self.untick("26.0")
        self.kept = [str(self.folders[1])]

    def untick(self, name):
        tree = self.form.fields["ae_versions"].tree
        tree.findItems(name, Qt.MatchExactly)[0].setCheckState(0, Qt.Unchecked)

    def test_other_options_keep_the_ticks(self):
        self.form.fields["peak_files"].toggle()
        self.form.fields["location"].set_value("D:/Cache")
        self.assertEqual(self.form.values()["ae_versions"], self.kept)

    def test_new_location_asks_to_analyze_again(self):
        self.form.fields["ae_location"].set_value("D:/Cache")
        self.assertIsNone(self.form.values()["ae_versions"])

    def test_deleted_version_leaves_the_list(self):
        self.folders[1].rmdir()
        self.form.remove_missing_files()
        self.assertEqual([e.path for e in self.form.fields["ae_versions"].entries], [str(self.folders[0])])
        self.assertEqual(self.form.values()["ae_versions"], [])  # 26.0 is still not ticked

    def test_location_is_saved(self):
        self.form.fields["ae_location"].set_value("D:/Cache")
        saved = self.form.values_to_save()
        self.assertEqual(OptionsForm(CleanCache(), saved).values()["ae_location"], "D:/Cache")


if __name__ == "__main__":
    unittest.main()
