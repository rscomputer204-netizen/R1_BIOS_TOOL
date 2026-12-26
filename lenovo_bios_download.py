"""Read-only Lenovo System Update lookup. Never send serials or execute catalog commands."""
from dataclasses import dataclass
from datetime import date
import hashlib
import os
import re
from urllib.error import HTTPError
import xml.etree.ElementTree as ET

from hp_bios_download import MAX_PACKAGE, Package, UNKNOWN, _download_verified, _open

BASE = 'https://download.lenovo.com/'
MODELS = BASE + 'cdrt/td/catalogv2.xml'
PATH = re.compile(r'(?:pccbbs|consumer)/(?:[a-z0-9_-]+/)+([a-z0-9_-]+)\.(xml|exe)', re.I)
TYPE = re.compile(r'[0-9][0-9A-Z]{3}')
FAMILY_CODE = re.compile(r'[A-Z0-9]{3}(?:ET|KT)|[A-Z0-9]{2}CN')
FAMILY = re.compile(rf'({FAMILY_CODE.pattern})\d{{2}}')
PACKAGE_ID = re.compile(r'[a-zA-Z0-9_-]{3,80}')


class LenovoError(ValueError):
    pass


@dataclass(frozen=True)
class Identity:
    machine: str
    model: str
    family: str


@dataclass(frozen=True)
class LenovoPackage(Package):
    filename: str


def _clean(value):
    text = ' '.join(str(value or '').split())
    return '' if text.casefold() in UNKNOWN else text


def _key(name):
    return _clean(name).casefold().removeprefix('lenovo ')


def capture_lookup_identity(content, info):
    # Read-only hints for consumer BIOS strings, not editable DMI fields.
    families = {match[1].decode('ascii') for match in re.finditer(
        rb'([A-Z0-9]{2}CN)\d{2}WW', content)}
    if families:
        info['LenovoLookupFamilies'] = sorted(families)


def from_dmi(info):
    if not isinstance(info, dict) or _key(info.get('Brand')) != 'lenovo':
        raise LenovoError('Run Extract DMI on the original Lenovo dump first.')
    fields = info.get('Details') or {}
    machines = set()
    for key in ('Machine Type', 'MTM', 'Machine Type Model', 'Product Number'):
        value = _clean(fields.get(key)).upper()
        if not value:
            continue
        if not re.fullmatch(r'[0-9][0-9A-Z]{3}(?:-?[0-9A-Z]{3}|-?[0-9A-Z]{6})?', value):
            if key == 'Product Number':
                continue
            raise LenovoError('Invalid Lenovo Machine Type or MTM.')
        machines.add(value[:4])
    if len(machines) > 1:
        raise LenovoError('Conflicting Lenovo Machine Types. Confirm the original MTM.')
    families = set(info.get('LenovoLookupFamilies', ()))
    for key in ('BIOS ID', 'BIOS Version'):
        match = FAMILY.search(_clean(fields.get(key)).upper())
        if match:
            families.add(match[1])
    if len(families) > 1:
        raise LenovoError('Multiple Lenovo BIOS families detected. Check the original dump.')
    model = _clean(fields.get('System Model'))
    if not machines and not model:
        raise LenovoError('A serial alone cannot identify a BIOS. Check the MTM on Lenovo Support.')
    return Identity(next(iter(machines), ''), model, next(iter(families), ''))


def _check(cancelled):
    if cancelled():
        raise LenovoError('Lookup cancelled.')


def _xml(url, cancelled, digest=None):
    _check(cancelled)
    with _open(url) as response:
        raw = response.read((8 << 20) + 1)
    _check(cancelled)
    if len(raw) > 8 << 20 or b'<!DOCTYPE' in raw.upper():
        raise LenovoError('Unsupported Lenovo XML catalog.')
    if digest is not None and hashlib.sha256(raw).hexdigest() != digest:
        raise LenovoError('Lenovo package metadata failed SHA-256 verification.')
    return ET.fromstring(raw)


def _path(url, extension):
    match = PATH.fullmatch(url.removeprefix(BASE))
    if not url.startswith(BASE) or not match or match[2].lower() != extension:
        raise LenovoError('Unexpected Lenovo download address.')
    return url.rsplit('/', 1)[1]


def _resolve(root, identity):
    if root.tag != 'ModelList':
        raise LenovoError('Unexpected Lenovo model index.')
    matches = []
    known_model = False
    for node in root.findall('Model'):
        types = sorted({_clean(t.text).upper() for t in node.findall('Types/Type')
                        if TYPE.fullmatch(_clean(t.text).upper())})
        name = re.split(r'\s+Type\s+', node.get('name', ''), flags=re.I)[0].strip()
        if identity.model and _key(identity.model) == _key(name):
            known_model = True
        if identity.machine:
            if identity.machine not in types:
                continue
        elif not identity.model or _key(identity.model) != _key(name):
            continue
        matches.append((name, types, node.findall('BIOS')))
    if not matches:
        if known_model:
            raise LenovoError('The detected model and Machine Type disagree. Check the original MTM.')
        if identity.machine and identity.family:
            # Consumer products may be absent from the commercial model list.
            return identity.model or 'Lenovo', [identity.machine], None
        raise LenovoError('No exact Lenovo model match. A verified MTM and BIOS ID are required.')
    if len(matches) != 1:
        raise LenovoError('Several Lenovo platforms match. Confirm the exact machine type.')
    name, types, bios = matches[0]
    if identity.model and _key(identity.model) != _key(name):
        raise LenovoError(f'MTM maps to {name}, not {identity.model}. Check the original dump.')
    if len(bios) != 1 or not types:
        raise LenovoError('No unambiguous current BIOS in the Lenovo model index.')
    reference = bios[0]
    _path(_clean(reference.text), 'exe')
    digest = reference.get('crc', '').lower()
    if not re.fullmatch('[0-9a-f]{64}', digest):
        raise LenovoError('Lenovo model index has no valid SHA-256.')
    if not identity.machine and not identity.family:
        raise LenovoError('Model alone is insufficient. Confirm the MTM or BIOS ID first.')
    return name, [identity.machine] if identity.machine else types, (_clean(reference.text), digest)


