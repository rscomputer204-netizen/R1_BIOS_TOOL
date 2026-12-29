"""Offline Lenovo identity and SPI-order tests. All samples are synthetic."""
from pathlib import Path
import os
import struct
import tempfile
import unittest
import uuid

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from dmi_extractor import DMIExtractor
from lenovo_dmi_extractor import LenovoDMIExtractor
from lenovo_bios_download import from_dmi, LenovoError
import spi_identity


def bvdt(code=b'ABCN42WW', project=b'SAMPLE-IAU'):
    header = bytearray(96)
    header[:6] = b'$BVDT$'
    for slot in (9, 13, 38, 64):
        header[slot] = ord('$')
    header[14:14 + len(code)] = code
    header[39:39 + len(project)] = project
    return bytes(header)


def system_table(serial=b'PF12AB34', model=b'IdeaPad 3 15IAU7', mtm=b'82RK00ABCD'):
    body = bytearray(27)
    body[:8] = bytes((1, 27, 1, 0, 1, 2, 3, 4))
    body[8:24] = uuid.UUID('12345678-1234-4234-9234-000102030405').bytes_le
    body[24] = 6
    return bytes(body) + b'\0'.join((b'LENOVO', mtm, model, serial)) + b'\0\0'


def intel_chip(gbe=False):
    # Logical offsets: descriptor, ME, optional GbE, then the second chip for BIOS.
    data = bytearray(0x4000)
    data[16:20] = bytes.fromhex('5a a5 f0 0f')
    data[22] = 4
    struct.pack_into('<4I', data, 64, 0, 0x000B0004, 0x00010001,
                     0x00030002 if gbe else 0x7fff)
    return bytes(data)


