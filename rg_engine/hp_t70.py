"""Offline, copy-only HP ProBook 430/440/450 G8 (T70) BIOS service path.

Use HP's signed SoftPaq and its component directory, not the generic slicer.
This is not an HP update, EC recovery, ME clean, or a hardware boot test.
"""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import shutil
import struct
import subprocess
from uuid import UUID

import hp_bios_download as hp
from hp_dmi_extractor import HPDMIExtractor
from rg_engine.board_matcher import _HP_RECORD, _HP_T70_RESOURCE, hp_rom_identity


class T70Error(ValueError):
    pass


_MODELS = frozenset({
    'hp probook 430 g8',
    'hp probook 440 g8',
    'hp probook 450 g8',
})
_MAIN_SIZE = 32 << 20
_REGION_SIZE = 16 << 20
_PRE_FV = 0x03B000
_NV_START = 0x88A000
_NV_END = 0x90A000
_BIOS_COMPONENT = UUID('8283a04a-b723-4b1a-b988-0ecee0052c7c').bytes_le
_RESOURCE_PAIR = _HP_T70_RESOURCE + _BIOS_COMPONENT
_NV_FS = UUID('fff12b8d-7696-4c8b-a985-2747075b4f50').bytes_le
_NV_STORE = UUID('aaf32c78-947b-439a-a180-2e144ec37792').bytes_le
_CODE_FS = UUID('8c8ce578-8a3d-4f1c-9935-896185c32dd3').bytes_le
# Only the reviewed 16 MiB geometry, not a search for a generic reset vector.
_VOLUMES = (
    (0x03B000, 0x011000, UUID('372b56df-cc9f-4817-ab97-0a10a92ceaa5').bytes_le),
    (0x04D000, 0x83D000, UUID('5473c07a-3dcb-4dca-bd6f-1e9689e7349a').bytes_le),
    (_NV_START, _NV_END - _NV_START, _NV_FS),
    (0x915000, 0x090000, _CODE_FS), (0xA46000, 0x047000, _CODE_FS),
    (0xA8D000, 0x08F000, _CODE_FS), (0xB1C000, 0x007000, _CODE_FS),
    (0xB23000, 0x161000, _CODE_FS), (0xC8F000, 0x090000, _CODE_FS),
    (0xDC0000, 0x047000, _CODE_FS), (0xE07000, 0x08F000, _CODE_FS),
    (0xE96000, 0x007000, _CODE_FS), (0xE9D000, 0x161000, _CODE_FS),
    (0xFFE000, 0x002000, _CODE_FS),
)
# Official HPIA entry common to the 430/440/450 G8 T70 boards. This permits local
# use without another catalog request. Authenticode is still mandatory.
_KNOWN_EXE = 'f5d5baf76ca291270da597c984e80defd6276b0e154115699e29d6db55f5fa21'
_KNOWN_T70 = 'da8ceba0c11ab8a871620a07b5fcc9c779342b6efdf35e779d2b0f62a44bf7d5'


def _require(ok, message):
    if not ok:
        raise T70Error(message)


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _version(value):
    _require(re.fullmatch(r'\d{2}\.\d{2}\.\d{2}', value or ''), 'Invalid T70 version.')
    return tuple(int(field) for field in value.split('.'))


def is_target(path):
    """Route both the main chip and the recovery chip to the strict checker."""
    path = Path(path)
    if path.stat().st_size > 128 << 20:
        return False
    data = path.read_bytes()
    return _HP_T70_RESOURCE in data or any(m[1] == b'T70' for m in _HP_RECORD.finditer(data))


def _check_region(region):
    _require(len(region) == _REGION_SIZE, 'Expected a 16 MiB HP T70 BIOS region.')
    records = list(_HP_RECORD.finditer(region))
    _require([m.start() for m in records] == [0x4C230, 0x90A230, 0xC84230]
             and all(m[1] == b'T70' for m in records), 'Wrong or inconsistent HP ROM records.')
    rom = hp_rom_identity(region)
    _require(rom and rom[0] == 'T70' and rom[1], 'T70 firmware bank versions disagree.')
    for start, end in ((0xB23000, 0xC84000), (0xE9D000, 0xFFE000)):
        _require(region.count(_RESOURCE_PAIR, start, end) == 1, 'HP T70 UEFI resource mismatch.')
    _require(region.count(_HP_T70_RESOURCE) == 2, 'Ambiguous T70 UEFI resource.')
    offsets = [i for i in range(0, len(region), 4096) if region[i+40:i+44] == b'_FVH']
    _require(offsets == [row[0] for row in _VOLUMES], 'Unexpected T70 firmware volume layout.')
    for start, size, guid in _VOLUMES:
        header = region[start:start+72]
        blocks, block_size, terminator = struct.unpack_from('<IIQ', header, 56)
        _require(header[16:32] == guid and struct.unpack_from('<Q', header, 32)[0] == size
                 and header[48:50] == b'\x48\0' and header[55] == 2
                 and block_size == 4096 and blocks * block_size == size and not terminator
                 and sum(struct.unpack('<36H', header)) % 65536 == 0,
                 f'Invalid HP firmware volume at {start:#x}.')
    store = region[_NV_START+72:_NV_START+100]
    _require(store[:16] == _NV_STORE and struct.unpack_from('<I', store, 16)[0] == 0x3DFB8
             and store[20:22] == b'\x5a\xfe', 'Unsupported HP variable store.')
    return rom[1]


