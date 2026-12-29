"""Read-only Intel SPI evidence for identification and two-chip order hints."""
from pathlib import Path
import struct


_SIGNATURE = b'\x5a\xa5\xf0\x0f'
_PAGE = 4096


def descriptor(header, total):
    """Check a descriptor at the start of a candidate, never a signature in code.

    Addresses in the returned half-open intervals are logical, not file offsets.
    No mapping is returned for truncated or overlapping regions.
    """
    if (len(header) < _PAGE or total < 2 * _PAGE or total % _PAGE
            or header[16:20] != _SIGNATURE):
        return None
    table = header[22] << 4
    if not 0x30 <= table <= _PAGE - 16:
        return None
    regions = {}
    for index, key in enumerate(('descriptor', 'bios', 'me', 'gbe')):
        word = struct.unpack_from('<I', header, table + 4 * index)[0]
        base = word & 0x7fff
        limit = (word >> 16) & 0x7fff
        if base == 0x7fff or limit < base or (index and word == 0):
            continue
        start, end = base * _PAGE, (limit + 1) * _PAGE
        if end > total or any(start < hi and lo < end for lo, hi in regions.values()):
            return None
        regions[key] = (start, end)
    if regions.get('descriptor') != (0, _PAGE) or 'bios' not in regions:
        return None
    return regions


def _first_chip(header, size, total):
    regions = descriptor(header, total)
    return bool(regions and regions['bios'] == (size, total)
                and 'me' in regions and regions['me'][1] <= size
                and ('gbe' not in regions or regions['gbe'][1] <= size))


def suggest_order(primary, secondary):
    """Read just the first page of each chip. An ambiguous pair gets no hint."""
    try:
        paths = (Path(primary), Path(secondary))
        sizes = [path.stat().st_size for path in paths]
        if any(size < _PAGE or size % _PAGE for size in sizes):
            return None
        headers = []
        for path in paths:
            with path.open('rb') as stream:
                headers.append(stream.read(_PAGE))
    except OSError:
        return None
    total = sum(sizes)
    possible = [descriptor(header, total) for header in headers]
    if sum(bool(regions) for regions in possible) != 1:
        return None
    index = 0 if possible[0] else 1
    if _first_chip(headers[index], sizes[index], total):
        return ('append', 'prepend')[index]
    return None


def misplaced_descriptor(data):
    """Find an unambiguous second chip with a map matching this full image."""
    total = len(data)
    if total % _PAGE or descriptor(data[:_PAGE], total):
        return None
    # Probe only possible power-of-two flash chip splits, not arbitrary byte sequences.
    matches = []
    offset = _PAGE
    while offset < total:
        tail = total - offset
        if (tail & (tail - 1)) == 0 and _first_chip(data[offset:offset + _PAGE], tail, total):
            matches.append(offset)
        offset *= 2
    return matches[0] if len(matches) == 1 else None
