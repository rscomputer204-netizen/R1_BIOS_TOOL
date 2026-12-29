"""Offline packaging checks for the frozen R1 Boot Logo galleries.

Only the publisher needs Pillow. Copy the wheel's recorded runtime files (not
site-packages or a development venv) and test the files from the finished ZIP.
"""
from __future__ import annotations

import base64
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile


class PackagingError(RuntimeError):
    """Nothing is ready to publish when a dependency check fails."""


_GALLERIES = ('hp', 'lenovo', 'dell', 'asus', 'acer', 'surface')
_LOGO_FILES = (
    'main.py', 'hp_logo_images.py', 'hp_logo_preview.py', 'firmware_logo_core.py',
    'surface_identity.py', 'spi_identity.py', 'dmi_extractor.py', 'hp_dmi_extractor.py',
    *(f'{brand}_logo_scanner.py' for brand in _GALLERIES),
)
_REQUIRED = (
    'PIL/__init__.py', 'PIL/Image.py', 'PIL/ImageOps.py', 'PIL/ImageFile.py',
    'PIL/BmpImagePlugin.py', 'PIL/PngImagePlugin.py', 'PIL/JpegImagePlugin.py',
    'PIL/GifImagePlugin.py', 'PIL/WebPImagePlugin.py', 'PIL/PcxImagePlugin.py',
    'PIL/IcoImagePlugin.py',
)
_ARCH = {0x8664: 'win_amd64', 0x014C: 'win32', 0xAA64: 'win_arm64'}


def _require(ok, message):
    if not ok:
        raise PackagingError(message)


def _pe_arch(path):
    """Read the machine field without loading a DLL into the publisher."""
    with path.open('rb') as binary:
        head = binary.read(64)
        _require(len(head) == 64 and head[:2] == b'MZ', f'Invalid Windows binary: {path.name}')
        binary.seek(struct.unpack_from('<I', head, 60)[0])
        pe = binary.read(6)
    _require(len(pe) == 6 and pe[:4] == b'PE\0\0', f'Missing PE header: {path.name}')
    arch = _ARCH.get(struct.unpack_from('<H', pe, 4)[0])
    _require(arch, f'Unsupported Windows architecture: {path.name}')
    return arch


def target_runtime(dist):
    dist = Path(dist)
    app = dist / 'R1_BIOS_TOOL.exe'
    runtime = dist / '_internal'
    _require(app.is_file() and runtime.is_dir(), 'Build the R1 Windows onedir application before pushing.')
    libraries = [p for p in runtime.glob('python*.dll') if re.fullmatch(r'python3\d+t?\.dll', p.name, re.I)]
    _require(len(libraries) == 1, 'Expected a single versioned Python DLL in the client build.')
    python = libraries[0]
    arch = _pe_arch(python)
    _require(arch == _pe_arch(app), 'The application EXE and Python DLL have different architectures.')
    return 'cp' + python.stem.lower()[6:], arch


def _runtime_file(record):
    # Ignore unrelated packages, caches, direct_url.json and all outside-wheel paths.
    parts = PurePosixPath(str(record).replace('\\', '/')).parts
    if len(parts) < 2 or any(part in ('..', '/', '__pycache__') or ':' in part for part in parts):
        return None
    if parts[0] == 'PIL':
        if record.suffix.lower() not in ('.py', '.pyd', '.dll', '.json', '.txt', '.dat', '.icc', '.icm'):
            return None
    elif parts[0].lower() in ('pillow.libs', 'pil.libs'):
        if record.suffix.lower() != '.dll' and not parts[-1].startswith('.load-order'):
            return None
    elif re.fullmatch(r'pillow-[A-Za-z0-9_.+!-]+\.dist-info', parts[0], re.I):
        if parts[1] not in ('licenses', 'LICENSE', 'LICENSE.txt', 'METADATA', 'WHEEL'):
            return None
    else:
        return None
    return '/'.join(parts)


def _verify_native(name, path, abi, arch):
    _require(_pe_arch(path) == arch, f'Wrong architecture for {name}. Expected {arch}.')
    if name.lower().endswith('.pyd'):
        tag = re.search(r'\.(cp\d+t?)-(win[_a-z0-9]+)\.pyd$', name, re.I)
        _require(tag and tag.groups() == (abi, arch),
                 f'Pillow binary {name} is not built for {abi}-{arch}. Use a matching Windows Pillow wheel.')


