"""Bounded image discovery and non-destructive editing for the firmware galleries.

This module only decodes pictures and exports standalone image files. It has no
firmware writer, and never opens the original backup for writing.
"""
from dataclasses import dataclass, field, replace
import hashlib
import io
from pathlib import Path
import re
import struct
import zlib

from PIL import Image, ImageOps


_MIB = 1024 * 1024
MAX_IMAGE_BYTES = 16 * _MIB
_MAX_PIXELS = 4 * _MIB
_PNG = b'\x89PNG\r\n\x1a\n'
_IMAGE_HEADERS = re.compile(
    rb'BM....\x00\x00\x00\x00....[\x0c\x28\x34\x38\x40\x6c\x7c]\x00\x00\x00'
    rb'|\x89PNG\r\n\x1a\n|\xff\xd8\xff[\xc0-\xfe]|GIF8[79]a|RIFF....WEBP'
    rb'|\x28\0\0\0..\0\0..\0\0\x01\0\x20\0\0\0\0\0', re.DOTALL
)
_ICON_HEADER = re.compile(rb'\0\0\x01\0[\x01-\x40]\0')
_JPEG_END = re.compile(rb'\xff[\x01-\xcf\xd9-\xfe]')
_READ_ERRORS = (OSError, ValueError, SyntaxError, OverflowError, EOFError, IndexError,
                KeyError, TypeError, struct.error, Image.DecompressionBombError)


@dataclass(frozen=True)
class GifProfile:
    version: str
    colors: int
    transparent: bool
    animated: bool
    background: tuple[int, int, int]
    encoded: bytes = field(repr=False)
    frames: tuple[tuple['Picture', int], ...] = field(default=(), repr=False, compare=False)

    @property
    def frame_bytes(self):
        return sum(frame.memory for frame, _ in self.frames)


@dataclass(frozen=True)
class PcxProfile:
    # Only a complete, validated PCX image, not its LZMA wrapper or neighbours.
    colors: int
    encoded: bytes = field(repr=False)


@dataclass(frozen=True)
class Picture:
    width: int
    height: int
    format: str
    bits: int | None
    size: int
    sha256: str
    _rgb: bytes = field(repr=False)
    _alpha: bytes | None = field(default=None, repr=False)
    palette_entries: int = 0
    gif: GifProfile | None = field(default=None, repr=False)
    pcx: PcxProfile | None = field(default=None, kw_only=True, repr=False)
    _packed: bool = field(default=False, kw_only=True, repr=False)
    thumbnail: 'Picture | None' = field(default=None, kw_only=True, repr=False, compare=False)

    @property
    def rgb(self):
        return zlib.decompress(self._rgb) if self._packed else self._rgb

    @property
    def alpha(self):
        return zlib.decompress(self._alpha) if self._packed and self.has_alpha else self._alpha

    @property
    def has_alpha(self):
        return self._alpha is not None

    @property
    def memory(self):
        return (len(self._rgb) + (len(self._alpha) if self.has_alpha else 0)
                + (len(self.gif.encoded) + self.gif.frame_bytes if self.gif else 0)
                + (len(self.pcx.encoded) if self.pcx else 0)
                + (self.thumbnail.memory if self.thumbnail else 0))

    def compact(self):
        """Pack only validated pixel planes, never a firmware slice or a file reference."""
        if self._packed or len(self._rgb) < 32 * 1024:
            return self
        rgb = zlib.compress(self._rgb, 1)
        alpha = zlib.compress(self._alpha, 1) if self.has_alpha else None
        if len(rgb) + len(alpha or b'') + 66 * 50 * 4 >= len(self._rgb) + len(self._alpha or b''):
            return self
        frame = self.as_image()
        frame.thumbnail((66, 50), Image.Resampling.LANCZOS)
        thumb = _picture(frame, self.format, None, 0, self.sha256)
        return replace(self, _rgb=rgb, _alpha=alpha, _packed=True, thumbnail=thumb)

    def as_image(self):
        result = Image.frombytes('RGB', (self.width, self.height), self.rgb)
        if self.has_alpha:
            result.putalpha(Image.frombytes('L', result.size, self.alpha))
        return result


