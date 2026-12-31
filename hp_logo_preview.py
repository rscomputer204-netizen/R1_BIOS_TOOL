"""Firmware artwork galleries with separate image export and edited-copy actions."""
from collections import Counter
from pathlib import Path
from queue import Empty, SimpleQueue
import sys
from threading import Event, Thread

from PySide6.QtCore import QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QProgressBar, QPushButton, QScrollArea,
    QStackedWidget, QVBoxLayout, QWidget,
)

from hp_logo_images import Replacement, export_picture, fit_replacement
from firmware_logo_core import (
    GenericArtworkScanner, MAX_INPUT, ScanCancelled, ScanError, prepare_artwork_copy, write_new_artwork_copy,
)
from hp_logo_scanner import CATEGORIES as HP_CATEGORIES, scan_file, scan_hp_logos
from lenovo_logo_scanner import (
    CATEGORIES as LENOVO_CATEGORIES, scan_file as scan_lenovo_file, scan_lenovo_logos,
)
from dell_logo_scanner import (
    CATEGORIES as DELL_CATEGORIES, scan_file as scan_dell_file, scan_dell_logos,
)
from asus_logo_scanner import (
    CATEGORIES as ASUS_CATEGORIES, scan_file as scan_asus_file, scan_asus_logos,
)
from acer_logo_scanner import (
    CATEGORIES as ACER_CATEGORIES, LOGO_BRANDS, scan_file as scan_acer_file, scan_acer_logos,
)
from surface_logo_scanner import (
    CATEGORIES as SURFACE_CATEGORIES, scan_file as scan_surface_file, scan_surface_logos,
)

_HP_JPEG = 'HP boot JPEG (*.jpg)'
_EXPORT_TYPES = {
    'PNG': ('PNG image (*.png)', '.png'),
    'BMP': ('Bitmap (*.bmp)', '.bmp'),
    'JPEG': ('JPEG image (*.jpg *.jpeg)', '.jpg'),
    'ICO': ('Icon (*.ico)', '.ico'),
    'GIF': ('GIF image (*.gif)', '.gif'),
    'WEBP': ('WebP image (*.webp)', '.webp'),
    'PCX': ('PCX image (*.pcx)', '.pcx'),
}


def _save_formats(picture, hp_boot, *, match_bitmap=False):
    # A new image is already converted. Present its matching format first,
    # but still let the user explicitly export another representation.
    matched = (isinstance(picture, Replacement) or picture.gif or picture.pcx
               or (match_bitmap and picture.format in ('BMP', 'WEBP')))
    preferred = picture.format if matched else 'PNG'
    formats = dict(_EXPORT_TYPES[fmt] for fmt in (preferred, 'PNG', 'BMP', 'JPEG'))
    if hp_boot:
        formats[_HP_JPEG] = '.jpg'
    return formats


_MAX_EDITS = 64 * 1024 * 1024


