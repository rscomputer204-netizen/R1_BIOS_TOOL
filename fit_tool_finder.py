"""Manual picker for installed Intel flash image tools; no firmware is passed to them."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from PySide6.QtCore import Qt, QSize, QSignalBlocker, Signal, Slot
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QFrame, QHeaderView,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
    QPushButton, QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from fit_decompile_session import DecompileSession, prepare_launch
from path_utils import get_app_root


def tool_roots():
    """Prefer the updatable library next to R1, not the working directory."""
    root = Path(get_app_root())
    bundled = Path(getattr(sys, "_MEIPASS", root / "_internal"))
    library = Path("external") / "FLASH System Tools"
    return tuple(dict.fromkeys((root / library, bundled / library, root / "ALL_FIT_TOOLS_UNZIPPED")))


# Hardware / CPU Generation metadata mapping by Major/Minor version
GENERATION_MAP = {
    18: "Intel Arrow Lake / Lunar Lake (CSME v18)",
    17: "Intel Meteor Lake / Arrow Lake (CSME v17)",
    16: "Intel 12th/13th/14th Gen (Alder Lake / Raptor Lake / Meteor Lake) (CSME v16)",
    15: "Intel 11th Gen Core (Tiger Lake / Rocket Lake) (CSME v15)",
    14: "Intel 10th Gen Core Desktop/Mobile (Comet Lake) (CSME v14)",
    13: "Intel 10th Gen Core Mobile (Ice Lake) (CSME v13)",
    12: "Intel 8th/9th Gen Core (Coffee Lake Refresh / Cannon Lake) (CSME v12)",
    11: "Intel 6th/7th/8th Gen Core (Skylake / Kaby Lake / Coffee Lake) (CSME v11)",
    10: "Intel 5th Gen Core (Broadwell / Wildcat Point) (ME v10)",
    9:  "Intel 4th Gen Core (Haswell / Shark Bay / Lynx Point) (ME v9)",
    8:  "Intel 3rd Gen Core (Ivy Bridge / Panther Point) (ME v8)",
    7:  "Intel 2nd Gen Core (Sandy Bridge / Cougar Point) (ME v7)",
    6:  "Intel 1st Gen Core (Nehalem / Westmere / Ibex Peak) (ME v6)",
    5:  "Intel Core 2 Duo / Centrino 2 (Cantiga / ICH9-ICH10) (ME v5)",
    4:  "Intel Core 2 Duo / Centrino (ICH8-ICH9) (ME v4)",
    3:  "Intel Core 2 Duo (ICH8/ICH9) (ME v3)",
    2:  "Intel Core 2 Duo (ICH7/ICH8) (ME v2)",
    1:  "Intel Core / Pentium M (ICH6/ICH7) (ME v1)",
}

TXE_GENERATION_MAP = {
    4: "Intel Gemini Lake (CSTXE v4)",
    3: "Intel Apollo Lake (CSTXE v3)",
    2: "Intel Braswell / Cherry Trail (CSTXE v2)",
    1: "Intel Bay Trail (CSTXE v1)",
}


_TOOL_NAMES = ("mfit.exe", "fit.exe", "fitc.exe", "ftoolc.exe")
_MFIT_BUILD = re.compile(r"mfit-\d+(?:\.\d+){1,3}\.exe", re.I)
_VERSION = r"\d{1,6}(?:\.\d{1,6}){0,3}"
_QUERY = re.compile(rf"(cstxe|txe|csme|me|mfit|fitc|fit|ftoolc)?\s*v?({_VERSION})?\.?", re.I)


def _load_metadata(path):
    try:
        if path.is_file() and not path.is_symlink():
            return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        pass
    return None


def _valid_executable(root, path):
    """Only allow known executable names one package below this library."""
    if path.name.lower() not in _TOOL_NAMES and not _MFIT_BUILD.fullmatch(path.name):
        return False
    try:
        return path.parent.parent == root and path.is_file() and path.resolve(strict=True) == path
    except (OSError, RuntimeError):
        return False


def _package_executable(root, folder, preferred):
    # Metadata is a hint, never a path to run. Discover new packages on every scan.
    try:
        if not folder.is_dir() or folder.resolve(strict=True) != folder:
            return None
        files = {p.name.lower(): p for p in folder.iterdir() if _valid_executable(root, p)}
    except (OSError, RuntimeError):
        return None
    for name in (str(preferred).lower(), *_TOOL_NAMES):
        if name in files:
            return files[name]
    return files[min(files)] if files else None


def _tool_record(folder, executable, meta):
    version = str(meta.get("version", "")).strip().lstrip("vV")
    if not re.fullmatch(_VERSION, version):
        match = re.search(rf"v({_VERSION})\b", folder.name, re.I)
        if not match:
            match = re.fullmatch(rf"mfit-({_VERSION})", executable.stem, re.I)
        version = match.group(1) if match else ""
    # 15.0 and 15.40 are different branches. Never strip zero components.
    parts = [int(part) for part in version.split(".")] if version else []
    txe = meta.get("is_txe") is True or "TXE" in folder.name.upper()
    generations = TXE_GENERATION_MAP if txe else GENERATION_MAP
    generation = generations.get(parts[0] if parts else None, "Intel platform")
    kind = "CSTXE" if txe else executable.stem.split("-")[0].upper()
    if not txe and "FITC" in folder.name.upper():
        kind = "FITC"
    return {
        "folder": folder.name,
        "path": str(folder),
        "exe": executable.name,
        "exe_path": str(executable),
        "ver": version,
        "ver_parts": parts,
        "type": str(meta.get("type") or kind),
        "generation": str(meta.get("generation") or generation),
        "is_txe": txe,
    }


def scan_and_index_tools(base_dir):
    """Read R1's registry or the original unzipped library, without running anything."""
    try:
        root = Path(base_dir).resolve(strict=True)
        folders = sorted(root.iterdir(), key=lambda path: path.name.casefold())
    except (OSError, RuntimeError):
        return []
    entries = _load_metadata(root / "fit_registry.json")
    registry = {}
    if isinstance(entries, list):
        registry = {
            entry["folder"]: entry for entry in entries
            if isinstance(entry, dict) and isinstance(entry.get("folder"), str)
        }
    tools = []
    for folder in folders:
        if not folder.is_dir() or folder.is_symlink():
            continue
        meta = registry.get(folder.name) or _load_metadata(folder / "fit_info.json")
        if not isinstance(meta, dict):
            meta = {}
        executable = _package_executable(root, folder, meta.get("executable"))
        if executable is not None:
            tools.append(_tool_record(folder, executable, meta))
    return tools


