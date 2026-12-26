"""Bounded offline Surface service: restore reviewed code or rebuild only CSME.

All inputs are snapshots. No generic repair fallback, hardware access, in-place
writes, variable-store transplantation or changes to the vendor configuration.
"""
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import os
import struct
import subprocess

from path_utils import get_app_root, get_resource_path
from surface_identity import identify


class RepairError(ValueError):
    """A precondition was not met. Nothing should be offered for export."""


SIZE = 16 << 20
PROFILE_HASH = '7bd6b75a24dace1635370ea1a0ad028ef5f684164b31775a1ffeba229cbfafae'
ME = 'me'
RG = 'rg'


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _require(ok, message):
    if not ok:
        raise RepairError(message)


@lru_cache(maxsize=1)
def _manifest():
    location = Path(get_resource_path('assets/surface_repair.json'))
    message = 'Surface reference data is missing or changed. Reinstall the matching application assets.'
    try:
        raw = location.read_bytes().replace(b'\r\n', b'\n')
    except OSError as exc:
        raise RepairError(message) from exc
    _require(_digest(raw) == PROFILE_HASH, message)
    return json.loads(raw)


def _profile(data, info):
    _require(len(data) == SIZE and info and info.model, 'A complete, identified 16 MiB Surface backup is required.')
    fingerprint = _digest(data[:4096])
    for profile in _manifest()['profiles']:
        if profile['model'] != info.model or profile['descriptor'] != fingerprint:
            continue
        if info.sku and info.sku != profile['sku']:
            continue
        # A model name alone never authorizes a write. Check the actual descriptor
        # as well as the pin before interpreting the reviewed region boundaries.
        _require(data[16:20] == b'\x5a\xa5\xf0\x0f', 'Missing Intel flash descriptor.')
        table = ((int.from_bytes(data[20:24], 'little') >> 16) & 255) * 16
        bios, engine = struct.unpack_from('<II', data, table + 4)
        def limits(entry):
            return ((entry & 0x7fff) << 12, (((entry >> 16) & 0x7fff) + 1) << 12)
        _require(limits(bios) == (profile['bios_start'], SIZE)
                 and limits(engine) == (profile['me_start'], profile['bios_start']),
                 'The flash map does not match this Surface profile.')
        return profile
    raise RepairError('This Surface board or firmware layout has not been qualified. No generic fallback.')


def available(data, info):
    """Fast, conservative sidebar eligibility; full validation is always repeated."""
    try:
        _profile(data, info)
    except RepairError:
        return False
    return True


@dataclass(frozen=True)
class Review:
    mode: str
    model: str
    heading: str
    rows: tuple
    note: str
    source_hash: str
    reference_hash: str = ''
    buildable: bool = False
    needs_reference: bool = False


@dataclass(frozen=True)
class Candidate:
    review: Review
    image: bytes = field(repr=False)
    hash: str
    checks: str
    notes: str

    @property
    def filename(self):
        name = self.review.model.replace(' ', '-')
        action = 'ME-CLEAN' if self.review.mode == ME else 'RG-FIX'
        return f'{name}_{action}_{self.hash[:8]}.bin'

    def save(self, destination, original):
        """Export to a nonexistent file only, and read back what was written."""
        path = Path(destination)
        _require(path.suffix.lower() == '.bin' and ':' not in path.name,
                 'Choose a new binary filename ending in .bin.')
        _require(len(original) == SIZE and self.review.source_hash == _digest(original),
                 'The selected source has changed. Close and open the tool again.')
        _require(len(self.image) == SIZE and self.hash == _digest(self.image)
                 and self.hash != self.review.source_hash, 'No verified change is available.')
        # Exclusive create also rejects an existing symlink or another open backup.
        with path.open('xb+') as output:
            try:
                _require(output.write(self.image) == SIZE, 'Incomplete file write.')
                output.flush()
                os.fsync(output.fileno())
                output.seek(0)
                _require(_digest(output.read(SIZE + 1)) == self.hash, 'Read-back verification failed.')
            except BaseException:
                output.close()
                path.unlink(missing_ok=True)
                raise
        return path


