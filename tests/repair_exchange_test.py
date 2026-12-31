"""Disposable client/main database integration checks for Smart Repair Engine."""
from contextlib import closing
import gzip
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import repair_learning as learning
import repair_exchange as exchange
import push_to_github_knowledge as admin
import zipfile


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd())))
        self.client = self.temp / 'client.sqlite3'
        self.target = self.temp / 'main.sqlite3'
        self.package = self.temp / 'client.r1repair'
        self.path = self.client
        self.enterContext(patch.object(learning, 'database_path', side_effect=lambda: self.path))
        self.writer = learning.Recorder()
        self.enterContext(patch.object(learning, '_recorder', self.writer))
        self.addCleanup(self.writer.flush, 3)
        self.profile = learning.fingerprint(
            'HP', 8192, {'bios': dict(index=1, offset=4096, size=4096)},
            {'sku': 'Corporate LP', 'version': '15.0.23.1706', 'chipset': 'TGP-LP', 'serial': 'SECRET_SERIAL'})
        self.tools = [(400, '105. FIT v15.0.35.1951/fit.exe'), (300, '104. FIT v15.0.30.1716/fit.exe')]

    def record(self, digest=None):
        @learning.observe_repair
        def run(path, meta):
            learning.method('native_fit')
            learning.components({'ME': '15.0.55.2751_PRIVATE_FILE.bin'})
            learning.begin('native_decompose', self.tools[0][1])
            learning.codes('Error 237: SECRET_MESSAGE')
            learning.end('decompose_failed')
            for stage, result in [('native_decompose', 'layout_validated'), ('native_build', 'integrity_passed')]:
                learning.begin(stage, self.tools[1][1], 2, 300)
                learning.process(type('Result', (), dict(returncode=0, stdout='', stderr=''))())
                learning.end(result)
            learning.verification(dict(fs_state='Configured', version='15.0.55.2751',
                                       is_valid_me=True, sku='Corporate LP'))
            return {'success': True}
        run('PRIVATE_PATH', {}, learning_profile=self.profile, learning_source='a' * 32, learning_digest=digest)
        self.assertTrue(self.writer.flush(3))

    def export(self):
        self.record()
        exchange.export_data(self.package)
        self.path = self.target
        self.writer.recent.clear()

    def test_roundtrip_apply_and_duplicate(self):
        self.export()
        payload = gzip.decompress(self.package.read_bytes())
        for token in (b'SECRET_SERIAL', b'PRIVATE_FILE', b'PRIVATE_PATH', b'SECRET_MESSAGE'):
            self.assertNotIn(token, payload)
        preview = admin.import_knowledge(self.package, self.temp)
        self.assertEqual(preview['new'], 2)
        self.assertFalse((self.temp / learning.SHARED_NAME).exists())
        admin.import_knowledge(self.package, self.temp, preview['digest'])
        repeated = admin.import_knowledge(self.package, self.temp)
        self.assertEqual((repeated['new'], repeated['skipped']), (0, 2))
        release = (self.temp / learning.SHARED_NAME).read_bytes()
        self.assertNotIn(b'CORPORATE', release)
        self.assertNotIn(b'105. FIT', release)
        with patch.object(learning, 'get_app_root', return_value=str(self.temp)):
            self.assertEqual(learning.rank_fit(self.tools, preview=self.profile), self.tools[::-1])
            self.assertEqual(exchange.history()[0], 0)
            self.path = self.client
            self.assertEqual(max(v[0] for v in learning._history(self.profile).values()), 1)

    def test_packaged_release_and_digest_guard(self):
        self.export()
        preview = admin.import_knowledge(self.package, self.temp)
        admin.import_knowledge(self.package, self.temp, preview['digest'])
        payload = self.temp / 'payload'
        internal = payload / '_internal'
        internal.mkdir(parents=True)
        for folder in (payload, internal):
            (folder / 'repair_learning.py').write_bytes(Path(learning.__file__).read_bytes())
        staged = admin.stage_knowledge(self.temp, payload)
        archive = self.temp / 'update.zip'
        with zipfile.ZipFile(archive, 'w') as bundle:
            for path in payload.rglob('*'):
                if path.is_file():
                    bundle.write(path, path.relative_to(self.temp))
        admin.check_bundle(archive, staged)
        with patch.object(learning, 'get_app_root', return_value=str(payload)), \
                patch.object(learning, 'RELEASE_DIGEST', staged['sha256']):
            self.assertEqual(learning.rank_fit(self.tools, preview=self.profile), self.tools[::-1])
            (payload / learning.SHARED_NAME).write_bytes(b'bad')
            self.assertEqual(learning.rank_fit(self.tools, preview=self.profile), self.tools)
        with zipfile.ZipFile(archive, 'a') as bundle:
            bundle.writestr('payload/client.r1repair', b'private')
        with self.assertRaises(ValueError):
            admin.check_bundle(archive, staged)

    def test_rollback_if_changed_since_preview(self):
        self.export()
        preview = admin.import_knowledge(self.package, self.temp)
        original = gzip.decompress(self.package.read_bytes())
        changed = original.replace(b'CORPORATE LP', b'CONSUMER LP')
        self.package.write_bytes(gzip.compress(changed))
        with self.assertRaisesRegex(ValueError, 'changed'):
            admin.import_knowledge(self.package, self.temp, preview['digest'])
        self.assertEqual(exchange.history()[0], 0)

    def test_unknown_fields_rejected(self):
        self.export()
        record = json.loads(gzip.decompress(self.package.read_bytes())[len(exchange.HEADER):])
        record['profile']['serial'] = 'not allowed'
        self.package.write_bytes(gzip.compress(exchange.HEADER + json.dumps(record).encode()))
        with self.assertRaises(ValueError):
            admin.import_knowledge(self.package, self.temp)
        self.assertEqual(exchange.history()[0], 0)

    def test_failed_and_legacy_records_are_history_not_native_credit(self):
        self.record()
        with exchange.database() as db:
            db.execute('DELETE FROM repair_details')
        exchange.export_data(self.package)
        self.path = self.target
        preview = admin.import_knowledge(self.package, self.temp)
        self.assertEqual(preview['new'], 0)
        admin.import_knowledge(self.package, self.temp, preview['digest'])
        self.assertFalse((self.temp / learning.SHARED_NAME).exists())

    def test_no_empty_export(self):
        learning.analysis('HP', 1234, {}, {})
        with self.assertRaises(ValueError):
            exchange.export_data(self.package)
        self.assertFalse(self.package.exists())

    def test_history_groups_exact_content_not_version(self):
        for digest in ('1' * 64, '1' * 64, '2' * 64):
            self.record(digest)
        total, outputs, _, rows = exchange.history()
        self.assertEqual((total, outputs), (2, 2))
        self.assertEqual(sorted(row[8] for row in rows), [1, 2])
        self.record()  # Same sample but two full hashes: do not guess.
        self.assertEqual(exchange.history()[0], 3)

    def test_history_links_legacy_and_keeps_previous_attempts(self):
        self.record()
        self.record('1' * 64)
        with exchange.database() as db:
            cached = learning._new('repair', self.profile)
            cached.update(digest='1' * 64, result='output_reported', started_ms=cached['started_ms'] + 1000)
            learning.save_session(db, cached)
        total, outputs, _, rows = exchange.history()
        self.assertEqual((total, outputs), (1, 1))
        self.assertEqual(rows[0][8], 3)
        self.assertTrue(rows[0][9])
        self.assertEqual(len(rows[0][-1]), 3)

    def test_online_release_lists_profiles_without_local_sessions(self):
        self.export()
        preview = admin.import_knowledge(self.package, self.temp)
        admin.import_knowledge(self.package, self.temp, preview['digest'])
        with patch.object(learning, 'get_app_root', return_value=str(self.temp)):
            profiles, results, rows = exchange.online_history()
            self.assertEqual((profiles, results), (1, 2))
            self.assertEqual(rows[0][1:4], ('HP', '15.0.23.1706', 1))
            self.assertEqual(rows[0][-1][0], ('15.0.30.1716', 'native', 1, 0))
            self.assertEqual(exchange.history()[0], 0)
            with self.assertRaises(ValueError):
                exchange.export_data(self.temp / 'no_online_export.r1repair')
            old = json.loads(admin.release_bytes(self.temp))
            old.pop('labels')
            old['schema'] = 1
            (self.temp / learning.SHARED_NAME).write_text(json.dumps(old), encoding='utf-8')
            self.assertEqual(exchange.online_history()[0], 1)
            self.assertEqual(exchange.online_history()[2][0][1], '')

    def test_brand_catalog_backfills_and_filters_before_paging(self):
        for brand, version in [('HP', '15.0.23.1706'), ('Dell', '15.0.23.1706'),
                               ('Dell', '16.1.2.3'), ('', '15.0.23.1706')]:
            self.profile['brand'] = brand.upper()
            self.profile['version'] = version
            self.record()
        with exchange.database() as db:
            db.execute('DELETE FROM repair_profiles')
            db.execute('DELETE FROM repair_migrations')
        self.assertEqual(exchange.available_brands(), ['DELL', 'HP', 'UNKNOWN'])
        self.assertEqual(exchange.history(brand='Dell')[0], 2)
        self.assertEqual(exchange.history(brand='DELL', version='15.0')[0], 1)
        self.assertEqual(exchange.history(brand='UNKNOWN')[0], 1)
        self.assertEqual(exchange.history(brand='HP', version='16.1')[0], 0)
        self.assertEqual(exchange.history(version="' OR 1=1 --")[0], 0)
        with patch.object(exchange, 'PAGE', 1):
            for page in (0, 1):
                count, outputs, _, rows = exchange.history(page, 'DELL')
                self.assertEqual((count, outputs, len(rows), rows[0][1]), (2, 2, 1, 'DELL'))
        with exchange.database() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM repair_profiles').fetchone()[0], 4)
            self.assertEqual(db.execute('SELECT count(*) FROM sessions').fetchone()[0], 4)

    def test_online_brand_filters_are_independent(self):
        self.record()
        self.profile['brand'] = 'DELL'
        self.record()
        exchange.export_data(self.package)
        preview = admin.import_knowledge(self.package, self.temp)
        admin.import_knowledge(self.package, self.temp, preview['digest'])
        with patch.object(learning, 'get_app_root', return_value=str(self.temp)):
            self.assertEqual(exchange.available_brands(True), ['DELL', 'HP'])
            count, results, rows = exchange.online_history(brand='HP', version='23.1706')
            self.assertEqual((count, results, rows[0][1]), (1, 2, 'HP'))
            self.assertEqual(exchange.online_history(brand='Dell')[2][0][1], 'DELL')
            self.assertEqual(exchange.online_history(brand='ASUS')[0], 0)
            self.assertEqual(exchange.online_history(version='16.1')[0], 0)

    def test_unknown_brand_and_mismatched_labels_cannot_change_ranking(self):
        self.export()
        preview = admin.import_knowledge(self.package, self.temp)
        admin.import_knowledge(self.package, self.temp, preview['digest'])
        data = json.loads(admin.release_bytes(self.temp))
        profile_id = data['votes'][0][0]
        data['labels'][profile_id][0] = 'DELL'
        (self.temp / learning.SHARED_NAME).write_text(json.dumps(data), encoding='utf-8')
        with patch.object(learning, 'get_app_root', return_value=str(self.temp)):
            self.assertEqual(learning.rank_fit(self.tools, preview=self.profile), self.tools)
            self.assertFalse(learning._usable(dict(self.profile, brand='GENERIC')))
            self.assertFalse(learning._usable(dict(self.profile, brand='UNKNOWN')))

    def test_settings_and_history_panel(self):
        from PySide6.QtWidgets import QApplication
        from main import SettingsDialog
        from smart_repair_dialog import SmartRepairDialog
        app = QApplication.instance() or QApplication([])
        self.record()
        settings = SettingsDialog()
        settings.show()
        app.processEvents()
        self.assertTrue(settings.btn_smart_repair.isVisible())
        panel = SmartRepairDialog(settings)
        panel.show()
        end = time.monotonic() + 6
        while panel.job and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)
        self.assertIsNone(panel.job)
        self.assertTrue(panel.export_btn.isEnabled())
        self.assertFalse(hasattr(panel, 'import_btn'))
        self.assertFalse(hasattr(panel, 'choose_import'))
        self.assertFalse(hasattr(exchange, 'read_data'))
        self.assertEqual(panel.table.rowCount(), 1)
        self.assertIn('237', panel.details.toPlainText())
        self.assertIn('15.0.30.1716', panel.details.toPlainText())
        exchange.export_data(self.package)
        preview = admin.import_knowledge(self.package, self.temp)
        admin.import_knowledge(self.package, self.temp, preview['digest'])
        self.enterContext(patch.object(learning, 'get_app_root', return_value=str(self.temp)))
        for button, expected in [(panel.online_btn, 'Online'), (panel.local_btn, 'Local')]:
            button.click()
            end = time.monotonic() + 6
            while panel.job and time.monotonic() < end:
                app.processEvents()
                time.sleep(0.005)
            self.assertIsNone(panel.job)
            self.assertEqual(panel.table.rowCount(), 1)
            last_column = panel.table.columnCount() - 1
            self.assertEqual(panel.table.item(0, last_column).text(), expected)
            self.assertEqual(panel.export_btn.isVisible(), expected == 'Local')
            self.assertIn('15.0.30.1716', panel.details.toPlainText())
            self.assertEqual(panel.brand_box.itemData(1), 'HP')
            panel.brand_box.setCurrentIndex(1)
            end = time.monotonic() + 5
            while panel.job and time.monotonic() < end:
                app.processEvents()
                time.sleep(0.005)
            self.assertEqual(panel.total, 1)
            panel.version_box.setText('99.0')
            panel.filter_changed()
            end = time.monotonic() + 5
            while panel.job and time.monotonic() < end:
                app.processEvents()
                time.sleep(0.005)
            self.assertEqual(panel.table.rowCount(), 0)
            self.assertIn('No matches', panel.status.text())
        panel.reject()
        settings.reject()
        settings.deleteLater()
