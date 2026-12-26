"""Dell client BIOS lookup. Only public catalog and package paths leave the PC."""
from dataclasses import dataclass, replace
from datetime import date
import os
import re
from urllib.error import HTTPError

from hp_bios_download import (
    HPError, Identity, MAX_PACKAGE, Package, UNKNOWN, _catalog, _download_verified,
)

MIRROR = 'https://dl.dell.com/'
INDEX = MIRROR + 'catalog/CatalogIndexPC.cab'
BASE = 'https://downloads.dell.com/'
MONTHS = 'January February March April May June July August September October November December'.split()
EXE_PATH = re.compile(r'FOLDER[A-Za-z0-9]+/[0-9]+/([A-Za-z0-9][A-Za-z0-9_.-]{0,180}\.exe)', re.I)
CAB_PATH = re.compile(r'FOLDER[A-Za-z0-9]+/[0-9]+/[A-Za-z0-9_-]+\.cab', re.I)


class DellError(HPError):
    pass


@dataclass(frozen=True)
class DellPackage(Package):
    filename: str


def _clean(text):
    return ' '.join(str(text or '').strip().split())


def _model_key(text):
    return _clean(text).casefold().removeprefix('dell ')


def _valid_id(value):
    return bool(re.fullmatch('[0-9A-F]{4}', value) and value not in ('FFFF', '0000'))


def capture_lookup_identity(content, info):
    """Read-only hints. Never add inferred identifiers to the writable DMI fields."""
    details = info.get('Details', {})
    model = _clean(details.get('System Model'))
    models = {}
    ids = set()
    # SMBIOS Type 1: product and SKU are string indexes, not board part numbers.
    for header in re.finditer(rb'\x01\x1b..[\x01-\x10][\x01-\x10]', content, re.S):
        start = header.start()
        end = content.find(b'\0\0', start + 27, start + 1024)
        if end < 0:
            continue
        strings = [b''] + content[start + 27:end].split(b'\0')
        manufacturer, product, sku = (content[start + i] for i in (4, 5, 25))
        if max(manufacturer, product, sku) >= len(strings):
            continue
        if strings[manufacturer].strip().lower() not in (b'dell inc.', b'dell', b'dell inc'):
            continue
        name = _clean(strings[product].decode('ascii', errors='replace'))
        if name and name.casefold() not in UNKNOWN:
            models[_model_key(name)] = name
        system_id = strings[sku].decode('ascii', errors='replace').strip().upper()
        if _valid_id(system_id):
            ids.add(system_id)

    # Older Dell extractors return only the first two words. Recover complete
    # model names at that exact offset, including Rugged and 2-in-1 suffixes.
    offset = info.get('Offsets', {}).get('System Model')
    if model and model.casefold() not in UNKNOWN and offset is not None:
        try:
            pos = int(str(offset), 0)
        except ValueError:
            pos = -1
        if 0 <= pos < len(content):
            sample = content[pos:pos + 192]
            encoding = 'utf-16le' if sample[1:2] == b'\0' else 'ascii'
            full = _clean(sample.decode(encoding, errors='replace').split('\0', 1)[0])
            if full.casefold().startswith(model.casefold() + ' ') and full.isascii() and full.isprintable():
                models[_model_key(full)] = full
    if len(models) > 1 or len(ids) > 1:
        info['DellLookupConflict'] = True
    if models:
        key, full = next(iter(models.items()))
        if model.casefold() not in UNKNOWN and not (key == _model_key(model) or key.startswith(_model_key(model) + ' ')):
            info['DellLookupConflict'] = True
        info['DellLookupModel'] = full
    if ids:
        info['DellLookupSystemID'] = next(iter(ids))