def read_reference(path):
    path = Path(path)
    _require(path.is_file(), 'Select a local raw backup or BIOS region.')
    with path.open('rb') as handle:
        data = handle.read(SIZE + 1)
    _require(len(data) <= SIZE, 'The reference is too large. Use a raw image, not an installer.')
    return data


def _check_spans(data, profile):
    """Yield only reviewed immutable firmware volumes. No NVRAM or board records."""
    view = memoryview(data)
    for group in profile['blocks']:
        slots = []
        for start in group['starts']:
            stop = start + group['size']
            _require(0 <= start < stop <= len(view), 'Invalid code-volume boundary.')
            slots.append((start, stop, _digest(view[start:stop]) == group['hash']))
        yield slots


def _reference_region(reference, profile):
    if not reference:
        return None
    if len(reference) == SIZE:
        donor = _profile(reference, identify(reference))
        _require(donor == profile, 'The reference is for a different Surface model or board.')
        region = memoryview(reference)[profile['bios_start']:]
    else:
        region = memoryview(reference)
    _require(len(region) == SIZE - profile['bios_start'], 'Wrong reference size for this Surface.')
    _require(all(match for group in _check_spans(region, profile) for _, _, match in group),
             'Reference code does not match this reviewed firmware revision. Choose another backup.')
    return region


def _rg_changes(data, profile, reference):
    region = memoryview(data)[profile['bios_start']:]
    donor = _reference_region(reference, profile)
    changes = []
    total = 0
    missing = 0
    for slots in _check_spans(region, profile):
        total += len(slots)
        intact = next((region[a:b] for a, b, ok in slots if ok), None)
        for start, stop, ok in slots:
            if ok:
                continue
            replacement = intact
            if replacement is None and donor is not None:
                replacement = donor[start:stop]
            if replacement is None:
                missing += 1
                continue
            # A wholesale version difference is not a repair. Permit small
            # differences or blank erase blocks, never arbitrary donor code.
            suspect = 0
            for offset in range(0, stop - start, 4096):
                block = region[start + offset:start + offset + 4096]
                expected = replacement[offset:offset + len(block)]
                if block != expected and block != b'\xff' * len(block) and block != bytes(len(block)):
                    suspect += 1
            _require(suspect <= 8, 'Too many different sectors. This may be a different BIOS revision.')
            changes.append((profile['bios_start'] + start, replacement))
    _require(total > missing + len(changes), 'No matching code volume. This firmware revision is not supported.')
    return total, changes, missing


def _rg_review(data, info, profile, reference):
    total, changes, missing = _rg_changes(data, profile, reference)
    damaged = len(changes) + missing
    heading = 'Reviewed BIOS code matches'
    note = 'No copy needed. Only the listed code volumes were checked, not all BIOS data.'
    origin = 'Not required'
    if missing:
        heading = 'Matching reference needed'
        note = ('Choose a full backup or a raw BIOS region of this exact model and revision. '
                'Only code volumes matching the reference hashes can be used.')
        origin = 'No intact mirror for every mismatch'
    elif damaged:
        heading = 'Code restoration available'
        origin = 'Verified reference' if reference else 'Matching mirror in this backup'
        note = ('Only the mismatched code volumes will be restored. ME, NVRAM and device-specific '
                'records are preserved. This is not a firmware upgrade.')
    return Review(
        RG, info.model, heading,
        (('BIOS region', f"{(SIZE - profile['bios_start']) >> 20} MiB"),
         ('Matching volumes', f'{total - damaged} of {total}'),
         ('Mismatches', str(damaged)), ('Repair source', origin)),
        note, _digest(data), _digest(reference) if reference else '',
        buildable=bool(damaged and not missing), needs_reference=bool(missing),
    )


