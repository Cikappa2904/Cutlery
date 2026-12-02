"""Cutlery: a Swiss army knife for Premiere Pro editing.

Start with:  python main.py

Window layout: tool list on the left, the selected tool's options on the
right, progress and status at the bottom. Log and Preview live in the "..."
menu so the main view stays clean.
"""
import sys

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QAction, QActionGroup, QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget,
)

from core import i18n
from core.i18n import tr
from core.settings import Settings
from core.tool_loader import load_tools
from core.widgets import DropZone, OptionsForm, menu_icon
from core.worker import ToolWorker


class MainWindow(QMainWindow):
    def __init__(self, tools: list, settings: Settings, load_errors: list):
        super().__init__()
        self.tools = tools
        self.settings = settings
        self.worker = None
        self.current_tool = None
        self.form = None
        self.log_lines = []          # kept across UI rebuilds (e.g. language change)
        self.log_visible = False

        for error in load_errors:
            self.log_lines.append(tr("tools.load_error", error=error))

        self.resize(*self.settings.get("window_size", [900, 560]))
        self.build_ui()

    # --- Building the interface -------------------------------------------------

    def build_ui(self):
        self.setWindowTitle("Cutlery")
        self.build_menu()

        central = QWidget()
        root = QVBoxLayout(central)

        # Top: tool list + tool panel
        top = QHBoxLayout()
        self.tool_list = QListWidget()
        self.tool_list.setFixedWidth(210)
        for tool in self.tools:
            QListWidgetItem(tr(tool.name_key), self.tool_list)
        top.addWidget(self.tool_list)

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

        # Log panel (hidden by default, opened from the "..." menu)
        self.log_panel = QWidget()
        log_layout = QVBoxLayout(self.log_panel)
        log_layout.setContentsMargins(0, 0, 0, 0)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setPlainText("\n".join(self.log_lines))
        log_buttons = QHBoxLayout()
        for key, handler in (("log.copy", self.copy_log), ("log.save", self.save_log),
                             ("log.clear", self.clear_log)):
            button = QPushButton(tr(key))
            button.clicked.connect(handler)
            log_buttons.addWidget(button)
        log_buttons.addStretch(1)
        log_layout.addLayout(log_buttons)
        log_layout.addWidget(self.log_view)
        self.log_panel.setVisible(self.log_visible)
        root.addWidget(self.log_panel, 1)

        self.setCentralWidget(central)

        self.tool_list.currentRowChanged.connect(self.show_tool)
        if self.tools:
            last = self.settings.get("last_tool")
            ids = [t.id for t in self.tools]
            self.tool_list.setCurrentRow(ids.index(last) if last in ids else 0)
        else:
            self.panel_holder.addWidget(QLabel(tr("tools.none")))

    def build_menu(self):
        bar = self.menuBar()
        bar.clear()
        settings_menu = bar.addMenu(tr("menu.settings"))
        language_menu = settings_menu.addMenu(tr("menu.language"))
        group = QActionGroup(self)
        for code, name in i18n.LANGUAGES.items():
            action = QAction(name, self, checkable=True)
            action.setChecked(code == i18n.current_language())
            action.triggered.connect(lambda _=False, c=code: self.change_language(c))
            group.addAction(action)
            language_menu.addAction(action)

    def show_tool(self, row: int):
        """Replaces the right panel with the options of the selected tool."""
        if row < 0:
            return
        self.store_tool_values()
        self.current_tool = self.tools[row]
        self.settings.set("last_tool", self.current_tool.id)

        while self.panel_holder.count():
            old = self.panel_holder.takeAt(0).widget()
            if old:
                old.deleteLater()

        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 0, 0, 0)

        # Header: tool name on the left, "More" menu (Preview, Log) on the right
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
        self.log_action = more_menu.addAction(tr("act.show_log"), self.toggle_log)
        self.log_action.setCheckable(True)
        self.log_action.setChecked(self.log_visible)
        self.more_button.setMenu(more_menu)
        header.addWidget(self.more_button)
        layout.addLayout(header)

        description = QLabel(tr(self.current_tool.description_key))
        description.setWordWrap(True)
        layout.addWidget(description)

        saved = self.settings.tool_values(self.current_tool.id)
        self.form = OptionsForm(self.current_tool.options, saved)
        drop_zone = DropZone()
        drop_zone.paths_dropped.connect(self.form.accept_drop)
        layout.addWidget(drop_zone)
        layout.addWidget(self.form)
        layout.addStretch(1)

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

    # --- Running a tool -------------------------------------------------------------

    def start_run(self, dry_run: bool):
        if self.worker or not self.current_tool:
            return
        values = self.form.values()
        error = self.current_tool.validate(values)
        if error:
            QMessageBox.warning(self, tr("msg.check_options"), error)
            return
        self.store_tool_values()
        self.settings.save()

        header = tr("run.preview_header" if dry_run else "run.header",
                    tool=tr(self.current_tool.name_key))
        if self.log_lines:
            self.append_log("")
        self.append_log(f"=== {header} ===")
        self.progress_bar.setRange(0, 0)  # "busy" animation until the tool reports progress

        self.worker = ToolWorker(self.current_tool, values, dry_run)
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
        self.worker = None
        self.set_running(False)
        if self.progress_bar.maximum() == 0:
            self.progress_bar.setRange(0, 1)
        if status == "ok":
            self.progress_bar.setValue(self.progress_bar.maximum())
        self.status_label.setText(tr(f"status.{status}"))
        if status == "error" and not self.log_visible:
            self.toggle_log()

    def set_running(self, running: bool):
        self.cancel_button.setEnabled(running)
        self.tool_list.setEnabled(not running)
        if self.form:
            self.form.setEnabled(not running)
            self.run_button.setEnabled(not running)
            self.more_button.setEnabled(not running)

    # --- Log ----------------------------------------------------------------------------

    def append_log(self, text: str):
        self.log_lines.append(text)
        self.log_view.appendPlainText(text)
        last_line = text.strip().splitlines()[-1] if text.strip() else ""
        if last_line and not last_line.startswith("==="):
            self.status_label.setText(last_line)

    def toggle_log(self):
        self.log_visible = not self.log_visible
        self.log_panel.setVisible(self.log_visible)
        if self.form:
            self.log_action.setChecked(self.log_visible)

    def copy_log(self):
        QGuiApplication.clipboard().setText(self.log_view.toPlainText())

    def save_log(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("log.save"), "cutlery_log.txt", "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.log_view.toPlainText())

    def clear_log(self):
        self.log_lines.clear()
        self.log_view.clear()

    # --- Settings -------------------------------------------------------------------------

    def store_tool_values(self):
        if self.current_tool and self.form:
            self.settings.set_tool_values(self.current_tool.id, self.form.values())

    def change_language(self, code: str):
        if self.worker:
            QMessageBox.information(self, "Cutlery", tr("msg.busy"))
            self.build_menu()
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
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Cutlery")

    settings = Settings()
    default_language = "it" if QLocale.system().name().startswith("it") else "en"
    i18n.load_app_strings()
    i18n.set_language(settings.get("language", default_language))

    tools, errors = load_tools()
    window = MainWindow(tools, settings, errors)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
