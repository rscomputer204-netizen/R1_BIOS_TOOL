"""Offline Acer gallery: indexed Insyde splashes, setup artwork and GIFs.

A stored logo is a candidate, not evidence of what an individual machine shows.
Only image bytes are decoded. No firmware writing, flashing or hardware access.
"""
import re
import struct
from uuid import UUID

from dmi_extractor import DMIExtractor
from firmware_logo_core import (
    FirmwareImageScanner, MAX_INPUT, ScanCancelled, ScanError, ScanResult, _volume,
)
from hp_logo_images import MAX_IMAGE_BYTES


CATEGORIES = (
    'Boot logo', 'Battery', 'Charging', 'Temperature', 'Warning', 'Animated GIF',
    'Brand logo', 'Background', 'Setup UI', 'Other icon', 'Unknown',
)
_BRAND = re.compile(rb'(?<![A-Za-z])(?:Acer|ACER)(?![A-Za-z])')
_MODEL = re.compile(
    rb'\b(?:Aspire|TravelMate|Nitro|Predator|Swift|Extensa|Spin|Veriton|ConceptD) '
    rb'(?:[0-9] )?[A-Z]{1,5}[0-9]{1,4}-[0-9]{2,4}[A-Z]{0,3}\b'
)


def _identity(data):
    if not _BRAND.search(data) or DMIExtractor.detect_brand(data) != 'Acer':
        raise ScanError('This scanner requires an identifiable Acer BIOS backup.')
    models = set()
    for match in _MODEL.finditer(data):
        models.add(match[0].decode('ascii'))
        if len(models) > 3:
            return ''
    return ' / '.join(sorted(models))


# The observed Insyde artwork volume uses a revision-1 header and its own
# picture table, not FFS2 files. Group IDs are not in alphabetical order.
_ART_VOLUME = UUID('7a9354d9-0468-444a-81ce-0bf617d890df').bytes_le
_GROUPS = {
    0x10: 'Acer',
    0x20: 'eMachines',
    0x40: 'Founder',
    0x30: 'Gateway',
    0x50: 'Packard Bell',
}
LOGO_BRANDS = tuple(_GROUPS.values())
# Two-byte artwork ID, record size, LZMA-alone properties. Require an intact
# record, a bounded decoder and an exact 8-bit PCX before accepting a splash.
_RECORD = re.compile(rb'[\x10-\x16\x20-\x26\x30-\x36\x40-\x46\x50-\x56]\x10..\x5d\x00\x00', re.S)
_PCX = b'\x0a\x05\x01\x08'
_UNKNOWN = ('Unknown', 'Unidentified image', 'No known resource label')
_INSYDE_MARK = UUID('931f77d1-10fe-48bf-ab72-773d389e3faa').bytes_le

# GUIDs describe image slots, not machines. The six charge stages are
# independent still images, not frames of the setup menu animations.
_RAW_SLOTS = {
    _INSYDE_MARK: ('Brand logo', 'Insyde logo'),
    UUID('931f00d1-10fe-48bf-ab72-773d389e3fda').bytes_le: ('Brand logo', 'Intel logo'),
    UUID('6f0cf054-ae6a-418c-a7ce-3c7a7cd74ec0').bytes_le: ('Background', 'Dark background'),
    UUID('e119a356-1663-a947-be9f-72040dc6bdbb').bytes_le: ('Battery', 'Critical low battery'),
    UUID('61efa364-ea63-ea12-ff13-85acea63ec21').bytes_le: ('Warning', 'No bootable device'),
    UUID('32ffac64-1395-faec-3246-ecab326532fa').bytes_le: ('Warning', 'Security boot fail'),
    UUID('78894535-9846-78fc-32fc-aa34bc456989').bytes_le: ('Temperature', 'Temperature alert'),
    UUID('ed31a323-1663-a953-ac9f-5304daeeecbb').bytes_le: ('Battery', 'Connect power'),
    UUID('ed41d624-1663-a953-ac9f-5304daeeec00').bytes_le: ('Charging', 'Charging · 1/6'),
    UUID('ed41d624-1663-a953-ac9f-5304daeeec01').bytes_le: ('Charging', 'Charging · 2/6'),
    UUID('ed41d624-1663-a953-ac9f-5304daeeec02').bytes_le: ('Charging', 'Charging · 3/6'),
    UUID('ed41d624-1663-a953-ac9f-5304daeeec03').bytes_le: ('Charging', 'Charging · 4/6'),
    UUID('ed41d624-1663-a953-ac9f-5304daeeec04').bytes_le: ('Charging', 'Charging · 5/6'),
    UUID('ed41d624-1663-a953-ac9f-5304daeeec05').bytes_le: ('Charging', 'Charging · 6/6'),
    UUID('771f77d1-13af-48bf-2584-773d389e33ca').bytes_le: ('Warning', 'Flash warning'),
}

