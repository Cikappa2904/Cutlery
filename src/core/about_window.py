"""The "About Cutlery" window: version, GitHub page, author, and a button to
look for a new version right away (instead of waiting for the next start).

If a new version is found, this window closes and the main window asks the
usual "Update now?" question, so updating works the same way from here and
at start.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from core import updater
from core.i18n import tr
from core.version import VERSION
from core.worker import ToolWorker

AUTHOR = "Claudio"
AUTHOR_URL = "https://github.com/Cikappa2904"
REPOSITORY_URL = f"https://github.com/{updater.REPOSITORY}"
LICENSE_URL = f"{REPOSITORY_URL}/blob/main/LICENSE"


def link(url: str, text: str = "") -> str:
    return f'<a href="{url}">{text or url.removeprefix("https://")}</a>'


class AboutWindow(QDialog):
    def __init__(self, parent, on_update_found):
        """on_update_found(update) is called (after this window closes) when
        the check finds a newer version."""
        super().__init__(parent)
        self.on_update_found = on_update_found
        self.checker = None
        self.setWindowTitle(tr("about.title"))
        self.setMinimumWidth(420)

        name = QLabel("Cutlery")
        font = QFont(name.font())
        font.setPointSizeF(font.pointSizeF() * 1.8)
        font.setBold(True)
        name.setFont(font)
        version = QLabel(tr("about.version_dev") if VERSION == "dev" else tr("about.version", version=VERSION))
        description = QLabel(tr("about.description"))
        description.setWordWrap(True)

        details = QLabel("<br>".join([
            tr("about.author", author=link(AUTHOR_URL, AUTHOR)),
            tr("about.repository", link=link(REPOSITORY_URL)),
            tr("about.license", link=link(LICENSE_URL, "MIT")),
        ]))
        details.setTextFormat(Qt.RichText)
        details.setOpenExternalLinks(True)  # links open in the browser
        disclaimer = QLabel(tr("about.disclaimer"))
        disclaimer.setWordWrap(True)
        disclaimer.setForegroundRole(QPalette.PlaceholderText)  # grey

        self.check_button = QPushButton(tr("about.check"))
        self.check_button.clicked.connect(self.check_now)
        self.status = QLabel()
        self.status.setWordWrap(True)
        if not updater.can_update():  # dev builds and runs from the source code
            self.check_button.setEnabled(False)
            self.status.setText(tr("about.check_unavailable"))
        close_button = QPushButton(tr("about.close"))
        close_button.clicked.connect(self.accept)

        check_row = QHBoxLayout()
        check_row.addWidget(self.check_button)
        check_row.addWidget(self.status, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(close_button)

        layout = QVBoxLayout(self)
        layout.addWidget(name)
        layout.addWidget(version)
        layout.addSpacing(6)
        layout.addWidget(description)
        layout.addSpacing(6)
        layout.addWidget(details)
        layout.addSpacing(6)
        layout.addWidget(disclaimer)
        layout.addSpacing(10)
        layout.addLayout(check_row)
        layout.addSpacing(6)
        layout.addLayout(buttons)

    def check_now(self):
        self.check_button.setEnabled(False)
        self.status.setText(tr("about.checking"))
        self.checker = ToolWorker(lambda ctx: updater.find_update())
        self.checker.log_line.connect(self.parent().log_window.append)  # error details go to the log
        self.checker.finished_with.connect(self.on_checked)
        self.checker.start()

    def on_checked(self, status: str):
        self.checker.wait()
        update = self.checker.result
        self.checker = None
        self.check_button.setEnabled(True)
        if status != "ok":
            self.status.setText(tr("about.check_failed"))
        elif update is None:
            self.status.setText(tr("about.up_to_date"))
        else:
            self.accept()
            self.on_update_found(update)

    def done(self, result: int):
        if self.checker:  # closed while checking: forget the answer
            self.checker.finished_with.disconnect(self.on_checked)
            self.checker.wait()  # a few seconds at most
            self.checker = None
        super().done(result)