@dataclass(frozen=True, kw_only=True)
class Replacement(Picture):
    """Preview pixels decoded from the exact image offered by the default save action."""
    encoded: bytes = field(repr=False)
    source_format: str
    source_size: tuple[int, int]
    auto_contrast: bool = False

    @property
    def memory(self):
        return super().memory + (0 if self.gif or self.pcx else len(self.encoded))


def _picture(frame, fmt, bits, size, digest, palette_entries=0, gif=None, *, pcx=None):
    if 'A' in frame.getbands() or 'transparency' in frame.info:
        frame = frame.convert('RGBA')
        channel = frame.getchannel('A')
        alpha = channel.tobytes() if channel.getextrema()[0] < 255 else None
    else:
        alpha = None
    return Picture(frame.width, frame.height, fmt, bits, size, digest,
                   frame.convert('RGB').tobytes(), alpha, palette_entries, gif, pcx=pcx)


def _valid_size(w, h):
    return 1 <= w <= 4096 and 1 <= h <= 4096 and w * h <= _MAX_PIXELS


def _png_end(data, start, limit):
    pos = start + 8
    for _ in range(4096):
        if pos + 12 > limit:
            break
        length, kind = struct.unpack_from('>I4s', data, pos)
        if pos == start + 8:
            if kind != b'IHDR' or length != 13 or pos + 25 > limit:
                break
            if not _valid_size(*struct.unpack_from('>II', data, pos + 8)):
                break
        pos += length + 12
        if pos > limit:
            break
        if kind == b'IEND':
            return pos if length == 0 and data[pos-4:pos] == b'\xaeB`\x82' else None
    return None


def _jpeg_end(data, start, limit):
    # Skip sized metadata segments, including any EXIF thumbnail. A blind
    # search for the first EOI cuts off the outer picture on some JPEGs.
    pos = start + 2
    in_scan = False
    dimensions = False
    for _ in range(2048):
        if in_scan:
            marker = _JPEG_END.search(data, pos, limit)
            if marker is None:
                break
            pos = marker.end() - 2
        if pos + 2 > limit or data[pos] != 0xff:
            break
        kind = data[pos+1]
        if kind == 0xff:
            pos += 1
            continue
        if kind == 0xd9:
            return pos + 2 if in_scan and dimensions else None
        if kind in (0, 0xd8) or pos + 4 > limit:
            break
        length = int.from_bytes(data[pos+2:pos+4], 'big')
        if length < 2 or pos + 2 + length > limit:
            break
        if kind in (0xc0, 0xc1, 0xc2):
            if length < 8:
                break
            height, width = struct.unpack_from('>HH', data, pos + 5)
            if not _valid_size(width, height):
                break
            dimensions = True
        in_scan = kind == 0xda
        pos += length + 2
    return None


def _gif_end(data, start, limit):
    if start + 13 > limit or not _valid_size(*struct.unpack_from('<HH', data, start + 6)):
        return None
    flags = data[start+10]
    pos = start + 13 + ((6 << (flags & 7)) if flags & 128 else 0)
    for _ in range(65536):
        if pos >= limit:
            return None
        tag = data[pos]
        if tag == 0x3b:
            return pos + 1
        if tag == 0x21:
            pos += 2
        elif tag == 0x2c and pos + 10 <= limit:
            flags = data[pos+9]
            pos += 11 + ((6 << (flags & 7)) if flags & 128 else 0)
        else:
            return None
        while pos < limit and data[pos]:
            pos += 1 + data[pos]
        pos += 1
    return None