def _child_environment():
    # FIT includes its own Qt. Do not pass R1's PySide plugins or Python DLL paths.
    excluded = ("QT_", "QML", "PYSIDE", "PYTHON", "_PYI_", "_MEIPASS")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(excluded)}
    if os.name == "nt":
        windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        env["PATH"] = os.pathsep.join((str(windows / "System32"), str(windows)))
    return env


# Inline line icons: no extra resources to distribute with the picker.
_ICONS = {
    'save': 'M12 3v12 M7 10l5 5 5-5 M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
    'next': 'M4 12h16 M13 5l7 7-7 7',
    'chip': 'M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3 M9 19v3m6-3v3 M2 9h3m-3 6h3 M19 9h3m-3 6h3',
    'folder': 'M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 10h18',
    'refresh': 'M20 10a8 8 0 0 0-14-3L3 10 M3 4v6h6 M4 14a8 8 0 0 0 14 3l3-3 M21 20v-6h-6',
    'search': 'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0 M15 15l6 6',
    'filter': 'M3 6h18 M6 12h12 M10 18h4',
    'play': 'M7 4l13 8-13 8z',
    'clear': 'M6 6l12 12 M18 6L6 18',
}


def _icon(key, size=18, color='#adbed3'):
    edge = size * 2
    fill = color if key == 'play' else 'none'
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{edge}" height="{edge}" viewBox="0 0 24 24">'
           f'<path d="{_ICONS[key]}" fill="{fill}" stroke="{color}" stroke-width="1.8" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pixmap = QPixmap()
    pixmap.loadFromData(svg.encode(), 'SVG')
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def _label(name, text=''):
    label = QLabel()
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(text)
    return label


