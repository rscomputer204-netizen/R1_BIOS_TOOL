"""Download-only HP BIOS lookup for the Python application (Windows, no CMSL required)."""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
from urllib.request import HTTPRedirectHandler, build_opener
import xml.etree.ElementTree as ET

REFERENCE = 'https://hpia.hpcloud.hp.com/ref'
MAX_PACKAGE = 512 << 20
MAX_MATCHED_BOARDS = 12
UNKNOWN = {'', 'n/a', 'unknown', 'none', '?', 'detecting...'}


class HPError(ValueError):
    pass


def provider_for(brand):
    if brand == 'ASUS':
        import asus_bios_download as provider
    elif brand == 'Acer':
        import acer_bios_download as provider
    elif brand == 'Lenovo':
        import lenovo_bios_download as provider
    elif brand == 'Dell':
        import dell_bios_download as provider
    elif brand == 'HP':
        import hp_bios_download as provider
    else:
        raise ValueError('Unsupported BIOS vendor.')
    return provider


@dataclass(frozen=True)
class Identity:
    board: str
    model: str


@dataclass(frozen=True)
class Package:
    number: str
    title: str
    version: str
    date: str
    size: int
    digest: str
    url: str
    older: bool


def _normalized(value):
    return ' '.join(str(value or '').split()).casefold()


def _model_key(value):
    # DMI often omits HP's trailing marketing label. Keep every identity token
    # (generation, x360, form factor, etc.); do not use a substring/fuzzy match.
    name = _normalized(value)
    return name.removesuffix(' notebook pc')


def from_dmi(info):
    if not isinstance(info, dict) or _normalized(info.get('Brand')) != 'hp':
        raise HPError('Run Extract DMI on an identified HP dump first.')
    details = info.get('Details') or {}
    boards = set()
    for key in ('System ID', 'System Board ID', 'Board ID', 'Platform ID'):
        value = _normalized(details.get(key))
        if value in UNKNOWN:
            continue
        value = re.sub(r'^0x', '', value)
        if not re.fullmatch('[0-9a-f]{4}', value) or value in {'0000', 'ffff'}:
            raise HPError('Invalid HP System ID. Confirm the board before downloading.')
        boards.add(value)
    if len(boards) > 1:
        raise HPError('The dump contains conflicting board IDs.')
    model = next((_normalized(details.get(key)) for key in ('System Model', 'Product Name', 'Model')
                  if _normalized(details.get(key)) not in UNKNOWN), '')
    if not boards and not model:
        raise HPError('A serial alone is not enough. Confirm the model or System ID with HP.')
    return Identity(next(iter(boards), ''), model)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open(url):
    response = build_opener(_NoRedirect()).open(url, timeout=30)
    if response.status != 200:
        response.close()
        raise HPError(f'HP returned HTTP {response.status}.')
    return response


def _windows_tool(relative):
    return str(Path(os.environ['SystemRoot']) / 'System32' / relative)


