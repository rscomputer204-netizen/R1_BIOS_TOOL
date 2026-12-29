"""R1 firmware merge and XML-guided splitter. No flash or in-place writes."""
from functools import partial
import os
from pathlib import Path
from threading import Event

from PySide6.QtCore import QSize, QThread, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

import firmware_merge as firmware
from spi_identity import suggest_order


_STYLE = '''
QDialog#MergeTool { background: #0c121b; color: #edf4fc; }
QDialog#MergeTool QWidget { font-family: 'Segoe UI'; font-size: 12px; }
QDialog#MergeTool QLabel { color: #adc1d5; border: none; background: transparent; }
QDialog#MergeTool QLabel#size { color: #b9cbe0; font-weight: bold; }
QDialog#MergeTool QLabel#mapName { color: #e0edf7; }
QDialog#MergeTool QLabel#numeric { font-family: 'Consolas'; color: #c0d7e9; }
QDialog#MergeTool QLabel#primary { color: #54d8ff; font-weight: bold; }
QDialog#MergeTool QLabel#secondary { color: #74e6c5; font-weight: bold; }
QDialog#MergeTool QLabel#column { font-weight: bold; color: #94aac3; font-size: 10px; letter-spacing: 1px; }
QFrame#map { background: #121d2b; border: 1px solid #25384b; border-radius: 9px; }
QDialog#MergeTool QPushButton, QDialog#MergeTool QComboBox {
    color: #d4e0ed; background: #172333; border: 1px solid #304359;
    border-radius: 7px; padding: 5px 14px; font-weight: bold;
}
QDialog#MergeTool QPushButton:hover, QDialog#MergeTool QComboBox:hover { background: #20354c; border-color: #52718d; }
QDialog#MergeTool QPushButton:focus, QDialog#MergeTool QComboBox:focus { border-color: #65ded2; }
QDialog#MergeTool QPushButton:disabled, QDialog#MergeTool QComboBox:disabled { color: #8296aa; background: #142031; border-color: #23354a; }
QFrame#modeBar { background: #111c29; border: 1px solid #283b50; border-radius: 9px; }
QDialog#MergeTool QPushButton#mode { background: transparent; border: 1px solid transparent; color: #a7bacf; padding: 2px 14px; font-size: 13px; }
QDialog#MergeTool QPushButton#mode:hover { background: #1b2c3f; color: #e7f2ff; }
QDialog#MergeTool QPushButton#mode:checked { color: #74e9ee; background: #123440; border-color: #225a69; }
QDialog#MergeTool QPushButton#mode:focus { border-color: #529caa; }
QDialog#MergeTool QPushButton#action { background: #55deef; color: #041d29; border: 1px solid #80eaf5; font-size: 13px; }
QDialog#MergeTool QPushButton#action:hover { background: #87ecfa; }
QDialog#MergeTool QPushButton#action:pressed { background: #39b8d2; }
QDialog#MergeTool QPushButton#action:disabled { background: #192b3c; color: #899eb3; border-color: #243c52; }
QDialog#MergeTool QPushButton#details { background: transparent; border: 1px solid transparent; color: #7ed9ee; padding: 4px 6px; }
QDialog#MergeTool QPushButton#details:hover, QDialog#MergeTool QPushButton#details:focus { background: #142535; border-color: #2f526c; }
QDialog#MergeTool QComboBox { font-weight: normal; padding: 4px 10px; }
QComboBox QAbstractItemView { color: #e6f0ff; background: #182536; selection-background-color: #195862; }
QDialog#MergeTool QPushButton#zone {
    background: #101a27; border: 1px dashed #405b75; border-radius: 12px; padding: 0;
}
QDialog#MergeTool QPushButton#zone[loaded="true"] { background: #10232f; border: 1px solid #285062; }
QDialog#MergeTool QPushButton#zone:hover, QDialog#MergeTool QPushButton#zone:focus,
QDialog#MergeTool QPushButton#zone[drag="true"] { background: #132d40; border: 1px solid #54d8ff; }
QDialog#MergeTool QLabel#zoneTitle { color: #e9f1fc; font-weight: bold; font-size: 14px; }
QDialog#MergeTool QPushButton#zone[loaded="true"] QLabel#zoneTitle { color: #76d7e8; font-size: 12px; }
QDialog#MergeTool QLabel#zoneValue { color: #f1f7fe; font-weight: bold; font-size: 14px; }
QDialog#MergeTool QLabel#zoneHint { color: #9fb6ce; font-size: 12px; }
QProgressBar { border: none; border-radius: 3px; background: #243447; }
QProgressBar::chunk { background: #49dae9; border-radius: 3px; }
'''


