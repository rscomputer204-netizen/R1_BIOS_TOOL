"""Read-only Surface classification and UI regressions using synthetic data only."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PIL import Image
from PySide6.QtWidgets import QApplication

from dmi_extractor import DMIExtractor
from firmware_logo_core import ScanError
from hp_logo_preview import SurfaceLogoPreview
from surface_identity import identify, is_surface
from surface_logo_scanner import scan_surface_logos

if __package__:
    from . import hp_logo_scanner_test as fixtures
else:
    import hp_logo_scanner_test as fixtures


PREFIX = b'XPS\0Microsoft Corporation\0Surface_Laptop_3_1867:1868\0'
BOARD = b'SurfaceIclDebug\0MsBoardIdInfoPei\0'


def gallery():
    data = fixtures.container(
        fixtures.resource(fixtures.OTHER, fixtures.picture('red'), 'SetupBrowser'),
        fixtures.resource(fixtures.LOGO, fixtures.picture('blue'), 'Logo'),
        fixtures.resource(fixtures.LOGO, fixtures.picture('blue'), 'Logo'),
    )
    return PREFIX + fixtures.compressed(data)


class SurfaceIdentityTests(unittest.TestCase):
    def test_sku_wins_over_filename_and_incidental_xps(self):
        for sku, name in (
            ('Surface_Laptop_3_1867:1868', 'Surface Laptop 3'),
            ('Surface_Laptop_Go_1943', 'Surface Laptop Go'),
            ('Surface_Go_2_1926', 'Surface Go 2'),
        ):
            with self.subTest(sku=sku):
                data = b'Microsoft Corporation\0XPS\0' + sku.encode('ascii') + b'\0'
                self.assertEqual(DMIExtractor.detect_brand(data, 'Dell.rom'), 'Surface')
                self.assertEqual(identify(data).model, name)
                self.assertEqual(identify(data).sku, sku)

    def test_wide_unaligned_labels_and_conflict(self):
        data = b'\xff' + 'SurfaceSmbiosType01Family\0SurfaceSmbiosType01ProductName\0Surface_Go_2_1926\0'.encode('utf-16le')
        self.assertEqual(identify(data).model, 'Surface Go 2')
        info = identify(data + PREFIX)
        self.assertEqual(info.evidence, 'Conflicting Surface SKUs')
        self.assertFalse(info.model or info.sku)

    def test_weak_evidence_never_selects_surface_or_dell(self):
        for data in (
            b'XPS', b'Microsoft Corporation\0Surface Laptop', b'Surface_Laptop_Go_1943',
            b'SurfaceFrontPage', b'SurfaceIclDebug', b'Microsoft Corporation\0Surface_Go_2_1926junk',
        ):
            with self.subTest(data=data):
                self.assertIsNone(identify(data))
                self.assertNotIn(DMIExtractor.detect_brand(data, 'Surface.bin'), ('Dell', 'Surface'))

    def test_real_xps_model_and_other_brands_are_preserved(self):
        for data, brand in (
            (b'XPS 13 9310', 'Dell'), ('XPS 9520'.encode('utf-16le'), 'Dell'),
            (b'Dell Inc.\0Microsoft Corporation', 'Dell'), (b'HP Inc.', 'HP'),
            (b'LENOVO\0ThinkPad', 'Lenovo'), (b'ASUSTeK COMPUTER INC.', 'ASUS'),
            (b'Acer Inc.\0Aspire VN7-572G', 'Acer'),
        ):
            with self.subTest(brand=brand):
                self.assertEqual(DMIExtractor.detect_brand(data, 'Surface.bin'), brand)

    def test_two_markers_are_brand_evidence_not_an_sku(self):
        for data in (BOARD, b'CurrentMsSurfaceUefiRuntimeModeVariableName\0SurfaceFrontPage'):
            self.assertTrue(is_surface(data))
            info = identify(data + b'\x00' * 40 + b'_FVH')
            self.assertFalse(info.sku or info.model)
            self.assertNotIn('System Model', info.details())

    def test_family_and_exact_model_are_not_interchangeable(self):
        with patch('surface_identity._family', return_value='Surface Laptop Go') as family:
            self.assertTrue(is_surface(BOARD))
            family.assert_not_called()
            report = identify(BOARD).details()
        self.assertEqual(report['Model family'], 'Surface Laptop Go')
        self.assertNotIn('System Model', report)
        self.assertNotIn('System SKU', report)

    def test_dmi_report_never_offers_writable_offsets(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'Dell.bin'
            data = PREFIX + b'GenuineIntel\0'
            source.write_bytes(data)
            result = DMIExtractor.extract_info(source)
            self.assertEqual(source.read_bytes(), data)
        self.assertEqual(result['Brand'], 'Surface')
        self.assertEqual(result['Details'], identify(data).details('Intel'))
        for key, item in result.items():
            if key not in ('Brand', 'Details'):
                self.assertEqual(item, {})


class SurfaceGalleryTests(unittest.TestCase):
    def test_unrelated_backup_is_rejected(self):
        data = fixtures.hp(fixtures.container(fixtures.resource(fixtures.LOGO, fixtures.picture())))
        with self.assertRaises(ScanError):
            scan_surface_logos(data)

    def test_compressed_ui_and_duplicate_logo_have_distinct_roles(self):
        result = scan_surface_logos(gallery())
        self.assertEqual(result.model, 'Surface Laptop 3')
        self.assertEqual([item.category for item in result.images], ['Boot logo', 'Boot logo', 'Setup UI'])
        self.assertEqual(len(result.logos), 1)
        self.assertEqual(result.logos[0].compression, 'LZMA')
        self.assertEqual(result.warnings, ())

    def test_export_and_undo_do_not_change_source_or_other_copy(self):
        app = QApplication.instance() or QApplication([])
        dialog = SurfaceLogoPreview()
        self.addCleanup(dialog.close)
        sample = gallery()
        before = hashlib.sha256(sample).digest()
        dialog.show()
        dialog._show_result(scan_surface_logos(sample))
        app.processEvents()
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'example.png'
            output = Path(directory) / 'preview.bmp'
            Image.new('RGB', (48, 48), 'yellow').save(source)
            with patch('hp_logo_preview.QFileDialog.getOpenFileName', return_value=(str(source), '')):
                dialog.change.click()
            self.assertEqual(list(dialog._pictures), [0])
            self.assertEqual(dialog._displayed(1).sha256, dialog.result.images[1].sha256)
            with patch('hp_logo_preview.QFileDialog.getSaveFileName', return_value=(str(output), 'Bitmap (*.bmp)')):
                dialog.save.click()
            with Image.open(output) as image:
                self.assertEqual((image.format, image.size), ('BMP', (106, 138)))
            dialog.undo.click()
            self.assertFalse(dialog._pictures)
        self.assertEqual(hashlib.sha256(sample).digest(), before)


class SurfaceSidebarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.LogoSidebarTests.setUpClass()
        cls.app = fixtures.LogoSidebarTests.app

    def setUp(self):
        self.view = fixtures.LogoSidebarTests.sidebar()
        self.addCleanup(self.view.close)
        self.view.show()
        self.app.processEvents()

    def load(self, data):
        view = self.view
        view.current_bios_file = 'fixture.bin'
        request = (view.current_bios_file, object())
        view._bios_load_request = request
        view._sync_logo_buttons()
        view.bios_loaded_signal.emit(request, DMIExtractor.detect_brand(data), data)
        self.app.processEvents()
        return request

    def test_surface_actions_follow_only_active_image(self):
        view = self.view
        self.assertTrue(view.btn_surface_info.isHidden())
        original = self.load(PREFIX)
        self.assertTrue(view.btn_surface_info.isVisible())
        self.assertEqual(view._surface_details()['System Model'], 'Surface Laptop 3')
        self.assertEqual(view.btn_extract_dmi.text(), 'SURFACE DMI EX')
        self.assertTrue(view.btn_apply_patches.isEnabled())
        view._update_brand_tools('Dell')
        view.enable_module_buttons({})
        for btn in (view.btn_smart_me_fix, view.btn_dmi_migrate, view.btn_password_remove,
                    view.btn_auto_patch, view.btn_save_fix):
            self.assertFalse(btn.isEnabled())
            self.assertTrue(btn.text().startswith('SURFACE '))
        view.toggle_tab_read_only(view.hex_tabs.currentWidget())
        self.assertTrue(view.hex_model.document.is_read_only)
        with patch('hp_logo_preview.SurfaceLogoPreview') as preview:
            view.btn_surface_boot_logo.click()
            preview.assert_called_once_with(view, data=PREFIX)
        view.add_new_hex_tab('Other')
        self.assertTrue(view.btn_surface_info.isHidden())
        self.load(b'Dell Inc.\0Latitude')
        view.bios_loaded_signal.emit(original, 'Surface', PREFIX)
        self.assertEqual(view.btn_extract_dmi.text(), 'DELL DMI EX')
        self.assertTrue(view.btn_dell_boot_logo.isVisible())
        self.assertTrue(view.btn_auto_patch.isEnabled())
        self.assertEqual(view.btn_apply_patches.text(), 'BIOS V TEST')
        view.close_hex_tab(1)
        self.assertTrue(view.btn_surface_info.isVisible())
        self.assertFalse(view.btn_save_fix.isEnabled())
        view.close_hex_tab(0)
        self.assertFalse(view._surface_locked())
        self.assertTrue(view.btn_surface_boot_logo.isHidden())
        self.assertIsNone(view.current_bios_file)
        self.assertIsNone(view.hex_tabs.currentWidget().file_path)
        self.assertFalse(view.btn_save_fix.isEnabled())
        self.assertFalse(view.btn_dmi_migrate.isEnabled())
        self.assertFalse(view.btn_extract_dmi.isEnabled())

    def test_direct_drop_and_watcher_replacement_reidentify_buffer(self):
        tab = self.view.add_new_hex_tab('Dell.rom', data=BOARD)
        self.assertTrue(self.view.btn_surface_info.isVisible())
        self.assertTrue(tab.hex_model.document.is_read_only)
        tab.hex_model.set_data(b'not the same firmware')
        self.assertTrue(self.view.btn_surface_info.isHidden())
        self.assertFalse(tab.hex_model.document.is_read_only)

    def test_raw_backup_extension_reaches_confirmation(self):
        from main import _BIOS_OPEN_EXTENSIONS
        from PySide6.QtWidgets import QDialog
        self.assertIn('.bak', _BIOS_OPEN_EXTENSIONS)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.BAK'
            path.write_bytes(PREFIX)
            with patch.object(self.view, 'log_to_terminal'), patch.object(self.view, 'load_bios_file') as load:
                with patch('firmware_confirm_dialog.FirmwareConfirmDialog') as confirmation:
                    confirmation.return_value.exec.return_value = QDialog.DialogCode.Rejected
                    self.view.prompt_and_load_bios(str(path))
                    confirmation.assert_called_once_with(str(path), parent=self.view)
                    load.assert_not_called()
            self.assertEqual(path.read_bytes(), PREFIX)

    def test_reload_same_tab_does_not_leave_surface_controls_behind(self):
        self.load(PREFIX)
        self.load(b'HP Inc.\0EliteBook')
        self.assertTrue(self.view.btn_hp_boot_logo.isVisible())
        self.assertEqual(self.view.btn_dmi_migrate.text(), 'HP RG FIX')
        self.assertTrue(self.view.btn_save_fix.isEnabled())
        self.assertFalse(self.view.btn_surface_boot_logo.isEnabled())
        self.assertFalse(self.view.hex_model.document.is_read_only)


if __name__ == '__main__':
    unittest.main()