def _icon_frames(data, check):
    """Index individual sizes in ICO directories, including indexed-colour DIBs."""
    frames = {}
    for n, match in enumerate(_ICON_HEADER.finditer(data)):
        if n % 256 == 0:
            check()
        if n >= 32768 or len(frames) >= 2048:
            break
        offset = match.start()
        count = data[offset + 4]
        if offset + 6 + 16 * count > len(data):
            continue
        group = {}
        for index in range(count):
            w, h, colours, zero, planes, bits, size, relative = struct.unpack_from(
                '<BBBBHHII', data, offset + 6 + 16 * index)
            start = offset + relative
            if (zero or planes not in (0, 1) or bits not in (0, 1, 4, 8, 16, 24, 32)
                    or relative < 6 + 16 * count or not 24 <= size <= MAX_IMAGE_BYTES
                    or start + size > len(data)):
                break
            if data[start:start+8] == _PNG:
                continue  # The main pass reads each PNG once, even inside an ICO.
            if size < 40 or data[start:start+4] != b'(\0\0\0':
                break
            width, height, planes, depth = struct.unpack_from('<iiHH', data, start + 4)
            if (width, height, planes) != (w or 256, 2 * (h or 256), 1) or depth not in (1, 4, 8, 16, 24, 32):
                break
            group[start] = (size, width, height // 2, depth, colours)
        else:
            frames.update(group)
    return frames


def _loose_icon(data, start):
    # Some HP UI bundles store a square 32-bit icon with a double-height
    # DIB + AND mask, without an ICO directory. Do not count a BMP twice.
    if start + 40 > len(data) or (start >= 14 and data[start-14:start-12] == b'BM'):
        return None
    width, height, _, _, _, length = struct.unpack_from('<iiHHII', data, start + 4)
    if not 8 <= width <= 256 or height != 2 * width:
        return None
    pixels = 4 * width * width
    bitmap = pixels + ((width + 31) // 32) * 4 * width
    if length not in (0, pixels, bitmap) or start + 40 + bitmap > len(data):
        return None
    return 40 + bitmap, width, width, 32, 0


def _candidates(data, check):
    frames = _icon_frames(data, check)
    # Indexed icons are not represented by the generic 32-bit DIB signature.
    for pos, icon in frames.items():
        yield pos, pos + icon[0], 'ICO', icon
    covered = 0
    for n, hit in enumerate(_IMAGE_HEADERS.finditer(data)):
        if n % 64 == 0:
            check()
        start = hit.start()
        if start < covered or start in frames:
            continue
        limit = min(len(data), start + MAX_IMAGE_BYTES)
        prefix = data[start:start+4]
        icon = None
        if prefix[:2] == b'BM':
            fmt = 'BMP'
            end = start + int.from_bytes(data[start+2:start+6], 'little')
            if not start + 26 <= end <= limit:
                continue
            header = data[start+14]
            width, height = struct.unpack_from('<HH' if header == 12 else '<ii', data, start + 18)
            if not _valid_size(width, abs(height)):
                continue
        elif prefix == b'\x89PNG':
            fmt = 'PNG'
            end = _png_end(data, start, limit)
        elif prefix[:3] == b'\xff\xd8\xff':
            fmt = 'JPEG'
            end = _jpeg_end(data, start, limit)
        elif prefix == b'GIF8':
            fmt = 'GIF'
            end = _gif_end(data, start, limit)
        elif prefix == b'RIFF':
            fmt = 'WEBP'
            end = start + 8 + int.from_bytes(data[start+4:start+8], 'little')
        else:
            icon = _loose_icon(data, start)
            if not icon:
                continue
            fmt = 'ICO'
            end = start + icon[0]
        if end and start + 24 <= end <= limit:
            valid = yield start, end, fmt, icon
            if valid:
                covered = end


def _gif_profile(frame, part):
    # Prefer the palette actually used by the first image (may be local).
    # Declaring a transparent index is different from using it in any pixel.
    raw = bytes(part)
    palette = frame.getpalette()
    entries = len(palette) // 3 if palette else (2 << (raw[10] & 7))
    distribution = frame.convert('RGB').getcolors(256)
    background = max(distribution)[1] if distribution else (0, 0, 0)
    colors = len(frame.getcolors(256) or [])
    profile = GifProfile(raw[:6].decode('ascii'), colors, 'transparency' in frame.info,
                         bool(frame.is_animated), background, raw)
    return profile, max(2, min(256, entries))


def _gif_frames(picture, check, budget):
    """Decode small animations on the scanner thread. Never play a truncated loop."""
    size = (picture.width, picture.height)
    frame_bytes = picture.width * picture.height * 4
    limit = min(128, budget // frame_bytes)
    if limit < 2 or len(picture.gif.encoded) > 2 * _MIB:
        return ()
    frames = []
    try:
        with Image.open(io.BytesIO(picture.gif.encoded), formats=['GIF']) as animation:
            for index in range(limit + 1):
                check()
                try:
                    animation.seek(index)
                except EOFError:
                    return tuple(frames) if len(frames) >= 2 else ()
                if index == limit or animation.size != size:
                    return ()
                # Pillow composites partial frames and applies the disposal mode.
                animation.load()
                delay = max(30, min(60000, int(animation.info.get('duration') or 100)))
                pixels = _picture(animation, 'GIF', None, 0, '')
                frames.append((pixels, delay))
    except _READ_ERRORS:
        return ()
    return ()


def _decode_pcx(part, digest, check):
    """Accept a single 8-bit indexed PCX v5 with an exact, bounded RLE extent."""
    if (not 128 + 1 + 769 <= len(part) <= MAX_IMAGE_BYTES or part[:4] != b'\x0a\x05\x01\x08'
            or part[65] != 1 or part[-769] != 12):
        return None
    x, y, right, bottom = struct.unpack_from('<4H', part, 4)
    width, height = right + 1 - x, bottom + 1 - y
    stride = struct.unpack_from('<H', part, 66)[0]
    # Both packed and word-aligned rows occur (e.g. 409 versus 410 bytes).
    if not _valid_size(width, height) or stride not in (width, (width + 1) & ~1):
        return None
    end = len(part) - 769
    pos = 128
    for row in range(height):
        if row % 32 == 0:
            check()
        remaining = stride
        while remaining:
            if pos >= end:
                return None
            value = part[pos]
            pos += 1
            if value < 192:
                remaining -= 1
                continue
            run = value & 63
            if not 1 <= run <= remaining or pos >= end:
                return None
            remaining -= run
            pos += 1
    if pos != end:
        return None
    encoded = part if isinstance(part, bytes) else bytes(part)
    try:
        with Image.open(io.BytesIO(encoded), formats=['PCX']) as frame:
            if frame.size != (width, height):
                return None
            frame.load()
            colors = len(frame.convert('RGB').getcolors(256) or ())
            if not colors:
                return None
            return _picture(frame, 'PCX', 8, len(encoded), digest, 256,
                            pcx=PcxProfile(colors, encoded))
    except _READ_ERRORS:
        return None


def _decode(part, fmt, icon, digest):
    if fmt == 'PCX':
        return _decode_pcx(part, digest, lambda: None)
    palette_entries = 0
    if icon:
        size, width, height, bits, colours = icon
        header = struct.pack('<HHHBBBBHHII', 0, 1, 1, width % 256, height % 256,
                             colours, 0, 1, bits, size, 22)
        stream = io.BytesIO(header + bytes(part))
    else:
        bits = None
        if fmt == 'BMP':
            pos = 24 if part[14] == 12 else 28
            bits = int.from_bytes(part[pos:pos+2], 'little')
            if bits in (1, 4, 8) and part[14] >= 40 and len(part) >= 54:
                used = int.from_bytes(part[46:50], 'little')
                palette_entries = used if 0 < used <= 1 << bits else 1 << bits
        stream = io.BytesIO(part)
    with stream:
        with Image.open(stream, formats=[fmt]) as frame:
            if not _valid_size(*frame.size):
                return None
            if fmt == 'PNG':
                frame.verify()
        stream.seek(0)
        with Image.open(stream, formats=[fmt]) as frame:
            frame.load()
            gif = None
            if fmt == 'GIF':
                gif, palette_entries = _gif_profile(frame, part)
            return _picture(frame, fmt, bits, len(part), digest, palette_entries, gif)


class ImageReader:
    """Decode a resource once, but expose every occurrence in the gallery."""
    def __init__(self, check, warnings, *, compact=False, animate_gifs=False):
        self.check = check
        self.warnings = warnings
        self.compact = compact
        self.decoded = 0
        self.animation_budget = 8 * _MIB if animate_gifs else 0
        self.cache = {}
        self.memory = 0
        self.attempts = 0
        self.examined = 0
        self.count = 0
        self.full = False

    def read(self, data):
        if self.full:
            return
        candidates = _candidates(data, self.check)
        accepted = None
        while True:
            try:
                start, end, fmt, icon = candidates.send(accepted)
            except StopIteration:
                return
            picture = self.read_part(memoryview(data)[start:end], fmt, icon)
            if self.full:
                return
            accepted = picture is not None
            if accepted:
                yield start, end, picture

    def read_part(self, part, fmt, icon=None):
        """Charge bounded resource images and signature hits to the same budgets."""
        self.check()
        if self.full or not 0 < len(part) <= MAX_IMAGE_BYTES:
            return None
        self.attempts += 1
        self.examined += len(part)
        if self.attempts > 4096 or self.count >= 1024 or self.examined > 256 * _MIB:
            self.warnings.add('Image scan limit reached. Results are partial.')
            self.full = True
            return None
        digest = hashlib.sha256(part).hexdigest()
        picture = self.cache.get(digest)
        if picture is None:
            if fmt == 'PCX':
                # Keep cancellation outside the image library error handler.
                picture = _decode_pcx(part, digest, self.check)
            else:
                try:
                    picture = _decode(part, fmt, icon, digest)
                except _READ_ERRORS:
                    return None
            if picture is None:
                return None
            if self.animation_budget and picture.gif and picture.gif.animated:
                budget = min(self.animation_budget, 64 * _MIB - self.memory - picture.memory)
                frames = _gif_frames(picture, self.check, budget)
                if frames:
                    picture = replace(picture, gif=replace(picture.gif, frames=frames))
                    self.animation_budget -= picture.gif.frame_bytes
            if self.compact:
                # Packed UI artwork still counts against an independent
                # decoded-work budget. Keep the existing resident cap as well.
                self.decoded += picture.memory
                if self.decoded > 256 * _MIB:
                    self.warnings.add('Image decoding limit reached. Results are partial.')
                    self.full = True
                    return None
                self.check()
                picture = picture.compact()
            if self.memory + picture.memory > 64 * _MIB:
                self.warnings.add('Preview memory limit reached. Results are partial.')
                self.full = True
                return None
            self.memory += picture.memory
            self.cache[digest] = picture
        self.count += 1
        return picture


def _limited_ink(fitted, size, position, colors):
    """Separate light details from the black matte before 2/3-colour quantization."""
    tone = Image.new('L', size, 0)
    mask = fitted.getchannel('A')
    tone.paste(fitted.convert('L'), position, mask)
    if tone.getextrema() == (0, 0) and mask.getextrema()[0] == 0:
        # Pure black artwork on transparency would otherwise disappear entirely.
        tone.paste(mask, position)
    # Lift shadows before rounding to the *actual* number of palette entries.
    # A 4-bit Dell bitmap can expose only 3 usable entries, not necessarily 16.
    levels = colors - 1
    ramp = [round(255 * round((v / 255) ** 0.65 * levels) / levels) for v in range(256)]
    return ImageOps.autocontrast(tone).point(ramp).convert('RGB')


def fit_replacement(path, original, *, auto_contrast=False):
    """Fit without cropping, encode in the target format, then preview the encoded pixels."""
    if original.gif and original.gif.animated:
        raise ValueError('Animated GIF: preview or export the original; editing requires a still image.')
    with Path(path).open('rb') as source:
        raw = source.read(MAX_IMAGE_BYTES + 1)
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise ValueError('Select a non-empty picture up to 16 MiB.')
    try:
        with Image.open(io.BytesIO(raw), formats=['PNG', 'BMP', 'JPEG', 'GIF', 'ICO', 'WEBP', 'PCX']) as frame:
            if not _valid_size(*frame.size) or getattr(frame, 'is_animated', False):
                raise ValueError('Choose a still image up to 4 megapixels.')
            source_format = frame.format
            rgba = ImageOps.exif_transpose(frame).convert('RGBA')
    except _READ_ERRORS as exc:
        raise ValueError('Choose a valid still PNG, JPEG, BMP, GIF, ICO, PCX or WebP image up to 4 megapixels.') from exc
    size = (original.width, original.height)
    # Preserve even a one-pixel row/column on tiny firmware indicators.
    ratio = min(size[0] / rgba.width, size[1] / rgba.height)
    fitted_size = (max(1, round(rgba.width * ratio)), max(1, round(rgba.height * ratio)))
    fitted = rgba.resize(fitted_size, Image.Resampling.LANCZOS)
    transparent = original.format in ('ICO', 'PNG', 'WEBP', 'GIF') or (
        original.format == 'BMP' and original.bits == 32 and original.has_alpha
    )
    background = (0, 0, 0)
    if original.gif:
        transparent = original.gif.transparent
        if not transparent:
            background = original.gif.background
    position = ((size[0] - fitted.width) // 2, (size[1] - fitted.height) // 2)
    contrast = (auto_contrast and original.format == 'BMP' and original.bits in (1, 4, 8)
                and original.palette_entries in (2, 3))
    if contrast:
        canvas = _limited_ink(fitted, size, position, original.palette_entries)
    else:
        canvas = Image.new('RGBA', size, (*background, 0 if transparent else 255))
        canvas.alpha_composite(fitted, position)
    try:
        encoded = _encode_target(canvas, original)
        digest = hashlib.sha256(encoded).hexdigest()
        decoded = _decode(encoded, original.format, None, digest)
    except _READ_ERRORS as exc:
        raise ValueError(f'Could not convert the picture to {original.format} at the target size.') from exc
    if decoded is None or (decoded.width, decoded.height) != size:
        raise ValueError('Converted image dimensions do not match the original.')
    if original.format == 'BMP' and original.bits and decoded.bits != original.bits:
        raise ValueError('Converted BMP bit depth does not match the original.')
    if original.format == 'BMP' and original.palette_entries and decoded.palette_entries != original.palette_entries:
        raise ValueError('Converted BMP palette size does not match the original.')
    if original.pcx and (not decoded.pcx or decoded.bits != 8
                         or decoded.pcx.colors > max(2, original.pcx.colors)):
        raise ValueError('Could not match the PCX colour limit.')
    if original.gif:
        converted = decoded.gif
        if (not converted or converted.animated or converted.version != original.gif.version
                or converted.transparent != original.gif.transparent
                or decoded.palette_entries != original.palette_entries
                or converted.colors > max(2, original.gif.colors)):
            raise ValueError('Could not match the original GIF palette or transparency.')
    return Replacement(**vars(decoded), encoded=encoded, source_format=source_format,
                       source_size=rgba.size, auto_contrast=contrast)


def _encode(frame, fmt, **options):
    out = io.BytesIO()
    frame.save(out, format=fmt, **options)
    return out.getvalue()


def _bitmap(frame, bits, palette_entries=0):
    """Encode a standalone BMP. Pillow normally promotes indexed images to 8-bit."""
    if bits == 24:
        return _encode(frame.convert('RGB'), 'BMP')
    width, height = frame.size
    stride = ((width * bits + 31) // 32) * 4
    palette = b''
    masks = b''
    if bits in (1, 4, 8):
        # Some setup graphics use fewer colours than the depth permits.
        count = palette_entries or (1 << bits)
        indexed = frame.convert('RGB').quantize(colors=count)
        palette = bytes(indexed.getpalette('BGRX'))[:count * 4].ljust(count * 4, b'\0')
        packing = 'P' if bits == 8 else f'P;{bits}'
        plane = indexed.tobytes('raw', packing, stride, -1)
    elif bits == 16:
        # Standard uncompressed RGB555 with bottom-up, DWORD-aligned rows.
        plane = bytearray(stride * height)
        rows = frame.convert('RGB').transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes()
        for index, (red, green, blue) in enumerate(struct.iter_unpack('BBB', rows)):
            y, x = divmod(index, width)
            pixel = ((red >> 3) << 10) | ((green >> 3) << 5) | (blue >> 3)
            struct.pack_into('<H', plane, y * stride + x * 2, pixel)
    elif bits == 32:
        plane = frame.tobytes('raw', 'BGRA', stride, -1)
        if frame.getchannel('A').getextrema()[0] < 255:
            # BITMAPV4HEADER, RGBA masks and sRGB colour space for transparent icons.
            masks = struct.pack('<5I48x', 0xff0000, 0xff00, 0xff, 0xff000000, 0x73524742)
    else:
        raise ValueError('Unsupported bitmap depth.')
    offset = 54 + len(masks) + len(palette)
    header = struct.pack('<2sI4xI', b'BM', offset + len(plane), offset)
    info = struct.pack('<IiiHHIIiiII', 40 + len(masks), width, height, 1, bits,
                       3 if masks else 0, len(plane), 0, 0, len(palette) // 4, 0)
    return header + info + masks + palette + plane


def _matched_gif(canvas, original):
    """Build a single-frame GIF with the original palette capacity and version.

    Keep an opaque splash opaque and fit it against its dominant background.
    For icons reserve a separate transparency index. No image is cropped to
    meet a byte count: the gallery reports a larger result before export.
    """
    profile = original.gif
    capacity = original.palette_entries
    if not 2 <= capacity <= 256 or capacity & (capacity - 1):
        raise ValueError('Invalid GIF table size.')
    color_limit = min(capacity, max(2, profile.colors))
    opaque_count = color_limit - int(profile.transparent)
    frame = canvas.convert('RGB').quantize(
        colors=opaque_count, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE,
    )
    palette = bytes(frame.getpalette() or ())[:opaque_count * 3]
    frame.putpalette(palette.ljust(capacity * 3, bytes(1)))
    settings = {'optimize': False, 'save_all': False}
    if profile.transparent:
        index = capacity - 1
        mask = canvas.getchannel('A').point([255] * 128 + [0] * 128)
        frame.paste(index, mask=mask)
        settings['transparency'] = index
    frame.info['version'] = profile.version[3:].encode('ascii')
    encoded = _encode(frame, 'GIF', **settings)
    # Pillow pads a two-entry global colour table to four. The LZW stream
    # still addresses only indices 0 and 1, so keep the actual table size.
    if capacity == 2 and encoded[10] & 128 and (encoded[10] & 7) == 1:
        encoded = encoded[:10] + bytes([encoded[10] & 0xf8]) + encoded[11:19] + encoded[25:]
    return encoded


def _encode_target(canvas, original):
    if original.pcx:
        # Match the number of displayed colours, not just the 256-entry table.
        # PCX uses variable-length runs, so equal dimensions need not mean equal bytes.
        indexed = canvas.convert('RGB').quantize(
            colors=max(2, original.pcx.colors), method=Image.Quantize.MEDIANCUT,
            dither=Image.Dither.NONE,
        )
        return _encode(indexed, 'PCX')
    if original.gif:
        return _matched_gif(canvas, original)
    if original.format == 'BMP':
        encoded = _bitmap(canvas, original.bits or 24, original.palette_entries)
        # Some HP bitmaps align the entire file, not just each row. Recreate
        # only the small alignment gap; never copy trailing firmware data.
        padding = (-len(encoded)) % 4
        if padding and len(encoded) + padding == original.size:
            encoded = encoded[:2] + struct.pack('<I', original.size) + encoded[6:] + bytes(padding)
        return encoded
    if original.format == 'JPEG':
        return _encode(canvas.convert('RGB'), 'JPEG', quality=95, optimize=True)
    if original.format == 'ICO':
        return _encode(canvas, 'ICO', sizes=[canvas.size])
    if original.format == 'WEBP':
        return _encode(canvas, 'WEBP', lossless=True)
    if original.format in ('PNG', 'GIF'):
        return _encode(canvas, original.format)
    raise ValueError('Unsupported target image format.')


def _encode_export(frame, fmt, hp_jpeg):
    if hp_jpeg:
        # HP CMSL Set-HPFirmwareBootLogo image limits. No commands are run here.
        frame.thumbnail((1024, 768), Image.Resampling.LANCZOS)
        for quality in range(95, 24, -5):
            encoded = _encode(frame, 'JPEG', quality=quality, optimize=True)
            if len(encoded) <= 32751:
                break
        else:
            raise ValueError('This image is too detailed for the HP JPEG limit. Use a simpler logo.')
    else:
        encoded = _encode(frame, fmt, **({'quality': 95} if fmt == 'JPEG' else {}))
    return encoded


def export_picture(picture, path, *, hp_jpeg=False, match_bitmap=False):
    """Export one new picture only. Never overwrite a backup, link, or other file."""
    destination = Path(path)
    types = {'.png': 'PNG', '.bmp': 'BMP', '.jpg': 'JPEG', '.jpeg': 'JPEG'}
    if (picture.gif or picture.pcx or picture.format == 'WEBP'
            or (isinstance(picture, Replacement) and picture.format == 'ICO')):
        types['.' + picture.format.lower()] = picture.format
    fmt = types.get(destination.suffix.lower())
    if ':' in destination.name or not fmt or (hp_jpeg and fmt != 'JPEG'):
        raise ValueError('Choose a filename matching the selected image format.')
    size = (picture.width, picture.height)
    if fmt == 'PCX' and picture.pcx:
        encoded = picture.pcx.encoded
    elif fmt == 'GIF' and picture.gif:
        encoded = picture.gif.encoded
    elif isinstance(picture, Replacement) and fmt == picture.format and not hp_jpeg:
        # Save exactly what was previewed, without a second JPEG encode or palette conversion.
        encoded = picture.encoded
    elif match_bitmap and fmt == picture.format == 'BMP':
        # Preserve the depth of an original bitmap without copying firmware bytes.
        encoded = _encode_target(picture.as_image().convert('RGBA'), picture)
    elif fmt == picture.format == 'WEBP':
        encoded = _encode(picture.as_image(), 'WEBP', lossless=True)
    else:
        frame = picture.as_image()
        if fmt != 'PNG' and frame.mode == 'RGBA':
            background = Image.new('RGB', frame.size, 'black')
            background.paste(frame, mask=frame.getchannel('A'))
            frame = background
        encoded = _encode_export(frame, fmt, hp_jpeg)
        size = frame.size
    with Image.open(io.BytesIO(encoded), formats=[fmt]) as test:
        test.load()
        if test.size != size:
            raise ValueError('Image export validation failed.')
    output = destination.open('xb')
    try:
        with output:
            output.write(encoded)
    except OSError:
        destination.unlink(missing_ok=True)
        raise
    return len(encoded)