def stage_pillow(payload, dist):
    """Install the matching Windows wheel once, under PyInstaller's import root."""
    payload = Path(payload)
    abi, arch = target_runtime(dist)
    try:
        wheel = metadata.distribution('Pillow')
    except metadata.PackageNotFoundError as exc:
        raise PackagingError(f'Pillow missing on build PC. Use the {abi}-{arch} Python with Pillow installed.') from exc
    records = wheel.files
    _require(records, 'Pillow has no wheel file list. Reinstall a matching official Windows wheel.')
    source = Path(wheel.locate_file('')).resolve()
    destination = payload / '_internal'
    _require(not (destination / 'PIL').exists() and not (payload / 'PIL').exists(),
             'Unexpected pre-existing PIL folder in fresh staging area.')
    hashes = {}
    for entry in records:
        name = _runtime_file(entry)
        if not name:
            continue
        path = Path(wheel.locate_file(entry)).resolve()
        _require(path.is_relative_to(source) and path.is_file(), f'Missing or invalid Pillow file: {name}')
        checksum = entry.hash
        _require(checksum and checksum.mode == 'sha256', f'No SHA-256 wheel record for {name}.')
        data = path.read_bytes()
        sha = hashlib.sha256(data)
        record_hash = base64.urlsafe_b64encode(sha.digest()).rstrip(b'=').decode('ascii')
        _require(record_hash == checksum.value, f'Pillow file differs from its installed wheel: {name}')
        if path.suffix.lower() in ('.pyd', '.dll'):
            _verify_native(name, path, abi, arch)
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as output:
            output.write(data)
        hashes[name] = sha.hexdigest()
    required = [*_REQUIRED, f'PIL/_imaging.{abi}-{arch}.pyd', f'PIL/_webp.{abi}-{arch}.pyd']
    missing = sorted(set(required) - hashes.keys())
    _require(not missing, 'Pillow wheel is incomplete: ' + ', '.join(missing))
    return {'version': wheel.version, 'abi': abi, 'platform': arch, 'hashes': hashes}


# This probe is only written in an isolated, disposable copy of the client. It is
# never placed in the shipping payload. The actual frozen interpreter and Qt
# libraries, not the publisher's Python installation, must load the galleries.
_PROBE = r"""
import sys
import os
import io
import json
import traceback
from pathlib import Path

home = Path(sys.executable).resolve().parent
result = home / 'r1-logo-check.json'
try:
    if not getattr(sys, 'frozen', False) or Path(sys._MEIPASS).resolve() != home / '_internal':
        raise RuntimeError('Expected the packaged Windows runtime')
    if any('site-packages' in str(path).lower() for path in sys.path):
        raise RuntimeError('Unexpected development site-packages')
    from PIL import Image, ImageOps, _imaging, _webp
    import PIL
    import hp_logo_images as art
    import hp_logo_preview as preview
    from PySide6.QtWidgets import QApplication

    for mod in (PIL, Image, ImageOps, _imaging, _webp):
        if not Path(mod.__file__).resolve().is_relative_to(home / '_internal' / 'PIL'):
            raise RuntimeError('Pillow loaded from outside the update: ' + mod.__name__)
    # Do not let an older frozen module mask a missing update dependency.
    import dmi_extractor
    import spi_identity
    for mod in (dmi_extractor, spi_identity):
        if Path(mod.__file__).resolve() != home / (mod.__name__ + '.py'):
            raise RuntimeError('Expected the staged client module: ' + mod.__name__)
    for mod in (art, preview):
        if not Path(mod.__file__).resolve().is_relative_to(home):
            raise RuntimeError('Gallery loaded outside the update: ' + mod.__name__)
    original = Image.new('RGB', (32, 32), (26, 140, 222))
    formats = ('BMP', 'PNG', 'JPEG', 'GIF', 'WEBP', 'PCX', 'ICO')
    for fmt in formats:
        stream = io.BytesIO()
        original.save(stream, format=fmt)
        with Image.open(io.BytesIO(stream.getvalue()), formats=[fmt]) as loaded:
            loaded.load()
            if loaded.format != fmt or loaded.size != original.size:
                raise RuntimeError('Image round-trip failed: ' + fmt)
        if fmt == 'BMP':
            source = stream.getvalue()
    reader = art.ImageReader(lambda: None, set())
    images = list(reader.read(source))
    if len(images) != 1 or images[0][2].format != 'BMP':
        raise RuntimeError('Boot Logo image reader failed')
    picture = home / 'probe.png'
    ImageOps.mirror(original).save(picture)
    fitted = art.fit_replacement(picture, images[0][2])
    exported = home / 'probe.bmp'
    art.export_picture(fitted, exported, match_bitmap=True)
    with Image.open(exported) as check:
        check.load()
        if check.format != 'BMP' or check.size != original.size:
            raise RuntimeError('Boot Logo auto-fit/export failed')
    app = QApplication.instance() or QApplication([])
    galleries = []
    for name in ('HP', 'Lenovo', 'Dell', 'ASUS', 'Acer', 'Surface'):
        dialog = getattr(preview, name + 'LogoPreview')()
        if dialog.brand != name:
            raise RuntimeError('Wrong gallery: ' + name)
        dialog.close()
        dialog.deleteLater()
        galleries.append(name)
    result.write_text(json.dumps({'version': PIL.__version__, 'formats': formats, 'galleries': galleries}), encoding='utf-8')
except BaseException:
    result.write_text(json.dumps({'error': traceback.format_exc()[-1600:]}), encoding='utf-8')
"""


