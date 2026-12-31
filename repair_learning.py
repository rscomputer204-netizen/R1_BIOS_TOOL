"""Local repair history and conservative, profile-specific candidate ranking."""
import atexit
from collections import deque
import contextvars
import functools
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import sys
import threading
import time
import uuid

from path_utils import get_app_root


_SCHEMA = """
CREATE TABLE IF NOT EXISTS repair_profiles (
    profile_key TEXT PRIMARY KEY, brand TEXT NOT NULL, me_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS brand_version ON repair_profiles(brand, me_version);
CREATE TABLE IF NOT EXISTS repair_migrations (name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, started_ms INTEGER, kind TEXT, profile_key TEXT,
    profile_json TEXT, components_json TEXT, result TEXT, method TEXT,
    verification TEXT, output_version TEXT, elapsed_ms INTEGER
);
CREATE TABLE IF NOT EXISTS repair_details (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    sample TEXT, valid_output INTEGER, conflict INTEGER, imported INTEGER
);
CREATE INDEX IF NOT EXISTS by_local_sample ON repair_details(sample);
CREATE TABLE IF NOT EXISTS local_fit_identity (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    digest TEXT NOT NULL, tool_stamp TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS repair_dates ON sessions(kind, started_ms DESC);
CREATE INDEX IF NOT EXISTS by_profile ON sessions(profile_key, kind);
CREATE TABLE IF NOT EXISTS attempts (
    session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,
    sequence INTEGER, stage TEXT, tool_id TEXT, tool_version TEXT,
    candidate INTEGER, score INTEGER, manual INTEGER, outcome TEXT,
    exit_code INTEGER, error_codes TEXT, component_id TEXT, elapsed_ms INTEGER,
    PRIMARY KEY(session_id, sequence)
);
CREATE TABLE IF NOT EXISTS learning_votes (
    profile TEXT, source TEXT, stage TEXT, tool TEXT, package TEXT,
    vote INTEGER, stamp INTEGER, PRIMARY KEY(profile, source, stage, tool, package)
);
CREATE INDEX IF NOT EXISTS recent_votes ON learning_votes(profile, stamp DESC);
CREATE INDEX IF NOT EXISTS by_tool ON attempts(tool_id, stage, outcome);
"""


def database_path():
    if getattr(sys, 'frozen', False) and os.getenv('LOCALAPPDATA'):
        return Path(os.environ['LOCALAPPDATA']) / 'R1 BIOS TOOL' / 'learning.sqlite3'
    return Path(get_app_root()) / 'TESTING_AREA' / 'learning.sqlite3'


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def _key(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:32]


def _store(path, batch):
    # Only the worker creates files or writes records.
    import sqlite3
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=0.05)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        db.executescript(_SCHEMA)
        with db:
            for item in batch:
                save_session(db, item)
    finally:
        db.close()


def save_session(db, item, imported=False):
    """Write one session inside the caller's transaction."""
    profile = _encode(item['profile'])
    db.execute('INSERT INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?,?)', (
        item['id'], item['started_ms'], item['kind'], _key(profile), profile,
        _encode(item['components']), item['result'], item['method'],
        item['verification'], item['output_version'], item['elapsed_ms']))
    db.executemany(
        'INSERT INTO learning_votes VALUES (?,?,?,?,?,?,?) '
        'ON CONFLICT(profile,source,stage,tool,package) DO UPDATE SET '
        'vote=excluded.vote, stamp=excluded.stamp WHERE excluded.stamp>=learning_votes.stamp',
        item.get('votes', ()))
    db.executemany('INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)', (
        (item['id'], index, event['stage'], event['tool_id'], event['tool_version'],
         event['candidate'], event['score'], event['manual'], event['outcome'],
         event['exit_code'], _encode(event['errors']), event['component_id'],
         event['elapsed_ms'])
        for index, event in enumerate(item['attempts'], 1)))
    if item['kind'] == 'repair':
        db.execute('INSERT OR IGNORE INTO repair_profiles VALUES (?,?,?)',
                   (_key(profile), brand_group(item['profile'].get('brand')),
                    item['profile'].get('version') or ''))
        stamps = item.get('tool_stamps', {})
        # Every local repair needs a file identity, even when FIT succeeded
        # on the first pass. A blank tool stamp never authorizes a retry skip.
        if item.get('digest') and not imported:
            tool_stamp = stamps.get('native_decompose') or ''
            if stamps.get('decompose') != tool_stamp:
                tool_stamp = ''
            db.execute('INSERT INTO local_fit_identity VALUES (?,?,?)',
                       (item['id'], item['digest'], tool_stamp))
        db.execute('INSERT INTO repair_details VALUES (?,?,?,?,?)', (
            item['id'], item.get('source'), int(bool(item.get('valid_output'))),
            int(bool(item.get('conflict'))), int(imported)))