class LenovoIdentity(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def read(self, raw, name='Dell Latitude.bin', regions=None):
        path = self.folder / name
        path.write_bytes(raw)
        messages = []
        result = DMIExtractor.extract_info(str(path), regions=regions, log_cb=messages.append)
        self.assertEqual(path.read_bytes(), raw)
        self.assertFalse(any('[ERROR]' in line for line in messages), messages)
        self.assertEqual(result['Brand'], 'Lenovo')
        return result

    def test_consumer_record_is_not_device_identity(self):
        fake = b'Lenovo Certificate\0Ideapad Products0\0\0' + bvdt() + b'\0$FPT'
        info = self.read(fake.ljust(8192, b'\xff'))
        self.assertEqual(info['Details'], {
            'BIOS ID': 'ABCN42WW', 'Platform ID': 'SAMPLE-IAU', 'Platform': 'Intel',
        })
        self.assertEqual(set(info['ReadOnlyFields']), set(info['Details']))
        self.assertFalse(info['Offsets'])
        self.assertFalse(info['AllOccurrences'])
        with self.assertRaises(LenovoError):
            from_dmi(info)

    def test_bad_header_and_conflicting_records(self):
        damaged = bytearray(bvdt())
        damaged[38] = 0
        for example in (damaged, bvdt()[:40], bvdt() + bvdt(b'X3CN27WW')):
            info = self.read((b'LENOVO\0' + example).ljust(8192, b'\xff'))
            for key in ('BIOS ID', 'Platform ID', 'Serial Number'):
                self.assertNotIn(key, info['Details'])

    def test_identical_mirrors_and_no_filename_hint(self):
        raw = (b'LENV\0' + bvdt() + bvdt()).ljust(8192, b'\xff')
        a = self.read(raw, 'HP EliteBook.bin')
        b = self.read(raw, 'unrelated.img')
        self.assertEqual(a, b)
        self.assertEqual(a['Details']['BIOS ID'], 'ABCN42WW')
        self.assertEqual(DMIExtractor.detect_brand(bvdt(), 'Lenovo.bin'), 'Unknown')

    def test_real_type1_values_offsets_and_uuid(self):
        raw = (b'\xff' * 765 + system_table() + bvdt()).ljust(8192, b'\xff')
        info = self.read(raw)
        for field, value in [('System Model', 'IdeaPad 3 15IAU7'), ('Serial Number', 'PF12AB34'),
                             ('MTM', '82RK00ABCD'), ('Product Number', '82RK00ABCD')]:
            self.assertEqual(info['Details'][field], value)
            start = int(info['Offsets'][field], 16)
            end = int(info['EndOffsets'][field], 16)
            self.assertEqual(raw[start:end], value.encode('ascii'))
        self.assertEqual(info['Details']['UUID'], '12345678-1234-4234-9234-000102030405')
        self.assertEqual(int(info['Offsets']['UUID'], 16), 765 + 8)
        self.assertEqual(info['Encodings']['UUID'], 'BINARY')
        self.assertEqual(from_dmi(info).machine, '82RK')
        self.assertNotIn('Platform ID', info['Offsets'])
        self.assertNotIn('BIOS ID', info['AllOccurrences'])

    def test_conflicting_serial_records_not_promoted(self):
        raw = system_table() + system_table(serial=b'MP45CD78')
        info = self.read(raw.ljust(8192, b'\xff'))
        self.assertNotIn('Serial Number', info['Details'])
        self.assertNotIn('Chassis Serial', info['Details'])
        self.assertNotIn('Serial Number', info['AllOccurrences'])
        self.assertEqual(info['Details']['System Model'], 'IdeaPad 3 15IAU7')

    def test_no_uuid_from_binary_noise_or_unlabelled_guid(self):
        raw = b'LENOVO\0ThinkPad T480\0' + system_table()[8:24] + b'\0'
        raw += b'12345678-1234-4234-9234-000102030405\0'
        info = self.read(raw.ljust(8192, b'\xff'))
        self.assertNotIn('UUID', info['Details'])
        self.assertEqual(info['Details']['System Model'], 'ThinkPad T480')

    def test_bios_id_is_never_chassis_serial(self):
        raw = b'LENOVO\0N24ET70W (1.45)\0Serial Number: N24ET70W\0'
        info = self.read(raw.ljust(8192, b'\xff'))
        self.assertEqual(info['Details']['BIOS ID'], 'N24ET70W')
        self.assertEqual(info['Details']['Model family'], 'ThinkPad T480')
        for name in ('System Model', 'Serial Number', 'Chassis Serial'):
            self.assertNotIn(name, info['Details'])
            self.assertNotIn(name, info['AllOccurrences'])
        self.assertNotIn('BIOS ID', info['Offsets'])

    def test_1s_chassis_label(self):
        raw = b'LENOVO\0ThinkPad T480\x001S20L500ABCDPF12AB34\0N24ET70W (1.45)\0'
        info = self.read(raw.ljust(8192, b'\xff'))
        self.assertEqual(info['Details']['MTM'], '20L500ABCD')
        self.assertEqual(info['Details']['Serial Number'], 'PF12AB34')
        self.assertEqual(info['Details']['Chassis Serial'], 'PF12AB34')
        self.assertTrue(all(m['value'] == 'PF12AB34' for m in info['AllOccurrences']['Serial Number']))

    def test_explicit_fields_and_conflict(self):
        raw = b'LENOVO\0Serial Number: PF12AB34\0System UUID: 12345678-1234-4234-9234-000102030405\0'
        info = self.read(raw.ljust(8192, b'\xff'))
        self.assertEqual(info['Details']['Serial Number'], 'PF12AB34')
        self.assertIn('UUID', info['Details'])
        conflict = raw + b'Serial Number: MP45CD78\0'
        self.assertNotIn('Serial Number', self.read(conflict.ljust(8192, b'\xff'))['Details'])

    def test_reversed_chips_warn_without_changing_the_reported_positions(self):
        bios = (b'LENOVO\0' + bvdt() + system_table()).ljust(0x8000, b'\xff')
        wrong = self.read(bios + intel_chip())
        right = self.read(intel_chip() + bios)
        self.assertEqual(wrong['DescriptorOffset'], len(bios))
        self.assertNotIn('DescriptorOffset', right)
        self.assertEqual(wrong['Details']['Serial Number'], right['Details']['Serial Number'])
        self.assertEqual(int(wrong['Offsets']['Serial Number'], 16), bios.index(b'PF12AB34'))
        self.assertEqual(int(right['Offsets']['Serial Number'], 16), len(intel_chip()) + bios.index(b'PF12AB34'))


class LayoutChecks(unittest.TestCase):
    def test_merge_hints_both_orders_and_ambiguity(self):
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder) / 'a.bin'
            second = Path(folder) / 'b.bin'
            first.write_bytes(b'X' * 0x8000)
            second.write_bytes(intel_chip())
            self.assertEqual(spi_identity.suggest_order(first, second), 'prepend')
            self.assertEqual(spi_identity.suggest_order(second, first), 'append')
            first.write_bytes(intel_chip().ljust(0x8000, b'\0'))
            self.assertIsNone(spi_identity.suggest_order(first, second))
            first.write_bytes(b'\0' * 0x2000)
            self.assertIsNone(spi_identity.suggest_order(first, second))
            self.assertEqual(second.read_bytes(), intel_chip())

    def test_reject_misplaced_signature_bad_bounds_and_overlap(self):
        fake = intel_chip()
        self.assertIsNone(spi_identity.descriptor(fake, 0x4000))
        self.assertIsNone(spi_identity.descriptor(b'\xff' * 64 + fake, 0xC000))
        overlap = bytearray(fake)
        struct.pack_into('<I', overlap, 76, 0x00070002)
        self.assertIsNone(spi_identity.descriptor(overlap, 0xC000))
        self.assertIsNone(spi_identity.misplaced_descriptor(fake + b'X' * 0x8000))

    def test_gbe_requires_both_mapping_and_checksum(self):
        raw = bytearray(intel_chip(gbe=True) + b'\xff' * 0x8000)
        raw[0x2000:0x2006] = bytes.fromhex('02123456789a')
        self.assertFalse(DMIExtractor.extract_mac_address(raw, brand='Lenovo'))
        check = 0xBABA - sum(struct.unpack_from('<63H', raw, 0x2000))
        struct.pack_into('<H', raw, 0x207e, check & 0xffff)
        records = DMIExtractor.extract_mac_address(raw, brand='Lenovo')
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['mac'], '02:12:34:56:78:9A')
        raw[:4096] = intel_chip()[:4096]
        self.assertFalse(DMIExtractor.extract_mac_address(raw, brand='Lenovo'))
        raw[0x4000:0x5000] = intel_chip(gbe=True)[:4096]
        self.assertFalse(DMIExtractor.extract_mac_address(raw, brand='Lenovo'))

    def test_text_mac_and_other_vendor_slots_are_not_lan_evidence(self):
        raw = b'LENOVO\0LOM_MAC:02123456789A\0MAC Address:02:12:34:56:78:9A'
        self.assertFalse(DMIExtractor.extract_mac_address(raw, brand='Lenovo'))


if __name__ == '__main__':
    unittest.main()
