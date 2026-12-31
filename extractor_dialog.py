"""
extractor_dialog.py
====================
A reusable, glossy drag-and-drop file selection popup dialog.
Used by both Universal Extractor, Dell PFS Extractor, and BIOS RG .EXE buttons.
Clean, professional interface with robust drag-and-drop support on Windows.
"""

import os
from queue import Empty, SimpleQueue
from tempfile import TemporaryDirectory
from threading import Event, Thread
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QWidget, QGraphicsDropShadowEffect, QSizePolicy, QFileDialog, QProgressBar
)
from PySide6.QtCore import Qt, QMimeData, Signal, QTimer, QSize
from PySide6.QtGui import (
    QDragEnterEvent, QDragMoveEvent, QDropEvent, QColor, QFont,
    QPainter, QPen, QBrush, QPainterPath, QLinearGradient, QIcon, QPixmap
)


def _format_size(size_bytes: int) -> str:
    """Formats bytes into human readable KB/MB string."""
    if not size_bytes or size_bytes <= 0:
        return "0 B"
    for unit in ["B", "KB", "MB", "GB"]:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} TB"


class DropZone(QLabel):
    """A glossy, animated drag-and-drop zone widget with robust Windows drag support."""
    
    file_dropped = Signal(str)
    clicked_browse = Signal()
    
    def __init__(self, accepted_exts=None, parent=None):
        super().__init__(parent)
        self._accepted_exts = accepted_exts or []
        self._is_hovering_drag = False
        self._is_hovering_mouse = False
        self._is_loaded = False
        
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._reset_text()
        
    def _reset_text(self):
        self._is_loaded = False
        ext_hint = " / ".join(f"*.{e.lstrip('.')}" for e in self._accepted_exts) if self._accepted_exts else "Any file"
        self.setText(
            f"<div style='text-align:center; line-height:2.0;'>"
            f"<span style='font-size:15px; font-weight:900; letter-spacing:2px; color:#00f3ff;'>DROP FILE HERE</span><br>"
            f"<span style='font-size:12px; color:#94a3b8; margin-top:6px; display:block;'>or click to browse</span><br>"
            f"<span style='font-size:10px; color:#64748b;'>{ext_hint}</span>"
            f"</div>"
        )

    def set_file_loaded(self, filename: str, size_str: str):
        self._is_loaded = True
        sz_text = f" ({size_str})" if size_str else ""
        self.setText(
            f"<div style='text-align:center; line-height:2.0;'>"
            f"<span style='font-size:14px; font-weight:900; letter-spacing:1.5px; color:#38bdf8;'>FILE LOADED</span><br>"
            f"<span style='font-size:13px; font-weight:700; color:#f1f5f9;'>{filename}</span>"
            f"<span style='font-size:11px; color:#94a3b8;'>{sz_text}</span><br>"
            f"<span style='font-size:10px; color:#64748b; margin-top:6px; display:block;'>Click or drop another file to replace</span>"
            f"</div>"
        )
        self.update()

    def _extract_file_path(self, mime_data) -> str:
        if mime_data.hasUrls():
            urls = mime_data.urls()
            if urls:
                return os.path.normpath(urls[0].toLocalFile())
        if mime_data.hasText():
            raw = mime_data.text().strip()
            if raw.startswith("file:///"):
                from urllib.request import url2pathname
                raw = url2pathname(raw[8:])
            raw = os.path.normpath(raw)
            if os.path.exists(raw):
                return raw
        return ""

    def dragEnterEvent(self, event: QDragEnterEvent):
        path = self._extract_file_path(event.mimeData())
        if path and (not self._accepted_exts or any(path.lower().endswith(e) for e in self._accepted_exts)):
            self._is_hovering_drag = True
            self.update()
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent):
        path = self._extract_file_path(event.mimeData())
        if path and (not self._accepted_exts or any(path.lower().endswith(e) for e in self._accepted_exts)):
            event.acceptProposedAction()
        else:
            event.ignore()
        
    def dragLeaveEvent(self, event):
        self._is_hovering_drag = False
        self.update()
        
    def dropEvent(self, event: QDropEvent):
        self._is_hovering_drag = False
        self.update()
        path = self._extract_file_path(event.mimeData())
        if path and (not self._accepted_exts or any(path.lower().endswith(e) for e in self._accepted_exts)):
            event.acceptProposedAction()
            self.file_dropped.emit(path)
            
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked_browse.emit()
            
    def enterEvent(self, event):
        self._is_hovering_mouse = True
        self.update()
        
    def leaveEvent(self, event):
        self._is_hovering_mouse = False
        self.update()
        
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        rect = self.rect().adjusted(4, 4, -4, -4)
        radius = 16
        
        # Background gradient
        grad = QLinearGradient(0, 0, 0, rect.height())
        if self._is_hovering_drag:
            grad.setColorAt(0, QColor(0, 200, 255, 60))
            grad.setColorAt(1, QColor(0, 100, 180, 30))
            border_color = QColor(0, 243, 255, 220)
            border_width = 2.5
        elif self._is_loaded:
            grad.setColorAt(0, QColor(14, 165, 233, 30))
            grad.setColorAt(1, QColor(10, 20, 35, 120))
            border_color = QColor(56, 189, 248, 180)
            border_width = 1.8
        elif self._is_hovering_mouse:
            grad.setColorAt(0, QColor(0, 243, 255, 25))
            grad.setColorAt(1, QColor(0, 50, 80, 15))
            border_color = QColor(0, 243, 255, 160)
            border_width = 1.5
        else:
            grad.setColorAt(0, QColor(20, 25, 45, 120))
            grad.setColorAt(1, QColor(10, 12, 25, 80))
            border_color = QColor(0, 243, 255, 80)
            border_width = 1.5
            
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        
        # Fill
        painter.fillPath(path, QBrush(grad))
        
        # Dashed border
        pen = QPen(border_color, border_width, Qt.PenStyle.DashLine)
        pen.setDashPattern([6, 4])
        painter.setPen(pen)
        painter.drawPath(path)
        
        # Glossy top highlight
        gloss = QPainterPath()
        gloss.addRoundedRect(rect.adjusted(8, 8, -8, rect.height() // 2 * -1), radius - 4, radius - 4)
        painter.fillPath(gloss, QBrush(QColor(255, 255, 255, 18)))
        
        painter.end()
        
        # Draw text on top
        super().paintEvent(event)


class CloseCrossButton(QPushButton):
    """Vector-drawn cross button with zero font dependencies."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(30, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Close")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_hover = self.underMouse()
        bg_color = QColor("#e03131") if is_hover else QColor("#252a2f")
        border_color = QColor("#ff4d4f") if is_hover else QColor("#4a5568")
        cross_color = QColor("#ffffff") if is_hover else QColor("#e2e8f0")
        painter.setBrush(QBrush(bg_color))
        painter.setPen(QPen(border_color, 1))
        painter.drawEllipse(1, 1, 28, 28)
        pen = QPen(cross_color, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(10, 10, 20, 20)
        painter.drawLine(10, 20, 20, 10)
        painter.end()


class ExtractorDropDialog(QDialog):
    """
    A glossy, reusable drag-and-drop popup for file extraction operations.
    """
    
    def __init__(self, title="File Extractor", subtitle="", accepted_exts=None, initial_file=None, initial_dir=None, parent=None):
        super().__init__(parent)
        self.selected_file = None
        self._title = title
        self._subtitle = subtitle
        self._accepted_exts = accepted_exts or []
        self._initial_file = initial_file
        self._initial_dir = initial_dir
        
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.setMinimumSize(500, 390)
        self.setAcceptDrops(True)
        
        self._setup_ui()
        self._apply_shadow()

        # Pre-load initial file if provided
        if self._initial_file and os.path.exists(self._initial_file):
            self._on_file_received(self._initial_file)
        
    def _setup_ui(self):
        # Outer layout on transparent background
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        
        # Main container card
        card = QWidget()
        card.setObjectName("ExtractorCard")
        card.setStyleSheet("""
            QWidget#ExtractorCard {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #161928,
                    stop:0.4 #0f1120,
                    stop:1 #090b14);
                border-radius: 20px;
                border: 1px solid #1f2840;
            }
        """)
        
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 24, 28, 24)
        card_layout.setSpacing(14)
        
        # ── HEADER ──
        header = QHBoxLayout()
        
        icon_title = QVBoxLayout()
        icon_title.setSpacing(4)
        
        title_row = QHBoxLayout()
        title_lbl = QLabel(self._title)
        title_lbl.setStyleSheet("""
            color: #00f3ff;
            font-size: 16px;
            font-weight: 800;
            letter-spacing: 1.5px;
            font-family: 'Segoe UI', sans-serif;
        """)
        title_row.addWidget(title_lbl)
        title_row.addStretch()
        icon_title.addLayout(title_row)
        
        if self._subtitle:
            sub_lbl = QLabel(self._subtitle)
            sub_lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
            sub_lbl.setWordWrap(True)
            icon_title.addWidget(sub_lbl)
            
        header.addLayout(icon_title)
        
        # Close button
        close_btn = CloseCrossButton(self)
        close_btn.clicked.connect(self.reject)
        header.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        card_layout.addLayout(header)
        
        # Divider
        divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background: #1f2840;")
        card_layout.addWidget(divider)
        
        # ── DROP ZONE ──
        self.drop_zone = DropZone(accepted_exts=self._accepted_exts)
        self.drop_zone.file_dropped.connect(self._on_file_received)
        self.drop_zone.clicked_browse.connect(self._browse_file)
        self._add_source_options(card_layout)
        card_layout.addWidget(self.drop_zone)
        
        # ── SELECTED FILE LABEL ──
        self.file_lbl = QLabel("No file selected")
        self.file_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.file_lbl.setStyleSheet("""
            QLabel {
                color: #64748b;
                font-size: 11px;
                padding: 10px 14px;
                background: #0a0c18;
                border-radius: 8px;
                border: 1px solid #1a1e30;
            }
            QLabel:hover {
                border-color: #38bdf8;
                color: #94a3b8;
            }
        """)
        self.file_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.file_lbl.setWordWrap(True)
        self.file_lbl.mousePressEvent = lambda e: self._browse_file() if e.button() == Qt.MouseButton.LeftButton else None
        card_layout.addWidget(self.file_lbl)
        
        # ── BOTTOM BUTTONS ──
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)
        
        cancel_btn = QPushButton("CANCEL")
        cancel_btn.setFixedHeight(42)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet("""
            QPushButton {
                background: #1e293b;
                color: #94a3b8;
                border: 1px solid #334155;
                border-radius: 8px;
                font-size: 12px;
                font-weight: 700;
                letter-spacing: 1px;
                padding: 0 22px;
            }
            QPushButton:hover {
                background: #334155;
                color: #ffffff;
            }
        """)
        cancel_btn.clicked.connect(self.reject)
        
        self.extract_btn = QPushButton("EXTRACT")
        self.extract_btn.setFixedHeight(42)
        self.extract_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.extract_btn.setEnabled(False)
        self._apply_extract_btn_style(enabled=False)
        self.extract_btn.clicked.connect(self.accept)
        
        btn_row.addWidget(cancel_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.extract_btn)
        card_layout.addLayout(btn_row)
        
        outer.addWidget(card)

    def _add_source_options(self, layout):
        """Optional source controls for specialized extractors."""
        
    def _apply_shadow(self):
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(40)
        shadow.setColor(QColor(0, 200, 255, 80))
        shadow.setOffset(0, 0)
        self.setGraphicsEffect(shadow)

    def _apply_extract_btn_style(self, enabled: bool):
        if enabled:
            self.extract_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                        stop:0 #38bdf8, stop:0.5 #0ea5e9, stop:1 #0284c7);
                    color: #041018;
                    border: 1px solid #7dd3fc;
                    border-radius: 8px;
                    font-size: 13px;
                    font-weight: 900;
                    letter-spacing: 1.5px;
                    padding: 0 28px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                        stop:0 #7dd3fc, stop:0.5 #38bdf8, stop:1 #0ea5e9);
                    color: #000000;
                    border-color: #bae6fd;
                }
                QPushButton:pressed {
                    background: #0369a1;
                }
            """)
        else:
            self.extract_btn.setStyleSheet("""
                QPushButton {
                    background: #161e2e;
                    color: #475569;
                    border: 1px solid #1e293b;
                    border-radius: 8px;
                    font-size: 13px;
                    font-weight: 900;
                    letter-spacing: 1.5px;
                    padding: 0 28px;
                }
            """)
        
    def _on_file_received(self, path: str):
        if not path:
            return
        clean_path = os.path.normpath(path)
        if not os.path.exists(clean_path):
            return
            
        self.selected_file = clean_path
        name = os.path.basename(clean_path)
        
        # Calculate file size
        try:
            sz_bytes = os.path.getsize(clean_path)
            sz_str = _format_size(sz_bytes)
        except Exception:
            sz_str = ""

        # Update DropZone text
        self.drop_zone.set_file_loaded(name, sz_str)

        # Update Selected File Label with bright cyan highlight
        display_text = f"Selected: {name}  [{sz_str}]" if sz_str else f"Selected: {name}"
        self.file_lbl.setText(display_text)
        self.file_lbl.setStyleSheet("""
            QLabel {
                color: #00f3ff;
                font-size: 12px;
                font-weight: 800;
                padding: 10px 14px;
                background: #0b1525;
                border-radius: 8px;
                border: 2px solid #38bdf8;
            }
        """)

        # Enable & Apply Bright Light Blue Highlight to EXTRACT Button
        self.extract_btn.setEnabled(True)
        self._apply_extract_btn_style(enabled=True)
        self.extract_btn.setFocus()
        self.extract_btn.setDefault(True)
        
    def _browse_file(self):
        ext_filter = ""
        if self._accepted_exts:
            ext_str = " ".join(f"*{e}" for e in self._accepted_exts)
            ext_filter = f"Supported Files ({ext_str});;All Files (*)"
        else:
            ext_filter = "All Files (*)"
            
        start_dir = getattr(self, "_initial_dir", "") or (os.path.dirname(self._initial_file) if getattr(self, "_initial_file", None) else "") or ""
        path, _ = QFileDialog.getOpenFileName(self, "Select File", start_dir, ext_filter)
        if path:
            self._on_file_received(path)

    # Window-level drag and drop support
    def dragEnterEvent(self, event: QDragEnterEvent):
        path = self.drop_zone._extract_file_path(event.mimeData())
        if path and (not self._accepted_exts or any(path.lower().endswith(e) for e in self._accepted_exts)):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent):
        path = self.drop_zone._extract_file_path(event.mimeData())
        if path and (not self._accepted_exts or any(path.lower().endswith(e) for e in self._accepted_exts)):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent):
        path = self.drop_zone._extract_file_path(event.mimeData())
        if path and (not self._accepted_exts or any(path.lower().endswith(e) for e in self._accepted_exts)):
            event.acceptProposedAction()
            self._on_file_received(path)
            
    # Allow dragging the window by clicking the card background
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            
    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and hasattr(self, '_drag_pos'):
            self.move(event.globalPosition().toPoint() - self._drag_pos)


