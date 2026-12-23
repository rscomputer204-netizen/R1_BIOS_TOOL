"""HP package picker for R1's Python DMI panel."""
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Thread

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

import hp_bios_download as hp


class HPBiosDialog(QDialog):
    def __init__(self, parent, identity, still_current):
        super().__init__(parent)
        self.setWindowTitle('Download HP BIOS')
        self.resize(575, 230)
        self.identity = identity
        self.still_current = still_current
        self.stop = Event()
        self.queue = SimpleQueue()
        self.packages = []
        self.heading = QLabel('Official HP BIOS packages')
        self.status = QLabel('Searching the HP platform catalog…')
        for label in (self.heading, self.status):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
        self.choice = QComboBox()
        self.choice.setEnabled(False)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.save = QPushButton('Download to folder…')
        self.save.setEnabled(False)
        self.save.clicked.connect(self.choose_folder)
        close = QPushButton('Close')
        close.clicked.connect(self.reject)
        layout = QVBoxLayout(self)
        for widget in (self.heading, self.choice, self.status, self.bar):
            layout.addWidget(widget)
        layout.addWidget(QLabel('Download only. No serial is sent and no firmware is run or flashed.'))
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.save)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(100)
        self.finished.connect(lambda _: self.cancel())
        stopped = self.stop.is_set
        self.run_job('catalog', lambda: hp.search(identity, stopped))

    def cancel(self):
        self.stop.set()
        self.timer.stop()

    def run_job(self, kind, operation):
        queue = self.queue

        def run():
            try:
                queue.put((kind, operation()))
            except Exception as error:
                queue.put(('error', str(error)))

        Thread(target=run, daemon=True, name='r1-hp-' + kind).start()

    def poll(self):
        if not self.still_current():
            self.reject()
            return
        while True:
            try:
                kind, value = self.queue.get_nowait()
            except Empty:
                return
            if kind == 'catalog':
                board, models, self.packages = value
                self.heading.setText(f"HP System ID {board} · {' / '.join(models)}")
                for p in self.packages:
                    state = 'Older' if p.older else 'Current'
                    self.choice.addItem(f'{state} · {p.version} · {p.date} · {p.number} · {p.size / 1048576:.1f} MiB · {p.title}')
                self.status.setText('Select a BIOS version, then choose where to save it.')
                self.bar.hide()
                self.choice.setEnabled(True)
                self.save.setEnabled(True)
            elif kind == 'percent':
                self.bar.setValue(value)
                if value == 100:
                    self.status.setText('Checking the file size, SHA-256 and HP publisher signature…')
            else:
                self.bar.hide()
                self.status.setText(f'Verified package saved to: {value}' if kind == 'saved' else f'Not saved: {value}')
                self.save.setEnabled(bool(self.packages))
                self.choice.setEnabled(bool(self.packages))

    def choose_folder(self):
        index = self.choice.currentIndex()
        if not self.still_current() or not 0 <= index < len(self.packages):
            return
        folder = QFileDialog.getExistingDirectory(self, 'Save verified HP BIOS package in folder')
        if not folder or not self.still_current():
            return
        package = self.packages[index]
        self.choice.setEnabled(False)
        self.save.setEnabled(False)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.show()
        self.status.setText(f'Downloading {package.number} from HP…')
        stopped = self.stop.is_set
        queue = self.queue
        self.run_job('saved', lambda: hp.download(package, Path(folder), stopped,
                                                  lambda value: queue.put(('percent', value))))
