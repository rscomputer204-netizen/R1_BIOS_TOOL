"""Read-only Microsoft Surface identity, independent of filenames and service tags.

System SKU spelling: https://learn.microsoft.com/surface/surface-system-sku-reference
An exact pair of public firmware volumes identifies a family, not an individual
machine. Never fabricate a serial, SKU, writable offset or model from a filename.
"""
from dataclasses import dataclass
import hashlib
import re
import struct

BRAND = 'Surface'
SUPPORT = 'https://support.microsoft.com/en-us/surface/drivers-firmware/download-drivers-and-firmware-for-surface'
_FAMILY = r'(?:Laptop(?:[ _](?:Go|Studio))?|Go|Book|Pro|Studio|Hub|RT|Duo)'
_VARIANT = r'(?:[ _](?:[1-9][0-9]?\+?|X))?'
_SKU = re.compile(rf'Surface_{_FAMILY}{_VARIANT}_[0-9]{{4}}(?::[0-9]{{4}}){{0,4}}(?![A-Za-z0-9_:])')
_PRODUCT = re.compile(rf'Surface {_FAMILY}{_VARIANT}(?![A-Za-z0-9_+])')
_ASCII = re.compile(rb'Surface[ _][A-Za-z0-9_ :+.-]{2,63}')
_WIDE = re.compile(rb'S\0u\0r\0f\0a\0c\0e\0[ _]\0(?:[A-Za-z0-9_ :+.-]\0){2,63}')
_SURFACE_WIDE = 'Surface'.encode('utf-16le')
_VOLUME_SIZE = (2621440, 917504)
# The two read-only code volumes are identical in both banks of each reviewed
# family. User storage and mutable product records are deliberately excluded.
_REFERENCES = {
    'Surface Laptop Go': (
        '69de375719d9efa0f54011db5a9d2c61d4be3e76f4b8c65d928d06600bfff78e',
        'd0de1aae95b882d98b53de167ba45cb04625aef2f93b37f3bdad3dedebb304b7',
    ),
    'Surface Laptop 3': (
        '9266d54a7c009d69d0b5c46355282b4636a78580e481b694f800ef30e6843d46',
        '1821d210741bc99400b856501915d5c7c324046c34a5fd1d4968a1943d8510d6',
    ),
}


def _contains(data, value):
    return value.encode('ascii') in data or value.encode('utf-16le') in data


def _labels(data):
    for rx, encoding in ((_ASCII, 'ascii'), (_WIDE, 'utf-16le')):
        for i, hit in enumerate(rx.finditer(data)):
            if i == 128:
                break
            yield hit[0].decode(encoding)


def _family(data):
    digests = set()
    examined = 0
    for i, hit in enumerate(re.finditer(b'_FVH', data)):
        if i >= 512 or examined >= 16:
            break
        start = hit.start() - 40
        if start < 0:
            continue
        size = struct.unpack_from('<Q', data, start + 32)[0]
        if size not in _VOLUME_SIZE or start + size > len(data):
            continue
        examined += 1
        digests.add(hashlib.sha256(memoryview(data)[start:start + size]).hexdigest())
    matched = [name for name, required in _REFERENCES.items() if all(d in digests for d in required)]
    return matched[0] if len(matched) == 1 else ''


@dataclass(frozen=True)
class SurfaceInfo:
    model: str
    sku: str
    evidence: str

    def details(self, platform=''):
        fields = {'Manufacturer': 'Microsoft Corporation'}
        if self.sku:
            fields['System Model'] = self.model
            fields['System SKU'] = self.sku
        elif self.model:
            fields['Model family'] = self.model
        if platform and platform != 'N/A':
            fields['Platform'] = platform
        fields['Identification'] = self.evidence
        return fields


def identify(data, *, family=True):
    """Independent platform evidence is mandatory. Generic Microsoft text is not enough."""
    if b'Surface' not in data and _SURFACE_WIDE not in data:
        return None
    board = _contains(data, 'SurfaceIclDebug') and _contains(data, 'MsBoardIdInfoPei')
    smbios = _contains(data, 'SurfaceSmbiosType01ProductName') and _contains(data, 'SurfaceSmbiosType01Family')
    runtime = _contains(data, 'CurrentMsSurfaceUefiRuntimeModeVariableName') and _contains(data, 'SurfaceFrontPage')
    vendor = _contains(data, 'Microsoft Corporation')
    skus = set()
    products = set()
    for text in _labels(data):
        match = _SKU.match(text)
        if match:
            skus.add(match[0])
        match = _PRODUCT.match(text)
        if match:
            products.add(match[0])
    platform = board or smbios or runtime
    if not platform and not (vendor and skus):
        return None
    if len(skus) > 1:
        return SurfaceInfo('', '', 'Conflicting Surface SKUs')
    if skus:
        sku = next(iter(skus))
        return SurfaceInfo(sku.rsplit('_', 1)[0].replace('_', ' '), sku, 'Embedded Surface SKU')
    if platform and vendor and len(products) == 1:
        return SurfaceInfo(next(iter(products)), '', 'Embedded product name')
    model = _family(data) if family and board else ''
    method = 'Firmware match only' if model else 'Surface UEFI markers only'
    return SurfaceInfo(model, '', method)


def is_surface(data):
    return identify(data, family=False) is not None


def xps_model(data):
    # XPS occurs inside Intel firmware, even on non-Dell systems. It must
    # describe a product (e.g. XPS 13 9310), not just three adjacent bytes.
    for signature, encoding in ((b'XPS', 'ascii'), (b'X\0P\0S\0', 'utf-16le')):
        for i, match in enumerate(re.finditer(signature, data)):
            if i == 128:
                break
            token = data[match.start():match.start()+36].decode(encoding, 'replace')
            if re.match(r'XPS[ -](?:1[2-8]|[0-9]{4})(?![0-9A-Za-z])', token):
                return True
    return False