def _fetch_bios(provider, brand, identity, stop, messages, saved=None):
    """No Qt objects on the worker. The result owns its private workspace."""
    workspace = None
    try:
        if saved is not None:
            board, package = saved
        else:
            board, _, packages = provider.search(identity, stop.is_set)
            # Latest is opt-in and must never fall back to a superseded release.
            if not packages or packages[0].older:
                raise ValueError(f'No supported current BIOS from {brand}. Choose a version in Download {brand} BIOS.')
            package = packages[0]
            version = package.version or package.number
            messages.put(('status', f'{brand} {board}  ·  {version}  ·  {package.size / 1048576:.1f} MiB'))
        if stop.is_set():
            return
        from model_bios_download import BRANDS, receive
        workspace = TemporaryDirectory(prefix=f'r1-{brand.lower()}-rg-', ignore_cleanup_errors=True)
        if saved is not None:
            from hp_bios_cache import verified_copy
            path = verified_copy(saved, workspace.name, stop.is_set, brand=brand)
        elif brand in BRANDS:
            path, package = receive(package, workspace.name, stop.is_set,
                                    lambda value: messages.put(('progress', value)))
        else:
            path = provider.download(package, workspace.name, stop.is_set,
                                     lambda value: messages.put(('progress', value)))
        if not stop.is_set():
            messages.put(('ready', (workspace, path, package, board, saved is not None)))
            workspace = None
    except Exception as error:
        messages.put(('error', str(error)))
    finally:
        if workspace is not None:
            workspace.cleanup()