def _check_main(data):
    _require(len(data) == _MAIN_SIZE and data[16:20] == b'\x5a\xa5\xf0\x0f',
             'Select the original 32 MiB HP T70 main SPI backup, not the EC/recovery chip.')
    table = ((struct.unpack_from('<I', data, 20)[0] >> 16) & 255) * 16
    _require(table == 0x40 and struct.unpack_from('<16I', data, table) ==
             (0, 0x1FFF1000, 0x0FFF0001) + (0x7fff,) * 13,
             'The SPI descriptor is not the reviewed T70 BIOS/ME layout.')
    return _check_region(data[-_REGION_SIZE:])


def _check_member(member, expected_version):
    """Validate every HP component boundary; never treat ME, EC or PD as BIOS."""
    _require(len(member) >= 512, 'Truncated HP package member.')
    count = struct.unpack_from('<I', member)[0]
    _require(1 <= count <= 32 and not any(member[4:512]), 'Unknown HP component directory.')
    pos = 512
    seen = set()
    bios = None
    for _ in range(count):
        _require(pos + 32 <= len(member), 'Truncated HP component header.')
        guid, header, flags, size, version = struct.unpack_from('<16sIIII', member, pos)
        _require(guid not in seen and guid != bytes(16) and header == 0x120 and not flags
                 and header < size <= len(member) - pos, 'Invalid HP component boundary.')
        seen.add(guid)
        if guid == _BIOS_COMPONENT:
            _require(size - header == _REGION_SIZE and
                     version.to_bytes(4, 'big') == bytes((*_version(expected_version), 0)),
                     'HP BIOS component size or catalog version mismatch.')
            bios = member[pos+header:pos+size]
        pos += size
    _require(pos == len(member) and bios is not None, 'Incomplete or non-T70 HP package.')
    _require(_check_region(bios) == expected_version, 'Wrong embedded HP BIOS version.')
    return bios


def _details(path):
    info = HPDMIExtractor.extract(str(path))
    fields = info['Details']
    _require(hp._model_key(fields.get('System Model')) in _MODELS and fields.get('Serial Number'),
             'An intact HP ProBook 430/440/450 G8 model and serial are required.')
    for name in fields:
        offset = int(str(info['Offsets'].get(name, '-1')), 0)
        length = info['Lengths'].get(name, 0)
        _require(isinstance(length, int) and length > 0 and _REGION_SIZE + _NV_START <= offset
                 and offset + length <= _REGION_SIZE + _NV_END,
                 'A device-specific field falls outside the preserved HP variable volume.')
    return fields


@dataclass(frozen=True)
class Review:
    backup: Path
    backup_hash: str
    original: str
    number: str
    version: str
    files: tuple
    candidate: Path
    candidate_hash: str
    model: str = 'HP T70'


def _verify_softpaq(path, identity, package):
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    size = path.stat().st_size
    if package is not None:
        _require(type(package) is hp.Package and package.size == size and package.digest == digest,
                 'The package changed after HP download.')
    if digest == _KNOWN_EXE and size == 114599440:
        number, version = 'sp173874', '01.25.01'
    else:
        # Also bind a manually chosen installer to a matching HP catalog entry.
        _, _, releases = hp.search(identity)
        rows = [p for p in releases if p.digest == digest and p.size == size]
        _require(len(rows) == 1, 'This file is not a verified SoftPaq for the loaded HP model.')
        number, version = rows[0].number, rows[0].version
    _version(version)
    hp._verify_publisher(path, 'HP')
    return number, version, digest


