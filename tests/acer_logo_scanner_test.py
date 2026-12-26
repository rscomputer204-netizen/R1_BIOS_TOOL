"""Offline Acer artwork tests with artificial image containers only."""
from collections import Counter
import hashlib
import io
import lzma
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

import acer_logo_scanner as scanner
import hp_logo_images as artwork
from hp_logo_preview import AcerLogoPreview

if __package__:
    from . import hp_logo_scanner_test as fixtures
    from .lenovo_logo_scanner_test import gif
else:
    import hp_logo_scanner_test as fixtures
    from lenovo_logo_scanner_test import gif


GROUPS = (
    (0x10, 'Acer'), (0x20, 'eMachines'), (0x40, 'Founder'),
    (0x30, 'Gateway'), (0x50, 'Packard Bell'),
)
BATTERY = UUID('e119a356-1663-a947-be9f-72040dc6bdbb').bytes_le
CHARGE = UUID('ed41d624-1663-a953-ac9f-5304daeeec02').bytes_le
INSYDE = UUID('931f77d1-10fe-48bf-ab72-773d389e3faa').bytes_le
OTHER = fixtures.OTHER


def acer(volume):
    return b'Acer Inc.\0Aspire VN7-572G\0' + volume


def pcx(size=(73, 40), shade=171):
    image = Image.new('RGB', size)
    image.paste((22, shade, 30), (5, 4, size[0] - 5, size[1] - 4))
    image.putpixel((6, 5), (255, 255, 255))
    stream = io.BytesIO()
    image.quantize(colors=3).save(stream, 'PCX')
    return stream.getvalue()


def record(group, picture, index=0, *, declared=None):
    packed = lzma.compress(picture, format=lzma.FORMAT_ALONE)
    # Native encoder uses the all-ones length and an end marker. Do not
    # mix this with a known-size header except in malformed-input tests.
    if declared is not None:
        packed = packed[:5] + declared.to_bytes(8, 'little') + packed[13:]
    return struct.pack('<HH', 0x1000 + group + index, len(packed) + 2) + packed + b'\0\0'


def art_volume(*entries):
    data = bytearray(fixtures.container(*entries))
    data[16:32] = UUID('7a9354d9-0468-444a-81ce-0bf617d890df').bytes_le
    data[55] = 1
    data[50:52] = bytes(2)
    struct.pack_into('<H', data, 50, -sum(struct.unpack_from('<36H', data)) & 0xffff)
    return bytes(data)


def multibrand():
    return art_volume(*(record(code, pcx(shade=code)) for code, _ in GROUPS))


