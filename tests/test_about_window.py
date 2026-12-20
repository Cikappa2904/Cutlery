"""The About window's "Check for updates" button, with GitHub faked."""
import os
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no real window needed

import src_path  # noqa: F401  (makes ../src importable)
from PySide6.QtWidgets import QApplication, QWidget

from core import i18n, updater
from core.about_window import AboutWindow
from core.log_window import LogWindow

app = QApplication.instance() or QApplication([])


class FakeMainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.log_window = LogWindow()
        self.offered = []


class CheckTest(unittest.TestCase):
    def setUp(self):
        i18n.load_app_strings()
        i18n.set_language("en")
        self.main = FakeMainWindow()

    def check(self, find_update):
        """Opens the window, presses the button and waits for the answer."""
        with mock.patch.object(updater, "can_update", return_value=True), \
             mock.patch.object(updater, "find_update", find_update):
            window = AboutWindow(self.main, on_update_found=self.main.offered.append)
            window.check_now()
            deadline = time.monotonic() + 5
            while window.checker and time.monotonic() < deadline:
                app.processEvents()
        return window

    def test_up_to_date(self):
        window = self.check(lambda: None)
        self.assertEqual(window.status.text(), "You have the latest version.")
        self.assertEqual(self.main.offered, [])
        self.assertTrue(window.check_button.isEnabled())

    def test_no_connection(self):
        def fail():
            raise OSError("no network")
        window = self.check(fail)
        self.assertIn("Could not check", window.status.text())
        self.assertEqual(self.main.offered, [])

    def test_update_found_is_offered(self):
        update = updater.Update("9.9.9", "Cutlery-9.9.9-windows.exe", "https://example.invalid/x", 1)
        self.check(lambda: update)
        self.assertEqual(self.main.offered, [update])

    def test_dev_version_cannot_check(self):
        with mock.patch.object(updater, "can_update", return_value=False):
            window = AboutWindow(self.main, on_update_found=self.main.offered.append)
        self.assertFalse(window.check_button.isEnabled())


if __name__ == "__main__":
    unittest.main()