def from_dmi(info):
    if not isinstance(info, dict) or _clean(info.get('Brand')).casefold() != 'dell':
        raise DellError('Run Extract DMI on a Dell dump first.')
    details = info.get('Details') or {}
    if info.get('DellLookupConflict'):
        raise DellError('Conflicting Dell models or System IDs. Confirm the target on Dell Support.')
    ids = set()
    if info.get('DellLookupSystemID'):
        ids.add(info['DellLookupSystemID'])
    for field in ('System ID', 'Dell System ID', 'SystemID', 'System SKU'):
        value = _clean(details.get(field))
        if value.casefold() in UNKNOWN:
            continue
        value = value.upper().removeprefix('0X')
        if not _valid_id(value):
            raise DellError('Invalid Dell System ID. Check the target on Dell Support.')
        ids.add(value)
    if len(ids) > 1:
        raise DellError('Conflicting Dell System IDs. No package selected.')
    model = info.get('DellLookupModel') or next((_clean(details.get(key)) for key in ('System Model', 'Product Name', 'Model')
                  if _clean(details.get(key)).casefold() not in UNKNOWN), '')
    if not ids and not model:
        raise DellError('A Service Tag alone is not enough. Confirm the model or System ID with Dell.')
    return Identity(next(iter(ids), ''), model)


def _official_request(url, operation, cancelled, stage):
    # Dell publishes the same relative paths on two HTTPS hosts. Never follow
    # arbitrary redirects or retry failed integrity or publisher checks.
    if url == INDEX:
        alternate = BASE + 'catalog/CatalogIndexPC.cab'
    elif url.startswith(BASE):
        alternate = MIRROR + url[len(BASE):]
    else:
        raise DellError('Unexpected Dell download address.')
    for address in (url, alternate):
        if cancelled():
            raise DellError('Request cancelled.')
        try:
            return operation(address)
        except HTTPError as error:
            error.close()
            if address == url and error.code in (403, 404, 502, 503, 504):
                continue
            raise DellError(f'Dell {stage}: HTTP {error.code}. Retry later or use Dell Support.') from error


def _read(url, *, cancelled=lambda: False, stage='catalog', **checks):
    xml = _official_request(url, lambda address: _catalog(address, brand='Dell', **checks),
                            cancelled, stage)
    for node in xml.iter():
        node.tag = node.tag.rsplit('}', 1)[-1]
    return xml


def _models(node):
    for family in node.findall('SupportedSystems/Brand'):
        brand = _clean(family.findtext('Display'))
        for item in family.findall('Model'):
            sid = item.get('systemID', '').upper()
            if item.get('systemIDType', 'BIOS') != 'BIOS' or not _valid_id(sid):
                continue
            name = _clean(item.findtext('Display'))
            if not name or not brand:
                continue
            if not name.casefold().startswith(brand.split()[0].casefold() + ' '):
                name = f'{brand} {name}'
            yield sid, name


def resolve_platforms(index, identity):
    matches = {}
    for group in index.findall('GroupManifest'):
        if group.get('type') != 'MTPDK':
            continue
        for sid, name in _models(group):
            if identity.board and identity.board != sid:
                continue
            if identity.model and _model_key(identity.model) != _model_key(name):
                continue
            refs = [r for r in group.findall('ManifestInformation') if r.get('id') == group.get('latest')]
            if len(refs) != 1 or not group.get('latest') or sid in matches:
                raise DellError(f'Ambiguous Dell catalog for System ID {sid}.')
            matches[sid] = (name, refs[0])
    if not matches:
        raise DellError('No exact Dell catalog match. Check the complete model and System ID.')
    if len(matches) > 12:
        raise DellError('Too many matching Dell platforms. A confirmed System ID is required.')
    return matches


def _metadata(node, limit):
    digest = _clean(node.findtext("Cryptography/Hash[@algorithm='SHA256']")).lower()
    size = node.get('size', '')
    if not re.fullmatch('[0-9a-f]{64}', digest) or not size.isdecimal() or not 0 < int(size) <= limit:
        raise DellError('Dell metadata is missing a verifiable size or SHA-256.')
    return int(size), digest


