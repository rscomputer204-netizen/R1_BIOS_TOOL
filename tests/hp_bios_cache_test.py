"""Offline Windows regression tests for the BIOS library and BIOS RG Clean EXE."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

import dell_bios_download as dell
import hp_bios_cache as cache
import hp_bios_download as hp
import lenovo_bios_download as lenovo
from extractor_dialog import HpRgExtractorDialog
from hp_bios_dialog import HPBiosDialog


def hp_package(number, version, older):
    payload = number.encode()
    return hp.Package(number, 'HP BIOS', version, '2026-01-01', len(payload),
                      hashlib.sha256(payload).hexdigest(), 'https://example.invalid/' + number, older)


def dell_package(number, version, older):
    filename = f'Latitude_5420_{version}.exe'
    payload = filename.encode()
    return dell.DellPackage(
        number, 'Dell Latitude 5420 System BIOS', version, '2026-01-01', len(payload),
        hashlib.sha256(payload).hexdigest(), dell.BASE + 'FOLDER1234M/1/' + filename, older, filename,
    )


def lenovo_package(number, version, older):
    filename = number + '.exe'
    payload = filename.encode()
    return lenovo.LenovoPackage(
        number, 'BIOS Update Utility', version, '2025-10-09', len(payload),
        hashlib.sha256(payload).hexdigest(), lenovo.BASE + 'pccbbs/mobiles/' + filename, older, filename,
    )


class Target(QWidget):
    def __init__(self, brand, board, model):
        super().__init__()
        self.brand = brand
        self.board = board
        self.model = model
        self.select()

    def select(self, board=None, model=None, bios_id='N24ET70W'):
        id_field = 'Machine Type' if self.brand == 'Lenovo' else 'System ID'
        details = {
            id_field: self.board if board is None else board,
            'System Model': self.model if model is None else model,
        }
        if self.brand == 'Lenovo' and bios_id:
            details['BIOS ID'] = bios_id
        self._bios_dmi_source = (object(), {'Brand': self.brand, 'Details': details})

    def _bios_available(self, brand):
        return bool(self._bios_dmi_source and brand == self._bios_dmi_source[1]['Brand'])


class LibraryChecks:
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd())))
        self.enterContext(patch.object(tempfile, 'tempdir', str(self.folder)))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.folder)))
        self.target = Target(self.brand, self.board, self.model)
        self.addCleanup(self.target.close)
        self.provider = hp.provider_for(self.brand)
        catalog = (self.board, [self.catalog_model], [self.current, self.older])
        self.search = self.enterContext(patch.object(self.provider, 'search', return_value=catalog))
        self.request = self.enterContext(patch.object(hp, '_open'))
        self.request.side_effect = lambda url: io.BytesIO(url.rsplit('/', 1)[1].encode())
        self.publisher = self.enterContext(patch.object(hp, '_verify_publisher'))
        self.choose = self.enterContext(patch.object(QFileDialog, 'getExistingDirectory', return_value=''))

    def wait(self, ready):
        deadline = time.monotonic() + 5
        while not ready():
            self.assertLess(time.monotonic(), deadline, 'Timed out waiting for the Qt worker')
            QTest.qWait(10)

    def picker(self):
        source = self.target._bios_dmi_source
        dialog = HPBiosDialog(
            self.target, self.provider.from_dmi(source[1]),
            lambda: self.target._bios_dmi_source is source, brand=self.brand,
        )
        self.addCleanup(dialog.reject)
        self.wait(lambda: dialog.phase != 'loading')
        self.assertEqual(dialog.phase, 'ready', dialog.status.text())
        self.assertEqual(dialog.save.text(), 'Download Now')
        return dialog

    def download(self, dialog, row=1, success=True):
        dialog.table.setCurrentCell(row, 1)
        dialog.save.click()
        self.wait(lambda: dialog.phase == 'ready')
        self.choose.assert_not_called()
        self.assertEqual(dialog.status.property('tone'), 'success' if success else 'error', dialog.status.text())
        if success:
            self.assertIn(f'{self.brand} BIOS {dialog.packages[row].version}', dialog.status.text())

    def extractor(self):
        dialog = HpRgExtractorDialog(self.target, '', brand=self.brand)
        self.addCleanup(dialog.reject)
        self.wait(lambda: dialog._stop is None)
        self.assertFalse(dialog.result())
        self.assertTrue(dialog.auto_btn.isEnabled())
        return dialog

    def choose_saved_in_extractor(self):
        dialog = self.extractor()
        self.assertIsNone(dialog.selected_file)
        if not dialog.saved_btn.isHidden():
            dialog.saved_btn.click()
            self.wait(lambda: dialog._stop is None)
        return dialog

    def open_rg_catalog(self):
        dialog = self.extractor()
        pane = dialog.library
        self.assertEqual(pane.phase, 'idle')
        self.search.assert_not_called()
        self.request.assert_not_called()
        if dialog._tabs is not None:
            dialog._tabs.setCurrentWidget(pane)
        pane.show_versions.click()
        self.wait(lambda: pane.phase != 'loading')
        self.assertEqual(pane.phase, 'ready', pane.status.text())
        return dialog, pane

    def test_rg_pane_delivers_exact_selection_without_fetching_again(self):
        chosen = self.older
        if self.brand == 'Lenovo':
            chosen = self.current
            self.search.return_value = self.board, [self.catalog_model], [chosen]
        dialog, pane = self.open_rg_catalog()
        pane.filter.setText(chosen.version)
        self.assertEqual(pane.packages[pane.table.currentRow()], chosen)
        self.assertFalse(dialog.extract_btn.isEnabled())
        pane.save.click()
        self.assertFalse(dialog.auto_btn.isEnabled())
        self.assertFalse(dialog.acceptDrops())
        self.wait(lambda: pane.phase == 'ready' and dialog._stop is None)
        self.assertEqual(dialog.auto_package, chosen, dialog.status.text())
        self.assertEqual(Path(dialog.selected_file).name, getattr(chosen, 'filename', chosen.number + '.exe'))
        self.assertIs(dialog.auto_source, self.target._bios_dmi_source)
        self.assertEqual(self.search.call_count, 1)
        self.assertEqual(self.request.call_count, 1)
        self.assertEqual(self.publisher.call_count, 2)
        self.assertTrue(dialog.extract_btn.isEnabled())
        self.assertFalse(dialog.result())
        if dialog._tabs is not None:
            self.assertIsNot(dialog._tabs.currentWidget(), pane)
        self.assertEqual(cache.saved_selection(pane.identity, brand=self.brand)[1], chosen)
        prepared = Path(dialog.selected_file)
        dialog.reject()
        self.assertFalse(prepared.exists())
        self.assertFalse(pane.timer.isActive())

    def test_rg_pane_cancel_keeps_local_file_and_retry_uses_a_new_queue(self):
        dialog, pane = self.open_rg_catalog()
        local = self.folder / 'manual.exe'
        local.write_bytes(b'local sample')
        dialog.drop_zone.file_dropped.emit(str(local))
        pane.timer.stop()
        old_queue, old_stop = pane.queue, pane.stop
        pane.save.click()
        dialog.accept()
        self.assertFalse(dialog.result())
        self.assertFalse(dialog.extract_btn.isEnabled())
        kind, pending = old_queue.get(timeout=5)
        while kind == 'percent':
            kind, pending = old_queue.get(timeout=5)
        self.assertEqual(kind, 'prepared', str(pending))
        old_queue.put((kind, pending))
        pane.close_button.click()
        self.assertTrue(old_stop.is_set())
        self.assertFalse(Path(pending.staging.name).exists())
        self.assertIsNot(old_queue, pane.queue)
        self.assertIsNone(cache.saved_selection(pane.identity, brand=self.brand))
        self.assertEqual(dialog.selected_file, str(local))
        self.assertTrue(dialog.extract_btn.isEnabled())
        self.assertTrue(dialog.acceptDrops())
        pane.save.click()
        self.wait(lambda: pane.phase == 'ready' and dialog._stop is None)
        self.assertEqual(dialog.auto_package, self.current)
        self.assertEqual(local.read_bytes(), b'local sample')

    def test_rg_pane_discards_pending_release_after_target_switch(self):
        dialog, pane = self.open_rg_catalog()
        pane.timer.stop()
        pane.save.click()
        kind, pending = pane.queue.get(timeout=5)
        while kind == 'percent':
            kind, pending = pane.queue.get(timeout=5)
        self.assertEqual(kind, 'prepared', str(pending))
        pane.queue.put((kind, pending))
        self.target.select()  # Even another backup of the same model is a new source.
        pane.poll()
        self.assertTrue(pane.stop.is_set())
        self.assertIsNone(dialog.selected_file)
        self.assertFalse(Path(pending.staging.name).exists())
        self.assertIsNone(cache.saved_selection(pane.identity, brand=self.brand))

    def test_empty_stays_empty_without_network(self):
        dialog = self.extractor()
        self.assertIsNone(dialog.selected_file)
        self.assertFalse(dialog.extract_btn.isEnabled())
        self.assertEqual(dialog.auto_btn.text(), 'Load Latest')
        self.search.assert_not_called()
        self.request.assert_not_called()

    def test_open_with_saved_package_does_nothing_until_load_latest_clicked(self):
        self.download(self.picker())
        self.search.reset_mock()
        self.request.reset_mock()
        self.publisher.reset_mock()
        dialog = self.extractor()
        dialog.show()
        self.app.processEvents()
        self.assertFalse(dialog.saved_btn.isHidden())
        self.assertFalse(dialog.auto_btn.isDefault())
        self.assertIsNot(dialog.focusWidget(), dialog.auto_btn)
        QTest.keyClick(dialog, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertTrue(dialog.isVisible())
        self.assertIsNone(dialog._stop)
        self.assertIsNone(dialog.selected_file)
        self.assertFalse(dialog.extract_btn.isEnabled())
        self.search.assert_not_called()
        self.request.assert_not_called()
        self.publisher.assert_not_called()
        QTest.mouseClick(dialog.auto_btn, Qt.MouseButton.LeftButton)
        self.wait(lambda: dialog._stop is None)
        self.assertEqual(dialog.auto_package, self.current)
        self.search.assert_called_once()
        self.request.assert_called_once()

    def test_chosen_saved_version_and_latest_override_is_temporary(self):
        self.download(self.picker())
        self.target.select()
        dialog = self.choose_saved_in_extractor()
        self.assertEqual(dialog.auto_package, self.older)
        self.assertEqual(Path(dialog.selected_file).name, self.expected_filename)
        self.assertIn(f'Saved {self.brand} BIOS', dialog.status.text())
        self.assertIn(self.older.version, dialog.status.text())
        self.assertTrue(dialog.extract_btn.isEnabled())
        self.assertEqual(self.search.call_count, 1)
        self.assertEqual(self.request.call_count, 1)
        self.assertEqual(self.publisher.call_count, 2)
        self.assertEqual([call.args[1] for call in self.publisher.call_args_list], [self.brand, self.brand])
        first_copy = Path(dialog.selected_file)
        dialog.auto_btn.click()
        self.wait(lambda: dialog._stop is None)
        self.assertEqual(dialog.auto_package, self.current)
        self.assertFalse(first_copy.exists())
        dialog.reject()
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.older)

    def test_last_successful_choice_survives_failed_or_repeat_downloads(self):
        picker = self.picker()
        self.download(picker)
        self.download(picker, 0)
        self.download(picker, 0)
        self.request.side_effect = lambda url: io.BytesIO(b'invalid!')
        self.download(picker, success=False)
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.current)

    def test_cancel_or_changed_target_discards_a_verified_but_pending_download(self):
        self.download(self.picker())
        for action in ('cancel', 'target changed'):
            with self.subTest(action=action):
                picker = self.picker()
                picker.timer.stop()
                picker.save.click()  # Current; hold the result before the next timer tick.
                kind, value = picker.queue.get(timeout=5)
                while kind == 'percent':
                    kind, value = picker.queue.get(timeout=5)
                self.assertEqual(kind, 'prepared', str(value))
                staging = Path(value.staging.name)
                picker.queue.put((kind, value))
                self.assertTrue(staging.exists())
                if action == 'cancel':
                    picker.close_button.click()
                else:
                    self.target.select(board='854B')
                    picker.poll()
                    self.target.select()
                self.assertTrue(picker.stop.is_set())
                self.assertFalse(staging.exists())
                self.assertEqual(self.choose_saved_in_extractor().auto_package, self.older)

    def test_model_only_and_different_targets(self):
        self.target.select(board='')
        self.download(self.picker())
        self.target.select(board='', model=self.catalog_model)
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.older)
        self.target.select(model='')
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.older)
        self.target.select(board='854B')
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.target.select(model=self.model + ' x360')
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)

    def test_no_dmi_cannot_preload_an_existing_selection(self):
        self.download(self.picker())
        self.target._bios_dmi_source = None
        dialog = HpRgExtractorDialog(self.target, '', brand=self.brand)
        self.addCleanup(dialog.reject)
        self.assertIsNone(dialog._stop)
        self.assertIsNone(dialog.selected_file)
        self.assertFalse(dialog.auto_btn.isEnabled())
        self.assertFalse(dialog.extract_btn.isEnabled())

    def test_invalid_cache_never_falls_back_to_latest(self):
        self.download(self.picker())
        cached = cache._root(self.brand) / self.board / (self.older.digest + '.exe')
        self.publisher.side_effect = hp.HPError('Invalid publisher')
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.publisher.side_effect = None
        cached.write_bytes(b'x' * self.older.size)
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        cached.unlink()
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        (cached.parent / 'selection.json').write_text('{')
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.assertEqual(self.request.call_count, 1)

    def test_manual_file_replaces_preload_without_changing_saved_choice(self):
        self.download(self.picker())
        dialog = self.choose_saved_in_extractor()
        local = self.folder / 'manual.exe'
        local.write_bytes(b'Manual')
        dialog.drop_zone.file_dropped.emit(str(local))
        self.assertEqual(dialog.selected_file, str(local))
        self.assertIsNone(dialog.auto_package)
        self.assertIsNone(dialog.auto_source)
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.older)

    def test_changed_target_cannot_accept_a_preload(self):
        self.download(self.picker())
        dialog = self.choose_saved_in_extractor()
        self.target.select(board='854B')
        dialog.accept()
        self.assertFalse(dialog.result())
        self.assertFalse(dialog.extract_btn.isEnabled())


@unittest.skipUnless(os.name == 'nt', 'The official package downloader requires Windows')
class HpBiosFlow(LibraryChecks, unittest.TestCase):
    brand = 'HP'
    board = '854A'
    model = 'HP EliteBook 830 G6'
    catalog_model = model + ' Notebook PC'
    current = hp_package('sp175875', '01.37.01', False)
    older = hp_package('sp168854', '01.34.00', True)
    expected_filename = 'sp168854.exe'

    def test_previous_hp_selections_without_brand_still_load(self):
        self.download(self.picker())
        path = cache._root() / self.board / 'selection.json'
        record = json.loads(path.read_bytes())
        record.pop('brand')
        path.write_text(json.dumps(record), encoding='utf-8')
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.older)


@unittest.skipUnless(os.name == 'nt', 'The official package downloader requires Windows')
class DellBiosFlow(LibraryChecks, unittest.TestCase):
    brand = 'Dell'
    board = '0A20'
    model = 'Dell Latitude 5420'
    catalog_model = 'Latitude 5420'
    current = dell_package('039KY', '1.59.0', False)
    older = dell_package('P4CKG', '1.58.0', True)
    expected_filename = 'Latitude_5420_1.58.0.exe'

    def test_board_and_brand_isolation(self):
        self.download(self.picker())
        self.assertFalse(cache._root('HP').exists())
        self.assertIsNone(cache.saved_selection(hp.Identity(self.board, ''), brand='HP'))
        self.target.select(board='')
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.target.select()
        self.target._bios_dmi_source[1]['DellLookupConflict'] = True
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)

    def test_common_dell_release_is_limited_to_catalog_ids(self):
        self.target.select(board='')
        self.search.return_value = ('0A20 / 0A21', [self.catalog_model], [self.current, self.older])
        self.download(self.picker())
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.older)
        self.target.select(board='0A21', model='')
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.older)
        self.target.select(board='0A22')
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.target.select()
        self.search.return_value = (self.board, [self.catalog_model], [self.current, self.older])
        self.download(self.picker(), 0)
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.current)
        self.target.select(board='0A21')
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.older)

    def test_bad_dell_metadata_does_not_load_or_download(self):
        self.download(self.picker())
        path = cache._root('Dell') / self.board / 'selection.json'
        original = path.read_bytes()
        for field, value in [('filename', '../other.exe'), ('url', None), ('number', 'bad/id')]:
            with self.subTest(field=field):
                record = json.loads(original)
                record['package'][field] = value
                path.write_text(json.dumps(record), encoding='utf-8')
                self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.assertEqual(self.request.call_count, 1)


@unittest.skipUnless(os.name == 'nt', 'The official package downloader requires Windows')
class LenovoBiosFlow(LibraryChecks, unittest.TestCase):
    brand = 'Lenovo'
    board = '20L5'
    model = 'Lenovo ThinkPad T480'
    catalog_model = 'ThinkPad T480'
    current = lenovo_package('n24uj43w', '1.56', False)
    older = lenovo_package('n24uj42w', '1.55', True)
    expected_filename = 'n24uj42w.exe'

    def test_current_only_catalog_with_full_mtm_and_matching_family(self):
        self.target.select(board='')
        details = self.target._bios_dmi_source[1]['Details']
        details['MTM'] = '20l5-abcdef'
        self.search.return_value = (self.board, [self.catalog_model], [self.current])
        picker = self.picker()
        self.assertEqual(picker.table.rowCount(), 1)
        self.assertIn('Current catalog release only', picker.models.text())
        self.download(picker, 0)
        self.target.select(bios_id='N24ET75W')
        dialog = self.choose_saved_in_extractor()
        self.assertEqual(dialog.auto_package, self.current)
        self.assertEqual(Path(dialog.selected_file).name, self.current.filename)
        self.assertIn('Machine Type 20L5', dialog.status.text())
        self.assertIs(dialog.auto_source, self.target._bios_dmi_source)
        self.assertEqual(self.search.call_count, 1)
        self.assertEqual(self.request.call_count, 1)

    def test_wrong_or_conflicting_bios_family_never_loads(self):
        self.download(self.picker(), 0)
        for bios_id in ('N2XET70W', 'ABCN10WW', ''):
            with self.subTest(bios_id=bios_id):
                self.target.select(bios_id=bios_id)
                self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.target.select()
        self.target._bios_dmi_source[1]['LenovoLookupFamilies'] = ['ABCN']
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.target.select()
        self.target._bios_dmi_source[1]['Details']['MTM'] = '20L6-ABCDEF'
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.assertEqual(self.request.call_count, 1)

    def test_machine_only_does_not_authorize_a_different_family_or_brand(self):
        self.target.select(model='', bios_id='')
        self.download(self.picker(), 0)
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.current)
        self.target.select(bios_id='N2XET70W')
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.assertFalse(cache._root('HP').exists())
        self.assertFalse(cache._root('Dell').exists())

    def test_shared_installer_requires_matching_machine_or_model_and_family(self):
        self.target.select(board='')
        self.search.return_value = ('20L5 / 20L6', [self.catalog_model], [self.current])
        self.download(self.picker(), 0)
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.current)
        self.target.select(board='20L6')
        self.assertEqual(self.choose_saved_in_extractor().auto_package, self.current)
        self.target.select(board='20L7')
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.target.select(board='', bios_id='')
        self.assertIsNone(self.choose_saved_in_extractor().selected_file)

    def test_invalid_saved_metadata_stays_empty_without_a_new_request(self):
        self.download(self.picker(), 0)
        path = cache._root(self.brand) / self.board / 'selection.json'
        original = path.read_bytes()
        for field, value in [
            ('filename', '../other.exe'), ('url', None), ('number', 'bad/id'),
            ('url', 'https://example.invalid/pccbbs/mobiles/n24uj43w.exe'),
        ]:
            with self.subTest(field=field, value=value):
                record = json.loads(original)
                record['package'][field] = value
                path.write_text(json.dumps(record), encoding='utf-8')
                self.assertIsNone(self.choose_saved_in_extractor().selected_file)
        self.assertEqual(self.request.call_count, 1)
