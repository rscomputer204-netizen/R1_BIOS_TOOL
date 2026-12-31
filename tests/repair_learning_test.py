"""Learning and Apply regression tests. All inputs and databases are disposable fixtures."""
import json
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import fit_automator as fit
import repair_learning as learning
import smart_repair_engine as engine


class LearningTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd()))
        self.root = Path(directory)
        self.db = self.root / 'test.sqlite3'
        self.writer = learning.Recorder(self.db)
        self.enterContext(patch.object(learning, '_recorder', self.writer))
        self.addCleanup(self.writer.flush, 3)
        self.meta = dict(version='15.0.23.1706', fitc_ver='15.0.23.1706', sku='Corporate LP',
                         chipset='TGP-LP', serial='SECRET_SERIAL', uuid='PRIVATE_UUID')
        self.source = str(self.root / 'CUSTOMER_FILE.bin')
        self.tool = str(self.root / '105. FIT v15.0.35.1951' / 'fit.exe')

    def query(self, query):
        self.assertTrue(self.writer.flush(3))
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute(query).fetchall()

    def analyze(self):
        regions = {'bios': {'index': 1, 'offset': 4096, 'size': 4096}}
        return learning.analysis('HP', 8192, regions, self.meta, self.tool)

    def test_metadata_only_and_no_feedback_from_preview(self):
        self.assertFalse(self.db.exists())
        profile = self.analyze()
        self.assertEqual(profile['image_size'], 8192)
        self.assertEqual(self.query('SELECT count(*) FROM attempts'), [(0,)])
        self.assertEqual(self.query('SELECT kind FROM sessions'), [('analysis',)])
        self.assertNotIn(b'SECRET_SERIAL', self.db.read_bytes())
        self.assertNotIn(b'PRIVATE_UUID', self.db.read_bytes())

    def test_failed_candidates_never_get_fallback_credit(self):
        profile = self.analyze()
        expected = {'success': True, 'output_path': self.source}

        def pipeline(*args):
            learning.components({'ME': 'PRIVATE_ME_15.0.55.2751.bin'})
            for i in range(1, 8):
                learning.begin('decompose', self.tool, i, 500, meta=self.meta)
                result = subprocess.CompletedProcess([], 1, 'Error 237: SECRET_MESSAGE', 'Error Code: 60683')
                learning.process(result)
                learning.end('missing_config')
            learning.method('runtime_reset')
            learning.verification({'fs_state': 'Configured', 'version': self.meta['version']})
            return expected

        with patch.object(engine, '_run_smart_repair_internal', side_effect=pipeline):
            got = engine.run_smart_repair(self.source, self.meta, print, learning_profile=profile)
        self.assertIs(got, expected)
        self.assertEqual(self.query('SELECT count(DISTINCT profile_key) FROM sessions'), [(1,)])
        rows = self.query('SELECT outcome, error_codes FROM attempts')
        self.assertEqual(rows, [('missing_config', '["237","60683"]')] * 7)
        self.assertEqual(self.query("SELECT method, verification, result FROM sessions WHERE kind='repair'"),
                         [('runtime_reset', 'CONFIGURED', 'output_reported')])
        for secret in (b'SECRET_MESSAGE', b'PRIVATE_ME', b'CUSTOMER_FILE', self.root.name.encode()):
            self.assertNotIn(secret, self.db.read_bytes())

    def test_decompile_loop_keeps_order_and_diagnostics(self):
        source = Path(self.source)
        source.write_bytes(b'SYNTHETIC')
        second = str(self.root / '104. FIT v15.0.30.1716' / 'fit.exe')
        candidates = [(123, self.tool), (100, second)]
        calls = []
        logs = []

        def run(cmd, **kwargs):
            calls.append(cmd[0])
            return subprocess.CompletedProcess(cmd, 1, 'Error 237: Invalid input', '')

        self.enterContext(patch.object(fit, 'run_me_analyzer_internal', return_value=self.meta))
        self.enterContext(patch.object(fit, 'find_fit_candidates', return_value=candidates))
        self.enterContext(patch.object(fit, 'get_short_path', side_effect=str))
        self.enterContext(patch.object(fit.subprocess, 'run', side_effect=run))

        @learning.observe_repair
        def simulate(path, meta):
            result = fit.execute_fit_decompile(path, meta['version'], self.root / 'stage', logs.append)
            return {'success': bool(result)}

        self.assertFalse(simulate(self.source, self.meta)['success'])
        self.assertEqual(calls, [self.tool, second])
        self.assertTrue(any('Attempt 2 of 2' in line for line in logs))
        recorded = self.query('SELECT candidate, tool_version, exit_code FROM attempts ORDER BY sequence')
        self.assertEqual(recorded, [(1, '15.0.35.1951', 1), (2, '15.0.30.1716', 1)])

    def test_separate_build_and_verification(self):
        @learning.observe_repair
        def simulate(path, meta):
            learning.begin('native_decompose', self.tool)
            learning.end('layout_validated')
            learning.begin('native_build', self.tool)
            learning.end('integrity_passed')
            learning.verification({})
            return {'success': True}

        simulate(self.source, self.meta)
        self.assertEqual(self.query('SELECT verification FROM sessions'), [('unknown',)])
        self.assertEqual(self.query('SELECT outcome FROM attempts ORDER BY sequence'),
                         [('layout_validated',), ('integrity_passed',)])

    def test_original_exception_propagates_without_blame(self):
        @learning.observe_repair
        def pipeline(path, meta):
            learning.begin('native_decompose', self.tool)
            raise NameError('original issue')

        with self.assertRaisesRegex(NameError, 'original issue'):
            pipeline(self.source, self.meta)
        self.assertEqual(self.query('SELECT outcome FROM attempts'), [('software_exception',)])
        self.assertIsNone(learning._current.get())

    def test_database_locked_and_recovery(self):
        self.analyze()
        self.assertTrue(self.writer.flush(3))
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('BEGIN EXCLUSIVE')
            self.analyze()
            self.assertTrue(self.writer.flush(3))
            self.assertEqual(self.writer.dropped, 1)
            db.rollback()
        self.analyze()
        self.assertEqual(self.query('SELECT count(*) FROM sessions'), [(2,)])

    def test_corruption_isolated(self):
        self.db.write_bytes(b'not a database' * 200)
        expected = {'success': False, 'status': 'unchanged'}
        with patch.object(engine, '_run_smart_repair_internal', return_value=expected):
            got = engine.run_smart_repair(self.source, self.meta, print)
        self.assertIs(got, expected)
        self.assertTrue(self.writer.flush(3))
        self.assertEqual(self.writer.dropped, 1)
        self.assertTrue(self.db.read_bytes().startswith(b'not a database'))

    def test_queue_saturation_does_not_wait(self):
        started = threading.Event()
        released = threading.Event()

        def blocked(*args):
            started.set()
            released.wait(3)

        writer = learning.Recorder(self.db, capacity=1)
        with patch.object(learning, '_store', side_effect=blocked):
            try:
                writer.submit({})
                self.assertTrue(started.wait(2))
                writer.submit({})
                writer.submit({})
                self.assertEqual(writer.dropped, 1)
            finally:
                released.set()
                self.assertTrue(writer.flush(3))

    def test_thread_isolation(self):
        gate = threading.Barrier(2, timeout=2)

        @learning.observe_repair
        def simulate(path, meta):
            learning.begin('decompose', self.tool)
            gate.wait()
            learning.end(meta['sku'])
            return {'success': False}

        threads = [threading.Thread(target=simulate, args=(self.source, {'sku': sku}))
                   for sku in ('A', 'B')]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(3)
        rows = self.query('SELECT profile_json, outcome FROM sessions JOIN attempts ON id = session_id')
        self.assertEqual(len(rows), 2)
        for profile, outcome in rows:
            self.assertEqual(json.loads(profile)['sku'], outcome)

    def train(self, source='input-a', state='Configured', method='native_fit', failed=False):
        profile = self.analyze()
        second = str(self.root / '104. FIT v15.0.30.1716' / 'fit.exe')
        package = '15.0.55.2751_COR_LP.bin'

        @learning.observe_repair
        def simulate(path, meta):
            learning.components({'ME': package})
            learning.method(method)
            learning.begin('native_decompose', self.tool, 1, 123, meta=meta)
            learning.end('decompose_failed')
            learning.begin('native_decompose', second, 2, 100, meta=meta)
            learning.process(subprocess.CompletedProcess([], 0, '', ''))
            learning.end('layout_validated')
            learning.begin('native_build', second, 2, 100)
            learning.process(subprocess.CompletedProcess([], 0, '', ''))
            learning.end('build_failed' if failed else 'integrity_passed')
            learning.verification(dict(fs_state=state, version='15.0.55.2751',
                                       sku=meta['sku'], is_valid_me=True))
            return {'success': not failed}

        simulate(self.source, self.meta, learning_profile=profile, learning_source=source)
        self.assertTrue(self.writer.flush(3))
        return profile, [(123, self.tool), (100, second)], package

    def test_native_ranking_survives_restart_and_tracks_new_results(self):
        profile, candidates, package = self.train()
        self.assertEqual(learning.rank_fit(candidates, preview=profile), candidates[::-1])
        with patch.object(learning, '_recorder', learning.Recorder(self.db)):
            self.assertEqual(learning.rank_fit(candidates, preview=profile), candidates[::-1])
        self.train()
        self.assertEqual(self.query('SELECT count(*) FROM learning_votes'), [(2,)])
        self.train(source='input-b')
        self.assertEqual(self.query('SELECT count(*) FROM learning_votes'), [(4,)])
        self.assertEqual(learning.rank_fit(candidates, preview=dict(profile, brand='DELL')), candidates)
        self.assertEqual(learning.rank_fit(candidates, preview=dict(profile, regions=[])), candidates)

    def test_failed_or_incomplete_runs_are_not_successes(self):
        for kwargs in ({'method': 'runtime_reset'}, {'state': 'Initialized'}, {'failed': True}):
            profile, candidates, package = self.train(**kwargs)
            self.assertEqual(learning.rank_fit(candidates, preview=profile), candidates)
        self.assertEqual(self.query('SELECT count(*) FROM learning_votes'), [(0,)])

    def test_fit_rebuild_loop_uses_learned_order_and_manual_override(self):
        profile, candidates, package = self.train()
        source = Path(self.source)
        source.write_bytes(b'SYNTHETIC')
        self.enterContext(patch.object(fit, 'get_app_root', return_value=str(self.root)))
        self.enterContext(patch.object(fit, 'run_me_analyzer_internal', return_value=self.meta))
        self.enterContext(patch.object(fit, 'find_fit_candidates', return_value=candidates))
        self.enterContext(patch.object(fit, 'get_short_path', side_effect=str))
        self.enterContext(patch.object(fit, 'sync_fit_logs_to_terminal'))
        commands = self.enterContext(patch.object(fit.subprocess, 'run'))
        commands.return_value = subprocess.CompletedProcess([], 1, 'Error 237', '')

        @learning.observe_repair
        def run(path, meta, selected, manual=None):
            learning.components({'ME': selected})
            success = fit.execute_fit_rebuild(path, {'ME': selected}, meta['version'],
                                              str(self.root / 'result.bin'), lambda line: None,
                                              custom_fit_exe=manual)
            return {'success': success}

        run(self.source, self.meta, package, learning_profile=profile)
        self.assertEqual([call.args[0][0] for call in commands.call_args_list], [candidates[1][1], self.tool])
        commands.reset_mock()
        run(self.source, self.meta, 'different.bin', learning_profile=profile)
        self.assertEqual(commands.call_args_list[0].args[0][0], self.tool)
        commands.reset_mock()
        manual = self.root / 'manual.exe'
        manual.touch()
        run(self.source, self.meta, package, manual=str(manual), learning_profile=profile)
        self.assertEqual([call.args[0][0] for call in commands.call_args_list], [str(manual)])

    def test_me_candidates_must_have_equal_compatibility_and_tool_available(self):
        profile, candidates, package = self.train()
        default = (820, (15, 0, 60, 1), self.root / '15.0.60.1.bin')
        chosen = (820, (15, 0, 55, 2751), self.root / package)

        @learning.observe_repair
        def simulate(path, meta):
            self.assertEqual(learning.rank_packages([default, chosen], candidates), [chosen, default])
            self.assertEqual(learning.rank_packages([default, chosen], candidates[:1]), [default, chosen])
            stronger = (900, default[1], default[2])
            self.assertEqual(learning.rank_packages([stronger, chosen], candidates), [stronger, chosen])
            return {'success': False}

        simulate(self.source, self.meta, learning_profile=profile)

    def test_locked_database_preserves_default_order(self):
        profile, candidates, package = self.train()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('BEGIN EXCLUSIVE')
            self.assertEqual(learning.rank_fit(candidates, preview=profile), candidates)
            db.rollback()
        self.assertEqual(learning.rank_fit(candidates, preview=profile), candidates[::-1])

    def test_sample_identity_ignores_file_name(self):
        data = b'x' * 65536
        self.assertEqual(learning.sample_id(data), learning.sample_id(memoryview(data)))
        self.assertNotEqual(learning.sample_id(data), learning.sample_id(b'y' + data[1:]))

    def test_exact_repeat_only_with_same_bios_tools_and_package(self):
        profile = self.analyze()
        digest = learning.file_identity(b'synthetic-original')
        sample = learning.sample_id(b'synthetic-original')
        package = '15.0.55.2751_COR_LP.bin'
        tool_files = []
        for number in range(7):
            exe = self.root / f'{number}. FIT v15.0.35.1951' / 'fit.exe'
            exe.parent.mkdir()
            exe.write_bytes(b'fixture')
            tool_files.append((100 - number, str(exe)))

        @learning.observe_repair
        def simulate(path, meta, repeated=False):
            learning.components({'ME': package})
            for stage, outcome in [('native_decompose', 'decompose_failed'), ('decompose', 'missing_config')]:
                decision = learning.reuse_failed_set(tool_files, stage, meta)
                self.assertEqual(bool(decision), repeated)
                if not decision:
                    for i, (_, tool) in enumerate(tool_files, 1):
                        learning.begin(stage, tool, i, 100, meta=dict(meta, type='Extracted'))
                        learning.process(subprocess.CompletedProcess([], 60683, 'Error 237', ''))
                        learning.end(outcome)
            learning.method('runtime_reset')
            learning.verification(dict(meta, is_valid_me=True, fs_state='Configured'))
            return {'success': True}

        options = dict(learning_profile=profile, learning_source=sample, learning_digest=digest)
        simulate(self.source, self.meta, **options)
        self.assertEqual(self.query('SELECT COUNT(*) FROM attempts'), [(14,)])
        plan = learning.previous_rejection(profile, sample, digest)
        self.assertTrue(plan)
        self.assertTrue(plan['stamp'])
        self.assertIsNone(learning.previous_rejection(profile, sample, '0' * 64))
        self.assertIsNone(learning.previous_rejection(dict(profile, brand='DELL'), sample, digest))
        simulate(self.source, self.meta, repeated=True, learning_repeat=plan, **options)
        self.assertEqual(self.query('SELECT COUNT(*) FROM attempts'), [(14,)])
        self.assertEqual(self.query('SELECT COUNT(*) FROM learning_votes'), [(0,)])
        self.assertTrue(learning.previous_rejection(profile, sample, digest))
        Path(tool_files[2][1]).write_bytes(b'updated tool')
        simulate(self.source, self.meta, learning_repeat=plan, **options)
        self.assertEqual(self.query('SELECT COUNT(*) FROM attempts'), [(28,)])

        # Older databases contain the sample and failed attempts, but no full hash.
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('DELETE FROM local_fit_identity')
            db.commit()
        self.assertIsNone(learning.previous_rejection(profile, sample, digest))
        simulate(self.source, self.meta, **options)
        self.assertTrue(self.writer.flush(3))
        self.assertTrue(learning.previous_rejection(profile, sample, digest))

    def test_legacy_and_preview_type_match(self):
        profile, candidates, package = self.train()
        extracted = dict(profile, type='EXTRACTED')
        self.assertEqual(learning.rank_fit(candidates, preview=extracted), candidates[::-1])
        self.assertEqual(learning.rank_fit(candidates, preview=dict(profile, type='REGION')), candidates)

    def test_partial_failure_not_reused(self):
        profile, candidates, package = self.train()
        self.assertIsNone(learning.previous_rejection(profile, 'input-a', 'a' * 64))