class HpRgExtractorDialog(ExtractorDropDialog):
    """Local EXE, saved library selection or an explicitly requested latest OEM release."""

    def __init__(self, parent, initial_dir, *, brand='HP'):
        from hp_bios_download import provider_for
        from hp_bios_dialog import BiosLibraryPane

        self.brand = brand
        self.model_download = brand in ('ASUS', 'Acer')
        self.provider = provider_for(brand)
        self._library_source = parent._bios_dmi_source if parent._bios_available(brand) else None
        self._library_busy = False
        self._tabs = None
        identity = None
        model = ''
        error = ''
        if self._library_source is not None:
            info = self._library_source[1]
            try:
                identity = self.provider.from_dmi(info)
                model = (info.get('Details') or {}).get('System Model')
                if not isinstance(model, str) or model.strip().upper() in ('N/A', 'UNKNOWN', '?'):
                    model = ''
            except ValueError as exc:
                error = str(exc)
        self._stop = None
        self.auto_source = None
        self.auto_workspace = None
        self.auto_package = None
        self._saved_summary = ''
        self._identity_error = error
        title = f'{brand.upper()} BIOS PACKAGE' if self.model_download else 'BIOS RG .EXE EXTRACTOR'
        subtitle = ('Choose a version in the library, load the latest or use a local file.'
                    if identity else 'Select a local package or run Extract DMI to use the library.')
        super().__init__(title=title, subtitle=subtitle,
                         accepted_exts=['.exe'], initial_dir=initial_dir, parent=parent)
        self.library = BiosLibraryPane(self, identity, self._library_current, brand=brand,
                                       model=model, error=error)
        self.library.downloading.connect(self._library_transfer)
        self.library.package_saved.connect(self._use_library_package)
        self.library.invalidated.connect(self.reject)
        self._arrange_sources()
        self._timer = QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._poll)
        self.finished.connect(self._finished)
        self._idle()
        self.saved_btn.setVisible(self._saved_choice() is not None)
        # Do not focus a download action when the menu opens this dialog.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _saved_choice(self):
        from hp_bios_cache import saved_selection
        if self._library_current() and self.library.identity is not None:
            try:
                return saved_selection(self.library.identity, brand=self.brand)
            except (ValueError, OSError):
                return None

    def _use_saved_choice(self):
        selection = self._saved_choice()
        if selection is None:
            self.saved_btn.hide()
            self._message('Saved version unavailable. Choose a file or a library version.', '#ffad91')
            return
        self._start_load(selection=selection)

    def _arrange_sources(self):
        from PySide6.QtWidgets import QBoxLayout, QTabWidget

        screen = self.screen().availableGeometry()
        outer = self.layout()
        card = outer.itemAt(0).widget()
        outer.setSpacing(14)
        if screen.height() < 620:
            outer.setContentsMargins(12, 12, 12, 12)
            card.layout().setContentsMargins(20, 16, 20, 16)
            card.layout().setSpacing(9)
            self.auto_btn.setMinimumHeight(64)
            self.drop_zone.setMinimumHeight(90)
        if screen.width() >= 940:
            outer.setDirection(QBoxLayout.Direction.LeftToRight)
            outer.insertWidget(0, self.library, 5)
            outer.setStretch(1, 4)
            width = 1140
        else:
            # Keep both sources reachable on small or heavily scaled displays.
            outer.removeWidget(card)
            self._tabs = QTabWidget()
            self._tabs.setStyleSheet(
                'QTabWidget::pane { border: none; }'
                'QTabBar::tab { background: #19283b; color: #bfd1de; padding: 8px 18px; }'
                'QTabBar::tab:selected { background: #164650; color: #93f8e5; }')
            self._tabs.addTab(self.library, 'Download BIOS')
            self._tabs.addTab(card, 'BIOS package' if self.model_download else 'Extractor')
            self._tabs.setCurrentIndex(1)
            outer.addWidget(self._tabs)
            width = 665
        self.resize(min(width, screen.width() - 16), min(580, screen.height() - 16))

    def _library_current(self):
        win = self.parent()
        return (self._library_source is not None and win._bios_dmi_source is self._library_source
                and win._bios_available(self.brand))

    def _library_transfer(self, busy):
        # Only one source may replace the selected package at a time.
        self._library_busy = busy
        if busy:
            self._auto_was_enabled = self.auto_btn.isEnabled()
        self.auto_btn.setEnabled(not busy and self._auto_was_enabled and self._library_current())
        self.saved_btn.setEnabled(not busy and self._library_current())
        self.drop_zone.setEnabled(not busy)
        self.file_lbl.setEnabled(not busy)
        self.setAcceptDrops(not busy)
        ready = not busy and bool(self.selected_file)
        self.extract_btn.setEnabled(ready)
        self._apply_extract_btn_style(ready)

    def _use_library_package(self, board, package):
        if not self._library_current():
            self.reject()
            return
        # Pin the published selection, not the newest release or another cache entry.
        self.auto_btn.setEnabled(True)
        self.saved_btn.show()
        self._start_load(selection=(board, package))

    def showEvent(self, event):
        super().showEvent(event)
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event):
        # Opening with Return must not activate the first (or default) button.
        if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            widget = self.focusWidget()
            if isinstance(widget, QPushButton) and widget.isEnabled() and not event.isAutoRepeat():
                widget.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def _add_source_options(self, layout):
        self.drop_zone.setMinimumHeight(116)
        block = QVBoxLayout()
        block.setSpacing(7)
        self.auto_btn = QPushButton('Load Latest')
        self.auto_btn.setAutoDefault(False)
        self.auto_btn.setDefault(False)
        self.auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_btn.setMinimumHeight(84)
        self.auto_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        icon = QPixmap()
        icon.loadFromData(b'''<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 32 32">
            <path d="M16 3v16m-7-7 7 7 7-7M4 20v5q0 3 3 3h18q3 0 3-3v-5"
                  fill="none" stroke="#052332" stroke-width="2.7" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>''', 'SVG')
        self._download_icon = QIcon(icon)
        self.auto_btn.setIconSize(QSize(26, 26))
        self.auto_btn.setIcon(self._download_icon)
        self.auto_btn.setStyleSheet('''
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #56f3dd, stop:1 #36bdf9);
                color: #052332; border: 2px solid #78eafa; border-radius: 13px;
                font-family: 'Segoe UI'; font-size: 18px; font-weight: 800; letter-spacing: 1px;
            }
            QPushButton:hover { background: #80f5f0; border-color: #c0fffb; }
            QPushButton:focus { border-color: white; }
            QPushButton:pressed { background: #28bcd0; }
            QPushButton:disabled { background: #132b3b; color: #96c7d7; border-color: #28536b; }
        ''')
        self.auto_btn.clicked.connect(self._toggle_auto)
        block.addWidget(self.auto_btn)
        self.saved_btn = QPushButton('Use saved version')
        self.saved_btn.setAutoDefault(False)
        self.saved_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.saved_btn.setStyleSheet('QPushButton {color: #9be8ef; background: #182536; padding: 4px; border-radius: 4px;}')
        self.saved_btn.clicked.connect(self._use_saved_choice)
        block.addWidget(self.saved_btn)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        block.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(5)
        self.bar.setStyleSheet('''
            QProgressBar { background: #203144; border: none; border-radius: 2px; }
            QProgressBar::chunk { background: #22d3ee; border-radius: 2px; }
        ''')
        self.bar.hide()
        block.addWidget(self.bar)
        layout.addLayout(block)

        divider = QHBoxLayout()
        divider.setSpacing(12)
        for side in ('left', 'right'):
            line = QWidget()
            line.setFixedHeight(1)
            line.setStyleSheet('background: #28354a;')
            divider.addWidget(line, 1)
            if side == 'left':
                manual = QLabel('OR USE A LOCAL FILE')
                manual.setStyleSheet('color: #91a4bd; font-size: 10px; font-weight: 700; letter-spacing: 1px;')
                divider.addWidget(manual)
        layout.addLayout(divider)

    def _message(self, text, color='#a6b9ce'):
        self.status.setStyleSheet(f'color: {color}; font-size: 12px; background: transparent;')
        self.status.setText(text)

    def _idle(self):
        available = self._library_current()
        self.auto_btn.setEnabled(available)
        self.auto_btn.setText('Load Latest')
        self.auto_btn.setIcon(self._download_icon)
        if available and self._identity_error:
            self._message(self._identity_error, '#ffad91')
        elif self._saved_summary and self._current():
            self._message(self._saved_summary, '#63e7bd')
        else:
            self._message(f'Downloads and verifies the latest official {self.brand} BIOS.' if available else
                          'Load Latest requires valid DMI information for this backup.')

    def _current(self):
        win = self.parent()
        return win._bios_available(self.brand) and win._bios_dmi_source is self.auto_source

    def _stop_job(self):
        if self._stop is not None:
            self._stop.set()
            self._stop = None
            self._timer.stop()
            self.library.setEnabled(True)
            self._messages = None
            self.bar.hide()
            self.auto_btn.setText('Load Latest')
            self.saved_btn.setEnabled(self._library_current())
            self.auto_btn.setIcon(self._download_icon)
            self.extract_btn.setEnabled(bool(self.selected_file))
            self._apply_extract_btn_style(bool(self.selected_file))

    def _finished(self, result):
        self.library.cancel()
        self._stop_job()
        if result != QDialog.Accepted and self.auto_workspace:
            self.auto_workspace.cleanup()
            self.auto_workspace = None

    def _toggle_auto(self):
        if self._stop is not None:
            self._stop_job()
            self._idle()
            return
        self._start_load()

    def _start_load(self, *, selection=None):
        if self._library_busy or self._stop is not None:
            return
        if self.auto_workspace and not self._current():
            self._message('Target changed. Reopen the extractor.', '#ffad91')
            return
        if not self._library_current() or self.library.identity is None:
            self._idle()
            return
        source = self._library_source
        saved = selection
        try:
            identity = self.provider.from_dmi(source[1])
            if identity != self.library.identity:
                raise ValueError('Target changed. Reopen the extractor.')
        except (ValueError, OSError) as error:
            self._message(str(error), '#ffad91')
            return
        self.auto_source = source
        self.library.setEnabled(False)
        self._messages = SimpleQueue()
        self._stop = Event()
        self.auto_btn.setIcon(QIcon())
        self.auto_btn.setEnabled(True)
        self.auto_btn.setText('Stop loading')
        self.saved_btn.setEnabled(False)
        self.extract_btn.setEnabled(False)
        self._apply_extract_btn_style(False)
        self._message(f'Checking your saved {self.brand} BIOS…' if saved else f'Checking the {self.brand} catalog…')
        self.bar.setRange(0, 0)
        self.bar.show()
        self._timer.start()
        Thread(target=_fetch_bios,
               args=(self.provider, self.brand, identity, self._stop, self._messages, saved),
               name=f'r1-{self.brand.lower()}-auto-load', daemon=True).start()

    def _poll(self):
        if not self._current():
            self._stop_job()
            self._idle()
            return
        while self._stop is not None:
            try:
                kind, value = self._messages.get_nowait()
            except Empty:
                return
            if kind == 'status':
                self._release = value
                self._message(f'{value}\nDownloading from {self.brand}…')
            elif kind == 'progress':
                self.bar.setRange(0, 100)
                self.bar.setValue(value)
                verify = 'Checking downloaded package…' if self.model_download else f'Verifying file and {self.brand} signature…'
                stage = f'Downloading  {value}%' if value < 100 else verify
                self._message(f'{self._release}\n{stage}')
            elif kind == 'error':
                self._stop_job()
                self._message(value, '#ffad91')
            elif kind == 'exported':
                self._stop_job()
                self._message(f'Saved a copy: {value}', '#63e7bd')
            elif kind == 'ready':
                self._stop_job()
                workspace, path, package, board, from_cache = value
                if not path.is_file():
                    workspace.cleanup()
                    self._message('Package unavailable. Select the package again.', '#ffad91')
                    return
                if self.auto_workspace:
                    self.auto_workspace.cleanup()
                self.auto_workspace = workspace
                self.auto_package = package
                super()._on_file_received(str(path))
                if self._tabs is not None:
                    self._tabs.setCurrentIndex(1)
                if self.model_download:
                    self.extract_btn.setText('SAVE COPY')
                    self.extract_btn.setToolTip('Copy the original package without executing it.')
                    prefix = 'Saved' if from_cache else 'Current'
                    summary = f'{prefix} {self.brand} BIOS {package.version}  ·  {package.assurance}'
                    self._saved_summary = summary if from_cache else ''
                    self._idle()
                    self._message(summary, '#63e7bd')
                    if not from_cache:
                        self.auto_btn.setText(f'{self.brand.upper()} BIOS LOADED')
                        self.auto_btn.setEnabled(False)
                    return
                if from_cache:
                    version = package.version or package.number
                    ids = board.split(' / ')
                    label = 'Machine Type' if self.brand == 'Lenovo' else 'System ID'
                    target = f'{label} {board}' if len(ids) == 1 else f'{len(ids)} matching {label}s'
                    self._saved_summary = f'Saved {self.brand} BIOS  ·  {version}  ·  {target}  ·  Verified'
                    self._idle()
                    return
                self._saved_summary = ''
                self.auto_btn.setIcon(QIcon())
                self.auto_btn.setText(f'{self.brand.upper()} BIOS LOADED')
                self.auto_btn.setEnabled(False)
                self._message(f'{self.brand} {board}  ·  {package.version or package.number}\nVerified  ·  {package.date}', '#63e7bd')

    def _on_file_received(self, path):
        if self._library_busy or not path or not os.path.isfile(path):
            return
        if self.auto_workspace and os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.selected_file):
            return
        if self.model_download and not str(path).lower().endswith('.exe'):
            self._message('For a local extraction, choose an EXE. Official downloads are save-only.', '#ffad91')
            return
        self._stop_job()
        self.extract_btn.setText('EXTRACT')
        self.extract_btn.setToolTip('')
        self.auto_source = None
        self._saved_summary = ''
        if self.auto_workspace:
            self.auto_workspace.cleanup()
            self.auto_workspace = None
            self.auto_package = None
        self._idle()
        super()._on_file_received(path)

    def accept(self):
        if self._library_busy or self._stop is not None or not self.selected_file:
            return
        if self.auto_workspace and (not self._current() or not os.path.isfile(self.selected_file)):
            self.extract_btn.setEnabled(False)
            self._apply_extract_btn_style(False)
            self._message('Package or target changed. Reopen the extractor.', '#ffad91')
            return
        if self.model_download and self.auto_package:
            from pathlib import Path
            from model_bios_download import copy_checked
            folder = QFileDialog.getExistingDirectory(self, 'Save an unchanged package copy in…')
            if not folder or not self._current():
                return
            source, package = Path(self.selected_file), self.auto_package
            self._stop = stop = Event()
            self.library.setEnabled(False)
            self._messages = messages = SimpleQueue()
            self.extract_btn.setEnabled(False)
            self.auto_btn.setEnabled(True)
            self.auto_btn.setText('STOP COPYING')
            self.saved_btn.setEnabled(False)
            self.bar.setRange(0, 0)
            self.bar.show()
            self._timer.start()
            self._message('Checking the package before copying…')

            def copy():
                try:
                    destination = copy_checked(package, source, folder, stop.is_set)
                    messages.put(('exported', str(destination)))
                except Exception as error:
                    messages.put(('error', str(error)))

            Thread(target=copy, name='r1-package-export', daemon=True).start()
            return
        super().accept()
