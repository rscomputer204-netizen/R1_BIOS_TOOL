"""Download-only primitives for ASUS and Acer model catalogs.

No installer is started. Acer publishes byte counts, not SHA-256: its local
hash detects cache changes, not vendor authenticity. Keep it as a ZIP only.
"""
from dataclasses import dataclass, replace
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.request import Request
import zipfile

import hp_bios_download as hp

BRANDS = ('ASUS', 'Acer')
MIN_PACKAGE = 256 << 10
MAX_CATALOG = 6 << 20
SHA = re.compile(r'[a-f0-9]{64}')


@dataclass(frozen=True)
class Target:
    brand: str
    board: str
    model: str


@dataclass(frozen=True)
class ModelPackage(hp.Package):
    brand: str
    board: str
    filename: str

    @property
    def archive(self):
        return self.filename.lower().endswith('.zip')

    @property
    def assurance(self):
        if self.brand == 'Acer':
            return 'ZIP and size checked · No Acer checksum'
        if self.archive:
            return 'ASUS SHA-256 and ZIP checked'
        return 'ASUS SHA-256 and publisher verified'


def check(cancelled):
    if cancelled():
        raise hp.HPError('Request cancelled.')


def details(info, brand):
    if (not isinstance(info, dict) or str(info.get('Brand', '')).strip().upper() != brand.upper()
            or not isinstance(info.get('Details'), dict)):
        raise hp.HPError(f'Run Extract DMI on an identified {brand} backup first.')
    return info['Details']


def clean(value):
    if not isinstance(value, str) or not value.isascii() or len(value) > 160:
        return ''
    text = ' '.join(value.split())
    return '' if text.casefold() in hp.UNKNOWN else text.upper()


def fetch_catalog(url, cancelled):
    check(cancelled)
    request = Request(url, headers={'Accept': 'application/json,text/html', 'User-Agent': 'R1FirmwareCatalog/1.0'})
    with hp._open(request) as response:
        body = response.read(MAX_CATALOG + 1)
    check(cancelled)
    if not 1 <= len(body) <= MAX_CATALOG:
        raise hp.HPError('The official catalog is empty or too large.')
    return body.decode('utf-8-sig')


def read_json(data):
    try:
        return json.loads(data)
    except (ValueError, TypeError, RecursionError) as error:
        raise hp.HPError('Unexpected response from the official support site.') from error


def catalog_date(text):
    if not isinstance(text, str) or not re.fullmatch(r'\d{4}[-/]\d\d[-/]\d\d', text, re.ASCII):
        raise ValueError('Invalid release date.')
    return date.fromisoformat(text.replace('/', '-')).isoformat()


def release_key(version):
    return tuple(map(int, version.split('.')))


def finish_catalog(target, candidates, releases):
    # Never promote an older version when the current listing is missing,
    # ambiguous, documentation-only or lacks the required integrity metadata.
    packages = {}
    ambiguous = set()
    for pkg in candidates:
        key = pkg.number
        if key in packages and packages[key] != pkg:
            ambiguous.add(key)
        else:
            packages[key] = pkg
    for key in ambiguous:
        del packages[key]
    if not packages:
        raise hp.HPError(f'No supported BIOS package listed for {target.model}. '
                         'Check the exact model on the official support site.')
    latest = max(releases)
    ordered = sorted(packages.values(), key=lambda p: (release_key(p.version), not p.archive), reverse=True)
    rows = [replace(p, older=release_key(p.version) != latest) for p in ordered]
    return target.board, [target.model], rows


def validate(package, *, saved=True):
    if not isinstance(package, ModelPackage) or package.brand not in BRANDS:
        raise hp.HPError('Unsupported model package.')
    if (any(type(field) is not str or not field or len(field) > 512 or not field.isascii()
            or any(ord(c) < 32 for c in field)
            for field in (package.board, package.filename, package.url, package.title,
                          package.number, package.version, package.date))
            or type(package.size) is not int or not MIN_PACKAGE <= package.size <= hp.MAX_PACKAGE
            or type(package.older) is not bool or catalog_date(package.date) != package.date):
        raise hp.HPError('Invalid firmware package details.')
    if saved or package.brand == 'ASUS':
        if not isinstance(package.digest, str) or not SHA.fullmatch(package.digest):
            raise hp.HPError('Missing or invalid package checksum.')
    elif package.digest != '':
        raise hp.HPError('Unexpected Acer checksum metadata.')
    hp.provider_for(package.brand).validate_release(package)
    return package.filename


