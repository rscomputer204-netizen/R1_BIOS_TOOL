"""Capture completed GUI decompositions from one isolated Intel FIT working directory.

Only the launched tool's logs are read. A manual drop happens in a *different*
process, so R1 cannot know its input path at launch. Keep FIT's working files
live while its editor is open and publish a snapshot next to the logged backup.
"""

import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import threading
import time


_LOG_NAMES = ("fit.log", "fitc.log", "ftoolc.log", "ftool.log", "mfit.log")
_COMPONENTS = ("Decomp", "Decompose")
_BACKUPS = {".bin", ".rom", ".fd", ".bios", ".img", ".bio", ".cap", ".spi", ".ifwi", ".rgn", ".bak", ".dump"}
_SUPPORT = {
    "fitc.ini", "ftool.ini", "vsccommn.bin", "fitctmpl.xml", "ftooltmplc.xml",
    "newfiletmpl.xml", "pch_4m_newfiletmpl.xml", "default.xml",
    "bxt_emmc_8mb_bxtp.xml", "bxt_spi_8mb_bxtp.xml",
}
_LOAD = re.compile(r'^Loading\s+(?:file\s+)?(.+)$', re.I)
_LEGACY = re.compile(r'^-+\s*Decomposing:.*?---\s*"(.+)"\s*-+$', re.I)
_MODULAR = re.compile(r"^Start decompose '(.+)' image\.?$", re.I)
_MODULAR_DONE = re.compile(r"^Decompose '(.+)' image completed successfully\.?$", re.I)
_MAP = re.compile(r'^(?:Writing|Creating|Saving image) map file:?\s+(.+)$', re.I)
_FAILURE = re.compile(
    r'^(?:ERROR\b|Fatal\b|Unable to open file|Failed to decompose|Decompose .+ image failed|Loading defaults\b)',
    re.I,
)


def _plain(path):
    """Reject symlinks and Windows junctions, including redirected output subtrees."""
    info = path.lstat()
    return not (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400)


def _clean_path(value):
    value = value.strip()
    if value.endswith(('".', "'.")):
        value = value[:-1]
    if len(value) > 1 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1]
    return Path(value)


def _source(value, work, library):
    """Never infer the user's folder from just a basename, cwd, or the selected tool."""
    path = _clean_path(value)
    if (not path.is_absolute() or path.suffix.lower() not in _BACKUPS
            or path.anchor.startswith(('\\\\', '//')) or '..' in path.parts
            or path.stem in ('', '.', '..') or ':' in path.name):
        return None
    try:
        if not _plain(path) or not path.is_file():
            return None
        resolved = path.resolve(strict=True)
        if work in resolved.parents or library in resolved.parents:
            return None
        return resolved
    except (OSError, ValueError, RuntimeError):
        return None


def _decode(data):
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16', errors='ignore')
    if b'\x00' in data[:100]:
        return data.decode('utf-16-le', errors='ignore')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('mbcs' if os.name == 'nt' else 'cp1252', errors='replace')


class _Log:
    """Incremental reader. A FIT log can be replaced or truncated on a new load."""

    def __init__(self, path):
        self.path = path
        self.offset = 0
        self.tail = b''
        self.signature = None
        self.wide = False

    def read(self):
        path = self.path
        if not path.is_file() or not _plain(path):
            return []
        info = path.stat()
        signature = (info.st_ino, info.st_size, info.st_mtime_ns)
        if signature == self.signature:
            return []
        with path.open('rb') as stream:
            if self.signature and (info.st_ino != self.signature[0] or info.st_size <= self.offset):
                self.offset = 0
            if self.offset and self.tail:
                stream.seek(self.offset - len(self.tail))
                if stream.read(len(self.tail)) != self.tail:
                    self.offset = 0
            stream.seek(self.offset)
            data = stream.read(2 * 1024 * 1024)
            if self.offset == 0:
                self.wide = data.startswith(b'\xff\xfe') or b'\0' in data[:100]
            newline = b'\n\x00' if self.wide else b'\n'
            end = data.rfind(newline)
            if end == -1:
                return []
            consumed = end + len(newline)
            self.offset += consumed
            self.tail = data[max(0, consumed - 64):consumed]
            self.signature = signature if consumed == len(data) and self.offset == info.st_size else None
            return _decode(data[:consumed]).splitlines()


def _file_state(path):
    info = path.stat()
    return info.st_size, info.st_mtime_ns, info.st_ino


def _snapshot(folder):
    """Only walk this input's generated tree; never the application or a backup directory."""
    if not folder.is_dir() or not _plain(folder):
        return {}
    files = {}
    pending = [folder]
    while pending:
        directory = pending.pop()
        for item in directory.iterdir():
            if not _plain(item):
                raise OSError('A linked file or folder was found in the output.')
            if item.is_dir():
                pending.append(item)
            elif item.is_file():
                files[item.relative_to(folder)] = _file_state(item)
    return files