def _button(label, icon, callback=None, *, name='control', tip=''):
    button = QPushButton(label)
    button.setObjectName(name)
    button.setAutoDefault(False)
    button.setMinimumHeight(36)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setIcon(_icon(icon, color='#06272b' if name == 'run' else '#afc5d9'))
    button.setIconSize(QSize(17, 17))
    button.setAccessibleName(label or tip)
    button.setToolTip(tip)
    if callback is not None:
        button.clicked.connect(callback)
    return button


def _package_label(tool):
    # The table has a dedicated version column. Keep variants and revision tags.
    name = re.sub(r'^\d+[.]\s+', '', tool['folder'])
    if tool['ver']:
        name = re.sub(r'(?i)(?:^|\s)v' + re.escape(tool['ver']) + r'(?=\s|$)', '', name)
    return name.strip() or tool['type']


def _platform_label(generation):
    # Simplify only the known registry notation; keep custom descriptions intact.
    name = re.sub(r'\s+\((?:CSME|CSTXE|ME) v\d+\)$', '', generation)
    return name.removeprefix('Intel ') if name != generation else generation


class FITFinderApp(QMainWindow):
    # Worker threads only deliver data. All widget updates run on the Qt thread.
    output_changed = Signal(str, int, str, object)

    def __init__(self, parent=None, tools_dir=None):
        super().__init__(parent, Qt.WindowType.Window)
        self._custom_dir = Path(tools_dir) if tools_dir else None
        self.all_tools = []
        self.current_filtered_tools = []
        self.selected_tool = None
        self._matches = []
        self._next_run = 0
        self._runs = {}
        self.output_changed.connect(self._receive_output)
        self.setWindowTitle('FITC Picker — R1 BIOS Tool')
        self.setMinimumSize(690, 430)
        area = self.screen().availableGeometry()
        self.resize(min(970, area.width() - 24), min(640, area.height() - 48))
        self.setup_ui()
        self.apply_dark_theme()
        self.refresh_tools()
        self.search_input.setFocus()

    def setup_ui(self):
        panel = QWidget()
        panel.setObjectName('fitPicker')
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.fit_page = panel
        self.csme_page = None
        self.pages.addWidget(panel)
        main = QVBoxLayout(panel)
        main.setContentsMargins(22, 18, 22, 18)
        main.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(10)
        mark = _label('mark')
        mark.setPixmap(_icon('chip', 26, '#6fe4da').pixmap(26, 26))
        header.addWidget(mark)
        header.addWidget(_label('heading', 'FITC Picker'))
        self.badge_count = _label('count')
        header.addWidget(self.badge_count, 0, Qt.AlignVCenter)
        self.btn_csme = _button('CSME Picker', 'chip', self.show_csme, name='switchPicker',
                                tip='Browse local Intel ME and CSME firmware')
        header.addWidget(self.btn_csme)
        header.addStretch()
        self.btn_library = _button('Library', 'folder')
        self.btn_library.setMinimumWidth(124)
        self.library_menu = QMenu(self.btn_library)
        self.library_menu.setObjectName('fitMenu')
        self.browse_action = self.library_menu.addAction('Choose folder…')
        self.browse_action.triggered.connect(self.choose_directory)
        self.btn_default = self.library_menu.addAction('Use R1 library')
        self.btn_default.triggered.connect(self.use_default_library)
        self.btn_library.setMenu(self.library_menu)
        header.addWidget(self.btn_library)
        self.btn_refresh = _button('', 'refresh', self.refresh_tools, name='rescan', tip='Rescan library (F5)')
        self.btn_refresh.setFixedWidth(38)
        header.addWidget(self.btn_refresh)
        main.addLayout(header)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.search_input = QLineEdit()
        self.search_input.setObjectName('search')
        self.search_input.setMinimumHeight(40)
        self.search_input.setAccessibleName('Search FIT versions and packages')
        self.search_input.setPlaceholderText('Search version, package or platform')
        self.search_input.setToolTip('Search a version, e.g. 15.0.35.1951, or a tool family. Ctrl+F')
        self.search_input.addAction(_icon('search', 18), QLineEdit.ActionPosition.LeadingPosition)
        self.btn_clear = self.search_input.addAction(_icon('clear', 16), QLineEdit.ActionPosition.TrailingPosition)
        self.btn_clear.setToolTip('Clear search')
        self.btn_clear.triggered.connect(lambda: self.set_preset_search(''))
        self.search_input.textChanged.connect(self.on_search_changed)
        controls.addWidget(self.search_input, 1)
        self.btn_filter = _button('All tools', 'filter', tip='Quick version presets')
        self.btn_filter.setMinimumWidth(148)
        self.btn_filter.setMinimumHeight(40)
        self.preset_menu = QMenu(self.btn_filter)
        self.preset_menu.setObjectName('fitMenu')
        self.preset_menu.setMinimumWidth(168)
        self.presets = {}
        for label, query in (
            ('All tools', ''), ('CSME 16 / 18', '16/18'), ('CSME 15', '15'),
            ('CSME 14', '14'), ('CSME 13', '13'), ('CSME 12', '12'), ('CSME 11', '11'),
            ('ME 10', '10'), ('ME 9', '9'), ('ME 8', '8'), ('CSTXE', 'TXE'), ('MFIT', 'MFIT'),
        ):
            if query in ('16/18', '10', 'TXE'):
                self.preset_menu.addSeparator()
            action = self.preset_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda checked=False, value=query: self.set_preset_search(value))
            self.presets[query] = action
        self.btn_filter.setMenu(self.preset_menu)
        controls.addWidget(self.btn_filter)
        main.addLayout(controls)

        self.table = QTableWidget(0, 3)
        self.table.setObjectName('packages')
        self.table.setAccessibleName('Installed FIT packages')
        self.table.setHorizontalHeaderLabels(['Version', 'Package', 'Platform'])
        columns = self.table.horizontalHeader()
        columns.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        columns.setSectionResizeMode(0, QHeaderView.Fixed)
        columns.resizeSection(0, 144)
        columns.setSectionResizeMode(1, QHeaderView.Interactive)
        columns.resizeSection(1, 204)
        columns.setSectionResizeMode(2, QHeaderView.Stretch)
        columns.setMinimumSectionSize(110)
        columns.setHighlightSections(False)
        columns.setFixedHeight(35)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setTabKeyNavigation(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(37)
        self.table.setShowGrid(False)
        self.table.setMouseTracking(True)
        self.table.itemSelectionChanged.connect(self.on_table_selection_changed)
        self.table.itemDoubleClicked.connect(self.launch_row)
        main.addWidget(self.table, 1)

        self.empty_state = QFrame()
        self.empty_state.setObjectName('empty')
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setSpacing(7)
        empty_layout.addStretch()
        self.empty_title = _label('emptyTitle')
        self.empty_hint = _label('subtle')
        for line in (self.empty_title, self.empty_hint):
            line.setAlignment(Qt.AlignCenter)
            empty_layout.addWidget(line)
        empty_layout.addStretch()
        self.empty_state.hide()
        main.addWidget(self.empty_state, 1)

        self.hero_card = QFrame()
        self.hero_card.setObjectName('selection')
        footer = QHBoxLayout(self.hero_card)
        footer.setContentsMargins(15, 13, 14, 13)
        footer.setSpacing(10)
        details = QVBoxLayout()
        details.setSpacing(4)
        selected = QHBoxLayout()
        selected.setSpacing(9)
        self.hero_tool_name = _label('packageName')
        self.hero_tool_name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.match_status_badge = _label('match')
        selected.addWidget(self.hero_tool_name, 1)
        selected.addWidget(self.match_status_badge, 0, Qt.AlignVCenter)
        details.addLayout(selected)
        self.hero_details = _label('subtle')
        self.hero_path = _label('output')
        self.hero_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for line in (self.hero_details, self.hero_path):
            line.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            details.addWidget(line)
        footer.addLayout(details, 1)
        self.btn_hero_folder = _button(
            'Decompile folder', 'folder', self.open_decompile_folder, tip='Open decompile folder')
        self.btn_hero_folder.setEnabled(False)
        footer.addWidget(self.btn_hero_folder)
        self.btn_hero_launch = _button('Run', 'play', self.launch_current_tool, name='run')
        self.btn_hero_launch.setMinimumWidth(102)
        footer.addWidget(self.btn_hero_launch)
        main.addWidget(self.hero_card)

        self.find_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
        self.find_shortcut.activated.connect(self.focus_search)
        self.refresh_shortcut = QShortcut(QKeySequence('F5'), self)
        self.refresh_shortcut.activated.connect(self.refresh_current_page)

    def show_csme(self):
        if self.csme_page is None:
            from csme_picker import CSMEPicker
            handoff = getattr(self.parentWidget(), 'review_csme_selection', None)
            self.csme_page = CSMEPicker(self.pages, self.show_fit, handoff)
            self.pages.addWidget(self.csme_page)
        else:
            self.csme_page.refresh()
        self.pages.setCurrentWidget(self.csme_page)
        self.setWindowTitle('CSME Picker — R1 BIOS Tool')
        self.focus_search()

    def show_fit(self):
        self.pages.setCurrentWidget(self.fit_page)
        self.setWindowTitle('FITC Picker — R1 BIOS Tool')
        self.focus_search()

    def refresh_current_page(self):
        if self.csme_page is not None and self.pages.currentWidget() is self.csme_page:
            self.csme_page.refresh()
        else:
            self.refresh_tools()

    def focus_search(self):
        field = self.search_input if self.pages.currentWidget() is self.fit_page else self.csme_page.search_input
        field.setFocus()
        field.selectAll()

    def set_preset_search(self, text):
        self.search_input.setText(text)
        self._sync_presets()
        self.focus_search()

    def _sync_presets(self):
        value = self.search_input.text().strip().upper()
        for query, action in self.presets.items():
            action.setChecked(query == value)
        current = self.presets.get(value)
        self.btn_filter.setText(current.text() if current is not None else 'Presets')
        self.btn_filter.setAccessibleName('Preset: ' + self.btn_filter.text())
        self.btn_clear.setVisible(bool(self.search_input.text()))

    def on_search_changed(self, query):
        self._sync_presets()
        self._matches = self.match_tools(query.strip())
        self.current_filtered_tools = [item[1] for item in self._matches]
        with QSignalBlocker(self.table):
            self.table.clearSelection()
            self.populate_table(self._matches)
            self.table.scrollToTop()
        self.on_table_selection_changed()

    def match_tools(self, query):
        """Match version components, not the package index or a generation label."""
        if not query:
            return [(0, tool, "SELECTED FLASH IMAGE TOOL") for tool in self.all_tools]
        query = query.casefold().strip()
        if query == "16/18":
            return [
                (1, tool, "CSME 16 / 18") for tool in self.all_tools
                if tool["ver_parts"][:1] in ([16], [18]) and not tool["is_txe"]
            ]
        match = _QUERY.fullmatch(query)
        if not match or not any(match.groups()):
            terms = query.split()
            results = []
            for tool in self.all_tools:
                fields = (tool["folder"], tool["exe"], tool["type"], tool["generation"])
                haystack = " ".join(fields).casefold()
                if all(term in haystack for term in terms):
                    results.append((1, tool, "TEXT MATCH"))
            return results

        family, version = match.groups()
        parts = [int(n) for n in version.split(".")] if version else []
        results = []
        branch = []
        for tool in self.all_tools:
            actual = tool["ver_parts"]
            exe = tool["exe"].lower()
            if family in ("txe", "cstxe"):
                if not tool["is_txe"]:
                    continue
            elif family == "mfit":
                if not exe.startswith("mfit"):
                    continue
            elif family in ("fit", "fitc", "ftoolc"):
                if exe != family + ".exe" and tool["type"].casefold() != family:
                    continue
            elif tool["is_txe"]:
                continue
            elif family == "csme" and (not actual or actual[0] < 11):
                continue

            if not parts:
                results.append((1, tool, "TOOL FAMILY"))
            elif actual[:len(parts)] == parts:
                if len(parts) == 4:
                    results.append((3, tool, "EXACT VERSION"))
                else:
                    results.append((2, tool, "VERSION PREFIX"))
            elif len(parts) >= 3 and parts[:2] == actual[:2]:
                branch.append((1, tool, "SAME BRANCH ONLY"))
        # Only show alternatives within the same major.minor when no version matches.
        return sorted(results or branch, key=lambda row: row[1]["ver_parts"], reverse=True)

    def populate_table(self, scored_results):
        shown = len(scored_results)
        total = len(self.all_tools)
        count = '1 tool' if total == 1 else f'{total} tools'
        self.badge_count.setText(f'{shown} of {total}' if self.search_input.text().strip() else count)
        self.table.setRowCount(shown)
        self.empty_state.setVisible(not shown)
        self.table.setVisible(bool(shown))
        self.hero_card.setVisible(bool(shown))
        if not shown:
            self.empty_title.setText('No matching tools' if total else 'No tools found')
            self.empty_hint.setText('Try a shorter version or clear the search.' if total else
                                    'Choose a trusted folder in Library, then rescan.')
            return
        for row, (_, tool, _reason) in enumerate(scored_results):
            version = QTableWidgetItem(tool['ver'] or '—')
            font = version.font()
            font.setBold(True)
            version.setFont(font)
            version.setToolTip(tool['type'] + '  ·  ' + tool['exe'])
            name = QTableWidgetItem(_package_label(tool))
            name.setToolTip(tool['exe_path'])
            generation = QTableWidgetItem(_platform_label(tool['generation']))
            generation.setToolTip(tool['generation'])
            generation.setForeground(QColor('#b2c6d9'))
            for column, item in enumerate((version, name, generation)):
                self.table.setItem(row, column, item)
        self.table.setCurrentCell(0, 0)
        self.table.selectRow(0)

    def on_table_selection_changed(self):
        items = self.table.selectedItems()
        row = items[0].row() if items else -1
        selected = self._matches[row] if 0 <= row < len(self._matches) else None
        self.update_hero_card(selected)

    def update_hero_card(self, match):
        self.selected_tool = match[1] if match else None
        self.btn_hero_launch.setEnabled(bool(match))
        self.btn_hero_folder.setEnabled(False)
        self.match_status_badge.hide()
        self.hero_path.hide()
        self.hero_path.clear()
        self.hero_details.hide()
        self.match_status_badge.clear()
        if not match:
            self.hero_tool_name.setText('Select a tool')
            for item in (self.hero_tool_name, self.hero_path, self.btn_hero_folder, self.btn_hero_launch):
                item.setToolTip('')
            return
        _, tool, reason = match
        self.hero_tool_name.setText(tool['folder'])
        self.hero_tool_name.setToolTip(tool['exe_path'])
        self.btn_hero_launch.setToolTip(
            f"Run {tool['exe']} or double-click the selected row.\n"
            'Drop a BIOS backup into FIT and keep R1 open until the output is saved.'
        )
        warning = reason == 'SAME BRANCH ONLY'
        if warning or reason == 'EXACT VERSION':
            self.match_status_badge.setText(reason)
            self.match_status_badge.setProperty('warning', warning)
            self.match_status_badge.style().unpolish(self.match_status_badge)
            self.match_status_badge.style().polish(self.match_status_badge)
            self.match_status_badge.show()
        self.hero_details.setText('No exact build. Verify the version.' if warning else tool['exe'])
        self.hero_details.setToolTip(tool['generation'] + '  ·  ' + tool['exe'])
        self.hero_details.setStyleSheet('color: #ffc78d;' if warning else '')
        self._show_decompile_location()

    def launch_row(self, item):
        if item is not None and 0 <= item.row() < len(self._matches):
            self.table.selectRow(item.row())
            self.launch_current_tool()

    def _selected_executable(self):
        if self.selected_tool is None:
            return None
        path = Path(self.selected_tool["exe_path"])
        if _valid_executable(self.tools_dir, path):
            return path
        self.table.clearSelection()
        QMessageBox.warning(self, "FITC Picker", "The selected tool is unavailable. Re-scan the directory.")
        return None

    def _show_decompile_location(self):
        if not self.selected_tool:
            return
        key = self.selected_tool["exe_path"]
        hint = 'Run FIT and drop a backup into it. Keep R1 open until the output is saved.'
        run, status, directory = self._runs.get(key, (0, hint, None))
        if directory is not None and not self._output_exists(directory):
            status = 'Saved folder no longer available.'
            directory = None
            self._runs[key] = (run, status, None)
        available = directory is not None
        location = str(directory) if available else status
        self.hero_path.setText(location)
        self.hero_path.setToolTip(location)
        self.hero_path.setStyleSheet('color: #67e5cf;' if available else '')
        self.hero_path.setVisible(bool(run))
        branch_only = self.match_status_badge.property('warning') and not self.match_status_badge.isHidden()
        self.hero_details.setVisible(not run or bool(branch_only))
        self.btn_hero_folder.setEnabled(available)
        self.btn_hero_folder.setToolTip(location)

    @staticmethod
    def _output_exists(directory):
        try:
            return directory.is_dir() and directory.resolve(strict=True) == directory
        except (OSError, RuntimeError):
            return False

    @Slot(str, int, str, object)
    def _receive_output(self, key, run, status, directory):
        # Never let a late event from an older launch replace this tool's latest path.
        if self._runs.get(key, (None,))[0] != run:
            return
        self._runs[key] = (run, status, directory)
        if self.selected_tool and self.selected_tool["exe_path"] == key:
            self._show_decompile_location()

    def launch_current_tool(self):
        path = self._selected_executable()
        if path is None:
            return
        key = self.selected_tool["exe_path"]
        self._next_run += 1
        run = self._next_run
        self._runs[key] = (run, "Starting FIT...", None)
        self._show_decompile_location()

        def report(message, directory):
            try:
                self.output_changed.emit(key, run, message, directory)
            except RuntimeError:
                # R1 can close while the external app is still running.
                pass

        working_exe = None
        try:
            working_exe = prepare_launch(path)
            session = DecompileSession(path, working_exe, report)
            process = subprocess.Popen(
                [str(working_exe)], cwd=str(working_exe.parent), env=_child_environment()
            )
        except (OSError, RuntimeError) as exc:
            if working_exe is not None:
                shutil.rmtree(working_exe.parent, ignore_errors=True)
            report("Launch failed. No output folder.", None)
            QMessageBox.critical(self, "Launch failed", f"Could not open {path}:\n{exc}")
            return
        report("Drop a backup into FIT. Keep R1 open until saved.", None)
        try:
            session.start(process)
        except RuntimeError:
            report(f"Cannot monitor FIT. Temporary workspace: {session.work}", None)

    def open_decompile_folder(self):
        if not self.selected_tool:
            return
        key = self.selected_tool["exe_path"]
        _, _, directory = self._runs.get(key, (0, "", None))
        if directory is None or not self._output_exists(directory):
            self._show_decompile_location()
            return
        try:
            os.startfile(str(directory))
        except OSError as exc:
            QMessageBox.warning(self, "Folder unavailable", str(exc))

    def choose_directory(self):
        directory = QFileDialog.getExistingDirectory(
            self, "Select a trusted FIT tools library", str(self.tools_dir)
        )
        if directory:
            self._custom_dir = Path(directory)
            self.refresh_tools()

    def use_default_library(self):
        self._custom_dir = None
        self.refresh_tools()

    def refresh_tools(self):
        roots = (self._custom_dir,) if self._custom_dir else tool_roots()
        self.tools_dir = roots[0]
        self.all_tools = []
        for root in roots:
            tools = scan_and_index_tools(root)
            if tools:
                self.tools_dir = root.resolve()
                self.all_tools = tools
                break
        self.btn_default.setVisible(self._custom_dir is not None)
        self.btn_library.setToolTip(str(self.tools_dir))
        self.btn_library.setText('Library' if self._custom_dir is None else 'Custom library')
        self.btn_library.setAccessibleName(self.btn_library.text())
        self.on_search_changed(self.search_input.text())

    def apply_dark_theme(self):
        self.setStyleSheet("""
            QWidget#fitPicker { background: #0c121b; }
            QWidget#fitPicker QWidget { font-family: 'Segoe UI'; font-size: 13px; }
            QWidget#fitPicker QLabel { background: transparent; border: none; color: #dce9f7; }
            QWidget#fitPicker QLabel#heading { font-size: 21px; font-weight: bold; color: #f2f7fc; }
            QWidget#fitPicker QLabel#count {
                padding: 4px 9px; border-radius: 6px; background: #172536; color: #adcadf; font-size: 12px;
            }
            QWidget#fitPicker QLineEdit#search {
                background: #101b29; border: 1px solid #31465c; border-radius: 8px;
                color: #edf6fc; padding: 2px 8px; selection-background-color: #22586c;
            }
            QWidget#fitPicker QLineEdit#search:focus { border-color: #438894; }
            QWidget#fitPicker QPushButton {
                background: #172334; color: #d0e1ee; border: 1px solid #304358;
                margin: 0; border-radius: 7px; padding: 4px 11px; font-weight: 600; text-align: center;
            }
            QWidget#fitPicker QPushButton:hover, QWidget#fitPicker QPushButton:focus {
                background: #203448; border-color: #50849c;
            }
            QWidget#fitPicker QPushButton:pressed { background: #25465b; }
            QWidget#fitPicker QPushButton#rescan { padding: 0; }
            QWidget#fitPicker QPushButton#switchPicker {
                background: #14353e; border-color: #27606a; color: #82e8de; padding: 4px 12px;
            }
            QWidget#fitPicker QPushButton#switchPicker:hover { background: #1a4851; }
            QWidget#fitPicker QPushButton:disabled { background: #131e2c; border-color: #26384b; color: #8199ae; }
            QWidget#fitPicker QPushButton::menu-indicator { subcontrol-position: right center; right: 8px; }
            QWidget#fitPicker QPushButton::menu-indicator:open { subcontrol-position: right center; }
            QWidget#fitPicker QPushButton:has-menu { padding-right: 26px; }
            QWidget#fitPicker QPushButton#run {
                background: #64e2d4; border: 1px solid #86eddf; color: #06272b; font-weight: bold;
            }
            QWidget#fitPicker QPushButton#run:hover { background: #8cf2e6; }
            QWidget#fitPicker QPushButton#run:pressed { background: #43c5bd; }
            QWidget#fitPicker QPushButton#run:disabled { color: #7f96ac; background: #1a2b3d; border-color: #2b3c4e; }
            QMenu#fitMenu {
                color: #dcebf7; background: #142132; border: 1px solid #345068;
                padding: 5px; font-family: 'Segoe UI'; font-size: 13px;
            }
            QMenu#fitMenu::item { padding: 6px 19px 6px 24px; border-radius: 4px; }
            QMenu#fitMenu::item:selected { background: #1e4254; color: #95f6f0; }
            QMenu#fitMenu::separator { background: #2d4258; height: 1px; margin: 4px; }
            QTableWidget#packages, QFrame#empty {
                background: #101a27; color: #e7eff6; border: 1px solid #283a50;
                border-radius: 9px; outline: none; selection-background-color: #16404e;
                selection-color: #f3fbff;
            }
            QTableWidget#packages::item { padding: 0 12px; border: none; border-bottom: 1px solid #1c2a3a; }
            QTableWidget#packages::item:hover { background: #182c3d; }
            QTableWidget#packages::item:selected { color: #edfcff; background: #17404e; border-bottom: 1px solid #255468; }
            QTableWidget#packages QHeaderView { background: #19293b; }
            QTableWidget#packages QHeaderView::section {
                background: #19293b; color: #b7cede; padding: 0 12px; border: none;
                border-bottom: 1px solid #2c4259; font-weight: 600; font-size: 12px;
            }
            QTableWidget#packages QScrollBar:vertical { background: #101a27; width: 10px; margin: 3px 1px; }
            QTableWidget#packages QScrollBar::handle:vertical { background: #415974; min-height: 25px; border-radius: 4px; }
            QTableWidget#packages QScrollBar::handle:vertical:hover { background: #6598af; }
            QTableWidget#packages QScrollBar::add-line:vertical, QTableWidget#packages QScrollBar::sub-line:vertical {
                height: 0; border: none; background: none;
            }
            QTableWidget#packages QScrollBar::sub-page:vertical, QTableWidget#packages QScrollBar::add-page:vertical { background: none; }
            QFrame#selection { background: #131f2e; border: 1px solid #2a4157; border-radius: 10px; }
            QWidget#fitPicker QLabel#packageName, QWidget#fitPicker QLabel#emptyTitle {
                font-size: 16px; font-weight: bold; color: #f0f7fc;
            }
            QWidget#fitPicker QLabel#subtle, QWidget#fitPicker QLabel#output { color: #a6bfd1; font-size: 12px; }
            QWidget#fitPicker QLabel#match {
                color: #8aecde; background: #12383d; padding: 4px 8px; font-size: 10px; font-weight: bold; border-radius: 5px;
            }
            QWidget#fitPicker QLabel#match[warning="true"] { color: #ffd098; background: #3c2d21; }
        """)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = FITFinderApp()
    window.show()
    sys.exit(app.exec())
