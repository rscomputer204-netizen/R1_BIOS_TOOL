"""HP shared catalog and T70 service-copy regression tests. No network or real firmware."""
import hashlib
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import hp_bios_cache as cache
import hp_bios_download as hp
from rg_engine import hp_t70 as t70
from rg_engine.board_matcher import detect_board_info, hp_rom_identity, rank_candidates


_MODEL = 'HP ProBook 450 G8 Notebook PC'
_BOARDS = ('87e1', '8808', '8a75', '8a77', '8a85')


def platform_list(boards=_BOARDS):
    root = ET.Element('Platforms')
    for board in boards:
        entry = ET.SubElement(root, 'Platform')
        ET.SubElement(entry, 'SystemID').text = board.upper()
        ET.SubElement(entry, 'ProductName').text = _MODEL
        ET.SubElement(entry, 'ProductName').text = 'Unrelated marketing name ' + board
        system = ET.SubElement(entry, 'OS')
        ET.SubElement(system, 'OSArchitecture').text = '64'
        ET.SubElement(system, 'OSReleaseIdFilename').text = '24h2'
        ET.SubElement(system, 'IsWindows11').text = 'true'
        ET.SubElement(system, 'OSBuildId').text = '26100'
    return root


def reference(board, digest, older=False):
    root = ET.Element('Reference')
    info = ET.SubElement(ET.SubElement(root, 'SystemInfo'), 'System')
    ET.SubElement(info, 'SystemID').text = board
    section = ET.SubElement(root, 'Solutions-Superseded' if older else 'Solutions')
    row = ET.SubElement(section, 'UpdateInfo')
    values = {
        'Category': 'BIOS', 'Id': 'sp123', 'SHA256': digest,
        'Url': 'https://ftp.hp.com/pub/softpaq/sp1-500/sp123.exe',
        'Version': '01.25.01', 'Name': 'HP BIOS', 'Size': '7', 'DateReleased': '2026-08-06',
    }
    for name, value in values.items():
        ET.SubElement(row, name).text = value
    return root


class SharedHPCatalog(unittest.TestCase):
    def setUp(self):
        self.target = hp.from_dmi({'Brand': 'HP', 'Details': {'System Model': _MODEL}})
        self.received = []
        self.refs = {board: reference(board, hashlib.sha256(b'fixture').hexdigest()) for board in _BOARDS}
        self.enterContext(patch.object(hp, '_catalog', side_effect=self.read_catalog))

    def read_catalog(self, url):
        if url.endswith('platformList.cab'):
            return platform_list()
        key = url.split('/')[-2]
        self.received.append(key)
        if key not in self.refs:
            raise OSError('missing reference')
        return self.refs[key]

    def test_all_boards_consulted_without_guessing_a_system_id(self):
        board, names, releases = hp.search(self.target)
        self.assertEqual(board.split(' / '), [item.upper() for item in _BOARDS])
        self.assertEqual(self.received, list(_BOARDS))
        self.assertEqual(names, [_MODEL])
        self.assertEqual([item.number for item in releases], ['sp123'])
        with self.assertRaises(hp.HPError):
            hp.resolve_platform(platform_list(), self.target)

    def test_known_board_only_consults_that_board(self):
        board, _, _ = hp.search(hp.Identity('8808', self.target.model))
        self.assertEqual(board, '8808')
        self.assertEqual(self.received, ['8808'])

    def test_missing_reference_fails_closed(self):
        self.refs.pop(_BOARDS[-1])
        with self.assertRaisesRegex(hp.HPError, '8A85'):
            hp.search(self.target)

    def test_same_number_different_digest_is_not_common(self):
        self.refs['8a75'] = reference('8a75', 'a' * 64)
        with self.assertRaisesRegex(hp.HPError, 'No identical'):
            hp.search(self.target)

    def test_foreign_reference_is_rejected(self):
        self.refs['8808'] = self.refs['8a75']
        with self.assertRaisesRegex(hp.HPError, 'another board'):
            hp.search(self.target)

    def test_superseded_package_never_promoted_to_current(self):
        self.refs['87e1'] = reference('87e1', hashlib.sha256(b'fixture').hexdigest(), older=True)
        with self.assertRaises(hp.HPError):
            hp.search(self.target)

    def test_cancellation_stops_before_another_reference(self):
        with self.assertRaisesRegex(hp.HPError, 'cancelled'):
            hp.search(self.target, lambda: bool(self.received))
        self.assertEqual(self.received, ['87e1'])

    def test_offline_saved_choice_only_for_common_boards_and_queried_model(self):
        board, names, packages = hp.search(self.target)
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(root)))
            def fetch(package, folder, *_):
                (Path(folder) / 'sp123.exe').write_bytes(b'fixture')
            with patch.object(hp, 'download', side_effect=fetch):
                pending = cache.prepare_download(self.target, board, names, packages[0], lambda: False, None)
                pending.publish()
            selection = cache.saved_selection(self.target)
            self.assertEqual(selection, (board, packages[0]))
            self.assertEqual(cache.saved_selection(hp.Identity('8a77', '')), selection)
            self.assertIsNone(cache.saved_selection(hp.Identity('1234', '')))
            self.assertIsNone(cache.saved_selection(hp.Identity('', 'HP ProBook 450 G9')))
            with patch.object(hp, '_verify_publisher') as verify:
                saved = cache.verified_copy(selection, root, lambda: False)
                self.assertEqual(saved.read_bytes(), b'fixture')
                verify.assert_called_once_with(saved, 'HP')


