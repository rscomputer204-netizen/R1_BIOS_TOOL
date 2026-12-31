"""Portable Smart Repair history. Never open a client file as a database."""
from contextlib import contextmanager
import gzip
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time

import repair_learning as learning

HEADER = b'R1-REPAIR-HISTORY/1\n'
MAX_LINE = 512 * 1024
MAX_DATA = 256 * 1024 * 1024
PAGE = 50


@contextmanager
def database():
    if not learning._recorder.flush(3):
        raise RuntimeError('Repairs are being saved. Please retry shortly.')
    path = learning.database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=3)
    try:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.executescript(learning._SCHEMA)
        with db:
            yield db
    finally:
        db.close()


_QUERY = """SELECT s.*, d.sample, d.valid_output, d.conflict, d.imported
FROM sessions s LEFT JOIN repair_details d ON s.id=d.session_id
WHERE s.kind='repair' ORDER BY s.started_ms DESC, s.id"""


# Group only the dashboard. Raw attempts and learning evidence are independent
# of the latest result, which may be a cache hit without any new attempts.
_HISTORY = """
WITH repairs AS (
    SELECT s.id, s.started_ms, s.profile_key, s.result, d.sample,
           COALESCE(d.imported, 0) AS imported, i.digest
    FROM sessions s
    LEFT JOIN repair_details d ON s.id=d.session_id
    LEFT JOIN local_fit_identity i ON s.id=i.session_id
    WHERE s.kind='repair' AND COALESCE(d.imported, 0)=0 {scope}
), known AS (
    SELECT imported, profile_key, sample, MIN(digest) AS matched
    FROM repairs WHERE digest IS NOT NULL AND sample IS NOT NULL
    GROUP BY imported, profile_key, sample
    HAVING COUNT(DISTINCT digest)=1
), identities AS (
    SELECT r.*, COALESCE(r.digest, k.matched, 'session:' || r.id) AS file_key
    FROM repairs r LEFT JOIN known k USING (imported, profile_key, sample)
), ranked AS (
    SELECT *, ROW_NUMBER() OVER by_date AS position,
           COUNT(*) OVER by_file AS runs,
           FIRST_VALUE(id) OVER (
               PARTITION BY imported, file_key
               ORDER BY EXISTS(SELECT 1 FROM attempts a WHERE a.session_id=identities.id) DESC,
                        started_ms DESC, id DESC
           ) AS evidence_id
    FROM identities
    WINDOW by_file AS (PARTITION BY imported, file_key),
           by_date AS (by_file ORDER BY started_ms DESC, id DESC)
)
SELECT s.*, r.imported, r.runs, r.evidence_id, COUNT(*) OVER () AS total,
       SUM(s.result='output_reported') OVER () AS outputs, SUM(r.imported) OVER () AS imported_count
FROM ranked r JOIN sessions s ON s.id=r.id WHERE r.position=1
ORDER BY s.started_ms DESC, s.id LIMIT ? OFFSET ?
"""


def _ensure_catalog(db):
    """One-time backfill in the history worker; leave old sessions and votes untouched."""
    if db.execute("SELECT 1 FROM repair_migrations WHERE name='brand_catalog_v1'").fetchone():
        return
    records = db.execute("""SELECT profile_key, profile_json FROM sessions
                            WHERE kind='repair' GROUP BY profile_key""")
    def entries():
        for key, raw in records:
            profile = json.loads(raw)
            yield key, learning.brand_group(profile.get('brand')), profile.get('version') or ''
    db.executemany('INSERT OR IGNORE INTO repair_profiles VALUES (?,?,?)', entries())
    db.execute("INSERT OR IGNORE INTO repair_migrations VALUES ('brand_catalog_v1')")