def _package(meta, url, identity):
    if (meta.tag != 'Package' or _key(meta.findtext('Vendor')) != 'lenovo'
            or meta.find("PackageType[@type='3']") is None
            or meta.get('hide', '').casefold() == 'true'):
        return None
    files = meta.findall('Files/Installer/File')
    if len(files) != 1:
        raise LenovoError('No single Lenovo installer was specified.')
    file = files[0]
    filename = _clean(file.findtext('Name'))
    address = url.rsplit('/', 1)[0] + '/' + filename
    if _path(address, 'exe') != filename:
        raise LenovoError('Invalid Lenovo installer filename.')
    package_id = meta.get('id', '')
    if not PACKAGE_ID.fullmatch(package_id):
        raise LenovoError('Invalid Lenovo package identifier.')
    size = _clean(file.findtext('Size'))
    digest = _clean(file.findtext('CRC')).lower()
    if not re.fullmatch('[0-9a-f]{64}', digest) or not size.isdecimal() or not 0 < int(size) <= MAX_PACKAGE:
        raise LenovoError('Lenovo package lacks a valid SHA-256 or file size.')
    if identity.family:
        levels = [_clean(n.text).upper() for n in meta.findall('DetectInstall//_Bios/Level')]
        if not levels or not all(level.startswith(identity.family) for level in levels):
            return None
    version = _clean(meta.get('version'))
    released = date.fromisoformat(_clean(meta.findtext('ReleaseDate'))).isoformat()
    title = _clean(meta.findtext("Title/Desc[@id='EN']"))
    if not version or 'bios' not in title.casefold():
        return None
    return LenovoPackage(package_id, title, version, released, int(size), digest, address, False, filename)


def search(identity, cancelled=lambda: False):
    try:
        return _search(identity, cancelled)
    except HTTPError as error:
        raise LenovoError(f'Lenovo returned HTTP {error.code}. Retry or check Lenovo Support.') from error


def _search(identity, cancelled):
    name, types, reference = _resolve(_xml(MODELS, cancelled), identity)
    # When only a model and BIOS family are available, the model index pins
    # the same file and digest for every type listed under this model.
    machine = types[0]
    if not TYPE.fullmatch(machine):
        raise LenovoError('Invalid Lenovo Machine Type.')
    descriptors = {}
    for os_name in ('Win11', 'Win10'):
        try:
            catalog = _xml(f'{BASE}catalog/{machine}_{os_name}.xml', cancelled)
        except HTTPError as error:
            if error.code == 404:
                continue
            raise
        if catalog.tag != 'packages':
            raise LenovoError('Unexpected Lenovo System Update catalog.')
        for item in catalog.findall('package'):
            if _clean(item.findtext('category')).upper() not in ('BIOS UEFI', 'BIOS', 'BIOS/UEFI'):
                continue
            url = _clean(item.findtext('location'))
            _path(url, 'xml')
            checksum = _clean(item.findtext("checksum[@type='sha256']")).lower()
            if not re.fullmatch('[0-9a-f]{64}', checksum):
                raise LenovoError('Missing Lenovo metadata SHA-256.')
            if descriptors.setdefault(url, checksum) != checksum:
                raise LenovoError('Lenovo catalogs disagree on the package metadata.')
    if not 1 <= len(descriptors) <= 10:
        raise LenovoError('No reliable BIOS listing for this Lenovo Machine Type.')
    matches = {}
    for url, checksum in descriptors.items():
        package = _package(_xml(url, cancelled, checksum), url, identity)
        if package is None:
            continue
        key = (package.url, package.digest)
        if reference is None or key == reference:
            matches[key] = package
    if len(matches) != 1:
        raise LenovoError('No single BIOS matches the Lenovo catalogs and target. Check the MTM and BIOS ID.')
    _check(cancelled)
    return ' / '.join(types), [name], list(matches.values())


def package_filename(package):
    """Validate the official installer name before using it in either workspace."""
    if (not isinstance(package, LenovoPackage) or not isinstance(package.url, str)
            or not isinstance(package.number, str) or not PACKAGE_ID.fullmatch(package.number)
            or not isinstance(package.version, str) or not package.version.strip()):
        raise LenovoError('Invalid Lenovo BIOS package metadata.')
    filename = _path(package.url, 'exe')
    if filename != package.filename or (hasattr(os.path, 'isreserved') and os.path.isreserved(filename)):
        raise LenovoError('Invalid Lenovo installer filename.')
    return filename


def download(package, folder, cancelled=lambda: False, progress=lambda value: None):
    filename = package_filename(package)
    return _download_verified(package, folder, cancelled, progress, 'Lenovo', filename)
