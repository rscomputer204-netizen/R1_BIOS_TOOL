"""Download-only HP, Dell, Lenovo, ASUS and Acer firmware picker for R1's Python DMI panel."""
from queue import Empty, SimpleQueue
from threading import Event, Thread

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QProgressBar, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

import hp_bios_cache as firmware_cache
import hp_bios_download as hp
import model_bios_download as model_catalog


_STYLE = '''
QDialog#hpBiosPicker { background: #151d27; }
QDialog#hpBiosPicker QLabel { color: #e7eff6; background: transparent; border: none; }
QLabel#eyebrow { color: #6dd4ca; font-size: 11px; font-weight: bold; }
QLabel#heading { color: #f2f7fa; font-size: 23px; font-weight: bold; }
QLabel#subtle, QLabel#count { color: #b2c3d3; }
QLabel#board { color: #b9eee5; background: #213c40; padding: 5px 10px; border-radius: 5px; }
QLabel#section { font-size: 15px; font-weight: bold; }
QLineEdit#filter { background: #1d2936; color: #e7eff6; border: 1px solid #445a6b; border-radius: 5px; padding: 5px 9px; }
QLineEdit#filter:focus { border-color: #63cfc1; }
QTableWidget#versions { background: #1a2430; alternate-background-color: #1e2935; color: #deebf4; border: 1px solid #364656; border-radius: 4px; padding: 0; selection-background-color: #254e58; selection-color: #ffffff; }
QTableWidget#versions::item { padding: 2px 8px; border: none; }
QTableWidget#versions::item:selected { background: #254e58; color: white; }
QHeaderView::section { background: #283747; color: #c5d5e2; padding: 6px; border: none; font-weight: bold; }
QFrame#summary { background: #202f3b; border: 1px solid #374a59; border-radius: 6px; }
QLabel#packageName { font-weight: bold; }
QLabel#note { color: #bfd1de; }
QLabel#status { color: #c3d2df; }
QLabel#status[tone="error"] { color: #ffbda8; }
QLabel#status[tone="success"] { color: #87e2c6; }
QProgressBar { background: #293a48; border: none; border-radius: 3px; }
QProgressBar::chunk { background: #54cdb9; border-radius: 3px; }
QPushButton { background: #233241; color: #deebf4; padding: 7px 13px; border: 1px solid #42576a; border-radius: 5px; }
QPushButton:hover { background: #2d4051; }
QPushButton:focus { border-color: #91e7db; }
QPushButton#download { color: #092e2f; background: #74dfcc; border-color: #74dfcc; font-weight: bold; }
QPushButton#download:hover { background: #92ebdc; }
QPushButton:disabled, QPushButton#download:disabled { background: #273440; color: #95a4b0; border-color: #394957; }
'''


def _label(text, name, wrap=False):
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    return widget


def _discard_results(queue):
    # A verified download may still be waiting for the next UI timer tick.
    while True:
        try:
            kind, result = queue.get_nowait()
        except Empty:
            return
        if kind == 'prepared':
            result.staging.cleanup()


