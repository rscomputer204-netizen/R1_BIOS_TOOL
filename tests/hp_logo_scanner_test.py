"""Offline HP logo scanner and preview checks; fixtures contain no customer data."""
import hashlib
import io
import lzma
import os
from pathlib import Path
import struct
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
from uuid import UUID

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PIL import Image
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QTabWidget, QWidget

import hp_logo_images as artwork
import hp_logo_scanner as scanner
from hp_logo_preview import HPLogoPreview


# Small, artificial containers exercising only the read-only parser. The two
# resources have identical pixel dimensions; only one is a boot logo slot.
LOGO = UUID('f9f77f1e-01a7-4ed0-ad0a-0ef426ff3fa8').bytes_le
BATTERY = UUID('d14bffd3-4ec7-4f91-adab-0cfd2d14657f').bytes_le
OTHER = UUID('12345678-abcd-4321-bcde-123456789abc').bytes_le


def picture(colour='blue', fmt='BMP'):
    stream = io.BytesIO()
    Image.new('RGB', (106, 138), colour).save(stream, format=fmt)
    return stream.getvalue()


def section(tag, payload):
    return (len(payload) + 4).to_bytes(3, 'little') + bytes([tag]) + payload


def entry(slot, body, kind=2):
    header = bytearray(slot + bytes(8))
    header[18] = kind
    header[20:23] = (len(body) + 24).to_bytes(3, 'little')
    header[16] = -sum(header) & 0xff
    header[17] = 0xaa
    header[23] = 0xf8
    return bytes(header) + body + b'\xff' * (-len(body) % 8)


def resource(slot, image, label=None):
    body = section(0x19, image)
    if label is not None:
        body += bytes(-len(body) % 4) + section(0x15, (label + '\0').encode('utf-16-le'))
    return entry(slot, body)


def container(*entries):
    contents = b''.join(entries)
    header = bytearray(72)
    header[16:32] = scanner._FFS2
    size = len(header) + len(contents)
    struct.pack_into('<Q4sIH', header, 32, size, b'_FVH', 0x800, 72)
    header[55] = 2
    struct.pack_into('<II', header, 56, 1, size)
    struct.pack_into('<H', header, 50, -sum(struct.unpack('<36H', header)) & 0xffff)
    return bytes(header) + contents


