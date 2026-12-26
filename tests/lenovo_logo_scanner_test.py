"""Offline tests for the Lenovo gallery. Only synthetic pictures and volumes."""
from collections import Counter
import hashlib
import io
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

import hp_logo_images as artwork
from hp_logo_preview import LenovoLogoPreview
import lenovo_logo_scanner as scanner

if __package__:
    from .hp_logo_scanner_test import OTHER, compressed, container, entry, resource, section
else:
    from hp_logo_scanner_test import OTHER, compressed, container, entry, resource, section


SPLASH = UUID('37087b94-ef41-4977-93e2-3f6adfdd06e1').bytes_le
STATUS = UUID('418e3259-ae5a-4f09-8936-74c78ba27d6c').bytes_le


def lenovo(payload, model=b'ThinkPad T480'):
    return b'LENOVO\0' + model + b'\0' + payload


def gif(size=(300, 100), *, transparent=False, capacity=32, animated=False):
    frame = Image.new('P', size, 0)
    palette = bytes([222, 16, 20, 255, 255, 255])
    if capacity > 2:
        palette += bytes([40, 60, 70])
    frame.putpalette(palette.ljust(capacity * 3, b'\0'))
    frame.paste(1, (size[0] // 3, 0, size[0] // 2, size[1]))
    frame.info['version'] = b'89a'
    options = {'optimize': False}
    if transparent:
        options['transparency'] = 0
    if animated:
        alternate = frame.copy()
        alternate.paste(1, (0, 0, size[0] // 4, size[1]))
        options.update(save_all=True, append_images=[alternate], duration=50)
    out = io.BytesIO()
    frame.save(out, 'GIF', **options)
    return out.getvalue()


def standard_section(data):
    # Tiny PI fixture: one fixed literal per block, with no back references.
    blocks = ''.join(f'{1:016b}{0:010b}{0:09b}{value:09b}{0:08b}' for value in data)
    bits = blocks + '0' * (-len(blocks) % 8)
    packed = int(bits, 2).to_bytes(len(bits) // 8, 'big')
    return struct.pack('<IBII', len(data), 1, len(packed), len(data)) + packed


class LenovoScannerTests(unittest.TestCase):
    def test_uncompressed_and_lzma_keep_copies_without_guessing_from_dimensions(self):
        image = gif()
        badge = gif((130, 81))
        splash = entry(SPLASH, section(0x10, b'Pictures:' + image + badge), kind=7)
        data = lenovo(compressed(container(splash, splash)) + image)
        result = scanner.scan_lenovo_logos(data)
        self.assertEqual(result.model, 'ThinkPad T480')
        self.assertEqual(len(result.images), 5)
        self.assertEqual(len(result.logos), 1)
        self.assertEqual(Counter(i.category for i in result.images), {'Boot logo': 2, 'Unknown': 3})
        self.assertEqual(result.logos[0].compression, 'LZMA')
        self.assertEqual(result.logos[0].sha256, hashlib.sha256(image).hexdigest())
        self.assertEqual(result.warnings, ())

    def test_not_every_square_status_picture_is_a_battery(self):
        data = lenovo(container(resource(STATUS, gif((400, 400))), resource(OTHER, gif(), 'ELabel')))
        result = scanner.scan_lenovo_logos(data)
        self.assertEqual({item.category for item in result.images}, {'Other icon', 'Regulatory'})
        self.assertFalse(result.logos)

    def test_label_hints_and_shared_family_are_not_an_exact_model_claim(self):
        payload = container(
            resource(OTHER, gif(), 'LenovoSplashDxe'),
            resource(OTHER, gif(), 'Battery Charging'),
            resource(OTHER, gif(), 'Thermal warning'),
            resource(OTHER, gif(), 'Lock Warning'),
        )
        result = scanner.scan_lenovo_logos(lenovo(payload, b'R1EET41W'))
        self.assertIn('Gen 2 family', result.model)
        self.assertEqual({item.category for item in result.images},
                         {'Boot logo', 'Charging', 'Temperature', 'Lock warning'})

    def test_efi_compressed_image_and_invalid_sizes(self):
        sprite = gif((24, 16), capacity=4)
        payload = standard_section(section(0x19, sprite))
        data = lenovo(container(entry(OTHER, section(1, payload), kind=7)))
        result = scanner.scan_lenovo_logos(data)
        self.assertEqual([i.compression for i in result.images], ['EFI'])
        self.assertEqual(result.images[0].sha256, hashlib.sha256(sprite).hexdigest())
        for broken in (payload[:-2], struct.pack('<I', 64 << 20) + payload[4:]):
            result = scanner.scan_lenovo_logos(lenovo(container(entry(OTHER, section(1, broken), kind=7))))
            self.assertFalse(result.images)
            self.assertTrue(result.warnings)

    def test_brand_guard_cancellation_and_source_integrity(self):
        payload = container(resource(SPLASH, gif()))
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            path = Path(folder) / 'Lenovo ThinkPad.bin'
            for brand in (b'HP Inc.', b'Dell Inc.', b''):
                path.write_bytes(brand + payload)
                with self.assertRaises(scanner.ScanError):
                    scanner.scan_file(path)
            original = lenovo(payload)
            path.write_bytes(original)
            before = path.stat().st_mtime_ns
            self.assertEqual(len(scanner.scan_file(path).logos), 1)
            with self.assertRaises(scanner.ScanCancelled):
                scanner.scan_file(path, cancelled=lambda: True)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(path.stat().st_mtime_ns, before)
            self.assertEqual(list(Path(folder).iterdir()), [path])
        with self.assertRaises(scanner.ScanError):
            scanner.scan_lenovo_logos(lenovo(payload[:-1]))
        with self.assertRaises(scanner.ScanCancelled):
            scanner.scan_lenovo_logos(original, cancelled=lambda: True)


class LenovoImageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.source = self.folder / 'new.png'
        Image.new('RGBA', (100, 100), (15, 199, 243, 255)).save(self.source)

    def test_background_and_gif_palette_auto_match_and_export(self):
        source = gif()
        original = scanner.scan_lenovo_logos(lenovo(container(resource(SPLASH, source)))).images[0]
        self.assertEqual(original.gif.version, 'GIF89a')
        self.assertEqual(original.palette_entries, 32)
        converted = artwork.fit_replacement(self.source, original)
        self.assertEqual(converted.source_format, 'PNG')
        self.assertEqual(converted.gif.version, original.gif.version)
        self.assertFalse(converted.gif.transparent)
        self.assertLessEqual(converted.gif.colors, original.gif.colors)
        self.assertEqual(converted.palette_entries, 32)
        self.assertEqual(converted.as_image().getpixel((0, 0)), (222, 16, 20))
        self.assertEqual(converted.as_image().getpixel((150, 50)), (15, 199, 243))
        for entry, expected in [(original, source), (converted, converted.encoded)]:
            target = self.folder / (entry.sha256 + '.gif')
            artwork.export_picture(entry, target)
            self.assertEqual(target.read_bytes(), expected)
            with Image.open(target) as bitmap:
                self.assertEqual(bitmap.format, 'GIF')
                self.assertEqual(bitmap.size, (300, 100))
                self.assertEqual(bitmap.n_frames, 1)
                self.assertEqual(bitmap.convert('RGB').tobytes(), entry.rgb)
            with self.assertRaises(FileExistsError):
                artwork.export_picture(entry, target)
        with self.assertRaises(ValueError):
            artwork.export_picture(converted, self.folder / 'firmware.bin')

    def test_transparent_indicator_retains_transparent_letterbox(self):
        original = scanner.scan_lenovo_logos(lenovo(container(resource(STATUS, gif(transparent=True))))).images[0]
        changed = artwork.fit_replacement(self.source, original)
        self.assertTrue(changed.gif.transparent)
        self.assertEqual(changed.as_image().getpixel((0, 0))[3], 0)
        self.assertEqual(changed.as_image().getpixel((150, 50))[3], 255)
        self.assertEqual(changed.palette_entries, original.palette_entries)

    def test_animated_original_can_only_be_exported_unchanged(self):
        raw = gif(animated=True)
        original = scanner.scan_lenovo_logos(lenovo(container(resource(SPLASH, raw)))).images[0]
        self.assertTrue(original.gif.animated)
        with self.assertRaises(ValueError):
            artwork.fit_replacement(self.source, original)
        target = self.folder / 'animation.gif'
        artwork.export_picture(original, target)
        self.assertEqual(target.read_bytes(), raw)
        with self.assertRaises(ValueError):
            artwork.fit_replacement(target, scanner.scan_lenovo_logos(lenovo(container(resource(SPLASH, gif())))).images[0])


class LenovoGalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_frozen_tab_and_rescan_never_show_a_backup_picker(self):
        data = bytearray(lenovo(container(resource(SPLASH, gif()))))
        with patch('hp_logo_preview.QFileDialog.getOpenFileName') as picker:
            dialog = LenovoLogoPreview(data=data)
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
                self.assertIn('Lenovo', dialog.windowTitle())
                self.assertFalse(dialog.acceptDrops())
                self.assertTrue(dialog.filters[None].isChecked())
                self.assertEqual(dialog.role.currentText(), 'Boot logo')
                self.assertEqual(dialog.action.text(), 'Scan again')
            picker.assert_not_called()

    def test_role_filters_size_notice_and_gif_edit_are_per_occurrence(self):
        record = resource(SPLASH, gif())
        result = scanner.scan_lenovo_logos(lenovo(container(record, record, resource(OTHER, gif(), 'Battery'))))
        dialog = LenovoLogoPreview()
        self.addCleanup(dialog.close)
        dialog.show()
        dialog._show_result(result)
        dialog.filters['Battery'].click()
        self.assertEqual(dialog.choices.currentRow(), 2)
        self.assertEqual(dialog.role.currentText(), 'Battery')
        dialog.filters['Boot logo'].click()
        self.assertEqual(dialog.choices.currentRow(), 0)
        self.assertIn('Copy 1/3', dialog.caption.text())
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            source = Path(folder) / 'square.png'
            Image.new('RGB', (90, 90), (20, 140, 150)).save(source)
            with patch('hp_logo_preview.QFileDialog.getOpenFileName', return_value=(str(source), '')):
                dialog.change.click()
            edited = dialog._displayed(0)
            self.assertTrue(dialog.size_check.isVisible())
            self.assertIn(f'{edited.size:,} B', dialog.size_check.text())
            self.assertIn('GIF89a', dialog.details.text())
            self.assertEqual(dialog.save.text(), 'Save GIF…')
            dialog.compare.click()
            self.assertFalse(dialog.size_check.isVisible())
            self.assertIs(dialog._displayed(0), result.images[0])
            dialog.compare.click()
            dialog.choices.setCurrentRow(1)
            self.assertIs(dialog._displayed(1), result.images[1])
            self.assertFalse(dialog.undo.isEnabled())
            dialog.choices.setCurrentRow(0)
            dest = Path(folder) / 'matched'
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(dest), '')) as picked:
                dialog.save.click()
                self.assertEqual(picked.call_args.kwargs['selectedFilter'], 'GIF image (*.gif)')
                self.assertNotIn('HP boot', picked.call_args.args[3])
                self.assertTrue(picked.call_args.args[2].startswith('lenovo-'))
            self.assertEqual(dest.with_suffix('.gif').read_bytes(), edited.encoded)
            dialog.role.setCurrentText('Temperature')
            self.assertTrue(dialog.filters[None].isChecked())
            dialog.filters['Temperature'].click()
            self.assertEqual(dialog.choices.currentRow(), 0)
            dialog.undo.click()
            self.assertFalse(dialog.size_check.isVisible())
            self.assertEqual(dialog.role.currentText(), 'Boot logo')
            self.assertIs(dialog._displayed(0), result.images[0])


if __name__ == '__main__':
    unittest.main()