def _restore(data, review, profile, reference):
    total, changes, missing = _rg_changes(data, profile, reference)
    _require(changes and not missing, 'No complete restoration is possible.')
    output = bytearray(data)
    cursor = 0
    for start, part in changes:
        _require(start >= cursor and start + len(part) <= len(data), 'Invalid replacement range.')
        _require(output[cursor:start] == data[cursor:start], 'Data outside the code range changed.')
        output[start:start + len(part)] = part
        cursor = start + len(part)
    _require(output[cursor:] == data[cursor:], 'Data outside the code range changed.')
    result = bytes(output)
    count, remaining, missing = _rg_changes(result, profile, None)
    _require(count == total and not remaining and not missing, 'Restored code verification failed.')
    return Candidate(
        review, result, _digest(result),
        f'Restored {len(changes)} volume(s). All {total} code hashes now match.',
        'All other bytes match the original. Hardware boot has not been tested.',
    )


def _component(file, digest, limit, label, length=None):
    try:
        with file.open('rb') as handle:
            content = handle.read(limit + 1)
    except OSError as exc:
        raise RepairError(f'{label} unavailable. Restore the reviewed local tool and repository files.') from exc
    _require(0 < len(content) <= limit and (length is None or len(content) == length)
             and _digest(content) == digest, f'{label} did not match the reviewed file. Stopped.')
    return content


def _tool_files(tool):
    root = Path(get_app_root())
    folder = root / 'external' / 'FLASH System Tools' / tool['folder']
    # Do not run an arbitrary executable picked by name or copied from a donor.
    return (
        _component(folder / 'fit.exe', tool['engine'], 32 << 20, 'Intel FIT'),
        _component(folder / 'vsccommn.bin', tool['companion'], 1 << 20, 'FIT support data'),
        _component(root / tool['component'], tool['digest'], tool['length'],
                   'ME component', tool['length']),
    )


def _fpt(data, profile):
    start = profile['me_start']
    end = profile['bios_start']
    pos = data.find(b'$FPT', start, end)
    count = 11 if profile['branch'] == '11.8' else 8
    limit = pos + (count + 1) * 32
    _require(start <= pos and limit <= end and data.count(b'$FPT', start, end) == 1
             and pos % 4096 == (16 if count == 11 else 0)
             and data[pos + 8:pos + 11] == b'\x20\x10\x20'
             and int.from_bytes(data[pos + 4:pos + 8], 'little') == count
             and sum(data[pos:pos + 32]) % 256 == 0,
             'Missing or unexpected ME partition table. No repair attempted.')
    names = [data[i:i + 4].rstrip(b'\x00') for i in range(pos + 32, limit, 32)]
    _require(names.count(b'MFS') == 1, 'Unrecognized ME filesystem layout.')


def _analyze(path, profile):
    from R1_CSME_Analyzer.r1_csme_parser import R1CSMEAnalyzer
    result = R1CSMEAnalyzer(str(path)).parse()
    _require(result.get('is_valid_me') and not result.get('error')
             and result.get('sku_code') == 'CON_LP'
             and result.get('chipset') == profile['chipset'],
             'CSME could not be confirmed as the expected Consumer LP platform.')
    return result


def _validate_me_input(source, profile, tool):
    _fpt(source, profile)
    _, changes, missing = _rg_changes(source, profile, None)
    _require(not changes and not missing, 'BIOS code differs from this profile. Check Surface RG Fix first.')
    with TemporaryDirectory(prefix='r1-surface-') as tmp:
        path = Path(tmp) / 'backup.bin'
        path.write_bytes(source)
        meta = _analyze(path, profile)
    _require(meta['version'] == profile['version'],
             'ME version is not the reviewed source version. No downgrade or automatic fallback.')
    _require(meta['fs_state'] in ('Configured', 'Initialized', 'Unconfigured'),
             'Unable to determine the ME filesystem state.')
    _require(tuple(map(int, tool['target'].split('.'))) >= tuple(map(int, meta['version'].split('.')))
             and tool['target'].startswith(profile['branch'] + '.'), 'ME branch or version mismatch.')
    return meta


