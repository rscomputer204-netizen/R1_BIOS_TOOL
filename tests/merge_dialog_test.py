"""Offline tests using synthetic data only. No firmware tools or flashing."""
import hashlib
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

import firmware_merge as fm
from merge_dialog import MergeDialog


class Files(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd())))
        self.first = self.work / 'Primary & one.bin'
        self.second = self.work / 'EC data.rom'
        self.output = self.work / 'joined.full.bin'
        self.record = self.output.with_suffix('.xml')
        self.main_data = b'\x00\xff' + bytes(range(251)) * 5
        self.ec_data = b'\xff\x11\x02\x00\xee'
        self.first.write_bytes(self.main_data)
        self.second.write_bytes(self.ec_data)
        self.addCleanup(self.check_cleanup)

    def check_cleanup(self):
        self.assertEqual(list(self.work.rglob('.r1-pair-*')), [])

    def merge(self, mode='append'):
        pending = fm.prepare_merge(self.first, self.second, self.output, mode)
        self.addCleanup(pending.discard)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.record.exists())
        self.assertEqual(pending.commit(), (self.output, self.record))
        return fm.read_record(self.record)

    def split(self, **kwargs):
        pending = fm.prepare_split(self.output, self.record, self.work, **kwargs)
        self.addCleanup(pending.discard)
        return pending