_STYLE = '''
QDialog#hpLogo { background: #101720; }
QDialog#hpLogo QWidget { font-family: 'Segoe UI'; font-size: 13px; color: #d8e6f3; }
QDialog#hpLogo QLabel { background: transparent; border: 0; }
QDialog#hpLogo QLabel#kicker { color: #60e6da; font-weight: 700; font-size: 11px; letter-spacing: 1px; }
QDialog#hpLogo QLabel#heading { font-size: 25px; font-weight: 700; color: #f6faff; }
QDialog#hpLogo QLabel#badge { color: #77eee1; background: #122d34; border: 1px solid #235459;
    padding: 4px 10px; font-size: 11px; font-weight: 700; border-radius: 6px; }
QDialog#hpLogo QLabel#muted { color: #9fb2c8; font-size: 12px; }
QDialog#hpLogo QLabel#section { color: #e6f2fd; font-size: 15px; font-weight: 600; }
QDialog#hpLogo QLabel#notice { color: #ffca92; }
QDialog#hpLogo QFrame#prompt { background: #141f2c; border: 1px dashed #40677a; border-radius: 12px; }
QDialog#hpLogo QPushButton { margin: 0; color: #d7e5ee; background: #1c2939; font-weight: 600;
    border: 1px solid #354b60; border-radius: 6px; padding: 7px 16px; }
QDialog#hpLogo QPushButton#action { background: #69e3d2; border-color: #84e9de; color: #03242b; }
QDialog#hpLogo QPushButton#action:hover { background: #94f3e4; }
QDialog#hpLogo QPushButton#actual { padding: 3px 10px; font-size: 12px; }
QDialog#hpLogo QPushButton:hover, QDialog#hpLogo QPushButton:checked { background: #244655; color: #84f3e5; }
QDialog#hpLogo QPushButton:focus { border: 1px solid #55dbfa; }
QDialog#hpLogo QPushButton#filter { font-weight: 600; padding: 6px 10px; background: #162230; }
QDialog#hpLogo QPushButton#filter:hover { background: #223849; }
QDialog#hpLogo QPushButton#filter:checked { color: #6bf4e5; background: #163940; border-color: #3bcabd; }
QDialog#hpLogo QPushButton:disabled, QDialog#hpLogo QPushButton#filter:disabled,
QDialog#hpLogo QPushButton#action:disabled {
    color: #748698; background: #141f2b; border-color: #26384b; }
QDialog#hpLogo QComboBox { margin: 0; color: #dfecf8; background: #1b2b3b; padding: 6px 10px;
    border: 1px solid #3b536b; border-radius: 6px; font-weight: 600; }
QDialog#hpLogo QComboBox:disabled { color: #748698; background: #141f2b; border-color: #26384b; }
QDialog#hpLogo QComboBox:hover, QDialog#hpLogo QComboBox:focus { border-color: #62dacf; }
QDialog#hpLogo QComboBox#more[filtered="true"] { background: #163940; border-color: #3bcabd; color: #6bf4e5; }
QDialog#hpLogo QComboBox QAbstractItemView { padding: 3px; background: #1b2938; color: #f0f7ff;
    border: 1px solid #395169; outline: none; selection-background-color: #205059; }
QDialog#hpLogo QComboBox QAbstractItemView::item { min-height: 25px; }
QDialog#hpLogo QLabel#use { color: #73e7da; font-size: 12px; font-weight: 600; }
QDialog#hpLogo QPushButton#export { border-color: #399589; color: #94f3e4; background: #14333c; }
QDialog#hpLogo QPushButton#export:hover { background: #205059; }
QDialog#hpLogo QScrollBar:vertical { width: 10px; margin: 2px; background: transparent; }
QDialog#hpLogo QScrollBar::handle:vertical { background: #49677b; border-radius: 3px; min-height: 24px; }
QDialog#hpLogo QScrollBar::handle:vertical:hover { background: #60c7c5; }
QDialog#hpLogo QScrollBar::add-line:vertical, QDialog#hpLogo QScrollBar::sub-line:vertical { height: 0; }
QDialog#hpLogo QScrollBar::add-page:vertical, QDialog#hpLogo QScrollBar::sub-page:vertical { background: transparent; }
QDialog#hpLogo QListWidget { background: #131e2b; border: 1px solid #2c4054; border-radius: 9px;
    padding: 2px; font-weight: 600; outline: 0; }
QDialog#hpLogo QListWidget::item { padding: 6px; border-radius: 6px; border: 1px solid transparent; }
QDialog#hpLogo QListWidget::item:hover { background: #203041; }
QDialog#hpLogo QListWidget::item:selected { background: #1d414c; border: 1px solid #54d5ca; color: white; }
QDialog#hpLogo QScrollArea { border: 1px solid #30475b; border-radius: 8px; background: black; }
QDialog#hpLogo QProgressBar { border: none; background: #2b4054; max-height: 5px; border-radius: 2px; }
QDialog#hpLogo QProgressBar::chunk { background: #62dfd0; }
'''


def _label(text='', style='muted'):
    label = QLabel(text)
    label.setObjectName(style)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _button(text, slot=None, *, style='', toggle=False):
    button = QPushButton(text)
    button.setObjectName(style)
    button.setAutoDefault(False)
    button.setCheckable(toggle)
    if slot is not None:
        button.clicked.connect(slot)
    return button


def _pixmap(picture):
    # Only decoded pixels, not untrusted embedded files, are passed to Qt.
    if not picture.has_alpha:
        pixels, stride, fmt = picture.rgb, 3, QImage.Format.Format_RGB888
    else:
        pixels, stride, fmt = picture.as_image().tobytes(), 4, QImage.Format.Format_RGBA8888
    image = QImage(pixels, picture.width, picture.height, picture.width * stride, fmt)
    return QPixmap.fromImage(image.copy())