def _catalog(url, *, brand="HP", expected_size=None, expected_hash=None):
    with _open(url) as response:
        raw = response.read((16 << 20) + 1)
    if expected_size is not None and len(raw) != expected_size:
        raise HPError(f'{brand} catalog size mismatch.')
    if expected_hash is not None and hashlib.sha256(raw).hexdigest() != expected_hash:
        raise HPError(f'{brand} catalog SHA-256 mismatch.')
    if not 48 <= len(raw) <= (16 << 20) or raw[:4] != b'MSCF' or struct.unpack_from('<H', raw, 28)[0] != 1:
        raise HPError(f'Invalid {brand} catalog cabinet.')
    offset = struct.unpack_from('<I', raw, 16)[0]
    if offset > len(raw) - 4:
        raise HPError('Invalid cabinet directory.')
    length = struct.unpack_from('<I', raw, offset)[0]
    if not 0 < length <= (64 << 20):
        raise HPError('Invalid expanded catalog size.')
    with tempfile.TemporaryDirectory(prefix='r1-hp-ref-') as folder:
        cab = Path(folder) / 'ref.cab'
        xml = Path(folder) / 'ref.xml'
        cab.write_bytes(raw)
        subprocess.run([_windows_tool('expand.exe'), str(cab), str(xml)], check=True,
                       capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        if xml.stat().st_size != length:
            raise HPError(f'{brand} reference file is incomplete.')
        return ET.parse(xml).getroot()


def _matching_platforms(root, identity):
    matches = {}
    model_key = _model_key(identity.model)
    for item in root.findall('Platform'):
        board = _normalized(item.findtext('SystemID'))
        if not re.fullmatch('[0-9a-f]{4}', board) or (identity.board and identity.board != board):
            continue
        models = [n.text.strip() for n in item.findall('ProductName') if n.text]
        if identity.model and model_key not in {_model_key(name) for name in models}:
            continue
        names, references = matches.setdefault(board, (set(), set()))
        names.update(models)
        for os_node in item.findall('OS'):
            arch = _normalized(os_node.findtext('OSArchitecture'))
            release = _normalized(os_node.findtext('OSReleaseIdFilename'))
            if arch not in {'32', '64', 'arm64'} or not re.fullmatch('[a-z0-9]{1,12}', release):
                continue
            if _normalized(os_node.findtext('IsWindows11')) == 'true':
                version = '11.0'
            elif os_node.findtext('OSVersion') == '10.0':
                version = '10.0'
            else:
                continue
            build = os_node.findtext('OSBuildId') or '0'
            if build.isdecimal():
                references.add((int(build), f'{REFERENCE}/{board}/{board}_{arch}_{version}.{release}.cab'))
    if not matches:
        raise HPError(f'No HP catalog entry matches model: {identity.model or "not found"}; '
                      f'System ID: {identity.board.upper() or "not found"}. Check these against the target PC.')
    if len(matches) > MAX_MATCHED_BOARDS:
        raise HPError('Too many possible HP boards. Confirm the System ID first.')
    return {
        board: (sorted(names), [url for _, url in sorted(refs, reverse=True)])
        for board, (names, refs) in sorted(matches.items())
    }


def resolve_platform(root, identity):
    """Callers asking for one physical board must never get a guessed System ID."""
    matches = _matching_platforms(root, identity)
    if len(matches) > 1:
        candidates = ', '.join(key.upper() for key in matches)
        raise HPError(f'This model matches several HP boards ({candidates}). '
                      'A verified System ID is required; no package was selected.')
    board, (names, refs) = next(iter(matches.items()))
    return board, names, refs


def parse_packages(root, board):
    if _normalized(root.findtext('SystemInfo/System/SystemID')) != board:
        raise HPError('HP reference belongs to another board.')
    results = {}
    for section, older in [('Solutions', False), ('Solutions-Superseded', True)]:
        for row in root.findall(f'{section}/UpdateInfo'):
            def field(tag):
                return (row.findtext(tag) or '').strip()
            category = field('Category').casefold()
            if category != 'bios' and not category.startswith('bios -'):
                continue
            number = field('Id').lower()
            if not re.fullmatch(r'sp[0-9]{1,9}', number):
                continue
            address = re.sub(r'^https://', '', field('Url'))
            if not re.fullmatch(r'ftp\.hp\.com/pub/softpaq/sp[0-9]+-[0-9]+/' + number + r'\.exe', address):
                continue
            digest = field('SHA256').lower()
            size = field('Size')
            if not re.fullmatch(r'[0-9a-f]{64}', digest) or not size.isdecimal() or not 0 < int(size) <= MAX_PACKAGE:
                continue
            results.setdefault(number, Package(number, field('Name'), field('Version'), field('DateReleased'),
                                               int(size), digest, 'https://' + address, older))
    if not results:
        raise HPError('No BIOS package with a verifiable size and SHA-256 in this reference.')
    rows = sorted(results.values(), key=lambda p: p.date, reverse=True)
    return sorted(rows, key=lambda p: p.older)


def _board_releases(board, refs, cancelled):
    last_error = 'No supported OS reference.'
    for url in refs[:3]:
        if cancelled():
            raise HPError('Lookup cancelled.')
        try:
            packages = parse_packages(_catalog(url), board)
        except (OSError, HPError, ET.ParseError, subprocess.SubprocessError) as error:
            last_error = str(error)
            continue
        if cancelled():
            raise HPError('Lookup cancelled.')
        return packages
    raise HPError(f'HP reference for {board.upper()} unavailable: {last_error}')


def search(identity, cancelled=lambda: False):
    """A shared SoftPaq is not a board ID. Require the same release on every board."""
    if cancelled():
        raise HPError('Lookup cancelled.')
    matches = _matching_platforms(_catalog(REFERENCE + '/platformList.cab'), identity)
    boards = ' / '.join(board.upper() for board in matches)
    if len(matches) == 1:
        board, (names, refs) = next(iter(matches.items()))
        return boards, names, _board_releases(board, refs, cancelled)

    # Only the exact queried model is common evidence. Do not publish other
    # products that happen to share one of the individual board IDs.
    names = sorted({name for models, _ in matches.values() for name in models
                    if _model_key(name) == _model_key(identity.model)})
    if not names or not identity.model or identity.board:
        raise HPError('A verified HP System ID or exact model is required.')
    common = None
    for board, (_, refs) in matches.items():
        # A missing catalog is a hard failure, never permission to skip a board.
        releases = _board_releases(board, refs, cancelled)
        # Package equality includes SoftPaq, version, URL, size, SHA-256 and
        # superseded status. Never promote an older release to Auto Load Latest.
        if common is None:
            common = releases
        else:
            supported = set(releases)
            common = [item for item in common if item in supported]
        if not common:
            raise HPError(f'No identical HP BIOS for all matching boards ({boards}). '
                          'Confirm the System ID; no package was selected.')
    return boards, names, common


def _verify_publisher(path, brand='HP'):
    publisher = {
        'HP': r'HP Inc\.?|Hewlett-Packard Company',
        'Dell': r'Dell Technologies Inc\.?|Dell Inc\.?',
        'Lenovo': r'Lenovo',
        'ASUS': r'ASUSTeK COMPUTER INC\.?',
    }[brand]
    command = ("$ErrorActionPreference='Stop'; $s=Get-AuthenticodeSignature -LiteralPath $env:R1_HP_FILE; "
               "if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch "
               "'(?:^|,\\s*)O=(" + publisher + ")(?:,|$)') { exit 1 }; exit 0")
    result = subprocess.run([_windows_tool('WindowsPowerShell/v1.0/powershell.exe'), '-NoProfile',
                             '-NoLogo', '-NonInteractive', '-Command', command], capture_output=True,
                            timeout=120, env={**os.environ, 'R1_HP_FILE': str(path)},
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise HPError(f'Windows could not verify a valid {brand} publisher signature. Package discarded.')


def download(package, folder, cancelled=lambda: False, progress=lambda value: None):
    return _download_verified(package, folder, cancelled, progress, 'HP', package.number + '.exe')


def _download_verified(package, folder, cancelled, progress, brand, filename):
    if cancelled():
        raise HPError('Download cancelled.')
    destination = Path(folder) / filename
    if destination.exists():
        raise HPError('The package already exists in this folder; nothing was replaced.')
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, prefix='.r1-hp-', suffix='.exe', delete=False) as stream:
            temporary = Path(stream.name)
            size = 0
            digest = hashlib.sha256()
            last_percent = -1
            with _open(package.url) as response:
                while True:
                    if cancelled():
                        raise HPError('Download cancelled.')
                    block = response.read(128 << 10)
                    if not block:
                        break
                    size += len(block)
                    if size > package.size:
                        raise HPError('Downloaded file exceeds catalog size.')
                    digest.update(block)
                    stream.write(block)
                    percent = 100 * size // package.size
                    if percent != last_percent:
                        progress(percent)
                        last_percent = percent
            if size != package.size or digest.hexdigest() != package.digest:
                raise HPError('File size or SHA-256 mismatch. Package discarded.')
        if cancelled():
            raise HPError('Download cancelled.')
        _verify_publisher(temporary, brand)
        if cancelled():
            raise HPError('Download cancelled.')
        # On Windows rename fails if the destination exists (also covers concurrent downloads).
        if os.name != 'nt':
            raise HPError(f'{brand} package publishing requires Windows.')
        temporary.rename(destination)
        return destination
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
