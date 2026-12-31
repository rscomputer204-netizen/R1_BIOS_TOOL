"""Shared, read-only firmware artwork discovery for local BIOS snapshots.

Image decoding, file/section access, expansion limits and cancellation are common.
Each OEM scanner supplies identity checks, image regions and suggested uses.
"""
from dataclasses import dataclass
import hashlib
import lzma
import os
from pathlib import Path
import re
import stat
import struct
from uuid import UUID

from hp_logo_images import MAX_IMAGE_BYTES, ImageReader, Picture


class ScanError(ValueError):
    """An unsupported input, incomplete read or resource limit."""


class ScanCancelled(ScanError):
    pass


@dataclass(frozen=True, kw_only=True)
class Logo(Picture):
    category: str
    title: str
    evidence: str
    compression: str
    logo_brand: str = ''


@dataclass(frozen=True)
class ScanResult:
    model: str
    size: int
    images: tuple[Logo, ...]
    volumes: int
    warnings: tuple[str, ...]
    source_digest: str = ''

    @property
    def logos(self):
        """Distinct boot candidates; images preserves every occurrence in scan order."""
        by_digest = {}
        for item in self.images:
            if item.category == 'Boot logo':
                by_digest.setdefault(item.sha256, item)
        return tuple(by_digest.values())


_MIB = 1024 * 1024
MAX_INPUT = 128 * _MIB
MAX_STREAM = 64 * _MIB
MAX_EXPANDED = 128 * _MIB
_FFS2 = UUID('8c8ce578-8a3d-4f1c-9935-896185c32dd3').bytes_le
_FFS3 = UUID('5473c07a-3dcb-4dca-bd6f-1e9689e7349a').bytes_le
_LZMA = UUID('ee4e5898-3914-4259-9d6e-dc7bd79403cf').bytes_le
_COMPRESSED, _GUIDED = 0x01, 0x02


def _volume(data, start, *, filesystems=(_FFS2, _FFS3), revision=2):
    """Validate a volume header. Only explicitly requested filesystems are accepted."""
    if start < 0 or start + 64 > len(data) or data[start+16:start+32] not in filesystems:
        return None
    size, flags, header, ext = struct.unpack_from('<Q4xIH2xH', data, start+32)
    if data[start+55] != revision or not 64 <= header <= min(4096, size) or header % 2:
        return None
    if size > len(data) - start or sum(struct.unpack_from(f'<{header // 2}H', data, start)) & 0xffff:
        return None
    if ext:
        if not header <= ext <= size - 20:
            return None
        length = struct.unpack_from('<I', data, start + ext + 16)[0]
        if not 20 <= length <= size - ext:
            return None
        header = ext + length
    return start + ((header + 7) & ~7), start + size, 0xff if flags & 0x800 else 0


def _files(data, volume):
    pos, end, erased = volume
    for _ in range(4096):
        if pos + 24 > end or data[pos:pos+24] == bytes([erased]) * 24:
            return
        kind, flags = data[pos+18:pos+20]
        header = 32 if flags & 1 else 24
        if pos + header > end:
            return
        size = int.from_bytes(data[pos+24:pos+32] if flags & 1 else data[pos+20:pos+23], 'little')
        if not header <= size <= end - pos:
            return
        state = data[pos+23] ^ erased
        check = sum(data[pos:pos+header]) - data[pos+17] - data[pos+23]
        if kind not in (0, 0xf0) and state == 7 and not (check & 0xff):
            body = memoryview(data)[pos+header:pos+size]
            valid = ((sum(body) + data[pos+17]) & 0xff) == 0 if flags & 0x40 else data[pos+17] == 0xaa
            if valid:
                yield kind, bytes(data[pos:pos+16]), pos + header, body
        pos += (size + 7) & ~7
    raise ScanError('Too many files in the firmware volume.')


def _sections(body):
    """Parse an FFS section sequence, including 32-bit extended sizes."""
    result = []
    pos = 0
    while pos + 4 <= len(body):
        size = int.from_bytes(body[pos:pos+3], 'little')
        header = 4
        if size == 0xffffff:
            if pos + 8 > len(body):
                return []
            header = 8
            size = int.from_bytes(body[pos+4:pos+8], 'little')
        if not header <= size <= len(body) - pos or len(result) >= 256:
            return []
        result.append((body[pos+3], pos + header, header, body[pos+header:pos+size]))
        pos += (size + 3) & ~3
    return result


