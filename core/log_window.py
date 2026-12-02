"""Separate window that shows the log of every run.

It lives for the whole session: closing it only hides it, so the text is
kept and new lines keep arriving while it is hidden.
"""
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from core.i18n import tr


class LogWindow(QWidget):
    def __init__(self):
        super().__init__()  # no parent: a real separate window
        self.resize(720, 420)

        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)

        self.buttons = {}
        row = QHBoxLayout()
        for key, handler in (("log.copy", self.copy), ("log.save", self.save),
                             ("log.clear", self.view.clear)):
            button = QPushButton()
            button.clicked.connect(handler)
            self.buttons[key] = button
            row.addWidget(button)
        row.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.view)
        self.retranslate()

    def retranslate(self):
        """Updates the texts after a language change."""
        self.setWindowTitle(tr("log.title"))
        for key, button in self.buttons.items():
            button.setText(tr(key))

    def append(self, text: str):
        self.view.appendPlainText(text)

    def is_empty(self) -> bool:
        return not self.view.toPlainText()

    def copy(self):
        QGuiApplication.clipboard().setText(self.view.toPlainText())

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("log.save"), "cutlery_log.txt", "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.view.toPlainText())