def available_brands(online=False):
    if online:
        index, labels = learning.shared_snapshot()
        if hasattr(index, 'by_brand'):
            values = index.by_brand.keys()
        else:
            values = {learning.brand_group(labels.get(key, ['', ''])[0]) for key in index}
    else:
        with database() as db:
            _ensure_catalog(db)
            values = [row[0] for row in db.execute("""
                SELECT DISTINCT p.brand FROM repair_profiles p WHERE EXISTS (
                    SELECT 1 FROM sessions s LEFT JOIN repair_details d ON s.id=d.session_id
                    WHERE s.profile_key=p.profile_key AND s.kind='repair' AND COALESCE(d.imported,0)=0
                )""")]
    return sorted(values, key=lambda brand: (brand == 'UNKNOWN', brand))


def history(page=0, brand='', version=''):
    with database() as db:
        rows = []
        total = outputs = imported = 0
        _ensure_catalog(db)
        filters = []
        args = []
        if brand:
            filters.append('brand=?')
            args.append(learning.brand_group(brand))
        if version.strip():
            filters.append('instr(me_version, ?) > 0')
            args.append(version.strip())
        scope = ''
        if filters:
            scope = ('AND s.profile_key IN (SELECT profile_key FROM repair_profiles WHERE '
                     + ' AND '.join(filters) + ')')
        statement = _HISTORY.format(scope=scope)
        for row in db.execute(statement, (*args, PAGE, page * PAGE)):
            total, outputs, imported = row['total'], row['outputs'], row['imported_count']
            profile = json.loads(row['profile_json'])
            attempts = db.execute('SELECT stage, tool_version, outcome, error_codes FROM attempts '
                                  'WHERE session_id=? ORDER BY sequence', (row['evidence_id'],)).fetchall()
            rows.append((row['started_ms'], learning.brand_group(profile.get('brand')), profile.get('version', ''),
                         profile.get('sku', ''), row['method'], row['result'], row['verification'],
                         bool(row['imported']), row['runs'], row['evidence_id'] != row['id'],
                         [tuple(a) for a in attempts]))
        return total, outputs, imported, rows


def online_history(page=0, brand='', version=''):
    """One row per distinct firmware profile, with per-tool counts in details."""
    index, labels = learning.shared_snapshot()
    if brand and hasattr(index, 'by_brand'):
        keys = index.by_brand.get(learning.brand_group(brand), ())
    else:
        keys = sorted(index, key=lambda key: (*labels.get(key, ['', '']), key))
        if brand:
            keys = [key for key in keys if learning.brand_group(labels.get(key, ['', ''])[0])
                    == learning.brand_group(brand)]
    if version.strip():
        keys = [key for key in keys if version.strip() in labels.get(key, ['', ''])[1]]
    rows = []
    for key in keys[page * PAGE:(page + 1) * PAGE]:
        brand, version = labels.get(key, ['', ''])
        totals = {}
        samples = set()
        for (sample, stage, tool, package), vote in index[key].items():
            samples.add(sample)
            counts = totals.setdefault((tool, stage, package), [0, 0])
            counts[0 if vote == 1 else 1] += 1
        attempts = []
        for (tool, stage, package), (passed, failed) in totals.items():
            name = labels.get(tool, '#' + tool[:8])
            attempts.append((name, stage, passed, failed))
        attempts.sort(key=lambda entry: (-entry[2], entry[3], entry[0]))
        rows.append((key[:8], brand, version, len(samples), attempts))
    return len(keys), sum(len(index[key]) for key in keys), rows


def _record(db, row):
    record = {key: row[key] for key in ('id', 'started_ms', 'result', 'method', 'verification',
                                        'output_version', 'elapsed_ms')}
    record.update(profile=json.loads(row['profile_json']), components=json.loads(row['components_json']),
                  source=row['sample'], valid_output=bool(row['valid_output']),
                  conflict=row['conflict'] is None or bool(row['conflict']), attempts=[])
    for attempt in db.execute('SELECT * FROM attempts WHERE session_id=? ORDER BY sequence', (row['id'],)):
        event = dict(attempt)
        del event['session_id'], event['sequence']
        event['errors'] = json.loads(event.pop('error_codes'))
        record['attempts'].append(event)
    return record


