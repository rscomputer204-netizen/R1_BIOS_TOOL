"""Exact-model laptop and all-in-one BIOS catalog from ASUS Support."""
import re
from urllib.parse import urlencode

import hp_bios_download as hp
import model_bios_download as shared

API = 'https://www.asus.com/support/webapi/ProductV2/GetPDBIOS'
BASE = 'https://dlcdnets.asus.com'
MODEL = re.compile(r'[A-Z]{1,3}[0-9]{3,4}[A-Z][A-Z0-9]{0,3}')
VERSION = re.compile(r'[0-9]{3,4}')
URL = re.compile(r'https://dlcdnets\.asus\.com/pub/ASUS/(?:nb|GamingNB|All-In-One)/'
                 r'(?:Image/BIOS/[0-9]{1,10}|[A-Z0-9]{5,11})/([a-zA-Z0-9_.-]{5,100})')


def valid_board(board):
    return isinstance(board, str) and bool(MODEL.fullmatch(board))


def from_dmi(info):
    details = shared.details(info, 'ASUS')
    codes = set()
    for key in ('Board Model', 'System Model', 'Product Name', 'Model'):
        value = shared.clean(details.get(key))
        if not value:
            continue
        if not re.fullmatch(r'[A-Z0-9 _.-]+', value):
            raise hp.HPError('Invalid ASUS model. Confirm the board code first.')
        codes.update(t for t in re.split(r'[ _.-]+', value) if valid_board(t))
    if len(codes) != 1:
        raise hp.HPError('One unambiguous ASUS board model is required (for example X513EA).')
    board = codes.pop()
    return shared.Target('ASUS', board, board)


def catalog_url(board):
    if not valid_board(board):
        raise hp.HPError('Invalid ASUS board code.')
    return API + '?' + urlencode({
        'cpu': '', 'model': board, 'pdhashedid': '', 'pdid': '99999',
        'siteID': 'www', 'sitelang': '', 'website': 'global',
    })


def validate_release(pkg):
    match = URL.fullmatch(pkg.url)
    if (pkg.brand != 'ASUS' or not valid_board(pkg.board) or not VERSION.fullmatch(pkg.version)
            or not match or match[1] != pkg.filename):
        raise hp.HPError('Invalid ASUS download source or model.')
    # The official E3202WBA catalog explicitly lists the A3202WBA payload.
    codes = [pkg.board]
    if pkg.board == 'E3202WBA':
        codes.append('A3202WBA')
    if pkg.url.rsplit('/', 2)[1] not in codes and not re.search(r'/Image/BIOS/[0-9]+/[^/]+$', pkg.url):
        raise hp.HPError('ASUS package folder does not match the board.')
    if pkg.archive:
        valid = any(pkg.filename == f'{code}AS{pkg.version}.zip' for code in codes)
        package_id = 'EZ ' + pkg.version
    else:
        valid = any(re.fullmatch(rf'ASUS_{code}_{pkg.version}_BIOS_Update(?:_[0-9]{{1,3}})?\.exe',
                                 pkg.filename) for code in codes)
        package_id = 'Win ' + pkg.version
    if not valid or pkg.number != package_id:
        raise hp.HPError('ASUS package name does not match the model and version.')


def parse_catalog(target, data):
    result = data.get('Result') if isinstance(data, dict) and data.get('Status') == 'SUCCESS' else None
    if (target.brand != 'ASUS' or not valid_board(target.board) or target.model != target.board
            or not isinstance(result, dict) or shared.clean(result.get('Model')) != target.board
            or not isinstance(result.get('Obj'), list)):
        raise hp.HPError('The ASUS catalog did not confirm this exact board model.')
    candidates = []
    releases = []
    for group in result['Obj']:
        if not isinstance(group, dict) or not isinstance(group.get('Files'), list):
            continue
        category = group.get('Name')
        if category not in ('BIOS Update (Windows)', 'BIOS'):
            continue
        windows = category == 'BIOS Update (Windows)'
        for item in group['Files']:
            if not isinstance(item, dict) or str(item.get('IsRelease')) != '1':
                continue
            version = str(item.get('Version', ''))
            if not VERSION.fullmatch(version):
                continue
            releases.append(shared.release_key(version))
            address = item.get('DownloadUrl')
            path = address.get('Global') if isinstance(address, dict) else None
            digest = str(item.get('sha256', '')).lower()
            estimate = re.fullmatch(r'([0-9]{1,3}(?:\.[0-9]{1,3})?) MB', str(item.get('FileSize')))
            if not isinstance(path, str) or not estimate or not shared.SHA.fullmatch(digest):
                continue
            if not path.endswith('.exe' if windows else '.zip'):
                continue
            try:
                # ASUS rounds the displayed MiB. The digest pins exact bytes;
                # the actual byte length replaces this estimate after download.
                size = round(float(estimate[1]) * 1048576)
                kind = 'Windows' if windows else 'EZ Flash'
                number = ('Win ' if windows else 'EZ ') + version
                pkg = shared.ModelPackage(
                    number, f'ASUS {target.model} BIOS - {kind}', version,
                    shared.catalog_date(item.get('ReleaseDate')), size, digest, BASE + path,
                    False, 'ASUS', target.board, path.rsplit('/', 1)[-1],
                )
                shared.validate(pkg, saved=False)
            except ValueError:
                continue
            candidates.append(pkg)
    if releases and not candidates:
        raise hp.HPError('No supported ASUS BIOS with a published SHA-256 for this model. Check ASUS Support.')
    return shared.finish_catalog(target, candidates, releases)


def search(identity, cancelled=lambda: False):
    page = shared.fetch_catalog(catalog_url(identity.board), cancelled)
    return parse_catalog(identity, shared.read_json(page))


def download(package, folder, cancelled=lambda: False, progress=lambda value: None):
    if package.brand != 'ASUS':
        raise hp.HPError('Not an ASUS package.')
    return shared.download(package, folder, cancelled, progress)
