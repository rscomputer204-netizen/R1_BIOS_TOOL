"""Offline tests: exact public catalog matching, download-only staging and Qt controls."""
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch
import zipfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget, QFileDialog

import hp_bios_download as hp
import hp_bios_cache as library
import model_bios_download as common
import asus_bios_download as asus
import acer_bios_download as acer
from hp_bios_dialog import HPBiosDialog
from extractor_dialog import HpRgExtractorDialog


def dmi(brand, model, **extra):
    return {'Brand': brand, 'Details': {
        'System Model': model, 'Serial Number': 'PRIVATE_SERIAL', 'SNID': '12345678901', **extra,
    }}


def zipped(name='update.exe', payload=b'A' * 300000):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_STORED) as archive:
        archive.writestr(name, payload)
    return out.getvalue()


ARCHIVE = zipped()
WIN = b'MZ' + b'X' * 290000
ASUS = dmi('ASUS', 'VivoBook X513EA_X513EA', **{'Board Model': 'X513EA'})
ACER = dmi('Acer', 'Acer Aspire 5 A515-56')


def asus_file(version='318', *, archive=False, payload=WIN):
    name = f'X513EAAS{version}.zip' if archive else f'ASUS_X513EA_{version}_BIOS_Update_2.exe'
    return {
        'Version': version, 'IsRelease': '1', 'FileSize': '0.29 MB', 'ReleaseDate': '2024/08/05',
        'sha256': hashlib.sha256(payload).hexdigest().upper(),
        'DownloadUrl': {'Global': '/pub/ASUS/nb/Image/BIOS/116273/' + name},
    }


def asus_page(*files, model='X513EA', kind='BIOS Update (Windows)'):
    return {'Status': 'SUCCESS', 'Result': {'Model': model, 'Obj': [{'Name': kind, 'Files': list(files)}]}}


def acer_file(version='1.36', *, model='ASPIRE A515-56', payload=ARCHIVE):
    return {
        'category': 'BIOS', 'vendor': 'Acer', 'version': version, 'size': str(len(payload)),
        'date': '2024/04/18',
        'link': (f'GDFiles/BIOS/BIOS/BIOS_Acer_{version}_A_A.zip?acerid=638490175294559145'
                 f'&Step1=&Step2=&Step3={model}&OS=ALL&LC=en&BC=ACER&SC=PA_6'),
    }


def acer_page(*files, title='Aspire A515-56'):
    data = {'globalDownload': {'hits': [{'_source': {
        'title': title,
        'global_download_details': json.dumps({
            'driver': {'files': [acer_file()]}, 'bios': {'files': files},
        }),
    }}]}}
    return '<script type="application/json" id="ssr-preloaded-data">' + json.dumps(data) + '</script>'