class MergeRoundTrip(Files):
    def test_append_is_raw_concatenation_with_portable_byte_map(self):
        record = self.merge()
        self.assertEqual(self.output.read_bytes(), self.main_data + self.ec_data)
        self.assertEqual(record.mode, 'append')
        self.assertEqual(record.total, self.output.stat().st_size)
        self.assertEqual(record.image, self.output.name)
        xml = ET.fromstring(self.record.read_bytes())
        self.assertEqual(xml.get('version'), '2')
        self.assertEqual(xml.get('imagePath'), str(self.output.absolute()))
        self.assertEqual(record.image_path, str(self.output.absolute()))
        self.assertEqual(xml.get('recordSha256'), record.checksum())
        self.assertEqual([node.get('name') for node in xml], [self.first.name, self.second.name])
        for part, original in zip(record.parts, (self.first, self.second)):
            self.assertEqual(part.name, original.name)
            self.assertEqual(part.size, original.stat().st_size)
            self.assertEqual(part.digest, hashlib.sha256(original.read_bytes()).hexdigest())
        self.assertEqual([p.offset for p in record.parts], [0, len(self.main_data)])
        self.first.unlink()
        self.second.unlink()
        pending = self.split()
        self.assertFalse(pending.changed)
        main, ec = pending.commit()
        self.assertEqual((main.name, ec.name), (self.first.name, self.second.name))
        self.assertEqual((main.read_bytes(), ec.read_bytes()), (self.main_data, self.ec_data))

    def test_prepend_reconstructs_roles_instead_of_using_drop_order(self):
        record = self.merge('prepend')
        self.assertEqual(record.parts[0].role, 'secondary')
        self.assertEqual(record.parts[1].offset, len(self.ec_data))
        self.assertEqual(self.output.read_bytes(), self.ec_data + self.main_data)
        main, ec = self.split().commit()
        self.assertEqual(main.read_bytes(), self.main_data)
        self.assertEqual(ec.read_bytes(), self.ec_data)

    def test_edited_bytes_at_both_sides_of_boundary_require_approval(self):
        self.merge('prepend')
        with self.output.open('r+b') as stream:
            stream.seek(len(self.ec_data) - 1)
            stream.write(b'\xab\xcd')
        pending = self.split()
        self.assertEqual(pending.changed, ('secondary', 'primary'))
        with self.assertRaisesRegex(ValueError, 'Confirm'):
            pending.commit()
        self.assertFalse(pending.paths[0].parent.exists())
        main, ec = pending.commit(allow_edits=True)
        self.assertEqual(main.read_bytes(), b'\xcd' + self.main_data[1:])
        self.assertEqual(ec.read_bytes(), self.ec_data[:-1] + b'\xab')
        self.assertEqual(self.first.read_bytes(), self.main_data)
        self.assertEqual(self.second.read_bytes(), self.ec_data)

    def test_renamed_edit_changes_only_the_selected_part(self):
        self.merge()
        edited = self.work / 'edited BIOS.bin'
        edited.write_bytes(self.main_data + b'FIXED')
        pending = fm.prepare_split(edited, self.record, self.work)
        self.addCleanup(pending.discard)
        self.assertEqual(pending.changed, ('secondary',))
        main, ec = pending.commit(allow_edits=True)
        self.assertEqual(main.read_bytes(), self.main_data)
        self.assertEqual(ec.read_bytes(), b'FIXED')
        self.assertEqual(self.output.read_bytes(), self.main_data + self.ec_data)

    def test_same_basenames_and_repeated_split_never_overwrite(self):
        self.second.parent.joinpath('other').mkdir()
        self.second = self.second.rename(self.work / 'other' / self.first.name)
        self.merge()
        main, ec = self.split().commit()
        self.assertNotEqual(main.name.casefold(), ec.name.casefold())
        self.assertEqual(main.read_bytes(), self.main_data)
        self.assertEqual(ec.read_bytes(), self.ec_data)
        main.write_bytes(b'keep me')
        second_main, second_ec = self.split().commit()
        self.assertNotEqual(main.parent, second_main.parent)
        self.assertEqual(second_ec.read_bytes(), self.ec_data)
        self.assertEqual(main.read_bytes(), b'keep me')

    def test_both_truncation_and_extra_padding_are_rejected(self):
        self.merge()
        binary = self.output.read_bytes()
        for invalid in (binary[:-1], binary + b'\xff'):
            self.output.write_bytes(invalid)
            with self.assertRaisesRegex(ValueError, 'Size mismatch'):
                self.split()
        self.assertFalse(list(self.work.glob('*_split*')))

    def test_existing_output_and_existing_xml_are_preserved(self):
        for occupied in (self.output, self.record, self.first, self.second):
            if not occupied.exists():
                occupied.write_bytes(b'preserve')
            before = occupied.read_bytes()
            with self.assertRaises(FileExistsError):
                fm.prepare_merge(self.first, self.second, self.output if occupied == self.record else occupied)
            self.assertEqual(occupied.read_bytes(), before)
            if occupied in (self.output, self.record):
                occupied.unlink()
        self.assertFalse(self.output.exists())

    def test_xml_created_by_someone_else_during_merge_rolls_back_binary(self):
        pending = fm.prepare_merge(self.first, self.second, self.output)
        self.addCleanup(pending.discard)
        self.record.write_bytes(b'other process')
        with self.assertRaises(OSError):
            pending.commit()
        self.assertFalse(self.output.exists())
        self.assertEqual(self.record.read_bytes(), b'other process')

    def test_stopped_merge_and_split_leave_no_partial_output(self):
        with self.assertRaises(fm.Cancelled):
            fm.prepare_merge(self.first, self.second, self.output, stopped=lambda: True)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.record.exists())
        self.merge()
        steps = []
        with self.assertRaises(fm.Cancelled):
            self.split(progress=steps.append, stopped=lambda: bool(steps))
        self.assertFalse(list(self.work.glob('*_split*')))

    def test_failed_second_output_rolls_back_split_directory(self):
        self.merge()
        pending = self.split()
        write = fm._publish

        def fail_second(source, destination):
            if source.name == '1':
                raise OSError('Simulated disk failure')
            write(source, destination)

        with patch.object(fm, '_publish', side_effect=fail_second):
            with self.assertRaisesRegex(OSError, 'disk failure'):
                pending.commit()
        self.assertFalse(pending.paths[0].parent.exists())

    def test_unsupported_extensions_cannot_create_executable_outputs(self):
        self.second = self.second.rename(self.work / 'input.cmd')
        self.merge()
        _, second = self.split().commit()
        self.assertEqual(second.suffix, '.bin')
        self.assertEqual(second.read_bytes(), self.ec_data)

    def test_read_in_chunks_handles_uneven_boundaries(self):
        progress = []
        with patch.object(fm, 'CHUNK', 17):
            self.merge()
            pending = self.split(progress=progress.append)
            a, b = pending.commit()
        self.assertEqual(progress, sorted(progress))
        self.assertEqual(progress[-1], 100)
        self.assertEqual(a.read_bytes() + b.read_bytes(), self.output.read_bytes())

    def test_empty_missing_and_invalid_merge_mode(self):
        self.first.write_bytes(b'')
        with self.assertRaises(ValueError):
            fm.prepare_merge(self.first, self.second, self.output)
        self.first.unlink()
        with self.assertRaises(OSError):
            fm.prepare_merge(self.first, self.second, self.output)
        with self.assertRaises(ValueError):
            fm.prepare_merge(self.first, self.second, self.output, mode='invalid')