def check_zip(path, cancelled):
    """Check the complete archive in memory-bounded chunks. Never unpack it to disk."""
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if not 1 <= len(entries) <= 512:
                raise hp.HPError('Unsupported ZIP entry count.')
            seen = set()
            expanded = 0
            payload = False
            for item in entries:
                check(cancelled)
                if item.orig_filename != item.filename:
                    raise hp.HPError('Ambiguous ZIP member name.')
                name = item.filename.rstrip('/')
                parts = name.split('/')
                if (not name or '\\' in name or ':' in name or len(name) > 255
                        or any(segment in ('', '.', '..') for segment in parts)
                        or name.casefold() in seen or item.flag_bits & 1
                        or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        or (item.external_attr >> 16) & 0o170000 == 0o120000):
                    raise hp.HPError('Unexpected or unsafe ZIP entry.')
                seen.add(name.casefold())
                if item.is_dir():
                    continue
                expanded += item.file_size
                if expanded > hp.MAX_PACKAGE:
                    raise hp.HPError('Expanded package exceeds the size limit.')
                length = 0
                with archive.open(item) as member:
                    while block := member.read(128 << 10):
                        check(cancelled)
                        length += len(block)
                        if length > item.file_size:
                            raise hp.HPError('ZIP member size mismatch.')
                if length != item.file_size:
                    raise hp.HPError('Incomplete firmware archive.')
                if length >= MIN_PACKAGE and re.search(r'\.(?:exe|bin|rom|fd|cap|[0-9]{3})$', name, re.I):
                    payload = True
            if not payload:
                raise hp.HPError('No BIOS payload found. Instructions alone are not a BIOS package.')
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as error:
        raise hp.HPError('Could not validate the firmware archive.') from error


def verify_contents(path, package, cancelled):
    check(cancelled)
    if package.archive:
        check_zip(path, cancelled)
    else:
        hp._verify_publisher(path, package.brand)
    check(cancelled)


def _stream(package, incoming, folder, cancelled, progress, *, cached=False):
    check(cancelled)
    target = Path(folder) / package.filename
    if target.exists():
        raise hp.HPError('File already exists. Choose another folder.')
    expected = package.size if cached or package.brand == 'Acer' else None
    if not cached:
        total = getattr(incoming, 'headers', {}).get('Content-Length')
        if total is not None:
            if not total.isascii() or not total.isdecimal() or len(total) > 10:
                raise hp.HPError('Invalid package length.')
            if expected is not None and int(total) != expected:
                raise hp.HPError('Package length differs from the official catalog.')
            expected = int(total)
    if expected is not None and not MIN_PACKAGE <= expected <= hp.MAX_PACKAGE:
        raise hp.HPError('Unsupported package length.')
    digest = hashlib.sha256()
    count = 0
    previous = -1
    staging = None
    try:
        with NamedTemporaryFile(dir=folder, prefix='.r1-oem-', suffix=target.suffix, delete=False) as handle:
            staging = Path(handle.name)
            while True:
                check(cancelled)
                chunk = incoming.read(128 << 10)
                if not chunk:
                    break
                count += len(chunk)
                if count > (expected or hp.MAX_PACKAGE):
                    raise hp.HPError('Download exceeded its size limit.')
                digest.update(chunk)
                handle.write(chunk)
                percent = min(99, count * 100 // (expected or package.size))
                if percent != previous:
                    progress(percent)
                    previous = percent
        if count < MIN_PACKAGE or (expected is not None and count != expected):
            raise hp.HPError('Incomplete package. Nothing was saved.')
        if package.digest and digest.hexdigest() != package.digest:
            raise hp.HPError('SHA-256 mismatch. Nothing was saved.')
        resolved = replace(package, size=count, digest=digest.hexdigest())
        validate(resolved)
        progress(100)
        verify_contents(staging, resolved, cancelled)
        # Windows rename refuses an existing destination, including a concurrent writer.
        if os.name != 'nt':
            raise hp.HPError('Publishing a package requires Windows.')
        staging.rename(target)
        return target, resolved
    finally:
        if staging is not None:
            staging.unlink(missing_ok=True)


def receive(package, folder, cancelled, progress):
    validate(package, saved=False)
    check(cancelled)
    with hp._open(package.url) as response:
        return _stream(package, response, folder, cancelled, progress)


def download(package, folder, cancelled=lambda: False, progress=lambda value: None):
    return receive(package, folder, cancelled, progress)[0]


def copy_checked(package, source, folder, cancelled=lambda: False):
    validate(package)
    if source.is_symlink() or not source.is_file() or source.stat().st_size != package.size:
        raise hp.HPError('Saved package missing or incomplete. Download again.')
    with source.open('rb') as stream:
        return _stream(package, stream, folder, cancelled, lambda _: None, cached=True)[0]
