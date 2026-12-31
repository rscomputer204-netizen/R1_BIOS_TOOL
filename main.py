



# Main Entry Point
import sys
import os
import io

# Dynamic root resolution
if getattr(sys, 'frozen', False):
    _app_root = os.path.dirname(sys.executable)
else:
    _app_root = os.path.dirname(os.path.abspath(__file__))

if _app_root not in sys.path:
    sys.path.insert(0, _app_root)

# Ensure disk .py overrides take precedence over PyInstaller FrozenImporter when frozen
if getattr(sys, 'frozen', False):
    import importlib.machinery as _im
    _meipass = getattr(sys, '_MEIPASS', None)
    if _meipass and _meipass not in sys.path:
        sys.path.insert(1, _meipass)
    if _im.PathFinder in sys.meta_path:
        sys.meta_path.remove(_im.PathFinder)
        sys.meta_path.insert(0, _im.PathFinder)

# If running frozen and disk main.py exists and not yet re-routed, execute from disk!
if getattr(sys, 'frozen', False) and not os.environ.get("_R1_RUNNING_DISK_MAIN"):
    _disk_main = os.path.join(_app_root, "main.py")
    if os.path.isfile(_disk_main):
        os.environ["_R1_RUNNING_DISK_MAIN"] = "1"
        import runpy
        runpy.run_path(_disk_main, run_name="__main__")
        sys.exit(0)

_venv_site_packages = os.path.join(_app_root, ".venv", "Lib", "site-packages")
if os.path.exists(_venv_site_packages) and _venv_site_packages not in sys.path:
    sys.path.insert(0, _venv_site_packages)

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QPushButton, QTextEdit, QFileDialog, 
                             QLabel, QFrame, QDialog, QTableView, QHeaderView, QSplitter,
                             QMenu, QMessageBox, QGraphicsBlurEffect, QTabWidget, QScrollArea,
                             QLineEdit, QComboBox, QCheckBox, QDialogButtonBox,
                             QAbstractItemView, QInputDialog, QTextBrowser,
                             QTableWidget, QTableWidgetItem, QRadioButton,
                             QListWidget, QListWidgetItem, QLayout, QFormLayout, QGroupBox,
                             QStackedWidget, QStyledItemDelegate, QSizePolicy)
from PySide6.QtCore import (Qt, QSize, QMetaObject, Q_ARG, Slot, QTimer, 
                            QAbstractTableModel, QModelIndex, Signal, Property, 
                            QPropertyAnimation, QRect, QRectF, QEasingCurve, QUrl,
                            QObject, QEvent)
from PySide6.QtGui import (QFont, QColor, QPalette, QIcon, QShortcut, 
                           QKeySequence, QAction, QPainter, QPen, QBrush, QPainterPath, QPixmap)
import threading
import socket
import shutil
import json
from pathlib import Path

# Import logic
from bios_parser import get_bios_metadata
from firmware_organizer import detect_and_organize_local_firmware
from me_cleaner import apply_firmware_patch # Changed from apply_me_clean_patch
from bios_decompiler import decompile_bios
from advanced_extractor import AdvancedExtractor
from path_utils import get_app_root, get_resource_path
from datetime import datetime
from mea_parser import parse_mea_output
from firmware_matcher import FirmwareMatcher
import fit_automator
import repair_learning as learning
import smart_repair_engine
from error_manager import ErrorManager
from dmi_migrator import DMIMigrator
from PySide6.QtWidgets import QInputDialog
from performance_tracker import tracker
import time
from dmi_extractor import DMIExtractor
import surface_identity
from bios_region_fixer import BIOSRegionFixer
from hp_repair_tool import HPBIOSRepairer
from language_manager import lm, t
from report_settings_ui import ReportSettingsManager, ReportSettingsDialog
from brands.manager import BrandManager
from password_remover_dialog import PasswordRemoverDialog
import re
import queue

HEX_JUMP_RE = re.compile(r'\b(0x[0-9a-fA-F]+)\b')
HTML_STRIP_RE = re.compile(r'<[^>]+>')

# Enterprise Edition Stylesheet (Charcoal & Neon Teal)
STYLESHEET_DARK = """
QMainWindow { background-color: #171a1d; }
QFrame#Sidebar {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1a1e22, stop:1 #15181b);
    border-right: 1px solid #282f37;
    min-width: 210px;
    max-width: 210px;
}
QLabel#Title {
    color: #4cd3e3;
    font-family: 'Segoe UI', sans-serif;
    font-size: 16px;
    font-weight: 800;
    padding: 10px;
    letter-spacing: 2px;
}
QPushButton {
    font-family: 'Segoe UI', sans-serif;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
    color: #c8d6e0;
    border: 1px solid #333d47;
    padding: 10px 14px;
    font-size: 12px;
    font-weight: 600;
    text-align: left;
    border-radius: 6px;
    margin: 4px 10px;
}
QPushButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2ac4db, stop:0.5 #3598a6, stop:1 #1fa2b5);
    border: 1px solid #0ef6fd;
    color: #0b151a;
    font-weight: 700;
}
QPushButton:pressed {
    background-color: #00e0ed;
    color: #000000;
}
QPushButton:disabled {
    background-color: #181b1e;
    color: #454f59;
    border: 1px solid #23282d;
}
QPushButton#ActionButton {
    text-align: center;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
    border: 1px solid #0ef6fd;
    color: #0d171c;
    font-weight: 800;
    border-radius: 6px;
}
QPushButton#ActionButton:hover {
    background: #0ef6fd;
    color: #000000;
}
QTextBrowser#Terminal {
    background-color: #121518;
    color: #38bdf8;
    font-family: 'Consolas', 'Courier New', monospace;
    font-size: 12px;
    border: 1px solid #283039;
    border-radius: 8px;
    padding: 10px;
}
QLabel#InternetStatus {
    font-family: 'Segoe UI', sans-serif;
    font-size: 11px;
    font-weight: bold;
    padding: 3px 10px;
    border-radius: 10px;
    background-color: #1a1e22;
    border: 1px solid #283038;
    color: #ffffff;
}
QDialog {
    background-color: #1c2024;
    color: #e2e8f0;
    font-family: 'Segoe UI', sans-serif;
}
QPushButton#LogButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
    border: 1px solid #333d47;
    color: #94a3b8;
    font-size: 10px;
    font-weight: 600;
    padding: 4px 10px;
    min-width: 80px;
    border-radius: 4px;
}
QPushButton#LogButton:hover {
    background-color: #2f373f;
    color: #4cd3e3;
    border: 1px solid #2ac4db;
}
QScrollBar:vertical {
    border: none;
    background: #15181b;
    width: 8px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #2f3842;
    min-height: 25px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #2ac4db;
}
QTableView#HexView {
    background-color: #121518;
    color: #4cd3e3;
    font-family: 'Consolas', 'Monaco', monospace;
    font-size: 13px;
    border: 1px solid #283039;
    border-radius: 6px;
    gridline-color: transparent;
    selection-background-color: #1b4b5e;
    selection-color: #ffffff;
}
QTableView#HexView::item {
    padding-left: 2px;
    padding-right: 2px;
}
QHeaderView::section {
    background-color: #1a1e22;
    border: none;
    font-family: 'Consolas', 'Monaco', monospace;
    font-size: 12px;
    padding: 3px 6px;
    text-align: left;
    color: #94a3b8;
}
QHeaderView::section:horizontal {
    color: #4cd3e3;
    font-weight: bold;
}
QTableView QTableCornerButton::section {
    background-color: #1a1e22;
    border: 1px solid #283039;
}
QPushButton#AdvancedButton {
    border: 1px solid #2ac4db;
    color: #4cd3e3;
}
QPushButton#AdvancedButton:disabled {
    background-color: #181b1e;
    color: #454f59;
    border: 1px solid #23282d;
}
QPushButton#ThemeButtonDark {
    background-color: #252a2e;
    color: #4cd3e3;
    border: 1px solid #2ac4db;
    font-weight: bold;
    text-align: center;
}
QPushButton#ThemeButtonDark:hover {
    background-color: #2ac4db;
    color: #0b151a;
}
QPushButton#ThemeButtonLight {
    background-color: #252a2e;
    color: #94a3b8;
    border: 1px solid #333d47;
    font-weight: bold;
    text-align: center;
}
QPushButton#ThemeButtonLight:hover {
    background-color: #333d47;
    color: #ffffff;
}
QWidget#HexWidget { background-color: #171a1d; }
QLabel#HexLabel { color: #4cd3e3; font-weight: bold; font-family: 'Segoe UI', sans-serif; padding: 10px; }
QTabWidget::pane { border: 1px solid #283039; background-color: #171a1d; border-radius: 6px; }
QTabBar::tab {
    background-color: #1e2328;
    color: #94a3b8;
    padding: 6px 16px;
    border: 1px solid #283039;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 2px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: #283037;
    color: #0ef6fd;
    border-bottom: 2px solid #0ef6fd;
    font-weight: bold;
}
QTabBar::tab:hover:!selected {
    background-color: #232930;
    color: #cbd5e1;
}
"""


STYLESHEET_LIGHT = """
QMainWindow { background-color: #f0f2f5; }
QFrame#Sidebar { background-color: #ffffff; border-right: 1px solid #d1d5db; min-width: 200px; max-width: 200px; }
QLabel#Title { color: #2563eb; font-size: 18px; font-weight: bold; padding: 20px 10px; text-transform: uppercase; letter-spacing: 2px; }
QPushButton { font-family: 'Orbitron', 'Digital-7', monospace; background-color: #ffffff; color: #1f2937; border: 1px solid #9ca3af; padding: 12px; font-size: 14px; font-weight: bold; text-align: left; border-radius: 4px; margin: 5px 10px; }
QPushButton:hover { background-color: #3b82f6; color: #ffffff; border-color: #3b82f6; }
QPushButton:disabled { background-color: #e5e7eb; color: #9ca3af; border: 1px solid #d1d5db; }
QPushButton#ActionButton { text-align: center; border: 2px solid #10b981; color: #059669; }
QPushButton#ActionButton:hover { background-color: #10b981; color: #ffffff; }
QTextBrowser#Terminal { background-color: #ffffff; color: #065f46; font-family: 'Consolas', 'Monaco', monospace; font-size: 12px; border: 1px solid #d1d5db; padding: 10px; }
QLabel#InternetStatus { font-family: 'Orbitron', sans-serif; font-size: 11px; font-weight: bold; padding: 2px 8px; border-radius: 10px; background-color: #ffffff; border: 1px solid #d1d5db; color: #1f2937; }
QDialog { background-color: #f0f2f5; color: #1f2937; }
QPushButton#LogButton { background-color: #ffffff; border: 1px solid #d1d5db; font-size: 10px; padding: 4px 8px; min-width: 80px; color: #1f2937; }
QPushButton#LogButton:hover { background-color: #3b82f6; color: #ffffff; }
QScrollBar:vertical { border: none; background: #f0f2f5; width: 10px; }
QScrollBar::handle:vertical { background: #d1d5db; min-height: 20px; border-radius: 4px; }
QTableView#HexView { background-color: #ffffff; color: #065f46; font-family: 'Consolas', 'Monaco', monospace; font-size: 13px; border: 1px solid #d1d5db; gridline-color: transparent; selection-background-color: #bfdbfe; selection-color: #1e3a8a; }
QTableView#HexView::item { padding-left: 2px; padding-right: 2px; }
QHeaderView::section { background-color: #f3f4f6; border: none; font-family: 'Consolas', 'Monaco', monospace; font-size: 13px; padding: 2px 4px; text-align: left; color: #374151; }
QHeaderView::section:horizontal { color: #2563eb; }
QTableView QTableCornerButton::section { background-color: #f3f4f6; border: 1px solid #d1d5db; }
QPushButton#AdvancedButton { border: 1px solid #2563eb; color: #2563eb; }
QPushButton#AdvancedButton:disabled { background-color: #e5e7eb; color: #9ca3af; border: 1px solid #d1d5db; }
QPushButton#ThemeButtonDark { background-color: #ffffff; color: #6b7280; border: 1px solid #d1d5db; font-weight: bold; text-align: center; }
QPushButton#ThemeButtonDark:hover { background-color: #4b5563; color: #ffffff; }
QPushButton#ThemeButtonLight { background-color: #eff6ff; color: #2563eb; border: 2px solid #3b82f6; font-weight: bold; text-align: center; }
QPushButton#ThemeButtonLight:hover { background-color: #3b82f6; color: #ffffff; }
QWidget#HexWidget { background-color: #f0f2f5; }
QLabel#HexLabel { color: #2563eb; font-weight: bold; font-family: monospace; padding: 10px; }
QTabWidget::pane { border: 1px solid #d1d5db; background-color: #ffffff; }
QTabBar::tab { background-color: #f3f4f6; color: #4b5563; padding: 5px 15px; border: 1px solid #d1d5db; }
QTabBar::tab:selected { background-color: #ffffff; color: #2563eb; border-bottom: 2px solid #2563eb; }
QLabel { color: #1f2937; }
"""

from bisect import bisect_right

class HexTableModel(QAbstractTableModel):
    # Fast character & hex lookup tables (Pre-calculating for zero-allocation rendering)
    CHARS_LOOKUP = [chr(b) if (32 <= b <= 126 or b >= 160) else "." for b in range(256)]
    HEX_LOOKUP = [f"{b:02X}" for b in range(256)]

    def __init__(self, data=b"", parent=None):
        super().__init__(parent)
        from core_workspace import FirmwareDocument, event_bus
        if isinstance(data, FirmwareDocument):
            self.document = data
        else:
            self.document = FirmwareDocument(data=data)
        self._identify_surface()
            
        self.regions = []
        self._region_starts = []
        self.is_light_mode = False
        
        # Pre-cached constant QColors and alignments for zero-allocation paint frames
        self._color_dark = QColor("#4CAF50")
        self._color_light = QColor("#4a4a4a")
        self._bookmark_colors = {}
        self._align_center = int(Qt.AlignmentFlag.AlignCenter)
        self._align_left_vcenter = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        
        # Subscribe to document changes
        event_bus.document_modified.connect(self._on_document_modified)
        event_bus.bookmarks_changed.connect(self._on_bookmarks_changed)

    def _on_document_modified(self, doc):
        if doc == self.document:
            self.layoutChanged.emit()

    def _on_bookmarks_changed(self, doc):
        if doc == self.document:
            self.layoutChanged.emit()

    def _identify_surface(self):
        # Also cover files dropped directly onto a hex tab and watcher reloads.
        # A profile comes from the actual buffer, never the previous tab's label.
        document = self.document
        if not document.size or hasattr(document, 'surface_info'):
            return
        document.surface_info = surface_identity.identify(document.data)
        if document.surface_info:
            document.detected_brand = surface_identity.BRAND
            document.is_read_only = True

    def set_regions(self, regions_map):
        self.regions = []
        self._region_starts = []
        if not regions_map:
            self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount()-1, self.columnCount()-1), [Qt.ItemDataRole.ForegroundRole])
            return
        for key, info in regions_map.items():
            start = info.get("offset", 0)
            end = start + info.get("size", 0) - 1
            
            # Use dynamic color provided by bios_parser, fallback to White if not found
            color_hex = info.get("color", "#FFFFFF")
            color = QColor(color_hex)
            
            self.regions.append((start, end, color))
            
        self.regions.sort(key=lambda x: x[0])
        self._region_starts = [r[0] for r in self.regions]
        
        # Trigger full view update for highlighting
        self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount()-1, self.columnCount()-1), [Qt.ItemDataRole.ForegroundRole])
        self.headerDataChanged.emit(Qt.Orientation.Vertical, 0, self.rowCount()-1)

    def get_color_for_offset(self, offset):
        if not self.regions:
            return self._color_light if self.is_light_mode else self._color_dark
        idx = bisect_right(self._region_starts, offset) - 1
        if idx >= 0:
            start, end, color = self.regions[idx]
            if start <= offset <= end:
                return color
        return self._color_light if self.is_light_mode else self._color_dark

    def set_data(self, data):
        self.beginResetModel()
        from core_workspace import FirmwareDocument
        if isinstance(data, FirmwareDocument):
            self.document = data
        else:
            self.document = FirmwareDocument(data=data)
        self._identify_surface()
        self.endResetModel()

    def get_data(self):
        return self.document.data

    def insert_bytes(self, offset, count=1, insert_data=None):
        self.beginInsertRows(QModelIndex(), (offset)//16, (offset + count)//16)
        if insert_data is not None:
            self.document.insert_bytes(offset, insert_data)
        else:
            self.document.insert_bytes(offset, b'\x00' * count)
        self.endInsertRows()
        self.layoutChanged.emit()

    def remove_bytes(self, offset, count=1):
        if count <= 0: return
        self.beginResetModel()
        self.document.remove_bytes(offset, count)
        self.endResetModel()
        self.layoutChanged.emit()

    def replace_bytes(self, offset, new_bytes):
        count = len(new_bytes)
        if count <= 0 or offset >= self.document.size: return
        self.document.edit_bytes(offset, new_bytes)
        # Assuming edit_bytes emits layoutChanged via event_bus
        end = min(offset + count, self.document.size)
        self.dataChanged.emit(self.index(offset//16, 0), self.index((end)//16, 16))

    def search(self, query_bytes, direction="All", start_offset=0):
        results = []
        data = self.document.data
        if not data or not query_bytes: return results
        
        idx = data.find(query_bytes, 0)
        while idx != -1:
            results.append(idx)
            idx = data.find(query_bytes, idx + 1)
            
        if direction == "Forward":
            results = [r for r in results if r >= start_offset]
        elif direction == "Backward":
            results = [r for r in results if r <= start_offset]
            results.sort(reverse=True)
            
        return results

    def rowCount(self, parent=QModelIndex()):
        return (self.document.size + 15) // 16

    def columnCount(self, parent=QModelIndex()):
        return 17
        
    def flags(self, index):
        if not index.isValid():
            return Qt.ItemFlag.ItemIsEnabled
        
        # Make hex columns (0-15) editable
        if index.column() < 16:
            return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEditable
        # Decoded text column is read-only
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if role == Qt.ItemDataRole.EditRole and index.column() < 16:
            try:
                val = int(value, 16)
                if 0 <= val <= 255:
                    offset = index.row() * 16 + index.column()
                    if self.document.edit_byte(offset, val):
                        self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole])
                        text_index = self.index(index.row(), 16)
                        self.dataChanged.emit(text_index, text_index, [Qt.ItemDataRole.DisplayRole])
                        return True
            except ValueError:
                return False
        return False

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        
        row = index.row()
        col = index.column()
        offset = row * 16 + col
        
        doc = self.document
        doc_data = doc._data
        doc_size = len(doc_data)
        
        if role == Qt.ItemDataRole.DisplayRole:
            if col < 16:
                if offset < doc_size:
                    return self.HEX_LOOKUP[doc_data[offset]]
                return ""
            else:
                start = row * 16
                end = min(start + 16, doc_size)
                chars = self.CHARS_LOOKUP
                return "".join(chars[b] for b in doc_data[start:end])
                
        elif role == Qt.ItemDataRole.TextAlignmentRole:
            if col < 16:
                return self._align_center
            return self._align_left_vcenter
            
        elif role == Qt.ItemDataRole.ForegroundRole:
            if col < 16:
                return self.get_color_for_offset(offset)
            elif col == 16:
                return self.get_color_for_offset(row * 16)
            return None
            
        elif role == Qt.ItemDataRole.BackgroundRole:
            if col < 16 and doc.bookmarks and offset < doc_size:
                if offset in doc.bookmarks:
                    raw_color = doc.bookmarks[offset].get('color', '#4CAF50')
                    c = self._bookmark_colors.get(raw_color)
                    if not c:
                        c = QColor(raw_color).darker(300)
                        self._bookmark_colors[raw_color] = c
                    return c
            return None
            
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            if orientation == Qt.Orientation.Horizontal:
                if section < 16:
                    return self.HEX_LOOKUP[section]
                return "Decoded text"
            else:
                return f"{section * 16:08X}"
        elif role == Qt.ItemDataRole.ForegroundRole:
            if orientation == Qt.Orientation.Vertical:
                return self.get_color_for_offset(section * 16)
        return None

from PySide6.QtCore import QObject, QEvent, QPropertyAnimation, QEasingCurve, Property
from PySide6.QtGui import QPainter, QPainterPath, QFont
from PySide6.QtGui import QTextBlockFormat, QTextCharFormat, QTextCursor

class HamburgerButton(QWidget):
    """A custom widget that draws 3 horizontal lines (hamburger icon)."""
    clicked = Signal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(44, 44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Menu")
        self._hovered = False
        
    def enterEvent(self, event):
        self._hovered = True
        self.update()
        
    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        
        # Hover background
        if self._hovered:
            painter.setBrush(QBrush(QColor(42, 196, 219, 35)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(2, 2, w-4, h-4, 6, 6)
        
        # Draw 3 lines
        pen = QPen(QColor("#4cd3e3"), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        line_w = 22
        x_start = (w - line_w) // 2
        for y_offset in [-6, 0, 6]:
            y = h // 2 + y_offset
            painter.drawLine(x_start, y, x_start + line_w, y)
        painter.end()


class AnimatedToolbarMenu(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._root_layout = QHBoxLayout(self)
        self._root_layout.setContentsMargins(0, 0, 0, 0)
        self._root_layout.setSpacing(5)
        self.setFixedHeight(38)
        
        # Hamburger Button - hidden since options are now directly visible
        self.btn_menu = HamburgerButton()
        self.btn_menu.clicked.connect(self.toggle_menu)
        self.btn_menu.hide()
        self._root_layout.addWidget(self.btn_menu)
        
        # Container for text buttons (Driver Stealth Style)
        self.menu_container = QFrame()
        self.menu_container.setObjectName("MenuContainer")
        self.menu_container.setStyleSheet("""
            QFrame#MenuContainer { background: transparent; border: none; }
            QPushButton {
                background: #0d1117;
                color: #00f2ff;
                border: 1px solid #30363d;
                border-radius: 4px;
                padding: 4px 14px;
                margin: 0px 3px;
                min-height: 28px;
                max-height: 28px;
                font-family: 'Orbitron', 'Segoe UI', sans-serif;
                font-size: 11px;
                font-weight: 800;
                letter-spacing: 1px;
                text-align: center;
            }
            QPushButton:hover {
                background: #161b22;
                border: 1px solid #00f2ff;
                color: #ffffff;
            }
            QPushButton:pressed {
                background: #00f2ff;
                color: #000000;
                border: 1px solid #00f2ff;
                font-weight: 900;
            }
            QPushButton:disabled {
                background: #0d1117;
                color: #484f58;
                border: 1px solid #21262d;
            }
        """)
        self.menu_layout = QHBoxLayout(self.menu_container)
        self.menu_layout.setContentsMargins(4, 0, 4, 0)
        self.menu_layout.setSpacing(6)
        
        self._root_layout.addWidget(self.menu_container)
        self._root_layout.addStretch()
        
        # Options are permanently visible outside (no auto-hiding/collapsing)
        self.is_expanded = True
        self.menu_container.setMaximumWidth(16777215)
        self.menu_container.setMinimumWidth(0)
        
    def eventFilter(self, obj, event):
        return False

    def enterEvent(self, event):
        super().enterEvent(event)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        
    def add_widget(self, widget):
        self.menu_layout.addWidget(widget)
        
    def toggle_menu(self):
        pass
            
    def expand_menu(self):
        self.menu_container.setMaximumWidth(16777215)
        self.is_expanded = True
            
    def collapse_menu(self):
        # Kept permanently outside as requested
        pass


class HexWidgetEventFilter(QObject):
    def __init__(self, main_window):
        super().__init__(main_window)
        self.main_window = main_window

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Close and obj == self.main_window.hex_widget:
            # Re-dock it
            self.main_window.toggle_hex_viewer_mode(False)
            event.ignore() # Prevent actual destruction
            return True
        elif event.type() == QEvent.Type.DragEnter and obj in (self.main_window.hex_widget, getattr(self.main_window, 'hex_tabs', None)):
            if event.mimeData().hasUrls():
                event.acceptProposedAction()
                return True
        elif event.type() == QEvent.Type.Drop and obj in (self.main_window.hex_widget, getattr(self.main_window, 'hex_tabs', None)):
            urls = event.mimeData().urls()
            if urls:
                file_path = urls[0].toLocalFile()
                try:
                    with open(file_path, "rb") as f:
                        data = f.read()
                    import os
                    title = os.path.basename(file_path)
                    # Adding a new tab to hex viewer without affecting main workspace
                    tab = self.main_window.add_new_hex_tab(title, data, file_path=file_path)
                    tab.mark_clean()
                    if hasattr(self.main_window, 'switch_display_tab'):
                        self.main_window.switch_display_tab("HEX")
                except Exception as e:
                    print(f"Error loading dropped file into Hex Viewer: {e}")
            event.acceptProposedAction()
            return True
        return False

class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings - Engine & Display")
        self.setMinimumSize(460, 488)
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1a222d, stop:1 #111720);
                border: 1px solid #243548;
                color: #e2e8f0;
                font-family: 'Segoe UI', sans-serif;
            }
            QGroupBox {
                border: 1px solid #203348;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 14px;
                font-weight: bold;
                color: #00d2ff;
                font-size: 12px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 6px;
                left: 10px;
            }
            QRadioButton {
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 600;
                spacing: 8px;
            }
            QRadioButton::indicator {
                width: 16px;
                height: 16px;
                border: 1px solid #2a415e;
                border-radius: 8px;
                background: #0d1622;
            }
            QRadioButton::indicator:checked {
                background: #00d2ff;
                border: 3px solid #0d1622;
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)
        
        from PySide6.QtCore import QSettings
        self.settings = QSettings("R1AILAB", "BIOS_TOOL")
        
        # --- Engine Mode Group ---
        engine_group = QGroupBox("Firmware Repair Engine Mode")
        eg_layout = QVBoxLayout(engine_group)
        eg_layout.setSpacing(6)
        
        self.rb_analog = QRadioButton("Official Intel FIT Engine (100% Native Recompile)")
        self.rb_analog.setToolTip("Always operates strictly via official Intel FIT / MFIT decompilation and recompilation. Direct Hex Injection is permanently removed to prevent No-Display motherboard bricking.")
        self.rb_analog.setChecked(True)
        
        lbl_analog_desc = QLabel("  Strict Intel FIT / MFIT Engine (100% Motherboard Safety Lock Engaged).")
        lbl_analog_desc.setStyleSheet("color: #7b94b0; font-size: 11px; margin-bottom: 2px;")
        
        eg_layout.addWidget(self.rb_analog)
        eg_layout.addWidget(lbl_analog_desc)
        layout.addWidget(engine_group)
        
        # --- Auto Verify Group (অটো ভেরিফাই) ---
        verify_group = QGroupBox("Auto Verify")
        vg_layout = QVBoxLayout(verify_group)
        vg_layout.setSpacing(6)
        
        self.cb_verify_me = QCheckBox("ME Clean Auto Verify (Smart ME Fix)")
        self.cb_verify_me.setToolTip("Automatically reload and analyze firmware within 2 seconds after ME Clean.")
        self.cb_verify_me.setStyleSheet("""
            QCheckBox { color: #e2e8f0; font-size: 12px; font-weight: 600; }
            QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #283038; border-radius: 4px; background: #14171a; }
            QCheckBox::indicator:checked { background: #00d2ff; border-color: #0ef6fd; }
        """)
        self.cb_verify_me.setChecked(self.settings.value("auto_verify_me", True, type=bool))
        
        self.cb_verify_bios_rg = QCheckBox("BIOS Region Clean Auto Verify (ALL RG / BIOS RG)")
        self.cb_verify_bios_rg.setToolTip("Automatically reload and analyze firmware within 2 seconds after BIOS Region Clean.")
        self.cb_verify_bios_rg.setStyleSheet("""
            QCheckBox { color: #e2e8f0; font-size: 12px; font-weight: 600; }
            QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #283038; border-radius: 4px; background: #14171a; }
            QCheckBox::indicator:checked { background: #00d2ff; border-color: #0ef6fd; }
        """)
        self.cb_verify_bios_rg.setChecked(self.settings.value("auto_verify_bios_rg", True, type=bool))
        
        vg_layout.addWidget(self.cb_verify_me)
        vg_layout.addWidget(self.cb_verify_bios_rg)
        layout.addWidget(verify_group)
        
        # --- Display & Scanner Settings ---
        self.cb_detach_hex = QCheckBox("Show Hex Viewer tab")
        self.cb_detach_hex.setToolTip("Changing this option switches the view in this session. Startup always opens Terminal Log.")
        self.cb_detach_hex.setStyleSheet("""
            QCheckBox { color: #e2e8f0; font-size: 12px; font-weight: 600; }
            QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #283038; border-radius: 4px; background: #14171a; }
            QCheckBox::indicator:checked { background: #00d2ff; border-color: #0ef6fd; }
        """)
        self.cb_detach_hex.setChecked(self.settings.value("detached_hex_viewer", False, type=bool))
        layout.addWidget(self.cb_detach_hex)
        
        self.btn_report_settings = QPushButton("⚙ Configure Scanning Report")
        self.btn_report_settings.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1a2738, stop:1 #111a26);
                color: #00d2ff;
                border: 1px solid #1f3d5f;
                border-radius: 6px;
                padding: 6px 12px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #00d2ff;
                color: #0b151a;
            }
        """)
        self.btn_report_settings.clicked.connect(self.open_report_settings)
        layout.addWidget(self.btn_report_settings)
        self.btn_smart_repair = QPushButton("Smart Repair Engine")
        self.btn_smart_repair.setStyleSheet(self.btn_report_settings.styleSheet())
        self.btn_smart_repair.setAutoDefault(False)
        self.btn_smart_repair.clicked.connect(self.open_smart_repair)
        layout.addWidget(self.btn_smart_repair)
        
        layout.addStretch()
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #25364b, stop:1 #172433);
                color: #c8d6e0;
                border: 1px solid #334d6b;
                border-radius: 6px;
                padding: 6px 18px;
                font-weight: 600;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #334d6b;
                color: #ffffff;
            }
        """)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        
    def accept(self):
        from PySide6.QtCore import QSettings
        self.settings.setValue("repair_engine_mode", "analog")  # The sole supported engine.
        self.settings.setValue("auto_verify_me", self.cb_verify_me.isChecked())
        self.settings.setValue("auto_verify_bios_rg", self.cb_verify_bios_rg.isChecked())
        self.settings.setValue("detached_hex_viewer", self.cb_detach_hex.isChecked())
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            QMessageBox.warning(self, "Settings", "Could not save settings for this Windows user.")
            return
        super().accept()

    def open_smart_repair(self):
        from smart_repair_dialog import SmartRepairDialog
        dialog = SmartRepairDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def open_report_settings(self):
        from report_settings_ui import ReportSettingsDialog
        main_win = self.parent()
        if hasattr(main_win, 'report_manager'):
            dlg = ReportSettingsDialog(main_win.report_manager, self)
            if dlg.exec():
                if getattr(main_win, 'current_bios_file', None) and os.path.exists(main_win.current_bios_file):
                    main_win.log_to_terminal("[INFO] Report settings updated. Refreshing analysis...")
                    main_win.load_bios_file(main_win.current_bios_file)

class HexSearchDialog(QDialog):
    """Professional Advanced Search Dialog with Find Next/Prev/All, history, and live results."""
    
    _STYLE = """
        QDialog { background-color: #171a1d; color: #e2e8f0; font-family: 'Segoe UI', sans-serif; }
        QLabel  { color: #4cd3e3; font-weight: bold; font-size: 11px; }
        QLineEdit {
            background-color: #14171a; color: #ffffff;
            border: 1px solid #283038; border-radius: 6px; padding: 5px 8px;
            font-family: Consolas, monospace; font-size: 12px;
        }
        QLineEdit:focus { border-color: #2ac4db; }
        QComboBox {
            background-color: #14171a; color: #ffffff;
            border: 1px solid #283038; border-radius: 6px; padding: 4px 8px;
        }
        QComboBox QAbstractItemView { background-color: #14171a; color: #ffffff; }
        QPushButton {
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
            color: #c8d6e0; border: 1px solid #333d47; border-radius: 6px;
            padding: 6px 14px; font-weight: 600; font-size: 11px;
        }
        QPushButton:hover  { background-color: #2f373f; color: #4cd3e3; border-color: #2ac4db; }
        QPushButton:pressed { background-color: #00e0ed; color: #000000; }
        QPushButton#FindAll {
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
            border: 1px solid #0ef6fd; color: #0d171c; font-weight: bold;
        }
        QPushButton#FindAll:hover { background: #0ef6fd; color: #000000; }
        QTableView {
            background-color: #14171a; color: #4cd3e3;
            gridline-color: #242930; border: 1px solid #283038; border-radius: 6px;
            font-family: Consolas, monospace; font-size: 11px;
            selection-background-color: #1f4a56;
        }
        QTableView QHeaderView::section {
            background-color: #1a1e22; color: #94a3b8;
            border: 1px solid #283038; padding: 4px;
            font-weight: bold;
        }
        QCheckBox { color: #94a3b8; }
        QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid #283038; border-radius: 3px; background: #14171a; }
        QCheckBox::indicator:checked { background-color: #2ac4db; border-color: #0ef6fd; }
        QStatusBar, QLabel#status { color: #888888; font-size: 10px; font-weight: normal; }
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Advanced Search")
        self.setMinimumSize(580, 460)
        self.setStyleSheet(self._STYLE)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self._results = []
        self._current_idx = -1
        self._search_history = []

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(14, 12, 14, 10)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Search Input ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Search:"))
        self.search_input = QComboBox()
        self.search_input.setEditable(True)
        self.search_input.setMinimumWidth(320)
        self.search_input.lineEdit().setPlaceholderText("Enter hex (e.g. 55 AA) or text...")
        self.search_input.lineEdit().returnPressed.connect(self.find_all)
        row1.addWidget(self.search_input, 1)
        layout.addLayout(row1)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Options ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Type:"))
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Hex Values", "ASCII Text", "Unicode Text"])
        self.type_combo.currentIndexChanged.connect(self._update_placeholder)
        row2.addWidget(self.type_combo)
        row2.addSpacing(12)
        self.case_check = QCheckBox("Case-sensitive")
        row2.addWidget(self.case_check)
        row2.addStretch()
        layout.addLayout(row2)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Buttons ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        btn_row = QHBoxLayout()
        self.btn_prev = QPushButton("ÃƒÂ¢Ã¢â‚¬â€Ã¢â€šÂ¬  Prev")
        self.btn_prev.setToolTip("Find Previous  (Shift+F3)")
        self.btn_prev.clicked.connect(self.find_prev)
        self.btn_next = QPushButton("Next  ÃƒÂ¢Ã¢â‚¬â€œÃ‚Â¶")
        self.btn_next.setToolTip("Find Next  (F3)")
        self.btn_next.clicked.connect(self.find_next)
        self.btn_all  = QPushButton("Find All")
        self.btn_all.setObjectName("FindAll")
        self.btn_all.setToolTip("Find all matches and list them below")
        self.btn_all.clicked.connect(self.find_all)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)

        for b in (self.btn_prev, self.btn_next, self.btn_all, btn_close):
            btn_row.addWidget(b)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Divider ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color: #1f2233;")
        layout.addWidget(line)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Results Table ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        results_header = QHBoxLayout()
        results_header.addWidget(QLabel("Search Results:"))
        self.status_label = QLabel("")
        self.status_label.setObjectName("status")
        results_header.addStretch()
        results_header.addWidget(self.status_label)
        layout.addLayout(results_header)

        self.results_table = QTableView()
        self.results_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.results_table.verticalHeader().hide()
        self.results_table.horizontalHeader().setStretchLastSection(True)
        self.results_table.doubleClicked.connect(self._on_result_double_clicked)
        self.results_table.setAlternatingRowColors(True)
        layout.addWidget(self.results_table, 1)

        # Keyboard shortcuts
        QShortcut(QKeySequence("F3"),       self).activated.connect(self.find_next)
        QShortcut(QKeySequence("Shift+F3"), self).activated.connect(self.find_prev)
        QShortcut(QKeySequence("Return"),   self).activated.connect(self.find_all)

    def _update_placeholder(self):
        t = self.type_combo.currentText()
        if t == "Hex Values":
            self.search_input.lineEdit().setPlaceholderText("e.g.  55 AA FF 00")
        elif t == "ASCII Text":
            self.search_input.lineEdit().setPlaceholderText("e.g.  BIOS")
        else:
            self.search_input.lineEdit().setPlaceholderText("e.g.  Aptio")

    def _get_query_bytes(self):
        raw = self.search_input.currentText().strip()
        if not raw:
            return None
        stype = self.type_combo.currentText()
        try:
            if stype == "Hex Values":
                return bytes.fromhex(raw.replace(" ", "").replace("-", ""))
            elif stype == "ASCII Text":
                if self.case_check.isChecked():
                    return raw.encode("latin-1", errors="replace")
                else:
                    return raw.lower().encode("latin-1", errors="replace")
            else:  # Unicode
                return raw.encode("utf-16-le", errors="replace")
        except Exception:
            return None

    def _get_editor_tab(self):
        """Return the current HexEditorTab from the parent BiosServiceTool."""
        p = self.parent()
        if p and hasattr(p, 'hex_tabs') and p.hex_tabs.count() > 0:
            return p.hex_tabs.currentWidget()
        return None

    def find_all(self):
        query = self._get_query_bytes()
        if query is None:
            self.status_label.setText("ÃƒÂ¢Ã…Â¡Ã‚Â  Invalid query")
            return
        tab = self._get_editor_tab()
        if not tab:
            self.status_label.setText("ÃƒÂ¢Ã…Â¡Ã‚Â  No file loaded")
            return

        data = bytes(tab.hex_model.get_data())
        search_data = data.lower() if (self.type_combo.currentText() == "ASCII Text" and not self.case_check.isChecked()) else data

        # Build results
        self._results = []
        idx = search_data.find(query, 0)
        while idx != -1:
            chunk = data[idx:min(idx+16, len(data))]
            hex_str  = " ".join(f"{b:02X}" for b in chunk)
            text_str = "".join(tab.hex_model.CHARS_LOOKUP[b] for b in chunk)
            self._results.append({'offset': idx, 'hex': hex_str, 'text': text_str})
            idx = search_data.find(query, idx + 1)

        # Update history
        raw = self.search_input.currentText().strip()
        if raw and raw not in self._search_history:
            self._search_history.insert(0, raw)
            self.search_input.insertItem(0, raw)
            self._search_history = self._search_history[:20]

        count = len(self._results)
        if count == 0:
            self.status_label.setText("No matches found")
        else:
            self.status_label.setText(f"{count} match{'es' if count != 1 else ''} found")

        self._current_idx = 0 if self._results else -1
        mdl = SearchResultsModel(self._results)
        self.results_table.setModel(mdl)
        self.results_table.resizeColumnsToContents()
        if self._results:
            self._jump_to(0)

    def find_next(self):
        if not self._results:
            self.find_all()
            return
        self._current_idx = (self._current_idx + 1) % len(self._results)
        self._jump_to(self._current_idx)

    def find_prev(self):
        if not self._results:
            self.find_all()
            return
        self._current_idx = (self._current_idx - 1) % len(self._results)
        self._jump_to(self._current_idx)

    def _jump_to(self, result_idx):
        if result_idx < 0 or result_idx >= len(self._results):
            return
        res = self._results[result_idx]
        tab = self._get_editor_tab()
        if not tab:
            return
        offset = res['offset']
        row = offset // 16
        col = offset % 16
        idx = tab.hex_model.index(row, col)
        tab.hex_view.selectionModel().clearSelection()
        from PySide6.QtCore import QItemSelectionModel
        tab.hex_view.selectionModel().select(idx, QItemSelectionModel.SelectionFlag.Select)
        tab.hex_view.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtCenter)
        # Highlight current row in results table
        self.results_table.selectRow(result_idx)
        n = len(self._results)
        self.status_label.setText(f"{result_idx + 1} / {n} matches")

    def _on_result_double_clicked(self, index):
        self._current_idx = index.row()
        self._jump_to(self._current_idx)

    def get_search_params(self):
        """Legacy compat: returns dict for show_find_dialog to consume."""
        stype = self.type_combo.currentText()
        return {
            "query": self.search_input.currentText(),
            "type": "Hex-values" if stype == "Hex Values" else "Text-string",
            "direction": "All"
        }


class GotoOffsetDialog(QDialog):
    """Jump-to-Offset dialog: accepts HEX or DEC input."""

    _STYLE = """
        QDialog { background-color: #171a1d; color: #e2e8f0; font-family: 'Segoe UI', sans-serif; }
        QLabel  { color: #4cd3e3; font-weight: bold; font-size: 11px; }
        QLineEdit {
            background-color: #14171a; color: #ffffff;
            border: 1px solid #283038; border-radius: 6px; padding: 6px 10px;
            font-family: Consolas; font-size: 13px;
        }
        QLineEdit:focus { border-color: #2ac4db; }
        QPushButton {
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
            color: #0d171c; border: 1px solid #0ef6fd; border-radius: 6px; padding: 6px 16px; font-weight: bold;
        }
        QPushButton:hover { background: #0ef6fd; color: #000; }
        QRadioButton { color: #94a3b8; font-weight: 600; }
        QRadioButton::indicator:checked { background: #2ac4db; border: 2px solid #0ef6fd; border-radius: 6px; }
    """

    def __init__(self, file_size=0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Go To Offset")
        self.setFixedSize(340, 175)
        self.setStyleSheet(self._STYLE)
        self.file_size = file_size

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 14, 16, 12)

        layout.addWidget(QLabel("Jump to Offset:"))

        self.offset_input = QLineEdit()
        self.offset_input.setPlaceholderText("e.g.  0x1A2B3C  or  1721148")
        self.offset_input.returnPressed.connect(self.accept)
        layout.addWidget(self.offset_input)

        # Mode: HEX / DEC
        mode_row = QHBoxLayout()
        from PySide6.QtWidgets import QRadioButton, QButtonGroup
        self.rb_auto = QRadioButton("Auto-detect")
        self.rb_hex  = QRadioButton("Hex")
        self.rb_dec  = QRadioButton("Decimal")
        self.rb_auto.setChecked(True)
        self._mode_group = QButtonGroup(self)
        for i, rb in enumerate((self.rb_auto, self.rb_hex, self.rb_dec)):
            self._mode_group.addButton(rb, i)
            mode_row.addWidget(rb)
        layout.addLayout(mode_row)

        if file_size > 0:
            size_label = QLabel(f"File size: {file_size:,} bytes  (0x{file_size:X})")
            size_label.setStyleSheet("color: #555; font-size: 10px; font-weight: normal;")
            layout.addWidget(size_label)

        btn_row = QHBoxLayout()
        btn_go = QPushButton("Go")
        btn_go.clicked.connect(self.accept)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addStretch()
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_go)
        layout.addLayout(btn_row)

    def get_offset(self):
        text = self.offset_input.text().strip()
        if not text:
            return None
        try:
            mode_id = self._mode_group.checkedId()
            if mode_id == 0:  # Auto
                if text.startswith("0x") or text.startswith("0X"):
                    return int(text, 16)
                elif all(c in "0123456789abcdefABCDEF" for c in text) and len(text) >= 4:
                    return int(text, 16)
                else:
                    return int(text)
            elif mode_id == 1:  # Hex
                return int(text.replace("0x", "").replace("0X", ""), 16)
            else:  # Dec
                return int(text)
        except ValueError:
            return None


class HexFillDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Advanced Fill")
        self.setFixedSize(340, 180)
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                border: 1px solid #2d363f;
                color: #e2e8f0;
                font-family: 'Segoe UI', sans-serif;
            }
            QLabel { color: #4cd3e3; font-weight: bold; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)
        layout.setSpacing(8)
        
        self.radio_00 = QRadioButton("Fill with 00 (Zeros)")
        self.radio_FF = QRadioButton("Fill with FF (Blank)")
        self.radio_custom = QRadioButton("Custom Hex:")
        self.radio_00.setChecked(True)
        
        radio_style = "color: #c8d6e0; font-weight: 600;"
        self.radio_00.setStyleSheet(radio_style)
        self.radio_FF.setStyleSheet(radio_style)
        self.radio_custom.setStyleSheet(radio_style)
        
        layout.addWidget(self.radio_00)
        layout.addWidget(self.radio_FF)
        
        h_custom = QHBoxLayout()
        h_custom.addWidget(self.radio_custom)
        self.custom_input = QLineEdit()
        self.custom_input.setPlaceholderText("e.g. 90 or AA 55")
        self.custom_input.setStyleSheet("background-color: #14171a; color: #ffffff; border: 1px solid #283038; border-radius: 4px; padding: 4px 8px; font-family: Consolas;")
        self.custom_input.setEnabled(False)
        self.radio_custom.toggled.connect(self.custom_input.setEnabled)
        h_custom.addWidget(self.custom_input)
        layout.addLayout(h_custom)
        
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3c444a, stop:1 #2d3338);
                color: #c8d6e0;
                border: 1px solid #4a545c;
                border-radius: 6px;
                padding: 6px 16px;
                font-weight: 600;
            }
            QPushButton:hover { background: #47525a; color: #ffffff; }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        
        self.btn_ok = QPushButton("Fill")
        self.btn_ok.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
                color: #0d171c;
                border: 1px solid #0ef6fd;
                border-radius: 6px;
                font-weight: bold;
                padding: 6px 18px;
            }
            QPushButton:hover { background: #0ef6fd; color: #000; }
        """)
        self.btn_ok.clicked.connect(self.accept)
        
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_ok)
        layout.addLayout(btn_layout)

    def get_fill_bytes(self):
        if self.radio_00.isChecked():
            return b'\x00'
        if self.radio_FF.isChecked():
            return b'\xFF'
        try:
            hex_str = self.custom_input.text().replace(" ", "")
            if not hex_str: return None
            return bytes.fromhex(hex_str)
        except ValueError:
            return None

class SelectBlankDialog(QDialog):
    """
    Compact popup dialog allowing user to choose between 'FF Blank' and '00 Blank'
    to quickly erase / fill the selected byte range in BIOS images.
    """
    def __init__(self, parent=None, start=0, count=0):
        super().__init__(parent)
        self.setWindowTitle("Select Blank")
        self.setFixedSize(340, 200)
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1e2328, stop:1 #14171a);
                border: 1px solid #2d363f;
                color: #e2e8f0;
                font-family: 'Segoe UI', sans-serif;
            }
            QLabel { color: #4cd3e3; font-weight: bold; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        
        lbl_info = QLabel("Choose Blank / Erase Type:")
        lbl_info.setStyleSheet("color: #4cd3e3; font-size: 13px; font-weight: bold;")
        layout.addWidget(lbl_info)
        
        if count > 0:
            lbl_range = QLabel(f"Selection: 0x{start:08X} - 0x{start+count-1:08X} ({count:,} bytes)")
            lbl_range.setStyleSheet("color: #94a3b8; font-size: 11px; font-family: Consolas;")
            layout.addWidget(lbl_range)
            
        radio_box = QWidget()
        rb_layout = QVBoxLayout(radio_box)
        rb_layout.setContentsMargins(4, 4, 4, 4)
        rb_layout.setSpacing(8)
        
        self.radio_ff = QRadioButton("FF Blank  (0xFF - Flash Erase default)")
        self.radio_00 = QRadioButton("00 Blank  (0x00 - Zero out)")
        self.radio_ff.setChecked(True)
        
        rb_style = """
            QRadioButton {
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 600;
                spacing: 8px;
            }
            QRadioButton::indicator {
                width: 14px;
                height: 14px;
                border-radius: 7px;
                border: 1px solid #00f3ff;
                background-color: #171a1d;
            }
            QRadioButton::indicator:checked {
                background-color: #00f3ff;
                border: 2px solid #ffffff;
            }
        """
        self.radio_ff.setStyleSheet(rb_style)
        self.radio_00.setStyleSheet(rb_style)
        
        rb_layout.addWidget(self.radio_ff)
        rb_layout.addWidget(self.radio_00)
        layout.addWidget(radio_box)
        
        layout.addStretch()
        
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background: #252a2e;
                color: #94a3b8;
                border: 1px solid #3c444d;
                border-radius: 4px;
                padding: 6px 16px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                background: #2d3338;
                color: #ffffff;
            }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_cancel)
        
        self.btn_ok = QPushButton("OK")
        self.btn_ok.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #00f3ff, stop:1 #0088cc);
                color: #0b151a;
                border: none;
                border-radius: 4px;
                padding: 6px 20px;
                font-weight: bold;
                font-size: 11px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #33f6ff, stop:1 #00a2f5);
            }
        """)
        self.btn_ok.clicked.connect(self.accept)
        btn_layout.addWidget(self.btn_ok)
        
        layout.addLayout(btn_layout)

    def get_fill_byte(self) -> bytes:
        return b"\xFF" if self.radio_ff.isChecked() else b"\x00"


class AddBookmarkDialog(QDialog):
    def __init__(self, offset, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Bookmark")
        self.setFixedSize(320, 160)
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                border: 1px solid #2d363f;
                color: #e2e8f0;
                font-family: 'Segoe UI', sans-serif;
            }
            QLabel { color: #4cd3e3; font-weight: bold; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)
        layout.setSpacing(10)
        
        layout.addWidget(QLabel(f"Bookmark Offset: 0x{offset:08X}"))
        
        h_name = QHBoxLayout()
        h_name.addWidget(QLabel("Name:"))
        self.name_input = QLineEdit()
        self.name_input.setStyleSheet("background-color: #14171a; color: #ffffff; border: 1px solid #283038; border-radius: 4px; padding: 4px 8px; font-family: Consolas;")
        h_name.addWidget(self.name_input)
        layout.addLayout(h_name)
        
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3c444a, stop:1 #2d3338);
                color: #c8d6e0;
                border: 1px solid #4a545c;
                border-radius: 6px;
                padding: 6px 16px;
                font-weight: 600;
            }
            QPushButton:hover { background: #47525a; color: #ffffff; }
        """)
        self.btn_cancel.clicked.connect(self.reject)
        
        self.btn_ok = QPushButton("Add")
        self.btn_ok.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
                color: #0d171c;
                border: 1px solid #0ef6fd;
                border-radius: 6px;
                font-weight: bold;
                padding: 6px 18px;
            }
            QPushButton:hover { background: #0ef6fd; color: #000; }
        """)
        self.btn_ok.clicked.connect(self.accept)
        
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_ok)
        layout.addLayout(btn_layout)
        
    def get_name(self):
        return self.name_input.text().strip()


class HexSelectBlockDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Select Block")
        self.setFixedSize(330, 170)
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                border: 1px solid #2d363f;
                color: #e2e8f0;
                font-family: 'Segoe UI', sans-serif;
            }
            QLabel { color: #4cd3e3; font-weight: bold; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 12)
        layout.setSpacing(10)
        
        h_start = QHBoxLayout()
        h_start.addWidget(QLabel("Start Offset (hex):"))
        self.start_input = QLineEdit()
        self.start_input.setStyleSheet("background-color: #14171a; color: #ffffff; border: 1px solid #283038; border-radius: 4px; padding: 4px 8px; font-family: Consolas;")
        h_start.addWidget(self.start_input)
        layout.addLayout(h_start)
        
        h_end = QHBoxLayout()
        h_end.addWidget(QLabel("End Offset (hex):"))
        self.end_input = QLineEdit()
        self.end_input.setStyleSheet("background-color: #14171a; color: #ffffff; border: 1px solid #283038; border-radius: 4px; padding: 4px 8px; font-family: Consolas;")
        h_end.addWidget(self.end_input)
        layout.addLayout(h_end)
        
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3c444a, stop:1 #2d3338);
                color: #c8d6e0;
                border: 1px solid #4a545c;
                border-radius: 6px;
                padding: 6px 16px;
                font-weight: 600;
            }
            QPushButton:hover { background: #47525a; color: #ffffff; }
        """)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        
    def get_offsets(self):
        try:
            start = int(self.start_input.text(), 16)
            end = int(self.end_input.text(), 16)
            return start, end
        except ValueError:
            return None, None

class SearchResultsModel(QAbstractTableModel):
    def __init__(self, results, parent=None):
        super().__init__(parent)
        self.results = results # list of dicts: {'offset': int, 'hex': str, 'text': str}
        
    def rowCount(self, parent=QModelIndex()): return len(self.results)
    def columnCount(self, parent=QModelIndex()): return 3
    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid(): return None
        if role == Qt.ItemDataRole.DisplayRole:
            res = self.results[index.row()]
            col = index.column()
            if col == 0: return f"{res['offset']:08X}"
            elif col == 1: return res['hex']
            elif col == 2: return res['text']
        return None
    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole: return None
        if orientation == Qt.Orientation.Horizontal:
            return ["Offset", "Excerpt (hex)", "Excerpt (text)"][section]
        return str(section)

class HexMinimap(QWidget):
    def __init__(self, hex_view, hex_model, parent=None):
        super().__init__(parent)
        self.hex_view = hex_view
        self.hex_model = hex_model
        self.setFixedWidth(20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to jump to region")
        
        self.hex_model.layoutChanged.connect(self.update)
        self.hex_model.dataChanged.connect(lambda tl, br, roles=[]: self.update())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#12141d"))
        
        total_size = len(self.hex_model.get_data())
        if total_size == 0 or not self.hex_model.regions:
            return
            
        height = self.height()
        width = self.width()
        
        regions_sorted = sorted(self.hex_model.regions, key=lambda x: x[0])
        current_y = 0
        for start, end, color in regions_sorted:
            y_start = max(current_y, (start / total_size) * height)
            y_end = (end / total_size) * height
            rect_height = max(3, y_end - y_start) # at least 3 pixels tall
            
            painter.fillRect(QRectF(0, y_start, width, rect_height), color)
            current_y = y_start + rect_height
            
    def mousePressEvent(self, event):
        self._navigate_to_y(event.position().y())

    def mouseMoveEvent(self, event):
        self._navigate_to_y(event.position().y())
        
    def wheelEvent(self, event):
        self.hex_view.wheelEvent(event)

    def _navigate_to_y(self, y):
        total_size = len(self.hex_model.get_data())
        if total_size == 0: return
        
        y = max(0, min(y, self.height()))
        offset = int((y / max(1, self.height())) * (total_size - 1)) if total_size > 0 else 0
        
        row = offset // 16
        idx = self.hex_model.index(row, 0)
        
        self.hex_view.selectionModel().clearSelection()
        from PySide6.QtCore import QItemSelectionModel
        select_flag = QItemSelectionModel.SelectionFlag.Select if hasattr(QItemSelectionModel, 'SelectionFlag') else QItemSelectionModel.SelectionFlag.Select
        self.hex_view.selectionModel().select(idx, select_flag)
        self.hex_view.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtTop)

import struct
from core_workspace import event_bus

class AnalysisPanel(QWidget):
    """Professional side panel for data inspection and file information."""
    
    _STYLE = """
        QWidget { background-color: #171a1d; color: #e2e8f0; font-family: 'Segoe UI', sans-serif; font-size: 11px; }
        QLabel { color: #94a3b8; }
        QLabel.value { color: #4cd3e3; font-family: Consolas, monospace; font-weight: bold; }
        QGroupBox {
            border: 1px solid #283038; border-radius: 6px;
            margin-top: 1ex; font-weight: bold; color: #4cd3e3;
        }
        QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; padding: 0 4px; }
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(250)
        self.setMaximumWidth(350)
        self.setStyleSheet(self._STYLE)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(10)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Data Inspector ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        self.grp_data = QGroupBox("Data Inspector (Little Endian)")
        data_layout = QFormLayout(self.grp_data)
        data_layout.setContentsMargins(10, 15, 10, 10)
        data_layout.setSpacing(5)
        
        self.val_offset = QLabel("-")
        self.val_hex    = QLabel("-")
        self.val_bin    = QLabel("-")
        self.val_int8   = QLabel("-")
        self.val_uint8  = QLabel("-")
        self.val_int16  = QLabel("-")
        self.val_uint16 = QLabel("-")
        self.val_int32  = QLabel("-")
        self.val_uint32 = QLabel("-")
        
        for lbl in (self.val_offset, self.val_hex, self.val_bin, self.val_int8, self.val_uint8, self.val_int16, self.val_uint16, self.val_int32, self.val_uint32):
            lbl.setProperty("class", "value")
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            
        data_layout.addRow("Offset:", self.val_offset)
        data_layout.addRow("Hex:", self.val_hex)
        data_layout.addRow("Binary:", self.val_bin)
        data_layout.addRow("Int8:", self.val_int8)
        data_layout.addRow("UInt8:", self.val_uint8)
        data_layout.addRow("Int16:", self.val_int16)
        data_layout.addRow("UInt16:", self.val_uint16)
        data_layout.addRow("Int32:", self.val_int32)
        data_layout.addRow("UInt32:", self.val_uint32)
        main_layout.addWidget(self.grp_data)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Selection Info ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        self.grp_sel = QGroupBox("Selection Information")
        sel_layout = QFormLayout(self.grp_sel)
        sel_layout.setContentsMargins(10, 15, 10, 10)
        
        self.sel_start  = QLabel("-")
        self.sel_end    = QLabel("-")
        self.sel_length = QLabel("-")
        
        for lbl in (self.sel_start, self.sel_end, self.sel_length):
            lbl.setProperty("class", "value")
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            
        sel_layout.addRow("Start:", self.sel_start)
        sel_layout.addRow("End:", self.sel_end)
        sel_layout.addRow("Length:", self.sel_length)
        main_layout.addWidget(self.grp_sel)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ File Info ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        self.grp_file = QGroupBox("File Information")
        file_layout = QFormLayout(self.grp_file)
        file_layout.setContentsMargins(10, 15, 10, 10)
        
        self.file_name = QLabel("-")
        self.file_size = QLabel("-")
        self.file_crc  = QLabel("-")
        self.file_sha  = QLabel("-")
        self.file_sha.setWordWrap(True)
        
        for lbl in (self.file_name, self.file_size, self.file_crc, self.file_sha):
            lbl.setProperty("class", "value")
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            
        file_layout.addRow("Name:", self.file_name)
        file_layout.addRow("Size:", self.file_size)
        file_layout.addRow("CRC32:", self.file_crc)
        file_layout.addRow("SHA256:", self.file_sha)
        main_layout.addWidget(self.grp_file)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Bookmarks ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        self.grp_bookmarks = QGroupBox("Bookmarks")
        bk_layout = QVBoxLayout(self.grp_bookmarks)
        bk_layout.setContentsMargins(5, 10, 5, 5)
        
        self.bookmarks_list = QListWidget()
        self.bookmarks_list.setStyleSheet("""
            QListWidget { background-color: #12141d; border: 1px solid #1f2233; color: #ffffff; }
            QListWidget::item { padding: 4px; }
            QListWidget::item:selected { background-color: #004488; }
        """)
        self.bookmarks_list.itemDoubleClicked.connect(self._on_bookmark_double_clicked)
        bk_layout.addWidget(self.bookmarks_list)
        
        self.btn_del_bookmark = QPushButton("Remove Selected Bookmark")
        self.btn_del_bookmark.setStyleSheet("background-color: #2a2d3d; color: #ff3131; border: 1px solid #ff3131; border-radius: 3px; padding: 3px;")
        self.btn_del_bookmark.clicked.connect(self._on_remove_bookmark_clicked)
        bk_layout.addWidget(self.btn_del_bookmark)
        main_layout.addWidget(self.grp_bookmarks)

        main_layout.addStretch()

        # Connections
        event_bus.cursor_moved.connect(self._on_cursor_moved)
        event_bus.selection_changed.connect(self._on_selection_changed)
        event_bus.document_modified.connect(self._on_document_modified)
        event_bus.bookmarks_changed.connect(self._on_bookmarks_changed)
        
        self._current_doc = None

    @Slot(object, int)
    def _on_cursor_moved(self, doc, offset):
        if doc != self._current_doc:
            self._current_doc = doc
            self._update_file_info(doc)
            self._on_bookmarks_changed(doc)
            
        if doc is None or offset < 0 or offset >= doc.size:
            self._clear_inspector()
            return
            
        self.val_offset.setText(f"0x{offset:08X} ({offset})")
        
        # Read up to 4 bytes for inspection
        data = doc.get_data_slice(offset, offset + 4)
        if not data: return
        
        b0 = data[0]
        self.val_hex.setText(f"{b0:02X}")
        self.val_bin.setText(f"{b0:08b}")
        self.val_int8.setText(str(struct.unpack('<b', bytes([b0]))[0]))
        self.val_uint8.setText(str(b0))
        
        if len(data) >= 2:
            self.val_int16.setText(str(struct.unpack('<h', data[:2])[0]))
            self.val_uint16.setText(str(struct.unpack('<H', data[:2])[0]))
        else:
            self.val_int16.setText("-")
            self.val_uint16.setText("-")
            
        if len(data) >= 4:
            self.val_int32.setText(str(struct.unpack('<i', data[:4])[0]))
            self.val_uint32.setText(str(struct.unpack('<I', data[:4])[0]))
        else:
            self.val_int32.setText("-")
            self.val_uint32.setText("-")

    @Slot(object, int, int)
    def _on_selection_changed(self, doc, start, length):
        if doc != self._current_doc:
            self._current_doc = doc
            self._update_file_info(doc)
            self._on_bookmarks_changed(doc)
            
        if length <= 1:
            self.sel_start.setText("-")
            self.sel_end.setText("-")
            self.sel_length.setText("-")
            return
            
        end = start + length - 1
        self.sel_start.setText(f"0x{start:08X}")
        self.sel_end.setText(f"0x{end:08X}")
        self.sel_length.setText(f"0x{length:X} ({length:,})")

    @Slot(object)
    def _on_document_modified(self, doc):
        if self._current_doc == doc:
            self._update_file_info(doc, force_hash=False) # hashes are invalidated

    def _update_file_info(self, doc, force_hash=False):
        if not doc:
            self.file_name.setText("-")
            self.file_size.setText("-")
            self.file_crc.setText("-")
            self.file_sha.setText("-")
            return
            
        self.file_name.setText(doc.file_name + (" *" if doc.is_modified else ""))
        self.file_size.setText(f"0x{doc.size:X} ({doc.size:,} bytes)")
        
        if not doc._crc32 or not doc._sha256:
            if force_hash:
                doc.calculate_hashes()
                self.file_crc.setText(doc._crc32)
                self.file_sha.setText(doc._sha256)
            else:
                self.file_crc.setText("Not calculated")
                self.file_sha.setText("Not calculated")
        else:
            self.file_crc.setText(doc._crc32)
            self.file_sha.setText(doc._sha256)

    def _clear_inspector(self):
        self.val_offset.setText("-")
        self.val_hex.setText("-")
        self.val_bin.setText("-")
        self.val_int8.setText("-")
        self.val_uint8.setText("-")
        self.val_int16.setText("-")
        self.val_uint16.setText("-")
        self.val_int32.setText("-")
        self.val_uint32.setText("-")

    @Slot(object)
    def _on_bookmarks_changed(self, doc):
        if doc != self._current_doc:
            return
        self.bookmarks_list.clear()
        if not doc: return
        for offset in sorted(doc.bookmarks.keys()):
            bm = doc.bookmarks[offset]
            item = QListWidgetItem(f"0x{offset:08X} - {bm['name']}")
            item.setData(Qt.ItemDataRole.UserRole, offset)
            self.bookmarks_list.addItem(item)
            
    def _on_bookmark_double_clicked(self, item):
        offset = item.data(Qt.ItemDataRole.UserRole)
        # Find active HexEditorTab and scroll to it
        main_win = self.window()
        if hasattr(main_win, 'hex_tabs'):
            current_tab = main_win.hex_tabs.currentWidget()
            if current_tab and hasattr(current_tab, 'hex_view'):
                current_tab.hex_view.clearSelection()
                row = offset // 16
                col = offset % 16
                idx = current_tab.hex_model.index(row, col)
                from PySide6.QtCore import QItemSelectionModel
                select_flag = QItemSelectionModel.SelectionFlag.Select if hasattr(QItemSelectionModel, 'SelectionFlag') else QItemSelectionModel.SelectionFlag.Select
                current_tab.hex_view.selectionModel().select(idx, select_flag)
                current_tab.hex_view.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _on_remove_bookmark_clicked(self):
        item = self.bookmarks_list.currentItem()
        if item and self._current_doc:
            offset = item.data(Qt.ItemDataRole.UserRole)
            self._current_doc.remove_bookmark(offset)

class HexSearchBar(QFrame):
    def __init__(self, hex_view, hex_model, parent=None):
        super().__init__(parent)
        self.hex_view = hex_view
        self.hex_model = hex_model
        self._results = []
        self._current_idx = -1
        
        self.setObjectName("HexSearchBar")
        self.setStyleSheet("""
            QFrame#HexSearchBar {
                background-color: #1a1d2e;
                border: 1px solid #00f3ff;
                border-radius: 4px;
            }
            QLabel { color: #00f3ff; font-weight: bold; font-size: 11px; }
            QLineEdit {
                background-color: #12141d; color: #ffffff;
                border: 1px solid #1f2233; border-radius: 2px; padding: 2px 4px;
                font-family: Consolas, monospace; font-size: 11px;
            }
            QLineEdit:focus { border-color: #00f3ff; }
            QComboBox {
                background-color: #12141d; color: #ffffff;
                border: 1px solid #1f2233; border-radius: 2px; padding: 2px 4px;
                font-size: 11px;
            }
            QPushButton {
                background-color: #1a1d2e; color: #00f3ff;
                border: 1px solid #1f2233; border-radius: 2px;
                padding: 2px 6px; font-weight: bold; font-size: 11px;
            }
            QPushButton:hover { background-color: #00f3ff; color: #000000; }
            QPushButton#btnClose { border: none; color: #ff5555; font-size: 12px; font-weight: bold; }
            QPushButton#btnClose:hover { background-color: #ff5555; color: #ffffff; }
        """)
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(6)
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Find...")
        self.search_input.setMinimumWidth(150)
        self.search_input.returnPressed.connect(self._on_enter_pressed)
        
        self.btn_find = QPushButton("Find")
        self.btn_find.setToolTip("Run Search")
        self.btn_find.clicked.connect(self._run_search)
        
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Hex Value", "Text"])
        
        self.lbl_count = QLabel("0 of 0")
        self.lbl_count.setMinimumWidth(50)
        self.lbl_count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.btn_prev = QPushButton("ÃƒÂ¢Ã¢â‚¬â€œÃ‚Â²")
        self.btn_prev.setToolTip("Previous (Shift+F3)")
        self.btn_prev.clicked.connect(self._go_prev)
        
        self.btn_next = QPushButton("ÃƒÂ¢Ã¢â‚¬â€œÃ‚Â¼")
        self.btn_next.setToolTip("Next (F3)")
        self.btn_next.clicked.connect(self._go_next)
        
        self.btn_close = QPushButton("ÃƒÂ¢Ã…â€œÃ¢â‚¬Â¢")
        self.btn_close.setObjectName("btnClose")
        self.btn_close.clicked.connect(self.hide)
        
        layout.addWidget(self.type_combo)
        layout.addWidget(self.search_input)
        layout.addWidget(self.btn_find)
        layout.addWidget(self.lbl_count)
        layout.addWidget(self.btn_prev)
        layout.addWidget(self.btn_next)
        layout.addWidget(self.btn_close)
        
        self.search_input.textChanged.connect(self._on_query_changed)
        self.type_combo.currentIndexChanged.connect(self._on_query_changed)
        
    def _on_query_changed(self):
        """Reset results when query changes so next Enter/Find does a fresh search."""
        self._results.clear()
        self._current_idx = -1
        self.lbl_count.setText("0 of 0")

    def _on_enter_pressed(self):
        """On Enter: run search if no results yet, otherwise go next."""
        if not self._results:
            self._run_search()
        else:
            self._go_next()

    def _run_search(self):
        query = self.search_input.text().strip()
        self._results.clear()
        self._current_idx = -1
        
        if not query:
            self.lbl_count.setText("0 of 0")
            self.hex_view.clearSelection()
            return
            
        try:
            data = bytes(self.hex_model.get_data())
        except Exception as e:
            self.lbl_count.setText("Err: data")
            return
            
        search_bytes = b""
        
        if self.type_combo.currentIndex() == 0:
            try:
                hex_str = query.replace(" ", "").replace(",", "")
                if len(hex_str) % 2 != 0:
                    self.lbl_count.setText("Odd hex len")
                    return
                search_bytes = bytes.fromhex(hex_str)
            except ValueError:
                self.lbl_count.setText("Invalid hex")
                return
        else:
            search_bytes = query.encode('ascii', errors='ignore')
            
        if not search_bytes:
            self.lbl_count.setText("Empty bytes")
            return
            
        offset = 0
        while True:
            idx = data.find(search_bytes, offset)
            if idx == -1:
                break
            self._results.append(idx)
            offset = idx + len(search_bytes)
            
        if self._results:
            self._current_idx = 0
            self._update_ui_and_selection()
        else:
            self.lbl_count.setText("0 found")
            self.hex_view.clearSelection()
            
    def _go_next(self):
        if not self._results:
            self._run_search()
        if not self._results: return
        self._current_idx = (self._current_idx + 1) % len(self._results)
        self._update_ui_and_selection()
        
    def _go_prev(self):
        if not self._results: return
        self._current_idx = (self._current_idx - 1) % len(self._results)
        self._update_ui_and_selection()
        
    def _update_ui_and_selection(self):
        if not self._results: return
        self.lbl_count.setText(f"{self._current_idx + 1} of {len(self._results)}")
        
        offset = self._results[self._current_idx]
        
        query = self.search_input.text().strip()
        if self.type_combo.currentIndex() == 0:
            hex_str = query.replace(" ", "").replace(",", "")
            length = len(hex_str) // 2
        else:
            length = len(query.encode('ascii', errors='ignore'))
        
        if length <= 0:
            return
            
        from PySide6.QtCore import QItemSelectionModel, QItemSelection, QItemSelectionRange
        from PySide6.QtWidgets import QAbstractItemView
        model = self.hex_view.model()
        sel_model = self.hex_view.selectionModel()
        
        start = offset
        end = offset + length - 1
        
        selection = QItemSelection()
        
        # Build selection row by row using QItemSelectionRange (correct PySide6 API)
        curr = start
        while curr <= end:
            row = curr // 16
            start_col = curr % 16
            end_offset_this_row = min(end, (row + 1) * 16 - 1)
            end_col = end_offset_this_row % 16
            top_left = model.index(row, start_col)
            bottom_right = model.index(row, end_col)
            if top_left.isValid() and bottom_right.isValid():
                selection.append(QItemSelectionRange(top_left, bottom_right))
            curr = end_offset_this_row + 1
            
        sel_model.select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.hex_view.scrollTo(model.index(start // 16, 0),
                               QAbstractItemView.ScrollHint.PositionAtCenter)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            self.hex_view.setFocus()
        else:
            super().keyPressEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._reposition()

    def _reposition(self):
        """Move the bar to the top-right corner of the parent hex_view."""
        pv = self.parentWidget()  # parent is hex_view
        if pv:
            hint = self.sizeHint()
            sb_w = max(hint.width(), 430)
            sb_h = max(hint.height(), 32)
            margin_right = 20
            margin_top = 10
            x = pv.width() - sb_w - margin_right
            self.setGeometry(x, margin_top, sb_w, sb_h)

class HexAsciiDelegate(QStyledItemDelegate):
    """
    Delegate for the Decoded Text (ASCII) column 16.
    Highlights characters in real-time corresponding to the active byte selection,
    giving professional dual-side synchronized selection matching HxD / 010 Editor.
    """
    def __init__(self, tab, parent=None):
        super().__init__(parent)
        self.tab = tab
        self._cached_char_w = None
        self._cached_char_h = None
        self._cached_ascent = None
        self._font_key = None

    def paint(self, painter, option, index):
        if not index.isValid():
            return
        
        row = index.row()
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        if not text:
            return

        painter.save()
        rect = option.rect
        painter.setFont(option.font)
        
        font_key = (option.font.family(), option.font.pointSize(), option.font.weight())
        if self._font_key != font_key or self._cached_char_w is None:
            fm = painter.fontMetrics()
            self._cached_char_w = max(1, fm.horizontalAdvance('M'))
            self._cached_char_h = fm.height()
            self._cached_ascent = fm.ascent()
            self._font_key = font_key
            
        char_w = self._cached_char_w
        char_h = self._cached_char_h
        ascent = self._cached_ascent
        
        pad_x = 4
        y_text = rect.top() + (rect.height() - char_h) // 2 + ascent
        y_bg = rect.top()
        h_bg = rect.height()
        
        sel_range = self.tab.get_selected_range()
        if sel_range[0] is not None and sel_range[1] and sel_range[1] > 0:
            sel_start = sel_range[0]
            sel_end = sel_start + sel_range[1] - 1
        else:
            sel_start, sel_end = -1, -1

        row_start = row * 16
        is_light = getattr(self.tab.hex_model, 'is_light_mode', False)
        sel_bg_color = QColor("#bfdbfe") if is_light else QColor("#1b4b5e")
        sel_fg_color = QColor("#1e3a8a") if is_light else QColor("#ffffff")
        default_fg_color = index.data(Qt.ItemDataRole.ForegroundRole)
        if not isinstance(default_fg_color, QColor):
            default_fg_color = QColor("#4a4a4a") if is_light else QColor("#888888")

        for i, ch in enumerate(text):
            byte_off = row_start + i
            is_selected = (sel_start <= byte_off <= sel_end)
            x_char = rect.left() + pad_x + i * char_w
            
            if is_selected:
                painter.fillRect(QRect(x_char, y_bg, char_w, h_bg), sel_bg_color)
                painter.setPen(sel_fg_color)
            else:
                painter.setPen(default_fg_color)
            
            painter.drawText(x_char, y_text, ch)

        painter.restore()


class HexEditorTab(QWidget):
    log_signal = Signal(str)
    modified_signal = Signal()  # Emitted when document is modified

    def __init__(self, data=b"", parent=None):
        super().__init__(parent)
        self.parent_tool = parent
        self.file_path = None   # Track the source file path
        self._base_title = "Untitled"  # Base tab title without '*'
        self._is_modified = False
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.setHandleWidth(4)
        
        self.hex_view = QTableView()
        self.hex_view.setObjectName("HexView")
        self.hex_model = HexTableModel(data)
        self.hex_view.setModel(self.hex_model)
        
        self.hex_view.setShowGrid(False)
        self.hex_view.setWordWrap(False)
        self.hex_view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.hex_view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        font = QFont("Consolas", 11)
        self.hex_view.setFont(font)
        for i in range(16):
            self.hex_view.setColumnWidth(i, 23)
        self.hex_view.setColumnWidth(16, 145)
        self.hex_view.horizontalHeader().setMinimumSectionSize(20)
        self.hex_view.verticalHeader().setDefaultSectionSize(20)
        self.hex_view.verticalHeader().setMinimumSectionSize(20)
        self.hex_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.hex_view.verticalHeader().setFixedWidth(72)
        self.hex_view.verticalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.hex_view.horizontalHeader().setStretchLastSection(True)
        self.hex_view.horizontalHeader().setFixedHeight(25)
        
        # Attach custom delegate for column 16 (Decoded ASCII text synchronized selection)
        self.ascii_delegate = HexAsciiDelegate(self, self.hex_view)
        self.hex_view.setItemDelegateForColumn(16, self.ascii_delegate)
        
        # Normal scroll speed for the hex view viewport
        def normal_wheel_event(event):
            scroll_bar = self.hex_view.verticalScrollBar()
            delta = event.angleDelta().y()
            if delta != 0:
                step = 15 if delta > 0 else -15  # 15 rows per tick (normal reading speed)
                new_val = max(scroll_bar.minimum(), min(scroll_bar.maximum(), scroll_bar.value() - step))
                scroll_bar.setValue(new_val)
                event.accept()
        self.hex_view.wheelEvent = normal_wheel_event
        
        # Super-fast jump scroll speed for the scrollbar itself
        scroll_bar = self.hex_view.verticalScrollBar()
        from PySide6.QtCore import QObject, QEvent
        class ScrollBarFilter(QObject):
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.Wheel:
                    delta = event.angleDelta().y()
                    if delta != 0:
                        # Scroll 0.15% of the file or at least 1500 rows per tick
                        total_range = obj.maximum() - obj.minimum()
                        step = max(1500, int(total_range * 0.0015)) if delta > 0 else -max(1500, int(total_range * 0.0015))
                        new_val = max(obj.minimum(), min(obj.maximum(), obj.value() - step))
                        obj.setValue(new_val)
                        return True
                return False
        
        self.sb_filter = ScrollBarFilter(scroll_bar)
        scroll_bar.installEventFilter(self.sb_filter)
        
        self.corner_label = QLabel("Offset (h)", self.hex_view)
        self.corner_label.setStyleSheet("color: #4cd3e3; font-weight: bold; font-family: 'Consolas', monospace; font-size: 11px; background-color: #171a1d; padding-left: 4px;")
        self.corner_label.setGeometry(1, 1, 71, 23)
        self.corner_label.show()
        
        self.hex_container = QWidget()
        self.hex_hlayout = QHBoxLayout(self.hex_container)
        self.hex_hlayout.setContentsMargins(0, 0, 0, 0)
        self.hex_hlayout.setSpacing(0)
        
        self.hex_minimap = HexMinimap(self.hex_view, self.hex_model)
        
        self.hex_hlayout.addWidget(self.hex_view)
        self.hex_hlayout.addWidget(self.hex_minimap)
        
        self.splitter.addWidget(self.hex_container)
        
        self.main_layout.addWidget(self.splitter)
        
        # Instantiate the floating search bar overlay
        self.search_bar = HexSearchBar(self.hex_view, self.hex_model, self.hex_view)
        self.search_bar.hide()
        
        self.setup_shortcuts()
        self.hex_view.customContextMenuRequested.connect(self.show_hex_context_menu)

        # Connect document modification signal for modified indicator
        from core_workspace import event_bus
        event_bus.document_modified.connect(self._on_document_modified)
        
        # Connect selection and cursor signals
        self.hex_view.selectionModel().selectionChanged.connect(self._emit_selection)
        self.hex_view.selectionModel().currentChanged.connect(self._emit_cursor)

        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Linear (Sequential) Selection ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        # Override mouse events so dragging selects row-by-row (linear),
        # not a rectangular block.
        self._sel_anchor_offset = None   # byte offset where drag started

        def _linear_select(start_offset, end_offset):
            """Select all bytes between start_offset and end_offset linearly."""
            from PySide6.QtCore import QItemSelection, QItemSelectionRange, QItemSelectionModel
            if start_offset > end_offset:
                start_offset, end_offset = end_offset, start_offset
            self._cached_sel_range = (start_offset, end_offset - start_offset + 1)
            selection = QItemSelection()
            curr = start_offset
            while curr <= end_offset:
                row = curr // 16
                start_col = curr % 16
                end_this_row = min(end_offset, (row + 1) * 16 - 1)
                end_col = end_this_row % 16
                tl = self.hex_model.index(row, start_col)
                br = self.hex_model.index(row, end_col)
                selection.append(QItemSelectionRange(tl, br))
                curr = end_this_row + 1
            self.hex_view.selectionModel().select(
                selection, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
            self.hex_view.viewport().update()

        def _get_offset_from_pos(pos):
            idx = self.hex_view.indexAt(pos)
            if not idx.isValid():
                return None
            doc = getattr(self.hex_model, 'document', None)
            doc_size = doc.size if doc else 0
            if doc_size <= 0:
                return None
            if idx.column() < 16:
                off = idx.row() * 16 + idx.column()
                return min(off, doc_size - 1)
            elif idx.column() == 16:
                col_x = self.hex_view.columnViewportPosition(16)
                fm = self.hex_view.fontMetrics()
                char_w = max(1, fm.horizontalAdvance('M'))
                click_x = pos.x() - col_x - 4
                char_col = max(0, min(15, int(click_x // char_w)))
                off = idx.row() * 16 + char_col
                return min(off, doc_size - 1)
            return None

        def _hex_mouse_press(event):
            from PySide6.QtCore import Qt as _Qt
            offset = _get_offset_from_pos(event.pos())
            if offset is not None:
                if event.button() == _Qt.MouseButton.RightButton:
                    # Check if right-click is inside the existing active selection
                    sel_start, sel_count = self.get_selected_range()
                    if sel_start is not None and sel_count and (sel_start <= offset < sel_start + sel_count):
                        # Right-clicked INSIDE selection -> preserve selection intact!
                        event.accept()
                        return
                    # Right-clicked OUTSIDE selection -> select the single clicked byte
                    self._sel_anchor_offset = offset
                    _linear_select(offset, offset)
                    event.accept()
                    return
                elif event.button() == _Qt.MouseButton.LeftButton:
                    self._sel_anchor_offset = offset
                    _linear_select(offset, offset)
                    event.accept()
                    return
            else:
                self._sel_anchor_offset = None
                type(self.hex_view).mousePressEvent(self.hex_view, event)

        def _hex_mouse_move(event):
            from PySide6.QtCore import Qt as _Qt
            if (event.buttons() & _Qt.MouseButton.LeftButton) and self._sel_anchor_offset is not None:
                curr_offset = _get_offset_from_pos(event.pos())
                if curr_offset is not None:
                    if curr_offset == getattr(self, '_last_drag_offset', None):
                        event.accept()
                        return
                    self._last_drag_offset = curr_offset
                    _linear_select(self._sel_anchor_offset, curr_offset)
                    event.accept()
                    return
            type(self.hex_view).mouseMoveEvent(self.hex_view, event)

        def _hex_mouse_release(event):
            self._sel_anchor_offset = None
            self._last_drag_offset = None
            type(self.hex_view).mouseReleaseEvent(self.hex_view, event)

        self.hex_view.mousePressEvent   = _hex_mouse_press
        self.hex_view.mouseMoveEvent    = _hex_mouse_move
        self.hex_view.mouseReleaseEvent = _hex_mouse_release

    def goto_offset(self, offset: int, length: int = 1):
        """Scroll to the specified offset, center it, and select length bytes linearly."""
        if not hasattr(self, 'hex_model') or self.hex_model is None:
            return
        doc = getattr(self.hex_model, 'document', None)
        total_len = getattr(doc, 'size', 0) if doc else 0
        if total_len == 0 and hasattr(self.hex_model, 'get_data'):
            total_len = len(self.hex_model.get_data() or b"")
        if total_len == 0:
            return
        
        offset = max(0, min(offset, total_len - 1))
        length = max(1, min(length, total_len - offset))
        end = offset + length - 1
        
        from PySide6.QtCore import QItemSelection, QItemSelectionRange, QItemSelectionModel
        from PySide6.QtWidgets import QAbstractItemView
        
        model = self.hex_model
        sel_model = self.hex_view.selectionModel()
        
        selection = QItemSelection()
        curr = offset
        while curr <= end:
            row = curr // 16
            start_col = curr % 16
            end_offset_this_row = min(end, (row + 1) * 16 - 1)
            end_col = end_offset_this_row % 16
            top_left = model.index(row, start_col)
            bottom_right = model.index(row, end_col)
            if top_left.isValid() and bottom_right.isValid():
                selection.append(QItemSelectionRange(top_left, bottom_right))
            curr = end_offset_this_row + 1
            
        self._cached_sel_range = (offset, length)
        sel_model.select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        target_idx = model.index(offset // 16, offset % 16)
        if target_idx.isValid():
            sel_model.setCurrentIndex(target_idx, QItemSelectionModel.SelectionFlag.NoUpdate)
            self.hex_view.scrollTo(model.index(offset // 16, 0),
                                   QAbstractItemView.ScrollHint.PositionAtCenter)
        self.hex_view.viewport().update()
        self.hex_view.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'search_bar') and self.search_bar and self.search_bar.isVisible():
            self.search_bar._reposition()

    def _emit_selection(self, selected, deselected):
        if getattr(self, '_sel_anchor_offset', None) is None:
            self._cached_sel_range = None
        self.hex_view.viewport().update()
        start, count = self.get_selected_range()
        from core_workspace import event_bus
        if start is not None and count is not None:
            event_bus.selection_changed.emit(self.hex_model.document, start, count)
        else:
            event_bus.selection_changed.emit(self.hex_model.document, -1, 0)

    def _emit_cursor(self, current, previous):
        self.hex_view.viewport().update()
        if current.isValid():
            offset = current.row() * 16 + current.column()
            from core_workspace import event_bus
            event_bus.cursor_moved.emit(self.hex_model.document, offset)

    def _on_document_modified(self, doc):
        """Mark the tab as modified when its document changes."""
        if hasattr(self, 'hex_model') and doc == self.hex_model.document:
            if not self._is_modified:
                self._is_modified = True
                self.modified_signal.emit()

    def set_base_title(self, title):
        """Set the base title (without '*') for this tab."""
        self._base_title = title
        self._refresh_tab_title()

    def _refresh_tab_title(self):
        """Update parent QTabWidget tab text with modified indicator."""
        parent = self.parent()
        if isinstance(parent, QTabWidget):
            idx = parent.indexOf(self)
        else:
            # Walk up to find QTabWidget
            p = self.parent()
            while p and not isinstance(p, QTabWidget):
                p = p.parent()
            if p:
                idx = p.indexOf(self)
                parent = p
            else:
                return
        if idx >= 0:
            title = ("* " if self._is_modified else "") + self._base_title
            parent.setTabText(idx, title)

    def mark_clean(self):
        """Mark the tab as clean (saved)."""
        self._is_modified = False
        self._refresh_tab_title()

    def do_undo(self):
        doc = self.hex_model.document
        if not doc.undo_stack:
            self.log_signal.emit("[INFO] Nothing to undo.")
            return
        action = doc.undo_stack.pop()
        doc.redo_stack.append(action)
        atype = action['type']
        # Temporarily mark not modified during undo to avoid double-trigger
        if atype == 'edit':
            doc._data[action['offset']] = action['old_val']
        elif atype == 'edit_block':
            off = action['offset']
            doc._data[off:off+len(action['old_val'])] = action['old_val']
        elif atype == 'insert':
            off = action['offset']
            del doc._data[off:off+action['length']]
        elif atype == 'remove':
            off = action['offset']
            doc._data[off:off] = action['old_val']
        self.hex_model.layoutChanged.emit()
        self.log_signal.emit(f"[INFO] Undo: {atype}")

    def do_redo(self):
        doc = self.hex_model.document
        if not doc.redo_stack:
            self.log_signal.emit("[INFO] Nothing to redo.")
            return
        action = doc.redo_stack.pop()
        doc.undo_stack.append(action)
        atype = action['type']
        if atype == 'edit':
            doc._data[action['offset']] = action['new_val']
        elif atype == 'edit_block':
            off = action['offset']
            doc._data[off:off+len(action['new_val'])] = action['new_val']
        elif atype == 'insert':
            off = action['offset']
            doc._data[off:off] = b'\x00' * action['length']
        elif atype == 'remove':
            off = action['offset']
            old = action['old_val']
            del doc._data[off:off+len(old)]
        self.hex_model.layoutChanged.emit()
        self.log_signal.emit(f"[INFO] Redo: {atype}")

    def setup_shortcuts(self):
        self.shortcut_delete = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.hex_view)
        self.shortcut_delete.activated.connect(self.delete_selected_data)
        
        self.shortcut_backspace = QShortcut(QKeySequence(Qt.Key.Key_Backspace), self.hex_view)
        self.shortcut_backspace.activated.connect(self.delete_selected_data)
        
        self.shortcut_find = QShortcut(QKeySequence("Ctrl+F"), self)
        self.shortcut_find.activated.connect(self.show_find_dialog)
        
        self.shortcut_find_next = QShortcut(QKeySequence("F3"), self)
        self.shortcut_find_next.activated.connect(self._find_next)
        
        self.shortcut_find_prev = QShortcut(QKeySequence("Shift+F3"), self)
        self.shortcut_find_prev.activated.connect(self._find_prev)
        
        self.shortcut_select_block = QShortcut(QKeySequence("Ctrl+E"), self.hex_view)
        self.shortcut_select_block.activated.connect(self.show_select_block_dialog)
        
        self.shortcut_goto = QShortcut(QKeySequence("Ctrl+G"), self.hex_view)
        self.shortcut_goto.activated.connect(self.show_goto_dialog)
        
        self.shortcut_copy = QShortcut(QKeySequence("Ctrl+C"), self.hex_view)
        self.shortcut_copy.activated.connect(self.copy_hex_data)
        
        self.shortcut_cut = QShortcut(QKeySequence("Ctrl+X"), self.hex_view)
        self.shortcut_cut.activated.connect(self.cut_selected_data)
        
        self.shortcut_paste_insert = QShortcut(QKeySequence("Ctrl+V"), self.hex_view)
        self.shortcut_paste_insert.activated.connect(self.paste_insert_data)
        
        self.shortcut_paste_write = QShortcut(QKeySequence("Ctrl+B"), self.hex_view)
        self.shortcut_paste_write.activated.connect(self.paste_write_data)

        self.shortcut_undo = QShortcut(QKeySequence("Ctrl+Z"), self.hex_view)
        self.shortcut_undo.activated.connect(self.do_undo)

        self.shortcut_redo = QShortcut(QKeySequence("Ctrl+Y"), self.hex_view)
        self.shortcut_redo.activated.connect(self.do_redo)

    def get_selected_range(self):
        if getattr(self, '_cached_sel_range', None) is not None:
            return self._cached_sel_range
        selection = self.hex_view.selectionModel().selectedIndexes()
        if not selection: return None, None
        offsets = []
        for index in selection:
            col = index.column()
            if col < 16: offsets.append(index.row() * 16 + col)
            else:
                for c in range(16): offsets.append(index.row() * 16 + c)
        if not offsets: return None, None
        self._cached_sel_range = (min(offsets), max(offsets) - min(offsets) + 1)
        return self._cached_sel_range

    def copy_hex_data(self):
        start, count = self.get_selected_range()
        if start is not None:
            data = self.hex_model.get_data()[start:start+count]
            hex_str = " ".join(f"{b:02X}" for b in data)
            QApplication.clipboard().setText(hex_str)
            self.log_signal.emit(f"[INFO] Copied {count} bytes as HEX")

    def copy_text_data(self):
        start, count = self.get_selected_range()
        if start is not None:
            data = self.hex_model.get_data()[start:start+count]
            ascii_text = "".join(self.hex_model.CHARS_LOOKUP[b] for b in data)
            QApplication.clipboard().setText(ascii_text)
            self.log_signal.emit(f"[INFO] Copied {count} bytes as TEXT")

    def delete_selected_data(self):
        start, count = self.get_selected_range()
        if start is not None:
            self.hex_model.remove_bytes(start, count)
            self.log_signal.emit(f"[INFO] Deleted {count} bytes at 0x{start:08X}")

    def cut_selected_data(self):
        start, count = self.get_selected_range()
        if start is not None:
            self.copy_hex_data()
            self.hex_model.remove_bytes(start, count)
            self.log_signal.emit(f"[INFO] Cut {count} bytes at 0x{start:08X}")

    def get_clipboard_bytes(self):
        text = QApplication.clipboard().text().strip()
        try:
            clean_hex = text.replace(" ", "").replace("\n", "").replace("\r", "")
            return bytes.fromhex(clean_hex)
        except ValueError:
            return None

    def paste_insert_data(self):
        start, _ = self.get_selected_range()
        if start is None: return
        data = self.get_clipboard_bytes()
        if data:
            self.hex_model.insert_bytes(start, len(data), data)
            self.log_signal.emit(f"[INFO] Pasted (Insert) {len(data)} bytes at 0x{start:08X}")

    def paste_write_data(self):
        start, _ = self.get_selected_range()
        if start is None: return
        data = self.get_clipboard_bytes()
        if data:
            self.hex_model.replace_bytes(start, data)
            self.log_signal.emit(f"[INFO] Pasted (Write) {len(data)} bytes at 0x{start:08X}")

    def fill_selection(self):
        start, count = self.get_selected_range()
        if start is None or count == 0:
            self.log_signal.emit("[ERROR] No selection to fill.")
            return
            
        dialog = HexFillDialog(self)
        if dialog.exec():
            fill_bytes = dialog.get_fill_bytes()
            if not fill_bytes:
                self.log_signal.emit("[ERROR] Invalid fill hex.")
                return
                
            # If fill_bytes is a pattern (e.g., 2 bytes), repeat it to fill 'count' bytes
            repeats = (count // len(fill_bytes)) + 1
            full_fill = (fill_bytes * repeats)[:count]
            
            self.hex_model.replace_bytes(start, full_fill)
            self.log_signal.emit(f"[INFO] Filled {count} bytes at 0x{start:X}")

    def add_bookmark_dialog(self, offset):
        dialog = AddBookmarkDialog(offset, self)
        if dialog.exec():
            name = dialog.get_name()
            if name:
                self.hex_model.document.add_bookmark(offset, name)
                self.log_signal.emit(f"[INFO] Bookmark '{name}' added at 0x{offset:X}")

    def show_select_block_dialog(self):
        dialog = HexSelectBlockDialog(self)
        if dialog.exec():
            start, end = dialog.get_offsets()
            if start is not None and end is not None and end >= start:
                self.hex_view.clearSelection()
                model = self.hex_model
                sel_model = self.hex_view.selectionModel()
                
                # Create a selection block
                from PySide6.QtCore import QItemSelection, QItemSelectionRange
                selection = QItemSelection()
                
                curr_offset = start
                while curr_offset <= end:
                    row = curr_offset // 16
                    start_col = curr_offset % 16
                    end_offset_this_row = min(end, (row + 1) * 16 - 1)
                    end_col = end_offset_this_row % 16
                    
                    top_left = model.index(row, start_col)
                    bottom_right = model.index(row, end_col)
                    selection.append(QItemSelectionRange(top_left, bottom_right))
                    
                    curr_offset = end_offset_this_row + 1
                    
                from PySide6.QtCore import QItemSelectionModel
                select_flag = QItemSelectionModel.SelectionFlag.Select if hasattr(QItemSelectionModel, 'SelectionFlag') else QItemSelectionModel.SelectionFlag.Select
                sel_model.select(selection, select_flag)
                self.hex_view.scrollTo(model.index(start // 16, 0))

    def show_find_dialog(self):
        # Prefer the integrated top Hex Viewer search bar if available
        if hasattr(self, 'parent_tool') and hasattr(self.parent_tool, 'hex_search_input'):
            self.parent_tool.hex_search_input.setFocus()
            self.parent_tool.hex_search_input.selectAll()
            return
        if hasattr(self, 'search_bar') and self.search_bar:
            if self.search_bar.isVisible():
                self.search_bar.search_input.setFocus()
                self.search_bar.search_input.selectAll()
            else:
                self.search_bar.show()
                self.search_bar.raise_()
                self.search_bar.search_input.setFocus()
                self.search_bar.search_input.selectAll()

    def _find_next(self):
        if hasattr(self, 'parent_tool') and hasattr(self.parent_tool, '_on_hex_search_next'):
            self.parent_tool._on_hex_search_next()
            return
        if hasattr(self, 'search_bar'):
            self.search_bar._go_next()

    def _find_prev(self):
        if hasattr(self, 'parent_tool') and hasattr(self.parent_tool, '_on_hex_search_prev'):
            self.parent_tool._on_hex_search_prev()
            return
        if hasattr(self, 'search_bar'):
            self.search_bar._go_prev()

    def show_goto_dialog(self):
        doc_size = self.hex_model.document.size if hasattr(self.hex_model, 'document') else len(self.hex_model.get_data())
        dialog = GotoOffsetDialog(doc_size, self)
        if dialog.exec():
            offset = dialog.get_offset()
            if offset is not None and 0 <= offset < doc_size:
                self.hex_view.clearSelection()
                row = offset // 16
                col = offset % 16
                idx = self.hex_model.index(row, col)
                from PySide6.QtCore import QItemSelectionModel
                select_flag = QItemSelectionModel.SelectionFlag.Select if hasattr(QItemSelectionModel, 'SelectionFlag') else QItemSelectionModel.SelectionFlag.Select
                self.hex_view.selectionModel().select(idx, select_flag)
                self.hex_view.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtCenter)
            else:
                self.log_signal.emit(f"[ERROR] Invalid offset.")

    def extract_selection_to_file(self):
        start, count = self.get_selected_range()
        if start is None or count == 0: return
        from PySide6.QtWidgets import QFileDialog
        file_path, _ = QFileDialog.getSaveFileName(self, "Extract to File", "", "Binary Files (*.bin);;All Files (*)")
        if file_path:
            data = bytes(self.hex_model.get_data()[start:start+count])
            with open(file_path, 'wb') as f:
                f.write(data)
            self.log_signal.emit(f"[INFO] Extracted {count} bytes to {file_path}")

    def replace_selection_from_file(self):
        start, count = self.get_selected_range()
        if start is None: return
        from PySide6.QtWidgets import QFileDialog
        file_path, _ = QFileDialog.getOpenFileName(self, "Replace from File", "", "All Files (*)")
        if file_path:
            with open(file_path, 'rb') as f:
                new_data = f.read()
            self.hex_model.replace_bytes(start, new_data)
            self.log_signal.emit(f"[INFO] Replaced bytes from {file_path}")

    def copy_offset_hex(self):
        index = self.hex_view.currentIndex()
        if not index.isValid(): return
        offset = index.row() * 16 + index.column()
        QApplication.clipboard().setText(f"0x{offset:08X}")
        self.log_signal.emit(f"[INFO] Offset copied: 0x{offset:08X}")

    def compute_selection_hashes(self):
        import hashlib, binascii
        start, count = self.get_selected_range()
        if start is None or count == 0:
            # Hash entire file
            data = bytes(self.hex_model.get_data())
            start = 0
            count = len(data)
        else:
            data = bytes(self.hex_model.get_data()[start:start+count])
        crc = binascii.crc32(data) & 0xFFFFFFFF
        sha = hashlib.sha256(data).hexdigest()
        msg = f"Selection: 0x{start:08X} ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ 0x{start+count-1:08X} ({count} bytes)\nCRC32:  {crc:#010X}\nSHA256: {sha}"
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox(self)
        box.setWindowTitle("Hash / Checksum")
        box.setText(msg)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()
        self.log_signal.emit(f"[INFO] CRC32={crc:#010X}  SHA256={sha[:16]}...")

    def show_select_blank_dialog(self):
        start, count = self.get_selected_range()
        if start is None or count == 0:
            idx = self.hex_view.currentIndex()
            if idx.isValid() and idx.column() < 16:
                start = idx.row() * 16 + idx.column()
                count = 1
            else:
                self.log_signal.emit("[WARN] Please select a byte range to blank.")
                return

        dialog = SelectBlankDialog(self, start=start, count=count)
        if dialog.exec():
            fill_byte = dialog.get_fill_byte()
            fill_data = fill_byte * count
            self.hex_model.replace_bytes(start, fill_data)
            hex_name = "FF" if fill_byte == b"\xFF" else "00"
            self.log_signal.emit(f"[INFO] Select Blank: filled {count:,} bytes with {hex_name} at 0x{start:08X} - 0x{start+count-1:08X}")

    def show_hex_context_menu(self, pos):
        index = self.hex_view.indexAt(pos)
        if not index.isValid(): return
        
        menu = QMenu(self)

        # -------------------- Edit --------------------
        menu.addAction("Select Blank...", self.show_select_blank_dialog)
        menu.addAction("Fill Selection...", self.fill_selection)
        menu.addAction("Delete Selection", self.delete_selected_data)
        menu.addAction("Extract Selection -> File", self.extract_selection_to_file)
        menu.addAction("Replace Selection <- File", self.replace_selection_from_file)
        menu.addSeparator()
        menu.addAction("CRC32 / SHA256...", self.compute_selection_hashes)
        menu.addSeparator()
        menu.addAction("Select Block...", self.show_select_block_dialog)
        menu.addAction("Find...", self.show_find_dialog)
        menu.addSeparator()
        
        # -------------------- Read-Only --------------------
        doc = self.hex_model.document
        ro_text = "Read-Only Mode (ON) - Click to Disable" if doc.is_read_only else "Read-Only Mode (OFF) - Click to Enable"
        def _toggle_ro():
            main_win = self.window()
            if hasattr(main_win, 'toggle_tab_read_only'):
                main_win.toggle_tab_read_only(self)
        if getattr(doc, 'surface_info', None):
            menu.addAction('Surface · read-only backup').setEnabled(False)
        else:
            menu.addAction(ro_text, _toggle_ro)
        
        menu.exec(self.hex_view.viewport().mapToGlobal(pos))

class ShortcutsReferenceDialog(QDialog):
    """Quick-reference card for all keyboard shortcuts."""
    
    _SHORTCUTS = [
        ("ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Global ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬", ""),
        ("Ctrl+O", "Open BIOS File"),
        ("Ctrl+W", "Close Current Hex Tab"),
        ("Ctrl+Tab", "Next Tab"),
        ("Ctrl+Shift+Tab", "Previous Tab"),
        ("Insert", "Toggle INS / OVR Mode"),
        ("F1", "Show This Help"),
        ("", ""),
        ("ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Hex Editor ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬", ""),
        ("Ctrl+F", "Advanced Search"),
        ("Ctrl+G", "Go to Offset"),
        ("Ctrl+E", "Select Block"),
        ("Ctrl+Z", "Undo"),
        ("Ctrl+Y", "Redo"),
        ("Ctrl+C", "Copy Hex Selection"),
        ("Ctrl+X", "Cut Selection"),
        ("Ctrl+V", "Paste (Insert)"),
        ("Delete / Backspace", "Delete Selection"),
        ("", ""),
        ("ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Right-Click Menu ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬", ""),
        ("Right-Click ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ Add Bookmark...", "Add a named bookmark at cursor"),
        ("Right-Click ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ Fill Selection...", "Fill with 00 / FF / Custom"),
        ("Right-Click ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ Go to Offset...", "Jump to any HEX/DEC offset"),
        ("Right-Click ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ Read-Only Mode", "Toggle safe read-only mode"),
        ("Right-Click ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ CRC32 / SHA256", "Hash current selection or file"),
        ("Right-Click ÃƒÂ¢Ã¢â‚¬Â Ã¢â‚¬â„¢ Extract Selection", "Save selection to binary file"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Keyboard Shortcuts Reference")
        self.setMinimumSize(520, 480)
        self.setStyleSheet("""
            QDialog { background-color: #171a1d; color: #e2e8f0; }
            QTableWidget { background-color: #121518; color: #e2e8f0; gridline-color: #283038;
                           font-family: Consolas, monospace; font-size: 11px; border: 1px solid #283038; border-radius: 6px; }
            QTableWidget::item { padding: 5px 8px; }
            QTableWidget::item:selected { background-color: #3598a6; color: #ffffff; }
            QHeaderView::section { background-color: #1c2024; color: #4cd3e3; padding: 6px;
                                   font-weight: bold; border: 1px solid #283038; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 8)
        
        title = QLabel("ÃƒÂ¢Ã…â€™Ã‚Â¨  Keyboard Shortcuts")
        title.setStyleSheet("color: #00f3ff; font-size: 14px; font-weight: bold; margin-bottom: 6px;")
        layout.addWidget(title)
        
        table = QTableWidget(len(self._SHORTCUTS), 2, self)
        table.setHorizontalHeaderLabels(["Shortcut", "Action"])
        table.horizontalHeader().setStretchLastSection(True)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.verticalHeader().hide()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        
        for i, (key, action) in enumerate(self._SHORTCUTS):
            k_item = QTableWidgetItem(key)
            a_item = QTableWidgetItem(action)
            if not action:  # section header row
                k_item.setForeground(QColor("#4CAF50"))
                k_item.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                a_item.setForeground(QColor("#4CAF50"))
                for col in (0, 1):
                    table.item(i, col) if table.item(i, col) else None
            else:
                k_item.setForeground(QColor("#00f3ff"))
            table.setItem(i, 0, k_item)
            table.setItem(i, 1, a_item)
        
        layout.addWidget(table)
        
        btn_close = QPushButton("Close")
        btn_close.setStyleSheet("background-color: #1a1d2e; color: #fff; padding: 6px 20px; border: 1px solid #00f3ff; border-radius: 3px;")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

class WatermarkTerminal(QTextBrowser):
    """
    Terminal Log widget featuring a 50% opacity centered watermark
    of the R1 AI LAB logo/icon in the background.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLineWrapMode(QTextBrowser.LineWrapMode.NoWrap)
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.setReadOnly(True)
        self.setObjectName("Terminal")
        self.setPlaceholderText("Ready for input...")
        self._watermark_pixmap = None
        self._load_watermark()
        self.anchorClicked.connect(self._release_jump_selection)

    def _release_jump_selection(self, url):
        # Qt selects the activated link. At the document end, this focus rectangle
        # would otherwise expand over subsequent lines. Leave manual copies alone.
        if url.scheme() == 'hexjump':
            cursor = self.textCursor()
            if cursor.hasSelection():
                cursor.clearSelection()
                self.setTextCursor(cursor)

    def clear(self):
        # Qt may keep the clicked anchor as the current format across clear().
        super().clear()
        self.setCurrentCharFormat(QTextCharFormat())

    def append(self, text):
        """Write a report line independently of the user's selection or last link."""
        document = self.document()
        cursor = QTextCursor(document)
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.beginEditBlock()
        try:
            normal = QTextCharFormat()
            if document.isEmpty():
                cursor.setBlockCharFormat(normal)
                cursor.setCharFormat(normal)
            else:
                cursor.insertBlock(QTextBlockFormat(), normal)

            # Preserve literal spacing and '<' in plain diagnostics. Keep the rich
            # formatting and clickable jump targets generated by the report writers.
            if self._REPORT_HTML.search(text):
                start = cursor.position()
                cursor.insertHtml(text)
                if cursor.position() > start:
                    cursor.setPosition(start, QTextCursor.MoveMode.KeepAnchor)
                    decoration = QTextCharFormat()
                    decoration.setFontUnderline(False)
                    cursor.mergeCharFormat(decoration)
            else:
                cursor.insertText(text, normal)
        finally:
            cursor.endEditBlock()

    _REPORT_HTML = re.compile(
        r'<(?:a|b|br|code|div|em|font|hr|i|p|pre|span|strong|table|u)(?=[\s/>])', re.I
    )

    def _load_watermark(self):
        icon_path = get_resource_path(os.path.join("assets", "R1AILAB.png"))
        if not os.path.exists(icon_path):
            icon_path = get_resource_path(os.path.join("assets", "icon.ico"))
        if os.path.exists(icon_path):
            self._watermark_pixmap = QPixmap(icon_path)

    def paintEvent(self, event):
        vp = self.viewport()
        if self._watermark_pixmap and not self._watermark_pixmap.isNull() and vp.width() > 60 and vp.height() > 60:
            painter = QPainter(vp)
            painter.save()
            painter.setOpacity(0.125)  # 12.5% opacity watermark (reduced by 50% again)
            
            vp_w = vp.width()
            vp_h = vp.height()
            # Scale to full terminal size
            scaled = self._watermark_pixmap.scaled(
                vp.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            x = (vp_w - scaled.width()) // 2
            y = (vp_h - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
            painter.restore()
            painter.end()

        super().paintEvent(event)

class LogViewerDialog(QDialog):
    def __init__(self, parent=None):
        super(LogViewerDialog, self).__init__(parent)
        self.setWindowTitle("System Activity Logs")
        self.setMinimumSize(680, 460)
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                border: 1px solid #2d363f;
                color: #e2e8f0;
                font-family: 'Segoe UI', sans-serif;
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)

        title = QLabel("📋 SYSTEM ACTIVITY & ERROR LOGS")
        title.setStyleSheet("font-weight: 800; font-size: 13px; color: #4cd3e3; letter-spacing: 1px;")
        layout.addWidget(title)

        self.text_area = WatermarkTerminal()
        self.text_area.setReadOnly(True)
        self.text_area.setStyleSheet("background-color: #121518; color: #38bdf8; font-family: Consolas, monospace; border: 1px solid #283039; border-radius: 8px; padding: 10px; font-size: 12px;")
        layout.addWidget(self.text_area)
        
        # Load content
        if os.path.exists("app.log"):
            with open("app.log", "r", encoding="utf-8") as f:
                self.text_area.setPlainText(f.read())
        else:
            self.text_area.setPlainText("No logs found.")

        btn_close = QPushButton("Close")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3c444a, stop:1 #2d3338);
                color: #c8d6e0; border: 1px solid #4a545c; border-radius: 6px; padding: 6px 22px; font-weight: bold; font-size: 12px;
            }
            QPushButton:hover { background: #47525a; color: #ffffff; }
        """)
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

class LoadingOverlay(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.hide()
        
        self.angle = 0
        self.target_percentage = 0
        self.displayed_percentage = 0.0
        self.status_text = "Processing..."
        self.elapsed_time = 0.0
        self.estimated_time = 0.0
        self.logs = [] # Store last 3-4 log lines
        
        # Rotation animation for the scanner
        self.anim = QPropertyAnimation(self, b"rotation_angle")
        self.anim.setDuration(1200)
        self.anim.setStartValue(0)
        self.anim.setEndValue(360)
        self.anim.setLoopCount(-1)
        self.anim.setEasingCurve(QEasingCurve.Type.Linear)
        
        # Timer for elapsed time
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_time)
        self.start_timestamp = 0.0

    @Property(int)
    def rotation_angle(self):
        return self.angle

    @rotation_angle.setter
    def rotation_angle(self, value):
        self.angle = value
        self.update()

    def _update_time(self):
        if self.start_timestamp > 0:
            import time
            self.elapsed_time = time.perf_counter() - self.start_timestamp
            
            # CALIBRATED PROGRESS LOGIC (Target 10-15s)
            # 50ms interval = 20 FPS. 
            # 0.45 step = 9% per sec (~11s total)
            # 0.65 step = 13% per sec (~7s total)
            
            if self.displayed_percentage < self.target_percentage:
                diff = self.target_percentage - self.displayed_percentage
                # Dynamic adaptive speed: glides smoothly without lag or freezing
                speed = max(1.5, diff * 0.25)
                self.displayed_percentage += speed
            elif self.target_percentage == 100 and self.displayed_percentage < 100:
                # Final dash when analysis is complete
                self.displayed_percentage += 3.0 
            elif self.displayed_percentage < 99:
                # Steady, active crawl (never stops or looks frozen)
                self.displayed_percentage += 0.6
            
            if self.displayed_percentage > 100:
                self.displayed_percentage = 100
                
            self.update()

    def add_log(self, text):
        # Keep only the last 4 informative lines
        # Strip potential HTML for the overlay
        import re
        clean_text = re.sub(r'<[^>]+>', '', text)
        clean_text = clean_text.replace("[INFO]", "").replace("[SUCCESS]", "ÃƒÂ¢Ã…â€œÃ¢â‚¬Â").replace("[ERROR]", "ÃƒÂ¢Ã…â€œÃ‹Å“").strip()
        if clean_text:
            self.logs.append(clean_text)
            if len(self.logs) > 4:
                self.logs.pop(0)
            self.update()

    def set_progress(self, value):
        self.target_percentage = max(0, min(100, value))
        self.update()

    def set_status_text(self, text):
        self.status_text = text
        self.update()

    def start(self, text="Processing...", estimate=0.0):
        import time
        self.status_text = text
        self.target_percentage = 0
        self.displayed_percentage = 0.0
        self.elapsed_time = 0.0
        self.estimated_time = estimate
        self.start_timestamp = time.perf_counter()
        self.logs = []
        self.show()
        self.anim.start()
        self.timer.start(50) # Faster updates for smoother progress
        
        self.update_geometry()
        self.raise_()

    def update_geometry(self):
        parent_widget = self.parentWidget()
        if parent_widget:
            parent_rect = parent_widget.rect()
            w = parent_rect.width() * 0.6 # Use 60% for better readability, or 50% as requested
            h = parent_rect.height() * 0.6
            x = (parent_rect.width() - w) / 2
            y = (parent_rect.height() - h) / 2
            self.setGeometry(int(x), int(y), int(w), int(h))

    def stop(self):
        self.anim.stop()
        self.timer.stop()
        self.start_timestamp = 0.0
        self.hide()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # 1. Cyberpunk Dark Dim with Border
        # Create a rounded rectangle for the 50% view
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(self.rect(), 20, 20)
        painter.fillPath(path, QBrush(QColor(5, 6, 12, 245)))
        
        # Border Glow
        painter.setPen(QPen(QColor(0, 243, 255, 100), 2))
        painter.drawPath(path)
        
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        
        # 2. Scanning Beam Effect (Constrained to localized box)
        import math
        import time
        beam_y = (math.sin(time.time() * 3) + 1) / 2 * h
        painter.setPen(Qt.PenStyle.NoPen)
        beam_color = QColor(0, 243, 255, 30)
        painter.fillRect(5, int(beam_y - 15), w-10, 30, beam_color)
        painter.setPen(QPen(QColor(0, 243, 255, 60), 1))
        painter.drawLine(10, int(beam_y), w-10, int(beam_y))
        
        # 3. Draw Digital Circuit Ring (Decorative)
        pen_ring = QPen(QColor(31, 34, 51, 100), 1)
        painter.setPen(pen_ring)
        painter.drawEllipse(QRectF(cx - 120, cy - 120, 240, 240))
        painter.drawEllipse(QRectF(cx - 100, cy - 100, 200, 200))
        
        # 4. Animated Scanning Arc
        pen_arc = QPen(QColor(0, 243, 255), 4)
        pen_arc.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen_arc)
        
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(self.angle)
        rect_arc = QRectF(-110, -110, 220, 220)
        painter.drawArc(rect_arc, 0, 90 * 16)
        painter.drawArc(rect_arc, 180 * 16, 45 * 16)
        painter.restore()
        
        # 5. Percentage Central Data
        painter.setPen(QColor(255, 255, 255))
        font_pct = QFont("Consolas", 28, QFont.Weight.Bold)
        painter.setFont(font_pct)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{int(self.displayed_percentage)}%")
        
        # 6. Timer & Estimate (Top Right, slightly offset for small box)
        timer_font = QFont("Consolas", 9)
        painter.setFont(timer_font)
        painter.setPen(QColor(0, 243, 255, 180))
        timer_text = f"ELAPSED: {self.elapsed_time:.1f}s"
        if self.estimated_time > 0:
            remain = max(0, self.estimated_time - self.elapsed_time)
            timer_text += f"\nEST: {remain:.1f}s"
        painter.drawText(w - 140, 20, 120, 50, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop, timer_text)
        
        # 7. Status Text (Cyberpunk Glitch Header)
        status_font = QFont("Orbitron", 11, QFont.Weight.Bold)
        painter.setFont(status_font)
        painter.setPen(QColor(0, 255, 65)) # Matrix Green
        painter.drawText(int(cx - 150), int(cy + 100), 300, 30, Qt.AlignmentFlag.AlignCenter, ">>> " + self.status_text.upper())
        
        # 8. Activity Log Feed (Bottom Center)
        log_font = QFont("Consolas", 8)
        painter.setFont(log_font)
        painter.setPen(QColor(0, 243, 255, 120))
        log_y = h - 70
        for log in self.logs:
            painter.drawText(20, int(log_y), w - 40, 15, Qt.AlignmentFlag.AlignCenter, f"PROC: {log}")
            log_y += 14
        
        # 9. Smaller Corner Accents for the Box
        painter.setPen(QPen(QColor(0, 243, 255), 2))
        L = 15
        # TL
        painter.drawLine(5, 5, 5+L, 5); painter.drawLine(5, 5, 5, 5+L)
        # TR
        painter.drawLine(w-5, 5, w-5-L, 5); painter.drawLine(w-5, 5, w-5, 5+L)
        # BL
        painter.drawLine(5, h-5, 5+L, h-5); painter.drawLine(5, h-5, 5, h-5-L)
        # BR
        painter.drawLine(w-5, h-5, w-5-L, h-5); painter.drawLine(w-5, h-5, w-5, h-5-L)

    def resizeEvent(self, event):
        self.update_geometry()

class FileDropWidget(QFrame):
    def __init__(self, placeholder_text="Drag and drop file here or click to browse", parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QVBoxLayout, QLabel, QFileDialog
        from PySide6.QtCore import Qt
        
        self.setAcceptDrops(True)
        self.setStyleSheet("""
            QFrame {
                border: 2px dashed #2ac4db;
                border-radius: 8px;
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1a1e22, stop:1 #14171a);
            }
            QFrame:hover {
                border-color: #0ef6fd;
                background-color: #20262c;
            }
        """)
        self.file_path = ""
        
        layout = QVBoxLayout(self)
        self.label = QLabel(placeholder_text)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet("color: #94a3b8; font-family: 'Segoe UI', sans-serif; font-size: 11px; border: none; background: transparent;")
        layout.addWidget(self.label)
        
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.accept()
        else:
            event.ignore()
            
    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            self.file_path = urls[0].toLocalFile()
            self.label.setText(self.file_path)
            self.label.setStyleSheet("color: #4cd3e3; font-weight: bold; border: none; background: transparent;")
            
    def mousePressEvent(self, event):
        from PySide6.QtWidgets import QFileDialog
        from PySide6.QtCore import Qt
        if event.button() == Qt.MouseButton.LeftButton:
            file, _ = QFileDialog.getOpenFileName(self, "Select File", "", "All Files (*.*)")
            if file:
                self.file_path = file
                self.label.setText(self.file_path)
                self.label.setStyleSheet("color: #4cd3e3; font-weight: bold; border: none; background: transparent;")

class LicenseKeyDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QVBoxLayout, QPushButton, QLabel, QLineEdit, QMessageBox, QHBoxLayout
        from PySide6.QtCore import Qt
        
        self.setWindowTitle("🔐 Software License Activation")
        self.setFixedSize(480, 310)
        
        layout = QVBoxLayout(self)
        
        self.lbl_status = QLabel("Status: Checking...")
        self.lbl_status.setStyleSheet("font-size: 14px; font-weight: bold;")
        layout.addWidget(self.lbl_status)
        
        self.lbl_info = QLabel("")
        self.lbl_info.setStyleSheet("color: #aaa;")
        layout.addWidget(self.lbl_info)
        
        layout.addSpacing(6)

        # Hardware ID Display
        hwid_box = QHBoxLayout()
        hwid_lbl = QLabel("Your Hardware ID:")
        hwid_lbl.setStyleSheet("font-weight: bold; color: #d0d0d8; font-size: 11px;")
        hwid_box.addWidget(hwid_lbl)
        
        import license_manager
        my_hwid = license_manager.get_hardware_id()
        self.txt_my_hwid = QLineEdit(my_hwid)
        self.txt_my_hwid.setReadOnly(True)
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                border: 1px solid #2d363f;
                color: #e2e8f0;
                font-family: 'Segoe UI', sans-serif;
            }
        """)
        self.txt_my_hwid.setStyleSheet("background-color: #14171a; border: 1px solid #283038; border-radius: 6px; padding: 5px 8px; color: #4cd3e3; font-family: 'Consolas', monospace; font-weight: bold; font-size: 12px;")
        hwid_box.addWidget(self.txt_my_hwid)
        
        self.btn_copy_hwid = QPushButton("Copy HWID")
        self.btn_copy_hwid.setStyleSheet("background-color: #2e2e3e; color: #ffffff; padding: 5px 10px; border-radius: 4px; font-size: 11px; font-weight: bold;")
        self.btn_copy_hwid.clicked.connect(self.copy_hwid)
        hwid_box.addWidget(self.btn_copy_hwid)
        layout.addLayout(hwid_box)

        layout.addSpacing(8)
        
        layout.addWidget(QLabel("Enter 25-Character Product Key:"))
        self.txt_key = QLineEdit()
        self.txt_key.setPlaceholderText("KQGX3-B6NBY-CT79F-G473H-G6PHD")
        self.txt_key.setStyleSheet("font-family: 'Consolas', 'Courier New', monospace; font-size: 13px; font-weight: bold; padding: 6px;")
        self.txt_key.textChanged.connect(self._auto_format_key)
        layout.addWidget(self.txt_key)

        lbl_hint = QLabel("💡 This license will automatically register & lock to this computer upon first activation.")
        lbl_hint.setStyleSheet("color: #8a8a9e; font-size: 11px; margin-top: 2px;")
        layout.addWidget(lbl_hint)
        
        layout.addStretch()
        
        btn_layout = QHBoxLayout()
        self.btn_activate = QPushButton("ACTIVATE")
        self.btn_activate.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
                color: #0d171c;
                border: 1px solid #0ef6fd;
                border-radius: 6px;
                font-weight: 800;
                padding: 8px 24px;
                font-family: 'Segoe UI', sans-serif;
            }
            QPushButton:hover { background: #0ef6fd; color: #000000; }
        """)
        self.btn_activate.clicked.connect(self.do_activate)
        
        self.btn_clear = QPushButton("Clear License")
        self.btn_clear.setStyleSheet("background-color: #ff3131; color: white; font-weight: bold; padding: 8px;")
        self.btn_clear.clicked.connect(self.do_clear)
        
        btn_layout.addWidget(self.btn_activate)
        btn_layout.addWidget(self.btn_clear)
        layout.addLayout(btn_layout)
        
        self.refresh_status()

    def _auto_format_key(self, text):
        if getattr(self, '_formatting', False):
            return
        self._formatting = True
        try:
            # If pasting legacy key, don't format
            if text.startswith("R1BT-"):
                return
            clean = "".join(c for c in text.upper() if c.isalnum())
            if len(clean) > 25:
                clean = clean[:25]
            formatted = "-".join(clean[i:i+5] for i in range(0, len(clean), 5))
            if formatted != text:
                self.txt_key.setText(formatted)
                self.txt_key.setCursorPosition(len(formatted))
        finally:
            self._formatting = False

    def copy_hwid(self):
        from PySide6.QtWidgets import QApplication, QMessageBox
        import license_manager
        hwid = license_manager.get_hardware_id()
        QApplication.clipboard().setText(hwid)
        QMessageBox.information(self, "Copied", f"Hardware ID copied to clipboard:\n\n{hwid}\n\nSend this Hardware ID to the software provider.")

    def refresh_status(self):
        import license_manager
        import datetime
        active = license_manager.get_active_license()
        if active:
            company = active.get('company', 'Unknown')
            expiry = float(active.get('expiry_ts', 0))
            expiry_str = datetime.datetime.fromtimestamp(expiry).strftime('%d %B %Y, %I:%M %p')
            self.lbl_status.setText("Status: ● ACTIVATED")
            self.lbl_status.setStyleSheet("color: #00ff41; font-size: 14px; font-weight: bold;")
            self.lbl_info.setText(f"License Holder: {company}\nValid until: {expiry_str}")
        else:
            self.lbl_status.setText("Status: ○ NOT ACTIVATED")
            self.lbl_status.setStyleSheet("color: #ff3131; font-size: 14px; font-weight: bold;")
            self.lbl_info.setText("Enter a valid secret key below to activate the software without a device.")

    def do_activate(self):
        import license_manager
        from PySide6.QtWidgets import QMessageBox
        from PySide6.QtWidgets import QApplication
        key = self.txt_key.text().strip()
        if not key:
            QMessageBox.warning(self, "Error", "Please enter a key!")
            return
            
        self.lbl_status.setText("Verifying online...")
        self.lbl_status.setStyleSheet("color: #FFD600; font-size: 14px; font-weight: bold;")
        QApplication.processEvents() # Force UI update
        
        success, msg = license_manager.verify_and_activate(key)
        if success:
            QMessageBox.information(self, "Success", msg)
            self.txt_key.clear()
            self.refresh_status()
        else:
            QMessageBox.critical(self, "Failed", msg)
            self.refresh_status()

    def do_clear(self):
        import license_manager
        from PySide6.QtWidgets import QMessageBox
        license_manager.clear_cache()
        QMessageBox.information(self, "Cleared", "License key removed from this computer.")
        self.refresh_status()

def get_ecfinder_path(parent=None, prompt_if_missing=False) -> str:
    """Finds ECFinder.exe dynamically from config, external directory, or prompts user."""
    import json
    app_root = str(get_app_root())
    cfg_file = os.path.join(app_root, "config", "tools_config.json")
    
    # 1. Check saved config
    if os.path.exists(cfg_file):
        try:
            with open(cfg_file, "r", encoding="utf-8") as f:
                cfg = json.load(f)
                p = cfg.get("ecfinder_path", "")
                if p and os.path.exists(p):
                    return p
        except Exception:
            pass

    # 2. Check standard external & common directories
    candidates = [
        os.path.join(app_root, "external", "ECFinder", "ECFinder.exe"),
        os.path.join(app_root, "external", "ECFinder_0.7.0", "ECFinder.exe"),
        os.path.join(app_root, "external", "ECFinder.exe"),
        r"C:\Users\R1 LAB\Downloads\ECFinder_0.7.0\ECFinder.exe",
        os.path.join(os.path.expanduser("~"), "Downloads", "ECFinder_0.7.0", "ECFinder.exe"),
        os.path.join(os.path.expanduser("~"), "Downloads", "ECFinder.exe"),
    ]
    for c in candidates:
        if os.path.exists(c):
            return c

    # 3. Prompt user if requested
    if prompt_if_missing:
        from PySide6.QtWidgets import QMessageBox
        ret = QMessageBox.question(
            parent,
            "ECFinder Not Found",
            "ECFinder executable (ECFinder.exe) was not found in 'external/ECFinder/'.\n\n"
            "Would you like to locate ECFinder.exe on your computer?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if ret == QMessageBox.StandardButton.Yes:
            return set_ecfinder_path(parent)

    return None

def set_ecfinder_path(parent=None) -> str:
    """Prompts user to select ECFinder.exe and saves it in config/tools_config.json."""
    import json
    from PySide6.QtWidgets import QFileDialog
    app_root = str(get_app_root())
    cfg_file = os.path.join(app_root, "config", "tools_config.json")
    
    file_path, _ = QFileDialog.getOpenFileName(
        parent,
        "Locate ECFinder.exe",
        "",
        "Executable Files (*.exe);;All Files (*.*)"
    )
    if file_path and os.path.exists(file_path):
        try:
            os.makedirs(os.path.dirname(cfg_file), exist_ok=True)
            existing = {}
            if os.path.exists(cfg_file):
                with open(cfg_file, "r", encoding="utf-8") as f:
                    existing = json.load(f)
            existing["ecfinder_path"] = file_path
            with open(cfg_file, "w", encoding="utf-8") as f:
                json.dump(existing, f, indent=4)
        except Exception:
            pass
        if parent and hasattr(parent, "log_to_terminal"):
            parent.log_to_terminal(f"[SUCCESS] ECFinder path saved: {file_path}")
        return file_path
    return None

class AutoECFinderDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QMessageBox
        self.setWindowTitle("AUTO EC FINDER")
        self.setFixedSize(540, 310)
        self.parent_tool = parent
        
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        
        # Tool status bar at top
        status_bar = QHBoxLayout()
        current_tool = get_ecfinder_path(prompt_if_missing=False)
        self.lbl_tool_status = QLabel()
        if current_tool:
            self.lbl_tool_status.setText(f"Tool: {os.path.basename(current_tool)}")
            self.lbl_tool_status.setStyleSheet("color: #00ff41; font-size: 11px;")
        else:
            self.lbl_tool_status.setText("[!] Tool: ECFinder.exe not located")
            self.lbl_tool_status.setStyleSheet("color: #ffaa00; font-size: 11px;")
        status_bar.addWidget(self.lbl_tool_status)
        
        btn_set_path = QPushButton("Locate Tool...")
        btn_set_path.setStyleSheet("background-color: #222; color: #00f3ff; border: 1px solid #00f3ff; border-radius: 3px; font-size: 11px; padding: 3px 8px;")
        btn_set_path.clicked.connect(self._change_tool_path)
        status_bar.addWidget(btn_set_path)
        layout.addLayout(status_bar)
        
        lbl_donor = QLabel("Donor File (Drop BIOS file here):")
        lbl_donor.setStyleSheet("color: white; font-weight: bold; font-size: 12px;")
        layout.addWidget(lbl_donor)
        
        self.donor_drop = FileDropWidget("Drag and Drop Donor File Here\nor Click to Browse")
        
        # Pre-fill if parent has a file loaded
        if parent and hasattr(parent, 'current_bios_file') and parent.current_bios_file and os.path.exists(parent.current_bios_file):
            self.donor_drop.file_path = parent.current_bios_file
            self.donor_drop.label.setText(f"Loaded: {os.path.basename(parent.current_bios_file)}")
            self.donor_drop.label.setStyleSheet("color: #00ff41; font-weight: bold; border: none; background: transparent;")
            
        layout.addWidget(self.donor_drop)
        
        btn_run = QPushButton("LAUNCH ECFINDER")
        btn_run.setMinimumHeight(42)
        btn_run.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_run.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
                color: #0d171c;
                font-weight: 800;
                border: 1px solid #0ef6fd;
                border-radius: 6px;
                font-size: 13px;
                letter-spacing: 0.8px;
            }
            QPushButton:hover {
                background: #0ef6fd;
                color: #000000;
            }
        """)
        btn_run.clicked.connect(self.run_tool)
        
        layout.addWidget(btn_run)
        
    def _change_tool_path(self):
        new_path = set_ecfinder_path(self)
        if new_path:
            self.lbl_tool_status.setText(f"Tool: {os.path.basename(new_path)}")
            self.lbl_tool_status.setStyleSheet("color: #00ff41; font-size: 11px;")
        
    def run_tool(self):
        import os, subprocess
        from PySide6.QtWidgets import QMessageBox
        donor_file = self.donor_drop.file_path
        
        if not donor_file or not os.path.exists(donor_file):
            QMessageBox.warning(self, "Error", "Please select or drop a valid Donor/BIOS file first!")
            return
            
        tool_path = get_ecfinder_path(self, prompt_if_missing=True)
        if not tool_path or not os.path.exists(tool_path):
            if self.parent_tool:
                self.parent_tool.log_to_terminal("[WARNING] ECFinder launch cancelled: Tool executable not selected.")
            return
            
        tool_dir = os.path.dirname(tool_path)
        if self.parent_tool:
            self.parent_tool.log_to_terminal(
                f"[ACTION] Launching ECFinder (Auto Mode) for: {os.path.basename(donor_file)}"
            )
        try:
            subprocess.Popen(
                [tool_path, donor_file],
                cwd=tool_dir,
                creationflags=subprocess.CREATE_NEW_CONSOLE
            )
            if self.parent_tool:
                self.parent_tool.log_to_terminal("[SUCCESS] ECFinder launched with file. ✅")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to launch ECFinder: {e}")
            if self.parent_tool:
                self.parent_tool.log_to_terminal(f"[ERROR] Failed to launch ECFinder: {e}")

def smart_find_and_extract_ec(target_data: bytes, official_data: bytes):
    """
    Intelligently locates the EC / BIOS firmware block in the official payload
    based on target dump characteristics (size, tail reset vectors, fingerprints, headers).
    
    Returns (cand_start, cand_end, method_name, log_messages)
    """
    import collections
    log = []
    target_size = len(target_data)
    official_size = len(official_data)
    log.append(f"Target Dump Size   : {target_size:,} bytes (0x{target_size:X} / {target_size/(1024*1024):.2f} MB)")
    log.append(f"Official File Size : {official_size:,} bytes (0x{official_size:X} / {official_size/(1024*1024):.2f} MB)")
    
    if target_size > official_size:
        log.append("[ERROR] Target file cannot be larger than the official file!")
        return None, None, "Size Error", log

    # Strategy 1: Tail Reset Vector / High-Memory Alignment
    log.append("[INFO] Strategy 1: Searching for Reset Vector / Tail alignment...")
    for chunk_len in [64, 48, 32, 16]:
        tail_chunk = None
        tail_rel_pos = None
        for i in range(target_size - chunk_len, max(0, target_size - 0x10000), -4):
            c = target_data[i:i+chunk_len]
            if c != b'\xff'*chunk_len and c != b'\x00'*chunk_len:
                tail_chunk = c
                tail_rel_pos = i
                break
        if tail_chunk:
            pos = 0
            while True:
                idx = official_data.find(tail_chunk, pos)
                if idx == -1: break
                cand_start = idx - tail_rel_pos
                cand_end = cand_start + target_size
                if cand_start >= 0 and cand_end <= official_size:
                    log.append(f"[SUCCESS] Tail Reset Vector matched at offset 0x{cand_start:X} (Official pos: 0x{idx:X})")
                    return cand_start, cand_end, f"Tail Reset Vector Alignment ({chunk_len}b)", log
                pos = idx + 1

    # Strategy 2: Multi-Fingerprint Sliding Delta
    log.append("[INFO] Strategy 2: Analyzing multi-block structural fingerprints...")
    step = max(2048, target_size // 300)
    deltas = collections.Counter()
    for off in range(0, target_size - 32, step):
        chunk = target_data[off:off+32]
        if chunk == b'\xff'*32 or chunk == b'\x00'*32: continue
        idx = official_data.find(chunk)
        if idx != -1:
            deltas[idx - off] += 1
            
    if deltas:
        best_delta, count = deltas.most_common(1)[0]
        if count >= 2:
            cand_start = best_delta
            cand_end = best_delta + target_size
            if cand_start >= 0 and cand_end <= official_size:
                log.append(f"[SUCCESS] Fingerprint consensus matched at offset 0x{cand_start:X} ({count} block votes)")
                return cand_start, cand_end, f"Fingerprint Consensus ({count} votes)", log

    # Strategy 3: Head Signature Matching (for discrete EC chips: 128KB/256KB/512KB)
    log.append("[INFO] Strategy 3: Searching for Head Signature / eFlash entry point...")
    for chunk_len in [64, 32, 16]:
        for i in range(0, min(target_size - chunk_len, 0x20000), 16):
            c = target_data[i:i+chunk_len]
            if c != b'\xff'*chunk_len and c != b'\x00'*chunk_len:
                idx = official_data.find(c)
                if idx != -1:
                    cand_start = idx - i
                    cand_end = cand_start + target_size
                    if cand_start >= 0 and cand_end <= official_size:
                        log.append(f"[SUCCESS] Head signature matched at offset 0x{cand_start:X}")
                        return cand_start, cand_end, f"Head Signature ({chunk_len}b)", log
                break

    # Strategy 4: Vendor Header Known Offsets (HP 0x220, Insyde 0x1000, etc.)
    log.append("[INFO] Strategy 4: Checking standard vendor offsets (0x220, 0x1000)...")
    for hdr_off in [0x220, 0x1000, 0x100, 0x800]:
        if hdr_off + target_size <= official_size:
            log.append(f"[INFO] Evaluating vendor offset 0x{hdr_off:X}...")
            return hdr_off, hdr_off + target_size, f"Vendor Header Offset (0x{hdr_off:X})", log

    log.append("[ERROR] Could not automatically locate EC block!")
    return None, None, "Failed", log

def _ec_icon(symbol, color, size=18):
    paths = {
        'chip': 'M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3 M9 19v3m6-3v3 M2 9h3m-3 6h3 M19 9h3m-3 6h3',
        'bios': 'M5 4a2 2 0 0 1 2-2h7l5 5v13a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2z M14 2v6h5 M9 12h6 M9 16h4',
        'find': 'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0 M15 15l6 6',
        'save': 'M12 3v12 M7 10l5 5 5-5 M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
        'hex': 'M8 6l-6 6 6 6 M16 6l6 6-6 6 M14 3l-4 18',
        'up': 'M6 15l6-6 6 6',
        'down': 'M6 9l6 6 6-6',
    }
    edge = size * 2
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{edge}" height="{edge}" viewBox="0 0 24 24">'
           f'<path d="{paths[symbol]}" fill="none" stroke="{color}" stroke-width="1.7" '
           'stroke-linejoin="round" stroke-linecap="round"/></svg>')
    pixmap = QPixmap()
    pixmap.loadFromData(svg.encode(), 'SVG')
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def _ec_size(size):
    for unit, scale in (('GiB', 1 << 30), ('MiB', 1 << 20), ('KiB', 1 << 10)):
        if size >= scale:
            return f'{size / scale:,.2f}'.rstrip('0').rstrip('.') + ' ' + unit
    return f'{size:,} B'


class _ECFileCard(QPushButton):
    """A keyboard-accessible file picker, local drop target and selection summary."""
    changed = Signal()

    def __init__(self, title, hint, symbol, accent):
        super().__init__()
        self.file_path = ''
        self._title = title
        self._hint = hint
        self.setObjectName('ecFile')
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumHeight(140)
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.setContentsMargins(12, 14, 12, 14)
        layout.addStretch()
        self.glyph = QLabel()
        self.glyph.setPixmap(_ec_icon(symbol, accent, 26).pixmap(26, 26))
        self.heading = QLabel(title)
        self.heading.setObjectName('ecRole')
        self.label = QLabel()
        self.label.setObjectName('ecName')
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.caption = QLabel()
        self.caption.setObjectName('ecCaption')
        for item in (self.glyph, self.heading, self.label, self.caption):
            item.setTextFormat(Qt.TextFormat.PlainText)
            item.setAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(item)
        layout.addStretch()
        self.clicked.connect(self.browse)
        self.set_file('')

    def _style(self, dragging=False):
        self.setProperty('dragging', dragging)
        self.setProperty('loaded', bool(self.file_path))
        for item in (self, self.heading):
            item.style().unpolish(item)
            item.style().polish(item)
            item.update()

    def _fit_name(self):
        name = os.path.basename(self.file_path)
        self.label.setText(self.label.fontMetrics().elidedText(
            name, Qt.TextElideMode.ElideMiddle, max(1, self.width() - 34)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_name()

    def set_file(self, path):
        self.file_path = os.fspath(path) if path else ''
        self._style()
        self.glyph.setVisible(not self.file_path)
        self.label.setVisible(bool(self.file_path))
        self._fit_name()
        if self.file_path:
            try:
                caption = _ec_size(os.path.getsize(self.file_path))
            except OSError:
                caption = 'File unavailable'
        else:
            caption = 'Drop or browse'
        self.caption.setText(caption)
        self.setAccessibleName(f'{self._title}: {self.file_path or self._hint}')
        self.setToolTip(self.file_path or self._hint)
        self.changed.emit()

    def browse(self):
        folder = os.path.dirname(self.file_path) if self.file_path else ''
        path, _ = QFileDialog.getOpenFileName(self, 'Select ' + self._title, folder, 'All files (*)')
        if path:
            self.set_file(path)

    @staticmethod
    def _drop_path(event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            path = urls[0].toLocalFile()
            if os.path.isfile(path):
                return path
        return None

    def dragEnterEvent(self, event):
        if self._drop_path(event):
            self._style(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self._style()

    def dropEvent(self, event):
        self._style()
        path = self._drop_path(event)
        if path:
            self.set_file(path)
            event.acceptProposedAction()
        else:
            event.ignore()


class SmartECFinderDialog(QDialog):
    _STYLE = """
        QDialog#ecFinder { background: #0c121b; }
        QDialog#ecFinder QWidget { font-family: 'Segoe UI'; font-size: 12px; }
        QDialog#ecFinder QLabel { border: none; background: transparent; color: #a5b9ce; }
        QDialog#ecFinder QLabel#ecTitle { color: #f0f7fd; font-size: 21px; font-weight: bold; }
        QDialog#ecFinder QLabel#ecRole, QDialog#ecFinder QLabel#ecName {
            color: #e8f2ff; font-size: 14px; font-weight: bold;
        }
        QDialog#ecFinder QLabel#ecCaption { font-size: 12px; color: #9fb6cf; }
        QDialog#ecFinder QPushButton {
            margin: 0; padding: 5px 14px; text-align: center; border: 1px solid #30445b;
            border-radius: 7px; background: #182435; color: #d9e6f3; font-weight: 600;
        }
        QDialog#ecFinder QPushButton:hover, QDialog#ecFinder QPushButton:focus {
            background: #203349; border-color: #528da0;
        }
        QDialog#ecFinder QPushButton#ecFile {
            padding: 0; border: 1px dashed #405b75; border-radius: 12px; background: #101a27;
        }
        QDialog#ecFinder QPushButton#ecFile[loaded="true"] {
            background: #112430; border: 1px solid #2a5265;
        }
        QDialog#ecFinder QPushButton#ecFile[loaded="true"] QLabel#ecRole {
            color: #77d8e6; font-size: 12px;
        }
        QDialog#ecFinder QPushButton#ecFile:focus, QDialog#ecFinder QPushButton#ecFile:hover,
        QDialog#ecFinder QPushButton#ecFile[dragging="true"] {
            background: #132d40; border: 1px solid #54d8ff;
        }
        QDialog#ecFinder QPushButton#ecAction {
            color: #05242c; background: #62e2d5; border: 1px solid #82efdf; font-size: 13px; font-weight: bold;
        }
        QDialog#ecFinder QPushButton#ecAction:hover { background: #8df0e2; }
        QDialog#ecFinder QPushButton#ecAction:pressed { background: #3fc7b9; }
        QDialog#ecFinder QPushButton#ecAction:disabled {
            background: #192b3c; color: #91a7ba; border-color: #263d52;
        }
        QDialog#ecFinder QPushButton#ecControl:disabled {
            color: #8599ae; background: #14202e; border-color: #27394c;
        }
        QDialog#ecFinder QLabel#ecLogTitle { color: #dae6f2; font-size: 13px; font-weight: 600; }
        QDialog#ecFinder QLabel#ecResult {
            color: #b4cce0; background: #172739; padding: 4px 10px; border-radius: 6px; font-weight: 600;
        }
        QDialog#ecFinder QLabel#ecResult[tone="ok"] { color: #80f0d9; background: #133733; }
        QDialog#ecFinder QLabel#ecResult[tone="warning"] { color: #ffd099; background: #3b2d20; }
        QDialog#ecFinder QLabel#ecResult[tone="error"] { color: #ffada7; background: #3b222b; }
        QDialog#ecFinder QTextBrowser#ecLog {
            background: #0d1824; color: #bed2e6; font-family: 'Consolas'; font-size: 12px;
            border: 1px solid #293e53; border-radius: 8px; padding: 8px;
        }
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_tool = parent
        self.setObjectName('ecFinder')
        self.setWindowTitle('EC Finder — R1 BIOS Tool')
        self.setStyleSheet(self._STYLE)
        self.setMinimumWidth(510)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(9)
        mark = QLabel()
        mark.setPixmap(_ec_icon('chip', '#6fe4da', 26).pixmap(26, 26))
        header.addWidget(mark)
        title = QLabel('EC Finder')
        title.setObjectName('ecTitle')
        header.addWidget(title)
        header.addStretch()
        self.result_lbl = QLabel()
        self.result_lbl.setObjectName('ecResult')
        self.result_lbl.setTextFormat(Qt.TextFormat.PlainText)
        header.addWidget(self.result_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)

        files = QHBoxLayout()
        files.setSpacing(14)
        self.target_drop = _ECFileCard('EC dump', 'Select the original or damaged EC dump', 'chip', '#5fd7f4')
        self.official_drop = _ECFileCard('Official BIOS', 'Select the official update binary or donor payload',
                                        'bios', '#6fe4ce')
        for card in (self.target_drop, self.official_drop):
            files.addWidget(card, 1)
            card.changed.connect(self._reset_result)
        layout.addLayout(files)

        log_header = QHBoxLayout()
        log_title = QLabel('Terminal log')
        log_title.setObjectName('ecLogTitle')
        log_header.addWidget(log_title)
        log_header.addStretch()
        self.btn_carve = self._button('Find EC', self.perform_carve, 'ecAction')
        self.btn_carve.setIcon(_ec_icon('find', '#05242c'))
        self.btn_carve.setToolTip('Search the official file and extract the matching EC block')
        log_header.addWidget(self.btn_carve)
        layout.addLayout(log_header)

        self.txt_log = QTextBrowser()
        self.txt_log.setObjectName('ecLog')
        self.txt_log.setAccessibleName('EC Finder terminal log')
        self.txt_log.setReadOnly(True)
        self.txt_log.setMinimumHeight(128)
        self.txt_log.setOpenLinks(False)
        self.txt_log.setOpenExternalLinks(False)
        layout.addWidget(self.txt_log, 1)

        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.btn_close = self._button('Close', self.reject)
        self.btn_save = self._button('Save EC…', self.save_carved_file, 'ecAction')
        self.btn_hex = self._button('Hex Viewer', self.load_to_hex_viewer)
        self.btn_hex.setIcon(_ec_icon('hex', '#b1d1e6'))
        self.btn_hex.setToolTip('Open the extracted block in the R1 Hex Viewer')
        self.btn_save.setIcon(_ec_icon('save', '#05242c'))
        actions.addWidget(self.btn_close)
        actions.addStretch()
        actions.addWidget(self.btn_hex)
        actions.addWidget(self.btn_save)
        layout.addLayout(actions)

        self._reset_result()
        current = getattr(parent, 'current_bios_file', None)
        if current and os.path.isfile(current):
            self.target_drop.set_file(current)
        screen = self.screen().availableGeometry()
        self.resize(min(620, screen.width() - 24), min(506, screen.height() - 54))

    def _button(self, label, callback, name='ecControl'):
        button = QPushButton(label)
        button.setObjectName(name)
        button.setAutoDefault(False)
        button.setMinimumHeight(36)
        if name == 'ecAction':
            button.setMinimumWidth(115)
        button.setIconSize(QSize(17, 17))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(callback)
        return button

    def _status(self, text, tone='idle'):
        self.result_lbl.setText(text)
        self.result_lbl.setProperty('tone', tone)
        self.result_lbl.style().unpolish(self.result_lbl)
        self.result_lbl.style().polish(self.result_lbl)

    def _log(self, message, tone='normal'):
        # Insert plain text, never render file names or errors as HTML.
        from PySide6.QtGui import QTextCharFormat, QTextCursor
        colors = {'ok': '#75e7c9', 'warning': '#ffd098', 'error': '#ffada7', 'info': '#94b5d2'}
        cursor = self.txt_log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.txt_log.document().isEmpty():
            cursor.insertBlock()
        style = QTextCharFormat()
        style.setForeground(QColor(colors.get(tone, '#d3e1ee')))
        cursor.insertText(message, style)
        self.txt_log.setTextCursor(cursor)
        self.txt_log.ensureCursorVisible()

    def _reset_result(self):
        # Changing either input invalidates the result, log and previous save path.
        self.carved_bytes = None
        self.last_saved_path = None
        self.suggested_name = 'CARVED_EC_CLEAN.bin'
        self.btn_save.setEnabled(False)
        self.btn_hex.setEnabled(False)
        self.btn_save.setToolTip('Save the extracted EC block')
        self.txt_log.clear()
        ready = bool(self.target_drop.file_path and self.official_drop.file_path)
        self.btn_carve.setEnabled(ready)
        self._status('Ready' if ready else 'Waiting for files')
        for label, card in (('EC dump', self.target_drop), ('Official BIOS', self.official_drop)):
            if card.file_path:
                self._log(f'{label}: {Path(card.file_path).name}', 'info')
        if not self.target_drop.file_path and not self.official_drop.file_path:
            self._log('Select an EC dump and an official BIOS.', 'info')

    def _show_result(self, summary, details, *, warning=False):
        usable = bool(self.carved_bytes)
        self.btn_save.setEnabled(usable)
        self.btn_hex.setEnabled(usable)
        self.txt_log.clear()
        for line in details:
            tone = 'info' if line.startswith('[INFO]') else 'normal'
            self._log(line, tone)
        if not usable:
            self._status('No match' if summary.startswith('No matching') else 'Check files', 'error')
            self._log('[ERROR] ' + summary, 'error')
        elif warning:
            self._status('Unverified', 'warning')
            self._log('[WARNING] ' + summary, 'warning')
        else:
            self._status('EC found', 'ok')
            self._log('[FOUND] ' + summary, 'ok')

    def perform_carve(self):
        self._reset_result()
        target = self.target_drop.file_path
        official = self.official_drop.file_path
        if not target or not os.path.isfile(target):
            self._show_result('Select the EC dump.', [], warning=True)
            return
        if not official or not os.path.isfile(official):
            self._show_result('Select the official BIOS.', [], warning=True)
            return
        try:
            target_data = Path(target).read_bytes()
            official_data = Path(official).read_bytes()
            if not target_data or not official_data:
                self._show_result('One file is empty. Choose a different file.', [], warning=True)
                return
            start, end, method, logs = smart_find_and_extract_ec(target_data, official_data)
            if start is None or end is None:
                summary = ('EC dump is larger than the official BIOS.' if method == 'Size Error'
                           else 'No matching EC block found.')
                self._show_result(summary, logs, warning=True)
                if hasattr(self.parent_tool, 'log_to_terminal'):
                    self.parent_tool.log_to_terminal('[ERROR] EC Finder: ' + summary)
                return
            self.carved_bytes = official_data[start:end]
            self.suggested_name = f'{Path(official).stem}_CLEAN_EC.bin'
            size = len(self.carved_bytes)
            estimated = method.startswith('Vendor Header Offset')
            summary = (f'Offset estimate only. Verify before use.  /  {_ec_size(size)}' if estimated else
                       f'EC block  /  {_ec_size(size)} at 0x{start:08X}')
            details = [*logs, '', f'Method       {method}',
                       f'Start        0x{start:08X}', f'End          0x{end:08X} (exclusive)',
                       f'Size         {size:,} bytes']
            self._show_result(summary, details, warning=estimated)
            if hasattr(self.parent_tool, 'log_to_terminal'):
                level = 'WARNING' if estimated else 'SUCCESS'
                self.parent_tool.log_to_terminal(
                    f'[{level}] EC Finder: {size:,} bytes at 0x{start:X} via {method}')
        except Exception as error:
            self._reset_result()
            self._show_result('EC search failed.', [str(error)], warning=True)

    def save_carved_file(self):
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        if not self.carved_bytes:
            return
            
        default_dir = os.path.dirname(self.official_drop.file_path) if self.official_drop.file_path else ""
        save_path = os.path.join(default_dir, self.suggested_name)
        
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Extracted EC Firmware",
            save_path,
            "Binary Files (*.bin *.rom);;All Files (*.*)"
        )
        if file_path:
            try:
                with open(file_path, "wb") as f:
                    f.write(self.carved_bytes)
                self.last_saved_path = file_path
                self.btn_save.setToolTip(f'Saved to {file_path}')
                self._log(f'[SAVED] {file_path}', 'ok')
                if self.parent_tool and hasattr(self.parent_tool, "log_to_terminal"):
                    self.parent_tool.log_to_terminal(f"[SUCCESS] Carved EC saved to: {file_path} ✅")
            except Exception as e:
                self._log(f'[ERROR] Save failed: {e}', 'error')
                QMessageBox.critical(self, "Save Error", f"Failed to write file: {e}")

    def load_to_hex_viewer(self):
        if not self.carved_bytes:
            return
            
        if not self.last_saved_path:
            app_root = str(get_app_root())
            out_dir = os.path.join(app_root, "REPAIRED_BIOS")
            os.makedirs(out_dir, exist_ok=True)
            self.last_saved_path = os.path.join(out_dir, self.suggested_name)
            with open(self.last_saved_path, "wb") as f:
                f.write(self.carved_bytes)
                
        if self.parent_tool:
            self.parent_tool.current_bios_file = self.last_saved_path
            if hasattr(self.parent_tool, 'hex_data_signal'):
                self.parent_tool.hex_data_signal.emit(self.carved_bytes)
            if hasattr(self.parent_tool, 'switch_display_tab'):
                self.parent_tool.switch_display_tab("HEX")
            self.parent_tool.log_to_terminal(f"[ACTION] Loaded carved EC into Hex Viewer ({os.path.basename(self.last_saved_path)}).")
            self.accept()

class LanguageDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("btn_language", "Language"))
        self.setFixedSize(340, 480)
        self.setStyleSheet("""
            QDialog {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                border: 1px solid #2d363f;
                font-family: 'Segoe UI', sans-serif;
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)
        
        title = QLabel("🌐 SELECT LANGUAGE")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-weight: 800; font-size: 14px; color: #4cd3e3; letter-spacing: 1px; margin-bottom: 4px;")
        layout.addWidget(title)
        
        # Languages List
        from PySide6.QtWidgets import QListWidget, QListWidgetItem
        self.lang_list = QListWidget()
        self.lang_list.setStyleSheet("""
            QListWidget {
                background-color: #14171a;
                border: 1px solid #283038;
                border-radius: 8px;
                color: #e2e8f0;
                font-size: 12px;
                padding: 4px;
            }
            QListWidget::item {
                padding: 8px 12px;
                border-radius: 6px;
                margin-bottom: 2px;
            }
            QListWidget::item:hover {
                background-color: #1e242a;
                color: #4cd3e3;
            }
            QListWidget::item:selected {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2ac4db, stop:1 #1fa2b5);
                color: #0b151a;
                font-weight: bold;
            }
        """)
        layout.addWidget(self.lang_list)
        
        self.lang_data = lm.get_available_langs()
        current_code = lm.current_lang
        
        for lang in self.lang_data:
            item = QListWidgetItem(f"{lang['flag']} {lang['name']}")
            item.setData(Qt.UserRole, lang['code'])
            self.lang_list.addItem(item)
            if lang['code'] == current_code:
                item.setSelected(True)
                
        # Buttons
        btn_layout = QHBoxLayout()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3c444a, stop:1 #2d3338);
                color: #c8d6e0;
                border: 1px solid #4a545c;
                border-radius: 6px;
                padding: 7px 18px;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #47525a;
                color: #ffffff;
            }
        """)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_apply = QPushButton("Apply")
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
                color: #0d171c;
                border: 1px solid #0ef6fd;
                border-radius: 6px;
                padding: 7px 22px;
                font-weight: 800;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #0ef6fd;
                color: #000000;
            }
        """)
        self.btn_apply.clicked.connect(self.accept)
        
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_apply)
        layout.addLayout(btn_layout)

    def get_selected_language(self):
        selected = self.lang_list.selectedItems()
        if selected:
            return selected[0].data(Qt.UserRole)
        return None

class DropZoneOverlay(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.hide()
        
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        # Deep Blue Neon Dim
        painter.fillRect(self.rect(), QColor(0, 243, 255, 30))
        
        # Glowing Border
        pen = QPen(QColor(0, 243, 255), 4)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawRect(self.rect().adjusted(10, 10, -10, -10))
        
        # Text
        painter.setPen(QColor(0, 243, 255))
        font = QFont("Orbitron", 20, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, ">>> INITIALIZE DECRYPTION <<<\nDROP BIOS FILE HERE")

    def resizeEvent(self, event):
        parent_widget = self.parentWidget()
        if parent_widget:
            self.setGeometry(parent_widget.rect())


class InternetStatusWidget(QLabel):
    """Self-contained internet status indicator. Uses Qt Signal for thread-safe UI updates."""

    # Signal emitted from background thread → received on main thread
    _result_signal = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        # Connect signal to UI update slot (thread-safe)
        self._result_signal.connect(self._update_ui)
        self._set_checking()
        # Periodic timer every 5 seconds
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._run_check)
        self._timer.start(5000)
        # First check after 1 second
        QTimer.singleShot(1000, self._run_check)

    def _set_checking(self):
        self.setText("● CHECKING...")
        self.setStyleSheet(
            "background: #252a2f; color: #ffb74d; font-weight: bold;"
            " border: 1px solid #4a3d24; padding: 2px 10px; border-radius: 10px;"
            " font-family: 'Segoe UI', sans-serif; font-size: 10px; letter-spacing: 0.5px;"
        )

    def _run_check(self):
        """Start background thread for connectivity check."""
        import threading
        threading.Thread(target=self._check_worker, daemon=True).start()

    def _check_worker(self):
        """Runs in background thread. Emits signal when done (thread-safe)."""
        import socket
        import urllib.request
        connected = False
        # Method 1: HTTP
        try:
            urllib.request.urlopen("http://www.google.com", timeout=4)
            connected = True
        except Exception:
            pass
        # Method 2: TCP socket fallback
        if not connected:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(3)
                s.connect(("8.8.8.8", 53))
                s.close()
                connected = True
            except Exception:
                connected = False
        # Emit signal → Qt delivers this safely to main thread
        self._result_signal.emit(connected)

    @Slot(bool)
    def _update_ui(self, connected):
        """Called on main thread via signal."""
        if connected:
            self.setText("● ONLINE")
            self.setStyleSheet(
                "background: #1c2524; color: #00ff88; font-weight: bold;"
                " border: 1px solid #1f4a3c; padding: 2px 10px; border-radius: 10px;"
                " font-family: 'Segoe UI', sans-serif; font-size: 10px; letter-spacing: 0.5px;"
            )
        else:
            self.setText("● OFFLINE")
            self.setStyleSheet(
                "background: #2a1c1d; color: #ff5252; font-weight: bold;"
                " border: 1px solid #4a2123; padding: 2px 10px; border-radius: 10px;"
                " font-family: 'Segoe UI', sans-serif; font-size: 10px; letter-spacing: 0.5px;"
            )


class CircularAvatarLabel(QLabel):
    """
    Circular Avatar Widget with Anti-aliased Clipping and Neon Glow Border.
    Supports user custom images and fallback to default R1 AI LAB logo.
    """
    clicked = Signal()
    right_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(58, 58)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click or Right-Click to Edit Profile")
        self._pixmap = QPixmap()
        self._hovered = False

    def set_avatar(self, pixmap: QPixmap):
        self._pixmap = pixmap
        self.update()

    def get_avatar(self) -> QPixmap:
        return self._pixmap

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        elif event.button() == Qt.MouseButton.RightButton:
            self.right_clicked.emit()
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        rect = QRectF(2, 2, self.width() - 4, self.height() - 4)

        # Draw dark circle background
        painter.setBrush(QColor("#101418"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(rect)

        # Draw clipped avatar image
        if not self._pixmap.isNull():
            path = QPainterPath()
            path.addEllipse(rect)
            painter.setClipPath(path)

            scaled = self._pixmap.scaled(
                int(rect.width()), int(rect.height()),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation
            )
            sx = int(rect.x() + (rect.width() - scaled.width()) / 2)
            sy = int(rect.y() + (rect.height() - scaled.height()) / 2)
            painter.drawPixmap(sx, sy, scaled)
            painter.setClipping(False)

        # Draw sleek border ring (neon cyan glow on hover)
        ring_color = QColor("#0ef6fd") if self._hovered else QColor("#00c8e0")
        pen = QPen(ring_color, 2)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect)
        painter.end()


class ProfileEditDialog(QDialog):
    """
    Unified dialog to manage both User Profile (Avatar Logo & Organization Name)
    and Software License (Status, Expiry, HWID, Product Key, Activation & Reset).
    Both functions are consolidated into this single management window.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Profile & License Management")
        self.setModal(True)
        self.setFixedWidth(460)
        
        from PySide6.QtCore import QSettings
        self.settings = QSettings("R1AILAB", "BIOS_TOOL")
        self.current_avatar_path = self.settings.value("user_profile_avatar_path", "")
        self.selected_avatar_path = self.current_avatar_path
        self.avatar_is_reset = False
        
        self.setStyleSheet("""
            QDialog {
                background-color: #141920;
                border: 1px solid #283038;
                border-radius: 10px;
            }
            QLabel {
                color: #e2e8f0;
                font-family: 'Segoe UI', sans-serif;
            }
            QLineEdit {
                background-color: #1c222a;
                color: #ffffff;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 6px 10px;
                font-family: 'Segoe UI', sans-serif;
                font-size: 11px;
            }
            QLineEdit:focus {
                border: 1px solid #00e5ff;
            }
            QLineEdit:read-only {
                background-color: #161b21;
                color: #8899a6;
                border: 1px solid #232c37;
            }
            QPushButton {
                background-color: #1e2631;
                color: #e2e8f0;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 6px 14px;
                font-family: 'Segoe UI', sans-serif;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #2b3543;
                border-color: #475569;
            }
            QPushButton#btnSave {
                background-color: #00c8e0;
                color: #0a1118;
                font-weight: bold;
                border: none;
            }
            QPushButton#btnSave:hover {
                background-color: #0ef6fd;
            }
            QPushButton#btnActivate {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
                color: #0d171c;
                border: 1px solid #0ef6fd;
                font-weight: bold;
            }
            QPushButton#btnActivate:hover {
                background: #0ef6fd;
                color: #000000;
            }
            QPushButton#btnClear {
                background-color: #2b1719;
                color: #f87171;
                border: 1px solid #4a2123;
            }
            QPushButton#btnClear:hover {
                background-color: #7f1d1d;
                color: #ffffff;
            }
        """)
        
        self._init_ui()

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 16, 18, 16)
        main_layout.setSpacing(12)
        
        # 1. Header
        header_layout = QVBoxLayout()
        header_layout.setSpacing(2)
        lbl_title = QLabel("PROFILE & LICENSE MANAGEMENT")
        lbl_title.setStyleSheet("font-size: 13px; font-weight: bold; color: #4cd3e3; letter-spacing: 1px;")
        header_layout.addWidget(lbl_title)
        
        lbl_sub = QLabel("Manage technician identity, branding logo, and software license activation.")
        lbl_sub.setStyleSheet("font-size: 10px; color: #64748b;")
        header_layout.addWidget(lbl_sub)
        main_layout.addLayout(header_layout)
        
        # 2. PROFILE SECTION
        prof_box = QGroupBox("PROFILE & BRANDING")
        prof_box.setStyleSheet("""
            QGroupBox {
                border: 1px solid #232d38;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
                font-weight: bold;
                font-size: 11px;
                color: #38bdf8;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }
        """)
        prof_layout = QHBoxLayout(prof_box)
        prof_layout.setContentsMargins(12, 12, 12, 12)
        prof_layout.setSpacing(14)
        
        # Left: Avatar + Buttons
        avatar_col = QVBoxLayout()
        avatar_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar_col.setSpacing(6)
        
        self.preview_avatar = CircularAvatarLabel(self)
        self.preview_avatar.setFixedSize(68, 68)
        self.preview_avatar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_avatar.clicked.connect(self._browse_image)
        avatar_col.addWidget(self.preview_avatar, alignment=Qt.AlignmentFlag.AlignCenter)
        
        avatar_btns = QHBoxLayout()
        avatar_btns.setSpacing(4)
        self.btn_browse = QPushButton("Change")
        self.btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse.setStyleSheet("padding: 2px 8px; font-size: 10px; color: #38bdf8;")
        self.btn_browse.clicked.connect(self._browse_image)
        avatar_btns.addWidget(self.btn_browse)
        
        self.btn_reset = QPushButton("Reset")
        self.btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset.setStyleSheet("padding: 2px 6px; font-size: 10px; color: #94a3b8; background: transparent; border: none;")
        self.btn_reset.clicked.connect(self._reset_image)
        avatar_btns.addWidget(self.btn_reset)
        avatar_col.addLayout(avatar_btns)
        prof_layout.addLayout(avatar_col)
        
        # Right: Name & Status
        name_col = QVBoxLayout()
        name_col.setSpacing(4)
        name_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        
        lbl_name_tag = QLabel("Organization / Technician Name:")
        lbl_name_tag.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: 600;")
        name_col.addWidget(lbl_name_tag)
        
        self.txt_name = QLineEdit()
        name_col.addWidget(self.txt_name)
        
        self.lbl_name_hint = QLabel("")
        name_col.addWidget(self.lbl_name_hint)
        prof_layout.addLayout(name_col)
        
        main_layout.addWidget(prof_box)
        
        # 3. LICENSE SECTION
        lic_box = QGroupBox("LICENSE & ACTIVATION")
        lic_box.setStyleSheet("""
            QGroupBox {
                border: 1px solid #232d38;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
                font-weight: bold;
                font-size: 11px;
                color: #38bdf8;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
            }
        """)
        lic_layout = QVBoxLayout(lic_box)
        lic_layout.setContentsMargins(12, 12, 12, 12)
        lic_layout.setSpacing(8)
        
        # License Status & Holder Info
        lic_status_row = QHBoxLayout()
        self.lbl_license_status = QLabel("Status: Checking...")
        self.lbl_license_status.setStyleSheet("font-size: 12px; font-weight: bold;")
        lic_status_row.addWidget(self.lbl_license_status)
        lic_status_row.addStretch()
        lic_layout.addLayout(lic_status_row)
        
        self.lbl_license_details = QLabel("")
        self.lbl_license_details.setStyleSheet("color: #8899a6; font-size: 10px;")
        lic_layout.addWidget(self.lbl_license_details)
        
        # Hardware ID Row
        hwid_row = QHBoxLayout()
        hwid_row.setSpacing(6)
        
        import license_manager
        my_hwid = license_manager.get_hardware_id()
        self.txt_hwid = QLineEdit(my_hwid)
        self.txt_hwid.setReadOnly(True)
        self.txt_hwid.setStyleSheet("background-color: #111418; border: 1px solid #283038; border-radius: 5px; padding: 4px 8px; color: #4cd3e3; font-family: Consolas, monospace; font-size: 11px; font-weight: bold;")
        hwid_row.addWidget(self.txt_hwid)
        
        self.btn_copy_hwid = QPushButton("Copy HWID")
        self.btn_copy_hwid.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy_hwid.setStyleSheet("padding: 4px 10px; font-size: 10px;")
        self.btn_copy_hwid.clicked.connect(self.copy_hwid)
        hwid_row.addWidget(self.btn_copy_hwid)
        lic_layout.addLayout(hwid_row)
        
        # Product Key Input Row
        lbl_key_tag = QLabel("Enter 25-Character Product Key:")
        lbl_key_tag.setStyleSheet("color: #94a3b8; font-size: 10px; font-weight: 600; margin-top: 2px;")
        lic_layout.addWidget(lbl_key_tag)
        
        self.txt_key = QLineEdit()
        self.txt_key.setPlaceholderText("KQGX3-B6NBY-CT79F-G473H-G6PHD")
        self.txt_key.setStyleSheet("font-family: Consolas, monospace; font-size: 12px; font-weight: bold; letter-spacing: 0.5px;")
        self.txt_key.textChanged.connect(self._auto_format_key)
        lic_layout.addWidget(self.txt_key)
        
        # License Action Buttons (Activate & Clear)
        lic_btn_row = QHBoxLayout()
        lic_btn_row.setSpacing(8)
        
        self.btn_activate = QPushButton("ACTIVATE KEY")
        self.btn_activate.setObjectName("btnActivate")
        self.btn_activate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_activate.clicked.connect(self.do_activate)
        lic_btn_row.addWidget(self.btn_activate)
        
        self.btn_clear_license = QPushButton("Clear License")
        self.btn_clear_license.setObjectName("btnClear")
        self.btn_clear_license.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_license.clicked.connect(self.do_clear_license)
        lic_btn_row.addWidget(self.btn_clear_license)
        
        lic_layout.addLayout(lic_btn_row)
        main_layout.addWidget(lic_box)
        
        # 4. BOTTOM ACTION BUTTONS (Save & Close)
        main_layout.addSpacing(2)
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(10)
        
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.reject)
        bottom_row.addWidget(self.btn_close)
        
        bottom_row.addStretch()
        
        self.btn_save = QPushButton("Save Profile")
        self.btn_save.setObjectName("btnSave")
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save_changes)
        bottom_row.addWidget(self.btn_save)
        
        main_layout.addLayout(bottom_row)
        
        # Load avatar and refresh status
        self._load_current_avatar()
        self.refresh_status()

    def _auto_format_key(self, text):
        if getattr(self, '_formatting', False):
            return
        self._formatting = True
        try:
            if text.startswith("R1BT-"):
                return
            clean = "".join(c for c in text.upper() if c.isalnum())
            if len(clean) > 25:
                clean = clean[:25]
            formatted = "-".join(clean[i:i+5] for i in range(0, len(clean), 5))
            if formatted != text:
                self.txt_key.setText(formatted)
                self.txt_key.setCursorPosition(len(formatted))
        finally:
            self._formatting = False

    def copy_hwid(self):
        QApplication.clipboard().setText(self.txt_hwid.text())
        self.btn_copy_hwid.setText("Copied!")
        QTimer.singleShot(1500, lambda: self.btn_copy_hwid.setText("Copy HWID"))

    def refresh_status(self):
        import license_manager
        import datetime
        self.active_license = license_manager.get_active_license()
        self.is_license_active = bool(self.active_license and self.active_license.get('company'))
        
        if self.is_license_active:
            company = self.active_license.get('company', 'Unknown').strip()
            expiry = float(self.active_license.get('expiry_ts', 0))
            expiry_str = datetime.datetime.fromtimestamp(expiry).strftime('%d %B %Y, %I:%M %p')
            self.lbl_license_status.setText("Status: ● ACTIVATED")
            self.lbl_license_status.setStyleSheet("color: #00ff41; font-size: 12px; font-weight: bold;")
            self.lbl_license_details.setText(f"License Holder: {company}  |  Valid until: {expiry_str}")
            
            self.txt_name.setText(company)
            self.txt_name.setReadOnly(True)
            self.lbl_name_hint.setText("● Synced with Active License Key (Read-Only)")
            self.lbl_name_hint.setStyleSheet("color: #00ff88; font-size: 10px; font-weight: bold;")
            self.btn_clear_license.setEnabled(True)
        else:
            from programmer_guard import is_programmer_connected
            prog_conn = is_programmer_connected()
            if prog_conn:
                self.lbl_license_status.setText("Status: ● DEVICE CONNECTED")
                self.lbl_license_status.setStyleSheet("color: #00ff88; font-size: 12px; font-weight: bold;")
                self.lbl_license_details.setText("Hardware device is detected & active.")
            else:
                self.lbl_license_status.setText("Status: ○ NOT ACTIVATED")
                self.lbl_license_status.setStyleSheet("color: #ff5252; font-size: 12px; font-weight: bold;")
                self.lbl_license_details.setText("Enter a 25-character product key to activate without a programmer device.")
                
            custom_name = self.settings.value("user_profile_name", "R1 AI LAB").strip()
            self.txt_name.setText(custom_name)
            self.txt_name.setReadOnly(False)
            self.txt_name.setPlaceholderText("Enter custom organization name...")
            self.lbl_name_hint.setText("Custom Name Mode (Hardware Device / Free Edit)")
            self.lbl_name_hint.setStyleSheet("color: #38bdf8; font-size: 10px;")
            self.btn_clear_license.setEnabled(False)

    def do_activate(self):
        import license_manager
        key = self.txt_key.text().strip()
        if not key:
            QMessageBox.warning(self, "Missing Key", "Please enter a valid product key to activate.")
            return
            
        self.lbl_license_status.setText("Verifying online...")
        self.lbl_license_status.setStyleSheet("color: #ffd600; font-size: 12px; font-weight: bold;")
        QApplication.processEvents()
        
        success, msg = license_manager.verify_and_activate(key)
        if success:
            QMessageBox.information(self, "Activation Successful", msg)
            self.txt_key.clear()
            self.refresh_status()
            if self.parent():
                if hasattr(self.parent(), 'update_programmer_status'):
                    self.parent().update_programmer_status(True)
                if hasattr(self.parent(), 'update_avatar_display'):
                    self.parent().update_avatar_display()
        else:
            QMessageBox.critical(self, "Activation Failed", msg)
            self.refresh_status()

    def do_clear_license(self):
        reply = QMessageBox.question(
            self, "Clear License",
            "Are you sure you want to deactivate and remove the active license key from this machine?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            import license_manager
            license_manager.clear_cache()
            self.refresh_status()
            if self.parent():
                from programmer_guard import is_programmer_connected
                if hasattr(self.parent(), 'update_programmer_status'):
                    self.parent().update_programmer_status(is_programmer_connected())
                if hasattr(self.parent(), 'update_avatar_display'):
                    self.parent().update_avatar_display()
            QMessageBox.information(self, "License Removed", "License key removed successfully.")

    def _load_current_avatar(self):
        default_logo = os.path.join(str(get_app_root()), "assets", "profile_avatar.png")
        if not os.path.exists(default_logo):
            default_logo = os.path.join(str(get_app_root()), "assets", "R1AILAB.png")
        if not os.path.exists(default_logo):
            default_logo = os.path.join(os.getcwd(), "assets", "profile_avatar.png")
        if not os.path.exists(default_logo):
            default_logo = os.path.join(os.getcwd(), "assets", "R1AILAB.png")
            
        pix = QPixmap()
        if not self.avatar_is_reset and self.selected_avatar_path and os.path.exists(self.selected_avatar_path):
            pix.load(self.selected_avatar_path)
            
        if pix.isNull() and os.path.exists(default_logo):
            pix.load(default_logo)
            
        self.preview_avatar.set_avatar(pix)

    def _browse_image(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Profile / Logo Image",
            "",
            "Image Files (*.png *.jpg *.jpeg *.bmp *.ico *.webp);;All Files (*)"
        )
        if file_path and os.path.exists(file_path):
            self.selected_avatar_path = file_path
            self.avatar_is_reset = False
            self._load_current_avatar()

    def _reset_image(self):
        self.selected_avatar_path = ""
        self.avatar_is_reset = True
        self._load_current_avatar()

    def _save_changes(self):
        if self.avatar_is_reset:
            self.settings.setValue("user_profile_avatar_path", "")
        elif self.selected_avatar_path and os.path.exists(self.selected_avatar_path):
            self.settings.setValue("user_profile_avatar_path", self.selected_avatar_path)
            
        if not self.is_license_active:
            new_name = self.txt_name.text().strip()
            if new_name:
                self.settings.setValue("user_profile_name", new_name)
                
        if self.parent() and hasattr(self.parent(), 'update_avatar_display'):
            self.parent().update_avatar_display()
            
        self.accept()


class DmiValueText(QTextEdit):
    """Selectable, plain DMI text. Soft wrapping never alters the stored value."""
    def __init__(self, text, parent=None):
        from PySide6.QtGui import QTextOption
        super().__init__(parent)
        self.setReadOnly(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self.setAcceptRichText(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().setDocumentMargin(0)
        self.setMinimumWidth(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().documentLayout().documentSizeChanged.connect(self._fit_text_height)
        self.setPlainText(text)

    def _fit_text_height(self, size):
        from math import ceil
        margins = self.contentsMargins()
        height = max(1, ceil(size.height()) + margins.top() + margins.bottom())
        if self.minimumHeight() != height or self.maximumHeight() != height:
            self.setFixedHeight(height)

    def _copy_full_value(self):
        # Use the original plain text irrespective of cursor selection or soft wrapping.
        QApplication.clipboard().setText(self.toPlainText())

    def _show_context_menu(self, viewport_pos):
        menu = QMenu(self)
        copy_action = menu.addAction("Copy")
        copy_action.setEnabled(bool(self.toPlainText()))
        win = self.window()
        download_action = None
        if self is getattr(win, 'dmi_lbl_model', None):
            from hp_bios_cache import SUPPORTED_BRANDS
            for brand in SUPPORTED_BRANDS:
                if win._bios_available(brand):
                    download_action = menu.addAction(f'Download {brand} BIOS…')
                    break
        action = menu.exec(self.viewport().mapToGlobal(viewport_pos))
        if action == copy_action:
            self._copy_full_value()
        elif download_action is not None and action == download_action:
            win.open_bios_downloader(brand)
        menu.deleteLater()

    def text(self):
        return self.toPlainText()

    @Slot(str)
    def setText(self, value):
        self.setPlainText(value)

    def wheelEvent(self, event):
        # Let the containing DMI panel scroll, not the individual field.
        event.ignore()


class DmiSerialLabel(DmiValueText):
    """
    Interactive DMI Serial Label:
    - Normal state: dark slate background, grey text if N/A, cyan bold text if valid.
    - Hover state: glowing cyan border & text, pointing hand cursor.
    - Double click: Copies serial to clipboard & opens official OEM support portal with serial prefilled.
    - Right click: Context menu to copy serial or search online (dynamically tailored to detected brand).
    """
    double_clicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__("N/A", parent)
        self.setObjectName("DmiSerialLabel")
        self._target_brand = ""
        self._update_style(False)

    def get_current_brand(self) -> str:
        """Dynamically detect current brand from main window or cached target brand."""
        win = self.window()
        if hasattr(win, 'dmi_lbl_brand'):
            b = win.dmi_lbl_brand.text().strip()
            if b and b not in ("N/A", "Unknown", "", "Detecting...", "?"):
                return b
        if self._target_brand and self._target_brand not in ("N/A", "Unknown", "", "Detecting...", "?"):
            return self._target_brand
        return "HP"

    _BRAND_PORTALS = [
        ('SURFACE', 'Microsoft Surface Support', 'support.microsoft.com',
         surface_identity.SUPPORT, surface_identity.SUPPORT, 'support.microsoft.com'),
        ("DELL",    "Dell Support",     "dell.com/support",        "https://www.dell.com/support/home/en-us",                  "https://www.dell.com/support/home/en-us/product-support/servicetag/{serial}/drivers", "dell.com/support"),
        ("LENOVO",  "Lenovo Support",   "pcsupport.lenovo.com",    "https://pcsupport.lenovo.com/us/en/",                      "https://pcsupport.lenovo.com/us/en/search?query={serial}",                           "pcsupport.lenovo.com"),
        ("ACER",    "Acer Support",     "acer.com/support",        "https://www.acer.com/us-en/support/drivers-and-manuals",   "https://www.acer.com/us-en/support/drivers-and-manuals?search={serial}",             "acer.com"),
        ("ASUS",    "ASUS Support",     "asus.com/support",        "https://www.asus.com/support/download-center/",            "https://www.asus.com/searchresult?searchType=support&searchKey={serial}",            "asus.com"),
        ("APPLE",   "Apple Support",    "support.apple.com",       "https://support.apple.com/",                               "https://support.apple.com/specs/{serial}",                                           "support.apple.com"),
        ("MSI",     "MSI Support",      "msi.com/support",         "https://www.msi.com/support",                              "https://www.msi.com/search/{serial}",                                                "msi.com"),
        ("TOSHIBA", "Dynabook Support", "support.dynabook.com",    "https://support.dynabook.com/",                            "https://support.dynabook.com/support/modelHome?freeText={serial}",                   "support.dynabook.com"),
        ("DYNABOOK","Dynabook Support", "support.dynabook.com",    "https://support.dynabook.com/",                            "https://support.dynabook.com/support/modelHome?freeText={serial}",                   "support.dynabook.com"),
        ("SAMSUNG", "Samsung Support",  "samsung.com/support",     "https://www.samsung.com/us/support/",                      "https://www.samsung.com/us/support/search/?searchvalue={serial}",                    "samsung.com"),
        ("GIGABYTE","Gigabyte Support", "gigabyte.com/support",    "https://www.gigabyte.com/Support",                         "https://www.gigabyte.com/Search?kw={serial}",                                        "gigabyte.com"),
    ]
    _DEFAULT_PORTAL = ("HP", "HP Support", "support.hp.com/drivers", "https://support.hp.com/us-en/drivers", "https://partsurfer.hp.com/Search.aspx?searchText={serial}", "support.hp.com")

    @classmethod
    def resolve_brand_portal(cls, brand_str: str) -> dict:
        """Return portal metadata dict for a brand without deep WAF-blocked API/redirect URLs."""
        b_up = (brand_str or "").upper()
        matched = next((entry for entry in cls._BRAND_PORTALS if entry[0] in b_up), cls._DEFAULT_PORTAL)
        key, name, domain, safe_url, direct_tpl, site_dom = matched
        return {
            "key": key,
            "name": name,
            "domain": domain,
            "safe_url": safe_url,
            "direct_tpl": direct_tpl,
            "site_domain": site_dom,
        }

    def get_current_model(self) -> str:
        """Return detected System Model from main window if valid, else empty string."""
        win = self.window()
        if hasattr(win, 'dmi_lbl_model'):
            m = win.dmi_lbl_model.text().strip()
            if m and m not in ("N/A", "Unknown", "", "Detecting...", "?"):
                return m
        return ""

    def get_brand_portal_info(self):
        """Returns (Portal Name, Portal Domain) based on current brand."""
        p = self.resolve_brand_portal(self.get_current_brand())
        return p["name"], p["domain"]

    def set_serial_value(self, val: str, brand: str = ""):
        if brand and brand not in ("N/A", "Unknown", "", "Detecting...", "?"):
            self._target_brand = brand
        is_valid = bool(val and str(val).strip() not in ("N/A", "Unknown", "", "Detecting...", "?"))
        display_text = str(val).strip() if is_valid else "N/A"
        self.setText(display_text)
        self._update_style(is_valid)

    def _update_style(self, is_valid: bool):
        if is_valid:
            portal_name, _ = self.get_brand_portal_info()
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(f"Double-click to open {portal_name} (Serial copied to clipboard; paste with Ctrl+V)\nRight-click for copy and support options")
            self.setStyleSheet("""
                QTextEdit#DmiSerialLabel {
                    color: #4cd3e3;
                    background-color: #172227;
                    border: 1px solid #1f4a56;
                    font-family: Consolas, monospace;
                    font-weight: bold;
                    border-radius: 4px;
                    padding: 2px 6px;
                }
                QTextEdit#DmiSerialLabel:hover {
                    color: #00f3ff;
                    background-color: #1c2e38;
                    border: 1px solid #00f3ff;
                }
            """)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.setToolTip("")
            self.setStyleSheet("""
                QTextEdit#DmiSerialLabel {
                    color: #556270;
                    background-color: #14171a;
                    border: 1px solid #273038;
                    font-family: Consolas, monospace;
                    font-weight: bold;
                    border-radius: 4px;
                    padding: 2px 6px;
                }
            """)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            text = self.text().strip()
            if text and text not in ("N/A", "Unknown", "", "Detecting...", "?"):
                self.double_clicked.emit(text)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def _show_context_menu(self, pos):
        text = self.text().strip()
        if not text or text in ("N/A", "Unknown", "", "Detecting...", "?"):
            return super()._show_context_menu(pos)
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #0f1722;
                color: #e2e8f0;
                border: 1px solid #0284c7;
                border-radius: 6px;
                padding: 4px;
                font-family: 'Segoe UI', sans-serif;
                font-size: 11px;
            }
            QMenu::item {
                padding: 5px 18px 5px 12px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #0284c7;
                color: #ffffff;
            }
        """)
        brand = self.get_current_brand()
        portal = self.resolve_brand_portal(brand)
        model = self.get_current_model()
        copy_act = menu.addAction(f"Copy Serial ({text})")
        portal_act = menu.addAction(f"Open {portal['name']} ({portal['domain']} - Paste Serial)")
        hp_partsurfer_act = download_act = None
        from hp_bios_cache import SUPPORTED_BRANDS
        vendor = next((name for name in SUPPORTED_BRANDS if name.upper() == portal['key']), None)
        google_site_act = direct_act = asus_laptop_act = google_act = None
        if portal["key"] == "HP":
            hp_partsurfer_act = menu.addAction("Open HP PartSurfer (partsurfer.hp.com - Paste Serial)")
        if vendor and hasattr(self.window(), '_bios_available') and self.window()._bios_available(vendor):
            download_act = menu.addAction(f'Download {vendor} BIOS…')
        if portal['key'] != 'HP':
            google_site_act = menu.addAction(f"Find Official {portal['key']} BIOS via Google (No Block)")
            direct_act = menu.addAction(f"Try Direct Serial Lookup ({portal['domain']})")
            if "ASUS" in brand.upper():
                asus_laptop_act = menu.addAction("Open ASUS Laptop Support (id=155)")
            google_act = menu.addAction("Search BIOS / Drivers on Google (All Sites)")

        action = menu.exec(self.viewport().mapToGlobal(pos))
        menu.deleteLater()
        if not action:
            return

        import urllib.parse
        win = self.window()

        def _launch(target_url: str, target_name: str):
            if hasattr(win, "open_support_url_with_serial"):
                win.open_support_url_with_serial(text, target_url, target_name)
                return
            import webbrowser
            cb = QApplication.clipboard()
            if cb:
                cb.setText(text.strip())
            webbrowser.open(target_url)

        if action == copy_act:
            self._copy_full_value()
        elif action == portal_act:
            self.double_clicked.emit(text)
        elif action == google_site_act:
            target_term = f'"{model}"' if model else text
            query = f"site:{portal['site_domain']} {target_term} bios drivers"
            _launch(f"https://www.google.com/search?q={urllib.parse.quote(query)}", f"Google ({portal['site_domain']})")
        elif hp_partsurfer_act and action == hp_partsurfer_act:
            _launch("https://partsurfer.hp.com/", "HP PartSurfer")
        elif download_act is not None and action == download_act:
            win.open_bios_downloader(vendor)
        elif action == direct_act:
            _launch(portal["direct_tpl"].format(serial=urllib.parse.quote(text)), portal["name"])
        elif asus_laptop_act and action == asus_laptop_act:
            _launch("https://www.asus.com/support/?id=155", "ASUS Laptop Support")
        elif action == google_act:
            target_term = model if model else text
            _launch(
                f"https://www.google.com/search?q={urllib.parse.quote(brand + ' ' + target_term + ' bios firmware download')}",
                "Google Search",
            )


class _DmiWheelFilter(QObject):
    """Ensure mouse-wheel and trackpad scroll events over any DMI label scroll the DMI QScrollArea."""

    def __init__(self, scroll_area):
        super().__init__(scroll_area)
        self._scroll_area = scroll_area

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel and self._scroll_area is not None:
            vbar = self._scroll_area.verticalScrollBar()
            hbar = self._scroll_area.horizontalScrollBar()
            pix = event.pixelDelta()
            ang = event.angleDelta()

            dy = pix.y() if not pix.isNull() else int(ang.y() / 120.0 * 32)
            dx = pix.x() if not pix.isNull() else int(ang.x() / 120.0 * 32)

            shift_down = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if shift_down and hbar and hbar.maximum() > 0:
                delta = dx if dx != 0 else dy
                if delta != 0:
                    hbar.setValue(hbar.value() - delta)
                    event.accept()
                    return True

            if dy != 0 and vbar and vbar.maximum() > 0:
                vbar.setValue(vbar.value() - dy)
                event.accept()
                return True

            if dx != 0 and hbar and hbar.maximum() > 0:
                hbar.setValue(hbar.value() - dx)
                event.accept()
                return True
        return super().eventFilter(obj, event)


_BIOS_OPEN_EXTENSIONS = frozenset({
    '.bin', '.rom', '.fd', '.cap', '.bak', '.exe', '.pfs', '.pkg', '.sbk', '.sbi', '.msdm',
})


class BiosServiceTool(QMainWindow):
    mea_output_signal = Signal(list, list)
    progress_signal = Signal(int)
    loading_signal = Signal(bool, str, float) # (show/hide, text, estimate)
    task_finished_signal = Signal()
    hex_data_signal = Signal(object)
    repair_output_ready = Signal(str, object)
    module_buttons_signal = Signal(dict)
    overlay_log_signal = Signal(str)
    status_text_signal = Signal(str)
    dmi_update_signal = Signal(str, str, str, str, str)  # brand, model, platform, mac, serial
    dmi_details_signal = Signal(object)  # Full extracted/loaded DMI dict {"brand", "details", "offsets", "regions"}
    rg_exe_files_ready = Signal(object)  # Passes extracted file list to main thread
    all_rg_matches_ready = Signal(object)  # Passes multi-region match dict to main thread for dialog
    trigger_rg_save_dialog = Signal(str)  # Triggers save dialog from background thread with pre-filled name
    bios_loaded_signal = Signal(object, str, object)  # Request, detected brand and corresponding image

    @property
    def hex_model(self):
        if hasattr(self, 'hex_tabs') and self.hex_tabs.count() > 0:
            w = self.hex_tabs.currentWidget()
            if hasattr(w, 'hex_model'): return w.hex_model
        if not hasattr(self, '_fallback_hex_model'): self._fallback_hex_model = HexTableModel(b"")
        return self._fallback_hex_model

    @property
    def hex_view(self):
        if hasattr(self, 'hex_tabs') and self.hex_tabs.count() > 0:
            w = self.hex_tabs.currentWidget()
            if hasattr(w, 'hex_view'): return w.hex_view
        if not hasattr(self, '_fallback_hex_view'): self._fallback_hex_view = QTableView()
        return self._fallback_hex_view

    def add_new_hex_tab(self, title, data=b"", file_path=None):
        tab = HexEditorTab(data, self)
        tab.log_signal.connect(self.log_to_terminal)
        tab.file_path = file_path
        tab.hex_model.modelReset.connect(self._sync_logo_buttons)
        tab._base_title = title
        # Sync theme state to the model
        if hasattr(self, 'is_light_mode'):
            tab.hex_model.is_light_mode = self.is_light_mode
        idx = self.hex_tabs.addTab(tab, title)
        self.hex_tabs.setCurrentIndex(idx)
        # When modified, update tab title with '*'
        tab.modified_signal.connect(lambda t=tab: self._on_tab_modified(t))
        
        if file_path and os.path.exists(file_path):
            self._push_recent_file(file_path)
            if hasattr(self, '_file_watcher') and file_path not in self._file_watcher.files():
                self._file_watcher.addPath(file_path)
            if hasattr(self, '_watched_tab_map'):
                self._watched_tab_map[file_path] = tab
        
        return tab

    def _on_tab_modified(self, tab):
        idx = self.hex_tabs.indexOf(tab)
        if idx >= 0:
            base = tab._base_title
            self.hex_tabs.setTabText(idx, f"* {base}")

    def _on_tab_double_clicked(self, idx):
        if idx < 0: return
        tab = self.hex_tabs.widget(idx)
        if not tab: return
        current_title = tab._base_title
        new_title, ok = QInputDialog.getText(
            self, "Rename Tab", "New tab name:", text=current_title
        )
        if ok and new_title.strip():
            tab._base_title = new_title.strip()
            prefix = "* " if tab._is_modified else ""
            self.hex_tabs.setTabText(idx, prefix + tab._base_title)

    def close_hex_tab(self, index):
        if self.hex_tabs.count() > 1:
            w = self.hex_tabs.widget(index)
            # Unwatch from file system watcher
            if hasattr(w, 'file_path') and w.file_path:
                if hasattr(self, '_file_watcher'):
                    self._file_watcher.removePath(w.file_path)
                if hasattr(self, '_watched_tab_map'):
                    self._watched_tab_map.pop(w.file_path, None)
            self.hex_tabs.removeTab(index)
            if w:
                w.deleteLater()
        else:
            w = self.hex_tabs.currentWidget()
            if hasattr(w, 'hex_model'):
                if getattr(w.hex_model.document, 'surface_info', None):
                    # Closing the last tab empties, rather than removes, its editor.
                    # Drop the old source before modelReset re-evaluates actions.
                    w.file_path = None
                    self.current_bios_file = None
                    self._bios_load_request = None
                    self.current_regions_map = {}
                    w._base_title = 'Main BIOS'
                    self.hex_tabs.setTabText(0, w._base_title)
                    w.mark_clean()
                w.hex_model.set_data(b"")

    @Slot(object, str, object)
    def _on_bios_loaded(self, request, brand, data):
        # Keep detection and bytes together. A late worker must not attach a brand
        # action to the next backup, even if the user reopened the same path.
        if request is not self._bios_load_request or request[0] != self.current_bios_file:
            return
        self._bios_load_request = None
        self._on_hex_data_received(data, detected_brand=brand)
        if not self._surface_locked():
            if hasattr(self, 'dmi_lbl_brand'):
                self.dmi_lbl_brand.setText(brand)
            self._update_brand_tools(brand)

    @Slot(object)
    def _on_hex_data_received(self, data, *, detected_brand=None):
        file_title = os.path.basename(self.current_bios_file) if hasattr(self, 'current_bios_file') and self.current_bios_file else "Main BIOS"
        file_path = getattr(self, 'current_bios_file', None)

        if not hasattr(self, 'hex_tabs') or self.hex_tabs.count() == 0:
            tab = self.add_new_hex_tab(file_title, data, file_path=file_path)
            if hasattr(self, 'current_regions_map'):
                tab.hex_model.set_regions(self.current_regions_map)
            tab.mark_clean()
        else:
            w = self.hex_tabs.currentWidget()
            model = w.hex_model
            model.set_data(data)
            if hasattr(self, 'current_regions_map'):
                model.set_regions(self.current_regions_map)
            # Update tab title
            if hasattr(w, '_base_title'):
                w._base_title = file_title
                w.file_path = file_path
                w.mark_clean()
            idx = self.hex_tabs.indexOf(w)
            if idx >= 0:
                self.hex_tabs.setTabText(idx, file_title)

        # A staged DMI profile is not evidence about the active firmware.
        document = self.hex_model.document
        if not getattr(document, 'surface_info', None):
            document.detected_brand = detected_brand if detected_brand != 'Surface' else None
        self._sync_logo_buttons()

        # Feed firmware data to Body Viewer
        if hasattr(self, 'body_viewer') and file_path:
            self.body_viewer.load_bios_file(file_path, data)

    def __init__(self):
        super().__init__()
        self.report_manager = ReportSettingsManager(get_app_root())
        self.mea_output_signal.connect(self._handle_mea_output_internal)
        
        # Initialize Overlays
        self.loading_overlay = LoadingOverlay(self)
        self.drop_overlay = DropZoneOverlay(self)
        
        self.loading_signal.connect(self._handle_loading_state)
        self.progress_signal.connect(self.loading_overlay.set_progress)
        self.overlay_log_signal.connect(self.loading_overlay.add_log)
        self.status_text_signal.connect(self.loading_overlay.set_status_text)
        self.task_finished_signal.connect(lambda: self.initiate_loader_stop(2000))
        
        self.setWindowTitle("R1 BIOS SERVICE TOOL")
        app_icon_path = get_resource_path(os.path.join("assets", "icon.ico"))
        if not os.path.exists(app_icon_path):
            app_icon_path = get_resource_path(os.path.join("assets", "R1AILAB.png"))
        
        if os.path.exists(app_icon_path):
            self.setWindowIcon(QIcon(app_icon_path))
        self.setMinimumSize(1000, 650)
        # Load saved theme (default dark)
        from PySide6.QtCore import QSettings as _QS
        _s = _QS("R1AILAB", "BIOS_TOOL")
        self.is_light_mode = _s.value("light_mode", False, type=bool)
        from PySide6.QtWidgets import QApplication as _QApp
        if self.is_light_mode:
            _QApp.instance().setStyleSheet(STYLESHEET_LIGHT)
        else:
            _QApp.instance().setStyleSheet(STYLESHEET_DARK)
        self.setAcceptDrops(True)
        
        # State
        self.is_programmer_connected = False
       
        
        self.current_bios_file = None
        self._bios_load_request = None
        self.current_regions_map = {}
        # Determine writable log file and workspace directory safely
        root_dir = get_app_root()
        try:
            test_file = os.path.join(root_dir, ".perm_test")
            with open(test_file, "w") as tf:
                tf.write("1")
            os.remove(test_file)
            self.log_file = os.path.join(root_dir, "app.log")
            self.workspace_dir = os.path.join(root_dir, "WORKSPACE")
        except Exception:
            fallback_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "R1_BIOS_TOOL")
            os.makedirs(fallback_dir, exist_ok=True)
            self.log_file = os.path.join(fallback_dir, "app.log")
            self.workspace_dir = os.path.join(fallback_dir, "WORKSPACE")
        self.reset_stage = 0
        self.original_source_dir = None  # Tracks the user's original backup BIOS folder for Save dialogs
        self.auto_save_prefix = "" # For custom prefixes during auto-save
        self.pending_save_name = ""  # Pre-filled save filename (e.g. after RG Fix)
        self.cached_dmi_info = None
        self.staged_dmi_profile = None
        
        # Hex Viewer Search Bar State
        self._hex_search_results = []
        self._hex_search_current_idx = -1
        self._hex_search_match_len = 0
        
        # Path Memory: Default to Downloads folder
        self.last_directory = os.path.join(os.path.expanduser("~"), "Downloads")
        if not os.path.exists(self.last_directory):
            self.last_directory = os.getcwd()
        
        # ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ Session & File Management ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬ÃƒÂ¢Ã¢â‚¬ÂÃ¢â€šÂ¬
        from PySide6.QtCore import QSettings, QFileSystemWatcher
        self._settings = QSettings("R1AILAB", "BIOS_TOOL")
        self._recent_files = self._settings.value("session/recent_files", [], type=list) or []
        self._file_watcher = QFileSystemWatcher(self)
        self._file_watcher.fileChanged.connect(self._on_watched_file_changed)
        self._watched_tab_map = {}  # path -> tab widget
        
        # Task Sentinel Flags
        self.is_task_running = False
        self.last_log_time = 0
        self.auto_decompile_pending = False
        self.skip_auto_repair = False
        
        # AUTO-SAVE LOGIC
        self.auto_save_timer = QTimer(self)
        self.auto_save_timer.timeout.connect(self.update_auto_save_ui)
        self.auto_save_countdown = 0
        self.is_auto_saving = False

        # Set up External Binaries PATH for BIOSUtilities
        external_path = os.path.join(get_app_root(), "external")
        if os.path.exists(external_path):
            os.environ["PATH"] = external_path + os.pathsep + os.environ.get("PATH", "")

        # Initialize Central Error Manager
        self.error_manager = ErrorManager(self)

        # Reset and Cleanup on Startup
        self.cleanup_temp_files()

        # Initialize/Clear log file safely
        try:
            with open(self.log_file, "w", encoding="utf-8") as f:
                f.write(f"--- Session Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        except Exception as e:
            print(f"[!] Warning: Could not initialize log file '{self.log_file}': {e}")
        
        self.setup_ui()
        
        # Connect data signals after UI setup ensures models exist
        self.hex_data_signal.connect(self._on_hex_data_received)
        self.repair_output_ready.connect(self._load_repair_for_save)
        self.module_buttons_signal.connect(self.enable_module_buttons)
        self.dmi_update_signal.connect(self._on_dmi_update)
        self.dmi_details_signal.connect(self._on_dmi_details_update)
        self.bios_loaded_signal.connect(self._on_bios_loaded)
        self.rg_exe_files_ready.connect(self._show_rg_exe_selection_dialog)
        self.all_rg_matches_ready.connect(self._show_all_rg_matches_dialog)
        self.trigger_rg_save_dialog.connect(self._open_rg_save_dialog)

        # Shortcuts
        self.shortcut_clear = QShortcut(QKeySequence("Ctrl+L"), self)
        self.shortcut_clear.activated.connect(self.clear_terminal_and_logs)
        
        # Apply current language translations
        self.retranslate_ui()

        # Automatic Cloud Update Check on Startup (like reference project)
        QTimer.singleShot(2500, self.check_startup_update)


    def setup_ui(self):
        # Main Layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar
        self.setup_sidebar(main_layout)

        # Content Area
        content_wrapper = QWidget()
        content_layout = QVBoxLayout(content_wrapper)
        content_layout.setContentsMargins(20, 20, 20, 20)
        content_layout.setSpacing(10)

        # --- TOP TOOLBAR ---
        self.top_toolbar = AnimatedToolbarMenu()
        
        # Clean Text Buttons (Driver Style)
        self.btn_open = QPushButton("OPEN")
        self.btn_open.setToolTip(t("btn_open", "OPEN BIOS"))
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.clicked.connect(self.open_bios_dialog)
        self.top_toolbar.add_widget(self.btn_open)

        self.btn_save = QPushButton("SAVE")
        self.btn_save.setToolTip(t("btn_save", "SAVE CHANGES"))
        self.btn_save.setEnabled(False)
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self.save_bios_changes)
        self.top_toolbar.add_widget(self.btn_save)

        self.btn_language = QPushButton(f"LANG [{lm.current_lang.upper()}]")
        self.btn_language.setToolTip(f"{t('btn_language', 'LANGUAGE')} [{lm.current_lang.upper()}]")
        self.btn_language.setEnabled(True)
        self.btn_language.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_language.clicked.connect(self.show_language_dialog)
        self.top_toolbar.add_widget(self.btn_language)
        
        self.btn_report = QPushButton("REPORT")
        self.btn_report.setToolTip(t("btn_report", "REPORT SETTINGS"))
        self.btn_report.setEnabled(True)
        self.btn_report.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_report.clicked.connect(self.show_report_settings_dialog)
        self.top_toolbar.add_widget(self.btn_report)
        
        self.btn_help = QPushButton("HELP")
        self.btn_help.setToolTip(t("btn_help", "HELP & SUPPORT"))
        self.btn_help.setEnabled(True)
        self.btn_help.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_help.clicked.connect(self.show_help_dialog)
        self.top_toolbar.add_widget(self.btn_help)
        
        self.btn_update = QPushButton("UPDATE")
        self.btn_update.setToolTip(t("btn_update", "CHECK FOR UPDATES"))
        self.btn_update.setEnabled(True)
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.clicked.connect(self.show_update_dialog)
        self.top_toolbar.add_widget(self.btn_update)
        
        content_layout.addWidget(self.top_toolbar)
        # -------------------

        # Panels Layout (Terminal & Hex) - Used QSplitter for resizability
        self.panels_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.panels_splitter.setHandleWidth(8)
        self.panels_splitter.setStyleSheet("QSplitter::handle { background-color: #1f2233; margin: 0 4px; border-radius: 2px; }")

        # Main Display Container (Shared Frame for Terminal & Hex Viewer)
        self.main_display_container = QWidget()
        self.main_display_container.setObjectName("MainDisplayContainer")
        display_container_layout = QVBoxLayout(self.main_display_container)
        display_container_layout.setContentsMargins(0, 0, 0, 0)
        display_container_layout.setSpacing(6)

        # Tab Button Bar (Top of Shared Frame)
        self.tab_btn_bar = QWidget()
        self.tab_btn_bar.setObjectName("TabButtonBar")
        self.tab_btn_bar.setStyleSheet("""
            QWidget#TabButtonBar {
                background-color: #0d0f1a;
                border: 1px solid #1f2233;
                border-radius: 4px;
            }
        """)
        tab_bar_layout = QHBoxLayout(self.tab_btn_bar)
        tab_bar_layout.setContentsMargins(6, 4, 6, 4)
        tab_bar_layout.setSpacing(8)

        # Tab Switch Buttons
        self.btn_tab_terminal = QPushButton("TERMINAL LOG")
        self.btn_tab_terminal.setObjectName("TabBtnTerminal")
        self.btn_tab_terminal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_terminal.clicked.connect(lambda: self.switch_display_tab("TERMINAL"))

        self.btn_tab_hex = QPushButton("HEX VIEWER")
        self.btn_tab_hex.setObjectName("TabBtnHex")
        self.btn_tab_hex.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_hex.clicked.connect(lambda: self.switch_display_tab("HEX"))

        self.btn_tab_body = QPushButton("BODY VIEWER")
        self.btn_tab_body.setObjectName("TabBtnBody")
        self.btn_tab_body.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_body.clicked.connect(lambda: self.switch_display_tab("BODY"))

        tab_bar_layout.addWidget(self.btn_tab_terminal)
        tab_bar_layout.addWidget(self.btn_tab_hex)
        tab_bar_layout.addWidget(self.btn_tab_body)
        tab_bar_layout.addStretch()

        display_container_layout.addWidget(self.tab_btn_bar)

        # Stacked Widget to switch between Terminal and Hex Viewer
        self.display_stack = QStackedWidget()
        self.display_stack.setObjectName("DisplayStack")

        # Page 0: Terminal Panel
        terminal_widget = QWidget()
        terminal_layout = QVBoxLayout(terminal_widget)
        terminal_layout.setContentsMargins(0, 0, 0, 0)
        terminal_layout.setSpacing(4)
        
        self.terminal_label_widget = QLabel("TERMINAL OUTPUT")
        self.terminal_label_widget.setStyleSheet("font-weight: bold; font-family: monospace; color: #888888; font-size: 11px; padding: 2px 4px;")
        terminal_layout.addWidget(self.terminal_label_widget)

        self.terminal = WatermarkTerminal()
        self.terminal.anchorClicked.connect(self.handle_terminal_link)
        terminal_layout.addWidget(self.terminal)

        self.display_stack.addWidget(terminal_widget)  # Index 0: Terminal

        # Page 1: Hex Viewer Panel
        self.hex_widget = QWidget()
        self.hex_widget.setObjectName("HexWidget")
        self.hex_widget.setAcceptDrops(True)
        
        hex_layout = QVBoxLayout(self.hex_widget)
        hex_layout.setContentsMargins(0, 0, 0, 0)
        hex_layout.setSpacing(2)
        
        # Hex Viewer Control & Search Bar (matching Body Viewer control bar)
        hex_header_w = QWidget()
        hex_header_w.setStyleSheet("""
            QWidget {
                background: #11141a;
                border: 1px solid #1f252e;
                border-radius: 6px;
            }
        """)
        hex_header = QHBoxLayout(hex_header_w)
        hex_header.setContentsMargins(6, 4, 6, 4)
        hex_header.setSpacing(6)

        self.hex_label_widget = QLabel("HEX VIEWER")
        self.hex_label_widget.setObjectName("HexLabel")
        self.hex_label_widget.setStyleSheet("color: #4cd3e3; font-weight: bold; font-size: 11px; letter-spacing: 0.5px; border: none; background: transparent;")
        hex_header.addWidget(self.hex_label_widget)

        hex_header.addStretch()

        # Search Type Combo (Auto / Hex / Text)
        self.hex_search_type = QComboBox()
        self.hex_search_type.addItems(["Auto", "Hex", "Text"])
        self.hex_search_type.setToolTip("Search mode: Auto detects hex or text")
        self.hex_search_type.setStyleSheet("""
            QComboBox {
                background-color: #0b0d12;
                color: #e2e8f0;
                border: 1px solid #28303d;
                border-radius: 4px;
                padding: 2px 6px;
                font-size: 11px;
                min-width: 52px;
            }
            QComboBox::drop-down { border: none; }
            QComboBox QAbstractItemView {
                background-color: #11141a;
                color: #e2e8f0;
                selection-background-color: #00f3ff;
                selection-color: #000000;
            }
        """)
        self.hex_search_type.currentIndexChanged.connect(self._on_hex_search_query_changed)
        hex_header.addWidget(self.hex_search_type)

        # Search Input
        self.hex_search_input = QLineEdit()
        self.hex_search_input.setPlaceholderText("🔍 Search (Hex / Text)...")
        self.hex_search_input.setMinimumWidth(160)
        self.hex_search_input.setMaximumWidth(240)
        self.hex_search_input.setStyleSheet("""
            QLineEdit {
                background-color: #0b0d12;
                color: #e2e8f0;
                border: 1px solid #28303d;
                border-radius: 4px;
                padding: 3px 8px;
                font-size: 11px;
                font-family: 'Segoe UI', Consolas, sans-serif;
            }
            QLineEdit:focus {
                border-color: #0ef6fd;
            }
        """)
        self.hex_search_input.textChanged.connect(self._on_hex_search_query_changed)
        self.hex_search_input.returnPressed.connect(self._on_hex_search_next)
        hex_header.addWidget(self.hex_search_input)

        # Match Count Badge / Indicator (shows total matches clearly)
        self.lbl_hex_search_count = QLabel("")
        self.lbl_hex_search_count.setToolTip("Total search results found")
        self.lbl_hex_search_count.setStyleSheet("""
            QLabel {
                color: #0ef6fd;
                background-color: #0d1117;
                border: 1px solid #30363d;
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 700;
                font-family: Consolas, 'Segoe UI', monospace;
                min-width: 65px;
            }
        """)
        self.lbl_hex_search_count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hex_header.addWidget(self.lbl_hex_search_count)

        # Prev / Next Navigation Buttons
        hex_btn_style = """
            QPushButton {
                background: #1c222b;
                color: #94a3b8;
                border: 1px solid #2d3748;
                border-radius: 4px;
                padding: 3px 7px;
                font-size: 10px;
                font-weight: bold;
                min-width: 22px;
            }
            QPushButton:hover {
                background: #2d3748;
                color: #00f3ff;
                border-color: #00f3ff;
            }
        """
        self.btn_hex_search_prev = QPushButton("▲")
        self.btn_hex_search_prev.setToolTip("Previous match (Shift+F3)")
        self.btn_hex_search_prev.setStyleSheet(hex_btn_style)
        self.btn_hex_search_prev.clicked.connect(self._on_hex_search_prev)
        hex_header.addWidget(self.btn_hex_search_prev)

        self.btn_hex_search_next = QPushButton("▼")
        self.btn_hex_search_next.setToolTip("Next match (Enter / F3)")
        self.btn_hex_search_next.setStyleSheet(hex_btn_style)
        self.btn_hex_search_next.clicked.connect(self._on_hex_search_next)
        hex_header.addWidget(self.btn_hex_search_next)

        hex_layout.addWidget(hex_header_w)

        self.hex_tabs = QTabWidget()
        self.hex_tabs.setTabsClosable(True)
        self.hex_tabs.tabCloseRequested.connect(self.close_hex_tab)
        self.hex_tabs.tabBar().setMovable(True)  # Tabs are draggable/re-orderable
        self.hex_tabs.tabBar().tabBarDoubleClicked.connect(self._on_tab_double_clicked)
        self.hex_tabs.currentChanged.connect(self._on_hex_tab_switched)
        self.hex_tabs.setStyleSheet("")
        
        self.add_tab_btn = QPushButton("+")
        self.add_tab_btn.setFixedSize(30, 25)
        self.add_tab_btn.setStyleSheet("background-color: transparent; font-weight: bold; border: none; color: #00f3ff; font-size: 14px;")
        self.add_tab_btn.clicked.connect(lambda: self.add_new_hex_tab("New Tab"))
        self.hex_tabs.setCornerWidget(self.add_tab_btn)
        
        hex_layout.addWidget(self.hex_tabs)
        
        # Hex Viewer Status Bar
        self.hex_status_bar = QWidget()
        self.hex_status_bar.setFixedHeight(24)
        self.hex_status_bar.setStyleSheet(
            "background-color: #0d0f1a; border-top: 1px solid #1f2233;"
        )
        sb_layout = QHBoxLayout(self.hex_status_bar)
        sb_layout.setContentsMargins(8, 0, 8, 0)
        sb_layout.setSpacing(16)
        
        _sb_style = "color: #888; font-size: 10px; font-family: Consolas, monospace;"
        _sb_val_style = "color: #00f3ff; font-size: 10px; font-family: Consolas, monospace; font-weight: bold;"
        
        sb_layout.addWidget(self._sb_label("Offset:", _sb_style))
        self.sb_offset = QLabel("-"); self.sb_offset.setStyleSheet(_sb_val_style)
        sb_layout.addWidget(self.sb_offset)
        
        sb_layout.addWidget(self._sb_sep())
        sb_layout.addWidget(self._sb_label("Selection:", _sb_style))
        self.sb_selection = QLabel("-"); self.sb_selection.setStyleSheet(_sb_val_style)
        sb_layout.addWidget(self.sb_selection)
        
        sb_layout.addWidget(self._sb_sep())
        sb_layout.addWidget(self._sb_label("File Size:", _sb_style))
        self.sb_filesize = QLabel("-"); self.sb_filesize.setStyleSheet(_sb_val_style)
        sb_layout.addWidget(self.sb_filesize)
        
        sb_layout.addWidget(self._sb_sep())
        self.sb_mode = QLabel("OVR"); self.sb_mode.setStyleSheet("color: #ffa500; font-size: 10px; font-family: Consolas; font-weight: bold;")
        sb_layout.addWidget(self.sb_mode)
        
        sb_layout.addStretch()
        
        sb_layout.addWidget(self._sb_label("RAM:", _sb_style))
        self.sb_ram = QLabel("-"); self.sb_ram.setStyleSheet(_sb_val_style)
        sb_layout.addWidget(self.sb_ram)
        
        hex_layout.addWidget(self.hex_status_bar)
        
        # Status Bar update timer
        self._sb_timer = QTimer(self)
        self._sb_timer.timeout.connect(self._update_hex_status_bar)
        self._sb_timer.start(1000)  # update every 1 second
        
        # Connect EventBus to update status bar on cursor/selection
        from core_workspace import event_bus as _eb
        _eb.cursor_moved.connect(self._sb_on_cursor)
        _eb.selection_changed.connect(self._sb_on_selection)
        
        # Add initial tab
        self.add_new_hex_tab("Main BIOS")

        self.display_stack.addWidget(self.hex_widget)  # Index 1: Hex Viewer

        # Page 2: Body Viewer Panel (UEFI Structure & Body Inspector)
        from body_viewer import BodyViewerWidget
        self.body_viewer = BodyViewerWidget(self)
        self.body_viewer.request_hex_view.connect(self._on_body_request_hex_view)
        self.display_stack.addWidget(self.body_viewer)  # Index 2: Body Viewer

        display_container_layout.addWidget(self.display_stack)

        self.main_display_container.setMinimumWidth(650)
        self.panels_splitter.addWidget(self.main_display_container)

        # DMI Panel (Right of display container)
        self.dmi_panel_widget = QWidget()
        self.dmi_panel_widget.setObjectName("DMIPanelWidget")
        self.dmi_panel_widget.setMinimumWidth(250)
        self.dmi_panel_widget.setMaximumWidth(400)
        self.setup_dmi_panel(self.dmi_panel_widget)
        self.panels_splitter.addWidget(self.dmi_panel_widget)
        
        # Set shared display to take 70% space and DMI panel to take 30%
        self.panels_splitter.setSizes([700, 300])
        content_layout.addWidget(self.panels_splitter, 2)
        
        # Install event filter for hex viewer drop event
        self.hex_widget_filter = HexWidgetEventFilter(self)
        self.hex_widget.installEventFilter(self.hex_widget_filter)
        self.hex_tabs.setAcceptDrops(True)
        self.hex_tabs.installEventFilter(self.hex_widget_filter)
        
        # Always start on the log. Opening Hex is an in-session action.
        self.switch_display_tab("TERMINAL")
        
        # Internet Status Indicator & Logs (Bottom Right)
        status_footer = QHBoxLayout()
        status_footer.setSpacing(8)
        
        self.btn_show_logs = QPushButton("SHOW LOGS")
        self.btn_show_logs.setObjectName("LogButton")
        self.btn_show_logs.clicked.connect(self.show_logs_popup)
        status_footer.addWidget(self.btn_show_logs)

        # Version Badge placed directly beside SHOW LOGS
        cur_v = "R1.1.0.0"
        try:
            from update_manager import get_local_version
            cur_v = get_local_version()
        except Exception:
            pass
        self.lbl_version_badge = QLabel(f"VERSION {cur_v}")
        self.lbl_version_badge.setStyleSheet("""
            QLabel {
                color: #00f2ff;
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1a2228, stop:1 #0f1418);
                border: 1px solid #1f3640;
                border-radius: 4px;
                padding: 4px 10px;
                font-family: 'Segoe UI', Consolas, sans-serif;
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 0.5px;
            }
        """)
        status_footer.addWidget(self.lbl_version_badge)
        
        status_footer.addStretch()

        # Internet Status Indicator
        self.net_status_widget = InternetStatusWidget()
        status_footer.addWidget(self.net_status_widget)
        
        content_layout.addLayout(status_footer)

        main_layout.addWidget(content_wrapper)
    def setup_dmi_panel(self, parent_widget):
        layout = QVBoxLayout(parent_widget)
        layout.setContentsMargins(5, 0, 5, 0)
        layout.setSpacing(6)
        
        # ── 1. USER PROFILE SECTION (AT THE TOP) ──────────────────────────
        profile_title = QLabel("PROFILE")
        profile_title.setStyleSheet("font-weight: bold; font-family: 'Segoe UI', sans-serif; font-size: 12px; color: #4cd3e3; letter-spacing: 1px; margin-bottom: 2px;")
        layout.addWidget(profile_title)
        
        self.profile_group = QGroupBox()
        self.profile_group.setObjectName("UserProfileGroup")
        self.profile_group.setStyleSheet("""
            QGroupBox#UserProfileGroup {
                border: 1px solid #283038;
                border-radius: 8px;
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22272b, stop:1 #191c1f);
            }
            QGroupBox#UserProfileGroup:hover {
                border: 1px solid #384554;
            }
        """)
        self.profile_group.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.profile_group.customContextMenuRequested.connect(self._show_profile_context_menu)
        
        profile_vbox = QVBoxLayout(self.profile_group)
        profile_vbox.setContentsMargins(10, 10, 10, 10)
        profile_vbox.setSpacing(5)
        profile_vbox.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        # 1. Logo on top (centered)
        avatar_box = QHBoxLayout()
        avatar_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar_label = CircularAvatarLabel(self)
        self.avatar_label.setFixedSize(72, 72)
        self.avatar_label.setToolTip("Click or Right-Click to Manage Profile & License")
        self.avatar_label.clicked.connect(self.open_profile_edit_dialog)
        self.avatar_label.right_clicked.connect(self.open_profile_edit_dialog)
        avatar_box.addWidget(self.avatar_label)
        profile_vbox.addLayout(avatar_box)
        
        # 2. Organization Name directly underneath Logo
        self.lbl_profile_name = QLabel("R1 AI LAB")
        self.lbl_profile_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_profile_name.setStyleSheet("color: #ffffff; font-family: 'Segoe UI', sans-serif; font-size: 13px; font-weight: 700; margin-top: 2px;")
        self.lbl_profile_name.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lbl_profile_name.setToolTip("Click to Manage Profile & License")
        self.lbl_profile_name.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.lbl_profile_name.customContextMenuRequested.connect(self._show_profile_context_menu)
        self.lbl_profile_name.mousePressEvent = lambda e: self.open_profile_edit_dialog()
        profile_vbox.addWidget(self.lbl_profile_name)
        
        # 3. Active License / Programmer Status Badge
        prog_status_layout = QHBoxLayout()
        prog_status_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        prog_status_layout.setContentsMargins(0, 2, 0, 0)
        prog_status_layout.setSpacing(6)
        
        self.programmer_dot = QLabel("●")
        self.programmer_dot.setStyleSheet("color: #ff5252; font-size: 13px; padding: 0 1px;")
        self.programmer_dot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.programmer_dot.setToolTip("Click to Manage Profile & License")
        self.programmer_dot.mousePressEvent = lambda e: self.open_profile_edit_dialog()
        prog_status_layout.addWidget(self.programmer_dot)
        
        self.programmer_status_label = QLabel("DEVICE DISCONNECTED")
        self.programmer_status_label.setCursor(Qt.PointingHandCursor)
        self.programmer_status_label.setToolTip("Click to Manage Profile & License")
        self.programmer_status_label.mousePressEvent = lambda e: self.open_profile_edit_dialog()
        self.programmer_status_label.setStyleSheet(
            "background: #2a1c1d; color: #ff5252; font-size: 10px; font-weight: bold; font-family: 'Segoe UI', sans-serif; "
            "border: 1px solid #4a2123; border-radius: 6px; padding: 2px 8px;"
        )
        prog_status_layout.addWidget(self.programmer_status_label)
        profile_vbox.addLayout(prog_status_layout)
        
        layout.addWidget(self.profile_group)

        # ── 2. DMI INFORMATION SECTION (BELOW PROFILE) ───────────────────
        title_label = QLabel("DMI INFORMATION")
        title_label.setStyleSheet("font-weight: bold; font-family: 'Segoe UI', sans-serif; font-size: 12px; color: #4cd3e3; letter-spacing: 1px; margin-top: 6px; margin-bottom: 2px;")
        layout.addWidget(title_label)
        
        # Group Box (contains dynamic scrollable form)
        self.dmi_group = QGroupBox()
        self.dmi_group.setStyleSheet("""
            QGroupBox {
                border: 1px solid #283038;
                border-radius: 8px;
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22272b, stop:1 #191c1f);
            }
        """)
        dmi_group_vbox = QVBoxLayout(self.dmi_group)
        dmi_group_vbox.setContentsMargins(6, 6, 4, 6)
        dmi_group_vbox.setSpacing(0)

        self.dmi_scroll_area = QScrollArea()
        self.dmi_scroll_area.setWidgetResizable(True)
        self.dmi_scroll_area.setMinimumHeight(32)
        self.dmi_scroll_area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.dmi_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.dmi_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.dmi_scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.dmi_scroll_area.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollArea > QWidget > QWidget {
                background: transparent;
            }
            QScrollBar:vertical {
                background: #14171a;
                width: 10px;
                margin: 2px 0px 2px 2px;
                border-radius: 5px;
            }
            QScrollBar::handle:vertical {
                background: #336575;
                min-height: 24px;
                border-radius: 5px;
            }
            QScrollBar::handle:vertical:hover {
                background: #4cd3e3;
            }
            QScrollBar:horizontal {
                background: #14171a;
                height: 8px;
                margin: 2px 2px 0px 2px;
                border-radius: 4px;
            }
            QScrollBar::handle:horizontal {
                background: #336575;
                min-width: 24px;
                border-radius: 4px;
            }
            QScrollBar::handle:horizontal:hover {
                background: #4cd3e3;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
                height: 0px;
                width: 0px;
            }
        """)

        self.dmi_form_container = QWidget()
        self.dmi_form_container.setMinimumWidth(0)
        self.dmi_form_container.setStyleSheet("background: transparent;")
        self.dmi_form_layout = QFormLayout(self.dmi_form_container)
        self.dmi_form_layout.setContentsMargins(6, 6, 6, 6)
        self.dmi_form_layout.setSpacing(7)
        self.dmi_form_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        self.dmi_form_layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        self.dmi_form_layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        # Persistent core widgets (kept alive across dynamic rebuilds so references stay valid)
        self.dmi_lbl_brand = self._create_dmi_value_label("N/A")
        self.dmi_lbl_model = self._create_dmi_value_label("N/A")
        self.dmi_lbl_platform = self._create_dmi_value_label("N/A")
        self.dmi_lbl_mac = self._create_dmi_value_label("N/A")
        self.dmi_lbl_serial = DmiSerialLabel(self.dmi_form_container)
        self.dmi_lbl_serial.double_clicked.connect(self._on_dmi_serial_double_clicked)
        self._dmi_dynamic_widgets = []

        self.dmi_scroll_area.setWidget(self.dmi_form_container)
        self._dmi_wheel_filter = _DmiWheelFilter(self.dmi_scroll_area)
        self.dmi_scroll_area.viewport().installEventFilter(self._dmi_wheel_filter)
        self.dmi_form_container.installEventFilter(self._dmi_wheel_filter)
        for _core_w in (self.dmi_lbl_brand, self.dmi_lbl_model, self.dmi_lbl_platform, self.dmi_lbl_mac, self.dmi_lbl_serial):
            _core_w.installEventFilter(self._dmi_wheel_filter)
        dmi_group_vbox.addWidget(self.dmi_scroll_area)

        self._populate_dmi_panel("N/A", default_mode=True)

        self.dmi_group.setMinimumHeight(48)
        self.dmi_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.dmi_group, 1)
        
        # DMI Action Buttons (SAVE, LOAD, APPLY)
        # A separate footer reserves space for actions; only the data rows scroll.
        dmi_actions = QWidget(parent_widget)
        dmi_actions.setObjectName("DmiActionsFooter")
        dmi_actions.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        dmi_btn_layout = QVBoxLayout(dmi_actions)
        dmi_btn_layout.setSpacing(6)
        dmi_btn_layout.setContentsMargins(0, 6, 0, 2)
        
        row_save_load = QHBoxLayout()
        row_save_load.setSpacing(6)
        
        self.btn_save_dmi = QPushButton("SAVE DMI")
        self.btn_save_dmi.setEnabled(False) # Disabled until valid Model or Serial DMI info is present!
        self.btn_save_dmi.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_dmi.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                color: #4cd3e3;
                border: 1px solid #2ac4db;
                border-radius: 6px;
                padding: 7px 10px;
                font-size: 11px;
                font-weight: bold;
                font-family: 'Segoe UI', sans-serif;
            }
            QPushButton:hover {
                background: #2ac4db;
                color: #0b151a;
            }
            QPushButton:disabled {
                background: #181b1e;
                color: #484f58;
                border-color: #24292e;
            }
        """)
        self.btn_save_dmi.clicked.connect(self.save_dmi_handler)
        row_save_load.addWidget(self.btn_save_dmi)
        
        self.btn_load_dmi = QPushButton("LOAD DMI")
        self.btn_load_dmi.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_dmi.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                color: #ffb74d;
                border: 1px solid #d99b26;
                border-radius: 6px;
                padding: 7px 10px;
                font-size: 11px;
                font-weight: bold;
                font-family: 'Segoe UI', sans-serif;
            }
            QPushButton:hover {
                background: #ffb74d;
                color: #0b151a;
            }
            QPushButton:disabled {
                background: #181b1e;
                color: #484f58;
                border-color: #24292e;
            }
        """)
        self.btn_load_dmi.clicked.connect(self.load_dmi_handler)
        row_save_load.addWidget(self.btn_load_dmi)
        
        dmi_btn_layout.addLayout(row_save_load)
        
        self.btn_apply_dmi = QPushButton("APPLY DMI TO BIOS")
        self.btn_apply_dmi.setEnabled(False) # Enabled ONLY after valid DMI file is loaded
        self.btn_apply_dmi.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply_dmi.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8fe3ea, stop:0.4 #3598a6, stop:1 #247d8a);
                color: #0d171c;
                border: 1px solid #0ef6fd;
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 11px;
                font-weight: 800;
                font-family: 'Segoe UI', sans-serif;
                letter-spacing: 0.5px;
            }
            QPushButton:hover {
                background: #0ef6fd;
                color: #000000;
            }
            QPushButton:disabled {
                background: #181b1e;
                color: #454f59;
                border: 1px solid #23282d;
            }
        """)
        self.btn_apply_dmi.clicked.connect(self.apply_dmi_handler)
        dmi_btn_layout.addWidget(self.btn_apply_dmi)
        
        layout.addWidget(dmi_actions)
        
        # Recent Files button below DMI info
        self.btn_recent_files = QPushButton("Recent Files ▾")
        self.btn_recent_files.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024); color: #c8d6e0; border: 1px solid #333d47;"
            "border-radius: 6px; padding: 6px 12px; font-family: 'Segoe UI', sans-serif; font-size: 11px; font-weight: 600; margin-top: 6px;"
        )
        self.btn_recent_files.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recent_files.clicked.connect(self._show_recent_files_menu)
        layout.addWidget(self.btn_recent_files)
        
        layout.addStretch()
        
        # Initialize Profile Avatar display
        self.update_avatar_display()

    def update_avatar_display(self):
        """Loads and applies the avatar image and organization name from settings or active license."""
        from PySide6.QtCore import QSettings
        settings = QSettings("R1AILAB", "BIOS_TOOL")
        
        # 1. Avatar Image
        custom_path = settings.value("user_profile_avatar_path", "")
        default_logo = os.path.join(str(get_app_root()), "assets", "profile_avatar.png")
        if not os.path.exists(default_logo):
            default_logo = os.path.join(str(get_app_root()), "assets", "R1AILAB.png")
        if not os.path.exists(default_logo):
            default_logo = os.path.join(os.getcwd(), "assets", "profile_avatar.png")
        if not os.path.exists(default_logo):
            default_logo = os.path.join(os.getcwd(), "assets", "R1AILAB.png")
            
        pix = QPixmap()
        if custom_path and os.path.exists(custom_path):
            pix.load(custom_path)
            
        if pix.isNull() and os.path.exists(default_logo):
            pix.load(default_logo)
            
        if hasattr(self, 'avatar_label'):
            self.avatar_label.set_avatar(pix)
            
        # 2. Organization Name resolution (License Key vs Hardware Device)
        try:
            import license_manager
            active_license = license_manager.get_active_license()
        except Exception:
            active_license = None
            
        if active_license and active_license.get('company'):
            # Enforce registered company name if active via license
            user_name = active_license['company'].strip()
        else:
            # Active via Hardware Programmer Device or custom mode
            user_name = settings.value("user_profile_name", "").strip()
            if not user_name:
                user_name = "R1 AI LAB"
                
        if hasattr(self, 'lbl_profile_name'):
            self.lbl_profile_name.setText(user_name)

    def open_profile_edit_dialog(self):
        """Opens the sleek Profile Edit Dialog."""
        dialog = ProfileEditDialog(self)
        if dialog.exec():
            self.update_avatar_display()
            self.log_to_terminal("[SUCCESS] Profile configuration updated successfully.")

    def _show_profile_context_menu(self, pos=None):
        """Displays context menu when right-clicking on Profile avatar or section."""
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #1a222d;
                color: #e2e8f0;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 4px;
                font-family: 'Segoe UI', sans-serif;
                font-size: 11px;
            }
            QMenu::item {
                padding: 6px 20px 6px 12px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #0284c7;
                color: #ffffff;
            }
        """)
        action_manage = menu.addAction("⚙ Manage Profile & License...")
        selected = menu.exec(QCursor.pos())
        if selected == action_manage:
            self.open_profile_edit_dialog()

    @staticmethod
    def _is_valid_dmi_text(value):
        if value is None:
            return False
        s = str(value).strip()
        return bool(s) and s not in ("N/A", "Unknown", "None", "Detecting...", "?")

    def _create_dmi_key_label(self, text):
        lbl = QLabel(text, self.dmi_form_container)
        lbl.setStyleSheet(
            "color: #94a3b8; font-family: 'Segoe UI', sans-serif; "
            "font-size: 11px; font-weight: 600;"
        )
        # Keep short field names on one line while leaving space for values.
        lbl.setFixedWidth(96)
        lbl.setWordWrap(True)
        if hasattr(self, '_dmi_wheel_filter'):
            lbl.installEventFilter(self._dmi_wheel_filter)
        return lbl

    def _create_dmi_value_label(self, value="N/A", tooltip=""):
        lbl = DmiValueText("N/A", self.dmi_form_container)
        if tooltip:
            lbl.setToolTip(tooltip)
        if hasattr(self, '_dmi_wheel_filter'):
            lbl.installEventFilter(self._dmi_wheel_filter)
        self._set_dmi_label(lbl, value)
        return lbl

    def _clear_dmi_form_rows(self):
        """Detach all rows from dmi_form_layout without destroying persistent core labels."""
        if not hasattr(self, 'dmi_form_layout'):
            return
        core_widgets = {
            getattr(self, 'dmi_lbl_brand', None),
            getattr(self, 'dmi_lbl_model', None),
            getattr(self, 'dmi_lbl_platform', None),
            getattr(self, 'dmi_lbl_mac', None),
            getattr(self, 'dmi_lbl_serial', None),
        }
        while self.dmi_form_layout.rowCount() > 0:
            taken = self.dmi_form_layout.takeRow(0)
            for item_attr in ('labelItem', 'fieldItem'):
                item = getattr(taken, item_attr, None)
                w = item.widget() if item else None
                if w is not None:
                    w.hide()
                    if w not in core_widgets:
                        w.deleteLater()
        self._dmi_dynamic_widgets = []

    def _sync_dmi_scroll_height(self):
        """Cap short forms at their content height, but allow tall forms to shrink and scroll."""
        if not hasattr(self, 'dmi_scroll_area') or not hasattr(self, 'dmi_form_layout'):
            return
        self.dmi_form_layout.activate()
        content_height = self.dmi_form_layout.sizeHint().height()
        margins = self.dmi_group.layout().contentsMargins()
        frame_height = self.dmi_group.contentsMargins()
        cap = min(200, max(38, content_height + 4))
        self.dmi_group.setMaximumHeight(
            cap + margins.top() + margins.bottom() + frame_height.top() + frame_height.bottom()
        )
        self.dmi_group.updateGeometry()

    def _populate_dmi_panel(self, brand="N/A", details=None, offsets=None, regions=None, default_mode=False):
        """
        Rebuild DMI INFORMATION rows dynamically based on extracted/loaded fields.
        - default_mode=True shows the 5 standard N/A / Detecting... placeholder rows.
        - Otherwise shows only fields that have real values (plus extra fields like Board ID,
          Feature Byte, Build ID, Product Number, System Board CT, UUID, etc.) inside a
          scrollable area that shrinks for few fields and scrolls for many fields.
        """
        if not hasattr(self, 'dmi_form_layout'):
            return

        details = details if isinstance(details, dict) else {}
        offsets = offsets if isinstance(offsets, dict) else {}
        regions = regions if isinstance(regions, dict) else {}

        def _pick(keys):
            for k in keys:
                v = details.get(k)
                if self._is_valid_dmi_text(v):
                    return k, str(v).strip()
            return None, "N/A"

        def _tooltip_for(key):
            if not key:
                return ""
            parts = []
            reg = regions.get(key)
            off = offsets.get(key)
            if reg:
                parts.append(f"Region: {reg}")
            if off and str(off) != "N/A":
                parts.append(f"Offset: {off}")
            return " | ".join(parts)

        def _add_row(label, value):
            # Attach the controls to the form before making either visible.
            self.dmi_form_layout.addRow(label, value)
            label.show()
            value.show()

        self._clear_dmi_form_rows()

        if default_mode:
            self._set_dmi_label(self.dmi_lbl_brand, brand or "N/A")
            self._set_dmi_label(self.dmi_lbl_model, "N/A")
            self._set_dmi_label(self.dmi_lbl_platform, "N/A")
            self._set_dmi_label(self.dmi_lbl_mac, "N/A")
            self._set_dmi_label(self.dmi_lbl_serial, "N/A")
            for w in (self.dmi_lbl_brand, self.dmi_lbl_model, self.dmi_lbl_platform, self.dmi_lbl_mac, self.dmi_lbl_serial):
                w.setToolTip("")
            for key_text, val_w in (
                ("Brand:", self.dmi_lbl_brand),
                ("Model:", self.dmi_lbl_model),
                ("Platform:", self.dmi_lbl_platform),
                ("MAC Addr:", self.dmi_lbl_mac),
                ("Serial No:", self.dmi_lbl_serial),
            ):
                k_lbl = self._create_dmi_key_label(key_text)
                self._dmi_dynamic_widgets.append(k_lbl)
                _add_row(k_lbl, val_w)
            self._sync_dmi_scroll_height()
            QTimer.singleShot(0, self._sync_dmi_scroll_height)
            return

        mod_k, mod_val = _pick(("System Model", "Product Name", "Model"))
        plat_k, plat_val = _pick(("Platform",))
        mac_k, mac_val = _pick(("MAC Address", "MAC Addr", "LAN MAC"))
        ser_k, ser_val = _pick(("Serial Number", "System Serial Number", "Service Tag", "SNID"))

        # Always keep persistent core label texts synced even if some rows are hidden
        self._set_dmi_label(self.dmi_lbl_brand, brand or "N/A")
        self._set_dmi_label(self.dmi_lbl_model, mod_val)
        self._set_dmi_label(self.dmi_lbl_platform, plat_val)
        self._set_dmi_label(self.dmi_lbl_mac, mac_val)
        self._set_dmi_label(self.dmi_lbl_serial, ser_val)

        rows_added = 0
        if self._is_valid_dmi_text(brand):
            k_lbl = self._create_dmi_key_label("Brand:")
            self.dmi_lbl_brand.setToolTip(_tooltip_for("Brand"))
            self._dmi_dynamic_widgets.append(k_lbl)
            _add_row(k_lbl, self.dmi_lbl_brand)
            rows_added += 1

        core_specs = (
            ("Model:", self.dmi_lbl_model, mod_k, mod_val),
            ("Platform:", self.dmi_lbl_platform, plat_k, plat_val),
            ("MAC Addr:", self.dmi_lbl_mac, mac_k, mac_val),
            ("Serial No:", self.dmi_lbl_serial, ser_k, ser_val),
        )
        for key_text, widget, src_k, val in core_specs:
            if self._is_valid_dmi_text(val):
                k_lbl = self._create_dmi_key_label(key_text)
                widget.setToolTip(_tooltip_for(src_k))
                self._dmi_dynamic_widgets.append(k_lbl)
                _add_row(k_lbl, widget)
                rows_added += 1
            elif brand == 'Lenovo' and key_text in ('Model:', 'Serial No:', 'MAC Addr:'):
                # Display-only: never copy this placeholder into serial links or profiles.
                widget.hide()
                label = self._create_dmi_key_label(key_text)
                missing = self._create_dmi_value_label('Not confirmed')
                missing.setStyleSheet('color: #96a9bd; background: transparent; border: none;')
                missing.setToolTip('No reliable device record was found in this backup.')
                self._dmi_dynamic_widgets.extend([label, missing])
                _add_row(label, missing)
                rows_added += 1

        # Skip keys already represented by core rows (or duplicate alias values)
        handled_keys = {"Brand"}
        for k_used in (mod_k, plat_k, mac_k, ser_k):
            if k_used:
                handled_keys.add(k_used)
        if self._is_valid_dmi_text(mod_val):
            for alias in ("System Model", "Product Name", "Model"):
                if str(details.get(alias, "")).strip() == mod_val:
                    handled_keys.add(alias)
        if self._is_valid_dmi_text(ser_val):
            for alias in ("Serial Number", "System Serial Number", "Service Tag", "SNID"):
                if str(details.get(alias, "")).strip() == ser_val:
                    handled_keys.add(alias)

        priority_order = [
            "Product Number",
            "Board Model",
            "Board ID",
            "System Board CT",
            "Feature Byte",
            "Build ID",
            "SKU Number",
            "MTM",
            "Asset Tag",
            "Chassis Serial",
            "UUID",
            "Windows OEM Key",
        ]
        ordered_extra_keys = [k for k in priority_order if k in details and k not in handled_keys]
        for k in details.keys():
            if k not in handled_keys and k not in ordered_extra_keys:
                ordered_extra_keys.append(k)

        for k in ordered_extra_keys:
            v = details.get(k)
            if not self._is_valid_dmi_text(v):
                continue
            k_lbl = self._create_dmi_key_label(f"{k}:")
            v_lbl = self._create_dmi_value_label(str(v).strip(), tooltip=_tooltip_for(k))
            self._dmi_dynamic_widgets.extend([k_lbl, v_lbl])
            _add_row(k_lbl, v_lbl)
            rows_added += 1

        # Fallback to standard placeholder rows if nothing valid existed
        if rows_added == 0:
            self._populate_dmi_panel(brand or "N/A", default_mode=True)
            return

        self._sync_dmi_scroll_height()
        QTimer.singleShot(0, self._sync_dmi_scroll_height)

    def _set_dmi_label(self, lbl, value):
        """Update a DMI label: cyan+bold if real value, grey if N/A."""
        if hasattr(lbl, 'set_serial_value'):
            brand = self.dmi_lbl_brand.text().strip() if hasattr(self, 'dmi_lbl_brand') else ""
            lbl.set_serial_value(value, brand)
            return

        if value and value not in ("N/A", "Unknown", "", "Detecting..."):
            lbl.setText(str(value))
            lbl.setStyleSheet(
                "color: #4cd3e3;"
                "background-color: #172227;"
                "border: 1px solid #1f4a56;"
                "font-family: Consolas, monospace;"
                "font-size: 11px;"
                "font-weight: bold;"
                "border-radius: 4px;"
                "padding: 2px 6px;"
            )
        else:
            lbl.setText(value or "N/A")
            lbl.setStyleSheet(
                "color: #556270;"
                "background-color: #14171a;"
                "border: 1px solid #273038;"
                "font-family: Consolas, monospace;"
                "font-size: 11px;"
                "font-weight: bold;"
                "border-radius: 4px;"
                "padding: 2px 6px;"
            )

    @staticmethod
    def _bios_file_stamp(filename):
        if not filename:
            return None
        try:
            path = Path(filename).resolve()
            st = path.stat()
            return (path, st.st_size, st.st_mtime_ns, st.st_ino)
        except OSError:
            return None

    def _bios_available(self, brand):
        source = getattr(self, '_bios_dmi_source', None)
        return bool(source and self.cached_dmi_info is source[1]
                    and self.staged_dmi_profile is None
                    and source[1].get('Brand', '').strip().upper() == brand.upper()
                    and self._bios_file_stamp(self.current_bios_file) == source[0])

    def open_bios_downloader(self, brand):
        title = f'Download {brand} BIOS'
        if not self._bios_available(brand):
            QMessageBox.information(self, title, f'Run Extract DMI on the current {brand} dump first.')
            return
        from hp_bios_download import provider_for
        provider = provider_for(brand)
        from hp_bios_dialog import HPBiosDialog
        try:
            identity = provider.from_dmi(self.cached_dmi_info)
        except ValueError as error:
            QMessageBox.information(self, title, str(error))
            return
        original = self._bios_dmi_source
        picker = HPBiosDialog(self, identity,
                              lambda: original is self._bios_dmi_source and self._bios_available(brand),
                              brand=brand)
        try:
            picker.exec()
        finally:
            picker.cancel()
            picker.deleteLater()

    def open_support_url_with_serial(self, serial: str, url: str, portal_name: str):
        """Copy serial to clipboard, open support portal URL, and log status feedback."""
        if not serial or serial in ("N/A", "Unknown", "", "Detecting...", "?"):
            return

        clean_sn = serial.strip()
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(clean_sn)

        try:
            import webbrowser
            webbrowser.open(url)
            self.log_to_terminal(f"[ONLINE] Serial '{clean_sn}' copied to clipboard & opened {portal_name} (paste with Ctrl+V).")
            if hasattr(self, 'statusBar') and self.statusBar():
                self.statusBar().showMessage(f"Serial '{clean_sn}' copied! Paste (Ctrl+V) in {portal_name}.", 6000)
        except Exception as e:
            self.log_to_terminal(f"[ERROR] Failed to launch support portal: {e}")

    @Slot(str)
    def _on_dmi_serial_double_clicked(self, serial: str):
        """Copy serial to clipboard and open a clean, WAF-safe OEM Drivers portal."""
        if not serial or serial in ("N/A", "Unknown", "", "Detecting...", "?"):
            return

        brand = ""
        if hasattr(self, 'dmi_lbl_brand'):
            brand = self.dmi_lbl_brand.text().strip().upper()
        if not brand or brand in ("N/A", "UNKNOWN", "DETECTING...", "?"):
            if hasattr(self, 'dmi_lbl_serial') and hasattr(self.dmi_lbl_serial, 'get_current_brand'):
                brand = self.dmi_lbl_serial.get_current_brand().upper()

        # Open clean landing / drivers portal so browser establishes valid session cookies (avoids Akamai Access Denied / invalidOID=True)
        portal = DmiSerialLabel.resolve_brand_portal(brand)
        self.open_support_url_with_serial(serial, portal["safe_url"], portal["name"])

    def _refresh_save_dmi_state(self):
        """
        Dynamically enables SAVE DMI button ONLY if real DMI information is present:
        Requires Model OR Serial Number (or both).
        If only Brand is present, or values are N/A / empty, SAVE DMI remains DISABLED!
        """
        if not hasattr(self, 'btn_save_dmi'):
            return

        def _is_valid_dmi_value(val):
            if not val:
                return False
            s = str(val).strip()
            return s not in ("", "N/A", "Unknown", "None", "Detecting...", "?")

        model_text = self.dmi_lbl_model.text() if hasattr(self, 'dmi_lbl_model') else ""
        serial_text = self.dmi_lbl_serial.text() if hasattr(self, 'dmi_lbl_serial') else ""

        has_model = _is_valid_dmi_value(model_text)
        has_serial = _is_valid_dmi_value(serial_text)

        # Enabled if Model exists OR Serial exists (or both). Brand alone is NOT enough!
        can_save = (has_model or has_serial) and not self._surface_locked()
        self.btn_save_dmi.setEnabled(can_save)

    @Slot(str, str, str, str, str)
    def _on_dmi_update(self, brand, model, platform, mac, serial):
        """Slot: receives summary DMI strings from background thread and updates UI dynamically."""
        if self._surface_locked():
            return
        if hasattr(self, 'dmi_lbl_brand'):
            details = {}
            if self._is_valid_dmi_text(model):
                details["System Model"] = model
            if self._is_valid_dmi_text(platform):
                details["Platform"] = platform
            if self._is_valid_dmi_text(mac):
                details["MAC Address"] = mac
            if self._is_valid_dmi_text(serial):
                details["Serial Number"] = serial
            self._populate_dmi_panel(brand, details=details)

            # Dynamically update SAVE DMI button state (Model or Serial required)
            self._refresh_save_dmi_state()

            # TRIGGER DYNAMIC BRAND TOOLS
            self._update_brand_tools(brand)

    @Slot(object)
    def _on_dmi_details_update(self, payload):
        """Slot: receives full DMI details dict from background thread and builds dynamic boxes."""
        if self._surface_locked():
            return
        if not isinstance(payload, dict) or not hasattr(self, 'dmi_lbl_brand'):
            return
        brand = payload.get("brand", "Unknown")
        details = payload.get("details", {})
        offsets = payload.get("offsets", {})
        regions = payload.get("regions", {})
        self._populate_dmi_panel(brand, details=details, offsets=offsets, regions=regions)
        self._refresh_save_dmi_state()
        self._update_brand_tools(brand)

    def _surface_locked(self):
        return getattr(self, '_surface_active', False)

    def _surface_controls(self, active):
        """Keep unsupported operations out of the Surface path, including late UI refreshes."""
        previous = self._surface_locked()
        self._surface_active = active
        self.btn_surface_info.setVisible(active)
        self.btn_surface_info.setEnabled(active and self._bios_load_request is None)
        if active and getattr(self, 'is_auto_saving', False):
            self.auto_save_timer.stop()
            self.is_auto_saving = False
            self.btn_save.setText('SAVE')
            self.btn_save.setStyleSheet('')
        if not active and not previous:
            return
        if active:
            if not previous:
                self._surface_previous = {}
            for name in (
                'btn_smart_me_fix', 'btn_dmi_migrate', 'btn_password_remove', 'btn_save_fix',
                'btn_auto_patch', 'btn_apply_dmi', 'btn_load_dmi', 'btn_save_dmi', 'btn_save',
            ):
                button = getattr(self, name, None)
                if button is not None:
                    self._surface_previous.setdefault(name, (button.isEnabled(), button.toolTip()))
                    button.setEnabled(False)
                    button.setToolTip('Unavailable for Surface. Identification and image preview are read-only.')
            from surface_repair import available
            document = self._logo_document('Surface')
            eligible = document is not None and available(document.data, document.surface_info)
            blocked = 'Requires a matching 16 MiB Surface model and flash descriptor.'
            for button, description in (
                (self.btn_smart_me_fix, 'Review an Intel ME rebuild and export a new copy'),
                (self.btn_dmi_migrate, 'Check BIOS code volumes and restore a matching copy'),
            ):
                button.setEnabled(eligible)
                button.setToolTip(description if eligible else blocked)
            self.btn_smart_me_fix.setText('SURFACE ME CLEAN')
            self.btn_dmi_migrate.setText('SURFACE RG FIX')
            self.btn_password_remove.setText('SURFACE PASS REMOVE')
            self.btn_extract_dmi.setText('SURFACE DMI EX')
            self.btn_apply_patches.setText('SURFACE V TEST')
            self.btn_save_fix.setText('SURFACE SAVE && FIX')
            self.btn_auto_patch.setText('SURFACE AUTO PATCH')
            self.btn_extract_dmi.setEnabled(self._bios_load_request is None)
            self.btn_apply_patches.setEnabled(self._bios_load_request is None)
            self.label_main.setText('SURFACE  /  COPY ONLY')
        else:
            for name, (enabled, tooltip) in self._surface_previous.items():
                button = getattr(self, name)
                button.setEnabled(enabled)
                button.setToolTip(tooltip)
            self._surface_previous.clear()
            self.btn_apply_patches.setText('BIOS V TEST')
            self.btn_save_fix.setText(t('btn_save_fix', 'SAVE && FIX'))
            self.btn_auto_patch.setText('AUTO PATCH')
            self.label_main.setText(t('section_action_engine', '── ACTION ENGINE ──'))

    def _surface_details(self):
        document = self._logo_document('Surface')
        info = getattr(document, 'surface_info', None)
        if not info:
            return {}
        return info.details(DMIExtractor.detect_platform(document.data))

    def _show_surface_details(self):
        details = self._surface_details()
        if details and hasattr(self, 'dmi_form_layout'):
            self._populate_dmi_panel('Surface', details=details)
        return details

    def _open_surface_service(self, mode):
        from brands.microsoft import SurfaceRepairDialog
        from surface_repair import available

        document = self._logo_document('Surface')
        if document is None or not available(document.data, document.surface_info):
            return
        dialog = SurfaceRepairDialog(self, mode, document, lambda: self._logo_document('Surface'))
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    @Slot()
    def open_surface_info(self):
        details = self._show_surface_details()
        if not details:
            return
        document = self._logo_document('Surface')
        from brands.microsoft import SurfaceInfoDialog
        dialog = SurfaceInfoDialog(self, details, document.size)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    @Slot(str)
    def _update_brand_tools(self, dmi_brand):
        """Dynamically rename sidebar action buttons based on DMI brand."""
        if hasattr(self, 'brand_tools_group'):
            self.brand_tools_group.hide()

        # Do not let late DMI results or a profile override a verified Surface tab.
        if self._surface_locked():
            self._surface_controls(True)
            return
        if dmi_brand == 'Surface':
            return

        # Unknown / empty brand: reset button labels
        if not dmi_brand or dmi_brand in ("N/A", "Unknown", "", "Detecting..."):
            if hasattr(self, 'btn_smart_me_fix'):
                self.btn_smart_me_fix.setText("SMART ME FIX")
            if hasattr(self, 'btn_extract_dmi'):
                self.btn_extract_dmi.setText("EXTRACT DMI")
            if hasattr(self, 'btn_dmi_migrate'):
                self.btn_dmi_migrate.setText("BIOS RG FIX")
            if hasattr(self, 'btn_password_remove'):
                self.btn_password_remove.setText("PASSWORD REMOVE")
            return

        if hasattr(self, 'dmi_lbl_brand'):
            self._set_dmi_label(self.dmi_lbl_brand, dmi_brand)

        # Try to find a matching brand plugin or brand name
        plugin = BrandManager.get_plugin_for_brand(dmi_brand)
        if plugin:
            brand_matches = [b for b in plugin.SUPPORTED_BRANDS
                             if b.upper() in dmi_brand.upper() or dmi_brand.upper() in b.upper()]
            display_name = min(brand_matches, key=len) if brand_matches else dmi_brand
        else:
            display_name = dmi_brand
        display_name = display_name.split()[0].upper()

        # Rename main action buttons to reflect the brand & ensure they are enabled
        if hasattr(self, 'btn_smart_me_fix'):
            self.btn_smart_me_fix.setText(f"{display_name} ME CLEAN")
            self.btn_smart_me_fix.setEnabled(True)
        if hasattr(self, 'btn_extract_dmi'):
            self.btn_extract_dmi.setText(f"{display_name} DMI EX")
            self.btn_extract_dmi.setEnabled(True)
        if hasattr(self, 'btn_dmi_migrate'):
            self.btn_dmi_migrate.setText(f"{display_name} RG FIX")
            self.btn_dmi_migrate.setEnabled(True)
        if hasattr(self, 'btn_password_remove'):
            self.btn_password_remove.setText(f"{display_name} PASS REMOVE")
            self.btn_password_remove.setEnabled(True)
        if hasattr(self, 'btn_save_fix'):
            self.btn_save_fix.setEnabled(True)
        if hasattr(self, 'btn_apply_patches'):
            self.btn_apply_patches.setEnabled(True)

    def _logo_document(self, brand=None):
        # Only the active tab's completed load is authoritative. A late worker,
        # filename hint or imported DMI profile must never select the gallery.
        tab = self.hex_tabs.currentWidget() if hasattr(self, 'hex_tabs') else None
        if not tab or self._bios_load_request is not None:
            return None
        document = tab.hex_model.document
        detected = getattr(document, 'detected_brand', None)
        if not document.size or detected is None:
            return None
        gallery = detected if detected in self._logo_buttons else 'Generic'
        return document if brand is None or gallery == brand else None

    @Slot()
    def _sync_logo_buttons(self):
        document = self._logo_document()
        active = document.detected_brand if document is not None else None
        if document is not None and active not in self._logo_buttons:
            active = 'Generic'
        for brand, button in self._logo_buttons.items():
            button.setEnabled(active == brand)
            button.setVisible(active == brand)

        was_surface = self._surface_locked()
        if self._bios_load_request is not None:
            if was_surface:
                self._surface_controls(True)
            return
        if active == 'Surface':
            self._surface_controls(True)
            self._bios_dmi_source = None
            self.cached_dmi_info = None
            self.staged_dmi_profile = None
            self._show_surface_details()
        elif was_surface:
            self._surface_controls(False)
            current = self.hex_tabs.currentWidget()
            document = current.hex_model.document if current else None
            brand = getattr(document, 'detected_brand', None) or 'Unknown'
            if hasattr(self, 'dmi_form_layout'):
                self._populate_dmi_panel(brand, default_mode=True)
            self._update_brand_tools(brand)
            self.enable_module_buttons({})
            if hasattr(self, 'btn_save_dmi'):
                self.btn_save_dmi.setEnabled(False)
                self.btn_apply_dmi.setEnabled(False)

    # Older callers can request an HP refresh without bypassing the tab check.
    def _sync_hp_logo_button(self):
        self._sync_logo_buttons()

    def _hp_logo_document(self):
        return self._logo_document('HP')

    @Slot()
    def open_hp_logo_preview(self):
        self._open_logo_preview('HP')

    @Slot()
    def open_lenovo_logo_preview(self):
        self._open_logo_preview('Lenovo')

    @Slot()
    def open_dell_logo_preview(self):
        self._open_logo_preview('Dell')

    @Slot()
    def open_asus_logo_preview(self):
        self._open_logo_preview('ASUS')

    @Slot()
    def open_acer_logo_preview(self):
        self._open_logo_preview('Acer')

    @Slot()
    def open_surface_logo_preview(self):
        self._open_logo_preview('Surface')

    def _open_logo_preview(self, brand):
        document = self._logo_document(brand)
        if document is None:
            self._sync_logo_buttons()
            return
        title = f'{brand} Boot Logo'
        try:
            from firmware_logo_core import MAX_INPUT
            from hp_logo_preview import (
                AcerLogoPreview, ASUSLogoPreview, DellLogoPreview, HPLogoPreview, LenovoLogoPreview,
                SurfaceLogoPreview, GenericLogoPreview,
            )
        except ImportError as exc:
            QMessageBox.warning(self, title, f'Logo scanner unavailable: {exc}')
            return
        if document.size > MAX_INPUT:
            QMessageBox.information(self, title, f'Choose a BIOS backup up to {MAX_INPUT >> 20} MiB.')
            return
        # Freeze the exact editor bytes, not a potentially changed file on disk.
        dialog_type = {
            'HP': HPLogoPreview, 'Lenovo': LenovoLogoPreview,
            'Dell': DellLogoPreview, 'ASUS': ASUSLogoPreview, 'Acer': AcerLogoPreview,
            'Surface': SurfaceLogoPreview, 'Generic': GenericLogoPreview,
        }[brand]
        preview = dialog_type(self, data=bytes(document.data))
        try:
            preview.exec()
        finally:
            preview.deleteLater()

    def setup_sidebar(self, layout):
        # Ã¢â€â‚¬Ã¢â€â‚¬ Outer container frame (the full sidebar, fixed width) Ã¢â€â‚¬Ã¢â€â‚¬
        outer_sidebar = QFrame()
        outer_sidebar.setObjectName("Sidebar")
        outer_sidebar.setMinimumWidth(210)
        outer_sidebar.setMaximumWidth(210)
        outer_layout = QVBoxLayout(outer_sidebar)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        # Ã¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢Â
        # SECTION 1: LOGO + BRANDING Ã¢â‚¬â€ PINNED, NEVER SCROLLS
        # Ã¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢ÂÃ¢â€¢Â
        branding_widget = QWidget()
        branding_widget.setObjectName("BrandingWidget")
        branding_layout = QVBoxLayout(branding_widget)
        branding_layout.setContentsMargins(10, 20, 10, 10)
        branding_layout.setSpacing(5)

        # Logo
        logo_label = QLabel()
        logo_label.setMinimumSize(150, 150)
        logo_path = get_resource_path(os.path.join("assets", "R1AILAB.png"))
        if os.path.exists(logo_path):
            pixmap = QPixmap(logo_path)
            scaled_pixmap = pixmap.scaled(150, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            logo_label.setPixmap(scaled_pixmap)
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        branding_layout.addWidget(logo_label)

        # Name
        title = QLabel("R1 BIOS TOOL")
        title.setObjectName("Title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("color: #4cd3e3; font-family: 'Segoe UI', sans-serif; font-size: 15px; font-weight: 800; letter-spacing: 2px; padding: 5px 10px;")
        branding_layout.addWidget(title)

        # Add branding directly to outer layout
        outer_layout.addWidget(branding_widget)

        # Thin separator line below logo
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setStyleSheet("background-color: #282f37; max-height: 1px; border: none;")
        outer_layout.addWidget(separator)

        # SECTION 2: SCROLLABLE BUTTONS AREA
        scroll_content = QWidget()
        scroll_content.setObjectName("ScrollContent")
        scroll_content.setStyleSheet("QWidget#ScrollContent { background: transparent; }")
        sidebar_layout = QVBoxLayout(scroll_content)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        # ENTERPRISE ACTION ENGINE STYLING
        cyber_btn_style = """
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                color: #c8d6e0;
                border: 1px solid #333d47;
                border-left: 3px solid #2ac4db;
                border-radius: 6px;
                padding: 10px;
                font-family: 'Segoe UI', sans-serif;
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 0.8px;
                margin: 4px 10px;
                min-height: 35px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2ac4db, stop:0.5 #3598a6, stop:1 #1fa2b5);
                border: 1px solid #0ef6fd;
                border-left: 4px solid #ffffff;
                color: #0b151a;
                font-weight: 800;
            }
            QPushButton:pressed {
                background-color: #00e0ed;
                color: #000000;
            }
            QPushButton:disabled {
                background-color: #181b1e;
                color: #454f59;
                border: 1px solid #23282d;
                border-left: 3px solid #2a3036;
            }
        """

        self.btn_smart_me_fix = QPushButton("SMART ME FIX")
        self.btn_smart_me_fix.setEnabled(False)
        self.btn_smart_me_fix.clicked.connect(self.smart_me_fix_handler)
        self.btn_smart_me_fix.setStyleSheet(cyber_btn_style)

        self.btn_dmi_migrate = QPushButton("BIOS RG FIX")
        self.btn_dmi_migrate.setEnabled(False)
        self.btn_dmi_migrate.clicked.connect(self.bios_rg_fix_handler)
        self.btn_dmi_migrate.setStyleSheet(cyber_btn_style)

        self.btn_extract_dmi = QPushButton("EXTRACT DMI")
        self.btn_extract_dmi.setEnabled(False)
        self.btn_extract_dmi.clicked.connect(self.extract_dmi_handler)
        self.btn_extract_dmi.setStyleSheet(cyber_btn_style)

        self.btn_surface_info = QPushButton('SURFACE INFO')
        self.btn_surface_info.setObjectName('SurfaceInfo')
        self.btn_surface_info.setToolTip('Show the model, identification evidence and official Microsoft support')
        self.btn_surface_info.clicked.connect(self.open_surface_info)
        self.btn_surface_info.setEnabled(False)
        self.btn_surface_info.hide()
        self.btn_surface_boot_logo = QPushButton('SURFACE BOOT LOGO')
        self.btn_hp_boot_logo = QPushButton("HP BOOT LOGO")
        self.btn_lenovo_boot_logo = QPushButton("LENOVO BOOT LOGO")
        self.btn_dell_boot_logo = QPushButton("DELL BOOT LOGO")
        self.btn_asus_boot_logo = QPushButton("ASUS BOOT LOGO")
        self.btn_acer_boot_logo = QPushButton("ACER BOOT LOGO")
        self.btn_generic_boot_logo = QPushButton('BOOT LOGO')
        self._logo_buttons = {
            'HP': self.btn_hp_boot_logo,
            'Lenovo': self.btn_lenovo_boot_logo,
            'Dell': self.btn_dell_boot_logo,
            'ASUS': self.btn_asus_boot_logo,
            'Acer': self.btn_acer_boot_logo,
            'Surface': self.btn_surface_boot_logo,
            'Generic': self.btn_generic_boot_logo,
        }
        logo_style = cyber_btn_style + """
            QPushButton#HpBootLogo:enabled:!hover, QPushButton#LenovoBootLogo:enabled:!hover,
            QPushButton#DellBootLogo:enabled:!hover, QPushButton#AsusBootLogo:enabled:!hover,
            QPushButton#AcerBootLogo:enabled:!hover, QPushButton#SurfaceBootLogo:enabled:!hover,
            QPushButton#SurfaceInfo:enabled:!hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #14383e, stop:1 #192930);
                color: #79f2df;
                border: 1px solid #30716f;
                border-left: 3px solid #5ce4ce;
            }
        """
        for brand, button in self._logo_buttons.items():
            button.setObjectName(f'{brand.title()}BootLogo')
            button.setToolTip(f'Browse {brand} logos and icons, edit labels and export images without writing to the BIOS')
            button.setStyleSheet(logo_style)
            button.setEnabled(False)
            button.hide()
        self.btn_hp_boot_logo.clicked.connect(self.open_hp_logo_preview)
        self.btn_lenovo_boot_logo.clicked.connect(self.open_lenovo_logo_preview)
        self.btn_dell_boot_logo.clicked.connect(self.open_dell_logo_preview)
        self.btn_asus_boot_logo.clicked.connect(self.open_asus_logo_preview)
        self.btn_acer_boot_logo.clicked.connect(self.open_acer_logo_preview)
        self.btn_surface_boot_logo.clicked.connect(self.open_surface_logo_preview)
        self.btn_generic_boot_logo.clicked.connect(lambda: self._open_logo_preview('Generic'))
        self.btn_surface_info.setStyleSheet(logo_style)

        self.btn_password_remove = QPushButton("PASSWORD REMOVE")
        self.btn_password_remove.setEnabled(True)
        self.btn_password_remove.clicked.connect(self.open_password_remove_dialog)
        self.btn_password_remove.setStyleSheet(cyber_btn_style)

        # BIOS Virtual Test (Replaces Apply Patches)
        self.btn_apply_patches = QPushButton("BIOS V TEST")
        self.btn_apply_patches.setEnabled(True)
        self.btn_apply_patches.clicked.connect(self.open_bios_v_test)
        self.btn_apply_patches.setStyleSheet(cyber_btn_style)

        # Final output
        self.btn_save_fix = QPushButton("SAVE && FIX")
        self.btn_save_fix.setEnabled(False)
        self.btn_save_fix.clicked.connect(self.save_and_fix_handler)
        self.btn_save_fix.setStyleSheet(cyber_btn_style)

        self.btn_auto_patch = QPushButton("AUTO PATCH")
        self.btn_auto_patch.setEnabled(True)
        self.btn_auto_patch.clicked.connect(self.open_auto_patch_dialog)
        self.btn_auto_patch.setStyleSheet(cyber_btn_style)

        self.btn_universal_extract = QPushButton("UNIVERSAL EXTRACT")
        self.btn_universal_extract.setEnabled(True)
        self.btn_universal_extract.clicked.connect(self.universal_extract_handler)
        self.btn_universal_extract.setStyleSheet(cyber_btn_style)

        self.btn_fitc_picker = QPushButton("FITC PICKER")
        self.btn_fitc_picker.setObjectName("FitcPickerButton")
        self.btn_fitc_picker.setToolTip("Find and manually launch an installed Intel FIT, FITC or MFIT version")
        self.btn_fitc_picker.setStyleSheet(cyber_btn_style)
        self.btn_fitc_picker.clicked.connect(self.open_fitc_picker)

        self.btn_merge = QPushButton("MERGE")
        self.btn_merge.setEnabled(True)
        self.btn_merge.clicked.connect(self.merge_handler)
        self.btn_merge.setStyleSheet(cyber_btn_style)
        self.btn_merge.setObjectName("MergeButton")

        self.btn_ec_finder = QPushButton("EC FINDER")
        self.btn_ec_finder.setEnabled(True)
        self.btn_ec_finder.clicked.connect(self.ec_finder_handler)
        self.btn_ec_finder.setStyleSheet(cyber_btn_style)

        self.btn_settings = QPushButton("SETTINGS")
        self.btn_settings.setEnabled(True)
        self.btn_settings.clicked.connect(self.show_settings_dialog)
        self.btn_settings.setStyleSheet(cyber_btn_style)

        # Labels for sections
        self.label_main = QLabel("── ACTION ENGINE ──")
        self.label_main.setStyleSheet("color: #64748b; font-family: 'Segoe UI', sans-serif; font-size: 10px; font-weight: bold; letter-spacing: 1.5px; margin-top: 15px;")
        self.label_main.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.label_tools = QLabel("── UTILITIES ──")
        self.label_tools.setStyleSheet("color: #64748b; font-family: 'Segoe UI', sans-serif; font-size: 10px; font-weight: bold; letter-spacing: 1.5px; margin-top: 15px;")
        self.label_tools.setAlignment(Qt.AlignmentFlag.AlignCenter)

        sidebar_layout.addWidget(self.label_main)
        sidebar_layout.addWidget(self.btn_surface_info)
        sidebar_layout.addWidget(self.btn_smart_me_fix)
        sidebar_layout.addWidget(self.btn_dmi_migrate)
        sidebar_layout.addWidget(self.btn_extract_dmi)
        for button in self._logo_buttons.values():
            sidebar_layout.addWidget(button)
        sidebar_layout.addWidget(self.btn_password_remove)
        sidebar_layout.addWidget(self.btn_apply_patches)

        sidebar_layout.addWidget(self.btn_save_fix)
        
        sidebar_layout.addStretch()
        sidebar_layout.addWidget(self.label_tools)
        sidebar_layout.addWidget(self.btn_auto_patch)
        sidebar_layout.addWidget(self.btn_universal_extract)
        sidebar_layout.addWidget(self.btn_fitc_picker)
        sidebar_layout.addWidget(self.btn_merge)
        sidebar_layout.addWidget(self.btn_ec_finder)
        sidebar_layout.addWidget(self.btn_settings)
        

        
        # Wrap sidebar in QScrollArea
        scroll_area = QScrollArea()
        scroll_area.setWidget(scroll_content)
        scroll_area.setWidgetResizable(True)
        # Hide the horizontal scrollbar; vertical scrollbar appears only when needed
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # Remove borders and match background so it looks integrated
        scroll_area.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { border: none; background: transparent; } QScrollBar:vertical { width: 8px; }")
        
        
        
        
        
        outer_layout.addWidget(scroll_area)
        layout.addWidget(outer_sidebar)

    def apply_theme(self, is_light: bool):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QSettings
        app = QApplication.instance()
        
        if is_light:
            app.setStyleSheet(STYLESHEET_LIGHT)
            self.is_light_mode = True
        else:
            app.setStyleSheet(STYLESHEET_DARK)
            self.is_light_mode = False
            
        settings = QSettings("R1AILAB", "BIOS_TOOL")
        settings.setValue("light_mode", self.is_light_mode)
        

        
        # Force refresh hex tabs if they exist
        if hasattr(self, 'hex_tabs'):
            for i in range(self.hex_tabs.count()):
                tab = self.hex_tabs.widget(i)
                tab.hex_model.is_light_mode = self.is_light_mode
                tab.hex_model.layoutChanged.emit()

    def show_settings_dialog(self):
        dialog = SettingsDialog(self)
        old_hex_preference = dialog.cb_detach_hex.isChecked()
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_hex_preference = dialog.cb_detach_hex.isChecked()
            if new_hex_preference != old_hex_preference:
                self.toggle_hex_viewer_mode(new_hex_preference)

    def switch_display_tab(self, mode: str):
        """Switch between TERMINAL, HEX VIEWER, and BODY VIEWER inside the shared display container."""
        active_style = (
            "QPushButton {"
            "    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2ac4db, stop:1 #1fa2b5);"
            "    color: #0c161c;"
            "    font-family: 'Segoe UI', sans-serif;"
            "    font-size: 11px;"
            "    font-weight: 700;"
            "    border: 1px solid #0ef6fd;"
            "    border-radius: 6px;"
            "    padding: 6px 18px;"
            "    margin: 0px;"
            "    text-align: center;"
            "}"
        )
        inactive_style = (
            "QPushButton {"
            "    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);"
            "    color: #94a3b8;"
            "    font-family: 'Segoe UI', sans-serif;"
            "    font-size: 11px;"
            "    font-weight: 600;"
            "    border: 1px solid #2d363f;"
            "    border-radius: 6px;"
            "    padding: 6px 18px;"
            "    margin: 0px;"
            "    text-align: center;"
            "}"
            "QPushButton:hover {"
            "    background: #2a3138;"
            "    color: #4cd3e3;"
            "    border: 1px solid #3d4a57;"
            "}"
        )
        mode_upper = mode.upper()
        is_hex = (mode_upper == "HEX")
        is_body = (mode_upper == "BODY")
        is_terminal = not (is_hex or is_body)

        if hasattr(self, 'display_stack'):
            if is_body:
                self.display_stack.setCurrentIndex(2)
            elif is_hex:
                self.display_stack.setCurrentIndex(1)
            else:
                self.display_stack.setCurrentIndex(0)

        if hasattr(self, 'btn_tab_hex'):
            self.btn_tab_hex.setStyleSheet(active_style if is_hex else inactive_style)
        if hasattr(self, 'btn_tab_terminal'):
            self.btn_tab_terminal.setStyleSheet(active_style if is_terminal else inactive_style)
        if hasattr(self, 'btn_tab_body'):
            self.btn_tab_body.setStyleSheet(active_style if is_body else inactive_style)


    def toggle_hex_viewer_mode(self, detached: bool):
        self.switch_display_tab("HEX" if detached else "TERMINAL")

    def _on_body_request_hex_view(self, offset: int, length: int = 1):
        self.switch_display_tab("HEX")
        try:
            curr_tab = self.hex_tabs.currentWidget()
            if curr_tab and hasattr(curr_tab, 'goto_offset'):
                curr_tab.goto_offset(offset, length)
            elif curr_tab and hasattr(curr_tab, 'hex_widget') and hasattr(curr_tab.hex_widget, 'goto_offset'):
                curr_tab.hex_widget.goto_offset(offset, length)
        except Exception:
            pass

    def _on_hex_tab_switched(self, idx: int):
        """Re-evaluates hex header search for newly active tab."""
        if self._bios_load_request is None and hasattr(self, 'hex_tabs'):
            tab = self.hex_tabs.currentWidget()
            if self._surface_locked() or (tab and getattr(tab.hex_model.document, 'surface_info', None)):
                self.current_bios_file = getattr(tab, 'file_path', None)
                self._bios_dmi_source = None
        self._sync_logo_buttons()
        if hasattr(self, 'hex_search_input') and self.hex_search_input.text().strip():
            self._run_hex_header_search(select_first=False)
        else:
            self._hex_search_results = []
            self._hex_search_current_idx = -1
            self._hex_search_match_len = 0
            if hasattr(self, 'lbl_hex_search_count'):
                self.lbl_hex_search_count.setText("")

    def _on_hex_search_query_changed(self):
        """Called when query text or search mode changes."""
        self._hex_search_results = []
        self._hex_search_current_idx = -1
        self._hex_search_match_len = 0
        if not hasattr(self, 'hex_search_input'):
            return
        query = self.hex_search_input.text().strip()
        if not query:
            if hasattr(self, 'lbl_hex_search_count'):
                self.lbl_hex_search_count.setText("")
            return
        self._run_hex_header_search(select_first=False)

    def _on_hex_search_next(self):
        """Navigate to next match or start search if not run yet."""
        if not hasattr(self, '_hex_search_results') or not self._hex_search_results:
            self._run_hex_header_search(select_first=True)
            return
        self._hex_search_current_idx = (self._hex_search_current_idx + 1) % len(self._hex_search_results)
        self._jump_to_current_hex_search_match()

    def _on_hex_search_prev(self):
        """Navigate to previous match or start search if not run yet."""
        if not hasattr(self, '_hex_search_results') or not self._hex_search_results:
            self._run_hex_header_search(select_first=True)
            return
        self._hex_search_current_idx = (self._hex_search_current_idx - 1) % len(self._hex_search_results)
        self._jump_to_current_hex_search_match()

    def _run_hex_header_search(self, select_first: bool = True):
        """Runs search on the active HexEditorTab document data."""
        if not hasattr(self, 'hex_tabs') or self.hex_tabs.count() == 0:
            return
        curr_tab = self.hex_tabs.currentWidget()
        if not curr_tab or not hasattr(curr_tab, 'hex_model'):
            if hasattr(self, 'lbl_hex_search_count'):
                self.lbl_hex_search_count.setText("No Tab")
            return

        query = self.hex_search_input.text().strip() if hasattr(self, 'hex_search_input') else ""
        mode = self.hex_search_type.currentText() if hasattr(self, 'hex_search_type') else "Auto"

        self._hex_search_results = []
        self._hex_search_current_idx = -1
        self._hex_search_match_len = 0

        if not query:
            if hasattr(self, 'lbl_hex_search_count'):
                self.lbl_hex_search_count.setText("")
            return

        try:
            raw_model_data = curr_tab.hex_model.get_data()
            if hasattr(raw_model_data, 'data'):
                raw_model_data = raw_model_data.data
            data = bytes(raw_model_data or b"")
        except Exception:
            if hasattr(self, 'lbl_hex_search_count'):
                self.lbl_hex_search_count.setText("Data Err")
            return

        if not data:
            if hasattr(self, 'lbl_hex_search_count'):
                self.lbl_hex_search_count.setText("0 found")
            return

        # Fast search helper
        limit = 10000
        search_mode_matched = ""
        clean_hex = query.replace(" ", "").replace(",", "").replace("0x", "").replace("0X", "").strip()

        def _scan_all(pattern: bytes) -> list:
            if not pattern:
                return []
            res = []
            off = 0
            while len(res) < limit:
                p = data.find(pattern, off)
                if p == -1:
                    break
                res.append(p)
                off = p + 1
            return res

        if mode == "Hex":
            try:
                if len(clean_hex) % 2 != 0:
                    clean_hex = "0" + clean_hex
                search_bytes = bytes.fromhex(clean_hex)
                self._hex_search_match_len = len(search_bytes)
                self._hex_search_results = _scan_all(search_bytes)
                search_mode_matched = "Hex"
            except ValueError:
                if hasattr(self, 'lbl_hex_search_count'):
                    self.lbl_hex_search_count.setText("Invalid Hex")
                return
        elif mode == "Text":
            search_bytes = query.encode("utf-8", errors="ignore")
            self._hex_search_match_len = len(search_bytes)
            self._hex_search_results = _scan_all(search_bytes)
            search_mode_matched = "Text"
        else:
            # Auto mode: Try Hex first, then Text
            import string
            hex_found = False
            if clean_hex and all(c in string.hexdigits for c in clean_hex):
                try:
                    ch = clean_hex if len(clean_hex) % 2 == 0 else "0" + clean_hex
                    hb = bytes.fromhex(ch)
                    hr = _scan_all(hb)
                    if hr:
                        self._hex_search_results = hr
                        self._hex_search_match_len = len(hb)
                        hex_found = True
                        search_mode_matched = "Hex"
                except Exception:
                    pass

            if not hex_found:
                tb = query.encode("utf-8", errors="ignore")
                if tb:
                    tr = _scan_all(tb)
                    if tr:
                        self._hex_search_results = tr
                        self._hex_search_match_len = len(tb)
                        search_mode_matched = "Text"
                    else:
                        self._hex_search_results = []
                        self._hex_search_match_len = len(tb)

        total = len(self._hex_search_results)
        if total == 0:
            if hasattr(self, 'lbl_hex_search_count'):
                self.lbl_hex_search_count.setStyleSheet("""
                    QLabel {
                        color: #f85149;
                        background-color: #0d1117;
                        border: 1px solid #30363d;
                        border-radius: 4px;
                        padding: 2px 8px;
                        font-size: 11px;
                        font-weight: 700;
                        font-family: Consolas, 'Segoe UI', monospace;
                        min-width: 65px;
                    }
                """)
                self.lbl_hex_search_count.setText("0 found")
                self.lbl_hex_search_count.setToolTip("0 matching results found")
        else:
            if hasattr(self, 'lbl_hex_search_count'):
                self.lbl_hex_search_count.setStyleSheet("""
                    QLabel {
                        color: #0ef6fd;
                        background-color: #0d1117;
                        border: 1px solid #30363d;
                        border-radius: 4px;
                        padding: 2px 8px;
                        font-size: 11px;
                        font-weight: 700;
                        font-family: Consolas, 'Segoe UI', monospace;
                        min-width: 65px;
                    }
                """)
            if select_first:
                self._hex_search_current_idx = 0
                self._jump_to_current_hex_search_match()
            else:
                if hasattr(self, 'lbl_hex_search_count'):
                    suffix = "+" if total >= limit else ""
                    self.lbl_hex_search_count.setText(f"{total}{suffix} found")
                    self.lbl_hex_search_count.setToolTip(f"{total} total results found ({search_mode_matched})")

    def _jump_to_current_hex_search_match(self):
        """Scrolls and highlights the current match in the active HexEditorTab."""
        if not hasattr(self, '_hex_search_results') or not self._hex_search_results:
            return
        if self._hex_search_current_idx < 0 or self._hex_search_current_idx >= len(self._hex_search_results):
            self._hex_search_current_idx = 0

        total = len(self._hex_search_results)
        curr_idx = self._hex_search_current_idx + 1
        if hasattr(self, 'lbl_hex_search_count'):
            self.lbl_hex_search_count.setText(f"{curr_idx} of {total}")
            self.lbl_hex_search_count.setToolTip(f"Result {curr_idx} of {total} total matches")

        # Ensure Hex Viewer display is active
        self.switch_display_tab("HEX")

        target_offset = self._hex_search_results[self._hex_search_current_idx]
        curr_tab = self.hex_tabs.currentWidget() if hasattr(self, 'hex_tabs') else None
        if curr_tab and hasattr(curr_tab, 'goto_offset'):
            curr_tab.goto_offset(target_offset, max(1, getattr(self, '_hex_search_match_len', 1)))

    def show_language_dialog(self):
        dialog = LanguageDialog(self)
        if dialog.exec():
            selected_code = dialog.get_selected_language()
            if selected_code and selected_code != lm.current_lang:
                lm.save_preference(selected_code)
                self.retranslate_ui()

    def show_report_settings_dialog(self):
        dialog = ReportSettingsDialog(self.report_manager, self)
        if dialog.exec():
            if getattr(self, 'current_bios_file', None) and os.path.exists(self.current_bios_file):
                self.log_to_terminal("[INFO] Report settings updated. Refreshing analysis...")
                self.load_bios_file(self.current_bios_file)

    def show_help_dialog(self):
        from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout,
                                        QLabel, QPushButton, QFrame)
        from PySide6.QtCore import Qt, QUrl, QByteArray
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtSvgWidgets import QSvgWidget

        # --- Links ---
        YOUTUBE_URL  = "https://www.youtube.com/@r1itlab"
        FACEBOOK_URL = "https://www.facebook.com/r1itlab"
        WHATSAPP_URL = "https://wa.me/880XXXXXXXXXX"

        # --- Embedded SVG icons ---
        SVG_YOUTUBE = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
          <path fill="#FF0000" d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.5 12 3.5 12 3.5s-7.5 0-9.4.6A3 3 0 0 0 .5 6.2C0 8.1 0 12 0 12s0 3.9.5 5.8a3 3 0 0 0 2.1 2.1C4.5 20.5 12 20.5 12 20.5s7.5 0 9.4-.6a3 3 0 0 0 2.1-2.1C24 15.9 24 12 24 12s0-3.9-.5-5.8z"/>
          <polygon fill="#FFFFFF" points="9.5,15.5 15.8,12 9.5,8.5"/>
        </svg>"""

        SVG_FACEBOOK = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
          <circle cx="12" cy="12" r="12" fill="#1877F2"/>
          <path fill="#FFFFFF" d="M16.7 15.5l.5-3.1h-3v-2c0-.9.4-1.7 1.7-1.7h1.3V6s-1.2-.2-2.3-.2c-2.4 0-3.9 1.4-3.9 4v2.4H8v3.1h3V24c.7.1 1.3.1 2 .1s1.3 0 2-.1v-8.5h2.7z"/>
        </svg>"""

        SVG_WHATSAPP = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
          <circle cx="12" cy="12" r="12" fill="#25D366"/>
          <path fill="#FFFFFF" d="M17.5 14.3c-.3-.1-1.8-.9-2.1-1-.3-.1-.5-.1-.7.2s-.8 1-1 1.2c-.2.2-.4.2-.7.1-1.8-.9-3-1.7-4.2-3.8-.3-.6.3-.6.9-1.7.1-.2 0-.4-.1-.5L8.5 7c-.3-.6-.6-.5-.8-.5H7c-.2 0-.5.1-.8.4C5.9 7.2 5 8 5 9.7c0 1.7 1.2 3.4 1.4 3.6.2.2 2.3 3.6 5.7 5 2.1.9 3 1 4 .8.7-.1 2.1-.9 2.4-1.7.3-.8.3-1.5.2-1.7-.1-.1-.3-.2-.7-.4z"/>
        </svg>"""

        dialog = QDialog(self)
        dialog.setWindowTitle("Help & Support")
        dialog.setFixedSize(460, 390)
        dialog.setStyleSheet("""
            QDialog {
                background-color: #171a1d;
            }
            QLabel  { color: #e0e0e0; font-family: 'Segoe UI', sans-serif; }
            QPushButton {
                background: transparent; border: none;
                color: #e0e0e0; font-family: 'Segoe UI', sans-serif;
            }
        """)

        card = QFrame(dialog)
        card.setGeometry(12, 12, 436, 366)
        card.setStyleSheet("""
            QFrame {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #252a2e, stop:1 #1c2024);
                border: 1px solid #2d363f;
                border-radius: 12px;
            }
        """)

        main_layout = QVBoxLayout(card)
        main_layout.setContentsMargins(24, 20, 24, 18)
        main_layout.setSpacing(12)

        # Header
        h = QLabel("R1 BIOS TOOL")
        h.setStyleSheet("font-size: 20px; font-weight: 800; color: #4cd3e3; letter-spacing: 2px; border: none; background: transparent;")
        h.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(h)

        sub = QLabel("Official Help & Engineering Support")
        sub.setStyleSheet("font-size: 11px; color: #94a3b8; border: none; background: transparent;")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(sub)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet("background: #2d363f; max-height: 1px; border: none;")
        main_layout.addWidget(divider)

        # --- Row builder with QSvgWidget icon ---
        def make_row(svg_data, accent_color, platform_name, display_text, url):
            row = QFrame()
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.setStyleSheet(f"""
                QFrame {{
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #20252a, stop:1 #1a1e22);
                    border-radius: 8px;
                    border: 1px solid #2d363f;
                    border-left: 3px solid {accent_color};
                }}
                QFrame:hover {{
                    background: #252d34;
                    border-color: #3b4754;
                    border-left: 3px solid {accent_color};
                }}
            """)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 8, 12, 8)
            rl.setSpacing(14)

            # Real SVG logo
            logo = QSvgWidget()
            logo.load(QByteArray(svg_data))
            logo.setFixedSize(32, 32)
            logo.setStyleSheet("border: none; background: transparent;")
            rl.addWidget(logo)

            # Text column
            tc = QVBoxLayout()
            tc.setSpacing(2)
            pname = QLabel(platform_name)
            pname.setStyleSheet("font-weight: bold; font-size: 12px; color: #ffffff; border: none; background: transparent;")
            plink = QLabel(display_text)
            plink.setStyleSheet(f"font-size: 11px; color: {accent_color}; border: none; background: transparent;")
            tc.addWidget(pname)
            tc.addWidget(plink)
            rl.addLayout(tc, 1)

            arr = QPushButton("›")
            arr.setStyleSheet(f"color: {accent_color}; font-size: 20px; font-weight: bold; border: none; background: transparent;")
            arr.setFixedWidth(24)
            arr.clicked.connect(lambda checked=False, u=url: QDesktopServices.openUrl(QUrl(u)))
            rl.addWidget(arr)

            row.mousePressEvent = lambda e, u=url: QDesktopServices.openUrl(QUrl(u))
            return row

        main_layout.addWidget(make_row(SVG_YOUTUBE,  "#ff4444", "YouTube",  "R1AILAB — BIOS Repair Tutorials", YOUTUBE_URL))
        main_layout.addWidget(make_row(SVG_FACEBOOK, "#2ac4db", "Facebook", "R1AILAB — Official Community",        FACEBOOK_URL))
        main_layout.addWidget(make_row(SVG_WHATSAPP, "#00ff88", "WhatsApp", "Engineering Direct Support",          WHATSAPP_URL))

        main_layout.addStretch()

        close_btn = QPushButton("Close")
        close_btn.setFixedHeight(34)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3c444a, stop:1 #2d3338);
                color: #c8d6e0;
                border: 1px solid #4a545c;
                border-radius: 6px;
                font-weight: bold;
                font-size: 12px;
            }
            QPushButton:hover {
                background: #47525a;
                color: #ffffff;
                border-color: #5c6873;
            }
        """)
        close_btn.clicked.connect(dialog.accept)
        main_layout.addWidget(close_btn)

        dialog.exec()

    def show_update_dialog(self):
        try:
            from update_manager import UpdateDialog
            dlg = UpdateDialog(self)
            dlg.exec()
        except Exception as e:
            QMessageBox.critical(self, "Update Error", f"Failed to open update manager:\n{e}")

    def check_startup_update(self):
        """Silently checks GitHub on application startup and prompts if a new version is available."""
        try:
            from update_manager import UpdateCheckWorker, is_newer_version, get_local_version, DEFAULT_UPDATE_URL
            
            def on_check_finished(success, data, error_msg):
                if not success:
                    return
                remote_ver = str(data.get("version", "0.0.0")).strip()
                local_ver = get_local_version()
                
                if is_newer_version(remote_ver, local_ver):
                    self.log_to_terminal(f"[SYSTEM] NEW UPDATE AVAILABLE: {remote_ver} (Current: {local_ver})")
                    self.show_update_dialog()
                else:
                    self.log_to_terminal(f"[SYSTEM] Software is up to date ({local_ver}).")

            self._startup_update_worker = UpdateCheckWorker(DEFAULT_UPDATE_URL)
            self._startup_update_worker.check_finished.connect(on_check_finished)
            self._startup_update_worker.start()
        except Exception as e:
            print(f"[!] Startup update check error: {e}")

    def retranslate_ui(self):
        # Update Layout Direction (RTL for Arabic)
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if lm.current_lang == 'ar':
            app.setLayoutDirection(Qt.RightToLeft)
        else:
            app.setLayoutDirection(Qt.LeftToRight)

        # Main window title
        self.setWindowTitle(t("app_title"))
        
        # Sidebar buttons
        self.btn_smart_me_fix.setText(t("btn_smart_me_fix"))
        self.btn_dmi_migrate.setText(t("btn_bios_rg_fix"))
        self.btn_extract_dmi.setText(t("btn_extract_dmi"))
        self.btn_apply_patches.setText("BIOS V TEST")
        self.btn_save_fix.setText(t("btn_save_fix"))
        self.btn_settings.setText(t("btn_settings"))
        if hasattr(self, 'btn_language'):
            self.btn_language.setText(t("btn_language") + f" [{lm.current_lang.upper()}]")
            
        # Section labels
        if hasattr(self, 'label_main'):
            self.label_main.setText(t("section_action_engine"))
        if hasattr(self, 'label_tools'):
            self.label_tools.setText(t("section_utilities"))
            
        if self._surface_locked():
            self._update_brand_tools('Surface')

        # Content toolbar buttons (Text only, Driver style)
        self.btn_open.setText("OPEN")
        self.btn_open.setToolTip(t("btn_open", "OPEN BIOS"))
        if not self.is_auto_saving:
            self.btn_save.setText("SAVE")
            self.btn_save.setToolTip(t("btn_save", "SAVE CHANGES"))
        if hasattr(self, 'btn_language'):
            self.btn_language.setText(f"LANG [{lm.current_lang.upper()}]")
            self.btn_language.setToolTip(f"{t('btn_language', 'LANGUAGE')} [{lm.current_lang.upper()}]")
        if hasattr(self, 'btn_report'):
            self.btn_report.setText("REPORT")
            self.btn_report.setToolTip(t("btn_report", "REPORT SETTINGS"))
        if hasattr(self, 'btn_help'):
            self.btn_help.setText("HELP")
            self.btn_help.setToolTip(t("btn_help", "HELP & SUPPORT"))
        if hasattr(self, 'btn_update'):
            self.btn_update.setText("UPDATE")
            self.btn_update.setToolTip(t("btn_update", "CHECK FOR UPDATES"))
            
        if hasattr(self, 'lbl_version_badge'):
            cur_v = "R1.1.0.0"
            try:
                from update_manager import get_local_version
                cur_v = get_local_version()
            except Exception:
                pass
            self.lbl_version_badge.setText(f"VERSION {cur_v}")
            
        # Terminal label
        if hasattr(self, 'terminal_label_widget'):
            self.terminal_label_widget.setText(t("terminal_label"))
            
        # Hex label
        if hasattr(self, 'hex_label_widget'):
            self.hex_label_widget.setText(t("hex_label"))
            
        # Logs button
        self.btn_show_logs.setText(t("show_logs"))
        

    @Slot(QUrl)
    def handle_terminal_link(self, url):
        if url.scheme() == "hexjump":
            try:
                self.switch_display_tab("HEX")
                # URL format: hexjump:///0x18F7904
                # url.path() returns '/0x18F7904'  (the leading slash must be stripped)
                path = url.path().strip("/").strip()
                if not path:
                    # Fallback: extract from full URL string
                    path = url.toString().replace("hexjump:///", "").replace("hexjump://", "").strip().lstrip("/")

                # Parse hex value — int() handles '0x' prefix automatically
                offset = int(path, 16)

                if not hasattr(self, 'hex_tabs') or self.hex_tabs.count() == 0:
                    self.log_to_terminal(
                        "[INFO] <font color='#ffaa00'>⚠ Hex Viewer is not open. "
                        "Load a BIOS file and enable the Hex Viewer first, "
                        "then click the offset again.</font>"
                    )
                    return

                tab = self.hex_tabs.currentWidget()
                if tab is None or not hasattr(tab, 'hex_model'):
                    return

                row = offset // 16
                col = offset % 16

                # Bounds check
                if row >= tab.hex_model.rowCount():
                    self.log_to_terminal(
                        f"[WARNING] <font color='#ffaa00'>Offset 0x{offset:X} is out of range for the current file.</font>"
                    )
                    return

                idx = tab.hex_model.index(row, col)

                # Select and scroll to the offset
                tab.hex_view.selectionModel().clearSelection()
                from PySide6.QtCore import QItemSelectionModel
                tab.hex_view.selectionModel().select(
                    idx,
                    QItemSelectionModel.SelectionFlag.Select
                )
                tab.hex_view.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtCenter)

                # Log success — use terminal.append() directly to avoid re-processing by log_to_terminal
                msg = (
                    f"[INFO] ➜ Jumped to offset "
                    f"<font color='#00ff41'><b>0x{offset:08X}</b></font> "
                    f"<font color='#888888'>(row {row}, col {col})</font>"
                )
                if hasattr(self, 'mea_history'):
                    pass  # Only MEA raw output goes into mea_history
                self.terminal.append(msg)

            except (ValueError, Exception):
                pass

    def log(self, message):
        """Convenience alias for log_to_terminal."""
        self.log_to_terminal(message)

    @Slot(str)
    def log_to_terminal(self, message, *args, **kwargs):
        """Callback for the parser to log messages."""
        if str(message).strip() == "" and args:
            message = str(args[0])
        if threading.current_thread() is not threading.main_thread():
            QMetaObject.invokeMethod(self, "log_to_terminal", Qt.ConnectionType.QueuedConnection, Q_ARG(str, str(message)))
            return
            
        # Suppress Outdated ME Analyzer and GitHub download links
        msg_clean = message.lower()
        if any(ign in msg_clean for ign in [
            "outdated me analyzer",
            "outdated database",
            "download the latest from",
            "github.com/platomav",
        ]):
            self._last_suppressed_notice = True
            return

        # Suppress separator line immediately following suppressed notice
        if getattr(self, '_last_suppressed_notice', False):
            clean_str = message.replace("[INFO]", "").replace("[WARNING]", "").strip()
            if not clean_str or all(c in "═━-=" for c in clean_str):
                self._last_suppressed_notice = False
                return
            self._last_suppressed_notice = False

        # NOTE: Only MEA raw output is appended to mea_history (in _handle_mea_output_internal)
        # Regular terminal messages must NOT be added here to avoid parser confusion.

        # Interactive Jump: Make hex offsets clickable
        import re
        def replace_offset(match):
            val = match.group(1)
            # Use path-based URL (triple slash) so Qt does NOT try to parse 0x... as hostname
            # hexjump:///0x18F7904  →  scheme=hexjump, path=/0x18F7904
            return f'<a href="hexjump:///{val}" style="color:#00ff41; text-decoration:none; font-weight:bold;">{val}</a>'
            
        display_message = message
        
        # Add visual checkmarks and colors to SUCCESS and ERROR globally
        if "[SUCCESS]" in display_message:
            # Strip existing weird checkmarks
            display_message = display_message.replace("✓", "").replace("✔", "").strip()
            if not display_message.endswith("✅"):
                display_message += " ✅"
            display_message = display_message.replace("[SUCCESS]", "<font color='#00ff41'><b>[SUCCESS]</b></font>")
            
        elif "[ERROR]" in display_message:
            display_message = display_message.replace("❌", "").replace("✖", "").strip()
            if not display_message.endswith("❌"):
                display_message += " ❌"
            display_message = display_message.replace("[ERROR]", "<font color='#ff3131'><b>[ERROR]</b></font>")
        if "hexjump://" not in display_message:
            display_message = re.sub(r'\b(0x[0-9a-fA-F]+)\b', replace_offset, display_message)

        self.terminal.append(display_message)
        self.overlay_log_signal.emit(message)
        
        # PERSISTENT LOGGING: Save the raw text to app.log (Strip HTML)
        try:
            import re
            # Strip HTML tags like <font color=...> for the log file
            clean_text = re.sub(r'<[^>]+>', '', message)
            # Replace &nbsp; with space
            clean_text = clean_text.replace('&nbsp;', ' ')
            
            with open(self.log_file, "a", encoding="utf-8") as f:
                timestamp = datetime.now().strftime("[%H:%M:%S]")
                f.write(f"{timestamp} {clean_text}\n")
        except Exception:
            pass 
            
        self.terminal.verticalScrollBar().setValue(self.terminal.verticalScrollBar().maximum())
        
    @Slot(int)
    def initiate_loader_stop(self, delay_ms=800):
        """Schedules the loading overlay to stop with a snappier feel.
        Using @Slot(int) to support QueuedConnection for perfect log synchronization.
        """
        self.is_task_running = False
        self.progress_signal.emit(100)
        QTimer.singleShot(delay_ms, self.loading_overlay.stop)

    def cleanup_temp_files(self):
        """Removes temporary session files, decompiled folders, and artifacts on startup and restart."""
        dirs_to_clear = [self.workspace_dir, "backup_me", "extracted_firmware", "temp", "_decomp_workspace"]
        
        for d in dirs_to_clear:
            path = os.path.join(str(get_app_root()), d) if not os.path.isabs(d) else d
            if os.path.exists(path):
                try:
                    shutil.rmtree(path)
                except Exception:
                    pass
        
        # Ensure workspace exists for new tasks
        os.makedirs(self.workspace_dir, exist_ok=True)

        # Clean all decompiled artifacts, folders, and logs from Intel FIT and external tools
        try:
            from all_rg_clean_engine import cleanup_all_decompiled_temp_files
            cleanup_all_decompiled_temp_files(log_cb=getattr(self, "log_to_terminal", None))
        except Exception:
            pass

    # Status Bar helpers
    def _sb_label(self, text, style):
        lbl = QLabel(text)
        lbl.setStyleSheet(style)
        return lbl

    def _sb_sep(self):
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("color: #1f2233;")
        sep.setFixedHeight(14)
        return sep

    def _update_hex_status_bar(self):
        """Periodic status bar update – RAM usage."""
        if not hasattr(self, 'sb_ram'): return
        try:
            import psutil, os as _os
            rss = psutil.Process(_os.getpid()).memory_info().rss
            self.sb_ram.setText(f"{rss / 1024 / 1024:.1f} MB")
        except Exception:
            self.sb_ram.setText("-")

    @Slot(object, int)
    def _sb_on_cursor(self, doc, offset):
        if not hasattr(self, 'sb_offset'): return
        if doc and offset >= 0:
            self.sb_offset.setText(f"0x{offset:08X}  ({offset})")
            self.sb_filesize.setText(f"0x{doc.size:X}  ({doc.size:,} B)")
        else:
            self.sb_offset.setText("-")

    @Slot(object, int, int)
    def _sb_on_selection(self, doc, start, length):
        if not hasattr(self, 'sb_selection'): return
        if doc and length > 1:
            self.sb_selection.setText(f"0x{length:X}  ({length:,} B)")
        else:
            self.sb_selection.setText("-")

    def _toggle_insert_mode(self):
        """Toggle INS/OVR mode indicator."""
        if not hasattr(self, 'sb_mode'): return
        current = self.sb_mode.text()
        if current == "OVR":
            self.sb_mode.setText("INS")
            self.sb_mode.setStyleSheet("color: #4CAF50; font-size: 10px; font-family: Consolas; font-weight: bold;")
        else:
            self.sb_mode.setText("OVR")
            self.sb_mode.setStyleSheet("color: #ffa500; font-size: 10px; font-family: Consolas; font-weight: bold;")

    def setup_global_shortcuts(self):
        """Register application-level keyboard shortcuts."""
        QShortcut(QKeySequence("Ctrl+O"), self).activated.connect(self.open_bios_dialog)
        QShortcut(QKeySequence("Ctrl+W"), self).activated.connect(self._close_current_hex_tab)
        QShortcut(QKeySequence("Ctrl+Tab"), self).activated.connect(self._next_hex_tab)
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self).activated.connect(self._prev_hex_tab)
        QShortcut(QKeySequence(Qt.Key.Key_Insert), self).activated.connect(self._toggle_insert_mode)
        QShortcut(QKeySequence(Qt.Key.Key_F1), self).activated.connect(self.show_shortcuts_dialog)

    def show_shortcuts_dialog(self):
        dlg = ShortcutsReferenceDialog(self)
        dlg.exec()

    def _close_current_hex_tab(self):
        if hasattr(self, 'hex_tabs'):
            self.close_hex_tab(self.hex_tabs.currentIndex())

    def _next_hex_tab(self):
        if not hasattr(self, 'hex_tabs'): return
        n = self.hex_tabs.count()
        if n > 1:
            self.hex_tabs.setCurrentIndex((self.hex_tabs.currentIndex() + 1) % n)

    def _prev_hex_tab(self):
        if not hasattr(self, 'hex_tabs'): return
        n = self.hex_tabs.count()
        if n > 1:
            self.hex_tabs.setCurrentIndex((self.hex_tabs.currentIndex() - 1) % n)

    def initialize_ui_window(self, show_now=True):
        """Initializes tool status, keyboard shortcuts, and optionally brings window to front."""
        if show_now:
            self.show()
            self.raise_()
            self.activateWindow()
        
        self.log_to_terminal("[INFO] R1 BIOS Service Tool started")
        self.log_to_terminal("[INFO] UI initialized and ready")
        
        # Auto-run firmware organization
        self.log_to_terminal("[INFO] Scanning for local firmware files...")
        detect_and_organize_local_firmware(get_app_root(), self.log_to_terminal)
        self.log_to_terminal("[INFO] Main screen loaded, ready for module selection")
        
        # Register global keyboard shortcuts
        self.setup_global_shortcuts()
        
        # Restore last session (re-open last tabs)
        QTimer.singleShot(500, self._restore_session)

    def _restore_session(self):
        """Session restore disabled - hex viewer always starts fresh."""
        pass  # Do not restore previous session files

    def _save_session(self):
        """Persist open tab file paths so they can be restored next launch."""
        from PySide6.QtCore import QSettings
        s = QSettings("R1AILAB", "BIOS_TOOL")
        open_paths = []
        for i in range(self.hex_tabs.count()):
            w = self.hex_tabs.widget(i)
            if hasattr(w, 'file_path') and w.file_path and os.path.exists(w.file_path):
                open_paths.append(w.file_path)
        s.setValue("session/last_open_tabs", open_paths)
        s.setValue("session/recent_files", self._recent_files)

    def _push_recent_file(self, path):
        """Add a file to the recent files list, keeping max 20 entries."""
        if path in self._recent_files:
            self._recent_files.remove(path)
        self._recent_files.insert(0, path)
        self._recent_files = self._recent_files[:20]
        # Update settings immediately
        self._settings.setValue("session/recent_files", self._recent_files)

    def _show_recent_files_menu(self):
        """Show a popup menu of recently opened files."""
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background-color: #171a1d; color: #ffffff; border: 1px solid #3c444d; border-radius: 6px; }"
            "QMenu::item { padding: 6px 20px; font-family: 'Segoe UI', sans-serif; }"
            "QMenu::item:selected { background-color: #3598a6; color: #ffffff; }"
            "QMenu::separator { background-color: #283038; height: 1px; margin: 3px 0px; }"
        )
        if not self._recent_files:
            action = menu.addAction("(No recent files)")
            action.setEnabled(False)
        else:
            for path in self._recent_files:
                name = os.path.basename(path)
                short = path if len(path) < 55 else "..." + path[-52:]
                action = menu.addAction(f"{name}  →  {short}")
                action.setData(path)
            menu.addSeparator()
            menu.addAction("Clear Recent Files").setData("__clear__")
        
        from PySide6.QtGui import QCursor
        chosen = menu.exec(self.btn_recent_files.mapToGlobal(self.btn_recent_files.rect().bottomLeft()))
        if chosen:
            data = chosen.data()
            if data == "__clear__":
                self._recent_files.clear()
                self._settings.setValue("session/recent_files", [])
            elif data and isinstance(data, str) and os.path.exists(data):
                self.prompt_and_load_bios(data)

    def _on_watched_file_changed(self, path):
        """Called when a file being watched has been modified externally."""
        tab = self._watched_tab_map.get(path)
        if not tab: return
        
        idx = self.hex_tabs.indexOf(tab)
        title = os.path.basename(path)
        
        from PySide6.QtWidgets import QMessageBox
        msg = QMessageBox(self)
        msg.setWindowTitle("File Changed Externally")
        msg.setText(f"<b>{title}</b> was modified by another program.\n\nDo you want to reload it?")
        msg.setIcon(QMessageBox.Icon.Warning)
        btn_reload = msg.addButton("Reload", QMessageBox.ButtonRole.AcceptRole)
        msg.addButton("Ignore", QMessageBox.ButtonRole.RejectRole)
        msg.exec()
        
        if msg.clickedButton() == btn_reload:
            try:
                with open(path, "rb") as f:
                    data = f.read()
                if hasattr(tab, 'hex_model'):
                    tab.hex_model.set_data(data)
                    tab.mark_clean()
                self.log_to_terminal(f"[INFO] Reloaded: {title}")
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Reload failed: {e}")

    def toggle_tab_read_only(self, tab):
        """Toggle read-only status on a tab's document."""
        if not hasattr(tab, 'hex_model'): return
        doc = tab.hex_model.document
        if getattr(doc, 'surface_info', None):
            return
        doc.is_read_only = not doc.is_read_only
        state = "Read-Only" if doc.is_read_only else "Editable"
        self.log_to_terminal(f"[INFO] Tab '{tab._base_title}' is now {state}")
        # Update tab title to show [R] indicator
        idx = self.hex_tabs.indexOf(tab)
        if idx >= 0:
            prefix = "[R] " if doc.is_read_only else ""
            self.hex_tabs.setTabText(idx, f"{prefix}{tab._base_title}")

    def closeEvent(self, event):
        """Save session before close and clean up child windows and temporary artifacts."""
        if getattr(self, "_fitc_picker_win", None) is not None:
            self._fitc_picker_win.close()
        self._save_session()
        self.cleanup_temp_files()
        # Close hex viewer if it's open as a floating window
        if hasattr(self, 'hex_widget') and self.hex_widget.isVisible():
            self.hex_widget.close()
        super().closeEvent(event)

    @Slot(dict)
    def enable_module_buttons(self, firmware_regions):
        if self._surface_locked():
            self._surface_controls(True)
            return
        has_file = bool(self.current_bios_file)
        
        # Core Action buttons are always enabled whenever a BIOS file is loaded
        if hasattr(self, 'btn_smart_me_fix'):
            self.btn_smart_me_fix.setEnabled(has_file)
        if hasattr(self, 'btn_dmi_migrate'):
            self.btn_dmi_migrate.setEnabled(has_file)
        if hasattr(self, 'btn_extract_dmi'):
            self.btn_extract_dmi.setEnabled(has_file)
        if hasattr(self, 'btn_apply_patches'):
            self.btn_apply_patches.setEnabled(True)
        if hasattr(self, 'btn_save_fix'):
            self.btn_save_fix.setEnabled(has_file)
        if hasattr(self, 'btn_save'):
            self.btn_save.setEnabled(has_file)
        


    def automated_repair_bios(self, manual_components=None, repeat_plan=None):
        """
        Full automated BIOS repair via Smart Repair Engine.
        Replaces old manual pipeline - supports all ME versions,
        auto-selects firmware, runs FIT, verifies with MEA,
        and delivers to TESTING_AREA/FINAL BIOS.
        """
        if self._surface_locked():
            return
        if not self.current_bios_file:
            self.log_to_terminal("[ERROR] No BIOS file is currently loaded.")
            return

        # Step 1: Parse MEA history for firmware info
        history_str = self.mea_history
        mea_meta = parse_mea_output(history_str)

        if not mea_meta or not mea_meta.get("version"):
            self.log_to_terminal(
                f"[DEBUG] Captured MEA History length: {len(history_str)} chars"
            )
            self.log_to_terminal(
                "[ERROR] Could not detect firmware version from MEA. "
                "Please ensure the file has been analyzed first."
            )
            return

        self.log_to_terminal(
            f"[INFO] Firmware detected - "
            f"Version: {mea_meta['version']} | "
            f"Family: {mea_meta.get('family','?')} | "
            f"SKU: {mea_meta.get('sku','?')} | "
            f"Chipset: {mea_meta.get('chipset','?')}"
        )

        # Step 2: Run full pipeline via Smart Repair Engine
        def _progress(pct):
            self.progress_signal.emit(int(pct))

        snapshot = getattr(self, '_learning_snapshot', None)
        profile = None
        source_sample = None
        source_digest = None
        if snapshot and snapshot[0] and snapshot[0] == self._bios_file_stamp(self.current_bios_file):
            profile, source_sample, source_digest = snapshot[1:]
        result = smart_repair_engine.run_smart_repair(
            bios_path        = str(self.current_bios_file),
            mea_meta         = mea_meta,
            learning_profile = profile,
            learning_source  = source_sample,
            learning_digest  = source_digest,
            learning_repeat  = repeat_plan if not manual_components else None,
            log_cb           = self.log_to_terminal,
            progress_cb      = _progress,
            deliver_to_final = True,
            error_manager    = self.error_manager,
            manual_components= manual_components
        )

        # Step 3: Update GUI on success
        repaired_path = result.get("output_path")
        final_path    = result.get("final_path")

        if result["success"] and repaired_path and os.path.exists(repaired_path):
            self.log_to_terminal("-" * 30)
            if result.get('runtime_only'):
                self.log_to_terminal("[WARNING] Runtime reset only. Review the output before flashing.")
            else:
                self.log_to_terminal("[SUCCESS] SMART REPAIR COMPLETE!")
            if final_path:
                self.log_to_terminal(
                    f"[INFO] Saved to TESTING_AREA/FINAL BIOS: "
                    f"{os.path.basename(final_path)}"
                )
            self.log_to_terminal(
                f"[INFO] Backup in REPAIRED_BIOS: "
                f"{os.path.basename(repaired_path)}"
            )

            # Schedule Save As from the loaded output, not from a terminal string.
            try:
                repaired_data = Path(repaired_path).read_bytes()
            except OSError as exc:
                self.log_to_terminal(f"[ERROR] Hex reload failed: {exc}")
                return
            if not repaired_data:
                self.log_to_terminal("[ERROR] Repair output is empty. Save cancelled.")
                return
            self.repair_output_ready.emit(str(repaired_path), repaired_data)

            if result.get('runtime_only'):
                return
            success_msg = (
                "<font color='#00ff41'><b>[INFO] [SUCCESS] Full CSME Clean Completed! ✅</b></font><br>"
                "<font color='#00ff41'><b>[INFO] STATUS: Manufacturing Mode: Disabled ✅</b></font>"
            )
            self.log_to_terminal(success_msg)
        else:
            if result.get("status") == "HALTED":
                halt_step = result.get("halt_step", "UNKNOWN")
                halt_msg = (
                    "<font color='#ff3131'><b>\u274c PIPELINE HALTED \u2014 Critical Error Detected</b></font><br>"
                    f"<font color='#ff3131'><b>[STEP] {halt_step}</b></font><br>"
                    "<font color='#ffaa00'><b>[INFO] No further repair steps were attempted. See popup for details.</b></font>"
                )
                self.log_to_terminal(halt_msg)
            else:
                fail_msg = (
                    "<font color='#ff3131'><b>[ERROR] Smart Repair Engine reported failure. \u26a0\ufe0f</b></font><br>"
                    "<font color='#ff3131'><b>[INFO] STATUS: Initialized Mode (Repair Incomplete)</b></font>"
                )
                self.log_to_terminal(fail_msg)
                self.log_to_terminal(
                    "[ERROR] Check terminal output and fit_errors_solutions.log."
                )


    def save_repair_to_history(self, meta, repair_set):
        """Saves successful repair data for future learning."""
        try:
            history_path = os.path.join(get_app_root(), "TESTING_AREA", "repair_history.json")
            record = {
                "timestamp": datetime.now().isoformat(),
                "version": meta.get("version"),
                "sku": meta.get("sku"),
                "repair_set": {k: os.path.basename(v) for k, v in repair_set.items()}
            }
            history = []
            if os.path.exists(history_path):
                with open(history_path, "r") as f: history = json.load(f)
            history.append(record)
            with open(history_path, "w") as f: json.dump(history, f, indent=4)
        except: pass

    def smart_me_fix_handler(self):
        if self._surface_locked():
            self._open_surface_service('me')
            return
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QAction
        
        menu = QMenu(self)
        is_light = getattr(self, 'is_light_mode', False)
        if not is_light:
            menu.setStyleSheet("QMenu { background-color: #171a1d; color: #ffffff; border: 1px solid #3c444d; border-radius: 6px; padding: 4px; } QMenu::item { padding: 6px 20px; font-family: 'Segoe UI', sans-serif; } QMenu::item:selected { background-color: #3598a6; color: #ffffff; border-radius: 4px; }")
        else:
            menu.setStyleSheet("QMenu { background-color: #ffffff; color: #2563eb; border: 1px solid #2563eb; } QMenu::item:selected { background-color: #2563eb; color: #ffffff; }")

        auto_action = QAction("⚡ AUTO CLEAN", self)
        auto_action.triggered.connect(self.run_auto_me_clean)
        menu.addAction(auto_action)

        manual_action = QAction("⚙️ MANUAL CLEAN", self)
        manual_action.triggered.connect(self.run_manual_me_clean)
        menu.addAction(manual_action)

        menu.exec(self.btn_smart_me_fix.mapToGlobal(self.btn_smart_me_fix.rect().bottomLeft()))

    def run_auto_me_clean(self):
        self._execute_me_clean()

    def _csme_review_target(self):
        from mea_parser import parse_mea_output

        if self.is_task_running or self._bios_load_request is not None:
            raise ValueError('Wait for the current operation to finish.')
        if self._surface_locked():
            raise ValueError('Use the dedicated Surface ME Clean workflow for this backup.')
        stamp = self._bios_file_stamp(self.current_bios_file)
        if not stamp or stamp != getattr(self, '_csme_source_stamp', None) or not self.mea_history:
            raise ValueError('Open and analyze the current Intel BIOS before using ME Clean.')
        if not self.btn_smart_me_fix.isEnabled():
            raise ValueError('ME Clean is unavailable for this backup.')
        regions = self.current_regions_map or {}
        region = regions.get('me_csme', regions.get('me_region'))
        if not isinstance(region, dict):
            raise ValueError('No ME region was found in this backup.')
        offset, size = region.get('offset'), region.get('size')
        if (not isinstance(offset, int) or not isinstance(size, int)
                or offset < 0 or size <= 0 or offset + size > stamp[1]):
            raise ValueError('The ME region is outside the current backup.')
        return stamp, offset, size, parse_mea_output(self.mea_history)

    def review_csme_selection(self, item):
        """Pre-fill the manual review. Selecting a library entry never starts a clean."""
        from PySide6.QtWidgets import QDialog
        from csme_picker import check_handoff
        from me_clean_advanced import AdvancedMECleanDialog, ComponentDropZone

        target = self._csme_review_target()
        version = check_handoff(item, target[-1])
        selected_path = str(item.checked_path())
        required = ['ME', 'PMC', 'PCHC', 'PHY'] if int(version.split('.')[0]) >= 12 else ['ME']
        dialog = AdvancedMECleanDialog(
            getattr(self, '_fitc_picker_win', None) or self,
            is_dark_mode=not getattr(self, 'is_light_mode', False), required_components=required)
        try:
            zone = next(z for z in dialog.findChildren(ComponentDropZone) if z.component_name == 'ME')
            zone.lbl_status.setWordWrap(True)
            zone.set_file(selected_path)
            zone.setToolTip(selected_path)
            dialog.btn_start.setAutoDefault(False)
            dialog.btn_cancel.setDefault(True)
            confirmed = {}
            dialog.files_selected.connect(confirmed.update)
            if dialog.exec() != QDialog.DialogCode.Accepted or not confirmed:
                return
            if target != self._csme_review_target():
                raise ValueError('The active backup changed. Review the selection again.')
            if confirmed.get('ME') != str(item.checked_path()):
                raise ValueError('The ME file changed. Select it again in CSME Picker.')
            check_handoff(item, target[-1])
            self._validate_and_execute_manual_me(confirmed)
        finally:
            dialog.deleteLater()

    def run_manual_me_clean(self):
        from me_clean_advanced import AdvancedMECleanDialog
        from mea_parser import parse_mea_output
        is_light = getattr(self, 'is_light_mode', False)
        
        # Determine required components based on MEA version
        required_components = ["ME"]
        if self.mea_history:
            mea_meta = parse_mea_output(self.mea_history)
            if mea_meta and "version" in mea_meta:
                v_parts = mea_meta["version"].split(".")
                major = int(v_parts[0]) if v_parts[0].isdigit() else 0
                if major >= 12:
                    required_components = ["ME", "PMC", "PCHC", "PHY"]
                    
        dialog = AdvancedMECleanDialog(self, is_dark_mode=not is_light, required_components=required_components)
        dialog.files_selected.connect(self._validate_and_execute_manual_me)
        dialog.exec()

    def _validate_and_execute_manual_me(self, manual_components: dict):
        from PySide6.QtWidgets import QMessageBox
        me_region_key = "me_csme" if "me_csme" in self.current_regions_map else "me_region" if "me_region" in self.current_regions_map else None
        
        manual_me_path = manual_components.get("ME")
        
        if not me_region_key or not self.current_bios_file or not manual_me_path:
            self.log_to_terminal("[WARNING] Could not locate ME region in current BIOS for validation, or ME file not provided.")
            self._execute_me_clean(manual_components=manual_components)
            return
            
        region = self.current_regions_map[me_region_key]
        
        try:
            with open(self.current_bios_file, "rb") as f:
                f.seek(region["offset"])
                old_me_data = f.read(region["size"])
                
            with open(manual_me_path, "rb") as f:
                new_me_data = f.read()
                
            old_size = len(old_me_data)
            new_size = len(new_me_data)
            
            old_header = old_me_data[:16].hex().upper()
            new_header = new_me_data[:16].hex().upper()
            
            old_footer = old_me_data[-16:].hex().upper()
            new_footer = new_me_data[-16:].hex().upper()
            
            warnings = []
            if old_size != new_size:
                warnings.append(f"Size mismatch: Old = {old_size} bytes, New = {new_size} bytes")
                
            if old_header != new_header:
                warnings.append(f"Header mismatch!\nOld: {old_header}\nNew: {new_header}")
                
            if old_footer != new_footer:
                warnings.append(f"Footer mismatch!\nOld: {old_footer}\nNew: {new_footer}")
                
            if warnings:
                msg = "Manual ME Validation Warnings:\n\n" + "\n\n".join(warnings) + "\n\nDo you want to proceed anyway?"
                reply = QMessageBox.warning(self, "ME Validation Warning", msg, QMessageBox.Yes | QMessageBox.No)
                if reply == QMessageBox.No:
                    self.log_to_terminal("[INFO] Manual ME Clean aborted by user due to validation mismatch.")
                    return
            else:
                self.log_to_terminal("[INFO] Manual ME file validation passed! (Size, Header, Footer match)")
                
        except Exception as e:
            self.log_to_terminal(f"[ERROR] Failed to validate manual ME file: {e}")
            
        self._execute_me_clean(manual_components=manual_components)

    def _execute_me_clean(self, manual_components=None):
        repeat_plan = None
        snapshot = getattr(self, '_learning_snapshot', None)
        if (not manual_components and snapshot and snapshot[0]
                and snapshot[0] == self._bios_file_stamp(self.current_bios_file)
                and not getattr(self, 'external_fit_tool_path', None)):
            repeat_plan = learning.previous_rejection(*snapshot[1:])
            if repeat_plan and repeat_plan['legacy']:
                answer = QMessageBox.question(
                    self, 'Smart Repair | Previous FIT failures',
                    'All FIT tools rejected a matching BIOS sample. The previous result was a runtime reset, '
                    'not a verified FIT rebuild. The old record has no full file hash.\n\n'
                    'Skip those failed attempts and allow the existing fallback for this file?\n'
                    'Choose No to retry FIT normally.',
                    QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.No
                )
                if answer == QMessageBox.Cancel:
                    return
                if answer == QMessageBox.Yes:
                    repeat_plan['approved'] = True
                else:
                    repeat_plan = None
        prefix = "MANUAL" if manual_components else "AUTO"
        self.log_to_terminal(f"[ACTION] Starting SMART ME FIX ({prefix}-FIT Pipeline)...")
        self.is_task_running = True
        self._handle_loading_state(True, f"Repairing ME Region ({prefix})...")
        self.progress_signal.emit(15)
        
        def _run_fix():
            try:
                self.progress_signal.emit(40)
                self.automated_repair_bios(
                    manual_components=manual_components, repeat_plan=repeat_plan
                )
                self.progress_signal.emit(100)
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Smart ME Fix Failed: {str(e)}")
            finally:
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 2000))
                
        threading.Thread(target=_run_fix, daemon=True).start()

    def open_bios_v_test(self):
        """
        Opens the Virtual BIOS TestBench popup window.
        Automatically loads the active repaired BIOS (or current loaded BIOS).
        User can also load and test any other BIOS file independently.
        """
        try:
            from virtual_bios_testbench import VirtualBiosTestBench
            if not hasattr(self, 'v_testbench_win') or self.v_testbench_win is None:
                self.v_testbench_win = VirtualBiosTestBench()
            
            # Determine target file to auto-load: prioritize repaired file, then current file
            target_file = None
            if self._surface_locked():
                tab = self.hex_tabs.currentWidget()
                target_file = getattr(tab, 'file_path', None)
                if not target_file or not os.path.isfile(target_file):
                    QMessageBox.information(self, 'Surface V Test', 'Open a local Surface backup first.')
                    return
            elif hasattr(self, 'last_repaired_file') and self.last_repaired_file and os.path.exists(self.last_repaired_file):
                target_file = self.last_repaired_file
            elif hasattr(self, 'current_bios_file') and self.current_bios_file and os.path.exists(self.current_bios_file):
                target_file = self.current_bios_file

            if target_file:
                self.v_testbench_win.load_main_file(target_file, is_single=True)
                self.log_to_terminal(f"[ACTION] BIOS V TEST opened with auto-loaded firmware: {os.path.basename(target_file)}")
            else:
                self.log_to_terminal("[ACTION] BIOS V TEST opened. Please select or drop a firmware image.")

            self.v_testbench_win.show()
            self.v_testbench_win.raise_()
            self.v_testbench_win.activateWindow()
        except Exception as e:
            self.log_to_terminal(f"[ERROR] Failed to launch BIOS V TEST: {e}")

    def save_and_fix_handler(self):
        if self._surface_locked():
            return
        self.log_to_terminal("[ACTION] SAVE && FIX triggered. Recalculating Checksums...")
        
        if not self.current_bios_file:
            return

        # Always default to the original file's directory
        base_dir = getattr(self, 'original_source_dir', None)
        if not base_dir or not os.path.exists(base_dir):
            base_dir = os.path.dirname(os.path.abspath(self.current_bios_file)) if self.current_bios_file else getattr(self, 'last_directory', os.getcwd())

        # If a pending save name was pre-set (e.g. from RG Fix pipeline), use it
        if self.pending_save_name:
            suggested_path = os.path.join(base_dir, self.pending_save_name)
            self.pending_save_name = ""  # clear after use
        else:
            suggested_path = os.path.join(base_dir, os.path.basename(self.current_bios_file))

        save_path, _ = QFileDialog.getSaveFileName(
            self, "Save Fixed BIOS", suggested_path, "BIOS Files (*.bin *.rom *.fd *.cap);;All Files (*)"
        )
        
        if not save_path:
            return

        self.last_directory = os.path.dirname(save_path)

        self._handle_loading_state(True, "Finalizing & Saving...")
        
        def _run_save():
            try:
                data = bytearray(self.hex_model.get_data())
                with open(save_path, "wb") as f:
                    f.write(data)
                self.log_to_terminal(f"[SUCCESS] Saved successfully. ✅")
                self.log_to_terminal(f"[INFO] File: {os.path.basename(save_path)}")
                
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Failed to Save & Fix: {str(e)}")
            finally:
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 2000))

        threading.Thread(target=_run_save, daemon=True).start()

    @Slot(str)
    def _open_rg_save_dialog(self, suggested_name):
        """Opens the Save dialog in the main thread with a pre-filled filename after RG Fix."""
        if not self.current_bios_file:
            return

        # Always prioritize the original loaded BIOS file's directory
        base_dir = getattr(self, 'original_source_dir', None)
        if not base_dir or not os.path.exists(base_dir):
            base_dir = os.path.dirname(os.path.abspath(self.current_bios_file)) if self.current_bios_file else getattr(self, 'last_directory', os.getcwd())
        suggested_path = os.path.join(base_dir, suggested_name)

        save_path, _ = QFileDialog.getSaveFileName(
            self, "Save Fixed BIOS", suggested_path,
            "BIOS Files (*.bin *.rom *.fd *.cap);;All Files (*)"
        )
        if not save_path:
            self.log_to_terminal("[INFO] Save cancelled by user.")
            return

        self.last_directory = os.path.dirname(save_path)
        self._handle_loading_state(True, "Finalizing & Saving...")

        def _do_save():
            try:
                # Prioritize reading the freshly compiled image directly from disk
                if self.current_bios_file and os.path.exists(self.current_bios_file):
                    with open(self.current_bios_file, "rb") as f:
                        data = bytearray(f.read())
                elif hasattr(self, 'hex_model') and self.hex_model:
                    data = bytearray(self.hex_model.get_data())
                else:
                    data = bytearray()

                with open(save_path, "wb") as f:
                    f.write(data)
                self.log_to_terminal(f"[SUCCESS] Saved successfully. ✅")
                self.log_to_terminal(f"[INFO] File: {os.path.basename(save_path)}")

                # --- AUTO-RELOAD SAVED FILE (AUTO VERIFY FOR BIOS REGION) ---
                from PySide6.QtCore import QSettings
                settings = QSettings("R1AILAB", "BIOS_TOOL")
                if settings.value("auto_verify_bios_rg", True, type=bool):
                    self.log_to_terminal("[INFO] Auto Verify enabled: Automatically reloading the saved file after 2 seconds for verification...")
                    QMetaObject.invokeMethod(self, "_trigger_rg_reload", Qt.ConnectionType.QueuedConnection, Q_ARG(str, str(save_path)))
                else:
                    self.log_to_terminal("[INFO] Auto Verify is disabled in Settings. File will not be automatically reloaded.")
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Failed to save: {str(e)}")
            finally:
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 2000))

        threading.Thread(target=_do_save, daemon=True).start()

    @Slot(str)
    def _trigger_rg_reload(self, saved_path):
        """Reloads and fully analyzes the saved file after 2 seconds for BIOS Region Auto Verify."""
        self._rg_reload_timer = QTimer(self)
        self._rg_reload_timer.setSingleShot(True)
        self._rg_reload_timer.timeout.connect(lambda: self.load_bios_file(saved_path))
        self._rg_reload_timer.start(2000)

    def unlock_bios(self):
        self.is_task_running = True
        self._handle_loading_state(True, "Unlocking Data Regions...")
        self.progress_signal.emit(25)
        
        def _run_unlock():
            try:
                self.log_to_terminal("[INFO] Unlock BIOS button clicked")
                if "descriptor" in self.current_regions_map:
                    region = self.current_regions_map["descriptor"]
                    self.log_to_terminal(f"[INFO] Descriptor region start: 0x{region['offset']:X}, size: {region['size']/1024:.0f} KB")
                    self.progress_signal.emit(70)
                    self.log_to_terminal("[INFO] Applying Unlock BIOS patch...")
                    # Simulating patching duration for now since patch logic is stubbed
                    import time
                    time.sleep(1.5)
                else:
                    self.log_to_terminal("[WARNING] Descriptor region not detected - cannot run Unlock BIOS")
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Unlock failed: {str(e)}")
            finally:
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 2000))
                
        threading.Thread(target=_run_unlock, daemon=True).start()



    def remove_password(self):
        self.is_task_running = True
        self._handle_loading_state(True, "Removing Passwords...")
        self.progress_signal.emit(25)
        
        def _run_pass_remove():
            try:
                self.log_to_terminal("[INFO] Remove Password button clicked")
                reg_key = "bios" if "bios" in self.current_regions_map else "bios_region"
                if reg_key in self.current_regions_map:
                    region = self.current_regions_map[reg_key]
                    mb_size = region['size'] / (1024 * 1024)
                    self.log_to_terminal(f"[INFO] BIOS region start: 0x{region['offset']:X}, size: {mb_size:.2f} MB")
                    self.progress_signal.emit(70)
                    self.log_to_terminal("[INFO] Applying Password Remove patch...")
                    # Simulation
                    import time
                    time.sleep(1.5)
                else:
                    self.log_to_terminal("[WARNING] BIOS region not detected - cannot run Password Remove")
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Password removal failed: {str(e)}")
            finally:
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 2000))
                
        threading.Thread(target=_run_pass_remove, daemon=True).start()

    def dmi_migrate_click_handler(self):
        if self._surface_locked():
            return
        self.log_to_terminal("[INFO] MIGRATE DMI button clicked")
        if not self.current_bios_file:
            self.log_to_terminal("[WARNING] No BIOS file loaded")
            return
            
        old_path, _ = QFileDialog.getOpenFileName(self, "Select Original BIO/Dump Backup", "", "Bin (*.bin);;All Files (*)")
        if not old_path:
            return
            
        keyword, ok = QInputDialog.getText(self, "DMI Keyword (Optional)", 
                                         "Enter a specific serial number or keyword to search.\nLeave empty to auto-search common UEFI headers:")
        if not ok:
            return
            
        self.is_task_running = True
        self._handle_loading_state(True, "Migrating NVRAM...")
        self.progress_signal.emit(30)
            
        def _run_migration():
            try:
                output_path = DMIMigrator.migrate(old_path, self.current_bios_file, keyword, self.log_to_terminal)
                if output_path:
                    self.progress_signal.emit(100)
                    self.log_to_terminal("[SUCCESS] Reloading Hex View with new DMI data...")
                    self.current_bios_file = output_path
                    with open(output_path, "rb") as f:
                        data = f.read()
                        self.hex_data_signal.emit(data)
                else:
                    self.log_to_terminal("[ERROR] DMI Migration failed or aborted.")
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Exception during migration: {str(e)}")
            finally:
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 2000))
                
        threading.Thread(target=_run_migration, daemon=True).start()
        
    def ec_finder_handler(self):
        """Handler for ECFinder options using a drop-down menu - 2 options only"""
        from PySide6.QtWidgets import QMenu
        from PySide6.QtGui import QCursor
        import subprocess
        
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #1a1a1a;
                color: #00ff41;
                border: 1px solid #00ff41;
                font-size: 13px;
            }
            QMenu::item {
                padding: 10px 24px;
                font-weight: bold;
            }
            QMenu::item:selected {
                background-color: #00ff41;
                color: #000;
            }
        """)
        
        action_micro = menu.addAction("1 micro EC Finder")
        action_smart = menu.addAction("2 EC Finder")
        
        action = menu.exec(QCursor.pos())
        
        if action == action_micro:
            # Launch bundled ECFinder.exe from external/ECFinder/
            self.log_to_terminal("[ACTION] Launching 1 micro EC Finder...")
            tool_path = get_ecfinder_path(self, prompt_if_missing=True)
            if tool_path and os.path.exists(tool_path):
                tool_dir = os.path.dirname(tool_path)
                try:
                    cmd = [tool_path]
                    if hasattr(self, 'current_bios_file') and self.current_bios_file and os.path.exists(self.current_bios_file):
                        cmd.append(self.current_bios_file)
                    subprocess.Popen(cmd, cwd=tool_dir, creationflags=subprocess.CREATE_NEW_CONSOLE)
                    self.log_to_terminal("[SUCCESS] 1 micro EC Finder opened successfully. ✅")
                except Exception as e:
                    self.log_to_terminal(f"[ERROR] Failed to launch 1 micro EC Finder: {e}")
            else:
                self.log_to_terminal("[WARNING] 1 micro EC Finder: ECFinder.exe not found. Please place it in external/ECFinder/.")
        
        elif action == action_smart:
            # Open Smart EC Finder carver dialog
            self.log_to_terminal("[ACTION] Opening 2 EC Finder (Smart Carver)...")
            dlg = SmartECFinderDialog(self)
            dlg.exec()

    def open_fitc_picker(self):
        """Open the manual launcher without loading or passing a firmware image."""
        try:
            from fit_tool_finder import FITFinderApp

            picker = getattr(self, "_fitc_picker_win", None)
            if picker is None:
                picker = FITFinderApp(parent=self)
                self._fitc_picker_win = picker
            elif not picker.isVisible():
                picker.refresh_current_page()
            if picker.isMinimized():
                picker.showNormal()
            else:
                picker.show()
            picker.raise_()
            picker.activateWindow()
            picker.focus_search()
        except Exception as exc:
            QMessageBox.warning(self, "FITC Picker", f"Could not open the FITC Picker:\n{exc}")

    def universal_extract_handler(self):
        """Opens R1 Native Universal BIOS Extractor window."""
        try:
            from R1_Universal_Extractor.r1_extractor_gui import R1ExtractorWindow

            target = str(self.current_bios_file) if (hasattr(self, 'current_bios_file') and self.current_bios_file) else None
            if not hasattr(self, '_r1_extractor_win') or self._r1_extractor_win is None:
                self._r1_extractor_win = R1ExtractorWindow(target_file=target, parent=self)
                self._r1_extractor_win.bios_selected.connect(self._on_extracted_bios_selected)
            else:
                if target:
                    self._r1_extractor_win.set_input_file(target)

            self._r1_extractor_win.show()
            self._r1_extractor_win.raise_()
            self._r1_extractor_win.activateWindow()
            self.log_to_terminal("[ACTION] R1 Native Universal Extractor opened.")
        except Exception as e:
            self.log_to_terminal(f"[ERROR] Failed to open R1 Universal Extractor: {e}")

    def _on_extracted_bios_selected(self, file_path: str):
        """Loads an extracted BIOS image directly into the main tool."""
        if file_path and os.path.isfile(file_path):
            self.log_to_terminal(f"[SUCCESS] Loading extracted firmware image: {os.path.basename(file_path)}")
            self.load_bios_file(file_path)


    def merge_handler(self):
        """Opens the Merge Dialog to combine two firmware/binary files."""
        from merge_dialog import MergeDialog
        from PySide6.QtWidgets import QDialog

        dialog = MergeDialog(parent=self)
        dialog.exec()

    def bios_rg_fix_handler(self):
        """Show options for BIOS RG Fix."""
        if self._surface_locked():
            self._open_surface_service('rg')
            return
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QMenu

        self.log_to_terminal("[INFO] BIOS RG FIX button clicked")
        if not self.current_bios_file:
            self.log_to_terminal("[WARNING] No BIOS file loaded")
            return

        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background-color: #0a1120; color: #f8fafc; border: 1px solid #00f2ff; border-radius: 6px; padding: 4px; }"
            "QMenu::item { padding: 8px 24px; font-weight: 800; font-family: 'Segoe UI', sans-serif; font-size: 11px; letter-spacing: 0.5px; border-radius: 4px; }"
            "QMenu::item:selected { background-color: #00f2ff; color: #010409; }"
        )

        ready_action = QAction("BIOS RG READY", self)
        ready_action.triggered.connect(self.run_bios_rg_ready)
        menu.addAction(ready_action)

        exe_action = QAction("BIOS RG .EXE", self)
        exe_action.triggered.connect(self.run_bios_rg_exe)
        menu.addAction(exe_action)

        menu.exec(self.btn_dmi_migrate.mapToGlobal(self.btn_dmi_migrate.rect().bottomLeft()))

    def run_all_rg_clean(self):
        """Full Multi-Region Factory Clean from an Official BIOS Update Package."""
        if not self.current_bios_file or not os.path.exists(self.current_bios_file):
            self.log_to_terminal("[WARNING] Please load a backup BIOS dump first.")
            return

        from extractor_dialog import ExtractorDropDialog
        from rg_engine.extractor import extract_bios_package, list_extracted_files
        from all_rg_clean_engine import match_official_components
        from all_rg_clean_dialog import AllRgCleanDialog

        init_dir = getattr(self, "last_directory", "")
        if hasattr(self, "current_bios_file") and self.current_bios_file:
            curr = str(self.current_bios_file)
            bios_dir = os.path.dirname(curr)
            if os.path.isdir(bios_dir):
                init_dir = bios_dir

        dialog = ExtractorDropDialog(
            title="ALL RG CLEAN - OFFICIAL PACKAGE",
            subtitle="Drop an Official BIOS Update Package (.exe)",
            accepted_exts=[".exe"],
            initial_dir=init_dir,
            parent=self
        )

        if dialog.exec() != QDialog.Accepted or not dialog.selected_file:
            self.log_to_terminal("[INFO] ALL RG CLEAN cancelled.")
            return

        exe_path = dialog.selected_file
        self.last_directory = os.path.dirname(exe_path)
        self.is_task_running = True
        self._handle_loading_state(True, "Extracting Package...")
        self.progress_signal.emit(10)
        self.log_to_terminal(f"[ACTION] Extracting Official Package: {os.path.basename(exe_path)}")

        def _extract_and_match():
            try:
                # Step 1: Decompile Backup BIOS first using Intel Flash Image Tool (FIT)
                from all_rg_clean_engine import decompile_backup_bios_with_fit, match_official_components
                self.progress_signal.emit(15)
                self.log_to_terminal("[ACTION] Step 1: Running Intel FIT Decompile on Backup BIOS...")
                decomp_ctx = decompile_backup_bios_with_fit(self.current_bios_file, log_cb=self.log_to_terminal)
                self._pending_decomp_ctx = decomp_ctx
                self.progress_signal.emit(35)

                # Step 2: Extract Official Vendor Package
                self.log_to_terminal(f"[ACTION] Step 2: Extracting Official Package: {os.path.basename(exe_path)}")
                dest_dir = extract_bios_package(exe_path, log_callback=self.log_to_terminal)
                self.progress_signal.emit(50)

                self.log_to_terminal("Reading Extracted Files...")
                extracted_files = list_extracted_files(dest_dir, log_callback=self.log_to_terminal)
                if not extracted_files:
                    self.log_to_terminal("[ERROR] No files were extracted. Unsupported package.")
                    QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 1000))
                    return

                self.progress_signal.emit(60)
                self.log_to_terminal("Analyzing and Matching Regions via Topper & Footer...")
                matches = match_official_components(self.current_bios_file, extracted_files, log_cb=self.log_to_terminal)
                if not matches:
                    self.log_to_terminal("[ERROR] No matching regions found between backup dump and official update.")
                    QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 1000))
                    return

                # Send matches to main thread safely via Qt Signal to open dialog
                self.all_rg_matches_ready.emit(matches)

            except Exception as e:
                self.log_to_terminal(f"[ERROR] Exception during ALL RG CLEAN extraction: {str(e)}")
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 2000))

        threading.Thread(target=_extract_and_match, daemon=True).start()

    @Slot(object)
    def _show_all_rg_matches_dialog(self, matches):
        from all_rg_clean_dialog import AllRgCleanDialog
        self.initiate_loader_stop(0)
        dlg = AllRgCleanDialog(matches, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.confirmed:
            selected_matches = dlg.get_selected_matches()
            if selected_matches:
                self._execute_all_rg_clean_thread(selected_matches)
            else:
                self.log_to_terminal("[WARNING] No regions selected for cleaning.")
        else:
            self.log_to_terminal("[INFO] User cancelled ALL RG CLEAN.")

    def _execute_all_rg_clean_thread(self, matches):
        self._handle_loading_state(True, "Applying ALL RG CLEAN...")
        self.progress_signal.emit(70)

        def _worker():
            try:
                from all_rg_clean_engine import perform_all_rg_clean_with_fit, decompile_backup_bios_with_fit
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                orig_base = os.path.splitext(os.path.basename(self.current_bios_file))[0]
                out_name = f"ALL_RG_CLEAN_{timestamp}_{orig_base}.bin"
                out_dir = os.path.join(str(get_app_root()), "REPAIRED_BIOS")
                os.makedirs(out_dir, exist_ok=True)
                out_path = os.path.join(out_dir, out_name)

                decomp_ctx = getattr(self, "_pending_decomp_ctx", None)
                if not decomp_ctx:
                    decomp_ctx = decompile_backup_bios_with_fit(self.current_bios_file, log_cb=self.log_to_terminal)

                res = perform_all_rg_clean_with_fit(decomp_ctx, matches, out_path, log_cb=self.log_to_terminal)
                if res and res.get("success"):
                    self.progress_signal.emit(100)
                    self.current_bios_file = out_path
                    with open(out_path, "rb") as f:
                        data = f.read()
                        self.hex_data_signal.emit(data)

                    self.log_to_terminal(f"\n[SUCCESS] [OK] ALL RG CLEAN FINISHED SUCCESSFULLY!")
                    self.log_to_terminal(f"Saved: {out_path}\n")
                    suggested_save_name = f"{orig_base}_ALL_RG_CLEAN.bin"
                    self.trigger_rg_save_dialog.emit(suggested_save_name)
                else:
                    self.log_to_terminal("[ERROR] ALL RG CLEAN execution encountered an error.")
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Failed to execute ALL RG CLEAN: {e}")
            finally:
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 1500))

        threading.Thread(target=_worker, daemon=True).start()

    def run_bios_rg_ready(self):
        """Direct 1:1 Replacement for Ready Donor BIOS Region using Intel FIT workspace."""
        if not self.current_bios_file or not os.path.exists(self.current_bios_file):
            self.log_to_terminal("[WARNING] Please load a backup BIOS dump first.")
            return

        # 1. Determine Target BIOS Region Size from current regions map or Flash Descriptor
        target_size = 0
        if hasattr(self, 'current_regions_map') and self.current_regions_map:
            reg = self.current_regions_map.get("bios") or self.current_regions_map.get("bios_region")
            if reg:
                target_size = reg.get("size", 0)

        if not target_size:
            try:
                with open(self.current_bios_file, "rb") as f:
                    dump_sample = f.read(0x2000)
                from all_rg_clean_engine import parse_dump_spi_regions
                regs = parse_dump_spi_regions(dump_sample)
                if "bios" in regs:
                    target_size = regs["bios"]["size"]
            except Exception:
                pass

        if not target_size:
            self.log_to_terminal("[ERROR] Could not determine BIOS Region size from loaded image.")
            return

        # 2. Open Custom Drag & Drop Dialog with Live Size Matching
        from bios_rg_ready_dialog import BiosRgReadyDialog
        dialog = BiosRgReadyDialog(self.current_bios_file, target_size, parent=self)
        if dialog.exec() != QDialog.Accepted or not dialog.selected_file:
            self.log_to_terminal("[INFO] BIOS RG READY cancelled by user.")
            return

        donor_path = dialog.selected_file
        self.last_directory = os.path.dirname(donor_path)
        donor_size = os.path.getsize(donor_path)

        # 3. Check exact size match
        if donor_size != target_size:
            self.log_to_terminal(f"[ERROR] Donor size ({donor_size} bytes) does not match target BIOS Region ({target_size} bytes).")
            return

        self.is_task_running = True
        self._handle_loading_state(True, "Replacing BIOS Region (FIT Workspace)...")
        self.progress_signal.emit(10)

        def _run_ready_pipeline():
            from all_rg_clean_engine import decompile_backup_bios_with_fit, perform_bios_rg_ready_with_fit
            try:
                self.log_to_terminal(f"\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
                self.log_to_terminal(f"📍 BIOS RG READY ENGINE INITIALIZED")
                self.log_to_terminal(f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
                self.log_to_terminal(f"[INFO] Backup File:  {os.path.basename(self.current_bios_file)}")
                self.log_to_terminal(f"[INFO] Donor File:   {os.path.basename(donor_path)}")
                self.log_to_terminal(f"[INFO] Region Size:  {donor_size:,} bytes (100% Matched)")
                self.progress_signal.emit(25)

                # Step 1: Decompile Backup BIOS first using Intel Flash Image Tool (FIT)
                self.log_to_terminal("[ACTION] Step 1: Running Intel FIT Decompile on Backup BIOS...")
                decomp_ctx = decompile_backup_bios_with_fit(self.current_bios_file, log_cb=self.log_to_terminal)

                if not decomp_ctx or not decomp_ctx.get("success"):
                    self.log_to_terminal("[ERROR] Intel FIT Decompile failed. Operation aborted.")
                    return

                self.progress_signal.emit(65)

                # Step 2: Direct 1:1 Replacement into FIT Workspace & Rebuild
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                orig_base = os.path.splitext(os.path.basename(self.current_bios_file))[0]
                out_name = f"BIOS_RG_READY_{timestamp}_{orig_base}.bin"
                out_dir = os.path.join(str(get_app_root()), "REPAIRED_BIOS")
                os.makedirs(out_dir, exist_ok=True)
                out_path = os.path.join(out_dir, out_name)

                self.log_to_terminal("[ACTION] Step 2: Direct 1:1 Replacement into FIT Workspace & Compiling...")
                res = perform_bios_rg_ready_with_fit(decomp_ctx, donor_path, out_path, log_cb=self.log_to_terminal)

                if not res or not res.get("success"):
                    self.log_to_terminal("[ERROR] BIOS RG READY replacement / FIT Compile failed.")
                    return

                self.progress_signal.emit(100)
                self.log_to_terminal("\n--- BIOS RG READY REPORT ---")
                self.log_to_terminal(f"Original Donor:       {os.path.basename(donor_path)}")
                self.log_to_terminal(f"Renamed In FIT:       BIOS Region.bin (Matching backup dump structure)")
                self.log_to_terminal(f"Exact Size Replaced:  {donor_size:,} bytes")
                self.log_to_terminal(f"Cutting / Slicing:    NONE (Direct 1:1 Replacement)")
                self.log_to_terminal(f"Compiled Build:       {os.path.basename(out_path)}")
                self.log_to_terminal("Status:               SUCCESS [OK]")
                self.log_to_terminal("----------------------------\n")

                # Reload Hex View
                self.current_bios_file = out_path
                with open(out_path, "rb") as f:
                    data = f.read()
                    self.hex_data_signal.emit(data)

                # Trigger Save As Dialog in workspace source folder
                suggested_save_name = f"{orig_base}_BIOS_RG_CLEAN.bin"
                self.trigger_rg_save_dialog.emit(suggested_save_name)

                # Run Auto-Verify on clean file if enabled
                if hasattr(self, 'chk_auto_verify') and self.chk_auto_verify.isChecked():
                    self.log_to_terminal("[AUTO-VERIFY] Initiating verification pass on newly generated build...")
                    self.run_auto_verify_pass(out_path)

            except Exception as e:
                self.log_to_terminal(f"[ERROR] Exception during BIOS RG READY: {str(e)}")
            finally:
                self.is_task_running = False
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 1000))

        threading.Thread(target=_run_ready_pipeline, daemon=True).start()

    def run_bios_rg_exe(self):
        """New V1 Pipeline for extracting and replacing BIOS region from vendor EXEs."""
        if self._surface_locked():
            return
        from extractor_dialog import HpRgExtractorDialog
        from rg_engine.extractor import extract_bios_package, list_extracted_files
        from tempfile import TemporaryDirectory

        stamp = self._bios_file_stamp(self.current_bios_file)
        if not stamp:
            self.log_to_terminal('[ERROR] Load a readable main BIOS backup first.')
            return
        backup = str(stamp[0])

        # Pre-set browse directory to workspace directory if available (no auto-selection)
        init_dir = getattr(self, "last_directory", "")
        if hasattr(self, "current_bios_file") and self.current_bios_file:
            curr = str(self.current_bios_file)
            bios_dir = os.path.dirname(curr)
            if os.path.isdir(bios_dir):
                init_dir = bios_dir

        displayed = self.dmi_lbl_brand.text().strip().upper()
        from hp_bios_cache import SUPPORTED_BRANDS
        fallback = next((b for b in SUPPORTED_BRANDS if b.upper() == displayed), 'HP')
        brand = next((b for b in SUPPORTED_BRANDS if self._bios_available(b)), fallback)
        dialog = HpRgExtractorDialog(parent=self, initial_dir=init_dir, brand=brand)
        try:
            if dialog.exec() != QDialog.Accepted or not dialog.selected_file:
                self.log_to_terminal("[INFO] BIOS RG .EXE cancelled.")
                return
            exe_path = dialog.selected_file
            package = dialog.auto_package
            if brand in ('ASUS', 'Acer') and package is not None:
                # Official model downloads are save-only, never installer inputs.
                return
            workspace = dialog.auto_workspace
            dialog.auto_workspace = None
            source = dialog.auto_source if package else None
        finally:
            dialog.deleteLater()
        self.is_task_running = True
        self._handle_loading_state(True, "Extracting Package...")
        self.progress_signal.emit(10)
        self.log_to_terminal(f"[ACTION] Extracting Official Package: {os.path.basename(exe_path)}")

        def _run_pipeline():
            nonlocal workspace
            try:
                if not self._rg_target_current(stamp, source):
                    raise ValueError('Backup changed. Reopen BIOS RG Fix.')
                # This specific HP layout has an independent component directory.
                # Never fall back to a generic slice or try to run a T70 installer.
                if brand == 'HP':
                    from rg_engine import hp_t70
                    if hp_t70.is_target(backup):
                        if workspace is None:
                            workspace = TemporaryDirectory(prefix='r1-t70-', ignore_cleanup_errors=True)
                        self.progress_signal.emit(25)
                        self.log_to_terminal('[ACTION] HP T70: checking main SPI and signed SoftPaq. BIOS copy only.')
                        review = hp_t70.prepare(backup, exe_path, workspace.name, package, self.log_to_terminal)
                        self.progress_signal.emit(60)
                        self.rg_exe_files_ready.emit((list(map(str, review.files)), workspace, source, stamp, review))
                        return

                # Other machines retain the existing Intel FIT requirement.
                from all_rg_clean_engine import decompile_backup_bios_with_fit
                self.progress_signal.emit(15)
                self.log_to_terminal("[ACTION] Step 1: Running Intel FIT Decompile on Backup BIOS...")
                decomp_ctx = decompile_backup_bios_with_fit(backup, log_cb=self.log_to_terminal)
                if not decomp_ctx or not decomp_ctx.get('success'):
                    raise ValueError((decomp_ctx or {}).get('error') or 'Intel FIT could not decompose this backup.')
                self.progress_signal.emit(35)

                # Step 2: Extract Official Vendor Package
                if package:
                    import hashlib
                    if not self._bios_available(brand) or self._bios_dmi_source is not source:
                        raise ValueError('BIOS target changed. Run Extract DMI again.')
                    with open(exe_path, 'rb') as stream:
                        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                    if digest != package.digest:
                        raise ValueError('BIOS package changed after verification. Download it again.')
                self.log_to_terminal(f"[ACTION] Step 2: Extracting Official Package: {os.path.basename(exe_path)}")
                dest_dir = extract_bios_package(exe_path, log_callback=self.log_to_terminal)
                self.progress_signal.emit(50)
                
                self.log_to_terminal("Reading Extracted Files...")
                extracted_files = list_extracted_files(dest_dir, log_callback=self.log_to_terminal)
                
                if not extracted_files:
                    raise ValueError('No files were extracted. Unsupported package.')
                
                self.progress_signal.emit(60)
                self.log_to_terminal("Waiting For User Selection...")
                
                # Use a proper Signal to send the file list safely to the main thread.
                # The extracted files live beside the EXE; keep their workspace through selection.
                self.rg_exe_files_ready.emit((extracted_files, workspace, source, stamp, decomp_ctx))

            except Exception as e:
                if workspace:
                    workspace.cleanup()
                self.is_task_running = False
                self.log_to_terminal(f"[ERROR] Exception during BIOS RG .EXE extraction: {str(e)}")
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 2000))

        threading.Thread(target=_run_pipeline, daemon=True).start()

    def _rg_target_current(self, stamp, source):
        return (stamp is not None and self._bios_file_stamp(self.current_bios_file) == stamp
                and (source is None or (self._bios_dmi_source is source and self._bios_available(source[1]['Brand']))))

    @Slot(object)
    def _show_rg_exe_selection_dialog(self, result):
        from rg_engine.ui import ExtractedFileListDialog
        extracted_files, workspace, source, stamp, context = result
        if not self._rg_target_current(stamp, source):
            self.log_to_terminal('[ERROR] Backup changed. No output created.')
            if workspace:
                workspace.cleanup()
            self.is_task_running = False
            self.initiate_loader_stop(0)
            return
        if not isinstance(context, dict):
            self._review_t70_copy(extracted_files, workspace, source, stamp, context)
            return
        
        target_size = 0
        if hasattr(self, 'current_regions_map') and self.current_regions_map:
            reg = self.current_regions_map.get("bios") or self.current_regions_map.get("bios_region")
            if reg:
                target_size = reg.get("size", 0)

        dialog = ExtractedFileListDialog(extracted_files, original_bios_path=self.current_bios_file, target_bios_size=target_size, parent=self)
        if dialog.exec() != QDialog.Accepted or not dialog.selected_file:
            self.log_to_terminal("[INFO] User cancelled file selection.")
            if workspace:
                workspace.cleanup()
            self.is_task_running = False
            self.initiate_loader_stop(0)
            return
            
        selected_candidate = dialog.selected_file
        self.log_to_terminal(f"[INFO] User Selected: {os.path.basename(selected_candidate)}")
        self._handle_loading_state(True, "Validating Region...")

        def _run_validation_and_replace():
            from all_rg_clean_engine import perform_bios_rg_exe_with_fit
            try:
                if not self._rg_target_current(stamp, source):
                    raise ValueError('BIOS target changed. Run Extract DMI again.')
                decomp_ctx = context

                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                orig_base = os.path.splitext(os.path.basename(self.current_bios_file))[0]
                out_name = f"BIOS_RG_EXE_{timestamp}_{orig_base}.bin"
                out_dir = os.path.join(str(get_app_root()), "REPAIRED_BIOS")
                os.makedirs(out_dir, exist_ok=True)
                out_path = os.path.join(out_dir, out_name)

                self.progress_signal.emit(70)
                res = perform_bios_rg_exe_with_fit(decomp_ctx, selected_candidate, out_path, log_cb=self.log_to_terminal)

                if not res or not res.get("success"):
                    self.log_to_terminal("[ERROR] BIOS RG .EXE replacement failed.")
                    return

                self.progress_signal.emit(100)
                head_rem = res.get("head_removed", 0)
                foot_rem = res.get("foot_removed", 0)

                # Report
                self.log_to_terminal("\n--- BIOS RG FIX REPORT ---")
                self.log_to_terminal(f"Selected Candidate:   {os.path.basename(selected_candidate)}")
                self.log_to_terminal(f"Renamed in FIT:       BIOS Region.bin (Matching backup dump structure)")
                self.log_to_terminal(f"Header Removed:       {head_rem} bytes")
                self.log_to_terminal(f"Footer Removed:       {foot_rem} bytes")
                self.log_to_terminal(f"Compiled Build:       {os.path.basename(out_path)}")
                self.log_to_terminal("Status:               SUCCESS [OK]")
                self.log_to_terminal("--------------------------\n")
                
                # Reload Hex View
                self.current_bios_file = out_path
                with open(out_path, "rb") as f:
                    data = f.read()
                    self.hex_data_signal.emit(data)

                # Trigger Save As Dialog in workspace source folder
                suggested_save_name = f"{orig_base}_BIOS_RG_CLEAN.bin"
                self.trigger_rg_save_dialog.emit(suggested_save_name)

                # Run Auto-Verify on clean file if enabled
                if hasattr(self, 'chk_auto_verify') and self.chk_auto_verify.isChecked():
                    self.log_to_terminal("[AUTO-VERIFY] Initiating verification pass on newly generated build...")
                    self.run_auto_verify_pass(out_path)

            except Exception as e:
                self.log_to_terminal(f"[ERROR] Exception during BIOS RG replacement: {str(e)}")
            finally:
                if workspace:
                    workspace.cleanup()
                self.is_task_running = False
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 1000))

        threading.Thread(target=_run_validation_and_replace, daemon=True).start()

    def _review_t70_copy(self, files, workspace, source, stamp, review):
        """Review candidate and save the rebuilt HP T70 BIOS copy directly."""
        from rg_engine import hp_t70
        from rg_engine.ui import ExtractedFileListDialog

        def finish():
            workspace.cleanup()
            self.is_task_running = False
            QMetaObject.invokeMethod(self, 'initiate_loader_stop', Qt.ConnectionType.QueuedConnection, Q_ARG(int, 0))

        writing = False
        try:
            if not isinstance(review, hp_t70.Review) or review.backup != stamp[0]:
                raise ValueError('Invalid T70 review. Reopen the backup.')
            picker = ExtractedFileListDialog(files, str(review.backup), 16 << 20, parent=self)
            picker.setWindowTitle('HP T70  /  Select BIOS Region')
            try:
                if picker.exec() != QDialog.Accepted or not picker.selected_file:
                    self.log_to_terminal('[INFO] T70 selection cancelled. No output created.')
                    return
                selected = picker.selected_file
            finally:
                picker.deleteLater()
            suggested = review.backup.with_name(f'{review.backup.stem}_T70_{review.version}_BIOS_RG_CLEAN.bin')
            name, _ = QFileDialog.getSaveFileName(
                self, 'Save Repaired HP T70 BIOS', str(suggested), 'BIOS Image (*.bin)')
            if not name:
                return
            if Path(name).exists():
                raise ValueError('Nothing overwritten. Choose a new BIN filename.')
            if not self._rg_target_current(stamp, source):
                raise ValueError('Backup changed. No output created.')
            self._handle_loading_state(True, 'Building Clean HP T70 BIOS...')
            self.progress_signal.emit(75)

            def export():
                try:
                    report = hp_t70.save_copy(review, selected, name)
                    self.progress_signal.emit(100)
                    self.log_to_terminal(f'[SUCCESS] HP T70 BIOS Region Clean saved: {name}')
                    self.log_to_terminal(f"[INFO] Official T70 {review.version} BIOS Region applied; ME preserved (old DMI/NVRAM not copied).")
                    self.log_to_terminal(f"[INFO] SHA-256: {report['sha256']}")
                    self.current_bios_file = name
                    with open(name, 'rb') as f:
                        self.hex_data_signal.emit(f.read())
                except Exception as error:
                    self.log_to_terminal(f'[ERROR] HP T70 export stopped: {error}')
                finally:
                    finish()

            threading.Thread(target=export, daemon=True).start()
            writing = True
        except Exception as error:
            self.log_to_terminal(f'[ERROR] HP T70 review stopped: {error}')
            QMessageBox.warning(self, 'HP T70', str(error))
        finally:
            if not writing:
                finish()

    def open_password_remove_dialog(self):
        """Open the PasswordRemoverDialog for automated multi-brand password removal."""
        if self._surface_locked():
            return
        current_file = getattr(self, 'current_bios_file', None)
        if current_file and os.path.exists(current_file):
            current_file = os.path.abspath(current_file)
        else:
            current_file = None

        brand = "UNKNOWN"
        if hasattr(self, 'cached_dmi_info') and self.cached_dmi_info:
            brand = self.cached_dmi_info.get("Brand", "UNKNOWN")
        if brand in ("UNKNOWN", "N/A", "") and hasattr(self, 'dmi_lbl_brand'):
            brand_text = self.dmi_lbl_brand.text().strip()
            if brand_text and brand_text not in ("N/A", "Unknown", "Detecting...", ""):
                brand = brand_text.split()[0].upper()

        dialog = PasswordRemoverDialog(initial_file=current_file, brand=brand, parent=self)
        dialog.exec()

    def open_auto_patch_dialog(self):
        """Open the AutoPatchDialog for dynamic cloud-synced BIOS problem solving."""
        if self._surface_locked():
            return
        current_file = getattr(self, 'current_bios_file', None)
        if current_file and os.path.exists(current_file):
            current_file = os.path.abspath(current_file)
        else:
            current_file = None

        dmi_hint = {}
        if hasattr(self, 'cached_dmi_info') and self.cached_dmi_info:
            dmi_hint = self.cached_dmi_info
        elif hasattr(self, 'dmi_lbl_brand'):
            brand_text = self.dmi_lbl_brand.text().strip()
            if brand_text and brand_text not in ("N/A", "Unknown", "Detecting...", ""):
                dmi_hint = {"Brand": brand_text.split()[0].upper()}

        try:
            from autopatch_ui import AutoPatchDialog
            dialog = AutoPatchDialog(parent=self, initial_file=current_file, dmi_hint=dmi_hint)
            dialog.exec()
        except Exception as e:
            self.log_to_terminal(f"<font color='#f87171'>[ERROR] Failed to open AutoPatch dialog: {e}</font>")

    def extract_dmi_handler(self):
        if self._surface_locked():
            details = self._show_surface_details()
            if details:
                self.log_to_terminal(f"[Surface] {details['Identification']}. Read-only information refreshed.")
            return
        self.log_to_terminal("[ACTION] Extracting DMI Information...")
        if not self.current_bios_file:
            self.log_to_terminal("[WARNING] No BIOS file loaded")
            return

        self.is_task_running = True
        self._handle_loading_state(True, "Scanning DMI Metadata...")
        self.progress_signal.emit(30)

        source_path = self.current_bios_file
        source_stamp = self._bios_file_stamp(source_path)
        source_regions = self.current_regions_map
        self._bios_dmi_source = None

        def _run_extraction():
            try:
                info = DMIExtractor.extract_info(source_path, source_regions, self.log_to_terminal)
                self.progress_signal.emit(70)
                
                if info and isinstance(info, dict):
                    if source_stamp != self._bios_file_stamp(self.current_bios_file):
                        self.log_to_terminal("[WARNING] Target changed during DMI extraction; result discarded.")
                        return
                    self.cached_dmi_info = info
                    if source_stamp is not None:
                        self._bios_dmi_source = (source_stamp, info)
                    brand = info.get("Brand", "Unknown")
                    self.log_to_terminal(f"[SUCCESS] Detected Brand: <font color='#ffff00'>{brand}</font>")
                    self.log_to_terminal("[INFO] DMI Information Extracted:")
                    
                    details = info.get("Details", {})
                    offsets = info.get("Offsets", {})
                    reg_map = info.get("Regions", {})
                    
                    # Emit signal to populate dynamic DMI Box safely from background thread
                    if hasattr(self, 'dmi_lbl_brand'):
                        self.dmi_details_signal.emit({
                            "brand": brand,
                            "details": details if isinstance(details, dict) else {},
                            "offsets": offsets if isinstance(offsets, dict) else {},
                            "regions": reg_map if isinstance(reg_map, dict) else {},
                        })


                    import time
                    all_occurrences = info.get("AllOccurrences", {})
                    encodings = info.get("Encodings", {})

                    if isinstance(details, dict) and isinstance(offsets, dict) and isinstance(reg_map, dict):
                        for k, v in details.items():
                            if k in info.get('ReadOnlyFields', ()):
                                self.log_to_terminal(f'  - {k}: {v} (read only)')
                                continue
                            off_str = offsets.get(k, "N/A")
                            reg_name = reg_map.get(k, "UNKNOWN")
                            enc_str = encodings.get(k, "")
                            enc_label = f" | {enc_str}" if enc_str else ""

                            # Clickable hex link for primary offset
                            if str(off_str).startswith("0x"):
                                off_link = f"<a href='hexjump:///{off_str}' style='color:#00f3ff;text-decoration:none;'><b>{off_str}</b></a>"
                            else:
                                off_link = off_str

                            # Primary main field display
                            self.log_to_terminal(f"  - <font color='#ffff00'><b>{k}: {v}</b></font>")
                            self.log_to_terminal(f"    &nbsp;&nbsp;[Location: {reg_name} | Offset: {off_link}{enc_label}] <font color='#00ff41'><b>(Primary)</b></font>")

                            # Show all additional detected locations (mirrors, descriptors, board IDs)
                            field_occs = all_occurrences.get(k, [])
                            for occ in field_occs:
                                occ_off = occ.get("offset", "")
                                if occ_off == off_str:
                                    continue
                                occ_val = occ.get("value", "")
                                occ_reg = occ.get("location", "UNKNOWN")
                                occ_enc = occ.get("encoding", "")
                                occ_type = occ.get("type", "secondary")

                                if str(occ_off).startswith("0x"):
                                    occ_link = f"<a href='hexjump:///{occ_off}' style='color:#00f3ff;text-decoration:none;'><b>{occ_off}</b></a>"
                                else:
                                    occ_link = occ_off

                                occ_enc_label = f" | {occ_enc}" if occ_enc else ""

                                if occ_type == "board":
                                    self.log_to_terminal(
                                        f"    &nbsp;&nbsp;↳ <font color='#a0a0a0'>Board/SKU:</font> <b>{occ_val}</b> "
                                        f"[Location: {occ_reg} | Offset: {occ_link}{occ_enc_label}]"
                                    )
                                else:
                                    self.log_to_terminal(
                                        f"    &nbsp;&nbsp;↳ <font color='#00e5ff'>Mirror Location:</font> <b>{occ_val}</b> "
                                        f"[Location: {occ_reg} | Offset: {occ_link}{occ_enc_label}]"
                                    )

                            if "ME" in reg_name or "CSME" in reg_name:
                                self.log_to_terminal(f"    <font color='#ff3131'><b>⚠️ WARNING: {k} is stored in ME Region. BIOS Clean will NOT remove this! Use SMART ME FIX.</b></font>")
                            time.sleep(0.01) # Small delay to keep UI snappy and animation smooth
                    
                    # Store in FINAL folder as requested
                    output_dir = os.path.join(str(get_app_root()), "TESTING_AREA", "FINAL")
                    os.makedirs(output_dir, exist_ok=True)
                    
                    import json
                    output_file = os.path.join(output_dir, "dmi_info.json")
                    with open(output_file, 'w') as f:
                        json.dump(info, f, indent=4)
                    self.log_to_terminal(f"[INFO] Data and Offsets stored in: {output_file}")
                else:
                    self.log_to_terminal("[WARNING] No DMI information could be automatically identified.")
                
                self.progress_signal.emit(100)
            except Exception as e:
                self.log_to_terminal(f"[ERROR] DMI Extraction failed: {str(e)}")
            finally:
                QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 1500))

        threading.Thread(target=_run_extraction, daemon=True).start()

    def save_dmi_handler(self):
        """Saves current DMI fields, offsets, and hardware signature into a reusable mapping file."""
        if self._surface_locked():
            return
        if not self.current_bios_file or not os.path.exists(self.current_bios_file):
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "No BIOS File", "Please load a BIOS file first!")
            return

        # If DMI is not cached yet, extract now
        if not self.cached_dmi_info or not self.cached_dmi_info.get("Details"):
            self.log_to_terminal("[ACTION] Extracting DMI Information for saving...")
            try:
                from dmi_extractor import DMIExtractor
                self.cached_dmi_info = DMIExtractor.extract_info(
                    self.current_bios_file, 
                    getattr(self, 'current_regions_map', None), 
                    self.log_to_terminal
                )
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Extraction failed: {e}")

        if not self.cached_dmi_info or not self.cached_dmi_info.get("Details"):
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "DMI Empty", "No DMI fields could be extracted from the current BIOS file.")
            return

        details = self.cached_dmi_info.get("Details", {})
        offsets = self.cached_dmi_info.get("Offsets", {})
        end_offsets = self.cached_dmi_info.get("EndOffsets", {})
        lengths = self.cached_dmi_info.get("Lengths", {})
        encodings = self.cached_dmi_info.get("Encodings", {})
        rel_offsets = self.cached_dmi_info.get("RelativeOffsets", {})
        reg_map = self.cached_dmi_info.get("Regions", {})
        brand   = self.cached_dmi_info.get("Brand", "Unknown")

        try:
            file_size = os.path.getsize(self.current_bios_file)
            with open(self.current_bios_file, "rb") as bf:
                head_hex = bf.read(64).hex()
                bf.seek(max(0, file_size - 64))
                tail_hex = bf.read(64).hex()
        except Exception:
            file_size = 0
            head_hex = ""
            tail_hex = ""

        model_str = details.get("System Model", details.get("Product Name", details.get("Model", "")))
        serial_str = details.get("Serial Number", details.get("System Serial Number", details.get("Service Tag", "")))

        def _is_real(s):
            return bool(s and str(s).strip() not in ("", "N/A", "Unknown", "None", "Detecting...", "?"))

        has_real_model = _is_real(model_str)
        has_real_serial = _is_real(serial_str)

        # Require Model OR Serial (or both). Brand alone is NOT enough!
        if not has_real_model and not has_real_serial:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(
                self,
                "No DMI Information",
                "Saving is disabled because no System Model or Serial Number was found in this file.\n\n"
                "Brand name alone cannot be saved. The file must have at least a Model Number or Serial Number."
            )
            return

        dmi_profile = {
            "format": "R1_BIOS_DMI_MAP",
            "version": "1.1",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "source_file": os.path.basename(self.current_bios_file),
            "signature": {
                "brand": brand,
                "model": model_str,
                "serial": serial_str,
                "file_size": file_size,
                "head_sig": head_hex,
                "tail_sig": tail_hex
            },
            "fields": {},
            "all_occurrences": (self.cached_dmi_info.get("AllOccurrences", {}) if self.cached_dmi_info else {}),
            "raw_blocks": (self.cached_dmi_info.get("RawBlocks", {}) if self.cached_dmi_info else {})
        }

        for k, v in details.items():
            if k in self.cached_dmi_info.get('ReadOnlyFields', ()):
                continue
            off_str = offsets.get(k, "N/A")
            end_str = end_offsets.get(k, "")
            len_val = lengths.get(k, 0)
            enc_str = encodings.get(k, "UTF-16LE")
            reg_name = reg_map.get(k, "UNKNOWN")
            rel_str = rel_offsets.get(k, "")

            # compute relative offset if not already computed
            if not rel_str and str(off_str).startswith("0x") and hasattr(self, 'current_regions_map') and self.current_regions_map:
                try:
                    off_i = int(off_str, 16)
                    for r_n, r_i in self.current_regions_map.items():
                        if r_i['offset'] <= off_i < r_i['offset'] + r_i['size']:
                            reg_name = r_n.upper()
                            rel_str = f"0x{off_i - r_i['offset']:X}"
                            break
                except Exception:
                    pass

            dmi_profile["fields"][k] = {
                "value": str(v),
                "offset": str(off_str),
                "end_offset": str(end_str),
                "length": len_val,
                "encoding": str(enc_str),
                "region": str(reg_name),
                "relative_offset": str(rel_str)
            }

        base_name = os.path.splitext(os.path.basename(self.current_bios_file))[0]
        default_save = os.path.join(self.last_directory, f"{base_name}_DMI_MAP.dmi")

        from PySide6.QtWidgets import QFileDialog, QMessageBox
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save DMI Mapping File",
            default_save,
            "DMI Profile (*.dmi *.json);;All Files (*)"
        )

        if not save_path:
            return

        self.last_directory = os.path.dirname(save_path)
        try:
            import json
            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(dmi_profile, f, indent=4)
            self.log_to_terminal(
                f"[SUCCESS] DMI Mapping File saved: <font color='#00ff41'><b>{os.path.basename(save_path)}</b></font> "
                f"({len(details)} fields recorded) ✅"
            )
            QMessageBox.information(
                self,
                "DMI Saved",
                f"DMI mapping successfully saved to:\n{save_path}\n\n"
                f"Brand: {brand}\n"
                f"Model: {model_str}\n"
                f"Fields: {len(details)}"
            )
        except Exception as e:
            QMessageBox.critical(self, "Save Error", f"Failed to save DMI mapping file:\n{e}")

    def load_dmi_handler(self):
        """Loads a DMI mapping file, verifies Safety Signature against open BIOS, and stages injection."""
        if self._surface_locked():
            return
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Load DMI Mapping File",
            self.last_directory,
            "DMI Profile (*.dmi *.json);;All Files (*)"
        )
        if not file_path:
            return

        self.last_directory = os.path.dirname(file_path)

        import json
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                profile = json.load(f)
        except Exception as e:
            QMessageBox.critical(self, "Read Error", f"Invalid DMI mapping file:\n{e}")
            return

        if not isinstance(profile, dict) or "fields" not in profile:
            QMessageBox.critical(self, "Format Error", "The selected file is not a valid R1 DMI mapping profile.")
            return

        # Check if user has target BIOS loaded in the tool
        if not self.current_bios_file or not os.path.exists(self.current_bios_file):
            QMessageBox.warning(
                self,
                "No Target BIOS Loaded",
                "Please open or drag-and-drop the Target/Clean BIOS file into the tool first!\n\n"
                "The tool must verify the Safety Signature against the target firmware before enabling injection."
            )
            return

        # Safety Signature Verification
        sig = profile.get("signature", {})
        prof_brand = sig.get("brand", "Unknown")
        prof_model = sig.get("model", "Unknown")
        prof_size  = sig.get("file_size", 0)

        target_size = os.path.getsize(self.current_bios_file)
        
        # Use the same complete target image as the initial brand scan. Firmware
        # identity records can be beyond the first 2 MiB, including near the end.
        try:
            with open(self.current_bios_file, "rb") as tf:
                target_brand = DMIExtractor.detect_brand(tf.read())
        except (OSError, ValueError, MemoryError) as error:
            QMessageBox.warning(self, "Target BIOS", f"Unable to verify the target BIOS: {error}")
            return

        mismatch_reasons = []
        if prof_size and target_size != prof_size:
            mismatch_reasons.append(
                f"• Size Mismatch: Profile expects {prof_size:,} bytes ({prof_size/(1024*1024):.1f} MB), "
                f"but target BIOS is {target_size:,} bytes ({target_size/(1024*1024):.1f} MB)"
            )

        if target_brand == "Unknown":
            mismatch_reasons.append("• The target BIOS brand could not be verified from firmware data.")
        elif prof_brand != "Unknown" and prof_brand.lower() != target_brand.lower():
            mismatch_reasons.append(
                f"• Brand Mismatch: Profile is from '{prof_brand}', but target BIOS is detected as '{target_brand}'"
            )

        if mismatch_reasons:
            err_msg = (
                "<b>[!] DMI SAFETY SIGNATURE MISMATCH DETECTED</b><br><br>"
                "The loaded DMI profile does NOT match the currently active BIOS firmware:<br><br>"
                + "<br>".join(mismatch_reasons) +
                "<br><br><font color='#ff3131'><b>Injecting DMI data into an incompatible BIOS model or size "
                "will corrupt firmware tables and may brick the motherboard!</b></font><br><br>"
                "Do you want to override and FORCE load anyway?"
            )
            reply = QMessageBox.warning(
                self,
                "Signature Mismatch Warning",
                err_msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                self.log_to_terminal(f"[ERROR] DMI load aborted: Safety Signature mismatch for {os.path.basename(file_path)} ❌")
                self.staged_dmi_profile = None
                if hasattr(self, 'btn_apply_dmi'):
                    self.btn_apply_dmi.setEnabled(False)
                return
            else:
                self.log_to_terminal("[WARNING] Safety Signature override: DMI loaded by user override.")

        # Successfully verified (or override approved)
        self.staged_dmi_profile = profile
        if hasattr(self, 'btn_apply_dmi'):
            self.btn_apply_dmi.setEnabled(True)

        fields = profile.get("fields", {})
        ser_val  = fields.get("Serial Number", {}).get("value", fields.get("System Serial Number", {}).get("value", "N/A"))

        loaded_details = {}
        loaded_offsets = {}
        loaded_regions = {}
        for fk, fv in fields.items():
            if isinstance(fv, dict):
                val_s = fv.get("value", "")
                if self._is_valid_dmi_text(val_s):
                    loaded_details[fk] = val_s
                    if fv.get("offset"):
                        loaded_offsets[fk] = fv.get("offset")
                    if fv.get("region"):
                        loaded_regions[fk] = fv.get("region")

        if hasattr(self, 'dmi_lbl_brand'):
            # Staging a profile does not change the identity of the target BIOS.
            self._populate_dmi_panel(target_brand, details=loaded_details, offsets=loaded_offsets, regions=loaded_regions)
            self._refresh_save_dmi_state()
            self._update_brand_tools(target_brand)

        self.log_to_terminal(
            f"[SUCCESS] DMI Profile Loaded & Verified: <font color='#ffd600'><b>{os.path.basename(file_path)}</b></font> "
            f"({len(fields)} fields ready) ✅"
        )
        self.log_to_terminal(f"  - Source Model: {prof_model} | Serial: {ser_val}")
        self.log_to_terminal("  - <font color='#00ff41'><b>[APPLY DMI TO BIOS] button is now ENABLED! Click to inject.</b></font>")

    def apply_dmi_handler(self):
        """Applies staged DMI fields into the current BIOS file at the exact offsets."""
        if self._surface_locked():
            return
        if not self.staged_dmi_profile:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "No Profile Loaded", "Please LOAD a DMI profile first!")
            return

        if not self.current_bios_file or not os.path.exists(self.current_bios_file):
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, "No Target BIOS", "No active BIOS file to inject into.")
            return

        from PySide6.QtWidgets import QMessageBox
        reply = QMessageBox.question(
            self,
            "Confirm DMI Injection",
            f"Are you sure you want to inject DMI fields into the current BIOS?\n\n"
            f"Target File: {os.path.basename(self.current_bios_file)}\n\n"
            f"A safety backup (.dmi_backup.bin) will be created automatically.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        try:
            # 1. Automatic Backup
            import shutil
            backup_path = self.current_bios_file + ".dmi_backup.bin"
            shutil.copy2(self.current_bios_file, backup_path)
            self.log_to_terminal(f"[INFO] Created safety backup: {os.path.basename(backup_path)}")

            # 2. Read Binary
            with open(self.current_bios_file, "rb") as f:
                data = bytearray(f.read())

            fields = self.staged_dmi_profile.get("fields", {})
            raw_blocks = self.staged_dmi_profile.get("raw_blocks", {})
            self.log_to_terminal("[ACTION] Injecting DMI fields...")
            self.log_to_terminal(
                "  Strategy: 0) Raw EFI variable structure  1) Profile offset  2) String search  "
                "3) SMBIOS anchor (for factory-clean BIOS)"
            )

            from dmi_injector import DMIInjector
            all_occ = self.staged_dmi_profile.get("all_occurrences", {})
            injected_count = DMIInjector.inject_fields(
                data, fields, regions_map=getattr(self, 'current_regions_map', None),
                raw_blocks=raw_blocks, all_occurrences=all_occ, log_cb=self.log_to_terminal
            )

            # 3. Write back to BIOS file (with explicit flush + fsync to guarantee disk commit)
            with open(self.current_bios_file, "wb") as f:
                written = f.write(data)
                f.flush()
                import os as _os
                _os.fsync(f.fileno())
            self.log_to_terminal(
                f"[INFO] Written {written:,} bytes to {os.path.basename(self.current_bios_file)} "
                f"(file size verified: {os.path.getsize(self.current_bios_file):,} bytes)"
            )

            # 4. Refresh Hex Viewer
            self.hex_data_signal.emit(bytes(data))

            # 5. Disable Apply button now that it has been applied
            if hasattr(self, 'btn_apply_dmi'):
                self.btn_apply_dmi.setEnabled(False)
            self.staged_dmi_profile = None

            if injected_count > 0:
                self.log_to_terminal(
                    f"[SUCCESS] Smart DMI Injection Complete! <font color='#00ff41'><b>{injected_count} missing field(s)</b></font> "
                    f"successfully injected into {os.path.basename(self.current_bios_file)} ✅"
                )
            else:
                self.log_to_terminal(
                    f"[SUCCESS] Smart DMI Evaluation Complete! All DMI fields were already intact in {os.path.basename(self.current_bios_file)}. "
                    f"<font color='#00ff41'><b>Existing valid data was preserved without unnecessary overwrites.</b></font> ✅"
                )

            # 6. AUTOMATIC SAVE DIALOG TRIGGER
            from PySide6.QtWidgets import QFileDialog, QMessageBox
            base_dir = os.path.dirname(self.current_bios_file)
            base_name, ext = os.path.splitext(os.path.basename(self.current_bios_file))
            default_out = os.path.join(base_dir, f"{base_name}_DMI_OK{ext or '.bin'}")

            self.log_to_terminal("[ACTION] Opening Save Dialog to save the modified BIOS file...")
            save_dest, _ = QFileDialog.getSaveFileName(
                self,
                "Save Injected BIOS File",
                default_out,
                "BIOS Binary (*.bin *.rom);;All Files (*)"
            )

            final_saved_file = self.current_bios_file
            if save_dest:
                with open(save_dest, "wb") as sf:
                    sf.write(data)
                    sf.flush()
                    import os as _os2
                    _os2.fsync(sf.fileno())
                self.current_bios_file = save_dest
                final_saved_file = save_dest
                self.log_to_terminal(
                    f"[SUCCESS] Injected BIOS saved to: <font color='#00ff41'><b>{os.path.basename(save_dest)}</b></font> ✅"
                )
                QMessageBox.information(
                    self,
                    "DMI Injected & Saved",
                    f"Successfully injected {injected_count} DMI fields and saved to:\n{save_dest}\n\n"
                    f"Safety backup retained at:\n{backup_path}"
                )
            else:
                self.log_to_terminal(
                    f"[INFO] Save dialog skipped. Modified binary remains in: {os.path.basename(self.current_bios_file)} "
                    f"(Backup: {os.path.basename(backup_path)})"
                )
                QMessageBox.information(
                    self,
                    "DMI Injection Complete",
                    f"Successfully injected {injected_count} DMI fields into:\n{self.current_bios_file}\n\n"
                    f"Original file was backed up to:\n{backup_path}"
                )

        except Exception as e:
            self.log_to_terminal(f"[ERROR] DMI Injection failed: {e}")
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Injection Error", f"Failed to inject DMI:\n{e}")



    def clear_terminal_and_logs(self):
        """
        Sequential Clear with State Counter:
        1st Press: Clear Terminal UI (Dashboard Information).
        2nd Press: Full System Reset (Work files, Workspace, Logs).
        """
        if self.reset_stage == 0:
            # First Press: Clear UI / Dashboard Info
            self.terminal.clear()
            self.reset_stage = 1
            self.log_to_terminal("[INFO] Dashboard information cleared.")
            self.log_to_terminal("[TIP] Press Ctrl+L again to clear all internal work, logs, and workspace files.")
        else:
            # Second Press: Full Reset
            self.reset_application_state()
            self.reset_stage = 0

    def reset_application_state(self):
        """Resets the entire application to its initial state."""
        self._bios_load_request = None
        self.current_bios_file = None
        self.current_regions_map = {}
        if hasattr(self, 'hex_tabs') and self.hex_tabs.count() > 0:
            for i in range(self.hex_tabs.count()):
                t = self.hex_tabs.widget(i)
                if hasattr(t, 'hex_model') and t.hex_model:
                    t.hex_model.set_data(b"")
                    t.hex_model.set_regions({})
                if hasattr(t, 'set_base_title'):
                    t.set_base_title("Main BIOS")
        self.mea_history = "" # Reset MEA history
        
        # Explicitly disable all module buttons
        self.enable_module_buttons({})
        
        self.terminal.clear()
        if hasattr(self, 'hex_model') and self.hex_model:
            self.hex_model.set_data(b"")
            
        # Reset Body Viewer
        if hasattr(self, 'body_viewer') and self.body_viewer:
            self.body_viewer.clear()
        
        # Reset UI Labels & Buttons
        if hasattr(self, 'dmi_lbl_brand'):
            self._populate_dmi_panel("N/A", default_mode=True)
            self.cached_dmi_info = None
            self.staged_dmi_profile = None
            if hasattr(self, 'btn_save_dmi'):
                self.btn_save_dmi.setEnabled(False)
            if hasattr(self, 'btn_apply_dmi'):
                self.btn_apply_dmi.setEnabled(False)
        if hasattr(self, 'btn_smart_me_fix'):
            self.btn_smart_me_fix.setText("SMART ME FIX")
            self.btn_extract_dmi.setText("EXTRACT DMI")
        
        # Reset Log File and Workspace
        try:
            # Clear Log File
            with open(self.log_file, "w", encoding="utf-8") as f:
                f.write(f"--- Session Reset: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            
            # Clear WORKSPACE directory (Auto-decompiled files)
            if os.path.exists(self.workspace_dir):
                shutil.rmtree(self.workspace_dir)
                os.makedirs(self.workspace_dir, exist_ok=True)
                self.log_to_terminal("[SYSTEM] Workspace files deleted.")

            self.log_to_terminal("[SYSTEM] Full System Reset performed successfully.")
            self.log_to_terminal("[INFO] All logs and history cleared. Software returned to defaults.")
        except Exception as e:
            self.log_to_terminal(f"[ERROR] Failed during system reset: {str(e)}")

    def show_logs_popup(self):
        """Opens a popup window to show the contents of app.log."""
        dialog = LogViewerDialog(self)
        dialog.exec()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        pass

    def dropEvent(self, event):
        # ── Hardware guard check ──
        if not getattr(self, '_programmer_connected', True):
            self._show_no_programmer_popup()
            event.ignore()
            return

        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            file_path = urls[0].toLocalFile()
            event.acceptProposedAction()  # Release Windows OLE drag-drop lock immediately!
            self.switch_display_tab("TERMINAL")
            self.log_to_terminal(f"[INFO] File dropped: {os.path.basename(file_path)}")
            # Defer showing the dialog so dropEvent finishes cleanly and Windows returns to normal
            QTimer.singleShot(10, lambda p=file_path: self.prompt_and_load_bios(p))

    def open_bios_dialog(self):
        # ── Hardware guard check ──
        if not getattr(self, '_programmer_connected', True):
            self._show_no_programmer_popup()
            return

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Open BIOS File",
            self.last_directory,
            "All Supported Files (*.bin *.rom *.fd *.cap *.bak *.exe *.pfs *.pkg *.sbk *.sbi *.msdm);;BIOS Dumps (*.bin *.rom *.fd *.cap *.bak);;Update Packages (*.exe *.pfs *.pkg);;All Files (*)"
        )

        if file_path:
            self.last_directory = os.path.dirname(file_path)
            self.switch_display_tab("TERMINAL")
            self.log_to_terminal(f"[INFO] User selected file: {os.path.basename(file_path)}")
            self.prompt_and_load_bios(file_path)

    def prompt_and_load_bios(self, file_path: str):
        """
        Pauses before heavy analysis, showing a sleek confirmation popup with
        file details, size, and prompt 'Press [ENTER] to start analysis'.
        Eliminates UI freeze and lag upon drop or file browsing.
        """
        if not file_path or not os.path.exists(file_path):
            return

        _, ext = os.path.splitext(file_path)
        if ext.lower() not in _BIOS_OPEN_EXTENSIONS:
            # Let standard validator display invalid format dialog
            self.load_bios_file(file_path)
            return

        try:
            from firmware_confirm_dialog import FirmwareConfirmDialog
            dlg = FirmwareConfirmDialog(file_path, parent=self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self.switch_display_tab("TERMINAL")
                self.log_to_terminal(f"[INFO] Ingestion confirmed for: {os.path.basename(file_path)}")
                QApplication.processEvents()
                # Run immediately with zero latency
                QTimer.singleShot(0, lambda: self.load_bios_file(file_path))
            else:
                self.log_to_terminal(f"[INFO] Ingestion cancelled by technician: {os.path.basename(file_path)}")
        except Exception as e:
            self.switch_display_tab("TERMINAL")
            self.log_to_terminal(f"[WARNING] Confirmation dialog fallback ({e}). Proceeding to load.")
            self.load_bios_file(file_path)

    def _show_no_programmer_popup(self):
        """Shown when user tries to do anything without the programmer connected."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Hardware Required")
        dlg.setFixedSize(420, 240)
        dlg.setWindowFlags(Qt.WindowStaysOnTopHint | Qt.Dialog)
        dlg.setStyleSheet("""
            QDialog { background-color: #171a1d; color: #ffffff; }
            QLabel  { color: #ffffff; font-family: 'Segoe UI'; }
            QPushButton {
                background-color: #252a2e; color: #4cd3e3;
                border: 1px solid #3c444d; border-radius: 6px;
                padding: 8px 22px; font-size: 12px; font-weight: bold;
            }
            QPushButton:hover { background-color: #2e353b; border-color: #4cd3e3; color: #ffffff; }
        """)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(10)

        icon_lbl = QLabel("🔌")
        icon_lbl.setAlignment(Qt.AlignCenter)
        icon_lbl.setStyleSheet("font-size: 36px;")
        lay.addWidget(icon_lbl)

        title_lbl = QLabel("R1 Programmer Not Connected")
        title_lbl.setAlignment(Qt.AlignCenter)
        title_lbl.setStyleSheet("font-size: 15px; font-weight: bold; color: #ff4444;")
        lay.addWidget(title_lbl)

        msg_lbl = QLabel(
            "All BIOS services are disabled.<br>"
            "Please connect your <b>R1 BIOS Programmer (FT232H)</b> to continue.<br><br>"
            "Need help? Contact us:<br>"
            "<a href='https://r1itlab.com/contact' style='color:#00f3ff;'>r1itlab.com/contact</a>&nbsp;&nbsp;"
            "<a href='https://t.me/r1itlab' style='color:#00f3ff;'>Telegram: @r1itlab</a>"
        )
        msg_lbl.setAlignment(Qt.AlignCenter)
        msg_lbl.setWordWrap(True)
        msg_lbl.setOpenExternalLinks(True)
        msg_lbl.setStyleSheet("font-size: 11px; color: #aaaaaa;")
        lay.addWidget(msg_lbl)

        lay.addStretch()

        btn_ok = QPushButton("OK")
        btn_ok.clicked.connect(dlg.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(btn_ok)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        dlg.exec()

    def show_license_menu(self, event=None):
        self.open_profile_edit_dialog()

    @Slot(bool)
    def update_programmer_status(self, connected: bool):
        """Called by background monitor to update the indicator and enable/disable UI."""
        import license_manager
        active_license = license_manager.get_active_license()
        
        if active_license:
            self._programmer_connected = True
            self.programmer_dot.setStyleSheet(
                "color: #00ff88; font-size: 13px; padding: 0 1px;"
            )
            company = active_license.get('company', 'Unknown')
            # Truncate company name if too long to prevent pushing UI
            display_company = company if len(company) <= 15 else company[:12] + "..."
            self.programmer_status_label.setText(f"LICENSE ACTIVE: {display_company}")
            self.programmer_status_label.setStyleSheet(
                "background: #1c2524; color: #4cd3e3; font-size: 10px; font-weight: bold; font-family: 'Segoe UI', sans-serif; "
                "border: 1px solid #1f4a56; border-radius: 6px; padding: 2px 8px;"
            )
            if hasattr(self, 'lbl_profile_name'):
                self.lbl_profile_name.setText(company)
            if hasattr(self, 'top_toolbar'):
                self.top_toolbar.setEnabled(True)
            return

        self._programmer_connected = connected

        if connected:
            self.programmer_dot.setStyleSheet(
                "color: #00ff88; font-size: 13px; padding: 0 1px;"
            )
            self.programmer_status_label.setText("DEVICE CONNECTED")
            self.programmer_status_label.setStyleSheet(
                "background: #1c2524; color: #00ff88; font-size: 10px; font-weight: bold; font-family: 'Segoe UI', sans-serif; "
                "border: 1px solid #1f4a3c; border-radius: 6px; padding: 2px 8px;"
            )
            from PySide6.QtCore import QSettings
            settings = QSettings("R1AILAB", "BIOS_TOOL")
            dev_name = settings.value("user_profile_name", "R1 AI LAB")
            if hasattr(self, 'lbl_profile_name'):
                self.lbl_profile_name.setText(dev_name)
            if hasattr(self, 'top_toolbar'):
                self.top_toolbar.setEnabled(True)
        else:
            self.programmer_dot.setStyleSheet(
                "color: #ff5252; font-size: 13px; padding: 0 1px;"
            )
            self.programmer_status_label.setText("DEVICE DISCONNECTED")
            self.programmer_status_label.setStyleSheet(
                "background: #2a1c1d; color: #ff5252; font-size: 10px; font-weight: bold; font-family: 'Segoe UI', sans-serif; "
                "border: 1px solid #4a2123; border-radius: 6px; padding: 2px 8px;"
            )
            from PySide6.QtCore import QSettings
            settings = QSettings("R1AILAB", "BIOS_TOOL")
            dev_name = settings.value("user_profile_name", "R1 AI LAB")
            if hasattr(self, 'lbl_profile_name'):
                self.lbl_profile_name.setText(dev_name)
            if hasattr(self, 'top_toolbar'):
                self.top_toolbar.setEnabled(False)

    @Slot(bool, str, float)
    def _handle_loading_state(self, show, text="", estimate=0.0):
        if show:
            self.loading_overlay.start(text, estimate)
        else:
            self.loading_overlay.stop()

    def load_bios_file(self, file_path):
        _, ext = os.path.splitext(file_path)
        ext = ext.lower()
        
        if ext not in _BIOS_OPEN_EXTENSIONS:
            self.log_to_terminal(f"[ERROR] Invalid file format: '{ext}'.")
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setWindowTitle("Invalid File Format")
            msg.setText(f"The file you selected has an invalid format: '{ext}'\n\nPlease provide a BIOS dump or supported update package.")
            msg.setStyleSheet("QMessageBox { background-color: #171a1d; color: #ff5252; } QLabel { color: #ff5252; font-weight: bold; } QPushButton { background-color: #252a2e; border: 1px solid #3c444d; color: #ffffff; border-radius: 4px; padding: 6px 16px; font-weight: bold; } QPushButton:hover { background-color: #e03131; color: #ffffff; }")
            msg.exec()
            return

        # ── 1. INSTANT ZERO-LATENCY UI RESPONSE (0ms) ──
        self.switch_display_tab("TERMINAL")
        self.is_task_running = True
        estimate = tracker.get_estimate("load_bios_file", 6.0)
        self._handle_loading_state(True, "Reading Firmware Image...", estimate)
        self._start_perf_time = time.perf_counter()
        self.progress_signal.emit(10)
        self.status_text_signal.emit("Reading Firmware Image...")
        self.overlay_log_signal.emit(f"Ingesting {os.path.basename(file_path)}...")

        self._learning_snapshot = None
        self.current_bios_file = str(file_path)
        request = (self.current_bios_file, object())
        self._bios_load_request = request
        self._csme_source_stamp = None
        analysis_stamp = self._bios_file_stamp(file_path)
        self._sync_logo_buttons()
        
        # Track the true source directory where the user opened their original BIOS dump from
        try:
            abs_fp = os.path.abspath(file_path)
            fp_dir = os.path.dirname(abs_fp)
            internal_markers = ["repaired_bios", "fit_workspace", "testing_area", "firmware_repository"]
            if not any(m in fp_dir.lower() for m in internal_markers):
                self.original_source_dir = fp_dir
                self.last_directory = fp_dir
        except Exception:
            pass

        # Clean up any leftover rogue disassembled.txt in the source folder
        try:
            rogue_txt = str(file_path) + "_disassembled.txt"
            if os.path.exists(rogue_txt):
                os.remove(rogue_txt)
        except Exception:
            pass
        self.reset_stage = 0
        self.terminal.clear()
        self.mea_history = ""
        self.cached_dmi_info = None
        self.staged_dmi_profile = None

        if hasattr(self, 'btn_save_dmi'):
            self.btn_save_dmi.setEnabled(False)
        if hasattr(self, 'btn_apply_dmi'):
            self.btn_apply_dmi.setEnabled(False)

        # Immediate DMI labels reset
        if hasattr(self, 'dmi_lbl_brand'):
            self._populate_dmi_panel("Detecting...", default_mode=True)

        self.log_to_terminal(f"[INFO] Initializing analysis for: {os.path.basename(file_path)}")

        # Force UI repaint immediately so loading overlay animates instantly on screen
        QApplication.processEvents()

        # Smart Extraction for Executable Wrappers/Packages
        if ext in ['.exe', '.pfs', '.pkg', '.sbk', '.sbi', '.msdm', '.cap']:
            self.progress_signal.emit(25)
            self.status_text_signal.emit("Unpacking Vendor Package...")
            self.overlay_log_signal.emit(f"Smart Extraction ({ext.upper()})...")
            self.log_to_terminal(f"[INFO] Detected Vendor Package ({ext.upper()}). Launching Smart Extraction...")
            
            def run_smart_extract():
                try:
                    from advanced_extractor import AdvancedExtractor
                    temp_extract_dir = os.path.join(self.workspace_dir, "smart_extract")
                    os.makedirs(temp_extract_dir, exist_ok=True)
                    
                    if AdvancedExtractor.run_universal_extract(file_path, temp_extract_dir, self.log_to_terminal):
                        extracted_files = []
                        for root, _, files in os.walk(temp_extract_dir):
                            for f in files:
                                if f.lower().endswith(('.bin', '.rom', '.fd')):
                                    extracted_files.append(os.path.join(root, f))
                        
                        if extracted_files:
                            best_file = max(extracted_files, key=os.path.getsize)
                            self.log_to_terminal(f"[SUCCESS] Smart Extraction successful. Loading image: {os.path.basename(str(best_file))}")
                            QTimer.singleShot(0, lambda: self.load_bios_file(best_file))
                            return
                        else:
                            self.log_to_terminal("[WARNING] Extraction succeeded but no BIOS image (.bin) was found inside.")
                    else:
                        self.log_to_terminal("[ERROR] Smart Extraction failed for this package.")
                except Exception as e:
                    self.log_to_terminal(f"[ERROR] Smart Extraction Crashed: {str(e)}")
                finally:
                    QMetaObject.invokeMethod(self, "initiate_loader_stop", Qt.ConnectionType.QueuedConnection, Q_ARG(int, 2000))

            threading.Thread(target=run_smart_extract, daemon=True).start()
            return

        # ── 2. FLUID ASYNCHRONOUS BACKGROUND WORKER (ZERO FREEZE) ──
        def run_analysis_task():
            try:
                # Step 1: Read File in Background (Off GUI thread)
                self.progress_signal.emit(20)
                self.status_text_signal.emit("Reading Firmware Image...")
                self.overlay_log_signal.emit("Reading binary image...")
                self.log_to_terminal("[INFO] Reading binary image into memory...")
                
                with open(file_path, "rb") as f:
                    raw_data = f.read()

                # Step 2: High-Speed Brand Detection in Background
                self.progress_signal.emit(35)
                self.status_text_signal.emit("Detecting Brand & Signatures...")
                self.overlay_log_signal.emit("Scanning brand signatures...")
                self.log_to_terminal("[INFO] Scanning firmware signatures & brand detection...")
                
                from dmi_extractor import DMIExtractor
                brand = DMIExtractor.detect_brand(raw_data)
                
                self.log_to_terminal(f"[INFO] Auto-Detected Brand: {brand}")
                self.overlay_log_signal.emit(f"Brand: {brand}")

                # Step 3: Hex Viewer Feed (Queued to GUI thread)
                self.progress_signal.emit(45)
                self.status_text_signal.emit("Loading Hex Engine...")
                self.overlay_log_signal.emit("Mapping Hex buffer...")
                self.bios_loaded_signal.emit(request, brand, raw_data)
                self.log_to_terminal("[INFO] Hex data loaded to viewer (Deep analysis starting...)")

                # Step 4: SPI & Firmware Descriptor Parsing
                self.progress_signal.emit(60)
                self.status_text_signal.emit("Parsing SPI Firmware...")
                self.overlay_log_signal.emit("Parsing Flash Descriptor & Regions...")
                
                r_settings = self.report_manager.settings
                metadata = get_bios_metadata(file_path, self.log_to_terminal, getattr(self, "handle_mea_output", None), report_settings=r_settings, raw_data=raw_data)
                
                if metadata:
                    self.progress_signal.emit(65)
                    self.status_text_signal.emit("Generating Health Report...")
                    self.overlay_log_signal.emit("System Health Report Generated")
                    self.log_to_terminal("-" * 30)
                    self.log_to_terminal(">>> SYSTEM HEALTH REPORT GENERATED")
                    self.log_to_terminal("-" * 30)

                    # Microcode audit is handled by bios_parser based on report_settings
                    self.progress_signal.emit(78)
                    
                    # Chain Analysis 4: BIOS Guard technology
                    self.progress_signal.emit(88)
                    if r_settings.get('show_bios_guard', True):
                        self.status_text_signal.emit("Checking Security / BIOS Guard...")
                        self.overlay_log_signal.emit("Checking Security / BIOS Guard...")
                        from analysis_suite import AnalysisSuite
                        AnalysisSuite.run_bios_guard_analysis(file_path, self.log_to_terminal)
                        
                    self.progress_signal.emit(95)
                    self.status_text_signal.emit("Finalizing Firmware Profile...")
                    self.overlay_log_signal.emit("Finalizing firmware profile...")

                    self.log_to_terminal("-" * 30)
                    self.log_to_terminal("[SUCCESS] ALL ANALYSES COMPLETE")
                    self.log_to_terminal("-" * 30)

                    learning_meta = None
                    suggested_tool = None
                    try:
                        fit_target_ver = None
                        fit_chipset_hint = None
                        
                        # 1. Directly parse with R1CSMEAnalyzer on the loaded file to get FITC Version
                        try:
                            from R1_CSME_Analyzer.r1_csme_parser import R1CSMEAnalyzer
                            r1_res = R1CSMEAnalyzer(file_path).parse()
                            if r1_res:
                                learning_meta = r1_res
                                fit_chipset_hint = r1_res.get("chipset")
                                fitc_cand = r1_res.get("fitc_ver")
                                if fitc_cand and fitc_cand not in ("N/A", "Unknown", None, ""):
                                    fit_target_ver = fitc_cand
                                else:
                                    fit_target_ver = r1_res.get("version")
                        except Exception:
                            pass
                            
                        # 2. Fallback to mea_history if needed
                        if not fit_target_ver:
                            from mea_parser import parse_mea_output
                            mea_hist = getattr(self, 'mea_history', '')
                            if mea_hist:
                                mea_meta = parse_mea_output(mea_hist)
                                learning_meta = learning_meta or mea_meta
                                fit_target_ver = mea_meta.get("fitc_ver") or mea_meta.get("version") or mea_meta.get("Version")
                                if not fit_chipset_hint:
                                    fit_chipset_hint = mea_meta.get("chipset")
                                    
                        if fit_target_ver:
                            from fit_automator import find_fit_candidates
                            cands = find_fit_candidates(fit_target_ver, chipset_hint=fit_chipset_hint)
                            preview = learning.fingerprint(brand, len(raw_data), metadata.get('regions'), learning_meta)
                            cands = learning.rank_fit(cands, preview=preview)
                            if cands:
                                suggested_tool = cands[0][1]
                                best_tool = Path(cands[0][1]).parent.name
                                self.log_to_terminal(f"[INFO] Engine Match: {best_tool} (Ready for Analog FIT Clean/Rebuild)")
                    except Exception:
                        pass
                    
                    QMetaObject.invokeMethod(self.btn_save, "setEnabled", Qt.ConnectionType.QueuedConnection, Q_ARG(bool, True))
                    QMetaObject.invokeMethod(self.btn_smart_me_fix, "setEnabled", Qt.ConnectionType.QueuedConnection, Q_ARG(bool, True))
                        
                    # Setup region patch interactions
                    regions = metadata.get("regions")
                    observed = learning.analysis(brand, len(raw_data), regions, learning_meta, suggested_tool)
                    self._learning_snapshot = (
                        analysis_stamp, observed, learning.sample_id(raw_data), learning.file_identity(raw_data)
                    )
                    if regions and isinstance(regions, dict) and any(regions.values()):
                        self.current_regions_map = regions
                        self._csme_source_stamp = analysis_stamp
                        if hasattr(self, 'hex_tabs') and self.hex_tabs.count() > 0:
                            self.hex_tabs.currentWidget().hex_model.set_regions(regions)
                        self.module_buttons_signal.emit(regions)
                        
                        # Decompilation is intentionally deferred until Clean ME (SMART ME FIX) is clicked
                        self.auto_decompile_pending = False
                    else:
                        self.current_regions_map = {}
                        self.module_buttons_signal.emit({})
                        fw_type = str(metadata.get('firmware_type', '')) if isinstance(metadata, dict) else ''
                        mea_hist = getattr(self, 'mea_history', '')
                        intel_binary_sigs = (b'', b'', b'_FIT_', b'', b'FTPR', b'PMCP', b'PCHC', b'\x5a\xa5\xf0\x0f')
                        has_intel_binary = any(sig in raw_data for sig in intel_binary_sigs)
                        is_intel = ('Intel' in fw_type) or ('CSE ME' in mea_hist) or ('ME Version' in mea_hist) or has_intel_binary
                        is_amd = (b'AuthenticAMD' in raw_data or b'AGESA' in raw_data or b'' in raw_data)
                        if is_amd and not is_intel:
                            self.log_to_terminal('\n' + '!'*45)
                            self.log_to_terminal('[NOTICE] AMD FIRMWARE SYSTEM DETECTED')
                            self.log_to_terminal('[INFO] Intel CSME / ME Region not present.')
                            self.log_to_terminal('!'*45 + '\n')
                        elif is_intel:
                            self.log_to_terminal('[INFO] Intel Firmware Loaded (Descriptorless / Partial Image).')
                        else:
                            self.log_to_terminal('\n' + '!'*45)
                            self.log_to_terminal('[NOTICE] NON-INTEL OR UNKNOWN FIRMWARE FORMAT')
                            self.log_to_terminal('[INFO] Standard Intel CSME descriptor not found.')
                            self.log_to_terminal('!'*45 + '\n')
                else:
                    self.current_regions_map = {}
                    self.module_buttons_signal.emit({})
                    self.log_to_terminal("[ERROR] Failed to process BIOS file.")
            except Exception as e:
                self.log_to_terminal(f"[ERROR] Load task crashed: {str(e)}")
            finally:
                self.progress_signal.emit(100)
                self.status_text_signal.emit("Analysis Complete")
                self.overlay_log_signal.emit("Analysis Complete")
                
                if hasattr(self, '_start_perf_time'):
                    duration = time.perf_counter() - self._start_perf_time
                    tracker.record_duration("load_bios_file", duration)

                QMetaObject.invokeMethod(self, "finalize_load_task", Qt.ConnectionType.QueuedConnection)

        # Launch background thread immediately - UI main thread is free!
        threading.Thread(target=run_analysis_task, daemon=True).start()


    @Slot()
    def finalize_load_task(self):
        """Called when analysis completes to finalize UI updates."""
        self.log_to_terminal("[SUCCESS] Operation finished.")
        # Snappy closure
        self.initiate_loader_stop(500) 
        
        # ── Automated Background Cleanup (Runs 2 seconds after report is presented to user) ──
        try:
            QTimer.singleShot(2000, self._auto_cleanup_fit_tools_bg)
        except Exception:
            pass

    def _auto_cleanup_fit_tools_bg(self):
        """Runs the clean_fit_tools script in a background thread 2 seconds after user sees report and logs status."""
        def _worker():
            try:
                self.log_to_terminal("[ACTION] Auto Maintenance: Scanning & cleaning FLASH System Tools repository...")
                import clean_fit_tools
                res = clean_fit_tools.clean_all_fit_tools()
                del_files = res.get("deleted_files", 0)
                del_dirs = res.get("deleted_dirs", 0)
                freed_mb = res.get("freed_bytes", 0) / (1024 * 1024)
                
                if del_files > 0 or del_dirs > 0:
                    self.log_to_terminal(f"[SUCCESS] Auto Maintenance Complete: Purged {del_files} residual files and {del_dirs} folders ({freed_mb:.2f} MB freed).")
                else:
                    self.log_to_terminal("[SUCCESS] Auto Maintenance Complete: Tools repository verified 100% clean (Zero residue).")
            except Exception as e:
                self.log_to_terminal(f"[WARN] Auto Maintenance warning: {str(e)}")
        threading.Thread(target=_worker, daemon=True).start() 

    def run_auto_decompile(self):
        """Deprecated: Auto-decompilation on initial file load is disabled.
        Decompilation is triggered on-demand during the Clean ME (SMART ME FIX) pipeline."""
        pass

    def handle_mea_output(self, ui_lines, file_lines):
        # Called from background thread
        self.mea_output_signal.emit(ui_lines, file_lines)

    @Slot(list, list)
    def _handle_mea_output_internal(self, ui_lines, file_lines):
        self.mea_history += "\n".join(file_lines) + "\n"
        
        try:
            with open(self.log_file, "a", encoding="utf-8") as f:
                for line in file_lines:
                    timestamp = datetime.now().strftime("%H:%M:%S")
                    # Replace UI color tag if somehow it sneaked in file log
                    line_clean = line.replace("<font color='#00f3ff'>", "").replace("</font>", "")
                    f.write(f"[{timestamp}] {line_clean}\n")
        except Exception:
            pass
            
        suppress_sep = False
        for line in ui_lines:
            line_l = line.lower()
            if any(ign in line_l for ign in ["outdated me analyzer", "outdated database", "download the latest from", "github.com/platomav"]):
                suppress_sep = True
                continue
            if suppress_sep and all(c in "═━-=&nbsp; " for c in line.replace("<font color='#d0d0e0'>", "").replace("</font>", "").strip()):
                suppress_sep = False
                continue
            suppress_sep = False
            self.terminal.append(line)
            # Detect end of MEA report
            if "[SUCCESS] ME Analyzer complete." in line or "[SUCCESS] R1 CSME Analyzer complete." in line:
                self.log_to_terminal("-" * 30)
                self.log_to_terminal("<font color='#00f3ff'><b>[INFO] Firmware Analysis Complete.</b></font>")
                
                # --- MANUAL SMART REPAIR TRIGGER ---
                if "Initialized" in self.mea_history:
                    self.log_to_terminal("<font color='#ffff00'><b>[NOTICE] Initialized Firmware Detected! ⚡ ⚠️</b></font>")
                self.log_to_terminal("[INFO] Decompilation deferred for performance.")
                self.log_to_terminal("[TIP] Click <b>'SMART ME FIX'</b> to start the repair pipeline.")
                self.log_to_terminal("-" * 30)
                    
        self.terminal.verticalScrollBar().setValue(self.terminal.verticalScrollBar().maximum())



    @Slot(int)
    @Slot(str, object)
    def _load_repair_for_save(self, path, data):
        """Refresh the active hex view and start the Save As timer on the UI thread."""
        if self._surface_locked():
            return
        self.current_bios_file = path
        self.last_repaired_file = path
        self.skip_auto_repair = True
        self.log_to_terminal("[INFO] Reloading hex view with repaired data...")
        try:
            self._on_hex_data_received(data)
        except Exception as exc:
            self.log_to_terminal(f"[ERROR] Hex reload failed: {exc}")
            return
        self._pending_repair_save = path
        self.start_auto_save_countdown()

    def start_auto_save_countdown_with_delay(self, seconds=4):
        """Starts the auto-save countdown with a specific duration."""
        if self._surface_locked():
            return
        if self.is_auto_saving:
            return
            
        self.is_auto_saving = True
        self.auto_save_countdown = seconds
        self.btn_save.setText(f"SAVE ({self.auto_save_countdown}s)")
        self.btn_save.setToolTip(f"SAVE ({self.auto_save_countdown}s)")
        self.btn_save.setStyleSheet("border: 1px solid #00ff41; color: #00ff41; font-weight: bold;") # Matrix Green for notice
        self.auto_save_timer.start(1000)

    def start_auto_save_countdown(self):
        """Initializes and starts the 4-second auto-save timer."""
        self.start_auto_save_countdown_with_delay(4)

    def update_auto_save_ui(self):
        """Timer callback that decrements the counter and triggers save at 0."""
        self.auto_save_countdown -= 1
        
        if self.auto_save_countdown <= 0:
            self.auto_save_timer.stop()
            self.is_auto_saving = False
            self.btn_save.setText("SAVE")
            self.btn_save.setToolTip(t("btn_save", "SAVE CHANGES"))
            self.btn_save.setStyleSheet("") # Reset to default toolbar style
            # Do not open a delayed Save As dialog for a different BIOS.
            pending = getattr(self, '_pending_repair_save', None)
            self._pending_repair_save = None
            if pending is None or self.current_bios_file == pending:
                self.save_bios_changes()
        else:
            self.btn_save.setText(f"SAVE ({self.auto_save_countdown}s)")
            self.btn_save.setToolTip(f"SAVE ({self.auto_save_countdown}s)")
            self.btn_save.setStyleSheet("border: 1px solid #00ff41; color: #00ff41; font-weight: bold;")

    def save_bios_changes(self):
        # Stop auto-save if user clicks manually or timer triggered
        self._pending_repair_save = None
        if self._surface_locked():
            return
        if self.is_auto_saving:
            self.auto_save_timer.stop()
            self.is_auto_saving = False
            
        self.btn_save.setText("SAVE")
        self.btn_save.setToolTip(t("btn_save", "SAVE CHANGES"))
        self.btn_save.setStyleSheet("")
            
        if not self.current_bios_file:
            return
            
        # Apply prefix if set
        filename = os.path.basename(self.current_bios_file)
        if self.auto_save_prefix:
            filename = self.auto_save_prefix + filename
            self.auto_save_prefix = "" # Reset after use
            
        # Target directory: ALWAYS prioritize the original loaded BIOS directory
        target_dir = getattr(self, 'original_source_dir', None)
        if not target_dir or not os.path.exists(target_dir):
            target_dir = os.path.dirname(os.path.abspath(self.current_bios_file)) if self.current_bios_file else getattr(self, 'last_directory', os.getcwd())
            if not target_dir or not os.path.exists(target_dir):
                target_dir = self.last_directory
        suggested_path = os.path.join(target_dir, filename)
        
        try:
            reply = QFileDialog.getSaveFileName(
                self, "Save BIOS Changes", suggested_path, "BIOS Files (*.bin *.rom *.fd *.cap);;All Files (*)"
            )
            
            if reply[0]:
                self.last_directory = os.path.dirname(reply[0])
                with open(reply[0], "wb") as f:
                    f.write(self.hex_model.get_data())
                self.log_to_terminal(f"[SUCCESS] Changes saved successfully to: {os.path.basename(reply[0])}")
                
                # --- AUTO-RELOAD SAVED FILE (AUTO VERIFY) ---
                from PySide6.QtCore import QSettings
                settings = QSettings("R1AILAB", "BIOS_TOOL")
                if settings.value("auto_verify_me", True, type=bool):
                    self.log_to_terminal("[INFO] Auto Verify enabled: Automatically reloading the saved file after 2 seconds for verification...")
                    saved_path = str(reply[0])
                    self._reload_timer = QTimer(self)
                    self._reload_timer.setSingleShot(True)
                    self._reload_timer.timeout.connect(lambda: self.load_bios_file(saved_path))
                    self._reload_timer.start(2000)
                else:
                    self.log_to_terminal("[INFO] Auto Verify is disabled in Settings. File will not be automatically reloaded.")
        except Exception as e:
            self.log_to_terminal(f"[ERROR] Failed to save changes: {str(e)}")
        finally:
            self.btn_save.setText("SAVE")
            self.btn_save.setToolTip(t("btn_save", "SAVE CHANGES"))
            self.btn_save.setStyleSheet("")

    @Slot(str, str, bool)
    def show_error_prompt_sync(self, title: str, message: str, allow_custom_fit: bool = False):
        """
        Synchronous UI blocking prompt for fatal/critical pipeline errors.
        Sets self.last_error_choice to return the choice across threads.
        """
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setMinimumWidth(650)
        dialog.setMinimumHeight(350)
        dialog.setWindowFlags(dialog.windowFlags() | Qt.WindowStaysOnTopHint)
        
        is_light = getattr(self, 'is_light_mode', False)
        bg_color = "#f0f2f5" if is_light else "#171a1d"
        border_color = "#ef4444" if is_light else "#ff3131"
        text_color = "#1f2937" if is_light else "#ffffff"
        btn_bg = "#ffffff" if is_light else "#252a2e"
        
        dialog.setStyleSheet(f"QDialog {{ background-color: {bg_color}; border: 2px solid {border_color}; }}")
        
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        
        lbl_icon = QLabel(f"⚠️ {title.upper()}")
        lbl_icon.setStyleSheet(f"color: {border_color}; font-size: 22px; font-weight: bold; font-family: 'Orbitron', monospace;")
        lbl_icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(lbl_icon)
        
        lbl_msg = QTextBrowser()
        lbl_msg.setHtml(message)
        lbl_msg.setStyleSheet(f"background-color: {'#ffffff' if is_light else '#12141d'}; color: {text_color}; font-size: 14px; border: 1px solid {border_color}; padding: 10px;")
        layout.addWidget(lbl_msg)
        
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)
        
        btn_retry = QPushButton("Retry")
        btn_retry.setCursor(Qt.PointingHandCursor)
        btn_retry.setStyleSheet(f"QPushButton {{ background-color: {btn_bg}; color: {text_color}; border: 1px solid #f59e0b; font-size: 14px; font-weight: bold; padding: 12px; }} QPushButton:hover {{ background-color: #f59e0b; color: #fff; }}")
        
        btn_ignore = QPushButton("Ignore && Continue")
        btn_ignore.setCursor(Qt.PointingHandCursor)
        btn_ignore.setStyleSheet(f"QPushButton {{ background-color: {btn_bg}; color: {text_color}; border: 1px solid #6b7280; font-size: 14px; font-weight: bold; padding: 12px; }} QPushButton:hover {{ background-color: #6b7280; color: #fff; }}")
        
        btn_abort = QPushButton("Abort")
        btn_abort.setCursor(Qt.PointingHandCursor)
        btn_abort.setStyleSheet(f"QPushButton {{ background-color: {border_color}; color: #ffffff; border: 1px solid {border_color}; font-size: 14px; font-weight: bold; padding: 12px; }} QPushButton:hover {{ background-color: #dc2626; }}")
        
        btn_layout.addWidget(btn_retry)
        btn_layout.addWidget(btn_ignore)
        btn_layout.addWidget(btn_abort)
        layout.addLayout(btn_layout)
        
        if allow_custom_fit:
            # Inline class for DropZone so it has access to local context
            class ExternalFitDropZone(QFrame):
                def __init__(self, parent_dialog, main_app):
                    super().__init__()
                    self.parent_dialog = parent_dialog
                    self.main_app = main_app
                    self.setAcceptDrops(True)
                    self.setStyleSheet(f"QFrame {{ border: 2px dashed #00f3ff; background-color: {'#ffffff' if is_light else '#12141d'}; border-radius: 8px; margin-top: 10px; }} QFrame:hover {{ background-color: {'#e0f2fe' if is_light else '#1a1d2e'}; }}")
                    vlay = QVBoxLayout(self)
                    vlay.setContentsMargins(10, 20, 10, 20)
                    lbl = QLabel("⬇️ DROP EXTERNAL FIT TOOL (.EXE) HERE TO RETRY ⬇️")
                    lbl.setAlignment(Qt.AlignCenter)
                    lbl.setStyleSheet("color: #00f3ff; font-weight: bold; border: none; background: transparent; font-size: 14px;")
                    vlay.addWidget(lbl)
                    
                def dragEnterEvent(self, event):
                    if event.mimeData().hasUrls():
                        urls = event.mimeData().urls()
                        if urls and urls[0].toLocalFile().lower().endswith(".exe"):
                            event.accept()
                            return
                    event.ignore()
                    
                def dropEvent(self, event):
                    urls = event.mimeData().urls()
                    if urls:
                        file_path = urls[0].toLocalFile()
                        try:
                            from fit_automator import get_paths
                            import shutil
                            import os
                            ext_dir = get_paths()["fit_workspace"] / "external_custom_fit"
                            ext_dir.mkdir(parents=True, exist_ok=True)
                            dest_path = ext_dir / "fit.exe"
                            shutil.copy2(file_path, dest_path)
                            self.main_app.external_fit_tool_path = str(dest_path)
                            self.parent_dialog.done(3) # Retry with external
                        except Exception as e:
                            self.main_app.log_to_terminal(f"[ERROR] Failed to setup external FIT tool: {e}")
            
            drop_zone = ExternalFitDropZone(dialog, self)
            layout.addWidget(drop_zone)
        
        btn_retry.clicked.connect(lambda: dialog.done(1))
        btn_ignore.clicked.connect(lambda: dialog.done(2))
        btn_abort.clicked.connect(lambda: dialog.done(0))
        
        result = dialog.exec()
        
        if result == 1:
            self.last_error_choice = "retry"
        elif result == 2:
            self.last_error_choice = "ignore"
        elif result == 3:
            self.last_error_choice = "retry_with_external"
        else:
            self.last_error_choice = "abort"


if __name__ == "__main__":
    import ctypes
    # Tell Windows this is a separate app, not generic Python, so taskbar/titlebar icons work
    try:
        myappid = 'r1ailab.biostool.premium.1'
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except Exception:
        pass

    app = QApplication(sys.argv)

    # Set app-wide font
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    # Set global application window icon
    app_icon_path = get_resource_path(os.path.join("assets", "icon.ico"))
    if not os.path.exists(app_icon_path):
        app_icon_path = get_resource_path(os.path.join("assets", "R1AILAB.png"))
    if os.path.exists(app_icon_path):
        app.setWindowIcon(QIcon(app_icon_path))

    # ═══════════════════════════════════════════════════════════════════════
    # DUAL-LAYER SECURITY GATE
    # Layer 1: Valid Activation Key (GitHub verified + HWID locked)
    # Layer 2: R1 BIOS Programmer (FT232H hardware dongle)
    # At least ONE must be active — otherwise software is completely blocked.
    # ═══════════════════════════════════════════════════════════════════════
    from programmer_guard import is_programmer_connected
    from security_gate import SecurityGate, TRUST_NONE, TRUST_KEY_ONLY, TRUST_HW_ONLY, TRUST_FULL

    _security_gate = SecurityGate()

    # ── MODERN SPLASH SCREEN (Cyber Hexagon + Dynamic Circular Gauge) ────
    from splash_screen import ModernSplashScreen
    import time

    TOTAL_SPLASH_SEC = 3.0  # 3.0 seconds load duration

    splash = ModernSplashScreen(duration_ms=int(TOTAL_SPLASH_SEC * 1000), auto_timer=False)
    splash.start_animation()
    app.processEvents()

    # Phase 2: Check security gate
    splash.set_progress_val(28.0, "AUTHENTICATING SECURITY GATE...")
    app.processEvents()
    trust_level = _security_gate.check_and_unlock(parent_widget=splash)

    # Phase 3: Initialize main window in memory while splash advances (STRICTLY HIDDEN)
    splash.set_progress_val(40.0, "LOADING FIRMWARE ENGINES...")
    app.processEvents()
    window = BiosServiceTool()
    window.initialize_ui_window(show_now=False)
    app.processEvents()

    # All startup tasks finished. Do not hold the GUI thread to animate fake work.
    splash.set_progress_val(100.0, "SYSTEM READY")
    app.processEvents()
    splash.close()
    window.show()
    window.raise_()
    window.activateWindow()

    # ── Set initial programmer status ──
    _initial_connected = is_programmer_connected()
    window._programmer_connected = _initial_connected

    # ── Show startup status toast ──
    def _show_startup_status():
        window.update_programmer_status(_initial_connected)
        if trust_level == TRUST_FULL:
            msg = QMessageBox(window)
            msg.setWindowTitle("Security Status")
            msg.setText("Full Dual-Auth Active\n\n✅ License Key: Valid\n✅ R1 BIOS Programmer: Connected")
            msg.setIcon(QMessageBox.Icon.Information)
            msg.setStyleSheet(
                "QMessageBox { background-color: #171a1d; color: #00ff88; }"
                "QLabel { color: #00ff88; font-weight: bold; font-family: 'Segoe UI', sans-serif; }"
                "QPushButton { background-color: #252a2e; color: #00ff88; border: 1px solid #1f4a38; border-radius: 6px; padding: 6px 18px; font-weight: bold; }"
                "QPushButton:hover { background-color: #1c2e28; color: #ffffff; }"
            )
            QTimer.singleShot(2200, msg.accept)
            msg.exec()
        elif trust_level == TRUST_KEY_ONLY:
            msg = QMessageBox(window)
            msg.setWindowTitle("Security Status")
            msg.setText("License Key Active\n\n✅ License Key: Valid\n⚠️ R1 BIOS Programmer: Not Connected")
            msg.setIcon(QMessageBox.Icon.Information)
            msg.setStyleSheet(
                "QMessageBox { background-color: #171a1d; color: #4cd3e3; }"
                "QLabel { color: #4cd3e3; font-weight: bold; font-family: 'Segoe UI', sans-serif; }"
                "QPushButton { background-color: #252a2e; color: #4cd3e3; border: 1px solid #3c444d; border-radius: 6px; padding: 6px 18px; font-weight: bold; }"
                "QPushButton:hover { background-color: #2e353b; color: #ffffff; }"
            )
            QTimer.singleShot(2200, msg.accept)
            msg.exec()
        elif trust_level == TRUST_HW_ONLY:
            msg = QMessageBox(window)
            msg.setWindowTitle("Security Status")
            msg.setText("Hardware Dongle Active\n\n⚠️ License Key: Not Activated\n✅ R1 BIOS Programmer: Connected")
            msg.setIcon(QMessageBox.Icon.Information)
            msg.setStyleSheet(
                "QMessageBox { background-color: #171a1d; color: #fbbf24; }"
                "QLabel { color: #fbbf24; font-weight: bold; font-family: 'Segoe UI', sans-serif; }"
                "QPushButton { background-color: #252a2e; color: #fbbf24; border: 1px solid #5a451e; border-radius: 6px; padding: 6px 18px; font-weight: bold; }"
                "QPushButton:hover { background-color: #2e2619; color: #ffffff; }"
            )
            QTimer.singleShot(2200, msg.accept)
            msg.exec()

    QTimer.singleShot(400, _show_startup_status)

    # ── Start background security monitoring (every 10s) ────────────────────
    # If both programmer disconnects AND license is revoked → force close.
    _security_gate.start_monitoring(window, check_interval_ms=10000)

    # ── Also update programmer status indicator every 5s ────────────────────
    _prog_status_timer = QTimer()
    _prog_status_timer.setInterval(5000)
    def _update_prog_indicator():
        connected = is_programmer_connected()
        window.update_programmer_status(connected)
    _prog_status_timer.timeout.connect(_update_prog_indicator)
    _prog_status_timer.start()

    # ── Check for file path argument (Integration with R1 FLASH ULTRA) ──────
    if len(sys.argv) > 1:
        file_path = sys.argv[1]
        if os.path.exists(file_path):
            QTimer.singleShot(1000, lambda: window.load_bios_file(file_path))

    sys.exit(app.exec())