class RecordChecks(Files):
    def test_reject_invalid_or_unrelated_xml_and_oversized_documents(self):
        for data in (b'', b'<not-a-map/>', b'<R1Merge', b'<!DOCTYPE x><x/>',
                     b'x' * (fm.MAX_XML + 1), b'\xff\xff'):
            self.record.write_bytes(data)
            with self.assertRaises(ValueError):
                fm.read_record(self.record)

    def test_reject_gaps_overlap_bad_order_size_and_untrusted_names(self):
        self.merge()
        valid = self.record.read_bytes()
        for position, field, value in (
            (None, 'version', '3'), (None, 'mode', 'prepend'), (None, 'totalBytes', '55'),
            (0, 'offset', '1'), (1, 'offset', '0'), (1, 'offset', '999999999'),
            (0, 'role', 'secondary'), (1, 'sha256', 'missing'), (0, 'size', '-2'),
            (1, 'size', '0'), (1, 'size', '9' * 100), (0, 'name', '../outside.bin'),
            (1, 'name', r'..\outside.bin'), (1, 'name', 'NUL.bin'), (1, 'name', 'x:stream'),
        ):
            with self.subTest(field=field, value=value):
                root = ET.fromstring(valid)
                node = root if position is None else root[position]
                node.set(field, value)
                self.record.write_bytes(ET.tostring(root))
                with self.assertRaises(ValueError):
                    fm.read_record(self.record)

    def test_v2_detects_a_shifted_boundary_even_when_total_is_identical(self):
        self.merge()
        root = ET.fromstring(self.record.read_bytes())
        shifted = len(self.main_data) - 1
        root[0].set('size', str(shifted))
        root[1].set('offset', str(shifted))
        root[1].set('size', str(len(self.ec_data) + 1))
        self.record.write_bytes(ET.tostring(root))
        with self.assertRaisesRegex(ValueError, 'changed or is damaged'):
            self.split()
        self.assertFalse(list(self.work.glob('*_split*')))

    def test_xml_path_or_part_hash_damage_is_rejected(self):
        self.merge()
        valid = self.record.read_bytes()
        for key in ('imagePath', 'recordSha256', 'sha256'):
            with self.subTest(key=key):
                xml = ET.fromstring(valid)
                if key == 'imagePath':
                    xml.set(key, str(self.work / 'other' / self.output.name))
                elif key == 'sha256':
                    xml[0].set(key, '0' * 64)
                else:
                    xml.set(key, '0' * 64)
                self.record.write_bytes(ET.tostring(xml))
                with self.assertRaises(ValueError):
                    fm.read_record(self.record)

    def test_no_auto_lookup_for_network_device_relative_or_traversal_paths(self):
        record = self.merge()
        for location in (r'\\server\share\joined.full.bin', r'\\?\C:\temp\joined.full.bin',
                         'joined.full.bin', str(self.work / '..' / self.output.name)):
            with self.subTest(location=location), patch.object(Path, 'lstat') as probe:
                other = fm.MergeRecord(record.image, record.mode, record.parts, location)
                self.assertIsNone(fm.find_recorded_image(self.record, other))
                probe.assert_not_called()

    def test_changes_during_user_review_block_publication(self):
        self.merge()
        self.output.write_bytes(b'Q' * self.output.stat().st_size)
        pair = self.split()
        self.assertTrue(pair.changed)
        self.output.write_bytes(b'truncated')
        with self.assertRaisesRegex(ValueError, 'changed'):
            pair.commit(allow_edits=True)
        self.assertFalse(list(self.work.glob('*_split*')))

    def test_xml_changed_during_review_cannot_redirect_output(self):
        self.merge()
        pair = self.split()
        xml = ET.fromstring(self.record.read_bytes())
        xml[1].set('name', 'changed.bin')
        self.record.write_bytes(ET.tostring(xml))
        with self.assertRaises(ValueError):
            pair.commit()
        self.assertFalse(list(self.work.glob('*_split*')))

    def test_prepared_part_truncation_is_caught_before_publishing(self):
        self.merge()
        pair = self.split()
        (Path(pair.staging.name) / '1').write_bytes(b'bad')
        with self.assertRaisesRegex(ValueError, 'size changed'):
            pair.commit()
        self.assertFalse(list(self.work.glob('*_split*')))

    def test_changed_xml_after_preview_is_not_used(self):
        preview = self.merge()
        root = ET.fromstring(self.record.read_bytes())
        root[0].set('name', 'other.bin')
        self.record.write_bytes(ET.tostring(root))
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.split(expected=preview)


