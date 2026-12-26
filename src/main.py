"""Cutlery: a Swiss army knife for Premiere Pro editing.

Start with:  python src/main.py

Window layout: tool list on the left, the selected tool's options on the
right. While a tool works, a small progress window is shown (like Premiere's
render window); the log button in the tool's header opens the log.
"""
import os
import sys
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit(f"Cutlery needs Python 3.10 or newer (this is {sys.version.split()[0]}).")

from PySide6.QtCore import QLocale, QSize
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QListWidget, QMainWindow, QMenu, QMessageBox, QPushButton,
    QToolButton, QVBoxLayout, QWidget,
)

from core import i18n, updater
from core.about_window import AboutWindow
from core.i18n import tr
from core.log_window import LogWindow
from core.progress_window import ProgressWindow
from core.settings import Settings
from core.tool_loader import load_tools
from core.util import format_size
from core.version import VERSION
from core.widgets import DropZone, OptionsForm, flag_icon, note_icon
from core.worker import ToolWorker


class MainWindow(QMainWindow):
    def __init__(self, tools: list, settings: Settings, load_errors: list):
        super().__init__()
        self.tools = tools
        self.settings = settings
        self.worker = None
        self.progress_window = None  # shown only while a tool works
        self.current_tool = None
        self.form = None
        self.pending_list_key = ""   # file list waiting for an analysis result
        self.update_checker = None   # looks for a new version on GitHub, at start

        # The log is a separate window, created once and kept for the whole session.
        self.log_window = LogWindow()
        for error in load_errors:
            self.log_window.append(tr("tools.load_error", error=error))

        self.resize(*self.settings.get("window_size", [900, 560]))
        self.build_ui()

    # --- Building the interface -------------------------------------------------

    def build_ui(self):
        self.setWindowTitle("Cutlery" if VERSION == "dev" else f"Cutlery {VERSION}")

        central = QWidget()
        root = QVBoxLayout(central)

        # Top: tool list (with the language button below it) + tool panel
        top = QHBoxLayout()
        left = QVBoxLayout()
        self.tool_list = QListWidget()
        self.tool_list.setFixedWidth(210)
        self.tool_list.addItems([tr(tool.name_key) for tool in self.tools])
        left.addWidget(self.tool_list, 1)
        left.addLayout(self.build_bottom_buttons())
        top.addLayout(left)

        self.panel_holder = QVBoxLayout()
        top.addLayout(self.panel_holder, 1)
        root.addLayout(top, 1)

        self.setCentralWidget(central)
        self.log_window.retranslate()

        self.tool_list.currentRowChanged.connect(self.show_tool)
        if self.tools:
            last_tool = self.settings.get("last_tool")
            tool_ids = [tool.id for tool in self.tools]
            self.tool_list.setCurrentRow(tool_ids.index(last_tool) if last_tool in tool_ids else 0)
        else:
            self.panel_holder.addWidget(QLabel(tr("tools.none")))

    def build_bottom_buttons(self) -> QHBoxLayout:
        """Under the tool list: the language button on the left, About on the right."""
        about = QPushButton(tr("about.button"))
        about.clicked.connect(self.show_about)
        row = QHBoxLayout()
        row.addWidget(self.build_language_button())
        row.addStretch(1)
        row.addWidget(about)
        return row

    def build_language_button(self) -> QToolButton:
        """One button with the current language's flag; clicking it opens
        a menu with every language (flag + name)."""
        current = i18n.current_language()
        button = QToolButton()
        button.setIcon(flag_icon(current))
        button.setIconSize(QSize(24, 16))
        button.setToolTip(i18n.LANGUAGES[current])
        button.setPopupMode(QToolButton.InstantPopup)  # also draws a small arrow: clearly clickable

        menu = QMenu(button)
        for code, name in i18n.LANGUAGES.items():
            action = menu.addAction(flag_icon(code), name, lambda c=code: self.change_language(c))
            if code == current:  # the current language is in bold
                font = action.font()
                font.setBold(True)
                action.setFont(font)
        button.setMenu(menu)
        return button

    def show_about(self):
        AboutWindow(self, on_update_found=self.offer_update).exec()

    def show_tool(self, row: int):
        """Replaces the right panel with the options of the selected tool."""
        if row < 0:
            return
        self.store_tool_values()
        self.current_tool = self.tools[row]
        self.settings.set("last_tool", self.current_tool.id)

        while self.panel_holder.count():
            old_panel = self.panel_holder.takeAt(0).widget()
            if old_panel:
                old_panel.deleteLater()

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 0, 0, 0)
        layout.addLayout(self.build_tool_header())

        description = QLabel(tr(self.current_tool.description_key))
        description.setWordWrap(True)
        layout.addWidget(description)

        saved = self.settings.tool_values(self.current_tool.id)
        self.form = OptionsForm(self.current_tool, saved)
        self.form.analyze_requested.connect(self.start_analysis)
        hint = self.form.drop_hint()
        if hint:  # tools with nothing to drop get no drop zone
            drop_zone = DropZone(hint)
            drop_zone.paths_dropped.connect(self.form.accept_drop)
            layout.addWidget(drop_zone)
        if self.form.has_file_list():
            layout.addWidget(self.form, 1)   # the file list takes the free height
        else:
            layout.addWidget(self.form)
            layout.addStretch(1)             # free space goes below the options

        # Run button, bottom right
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.run_button = QPushButton(tr("btn.run"))
        self.run_button.setDefault(True)
        self.run_button.setMinimumWidth(110)
        self.run_button.clicked.connect(lambda: self.start_run(dry_run=False))
        buttons.addWidget(self.run_button)
        layout.addLayout(buttons)

        self.panel_holder.addWidget(panel)
        self.set_running(self.worker is not None)

    def build_tool_header(self) -> QHBoxLayout:
        """Tool name on the left, "More" menu (Preview, Log) on the right."""
        header = QHBoxLayout()
        title = QLabel(tr(self.current_tool.name_key))
        font = title.font()
        font.setPointSize(font.pointSize() + 12)
        font.setBold(True)
        title.setFont(font)
        header.addWidget(title)
        header.addStretch(1)

        self.log_button = QToolButton()
        self.log_button.setIcon(note_icon(self.palette().windowText().color()))
        self.log_button.setAutoRaise(True)
        self.log_button.clicked.connect(self.show_log)
        self.log_button.setToolTip(tr("act.show_log"))
        header.addWidget(self.log_button)
        return header

    # --- Running a tool -------------------------------------------------------------

    def start_run(self, dry_run: bool):
        tool = self.current_tool
        values = self.checked_values(lambda values: tool.validate(values))
        if values is None:
            return
        header = tr("run.preview_header" if dry_run else "run.header", tool=tr(tool.name_key))
        self.start_job(header, lambda ctx: tool.run(values, ctx), dry_run)

    def start_analysis(self, list_key: str):
        """Fills a tool's file list by running its analyze() in the background."""
        tool = self.current_tool
        values = self.checked_values(lambda values: tool.validate_analyze(values))
        if values is None:
            return
        header = tr("run.analyze_header", tool=tr(tool.name_key))
        self.start_job(header, lambda ctx: tool.analyze(values, ctx), dry_run=True,
                       list_key=list_key)

    def checked_values(self, validate):
        """The form's values, or None (after showing the problem) if they cannot be used."""
        if self.worker or not self.current_tool:
            return None
        values = self.form.values()
        problem = validate(values)
        if problem:
            QMessageBox.warning(self, tr("msg.check_options"), problem)
            return None
        return values

    def start_job(self, header: str, job, dry_run: bool, list_key: str = ""):
        self.store_tool_values()
        self.settings.save()
        if not self.log_window.is_empty():
            self.append_log("")
        self.append_log(f"=== {header} ===")

        self.pending_list_key = list_key
        self.worker = ToolWorker(job, dry_run)
        self.worker.log_line.connect(self.append_log)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished_with.connect(self.on_finished)
        self.set_running(True)

        self.progress_window = ProgressWindow(tr(self.current_tool.name_key), self)
        self.progress_window.cancel_requested.connect(self.cancel_run)
        self.progress_window.show()
        self.worker.start()

    def cancel_run(self):
        if self.worker:
            self.worker.requestInterruption()

    def on_progress(self, done: int, total: int):
        if self.progress_window:
            self.progress_window.set_progress(done, total)

    def on_finished(self, status: str):
        self.worker.wait()
        result = self.worker.result
        self.worker = None
        self.progress_window.finish()  # the progress window goes away
        self.progress_window = None
        self.set_running(False)
        if self.pending_list_key and status == "ok" and self.form:
            self.form.set_file_list(self.pending_list_key, result or [])
        elif not self.pending_list_key and self.form:
            self.form.remove_missing_files()  # the tool may have deleted some
        self.pending_list_key = ""
        if status == "error":
            self.show_log()

    def set_running(self, running: bool):
        self.tool_list.setEnabled(not running)
        if self.form:
            self.form.setEnabled(not running)
            self.run_button.setEnabled(not running)

    # --- Log ----------------------------------------------------------------------------

    def append_log(self, text: str):
        self.log_window.append(text)
        last_line = text.strip().splitlines()[-1] if text.strip() else ""
        if last_line and not last_line.startswith("===") and self.progress_window:
            self.progress_window.set_step(last_line)

    def show_log(self):
        """Opens the log window (or brings it to the front if already open)."""
        self.log_window.show()
        self.log_window.raise_()
        self.log_window.activateWindow()

    # --- Settings -------------------------------------------------------------------------

    def store_tool_values(self):
        if self.current_tool and self.form:
            self.settings.set_tool_values(self.current_tool.id, self.form.values_to_save())

    def change_language(self, code: str):
        if self.worker:
            QMessageBox.information(self, "Cutlery", tr("msg.busy"))
            return
        self.store_tool_values()
        self.settings.set("language", code)
        self.settings.save()
        i18n.set_language(code)
        self.form = None
        self.build_ui()

    # --- Updates ----------------------------------------------------------------------

    def check_for_updates(self):
        """Looks on GitHub in the background; asks only if there is a newer version."""
        if not updater.can_update():
            return
        self.update_checker = ToolWorker(lambda ctx: updater.find_update())
        self.update_checker.log_line.connect(self.log_window.append)  # errors go to the log
        self.update_checker.finished_with.connect(self.on_update_checked)
        self.update_checker.start()

    def on_update_checked(self, status: str):
        self.update_checker.wait()
        update = self.update_checker.result
        self.update_checker = None
        if status != "ok" or update is None or self.worker:
            return  # no update, no connection, or a tool is working: ask next time
        self.offer_update(update)

    def offer_update(self, update):
        """Asks whether to install `update` now (after the check at start, or
        from the About window)."""
        question = QMessageBox(QMessageBox.Question, tr("update.title"),
                               tr("update.available", version=update.version, current=VERSION,
                                  size=format_size(update.file_size)), parent=self)
        update_button = question.addButton(tr("update.btn_update"), QMessageBox.AcceptRole)
        question.addButton(tr("update.btn_later"), QMessageBox.RejectRole)
        question.exec()
        if question.clickedButton() is update_button:
            self.download_update(update)

    def download_update(self, update):
        """Downloads and installs in the background; then the new version opens
        and this one closes."""
        self.store_tool_values()
        self.settings.save()  # before the new version starts and reads them
        self.worker = ToolWorker(lambda ctx: updater.download_and_install(update, ctx))
        self.worker.log_line.connect(self.append_log)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished_with.connect(self.on_update_finished)
        self.set_running(True)
        self.progress_window = ProgressWindow(tr("update.title"), self,
                                              step=tr("update.downloading", version=update.version))
        self.progress_window.cancel_requested.connect(self.cancel_run)
        self.progress_window.show()
        self.worker.start()

    def on_update_finished(self, status: str):
        self.worker.wait()
        installed = self.worker.result
        self.worker = None
        self.progress_window.finish()
        self.progress_window = None
        self.set_running(False)
        if status == "error":
            QMessageBox.warning(self, tr("update.title"), tr("update.failed"))
            self.show_log()
        elif status == "ok" and installed:
            self.close()  # the new version is already opening
        elif status == "ok":
            # macOS, app in a folder it cannot write to: the .dmg is open in Finder
            QMessageBox.information(self, tr("update.title"), tr("update.drag_to_applications"))
            self.close()

    # --- Closing ----------------------------------------------------------------------

    def closeEvent(self, event):
        if self.worker:
            if QMessageBox.question(self, "Cutlery", tr("msg.close_running")) != QMessageBox.Yes:
                event.ignore()
                return
            self.worker.requestInterruption()
            self.worker.wait()
        if self.update_checker:
            self.update_checker.wait()  # a few seconds at most
        self.store_tool_values()
        self.settings.set("window_size", [self.width(), self.height()])
        self.settings.save()
        self.log_window.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Cutlery")
    updater.remove_leftovers()

    settings = Settings()
    default_language = "it" if QLocale.system().name().startswith("it") else "en"
    i18n.load_app_strings()
    i18n.set_language(settings.get("language", default_language))

    tools, errors = load_tools()

    # Build check: CUTLERY_SELFTEST=<file> writes the loaded tools there and exits.
    selftest_file = os.environ.get("CUTLERY_SELFTEST")
    if selftest_file:
        report = [
            "tools: " + ", ".join(tool.id for tool in tools),
            f"errors: {len(errors)}",
            *errors,
            f"language test: {tr('btn.run')}",
            f"version: {VERSION}",
            f"certificates: {'ok' if updater.certificates_found() else 'MISSING'}",
        ]
        # CUTLERY_SELFTEST_UPDATE=<version>: also asks GitHub what that version would update to
        pretend_version = os.environ.get("CUTLERY_SELFTEST_UPDATE")
        if pretend_version:
            try:
                found = updater.find_update(pretend_version)
                report.append(f"update from {pretend_version}: {found.file_name if found else 'none'}")
            except Exception as error:
                report.append(f"update check failed: {error}")
        Path(selftest_file).write_text("\n".join(report) + "\n", encoding="utf-8")
        sys.exit(0)

    window = MainWindow(tools, settings, errors)
    window.show()
    window.check_for_updates()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