def compressed(inner, *, truncate=False, declared_size=None):
    # Keep the native unknown-size header and end marker together. Only the
    # invalid-length test intentionally replaces the length field.
    payload = lzma.compress(inner, format=lzma.FORMAT_ALONE)
    if declared_size is not None:
        payload = payload[:5] + declared_size.to_bytes(8, 'little') + payload[13:]
    if truncate:
        payload = payload[:len(payload) // 2]
    guided = section(2, scanner._LZMA + struct.pack('<HH', 24, 1) + payload)
    return container(entry(OTHER, guided, kind=11))


def hp(data):
    return b'HP Inc.\0' + data


class LogoScannerTests(unittest.TestCase):
    def test_generic_gallery_save_as_round_trip(self):
        from hp_logo_preview import GenericLogoPreview
        from PySide6.QtWidgets import QFileDialog

        app = QApplication.instance() or QApplication([])
        source = container(resource(OTHER, picture('blue'), 'Logo'))
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            directory = Path(folder)
            original = directory / 'backup.bin'
            original.write_bytes(source)
            replacement = directory / 'custom.bmp'
            replacement.write_bytes(picture('red'))
            output = directory / 'changed.bin'
            dialog = GenericLogoPreview(path=original)
            self.addCleanup(dialog.reject)
            for _ in range(120):
                if dialog.result is not None:
                    break
                QTest.qWait(20)
            self.assertEqual(dialog.choices.count(), 1)
            self.assertFalse(dialog.save_copy.isEnabled())
            with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(replacement), '')):
                dialog.change.click()
            self.assertTrue(dialog.save_copy.isEnabled())
            with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(output), '')):
                dialog.save_copy.click()
            self.assertTrue(output.is_file(), dialog.notice.text())
            result = dialog.read_backup(output, cancelled=lambda: False, progress=lambda _: None)
            self.assertEqual(result.images[0].rgb, bytes((255, 0, 0)) * 106 * 138)
            self.assertEqual(original.read_bytes(), source)
            self.assertEqual(output.stat().st_size, len(source))
            with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(original), '')):
                dialog.save_copy.click()
            self.assertEqual(original.read_bytes(), source)
            self.assertIn('already exists', dialog.notice.text())
            app.processEvents()

    def test_save_refuses_compressed_wrapped_and_ambiguous_without_output(self):
        from firmware_logo_core import GenericArtworkScanner, save_artwork_copy

        first = resource(OTHER, picture(), 'Logo')
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            output = Path(folder) / 'not-created.bin'
            for source in (compressed(container(first)), b'wrapper' + container(first), container(first, first)):
                report = GenericArtworkScanner(lambda: False, lambda _: None).scan(source)
                with self.assertRaises(ValueError):
                    save_artwork_copy(source, report, {0: report.images[0]}, output)
                self.assertFalse(output.exists())

    def test_compressed_logo_reports_reason_before_save_as(self):
        from hp_logo_preview import GenericLogoPreview
        from PySide6.QtWidgets import QFileDialog

        app = QApplication.instance() or QApplication([])
        source = compressed(container(resource(OTHER, picture('blue'), 'Logo')))
        dialog = GenericLogoPreview(data=source)
        self.addCleanup(dialog.reject)
        for _ in range(120):
            if dialog.result is not None:
                break
            QTest.qWait(20)
        self.assertEqual(dialog.choices.count(), 1)
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            custom = Path(folder) / 'custom.bmp'
            custom.write_bytes(picture('red'))
            with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(custom), '')):
                dialog.change.click()
            with patch.object(QFileDialog, 'getSaveFileName') as choose_destination:
                dialog.save_copy.click()
                choose_destination.assert_not_called()
            self.assertIn('LZMA', dialog.notice.text())
            self.assertEqual(list(Path(folder).iterdir()), [custom])
        app.processEvents()

    def test_same_size_boot_and_battery_are_separate_purposes(self):
        logo = picture()
        backup = hp(container(resource(BATTERY, picture('white')), resource(LOGO, logo, 'Logo')))
        result = scanner.scan_hp_logos(backup)
        self.assertEqual(len(result.logos), 1)
        self.assertEqual([item.category for item in result.images], ['Boot logo', 'Battery'])
        candidate = result.logos[0]
        self.assertEqual((candidate.width, candidate.height, candidate.bits), (106, 138, 24))
        self.assertEqual(candidate.rgb, bytes((0, 0, 255)) * 106 * 138)
        self.assertEqual(candidate.sha256, hashlib.sha256(logo).hexdigest())
        self.assertEqual(candidate.evidence, 'HP resource + logo label')

    def test_compressed_label_and_duplicate_handling(self):
        logo = picture()
        inner = container(resource(OTHER, logo, 'Boot Logo'), resource(LOGO, logo))
        result = scanner.scan_hp_logos(hp(compressed(inner)))
        self.assertEqual(result.volumes, 2)
        self.assertEqual(len(result.images), 2)
        self.assertEqual(result.images[0].sha256, result.images[1].sha256)
        self.assertEqual(len(result.logos), 1)
        self.assertEqual(result.logos[0].compression, 'LZMA')
        self.assertEqual(result.warnings, ())

    def test_named_unlabelled_and_duplicate_png_or_jpeg_are_found(self):
        for fmt in ('PNG', 'JPEG'):
            with self.subTest(fmt=fmt):
                asset = picture('red', fmt)
                metadata = picture('white', fmt)
                firmware = container(resource(OTHER, asset, 'Custom Logo'), resource(BATTERY, metadata))
                result = scanner.scan_hp_logos(hp(firmware) + metadata)
                self.assertEqual([item.category for item in result.images], ['Boot logo', 'Battery', 'Unknown'])
                self.assertEqual([item.format for item in result.logos], [fmt])
                self.assertEqual(result.logos[0].sha256, hashlib.sha256(asset).hexdigest())

    def test_icons_and_unrelated_strings_are_not_boot_artwork(self):
        firmware = container(resource(OTHER, picture(), 'LogonUI'), resource(BATTERY, picture()))
        self.assertFalse(scanner.scan_hp_logos(hp(firmware) + b'Logo' + picture()).logos)

    def test_compressed_and_loose_icons_including_alpha_and_charging(self):
        stream = io.BytesIO()
        Image.new('RGBA', (13, 14), (246, 177, 25, 118)).save(stream, format='PNG')
        icon = stream.getvalue()
        inner = container(
            resource(OTHER, picture('red'), 'Battery charging'),
            entry(OTHER, section(0x10, b'program bytes' + icon), kind=7),
        )
        result = scanner.scan_hp_logos(hp(compressed(inner)) + icon)
        self.assertEqual([item.category for item in result.images], ['Charging', 'Other icon', 'Other icon'])
        self.assertEqual([item.compression for item in result.images], ['LZMA', 'Uncompressed', 'LZMA'])
        self.assertEqual(result.images[1].as_image().getpixel((0, 0)), (246, 177, 25, 118))
        self.assertFalse(result.logos)

    def test_every_icon_resolution_is_listed_once(self):
        for encoding in ['bmp', 'png']:
            with self.subTest(encoding=encoding):
                stream = io.BytesIO()
                Image.new('RGBA', (48, 48), (14, 188, 254, 100)).save(
                    stream, format='ICO', sizes=[(16, 16), (32, 32), (48, 48)], bitmap_format=encoding,
                )
                result = scanner.scan_hp_logos(hp(container(resource(OTHER, stream.getvalue()))))
                self.assertEqual(sorted(item.width for item in result.images), [16, 32, 48])
                self.assertTrue(all(item.category == 'Other icon' for item in result.images))
                self.assertTrue(all(item.alpha for item in result.images))

    def test_damaged_image_is_skipped_and_scan_continues(self):
        corrupt = bytearray(picture('red', 'PNG'))
        corrupt[-19] ^= 1
        bad_bitmap = bytearray(picture())
        bad_bitmap[18:22] = (4097).to_bytes(4, 'little')
        valid = picture('green')
        result = scanner.scan_hp_logos(hp(container(resource(OTHER, corrupt + bad_bitmap + valid))))
        self.assertEqual([img.sha256 for img in result.images], [hashlib.sha256(valid).hexdigest()])

    def test_report_partial_on_many_copies(self):
        stream = io.BytesIO()
        Image.new('RGB', (3, 2), 'orange').save(stream, format='BMP')
        backup = hp(container(resource(OTHER, stream.getvalue() * 1030)))
        result = scanner.scan_hp_logos(backup)
        self.assertEqual(len(result.images), 1024)
        self.assertIn('partial', ' '.join(result.warnings))

    def test_wrong_brand_despite_filename_and_read_only_scan(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            path = Path(folder) / 'HP EliteBook.bin'
            data = container(resource(LOGO, picture()))
            path.write_bytes(b'LENOVO\0\0' + data)
            with self.assertRaises(scanner.ScanError):
                scanner.scan_file(path)
            path.write_bytes(hp(data))
            modified = path.stat().st_mtime_ns
            self.assertEqual(len(scanner.scan_file(path).logos), 1)
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(path.read_bytes(), hp(data))
            self.assertEqual(path.stat().st_mtime_ns, modified)

    def test_incomplete_or_invalid_volume(self):
        firmware = container(resource(LOGO, picture()))
        for data in (b'', b'HP Inc.' * 32, hp(firmware[:-1]), hp(bytes(32) + firmware[32:])):
            with self.subTest(length=len(data)), self.assertRaises(scanner.ScanError):
                scanner.scan_hp_logos(data)

    def test_bad_header_and_truncated_bitmap_are_not_returned(self):
        broken = bytearray(resource(LOGO, picture()))
        broken[16] ^= 1
        firmware = container(bytes(broken), resource(LOGO, picture()[:-12]))
        result = scanner.scan_hp_logos(hp(firmware))
        self.assertFalse(result.logos)
        self.assertTrue(result.warnings)

    def test_broken_stream_or_oversized_output(self):
        inner = container(resource(LOGO, picture()))
        for options in ({'truncate': True}, {'declared_size': 512 << 20}):
            with self.subTest(options=options):
                result = scanner.scan_hp_logos(hp(compressed(inner, **options)))
                self.assertFalse(result.logos)
                self.assertTrue(result.warnings)

    def test_end_marker_stream_obeys_per_stream_and_total_limits(self):
        inner = container(resource(LOGO, picture()))
        with patch.object(scanner, '_MAX_STREAM', len(inner) - 1):
            result = scanner.scan_hp_logos(hp(compressed(inner)))
            self.assertFalse(result.logos)
            self.assertTrue(result.warnings)
        other = container(resource(LOGO, picture('red')))
        with patch.object(scanner, '_MAX_EXPANDED', len(inner) + len(other) - 1):
            result = scanner.scan_hp_logos(hp(compressed(inner) + compressed(other)))
            self.assertEqual(len(result.logos), 1)
            self.assertTrue(result.warnings)

    def test_cancellation_during_decompression(self):
        stop = Event()

        def progress(message):
            if 'compressed' in message:
                stop.set()

        data = hp(compressed(container(resource(LOGO, picture()))))
        with self.assertRaises(scanner.ScanCancelled):
            scanner.scan_hp_logos(data, cancelled=stop.is_set, progress=progress)


class ImageEditTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_png_auto_matches_24_bit_bmp_and_fits_without_cropping(self):
        original = scanner.scan_hp_logos(hp(container(resource(LOGO, picture())))).images[0]
        path = self.folder / 'transparent.png'
        source = Image.new('RGBA', (212, 88), (234, 180, 80, 128))
        source.paste((0, 255, 0, 0), (0, 0, 32, 88))
        source.save(path)
        before = path.read_bytes()
        result = artwork.fit_replacement(path, original)
        self.assertEqual((result.source_format, result.source_size), ('PNG', (212, 88)))
        self.assertEqual((result.format, result.bits), ('BMP', 24))
        self.assertEqual((result.width, result.height), (106, 138))
        self.assertIsNone(result.alpha)
        self.assertEqual(result.size, original.size)
        self.assertEqual(result.size, len(result.encoded))
        self.assertEqual(result.encoded[:2], b'BM')
        self.assertEqual(struct.unpack_from('<H', result.encoded, 28)[0], 24)
        self.assertEqual(struct.unpack_from('<I', result.encoded, 2)[0], original.size)
        self.assertEqual(result.sha256, hashlib.sha256(result.encoded).hexdigest())
        with Image.open(io.BytesIO(result.encoded)) as bitmap:
            self.assertEqual(bitmap.format, 'BMP')
            self.assertEqual(bitmap.mode, 'RGB')
            self.assertEqual(bitmap.size, (106, 138))
            self.assertEqual(bitmap.tobytes(), result.rgb)
            self.assertEqual(bitmap.getpixel((53, 46)), (0, 0, 0))
            self.assertEqual(bitmap.getpixel((53, 91)), (0, 0, 0))
            self.assertEqual(bitmap.getpixel((4, 69)), (0, 0, 0))
            self.assertEqual(bitmap.getpixel((53, 47)), (117, 90, 40))
            self.assertEqual(bitmap.getpixel((53, 90)), (117, 90, 40))
        self.assertEqual(path.read_bytes(), before)

    def test_alignment_padding_preserves_size_without_copying_source_trailer(self):
        padded = bytearray(picture() + b'XY')
        struct.pack_into('<I', padded, 2, len(padded))
        original = scanner.scan_hp_logos(hp(container(resource(LOGO, padded)))).images[0]
        path = self.folder / 'logo.png'
        path.write_bytes(picture('red', 'PNG'))
        converted = artwork.fit_replacement(path, original)
        self.assertEqual(converted.size, len(padded))
        self.assertEqual(converted.encoded[-2:], b'\0\0')
        self.assertEqual(struct.unpack_from('<I', converted.encoded, 2)[0], len(padded))

    def test_odd_width_bitmap_depth_and_palette_match(self):
        path = self.folder / 'small.png'
        image = Image.new('RGB', (15, 9), 'black')
        image.putpixel((14, 0), (255, 255, 255))
        image.save(path)
        for bits, colours in ((1, 2), (4, 8), (4, 16), (8, 256), (16, 0), (32, 0)):
            with self.subTest(bits=bits, palette=colours):
                target = artwork.Picture(15, 9, 'BMP', bits, 0, '', b'', palette_entries=colours)
                result = artwork.fit_replacement(path, target)
                self.assertEqual(result.bits, bits)
                self.assertEqual(result.palette_entries, colours)
                self.assertEqual(struct.unpack_from('<H', result.encoded, 28)[0], bits)
                self.assertEqual(result.as_image().getpixel((14, 0)), (255, 255, 255))
                self.assertEqual(result.as_image().getpixel((0, 8)), (0, 0, 0))
                self.assertEqual(result.size, 54 + 4 * colours + 9 * ((15 * bits + 31) // 32) * 4)

    def test_matching_png_jpeg_and_icon_exports_use_exact_preview_bytes(self):
        source = self.folder / 'source.bmp'
        source.write_bytes(picture('blue'))
        for fmt in ('PNG', 'JPEG', 'ICO'):
            with self.subTest(fmt=fmt):
                target = artwork.Picture(31, 31, fmt, None, 0, '', b'')
                result = artwork.fit_replacement(source, target)
                self.assertEqual(result.format, fmt)
                exported = self.folder / ('preview.' + fmt.lower())
                artwork.export_picture(result, exported)
                self.assertEqual(exported.read_bytes(), result.encoded)
                with Image.open(exported) as check:
                    self.assertEqual(check.size, (31, 31))
                    self.assertEqual(check.convert('RGB').tobytes(), result.rgb)

    def test_fit_alpha_and_export_without_overwriting(self):
        bg = scanner.scan_hp_logos(hp(container(resource(LOGO, picture(fmt='PNG'))))).images[0]
        path = self.folder / 'source.png'
        Image.new('RGBA', (100, 25), (0, 0, 255, 112)).save(path)
        image = artwork.fit_replacement(path, bg)
        self.assertEqual((image.width, image.height), (106, 138))
        self.assertEqual(image.as_image().getpixel((0, 0))[3], 0)
        self.assertEqual(image.as_image().getpixel((53, 69))[3], 112)
        target = self.folder / 'saved.png'
        self.assertEqual(artwork.export_picture(image, target), target.stat().st_size)
        with Image.open(target) as check:
            self.assertEqual(check.tobytes(), image.as_image().tobytes())
        before = path.read_bytes()
        with self.assertRaises(FileExistsError):
            artwork.export_picture(image, path)
        self.assertEqual(path.read_bytes(), before)
        with self.assertRaises(ValueError):
            artwork.export_picture(image, self.folder / 'backup.bin')
        self.assertFalse((self.folder / 'backup.bin').exists())

    def test_tiny_indicator_and_non_image_input(self):
        stream = io.BytesIO()
        Image.new('RGB', (235, 1), 'white').save(stream, format='BMP')
        tiny = scanner.scan_hp_logos(hp(container(resource(OTHER, stream.getvalue())))).images[0]
        path = self.folder / 'tall.png'
        Image.new('RGB', (1, 512), 'blue').save(path)
        fitted = artwork.fit_replacement(path, tiny)
        self.assertEqual(fitted.as_image().size, (235, 1))
        self.assertEqual(fitted.as_image().getpixel((117, 0)), (0, 0, 255))
        bad = self.folder / 'broken.png'
        bad.write_bytes(b'not an image')
        with self.assertRaises(ValueError):
            artwork.fit_replacement(bad, tiny)

    def test_optional_boot_jpeg_and_bitmap_export(self):
        stream = io.BytesIO()
        Image.new('RGB', (1280, 1024), 'yellow').save(stream, format='PNG')
        original = scanner.scan_hp_logos(hp(container(resource(LOGO, stream.getvalue())))).images[0]
        hp_logo = self.folder / 'hp-logo.jpg'
        self.assertLessEqual(artwork.export_picture(original, hp_logo, hp_jpeg=True), 32751)
        with Image.open(hp_logo) as check:
            self.assertEqual(check.format, 'JPEG')
            self.assertLessEqual(check.width, 1024)
            self.assertLessEqual(check.height, 768)
        bitmap = self.folder / 'saved.bmp'
        artwork.export_picture(original, bitmap)
        with Image.open(bitmap) as check:
            self.assertEqual(check.size, (1280, 1024))
            self.assertEqual(check.tobytes(), original.rgb)
        self.assertEqual(len(list(self.folder.iterdir())), 2)


class LogoPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.match = scanner.scan_hp_logos(hp(container(resource(LOGO, picture()))))

    def setUp(self):
        self.view = HPLogoPreview()
        self.addCleanup(self.view.close)
        self.view.show()
        self.app.processEvents()

    def test_new_drop_then_cancel_or_error_never_restores_old_preview(self):
        self.view._show_result(self.match)
        self.assertEqual(self.view.choices.count(), 1)
        with patch('hp_logo_preview.Thread'):
            self.view.scan_path('first')
            previous = self.view._messages
            first_stop = self.view._stop
            self.view.scan_path('second')
            self.assertTrue(first_stop.is_set())
            previous.put(('result', self.match))
            self.view._messages.put(('error', 'Not an HP backup'))
            self.view._poll()
            self.assertEqual(self.view.status.text(), 'Not an HP backup')
            self.assertTrue(self.view.canvas.original.isNull())
            self.view.scan_path('third')
            cancelled = self.view._stop
            self.view.action.click()
            self.assertTrue(cancelled.is_set())
            self.assertIsNone(self.view.result)
            self.assertEqual(self.view.choices.count(), 0)
            self.assertFalse(self.view._timer.isActive())

    def test_selection_size_and_empty_state(self):
        self.view._show_result(self.match)
        self.view.actual.click()
        self.app.processEvents()
        self.assertEqual(self.view.canvas.art.size().toTuple(), (106, 138))
        empty = scanner.scan_hp_logos(hp(container(resource(OTHER, b'not a picture'))))
        self.view._show_result(empty)
        self.assertIs(self.view.pages.currentWidget(), self.view.prompt)
        self.assertTrue(self.view.canvas.original.isNull())
        self.assertEqual(self.view.choices.count(), 0)

    def test_all_includes_non_boot_graphics_and_label_corrections(self):
        result = scanner.scan_hp_logos(hp(container(
            resource(BATTERY, picture()),
            resource(OTHER, picture(), 'AC Adapter'),
            resource(OTHER, picture()),
        )))
        self.view._show_result(result)
        self.assertIs(self.view.pages.currentWidget(), self.view.gallery)
        self.assertEqual(self.view.choices.count(), 3)
        self.assertTrue(self.view.filters[None].isChecked())
        self.assertFalse(self.view.filters['Boot logo'].isEnabled())
        self.view.filters['Charging'].click()
        self.assertEqual(self.view.choices.currentRow(), 1)
        self.assertTrue(self.view.choices.isRowHidden(0))
        self.assertTrue(self.view.choices.isRowHidden(2))
        self.assertEqual(self.view.role.currentText(), 'Charging')
        self.view.role.setCurrentText('Warning')
        self.assertEqual(self.view.choices.currentRow(), 1)
        self.assertTrue(self.view.filters[None].isChecked())
        self.assertFalse(self.view.filters['Charging'].isEnabled())
        self.assertIn('Warning', self.view.choices.item(1).text())
        self.view.more.setCurrentIndex(self.view.more.findData('Unknown'))
        self.assertEqual(self.view.choices.currentRow(), 2)
        self.assertEqual(self.view.role.currentText(), 'Unknown')
        self.view.more.setCurrentIndex(self.view.more.findData('Warning'))
        self.assertEqual(self.view.choices.currentRow(), 1)
        self.assertEqual(self.view.role.currentText(), 'Warning')
        self.view.undo.click()
        self.assertEqual(self.view.role.currentText(), 'Charging')
        self.assertFalse(self.view.undo.isEnabled())
        self.assertEqual(self.view.more.findData('Warning'), -1)
        self.assertEqual(result.images[1].category, 'Charging')

    def test_replacement_save_compare_undo_are_per_occurrence_and_reset_on_new_scan(self):
        source = hp(container(resource(LOGO, picture()), resource(LOGO, picture())))
        result = scanner.scan_hp_logos(source)
        self.view._show_result(result)
        original = result.images[0]
        self.assertEqual(self.view.choices.count(), 2)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            path = Path(folder) / 'new.png'
            path.write_bytes(picture('red', 'PNG'))
            target = Path(folder) / 'edited'
            choose = (str(path), '')
            with patch('hp_logo_preview.QFileDialog.getOpenFileName', return_value=choose):
                self.view.change.click()
            self.assertTrue(self.view.compare.isVisible())
            self.assertEqual(self.view.canvas.original.toImage().pixelColor(10, 10).name(), '#ff0000')
            self.view.compare.click()
            self.assertEqual(self.view.canvas.original.toImage().pixelColor(10, 10).name(), '#0000ff')
            self.view.compare.click()
            self.view.choices.setCurrentRow(1)
            self.assertIs(self.view._displayed(1), result.images[1])
            self.assertFalse(self.view.undo.isEnabled())
            self.assertFalse(self.view.compare.isVisible())
            self.view.choices.setCurrentRow(0)
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(target), 'PNG image (*.png)')):
                self.view.save.click()
                self.assertIn('Image saved', self.view.notice.text())
                self.view.save.click()
                self.assertIn('already exists', self.view.notice.text())
            with Image.open(target.with_suffix('.png')) as saved:
                self.assertEqual(saved.size, (106, 138))
                self.assertEqual(saved.getpixel((0, 0))[:3], (255, 0, 0))
            self.view.undo.click()
            self.assertIs(self.view._displayed(0), original)
            with patch('hp_logo_preview.QFileDialog.getOpenFileName', return_value=choose):
                self.view.change.click()
            self.view.role.setCurrentText('Security')
            self.view._show_result(self.match)
            self.assertEqual(self.view._pictures, {})
            self.assertEqual(self.view._labels, {})
            self.assertEqual(self.view.role.currentText(), 'Boot logo')
            self.assertFalse(self.view.compare.isVisible())
        self.assertEqual(result, scanner.scan_hp_logos(source))

    def test_change_to_png_defaults_to_matching_bmp_without_typing_extension(self):
        self.view._show_result(self.match)
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            path = Path(folder) / 'selected.png'
            Image.new('RGBA', (500, 500), (195, 118, 57, 255)).save(path)
            with patch('hp_logo_preview.QFileDialog.getOpenFileName', return_value=(str(path), '')):
                self.view.change.click()
            result = self.view._displayed(0)
            self.assertEqual(self.view.save.text(), 'Save BMP…')
            self.assertIn('PNG  500 × 500', self.view.details.text())
            self.assertIn('BMP · 24-bit  106 × 138', self.view.details.text())
            destination = Path(folder) / 'converted'
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(destination), '')) as save:
                self.view.save.click()
                self.assertEqual(save.call_args.kwargs['selectedFilter'], 'Bitmap (*.bmp)')
                self.assertTrue(save.call_args.args[3].startswith('Bitmap (*.bmp);;'))
            self.assertEqual(destination.with_suffix('.bmp').read_bytes(), result.encoded)
            self.assertFalse(destination.with_suffix('.png').exists())
            self.view.compare.click()
            self.assertEqual(self.view.save.text(), 'Save image…')
            self.view.compare.click()
            self.assertEqual(self.view.save.text(), 'Save BMP…')
            self.view.undo.click()
            self.assertEqual(self.view.save.text(), 'Save image…')
            self.assertNotIn('Auto-fit', self.view.details.text())

    def test_cancel_and_invalid_picture_do_not_change_original(self):
        self.view._show_result(self.match)
        for path in ['', str(Path(__file__).resolve())]:
            with patch('hp_logo_preview.QFileDialog.getOpenFileName', return_value=(path, '')):
                self.view.change.click()
            self.assertFalse(self.view.undo.isEnabled())
        self.assertIn('valid still', self.view.notice.text())
        self.assertIs(self.view._displayed(0), self.match.images[0])

    def test_close_stops_worker(self):
        with patch('hp_logo_preview.Thread'):
            self.view.scan_path('test')
            stop = self.view._stop
            self.view.close()
            self.assertTrue(stop.is_set())
            self.assertFalse(self.view._timer.isActive())

    def test_loaded_image_is_frozen_and_rescans_without_a_file_picker(self):
        source = bytearray(hp(container(resource(LOGO, picture()))))
        with patch('hp_logo_preview.scan_file') as read_file, patch('hp_logo_preview.QFileDialog.getOpenFileName') as browse:
            dialog = HPLogoPreview(data=source)
            self.addCleanup(dialog.close)
            source.clear()
            dialog.show()
            self.assertFalse(dialog.acceptDrops())
            for attempt in range(2):
                if attempt:
                    dialog.action.click()
                for _ in range(100):
                    if dialog.result is not None:
                        break
                    QTest.qWait(20)
                self.assertEqual(dialog.result, self.match, dialog.status.text())
                self.assertEqual(dialog.action.text(), 'Scan again')
            read_file.assert_not_called()
            browse.assert_not_called()

    def test_http_and_multiple_files_are_not_accepted(self):
        mime = QMimeData()
        url = QUrl.fromLocalFile(str(Path(__file__).resolve()))
        with patch('hp_logo_preview.Thread') as worker:
            for urls in ([QUrl('https://example.invalid/')], [url, url]):
                mime.setUrls(urls)
                event = type('Event', (), {'mimeData': lambda self: mime})()
                self.view.dropEvent(event)
            worker.assert_not_called()


class LogoSidebarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from main import BiosServiceTool

        class Sidebar(BiosServiceTool):
            # Mount only the real sidebar and editor. No session cleanup, cloud
            # updates, file watchers or other application services in UI tests.
            def __init__(self):
                QMainWindow.__init__(self)
                self.current_bios_file = None
                self._bios_load_request = None
                self.current_regions_map = {}
                self.setCentralWidget(QWidget())
                self.setup_sidebar(QHBoxLayout(self.centralWidget()))
                self.hex_tabs = QTabWidget(self)
                self.hex_tabs.hide()
                self.hex_tabs.currentChanged.connect(self._on_hex_tab_switched)
                self.add_new_hex_tab('Main BIOS')
                self.bios_loaded_signal.connect(self._on_bios_loaded)
                self.resize(240, 650)

            def closeEvent(self, event):
                event.accept()

        cls.sidebar = Sidebar

    def setUp(self):
        self.view = self.sidebar()
        self.addCleanup(self.view.close)
        self.view.show()
        self.app.processEvents()
        self.button = self.view.btn_hp_boot_logo

    def load(self, brand, data):
        self.view.current_bios_file = 'fixture.bin'
        request = (self.view.current_bios_file, object())
        self.view._bios_load_request = request
        self.view._sync_hp_logo_button()
        self.assertTrue(self.button.isHidden())
        self.view.bios_loaded_signal.emit(request, brand, data)
        self.app.processEvents()
        return request

    def test_hp_action_order_and_click_use_loaded_bytes_without_dmi_extraction(self):
        self.assertTrue(self.button.isHidden())
        data = hp(container(resource(LOGO, picture())))
        self.load('HP', data)
        self.assertTrue(self.button.isVisible() and self.button.isEnabled())
        self.assertEqual(self.button.text(), 'HP BOOT LOGO')
        layout = self.button.parentWidget().layout()
        self.assertEqual(layout.indexOf(self.button), layout.indexOf(self.view.btn_extract_dmi) + 1)
        with patch('hp_logo_preview.HPLogoPreview') as preview:
            self.button.click()
            preview.assert_called_once_with(self.view, data=data)
            self.assertIsInstance(preview.call_args.kwargs['data'], bytes)
            preview.return_value.exec.assert_called_once_with()
        self.assertEqual(self.view.hex_model.get_data(), data)

    def test_visibility_follows_active_tab_not_late_results_or_imported_profiles(self):
        data = hp(container(resource(LOGO, picture())))
        first = self.load('HP', data)
        self.view.add_new_hex_tab('Other')
        self.assertTrue(self.button.isHidden())
        for brand in ('Dell', 'Lenovo', 'Unknown'):
            self.load(brand, b'other')
            self.view._update_brand_tools('HP')
            self.view.bios_loaded_signal.emit(first, 'HP', data)
            self.assertTrue(self.button.isHidden())
            self.assertFalse(self.button.isEnabled())
            self.assertEqual(self.view.hex_model.get_data(), b'other')
        self.view.close_hex_tab(1)
        self.assertTrue(self.button.isVisible())
        self.view.close_hex_tab(0)
        self.assertTrue(self.button.isHidden())


if __name__ == '__main__':
    unittest.main()
