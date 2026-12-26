"""Offline checks for the manual R1 FITC Picker. No Intel tool or BIOS is opened."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget

import fit_tool_finder as finder


class FITCPickerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="fit_picker_")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.library = self.root / "FLASH System Tools"
        self.library.mkdir()
        process = patch.object(finder.subprocess, "Popen")
        self.launch = process.start()
        self.addCleanup(process.stop)

    def package(self, folder, exe="fit.exe", library=None):
        directory = (library or self.library) / folder
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / exe
        path.touch()
        return path

    def picker(self, parent=None):
        window = finder.FITFinderApp(parent=parent, tools_dir=self.library)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        return window

    def test_version_components_exact_and_branch(self):
        self.package("001. FIT v15.40.10.2268")
        self.package("002. FIT v15.0.35.1951")
        self.package("003. FIT v15.0.30.1716")
        self.package("015. FIT v11.8.50.1234")
        window = self.picker()
        window.presets["15"].click()
        self.assertEqual(window.table.rowCount(), 3)
        window.search_input.setText("15.0")
        self.assertEqual(window.table.rowCount(), 2)
        window.search_input.setText("CSME v15.0.35.1951")
        self.assertEqual(window.table.rowCount(), 1)
        self.assertEqual(window.selected_tool["ver_parts"], [15, 0, 35, 1951])
        self.assertEqual(window.match_status_badge.text(), "EXACT VERSION")
        window.search_input.setText("15.0.56.2834")
        self.assertEqual(window.table.rowCount(), 2)
        self.assertIn("SAME BRANCH", window.match_status_badge.text())
        window.search_input.setText("15.7.0.1100")
        self.assertIsNone(window.selected_tool)
        self.assertFalse(window.btn_hero_folder.isEnabled())
        self.assertFalse(window.btn_hero_launch.isEnabled())
        self.launch.assert_not_called()

    def test_mfit_build_txe_and_me_filters(self):
        self.package("001. ME System Tools v3 r2", "ftoolc.exe")
        self.package("002. CSTXE System Tools v3 r12")
        self.package("003. CSME System Tools v16.1 r0", "mfit.exe")
        self.package("004. MFIT v18.0.10.2285", "mfit-18.0.10.2285.exe")
        window = self.picker()
        window.presets["16/18"].click()
        self.assertEqual(window.table.rowCount(), 2)
        window.presets["MFIT"].click()
        self.assertEqual(window.table.rowCount(), 2)
        window.presets["TXE"].click()
        self.assertEqual(window.table.rowCount(), 1)
        self.assertTrue(window.selected_tool["is_txe"])
        window.search_input.setText("TXE 3")
        self.assertTrue(window.selected_tool["is_txe"])
        window.search_input.setText("ME 3")
        self.assertEqual(window.selected_tool["exe"], "ftoolc.exe")
        window.btn_clear.click()
        self.assertEqual(window.table.rowCount(), 4)
        self.launch.assert_not_called()

    def test_stale_registry_cannot_add_missing_or_unrelated_executables(self):
        actual = self.package("Tools A", "FITC.EXE")
        self.package("Tools A", "ConfigWizard.exe")
        self.package("Unrelated", "ConfigWizard.exe")
        self.package("New v8.1.0.1001", "fit.exe")
        registry = [
            {"folder": "Tools A", "version": "8.0", "executable": "../Unrelated/ConfigWizard.exe"},
            {"folder": "Missing", "version": "9", "executable": "fit.exe"},
            {"folder": "../Other", "executable": "fit.exe"},
            None,
        ]
        (self.library / "fit_registry.json").write_text(json.dumps(registry), encoding="utf-8")
        tools = finder.scan_and_index_tools(self.library)
        self.assertEqual(len(tools), 2)
        self.assertEqual(tools[1]["exe_path"], str(actual))
        self.assertEqual(tools[1]["ver_parts"], [8, 0])
        self.assertEqual(tools[0]["ver_parts"], [8, 1, 0, 1001])
        self.launch.assert_not_called()

    def test_damaged_registry_falls_back_to_package_info_then_folder(self):
        (self.library / "fit_registry.json").write_text("{", encoding="utf-8")
        tool = self.package("A")
        data = {"version": "16.0.0.1234", "type": "CSME FIT"}
        (tool.parent / "fit_info.json").write_text(json.dumps(data), encoding="utf-8")
        other = self.package("B FIT v11.8")
        (other.parent / "fit_info.json").write_text("[]", encoding="utf-8")
        window = self.picker()
        self.assertEqual([t["ver"] for t in window.all_tools], ["16.0.0.1234", "11.8"])
        self.launch.assert_not_called()

    def test_launch_is_explicit_and_uses_selected_executable_only(self):
        first = self.package("A FIT v11.8")
        second = self.package("B FIT v15.0.35.1951")
        window = self.picker()
        window.table.selectRow(1)
        self.assertEqual(window.hero_tool_name.text(), second.parent.name)
        self.launch.assert_not_called()
        cwd = Path.cwd()
        with patch.dict(os.environ, {"QT_PLUGIN_PATH": "host", "PYTHONHOME": "host"}):
            window.btn_hero_launch.click()
            self.launch.assert_called_once()
            args, kwargs = self.launch.call_args
            self.assertEqual(args, ([str(second)],))
            self.assertEqual(kwargs["cwd"], str(second.parent))
            self.assertFalse(kwargs.get("shell", False))
            for key in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM", "PYTHONHOME"):
                self.assertNotIn(key, kwargs["env"])
            self.assertEqual(os.environ["QT_PLUGIN_PATH"], "host")
        self.assertEqual(Path.cwd(), cwd)
        with patch.object(finder.os, "startfile", create=True) as open_folder:
            window.btn_hero_folder.click()
            open_folder.assert_called_once_with(str(second.parent))
        window.table.itemDoubleClicked.emit(window.table.item(0, 1))
        self.assertEqual(self.launch.call_count, 2)
        self.assertEqual(self.launch.call_args.args, ([str(first)],))
        self.assertEqual(window.selected_tool["exe_path"], str(first))

    def test_no_tool_and_rescan_after_removal(self):
        window = self.picker()
        self.assertFalse(window.btn_hero_launch.isEnabled())
        tool = self.package("FIT v15.0.35.1951")
        window.refresh_tools()
        self.assertTrue(window.btn_hero_launch.isEnabled())
        self.assertEqual(window.presets[""].text(), "ALL (1)")
        tool.unlink()
        with patch.object(finder.QMessageBox, "warning") as warning:
            window.btn_hero_launch.click()
            warning.assert_called_once()
        self.assertIsNone(window.selected_tool)
        self.assertFalse(window.btn_hero_launch.isEnabled())
        window.refresh_tools()
        self.assertEqual(window.table.rowCount(), 0)
        self.assertEqual(window.badge_count.text(), "TOTAL TOOLS: 0")
        self.launch.assert_not_called()

    def test_trusted_library_switch_and_revert(self):
        desktop = self.root / "Alternate tools"
        self.package("FIT v9.5", library=desktop)
        self.package("FIT v15.0.35.1951")
        window = self.picker()
        with patch.object(finder.QFileDialog, "getExistingDirectory", return_value=str(desktop)):
            window.choose_directory()
        self.assertEqual(window.tools_dir, desktop)
        self.assertEqual(window.selected_tool["ver"], "9.5")
        with patch.object(finder, "tool_roots", return_value=(self.library,)):
            window.btn_default.click()
        self.assertEqual(window.tools_dir, self.library)
        self.assertEqual(window.selected_tool["ver"], "15.0.35.1951")
        self.launch.assert_not_called()

    def test_packaged_library_prefers_app_root_then_internal(self):
        parent = QWidget()
        self.addCleanup(parent.deleteLater)
        internal = self.root / "_internal"
        relative = Path("external") / "FLASH System Tools"
        self.package("FIT v11.8", library=internal / relative)
        with patch.object(finder, "get_app_root", return_value=str(self.root)):
            with patch.object(finder.sys, "_MEIPASS", str(internal), create=True):
                window = finder.FITFinderApp(parent=parent)
                self.addCleanup(window.deleteLater)
                self.addCleanup(window.close)
                self.assertTrue(window.isWindow())
                self.assertIs(window.parentWidget(), parent)
                self.assertEqual(window.tools_dir, internal / relative)
                self.package("FIT v15.0", library=self.root / relative)
                window.refresh_tools()
                self.assertEqual(window.tools_dir, self.root / relative)
                self.assertEqual(window.selected_tool["ver"], "15.0")
        self.launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