def prepare(backup, installer, workspace, package=None, log=print):
    """Check both manual and library SoftPaqs; unpack data only, never run the EXE."""
    backup = Path(backup).resolve(strict=True)
    installer = Path(installer).resolve(strict=True)
    _require(backup.stat().st_size == _MAIN_SIZE, 'A 32 MiB HP main backup is required.')
    old = backup.read_bytes()
    original = _check_main(old)
    details = _details(backup)
    identity = hp.from_dmi({'Brand': 'HP', 'Details': details})
    _require(installer.suffix.lower() == '.exe' and 0 < installer.stat().st_size <= hp.MAX_PACKAGE,
             'Choose an official HP SoftPaq executable.')
    job = Path(workspace) / 'hp-t70-review'
    job.mkdir()
    private = job / 'softpaq.exe'
    with installer.open('rb') as src, private.open('xb') as dest:
        shutil.copyfileobj(src, dest)
    number, version, digest = _verify_softpaq(private, identity, package)
    _require(_version(version) >= _version(original), 'An older HP BIOS cannot be used for this copy.')
    log(f'[INFO] HP {number.upper()} {version}: SHA-256 and HP publisher verified. Data extraction only.')
    unpacker = Path(__file__).resolve().parents[1] / 'R1_Universal_Extractor' / 'bin' / '7z.exe'
    _require(unpacker.is_file(), 'R1 archive reader missing. Reinstall the complete R1 package.')
    members = job / 'firmware'
    members.mkdir()
    result = subprocess.run(
        [str(unpacker), 'e', '-bd', '-aos', '-y', '-r', '-o' + str(members), str(private), 'T??_????????.bin'],
        cwd=job, timeout=90, capture_output=True, stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    _require(result.returncode == 0, 'Could not unpack HP firmware. No installer was run.')
    with private.open('rb') as stream:
        _require(hashlib.file_digest(stream, 'sha256').hexdigest() == digest, 'SoftPaq changed during extraction.')
    files = tuple(sorted(p for p in members.iterdir() if p.is_file()
                         and not p.is_symlink() and re.fullmatch(r'T\d\d_\d{8}\.bin', p.name, re.I)))
    expected = 'T70_' + version.replace('.', '') + '00.BIN'
    matched = [p for p in files if p.name.upper() == expected]
    _require(len(matched) == 1 and matched[0].stat().st_size <= 128 << 20,
             'No unique T70 member matching the HP release version.')
    candidate = matched[0]
    member = candidate.read_bytes()
    member_hash = _digest(member)
    if digest == _KNOWN_EXE:
        _require(member_hash == _KNOWN_T70, 'Extracted T70 data differs from the reviewed HP release.')
    _check_member(member, version)
    log(f'[INFO] T70 {original} to {version}: main SPI, both resource IDs and 14 firmware volumes checked.')
    return Review(backup, _digest(old), original, number, version, files, candidate, member_hash,
                  details.get('System Model', 'HP T70'))


def save_copy(review, selected, destination):
    """Write a clean BIOS-region replacement copy (preserves ME/FD only, no old DMI/NVRAM)."""
    target = Path(destination)
    _require(target.suffix.lower() == '.bin' and not target.exists(), 'Choose a new BIN filename.')
    candidate = Path(selected).resolve(strict=True)
    _require(candidate == review.candidate.resolve(strict=True), 'Only the verified T70 member is allowed.')
    old = review.backup.read_bytes()
    member = candidate.read_bytes()
    _require(_digest(old) == review.backup_hash and _digest(member) == review.candidate_hash,
             'The backup or HP member changed. Reopen HP RG Fix.')
    _require(_check_main(old) == review.original, 'Backup version changed.')
    _details(review.backup)
    firmware = _check_member(member, review.version)
    original = old[_REGION_SIZE:]
    _require((original[:_PRE_FV] == firmware[:_PRE_FV] or firmware[:_PRE_FV] == b'\xff' * _PRE_FV)
             and original[_PRE_FV:0x4C000] == firmware[_PRE_FV:0x4C000]
             and original[-0x2000:] == firmware[-0x2000:],
             'T70 prefix or boot block differs. Use HP recovery instead.')
    _require(all(original[pos:pos+72] == firmware[pos:pos+72] for pos, _, _ in _VOLUMES)
             and original[_NV_START:_NV_START+100] == firmware[_NV_START:_NV_START+100],
             'HP firmware or variable store layout has changed.')
    # Replace the entire 16 MiB BIOS region with the verified official firmware;
    # keep only Flash Descriptor + ME from the backup (no old DMI/NVRAM carried over).
    output = old[:_REGION_SIZE] + firmware
    _require(_check_main(output) == review.version, 'Output layout check failed.')
    created = False
    try:
        with target.open('xb') as stream:
            created = True
            stream.write(output)
        check = target.read_bytes()
        _require(check == output and check[:_REGION_SIZE] == old[:_REGION_SIZE]
                 and check[_REGION_SIZE:] == firmware,
                 'Output verification failed.')
        _require(_digest(review.backup.read_bytes()) == review.backup_hash, 'Source changed during export.')
    except Exception:
        if created:
            target.unlink(missing_ok=True)
        raise
    return {'sha256': _digest(output), 'size': len(output)}
