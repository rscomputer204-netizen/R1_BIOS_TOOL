"""Smart Repair Engine history and portable data exchange."""
from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
    QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QPlainTextEdit, QButtonGroup, QComboBox, QLineEdit,
)

import repair_exchange as exchange


class _Task(QThread):
    def __init__(self, parent, operation):
        super().__init__(parent)
        self.operation = operation
        self.error = None
        self.value = None

    def run(self):
        try:
            self.value = self.operation()
        except Exception as exc:
            self.error = str(exc) or 'Data operation failed.'


class SmartRepairDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Smart Repair Engine')
        self.resize(940, 590)
        self.setMinimumSize(680, 420)
        self.online = False
        self.page = 0
        self.total = 0
        self.rows = []
        self.job = None
        self.setStyleSheet("""
            QDialog { background:#0c1521; }
            QLabel { color:#97afc9; font:12px 'Segoe UI'; }
            QLabel#Title { color:#e3f6ff; font:600 20px 'Segoe UI'; }
            QLabel#Totals { color:#5bdef8; font:600 13px 'Segoe UI'; }
            QComboBox, QLineEdit { background:#101f30; border:1px solid #284660; border-radius:5px;
                padding:6px 10px; color:#d6efff; font:12px 'Segoe UI'; }
            QComboBox:focus, QLineEdit:focus { border-color:#37d6eb; }
            QComboBox QAbstractItemView { background:#14253a; color:#e0f3ff;
                selection-background-color:#155574; selection-color:#ffffff; }
            QPushButton { background:#14253a; color:#cfe6f8; padding:7px 14px;
                border:1px solid #2c485e; border-radius:5px; font:600 12px 'Segoe UI'; }
            QPushButton#Export { color:#031722; background:#37d6eb; border-color:#37d6eb; }
            QPushButton:checked { background:#113a4c; color:#59edff; border-color:#1cbcd9; }
            QPushButton:hover { border-color:#65eeff; }
            QPushButton:disabled { background:#14202c; color:#667b90; border-color:#203346; }
            QTableWidget, QPlainTextEdit { background:#0e1b29; color:#c9ddee;
                alternate-background-color:#102133; border:1px solid #233c50;
                selection-background-color:#15445b; selection-color:#ffffff;
                border-radius:6px; font:12px 'Segoe UI'; }
            QHeaderView::section { background:#182e42; color:#a8deee; padding:7px;
                border:0; font:600 11px 'Segoe UI'; }
            QPlainTextEdit { padding:5px; font:12px 'Consolas'; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)
        top = QHBoxLayout()
        title = QLabel('Smart Repair Engine')
        title.setObjectName('Title')
        top.addWidget(title)
        top.addStretch()
        self.export_btn = self._button('Export Data', self.choose_export)
        self.export_btn.setObjectName('Export')
        top.addWidget(self.export_btn)
        layout.addLayout(top)
        self.totals = QLabel()
        self.totals.setObjectName('Totals')
        sources = QHBoxLayout()
        self.source_group = QButtonGroup(self)
        self.local_btn = self._button('Local', lambda: self.switch_source(False))
        self.online_btn = self._button('Online', lambda: self.switch_source(True))
        self.online_btn.setToolTip('Read-only knowledge included in the installed update')
        for button in (self.local_btn, self.online_btn):
            button.setCheckable(True)
            self.source_group.addButton(button)
            sources.addWidget(button)
        self.local_btn.setChecked(True)
        sources.addStretch()
        sources.addWidget(self.totals)
        layout.addLayout(sources)
        filters = QHBoxLayout()
        self.brand_box = QComboBox()
        self.brand_box.setMinimumWidth(170)
        self.brand_box.addItem('All Brands', '')
        self.version_box = QLineEdit()
        self.version_box.setMaxLength(40)
        self.version_box.setClearButtonEnabled(True)
        self.version_box.setPlaceholderText('Search ME version…')
        self.clear_btn = self._button('Reset', self.reset_filters)
        filters.addWidget(self.brand_box)
        filters.addWidget(self.version_box, 1)
        filters.addWidget(self.clear_btn)
        layout.addLayout(filters)
        self.export_btn.setToolTip('Export all local repairs, regardless of the display filters')
        self.brand_list = None
        self.pending_refresh = False
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(250)
        self.search_timer.timeout.connect(self.filter_changed)
        self.brand_box.currentIndexChanged.connect(self.filter_changed)
        self.version_box.textChanged.connect(lambda text: self.search_timer.start())
        self.version_box.returnPressed.connect(self.filter_changed)
        self.local_columns = ['Last run', 'Runs', 'Brand', 'ME version', 'Method', 'Result', 'File system', 'Source']
        self.online_columns = ['Brand', 'ME version', 'Profile ID', 'Samples', 'Passed', 'Failed', 'Source']
        self.table = QTableWidget(0, len(self.local_columns))
        self.table.setHorizontalHeaderLabels(self.local_columns)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self.show_attempts)
        layout.addWidget(self.table, 1)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(95)
        self.details.setPlaceholderText('Select a repair to see FIT attempts.')
        layout.addWidget(self.details)
        bottom = QHBoxLayout()
        self.status = QLabel()
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        self.previous = self._button('Previous', lambda: self.refresh(self.page - 1))
        self.next_btn = self._button('Next', lambda: self.refresh(self.page + 1))
        self.close_btn = self._button('Close', self.reject)
        for button in (self.previous, self.next_btn, self.close_btn):
            bottom.addWidget(button)
        layout.addLayout(bottom)
        self.refresh(0)

    def _button(self, label, callback):
        button = QPushButton(label)
        button.setAutoDefault(False)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(callback)
        return button

    def _buttons(self):
        ready = self.job is None
        self.close_btn.setEnabled(ready)
        self.local_btn.setEnabled(ready)
        self.online_btn.setEnabled(ready)
        self.export_btn.setEnabled(ready and not self.online and bool(self.brand_list))
        self.previous.setEnabled(ready and self.page > 0)
        self.next_btn.setEnabled(ready and (self.page + 1) * exchange.PAGE < self.total)

    def _start(self, label, operation, done):
        if self.job is not None:
            return
        self.status.setText(label)
        self.job = _Task(self, operation)
        self.callback = done
        self.job.finished.connect(self._finished)
        self._buttons()
        self.job.start()

    def _finished(self):
        job = self.job
        self.job = None
        job.deleteLater()
        self._buttons()
        self.status.clear()
        if job.error:
            QMessageBox.warning(self, 'Smart Repair Engine', job.error)
        else:
            self.callback(job.value)
        if self.pending_refresh and self.job is None:
            self.pending_refresh = False
            self.refresh(0)

    def reject(self):
        if self.job is None:
            super().reject()

    def closeEvent(self, event):
        if self.job is not None:
            event.ignore()
        else:
            super().closeEvent(event)

    def switch_source(self, online):
        if self.job is not None or self.online == online:
            return
        self.online = online
        self.brand_list = None
        self.search_timer.stop()
        self.version_box.clear()
        self.search_timer.stop()
        self.brand_box.blockSignals(True)
        self.brand_box.clear()
        self.brand_box.addItem('All Brands', '')
        self.brand_box.blockSignals(False)
        self.export_btn.setVisible(not online)
        self.table.setRowCount(0)
        self.details.clear()
        self.totals.clear()
        self.rows = []
        self.total = self.page = 0
        columns = self.online_columns if online else self.local_columns
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)
        self.details.setPlaceholderText('Select a profile to see FIT results.' if online else
                                        'Select a repair to see FIT attempts.')
        self.refresh(0)

    def reset_filters(self):
        self.brand_box.blockSignals(True)
        self.brand_box.setCurrentIndex(0)
        self.brand_box.blockSignals(False)
        self.version_box.clear()
        self.filter_changed()

    def filter_changed(self, *_):
        self.search_timer.stop()
        if self.job is not None:
            self.pending_refresh = True
        else:
            self.refresh(0)

    def refresh(self, page):
        online = self.online
        brand = self.brand_box.currentData() or ''
        version = self.version_box.text().strip()
        load_brands = self.brand_list is None

        def read_page():
            brands = exchange.available_brands(online) if load_brands else None
            read = exchange.online_history if online else exchange.history
            return brands, read(page, brand, version)

        def present(result):
            brands, data = result
            if brands is not None:
                self.brand_list = brands
                self.brand_box.blockSignals(True)
                for name in brands:
                    self.brand_box.addItem('Unknown' if name == 'UNKNOWN' else name, name)
                self.brand_box.blockSignals(False)
            render = self.render_online if online else self.render_page
            render(page, data)

        self._start('Loading knowledge…', read_page, present)

    def render_online(self, page, data):
        self.page = page
        self.total, observations, self.rows = data
        profile_label = 'profile' if self.total == 1 else 'profiles'
        result_label = 'FIT result' if observations == 1 else 'FIT results'
        self.totals.setText(f'{self.total:,} {profile_label}     /     {observations:,} {result_label}')
        if not self.brand_box.currentData():
            known = sum(name != 'UNKNOWN' for name in self.brand_list or [])
            label = 'brand' if known == 1 else 'brands'
            self.totals.setText(f'{known} {label}    /    {self.totals.text()}')
        self.table.setRowCount(0)
        self.details.clear()
        self.table.setRowCount(len(self.rows))
        for number, (identity, brand, version, samples, attempts) in enumerate(self.rows):
            passed = sum(entry[2] for entry in attempts)
            failed = sum(entry[3] for entry in attempts)
            cells = [brand or 'Unknown', version, identity, str(samples), str(passed), str(failed), 'Online']
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text or '—')
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col in (4, 5, 6):
                    color = {4: '#4de2b1', 5: '#ffb16b', 6: '#5bdef8'}[col]
                    item.setForeground(QColor(color))
                self.table.setItem(number, col, item)
        self.finish_page()

    def render_page(self, page, data):
        self.page = page
        self.total, outputs, _, self.rows = data
        files_label = 'BIOS file' if self.total == 1 else 'BIOS files'
        outputs_label = 'output' if outputs == 1 else 'outputs'
        self.totals.setText(f'{self.total:,} {files_label}     /     {outputs:,} {outputs_label}')
        if not self.brand_box.currentData():
            known = sum(name != 'UNKNOWN' for name in self.brand_list or [])
            label = 'brand' if known == 1 else 'brands'
            self.totals.setText(f'{known} {label}    /    {self.totals.text()}')
        self.table.setRowCount(0)
        self.details.clear()
        self.table.setRowCount(len(self.rows))
        for number, row in enumerate(self.rows):
            stamp, brand, version, sku, method, result, state, shared, runs, _, attempts = row
            date = datetime.fromtimestamp(stamp / 1000).strftime('%Y-%m-%d %H:%M')
            outcome = {'output_reported': 'Output created', 'layout_validated': 'Layout passed'}.get(result, result.title())
            cells = [date, str(runs), brand, version, method.replace('_', ' ').title(), outcome,
                     state.replace('_', ' ').title(), 'Imported' if shared else 'Local']
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text or '—')
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 5:
                    item.setForeground(QColor('#4de2b1' if result in ('output_reported', 'layout_validated') else '#ffb16b'))
                self.table.setItem(number, col, item)
        self.finish_page()

    def finish_page(self):
        if self.rows:
            header = self.table.horizontalHeader()
            header.setStretchLastSection(False)
            header.resizeSections(QHeaderView.ResizeMode.ResizeToContents)
            required = header.length() + self.table.verticalScrollBar().sizeHint().width() + 46
            limit = int(self.screen().availableGeometry().width() * 0.95)
            if self.width() < min(required, limit):
                self.resize(min(required, limit), self.height())
            header.setStretchLastSection(True)
            self.table.selectRow(0)
            pages = (self.total + exchange.PAGE - 1) // exchange.PAGE
            origin = 'Admin update    /    ' if self.online else ''
            self.status.setText(f'{origin}Page {self.page + 1} of {pages}')
        elif self.brand_box.currentData() or self.version_box.text().strip():
            self.status.setText('No matches. Try a different brand or ME version.')
        elif self.online:
            self.status.setText('No admin knowledge in this update yet.')
        else:
            self.status.setText('No repairs recorded yet. Run Smart ME Fix to start learning.')
        self._buttons()

    def show_attempts(self):
        number = self.table.currentRow()
        if 0 <= number < len(self.rows):
            row = self.rows[number]
            if self.online:
                lines = ['Admin knowledge    |    FIT results by tool and stage']
                for version, stage, passed, failed in row[-1]:
                    method = 'Rebuild' if stage == 'native' else 'Decompose'
                    lines.append(f'FIT {version}    {method}    Passed: {passed}    Failed: {failed}')
                self.details.setPlainText('\n'.join(lines))
                return
            label = 'Previous FIT attempts' if row[-2] else 'FIT attempts'
            lines = [f"SKU: {row[3] or '—'}    |    {label}: {len(row[-1])}"]
            for stage, version, outcome, errors in row[-1]:
                codes = '    Errors: ' + errors if errors != '[]' else ''
                lines.append(f"FIT {version or '—'}   {stage.replace('_', ' ')}   {outcome.replace('_', ' ')}{codes}")
            self.details.setPlainText('\n'.join(lines))

    def choose_export(self):
        if self.online:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export Smart Repair Data', datetime.now().strftime('R1_Repairs_%Y%m%d_%H%M%S.r1repair'),
            'Smart Repair Data (*.r1repair)')
        if not path:
            return
        if not Path(path).suffix:
            path += '.r1repair'
        self._start('Exporting all repairs…', partial(exchange.export_data, path),
                    lambda count: QMessageBox.information(self, 'Export Data', f'{count:,} repairs exported.\n{path}'))
