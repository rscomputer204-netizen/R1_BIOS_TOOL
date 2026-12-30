"""Local ME/CSME library. Opening a file here never runs a tool or edits a backup."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

from PySide6.QtCore import Qt, QSize, QSignalBlocker
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QFrame, QHeaderView, QHBoxLayout, QLineEdit,
    QMenu, QMessageBox, QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from path_utils import get_app_root


_VERSION = re.compile(r'\d{1,5}(?:\.\d{1,5}){3}')
_SKU = {
    'CON': 'Consumer', 'COR': 'Corporate', 'SLM': 'Slim', 'CHR': 'Chrome',
    'LIT': 'Lite', 'SVR': 'Server', 'IGN': 'Ignition',
    '1.5MB': '1.5MB', '5MB': '5MB', 'AMT': 'AMT', 'QST': 'QST', 'TPM': 'TPM',
    'ASF': 'ASF', 'ALL': 'All', 'BC': 'BC', 'DO': 'DO',
}
_TYPE = {'REGION': 'RGN', 'EXTRACTED': 'EXTR', 'UPDATE': 'UPD'}
_POWER = ('LP', 'H', 'N', 'V')
_MAX_SIZE = 128 << 20


def default_library():
    root = Path(get_app_root())
    relative = Path('Firmware_Repository') / 'ME_Region'
    for folder in (root, Path(getattr(sys, '_MEIPASS', root / '_internal'))):
        if (folder / relative).is_dir():
            return folder / relative
    return root / relative


def _stamp(info):
    return info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino


def _redirect(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def _version_parts(value):
    if _VERSION.fullmatch(value):
        return tuple(int(part) for part in value.split('.'))
    return ()


def _metadata(path):
    # Treat metadata as labels, never as another path to open.
    meta = path.parent / 'metadata.json'
    try:
        info = meta.lstat()
        if _redirect(info) or not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
            return {}
        data = json.loads(meta.read_text(encoding='utf-8-sig'))
        if isinstance(data, dict) and data.get('original_filename') == path.name:
            return data
    except (OSError, ValueError, RecursionError):
        pass
    return {}


@dataclass(frozen=True)
class MEFile:
    root: Path
    path: Path
    stamp: tuple
    version: str
    sku: str
    power: str
    kind: str

    @property
    def size(self):
        return self.stamp[0]

    def checked_path(self):
        try:
            info = self.path.lstat()
            if (self.path.suffix.lower() == '.bin' and self.path.is_relative_to(self.root)
                    and not _redirect(info) and stat.S_ISREG(info.st_mode)
                    and self.path.resolve(strict=True) == self.path and _stamp(info) == self.stamp):
                return self.path
        except (OSError, RuntimeError):
            pass
        raise ValueError('The selected ME file changed or disappeared. Rescan the library.')

    def matches(self, query):
        # Compare numeric components; 15.0 must never match 15.40 or 15.01.
        version = _version_parts(self.version)
        words = re.findall(r'[a-z0-9.]+', self.path.stem.lower())
        words.extend(value.lower() for value in (self.sku, self.power, self.kind))
        words.extend(name.lower() for name, code in _TYPE.items() if code == self.kind)
        words.extend(name.lower() for name, label in _SKU.items() if label == self.sku)
        if version:
            words.append('csme' if version[0] >= 11 else 'me')
        for token in query.lower().split():
            if re.fullmatch(r'v?\d+(?:\.\d+){0,3}\.?', token):
                parts = token.removeprefix('v').rstrip('.').split('.')
                if any(len(part) > 5 for part in parts):
                    return False
                if version[:len(parts)] != tuple(int(part) for part in parts):
                    return False
            elif token in ('h', 'n', 'v', 'lp', 'me', 'csme', 'con', 'cor', 'rgn', 'upd', 'extr'):
                if token not in words:
                    return False
            elif token not in self.path.stem.lower() and not any(token in word for word in words):
                return False
        return True


def describe_file(folder, path, info):
    meta = _metadata(path)
    tokens = re.split(r'[_\s-]+', path.stem.upper())
    match = re.search(r'(?<![\d.])\d{1,5}(?:\.\d{1,5}){3}(?![\d.])', path.stem)
    version = str(meta.get('version', '')).strip()
    if not _version_parts(version):
        version = match.group() if match else ''
    sku = str(meta.get('sku', '')).upper()
    sku = next((v for v in _SKU.values() if v.upper() == sku), '')
    if not sku:
        sku = next((_SKU[key] for key in tokens if key in _SKU), '')
    power = str(meta.get('power', '')).upper()
    if power not in _POWER:
        power = next((token for token in tokens if token in _POWER), '')
    kind = _TYPE.get(str(meta.get('origin', '')).upper())
    if not kind:
        kind = next((key for key in tokens if key in _TYPE.values()), '')
    return MEFile(folder, path, _stamp(info), version, sku, power, kind)


def scan_library(folder):
    folder = Path(folder)
    if not folder.is_dir():
        return []
    root = folder.resolve(strict=True)
    pending = [root]
    found = []
    while pending:
        current = pending.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if _redirect(info):
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            pending.append(Path(entry.path))
                        elif (stat.S_ISREG(info.st_mode) and entry.name.lower().endswith('.bin')
                              and 0 < info.st_size <= _MAX_SIZE):
                            # Windows DirEntry.stat can omit device and file IDs. Match the
                            # same full stat call used to revalidate a selection later.
                            path = Path(entry.path)
                            full = path.lstat()
                            if not _redirect(full) and stat.S_ISREG(full.st_mode) and 0 < full.st_size <= _MAX_SIZE:
                                found.append(describe_file(root, path, full))
                    except OSError:
                        continue
        except OSError:
            if current == root:
                raise
    found.sort(key=lambda row: (row.sku, row.power, row.kind, str(row.path).casefold()))
    found.sort(key=lambda row: _version_parts(row.version), reverse=True)
    return found


def copy_binary(item, destination):
    source = item.checked_path()
    destination = Path(destination).absolute()
    if destination.suffix.lower() != '.bin':
        raise ValueError('Choose a .bin file name for the copy.')
    if destination.resolve().is_relative_to(item.root):
        raise ValueError('Choose a destination outside the ME library.')
    digest = hashlib.sha256()
    with source.open('rb') as incoming:
        if _stamp(os.fstat(incoming.fileno())) != item.stamp:
            raise ValueError('The selected file changed. Rescan the library.')
        with destination.open('xb') as outgoing:
            try:
                remaining = item.size
                while remaining:
                    block = incoming.read(min(remaining, 1 << 20))
                    if not block:
                        raise ValueError('Incomplete source. Rescan the library.')
                    remaining -= len(block)
                    digest.update(block)
                    outgoing.write(block)
                outgoing.flush()
                if incoming.read(1) or _stamp(os.fstat(incoming.fileno())) != item.stamp:
                    raise ValueError('The selected file changed while copying.')
                item.checked_path()
                if hashlib.sha256(destination.read_bytes()).digest() != digest.digest():
                    raise ValueError('Copy could not be verified.')
            except Exception:
                outgoing.close()
                destination.unlink(missing_ok=True)
                raise
    return destination


def read_identity(item):
    """Require a completed analysis before a file can enter manual review."""
    from R1_CSME_Analyzer.r1_csme_parser import R1CSMEAnalyzer
    path = item.checked_path()
    analyzer = R1CSMEAnalyzer(str(path))
    try:
        info = analyzer.parse()
    except Exception as exc:
        raise ValueError('Full ME analysis failed. This file cannot be used in ME Clean.') from exc
    item.checked_path()
    # parse() can return a partial identity together with an error.
    if not isinstance(info, dict) or 'error' in info or not info.get('is_valid_me'):
        raise ValueError('Full ME analysis did not complete with a valid ME identity.')
    if analyzer.file_size != item.size:
        raise ValueError('ME file size changed. Rescan the library.')
    return info


def _identity_tokens(value):
    tokens = re.findall(r'[A-Z0-9.]+', str(value).upper())
    sku = next((_SKU.get(t, t.title()) for t in tokens
                if t in _SKU or t in ('CONSUMER', 'CORPORATE', 'SLIM', 'LITE', 'SERVER', 'CHROME')), '')
    power = next((t for t in tokens if t in _POWER), '')
    return sku, power


def check_handoff(item, target):
    """Reject incompatible selections before pre-filling the existing manual dialog."""
    if item.kind not in ('EXTR', 'RGN'):
        raise ValueError('Use a region or extracted ME file for Manual ME Clean, not an update package.')
    info = read_identity(item)
    actual = _version_parts(str(info.get('version', '')))
    current = _version_parts(str(target.get('version', '')))
    if not actual or not current:
        raise ValueError('Analyze an Intel BIOS with a known ME version first.')
    if item.version and _version_parts(item.version) != actual:
        raise ValueError('The library version differs from the binary manifest.')
    if actual[:2] != current[:2]:
        raise ValueError('ME version branch differs from the loaded BIOS.')
    actual_sku, actual_power = _identity_tokens(info.get('sku', ''))
    target_sku, target_power = _identity_tokens(target.get('sku', ''))
    if item.sku and actual_sku and actual_sku != item.sku:
        raise ValueError('The library SKU differs from the binary manifest.')
    if item.power and actual_power and actual_power != item.power:
        raise ValueError('The library platform differs from the binary manifest.')
    if not target_sku or not actual_sku or target_sku != actual_sku:
        raise ValueError('ME SKU missing or different from the loaded BIOS.')
    if actual[0] >= 11 and (not target_power or not actual_power or target_power != actual_power):
        raise ValueError('ME platform missing or different from the loaded BIOS.')
    return info['version']


class CSMEPicker(QWidget):
    """Library page owned by the existing FIT window. No automatic clean or launch."""

    def __init__(self, parent, back, handoff, *, library=None):
        super().__init__(parent)
        from fit_tool_finder import _button, _icon, _label
        self.setObjectName('fitPicker')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._custom_dir = Path(library) if library else None
        self._handoff = handoff
        self.rows = []
        self.visible_rows = []
        self.filters = {}
        self.selected = None
        self._hint = ''
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 18)
        outer.setSpacing(14)
        header = QHBoxLayout()
        header.setSpacing(10)
        mark = _label('mark')
        mark.setPixmap(_icon('chip', 26, '#6fe4da').pixmap(26, 26))
        header.addWidget(mark)
        header.addWidget(_label('heading', 'CSME Picker'))
        self.count = _label('count')
        header.addWidget(self.count, 0, Qt.AlignVCenter)
        self.btn_back = _button('FITC Picker', 'chip', back, name='switchPicker')
        header.addWidget(self.btn_back)
        header.addStretch()
        self.btn_library = _button('Library', 'folder')
        self.library_menu = QMenu(self.btn_library)
        self.library_menu.setObjectName('fitMenu')
        self.library_menu.addAction('Choose ME folder…', self.choose_folder)
        self.default_action = self.library_menu.addAction('Use R1 library', self.use_default)
        self.btn_library.setMenu(self.library_menu)
        header.addWidget(self.btn_library)
        self.btn_refresh = _button('', 'refresh', self.refresh, name='rescan', tip='Rescan ME library (F5)')
        self.btn_refresh.setFixedWidth(38)
        header.addWidget(self.btn_refresh)
        outer.addLayout(header)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.search_input = QLineEdit()
        self.search_input.setObjectName('search')
        self.search_input.setAccessibleName('Search ME version, SKU, platform or file name')
        self.search_input.setPlaceholderText('Search version, SKU or file name')
        self.search_input.setToolTip('Examples: 15.0, 15.0.55.2751, corporate LP, EXTR')
        self.search_input.setMinimumHeight(40)
        self.search_input.addAction(_icon('search'), QLineEdit.ActionPosition.LeadingPosition)
        self.clear_action = self.search_input.addAction(_icon('clear', 16), QLineEdit.ActionPosition.TrailingPosition)
        self.clear_action.setToolTip('Clear search')
        self.clear_action.triggered.connect(self.search_input.clear)
        self.search_input.textChanged.connect(self.apply_search)
        controls.addWidget(self.search_input, 1)
        self.btn_filter = _button('Filters', 'filter', tip='Filter by SKU, platform and file type')
        self.btn_filter.setMinimumHeight(40)
        self.btn_filter.setMinimumWidth(133)
        self.menu = QMenu(self.btn_filter)
        self.menu.setObjectName('fitMenu')
        self.btn_filter.setMenu(self.menu)
        controls.addWidget(self.btn_filter)
        outer.addLayout(controls)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName('packages')
        self.table.setAccessibleName('ME and CSME firmware files')
        self.table.setHorizontalHeaderLabels(['Version', 'SKU', 'Platform', 'Type', 'Size'])
        columns = self.table.horizontalHeader()
        columns.setSectionResizeMode(QHeaderView.Stretch)
        columns.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        columns.setHighlightSections(False)
        columns.setFixedHeight(35)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setTabKeyNavigation(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(37)
        self.table.setShowGrid(False)
        self.table.itemSelectionChanged.connect(self.selection_changed)
        outer.addWidget(self.table, 1)

        self.empty = QFrame()
        self.empty.setObjectName('empty')
        empty_rows = QVBoxLayout(self.empty)
        empty_rows.addStretch()
        self.empty_title = _label('emptyTitle')
        self.empty_note = _label('subtle')
        for label in (self.empty_title, self.empty_note):
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            empty_rows.addWidget(label)
        empty_rows.addStretch()
        outer.addWidget(self.empty, 1)

        self.footer = QFrame()
        self.footer.setObjectName('selection')
        footer = QVBoxLayout(self.footer)
        footer.setContentsMargins(15, 12, 15, 13)
        footer.setSpacing(9)
        self.filename = _label('packageName')
        self.filename.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.filename.setTextInteractionFlags(Qt.TextSelectableByMouse)
        footer.addWidget(self.filename)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.status = _label('subtle')
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status.setWordWrap(True)
        actions.addWidget(self.status, 1)
        self.btn_copy = _button('Save Copy', 'save', self.save_copy, tip='Save an unchanged copy outside the library')
        self.btn_folder = _button('Open Folder', 'folder', self.open_folder, tip='Open the selected file’s folder')
        self.btn_use = _button('Use in ME Clean', 'next', self.use_selected, name='run',
                               tip='Review this ME file in Manual ME Clean. No automatic processing.')
        for button in (self.btn_copy, self.btn_folder, self.btn_use):
            actions.addWidget(button)
        footer.addLayout(actions)
        outer.addWidget(self.footer)
        self.refresh()

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, 'Choose a local ME library', str(self.library))
        if folder:
            self._custom_dir = Path(folder)
            self.reset_library()

    def use_default(self):
        self._custom_dir = None
        self.reset_library()

    def reset_library(self):
        self.filters.clear()
        with QSignalBlocker(self.search_input):
            self.search_input.clear()
        self.refresh()

    def refresh(self):
        self.library = self._custom_dir or default_library()
        self.default_action.setVisible(self._custom_dir is not None)
        self.btn_library.setText('Custom library' if self._custom_dir else 'Library')
        self.btn_library.setToolTip(str(self.library))
        self._hint = ''
        try:
            self.rows = scan_library(self.library)
        except (OSError, RuntimeError) as exc:
            self.rows = []
            self._hint = str(exc)
        self._build_filters()
        self.apply_search()

    def _build_filters(self):
        self.menu.clear()
        self.menu.addAction('Reset filters', self.reset_filters)
        self.menu.addSeparator()
        self.filter_options = {}
        for field, title in (('sku', 'SKU'), ('power', 'Platform'), ('kind', 'Type')):
            values = sorted({getattr(item, field) for item in self.rows if getattr(item, field)})
            if self.filters.get(field) not in values:
                self.filters.pop(field, None)
            menu = self.menu.addMenu(title)
            menu.setObjectName('fitMenu')
            for value in ['', *values]:
                action = menu.addAction(value or 'All')
                action.setCheckable(True)
                action.triggered.connect(lambda checked=False, k=field, v=value: self.set_filter(k, v))
                self.filter_options[field, value] = action

    def reset_filters(self):
        self.filters.clear()
        self.apply_search()

    def set_filter(self, key, value):
        if value:
            self.filters[key] = value
        else:
            self.filters.pop(key, None)
        self.apply_search()

    def apply_search(self, *_):
        query = self.search_input.text().strip()
        self.clear_action.setVisible(bool(self.search_input.text()))
        self.btn_filter.setText(f'Filters ({len(self.filters)})' if self.filters else 'Filters')
        self.btn_filter.setToolTip('  /  '.join(self.filters.values()) or 'SKU, platform and file type')
        for (field, value), action in self.filter_options.items():
            action.setChecked(self.filters.get(field, '') == value)
        self.visible_rows = [item for item in self.rows if item.matches(query) and
                             all(getattr(item, k) == v for k, v in self.filters.items())]
        count, total = len(self.visible_rows), len(self.rows)
        label = '1 file' if total == 1 else f'{total} files'
        self.count.setText(f'{count} of {total}' if query or self.filters else label)
        self.table.setVisible(bool(count))
        self.empty.setVisible(not count)
        self.footer.setVisible(bool(count))
        if not count:
            self.empty_title.setText('No matching files' if total else 'No ME files found')
            self.empty_note.setText(self._hint or ('Clear the search or reset filters.' if total else
                                                   'Choose an ME folder in Library, then rescan.'))
        with QSignalBlocker(self.table):
            self.table.clearSelection()
            self.table.setRowCount(count)
            selected_row = 0
            for row, item in enumerate(self.visible_rows):
                if item == self.selected:
                    selected_row = row
                size = f'{item.size / 1048576:.2f} MiB' if item.size >= 1048576 else f'{item.size / 1024:.1f} KiB'
                for col, value in enumerate((item.version, item.sku, item.power, item.kind, size)):
                    cell = QTableWidgetItem(value or '—')
                    cell.setToolTip(str(item.path))
                    if col == 0:
                        font = cell.font()
                        font.setBold(True)
                        cell.setFont(font)
                    self.table.setItem(row, col, cell)
            if count:
                self.table.setCurrentCell(selected_row, 0)
                self.table.selectRow(selected_row)
                self.table.scrollToItem(self.table.item(selected_row, 0))
        self.selection_changed()

    def selection_changed(self):
        items = self.table.selectedItems()
        row = items[0].row() if items else -1
        self.selected = self.visible_rows[row] if 0 <= row < len(self.visible_rows) else None
        item = self.selected
        self.btn_copy.setEnabled(item is not None)
        self.btn_folder.setEnabled(item is not None)
        usable = item is not None and item.kind in ('RGN', 'EXTR') and self._handoff is not None
        self.btn_use.setEnabled(usable)
        self.filename.setText(item.path.name if item else '')
        self.filename.setToolTip(str(item.path) if item else '')
        if not item:
            self.status.clear()
        elif item.kind == 'UPD':
            self.status.setText('Update package · Copy only')
        elif not item.kind:
            self.status.setText('Unknown type · Copy only')
        elif self._handoff is None:
            self.status.setText('Open from R1 to use ME Clean')
        else:
            self.status.setText(f'{item.size:,} bytes')
        self.status.setToolTip(self.status.text())

    def save_copy(self):
        item = self.selected
        if not item:
            return
        target, _ = QFileDialog.getSaveFileName(
            self, 'Save ME copy', item.path.name, 'ME firmware (*.bin)',
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not target:
            return
        try:
            destination = copy_binary(item, target)
        except FileExistsError:
            QMessageBox.warning(self, 'Save Copy', 'That file already exists. Choose a new name.')
        except (ValueError, OSError, RuntimeError) as exc:
            QMessageBox.warning(self, 'Save Copy', str(exc))
        else:
            self.status.setText('Copy saved and verified')
            self.status.setToolTip(str(destination))

    def open_folder(self):
        if self.selected is not None:
            try:
                os.startfile(str(self.selected.checked_path().parent))
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, 'Open Folder', str(exc))

    def use_selected(self):
        if not self.selected or not self.btn_use.isEnabled() or self._handoff is None:
            return
        try:
            self.selected.checked_path()
            self._handoff(self.selected)
        except (ValueError, OSError, ImportError, RuntimeError) as exc:
            QMessageBox.warning(self, 'Manual ME Clean', str(exc))
