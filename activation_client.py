"""Public HTTPS transport for GitHub-backed desktop activation (no publisher secrets)."""
import json
import urllib.error
import urllib.parse
import urllib.request


class Denied(Exception):
    pass


class Unavailable(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def valid_endpoint(url):
    parts = urllib.parse.urlsplit(url)
    if (parts.scheme != 'https' or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.query or parts.fragment):
        raise Unavailable('The activation service must use a trusted HTTPS address.')
    return url.rstrip('/')


def get_endpoint():
    from pathlib import Path
    from path_utils import get_app_root
    cfg = Path(get_app_root()) / 'config' / 'activation_service.json'
    if not cfg.exists():
        return None
    try:
        data = json.loads(cfg.read_text(encoding='utf-8-sig'))
        if set(data) != {'endpoint'} or not isinstance(data['endpoint'], str):
            raise ValueError('invalid config')
        return valid_endpoint(data['endpoint'])
    except (OSError, ValueError) as exc:
        raise Unavailable('Invalid public activation endpoint configuration.') from exc


def request_license(endpoint, key, hwid, bind):
    url = valid_endpoint(endpoint) + ('/v1/activate' if bind else '/v1/verify')
    request = urllib.request.Request(url, data=json.dumps({'key': key, 'hwid': hwid}).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=20) as response:
            raw = response.read(8193)
        if len(raw) > 8192:
            raise ValueError('large response')
        record = json.loads(raw)
        if (not isinstance(record, dict) or record.get('authorized') is not True
                or record.get('hwid') != hwid or type(record.get('max_devices')) is not int
                or record['max_devices'] < 1):
            raise ValueError('invalid response')
        return {'registered_hwids': [hwid], 'company': str(record.get('company', '')),
                'max_devices': record['max_devices'], 'note': ''}
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise Denied('License is invalid, expired, revoked, or has no available device slot.') from exc
        raise Unavailable('Activation service is unavailable. Please retry.') from exc
    except (OSError, ValueError) as exc:
        raise Unavailable('Cannot verify the activation service response.') from exc
