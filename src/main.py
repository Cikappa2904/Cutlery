"""Cutlery: a Swiss army knife for Premiere Pro editing.

Start with:  python src/main.py

Window layout: tool list on the left, the selected tool's options on the
right, progress and status at the bottom. Log and Preview live in the "More"
menu so the main view stays clean.
"""
import os
import sys
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit(f"Cutlery needs Python 3.10 or newer (this is {sys.version.split()[0]}).")

from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QListWidget, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton,
    QToolButton, QVBoxLayout, QWidget,
)

from core import i18n
from core.i18n import tr
from core.log_window import LogWindow
from core.settings import Settings
from core.tool_loader import load_tools
from core.widgets import DropZone, OptionsForm, flag_icon, menu_icon
from core.worker import ToolWorker


class MainWindow(QMainWindow):
    def __init__(self, tools: list, settings: Settings, load_errors: list):
        super().__init__()
        self.tools = tools
        self.settings = settings
        self.worker = None
        self.current_tool = None
        self.form = None
        self.pending_list_key = ""   # file list waiting for an analysis result

        # The log is a separate window, created once and kept for the whole session.
        self.log_window = LogWindow()
        for error in load_errors:
            self.log_window.append(tr("tools.load_error", error=error))

        self.resize(*self.settings.get("window_size", [900, 560]))
        self.build_ui()

    # --- Building the interface -------------------------------------------------

    def build_ui(self):
        self.setWindowTitle("Cutlery")

        central = QWidget()
        root = QVBoxLayout(central)

        # Top: tool list (with the language flags below it) + tool panel
        top = QHBoxLayout()
        left = QVBoxLayout()
        self.tool_list = QListWidget()
        self.tool_list.setFixedWidth(210)
        self.tool_list.addItems([tr(tool.name_key) for tool in self.tools])
        left.addWidget(self.tool_list, 1)
        left.addLayout(self.build_language_flags())
        top.addLayout(left)

        self.panel_holder = QVBoxLayout()
        top.addLayout(self.panel_holder, 1)
        root.addLayout(top, 1)

        # Bottom: progress, cancel, status
        bottom = QHBoxLayout()
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.cancel_button = QPushButton(tr("btn.cancel"))
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_run)
        bottom.addWidget(self.progress_bar, 1)
        bottom.addWidget(self.cancel_button)
        root.addLayout(bottom)

        self.status_label = QLabel(tr("status.ready"))
        self.status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        root.addWidget(self.status_label)

        self.setCentralWidget(central)
        self.log_window.retranslate()

        self.tool_list.currentRowChanged.connect(self.show_tool)
        if self.tools:
            last_tool = self.settings.get("last_tool")
            tool_ids = [tool.id for tool in self.tools]
            self.tool_list.setCurrentRow(tool_ids.index(last_tool) if last_tool in tool_ids else 0)
        else:
            self.panel_holder.addWidget(QLabel(tr("tools.none")))

    def build_language_flags(self) -> QHBoxLayout:
        """One flag button per language; the current one is in full colour."""
        row = QHBoxLayout()
        row.setSpacing(2)
        self.flag_buttons = {}
        for code, name in i18n.LANGUAGES.items():
            button = QToolButton()
            button.setIcon(flag_icon(code))
            button.setIconSize(QSize(24, 16))
            button.setToolTip(name)
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setChecked(code == i18n.current_language())
            button.clicked.connect(lambda _=False, c=code: self.change_language(c))
            self.flag_buttons[code] = button
            row.addWidget(button)
        row.addStretch(1)
        return row

    def update_language_flags(self):
        for code, button in self.flag_buttons.items():
            button.setChecked(code == i18n.current_language())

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
        font.setPointSize(font.pointSize() + 4)
        font.setBold(True)
        title.setFont(font)
        header.addWidget(title)
        header.addStretch(1)

        self.more_button = QToolButton()
        self.more_button.setText(tr("btn.more"))
        self.more_button.setIcon(menu_icon(self.palette().windowText().color()))
        self.more_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.more_button.setAutoRaise(True)
        self.more_button.setPopupMode(QToolButton.InstantPopup)
        self.more_button.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        more_menu = QMenu(self.more_button)
        more_menu.addAction(tr("act.preview"), lambda: self.start_run(dry_run=True))
        more_menu.addAction(tr("act.show_log"), self.show_log)
        self.more_button.setMenu(more_menu)
        header.addWidget(self.more_button)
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
        self.progress_bar.setRange(0, 0)  # "busy" animation until the tool reports progress

        self.pending_list_key = list_key
        self.worker = ToolWorker(job, dry_run)
        self.worker.log_line.connect(self.append_log)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished_with.connect(self.on_finished)
        self.set_running(True)
        self.status_label.setText(tr("status.running"))
        self.worker.start()

    def cancel_run(self):
        if self.worker:
            self.worker.requestInterruption()
            self.cancel_button.setEnabled(False)

    def on_progress(self, done: int, total: int):
        self.progress_bar.setRange(0, max(total, 1))
        self.progress_bar.setValue(done)

    def on_finished(self, status: str):
        self.worker.wait()
        result = self.worker.result
        self.worker = None
        self.set_running(False)
        if self.pending_list_key and status == "ok" and self.form:
            self.form.set_file_list(self.pending_list_key, result or [])
        self.pending_list_key = ""
        if self.progress_bar.maximum() == 0:
            self.progress_bar.setRange(0, 1)
        if status == "ok":
            self.progress_bar.setValue(self.progress_bar.maximum())
        self.status_label.setText(tr(f"status.{status}"))
        if status == "error":
            self.show_log()

    def set_running(self, running: bool):
        self.cancel_button.setEnabled(running)
        self.tool_list.setEnabled(not running)
        if self.form:
            self.form.setEnabled(not running)
            self.run_button.setEnabled(not running)
            self.more_button.setEnabled(not running)

    # --- Log ----------------------------------------------------------------------------

    def append_log(self, text: str):
        self.log_window.append(text)
        last_line = text.strip().splitlines()[-1] if text.strip() else ""
        if last_line and not last_line.startswith("==="):
            self.status_label.setText(last_line)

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
            self.update_language_flags()
            return
        self.store_tool_values()
        self.settings.set("language", code)
        self.settings.save()
        i18n.set_language(code)
        self.form = None
        self.build_ui()

    def closeEvent(self, event):
        if self.worker:
            if QMessageBox.question(self, "Cutlery", tr("msg.close_running")) != QMessageBox.Yes:
                event.ignore()
                return
            self.worker.requestInterruption()
            self.worker.wait()
        self.store_tool_values()
        self.settings.set("window_size", [self.width(), self.height()])
        self.settings.save()
        self.log_window.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Cutlery")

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
        ]
        Path(selftest_file).write_text("\n".join(report) + "\n", encoding="utf-8")
        sys.exit(0)

    window = MainWindow(tools, settings, errors)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
