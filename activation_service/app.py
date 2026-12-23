"""Deploy on the publisher's HTTPS host, never in the desktop distribution."""
import base64
import collections
from datetime import datetime, timezone
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

_rate_times = collections.deque()
_rate_lock = threading.Lock()


class Rejected(Exception):
    pass


class Busy(Exception):
    pass


class Conflict(Exception):
    pass


def review(content, key, hwid, bind, now):
    """Apply license policy to one authoritative ledger snapshot. No I/O here."""
    if not re.fullmatch(r'[A-Z0-9]{25}', key) or not re.fullmatch(r'R1-HW-[0-9A-F]{4}-[0-9A-F]{4}', hwid):
        raise Rejected()
    lines = content.splitlines(keepends=True)
    matches = []
    for index, line in enumerate(lines):
        parts = [part.strip() for part in line.rstrip('\r\n').split('|')]
        if parts[0].replace('-', '').upper() == key:
            matches.append((index, parts))
    if len(matches) != 1:
        raise Rejected()
    index, parts = matches[0]
    if len(parts) != 7:
        raise Rejected()
    try:
        expiry = datetime.strptime(parts[2], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
        limit = int(parts[5])
    except (ValueError, OverflowError):
        raise Rejected()
    if now >= expiry or limit < 1:
        raise Rejected()
    state = parts[6]
    devices = [] if state in ('UNBOUND', 'NONE', '') else [entry.strip() for entry in state.split(',')]
    if state != 'ANY' and any(not re.fullmatch(r'R1-HW-[0-9A-F]{4}-[0-9A-F]{4}', item) for item in devices):
        raise Rejected()
    result = {'authorized': True, 'hwid': hwid, 'max_devices': limit, 'company': parts[3].replace('_', ' ')}
    if state == 'ANY' or hwid in devices:
        return result, None
    if not bind or len(devices) >= limit:
        raise Rejected()
    parts[6] = ','.join(devices + [hwid])
    ending = lines[index][len(lines[index].rstrip('\r\n')):]
    lines[index] = '|'.join(parts) + ending
    return result, ''.join(lines)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHubLedger:
    def __init__(self):
        repo = os.environ.get('R1_LICENSE_REPO', '')
        self.token = os.environ.get('R1_LICENSE_TOKEN', '')
        self.branch = os.environ.get('R1_LICENSE_BRANCH', 'main')
        if not self.token or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo):
            raise Busy()
        self.api = 'https://api.github.com/repos/' + repo
        self.file = self.api + '/contents/license_keys.txt'

    def call(self, url, data=None):
        headers = {'Authorization': 'Bearer ' + self.token, 'User-Agent': 'R1-activation-service',
                   'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json'}
        req = urllib.request.Request(url, headers=headers, data=None if data is None else json.dumps(data).encode(),
                                     method='GET' if data is None else 'PUT')
        try:
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=7) as response:
                raw = response.read(2097153)
            if len(raw) > 2097152:
                raise Busy()
            return json.loads(raw)
        except urllib.error.HTTPError as exc:
            if data is not None and exc.code in (409, 422):
                raise Conflict() from exc
            raise Busy() from exc
        except (OSError, ValueError) as exc:
            raise Busy() from exc

    def read(self):
        # A public plaintext list cannot establish who owns a license key.
        if self.call(self.api).get('private') is not True:
            raise Busy()
        obj = self.call(self.file + '?ref=' + urllib.parse.quote(self.branch, safe=''))
        if obj.get('encoding') != 'base64' or not isinstance(obj.get('sha'), str):
            raise Busy()
        try:
            return base64.b64decode(''.join(obj['content'].split()), validate=True).decode('utf-8'), obj['sha']
        except (KeyError, TypeError, ValueError) as exc:
            raise Busy() from exc

    def write(self, content, sha):
        self.call(self.file, {'message': 'Register customer device', 'branch': self.branch, 'sha': sha,
                              'content': base64.b64encode(content.encode()).decode()})


def resolve(ledger, key, hwid, bind):
    for _ in range(3):
        content, sha = ledger.read()
        result, changed = review(content, key, hwid, bind, datetime.now(timezone.utc))
        if changed is None:
            return result
        try:
            ledger.write(changed, sha)
            return result
        except Conflict:
            continue
    raise Busy()


def app(environ, start_response):
    def respond(status, payload):
        data = json.dumps(payload).encode('utf-8')
        start_response(status, [('Content-Type', 'application/json'), ('Cache-Control', 'no-store'),
                                ('Content-Length', str(len(data)))])
        return [data]

    path = environ.get('PATH_INFO')
    if path not in ('/v1/activate', '/v1/verify') or environ.get('REQUEST_METHOD') != 'POST':
        return respond('404 Not Found', {'error': 'Not found.'})
    now = time.monotonic()
    with _rate_lock:
        while _rate_times and _rate_times[0] <= now - 60:
            _rate_times.popleft()
        if len(_rate_times) >= 60:
            return respond('429 Too Many Requests', {'error': 'Retry later.'})
        _rate_times.append(now)
    try:
        size = int(environ.get('CONTENT_LENGTH') or 0)
        if not 0 < size <= 1024:
            return respond('400 Bad Request', {'error': 'Invalid request length.'})
        body = json.loads(environ['wsgi.input'].read(size))
        if not isinstance(body, dict) or set(body) != {'key', 'hwid'}:
            raise ValueError()
        key, hwid = body['key'], body['hwid']
        if not isinstance(key, str) or not re.fullmatch(r'[A-Z0-9]{25}', key):
            raise ValueError()
        if not isinstance(hwid, str) or not re.fullmatch(r'R1-HW-[0-9A-F]{4}-[0-9A-F]{4}', hwid):
            raise ValueError()
        result = resolve(GitHubLedger(), key, hwid, path == '/v1/activate')
        return respond('200 OK', result)
    except (ValueError, TypeError):
        return respond('400 Bad Request', {'error': 'Invalid activation request.'})
    except Rejected:
        return respond('403 Forbidden', {'error': 'License or device not authorized.'})
    except Busy:
        return respond('503 Service Unavailable', {'error': 'License service unavailable.'})