def _me_review(data, info, profile):
    tool = _manifest()['tools'][profile['branch']]
    _tool_files(tool)
    meta = _validate_me_input(data, profile, tool)
    state = meta['fs_state']
    source = 'Stock region' if tool['stock'] else 'Extracted component'
    note = ('This changes the ME version. Intel FIT will use the original configuration. '
            'The result is a separate test image, not a Microsoft update. No flashing.')
    if not info.sku:
        note = 'Family match only; confirm the hardware model. ' + note
    if state == 'Configured':
        note = 'ME already reports Configured. No rebuild needed.'
    return Review(
        ME, info.model, 'Review the ME version change' if state != 'Configured' else 'ME already configured',
        (('Current ME', f"{meta['version']}  ·  {state}"), ('Target ME', tool['target']),
         ('Platform', f"{profile['chipset']}  ·  Consumer LP"), ('Component', source),
         ('Intel FIT', tool['version'])), note, _digest(data), buildable=state != 'Configured',
    )


def _fit_environment(folder):
    # FIT ships its own Qt build. A PySide host (especially QT_QPA_PLATFORM=offscreen)
    # must not select a different plugin or supply any Python DLLs to the child.
    allowed = {
        'SYSTEMROOT', 'SYSTEMDRIVE', 'WINDIR', 'COMSPEC', 'PATHEXT',
        'PROGRAMDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)', 'PROGRAMW6432',
        'USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'USERNAME', 'USERDOMAIN',
        'HOMEDRIVE', 'HOMEPATH', 'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE', 'OS',
    }
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    windows = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    env.update({
        'PATH': os.pathsep.join((str(windows / 'System32'), str(windows))),
        'TEMP': str(folder), 'TMP': str(folder),
    })
    return env