class _BitReader:
    def __init__(self, data):
        self.buf = data
        self.bit = 0

    def take(self, width):
        if width == 0:
            return 0
        start, offset = divmod(self.bit, 8)
        if width == 1 and start < len(self.buf):
            self.bit += 1
            return (self.buf[start] >> (7 - offset)) & 1
        self.bit += width
        if self.bit > len(self.buf) * 8 or width > 24:
            raise ValueError('Unexpected end of compressed data')
        end = (self.bit + 7) // 8
        value = int.from_bytes(self.buf[start:end], 'big')
        return (value >> (8 * (end - start) - offset - width)) & ((1 << width) - 1)


def _codebook(lengths):
    # Canonical codes are assigned by increasing length and then symbol number.
    table = {}
    code = 0
    for width in range(1, 17):
        code <<= 1
        for symbol, length in enumerate(lengths):
            if length != width:
                continue
            if code >= 1 << width:
                raise ValueError('Bad compressed section prefix table')
            table[(width, code)] = symbol
            code += 1
    if not table:
        raise ValueError('Empty prefix table')
    return table


def _decode_value(reader, table):
    if isinstance(table, int):
        return table
    value = 0
    for width in range(1, 17):
        value = (value << 1) | reader.take(1)
        entry = table.get((width, value))
        if entry is not None:
            return entry
    raise ValueError('Invalid encoded symbol')


def _length_codebook(reader, number, nbits, skip=False):
    amount = reader.take(nbits)
    if amount == 0:
        single = reader.take(nbits)
        if single >= number:
            raise ValueError('Invalid fixed symbol')
        return single
    if amount > number:
        raise ValueError('Invalid codebook length')
    lengths = []
    while len(lengths) < amount:
        width = reader.take(3)
        if width == 7:
            while reader.take(1):
                width += 1
                if width > 16:
                    raise ValueError('Code width out of bounds')
        lengths.append(width)
        if skip and len(lengths) == 3:
            lengths.extend([0] * reader.take(2))
    if len(lengths) > number:
        raise ValueError('Invalid table padding')
    return _codebook(lengths)


def _literal_codebook(reader, tree):
    amount = reader.take(9)
    if not amount:
        single = reader.take(9)
        if single >= 510:
            raise ValueError('Invalid literal')
        return single
    if amount > 510:
        raise ValueError('Too many codes')
    lengths = []
    while len(lengths) < amount:
        item = _decode_value(reader, tree)
        if item == 0:
            lengths.append(0)
        elif item == 1:
            lengths.extend([0] * (reader.take(4) + 3))
        elif item == 2:
            lengths.extend([0] * (reader.take(9) + 20))
        else:
            lengths.append(item - 2)
        if len(lengths) > 510:
            raise ValueError('Invalid literal prefix table')
    return _codebook(lengths)