class HPBiosDialog(QDialog):
    def __init__(self, parent, identity, still_current, *, brand="HP"):
        super().__init__(parent)
        self.brand = brand
        self.provider = hp.provider_for(brand)
        self.model_lookup = brand in model_catalog.BRANDS
        column = {'HP': 'SoftPaq', 'Dell': 'Release ID', 'Lenovo': 'Package ID'}.get(brand, 'Package')
        self.setWindowTitle(f'Download {brand} BIOS')
        self.setObjectName('hpBiosPicker')
        self.setStyleSheet(_STYLE)
        self.setSizeGripEnabled(True)
        self.identity = identity
        self.still_current = still_current
        self.stop = Event()
        self.queue = SimpleQueue()
        self.packages = []
        self.phase = 'loading'

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)
        brand_row = QHBoxLayout()
        brand_row.addWidget(_label('R1  /  FIRMWARE LIBRARY', 'eyebrow'))
        brand_row.addStretch()
        self.board = _label('', 'board')
        self.board.hide()
        brand_row.addWidget(self.board)
        layout.addLayout(brand_row)
        self.heading = _label(self.windowTitle(), 'heading')
        layout.addWidget(self.heading)
        self.models = _label(f'Matching the target device to the official {brand} catalog.', 'subtle', True)
        layout.addWidget(self.models)
        layout.addSpacing(4)

        tools = QHBoxLayout()
        tools.addWidget(_label('Available versions', 'section'))
        self.count = _label('', 'count')
        tools.addWidget(self.count)
        tools.addStretch()
        self.filter = QLineEdit()
        self.filter.setObjectName('filter')
        self.filter.setAccessibleName('Filter BIOS packages')
        self.filter.setPlaceholderText(f'Filter by version or {column}…')
        self.filter.setClearButtonEnabled(True)
        self.filter.setMaximumWidth(248)
        self.filter.setEnabled(False)
        tools.addWidget(self.filter, 1)
        layout.addLayout(tools)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName('versions')
        self.table.setAccessibleName(f'Available {brand} BIOS versions')
        self.table.setHorizontalHeaderLabels(['Status', 'Version', 'Released', column, 'Size'])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setTabKeyNavigation(False)
        layout.addWidget(self.table, 1)

        self.summary = QFrame()
        self.summary.setObjectName('summary')
        summary_layout = QVBoxLayout(self.summary)
        summary_layout.setContentsMargins(12, 7, 12, 7)
        summary_layout.setSpacing(3)
        self.package_name = _label('', 'packageName', True)
        self.note = _label('', 'note', True)
        summary_layout.addWidget(self.package_name)
        summary_layout.addWidget(self.note)
        self.summary.hide()
        layout.addWidget(self.summary)
        self.status = _label('', 'status', True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(5)
        self.bar.setTextVisible(False)
        layout.addWidget(self.bar)
        footer = QHBoxLayout()
        footer.addWidget(_label('Download only · No flashing', 'subtle', True), 1)
        self.export = QPushButton('Save copy…')
        self.export.setAutoDefault(False)
        self.export.setToolTip('Save the last downloaded package to a new folder without another download.')
        self.export.hide()
        self.export.clicked.connect(self.export_saved)
        footer.addWidget(self.export)
        self.saved_row = -1
        self.retry = QPushButton('Retry lookup')
        self.retry.hide()
        self.retry.clicked.connect(self.lookup)
        self.close_button = QPushButton('Close')
        self.close_button.clicked.connect(self.reject)
        self.save = QPushButton('Download Now')
        self.save.setObjectName('download')
        self.save.setEnabled(False)
        self.save.setToolTip('Save this model-specific package in R1. The installer is never run.'
                             if self.model_lookup else 'Save this version in R1 for BIOS RG Clean EXE on this device.')
        self.save.clicked.connect(self.download_selected)
        for button in (self.retry, self.close_button, self.save):
            button.setAutoDefault(False)
            footer.addWidget(button)
        layout.addLayout(footer)
        self.filter.textChanged.connect(self.apply_filter)
        self.table.currentCellChanged.connect(self.selection_changed)
        self.find_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
        self.find_shortcut.activated.connect(self.focus_filter)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(100)
        self.finished.connect(lambda _: self.cancel())
        screen = self.screen().availableGeometry()
        self.resize(min(740, screen.width() - 32), min(565, screen.height() - 72))
        self.lookup()

    def focus_filter(self):
        if self.filter.isEnabled():
            self.filter.setFocus()
            self.filter.selectAll()

    def message(self, text='', tone='normal'):
        self.status.setText(text)
        self.status.setVisible(bool(text))
        self.status.setProperty('tone', tone)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def lookup(self):
        if self.stop.is_set() or not self.still_current():
            return
        self.phase = 'loading'
        self.retry.hide()
        self.message('Looking up the device and its BIOS versions…')
        self.bar.setRange(0, 0)
        self.bar.show()
        identity, stopped = self.identity, self.stop.is_set
        search = self.provider.search
        self.run_job('catalog', lambda: search(identity, stopped))

    def cancel(self):
        self.stop.set()
        self.timer.stop()
        _discard_results(self.queue)

    def run_job(self, kind, operation):
        queue, stopped = self.queue, self.stop.is_set

        def run():
            try:
                queue.put((kind, operation()))
            except Exception as error:
                queue.put(('error', str(error)))
            if stopped():
                _discard_results(queue)

        Thread(target=run, daemon=True, name=f'r1-{self.brand.lower()}-{kind}').start()

    def load_catalog(self, result):
        board, models, self.packages = result
        self.catalog_board = board
        self.catalog_models = tuple(models)
        ids = board.split(' / ')
        kind = 'Machine Type' if self.brand == 'Lenovo' else 'System ID'
        if self.model_lookup:
            self.board.setText(f'Model  {board.split("_")[-1]}')
        else:
            self.board.setText(f'{kind}  {board}' if len(ids) <= 3 else f'{len(ids)} matching {kind}s')
        self.board.setToolTip(board)
        self.board.show()
        self.models.setText('  /  '.join(models))
        if self.brand == 'HP' and len(ids) > 1:
            hint = 'Common SoftPaqs only  ·  Exact board not confirmed'
            if self.packages and self.packages[0].older:
                hint += '  ·  Older releases only'
            self.models.setText(f'{models[0]}  ·  {hint}')
        if self.brand == 'Lenovo':
            self.models.setText(self.models.text() + '  ·  Current catalog release only')
        if self.model_lookup:
            hint = ('ASUS SHA-256 required  ·  Windows or EZ Flash' if self.brand == 'ASUS' else
                    'ZIP only  ·  Acer does not publish a checksum here')
            if self.packages and self.packages[0].older:
                hint += '  ·  Latest unavailable; select an older release manually.'
            self.models.setText(f'{models[0]}  ·  {hint}')
        self.table.setRowCount(len(self.packages))
        for row, package in enumerate(self.packages):
            fields = ('Older' if package.older else 'Current', package.version, package.date,
                      package.number, f'{package.size / 1048576:.1f} MiB')
            for col, text in enumerate(fields):
                cell = QTableWidgetItem(text)
                if col == 0 and not package.older:
                    cell.setForeground(QBrush(QColor('#8be4cc')))
                    font = cell.font()
                    font.setBold(True)
                    cell.setFont(font)
                self.table.setItem(row, col, cell)
        self.phase = 'ready'
        self.filter.setEnabled(True)
        self.bar.hide()
        self.message()
        self.apply_filter(self.filter.text())
        self.table.setFocus()

    def apply_filter(self, text):
        key = text.strip().casefold()
        visible = []
        for row, package in enumerate(self.packages):
            terms = (package.number, package.version, package.date, package.title,
                     'older' if package.older else 'current')
            show = any(key in term.casefold() for term in terms)
            self.table.setRowHidden(row, not show)
            if show:
                visible.append(row)
        total = len(self.packages)
        self.count.setText(f'{len(visible)} of {total}' if key else str(total))
        if not visible:
            self.table.setCurrentCell(-1, -1)
            self.summary.hide()
            self.save.setEnabled(False)
            self.message('No matching versions. Clear the filter or try a different version number.')
            return
        self.message()
        if self.table.currentRow() not in visible:
            self.table.setCurrentCell(visible[0], 0)
        self.selection_changed()

    def selection_changed(self, *_):
        row = self.table.currentRow()
        valid = 0 <= row < len(self.packages) and not self.table.isRowHidden(row)
        self.save.setEnabled(valid and self.phase == 'ready')
        self.export.setVisible(self.model_lookup and valid and row == self.saved_row)
        self.export.setEnabled(self.phase == 'ready')
        self.summary.setVisible(valid)
        if valid:
            p = self.packages[row]
            self.package_name.setText(p.title)
            kind = 'Older release' if p.older else 'Current release'
            filename = getattr(p, 'filename', p.number + '.exe')
            self.note.setText(f'{kind}  ·  Version {p.version}  ·  {filename}')

    def export_saved(self):
        if (not self.model_lookup or self.phase != 'ready' or not self.still_current()
                or not 0 <= self.saved_row < len(self.packages) or self.table.currentRow() != self.saved_row):
            return
        folder = QFileDialog.getExistingDirectory(self, 'Save a copy in this folder')
        if not folder or not self.still_current():
            return
        expected = self.packages[self.saved_row]
        identity, brand, cancelled = self.identity, self.brand, self.stop.is_set

        def copy():
            current = firmware_cache.saved_selection(identity, brand=brand)
            if (not current or current[1].number != expected.number or current[1].url != expected.url
                    or (expected.digest and current[1].digest != expected.digest)):
                raise ValueError('The saved selection changed. Download this version again.')
            return firmware_cache.verified_copy(current, folder, cancelled, brand=brand)

        self.phase = 'copying'
        self.table.setEnabled(False)
        self.filter.setEnabled(False)
        self.save.setEnabled(False)
        self.export.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.message('Checking the saved package before copying…')
        self.run_job('copied', copy)

    def poll(self):
        if self.stop.is_set():
            return
        if not self.still_current():
            self.reject()
            return
        while True:
            try:
                kind, value = self.queue.get_nowait()
            except Empty:
                return
            if kind == 'catalog':
                self.load_catalog(value)
            elif kind == 'percent':
                self.bar.setValue(value)
                if value == 100:
                    if self.brand == 'Acer':
                        self.message('Checking the ZIP and catalog size. No vendor checksum is provided.')
                    elif self.brand == 'ASUS':
                        self.message('Checking ASUS SHA-256 and package type…')
                    else:
                        self.message(f'Verifying file size, SHA-256 and the {self.brand} publisher signature…')
                else:
                    self.message(f'Downloading from {self.brand}… {value}%')
            else:
                self.bar.hide()
                self.close_button.setText('Close')
                if self.packages:
                    self.phase = 'ready'
                    self.filter.setEnabled(True)
                    self.table.setEnabled(True)
                    self.selection_changed()
                    if kind == 'prepared':
                        try:
                            value.publish()
                        except OSError as error:
                            self.message(f'Not saved: {error}', 'error')
                        else:
                            version = value.package.version or value.package.number
                            if self.model_lookup:
                                self.saved_row = self.table.currentRow()
                                self.selection_changed()
                                self.message(f'Saved to R1  ·  {value.package.assurance}. '
                                             'Use Save copy or reopen BIOS RG Fix.', 'success')
                            else:
                                self.message(f'{self.brand} BIOS {version} verified and saved. '
                                             'It will load automatically in BIOS RG Clean EXE.', 'success')
                    elif kind == 'copied':
                        self.message(f'Copy saved: {value}', 'success')
                    else:
                        self.message(f'Not saved: {value}', 'error')
                else:
                    self.phase = 'error'
                    self.message(f'Lookup stopped: {value}', 'error')
                    self.models.setText('No package selected. Check the device details or retry the catalog lookup.')
                    self.retry.show()

    def download_selected(self):
        row = self.table.currentRow()
        if (self.phase != 'ready' or not self.still_current() or not 0 <= row < len(self.packages)
                or self.table.isRowHidden(row)):
            return
        package = self.packages[row]
        self.phase = 'downloading'
        self.export.setEnabled(False)
        self.filter.setEnabled(False)
        self.table.setEnabled(False)
        self.save.setEnabled(False)
        self.close_button.setText('Cancel download')
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.show()
        self.message(f'Downloading {package.number} from {self.brand}…')
        stopped, queue = self.stop.is_set, self.queue

        def progress(value):
            queue.put(('percent', value))

        identity, board, models = self.identity, self.catalog_board, self.catalog_models
        brand = self.brand
        self.run_job('prepared', lambda: firmware_cache.prepare_download(
            identity, board, models, package, stopped, progress, brand=brand))