class ModelIdentifiers(unittest.TestCase):
    def test_exact_model_and_no_unique_identifiers_in_requests(self):
        for info, expected, page in (
            (ASUS, 'X513EA', json.dumps(asus_page(asus_file()))),
            (ACER, 'ASPIRE_A515-56', acer_page(acer_file())),
        ):
            provider = hp.provider_for(info['Brand'])
            target = provider.from_dmi(info)
            self.assertEqual(target.board, expected)
            with patch.object(hp, '_open', return_value=io.BytesIO(page.encode())) as client:
                board, names, packages = provider.search(target)
                url = client.call_args.args[0].full_url
                self.assertNotIn('PRIVATE', url)
                self.assertNotIn('12345678901', url)
                self.assertEqual(url, provider.catalog_url(expected))
                self.assertEqual((board, names), (expected, [target.model]))
                self.assertEqual(packages[0].board, expected)

    def test_reject_incomplete_conflicting_and_unrelated_fields(self):
        for provider, info in (
            (asus, dmi('ASUS', '')),
            (asus, ACER),
            (asus, dmi('ASUS', 'X513EA', **{'Board Model': 'X515EA'})),
            (asus, dmi('ASUS', 'X513EA/../../other')),
            (acer, dmi('Acer', 'Aspire')),
            (acer, dmi('Acer', 'Aspire A515-56', Model='Aspire A515-56G')),
            (acer, dmi('Acer', 'Nitro AN515-57\x00Aspire A515-56')),
            (acer, dmi('Acer', 'A515-56')),
            (acer, ASUS),
        ):
            with self.subTest(info=info['Brand']), self.assertRaises(ValueError):
                provider.from_dmi(info)

    def test_variants_are_not_dropped(self):
        self.assertEqual(acer.from_dmi(dmi('Acer', 'Nitro 5 AN515-57')).board, 'NITRO_AN515-57')
        self.assertEqual(acer.from_dmi(dmi('Acer', 'Aspire VN7-572G')).board, 'ASPIRE_VN7-572G')
        self.assertEqual(acer.from_dmi(dmi('Acer', 'Aspire A515-56G')).board, 'ASPIRE_A515-56G')
        self.assertEqual(asus.from_dmi(dmi('ASUS', 'ROG Zephyrus G14 GA401IH')).board, 'GA401IH')
        self.assertEqual(asus.from_dmi(dmi('ASUS', 'TP412FAC.308')).board, 'TP412FAC')

    def test_asus_latest_and_exact_archive_metadata(self):
        target = asus.from_dmi(ASUS)
        catalog = asus_page(asus_file('307'), asus_file())
        catalog['Result']['Obj'].append({'Name':'BIOS', 'Files':[asus_file(archive=True, payload=ARCHIVE)]})
        results = asus.parse_catalog(target, catalog)[2]
        self.assertEqual([p.number for p in results], ['Win 318', 'EZ 318', 'Win 307'])
        self.assertEqual([p.older for p in results], [False, False, True])
        blocked = asus_file('320')
        del blocked['sha256']
        self.assertTrue(asus.parse_catalog(target, asus_page(blocked, asus_file()))[2][0].older)
        with self.assertRaises(ValueError):
            asus.parse_catalog(target, asus_page(asus_file(), model='X513EAB'))
        with self.assertRaises(ValueError):
            asus.parse_catalog(target, asus_page(asus_file(), kind='Firmware'))

    def test_acer_page_requires_exact_product_and_bios_only(self):
        target = acer.from_dmi(ACER)
        latest = acer_file('1.37', payload=b'PDF')
        values = acer.parse_catalog(target, acer_page(acer_file('1.9'), latest, acer_file('1.36')))[2]
        self.assertEqual([p.version for p in values], ['1.36', '1.9'])
        self.assertTrue(all(p.older and not p.digest for p in values))
        for page in (acer_page(), acer_page(acer_file(), title='Aspire A515-56G'),
                     acer_page(acer_file(model='ASPIRE A515-56G')), acer_page(acer_file()) * 2,
                     acer_page(dict(acer_file(), category='Driver')), '<html>unsupported</html>'):
            with self.assertRaises(ValueError):
                acer.parse_catalog(target, page)

    def test_urls_checksums_dates_and_conflicting_metadata(self):
        a = asus.from_dmi(ASUS)
        c = acer.from_dmi(ACER)
        rows = [asus_file(), asus_file(), asus_file()]
        rows[0]['DownloadUrl']['Global'] = '//untrusted.invalid/a.exe'
        rows[1]['DownloadUrl']['Global'] = rows[1]['DownloadUrl']['Global'].replace('X513EA', 'X513EAG')
        rows[2]['DownloadUrl']['Global'] += '?v=2'
        for row in [*rows, dict(asus_file(), sha256='00'), dict(asus_file(), ReleaseDate='2025/02/29')]:
            with self.assertRaises(ValueError):
                asus.parse_catalog(a, asus_page(row))
        with self.assertRaises(ValueError):
            asus.parse_catalog(a, asus_page(asus_file(), asus_file(payload=ARCHIVE)))
        for link in ['https://untrusted.invalid/a.zip', 'GDFiles/BIOS/../other.zip',
                     acer_file()['link'] + '&Step3=OTHER']:
            with self.assertRaises(ValueError):
                acer.parse_catalog(c, acer_page(dict(acer_file(), link=link)))


