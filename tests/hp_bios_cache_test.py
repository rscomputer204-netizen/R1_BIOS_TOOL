"""Offline Windows regression tests for Download HP BIOS and BIOS RG Clean EXE."""
import hashlib
import io
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QWidget

import hp_bios_cache as cache
import hp_bios_download as hp
from extractor_dialog import HpRgExtractorDialog
from hp_bios_dialog import HPBiosDialog


MODEL = 'HP EliteBook 830 G6'
BOARD = '854A'


def package(number, version, older):
    payload = number.encode()
    return hp.Package(number, 'HP BIOS', version, '2026-01-01', len(payload),
                      hashlib.sha256(payload).hexdigest(), 'https://example.invalid/' + number, older)


CURRENT = package('sp175875', '01.37.01', False)
OLDER = package('sp168854', '01.34.00', True)


class Target(QWidget):
    def select(self, board=BOARD, model=MODEL):
        details = {'System ID': board, 'System Model': model}
        self._bios_dmi_source = (object(), {'Brand': 'HP', 'Details': details})

    def _bios_available(self, brand):
        return bool(self._bios_dmi_source and brand == 'HP')


@unittest.skipUnless(os.name == 'nt', 'The official package downloader requires Windows')
class HpBiosFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd())))
        self.enterContext(patch.object(tempfile, 'tempdir', str(self.folder)))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.folder)))
        self.target = Target()
        self.target.select()
        self.addCleanup(self.target.close)
        catalog = (BOARD, [MODEL + ' Notebook PC'], [CURRENT, OLDER])
        self.search = self.enterContext(patch.object(hp, 'search', return_value=catalog))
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
        dialog = HPBiosDialog(self.target, hp.from_dmi(source[1]),
                              lambda: self.target._bios_dmi_source is source)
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

    def extractor(self):
        dialog = HpRgExtractorDialog(self.target, '')
        self.addCleanup(dialog.reject)
        self.wait(lambda: dialog._stop is None)
        self.assertFalse(dialog.result())
        self.assertTrue(dialog.auto_btn.isEnabled())
        return dialog

    def test_empty_stays_empty_without_network(self):
        dialog = self.extractor()
        self.assertIsNone(dialog.selected_file)
        self.assertFalse(dialog.extract_btn.isEnabled())
        self.assertEqual(dialog.auto_btn.text(), 'AUTO LOAD LATEST')
        self.search.assert_not_called()
        self.request.assert_not_called()

    def test_older_preloads_and_latest_override_is_temporary(self):
        self.download(self.picker())
        self.target.select()
        dialog = self.extractor()
        self.assertEqual(dialog.auto_package, OLDER)
        self.assertEqual(Path(dialog.selected_file).name, OLDER.number + '.exe')
        self.assertIn(OLDER.version, dialog.status.text())
        self.assertTrue(dialog.extract_btn.isEnabled())
        self.assertEqual(self.search.call_count, 1)
        self.assertEqual(self.request.call_count, 1)
        self.assertEqual(self.publisher.call_count, 2)
        first_copy = Path(dialog.selected_file)
        dialog.auto_btn.click()
        self.wait(lambda: dialog._stop is None)
        self.assertEqual(dialog.auto_package, CURRENT)
        self.assertFalse(first_copy.exists())
        dialog.reject()
        self.assertEqual(self.extractor().auto_package, OLDER)

    def test_last_successful_choice_survives_failed_or_repeat_downloads(self):
        picker = self.picker()
        self.download(picker)
        self.download(picker, 0)
        self.download(picker, 0)
        self.request.side_effect = lambda url: io.BytesIO(b'invalid!')
        self.download(picker, success=False)
        self.assertEqual(self.extractor().auto_package, CURRENT)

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
                self.assertEqual(self.extractor().auto_package, OLDER)

    def test_model_only_and_different_targets(self):
        self.target.select(board='')
        self.download(self.picker())
        self.target.select(board='', model=MODEL + ' Notebook PC')
        self.assertEqual(self.extractor().auto_package, OLDER)
        self.target.select(model='')
        self.assertEqual(self.extractor().auto_package, OLDER)
        self.target.select(board='854B')
        self.assertIsNone(self.extractor().selected_file)
        self.target.select(model=MODEL + ' x360')
        self.assertIsNone(self.extractor().selected_file)

    def test_no_dmi_cannot_preload_an_existing_selection(self):
        self.download(self.picker())
        self.target._bios_dmi_source = None
        dialog = HpRgExtractorDialog(self.target, '')
        self.addCleanup(dialog.reject)
        self.assertIsNone(dialog._stop)
        self.assertIsNone(dialog.selected_file)
        self.assertFalse(dialog.auto_btn.isEnabled())
        self.assertFalse(dialog.extract_btn.isEnabled())

    def test_invalid_cache_never_falls_back_to_latest(self):
        self.download(self.picker())
        cached = cache._root() / BOARD / (OLDER.digest + '.exe')
        self.publisher.side_effect = hp.HPError('Invalid publisher')
        self.assertIsNone(self.extractor().selected_file)
        self.publisher.side_effect = None
        cached.write_bytes(b'x' * OLDER.size)
        self.assertIsNone(self.extractor().selected_file)
        cached.unlink()
        self.assertIsNone(self.extractor().selected_file)
        (cached.parent / 'selection.json').write_text('{')
        self.assertIsNone(self.extractor().selected_file)
        self.assertEqual(self.request.call_count, 1)

    def test_manual_file_replaces_preload_without_changing_saved_choice(self):
        self.download(self.picker())
        dialog = self.extractor()
        local = self.folder / 'manual.exe'
        local.write_bytes(b'Manual')
        dialog.drop_zone.file_dropped.emit(str(local))
        self.assertEqual(dialog.selected_file, str(local))
        self.assertIsNone(dialog.auto_package)
        self.assertIsNone(dialog.auto_source)
        self.assertEqual(self.extractor().auto_package, OLDER)

    def test_changed_target_cannot_accept_a_preload(self):
        self.download(self.picker())
        dialog = self.extractor()
        self.target.select(board='854B')
        dialog.accept()
        self.assertFalse(dialog.result())
        self.assertFalse(dialog.extract_btn.isEnabled())

    def test_non_hp_pickers_keep_the_folder_prompt(self):
        for brand in ('Dell', 'Lenovo'):
            with self.subTest(brand=brand):
                provider = hp.provider_for(brand)
                with patch.object(provider, 'search', return_value=('1234', ['Model'], [CURRENT])):
                    dialog = HPBiosDialog(self.target, object(), lambda: True, brand=brand)
                    self.addCleanup(dialog.reject)
                    self.wait(lambda: dialog.phase != 'loading')
                    self.assertEqual(dialog.save.text(), 'Download to folder…')
                    self.choose.reset_mock()
                    dialog.save.click()
                    self.choose.assert_called_once()
                    dialog.reject()
        self.assertFalse(cache._root().exists())
