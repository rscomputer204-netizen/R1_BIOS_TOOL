"""Offline Surface service checks. No vendor executables, customer dumps or hardware."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import surface_repair as service
from surface_identity import SurfaceInfo


class SurfaceCopyTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.folder = Path(self.directory.name)
        self.size = 192 * 1024
        self.source = bytes((index % 243 for index in range(4096))) * 48
        self.base = 64 * 1024
        self.unit = 12 * 4096
        self.first = self.base
        self.second = self.first + self.unit
        self.profile = {
            'bios_start': self.base,
            'me_start': 4096,
            'model': 'Surface test fixture',
            'blocks': [
                {
                    'starts': [0, self.unit],
                    'size': self.unit,
                    'hash': service._digest(self.source[self.first:self.second]),
                },
                {
                    'starts': [2 * self.unit],
                    'size': 4096,
                    'hash': service._digest(self.source[-4096:]),
                },
            ],
        }
        self.identity = SurfaceInfo('Surface test fixture', '', 'Test')
        self.size_patch = patch.object(service, 'SIZE', self.size)
        self.size_patch.start()
        self.addCleanup(self.size_patch.stop)

    def change(self, *positions):
        data = bytearray(self.source)
        for pos in positions:
            data[pos] ^= 1
        return bytes(data)

    def inspect(self, data, donor=None):
        return service._rg_review(data, self.identity, self.profile, donor)

    def test_intact_backup_is_not_reported_as_repaired(self):
        plan = self.inspect(self.source)
        self.assertFalse(plan.buildable or plan.needs_reference)
        with self.assertRaises(service.RepairError):
            service.build_copy(self.source, plan)

    def test_one_bad_mirror_restores_only_the_mismatched_volume(self):
        data = self.change(self.first + 32, self.first + 4000)
        plan = self.inspect(data)
        self.assertTrue(plan.buildable)
        self.assertFalse(plan.needs_reference)
        copy = service._restore(data, plan, self.profile, None)
        self.assertEqual(copy.image, self.source)
        self.assertNotEqual(copy.hash, plan.source_hash)

    def test_external_reference_never_copies_other_device_data(self):
        data = self.change(self.first + 91, self.second + 91)
        plan = self.inspect(data)
        self.assertTrue(plan.needs_reference)
        self.assertFalse(plan.buildable)
        donor = self.change(self.size - 12)[self.base:]
        replacement = self.inspect(data, donor)
        self.assertTrue(replacement.buildable)
        output = service._restore(data, replacement, self.profile, donor)
        self.assertEqual(output.image, self.source)
        self.assertNotEqual(output.image[-12:], donor[-12:])

    def test_bad_reference_and_truncation_are_rejected(self):
        data = self.change(self.first + 17, self.second + 17)
        for donor in (data[self.base:], self.source[self.base:-8]):
            with self.assertRaises(service.RepairError):
                self.inspect(data, donor)
        with self.assertRaises(service.RepairError):
            service.inspect_backup(self.source[:-1], 'rg')

    def test_wrong_model_rejected_even_when_lengths_match(self):
        other = dict(self.profile, model='Surface wrong model')
        with patch.object(service, '_profile', return_value=other):
            with self.assertRaises(service.RepairError):
                self.inspect(self.source, self.source)

    def test_unrelated_revision_and_missing_anchors_block_repair(self):
        sectors = [self.first + n * 4096 for n in range(9)]
        with self.assertRaises(service.RepairError):
            self.inspect(self.change(*sectors))
        unrecognized = self.change(self.first, self.second, self.second + self.unit)
        with self.assertRaises(service.RepairError):
            self.inspect(unrecognized, self.source[self.base:])

    def test_stale_review_cannot_be_reused(self):
        data = self.change(self.first + 154)
        plan = self.inspect(data)
        new_data = self.change(self.first + 154, self.size - 5)
        with patch.object(service, 'inspect_backup', return_value=self.inspect(new_data)):
            with self.assertRaises(service.RepairError):
                service.build_copy(new_data, plan)

    def test_checked_copy_is_exclusive_and_bound_to_source(self):
        data = self.change(self.first + 20)
        candidate = service._restore(data, self.inspect(data), self.profile, None)
        output = self.folder / 'new.bin'
        original = self.folder / 'original.bin'
        original.write_bytes(data)
        with self.assertRaises(FileExistsError):
            candidate.save(original, data)
        self.assertEqual(original.read_bytes(), data)
        with self.assertRaises(service.RepairError):
            candidate.save(output, self.source)
        with self.assertRaises(service.RepairError):
            replace(candidate, hash='invalid').save(output, data)
        with self.assertRaises(service.RepairError):
            candidate.save(self.folder / 'new.exe', data)
        self.assertFalse(output.exists())
        candidate.save(output, data)
        self.assertEqual(output.read_bytes(), self.source)
        with self.assertRaises(FileExistsError):
            candidate.save(output, data)

    def test_unknown_and_oversized_components_rejected(self):
        file = self.folder / 'test-component'
        file.write_bytes(b'fixture')
        valid = service._digest(b'fixture')
        self.assertEqual(service._component(file, valid, 7, 'Test'), b'fixture')
        for pin, size in ((valid, 6), ('different', 7)):
            with self.assertRaises(service.RepairError):
                service._component(file, pin, size, 'Test')

    def test_fit_does_not_inherit_the_application_qt_backend(self):
        settings = {
            'QT_QPA_PLATFORM': 'offscreen',
            'QT_PLUGIN_PATH': 'test-qt',
            'QT_QPA_PLATFORM_PLUGIN_PATH': 'another-qt',
            'PYTHONPATH': 'host-interpreter',
        }
        with patch.dict(os.environ, settings):
            env = service._fit_environment(self.folder)
            self.assertFalse(set(settings).intersection(env))
            self.assertEqual(env['TMP'], str(self.folder))
            self.assertEqual(os.environ['QT_QPA_PLATFORM'], 'offscreen')

    def test_unknown_or_new_fit_warning_blocks_export(self):
        signing = 'Warning: OEM Signing is Disabled'
        for warning in (signing, 'Warning: unknown firmware settings'):
            with self.assertRaises(service.RepairError):
                service._warning_note([warning], [])
        note = service._warning_note([signing], [signing])
        self.assertIn('already reported', note)

    def test_rejected_fit_process_never_falls_back(self):
        failed = SimpleNamespace(returncode=1, stdout=b'Error: unavailable')
        with patch.object(service.subprocess, 'run', return_value=failed) as launch:
            with self.assertRaises(service.RepairError):
                service._run_fit(self.folder, [])
            self.assertEqual(launch.call_count, 1)


class SurfaceProfileTests(unittest.TestCase):
    def test_reviewed_profiles_exclude_unmapped_ranges(self):
        catalog = service._manifest()
        self.assertEqual(len(catalog['profiles']), 3)
        for board in catalog['profiles']:
            self.assertLess(board['me_start'], board['bios_start'])
            self.assertIn(board['branch'], catalog['tools'])
            end = board['bios_start']
            for block in board['blocks']:
                for offset in block['starts']:
                    start = board['bios_start'] + offset
                    self.assertGreaterEqual(start, end)
                    end = start + block['size']
                    self.assertLessEqual(end, service.SIZE)

    def test_wrong_descriptor_and_generic_surface_are_not_eligible(self):
        info = SurfaceInfo('Surface Laptop Go', 'Surface_Laptop_Go_1943', 'Test')
        self.assertFalse(service.available(bytes(service.SIZE), info))
        self.assertFalse(service.available(bytes(4096), info))
        self.assertFalse(service.available(bytes(service.SIZE), None))


if __name__ == '__main__':
    unittest.main()