def _release_date(row):
    # Dell uses English month names even when Windows is set to another locale.
    try:
        month, day, year = row.get('releaseDate', '').replace(',', ' ').split()
        return date(int(year), MONTHS.index(month) + 1, int(day)).isoformat()
    except ValueError as error:
        raise DellError('Cannot confirm the release date of a Dell BIOS.') from error


def parse_packages(root, sid):
    if root.get('baseLocation') not in {'dl.dell.com', 'downloads.dell.com'}:
        raise DellError('Unexpected Dell catalog host.')
    packages = {}
    latest = ''
    for row in root.findall('SoftwareComponent'):
        if row.find("ComponentType[@value='BIOS']") is None:
            continue
        if sid not in {board for board, _ in _models(row)}:
            continue
        released = _release_date(row)
        latest = max(latest, released)
        path = row.get('path', '')
        match = EXE_PATH.fullmatch(path)
        number = row.get('releaseID', '')
        version = _clean(row.get('vendorVersion'))
        if not match or not re.fullmatch('[a-zA-Z0-9]{4,12}', number) or not version:
            continue
        try:
            size, digest = _metadata(row, MAX_PACKAGE)
        except DellError:
            continue
        package = DellPackage(number, _clean(row.findtext('Name/Display')), version, released,
                              size, digest, BASE + path, True, match[1])
        packages[(package.url, package.digest, package.size, package.version, released)] = package
    if not packages:
        raise DellError(f'No verified BIOS package for Dell System ID {sid}.')
    newest = [key for key in packages if key[-1] == latest]
    if len(newest) == 1:
        key = newest[0]
        packages[key] = replace(packages[key], older=False)
    return packages


def search(identity, cancelled=lambda: False):
    if cancelled():
        raise DellError('Lookup cancelled.')
    matches = resolve_platforms(_read(INDEX, cancelled=cancelled, stage='index'), identity)
    common = None
    names = set()
    for sid, (name, ref) in matches.items():
        if cancelled():
            raise DellError('Lookup cancelled.')
        names.add(name)
        path = ref.get('path', '')
        if not CAB_PATH.fullmatch(path):
            raise DellError('Unexpected Dell platform catalog path.')
        size, digest = _metadata(ref, 16 << 20)
        root = _read(BASE + path, cancelled=cancelled, stage=f'catalog {sid}',
                     expected_size=size, expected_hash=digest)
        if root.get('identifier') != ref.get('id'):
            raise DellError(f'Dell catalog does not match System ID {sid}.')
        packages = parse_packages(root, sid)
        if common is None:
            common = packages
        else:
            common = {key: replace(pkg, older=pkg.older or packages[key].older)
                      for key, pkg in common.items() if key in packages}
        if not common:
            raise DellError('These Dell platforms use different BIOS packages. Confirm the System ID.')
    ordered = sorted(common.values(), key=lambda item: (not item.older, item.date), reverse=True)
    return ' / '.join(sorted(matches)), sorted(names), ordered


def package_filename(package):
    """Use the same checked Dell filename for a fresh download and a saved copy."""
    if (not isinstance(package, DellPackage) or not isinstance(package.url, str)
            or not package.url.startswith(BASE)):
        raise DellError('Unexpected Dell BIOS download address.')
    match = EXE_PATH.fullmatch(package.url[len(BASE):])
    if (not match or package.filename != match[1]
            or not isinstance(package.number, str) or not re.fullmatch('[a-zA-Z0-9]{4,12}', package.number)
            or not isinstance(package.version, str) or not package.version.strip()
            or (hasattr(os.path, 'isreserved') and os.path.isreserved(package.filename))):
        raise DellError('Invalid Dell BIOS package metadata.')
    return match[1]


def download(package, folder, cancelled=lambda: False, progress=lambda value: None):
    filename = package_filename(package)

    def fetch(address):
        return _download_verified(replace(package, url=address), folder, cancelled,
                                  progress, 'Dell', filename)

    return _official_request(package.url, fetch, cancelled, f'BIOS {package.number}')