class Recorder:
    """Bounded producer queue. A blocked disk can lose feedback, not block a repair."""
    def __init__(self, path=None, capacity=128):
        self.path = path
        self.pending = queue.Queue(maxsize=capacity)
        self.worker = None
        self.lock = threading.Lock()
        self.recent = deque(maxlen=64)
        self.dropped = 0
        self.last_error = None

    def submit(self, item):
        try:
            with self.lock:
                if not self.worker or not self.worker.is_alive():
                    self.worker = threading.Thread(target=self._run, name='R1-Learning', daemon=True)
                    self.worker.start()
                self.pending.put_nowait(item)
                if item.get('votes'):
                    self.recent.append(item['votes'])
        except Exception as exc:
            self.dropped += 1
            self.last_error = type(exc).__name__

    def _run(self):
        while True:
            batch = [self.pending.get()]
            while len(batch) < 16:
                try:
                    batch.append(self.pending.get_nowait())
                except queue.Empty:
                    break
            try:
                _store(self.path or database_path(), batch)
            except Exception as exc:
                self.dropped += len(batch)
                self.last_error = type(exc).__name__
            finally:
                for item in batch:
                    self.pending.task_done()

    def flush(self, timeout=0.3):
        # Shutdown / test use only. Never called from an analysis or repair.
        end = time.monotonic() + timeout
        while self.pending.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.005)
        return not self.pending.unfinished_tasks


_recorder = Recorder()
atexit.register(_recorder.flush)
_current = contextvars.ContextVar('r1_learning_session', default=None)
_FIELDS = ('family', 'version', 'fitc_ver', 'sku', 'chipset', 'stepping', 'type',
           'oem_config', 'pmc_version', 'pchc_version', 'phy_version', 'iom_version')
_VERSION = re.compile(r'(?<!\d)\d{1,5}(?:\.\d{1,6}){1,3}(?!\d)')
_CODE = re.compile(r'\berror(?:\s+code)?\s*[:#]?\s*(\d{1,6})\b', re.I)


