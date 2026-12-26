from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
)

from surface_identity import SUPPORT
from .base_brand import BaseBrand


class MicrosoftBrandPlugin(BaseBrand):
    """Display aliases only. Firmware identity is established by surface_identity."""

    BRAND_NAME = 'Surface'
    SUPPORTED_BRANDS = ['SURFACE', 'MICROSOFT']


class SurfaceInfoDialog(QDialog):
    """Summarize the active snapshot. No device information leaves the application."""

    def __init__(self, parent, details, size):
        super().__init__(parent)
        self.setWindowTitle('Microsoft Surface  /  Device information')
        self.setObjectName('SurfaceInfoDialog')
        self.setMinimumWidth(496)
        self.setStyleSheet("""
            QDialog#SurfaceInfoDialog { background: #10171f; }
            QLabel { color: #acc1d5; background: transparent; font: 13px 'Segoe UI'; }
            QLabel#eyebrow { font-size: 11px; font-weight: 700; letter-spacing: 1px; color: #5ce4d7; }
            QLabel#badge { font-size: 11px; font-weight: 700; color: #7fe6da;
                border: 1px solid #235657; border-radius: 6px; background: #132d34; padding: 4px 10px; }
            QLabel#model { font-size: 23px; font-weight: 700; color: #f2f7fa; }
            QFrame#details { background: #15202e; border-radius: 9px; border: 1px solid #2a4055; }
            QLabel#field { color: #e2edf5; font-weight: 600; }
            QLabel#uncertain { color: #efc187; }
            QPushButton { color: #d9e9f0; background: #1e2c3b; border: 1px solid #384e64;
                padding: 8px 14px; border-radius: 6px; font: 600 13px 'Segoe UI'; }
            QPushButton#support { color: #72e3d5; border-color: #31877c; background: #16323a; }
            QPushButton:hover, QPushButton#support:hover { border-color: #63e2d8; background: #213d48; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        def label(value, role):
            widget = QLabel()
            widget.setTextFormat(Qt.TextFormat.PlainText)
            widget.setObjectName(role)
            widget.setText(value)
            return widget

        top = QHBoxLayout()
        top.addWidget(label('R1  /  MICROSOFT SURFACE', 'eyebrow'))
        top.addStretch()
        top.addWidget(label('BIOS READ ONLY', 'badge'))
        layout.addLayout(top)

        exact = details.get('System Model')
        family = details.get('Model family')
        heading = exact or (f'{family} family' if family else 'Microsoft Surface')
        layout.addWidget(label(heading, 'model'))
        card = QFrame()
        card.setObjectName('details')
        form = QFormLayout(card)
        form.setContentsMargins(16, 14, 16, 14)
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(9)
        for key, value in (
            ('Manufacturer', details['Manufacturer']),
            ('System SKU', details.get('System SKU', 'Not confirmed')),
            ('Platform', details.get('Platform', 'Not confirmed')),
            ('Backup size', f'{size / (1 << 20):g} MiB'),
            ('Identification', details['Identification']),
        ):
            field = label(value, 'field')
            field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(label(key, 'key'), field)
        layout.addWidget(card)
        if not exact:
            note = label('No unambiguous system SKU. Confirm the exact model on the device.', 'uncertain')
        else:
            note = label('Information from this backup only. The BIOS stays unchanged.', 'note')
        note.setWordWrap(True)
        layout.addWidget(note)
        actions = QHBoxLayout()
        support = QPushButton('Microsoft Support')
        support.setObjectName('support')
        support.setToolTip('Open Microsoft’s Surface drivers and firmware page in your browser')
        support.setAutoDefault(False)
        support.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(SUPPORT)))
        actions.addWidget(support)
        actions.addStretch()
        close = QPushButton('Close')
        close.setDefault(True)
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        layout.addLayout(actions)


class SurfaceRepairDialog(QDialog):
    """Review, build in isolation, then optionally export a new file."""

    def __init__(self, parent, mode, document, active_document):
        super().__init__(parent)
        from queue import Queue
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QCheckBox, QProgressBar
        import surface_repair as engine

        self.mode = mode
        self.document = document
        self.active_document = active_document
        self.snapshot = bytes(document.data)
        self.reference = None
        self.review = None
        self.candidate = None
        self.messages = Queue()
        self.timer = QTimer(self)
        self.timer.setInterval(45)
        self.timer.timeout.connect(self._poll)
        self.busy = False
        self.discard = False

        title = 'Surface ME Clean' if mode == engine.ME else 'Surface RG Fix'
        self.setWindowTitle(title)
        self.setObjectName('SurfaceService')
        self.setMinimumWidth(550)
        self.setStyleSheet("""
            QDialog#SurfaceService { background: #101720; }
            QLabel, QCheckBox { color: #afc3d5; background: transparent; font: 13px 'Segoe UI'; }
            QCheckBox { spacing: 9px; color: #e0edf6; }
            QCheckBox::indicator { width: 15px; height: 15px; border-radius: 4px;
                background: #172635; border: 1px solid #84b7d6; }
            QCheckBox::indicator:checked { background: #65ebda; border: 2px solid #307a7a; }
            QCheckBox::indicator:hover { border-color: #80f5e5; }
            QCheckBox:focus { color: #7fe8dd; }
            QLabel#section { color: #68e7da; font: 700 11px 'Segoe UI'; letter-spacing: 1px; }
            QLabel#pageTitle { color: #f1f7ff; font: 700 23px 'Segoe UI'; }
            QLabel#result { color: #82eee0; font-weight: 600; }
            QLabel#detail { color: #edf5fc; font-weight: 600; }
            QLabel#notice { color: #ffcb89; }
            QFrame#panel { background: #14212f; border: 1px solid #2b4257; border-radius: 9px; }
            QPushButton { background: #1c2939; padding: 8px 15px; border: 1px solid #354d64;
                color: #e0edf6; border-radius: 6px; font: 600 13px 'Segoe UI'; }
            QPushButton#primary:enabled { background: #6ae1d3; color: #071c21; border-color: #88e7df; }
            QPushButton:hover { border-color: #60eadd; }
            QPushButton:disabled { color: #758da2; background: #14202e; border-color: #2a4054; }
            QProgressBar { background: #213b4b; border: none; min-height: 4px; max-height: 4px; }
            QProgressBar::chunk { background: #6ae1d3; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        def label(text, role=''):
            value = QLabel()
            value.setObjectName(role)
            value.setTextFormat(Qt.TextFormat.PlainText)
            value.setText(text)
            return value

        top = QHBoxLayout()
        top.addWidget(label('R1  /  FIRMWARE TOOLS', 'section'))
        top.addStretch()
        top.addWidget(label('NEW COPY ONLY', 'section'))
        layout.addLayout(top)
        layout.addWidget(label(title, 'pageTitle'))
        info = document.surface_info
        family = '' if info.sku else ' family'
        layout.addWidget(label(f'{info.model}{family}   /   16 MiB backup   /   Intel'))
        self.status = label('Checking the backup…', 'result')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        layout.addWidget(self.bar)
        self.panel = QFrame()
        self.panel.setObjectName('panel')
        form = QFormLayout(self.panel)
        form.setContentsMargins(16, 13, 16, 13)
        form.setVerticalSpacing(9)
        form.setHorizontalSpacing(24)
        self.fields = []
        for _ in range(5):
            key = label('')
            value = label('', 'detail')
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(key, value)
            self.fields.append((key, value))
        self.panel.hide()
        layout.addWidget(self.panel)
        self.note = label('', 'notice')
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.consent = QCheckBox('I reviewed the ME version change and confirmed the device model.')
        self.consent.toggled.connect(self._update_actions)
        self.consent.hide()
        layout.addWidget(self.consent)
        footer = label('Original stays unchanged. No flash operation. Keep an independent backup.')
        footer.setWordWrap(True)
        layout.addWidget(footer)
        row = QHBoxLayout()
        self.choose = QPushButton('Choose reference…')
        self.choose.setToolTip('Select a backup or raw BIOS region of the same model and revision')
        self.choose.clicked.connect(self._choose)
        self.choose.hide()
        row.addWidget(self.choose)
        row.addStretch()
        self.dismiss = QPushButton('Close')
        self.dismiss.clicked.connect(self.reject)
        row.addWidget(self.dismiss)
        self.primary = QPushButton('Build copy')
        self.primary.setObjectName('primary')
        self.primary.clicked.connect(self._advance)
        row.addWidget(self.primary)
        for button in (self.choose, self.dismiss, self.primary):
            button.setAutoDefault(False)
        layout.addLayout(row)
        self._inspect()

    def _current(self):
        return self.active_document() is self.document and self.snapshot == self.document.data

    def _update_actions(self):
        allowed = bool(self.review and self.review.buildable)
        if self.mode == 'me' and not self.consent.isChecked():
            allowed = False
        self.primary.setEnabled(not self.busy and allowed)
        self.choose.setEnabled(not self.busy)
        self.consent.setEnabled(not self.busy and self.candidate is None)
        self.bar.setVisible(self.busy)
        self.dismiss.setText('Cancel' if self.busy else 'Close')

    def _start(self, fn):
        from threading import Thread
        from surface_repair import RepairError

        if self.busy:
            return
        self.busy = True
        self._update_actions()
        messages = self.messages

        def run():
            try:
                value = fn(lambda message: messages.put(('status', message)))
            except RepairError as exc:
                messages.put(('error', str(exc)))
            except OSError:
                messages.put(('error', 'A local file could not be read or created. Check the files and disk space.'))
            except Exception:
                messages.put(('error', 'The operation stopped before verification. No copy is available.'))
            else:
                messages.put(('done', value))

        # A running FIT command is never killed mid-write; its private folder is
        # discarded when the worker returns. Only the GUI can publish a file.
        Thread(target=run, name='Surface service', daemon=False).start()
        self.timer.start()

    def _inspect(self):
        from surface_repair import inspect_backup
        self.candidate = None
        self.review = None
        self.status.setText('Checking the backup…')
        self.note.clear()
        self.primary.setText('Build copy')
        data, mode, reference = self.snapshot, self.mode, self.reference
        self._start(lambda progress: inspect_backup(data, mode, reference))

    def _choose(self):
        from PySide6.QtWidgets import QFileDialog
        from surface_repair import RepairError, read_reference
        path, _ = QFileDialog.getOpenFileName(
            self, 'Select same-revision Surface reference', '',
            'Raw files (*.bin *.bak *.rom *.fd);;All files (*)',
        )
        if not path:
            return
        try:
            self.reference = read_reference(path)
        except (RepairError, OSError):
            self.note.setText('Cannot read this reference. Select a raw backup or BIOS region.')
            return
        self._inspect()

    def _advance(self):
        from pathlib import Path
        from PySide6.QtWidgets import QFileDialog
        from surface_repair import RepairError, build_copy
        if self.busy or not self.primary.isEnabled():
            return
        if not self._current():
            self._stop('The active image changed. Reopen the tool.')
            return
        if self.candidate is None:
            self.status.setText('Building a separate copy…')
            data, review, reference = self.snapshot, self.review, self.reference
            self._start(lambda progress: build_copy(data, review, reference, progress))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, 'Save a new Surface test image', self.candidate.filename,
            'BIOS binary (*.bin)', options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        if not self._current():
            self._stop('The active image changed. Reopen the tool.')
            return
        try:
            target = Path(path)
            if not target.suffix:
                target = target.with_suffix('.bin')
            self.candidate.save(target, self.snapshot)
        except FileExistsError:
            self.status.setText('File already exists. Choose a new filename.')
        except (OSError, RepairError):
            self.status.setText('Cannot save a verified copy here. Choose a new binary file.')
        else:
            self.status.setText('New copy saved and read back. Original unchanged.')
            self.primary.setText('Save another…')

    def _stop(self, text):
        self.review = None
        self.candidate = None
        self.status.setText('No copy created')
        self.note.setText(text)
        self.consent.hide()
        self._update_actions()

    def _poll(self):
        from queue import Empty
        from surface_repair import Candidate
        while True:
            try:
                kind, value = self.messages.get_nowait()
            except Empty:
                return
            if kind == 'status':
                self.status.setText(value)
                continue
            self.timer.stop()
            self.busy = False
            if self.discard:
                return
            if not self._current():
                self._stop('The active image changed. Reopen the tool.')
                return
            if kind == 'error':
                self._stop(value)
                return
            if isinstance(value, Candidate):
                self.candidate = value
                if self.mode == 'me':
                    self.fields[0][0].setText('Original ME')
                    self.fields[1][0].setText('New ME')
                    self.fields[1][1].setText(self.review.rows[1][1] + '  ·  Configured')
                else:
                    self.fields[1][0].setText('Before repair')
                    self.fields[1][1].setText(self.review.rows[1][1] + ' volumes matched')
                    self.fields[2][0].setText('After repair')
                    self.fields[2][1].setText('All reviewed volumes match')
                self.status.setText(value.checks)
                self.note.setText(value.notes)
                self.primary.setText('Save copy…')
                self.choose.hide()
                self.consent.hide()
            else:
                self.review = value
                self.status.setText(value.heading)
                for index, (key, field) in enumerate(self.fields):
                    present = index < len(value.rows)
                    if present:
                        name, text = value.rows[index]
                        key.setText(name)
                        field.setText(text)
                    key.setVisible(present)
                    field.setVisible(present)
                self.panel.show()
                self.note.setText(value.note)
                self.choose.setVisible(value.needs_reference)
                self.consent.setVisible(self.mode == 'me' and value.buildable)
            self._update_actions()
            self.adjustSize()
            return

    def done(self, result):
        self.discard = True
        self.timer.stop()
        super().done(result)
