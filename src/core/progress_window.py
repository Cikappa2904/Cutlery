"""Small window with a progress bar, shown while a tool works (like Premiere's
render window). It goes away by itself when the tool has finished.

While it is open the main window cannot be used. Cancel, Esc and the close
button all ask the tool to stop; the window closes when the tool really has.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from core.i18n import tr


class ProgressWindow(QDialog):
    cancel_requested = Signal()

    def __init__(self, title: str, parent, step: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowModality(Qt.WindowModal)
        self.setMinimumWidth(460)
        self.finished_work = False

        self.step_label = QLabel(step or tr("progress.working"))   # then: the tool's latest log line
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)  # "busy" animation until the tool reports progress
        self.cancel_button = QPushButton(tr("btn.cancel"))
        self.cancel_button.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.step_label)
        layout.addWidget(self.bar)
        layout.addLayout(buttons)

    def set_step(self, text: str):
        if not self.cancel_button.isEnabled():
            return  # keep showing "Cancelling..."
        # Long lines (full paths) are cut in the middle, so the window keeps its size
        width = self.step_label.width()
        self.step_label.setText(self.fontMetrics().elidedText(text, Qt.ElideMiddle, width))

    def set_progress(self, done: int, total: int):
        self.bar.setRange(0, max(total, 1))
        self.bar.setValue(done)

    def finish(self):
        """Called when the tool has stopped: now the window may really close."""
        self.finished_work = True
        self.accept()

    def reject(self):
        # Cancel button, Esc or the close button: ask to stop, but stay open
        # until the tool has actually stopped.
        if self.finished_work:
            super().reject()
            return
        if self.cancel_button.isEnabled():
            self.cancel_button.setEnabled(False)
            self.step_label.setText(tr("progress.cancelling"))
            self.cancel_requested.emit()