# Digests of reviewed GIF images, not backups or customer identifiers.
_MENU = {
    'f43ada614e14359b3c8317da3dfb91fc0d71de9511985dbb8e06294659324121': 'Continue',
    '30716c4378fd4eb3ce77f66b134420e421919a2900081e85a5dc91ec65d92314': 'SCU',
    'd7e9f85a9bf9670cd3a00c4f086d051431a5ae97d931b604810ce2ec942dfce4': 'Boot Manager',
    '2b2c071cc00eb40620c501fe129b2e2b8597794c633f19dfbfd7eda3d02a02da': 'Device Management',
    'e34000241a746e2386770a2d57c6d32eed3a6896a5aa6e7e331b71ab713c0e22': 'Boot From File',
    '9c9a8fc8348254c230879ac5d32b21f5c2d7a7457f5de3709a934ea1b8b73bc9': 'Secure Boot Option',
    '9d9cd5fdc4fd8717ed938133bc5ea721e524be326370cf2576cfa669112fae19': 'MEBx',
}

_LABELS = {
    'logo': ('Boot logo', 'Boot logo'),
    'bootlogo': ('Boot logo', 'Boot logo'),
    'splash': ('Boot logo', 'Splash image'),
    'splashscreen': ('Boot logo', 'Splash image'),
    'acerbootlogo': ('Boot logo', 'Acer logo'),
    'battery': ('Battery', 'Battery status'),
    'charging': ('Charging', 'Charging symbol'),
    'temperature': ('Temperature', 'Temperature alert'),
    'warning': ('Warning', 'Warning graphic'),
    'setuplogo': ('Setup UI', 'Setup logo'),
    'background': ('Background', 'Background'),
}


def _role(slot, sections):
    if slot in _RAW_SLOTS:
        return (*_RAW_SLOTS[slot], 'Acer artwork resource')
    for tag, _, _, data in sections:
        if tag != 0x15 or not 2 <= len(data) <= 128 or len(data) % 2:
            continue
        name = bytes(data).decode('utf-16-le', 'replace').strip('\0 ').casefold()
        key = re.sub(r'[ ._-]', '', name)
        if key in _LABELS:
            return (*_LABELS[key], 'Firmware image label')
    return _UNKNOWN


def _classify(picture, hint):
    if picture.gif and picture.gif.animated:
        title = _MENU.get(picture.sha256, 'Animated GIF')
        return 'Animated GIF', title, 'Menu animation' if picture.sha256 in _MENU else 'Multi-frame GIF'
    if hint and hint != _UNKNOWN:
        return hint
    if picture.format == 'ICO' or max(picture.width, picture.height) <= 64:
        return 'Other icon', 'Interface icon', 'Small graphic · use unknown'
    return _UNKNOWN