# Inline strokes keep the compact controls independent of external assets and icon fonts.
_SYMBOLS = {
    'merge': 'M3 5h3c5 0 5 7 10 7h5 M3 19h3c5 0 5-7 10-7 M17 8l4 4-4 4',
    'split': 'M3 12h4c5 0 5-7 10-7h4 M7 12c5 0 5 7 10 7h4 M18 2l3 3-3 3 M18 16l3 3-3 3',
    'file': 'M5 4a2 2 0 0 1 2-2h7l5 5v13a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2Z M14 2v6h5 M9 14h6 M12 11v6',
    'xml': 'M5 4a2 2 0 0 1 2-2h7l5 5v13a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2Z M14 2v6h5 M10 11.5l-2.5 3 2.5 3 M14 11.5l2.5 3-2.5 3',
    'down': 'M6 9l6 6 6-6',
    'up': 'M6 15l6-6 6 6',
}


def _symbol(key, size, color='#60d9ed'):
    edge = size * 2
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{edge}" height="{edge}" viewBox="0 0 24 24">'
           f'<path d="{_SYMBOLS[key]}" fill="none" stroke="{color}" stroke-width="1.7" '
           'stroke-linejoin="round" stroke-linecap="round"/></svg>')
    pixmap = QPixmap()
    pixmap.loadFromData(svg.encode(), 'SVG')
    pixmap.setDevicePixelRatio(2)
    return pixmap


_BINARY_FILTER = ('Firmware files (*.bin *.rom *.cap *.fd *.img *.ec *.spi *.bio *.bios *.wph *.dump *.dat *.hex);;'
                  'All files (*)')


def _label(text, name='', align=Qt.AlignmentFlag.AlignLeft):
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)
    return label


def _size(n):
    for unit, scale in (('GiB', 1 << 30), ('MiB', 1 << 20), ('KiB', 1 << 10)):
        if n >= scale:
            return f'{n / scale:,.3f}'.rstrip('0').rstrip('.') + ' ' + unit
    return f'{n:,} B'