def _safe(func):
    @functools.wraps(func)
    def guarded(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception:
            # Diagnostics must never change an engine decision or mask its exception.
            return None
    return guarded


def _technical(value):
    value = ' '.join(str(value or '').upper().split())
    if value not in ('N/A', 'UNKNOWN', 'NONE') and re.fullmatch(r'[A-Z0-9 ._+()/-]{1,64}', value):
        return value
    return ''


def _metadata(meta):
    result = {}
    for field in _FIELDS:
        value = _technical((meta or {}).get(field))
        if value:
            result[field] = value
    return result


def _package(path):
    # Opaque package identifier, not a claim about file content or compatibility.
    name = Path(path).name.casefold()
    version = _VERSION.search(name)
    return {'id': _key(name), 'version': version.group() if version else ''}


def _new(kind, profile):
    return dict(id=uuid.uuid4().hex, kind=kind, profile=profile, components={},
                started_ms=time.time_ns() // 1_000_000, start=time.monotonic_ns(),
                method='none', result='observed', verification='not_run',
                output_version='', elapsed_ms=0, attempts=[])


@_safe
def analysis(brand, size, regions, meta, suggested_tool=None):
    profile = fingerprint(brand, size, regions, meta)
    if profile is None:
        return None
    session = _new('analysis', profile)
    if suggested_tool:
        session['components']['preview'] = _tool(suggested_tool)
    _recorder.submit(session)
    return profile


def _tool(path):
    exe = Path(path)
    label = exe.parent.name.casefold()
    match = _VERSION.search(label)
    revision = re.search(r'\br\d+\b', label)
    version = match.group() if match else ''
    if revision:
        version += ' ' + revision.group()
    return {'id': _key(label + '/' + exe.name.casefold()), 'version': version.strip()}


@_safe
def _start(meta, profile, source):
    data = dict(profile or {})
    parsed = _metadata(meta)
    for field, value in parsed.items():
        data.setdefault(field, value)
    session = _new('repair', data)
    session['source'] = source
    session['conflict'] = any(data.get(field) != parsed[field]
                              for field in ('version', 'fitc_ver', 'sku', 'chipset') if field in parsed)
    session['history'] = _history(data) if not session['conflict'] else None
    return session


def observe_repair(func):
    @functools.wraps(func)
    def observed(bios_path, mea_meta, *args, learning_profile=None, learning_source=None,
                 learning_digest=None, learning_repeat=None, **kwargs):
        session = _start(mea_meta, learning_profile, learning_source)
        if session is not None:
            session.update(digest=learning_digest, repeat=learning_repeat,
                           manual_input=bool(kwargs.get('manual_components')))
        token = _current.set(session)
        try:
            result = func(bios_path, mea_meta, *args, **kwargs)
        except BaseException as exc:
            _finish(session, None, exc)
            raise
        else:
            _finish(session, result, None)
            return result
        finally:
            _current.reset(token)
    return observed


@_safe
def _finish(session, result, error):
    if session is None:
        return
    if error is not None:
        exception(error)
        session['result'] = 'exception'
    else:
        session['result'] = 'output_reported' if result.get('success') else 'failed'
        if result.get('status') == 'HALTED':
            session['result'] = 'halted'
    end('interrupted')
    if session.get('cached_rejections') and not session['attempts']:
        # Keep original evidence discoverable without creating artificial retries.
        session['source'] = None
    session['votes'] = _safe(_votes)(session) or []
    session.pop('history', None)
    session['elapsed_ms'] = (time.monotonic_ns() - session['start']) // 1_000_000
    _recorder.submit(session)


@_safe
def components(selected):
    session = _current.get()
    if session is not None:
        session['components'] = {key: _package(selected[key])
                                 for key in ('ME', 'PMC', 'PCHC', 'PHY', 'IOM') if selected.get(key)}


@_safe
def method(name):
    session = _current.get()
    if session is not None:
        session['method'] = name


@_safe
def verification(meta):
    session = _current.get()
    if session is None:
        return
    state = _technical(meta.get('fs_state') or meta.get('fs_stage'))
    session['verification'] = state or 'unknown'
    session['output_version'] = _technical(meta.get('version'))
    session['valid_output'] = bool(meta.get('is_valid_me') and
                                   _technical(meta.get('sku')) == session['profile'].get('sku'))


@_safe
def begin(stage, tool, candidate=1, score=None, manual=False, meta=None):
    session = _current.get()
    if session is None:
        return
    end('interrupted')
    for field, value in _metadata(meta).items():
        if session['profile'].setdefault(field, value) != value:
            session['conflict'] = True
    identity = _tool(tool)
    session['active'] = dict(stage=stage, tool_id=identity['id'], tool_version=identity['version'],
                             candidate=candidate, score=score, manual=int(bool(manual)),
                             start=time.monotonic_ns(), errors=[], exit_code=None,
                             component_id=session['components'].get('ME', {}).get('id'))


@_safe
def process(result):
    active = (_current.get() or {}).get('active')
    if active is not None:
        active['exit_code'] = result.returncode
        for text in (result.stdout, result.stderr):
            if isinstance(text, str):
                codes(text[:8192])


@_safe
def codes(text):
    active = (_current.get() or {}).get('active')
    if active is not None:
        for code in _CODE.findall(text[:8192]):
            if len(active['errors']) < 6 and code not in active['errors']:
                active['errors'].append(code)


@_safe
def end(outcome):
    session = _current.get()
    if session is None:
        return
    event = session.pop('active', None)
    if event is not None:
        event['elapsed_ms'] = (time.monotonic_ns() - event.pop('start')) // 1_000_000
        event['outcome'] = outcome
        session['attempts'].append(event)


@_safe
def exception(exc):
    if isinstance(exc, (OSError, TimeoutError)):
        end('environment_error')
    else:
        end('software_exception')


# Re-ranking never supplies an executable path. It only reorders the current
# compatible list, leaving all original candidates available for retry.
def brand_group(value):
    """Use the detector's normalized brand, never a filename or model hint."""
    name = _technical(value)
    if name in ('', 'N/A', 'UNKNOWN', 'GENERIC', 'OTHER', 'UNIDENTIFIED', 'UNKNOWN BRAND'):
        return 'UNKNOWN'
    return name


def _usable(profile):
    return (brand_group(profile.get('brand')) != 'UNKNOWN' and all(profile.get(field) for field in (
        'version', 'sku', 'chipset', 'brand', 'image_size', 'regions'))
        and re.fullmatch(r'\d+\.\d+\.\d+\.\d+', profile['version']) is not None)


def _branch(version):
    return tuple(str(version or '').split('.')[:2])


@_safe
def fingerprint(brand, size, regions, meta):
    profile = _metadata(meta)
    profile['brand'] = _technical(brand)
    profile['image_size'] = int(size)
    profile['regions'] = sorted((int(info['index']), int(info['offset']), int(info['size']))
                                for info in (regions or {}).values()
                                if isinstance(info, dict) and 'index' in info)
    return profile


@_safe
def sample_id(raw):
    # Bounded in-memory sample, never a second file read. Similar samples sharing
    # one vote are preferable to over-counting duplicate or renamed dumps.
    view = memoryview(raw)
    digest = hashlib.sha256()
    for index in range(64):
        offset = max(0, len(view) - 512) * index // 63
        digest.update(view[offset:offset + 512])
    return digest.hexdigest()[:32]


def _successful(event, outcome):
    return (event['outcome'] == outcome and event['exit_code'] == 0
            and not event['errors'])


def _votes(session):
    profile = session['profile']
    if session['kind'] != 'repair' or not _usable(profile) or session.get('conflict'):
        return []
    attempts = session['attempts']
    profile_key = _key(_encode(profile))
    source = session.get('source') or 'unsampled'
    package = session['components'].get('ME', {})
    winner = None
    extracted = None
    for index, event in enumerate(attempts):
        if event['stage'] == 'decompose' and _successful(event, 'layout_validated'):
            extracted = event['tool_id']
        if event['stage'] != 'native_build' or not index or index != len(attempts) - 1:
            continue
        prior = attempts[index - 1]
        if (session['method'] == 'native_fit' and session['result'] == 'output_reported'
                and session['verification'] == 'CONFIGURED' and session.get('valid_output')
                and session['output_version'] == package.get('version')
                and _branch(session['output_version']) == _branch(profile['version'])
                and prior['stage'] == 'native_decompose' and prior['tool_id'] == event['tool_id']
                and prior['component_id'] == event['component_id'] == package.get('id')
                and _successful(prior, 'layout_validated')
                and _successful(event, 'integrity_passed')):
            winner = event['tool_id']

    # A failure is evidence only if another candidate worked on this input.
    # Environment errors, programmer bugs and all-failed runs cast no negative votes.
    votes = {}
    for event in attempts:
        tool = event['tool_id']
        if (winner and tool != winner and event['component_id'] == package['id']
                and event['outcome'] in ('decompose_failed', 'build_failed', 'integrity_failed')):
            votes[('native', tool, package['id'])] = -1
        if (extracted and tool != extracted and event['stage'] == 'decompose'
                and event['outcome'] in ('missing_config', 'invalid_layout')):
            votes[('extract', tool, '')] = -1
    if winner:
        votes[('native', winner, package['id'])] = 1
    if extracted:
        votes[('extract', extracted, '')] = 1
    return [(profile_key, source, stage, tool, component, vote, session['started_ms'])
            for (stage, tool, component), vote in votes.items()]



SHARED_NAME = 'smart_repair_knowledge.json'
# The packaging manager pins the release copy, not the editable project copy.
RELEASE_DIGEST = ''
MAX_SHARED = 64 * 1024 * 1024


_PUBLIC_BRANDS = {
    'HP', 'DELL', 'LENOVO', 'ASUS', 'ACER', 'MSI', 'GIGABYTE', 'APPLE', 'SAMSUNG',
    'MICROSOFT', 'SURFACE', 'TOSHIBA', 'SONY', 'FUJITSU', 'HUAWEI', 'INTEL', 'WALTON',
    'PANASONIC', 'LG', 'RAZER', 'ASROCK', 'BIOSTAR', 'HASEE', 'XIAOMI', 'CLEVO',
}


class SharedProfiles(dict):
    """Release cache: one exact-key map for ranking, plus grouped keys for the UI."""
    def __init__(self, votes, labels):
        super().__init__()
        self.by_brand = {}
        for (profile, sample, stage, tool, package), vote in votes.items():
            self.setdefault(profile, {})[sample, stage, tool, package] = vote
        for key in sorted(self, key=lambda item: (*labels.get(item, ['', '']), item)):
            brand = brand_group(labels.get(key, ['', ''])[0])
            self.by_brand.setdefault(brand, []).append(key)


def public_labels(record):
    """Allowlist only public hardware labels, never identifiers, paths or log text."""
    hardware = record['profile']
    brand = hardware.get('brand', '')
    if brand not in _PUBLIC_BRANDS:
        brand = ''
    version = hardware.get('version', '')
    if not _VERSION.fullmatch(version):
        version = ''
    labels = {_key(_encode(hardware)): [brand, version]}
    for event in record['attempts']:
        tool_version = event['tool_version'].strip()
        if re.fullmatch(r'\d+(?:\.\d+){1,3}(?: r\d+)?', tool_version, re.I):
            labels[event['tool_id']] = tool_version
    return labels


def parse_shared(data, *, with_labels=False):
    if len(data) > MAX_SHARED:
        raise ValueError('Smart Repair knowledge exceeds the release size limit.')
    obj = json.loads(data)
    if not isinstance(obj, dict) or obj.get('schema') not in (1, 2):
        raise ValueError('Unsupported Smart Repair knowledge format.')
    expected = {'schema', 'votes'} if obj['schema'] == 1 else {'schema', 'votes', 'labels'}
    if set(obj) != expected:
        raise ValueError('Unsupported Smart Repair knowledge format.')
    if not isinstance(obj['votes'], list):
        raise ValueError('Invalid Smart Repair knowledge list.')
    result = {}
    for row in obj['votes']:
        if not isinstance(row, list) or len(row) != 6:
            raise ValueError('Invalid Smart Repair knowledge record.')
        profile, sample, stage, tool, package, vote = row
        identifiers = [profile, sample, tool]
        if stage == 'native':
            identifiers.append(package)
        elif stage != 'extract' or package != '':
            raise ValueError('Unknown repair stage.')
        if not all(isinstance(v, str) and re.fullmatch('[a-f0-9]{32}', v) for v in identifiers):
            raise ValueError('Invalid repair identifier.')
        key = (profile, sample, stage, tool, package)
        if key in result or type(vote) is not int or vote not in (-1, 1):
            raise ValueError('Duplicate or invalid knowledge vote.')
        result[key] = vote
    labels = obj.get('labels', {})
    if not isinstance(labels, dict):
        raise ValueError('Invalid Smart Repair labels.')
    profiles = {key[0] for key in result}
    tools = {key[3] for key in result}
    for key, value in labels.items():
        if key in profiles and isinstance(value, list) and len(value) == 2:
            brand, version = value
            if (brand == '' or brand in _PUBLIC_BRANDS) and (version == '' or _VERSION.fullmatch(version)):
                continue
        if key in tools and isinstance(value, str) and re.fullmatch(r'\d+(?:\.\d+){1,3}(?: r\d+)?', value, re.I):
            continue
        raise ValueError('Invalid Smart Repair label.')
    return (result, labels) if with_labels else result


@functools.lru_cache(maxsize=1)
def _shared_index(path, modified, size, digest):
    if size > MAX_SHARED:
        raise ValueError('Smart Repair knowledge exceeds the release size limit.')
    raw = path.read_bytes()
    if digest and hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('Online knowledge did not pass the update integrity check.')
    votes, labels = parse_shared(raw, with_labels=True)
    return SharedProfiles(votes, labels), labels


def shared_snapshot():
    """The Online tab and the ranking engine use the same checked release."""
    if getattr(sys, 'frozen', False) and not RELEASE_DIGEST:
        return {}, {}
    path = Path(get_app_root()) / SHARED_NAME
    if not path.is_file():
        return {}, {}
    info = path.stat()
    return _shared_index(path, info.st_mtime_ns, info.st_size, RELEASE_DIGEST)


@_safe
def shared_votes(profile_key, expected_brand=None):
    index, labels = shared_snapshot()
    if expected_brand is not None:
        brand = labels.get(profile_key, ['', ''])[0]
        # Older releases have no labels; their exact key already includes the brand.
        if brand and brand_group(brand) != brand_group(expected_brand):
            return {}
    return index.get(profile_key, {})


def _profile_keys(profile):
    # Main analysis can omit type while the repair parser supplies EXTRACTED.
    # Never combine different explicit image types.
    primary = _key(_encode(profile))
    if profile.get('type') not in (None, '', 'EXTRACTED'):
        return (primary,)
    alternate = dict(profile)
    if alternate.get('type'):
        alternate.pop('type')
    else:
        alternate['type'] = 'EXTRACTED'
    return primary, _key(_encode(alternate))


@_safe
def file_identity(raw):
    return hashlib.sha256(memoryview(raw)).hexdigest()


@_safe
def previous_rejection(profile, sample, digest):
    """Local evidence only. Shared votes cannot authorize skipping a FIT run."""
    import sqlite3
    from contextlib import closing
    if not profile or not _usable(profile) or not sample or not digest:
        return None
    path = _recorder.path or database_path()
    if not path.is_file():
        return None
    keys = _profile_keys(profile)
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=0)) as db:
        row = db.execute(
            'SELECT s.id,s.started_ms,s.components_json,s.method,s.result,s.verification,'
            'd.valid_output,d.conflict,d.imported,s.output_version FROM repair_details d '
            "JOIN sessions s ON s.id=d.session_id WHERE d.sample=? AND s.kind='repair' "
            'AND s.profile_key IN (?,?) ORDER BY s.started_ms DESC LIMIT 1',
            (sample, keys[0], keys[-1])).fetchone()
        if not row or row[3:] != ('runtime_reset', 'output_reported', 'CONFIGURED', 1, 0, 0, profile['version']):
            return None
        tools = {'native_decompose': set(), 'decompose': set()}
        for stage, tool, outcome, code, errors, manual in db.execute(
                'SELECT stage,tool_id,outcome,exit_code,error_codes,manual FROM attempts WHERE session_id=?',
                (row[0],)):
            expected = {'native_decompose': 'decompose_failed', 'decompose': 'missing_config'}
            reasons = {60683: '237', 60427: '236'}
            if (manual or expected.get(stage) != outcome or code not in reasons
                    or reasons[code] not in json.loads(errors)):
                return None
            tools[stage].add(tool)
        if not tools['decompose'] or tools['decompose'] != tools['native_decompose']:
            return None
        saved = None
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='local_fit_identity'").fetchone():
            saved = db.execute('SELECT digest,tool_stamp FROM local_fit_identity WHERE session_id=?',
                               (row[0],)).fetchone()
        # Sample-only records cannot authorize skipping FIT. Run the usual checks
        # so this repair can record a full digest and the current tool set.
        if not saved or saved[0] != digest or not saved[1]:
            return None
        return dict(tools=tools['decompose'], package=json.loads(row[2])['ME']['id'],
                    stamp=saved[1],
                    sample=sample, digest=digest, keys=keys)


