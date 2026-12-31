"""Administrator-only import and update staging. Excluded from client payloads."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile
import zipfile

import repair_exchange as exchange
import repair_learning as learning


def release_bytes(folder):
    path = Path(folder) / learning.SHARED_NAME
    if not path.exists():
        return b'{"schema":1,"votes":[]}'
    if path.stat().st_size > learning.MAX_SHARED:
        raise ValueError('Release knowledge is too large.')
    data = path.read_bytes()
    learning.parse_shared(data)
    return data


def import_knowledge(client_file, folder, approval=None):
    """Preview or atomically commit the union of eligible, distinct observations."""
    original = release_bytes(folder)
    digest = hashlib.sha256(original)
    votes, labels = learning.parse_shared(original, with_labels=True)
    seen = set()
    size = 0
    new = 0
    skipped = 0
    ineligible = 0
    with gzip.open(client_file, 'rb') as stream:
        exchange._check(stream.readline(128) == exchange.HEADER)
        while True:
            line = stream.readline(exchange.MAX_LINE + 1)
            if not line:
                break
            size += len(line)
            exchange._check(len(line) <= exchange.MAX_LINE and size <= exchange.MAX_DATA)
            exchange._check(len(seen) < 150000)
            digest.update(line)
            record = json.loads(line)
            exchange._validate(record)
            if record['id'] in seen:
                skipped += 1
                continue
            seen.add(record['id'])
            record['kind'] = 'repair'
            observations = learning._votes(record)
            if not observations:
                ineligible += 1
                continue
            public = learning.public_labels(record)
            for profile, sample, stage, tool, package, value, _ in observations:
                key = (profile, learning._key(profile + ':' + sample), stage, tool, package)
                if key in votes:
                    skipped += 1
                    continue
                votes[key] = value
                for identity in (profile, tool):
                    if identity in public:
                        labels[identity] = public[identity]
                new += 1
    exchange._check(seen)
    summary = dict(digest=digest.hexdigest(), sessions=len(seen), new=new,
                   skipped=skipped, ineligible=ineligible, total=len(votes))
    if approval is None:
        return summary
    if summary['digest'] != approval:
        raise ValueError('The client file or release changed after preview. Please review again.')
    if not new:
        return summary
    content = {
        'schema': 2,
        'votes': [[*key, votes[key]] for key in sorted(votes)],
        'labels': labels,
    }
    data = learning._encode(content).encode('utf-8')
    learning.parse_shared(data)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, prefix='.r1-knowledge-', suffix='.tmp', delete=False) as out:
            temp = Path(out.name)
            out.write(data)
        if release_bytes(folder) != original:
            raise ValueError('Knowledge changed during import. Please retry.')
        os.replace(temp, Path(folder) / learning.SHARED_NAME)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return summary


def stage_knowledge(folder, payload):
    data = release_bytes(folder)
    digest = hashlib.sha256(data).hexdigest()
    (payload / learning.SHARED_NAME).write_bytes(data)
    for directory in (payload, payload / '_internal'):
        module = directory / 'repair_learning.py'
        source = module.read_bytes()
        marker = b"RELEASE_DIGEST = ''"
        if source.count(marker) != 1:
            raise RuntimeError('Knowledge version marker missing. Update cancelled.')
        module.write_bytes(source.replace(marker, f"RELEASE_DIGEST = '{digest}'".encode()))
    return {'sha256': digest, 'votes': len(learning.parse_shared(data))}


def check_bundle(archive, expected):
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            base = Path(name).name.lower()
            if base.startswith(('push_to_github', 'learning.sqlite3')) or base.endswith('.r1repair'):
                raise ValueError('Client data or administrator code found in update. Push cancelled.')
        data = bundle.read('payload/' + learning.SHARED_NAME)
        if hashlib.sha256(data).hexdigest() != expected['sha256']:
            raise ValueError('Release knowledge mismatch.')
        for prefix in ('payload/', 'payload/_internal/'):
            marker = f"RELEASE_DIGEST = '{expected['sha256']}'".encode()
            if marker not in bundle.read(prefix + 'repair_learning.py'):
                raise ValueError('Unpinned Smart Repair knowledge.')