class AcerScannerTests(unittest.TestCase):
    def test_five_groups_seven_resolutions_each_and_no_filename_guess(self):
        sizes = [(409, 240), (410, 307), (512, 288), (512, 320), (546, 307), (640, 360), (768, 432)]
        records = [record(code, pcx(size, code), i) for code, _ in GROUPS for i, size in enumerate(sizes)]
        result = scanner.scan_acer_logos(acer(art_volume(*records)))
        self.assertEqual(result.model, 'Aspire VN7-572G')
        self.assertEqual(len(result.logos), 35)
        self.assertEqual(Counter(p.logo_brand for p in result.images), {brand: 7 for _, brand in GROUPS})
        self.assertFalse(result.warnings)
        for _, brand in GROUPS:
            images = [p for p in result.images if p.logo_brand == brand]
            self.assertEqual([(p.width, p.height) for p in images], sizes)
            self.assertTrue(all((p.compression, p.bits, p.format) == ('LZMA', 8, 'PCX') for p in images))
            self.assertTrue(all((p.pcx.colors, p.palette_entries) == (3, 256) for p in images))

    def test_only_validated_art_containers_and_group_ids_infer_a_brand(self):
        data = pcx()
        packet = record(0x10, data)
        unrelated = fixtures.container(fixtures.resource(OTHER, data), fixtures.resource(BATTERY, data))
        bad = bytearray(art_volume(packet))
        bad[50] ^= 1
        result = scanner.scan_acer_logos(acer(bytes(bad) + packet + art_volume(record(0x60, data)) + unrelated))
        self.assertFalse(result.logos)
        self.assertEqual([p.category for p in result.images], ['Battery', 'Unknown'])
        self.assertFalse(any(p.logo_brand for p in result.images))
        with self.assertRaises(scanner.ScanError):
            scanner.scan_acer_logos(acer(bytes(bad)))

    def test_nested_resources_and_direct_label_do_not_share_a_role_by_size(self):
        data = pcx((410, 307))
        resources = fixtures.container(
            fixtures.resource(OTHER, data, 'Boot Logo'),
            fixtures.resource(BATTERY, data),
            fixtures.resource(CHARGE, data),
            fixtures.resource(OTHER, data, 'Temperature'),
            fixtures.resource(OTHER, data, 'Warning'),
            fixtures.resource(OTHER, data, 'Setup Logo'),
            fixtures.resource(OTHER, data),
        )
        result = scanner.scan_acer_logos(acer(fixtures.compressed(resources)))
        self.assertFalse(result.warnings)
        self.assertEqual(len(result.logos), 1)
        self.assertEqual([p.category for p in result.images], [
            'Boot logo', 'Battery', 'Charging', 'Temperature', 'Warning', 'Setup UI', 'Unknown',
        ])
        self.assertTrue(all(p.compression == 'LZMA' and not p.logo_brand for p in result.images))
        self.assertTrue(all(p.sha256 == hashlib.sha256(data).hexdigest() for p in result.images))

    def test_odd_width_packed_rows_and_original_pcx_are_preserved(self):
        data = bytearray(pcx((409, 64)))
        struct.pack_into('<H', data, 66, 409)
        # 409 literal indices per row, no even-byte padding.
        rows = (bytes(408) + b'\x01') * 64
        packed = bytes(data[:128]) + rows + bytes(data[-769:])
        result = scanner.scan_acer_logos(acer(art_volume(record(0x10, packed))))
        item = result.logos[0]
        self.assertEqual(item.pcx.encoded, packed)
        self.assertEqual(item.as_image().getpixel((408, 63)), tuple(packed[-765:-762]))
        self.assertNotEqual(item.as_image().getpixel((408, 63)), item.as_image().getpixel((0, 63)))
        self.assertTrue(item.thumbnail)
        self.assertGreater(item.memory, len(packed))

    def test_badge_with_partial_bmp_length_is_bounded_by_its_slot(self):
        picture = bytearray(fixtures.picture('green'))
        picture[2:6] = (54).to_bytes(4, 'little')
        data = fixtures.container(
            fixtures.resource(OTHER, picture),
            fixtures.resource(INSYDE, picture + bytes(2)),
            fixtures.resource(INSYDE, picture[:-4]),
        )
        result = scanner.scan_acer_logos(acer(data))
        self.assertEqual([p.title for p in result.images], ['Insyde logo'])
        self.assertEqual(result.images[0].size, len(picture))
        self.assertEqual(result.images[0].as_image().getpixel((0, 0)), (0, 128, 0))
        self.assertFalse(result.logos)

    def test_rejected_pcx_records_do_not_swallow_following_valid_images(self):
        picture = pcx()
        broken = [
            picture[:128] + b'\xc0' + picture[129:],
            picture[:128] + b'\xff\x01\xff\x01' + picture[128:],
            picture[:66] + b'\xff\xff' + picture[68:],
            picture[:-769] + b'\x00' + picture[-768:],
            picture[:-5],
            picture + b'after the picture',
        ]
        records = [record(0x10, item) for item in broken]
        records.extend([record(0x10, picture, declared=22 << 20), record(0x30, picture)])
        trailing = record(0x10, picture)[:-14]
        result = scanner.scan_acer_logos(acer(art_volume(*records, trailing)))
        self.assertEqual([p.logo_brand for p in result.images], ['Gateway'])
        self.assertTrue(result.warnings)
        self.assertIn('PCX', ' '.join(result.warnings))

    def test_cancellation_and_limits_apply_to_artwork_too(self):
        packet = record(0x10, pcx())
        backup = acer(art_volume(packet, packet))
        with self.assertRaises(scanner.ScanCancelled):
            scanner.scan_acer_logos(backup, cancelled=lambda: True)
        reader = scanner._AcerScanner(lambda: False, lambda text: None, max_expanded=64)
        result = reader.scan(backup)
        self.assertFalse(result.images)
        self.assertTrue(result.warnings)
        reader = scanner._AcerScanner(lambda: False, lambda text: None)
        reader.reader.decoded = 256 << 20
        self.assertFalse(reader.scan(backup).images)
        self.assertTrue(reader.reader.full)
        self.assertTrue(reader.warnings)
        with self.assertRaises(scanner.ScanError):
            scanner.scan_acer_logos(acer(art_volume(*([packet] * 257))))

    def test_backup_path_does_not_override_identity_or_modify_data(self):
        volume = multibrand()
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = Path(folder) / 'Acer-Aspire.bin'
            for name in (b'HP Inc.', b'ASUSTeK', b'Dell Inc.', b'LENOVO', b'Gateway', b''):
                path.write_bytes(name + volume)
                with self.assertRaises(scanner.ScanError):
                    scanner.scan_file(path)
            backup = acer(volume)
            path.write_bytes(backup)
            stamp = path.stat().st_mtime_ns
            self.assertEqual(len(scanner.scan_file(path).images), 5)
            self.assertEqual(path.read_bytes(), backup)
            self.assertEqual(path.stat().st_mtime_ns, stamp)
            self.assertEqual(list(Path(folder).iterdir()), [path])
        with self.assertRaises(scanner.ScanError):
            scanner.scan_acer_logos(bytearray(backup))


class AcerGalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def open_gallery(self, data):
        view = AcerLogoPreview()
        self.addCleanup(view.close)
        view.show()
        view._show_result(scanner.scan_acer_logos(data))
        self.app.processEvents()
        return view

    @staticmethod
    def visible_rows(view):
        return [i for i in range(view.choices.count()) if not view.choices.isRowHidden(i)]

    def test_brand_filter_reset_and_counts_follow_labels(self):
        icons = fixtures.container(fixtures.resource(CHARGE, pcx()))
        view = self.open_gallery(acer(multibrand() + icons))
        self.assertEqual(view.brand_filter.count(), 6)
        self.assertEqual(len(self.visible_rows(view)), 6)
        for i, (_, name) in enumerate(GROUPS):
            view.brand_filter.setCurrentIndex(view.brand_filter.findData(name))
            self.assertEqual(self.visible_rows(view), [i])
            self.assertTrue(view.filters['Boot logo'].isChecked())
            self.assertEqual(view.choices.currentRow(), i)
        view.role.setCurrentText('Battery')
        self.assertEqual(len(self.visible_rows(view)), 6)
        self.assertEqual(view.brand_filter.findData('Packard Bell'), -1)
        self.assertEqual(view.brand_filter.currentIndex(), 0)
        view.undo.click()
        self.assertGreater(view.brand_filter.findData('Packard Bell'), 0)
        view.filters['Boot logo'].click()
        self.assertEqual(len(self.visible_rows(view)), 5)
        view.filters['Charging'].click()
        self.assertEqual(self.visible_rows(view), [5])
        view._show_result(scanner.scan_acer_logos(acer(icons)))
        self.assertTrue(view.brand_filter.isHidden())
        self.assertEqual(len(self.visible_rows(view)), 1)

    def test_auto_fit_original_export_and_independent_duplicate_edits(self):
        original = pcx((409, 240))
        volume = art_volume(record(0x10, original), record(0x20, original))
        view = self.open_gallery(acer(volume))
        self.assertIn('Copy 1/2', view.caption.text())
        view.brand_filter.setCurrentIndex(view.brand_filter.findData('Acer'))
        self.assertEqual(view.save.text(), 'Save PCX…')
        self.assertEqual(view.result.images[0].pcx.colors, 3)
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            root = Path(folder)
            source = root / 'square.png'
            Image.new('RGBA', (500, 500), (255, 0, 0, 255)).save(source)
            with patch('hp_logo_preview.QFileDialog.getOpenFileName', return_value=(str(source), '')):
                view.change.click()
            edited = view._displayed(0)
            self.assertIsInstance(edited, artwork.Replacement)
            self.assertEqual((edited.width, edited.height, edited.bits), (409, 240, 8))
            self.assertEqual(edited.as_image().getpixel((204, 120)), (255, 0, 0))
            self.assertEqual(edited.as_image().getpixel((0, 120)), (0, 0, 0))
            self.assertLessEqual(edited.pcx.colors, 3)
            self.assertIn(f'{edited.size:,} B', view.size_check.text())
            self.assertIn(f'{len(original):,} B', view.size_check.text())
            self.assertEqual(view.brand_filter.currentData(), 'Acer')
            for bad in ('other.bin', 'other.png', 'other.rom'):
                choice = (str(root / bad), 'PCX image (*.pcx)')
                with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=choice):
                    view.save.click()
                self.assertFalse((root / bad).exists())
            output = root / 'preview'
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(output), '')) as pick:
                view.save.click()
                self.assertEqual(pick.call_args.kwargs['selectedFilter'], 'PCX image (*.pcx)')
            self.assertEqual(output.with_suffix('.pcx').read_bytes(), edited.encoded)
            decoded = artwork.fit_replacement(output.with_suffix('.pcx'), view.result.images[0])
            self.assertEqual(decoded.rgb, edited.rgb)
            view.compare.click()
            self.assertIs(view._displayed(0), view.result.images[0])
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(root / 'orig.pcx'), '')):
                view.save.click()
                self.assertEqual((root / 'orig.pcx').read_bytes(), original)
                view.save.click()
                self.assertIn('already exists', view.notice.text())
            with self.assertRaises(ValueError):
                artwork.export_picture(edited, root / 'new.bin')
            with self.assertRaises(FileExistsError):
                artwork.export_picture(edited, root / 'orig.pcx')
            self.assertEqual((root / 'orig.pcx').read_bytes(), original)
            view.brand_filter.setCurrentIndex(view.brand_filter.findData('eMachines'))
            self.assertFalse(view.undo.isEnabled())
            view.brand_filter.setCurrentIndex(view.brand_filter.findData('Acer'))
            self.assertIs(view._displayed(0), edited)
            view.undo.click()
            self.assertFalse(view._pictures)
            self.assertEqual(view.brand_filter.currentData(), 'Acer')

    def test_gif_not_editable_and_switching_to_a_brand_stops_playback(self):
        animation = gif((128, 152), animated=True, transparent=True)
        icons = fixtures.container(fixtures.resource(OTHER, animation))
        view = self.open_gallery(acer(multibrand() + icons))
        view.filters['Animated GIF'].click()
        self.assertFalse(view.change.isEnabled())
        self.assertTrue(view._animation.isActive())
        self.assertIn('2 frames', view.details.text())
        view.play.click()
        self.assertFalse(view._animation.isActive())
        view.play.click()
        self.assertTrue(view._animation.isActive())
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as folder:
            destination = Path(folder) / 'menu.gif'
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(destination), '')):
                view.save.click()
            self.assertEqual(destination.read_bytes(), animation)
        view.brand_filter.setCurrentIndex(view.brand_filter.findData('Founder'))
        self.assertFalse(view._animation.isActive())
        self.assertTrue(view.change.isEnabled())
        self.assertTrue(view.play.isHidden())
        self.assertEqual(view.choices.currentRow(), 2)

    def test_only_active_acer_snapshot_and_rescan_use_the_sidebar(self):
        data = acer(multibrand())
        snapshot = bytearray(data)
        dialog = AcerLogoPreview(data=snapshot)
        self.addCleanup(dialog.close)
        snapshot.clear()
        with patch('hp_logo_preview.QFileDialog.getOpenFileName') as pick:
            for attempt in range(2):
                if attempt:
                    dialog.action.click()
                for _ in range(150):
                    if dialog.result is not None:
                        break
                    QTest.qWait(20)
                self.assertEqual(dialog.choices.count(), 5, dialog.status.text())
                self.assertFalse(dialog.acceptDrops())
                self.assertEqual(dialog.action.text(), 'Scan again')
                self.assertEqual(dialog.brand_filter.currentIndex(), 0)
            pick.assert_not_called()
        fixtures.LogoSidebarTests.setUpClass()
        view = fixtures.LogoSidebarTests.sidebar()
        self.addCleanup(view.close)
        view.show()
        button = view.btn_acer_boot_logo
        self.assertTrue(button.isHidden())
        self.assertEqual(button.text(), 'ACER BOOT LOGO')
        view.current_bios_file = 'sample.bin'
        initial = (view.current_bios_file, object())
        view._bios_load_request = initial
        view.bios_loaded_signal.emit(initial, 'Acer', data)
        self.app.processEvents()
        self.assertTrue(button.isEnabled() and button.isVisible())
        with patch('hp_logo_preview.AcerLogoPreview') as preview:
            button.click()
            preview.assert_called_once_with(view, data=data)
            preview.return_value.exec.assert_called_once_with()
        view.add_new_hex_tab('Other')
        for name in ('HP', 'Lenovo', 'Dell', 'ASUS', 'Unknown'):
            request = (view.current_bios_file, object())
            view._bios_load_request = request
            view.bios_loaded_signal.emit(request, name, b'other')
            view.bios_loaded_signal.emit(initial, 'Acer', data)
            self.assertTrue(button.isHidden())
        view.close_hex_tab(1)
        self.assertTrue(button.isVisible())
        view.close_hex_tab(0)
        self.assertTrue(button.isHidden())


if __name__ == '__main__':
    unittest.main()