class DownloadAndCache(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.cwd())))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.folder)))
        self.enterContext(patch.object(tempfile, 'tempdir', str(self.folder)))
        self.target = acer.from_dmi(ACER)
        self.catalog = acer.parse_catalog(self.target, acer_page(acer_file()))
        self.source = self.enterContext(patch.object(hp, '_open', side_effect=lambda _: io.BytesIO(ARCHIVE)))
        self.signature = self.enterContext(patch.object(hp, '_verify_publisher'))

    def prepare(self, target=None, catalog=None):
        board, names, rows = catalog or self.catalog
        target = target or self.target
        return library.prepare_download(target, board, names, rows[0], lambda: False, lambda p: None,
                                        brand=target.brand)

    def test_rg_pane_model_downloads_remain_save_only(self):
        app = QApplication.instance() or QApplication([])
        owner = QWidget()
        self.addCleanup(owner.close)
        owner._bios_available = lambda brand: owner._bios_dmi_source[1]['Brand'] == brand

        def wait(ready):
            deadline = time.monotonic() + 5
            while not ready():
                self.assertLess(time.monotonic(), deadline, 'Timed out waiting for BIOS package')
                QTest.qWait(10)

        for info, provider, catalog, payload in (
            (ACER, acer, self.catalog, ARCHIVE),
            (ASUS, asus, asus.parse_catalog(asus.from_dmi(ASUS), asus_page(asus_file())), WIN),
        ):
            brand = info['Brand']
            with self.subTest(brand=brand), patch.object(provider, 'search', return_value=catalog) as lookup:
                owner._bios_dmi_source = (object(), info)
                self.source.reset_mock()
                self.source.side_effect = lambda url: io.BytesIO(payload)
                dialog = HpRgExtractorDialog(owner, '', brand=brand)
                self.addCleanup(dialog.reject)
                pane = dialog.library
                lookup.assert_not_called()
                pane.show_versions.click()
                wait(lambda: pane.phase == 'ready')
                pane.save.click()
                wait(lambda: pane.phase == 'ready' and dialog._stop is None)
                self.assertEqual(dialog.extract_btn.text(), 'SAVE COPY', dialog.status.text())
                self.assertEqual(Path(dialog.selected_file).read_bytes(), payload)
                self.assertTrue(pane.export.isHidden())
                self.assertEqual(self.source.call_count, 1)
                output = self.folder / brand
                output.mkdir()
                with patch.object(QFileDialog, 'getExistingDirectory', return_value=str(output)):
                    dialog.extract_btn.click()
                    wait(lambda: dialog._stop is None)
                self.assertFalse(dialog.result())
                self.assertEqual((output / Path(dialog.selected_file).name).read_bytes(), payload)
                self.assertEqual(self.source.call_count, 1)
                dialog.reject()
                app.processEvents()

    def test_acer_cache_no_overwrite_or_network_on_preload(self):
        pending = self.prepare()
        self.assertIsNone(library.saved_selection(self.target, brand='Acer'))
        self.assertEqual(pending.package.digest, hashlib.sha256(ARCHIVE).hexdigest())
        pending.publish()
        self.source.reset_mock()
        selected = library.saved_selection(self.target, brand='Acer')
        output = library.verified_copy(selected, self.folder, lambda: False, brand='Acer')
        self.assertEqual(output.read_bytes(), ARCHIVE)
        self.assertEqual(output.suffix, '.zip')
        with self.assertRaises(ValueError):
            library.verified_copy(selected, self.folder, lambda: False, brand='Acer')
        self.source.assert_not_called()
        self.signature.assert_not_called()
        other = acer.from_dmi(dmi('Acer', 'Aspire A515-56G'))
        self.assertIsNone(library.saved_selection(other, brand='Acer'))
        self.assertIsNone(library.saved_selection(self.target, brand='ASUS'))
        output.unlink()
        folder = library._root('Acer') / selected[0]
        package_file = next(folder.glob('*.zip'))
        package_file.write_bytes(b'Z' + ARCHIVE[1:])
        with self.assertRaises(ValueError):
            library.verified_copy(selected, self.folder, lambda: False, brand='Acer')
        self.assertFalse(output.exists())

    def test_wrong_model_cache_is_rejected_and_never_downloaded(self):
        pending = self.prepare()
        pending.publish()
        record = library._root('Acer') / self.target.board / 'selection.json'
        original = json.loads(record.read_text('utf-8'))
        self.source.reset_mock()
        for key, value in [('board', 'NITRO_AN515-57'), ('brand', 'ASUS'), ('filename', '../wrong.zip'),
                           ('url', 'https://untrusted.invalid'), ('digest', 'bad')]:
            entry = json.loads(json.dumps(original))
            entry['package'][key] = value
            record.write_text(json.dumps(entry), encoding='utf-8')
            self.assertIsNone(library.saved_selection(self.target, brand='Acer'))
        self.source.assert_not_called()

    def test_asus_pins_exact_bytes_and_requires_windows_signer(self):
        target = asus.from_dmi(ASUS)
        catalog = asus.parse_catalog(target, asus_page(asus_file()))
        self.source.side_effect = lambda _: io.BytesIO(WIN)
        pending = self.prepare(target, catalog)
        self.assertEqual(pending.package.size, len(WIN))
        self.assertNotEqual(catalog[2][0].size, len(WIN))
        pending.publish()
        saved = library.saved_selection(target, brand='ASUS')
        copy = library.verified_copy(saved, self.folder, lambda: False, brand='ASUS')
        self.assertEqual(copy.read_bytes(), WIN)
        self.assertEqual(self.signature.call_count, 2)
        self.assertEqual(self.signature.call_args.args[1], 'ASUS')
        self.signature.side_effect = ValueError('Signature not accepted')
        with self.assertRaises(ValueError):
            self.prepare(target, catalog)
        self.source.side_effect = lambda _: io.BytesIO(WIN + b'x')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            self.prepare(target, catalog)
        self.assertEqual(saved, library.saved_selection(target, brand='ASUS'))

    def test_asus_ez_flash_zip_preserved_and_pinned(self):
        target = asus.from_dmi(ASUS)
        catalog = asus.parse_catalog(target, asus_page(asus_file(archive=True, payload=ARCHIVE), kind='BIOS'))
        self.prepare(target, catalog).publish()
        saved = library.saved_selection(target, brand='ASUS')
        copy = library.verified_copy(saved, self.folder, lambda: False, brand='ASUS')
        self.assertEqual(copy.suffix, '.zip')
        self.assertEqual(copy.read_bytes(), ARCHIVE)
        self.signature.assert_not_called()

    def test_document_only_traversal_truncation_and_cancellation_never_publish(self):
        for payload in [zipped('../update.exe'), zipped('Guide.pdf'), zipped('C:/temp.exe'),
                        zipped('nested/file.exe').replace(b'nested/', b'nested\\'),
                        b'bad' * 120000, ARCHIVE[:-22]]:
            bad = acer.parse_catalog(self.target, acer_page(acer_file(payload=payload)))
            self.source.side_effect = lambda _, value=payload: io.BytesIO(value)
            with self.assertRaises((ValueError, OSError)):
                self.prepare(catalog=bad)
        self.source.side_effect = lambda _: io.BytesIO(ARCHIVE[:-5])
        with self.assertRaises(ValueError):
            self.prepare()
        self.source.side_effect = lambda _: io.BytesIO(ARCHIVE)
        stop = Event()
        with self.assertRaisesRegex(ValueError, 'cancelled'):
            common.receive(self.catalog[2][0], self.folder, stop.is_set, lambda percent: stop.set())
        self.assertIsNone(library.saved_selection(self.target, brand='Acer'))
        self.assertFalse(list(self.folder.rglob('.download-*')))
        self.assertFalse(list(self.folder.rglob('.r1-oem-*')))