def record(family=b'T70'):
    return (struct.pack('<4I', 0x140, 0x234, 2, 0) + family.ljust(16, b'\0')
            + struct.pack('<I6H', 2026, 6, 17, 25, 1, 0, 1))


def synthetic_region():
    # Sparse fake data with just enough layout information for the reader.
    data = bytearray(t70._REGION_SIZE)
    for pos, size, guid in t70._VOLUMES:
        data[pos+16:pos+32] = guid
        struct.pack_into('<Q4sIH', data, pos+32, size, b'_FVH', 0, 72)
        data[pos+55] = 2
        struct.pack_into('<IIQ', data, pos+56, size // 4096, 4096, 0)
        checksum = -sum(struct.unpack_from('<36H', data, pos)) & 0xffff
        struct.pack_into('<H', data, pos+50, checksum)
    for pos in (0x4c230, 0x90a230, 0xc84230):
        data[pos:pos+48] = record()
    for pos in (0xb30000, 0xea0000):
        data[pos:pos+32] = t70._RESOURCE_PAIR
    struct.pack_into('<16sI2s', data, t70._NV_START + 72, t70._NV_STORE, 0x3dfb8, b'\x5a\xfe')
    return bytes(data)


def fake_member(region):
    return (struct.pack('<I', 1).ljust(512, b'\0')
            + struct.pack('<16sIIII', t70._BIOS_COMPONENT, 0x120, 0, 0x120 + len(region), 0x01190100)
            + bytes(256) + region)


class T70Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.region = synthetic_region()
        cls.member = fake_member(cls.region)
        prefix = bytearray(t70._REGION_SIZE)
        prefix[16:20] = b'\x5a\xa5\xf0\x0f'
        struct.pack_into('<I', prefix, 20, 4 << 16)
        struct.pack_into('<16I', prefix, 64, 0, 0x1fff1000, 0x0fff0001, *([0x7fff] * 13))
        cls.main = bytes(prefix) + cls.region

    def test_embedded_rom_records_win_over_component_text(self):
        info = detect_board_info(b'HP Inc. FSEQ Ver. 01.25.01 ' + self.region)
        self.assertEqual(info['primary_family'], 'T70')
        self.assertEqual(info['primary_version'], '01.25.01')
        self.assertIsNone(hp_rom_identity(record()))
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            hp_rom_identity(record() + record(b'T85'))

    def test_candidate_content_not_filename_or_same_size(self):
        with tempfile.TemporaryDirectory() as folder:
            correct = Path(folder) / 'first.bin'
            other = Path(folder) / 'T70_01250100.bin'
            correct.write_bytes(self.member)
            other.write_bytes(self.member.replace(record(), record(b'T85')))
            ranking, _ = rank_candidates([str(other), str(correct)], self.main)
            self.assertEqual(ranking[0]['path'], str(correct))
            self.assertTrue(ranking[0]['is_match'])
            self.assertTrue(ranking[1]['blocked'])

    def test_descriptor_rejects_recovery_or_wrong_partition(self):
        self.assertEqual(t70._check_main(self.main), '01.25.01')
        for pos in (0x10, 0x44, 0x48):
            damaged = bytearray(self.main)
            damaged[pos] ^= 1
            with self.assertRaises(t70.T70Error):
                t70._check_main(damaged)

    def test_container_bounds_version_guid_and_checksums(self):
        self.assertEqual(t70._check_member(self.member, '01.25.01'), self.region)
        with self.assertRaises(t70.T70Error):
            t70._check_member(self.member, '01.24.03')
        with self.assertRaises(t70.T70Error):
            t70._check_member(self.member[:-1], '01.25.01')
        for pos in (0, 512, 528, 536, 800+0x3b032, 800+0x88a048, 800+0xb30000):
            damaged = bytearray(self.member)
            damaged[pos] ^= 1
            with self.assertRaises(t70.T70Error):
                t70._check_member(damaged, '01.25.01')

    def test_existing_files_wrong_selection_and_changed_inputs_never_written(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'source.bin'
            choice = root / 'candidate.bin'
            destination = root / 'test.bin'
            source.write_bytes(b'original')
            choice.write_bytes(b'modified')
            review = t70.Review(source, t70._digest(b'original'), '01.03.01', 'sp123',
                                '01.25.01', (choice,), choice, t70._digest(b'old'))
            with self.assertRaisesRegex(t70.T70Error, 'new BIN'):
                t70.save_copy(review, choice, source)
            with self.assertRaisesRegex(t70.T70Error, 'verified T70'):
                t70.save_copy(review, source, destination)
            with self.assertRaisesRegex(t70.T70Error, 'changed'):
                t70.save_copy(review, choice, destination)
            self.assertEqual(source.read_bytes(), b'original')
            self.assertFalse(destination.exists())

    def test_no_archive_reader_if_hp_signature_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'backup.bin'
            package = root / 'sp123.exe'
            source.write_bytes(self.main)
            package.write_bytes(b'fixture')
            release = hp.Package('sp123', 'HP BIOS', '01.25.01', '2026-08-06', 7,
                                 t70._digest(b'fixture'), 'https://ftp.hp.com/', False)
            with patch.object(t70, '_details', return_value={'System Model': _MODEL}), \
                 patch.object(hp, 'search', return_value=('8808', [_MODEL], [release])), \
                 patch.object(hp, '_verify_publisher', side_effect=hp.HPError('invalid signature')), \
                 patch.object(t70.subprocess, 'run') as reader:
                with self.assertRaisesRegex(hp.HPError, 'signature'):
                    t70.prepare(source, package, root)
                reader.assert_not_called()

    def test_details_accepts_t70_models_and_rejects_other_models(self):
        nv_offset = hex(t70._REGION_SIZE + t70._NV_START + 0x100)
        for model_name in (
            'HP ProBook 430 G8 Notebook PC',
            'HP ProBook 440 G8 Notebook PC',
            'HP ProBook 450 G8 Notebook PC',
        ):
            dmi = {
                'Details': {'System Model': model_name, 'Serial Number': '5CD1370XBL'},
                'Offsets': {'System Model': nv_offset, 'Serial Number': nv_offset},
                'Lengths': {'System Model': len(model_name), 'Serial Number': 10},
            }
            with patch.object(t70.HPDMIExtractor, 'extract', return_value=dmi):
                fields = t70._details('dummy.bin')
                self.assertEqual(fields['System Model'], model_name)

        bad_model = {
            'Details': {'System Model': 'HP ProBook 450 G9 Notebook PC', 'Serial Number': '5CD1370XBL'},
            'Offsets': {'System Model': nv_offset, 'Serial Number': nv_offset},
            'Lengths': {'System Model': 29, 'Serial Number': 10},
        }
        with patch.object(t70.HPDMIExtractor, 'extract', return_value=bad_model):
            with self.assertRaisesRegex(t70.T70Error, '430/440/450 G8'):
                t70._details('dummy.bin')

        no_serial = {
            'Details': {'System Model': 'HP ProBook 440 G8 Notebook PC'},
            'Offsets': {'System Model': nv_offset},
            'Lengths': {'System Model': 29},
        }
        with patch.object(t70.HPDMIExtractor, 'extract', return_value=no_serial):
            with self.assertRaisesRegex(t70.T70Error, '430/440/450 G8'):
                t70._details('dummy.bin')

    def test_save_copy_replaces_entire_bios_region_without_copying_old_dmi(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / '440_g8.bin'
            choice = root / 'T70_01250100.bin'
            destination = root / '440_g8_out.bin'

            fw_region = bytearray(self.region)
            fw_region[:t70._PRE_FV] = b'\xff' * t70._PRE_FV
            member = fake_member(bytes(fw_region))
            choice.write_bytes(member)

            orig_main = bytearray(self.main)
            logo_off = t70._REGION_SIZE + 0x9000
            dmi_off = t70._REGION_SIZE + t70._NV_START + 0x200
            orig_main[logo_off:logo_off+10] = b'\xff\xd8\xff\xe0\x00\x10JFIF'
            orig_main[dmi_off:dmi_off+10] = b'5CD1370XBL'
            source.write_bytes(bytes(orig_main))

            nv_offset = hex(t70._REGION_SIZE + t70._NV_START + 0x100)
            dmi = {
                'Details': {'System Model': 'HP ProBook 440 G8 Notebook PC', 'Serial Number': '5CD1370XBL'},
                'Offsets': {'System Model': nv_offset, 'Serial Number': nv_offset},
                'Lengths': {'System Model': 29, 'Serial Number': 10},
            }
            review = t70.Review(source, t70._digest(bytes(orig_main)), '01.25.01', 'sp173874',
                                '01.25.01', (choice,), choice, t70._digest(member),
                                'HP ProBook 440 G8 Notebook PC')
            with patch.object(t70.HPDMIExtractor, 'extract', return_value=dmi):
                report = t70.save_copy(review, choice, destination)
            written = destination.read_bytes()
            self.assertEqual(report['size'], len(orig_main))
            self.assertEqual(written[:t70._REGION_SIZE], bytes(orig_main[:t70._REGION_SIZE]))
            self.assertEqual(written[t70._REGION_SIZE:], bytes(fw_region))
            self.assertNotIn(b'5CD1370XBL', written)


if __name__ == '__main__':
    unittest.main()
