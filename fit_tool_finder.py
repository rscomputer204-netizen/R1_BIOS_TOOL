"""Manual picker for installed Intel flash image tools; no firmware is passed to them."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from PySide6.QtCore import Qt, QSignalBlocker, Signal, Slot
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QFrame, QHeaderView,
    QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton,
    QSizePolicy, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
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
        self.setWindowTitle("FITC Picker  |  Intel Flash Image Tool (FIT, FITC & MFIT)")
        self.setMinimumSize(900, 570)
        area = self.screen().availableGeometry()
        self.resize(min(1120, area.width() - 24), min(780, area.height() - 48))
        self.setup_ui()
        self.apply_dark_theme()
        self.refresh_tools()
        self.search_input.setFocus()

    def setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(18, 16, 18, 16)
        main_layout.setSpacing(12)
        
        # --- HEADER SECTION ---
        header_layout = QHBoxLayout()
        header_title_layout = QVBoxLayout()
        
        title_label = QLabel("INTEL FLASH IMAGE TOOL FINDER")
        title_label.setObjectName("headerTitle")
        
        sub_title = QLabel("Run a tool, then drop your backup into FIT. Keep R1 open until the output is saved.")
        sub_title.setObjectName("headerSub")
        
        header_title_layout.addWidget(title_label)
        header_title_layout.addWidget(sub_title)
        header_layout.addLayout(header_title_layout)
        header_layout.addStretch()
        
        # Total tools badge
        self.badge_count = QLabel(f"TOTAL TOOLS: {len(self.all_tools)}")
        self.badge_count.setObjectName("badgeCount")
        header_layout.addWidget(self.badge_count)
        
        main_layout.addLayout(header_layout)
        
        # --- SEARCH & QUICK FILTER BAR ---
        search_frame = QFrame()
        search_frame.setObjectName("searchFrame")
        search_layout = QVBoxLayout(search_frame)
        search_layout.setContentsMargins(14, 12, 14, 12)
        search_layout.setSpacing(10)
        
        # Search Box
        search_row = QHBoxLayout()
        search_icon_label = QLabel("SEARCH BIOS / ME VERSION:")
        search_icon_label.setObjectName("searchLabel")
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Type BIOS or ME version (e.g., 16.1.42.2872, 12.0.40, 11.8.50, 8.1, 15.0, TXE 3)...")
        self.search_input.setObjectName("searchInput")
        self.search_input.textChanged.connect(self.on_search_changed)
        
        self.btn_clear = QPushButton("CLEAR")
        self.btn_clear.setObjectName("btnClear")
        self.btn_clear.clicked.connect(lambda: self.set_preset_search(""))
        
        search_row.addWidget(search_icon_label)
        search_row.addWidget(self.search_input, 1)
        search_row.addWidget(self.btn_clear)
        search_layout.addLayout(search_row)
        
        # Filter Chips
        chips_row = QHBoxLayout()
        chips_row.setSpacing(6)
        chips_label = QLabel("Quick Presets:")
        chips_label.setStyleSheet("color: #7b8ea5; font-size: 11px; font-weight: bold;")
        chips_row.addWidget(chips_label)
        
        presets = [
            ("ALL", ""),
            ("CSME 16/18", "16/18"),
            ("CSME 15", "15"),
            ("CSME 14", "14"),
            ("CSME 13", "13"),
            ("CSME 12", "12"),
            ("CSME 11", "11"),
            ("ME 10", "10"),
            ("ME 9", "9"),
            ("ME 8", "8"),
            ("CSTXE", "TXE"),
            ("MFIT", "MFIT"),
        ]
        
        self.presets = {}
        for name, query in presets:
            btn = QPushButton(name)
            btn.setObjectName("chipBtn")
            btn.clicked.connect(lambda checked=False, q=query: self.set_preset_search(q))
            self.presets[query] = btn
            btn.setCheckable(True)
            chips_row.addWidget(btn)
            
        chips_row.addStretch()
        search_layout.addLayout(chips_row)
        
        main_layout.addWidget(search_frame)
        
        # --- SELECTED PACKAGE ---
        self.hero_card = QFrame()
        self.hero_card.setObjectName("heroCard")
        hero_layout = QVBoxLayout(self.hero_card)
        hero_layout.setContentsMargins(16, 14, 16, 14)
        hero_layout.setSpacing(8)
        
        hero_top_row = QHBoxLayout()
        self.match_status_badge = QLabel("READY - SELECT OR TYPE VERSION")
        self.match_status_badge.setObjectName("matchBadge")
        
        self.match_score_label = QLabel("")
        self.match_score_label.setStyleSheet("color: #8da4be; font-size: 11px;")
        
        hero_top_row.addWidget(self.match_status_badge)
        hero_top_row.addWidget(self.match_score_label)
        hero_top_row.addStretch()
        hero_layout.addLayout(hero_top_row)
        
        hero_mid_row = QHBoxLayout()
        hero_info_layout = QVBoxLayout()
        
        self.hero_tool_name = QLabel("No Tool Selected")
        self.hero_tool_name.setObjectName("heroToolName")
        
        self.hero_details = QLabel("Select any tool from the table or search by version above.")
        self.hero_details.setObjectName("heroDetails")
        
        self.hero_path = QLabel("")
        self.hero_path.setObjectName("heroPath")
        self.hero_path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for label in (self.hero_tool_name, self.hero_details, self.hero_path):
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            label.setTextFormat(Qt.PlainText)
        
        hero_info_layout.addWidget(self.hero_tool_name)
        hero_info_layout.addWidget(self.hero_details)
        hero_info_layout.addWidget(self.hero_path)
        hero_mid_row.addLayout(hero_info_layout, 1)
        
        # Hero Action Buttons
        hero_actions_layout = QVBoxLayout()
        hero_actions_layout.setSpacing(8)
        
        self.btn_hero_launch = QPushButton("RUN FLASH IMAGE TOOL")
        self.btn_hero_launch.setObjectName("btnHeroLaunch")
        self.btn_hero_launch.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_hero_launch.clicked.connect(self.launch_current_tool)
        
        self.btn_hero_folder = QPushButton("OPEN DECOMPILE FOLDER")
        self.btn_hero_folder.setObjectName("btnHeroFolder")
        self.btn_hero_folder.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_hero_folder.setEnabled(False)
        self.btn_hero_folder.clicked.connect(self.open_decompile_folder)
        
        hero_actions_layout.addWidget(self.btn_hero_launch)
        hero_actions_layout.addWidget(self.btn_hero_folder)
        hero_mid_row.addLayout(hero_actions_layout)
        
        hero_layout.addLayout(hero_mid_row)
        main_layout.addWidget(self.hero_card)
        
        # --- TOOLS LIST / TABLE ---
        table_header_layout = QHBoxLayout()
        self.table_title = QLabel("AVAILABLE FIT / MFIT PACKAGES")
        self.table_title.setObjectName("sectionTitle")
        table_header_layout.addWidget(self.table_title)
        table_header_layout.addStretch()
        
        self.lbl_table_hint = QLabel("Double-click a row to launch the selected tool")
        self.lbl_table_hint.setStyleSheet("color: #00d2ff; font-size: 11px;")
        table_header_layout.addWidget(self.lbl_table_hint)
        main_layout.addLayout(table_header_layout)
        
        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels([
            "#", "Tool Package Name", "Tool Type", "ME / CSME Version", "Target Hardware / Generation", "Executable"
        ])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(31)
        self.table.setShowGrid(False)
        self.table.itemSelectionChanged.connect(self.on_table_selection_changed)
        self.table.itemDoubleClicked.connect(self.launch_row)
        
        main_layout.addWidget(self.table, 1)
        
        # --- BOTTOM STATUS BAR ---
        status_layout = QHBoxLayout()
        self.status_bar_label = QLabel()
        self.status_bar_label.setObjectName("statusLabel")
        self.status_bar_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status_bar_label.setTextFormat(Qt.PlainText)
        status_layout.addWidget(self.status_bar_label, 1)

        self.btn_default = QPushButton("USE R1 LIBRARY")
        self.btn_default.setObjectName("btnRefresh")
        self.btn_default.clicked.connect(self.use_default_library)
        status_layout.addWidget(self.btn_default)

        btn_browse = QPushButton("CHOOSE DIRECTORY...")
        btn_browse.setObjectName("btnRefresh")
        btn_browse.setToolTip("Choose a trusted local library containing one folder per tool")
        btn_browse.clicked.connect(self.choose_directory)
        status_layout.addWidget(btn_browse)
        
        btn_refresh = QPushButton("RE-SCAN DIRECTORY")
        btn_refresh.setObjectName("btnRefresh")
        btn_refresh.clicked.connect(self.refresh_tools)
        status_layout.addWidget(btn_refresh)
        
        main_layout.addLayout(status_layout)

    def set_preset_search(self, text):
        self.search_input.setText(text)
        self._sync_presets()
        self.search_input.setFocus()

    def _sync_presets(self):
        value = self.search_input.text().strip().upper()
        for query, button in self.presets.items():
            button.setChecked(query == value)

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
        self.table.setRowCount(len(scored_results))
        self.table_title.setText(f"MATCHING FIT / MFIT PACKAGES ({len(scored_results)})")
        
        for row, (score, tool, reason) in enumerate(scored_results):
            # Column 0: Index
            idx_item = QTableWidgetItem(f"{row+1:03d}")
            idx_item.setTextAlignment(Qt.AlignCenter)
            
            # Column 1: Folder / Package Name
            name_item = QTableWidgetItem(tool["folder"])
            name_item.setToolTip(tool["exe_path"])
            
            # Column 2: Tool Type
            type_item = QTableWidgetItem(tool["type"])
            type_item.setTextAlignment(Qt.AlignCenter)
            
            # Column 3: ME Version
            ver_text = f"v{tool['ver']}" if tool['ver'] else "-"
            ver_item = QTableWidgetItem(ver_text)
            ver_item.setTextAlignment(Qt.AlignCenter)
            
            # Column 4: Hardware Generation
            gen_item = QTableWidgetItem(tool["generation"])
            gen_item.setToolTip(tool["generation"])
            
            # Column 5: Executable
            exe_item = QTableWidgetItem(tool["exe"])
            exe_item.setTextAlignment(Qt.AlignCenter)
            exe_item.setForeground(QColor("#00d2ff"))

            self.table.setItem(row, 0, idx_item)
            self.table.setItem(row, 1, name_item)
            self.table.setItem(row, 2, type_item)
            self.table.setItem(row, 3, ver_item)
            self.table.setItem(row, 4, gen_item)
            self.table.setItem(row, 5, exe_item)
            
        if scored_results:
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
        self.match_score_label.clear()
        if not match:
            self.match_status_badge.setText("NO SELECTION")
            self.match_status_badge.setStyleSheet("background: #392d1c; color: #ffd08a;")
            if not self.all_tools:
                title = "No FIT tools found"
                help_text = "Choose a trusted tools directory with one subfolder per package, then re-scan."
            elif not self._matches:
                title = "No matching tool"
                help_text = "Try a shorter version such as 15.0, or clear the search."
            else:
                title = "Select a tool"
                help_text = "Click a package to see its details."
            self.hero_tool_name.setText(title)
            self.hero_details.setText(help_text)
            self.hero_path.clear()
            self.btn_hero_folder.setToolTip("")
            for label in (self.hero_tool_name, self.hero_details, self.hero_path):
                label.setToolTip("")
            self.btn_hero_launch.setText("RUN TOOL")
            return

        _, tool, reason = match
        self.match_status_badge.setText(reason)
        if reason == "SAME BRANCH ONLY":
            self.match_status_badge.setStyleSheet("background: #392d1c; color: #ffd08a;")
            self.match_score_label.setText("No exact build installed. Check the tool version before launching.")
        else:
            self.match_status_badge.setStyleSheet("background: #1e293b; color: #00d2ff; font-weight: bold;")
        self.hero_tool_name.setText(tool["folder"])
        version = "v" + tool["ver"] if tool["ver"] else "Not listed"
        self.hero_details.setText(
            f"Type: {tool['type']}  |  Version: {version}  |  Generation: {tool['generation']}"
        )
        self._show_decompile_location()
        for label in (self.hero_tool_name, self.hero_details):
            label.setToolTip(label.text())
        self.btn_hero_launch.setText(f"RUN {tool['exe']}")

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
        hint = "Run the tool and drop a BIOS backup into FIT."
        run, status, directory = self._runs.get(key, (0, hint, None))
        if directory is not None and not self._output_exists(directory):
            status = "The saved folder is no longer available."
            directory = None
            self._runs[key] = (run, status, None)
        available = directory is not None
        location = f"Decompile Location: {directory if available else status}"
        self.hero_path.setText(location)
        self.hero_path.setToolTip(location)
        self.hero_path.setStyleSheet("color: #50e5ca;" if available else "")
        self.btn_hero_folder.setEnabled(available)
        self.btn_hero_folder.setToolTip(str(directory) if available else status)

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
        report("Waiting for a backup in FIT...", None)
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
        count = len(self.all_tools)
        self.badge_count.setText(f"TOTAL TOOLS: {count}")
        self.presets[""].setText(f"ALL ({count})")
        self.btn_default.setVisible(self._custom_dir is not None)
        self.status_bar_label.setText(f"Directory: {self.tools_dir}")
        self.status_bar_label.setToolTip(str(self.tools_dir))
        self.on_search_changed(self.search_input.text())

    def apply_dark_theme(self):
        self.setStyleSheet("""
            QMainWindow {
                background-color: #0b111b;
            }
            QWidget {
                color: #e2e8f0;
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            }
            QPushButton {
                margin: 0;
                text-align: center;
            }
            #headerTitle {
                color: #00d2ff;
                font-size: 20px;
                font-weight: 800;
                letter-spacing: 1px;
            }
            #headerSub {
                color: #8da4be;
                font-size: 12px;
            }
            #badgeCount {
                background-color: #162438;
                color: #00d2ff;
                border: 1px solid #1e3a5f;
                border-radius: 6px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: 700;
            }
            #searchFrame {
                background-color: #111a28;
                border: 1px solid #1f2f45;
                border-radius: 8px;
            }
            #searchLabel {
                color: #00d2ff;
                font-size: 12px;
                font-weight: 700;
            }
            #searchInput {
                background-color: #0a0f18;
                border: 1px solid #243b5a;
                border-radius: 6px;
                color: #ffffff;
                padding: 8px 12px;
                font-size: 13px;
            }
            #searchInput:focus {
                border: 1px solid #00d2ff;
            }
            #btnClear {
                background-color: #1f2b3e;
                color: #a0aec0;
                border: 1px solid #2d3f58;
                border-radius: 6px;
                padding: 8px 14px;
                font-size: 11px;
                font-weight: 700;
            }
            #btnClear:hover {
                background-color: #2d3f58;
                color: #ffffff;
            }
            #chipBtn {
                background-color: #162234;
                color: #a0c0e0;
                border: 1px solid #223550;
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 11px;
                font-weight: 600;
            }
            #chipBtn:checked {
                background-color: #15374b;
                color: #4de1ff;
                border: 1px solid #188ba6;
            }
            #chipBtn:hover {
                background-color: #00d2ff;
                color: #041208;
                font-weight: bold;
            }
            #heroCard {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #121d2d, stop:1 #0c1421);
                border: 1px solid #1e3656;
                border-left: 4px solid #00d2ff;
                border-radius: 8px;
            }
            #matchBadge {
                border-radius: 4px;
                padding: 3px 10px;
                font-size: 11px;
            }
            #heroToolName {
                color: #ffffff;
                font-size: 18px;
                font-weight: 800;
            }
            #heroDetails {
                color: #a0c2de;
                font-size: 12px;
            }
            #heroPath {
                color: #8ca5c2;
                font-size: 11px;
                font-family: Consolas, monospace;
            }
            #btnHeroLaunch {
                background-color: #00d2ff;
                color: #021422;
                border: none;
                border-radius: 6px;
                padding: 10px 20px;
                font-size: 13px;
                font-weight: 800;
                letter-spacing: 0.5px;
            }
            #btnHeroLaunch:hover {
                background-color: #33dcff;
            }
            #btnHeroLaunch:disabled {
                background-color: #243548;
                color: #62758d;
            }
            #btnHeroFolder {
                background-color: #19273a;
                color: #e2e8f0;
                border: 1px solid #2b4263;
                border-radius: 6px;
                padding: 8px 16px;
                font-size: 12px;
                font-weight: 700;
            }
            #btnHeroFolder:hover {
                background-color: #243852;
                color: #ffffff;
            }
            #btnHeroFolder:disabled {
                color: #62758d;
                border-color: #283444;
            }
            #sectionTitle {
                color: #00d2ff;
                font-size: 13px;
                font-weight: 800;
                letter-spacing: 0.5px;
            }
            QTableWidget {
                background-color: #0e1623;
                border: 1px solid #1a283c;
                border-radius: 6px;
                gridline-color: transparent;
                selection-background-color: #1b3558;
                selection-color: #00d2ff;
                font-size: 12px;
            }
            QTableWidget::item {
                padding: 6px;
                border-bottom: 1px solid #142031;
            }
            QTableWidget::item:selected {
                background-color: #183354;
                color: #ffffff;
            }
            QHeaderView::section {
                background-color: #131e2e;
                font-family: 'Segoe UI', sans-serif;
                color: #8da4be;
                padding: 8px;
                font-weight: 700;
                font-size: 11px;
                border: none;
                border-bottom: 1px solid #1e324c;
            }
            #statusLabel {
                color: #8ca5c2;
                font-size: 11px;
            }
            #btnRefresh {
                background-color: transparent;
                color: #7b94b0;
                border: 1px solid #203148;
                border-radius: 4px;
                padding: 4px 10px;
                font-size: 11px;
            }
            #btnRefresh:hover {
                background-color: #1a283c;
                color: #ffffff;
            }
            QScrollBar:vertical {
                background: #0e1623;
                width: 10px;
                margin: 0px;
            }
            QScrollBar::handle:vertical {
                background: #243852;
                min-height: 20px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical:hover {
                background: #00d2ff;
            }
        """)

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = FITFinderApp()
    window.show()
    sys.exit(app.exec())