def _read_standard_section(part, limit, check):
    """Read a bounded EFI_STANDARD_COMPRESSION stream in memory (UEFI PI)."""
    if len(part) <= 13:
        raise ValueError('Truncated section')
    declared, method, packed_size, second_size = struct.unpack_from('<IBII', part)
    if method != 1 or declared != second_size or not 0 < declared <= limit or packed_size != len(part) - 13:
        raise ValueError('Standard compression size mismatch')
    reader = _BitReader(part[13:])
    result = bytearray()
    remaining = 0
    next_check = 0
    blocks = 0
    while len(result) < declared:
        if len(result) >= next_check:
            check()
            next_check = len(result) + 4096
        if remaining == 0:
            blocks += 1
            if blocks > 4096:
                raise ValueError('Excessive block count')
            remaining = reader.take(16)
            if remaining == 0:
                raise ValueError('Zero symbol count')
            tree = _length_codebook(reader, 19, 5, True)
            literals = _literal_codebook(reader, tree)
            offsets = _length_codebook(reader, 15, 4)
        remaining -= 1
        value = _decode_value(reader, literals)
        if value < 256:
            result.append(value)
            continue
        count = value - 253
        if not 3 <= count <= 256 or len(result) + count > declared:
            raise ValueError('Invalid run')
        kind = _decode_value(reader, offsets)
        position = 0 if not kind else (1 << (kind - 1)) + reader.take(kind - 1)
        distance = position + 1
        if distance > len(result):
            raise ValueError('Invalid reference')
        if count <= distance:
            start = len(result) - distance
            result.extend(result[start:start + count])
        else:
            repeat = result[-distance:]
            result.extend((repeat * ((count + distance - 1) // distance))[:count])
    return bytes(result)


class FirmwareImageScanner:
    """Walk validated volumes without executing firmware or writing any files."""
    brand: str
    categories: tuple[str, ...]
    read_standard = False
    compact_previews = False
    animate_gifs = False
    # Only verified freeform artwork slots may use more than 2 MiB per EFI
    # section. The cumulative budget for standard compression stays at 16 MiB.
    large_bitmap_slots: frozenset[bytes] = frozenset()

    def __init__(self, cancelled, progress, *, max_stream=MAX_STREAM, max_expanded=MAX_EXPANDED):
        self.max_stream = max_stream
        self.max_expanded = max_expanded
        self.standard_bytes = 0
        self.cancelled = cancelled
        self.progress = progress
        self.images = []
        self.warnings = set()
        self.reader = ImageReader(self.check, self.warnings, compact=self.compact_previews,
                                  animate_gifs=self.animate_gifs)
        self.volumes = 0
        self.expanded = 0
        self.streams = 0

    def check(self):
        if self.cancelled():
            raise ScanCancelled('Scan cancelled.')

    def regions(self, kind, slot, base, body, sections):
        """Yield (start, end, hint) for image-bearing resources of this brand."""
        raise NotImplementedError

    def classify(self, picture, hint):
        raise NotImplementedError

    def identify(self, data):
        raise NotImplementedError

    def _next_stream(self):
        self.streams += 1
        if self.streams > 256:
            raise ScanError('Too many compressed sections in the backup.')

    def _standard(self, part, owner=None):
        self._next_stream()
        large_bitmap = owner is not None and owner[0] == 2 and owner[1] in self.large_bitmap_slots
        section_limit = (16 if large_bitmap else 2) * _MIB
        budget = min(section_limit, self.max_stream, self.max_expanded - self.expanded,
                     16 * _MIB - self.standard_bytes)
        size = int.from_bytes(part[:4], 'little')
        if not 0 < size <= budget:
            self.warnings.add('Skipped an EFI section outside the decompression limits.')
            return None
        self.standard_bytes += size
        self.expanded += size
        if size > 2 * _MIB:
            self.progress('Reading large compressed artwork…')
        try:
            return _read_standard_section(part, budget, self.check)
        except ScanCancelled:
            raise
        except ValueError:
            self.warnings.add('Skipped a damaged EFI compressed section.')
            return None

    def unpack(self, header, part):
        if len(part) < 20 or part[:16] != _LZMA:
            return None
        offset = int.from_bytes(part[16:18], 'little') - header
        if not 20 <= offset <= len(part) - 13:
            self.warnings.add('Incomplete compressed volume.')
            return None
        return self._unpack_lzma(part[offset:])

    def _unpack_lzma(self, payload, *, image_only=False):
        """Share cancellation and byte/stream limits across containers and individual pictures."""
        # LZMA-alone uses all ones for an unknown output length. Such a stream
        # must reach its own end marker, still within BOTH output budgets.
        declared = int.from_bytes(payload[5:13], 'little')
        expected = None if declared == 0xffffffffffffffff else declared
        limit = min(self.max_stream, self.max_expanded - self.expanded)
        if image_only:
            limit = min(limit, MAX_IMAGE_BYTES)
        if limit <= 0 or (expected is not None and not 0 < expected <= limit):
            self.warnings.add('Skipped a volume outside the decompression limits.')
            return None
        if expected is not None:
            limit = expected
        self._next_stream()
        if not image_only:
            self.progress('Reading compressed firmware…')
        output = bytearray()
        try:
            decoder = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=96 * _MIB)
            chunk = payload
            while not decoder.eof:
                self.check()
                decoded = decoder.decompress(chunk, max_length=min(_MIB, limit + 1 - len(output)))
                if len(output) + len(decoded) > limit:
                    self.expanded += len(decoded)
                    self.warnings.add('Skipped a volume outside the decompression limits.')
                    return None
                output.extend(decoded)
                self.expanded += len(decoded)
                if decoder.needs_input:
                    break
                chunk = b''
            if (decoder.eof and output and (expected is None or len(output) == expected)
                    and not (image_only and decoder.unused_data)):
                return output
        except lzma.LZMAError:
            pass
        self.warnings.add('A compressed section could not be read. Results may be partial.')
        return None

    def _extra_volume(self, data, start, depth):
        """Return True only for a validated, brand-specific image volume."""
        return False

    def _find_images(self, data, locations):
        return self.reader.read(data)

    def _record_image(self, picture, hint, compression, *, logo_brand=''):
        category, title, evidence = self.classify(picture, hint)
        self.images.append(Logo(**vars(picture), category=category, title=title,
                                evidence=evidence, compression=compression, logo_brand=logo_brand))

    def visit(self, data, depth=0, compression='Uncompressed', owner=None):
        locations = []
        seen_files = set()
        streams = []

        def process_sections(kind, slot, base, body):
            sections = _sections(body) if kind != 1 else []
            locations.extend(self.regions(kind, slot, base, body, sections))
            for tag, _, header, part in sections:
                if tag == _GUIDED and part[:16] == _LZMA:
                    codec = 'LZMA'
                elif tag == _COMPRESSED and self.read_standard and len(part) >= 5 and part[4] == 1:
                    codec = 'EFI'
                else:
                    continue
                if depth >= 3:
                    self.warnings.add('Nested compression limit reached. Results are partial.')
                    continue
                if len(streams) >= 256:
                    raise ScanError('Too many compressed sections in the backup.')
                streams.append((codec, header, part, (kind, slot)))

        # An expanded stream may contain a section sequence, a nested volume,
        # or plain graphics. Only the scanner for the active brand assigns uses.
        if owner is not None:
            process_sections(*owner, 0, memoryview(data))
        for number, hit in enumerate(re.finditer(b'_FVH', data)):
            self.check()
            if number >= 512 or self.volumes >= 128:
                raise ScanError('Too many firmware volumes in the backup.')
            start = hit.start() - 40
            volume = _volume(data, start)
            if not volume:
                if self._extra_volume(data, start, depth):
                    self.volumes += 1
                continue
            self.volumes += 1
            for kind, slot, base, body in _files(data, volume):
                self.check()
                if base not in seen_files:
                    seen_files.add(base)
                    process_sections(kind, slot, base, body)
        if not depth and not self.volumes:
            raise ScanError(f'No supported firmware volume found. Check that the {self.brand} backup is complete.')
        if not depth or len(data) >= _MIB:
            self.progress('Finding images and icon sizes…')

        # The narrowest validated container wins when a volume is nested.
        # ImageReader caches pixels by digest but yields every physical copy.
        discovered = sorted(self._find_images(data, locations), key=lambda item: item[0])
        locations.sort(key=lambda region: region[0])
        pending = {start for start, _, role in locations if role[0] == 'Boot logo'}
        active = []
        index = 0
        for start, end, picture in discovered:
            self.check()
            active = [entry for entry in active if entry[1] > start]
            while index < len(locations) and locations[index][0] <= start:
                if locations[index][1] > start:
                    active.append(locations[index])
                index += 1
            matches = (entry for entry in active if end <= entry[1])
            region = min(matches, key=lambda entry: entry[1] - entry[0], default=None)
            hint = None
            if region is not None:
                pending.discard(region[0])
                hint = region[2]
            self._record_image(picture, hint, compression)
        if pending:
            self.warnings.add('Skipped an unreadable or unsupported logo image.')
        for codec, header, part, container in streams:
            if self.reader.full:
                break
            self.check()
            inner = self.unpack(header, part) if codec == 'LZMA' else self._standard(part, container)
            if inner is not None:
                self.visit(inner, depth + 1, codec, container)
                del inner

    def _input_error(self):
        article = 'an' if self.brand in ('HP', 'ASUS', 'Acer') else 'a'
        return ScanError(f'Choose {article} {self.brand} BIOS backup up to 128 MiB.')

    def scan(self, data: bytes) -> ScanResult:
        """Scan only a frozen backup, never the live PC or a filename hint."""
        if not isinstance(data, bytes) or not 64 <= len(data) <= MAX_INPUT:
            raise self._input_error()
        self.check()
        self.progress(f'Checking {self.brand} identity…')
        model = self.identify(data)
        self.check()
        self.progress('Checking firmware image resources…')
        self.visit(data)
        self.check()
        self.images.sort(key=lambda image: self.categories.index(image.category))
        return ScanResult(model, len(data), tuple(self.images), self.volumes, tuple(sorted(self.warnings)),
                          hashlib.sha256(data).hexdigest())

    def scan_file(self, path) -> ScanResult:
        """Read a single regular file and reject a backup changed during the read."""
        path = Path(path)
        self.check()
        if not path.is_file():
            raise ScanError(f'Choose a local {self.brand} BIOS backup file.')
        self.progress('Reading BIOS backup…')
        with path.open('rb') as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or not 64 <= before.st_size <= MAX_INPUT:
                raise self._input_error()
            data = stream.read(before.st_size + 1)
            after = os.fstat(stream.fileno())
        if (len(data) != before.st_size or before.st_mtime_ns != after.st_mtime_ns
                or after.st_size != before.st_size):
            raise ScanError('Backup changed while reading. Please scan it again.')
        return self.scan(data)


class GenericArtworkScanner(FirmwareImageScanner):
    """Brand-neutral gallery; an image match alone does not identify its use."""
    brand = 'Generic'
    categories = ('Boot logo', 'Unknown')

    def identify(self, data):
        return 'Unidentified manufacturer'

    def regions(self, kind, slot, base, body, sections):
        if kind == 2 and any(tag == 0x15 and len(part) <= 128 and
                             bytes(part).decode('utf-16-le', errors='replace').strip('\0 ').lower()
                             in ('logo', 'boot logo', 'custom logo', 'bootlogo') for tag, _, _, part in sections):
            for tag, offset, _, part in sections:
                if tag == 0x19:
                    yield base + offset, base + offset + len(part), ('Boot logo', 'Boot logo', 'Firmware label')

    def classify(self, picture, hint):
        return hint or ('Unknown', 'Image', 'Use not identified')


def _art_slots(data):
    """Only an entire plain, data-only FV. No SPI/capsule slicing or loose-byte matches."""
    error = 'Cannot save this layout. Only standalone uncompressed BMP artwork volumes are supported.'
    volume = _volume(data, 0)
    if (not volume or data[40:44] != b'_FVH' or volume[1] != len(data)
            or data[:16] != bytes(16) or data[52:54] != bytes(2)):
        raise ValueError(error)
    pos, end, erased = volume
    slots = {}
    for kind, slot, base, body in _files(data, volume):
        if kind != 2 or base != pos + 24 or data[pos+19] != 0:
            raise ValueError(error)
        sections = _sections(body)
        if not sections:
            raise ValueError(error)
        for tag, offset, _, part in sections:
            if tag == 0x15 and 2 <= len(part) <= 256 and len(part) % 2 == 0:
                continue
            if (tag != 0x19 or len(part) < 54 or part[:2] != b'BM'
                    or int.from_bytes(part[2:6], 'little') != len(part)
                    or struct.unpack_from('<II', part, 10) != (54, 40)):
                raise ValueError(error)
            w, h, planes, bits, codec = struct.unpack_from('<iiHHI', part, 18)
            stride = (w * 3 + 3) & ~3
            if (planes != 1 or bits != 24 or codec or not 0 < w <= 4096 or not 0 < abs(h) <= 4096
                    or w * abs(h) > 4 * _MIB or 54 + stride * abs(h) != len(part)):
                raise ValueError(error)
            digest = hashlib.sha256(part).hexdigest()
            slots.setdefault(digest, []).append((base + offset, w, h, stride))
        pos = (base + len(body) + 7) & ~7
    if not slots or pos > end or data.count(bytes([erased]), pos) != end - pos:
        raise ValueError(error)
    return slots


def prepare_artwork_copy(data, result, edits):
    """Validate all edits and build the exact output before requesting a destination."""
    if not edits or hashlib.sha256(data).hexdigest() != result.source_digest:
        raise ValueError('No edits, or the source has changed. Scan the file again.')
    for row in edits:
        image = result.images[row]
        if image.compression != 'Uncompressed':
            raise ValueError(f'Image {row + 1} is stored with {image.compression} compression. '
                             'It can be exported as a picture, but not saved back into firmware.')
        if image.format != 'BMP' or image.bits != 24:
            raise ValueError(f'Image {row + 1} is not a 24-bit BMP in the source firmware. '
                             'The firmware writer does not support this image format.')
    slots = _art_slots(data)
    out = bytearray(data)
    for row, replacement in edits.items():
        original = result.images[row]
        matches = slots.get(original.sha256, ())
        if original.compression != 'Uncompressed' or len(matches) != 1:
            raise ValueError('The edited image is compressed or has no unique writable artwork slot.')
        offset, w, h, stride = matches[0]
        if (w, abs(h)) != (replacement.width, replacement.height):
            raise ValueError('Artwork dimensions have changed.')
        bgr = replacement.as_image().convert('RGB').tobytes('raw', 'BGR')
        for y in range(abs(h)):
            start = offset + 54 + (y if h < 0 else abs(h) - 1 - y) * stride
            out[start:start+w*3] = bgr[y*w*3:(y+1)*w*3]
    if out == data:
        raise ValueError('The edited pixels are identical to the original.')
    _art_slots(out)
    return out


def write_new_artwork_copy(out, path):
    """Write only to a new destination, never overwrite an existing backup."""
    destination = Path(path)
    with destination.open('xb') as stream:
        try:
            if stream.write(out) != len(out):
                raise OSError('Incomplete write')
            stream.flush()
            os.fsync(stream.fileno())
        except OSError:
            stream.close()
            destination.unlink(missing_ok=True)
            raise


def save_artwork_copy(data, result, edits, path):
    write_new_artwork_copy(prepare_artwork_copy(data, result, edits), path)