def _badge_size(data):
    # The Insyde badge declares just the 54-byte header as its file length.
    # Only accept this anomaly inside its known raw section. Bound the RGB
    # plane by its actual stride and exclude any trailing alignment bytes.
    if (len(data) < 54 or data[:2] != b'BM' or int.from_bytes(data[2:6], 'little') != 54
            or struct.unpack_from('<II', data, 10) != (54, 40)):
        return 0
    width, height, planes, depth, encoding = struct.unpack_from('<iiHHI', data, 18)
    if (planes, depth, encoding) != (1, 24, 0) or not 1 <= width <= 4096 or not 1 <= abs(height) <= 4096:
        return 0
    expected = 54 + ((width * 3 + 3) & ~3) * abs(height)
    if expected > MAX_IMAGE_BYTES or not expected <= len(data) <= expected + 3:
        return 0
    return expected


class _AcerScanner(FirmwareImageScanner):
    brand = 'Acer'
    categories = CATEGORIES
    read_standard = True
    compact_previews = True
    animate_gifs = True
    identify = staticmethod(_identity)
    classify = staticmethod(_classify)

    def _extra_volume(self, data, start, depth):
        volume = _volume(data, start, filesystems=(_ART_VOLUME,), revision=1)
        if not volume:
            return False
        first, end, _ = volume
        self.progress('Reading Acer logo groups…')
        covered = first
        for index, marker in enumerate(_RECORD.finditer(data, first, end)):
            self.check()
            if self.reader.full:
                break
            if index >= 256:
                raise ScanError('Too many artwork records in the volume.')
            if marker.start() < covered:
                continue
            if depth >= 3:
                self.warnings.add('Nested compression limit reached. Results are partial.')
                break
            group = data[marker.start()] & 0xf0
            length = struct.unpack_from('<H', data, marker.start() + 2)[0]
            base = marker.start() + 4
            # Length includes a two-byte record trailer, not part of the PCX.
            stop = base + length - 2
            if length < 15 or stop + 2 > end:
                self.warnings.add('Incomplete Acer logo record. Results may be partial.')
                continue
            packed = memoryview(data)[base:stop]
            dictionary = int.from_bytes(packed[1:5], 'little')
            if not 65536 <= dictionary <= 64 << 20:
                self.warnings.add('Unsupported logo compression. Results may be partial.')
                continue
            decoded = self._unpack_lzma(packed, image_only=True)
            if decoded is None:
                continue
            picture = self.reader.read_part(decoded, 'PCX')
            if not picture:
                self.warnings.add('Skipped an unreadable PCX logo.')
                continue
            covered = stop + 2
            brand = _GROUPS[group]
            role = ('Boot logo', f'{brand} logo', f'{brand} splash candidate')
            self._record_image(picture, role, 'LZMA', logo_brand=brand)
        return True

    def regions(self, kind, slot, base, body, sections):
        role = _role(slot, sections)
        # A guided payload can expand directly into an image or into a
        # sequence of raw sections. Do not match signatures in arbitrary code.
        if not sections and (kind in (1, 2) or slot in _RAW_SLOTS):
            sections = [(0x19, 0, 0, body)]
        for tag, offset, _, content in sections:
            if tag not in (0x18, 0x19):
                continue
            if tag == 0x18:
                offset += 16
                content = content[16:]
            if content[:4] == _PCX or role != _UNKNOWN:
                yield base + offset, base + offset + len(content), role

    def _find_images(self, data, locations):
        # These extra readers require validated resource boundaries. The
        # generic pass supplies GIF, JPEG, ordinary BMP and other UI artwork.
        seen = set()
        for start, end, role in locations:
            if self.reader.full:
                return
            if start in seen:
                continue
            part = memoryview(data)[start:end]
            if part[:4] == _PCX:
                fmt = 'PCX'
            elif role[:2] == _RAW_SLOTS[_INSYDE_MARK] and (size := _badge_size(part)):
                fmt = 'BMP'
                part = part[:size]
            else:
                continue
            seen.add(start)
            picture = self.reader.read_part(part, fmt)
            if picture:
                yield start, start + len(part), picture
            else:
                self.warnings.add('Skipped an unreadable Acer image.')
        yield from self.reader.read(data)


def scan_acer_logos(data: bytes, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _AcerScanner(cancelled, progress).scan(data)


def scan_file(path, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _AcerScanner(cancelled, progress).scan_file(path)