def _thumbnail(picture):
    picture = picture.thumbnail or picture
    tile = QPixmap(66, 50)
    tile.fill(QColor('#65788c') if picture.has_alpha else Qt.GlobalColor.black)
    pixmap = _pixmap(picture)
    image = pixmap.scaled(tile.size(), Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    with QPainter(tile) as painter:
        painter.drawPixmap((tile.width() - image.width()) // 2, (tile.height() - image.height()) // 2, image)
    icon = QIcon(tile)
    icon.addPixmap(tile, QIcon.Mode.Selected)
    return icon


class _Canvas(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.art = QLabel()
        self.art.setAccessibleName('Selected firmware image')
        self.setWidget(self.art)
        self.original = QPixmap()
        self.actual = False

    def display(self, pixmap, actual=False):
        self.original = pixmap
        self.actual = actual
        backdrop = '#65788c' if pixmap.hasAlphaChannel() else 'black'
        self.viewport().setStyleSheet(f'background-color: {backdrop};')
        self._scale()
        for bar in (self.horizontalScrollBar(), self.verticalScrollBar()):
            bar.setValue(bar.maximum() // 2)

    def _scale(self):
        if self.original.isNull():
            self.art.clear()
            self.art.resize(0, 0)
            return
        image = self.original
        if not self.actual:
            bounds = self.maximumViewportSize() - QSize(20, 20)
            if bounds.isEmpty():
                return
            image = image.scaled(bounds, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
        self.art.setPixmap(image)
        self.art.resize(image.size())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale()


def _scan_worker(source, stop, messages, scan):
    # Each scan gets its own queue. A worker never touches widgets or the next scan.
    try:
        result = scan(source, cancelled=stop.is_set,
                      progress=lambda text: messages.put(('progress', text)))
    except ScanCancelled:
        return
    except ScanError as exc:
        messages.put(('error', str(exc)))
    except OSError:
        messages.put(('error', 'Cannot read this file. Choose an accessible local backup.'))
    except Exception:
        messages.put(('error', 'The firmware could not be parsed. Try another backup.'))
    else:
        if not stop.is_set():
            messages.put(('result', result))


class _LogoPreview(QDialog):
    brand: str
    categories: tuple[str, ...]
    quick_filters: tuple[str, ...]
    logo_brands: tuple[str, ...] = ()
    match_bitmap = False
    compare_sizes = False

    def __init__(self, parent=None, path=None, *, data=None):
        super().__init__(parent)
        if path is not None and data is not None:
            raise ValueError('Choose either a backup path or the loaded BIOS, not both.')
        self._snapshot = bytes(data) if data is not None else None
        self._source_path = None
        self.setObjectName(self.brand.lower() + 'Logo')
        style = _STYLE.replace('#hpLogo', '#' + self.objectName())
        self.setStyleSheet(style)
        self.setWindowTitle(f'{self.brand} Boot Logo  /  Logos & Icons')
        self.setAcceptDrops(self._snapshot is None)
        self.setSizeGripEnabled(True)
        self.setMinimumSize(760, 512)
        self.resize(944, 646)
        # Row numbers always refer to the original scan order. Identical picture
        # bytes in different slots must not share edits, labels or undo state.
        self._pictures = {}
        self._labels = {}
        self._copies = {}
        self._filter = None
        self.result = None
        self._stop = None
        self._messages = None
        self._timer = QTimer(self)
        self._timer.setInterval(35)
        self._timer.timeout.connect(self._poll)
        self._animation = QTimer(self)
        self._animation.setSingleShot(True)
        self._animation.timeout.connect(self._next_frame)
        self._frames = ()
        self._frame_index = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 15, 22, 15)
        layout.setSpacing(7)
        brand = QHBoxLayout()
        brand.addWidget(_label('R1  /  FIRMWARE TOOLS', 'kicker'))
        brand.addStretch()
        brand.addWidget(_label('ORIGINAL READ ONLY', 'badge'))
        layout.addLayout(brand)
        info = QHBoxLayout()
        info.addWidget(_label(f'{self.brand} Logos & Icons', 'heading'))
        info.addStretch()
        self.action = _button('', self._choose_or_cancel)
        info.addWidget(self.action)
        layout.addLayout(info)
        self.subtitle = _label()
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)
        layout.addSpacing(3)

        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.prompt = QFrame()
        self.prompt.setObjectName('prompt')
        welcome = QVBoxLayout(self.prompt)
        welcome.setContentsMargins(32, 20, 32, 20)
        welcome.addStretch()
        self.status = _label('', 'section')
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        welcome.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(240)
        welcome.addSpacing(10)
        welcome.addWidget(self.bar, alignment=Qt.AlignmentFlag.AlignHCenter)
        welcome.addStretch()
        self.pages.addWidget(self.prompt)

        self.gallery = self._make_gallery()
        self.pages.addWidget(self.gallery)
        self.notice = _label('', 'notice')
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)

        footer = QHBoxLayout()
        self.hint = _label()
        self.hint.setWordWrap(True)
        footer.addWidget(self.hint, 1)
        footer.addWidget(_button('Close', self.reject))
        layout.addLayout(footer)
        article = 'an' if self.brand in ('HP', 'ASUS', 'Acer') else 'a'
        self._reset(f'Drop {article} {self.brand} BIOS backup here')
        if self._snapshot is not None:
            self._start_scan(self._snapshot)
        elif path is not None:
            self.scan_path(path)

    def _make_gallery(self):
        gallery = QWidget()
        layout = QVBoxLayout(gallery)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.filters = {}
        for category in (None, *self.quick_filters):
            button = _button('', style='filter', toggle=True)
            button.clicked.connect(lambda checked=False, key=category: self._apply_filter(key))
            filters.addWidget(button)
            self.filters[category] = button
        self.more = QComboBox()
        self.more.setObjectName('more')
        self.more.setAccessibleName('Filter by another image type')
        self.more.setMinimumWidth(152)
        self.more.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.more.currentIndexChanged.connect(lambda: self._apply_filter(self.more.currentData()))
        filters.addWidget(self.more)
        filters.addStretch()
        layout.addLayout(filters)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(7)
        self.count = _label('', 'section')
        self.count.setMinimumHeight(24)
        count_bar = QHBoxLayout()
        count_bar.addWidget(self.count, 1)
        if self.logo_brands:
            self.brand_filter = QComboBox()
            self.brand_filter.setObjectName('more')
            self.brand_filter.setFixedSize(142, 25)
            self.brand_filter.setStyleSheet('QComboBox { padding: 2px 7px; font-size: 12px; }')
            self.brand_filter.setAccessibleName('Filter boot logos by brand')
            self.brand_filter.setToolTip('Show boot logos for one brand. Choose All for every image type.')
            self.brand_filter.currentIndexChanged.connect(
                lambda: self._apply_filter('Boot logo', self.brand_filter.currentData())
            )
            count_bar.addWidget(self.brand_filter)
        left.addLayout(count_bar)
        self.choices = QListWidget()
        self.choices.setAccessibleName(f'Images in this {self.brand} BIOS')
        self.choices.setFixedWidth(286)
        self.choices.setSpacing(2)
        self.choices.setUniformItemSizes(True)
        self.choices.setIconSize(QSize(66, 50))
        self.choices.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.choices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.choices.currentRowChanged.connect(self._select)
        left.addWidget(self.choices, 1)
        columns.addLayout(left)

        right = QVBoxLayout()
        right.setSpacing(7)
        controls = QHBoxLayout()
        self.caption = _label('', 'section')
        controls.addWidget(self.caption, 1)
        self.play = _button('Play GIF', self._toggle_animation, style='actual')
        self.play.hide()
        controls.addWidget(self.play)
        self.compare = _button('Show original', style='actual', toggle=True)
        self.compare.toggled.connect(self._render)
        controls.addWidget(self.compare)
        self.actual = _button('Actual size', style='actual', toggle=True)
        self.actual.toggled.connect(self._scale)
        controls.addWidget(self.actual)
        right.addLayout(controls)
        self.canvas = _Canvas()
        # Leave space for two lines of palette/size details and a partial-scan
        # notice on 760 x 512 windows. The image still expands with the dialog.
        self.canvas.setMinimumHeight(76 if self.match_bitmap else 120)
        right.addWidget(self.canvas, 1)
        self.details = _label()
        self.details.setWordWrap(True)
        right.addWidget(self.details)
        self.size_check = _label()
        self.size_check.setWordWrap(True)
        self.size_check.setToolTip('Compares image file sizes only. It does not verify BIOS compatibility.')
        right.addWidget(self.size_check)
        use = QHBoxLayout()
        self.role_label = _label('Suggested use', 'use')
        use.addWidget(self.role_label)
        self.role = QComboBox()
        self.role.setAccessibleName('Change the suggested use for this image')
        self.role.addItems(self.categories)
        self.role.setMinimumWidth(136)
        self.role.currentTextChanged.connect(self._set_role)
        use.addWidget(self.role)
        self.reason = _label()
        self.reason.setContentsMargins(5, 0, 0, 0)
        self.reason.setWordWrap(True)
        use.addWidget(self.reason, 1)
        right.addLayout(use)
        actions = QHBoxLayout()
        self.change = _button('Change image…', self._change_image, style='action')
        self.change.setToolTip('Match the original format and size automatically. The BIOS is not modified.')
        actions.addWidget(self.change)
        self.undo = _button('Undo', self._undo)
        self.undo.setToolTip('Restore the original picture and suggested use for this entry.')
        actions.addWidget(self.undo)
        actions.addStretch()
        self.save = _button('Save image…', self._save_image, style='export')
        self.save.setToolTip('Save the displayed image to a new file. The backup is not changed.')
        actions.addWidget(self.save)
        self.save_copy = _button('Save', self._save_copy, style='action')
        self.save_copy.setToolTip('Save the edited firmware to a new file (supported artwork volumes only).')
        self.save_copy.setEnabled(False)
        actions.addWidget(self.save_copy)
        right.addLayout(actions)
        columns.addLayout(right, 1)
        layout.addLayout(columns, 1)
        return gallery

    def _reset(self, message):
        self._stop_scan()
        self._stop_animation()
        self.result = None
        self._pictures.clear()
        self.save_copy.setEnabled(False)
        self._labels.clear()
        self._copies.clear()
        self._filter = None
        self._filter_brand = None
        self.compare.setChecked(False)
        self.pages.setCurrentWidget(self.prompt)
        self.choices.clear()
        self.canvas.display(QPixmap())
        self.actual.setChecked(False)
        self.details.clear()
        self.size_check.clear()
        self.size_check.hide()
        self.notice.hide()
        bound = self._snapshot is not None
        self.subtitle.setText(f'Source: loaded {self.brand} BIOS' if bound else
                              f'Scan a local {self.brand} backup for logos, icons and other images.')
        self.hint.setText('Your backup stays on this PC. No files are changed.')
        self.action.setText('Scan again' if bound else 'Open backup…')
        self.status.setText(message)
        self.bar.hide()

    def _choose_or_cancel(self):
        if self._stop is not None:
            self._reset('Scan cancelled.' if self._snapshot is not None else 'Scan cancelled. Drop a backup here to try again.')
            return
        if self._snapshot is not None:
            self._start_scan(self._snapshot)
            return
        path, _ = QFileDialog.getOpenFileName(
            self, f'Open {self.brand} BIOS backup', '', 'BIOS backups (*.bin *.rom *.fd *.bios *.dump *.bak);;All files (*)'
        )
        if path:
            self.scan_path(path)

    def scan_path(self, path):
        if self._snapshot is None:
            self._source_path = Path(path).resolve()
            self._start_scan(Path(path))

    def _start_scan(self, source):
        self._reset('Scanning loaded BIOS…' if self._snapshot is not None else 'Reading BIOS backup…')
        self.action.setText('Cancel scan')
        self.bar.show()
        self._stop = Event()
        self._messages = SimpleQueue()
        scan = self.scan_data if isinstance(source, bytes) else self.read_backup
        Thread(target=_scan_worker, args=(source, self._stop, self._messages, scan), daemon=True).start()
        self._timer.start()

    def _stop_scan(self):
        self._timer.stop()
        if self._stop is not None:
            self._stop.set()
            self._stop = None
        self._messages = None

    def _poll(self):
        while self._messages is not None:
            try:
                kind, value = self._messages.get_nowait()
            except Empty:
                return
            if kind == 'progress':
                self.status.setText(value)
            elif kind == 'error':
                self._reset(value)
            else:
                self._show_result(value)

    def _show_result(self, result):
        self._reset('No readable images found. This firmware layout may not be supported.')
        self.result = result
        model = result.model or f'{self.brand} · Model not identified'
        counts = Counter(picture.sha256 for picture in result.images)
        distinct = len(counts)
        self.subtitle.setText(
            f'{model}   /   {result.size / (1 << 20):g} MiB backup   /   '
            f'{len(result.images)} images  ·  {distinct} distinct'
        )
        self._notice()
        if not result.images:
            return
        self.hint.setText('Save writes a new copy for supported artwork volumes. The original stays unchanged.')
        seen = Counter()
        for row, picture in enumerate(result.images):
            digest = picture.sha256
            seen[digest] += 1
            if counts[digest] > 1:
                self._copies[row] = f'Copy {seen[digest]}/{counts[digest]}'
            self.choices.addItem(QListWidgetItem())
            self._update_item(row)
        self.pages.setCurrentWidget(self.gallery)
        self._refresh_counts()
        self._apply_filter(None)
        self.choices.setFocus()
        self.choices.scrollToTop()

    def _notice(self, message=''):
        warning = ' '.join(self.result.warnings) if self.result else ''
        self.notice.setText(' '.join(filter(None, (warning, message))))
        self.notice.setObjectName('use' if not warning and message.startswith('Image saved') else 'notice')
        self.notice.style().unpolish(self.notice)
        self.notice.style().polish(self.notice)
        self.notice.setVisible(bool(self.notice.text()))

    def _category(self, row):
        return self._labels.get(row, self.result.images[row].category)

    def _update_item(self, row):
        item = self.choices.item(row)
        original = self.result.images[row]
        title = self._labels.get(row, original.title)
        mark = '  *' if row in self._pictures or row in self._labels else ''
        item.setText(f'{row + 1:02d}   {title}{mark}\n{original.width} × {original.height}   ·   {original.format}')
        item.setIcon(_thumbnail(self._pictures.get(row, original)))
        note = f'Suggested use: {original.category} · {original.evidence}'
        if row in self._copies:
            note += f' · {self._copies[row]}'
        item.setToolTip(note)

    def _refresh_counts(self):
        counts = Counter(self._category(row) for row in range(len(self.result.images)))
        for category, button in self.filters.items():
            count = counts[category] if category else len(self.result.images)
            button.setText(f'{category or "All"}   {count}')
            button.setEnabled(count > 0)
            button.setMinimumWidth(button.sizeHint().width())
        with QSignalBlocker(self.more):
            self.more.clear()
            self.more.addItem('More types', None)
            for category in self.categories:
                if category not in self.quick_filters and counts[category]:
                    self.more.addItem(f'{category}   {counts[category]}', category)
            self.more.setEnabled(self.more.count() > 1)
        if self.logo_brands:
            groups = Counter(
                item.logo_brand for row, item in enumerate(self.result.images)
                if self._category(row) == 'Boot logo' and item.logo_brand
            )
            with QSignalBlocker(self.brand_filter):
                self.brand_filter.clear()
                self.brand_filter.addItem('Logo brand', None)
                for brand in self.logo_brands:
                    if groups[brand]:
                        self.brand_filter.addItem(f'{brand}   {groups[brand]}', brand)
                self.brand_filter.setVisible(bool(groups))

    @staticmethod
    def _select_filter(menu, value):
        with QSignalBlocker(menu):
            index = menu.findData(value) if value else 0
            menu.setCurrentIndex(max(0, index))
            menu.setProperty('filtered', index > 0)
            menu.style().unpolish(menu)
            menu.style().polish(menu)

    def _apply_filter(self, category, logo_brand=None):
        if not self.result or not self.result.images:
            return
        matches = [row for row, picture in enumerate(self.result.images)
                   if (category is None or self._category(row) == category)
                   and (not logo_brand or picture.logo_brand == logo_brand)]
        if not matches:
            return
        self._filter = category
        self._filter_brand = logo_brand
        for key, button in self.filters.items():
            button.setChecked(key == category)
        self._select_filter(self.more, category)
        if self.logo_brands:
            self._select_filter(self.brand_filter, logo_brand)
        self.count.setText(f'{category or "All images"}  ·  {len(matches)}')
        current = self.choices.currentRow()
        visible = set(matches)
        for row in range(self.choices.count()):
            self.choices.setRowHidden(row, row not in visible)
        if current not in visible:
            self.choices.setCurrentRow(matches[0])
        self.gallery.layout().activate()
        self.choices.scrollToItem(self.choices.currentItem())

    def _select(self, row):
        self._stop_animation()
        self.save_copy.setEnabled(bool(self._pictures))
        if not self.result or not 0 <= row < len(self.result.images):
            return
        self._notice()
        original = self.result.images[row]
        with QSignalBlocker(self.compare):
            self.compare.setChecked(False)
        self.compare.setVisible(row in self._pictures)
        animated = bool(original.gif and original.gif.animated)
        self.change.setEnabled(not animated)
        self.change.setText('GIF · view only' if animated else 'Change image…')
        self.change.setToolTip('Animated GIFs can be previewed or saved without changes.' if animated else
                               'Match the original format and size automatically. The BIOS is not modified.')
        self.undo.setEnabled(row in self._pictures or row in self._labels)
        with QSignalBlocker(self.role):
            self.role.setCurrentText(self._category(row))
        self.role_label.setText('Your label' if row in self._labels else 'Suggested use')
        self.reason.setText(f'Suggested: {original.category}' if row in self._labels else original.evidence)
        self._render()

    def _displayed(self, row):
        original = self.result.images[row]
        return original if self.compare.isChecked() else self._pictures.get(row, original)

    def _stop_animation(self):
        self._animation.stop()
        self._frames = ()
        self._frame_index = 0
        self.play.hide()

    def _toggle_animation(self):
        if not self._frames:
            return
        if self._animation.isActive():
            self._animation.stop()
            self.play.setText('Play GIF')
        else:
            self.play.setText('Pause GIF')
            self._animation.start(self._frames[self._frame_index][1])

    def _next_frame(self):
        if not self._frames:
            return
        self._frame_index = (self._frame_index + 1) % len(self._frames)
        frame, delay = self._frames[self._frame_index]
        self.canvas.display(_pixmap(frame), self.actual.isChecked())
        self._animation.start(delay)

    def _render(self):
        self._stop_animation()
        row = self.choices.currentRow()
        if not self.result or row < 0:
            return
        picture = self._displayed(row)
        edited = picture is not self.result.images[row]
        self.compare.setText('Show edit' if self.compare.isChecked() else 'Show original')
        if row in self._pictures:
            name = 'Edited preview' if edited else 'Original'
        else:
            name = self._labels.get(row, picture.title)
        if not edited and row in self._copies and row not in self._pictures:
            name += f'   ·   {self._copies[row]}'
        self.caption.setText(f'{row + 1:02d}   /   {name}')
        self.canvas.display(_pixmap(picture), self.actual.isChecked())
        size = f'{picture.width} × {picture.height}'
        depth = f' · {picture.bits}-bit' if picture.bits else ''
        img_type = picture.format + depth
        if self.match_bitmap and picture.format == 'BMP' and picture.palette_entries:
            img_type += f' · {picture.palette_entries} colors'
        if picture.gif:
            img_type = f'{picture.gif.version} · {picture.gif.colors}/{picture.palette_entries} colors'
        if picture.pcx:
            img_type += f' · {picture.pcx.colors}/{picture.palette_entries} colors'
        matched = edited or picture.gif or picture.pcx or (self.match_bitmap and picture.format in ('BMP', 'WEBP'))
        self.save.setText(f'Save {picture.format}…' if matched else 'Save image…')
        self.size_check.setVisible(edited and self.compare_sizes)
        if edited:
            width, height = picture.source_size
            self.details.setText(
                f'Auto-fit   /   {picture.source_format}  {width} × {height}   →   '
                f'{img_type}  {size}   /   {picture.size / 1024:.1f} KiB'
            )
            self.details.setStyleSheet('color: #73e7da; font-weight: 600;')
            self.details.setToolTip('Preview decoded from the converted image. No cropping or stretching.')
            if self.compare_sizes:
                original_size = self.result.images[row].size
                delta = picture.size - original_size
                if delta > 0:
                    note = f'Larger by {delta:,} bytes'
                elif delta < 0:
                    note = f'Smaller by {-delta:,} bytes'
                else:
                    note = 'Same file size'
                if picture.auto_contrast:
                    note += '  ·  Auto contrast'
                self.size_check.setText(
                    f'Original  {original_size:,} B   /   Edit  {picture.size:,} B   ·   {note}'
                )
                self.size_check.setStyleSheet('color: #ffca92;' if delta > 0 else 'color: #73e7da;')
        else:
            self.size_check.clear()
            self.details.setStyleSheet('')
            self.details.setToolTip('')
            info = f'{size}   /   {img_type}   /   {picture.size / 1024:.1f} KiB   /   {picture.compression}'
            if picture.gif and picture.gif.animated:
                self._frames = picture.gif.frames
                if self._frames:
                    info += f'   ·   {len(self._frames)} frames'
                    self.play.show()
                    self._toggle_animation()
                else:
                    info += '   ·   Animated GIF: first frame only'
                self.details.setToolTip('Save GIF preserves the entire original animation. Still formats use frame 1.')
            self.details.setText(info)

    def _changed(self, row):
        self._update_item(row)
        self._refresh_counts()
        # Keep the same entry selected when its new label leaves a filtered list.
        if self._category(row) == self._filter:
            self._apply_filter(self._filter, self._filter_brand)
        else:
            self._apply_filter(None)
        self._select(row)

    def _set_role(self, category):
        row = self.choices.currentRow()
        if not self.result or row < 0 or category not in self.categories:
            return
        if category == self.result.images[row].category:
            self._labels.pop(row, None)
        else:
            self._labels[row] = category
        self._changed(row)

    def _change_image(self):
        row = self.choices.currentRow()
        if not self.result or row < 0:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, 'Choose a replacement picture', '', 'Pictures (*.png *.bmp *.jpg *.jpeg *.gif *.ico *.webp *.pcx)'
        )
        if not path:
            return
        try:
            fitted = fit_replacement(path, self.result.images[row], auto_contrast=self.match_bitmap)
        except (ValueError, OSError) as exc:
            self._notice(str(exc) if isinstance(exc, ValueError) else 'Cannot open this picture.')
            return
        used = sum(item.memory for key, item in self._pictures.items() if key != row)
        if used + fitted.memory > _MAX_EDITS:
            self._notice('Edit memory is full. Save and undo another edit first.')
            return
        self._pictures[row] = fitted
        self._update_item(row)
        self._select(row)

    def _undo(self):
        row = self.choices.currentRow()
        if not self.result or row < 0:
            return
        self._pictures.pop(row, None)
        self._labels.pop(row, None)
        self._changed(row)

    def _save_copy(self):
        if not self.result or not self._pictures:
            return
        source = self._source_path
        suggested = source.with_name(source.stem + '_logo' + source.suffix) if source else 'firmware_logo.bin'
        try:
            data = self._snapshot
            if data is None:
                if source is None or source.stat().st_size != self.result.size:
                    raise ValueError('Source changed. Scan the backup again.')
                with source.open('rb') as stream:
                    data = stream.read(min(self.result.size, MAX_INPUT) + 1)
            output = prepare_artwork_copy(data, self.result, self._pictures)
            path, _ = QFileDialog.getSaveFileName(self, 'Save edited firmware as', str(suggested),
                                                  'Firmware copy (*.bin *.rom *.fv *.fd);;All files (*)')
            if not path:
                return
            write_new_artwork_copy(output, path)
        except FileExistsError:
            self._notice('File already exists. Choose a new filename.')
        except (ValueError, OSError) as exc:
            self._notice(str(exc))
        else:
            self._notice(f'Edited copy saved: {path}')

    def _save_image(self):
        row = self.choices.currentRow()
        if not self.result or row < 0:
            return
        picture = self._displayed(row)
        category = self._category(row)
        formats = _save_formats(picture, self.brand == 'HP' and category == 'Boot logo',
                                match_bitmap=self.match_bitmap)
        preferred = next(iter(formats))
        stem = category.lower().replace(' ', '-')
        prefix = self.brand.lower()
        if self.logo_brands and category == 'Boot logo':
            brand = self.result.images[row].logo_brand
            if brand in self.logo_brands:
                prefix = brand.lower().replace(' ', '-')
            stem += f'-{picture.width}x{picture.height}'
        path, selected = QFileDialog.getSaveFileName(
            self, 'Save displayed image as a new file', f'{prefix}-{row + 1:02d}-{stem}',
            ';;'.join(formats),
            selectedFilter=preferred, options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        destination = Path(path)
        if not destination.suffix:
            destination = destination.with_suffix(formats.get(selected, formats[preferred]))
        elif self.brand in ('Lenovo', 'Dell', 'ASUS', 'Acer', 'Surface'):
            suffix = formats.get(selected, formats[preferred])
            allowed = ('.jpg', '.jpeg') if suffix == '.jpg' else (suffix,)
            if destination.suffix.lower() not in allowed:
                self._notice('Choose a filename matching the selected image format.')
                return
        try:
            length = export_picture(picture, destination, hp_jpeg=selected == _HP_JPEG,
                                    match_bitmap=self.match_bitmap)
        except FileExistsError:
            self._notice('File already exists. Choose a new filename.')
        except ValueError as exc:
            self._notice(str(exc))
        except OSError:
            self._notice('Could not save this image. Choose a writable folder and a new filename.')
        else:
            self._notice(f'Image saved  ·  {length / 1024:.1f} KiB. The BIOS was not modified.')

    def _scale(self, actual):
        self.actual.setText('Fit to window' if actual else 'Actual size')
        self.canvas.display(self.canvas.original, actual)

    @staticmethod
    def _local_path(event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            return urls[0].toLocalFile()
        return None

    def dragEnterEvent(self, event):
        if self._local_path(event) and event.possibleActions() & Qt.DropAction.CopyAction:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dropEvent(self, event):
        path = self._local_path(event)
        if path and event.possibleActions() & Qt.DropAction.CopyAction:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.scan_path(path)

    def done(self, result):
        self._stop_animation()
        self._stop_scan()
        super().done(result)


class GenericLogoPreview(_LogoPreview):
    brand = 'Generic'
    categories = GenericArtworkScanner.categories
    quick_filters = ('Boot logo',)

    @staticmethod
    def scan_data(data, *, cancelled, progress):
        return GenericArtworkScanner(cancelled, progress).scan(data)

    @staticmethod
    def read_backup(path, *, cancelled, progress):
        return GenericArtworkScanner(cancelled, progress).scan_file(path)


class HPLogoPreview(_LogoPreview):
    brand = 'HP'
    categories = HP_CATEGORIES
    quick_filters = ('Boot logo', 'Battery', 'Charging')
    scan_data = staticmethod(scan_hp_logos)
    read_backup = staticmethod(scan_file)


class LenovoLogoPreview(_LogoPreview):
    brand = 'Lenovo'
    categories = LENOVO_CATEGORIES
    quick_filters = ('Boot logo', 'Battery', 'Temperature', 'Lock warning')
    compare_sizes = True
    scan_data = staticmethod(scan_lenovo_logos)
    read_backup = staticmethod(scan_lenovo_file)


class DellLogoPreview(_LogoPreview):
    brand = 'Dell'
    categories = DELL_CATEGORIES
    quick_filters = ('Boot logo', 'Battery', 'Adapter', 'Diagnostics')
    match_bitmap = True
    compare_sizes = True
    scan_data = staticmethod(scan_dell_logos)
    read_backup = staticmethod(scan_dell_file)


class ASUSLogoPreview(_LogoPreview):
    brand = 'ASUS'
    categories = ASUS_CATEGORIES
    quick_filters = ('Boot logo', 'Battery', 'Charging', 'Animated GIF')
    match_bitmap = True
    compare_sizes = True
    scan_data = staticmethod(scan_asus_logos)
    read_backup = staticmethod(scan_asus_file)


class AcerLogoPreview(_LogoPreview):
    brand = 'Acer'
    categories = ACER_CATEGORIES
    logo_brands = LOGO_BRANDS
    quick_filters = ('Boot logo', 'Battery', 'Charging', 'Animated GIF')
    match_bitmap = True
    compare_sizes = True
    scan_data = staticmethod(scan_acer_logos)
    read_backup = staticmethod(scan_acer_file)


class SurfaceLogoPreview(_LogoPreview):
    brand = 'Surface'
    categories = SURFACE_CATEGORIES
    quick_filters = ('Boot logo', 'Battery', 'Temperature', 'Warning')
    match_bitmap = True
    compare_sizes = True
    scan_data = staticmethod(scan_surface_logos)
    read_backup = staticmethod(scan_surface_file)


if __name__ == '__main__':
    app = QApplication(sys.argv[:1])
    args = sys.argv[1:]
    modes = {'--hp': HPLogoPreview, '--lenovo': LenovoLogoPreview,
             '--dell': DellLogoPreview, '--asus': ASUSLogoPreview, '--acer': AcerLogoPreview,
             '--surface': SurfaceLogoPreview}
    dialog_type = modes[args.pop(0)] if args and args[0] in modes else HPLogoPreview
    preview = dialog_type(path=args[0] if args else None)
    preview.show()
    sys.exit(app.exec())
