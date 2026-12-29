"""Offline checks for the manual R1 FITC Picker. No Intel tool or BIOS is opened."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget

import fit_decompile_session as sessions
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
        watch = patch.object(sessions.DecompileSession, "start", autospec=True)
        self.watch = watch.start()
        self.addCleanup(watch.stop)
        temp_root = patch.object(tempfile, "tempdir", str(self.root))
        temp_root.start()
        self.addCleanup(temp_root.stop)

    def package(self, folder, exe="fit.exe", library=None):
        directory = (library or self.library) / folder
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / exe
        path.write_bytes(folder.encode())
        return path

    def picker(self, parent=None):
        window = finder.FITFinderApp(parent=parent, tools_dir=self.library)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        return window

    def test_compact_picker_menu_search_and_empty_state(self):
        self.package("001. FIT v15.0.35.1951")
        self.package("002. FIT v11.8.86.3877")
        window = self.picker()
        window.show()
        self.app.processEvents()
        self.assertEqual(window.table.columnCount(), 3)
        self.assertEqual(window.table.item(0, 0).text(), "15.0.35.1951")
        self.assertEqual(window.table.item(0, 1).text(), "FIT")
        self.assertEqual(window.badge_count.text(), "2 tools")
        self.assertEqual(len([a for a in window.btn_filter.menu().actions() if not a.isSeparator()]), 12)
        window.presets["15"].trigger()
        self.assertEqual(window.btn_filter.text(), "CSME 15")
        self.assertEqual(window.badge_count.text(), "1 of 2")
        self.assertTrue(window.presets["15"].isChecked())
        self.assertTrue(window.btn_clear.isVisible())
        window.search_input.setText("Unlisted version")
        self.assertTrue(window.empty_state.isVisible())
        self.assertFalse(window.hero_card.isVisible())
        self.assertFalse(window.btn_hero_launch.isEnabled())
        self.assertIsNone(window.selected_tool)
        window.btn_clear.trigger()
        self.assertTrue(window.presets[""].isChecked())
        self.assertFalse(window.btn_clear.isVisible())
        self.assertFalse(window.empty_state.isVisible())
        self.assertTrue(window.hero_card.isVisible())
        self.assertEqual(window.table.rowCount(), 2)
        self.launch.assert_not_called()

    def test_branch_warning_and_output_status_follow_selection(self):
        self.package("001. FIT v15.0.35.1951")
        self.package("002. FIT v15.0.30.1716")
        window = self.picker()
        window.resize(690, 430)
        window.show()
        self.app.processEvents()
        self.assertFalse(window.hero_path.isVisible())
        self.assertFalse(window.match_status_badge.isVisible())
        window.search_input.setText("15.0.56.2834")
        self.assertTrue(window.match_status_badge.isVisible())
        self.assertIn("No exact build", window.hero_details.text())
        key = window.selected_tool["exe_path"]
        window._runs[key] = (1, "Starting FIT...", None)
        window._receive_output(key, 1, "Saved beside the backup", self.root)
        self.assertTrue(window.hero_path.isVisible())
        self.assertTrue(window.hero_details.isVisible())
        self.assertTrue(window.btn_hero_folder.isEnabled())
        window.table.selectRow(1)
        self.assertFalse(window.btn_hero_folder.isEnabled())
        self.assertFalse(window.hero_path.isVisible())
        window.search_input.setText("15.0.30.1716")
        self.assertEqual(window.match_status_badge.text(), "EXACT VERSION")
        self.assertFalse(window.match_status_badge.property("warning"))
        self.assertEqual(window.hero_details.text(), "fit.exe")
        self.launch.assert_not_called()

    def test_empty_library_and_rescan_button(self):
        window = self.picker()
        window.show()
        self.app.processEvents()
        self.assertTrue(window.empty_state.isVisible())
        self.assertIn("No tools", window.empty_title.text())
        self.assertTrue(window.btn_default.isVisible())
        self.assertIn(window.browse_action, window.btn_library.menu().actions())
        self.assertIn(str(self.library), window.btn_library.toolTip())
        self.package("003. CSME System Tools v15.0 r15")
        window.btn_refresh.click()
        self.assertTrue(window.table.isVisible())
        self.assertEqual(window.table.item(0, 1).text(), "CSME System Tools r15")
        self.assertEqual(window.table.item(0, 0).text(), "15.0")
        self.assertEqual(window.hero_tool_name.text(), "003. CSME System Tools v15.0 r15")
        self.launch.assert_not_called()

    def test_version_components_exact_and_branch(self):
        self.package("001. FIT v15.40.10.2268")
        self.package("002. FIT v15.0.35.1951")
        self.package("003. FIT v15.0.30.1716")
        self.package("015. FIT v11.8.50.1234")
        window = self.picker()
        window.presets["15"].trigger()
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
        window.presets["16/18"].trigger()
        self.assertEqual(window.table.rowCount(), 2)
        window.presets["MFIT"].trigger()
        self.assertEqual(window.table.rowCount(), 2)
        window.presets["TXE"].trigger()
        self.assertEqual(window.table.rowCount(), 1)
        self.assertTrue(window.selected_tool["is_txe"])
        window.search_input.setText("TXE 3")
        self.assertTrue(window.selected_tool["is_txe"])
        window.search_input.setText("ME 3")
        self.assertEqual(window.selected_tool["exe"], "ftoolc.exe")
        window.btn_clear.trigger()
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
            self.assertEqual(len(args[0]), 1)
            launched = Path(args[0][0])
            self.assertNotEqual(launched.parent, second.parent)
            self.assertEqual(launched.name, second.name)
            self.assertEqual(launched.read_bytes(), second.read_bytes())
            self.assertEqual(kwargs["cwd"], str(launched.parent))
            self.assertFalse(kwargs.get("shell", False))
            for key in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM", "PYTHONHOME"):
                self.assertNotIn(key, kwargs["env"])
            self.assertEqual(os.environ["QT_PLUGIN_PATH"], "host")
        self.assertEqual(Path.cwd(), cwd)
        with patch.object(finder.os, "startfile", create=True) as open_folder:
            window.btn_hero_folder.click()
            open_folder.assert_not_called()
            self.assertFalse(window.btn_hero_folder.isEnabled())
            self.assertEqual(window.btn_hero_folder.text(), "Decompile folder")
            self.assertNotIn(str(second), window.hero_path.text())
        window.table.itemDoubleClicked.emit(window.table.item(0, 1))
        self.assertEqual(self.launch.call_count, 2)
        self.assertEqual(self.watch.call_count, 2)
        other = Path(self.launch.call_args.args[0][0])
        self.assertNotEqual(other.parent, launched.parent)
        self.assertEqual(other.read_bytes(), first.read_bytes())
        self.assertEqual(window.selected_tool["exe_path"], str(first))

    def begin_run(self, version="15.0.35.1951", exe="fit.exe"):
        self.package("A FIT v" + version, exe)
        window = self.picker()
        window.btn_hero_launch.click()
        session = self.watch.call_args.args[0]
        self.assertFalse(window.btn_hero_folder.isEnabled())
        return window, session

    def backup(self, name="Board A.BIN", parent="Input folder"):
        directory = self.root / parent
        directory.mkdir(exist_ok=True)
        source = directory / name
        source.write_bytes(b"unchanged backup")
        return source

    def result_tree(self, session, source, modular=False, data=b"region"):
        folder = session.work / source.stem
        region = folder / ("Decompose" if modular else "Decomp")
        region.mkdir(parents=True, exist_ok=True)
        (region / "BIOS Region.bin").write_bytes(data)
        mapped = (region if modular else folder) / (source.stem + ".map")
        mapped.write_bytes(b"map for " + data)
        return mapped

    def settle(self, session):
        with patch.object(sessions.time, "monotonic", return_value=10):
            session.poll()
        with patch.object(sessions.time, "monotonic", return_value=11):
            session.poll()
        self.app.processEvents()

    def test_gui_drop_and_open_output_not_tool(self):
        window, session = self.begin_run()
        source = self.backup("Test v2.1.BIN", "বাংলা ফোল্ডার")
        mapped = self.result_tree(session, source)
        log = session.work / "fit.log"
        log.write_text(f"Loading {source}\nWriting map file {mapped}\n", encoding="utf-8")
        self.settle(session)
        destination = source.with_suffix("")
        self.assertEqual((destination / mapped.name).read_bytes(), mapped.read_bytes())
        self.assertEqual((destination / "Decomp" / "BIOS Region.bin").read_bytes(), b"region")
        self.assertEqual(source.read_bytes(), b"unchanged backup")
        self.assertTrue(window.btn_hero_folder.isEnabled())
        self.assertIn(str(destination), window.hero_path.text())
        with patch.object(finder.os, "startfile", create=True) as shell:
            window.btn_hero_folder.click()
            shell.assert_called_once_with(str(destination))
            destination.rename(source.parent / "moved")
            window.btn_hero_folder.click()
            self.assertFalse(window.btn_hero_folder.isEnabled())
            self.assertEqual(shell.call_count, 1)
        session._finish()
        self.assertFalse(session.work.exists())
        self.assertTrue((source.parent / "moved").is_dir())

    def test_existing_output_and_same_basename_different_backup(self):
        window, session = self.begin_run()
        first = self.backup(parent="First")
        old = first.with_suffix("")
        old.mkdir()
        (old / "keep.txt").write_text("old")
        mapped = self.result_tree(session, first)
        session.feed(f"Loading {first}")
        session.feed(f"Writing map file {mapped}")
        self.settle(session)
        result1 = first.parent / (first.stem + " (2)")
        self.assertTrue(result1.is_dir())
        self.assertEqual((old / "keep.txt").read_text(), "old")
        second = self.backup(parent="Second")
        session.feed(f"Loading {second}")
        self.assertFalse(window.btn_hero_folder.isEnabled())
        session.feed(f"Writing map file {mapped}")
        self.settle(session)
        self.assertFalse(second.with_suffix("").exists())
        self.result_tree(session, second, data=b"another region")
        self.settle(session)
        self.assertEqual((result1 / "Decomp" / "BIOS Region.bin").read_bytes(), b"region")
        output = second.with_suffix("")
        self.assertEqual((output / "Decomp" / "BIOS Region.bin").read_bytes(), b"another region")
        self.assertIn(str(output), window.hero_path.text())

    def test_failed_or_partial_decomposition_does_not_enable_button(self):
        window, session = self.begin_run()
        source = self.backup()
        mapped = self.result_tree(session, source)
        session.feed(f"Loading {source}")
        self.settle(session)
        self.assertFalse(window.btn_hero_folder.isEnabled())
        session.feed(f"Writing map file {mapped}")
        session.feed("Error 9: Failed to decompose Image.")
        self.settle(session)
        self.assertFalse(source.with_suffix("").exists())
        self.assertFalse(window.btn_hero_folder.isEnabled())
        self.assertIn("error", window.hero_path.text().lower())

    def test_fitc_quoted_path_and_done(self):
        window, session = self.begin_run("8.1", "fitc.exe")
        source = self.backup()
        mapped = self.result_tree(session, source)
        lines = [
            f'Loading file "{source}".',
            f'----------- Decomposing: 2:2:42 --- "{source}" -----------',
            f'Creating map file "{mapped}".',
            '-- done --',
        ]
        (session.work / 'fitc.log').write_text('\n'.join(lines) + '\n', encoding='utf-16')
        self.settle(session)
        self.assertTrue(window.btn_hero_folder.isEnabled())
        self.assertTrue((source.with_suffix("") / "Decomp").is_dir())

    def test_mfit_waits_for_whole_image_and_accepts_relative_map(self):
        window, session = self.begin_run("16.1", "mfit.exe")
        source = self.backup("My Board's BIOS.bin")
        mapped = self.result_tree(session, source, modular=True)
        session.feed(f"INFO     : Start decompose '{source}' image.")
        session.feed(f"INFO     : Saving image map file: {mapped.relative_to(session.work)}")
        session.feed("INFO     : Component decompose completed successfully")
        self.settle(session)
        self.assertFalse(window.btn_hero_folder.isEnabled())
        session.feed(f"INFO     : Decompose '{source}' image completed successfully")
        self.settle(session)
        self.assertTrue(window.btn_hero_folder.isEnabled())
        self.assertTrue((source.with_suffix("") / "Decompose" / mapped.name).exists())

    def test_unrelated_or_relative_input_never_selects_output(self):
        window, session = self.begin_run()
        source = self.backup()
        mapped = self.result_tree(session, source)
        session.feed(f"Loading {source.name}")
        session.feed(f"Writing map file {mapped}")
        self.settle(session)
        session.feed(f"Loading {source}")
        session.feed(f"Writing map file {source.parent / mapped.name}")
        self.settle(session)
        self.assertFalse(window.btn_hero_folder.isEnabled())
        self.assertFalse(source.with_suffix("").exists())

    def test_two_launch_events_and_changing_selection(self):
        self.package("B FIT v12.0")
        window, old = self.begin_run()
        window.btn_hero_launch.click()
        new = self.watch.call_args.args[0]
        self.assertNotEqual(old.work, new.work)
        folder = self.root / "output"
        folder.mkdir()
        old.notify("Old launch", folder)
        self.assertFalse(window.btn_hero_folder.isEnabled())
        window.table.selectRow(1)
        new.notify("Saved", folder)
        self.assertFalse(window.btn_hero_folder.isEnabled())
        window.table.selectRow(0)
        self.assertTrue(window.btn_hero_folder.isEnabled())
        self.assertIn(str(folder), window.hero_path.text())

    def test_no_tool_and_rescan_after_removal(self):
        window = self.picker()
        self.assertFalse(window.btn_hero_launch.isEnabled())
        tool = self.package("FIT v15.0.35.1951")
        window.refresh_tools()
        self.assertTrue(window.btn_hero_launch.isEnabled())
        self.assertEqual(window.presets[""].text(), "All tools")
        self.assertEqual(window.badge_count.text(), "1 tool")
        tool.unlink()
        with patch.object(finder.QMessageBox, "warning") as warning:
            window.btn_hero_launch.click()
            warning.assert_called_once()
        self.assertIsNone(window.selected_tool)
        self.assertFalse(window.btn_hero_launch.isEnabled())
        window.refresh_tools()
        self.assertEqual(window.table.rowCount(), 0)
        self.assertEqual(window.badge_count.text(), "0 tools")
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
            window.btn_default.trigger()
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
