"""Reusable interface pieces: the drop zone and the form built from a tool's options."""
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

from core.base_tool import CheckOption, ChoiceOption, FileListOption, FileOption, FolderOption
from core.i18n import tr
from core.util import format_size


def note_icon(color: QColor, size: int = 16) -> QIcon:
    """A sheet of paper with a folded corner, lines of text and a pencil (like 📝),
    drawn in the given colour. Coordinates are on a 32 x 32 grid, scaled to `size`."""
    pixmap = QPixmap(size * 2, size * 2)  # drawn at 2x for HiDPI screens
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(size * 2 / 32, size * 2 / 32)
    pen = QPen(color, 2.2)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)

    # Sheet with the top right corner folded
    sheet = QPolygonF([QPointF(6, 3), QPointF(20, 3), QPointF(26, 9),
                       QPointF(26, 29), QPointF(6, 29)])
    painter.drawPolygon(sheet)
    painter.drawPolyline(QPolygonF([QPointF(20, 3), QPointF(20, 9), QPointF(26, 9)]))
    # Lines of text
    for y, end in ((14, 21), (19, 21), (24, 14)):
        painter.drawLine(QPointF(10, y), QPointF(end, y))

    # Pencil, tip at the bottom right, pointing down-left
    painter.translate(18, 27)
    painter.rotate(-45)
    body = QPolygonF([QPointF(0, 0), QPointF(5, -2.6), QPointF(17, -2.6),
                      QPointF(17, 2.6), QPointF(5, 2.6)])
    painter.setCompositionMode(QPainter.CompositionMode_Clear)
    painter.setPen(QPen(Qt.transparent, 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawPolygon(body)  # clears a margin, so the pencil stands out over the sheet
    painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
    painter.setPen(pen)
    painter.setBrush(color)
    painter.drawPolygon(body)
    # Thin cut between the sharpened tip and the body
    painter.setCompositionMode(QPainter.CompositionMode_Clear)
    painter.setPen(QPen(Qt.transparent, 1.4))
    painter.drawLine(QPointF(5.5, -2.2), QPointF(5.5, 2.2))
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


FLAG_COLORS = {
    "it": ("#009246", "#FFFFFF", "#CE2B37"),          # green, white, red
    "en": ("#012169", "#FFFFFF", "#C8102E"),          # blue, white, red (United Kingdom)
}


def _flag_pixmap(code: str, width: int, height: int) -> QPixmap:
    """Draws a small flag (drawn rather than emoji: Windows shows emoji flags as letters).
    To add a language, add its flag here; unknown codes get a grey box."""
    w, h = width * 2, height * 2  # drawn at 2x for HiDPI screens
    pixmap = QPixmap(w, h)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setClipRect(0, 0, w, h)

    if code == "it":  # three vertical bands
        for band, color in enumerate(FLAG_COLORS["it"]):
            painter.fillRect(round(band * w / 3), 0, round(w / 3) + 1, h, QColor(color))
    elif code == "en":  # simplified Union Jack
        blue, white, red = (QColor(c) for c in FLAG_COLORS["en"])
        painter.fillRect(0, 0, w, h, blue)
        for color, thickness in ((white, h / 5), (red, h / 12)):  # diagonal crosses
            painter.setPen(QPen(color, thickness))
            painter.drawLine(0, 0, w, h)
            painter.drawLine(0, h, w, 0)
        for color, thickness in ((white, h / 3), (red, h / 5)):   # straight crosses
            painter.fillRect(round(w / 2 - thickness / 2), 0, round(thickness), h, color)
            painter.fillRect(0, round(h / 2 - thickness / 2), w, round(thickness), color)
    else:
        painter.fillRect(0, 0, w, h, QColor("#888888"))

    painter.setClipping(False)  # thin border, so white bands show on light themes
    painter.setPen(QPen(QColor(0, 0, 0, 90), 1))
    painter.setBrush(Qt.NoBrush)
    painter.drawRect(0, 0, w - 1, h - 1)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return pixmap


def flag_icon(code: str, width: int = 24, height: int = 16) -> QIcon:
    return QIcon(_flag_pixmap(code, width, height))


class DropZone(QLabel):
    """Dashed area where the user drops folders or files."""

    paths_dropped = Signal(list)

    def __init__(self, hint: str, parent=None):
        super().__init__(hint, parent)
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


class PathField(QWidget):
    """Text field + Browse button for choosing a folder or a file."""

    changed = Signal()

    def __init__(self, pick_file=False, file_filter="", placeholder="", parent=None):
        super().__init__(parent)
        self.pick_file = pick_file
        self.file_filter = file_filter
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.textChanged.connect(self.changed)
        browse = QPushButton(tr("btn.browse"))
        browse.clicked.connect(self._browse)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.edit, 1)
        layout.addWidget(browse)

    def _browse(self):
        if self.pick_file:
            path, _ = QFileDialog.getOpenFileName(self, tr("btn.browse"), self.edit.text(), self.file_filter)
        else:
            path = QFileDialog.getExistingDirectory(self, tr("btn.browse"), self.edit.text())
        if path:
            self.edit.setText(str(Path(path)))

    def value(self) -> str:
        return self.edit.text().strip()

    def set_value(self, value: str):
        self.edit.setText(value or "")


class FileListField(QWidget):
    """"Analyze" button + list of files with checkboxes."""

    analyze_requested = Signal()

    COL_NAME, COL_SIZE, COL_NOTE, COL_FOLDER = range(4)

    def __init__(self, label: str, hint: str, parent=None):
        super().__init__(parent)
        self.hint = hint
        self.entries = None  # None = not analyzed yet

        self.analyze_button = QPushButton(tr("list.analyze"))
        self.analyze_button.clicked.connect(self.analyze_requested)
        self.summary = QLabel()
        top = QHBoxLayout()
        top.addWidget(QLabel(label))
        top.addWidget(self.analyze_button)
        top.addWidget(self.summary, 1)
        for key, checked in (("list.all", True), ("list.none", False)):
            button = QPushButton(tr(key))  # a normal button: flat ones look like plain text on macOS
            button.clicked.connect(lambda _=False, c=checked: self.set_all(c))
            top.addWidget(button)

        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setHeaderLabels([tr("list.name"), tr("list.size"), tr("list.note"), tr("list.folder")])
        header = self.tree.header()
        header.setSectionResizeMode(self.COL_NAME, QHeaderView.Interactive)
        header.setSectionResizeMode(self.COL_SIZE, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(self.COL_NOTE, QHeaderView.ResizeToContents)
        # Full paths, never cut with "...": a horizontal scroll bar appears when they are long.
        header.setSectionResizeMode(self.COL_FOLDER, QHeaderView.ResizeToContents)
        header.setStretchLastSection(False)
        self.tree.setTextElideMode(Qt.ElideNone)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.tree.setHorizontalScrollMode(QTreeWidget.ScrollPerPixel)
        self.tree.setColumnWidth(self.COL_NAME, 260)
        self.tree.setMinimumHeight(120)
        self.tree.itemChanged.connect(self.update_summary)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.tree, 1)
        self.clear()

    def clear(self):
        self.entries = None
        self.tree.clear()
        self.summary.setText(self.hint)

    def set_entries(self, entries: list, is_ticked):
        """is_ticked(entry) -> bool tells which rows start ticked."""
        self.entries = sorted(entries, key=lambda e: (e.size or 0), reverse=True)
        self.tree.blockSignals(True)
        self.tree.clear()
        for entry in self.entries:
            path = Path(entry.path)
            item = QTreeWidgetItem([path.name, format_size(entry.size), entry.note, str(path.parent)])
            item.setData(self.COL_NAME, Qt.UserRole, entry)
            item.setTextAlignment(self.COL_SIZE, Qt.AlignRight | Qt.AlignVCenter)
            item.setToolTip(self.COL_FOLDER, str(path))
            flags = Qt.ItemIsUserCheckable | Qt.ItemIsSelectable
            if entry.available:
                flags |= Qt.ItemIsEnabled
            item.setFlags(flags)
            self.tree.addTopLevelItem(item)
        self.tree.blockSignals(False)
        self.update_ticks(is_ticked)

    def update_ticks(self, is_ticked):
        """Recomputes which rows are ticked (e.g. after an option changed)."""
        self.tree.blockSignals(True)
        for item in self._items():
            entry = item.data(self.COL_NAME, Qt.UserRole)
            ticked = entry.available and is_ticked(entry)
            item.setCheckState(self.COL_NAME, Qt.Checked if ticked else Qt.Unchecked)
        self.tree.blockSignals(False)
        self.update_summary()

    def remove_missing(self):
        """Drops the rows whose file no longer exists (e.g. the tool deleted it).
        The other rows keep their ticks."""
        for item in self._items():
            entry = item.data(self.COL_NAME, Qt.UserRole)
            if entry.available and not Path(entry.path).exists():
                self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(item))
                self.entries.remove(entry)
        self.update_summary()

    def set_all(self, checked: bool):
        self.update_ticks(lambda entry: checked)

    def _items(self):
        return [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]

    def checked_entries(self):
        return [item.data(self.COL_NAME, Qt.UserRole) for item in self._items()
                if item.checkState(self.COL_NAME) == Qt.Checked]

    def update_summary(self, *_):
        if self.entries is None:
            return
        chosen = self.checked_entries()
        total = sum(e.size or 0 for e in chosen)
        self.summary.setText(tr("list.summary", n=len(chosen), total=len(self.entries),
                                size=format_size(total)))

    def value(self):
        return None if self.entries is None else [e.path for e in self.checked_entries()]