class WindowChecks(Files):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        super().setUp()
        self.dialog = MergeDialog()
        self.addCleanup(self.dialog.close)
        self.dialog.show()
        self.app.processEvents()
        self.dialog._zone1.set_file(self.first)
        self.dialog._zone2.set_file(self.second)

    def wait(self):
        deadline = time.monotonic() + 6
        while self.dialog._job is not None:
            self.assertLess(time.monotonic(), deadline)
            QTest.qWait(10)
        self.app.processEvents()

    def click_merge(self, name):
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(name), '')):
            self.dialog._merge_btn.click()
            self.wait()

    def click_split(self, folder):
        with patch.object(QFileDialog, 'getExistingDirectory', return_value=str(folder)):
            self.dialog._split_btn.click()
            self.wait()

    def save_suggested_pair(self, expected):
        def use_suggestion(parent, title, suggested, filters, **options):
            return suggested, 'Binary files (*.bin)'

        with patch.object(QFileDialog, 'getSaveFileName', side_effect=use_suggestion) as save:
            self.dialog._merge_btn.click()
            self.wait()
        save.assert_called_once()
        self.assertEqual(Path(save.call_args.args[2]), expected)
        self.assertTrue(expected.is_file(), self.dialog._info_lbl.text())
        xml = expected.with_suffix('.xml')
        self.assertTrue(xml.is_file())
        record = fm.read_record(xml)
        self.assertEqual(record.image, expected.name)
        self.assertEqual(record.total, expected.stat().st_size)
        self.assertEqual(self.dialog._image_zone.path, expected)
        self.assertEqual(self.dialog._xml_zone.path, xml)
        return record

    def test_default_merge_name_and_one_save_for_binary_and_xml(self):
        expected = self.work / 'Primary & one_Merged.bin'
        record = self.save_suggested_pair(expected)
        self.assertEqual(expected.read_bytes(), self.main_data + self.ec_data)
        self.assertEqual(record.mode, 'append')
        self.assertEqual(self.first.read_bytes(), self.main_data)
        self.assertEqual(self.second.read_bytes(), self.ec_data)
        self.dialog._splitter_btn.click()
        self.assertTrue(self.dialog._split_btn.isEnabled())

    def test_prepend_from_different_folders_still_uses_primary_name_and_folder(self):
        source_dir = self.work / 'Board files'
        source_dir.mkdir()
        primary = self.first.rename(source_dir / 'Main বোর্ড.rev.2.BIN')
        self.dialog._zone1.set_file(primary)
        self.dialog._zone2.set_file(self.second)
        self.dialog._mode_combo.setCurrentIndex(1)
        expected = source_dir / 'Main বোর্ড.rev.2_Merged.bin'
        record = self.save_suggested_pair(expected)
        self.assertEqual(record.mode, 'prepend')
        self.assertEqual(expected.read_bytes(), self.ec_data + self.main_data)
        self.assertEqual(record.by_role[0].name, primary.name)
        self.assertEqual(list(self.work.glob('*.xml')), [])

    def test_suggestion_skips_names_taken_by_either_binary_or_xml(self):
        existing_xml = self.work / 'Primary & one_Merged.xml'
        existing_binary = self.work / 'Primary & one_Merged (2).bin'
        existing_xml.write_bytes(b'keep XML')
        existing_binary.write_bytes(b'keep binary')
        self.save_suggested_pair(self.work / 'Primary & one_Merged (3).bin')
        self.assertEqual(existing_xml.read_bytes(), b'keep XML')
        self.assertEqual(existing_binary.read_bytes(), b'keep binary')
        self.assertFalse(existing_xml.with_suffix('.bin').exists())
        self.assertFalse(existing_binary.with_suffix('.xml').exists())

    def test_user_chosen_name_and_folder_apply_to_both_files(self):
        destination = self.work / 'Saved copies'
        destination.mkdir()
        selected = destination / 'Custom.v2.rom'
        self.click_merge(selected)
        self.assertEqual(selected.read_bytes(), self.main_data + self.ec_data)
        self.assertEqual(fm.read_record(destination / 'Custom.v2.xml').image, selected.name)
        self.assertEqual(list(self.work.glob('*.xml')), [])

    def test_merge_record_preloaded_on_splitter_and_order_restored(self):
        d = self.dialog
        d._mode_combo.setCurrentIndex(1)
        self.click_merge(self.output)
        self.assertTrue(self.record.is_file())
        d._splitter_btn.click()
        self.assertEqual(d._image_zone.path, self.output)
        self.assertEqual(d._xml_zone.path, self.record)
        self.assertTrue(d._split_btn.isEnabled())
        self.assertEqual(d._record.mode, 'prepend')
        self.click_split(self.work)
        self.assertEqual((d._folder / self.first.name).read_bytes(), self.main_data)
        self.assertEqual((d._folder / self.second.name).read_bytes(), self.ec_data)

    def test_xml_sibling_is_found_and_wrong_size_blocks_split(self):
        self.merge()
        d = self.dialog
        d._splitter_btn.click()
        d._image_zone.set_file(self.output)
        self.assertEqual(d._xml_zone.path, self.record)
        self.assertTrue(d._split_btn.isEnabled())
        self.output.write_bytes(b'bad length')
        d._image_zone.set_file(self.output)
        self.assertFalse(d._split_btn.isEnabled())
        self.assertIn('mismatch', d._info_lbl.text())

    def test_manual_xml_for_renamed_image_and_both_confirmation_paths(self):
        self.merge()
        edited = self.work / 'edited.bin'
        edited.write_bytes(self.main_data + b'FIXED')
        d = self.dialog
        d._splitter_btn.click()
        d._xml_zone.set_file(self.record)
        d._image_zone.set_file(edited)
        self.assertTrue(d._split_btn.isEnabled())
        with patch.object(d, '_confirm_edits', return_value=False) as ask:
            self.click_split(self.work)
            ask.assert_called_once()
        self.assertFalse(list(self.work.glob('*_split*')))
        with patch.object(d, '_confirm_edits', return_value=True) as ask:
            self.click_split(self.work)
            ask.assert_called_once()
        self.assertEqual((d._folder / self.second.name).read_bytes(), b'FIXED')
        self.assertEqual(self.second.read_bytes(), self.ec_data)

    def test_xml_first_loads_saved_location_even_if_xml_has_moved(self):
        self.merge('prepend')
        folder = self.work / 'moved record'
        folder.mkdir()
        moved_xml = self.record.rename(folder / 'alternate name.xml')
        d = self.dialog
        d._splitter_btn.click()
        d._xml_zone.set_file(moved_xml)
        self.assertEqual(d._image_zone.path, self.output)
        self.assertFalse(d._manual_image)
        self.assertTrue(d._split_btn.isEnabled())
        self.click_split(self.work)
        self.assertEqual((d._folder / self.first.name).read_bytes(), self.main_data)
        self.assertEqual((d._folder / self.second.name).read_bytes(), self.ec_data)

    def test_rebuild_in_place_with_both_parts_changed_keeps_the_new_bytes(self):
        self.merge('prepend')
        replacement = b'R' * len(self.ec_data) + b'B' * len(self.main_data)
        self.output.write_bytes(replacement)
        d = self.dialog
        d._splitter_btn.click()
        d._xml_zone.set_file(self.record)
        with patch.object(d, '_confirm_edits', return_value=True) as confirm:
            self.click_split(self.work)
            confirm.assert_called_once()
        self.assertEqual((d._folder / self.second.name).read_bytes(), b'R' * len(self.ec_data))
        self.assertEqual((d._folder / self.first.name).read_bytes(), b'B' * len(self.main_data))
        self.assertEqual(self.first.read_bytes(), self.main_data)
        self.assertEqual(self.second.read_bytes(), self.ec_data)

    def test_manual_rebuild_selected_before_xml_has_priority_over_saved_original(self):
        self.merge()
        rebuilt = self.work / 'new build.bin'
        rebuilt.write_bytes(self.main_data + b'BUILT')
        d = self.dialog
        d._splitter_btn.click()
        d._image_zone.set_file(rebuilt)
        d._xml_zone.set_file(self.record)
        self.assertEqual(d._image_zone.path, rebuilt)
        self.assertTrue(d._manual_image)
        with patch.object(d, '_confirm_edits', return_value=True) as confirm:
            self.click_split(self.work)
            confirm.assert_called_once()
        self.assertEqual((d._folder / self.second.name).read_bytes(), b'BUILT')

    def test_missing_merged_file_prompts_and_allows_manual_selection(self):
        self.merge()
        moved = self.output.rename(self.work / 'moved.bin')
        d = self.dialog
        d._splitter_btn.click()
        d._xml_zone.set_file(self.record)
        self.assertIsNone(d._image_zone.path)
        self.assertTrue(d._split_btn.isEnabled())
        with patch.object(QMessageBox, 'warning') as warning, patch.object(QFileDialog, 'getExistingDirectory') as picker:
            d._split_btn.click()
            warning.assert_called_once()
            self.assertIn('Merged file not loaded', warning.call_args.args[2])
            picker.assert_not_called()
        d._image_zone.set_file(moved)
        self.assertEqual(d._xml_zone.path, self.record)
        self.click_split(self.work)
        self.assertEqual((d._folder / self.first.name).read_bytes(), self.main_data)

    def test_missing_both_or_xml_only_prompts_without_choosing_destination(self):
        d = self.dialog
        d._splitter_btn.click()
        with patch.object(QMessageBox, 'warning') as warning, patch.object(QFileDialog, 'getExistingDirectory') as picker:
            d._split_btn.click()
            self.assertIn('Merged file and XML record not loaded', warning.call_args.args[2])
            d._image_zone.set_file(self.first)
            d._split_btn.click()
            self.assertIn('XML record not loaded', warning.call_args.args[2])
            self.assertEqual(warning.call_count, 2)
            picker.assert_not_called()
        self.assertIsNone(d._job)

    def test_stale_auto_selection_is_cleared_for_bad_or_missing_record(self):
        self.merge()
        d = self.dialog
        d._splitter_btn.click()
        d._xml_zone.set_file(self.record)
        self.assertEqual(d._image_zone.path, self.output)
        invalid = self.work / 'broken.xml'
        invalid.write_bytes(b'<invalid/>')
        d._xml_zone.set_file(invalid)
        self.assertIsNone(d._image_zone.path)
        self.assertIsNone(d._record)
        d._xml_zone.set_file(self.record)
        self.assertEqual(d._image_zone.path, self.output)
        self.output.unlink()
        with patch.object(QMessageBox, 'warning') as warn:
            d._split_btn.click()
            self.assertIn('Merged file not loaded', warn.call_args.args[2])

    def test_legacy_xml_uses_its_sibling_and_requires_confirmation(self):
        original = self.merge()
        legacy = fm.MergeRecord(original.image, original.mode, original.parts)
        self.record.write_bytes(legacy.xml())
        d = self.dialog
        d._splitter_btn.click()
        d._xml_zone.set_file(self.record)
        self.assertEqual(d._image_zone.path, self.output)
        self.assertIsNone(d._record.image_path)
        with patch.object(d, '_confirm_edits', return_value=False) as confirm:
            self.click_split(self.work)
            confirm.assert_called_once()
        self.assertFalse(list(self.work.glob('*_split*')))

    def test_replacing_the_preloaded_merge_with_a_renamed_rebuild_keeps_xml(self):
        self.click_merge(self.output)
        new_image = self.work / 'edited.bin'
        new_image.write_bytes(self.main_data + b'FIXED')
        d = self.dialog
        d._splitter_btn.click()
        d._image_zone.set_file(new_image)
        self.assertEqual(d._image_zone.path, new_image)
        self.assertEqual(d._xml_zone.path, self.record)
        self.assertTrue(d._split_btn.isEnabled())

    def test_cancelled_save_dialog_never_writes_either_file(self):
        self.click_merge('')
        self.assertFalse(self.record.exists())
        self.assertFalse(self.output.exists())
        self.merge()
        self.dialog._splitter_btn.click()
        self.dialog._image_zone.set_file(self.output)
        self.click_split('')
        self.assertFalse(list(self.work.glob('*_split*')))
