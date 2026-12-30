"""Offline picker tests. Never launch FIT, Explorer or the clean pipeline."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox, QPushButton, QWidget

import csme_picker as csme
from fit_tool_finder import FITFinderApp
from me_clean_advanced import AdvancedMECleanDialog


class PickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='csme_test_')
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.lib = self.root / 'library'
        self.lib.mkdir()
        self.me = self.lib / '15.0.55.2751_CON_LP_B_PRD_EXTR_fixture.bin'
        self.me.write_bytes(b'firmware' * 256)
        self.item = csme.scan_library(self.lib)[0]
        self.target = {'version': '15.0.23.1706', 'sku': 'Consumer LP'}
        self.info = {'version': self.item.version, 'sku': 'Consumer LP'}

    def page(self):
        self.callback = Mock()
        page = csme.CSMEPicker(None, lambda: None, self.callback, library=self.lib)
        self.addCleanup(page.deleteLater)
        return page

    def test_recursive_numeric_scan_and_skip_irrelevant_files(self):
        sub = self.lib / 'sub'
        sub.mkdir()
        (sub / '9.1.5.1000_1.5MB_RGN.BIN').write_bytes(b'legacy')
        (sub / 'empty.bin').touch()
        (sub / 'ignored.exe').write_bytes(b'not firmware')
        rows = csme.scan_library(self.lib)
        self.assertEqual([r.version for r in rows], ['15.0.55.2751', '9.1.5.1000'])
        self.assertEqual(rows[-1].sku, '1.5MB')

    def test_partial_and_exact_search(self):
        for query in ('15', 'v15.0.', '15.0.55.2751', 'csme consumer lp extracted', 'CON LP EXTR'):
            self.assertTrue(self.item.matches(query), query)
        for query in ('15.40', '15.0.55.275', '15.0 h', 'corporate', 'upd', '1' * 3000):
            self.assertFalse(self.item.matches(query), query)

    def test_invalid_or_unrelated_metadata_does_not_relabel(self):
        for value in ('{', '[]', json.dumps({'original_filename': 'other.bin', 'version': '9.9.9.9'})):
            (self.lib / 'metadata.json').write_text(value, encoding='utf-8')
            self.assertEqual(csme.scan_library(self.lib), [self.item])

    def test_switch_between_fit_and_csme_and_preserve_search(self):
        fit_lib = self.root / 'FIT tools'
        for version in ('15.0.35.1951', '15.0.30.1716'):
            tool = fit_lib / f'FIT v{version}' / 'fit.exe'
            tool.parent.mkdir(parents=True)
            tool.touch()
        host = QWidget()
        host.review_csme_selection = Mock()
        self.addCleanup(host.deleteLater)
        window = FITFinderApp(parent=host, tools_dir=fit_lib)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.close)
        with patch.object(csme, 'default_library', return_value=self.lib):
            window.search_input.setText('15')
            self.assertEqual(window.table.rowCount(), 2)
            default_tool = window.selected_tool['exe_path']
            window.table.selectRow(1)
            chosen = window.selected_tool['exe_path']
            self.assertNotEqual(default_tool, chosen)
            window.btn_csme.click()
            page = window.csme_page
            page.search_input.setText('15.0.55.2751')
            page.btn_back.click()
            self.assertEqual(window.search_input.text(), '15')
            self.assertIs(window.pages.currentWidget(), window.fit_page)
            self.assertEqual(window.table.selectionModel().selectedRows()[0].row(), 1)
            self.assertEqual(window.selected_tool['exe_path'], chosen)
            window.btn_csme.click()
            self.assertIs(window.pages.currentWidget(), page)
            self.assertEqual(page.search_input.text(), self.item.version)
            page.btn_use.click()
            host.review_csme_selection.assert_called_once_with(self.item)

    def test_combined_filters_refresh_and_reset(self):
        for suffix in ('COR_LP_PRD_EXTR', 'CON_H_PRD_EXTR', 'CON_LP_PRD_RGN'):
            (self.lib / f'{self.item.version}_{suffix}.bin').write_bytes(b'other')
        page = self.page()
        for key, value in (('sku', 'Consumer'), ('power', 'LP'), ('kind', 'EXTR')):
            page.filter_options[key, value].trigger()
        page.btn_refresh.click()
        self.assertEqual(page.visible_rows, [self.item])
        self.assertEqual(page.selected, self.item)
        page.reset_filters()
        self.assertEqual(len(page.visible_rows), 4)

    def test_no_selection_after_empty_search_or_removal(self):
        page = self.page()
        page.search_input.setText('nonsense')
        self.assertIsNone(page.selected)
        page.search_input.clear()
        self.assertEqual(page.selected, self.item)
        self.me.unlink()
        page.refresh()
        self.assertIsNone(page.selected)
        self.assertFalse(any(button.isEnabled() for button in (page.btn_use, page.btn_folder, page.btn_copy)))

    def test_copy_and_open_folder_buttons(self):
        page = self.page()
        destination = self.root / 'copy.bin'
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(destination), '')):
            page.btn_copy.click()
        self.assertEqual(destination.read_bytes(), self.me.read_bytes())
        with patch.object(os, 'startfile', create=True) as start:
            page.btn_folder.click()
            start.assert_called_once_with(str(self.lib))
        self.callback.assert_not_called()

    def test_copy_never_overwrites_and_stays_outside_repository(self):
        destination = self.root / 'already.bin'
        destination.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):
            csme.copy_binary(self.item, destination)
        self.assertEqual(destination.read_bytes(), b'keep')
        for invalid in (self.me, self.lib / 'duplicate.bin', self.root / 'wrong.exe'):
            with self.assertRaises(ValueError):
                csme.copy_binary(self.item, invalid)

    def test_changed_entry_blocks_all_actions(self):
        page = self.page()
        self.me.write_bytes(b'changed')
        with patch.object(os, 'startfile', create=True) as start, patch.object(QMessageBox, 'warning') as warn:
            page.btn_folder.click()
            page.btn_use.click()
            start.assert_not_called()
            self.callback.assert_not_called()
            self.assertEqual(warn.call_count, 2)
        with self.assertRaises(ValueError):
            csme.copy_binary(self.item, self.root / 'changed.bin')

    def test_update_and_unknown_are_copy_only(self):
        for filename in ('15.0.55.2751_CON_LP_PRD_UPD.bin', 'unknown.bin'):
            (self.lib / filename).write_bytes(b'no handoff')
        page = self.page()
        for search in ('UPD', 'unknown'):
            page.search_input.setText(search)
            self.assertTrue(page.btn_copy.isEnabled())
            self.assertFalse(page.btn_use.isEnabled())
            with self.assertRaises(ValueError):
                csme.check_handoff(page.selected, self.target)

    def test_file_label_alone_does_not_permit_handoff(self):
        with self.assertRaises(ValueError):
            csme.check_handoff(self.item, self.target)

    def test_manifest_and_target_checks(self):
        with patch.object(csme, 'read_identity', return_value=self.info):
            self.assertEqual(csme.check_handoff(self.item, self.target), self.item.version)
            for mismatch in ({'version': '15.40.1.1'}, {'sku': 'Corporate LP'}, {'sku': 'Consumer H'}, {'sku': ''}):
                with self.assertRaises(ValueError):
                    csme.check_handoff(self.item, {**self.target, **mismatch})
        for conflict in ({'version': '15.0.55.2752'}, {'sku': 'Consumer H'}, {'sku': 'Consumer'}, {'sku': 'Corporate LP'}):
            with patch.object(csme, 'read_identity', return_value={**self.info, **conflict}):
                with self.assertRaises(ValueError):
                    csme.check_handoff(self.item, self.target)

    def host(self):
        from main import BiosServiceTool

        class ReviewHost(QWidget):
            review_csme_selection = BiosServiceTool.review_csme_selection
            _csme_review_target = BiosServiceTool._csme_review_target
            _bios_file_stamp = staticmethod(BiosServiceTool._bios_file_stamp)
            _surface_locked = BiosServiceTool._surface_locked

        host = ReviewHost()
        self.addCleanup(host.deleteLater)
        host.btn_smart_me_fix = QPushButton(host)
        host.is_task_running = False
        host._bios_load_request = None
        self.backup = self.root / 'backup.bin'
        self.backup.write_bytes(bytes(8192))
        host.current_bios_file = str(self.backup)
        host._csme_source_stamp = host._bios_file_stamp(host.current_bios_file)
        host.current_regions_map = {'me_csme': {'offset': 4096, 'size': self.item.size}}
        host.mea_history = 'CSE ME Version: 15.0.23.1706\nPlatform SKU: Consumer LP'
        host._validate_and_execute_manual_me = Mock()
        return host

    def test_invalid_targets_blocked_before_review(self):
        host = self.host()
        for key, value in (('is_task_running', True), ('_bios_load_request', object()), ('_surface_active', True),
                           ('current_bios_file', None), ('current_regions_map', {}), ('mea_history', ''),
                           ('current_regions_map', {'me_region': {'offset': 8191, 'size': 100}})):
            with patch.object(host, key, value, create=True), self.assertRaises(ValueError):
                host.review_csme_selection(self.item)
        host._validate_and_execute_manual_me.assert_not_called()

    def test_partial_analyzer_identity_blocks_review_but_not_search_or_copy(self):
        host = self.host()
        page = self.page()
        partial = {**self.info, 'is_valid_me': True, 'error': 'incomplete analysis'}
        copy = self.root / 'partial-copy.bin'
        with patch('R1_CSME_Analyzer.r1_csme_parser.R1CSMEAnalyzer') as analyzer, \
                patch.object(AdvancedMECleanDialog, 'exec') as review:
            analyzer.return_value.info = partial
            analyzer.return_value.parse.return_value = partial
            analyzer.return_value.file_size = self.item.size
            page.search_input.setText(self.item.version)
            self.assertEqual(page.selected, self.item)
            with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(copy), '')):
                page.btn_copy.click()
            self.assertEqual(copy.read_bytes(), self.me.read_bytes())
            analyzer.assert_not_called()
            with self.assertRaises(ValueError):
                host.review_csme_selection(page.selected)
            analyzer.return_value.parse.assert_called_once_with()
            review.assert_not_called()
            host._validate_and_execute_manual_me.assert_not_called()

    def test_cancel_review_does_not_forward(self):
        host = self.host()

        def cancel(dialog):
            self.assertEqual(dialog.selected_files, {'ME': str(self.me)})
            self.assertTrue(dialog.btn_start.isEnabled())
            self.assertTrue(dialog.btn_cancel.isDefault())
            return QDialog.DialogCode.Rejected

        with patch.object(csme, 'read_identity', return_value=self.info), patch.object(AdvancedMECleanDialog, 'exec', cancel):
            host.review_csme_selection(self.item)
        host._validate_and_execute_manual_me.assert_not_called()

    def test_explicit_start_forwards_to_mock_validator_only(self):
        host = self.host()

        def confirm(dialog):
            host._validate_and_execute_manual_me.assert_not_called()
            dialog.btn_start.click()
            return dialog.result()

        with patch.object(csme, 'read_identity', return_value=self.info), patch.object(AdvancedMECleanDialog, 'exec', confirm):
            host.review_csme_selection(self.item)
        host._validate_and_execute_manual_me.assert_called_once_with({'ME': str(self.me)})

    def test_backup_changed_during_review(self):
        host = self.host()

        def change_backup(dialog):
            self.backup.write_bytes(b'stale')
            dialog.btn_start.click()
            return dialog.result()

        with patch.object(csme, 'read_identity', return_value=self.info), patch.object(AdvancedMECleanDialog, 'exec', change_backup):
            with self.assertRaises(ValueError):
                host.review_csme_selection(self.item)
        host._validate_and_execute_manual_me.assert_not_called()


if __name__ == '__main__':
    unittest.main()