class OptionsForm(QWidget):
    """Builds input fields from a tool's `options` list."""

    analyze_requested = Signal(str)  # key of the FileListOption

    def __init__(self, tool, values: dict, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.options = tool.options
        self.fields = {}
        # Short options go in a form (label + field rows); file lists go below it,
        # outside the form, so they can grow when the window gets taller.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        layout = QFormLayout()
        # The same look on every system (macOS would keep fields tiny and labels on the right)
        layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        layout.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        outer.addLayout(layout)
        self.form_layout = layout

        for opt in self.options:
            if isinstance(opt, (FolderOption, FileOption)):
                is_file = isinstance(opt, FileOption)
                optional = not is_file and opt.optional
                field = PathField(pick_file=is_file,
                                  file_filter=opt.file_filter if is_file else "",
                                  placeholder=tr("opt.optional") if optional else "")
                field.set_value(values.get(opt.key, opt.default))
                field.changed.connect(lambda k=opt.key: self._on_path_changed(k))
                layout.addRow(tr(opt.label_key), field)
            elif isinstance(opt, CheckOption):
                field = QCheckBox(tr(opt.label_key))
                # macOS sizes the box for its small square and cuts the bottom of the text
                field.setMinimumHeight(field.fontMetrics().height() + 6)
                field.setChecked(bool(values.get(opt.key, opt.default)))
                field.toggled.connect(lambda _, k=opt.key: self._on_choice_changed(k))
                layout.addRow(field)  # whole row, aligned left like the labels
            elif isinstance(opt, ChoiceOption):
                field = QComboBox()
                for value, label_key in opt.choices:
                    field.addItem(tr(label_key), value)
                index = field.findData(values.get(opt.key, opt.default))
                field.setCurrentIndex(max(index, 0))
                field.currentIndexChanged.connect(lambda _, k=opt.key: self._on_choice_changed(k))
                layout.addRow(tr(opt.label_key), field)
            elif isinstance(opt, FileListOption):
                field = FileListField(tr(opt.label_key), tr(opt.hint_key))
                field.analyze_requested.connect(lambda k=opt.key: self.analyze_requested.emit(k))
                outer.addWidget(field, 1)
            else:
                continue
            self.fields[opt.key] = field

        # Notes the tool wants under some options (see Tool.option_note)
        self.notes = {}
        values = self.values()
        for opt in self.options:
            if self.tool.option_note(opt.key, values):
                note = QLabel()
                note.setForegroundRole(QPalette.PlaceholderText)  # dimmer than normal text
                note.setTextInteractionFlags(Qt.TextSelectableByMouse)
                note.setContentsMargins(24, 0, 0, 0)  # lined up with the checkbox text
                field = self.fields[opt.key]
                layout.insertRow(layout.getWidgetPosition(field)[0] + 1, note)
                self.notes[opt.key] = note
        self._refresh_notes()
        self._update_visibility()

    def has_file_list(self) -> bool:
        """True if the form has a file list, which should take the free height."""
        return bool(self._lists())

    # --- File lists ---------------------------------------------------------------

    def _lists(self):
        return [f for f in self.fields.values() if isinstance(f, FileListField)]

    def _lists_affected_by(self, key: str):
        return [self.fields[opt.key] for opt in self.options if isinstance(opt, FileListOption)
                and (not opt.affected_by or key in opt.affected_by)]

    def remove_missing_files(self):
        for file_list in self._lists():
            file_list.remove_missing()

    def _on_path_changed(self, key: str):
        # A different file or folder makes the analysis out of date.
        self._refresh_notes()
        for file_list in self._lists_affected_by(key):
            file_list.clear()

    def _on_choice_changed(self, key: str):
        # A checkbox or choice only changes which rows are shown and ticked.
        self._refresh_notes()
        self._update_visibility()
        values = self.values()
        for file_list in self._lists_affected_by(key):
            if file_list.entries is not None:
                file_list.update_ticks(lambda entry: self.tool.is_selected(entry, values))

    # --- Showing and hiding (depends_on) ---------------------------------------

    def _is_wanted(self, opt, values) -> bool:
        """Whether an option's depends_on condition holds:
        "backup" = the checkbox is ticked, "source=project" = the choice is "project"."""
        if not opt.depends_on:
            return True
        key, _, wanted = opt.depends_on.partition("=")
        return values.get(key) == wanted if wanted else bool(values.get(key))

    def _update_visibility(self):
        values = self.values()
        for opt in self.options:
            field = self.fields.get(opt.key)
            if field is None:
                continue
            visible = self._is_wanted(opt, values)
            if isinstance(field, FileListField):
                field.setVisible(visible)
                continue
            self.form_layout.setRowVisible(field, visible)  # hides the label too
            if opt.key in self.notes:
                self.form_layout.setRowVisible(self.notes[opt.key], visible)

    def _reveal(self, opt):
        """Changes the checkbox or choice that hides `opt`, so it is shown
        (e.g. a dropped .prproj switches the tool to "project")."""
        if not opt.depends_on:
            return
        key, _, wanted = opt.depends_on.partition("=")
        control = self.fields.get(key)
        if isinstance(control, QCheckBox):
            control.setChecked(True)
        elif isinstance(control, QComboBox):
            control.setCurrentIndex(max(control.findData(wanted), 0))

    def _refresh_notes(self):
        values = self.values()
        for key, note in self.notes.items():
            note.setText(self.tool.option_note(key, values))

    def set_file_list(self, key: str, entries: list):
        values = self.values()
        self.fields[key].set_entries(entries, lambda entry: self.tool.is_selected(entry, values))

    # --- Values --------------------------------------------------------------------

    def values(self) -> dict:
        result = {}
        for opt in self.options:
            field = self.fields.get(opt.key)
            if isinstance(field, (PathField, FileListField)):
                result[opt.key] = field.value()
            elif isinstance(field, QCheckBox):
                result[opt.key] = field.isChecked()
            elif isinstance(field, QComboBox):
                result[opt.key] = field.currentData()
        return result

    def values_to_save(self) -> dict:
        """Like values(), without the file lists (they are never saved)."""
        return {key: value for key, value in self.values().items()
                if not isinstance(self.fields[key], FileListField)}

    def drop_hint(self) -> str:
        """Text of the drop zone, based on the options that accept drops:
        "Drop a .prproj file here", "Drop a folder here" or both."""
        options = self._drop_options()
        extensions = [ext for opt in options if isinstance(opt, FileOption) for ext in opt.extensions]
        takes_folder = any(isinstance(opt, FolderOption) for opt in options)
        if extensions and takes_folder:
            return tr("drop.hint_both", ext=" / ".join(extensions))
        if extensions:
            return tr("drop.hint_file", ext=" / ".join(extensions))
        return tr("drop.hint_folder") if takes_folder else ""

    def _drop_options(self):
        return [opt for opt in self.options
                if isinstance(opt, (FileOption, FolderOption)) and opt.accepts_drop]

    def accept_drop(self, paths: list):
        """Puts dropped items in the fields that accept drops:
        a matching file in a FileOption, otherwise a folder in the first FolderOption.
        If that field is hidden (depends_on), it is shown."""
        paths = [Path(p) for p in paths]
        options = self._drop_options()
        for opt in options:
            if isinstance(opt, FileOption):
                match = next((p for p in paths if p.is_file() and (
                    not opt.extensions or p.suffix.lower() in opt.extensions)), None)
                if match:
                    self.fields[opt.key].set_value(str(match))
                    self._reveal(opt)
                    return
        for opt in options:
            if isinstance(opt, FolderOption):
                folder = paths[0] if paths[0].is_dir() else paths[0].parent
                self.fields[opt.key].set_value(str(folder))
                self._reveal(opt)
                return