def _run_fit(folder, args):
    try:
        result = subprocess.run(
            [str(folder / 'fit.exe'), *args, '-i', 'disable'],
            cwd=folder, env=_fit_environment(folder),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=45, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RepairError('Intel FIT timed out. No output offered.') from exc
    lines = [line.strip() for line in result.stdout.decode('utf-8', 'replace').splitlines()]
    _require(result.returncode == 0 and not any(s.lower().startswith(('error', 'fatal')) for s in lines),
             'Intel FIT did not complete successfully. No alternate engine will run.')
    return [line for line in lines if line.lower().startswith('warning')]


def _decompose(folder, stem, data, profile, tool):
    source = folder / f'{stem}.bin'
    source.write_bytes(data)
    _run_fit(folder, ['-f', source.name, '-save', f'{stem}.xml'])
    directory = folder / stem / 'Decomp'
    layout = folder / f'{stem}.xml'
    _require(directory.is_dir() and (directory / tool['part']).is_file() and layout.is_file()
             and 1 <= layout.stat().st_size <= 8 << 20, 'Incomplete Intel FIT decomposition.')
    _require((directory / 'BIOS Region.bin').read_bytes() == data[profile['bios_start']:],
             'Intel FIT did not reproduce the original BIOS region.')
    # Fit uses the input stem as a folder name. Only normalize that directory.
    xml = layout.read_bytes().replace(stem.encode() + b'\\', b'base\\')
    xml = xml.replace(stem.encode() + b'/', b'base/')
    other = {
        item.name: _digest(item.read_bytes())
        for item in directory.glob('*.bin')
        if item.name not in (tool['part'], 'CSE Region.bin')
    }
    return xml, other


def _warning_note(messages, baseline):
    warnings = []
    for line in messages:
        if 'FW version:' in line and 'FIT version:' in line:
            warnings.append('FIT and CSME versions differ.')
        elif line in baseline and 'Failsafe Boot Profile' in line:
            warnings.append('FIT reports a fallback boot profile.')
        elif line in baseline and 'OEM Signing is Disabled' in line:
            warnings.append('FIT already reported OEM signing disabled on this source.')
        else:
            raise RepairError('Unreviewed Intel FIT warning. No image will be offered.')
    return ' '.join(warnings + ['Not hardware-tested. Verify before use.'])


def _build_me(data, review, profile, progress):
    tool = _manifest()['tools'][profile['branch']]
    exe, companion, component = _tool_files(tool)
    start, end = profile['me_start'], profile['bios_start']
    with TemporaryDirectory(prefix='r1-surface-') as tmp:
        folder = Path(tmp)
        (folder / 'fit.exe').write_bytes(exe)
        (folder / 'vsccommn.bin').write_bytes(companion)
        donor = folder / 'component.bin'
        donor.write_bytes(component)
        meta = _analyze(donor, profile)
        _require(meta['version'] == tool['target'] and meta['fs_state'] == 'Unconfigured'
                 and meta['is_stock_rgn'] == tool['stock'], 'Unexpected ME component identity or state.')
        progress('Reading the original FIT configuration…')
        before = _decompose(folder, 'source', data, profile, tool)
        # See which warnings also occur with the unmodified factory configuration.
        baseline = _run_fit(folder, ['-f', 'source.xml', '-b', '-o', 'baseline.bin'])
        _require((folder / 'baseline.bin').stat().st_size == SIZE, 'The baseline FIT layout is incomplete.')
        progress('Rebuilding the ME region with Intel FIT…')
        (folder / 'source' / 'Decomp' / tool['part']).write_bytes(component)
        messages = _run_fit(folder, ['-f', 'source.xml', '-b', '-o', 'candidate.bin'])
        notes = _warning_note(messages, baseline)
        built_path = folder / 'candidate.bin'
        _require(built_path.stat().st_size == SIZE, 'Unexpected FIT image size.')
        built = built_path.read_bytes()
        _require(built[64:128] == data[64:128] and built[end:] == data[end:],
                 'FIT changed the flash map or BIOS region. No copy will be saved.')
        # Do not take the descriptor, BIOS, EC or any auxiliary region from FIT.
        result = data[:start] + built[start:end] + data[end:]
        _require(result != data and len(result) == SIZE and result[:start] == data[:start]
                 and result[end:] == data[end:], 'Unexpected change outside ME or unchanged output.')
        progress('Reopening the result and comparing configuration…')
        _fpt(result, profile)
        after = _decompose(folder, 'verify', result, profile, tool)
        _require(before == after, 'Configuration or auxiliary component mismatch. Save blocked.')
        verified = _analyze(folder / 'verify.bin', profile)
        _require(verified['fs_state'] == 'Configured' and verified['version'] == tool['target'],
                 'The rebuilt region did not pass the ME version and state checks.')
    checks = f"ME {tool['target']} · Configured. FIT settings and all bytes outside ME match."
    return Candidate(review, result, _digest(result), checks, notes)


def inspect_backup(data, mode, reference=None):
    _require(isinstance(data, bytes) and len(data) == SIZE, 'Choose a complete 16 MiB Surface backup.')
    _require(reference is None or (isinstance(reference, bytes) and 0 < len(reference) <= SIZE),
             'Empty or oversized reference.')
    info = identify(data)
    profile = _profile(data, info)
    if mode == RG:
        return _rg_review(data, info, profile, reference)
    _require(mode == ME and reference is None, 'Unknown Surface service operation.')
    return _me_review(data, info, profile)


def build_copy(data, review, reference=None, progress=lambda text: None):
    _require(isinstance(review, Review) and review.buildable, 'No repair is ready to build.')
    _require(inspect_backup(data, review.mode, reference) == review, 'Source or reference changed. Review again.')
    profile = _profile(data, identify(data))
    if review.mode == RG:
        progress('Restoring and checking matched code volumes…')
        candidate = _restore(data, review, profile, reference)
    else:
        candidate = _build_me(data, review, profile, progress)
    _require(_profile(candidate.image, identify(candidate.image)) == profile,
             'The result no longer matches the original Surface board.')
    return candidate