def _verify_archive(bundle, dist, expected):
    """Validate the finished update, not just the source wheel or build folder."""
    damaged = bundle.testzip()
    _require(damaged is None, f'ZIP integrity check failed: {damaged}')
    files = [entry.filename for entry in bundle.infolist() if not entry.is_dir()]
    _require(len(files) == len({name.casefold() for name in files}), 'Duplicate Windows file in update.')
    manifest = json.loads(bundle.read('manifest.json'))
    payload_files = sorted(name[8:] for name in files if name.startswith('payload/'))
    _require(manifest.get('files') == payload_files, 'Update manifest does not match the ZIP payload.')
    _require(manifest.get('pillow') == expected, 'Pillow metadata missing or changed in update.')
    for name in ('version.txt', 'payload/version.txt'):
        _require(bundle.read(name).decode('utf-8').strip() == manifest['version'], 'Inconsistent update versions.')
    for name in (*_LOGO_FILES, 'R1_BIOS_TOOL.exe'):
        _require(name in payload_files, f'Missing client module: {name}')
    for name, digest in expected['hashes'].items():
        member = '_internal/' + name
        _require(member in payload_files, f'Pillow missing in update: {name}')
        actual = hashlib.sha256(bundle.read('payload/' + member)).hexdigest()
        _require(actual == digest, f'Pillow integrity check failed: {name}')
    executable = (dist / 'R1_BIOS_TOOL.exe').read_bytes()
    _require(bundle.read('payload/R1_BIOS_TOOL.exe') == executable, 'Client executable changed during packaging.')


def _copy_runtime(runtime, destination):
    """Simulate a client with the core PyInstaller/Qt runtime but no installed PIL."""
    destination.mkdir()
    for pattern in ('base_library.zip', '*.dll', '*.pyd'):
        for item in runtime.glob(pattern):
            shutil.copy2(item, destination / item.name)
    shutil.copytree(runtime / 'shiboken6', destination / 'shiboken6')
    qt = destination / 'PySide6'
    qt.mkdir()
    for pattern in ('*.py', 'pyside6*.dll', 'Qt6Core.dll', 'Qt6Gui.dll', 'Qt6Widgets.dll',
                    'QtCore*.pyd', 'QtGui*.pyd', 'QtWidgets*.pyd', 'plugins/platforms/qoffscreen.dll'):
        for item in (runtime / 'PySide6').glob(pattern):
            target = qt / item.relative_to(runtime / 'PySide6')
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
    _require((qt / 'plugins/platforms/qoffscreen.dll').is_file(), 'Missing Qt offscreen platform for logo check.')


def _run_probe(home, version):
    # No developer Python, virtual environment or Qt plugin paths can satisfy an import.
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(('PYTHON', 'QT_', '_PYI', '_R1_', 'VIRTUAL_ENV', '_MEI'))}
    windows = Path(os.environ['SystemRoot'])
    env.update(PATH=os.pathsep.join((str(windows / 'System32'), str(windows))),
               TEMP=str(home), TMP=str(home), QT_QPA_PLATFORM='offscreen', PYINSTALLER_RESET_ENVIRONMENT='1')
    (home / 'main.py').write_text(_PROBE, encoding='utf-8')
    try:
        run = subprocess.run(
            [str(home / 'R1_BIOS_TOOL.exe')], cwd=home, env=env, timeout=45,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise PackagingError('Frozen Boot Logo test timed out. No update was published.') from exc
    result = home / 'r1-logo-check.json'
    _require(run.returncode == 0 and result.is_file(), f'Frozen Boot Logo check did not finish (exit {run.returncode}).')
    report = json.loads(result.read_text(encoding='utf-8'))
    if 'error' in report:
        raise PackagingError('Frozen Boot Logo check failed:\n' + report['error'])
    _require(report['version'] == version, 'Frozen app loaded a different Pillow version.')
    _require([name.lower() for name in report['galleries']] == list(_GALLERIES), 'Missing logo gallery.')
    _require(set(report['formats']) == {'BMP', 'PNG', 'JPEG', 'GIF', 'WEBP', 'PCX', 'ICO'}, 'Missing image codec.')
    return report


def verify_update(archive, dist, expected):
    """Check the ZIP and exercise the frozen client before changing any release files."""
    dist = Path(dist).resolve()
    with zipfile.ZipFile(archive) as bundle:
        _verify_archive(bundle, dist, expected)
        with tempfile.TemporaryDirectory(prefix='r1-check-', dir=Path(archive).resolve().parent) as scratch:
            home = Path(scratch)
            _copy_runtime(dist / '_internal', home / '_internal')
            # Only the known gallery scripts, the checked EXE and staged wheel are loaded.
            # The normal application entrypoint is replaced ONLY in this temporary copy.
            for name in ('R1_BIOS_TOOL.exe', *_LOGO_FILES):
                if name != 'main.py':
                    (home / name).write_bytes(bundle.read('payload/' + name))
            for name in expected['hashes']:
                target = home / '_internal' / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(bundle.read('payload/_internal/' + name))
            return _run_probe(home, expected['version'])
