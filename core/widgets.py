"""Reusable interface pieces: the drop zone and the form built from a tool's options."""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QWidget,
)

from core.base_tool import CheckOption, ChoiceOption, FolderOption
from core.i18n import tr


def menu_icon(color: QColor, size: int = 16) -> QIcon:
    """A "hamburger" icon (three lines) drawn in the given colour,
    so it matches both light and dark themes."""
    pixmap = QPixmap(size * 2, size * 2)  # drawn at 2x for sharp edges on HiDPI screens
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(color, 3)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    for y in (8, 16, 24):
        painter.drawLine(6, y, size * 2 - 6, y)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


class DropZone(QLabel):
    """Dashed area where the user drops folders or files."""

    paths_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(tr("drop.hint"), parent)
        self.setAlignment(Qt.AlignCenter)
        self.setAcceptDrops(True)
        self.setMinimumHeight(80)
        self._set_highlight(False)

    def _set_highlight(self, on: bool):
        border = "palette(highlight)" if on else "palette(mid)"
        self.setStyleSheet(
            f"QLabel {{ border: 2px dashed {border}; border-radius: 8px;"
            f" padding: 12px; }}"
        )

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._set_highlight(True)

    def dragLeaveEvent(self, event):
        self._set_highlight(False)

    def dropEvent(self, event):
        self._set_highlight(False)
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.paths_dropped.emit(paths)


class FolderField(QWidget):
    """Text field + Browse button for choosing a folder."""

    def __init__(self, placeholder="", parent=None):
        super().__init__(parent)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        browse = QPushButton(tr("btn.browse"))
        browse.clicked.connect(self._browse)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit, 1)
        layout.addWidget(browse)

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, tr("btn.browse"), self.edit.text())
        if folder:
            self.edit.setText(folder)

    def value(self) -> str:
        return self.edit.text().strip()

    def set_value(self, value: str):
        self.edit.setText(value or "")


class OptionsForm(QWidget):
    """Builds input fields from a tool's `options` list."""

    def __init__(self, options: list, values: dict, parent=None):
        super().__init__(parent)
        self.options = options
        self.fields = {}
        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        for opt in options:
            if isinstance(opt, FolderOption):
                placeholder = tr("opt.optional") if opt.optional else ""
                field = FolderField(placeholder)
                field.set_value(values.get(opt.key, opt.default))
                layout.addRow(tr(opt.label_key), field)
            elif isinstance(opt, CheckOption):
                field = QCheckBox(tr(opt.label_key))
                field.setChecked(bool(values.get(opt.key, opt.default)))
                layout.addRow("", field)
            elif isinstance(opt, ChoiceOption):
                field = QComboBox()
                for value, label_key in opt.choices:
                    field.addItem(tr(label_key), value)
                index = field.findData(values.get(opt.key, opt.default))
                field.setCurrentIndex(max(index, 0))
                layout.addRow(tr(opt.label_key), field)
            else:
                continue
            self.fields[opt.key] = field

        # Fields that depend on a checkbox are shown only when it is ticked.
        for opt in options:
            if opt.depends_on and opt.depends_on in self.fields:
                box = self.fields[opt.depends_on]
                target = self.fields[opt.key]
                layout.setRowVisible(target, box.isChecked())
                box.toggled.connect(lambda checked, t=target: layout.setRowVisible(t, checked))

    def values(self) -> dict:
        result = {}
        for opt in self.options:
            field = self.fields.get(opt.key)
            if isinstance(field, FolderField):
                result[opt.key] = field.value()
            elif isinstance(field, QCheckBox):
                result[opt.key] = field.isChecked()
            elif isinstance(field, QComboBox):
                result[opt.key] = field.currentData()
        return result

    def accept_drop(self, paths: list):
        """Puts the first dropped folder in the first field that accepts drops."""
        for opt in self.options:
            if isinstance(opt, FolderOption) and opt.accepts_drop:
                first = Path(paths[0])
                folder = first if first.is_dir() else first.parent
                self.fields[opt.key].set_value(str(folder))
                return
