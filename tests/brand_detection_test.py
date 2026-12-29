"""Content-only vendor identification. All images are synthetic; nothing is flashed."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from dmi_extractor import DMIExtractor


class BrandDetectionTests(unittest.TestCase):
    def assert_identity(self, content, expected):
        self.assertEqual(DMIExtractor.detect_brand(content), expected)
        for path in (
            'Dell Latitude 3420.BIN', 'HP EliteBook 850 G8.rom', 'Acer/backup.bin',
            'ASUS/Zenbook.bin', 'Lenovo/ThinkPad.bin', 'Surface Laptop.bin',
            'Apple/MacBook.bin', 'MSI Notebook.bin', 'HP/Dell/ASUS.bin',
            r'C:\Program Files\R1\backup.bin', 'ব্যাকআপ/নামহীন.bin',
        ):
            with self.subTest(path=path, expected=expected):
                self.assertEqual(DMIExtractor.detect_brand(content, file_path=path), expected)

    def test_absent_evidence_never_uses_a_brand_from_the_path(self):
        for data in (b'', b'\xff' * 8192, b'Intel\x00$FPT\x00_FVH'):
            self.assert_identity(data, 'Unknown')

    def test_internal_markers_survive_an_unrelated_name(self):
        cases = (
            (b'Dell Inc.\x00Latitude 3420', 'Dell'),
            (b'HP Inc.\x00HP EliteBook 850 G8 Notebook PC', 'HP'),
            (bytes.fromhex('B13EAB208F3C4C4AB87E372426066D97'), 'HP'),
            (b'LENOVO\0ThinkPad', 'Lenovo'),
            (b'ASUSTeK COMPUTER INC.', 'ASUS'),
            (b'Acer Incorporated', 'Acer'),
            (b'Micro-Star International', 'MSI'),
            (b'Microsoft Corporation\0Surface_Laptop_3_1867:1868\0', 'Surface'),
            (b'Apple Inc.', 'Apple'),
            (b'Apple ROM', 'Apple'),
        )
        for content, expected in cases:
            self.assert_identity(content, expected)

    def test_lower_scoring_model_and_wide_strings_do_not_lose_to_filenames(self):
        self.assert_identity(b'\x00Latitude 3420\x00', 'Dell')
        self.assert_identity('HP EliteBook 850 G8'.encode('utf-16-le'), 'HP')
        self.assert_identity(b'\x00Aspire VN7-572G\x00', 'Acer')

    def test_equal_evidence_does_not_use_path_or_registry_order(self):
        self.assert_identity(b'HP Inc.\0Dell Inc.\0', 'Unknown')
        self.assert_identity(b'Latitude\0EliteBook\0', 'Unknown')

    def test_legacy_argument_is_not_inspected(self):
        class NoHint:
            def __bool__(self):
                raise AssertionError('The detector checked the path')

            def __str__(self):
                raise AssertionError('The detector read the path')

        self.assertEqual(DMIExtractor.detect_brand(b'\xff' * 100, NoHint()), 'Unknown')

    def test_dmi_extraction_reads_internal_identity_not_parent_or_basename(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'HP' / 'EliteBook.bin'
            path.parent.mkdir()
            for contents, expected in (
                (b'\xff' * 8192, 'Unknown'),
                (b'Microsoft Corporation\0Surface_Go_2_1926\0', 'Surface'),
            ):
                path.write_bytes(contents)
                self.assertEqual(DMIExtractor.extract_info(str(path))['Brand'], expected)
                self.assertEqual(path.read_bytes(), contents)


class ProfileIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        from main import BiosServiceTool

        cls.app = QApplication.instance() or QApplication([])
        cls.window_class = BiosServiceTool

    def check_profile(self, contents, profile_brand, expected, mismatch):
        from PySide6.QtWidgets import QFileDialog, QMessageBox

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'Dell Latitude 3420.bin'
            target.write_bytes(contents)
            profile = Path(tmp) / 'Lenovo.dmi'
            profile.write_text(json.dumps({
                'fields': {}, 'signature': {'brand': profile_brand, 'file_size': len(contents)},
            }), encoding='utf-8')
            view = Mock()
            view.current_bios_file = str(target)
            view._surface_locked.return_value = False
            view.last_directory = tmp
            with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(profile), '')):
                with patch.object(QMessageBox, 'warning', return_value=QMessageBox.StandardButton.Yes) as warn:
                    self.window_class.load_dmi_handler(view)
            self.assertEqual(warn.called, mismatch)
            view._update_brand_tools.assert_called_once_with(expected)
            self.assertEqual(view._populate_dmi_panel.call_args.args[0], expected)
            self.assertEqual(target.read_bytes(), contents)

    def test_profile_verification_sees_the_end_of_the_image(self):
        contents = b'\xff' * (2 * 1024 * 1024) + b'HP Inc.\0HP EliteBook 850 G8'
        self.check_profile(contents, 'HP', 'HP', False)

    def test_loaded_profile_does_not_rebrand_the_target(self):
        self.check_profile(b'HP Inc.\x00', 'Dell', 'HP', True)
        self.check_profile(b'\xff' * 8192, 'Dell', 'Unknown', True)