@_safe
def reuse_failed_set(candidates, stage, meta):
    session = _current.get()
    if not session or not candidates or session['conflict'] or session.get('manual_input'):
        return False
    if any(session['profile'].get(k, v) != v for k, v in _metadata(meta).items()):
        return False
    state = []
    ids = set()
    for _, path in candidates:
        info = Path(path).stat()
        identity = _tool(path)['id']
        ids.add(identity)
        state.append((identity, info.st_size, info.st_mtime_ns))
    stamp = _key(_encode(sorted(state)))
    session.setdefault('tool_stamps', {})[stage] = stamp
    plan = session.get('repeat')
    if not plan or ids != plan['tools'] or len(ids) != len(candidates):
        return False
    if (session['source'] != plan['sample'] or session.get('digest') != plan['digest']
            or _key(_encode(session['profile'])) not in plan['keys']
            or session['components'].get('ME', {}).get('id') != plan['package']):
        return False
    if stamp != plan['stamp']:
        return False
    if stage == 'decompose' and not session.get('native_skipped'):
        return False
    if stage == 'native_decompose':
        session['native_skipped'] = True
    # Mark a cached decision separately. It is not a new failed FIT attempt.
    session['cached_rejections'] = True
    return True


@_safe
def _history(profile):
    if not _usable(profile):
        return None
    import sqlite3
    from contextlib import closing
    keys = _profile_keys(profile)
    key = keys[0]
    writer = _recorder
    with writer.lock:
        recent = tuple(writer.recent)
    path = writer.path or database_path()
    rows = {}
    if path.is_file():
        uri = path.resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='learning_votes'").fetchone():
                for src, stage, tool, package, value, stamp in db.execute(
                        'SELECT source, stage, tool, package, vote, stamp FROM learning_votes '
                        'WHERE profile IN (?,?) ORDER BY stamp DESC LIMIT 2048', (key, keys[-1])):
                    rows.setdefault((src, stage, tool, package), (stamp, value))
    for group in recent:
        for row_key, src, stage, tool, package, value, stamp in group:
            identity = (src, stage, tool, package)
            if row_key in keys and stamp >= rows.get(identity, (-1, 0))[0]:
                rows[identity] = stamp, value
    # A local observation supersedes the same distributed sample, never counts twice.
    combined = dict(shared_votes(key, profile['brand']) or {})
    if not combined and len(keys) > 1:
        combined.update(shared_votes(keys[-1], profile['brand']) or {})
        key = keys[-1]
    for (source, stage, tool, package), (_, value) in rows.items():
        combined[_key(key + ':' + source), stage, tool, package] = value
    totals = {}
    for (_, stage, tool, package), value in combined.items():
        counts = totals.setdefault((stage, tool, package), [0, 0])
        counts[0 if value == 1 else 1] += 1
    return totals


