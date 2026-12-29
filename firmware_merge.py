"""Lossless two-file concatenation with a separate, versioned R1 split map."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET


ORDERS = {'append': ('primary', 'secondary'), 'prepend': ('secondary', 'primary')}
MAX_XML = 16 * 1024
CHUNK = 1024 * 1024
FIRMWARE_SUFFIXES = {'.bin', '.rom', '.fd', '.img', '.cap', '.ec', '.spi', '.bio',
                     '.bios', '.wph', '.dat', '.hex', '.dump'}


class Cancelled(Exception):
    """An operation was stopped before either output was published."""


def _name(value):
    # An XML entry is a label, never a directory or a path to read from.
    if (not value or value.endswith(('.', ' ')) or len(value.encode('utf-16-le')) > 510
            or re.search(r'[\x00-\x1f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]', value)
            or re.fullmatch(r'CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]',
                            value.split('.')[0].rstrip(), re.I)):
        raise ValueError('Invalid file name. Use a plain file name without a path.')
    return value


def _number(value):
    if not re.fullmatch(r'0|[1-9][0-9]{0,18}', value):
        raise ValueError('Invalid byte count in the XML record.')
    return int(value)


@dataclass(frozen=True)
class Part:
    role: str
    name: str
    offset: int
    size: int
    digest: str


@dataclass(frozen=True)
class MergeRecord:
    image: str
    mode: str
    parts: tuple[Part, Part]  # physical order in the merged file
    image_path: str | None = None  # Only version 1 lacks the saved output location.

    @property
    def total(self):
        return sum(part.size for part in self.parts)

    @property
    def by_role(self):
        return self.parts if self.mode == 'append' else self.parts[::-1]

    def _element(self):
        version = '1' if self.image_path is None else '2'
        root = ET.Element('R1Merge', version=version, image=self.image, mode=self.mode,
                          totalBytes=str(self.total))
        if self.image_path is not None:
            root.set('imagePath', self.image_path)
        for part in self.parts:
            ET.SubElement(root, 'Part', role=part.role, name=part.name,
                          offset=str(part.offset), size=str(part.size), sha256=part.digest)
        return root

    def checksum(self):
        # Protect the record against accidental edits, not the editable binary.
        # Digest the normalized fields, not indentation or XML attribute ordering.
        return sha256(ET.tostring(self._element(), encoding='utf-8')).hexdigest()

    def xml(self):
        root = self._element()
        if self.image_path is not None:
            root.set('recordSha256', self.checksum())
        ET.indent(root, space='  ')
        encoded = ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'
        if len(encoded) > MAX_XML:
            raise ValueError('Output path too long for the XML record. Choose a shorter path.')
        return encoded


def read_record(path):
    """Read only the small R1 format. Reject declarations, gaps and overlap."""
    path = Path(path)
    if path.suffix.lower() != '.xml' or not path.is_file():
        raise ValueError('Choose the XML record saved by R1 Merge.')
    with path.open('rb') as stream:
        raw = stream.read(MAX_XML + 1)
    if len(raw) > MAX_XML or b'<!' in raw or b'\x00' in raw:
        raise ValueError('Not a valid R1 merge record. Choose the original XML.')
    try:
        root = ET.fromstring(raw.decode('utf-8-sig'))
    except (UnicodeError, ET.ParseError) as exc:
        raise ValueError('Cannot read the merge XML. Choose the original record.') from exc
    version = root.get('version')
    fields = {'version', 'image', 'mode', 'totalBytes'}
    if version == '2':
        fields.update(('imagePath', 'recordSha256'))
    if (root.tag != 'R1Merge' or set(root.attrib) != fields
            or version not in ('1', '2') or root.get('mode') not in ORDERS
            or len(root) != 2 or (root.text or '').strip()):
        raise ValueError('Expected an R1 merge record with exactly two parts.')
    mode = root.get('mode')
    cursor = 0
    parts = []
    for node, role in zip(root, ORDERS[mode]):
        if (node.tag != 'Part' or node.get('role') != role or len(node)
                or set(node.attrib) != {'role', 'name', 'offset', 'size', 'sha256'}
                or (node.text or '').strip() or (node.tail or '').strip()
                or not re.fullmatch('[0-9a-f]{64}', node.get('sha256', ''))):
            raise ValueError('The XML part list is incomplete or in the wrong order.')
        size = _number(node.get('size'))
        if not size or _number(node.get('offset')) != cursor:
            raise ValueError('The XML boundaries are invalid. Parts must be consecutive.')
        parts.append(Part(role, _name(node.get('name')), cursor, size, node.get('sha256')))
        cursor += size
    if cursor != _number(root.get('totalBytes')):
        raise ValueError('The XML sizes do not add up to the recorded total.')
    name = _name(root.get('image'))
    if name.lower().endswith('.xml'):
        raise ValueError('The merged file cannot be an XML record.')
    record = MergeRecord(name, mode, tuple(parts), root.get('imagePath'))
    if version == '2':
        if root.get('recordSha256') != record.checksum():
            raise ValueError('The XML record changed or is damaged. Select the original merge XML.')
        if not any(p.is_absolute() and p.name == name for p in
                   (PureWindowsPath(record.image_path), PurePosixPath(record.image_path))):
            raise ValueError('The saved location does not match the merged file name.')
    return record


def _safe_auto_path(path):
    """Treat XML paths as untrusted hints. Never probe UNC, device or redirected paths."""
    if not path.is_absolute() or '..' in path.parts or path.suffix.lower() not in FIRMWARE_SUFFIXES:
        return False
    if os.name == 'nt':
        import ctypes
        if not re.fullmatch(r'[A-Za-z]:', path.drive):
            return False
        # Exclude mapped network drives before any file access. The user may
        # still select a network file explicitly through the file picker.
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            return False
    elif path.anchor != '/':
        return False
    try:
        current = Path(path.anchor)
        for component in path.parts[1:]:
            current = current / _name(component)
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return False
        return stat.S_ISREG(info.st_mode) and info.st_size > 0
    except (OSError, ValueError):
        return False


def find_recorded_image(xml, record):
    """Never guess by size, search folders, or use the original parts as input."""
    if record.image_path is None:
        candidate = Path(xml).absolute().with_name(record.image)
    else:
        candidate = Path(record.image_path)
    if _safe_auto_path(candidate):
        return candidate
    return None


def _stamp(info):
    if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
        raise ValueError('Choose a regular, non-empty file.')
    return info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino


def file_size(path):
    return _stamp(Path(path).stat())[0]


def check_split(image, xml):
    record = read_record(xml)
    size = file_size(image)
    if Path(image).suffix.lower() == '.xml' or os.path.samefile(image, xml):
        raise ValueError('Choose a merged binary and a separate XML record.')
    if size != record.total:
        raise ValueError(f'Size mismatch: XML expects {record.total:,} bytes; file has {size:,}.')
    return record


def merge_paths(output):
    output = Path(output)
    _name(output.name)
    if output.suffix.lower() == '.xml':
        raise ValueError('Choose a binary output name. The XML is saved separately.')
    return output, output.with_suffix('.xml')


def suggest_merge_path(primary):
    """Suggest a free pair beside Primary, independent of the physical merge order."""
    primary = Path(primary).absolute()
    stem = primary.stem
    for number in range(1, 10001):
        suffix = '_Merged.bin' if number == 1 else f'_Merged ({number}).bin'
        # Leave room for the suffix within the Windows filename limit.
        while len((stem + suffix).encode('utf-16-le')) > 510:
            stem = stem[:-1]
        binary, xml = merge_paths(primary.with_name(stem + suffix))
        if not os.path.lexists(binary) and not os.path.lexists(xml):
            return binary
    raise FileExistsError('No free merge name in the primary folder. Choose a different primary name.')


def _split_names(record):
    names = []
    for part in record.by_role:
        name = part.name
        # Do not turn untrusted XML attributes into executable output files.
        if Path(name).suffix.lower() not in FIRMWARE_SUFFIXES:
            name += '.bin'
        names.append(name)
    if names[0].casefold() == names[1].casefold():
        names = [f'{part.role.title()}_{name}' for part, name in zip(record.by_role, names)]
    for index, name in enumerate(names):
        if len(name.encode('utf-16-le')) > 510:
            names[index] = record.by_role[index].role.title() + '.bin'
    if names[0].casefold() == names[1].casefold():
        return 'Primary.bin', 'Secondary.bin'
    return tuple(names)


def _new_folder(base):
    for number in range(1, 10001):
        folder = base if number == 1 else base.with_name(f'{base.name} ({number})')
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        return folder
    raise FileExistsError('Choose a different folder for the split files.')


def _publish(source, destination):
    # os.rename never replaces a destination on Windows. A hard link gives
    # the same create-only guarantee on POSIX; the staging name is cleaned up.
    if os.name == 'nt':
        os.rename(source, destination)
    else:
        os.link(source, destination)


@dataclass
class PreparedPair:
    """Two private files awaiting a final GUI-thread decision. Never overwrite."""
    staging: TemporaryDirectory
    record: MergeRecord
    paths: tuple[Path, Path]
    split: bool = False
    changed: tuple[str, ...] = ()
    split_inputs: tuple[Path, Path, tuple] | None = None

    def discard(self):
        self.staging.cleanup()

    def commit(self, *, allow_edits=False):
        if self.changed and not allow_edits:
            raise ValueError('Confirm the edited image and its split boundaries first.')
        folder = None
        published = []
        try:
            destinations = self.paths
            if self.split:
                # An editor can still replace the image while the user is reviewing the prompt.
                image, xml, stamp = self.split_inputs
                if _stamp(image.stat()) != stamp or read_record(xml) != self.record:
                    raise ValueError('The merged file or XML changed. Reload the pair and try again.')
                for index, part in enumerate(self.record.by_role):
                    if file_size(Path(self.staging.name) / str(index)) != part.size:
                        raise ValueError('The prepared part size changed. Split cancelled.')
                folder = _new_folder(self.paths[0].parent)
                destinations = tuple(folder / p.name for p in self.paths)
            for index, destination in enumerate(destinations):
                source = Path(self.staging.name) / str(index)
                _publish(source, destination)
                published.append(destination)
            return destinations
        except OSError:
            for path in published:
                path.unlink(missing_ok=True)
            if folder is not None:
                try:
                    folder.rmdir()
                except OSError:
                    pass
            raise
        finally:
            self.discard()


@contextmanager
def _staging(parent):
    stage = TemporaryDirectory(dir=parent, prefix='.r1-pair-', ignore_cleanup_errors=True)
    try:
        yield stage
    except BaseException:
        stage.cleanup()
        raise


def _copy_part(reader, writer, size, start, total, progress, stopped):
    digest = sha256()
    remaining = size
    while remaining:
        if stopped():
            raise Cancelled()
        block = reader.read(min(CHUNK, remaining))
        if not block:
            raise ValueError('The input was truncated. Select the files again.')
        writer.write(block)
        digest.update(block)
        remaining -= len(block)
        if progress:
            progress((start + size - remaining) * 100 // total)
    return digest.hexdigest()


def _check_source(stream, path, expected):
    if (stream.read(1) or _stamp(os.fstat(stream.fileno())) != expected
            or _stamp(path.stat()) != expected):
        raise ValueError('An input changed while being read. Select the files again.')


def prepare_merge(primary, secondary, output, mode='append', *, progress=None, stopped=lambda: False):
    """Stage exactly the original bytes, without padding or an embedded header."""
    if mode not in ORDERS:
        raise ValueError('Choose Append or Prepend.')
    paths = merge_paths(output)
    if any(os.path.lexists(p) for p in paths):
        raise FileExistsError('The output or its XML already exists. Choose a new name.')
    inputs = {'primary': Path(primary), 'secondary': Path(secondary)}
    stamps = {role: _stamp(path.stat()) for role, path in inputs.items()}
    total = sum(info[0] for info in stamps.values())
    with _staging(paths[0].parent) as stage:
        entries = []
        with (Path(stage.name) / '0').open('xb') as writer:
            for role in ORDERS[mode]:
                path = inputs[role]
                label = _name(path.name)
                size = stamps[role][0]
                offset = writer.tell()
                with path.open('rb') as reader:
                    digest = _copy_part(reader, writer, size, offset, total, progress, stopped)
                    _check_source(reader, path, stamps[role])
                entries.append(Part(role, label, offset, size, digest))
        if stopped():
            raise Cancelled()
        record = MergeRecord(paths[0].name, mode, tuple(entries), str(paths[0].absolute()))
        (Path(stage.name) / '1').write_bytes(record.xml())
        return PreparedPair(stage, record, paths)


def prepare_split(image, xml, destination, *, expected=None, progress=None, stopped=lambda: False):
    """Use the current merged data, not the pre-edit contents or the old inputs."""
    image = Path(image)
    stamp = _stamp(image.stat())
    record = check_split(image, xml)
    if expected is not None and record != expected:
        raise ValueError('The XML changed after preview. Check the files again.')
    folder = Path(destination) / (_name(image.stem) + '_split')
    outputs = tuple(folder / name for name in _split_names(record))
    with _staging(folder.parent) as stage:
        changed = []
        with image.open('rb') as reader:
            for part in record.parts:
                slot = '0' if part.role == 'primary' else '1'
                with (Path(stage.name) / slot).open('xb') as writer:
                    digest = _copy_part(reader, writer, part.size, part.offset,
                                        record.total, progress, stopped)
                if digest != part.digest:
                    changed.append(part.role)
            _check_source(reader, image, stamp)
        if stopped():
            raise Cancelled()
        return PreparedPair(stage, record, outputs, split=True, changed=tuple(changed),
                            split_inputs=(image, Path(xml), stamp))
