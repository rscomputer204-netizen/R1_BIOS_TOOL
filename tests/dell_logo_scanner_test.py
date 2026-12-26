"""Offline Dell gallery checks with generated images and artificial volumes."""
from collections import Counter
import hashlib
import io
import itertools
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PIL import Image
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import dell_logo_scanner as scanner
import hp_logo_images as artwork
from hp_logo_preview import DellLogoPreview
from lenovo_logo_scanner import scan_lenovo_logos

if __package__:
    from . import hp_logo_scanner_test as fixtures
else:
    import hp_logo_scanner_test as fixtures


PRIMARY = UUID('eb3001d5-f827-4938-95e2-5c8f644b966f').bytes_le
SECONDARY = UUID('b032f8fe-e00e-4d89-ad46-2bc87b526c1d').bytes_le
UI = UUID('ff8124dd-34d8-4cf8-9c6f-df6fce3a9f13').bytes_le
OTHER = fixtures.OTHER
container, resource = fixtures.container, fixtures.resource


def dell(payload, model=b'Latitude 5420'):
    return b'Dell Inc.\0' + model + b'\0' + payload


def bitmap(bits=4, palette=3, size=(49, 37)):
    art = Image.new('RGB', size, 'black')
    art.putpixel((0, 0), (255, 255, 255))
    return artwork._bitmap(art, bits, palette)


