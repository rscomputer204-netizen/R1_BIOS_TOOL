"""Smart Repair Engine history and portable data exchange."""
from datetime import datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
    QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QPlainTextEdit,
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
        self.page = 0
        self.total = 0
        self.rows = []
        self.job = None
        self.setStyleSheet("""
            QDialog { background:#0c1521; }
            QLabel { color:#97afc9; font:12px 'Segoe UI'; }
            QLabel#Title { color:#e3f6ff; font:600 20px 'Segoe UI'; }
            QLabel#Totals { color:#5bdef8; font:600 13px 'Segoe UI'; }
            QPushButton { background:#14253a; color:#cfe6f8; padding:7px 14px;
                border:1px solid #2c485e; border-radius:5px; font:600 12px 'Segoe UI'; }
            QPushButton#Export { color:#031722; background:#37d6eb; border-color:#37d6eb; }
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
        layout.addWidget(self.totals)
        columns = ['Last run', 'Runs', 'Brand', 'ME version', 'Method', 'Result', 'File system', 'Source']
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels(columns)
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
        self.export_btn.setEnabled(ready and self.total > 0)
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

    def reject(self):
        if self.job is None:
            super().reject()

    def closeEvent(self, event):
        if self.job is not None:
            event.ignore()
        else:
            super().closeEvent(event)

    def refresh(self, page):
        self._start('Loading repair history…', partial(exchange.history, page), partial(self.render_page, page))

    def render_page(self, page, data):
        self.page = page
        self.total, outputs, _, self.rows = data
        files_label = 'BIOS file' if self.total == 1 else 'BIOS files'
        outputs_label = 'output' if outputs == 1 else 'outputs'
        self.totals.setText(f'{self.total:,} {files_label}     /     {outputs:,} {outputs_label}')
        self.table.setRowCount(0)
        self.details.clear()
        self.table.setRowCount(len(self.rows))
        for number, row in enumerate(self.rows):
            stamp, brand, version, sku, method, result, state, shared, runs, _, attempts = row
            date = datetime.fromtimestamp(stamp / 1000).strftime('%Y-%m-%d %H:%M')
            outcome = 'Output created' if result == 'output_reported' else result.title()
            cells = [date, str(runs), brand, version, method.replace('_', ' ').title(), outcome,
                     state.replace('_', ' ').title(), 'Imported' if shared else 'Local']
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text or '—')
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 5:
                    item.setForeground(QColor('#4de2b1' if result == 'output_reported' else '#ffb16b'))
                self.table.setItem(number, col, item)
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
            self.status.setText(f'Page {page + 1} of {pages}')
        else:
            self.status.setText('No repairs recorded yet. Run Smart ME Fix to start learning.')
        self._buttons()

    def show_attempts(self):
        number = self.table.currentRow()
        if 0 <= number < len(self.rows):
            row = self.rows[number]
            label = 'Previous FIT attempts' if row[-2] else 'FIT attempts'
            lines = [f"SKU: {row[3] or '—'}    |    {label}: {len(row[-1])}"]
            for stage, version, outcome, errors in row[-1]:
                codes = '    Errors: ' + errors if errors != '[]' else ''
                lines.append(f"FIT {version or '—'}   {stage.replace('_', ' ')}   {outcome.replace('_', ' ')}{codes}")
            self.details.setPlainText('\n'.join(lines))

    def choose_export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, 'Export Smart Repair Data', datetime.now().strftime('R1_Repairs_%Y%m%d_%H%M%S.r1repair'),
            'Smart Repair Data (*.r1repair)')
        if not path:
            return
        if not Path(path).suffix:
            path += '.r1repair'
        self._start('Exporting all repairs…', partial(exchange.export_data, path),
                    lambda count: QMessageBox.information(self, 'Export Data', f'{count:,} repairs exported.\n{path}'))