def _publish(source, directory, files):
    """Copy, verify and rename on the destination volume; never merge or overwrite."""
    staging = Path(tempfile.mkdtemp(dir=source.parent, prefix='.r1-decompile-'))
    try:
        for relative, expected in files.items():
            src = directory / relative
            if (not _plain(src) or src.resolve(strict=True) != src
                    or _file_state(src) != expected):
                raise OSError('Output changed during export.')
            target = staging / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
            if target.stat().st_size != expected[0] or _file_state(src) != expected:
                raise OSError('Output changed during export.')
        if _snapshot(directory) != files:
            raise OSError('Output changed during export.')
        if not source.is_file() or source.resolve(strict=True) != source:
            raise OSError('Backup is no longer available.')
        for number in range(1, 10001):
            suffix = '' if number == 1 else f' ({number})'
            destination = source.parent / (source.stem + suffix)
            if os.path.lexists(destination):
                continue
            try:
                # On Windows a rename fails if another session has claimed the name.
                staging.rename(destination)
            except FileExistsError:
                continue
            return destination
        raise OSError('Too many existing output folders.')
    finally:
        if staging.is_dir():
            shutil.rmtree(staging, ignore_errors=True)


def prepare_launch(executable):
    """Some FIT builds use cwd, others the EXE directory. Isolate both per launch."""
    work = Path(tempfile.mkdtemp(prefix='R1-FIT-')).resolve()
    try:
        for item in executable.parent.iterdir():
            if item != executable and item.name.casefold() not in _SUPPORT:
                continue
            if not _plain(item) or not item.is_file():
                raise OSError('Invalid FIT package file.')
            shutil.copyfile(item, work / item.name)
        if (executable.parent / 'Build').is_dir():
            (work / 'Build').mkdir()
        if not (work / executable.name).is_file():
            raise OSError('Selected FIT executable is missing.')
        return work / executable.name
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise



class DecompileSession:
    """One isolated FIT process. Its log must identify both the input and the result."""

    def __init__(self, executable, working_exe, notify):
        self.library = executable.parent.parent.resolve()
        self.work = working_exe.parent.resolve()
        self.notify = notify
        self.logs = [_Log(self.work / name) for name in _LOG_NAMES]
        self.active = None
        self.pending = {}
        self.saved = {}
        self._known = _snapshot(self.work)
        self._last_event = None
        self._observed = False
        self._failures = set()

    def _status(self, message, folder=None):
        event = (message, folder)
        if self._last_event != event:
            self._last_event = event
            self.notify(message, folder)

    def _begin(self, value, mode):
        self._observed = True
        self.active = None
        source = _source(value, self.work, self.library)
        if not source:
            self._status('No local backup path reported by FIT. Check the selected input.')
            return
        folder = self.work / source.stem
        if folder.name.casefold() in ('build', 'int') or Path(folder.name) in self._known:
            self._status('Backup name conflicts with a FIT resource. Use a different backup name.')
            return
        # A second drop with this basename supersedes an unfinished earlier one.
        self.pending.pop(folder, None)
        self.active = {
            'source': source,
            'folder': folder,
            'mode': mode,
            'map': None,
            'done': False,
            'failed': False,
            'snapshot': None,
            'stable_since': None,
            'deadline': None,
        }
        self._status(f'Waiting for FIT to finish: {source.name}')

    def _error(self, entry, message):
        entry['failed'] = True
        self.pending.pop(entry['folder'], None)
        self._failures.add(entry['folder'])
        if self.active is entry:
            self._status(message)

    def feed(self, line):
        """Consume a complete log line. Per-component MFIT successes are not final."""
        line = re.sub(r'^INFO\s*:\s*', '', line.strip(), flags=re.I)
        if not line:
            return
        modular = _MODULAR.fullmatch(line)
        if modular:
            self._begin(modular.group(1), 'mfit')
            return
        legacy = _LEGACY.fullmatch(line)
        if legacy:
            self._begin(legacy.group(1), 'fitc')
            return
        loaded = _LOAD.fullmatch(line)
        if loaded and not line.lower().startswith('loading defaults'):
            value = loaded.group(1)
            if _clean_path(value).suffix.lower() in _BACKUPS:
                self._begin(value, 'fitc' if line.lower().startswith('loading file "') else 'fit')
            elif 'xml' in value.lower() or _clean_path(value).is_absolute():
                self.active = None
                self._status('Waiting for a BIOS backup, not a configuration file.')
            return
        entry = self.active
        if not entry or entry['failed'] or entry.get('published'):
            return
        if _FAILURE.search(line):
            self._error(entry, 'FIT reported a decompile error. No output saved.')
            return
        mapped = _MAP.fullmatch(line)
        if mapped:
            name = _clean_path(mapped.group(1))
            folder = entry['folder']
            if not name.is_absolute():
                name = self.work / name
            allowed = (folder, *(folder / part for part in _COMPONENTS))
            if (name.parent not in allowed or name.suffix.casefold() != '.map'
                    or name.stem.casefold() != folder.name.casefold()):
                return
            entry['map'] = name
            if line.lower().startswith('writing map file') and entry['mode'] == 'fit':
                entry['done'] = True
        elif entry['mode'] == 'mfit':
            done = _MODULAR_DONE.fullmatch(line)
            if done and _clean_path(done.group(1)) == entry['source']:
                entry['done'] = True
        elif entry['mode'] == 'fitc' and re.fullmatch(r'-+\s*done\s*-+', line, re.I):
            entry['done'] = True
        if entry['done'] and entry['map'] and entry['deadline'] is None:
            entry['deadline'] = time.monotonic() + 12
            self.pending[entry['folder']] = entry

    def _export(self, entry, now):
        folder = entry['folder']
        files = _snapshot(folder)
        map_name = entry['map'].relative_to(folder)
        valid_map = files.get(map_name, (0,))[0] > 0
        components = [
            key for key, state in files.items()
            if state[0] and key.suffix.lower() in ('.bin', '.rom', '.rgn')
            and (len(key.parts) == 1 or key.parts[0].casefold() in ('decomp', 'decompose'))
        ]
        previous = self.saved.get(folder, {})
        fresh = valid_map and files[map_name] != previous.get(map_name)
        if not fresh or not components or not any(files[key] != previous.get(key) for key in components):
            if now > entry['deadline']:
                self._error(entry, 'No new, complete FIT output was found. No files copied.')
            return
        if files != entry['snapshot']:
            entry['snapshot'] = files
            entry['stable_since'] = now
            return
        if now - entry['stable_since'] < 0.65:
            return
        if self.active is entry:
            self._status(f'Saving beside {entry["source"].name}...')
        destination = _publish(entry['source'], folder, files)
        self.saved[folder] = files
        self._failures.discard(folder)
        entry['published'] = True
        self.pending.pop(folder, None)
        if self.active is entry:
            self._status('Saved beside the backup', destination)

    def poll(self):
        for log in self.logs:
            try:
                for line in log.read():
                    self.feed(line)
            except (OSError, ValueError):
                # A writer can temporarily hold an exclusive log handle.
                continue
        for entry in list(self.pending.values()):
            now = time.monotonic()
            try:
                self._export(entry, now)
            except (OSError, ValueError, RuntimeError):
                if now > entry['deadline']:
                    self._error(entry, f'Cannot save beside backup. FIT workspace: {self.work}')

    def _finish(self):
        """Keep unsaved work, manual projects and unexpected output for recovery."""
        if self.active and not self.active.get('published') and not self.active['failed']:
            self._status(f'Incomplete FIT output. Check the workspace: {self.work}')
        for folder, files in self.saved.items():
            if folder in self._failures or _snapshot(folder) != files:
                continue
            # An editor project saved in this workspace may reference live components.
            if any(p.suffix.lower() == '.xml' and Path(p.name) not in self._known
                   for p in self.work.iterdir()):
                return
            shutil.rmtree(folder)
        for relative, expected in self._known.items():
            path = self.work / relative
            if path.is_file() and _plain(path) and _file_state(path) == expected:
                path.unlink()
        build = self.work / 'Build'
        if build.is_dir() and _plain(build) and not any(build.iterdir()):
            build.rmdir()
        if any(p.name.casefold() not in _LOG_NAMES for p in self.work.iterdir()):
            if not self._observed:
                self._status(f'Input path not reported. Check the FIT workspace: {self.work}')
            return
        for log in self.logs:
            if log.path.is_file() and _plain(log.path):
                log.path.unlink()
        self.work.rmdir()
        if not self._observed:
            self._status('FIT closed without loading a backup.')

    def watch(self, process):
        """Run file I/O away from the Qt thread, including the final log flush on exit."""
        try:
            while process.poll() is None:
                self.poll()
                time.sleep(0.3)
            for _ in range(6):
                self.poll()
                time.sleep(0.25)
            self._finish()
        except (OSError, RuntimeError, ValueError):
            if not self.saved:
                self._status(f'Check the FIT workspace: {self.work}')

    def start(self, process):
        worker = threading.Thread(target=self.watch, args=(process,), name='FIT output', daemon=True)
        worker.start()
        return worker
