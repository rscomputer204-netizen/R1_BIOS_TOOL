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


def history(page=0):
    with database() as db:
        total, outputs, imported = db.execute("""
            SELECT COUNT(*), SUM(s.result='output_reported'), SUM(d.imported)
            FROM sessions s LEFT JOIN repair_details d ON s.id=d.session_id
            WHERE s.kind='repair'""").fetchone()
        rows = []
        for row in db.execute(_QUERY + ' LIMIT ? OFFSET ?', (PAGE, page * PAGE)):
            profile = json.loads(row['profile_json'])
            attempts = db.execute('SELECT stage, tool_version, outcome, error_codes FROM attempts '
                                  'WHERE session_id=? ORDER BY sequence', (row['id'],)).fetchall()
            rows.append((row['started_ms'], profile.get('brand', ''), profile.get('version', ''),
                         profile.get('sku', ''), row['method'], row['result'], row['verification'],
                         bool(row['imported']), [tuple(a) for a in attempts]))
        return total, outputs or 0, imported or 0, rows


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
    _check(item['result'] in ('output_reported', 'failed', 'exception', 'halted'))
    _check(item['method'] in ('none', 'native_fit', 'manual_hex', 'surgical_configured',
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
