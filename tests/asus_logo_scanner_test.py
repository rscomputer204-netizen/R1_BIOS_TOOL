"""Offline ASUS artwork tests. Synthetic volumes only; no customer dumps required."""
from collections import Counter
import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PIL import Image
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import asus_logo_scanner as scanner
import hp_logo_images as artwork
from hp_logo_preview import ASUSLogoPreview

if __package__:
    from . import hp_logo_scanner_test as fixtures
    from .lenovo_logo_scanner_test import gif, standard_section
else:
    import hp_logo_scanner_test as fixtures
    from lenovo_logo_scanner_test import gif, standard_section


RAW_LOGO = UUID('7bb28b99-61bb-11d5-9a5d-0090273fc14d').bytes_le
SUBTYPE_LOGO = UUID('55541115-4533-2a77-5bfd-079073c51d2a').bytes_le
SETUP = UUID('287593f6-c8f9-47f7-a8af-498e4f3bc6f0').bytes_le
OTHER = fixtures.OTHER
container, resource, section = fixtures.container, fixtures.resource, fixtures.section


def asus(contents, code=b'X513EA.312'):
    return b'ASUSTeK COMPUTER INC.\0' + code + b'\0' + contents


def image_bytes(fmt='BMP', size=(250, 104), color='white'):
    with io.BytesIO() as out:
        frame = Image.new('RGB', size, color)
        frame.save(out, fmt)
        return out.getvalue()


class AsusScannerTests(unittest.TestCase):
    def test_nested_splash_sections_are_not_setup_or_untagged_art(self):
        art = image_bytes()
        subtype = fixtures.entry(SUBTYPE_LOGO, section(0x18, OTHER + bytes(92) + art))
        volume = container(resource(RAW_LOGO, art), subtype, resource(SETUP, art), resource(OTHER, art))
        backup = asus(fixtures.compressed(fixtures.compressed(volume)))
        result = scanner.scan_asus_logos(backup)
        self.assertEqual(result.model, 'X513EA')
        self.assertEqual([image.category for image in result.images],
                         ['Boot logo', 'Boot logo', 'Setup logo', 'Unknown'])
        self.assertEqual({image.compression for image in result.images}, {'LZMA'})
        self.assertEqual(len(result.logos), 1)
        self.assertEqual(result.logos[0].sha256, hashlib.sha256(art).hexdigest())
        self.assertFalse(result.warnings)

    def test_efi_and_same_size_icons_have_independent_role_hints(self):
        art = image_bytes('PNG', (55, 55))
        efi = fixtures.entry(RAW_LOGO, section(1, standard_section(section(0x19, art))))
        labels = {
            'Battery': 'Battery', 'Charger': 'Charging', 'CPU': 'CPU & RAM', 'Cooling Fan': 'Fan & cooling',
            'USB drive': 'USB & storage', 'Diagnostic': 'Diagnostics', 'Warning': 'Warning',
            'ASUS Setup Logo': 'Setup logo', 'Misc': 'Other icon',
        }
        volume = container(efi, *(resource(OTHER, art, name) for name in labels))
        result = scanner.scan_asus_logos(asus(volume, b'TP412FAC\0TP412FA'))
        self.assertEqual(result.model, 'TP412FA / TP412FAC family')
        self.assertEqual(Counter(pic.category for pic in result.images),
                         Counter(labels.values()) + Counter({'Boot logo': 1}))
        self.assertEqual(result.logos[0].compression, 'EFI')

    def test_large_gallery_still_finds_late_logo_and_preserves_pixels(self):
        # The decoded backgrounds alone exceed the usual 64 MiB resident limit.
        images = [image_bytes('PNG', (1024, 1024), (n, 68, 110)) for n in range(22)]
        background = container(*(resource(OTHER, image, 'Background') for image in images))
        tail = fixtures.compressed(container(resource(RAW_LOGO, image_bytes())))
        reader = scanner._ASUSScanner(lambda: False, lambda status: None)
        result = reader.scan(asus(background + tail))
        self.assertFalse(result.warnings)
        self.assertGreater(reader.reader.decoded, 64 << 20)
        self.assertLess(reader.reader.memory, 64 << 20)
        self.assertEqual(len(result.logos), 1)
        self.assertEqual(len(result.images), 23)
        for n, row in enumerate(result.images[1:]):
            self.assertIsNotNone(row.thumbnail)
            self.assertLessEqual(row.thumbnail.width, 66)
            self.assertLessEqual(row.thumbnail.height, 50)
            self.assertEqual(row.as_image().getpixel((800, 900)), (n, 68, 110))

    def test_memory_budget_still_bounds_decoded_work(self):
        reader = artwork.ImageReader(lambda: None, set(), compact=True)
        reader.decoded = 256 << 20
        self.assertEqual(list(reader.read(image_bytes('PNG'))), [])
        self.assertTrue(reader.full)
        self.assertIn('partial', ' '.join(reader.warnings))

    def test_wrong_brand_filename_truncation_cancel_and_read_only_file(self):
        volume = container(resource(RAW_LOGO, image_bytes()))
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = Path(folder) / 'ASUS-ROG.bin'
            for name in (b'HP Inc.', b'Dell Inc.', b'LENOVO', b'', b'$FID'):
                path.write_bytes(name + volume)
                with self.assertRaises(scanner.ScanError):
                    scanner.scan_file(path)
            data = asus(volume)
            path.write_bytes(data)
            stamp = path.stat().st_mtime_ns
            self.assertEqual(scanner.scan_file(path).model, 'X513EA')
            with self.assertRaises(scanner.ScanCancelled):
                scanner.scan_file(path, cancelled=lambda: True)
            self.assertEqual(path.stat().st_mtime_ns, stamp)
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(list(path.parent.iterdir()), [path])
        with self.assertRaises(scanner.ScanError):
            scanner.scan_asus_logos(data[:-1])
        damaged = asus(volume + fixtures.compressed(volume, truncate=True))
        partial = scanner.scan_asus_logos(damaged)
        self.assertTrue(partial.warnings)
        self.assertEqual(len(partial.images), 1)

    def test_webp_and_transparency_survive_compaction_and_export(self):
        frame = Image.new('RGBA', (480, 240), (60, 140, 210, 120))
        encoded = io.BytesIO()
        frame.save(encoded, 'WEBP', lossless=True)
        result = scanner.scan_asus_logos(asus(container(resource(OTHER, encoded.getvalue()))))
        item = result.images[0]
        self.assertIsNotNone(item.thumbnail)
        self.assertTrue(item.has_alpha)
        self.assertEqual(item.as_image().tobytes(), frame.tobytes())
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            output = Path(folder) / 'icon.webp'
            artwork.export_picture(item, output)
            with Image.open(output) as saved:
                self.assertEqual(saved.format, 'WEBP')
                self.assertEqual(saved.convert('RGBA').tobytes(), frame.tobytes())
            with self.assertRaises(FileExistsError):
                artwork.export_picture(item, output)


class AsusGalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def open_gallery(self, data):
        dialog = ASUSLogoPreview()
        self.addCleanup(dialog.close)
        dialog.show()
        dialog._show_result(scanner.scan_asus_logos(data))
        self.app.processEvents()
        return dialog

    def test_gif_plays_pauses_and_exports_the_unmodified_sequence(self):
        animation = gif((53, 53), animated=True)
        data = asus(container(resource(OTHER, animation), resource(RAW_LOGO, image_bytes())))
        dialog = self.open_gallery(data)
        dialog.filters['Animated GIF'].click()
        self.assertEqual(len(dialog._frames), 2)
        self.assertNotEqual(dialog._frames[0][0].rgb, dialog._frames[1][0].rgb)
        self.assertTrue(dialog._animation.isActive() and dialog.play.isVisible())
        self.assertFalse(dialog.change.isEnabled())
        self.assertIn('2 frames', dialog.details.text())
        dialog.play.click()
        self.assertFalse(dialog._animation.isActive())
        dialog.play.click()
        self.assertTrue(dialog._animation.isActive())
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            destination = Path(folder) / 'wait.gif'
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(destination), '')):
                dialog.save.click()
            self.assertEqual(destination.read_bytes(), animation)
        dialog.filters['Boot logo'].click()
        self.assertFalse(dialog._animation.isActive())
        self.assertTrue(dialog.play.isHidden())
        self.assertTrue(dialog.change.isEnabled())
        dialog.filters['Animated GIF'].click()
        dialog.close()
        self.assertFalse(dialog._animation.isActive())

    def test_large_gif_falls_back_to_first_frame_without_losing_original(self):
        animation = gif((64, 64), animated=True)
        reader = artwork.ImageReader(lambda: None, set(), compact=True, animate_gifs=True)
        reader.animation_budget = 64
        item = next(reader.read(animation))[2]
        self.assertTrue(item.gif.animated)
        self.assertFalse(item.gif.frames)
        self.assertEqual(item.gif.encoded, animation)

    def test_duplicate_edits_matching_bmp_undo_and_extension_checks(self):
        record = resource(RAW_LOGO, image_bytes())
        dialog = self.open_gallery(asus(container(record, record)))
        self.assertIn('Copy 1/2', dialog.caption.text())
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            source = Path(folder) / 'square.png'
            source.write_bytes(image_bytes('PNG', (500, 500), 'red'))
            with patch('hp_logo_preview.QFileDialog.getOpenFileName', return_value=(str(source), '')):
                dialog.change.click()
            after = dialog._displayed(0)
            self.assertEqual((after.width, after.height, after.bits), (250, 104, 24))
            self.assertEqual(after.size, dialog.result.images[0].size)
            self.assertEqual(after.as_image().getpixel((0, 52)), (0, 0, 0))
            self.assertEqual(after.as_image().getpixel((125, 52)), (255, 0, 0))
            self.assertIn('Same file size', dialog.size_check.text())
            self.assertEqual(dialog.save.text(), 'Save BMP…')
            dialog.compare.click()
            self.assertIs(dialog._displayed(0), dialog.result.images[0])
            dialog.choices.setCurrentRow(1)
            self.assertFalse(dialog.undo.isEnabled())
            dialog.choices.setCurrentRow(0)
            self.assertIs(dialog._displayed(0), after)
            bad = Path(folder) / 'backup.bin'
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(bad), 'Bitmap (*.bmp)')):
                dialog.save.click()
            self.assertFalse(bad.exists())
            output = Path(folder) / 'new'
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(output), '')) as picker:
                dialog.save.click()
                self.assertEqual(picker.call_args.kwargs['selectedFilter'], 'Bitmap (*.bmp)')
            self.assertEqual(output.with_suffix('.bmp').read_bytes(), after.encoded)
            dialog.role.setCurrentText('Battery')
            dialog.filters['Battery'].click()
            dialog.undo.click()
            self.assertIs(dialog._displayed(0), dialog.result.images[0])
            self.assertEqual(dialog.role.currentText(), 'Boot logo')

    def test_frozen_tab_rescan_and_sidebar_brand_switch(self):
        original = asus(container(resource(RAW_LOGO, image_bytes())))
        snapshot = bytearray(original)
        with patch('hp_logo_preview.QFileDialog.getOpenFileName') as picker:
            dialog = ASUSLogoPreview(data=snapshot)
            self.addCleanup(dialog.close)
            snapshot.clear()
            for attempt in range(2):
                if attempt:
                    dialog.action.click()
                for _ in range(100):
                    if dialog.result is not None:
                        break
                    QTest.qWait(20)
                self.assertEqual(dialog.choices.count(), 1, dialog.status.text())
                self.assertEqual(dialog.action.text(), 'Scan again')
                self.assertFalse(dialog.acceptDrops())
            picker.assert_not_called()
        fixtures.LogoSidebarTests.setUpClass()
        view = fixtures.LogoSidebarTests.sidebar()
        self.addCleanup(view.close)
        view.show()
        button = view.btn_asus_boot_logo
        self.assertTrue(button.isHidden())
        self.assertEqual(button.text(), 'ASUS BOOT LOGO')
        view.current_bios_file = 'fixture.bin'
        initial = (view.current_bios_file, object())
        view._bios_load_request = initial
        view.bios_loaded_signal.emit(initial, 'ASUS', original)
        self.app.processEvents()
        self.assertTrue(button.isVisible() and button.isEnabled())
        with patch('hp_logo_preview.ASUSLogoPreview') as preview:
            button.click()
            preview.assert_called_once_with(view, data=original)
            preview.return_value.exec.assert_called_once_with()
        view.add_new_hex_tab('Other')
        for brand in ('HP', 'Lenovo', 'Dell', 'Unknown'):
            request = (view.current_bios_file, object())
            view._bios_load_request = request
            view.bios_loaded_signal.emit(request, brand, b'other')
            view.bios_loaded_signal.emit(initial, 'ASUS', original)
            self.assertTrue(button.isHidden())
        view.close_hex_tab(1)
        self.assertTrue(button.isVisible())
        view.close_hex_tab(0)
        self.assertTrue(button.isHidden())


if __name__ == '__main__':
    unittest.main()