def _check(condition):
    if not condition:
        raise ValueError('Invalid, incomplete or unsupported Smart Repair data.')


def _identifier(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{32}', value)


def _number(value, maximum=2**48):
    return type(value) is int and 0 <= value <= maximum


def _version(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9.rR ]{0,40}', value)


def _validate(item):
    _check(set(item) == {'id', 'started_ms', 'result', 'method', 'verification', 'output_version',
                         'elapsed_ms', 'source', 'valid_output', 'conflict', 'attempts', 'profile', 'components'})
    _check(_identifier(item['id']) and (item['source'] is None or _identifier(item['source'])))
    _check(_number(item['started_ms'], int(time.time() * 1000) + 86400000) and _number(item['elapsed_ms']))
    _check(type(item['valid_output']) is bool and type(item['conflict']) is bool)
    _check(item['result'] in ('output_reported', 'failed', 'exception', 'halted', 'layout_validated'))
    _check(item['method'] in ('none', 'native_fit', 'fit_decompose', 'manual_hex', 'surgical_configured',
                              'surgical_modern', 'runtime_reset', 'me_replacement'))
    _check(re.fullmatch('[A-Za-z0-9_ ()-]{1,64}', item['verification']) and _version(item['output_version']))
    profile = item['profile']
    _check(isinstance(profile, dict) and set(profile) <= set(learning._FIELDS) | {'brand', 'image_size', 'regions'})
    for field, value in profile.items():
        if field == 'image_size':
            _check(_number(value))
        elif field == 'regions':
            _check(isinstance(value, list) and len(value) <= 128)
            for region in value:
                _check(isinstance(region, list) and len(region) == 3 and all(_number(n) for n in region))
        else:
            _check(isinstance(value, str) and value == learning._technical(value))
    _check(isinstance(item['components'], dict) and set(item['components']) <= {'ME', 'PMC', 'PCHC', 'PHY', 'IOM'})
    for package in item['components'].values():
        _check(set(package) == {'id', 'version'} and _identifier(package['id']) and _version(package['version']))
    _check(isinstance(item['attempts'], list) and len(item['attempts']) <= 1000)
    for event in item['attempts']:
        _check(set(event) == {'stage', 'tool_id', 'tool_version', 'candidate', 'score', 'manual', 'outcome',
                              'exit_code', 'errors', 'component_id', 'elapsed_ms'})
        _check(_identifier(event['tool_id']) and _version(event['tool_version']))
        _check(event['component_id'] is None or _identifier(event['component_id']))
        _check(event['stage'] in ('native_decompose', 'native_build', 'decompose', 'modern_build', 'standalone_build'))
        _check(re.fullmatch('[a-z_]{1,48}', event['outcome']))
        _check(_number(event['manual'], 1) and _number(event['candidate']) and _number(event['elapsed_ms']))
        for key in ('exit_code', 'score'):
            _check(event[key] is None or (type(event[key]) is int and abs(event[key]) < 2**48))
        _check(isinstance(event['errors'], list) and len(event['errors']) <= 6)
        _check(all(re.fullmatch(r'[0-9]{1,6}', code) for code in event['errors']))


def export_data(destination):
    path = Path(destination)
    if path.suffix.lower() != '.r1repair':
        raise ValueError('Choose a Smart Repair data file.')
    temp = None
    try:
        with database() as db, tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            db.execute('BEGIN')
            count = 0
            size = 0
            with gzip.GzipFile(filename='', fileobj=stream, mode='wb', compresslevel=4) as archive:
                archive.write(HEADER)
                for row in db.execute(_QUERY):
                    if row['imported']:
                        continue
                    record = _record(db, row)
                    _validate(record)
                    line = learning._encode(record).encode('utf-8') + b'\n'
                    size += len(line)
                    _check(len(line) <= MAX_LINE and size <= MAX_DATA and count < 150000)
                    archive.write(line)
                    count += 1
        if not count:
            raise ValueError('No recorded repairs to export yet.')
        os.replace(temp, path)
        return count
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