class _ShortText(QLabel):
    """Keep long firmware names out of the layout's minimum width."""

    def __init__(self, name, *, centered=False):
        super().__init__()
        self._full = ''
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if centered:
            self.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def display(self, value):
        self._full = value
        self.setToolTip(value)
        self.setText(self.fontMetrics().elidedText(value, Qt.TextElideMode.ElideMiddle, self.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.display(self._full)


class _DropZone(QPushButton):
    changed = Signal()

    def __init__(self, name, hint, symbol='file'):
        super().__init__()
        self.path = None
        self._name = name
        self._hint = hint
        self.setObjectName('zone')
        self.setAcceptDrops(True)
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(122)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        rows = QVBoxLayout(self)
        rows.setContentsMargins(12, 10, 12, 10)
        rows.setSpacing(5)
        rows.addStretch()
        self.glyph = _label('', 'zoneGlyph', Qt.AlignmentFlag.AlignHCenter)
        self.glyph.setPixmap(_symbol(symbol, 26))
        self.title = _label(name, 'zoneTitle', Qt.AlignmentFlag.AlignHCenter)
        self.value = _ShortText('zoneValue', centered=True)
        self.hint = _label('', 'zoneHint', Qt.AlignmentFlag.AlignHCenter)
        for item in (self.glyph, self.title, self.value, self.hint):
            item.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            rows.addWidget(item)
        rows.addStretch()
        self.set_file(None, notify=False)

    def _highlight(self, dragging=False):
        self.setProperty('drag', dragging)
        self.setProperty('loaded', self.path is not None)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def set_file(self, path, *, notify=True):
        self.path = Path(path) if path else None
        self._highlight()
        self.glyph.setVisible(self.path is None)
        self.value.setVisible(self.path is not None)
        self.title.setText(self._name)
        self.title.style().unpolish(self.title)
        self.title.style().polish(self.title)
        if self.path is None:
            self.value.display('')
            self.hint.setText('Drop or browse')
        else:
            self.value.display(self.path.name)
            try:
                size = _size(firmware.file_size(self.path))
            except (OSError, ValueError):
                size = 'File unavailable or empty'
            self.hint.setText(size)
        self.setToolTip(str(self.path or self._hint))
        self.setAccessibleName(f'{self._name}: {self.path or self._hint}')
        if notify:
            self.changed.emit()

    @staticmethod
    def _dropped(event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            path = urls[0].toLocalFile()
            if os.path.isfile(path):
                return path
        return None

    def dragEnterEvent(self, event):
        if self._dropped(event):
            self._highlight(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._highlight()

    def dropEvent(self, event):
        path = self._dropped(event)
        self._highlight()
        if path:
            self.set_file(path)
            event.acceptProposedAction()
        else:
            event.ignore()


class _FileJob(QThread):
    progress = Signal(int)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation
        self.stop = Event()
        self.pair = None
        self.error = ''

    def run(self):
        try:
            self.pair = self.operation(progress=self.progress.emit, stopped=self.stop.is_set)
        except firmware.Cancelled:
            self.stop.set()
        except Exception as error:
            self.error = str(error) or type(error).__name__


class MergeDialog(QDialog):
    """The Merge sidebar entry opens this dialog. Splitter needs no original chips."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('MergeTool')
        self.setWindowTitle('Merge / Splitter — R1 BIOS Tool')
        self.setStyleSheet(_STYLE)
        self._job = None
        self._record = None
        self._manual_xml = False
        self._manual_image = False
        self._folder = None
        self._splitting = False
        self._build_ui()
        self._switch(False)
        self.setMinimumWidth(500)
        self.resize(580, self.sizeHint().height())

    def _button(self, text, callback):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.setMinimumHeight(33)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(callback)
        return button

    def _zone_pair(self, left, right):
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        row.addWidget(left, 1)
        row.addWidget(right, 1)
        for zone in (left, right):
            zone.clicked.connect(partial(self._browse, zone))
        self._pages.addWidget(page)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(15)
        top = QHBoxLayout()
        top.setSpacing(10)
        modes = QFrame()
        modes.setObjectName('modeBar')
        tabs = QHBoxLayout(modes)
        tabs.setContentsMargins(3, 3, 3, 3)
        tabs.setSpacing(3)
        self._tabs = QButtonGroup(self)
        self._merge_tab = self._button('Merge', lambda: self._switch(False))
        self._splitter_btn = self._button('Splitter', lambda: self._switch(True))
        for button, symbol in ((self._merge_tab, 'merge'), (self._splitter_btn, 'split')):
            button.setObjectName('mode')
            button.setCheckable(True)
            button.setMinimumWidth(105)
            icon = QIcon()
            icon.addPixmap(_symbol(symbol, 18, '#a6bdd1'), QIcon.Mode.Normal, QIcon.State.Off)
            icon.addPixmap(_symbol(symbol, 18), QIcon.Mode.Normal, QIcon.State.On)
            button.setIcon(icon)
            button.setIconSize(QSize(18, 18))
            self._tabs.addButton(button)
            tabs.addWidget(button)
        top.addWidget(modes)
        top.addStretch()
        self._total = _label('', 'size')
        top.addWidget(self._total)
        self._details = self._button('Details', self._toggle_details)
        self._details.setCheckable(True)
        self._details.setObjectName('details')
        self._details.setIconSize(QSize(16, 16))
        self._details.setToolTip('Show file order, byte offsets and exact sizes')
        top.addWidget(self._details)
        root.addLayout(top)

        self._pages = QStackedWidget()
        self._pages.setMinimumHeight(142)
        self._zone1 = _DropZone('Primary file', 'Select the primary binary')
        self._zone2 = _DropZone('Secondary file', 'Select the secondary binary')
        self._image_zone = _DropZone('Merged file', 'Select the original or rebuilt binary')
        self._xml_zone = _DropZone('XML record', 'Select the XML to load the original merged file', 'xml')
        self._zone_pair(self._zone1, self._zone2)
        self._zone_pair(self._image_zone, self._xml_zone)
        self._zone1.changed.connect(self._update_state)
        self._zone2.changed.connect(self._update_state)
        self._image_zone.changed.connect(self._choose_image)
        self._xml_zone.changed.connect(self._choose_xml)
        root.addWidget(self._pages, 1)

        panel = self._map_panel = QFrame()
        panel.setObjectName('map')
        panel.hide()
        grid = QGridLayout(panel)
        grid.setContentsMargins(13, 9, 13, 10)
        grid.setHorizontalSpacing(13)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        right = Qt.AlignmentFlag.AlignRight
        for col, name in enumerate(('PART', 'SOURCE FILE', 'START OFFSET', 'SIZE IN BYTES')):
            align = right if col > 1 else Qt.AlignmentFlag.AlignLeft
            grid.addWidget(_label(name, 'column', align), 0, col)
        self._rows = []
        for index in (1, 2):
            row = (_label('', 'mapName'), _ShortText('mapName'),
                   _label('', 'numeric', right), _label('', 'numeric', right))
            self._rows.append(row)
            for col, widget in enumerate(row):
                grid.addWidget(widget, index, col)
        root.addWidget(panel)
        self._progress = QProgressBar()
        self._progress.setFixedHeight(6)
        self._progress.setTextVisible(False)
        self._progress.hide()
        root.addWidget(self._progress)
        self._info_lbl = _label('')
        self._info_lbl.setWordWrap(True)
        self._info_lbl.hide()
        root.addWidget(self._info_lbl)
        footer = QHBoxLayout()
        footer.setSpacing(9)
        self._mode_title = _label('Order')
        footer.addWidget(self._mode_title)
        self._mode_combo = QComboBox()
        self._mode_combo.setMinimumHeight(33)
        self._mode_combo.setAccessibleName('Merge order')
        self._mode_combo.addItem('Primary first', 'append')
        self._mode_combo.addItem('Secondary first', 'prepend')
        self._mode_combo.setToolTip('Append: primary first. Prepend: secondary first.')
        self._mode_combo.currentIndexChanged.connect(self._update_state)
        footer.addWidget(self._mode_combo)
        self._saved_order = _label('', 'mapName')
        footer.addWidget(self._saved_order)
        footer.addStretch()
        self._open_btn = self._button('Open folder', self._open_folder)
        self._open_btn.hide()
        footer.addWidget(self._open_btn)
        self._cancel = self._button('Cancel', self.reject)
        footer.addWidget(self._cancel)
        self._merge_btn = self._button('Merge', self._start_merge)
        self._merge_btn.setToolTip('Save a merged binary and a matching XML record')
        self._split_btn = self._button('Split', self._start_split)
        self._split_btn.setToolTip('Save both parts in a new folder without overwriting the originals')
        for action in (self._merge_btn, self._split_btn):
            action.setObjectName('action')
            action.setMinimumWidth(100)
            footer.addWidget(action)
        root.addLayout(footer)

    def _switch(self, split):
        if self._job is not None:
            return
        self._splitting = split
        self._pages.setCurrentIndex(int(split))
        self._splitter_btn.setChecked(split)
        self._merge_tab.setChecked(not split)
        self._details.setChecked(False)
        self._mode_title.setVisible(not split)
        self._mode_combo.setVisible(not split)
        self._saved_order.setVisible(split)
        self._split_btn.setVisible(split)
        self._merge_btn.setVisible(not split)
        self._update_state()

    def _toggle_details(self):
        expanded = self._details.isChecked() and not self._details.isHidden()
        self._map_panel.setVisible(expanded)
        self._details.setIcon(QIcon(_symbol('up' if expanded else 'down', 16)))
        self._fit_height()

    def _fit_height(self):
        # Keep the window compact when the preview or a status message disappears.
        self.layout().activate()
        self.resize(self.width(), self.layout().sizeHint().height())

    def _browse(self, zone):
        is_xml = zone is self._xml_zone
        seed = zone.path
        if self._splitting and (not seed or not seed.parent.is_dir()):
            seed = self._image_zone.path if is_xml else self._xml_zone.path
        choice, _ = QFileDialog.getOpenFileName(
            self, 'Select merge XML' if is_xml else 'Select a binary file',
            str(seed.parent) if seed else '', 'R1 merge record (*.xml)' if is_xml else _BINARY_FILTER)
        if choice:
            zone.set_file(choice)

    def _choose_image(self):
        path = self._image_zone.path
        self._manual_image = path is not None
        if not self._manual_xml:
            sibling = path.with_suffix('.xml') if path and path.suffix.lower() != '.xml' else None
            self._xml_zone.set_file(sibling if sibling and sibling.is_file() else None, notify=False)
        self._update_state()

    def _choose_xml(self):
        xml = self._xml_zone.path
        self._manual_xml = xml is not None
        if not self._manual_image or not self._image_zone.path.is_file():
            # Never retain a previous automatic choice across records, even on parse failure.
            self._manual_image = False
            self._image_zone.set_file(None, notify=False)
            if xml:
                try:
                    record = firmware.read_record(xml)
                    candidate = firmware.find_recorded_image(xml, record)
                except (OSError, ValueError):
                    candidate = None  # _update_state reports the record error.
                if candidate is not None:
                    self._image_zone.set_file(candidate, notify=False)
        self._update_state()

    def _missing_inputs(self):
        image, xml = self._image_zone.path, self._xml_zone.path
        missing = []
        for label, path in (('Merged file', image), ('XML record', xml)):
            if not path or not path.is_file():
                missing.append(label)
        if len(missing) == 2:
            return 'Merged file and XML record not loaded. Select the merge XML first.'
        if missing == ['Merged file']:
            return 'Merged file not loaded. Select the moved or rebuilt binary manually.'
        if missing:
            return 'XML record not loaded. Select the XML saved with the original merge.'
        return ''

    def _split_preview(self):
        image, xml = self._image_zone.path, self._xml_zone.path
        self._image_zone.title.setText('Merged file')
        self._xml_zone.title.setText('XML record')
        missing = self._missing_inputs()
        # Keep Split clickable when inputs are missing so it can explain what is needed.
        self._split_btn.setEnabled(bool(missing))
        if not xml or not xml.is_file():
            return
        record = firmware.read_record(xml) if missing else firmware.check_split(image, xml)
        self._show_layout(record.mode, record.parts)
        if missing:
            self._message('Merged file not found. Select it manually.', '#ffbb87')
            return
        self._record = record
        self._split_btn.setEnabled(True)
        if not self._manual_image:
            self._image_zone.title.setText('Merged file  ·  Auto')
        if record.image_path is None:
            self._message('Legacy XML: check the order and sizes.', '#ffbb87')

    def _message(self, text='', color='#a8bed5'):
        self._info_lbl.setStyleSheet(f'QLabel {{ color: {color}; }}')
        self._info_lbl.setText(text)
        self._info_lbl.setVisible(bool(text))
        self._fit_height()

    def _show_layout(self, mode=None, parts=()):
        self._details.setVisible(bool(parts))
        self._total.setVisible(bool(parts))
        self._saved_order.setVisible(self._splitting and bool(parts))
        if not parts:
            self._map_panel.hide()
            return
        total = sum(part.size for part in parts)
        self._total.setText(_size(total))
        self._total.setToolTip(f'Total: {total:,} bytes')
        self._saved_order.setText('Primary first' if mode == 'append' else 'Secondary first')
        for index, (role, name, start, size) in enumerate(self._rows):
            part = parts[index]
            role.setObjectName(part.role)
            role.style().unpolish(role)
            role.style().polish(role)
            role.setText(part.role.title())
            name.display(part.name)
            start.setText(f'0x{part.offset:08X}')
            size.setText(f'{part.size:,}')

    @Slot()
    def _update_state(self):
        if self._job is not None:
            return
        self._open_btn.hide()
        self._record = None
        self._merge_btn.setEnabled(False)
        self._split_btn.setEnabled(False)
        mode = self._mode_combo.currentData()
        self._show_layout()
        self._info_lbl.clear()
        self._info_lbl.hide()
        try:
            if self._splitting:
                self._split_preview()
            else:
                inputs = {'primary': self._zone1.path, 'secondary': self._zone2.path}
                if not all(inputs.values()):
                    return
                parts = []
                offset = 0
                for role in firmware.ORDERS[mode]:
                    path = inputs[role]
                    size = firmware.file_size(path)
                    parts.append(firmware.Part(role, path.name, offset, size, ''))
                    offset += size
                self._show_layout(mode, parts)
                suggested = suggest_order(inputs['primary'], inputs['secondary'])
                if suggested and suggested != mode:
                    first = 'Primary' if suggested == 'append' else 'Secondary'
                    self._message(f'Intel flash map suggests {first} first. Check the order before merging.',
                                  '#ffbb87')
                self._merge_btn.setEnabled(True)
        except (OSError, ValueError) as error:
            self._message(str(error), '#ffbb87')
        finally:
            self._toggle_details()

    def _start_merge(self):
        if self._job or self._splitting:
            return
        self._update_state()
        if not self._merge_btn.isEnabled():
            return
        primary, secondary = self._zone1.path, self._zone2.path
        try:
            default = firmware.suggest_merge_path(primary)
        except (OSError, ValueError) as error:
            self._message(str(error), '#ffbb87')
            return
        choice, _ = QFileDialog.getSaveFileName(
            self, 'Save merged firmware and XML record', str(default),
            'Binary files (*.bin);;ROM files (*.rom);;All files (*)',
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not choice:
            self._message('Save cancelled.')
            return
        operation = partial(firmware.prepare_merge, primary, secondary, choice, self._mode_combo.currentData())
        self._start_job(operation, 'Merging…')

    def _start_split(self):
        if self._job or not self._splitting:
            return
        missing = self._missing_inputs()
        if missing:
            self._update_state()
            QMessageBox.warning(self, 'Missing split input', missing)
            return
        expected = self._record
        self._update_state()
        if self._record is None:
            return
        if self._record != expected:
            self._details.setChecked(True)
            self._toggle_details()
            self._message('Inputs changed. Check the sizes and try again.', '#ffbb87')
            return
        image, xml = self._image_zone.path, self._xml_zone.path
        directory = QFileDialog.getExistingDirectory(self, 'Choose where to create the split folder', str(image.parent))
        if not directory:
            self._message('Split cancelled.')
            return
        operation = partial(firmware.prepare_split, image, xml, directory, expected=expected)
        self._start_job(operation, 'Checking files…')

    def _start_job(self, operation, message):
        self._job = _FileJob(operation, self)
        for widget in (self._merge_tab, self._splitter_btn, self._pages, self._mode_combo,
                       self._merge_btn, self._split_btn):
            widget.setEnabled(False)
        self._cancel.setText('Stop')
        self._open_btn.hide()
        self._progress.setValue(0)
        self._progress.show()
        self._message(message)
        self._job.progress.connect(self._progress.setValue)
        self._job.finished.connect(self._finish_job)
        self._job.start()

    def _confirm_edits(self, pair):
        changed = ' and '.join(role.title() for role in pair.changed)
        box = QMessageBox(self)
        box.setWindowTitle('Check split boundaries')
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f'Changed data: {changed}' if pair.changed else 'Legacy XML record')
        details = '\n'.join(f'{part.role.title()}: {part.name}  ·  {part.size:,} bytes'
                            for part in pair.record.parts)
        boundary = pair.record.parts[1].offset
        box.setInformativeText(
            f'Original: {pair.record.image}\nSelected: {self._image_zone.path.name}\n\n'
            f'{details}\nSplit at byte {boundary:,} (0x{boundary:08X}).\n\n'
            'Confirm the XML matches this file and the split point has not moved. Edits are kept.')
        box.setDetailedText(f'Merged file: {self._image_zone.path}\nXML record: {self._xml_zone.path}')
        action = 'Split edited file' if pair.changed else 'Split using legacy XML'
        approve = box.addButton(action, QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is approve

    @Slot()
    def _finish_job(self):
        job = self._job
        pair = job.pair
        self._progress.hide()
        result = None
        message = 'Cancelled.'
        color = '#ffbb87'
        try:
            if job.error:
                message = job.error
            elif pair and not job.stop.is_set():
                review = pair.split and (pair.changed or pair.record.image_path is None)
                if not review or self._confirm_edits(pair):
                    if not job.stop.is_set():
                        result = pair.commit(allow_edits=bool(review))
        except (OSError, ValueError) as error:
            message = str(error)
        finally:
            if pair and result is None:
                pair.discard()
            self._job = None
            job.deleteLater()
            self._cancel.setText('Cancel')
            self._cancel.setEnabled(True)
            for widget in (self._merge_tab, self._splitter_btn, self._pages, self._mode_combo):
                widget.setEnabled(True)
            self._update_state()
        if result:
            first, second = result
            self._folder = first.parent
            self._open_btn.setToolTip(f'{first}\n{second}')
            self._open_btn.show()
            color = '#80e3cf'
            if pair.split:
                message = 'Both parts saved.'
            else:
                self._manual_xml = True  # Retain this record when choosing a renamed rebuild.
                self._manual_image = False
                self._image_zone.set_file(first, notify=False)
                self._xml_zone.set_file(second, notify=False)
                message = 'Merged file and XML saved.'
        self._message(message, color)

    def _open_folder(self):
        if self._folder and self._folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._folder)))

    def reject(self):
        if self._job:
            self._job.stop.set()
            self._cancel.setEnabled(False)
            self._message('Stopping…')
            return
        super().reject()

    def closeEvent(self, event):
        if self._job:
            self.reject()
            event.ignore()
            return
        super().closeEvent(event)