def efi_picture(slot, image):
    # Single-literal blocks keep a large solid BMP fixture small on disk.
    data = fixtures.section(0x19, image)
    blocks = []
    for value, run in itertools.groupby(data):
        length = sum(1 for _ in run)
        while length:
            count = min(length, 65535)
            blocks.append(f'{count:016b}{0:010b}{0:09b}{value:09b}{0:08b}')
            length -= count
    bits = ''.join(blocks)
    bits += '0' * (-len(bits) % 8)
    payload = int(bits, 2).to_bytes(len(bits) // 8, 'big')
    header = struct.pack('<IBII', len(data), 1, len(payload), len(data))
    return fixtures.entry(slot, fixtures.section(1, header + payload))


class DellScannerTests(unittest.TestCase):
    def test_slot_not_square_dimensions_identifies_boot_copies(self):
        pixels = bitmap()
        inner = container(resource(SECONDARY, pixels), resource(UI, pixels))
        data = dell(container(efi_picture(PRIMARY, pixels)) + fixtures.compressed(inner) + pixels)
        result = scanner.scan_dell_logos(data)
        self.assertEqual(result.model, 'Latitude 5420')
        self.assertEqual([p.category for p in result.images], ['Boot logo', 'Boot logo', 'Setup UI', 'Other icon'])
        self.assertEqual([p.compression for p in result.images[:2]], ['EFI', 'LZMA'])
        self.assertEqual(len(result.logos), 1)
        self.assertEqual(result.logos[0].sha256, hashlib.sha256(pixels).hexdigest())
        self.assertFalse(result.warnings)

    def test_large_efi_bitmap_exception_is_restricted_to_dell_logo_slots(self):
        stream = io.BytesIO()
        Image.new('RGB', (900, 800), 'black').save(stream, 'BMP')
        bmp = stream.getvalue()
        self.assertGreater(len(bmp), 2 << 20)
        primary = container(efi_picture(PRIMARY, bmp))
        result = scanner.scan_dell_logos(dell(primary))
        self.assertEqual(result.logos[0].bits, 24)
        self.assertEqual(result.logos[0].size, len(bmp))
        self.assertFalse(result.warnings)
        for other in (scanner.scan_dell_logos(dell(container(efi_picture(OTHER, bmp)))),
                      scan_lenovo_logos(b'LENOVO\0' + primary)):
            self.assertFalse(other.images)
            self.assertIn('limits', ' '.join(other.warnings))

    def test_partial_scan_retains_readable_images_and_skips_oversized_section(self):
        invalid = struct.pack('<IBII', 64 << 20, 1, 0, 64 << 20)
        bad = fixtures.entry(PRIMARY, fixtures.section(1, invalid))
        data = dell(container(bad, resource(SECONDARY, bitmap())) + fixtures.compressed(b'x' * 800, truncate=True))
        result = scanner.scan_dell_logos(data)
        self.assertEqual(len(result.images), 1)
        self.assertIn('limits', ' '.join(result.warnings))
        self.assertIn('partial', ' '.join(result.warnings))

    def test_labels_same_sized_pictures_and_ambiguous_model(self):
        labels = {
            'Custom Boot Logo': 'Boot logo', 'Battery Charging': 'Battery', 'AC Adapter': 'Adapter',
            'FanIdm': 'Fan & cooling', 'DiskIdm': 'USB & storage', 'Wi-Fi': 'Wi-Fi & network',
            'SafeBIOS': 'SafeBIOS', 'Diagnostic': 'Diagnostics', 'Warning': 'Warning', 'Misc': 'Unknown',
        }
        raw = fixtures.picture('blue', 'PNG')
        volume = container(*(resource(OTHER, raw, label) for label in labels))
        models = b'Inspiron 15-3567\0' + 'Inspiron 14-3467'.encode('utf-16-le')
        result = scanner.scan_dell_logos(dell(volume, models))
        self.assertEqual(result.model, 'Inspiron 14-3467 / 15-3567 family')
        self.assertEqual(Counter(p.category for p in result.images), Counter(labels.values()))
        self.assertEqual(len({p.sha256 for p in result.images}), 1)

    def test_identity_cancellation_and_backup_integrity(self):
        volume = container(resource(OTHER, bitmap(), 'Boot logo'))
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = Path(folder) / 'Dell Latitude 5450.bin'
            for brand in (b'', b'HP Inc.', b'LENOVO', b'SUPERMICRO\0Dell'):
                path.write_bytes(brand + volume)
                with self.assertRaises(scanner.ScanError):
                    scanner.scan_file(path)
            data = dell(volume, 'Latitude 7400'.encode('utf-16-le'))
            path.write_bytes(data)
            previous = path.stat().st_mtime_ns
            self.assertEqual(scanner.scan_file(path).model, 'Latitude 7400')
            with self.assertRaises(scanner.ScanCancelled):
                scanner.scan_file(path, cancelled=lambda: True)
            self.assertEqual(path.stat().st_mtime_ns, previous)
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(list(Path(folder).iterdir()), [path])
        with self.assertRaises(scanner.ScanError):
            scanner.scan_dell_logos(data[:-1])
        with self.assertRaises(scanner.ScanCancelled):
            scanner.scan_dell_logos(data, cancelled=lambda: True)


class DellConversionTests(unittest.TestCase):
    def test_palette_depth_contrast_fit_and_non_overwriting_export(self):
        source = Image.new('RGBA', (41, 19), (0, 0, 0, 0))
        source.paste((48, 52, 65, 255), (9, 4, 30, 18))
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            original = Path(folder) / 'source.png'
            source.save(original)
            for bits, palette in ((1, 2), (4, 3), (4, 16), (8, 256), (24, 0)):
                with self.subTest(bits=bits, palette=palette):
                    data = dell(container(resource(PRIMARY, bitmap(bits, palette))))
                    target = scanner.scan_dell_logos(data).logos[0]
                    edited = artwork.fit_replacement(original, target, auto_contrast=True)
                    self.assertEqual((edited.width, edited.height), (49, 37))
                    self.assertEqual((edited.bits, edited.palette_entries), (bits, palette))
                    self.assertEqual(edited.size, target.size)
                    self.assertEqual(edited.auto_contrast, palette in (2, 3))
                    self.assertEqual(edited.as_image().getpixel((20, 0)), (0, 0, 0))
                    if edited.auto_contrast:
                        self.assertEqual(edited.as_image().convert('L').getextrema(), (0, 255))
                    else:
                        self.assertEqual(edited.rgb, artwork.fit_replacement(original, target).rgb)
                    for item in (target, edited):
                        destination = Path(folder) / (item.sha256 + '.bmp')
                        artwork.export_picture(item, destination, match_bitmap=True)
                        encoded = destination.read_bytes()
                        self.assertEqual(struct.unpack_from('<H', encoded, 28)[0], bits)
                        with Image.open(destination) as saved:
                            self.assertEqual(saved.convert('RGB').tobytes(), item.rgb)
                        if item is edited:
                            self.assertEqual(encoded, edited.encoded)
                        with self.assertRaises(FileExistsError):
                            artwork.export_picture(item, destination, match_bitmap=True)
                        with self.assertRaises(ValueError):
                            artwork.export_picture(item, Path(folder) / 'backup.bin', match_bitmap=True)

    def test_black_transparent_logo_remains_visible_on_a_black_matte(self):
        data = dell(container(resource(PRIMARY, bitmap(1, 2))))
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            source = Path(folder) / 'black.png'
            picture = Image.new('RGBA', (49, 37), (0, 0, 0, 0))
            picture.paste((0, 0, 0, 255), (5, 5, 20, 20))
            picture.save(source)
            target = scanner.scan_dell_logos(data).logos[0]
            edited = artwork.fit_replacement(source, target, auto_contrast=True)
            self.assertEqual(edited.as_image().getpixel((9, 9)), (255, 255, 255))
            self.assertEqual(edited.as_image().getpixel((0, 0)), (0, 0, 0))


class DellUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_gallery_frozen_input_filters_preview_export_undo_and_rescan(self):
        slot = resource(PRIMARY, bitmap())
        data = bytearray(dell(container(slot, slot, resource(OTHER, bitmap(), 'AC Adapter'))))
        with patch('hp_logo_preview.QFileDialog.getOpenFileName') as picker:
            dialog = DellLogoPreview(data=data)
            self.addCleanup(dialog.close)
            dialog.show()
            data.clear()
            for attempt in range(2):
                if attempt:
                    dialog.action.click()
                for _ in range(100):
                    if dialog.result is not None:
                        break
                    QTest.qWait(20)
                self.assertIsNotNone(dialog.result, dialog.status.text())
                self.assertEqual(dialog.choices.count(), 3)
                self.assertEqual(dialog.role.currentText(), 'Boot logo')
                self.assertFalse(dialog.acceptDrops())
                self.assertIn('Copy 1/3', dialog.caption.text())
                self.assertEqual(dialog.action.text(), 'Scan again')
            picker.assert_not_called()
        dialog.filters['Adapter'].click()
        self.assertEqual(dialog.choices.currentRow(), 2)
        dialog.filters['Boot logo'].click()
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            source = Path(folder) / 'source.png'
            source.write_bytes(fixtures.picture('green', 'PNG'))
            with patch('hp_logo_preview.QFileDialog.getOpenFileName', return_value=(str(source), '')):
                dialog.change.click()
            edited = dialog._displayed(0)
            self.assertIn('Auto contrast', dialog.size_check.text())
            self.assertEqual(dialog.save.text(), 'Save BMP…')
            dialog.compare.click()
            self.assertIs(dialog._displayed(0), dialog.result.images[0])
            self.assertFalse(dialog.size_check.isVisible())
            dialog.compare.click()
            dialog.choices.setCurrentRow(1)
            self.assertFalse(dialog.undo.isEnabled())
            self.assertIs(dialog._displayed(1), dialog.result.images[1])
            dialog.choices.setCurrentRow(0)
            destination = Path(folder) / 'new'
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(destination), '')) as save:
                dialog.save.click()
                self.assertEqual(save.call_args.kwargs['selectedFilter'], 'Bitmap (*.bmp)')
                self.assertNotIn('HP boot', save.call_args.args[3])
            self.assertEqual(destination.with_suffix('.bmp').read_bytes(), edited.encoded)
            dialog.role.setCurrentText('Warning')
            dialog.more.setCurrentIndex(dialog.more.findData('Warning'))
            self.assertEqual(dialog.choices.currentRow(), 0)
            dialog.undo.click()
            self.assertEqual(dialog.role.currentText(), 'Boot logo')
            self.assertIs(dialog._displayed(0), dialog.result.images[0])

    def test_sidebar_detected_brand_owns_visibility_and_exact_editor_bytes(self):
        fixtures.LogoSidebarTests.setUpClass()
        view = fixtures.LogoSidebarTests.sidebar()
        self.addCleanup(view.close)
        view.show()
        button = view.btn_dell_boot_logo
        self.assertTrue(button.isHidden())
        self.assertEqual(button.text(), 'DELL BOOT LOGO')
        view.current_bios_file = 'fixture.bin'
        original = dell(container(resource(PRIMARY, bitmap())))
        request = (view.current_bios_file, object())
        view._bios_load_request = request
        view.bios_loaded_signal.emit(request, 'Dell', original)
        self.app.processEvents()
        self.assertTrue(button.isVisible() and button.isEnabled())
        self.assertTrue(view.btn_hp_boot_logo.isHidden() and view.btn_lenovo_boot_logo.isHidden())
        with patch('hp_logo_preview.DellLogoPreview') as preview:
            button.click()
            preview.assert_called_once_with(view, data=original)
            self.assertIsInstance(preview.call_args.kwargs['data'], bytes)
            preview.return_value.exec.assert_called_once_with()
        view.add_new_hex_tab('Other')
        self.assertTrue(button.isHidden())
        for brand in ('HP', 'Lenovo', 'Unknown'):
            next_request = (view.current_bios_file, object())
            view._bios_load_request = next_request
            view.bios_loaded_signal.emit(next_request, brand, b'other')
            view.bios_loaded_signal.emit(request, 'Dell', original)
            self.assertTrue(button.isHidden())
        view.close_hex_tab(1)
        self.assertTrue(button.isVisible())
        view.close_hex_tab(0)
        self.assertTrue(button.isHidden())


if __name__ == '__main__':
    unittest.main()