def _priority(counts):
    wins, losses = counts
    if wins > losses:
        return (1, (wins + 1) / (wins + losses + 2), wins)
    if losses >= 2 and losses > wins:
        return (-1, 0, -losses)
    return (0, 0, 0)


def _ordered_fit(candidates, stage, meta, preview):
    session = _current.get()
    if preview is not None:
        profile = preview
        history = _history(profile)
        package = None
    elif session is not None:
        profile = session['profile']
        history = session.get('history')
        package = session['components'].get('ME', {}).get('id')
        if session.get('conflict') or (stage == 'native' and not package):
            return candidates
        for name, value in _metadata(meta).items():
            if name in profile and profile[name] != value:
                return candidates
    else:
        return candidates
    if not history or len(candidates) < 2:
        return candidates
    branch = _branch(profile.get('fitc_ver') or profile['version'])
    def priority(candidate):
        identity = _tool(candidate[1])
        if _branch(identity['version'].split(' ')[0]) != branch:
            return (0, 0, 0)
        if preview is not None:
            return max((_priority(counts) for (kind, tool, _), counts in history.items()
                        if kind == 'native' and tool == identity['id']), default=(0, 0, 0))
        key = (stage, identity['id'], package if stage == 'native' else '')
        return _priority(history.get(key, (0, 0)))
    # Never move a tool across minor-version compatibility groups.
    compatible = [i for i, candidate in enumerate(candidates)
                  if _branch(_tool(candidate[1])['version'].split(' ')[0]) == branch]
    ordered = list(candidates)
    ranked = sorted((candidates[i] for i in compatible), key=priority, reverse=True)
    for i, candidate in zip(compatible, ranked):
        ordered[i] = candidate
    return ordered


def rank_fit(candidates, stage='native', meta=None, preview=None):
    try:
        return _ordered_fit(candidates, stage, meta, preview)
    except Exception:
        return candidates


def rank_packages(candidates, available_tools):
    """Only break ties within the highest compatibility score and ME branch."""
    try:
        session = _current.get()
        if not session or session.get('conflict') or not session.get('history'):
            return candidates
        profile = session['profile']
        allowed = {_tool(path)['id'] for _, path in available_tools}
        top_score = candidates[0][0]
        branch = _branch(profile['version'])
        def priority(candidate):
            score, version, path = candidate
            if score != top_score or tuple(map(str, version[:2])) != branch:
                return (0, 0, 0)
            package = _package(path)['id']
            return max([_priority(counts) for (stage, tool, component), counts
                        in session['history'].items() if stage == 'native'
                        and tool in allowed and component == package] + [(0, 0, 0)])
        return sorted(candidates, key=priority, reverse=True)
    except Exception:
        return candidates


@_safe
def package_query():
    session = _current.get()
    if session and session.get('history') and not session.get('conflict'):
        profile = session['profile']
        return profile.get('fitc_ver') or profile['version'], profile['chipset']


def runtime_only():
    return (_current.get() or {}).get('method') == 'runtime_reset'
