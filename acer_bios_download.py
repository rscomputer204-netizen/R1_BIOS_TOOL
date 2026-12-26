"""Acer public model page, not serial/SNID lookup. Return only BIOS ZIPs."""
import re

import hp_bios_download as hp
import model_bios_download as shared

PAGE = 'https://www.acer.com/us-en/support/product-support/'
BASE = 'https://global-download.acer.com/'
LINES = {name.upper(): name for name in (
    'Aspire', 'Nitro', 'Predator', 'Swift', 'TravelMate', 'Spin', 'Extensa', 'ConceptD', 'Veriton',
)}
CODE = re.compile(r'[A-Z]{1,6}[0-9]{1,4}[A-Z]{0,2}-[0-9]{2,4}[A-Z]{0,3}')
VERSION = re.compile(r'[0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?')
DATA = re.compile(r'<script\b[^>]{0,500}\bid=["\']ssr-preloaded-data["\'][^>]*>(.*?)</script>', re.S | re.I)


def valid_board(board):
    if not isinstance(board, str):
        return False
    line, _, code = board.partition('_')
    return line in LINES and bool(CODE.fullmatch(code))


def display_model(board):
    if not valid_board(board):
        raise hp.HPError('Invalid Acer product model.')
    line, code = board.split('_')
    return LINES[line] + ' ' + code


def from_dmi(info):
    details = shared.details(info, 'Acer')
    identifiers = set()
    lines = set()
    for field in ('System Model', 'Product Name', 'Model'):
        value = shared.clean(details.get(field)).removeprefix('ACER ')
        if not value:
            continue
        if not re.fullmatch(r'[A-Z0-9 _-]+', value):
            raise hp.HPError('Invalid Acer product model.')
        tokens = value.replace('_', ' ').split()
        lines.update(token for token in tokens if token in LINES)
        identifiers.update(token for token in tokens if CODE.fullmatch(token))
    if len(lines) != 1 or len(identifiers) != 1:
        raise hp.HPError('Confirm the exact Acer series and model (for example Aspire A515-56).')
    board = lines.pop() + '_' + identifiers.pop()
    return shared.Target('Acer', board, display_model(board))


def catalog_url(board):
    return PAGE + display_model(board).replace(' ', '_')


def validate_release(pkg):
    if pkg.brand != 'Acer' or not valid_board(pkg.board) or not VERSION.fullmatch(pkg.version):
        raise hp.HPError('Invalid Acer model or release.')
    filename = f'BIOS_Acer_{pkg.version}_A_A.zip'
    prefix = BASE + 'GDFiles/BIOS/BIOS/' + filename + '?acerid='
    suffix = ('&Step1=&Step2=&Step3=' + pkg.board.replace('_', '%20')
              + '&OS=ALL&LC=en&BC=ACER&SC=PA_6')
    if (pkg.filename != filename or pkg.number != 'ZIP ' + pkg.version
            or not pkg.url.startswith(prefix) or not pkg.url.endswith(suffix)
            or not re.fullmatch(r'[0-9]{15,20}', pkg.url[len(prefix):-len(suffix)])):
        raise hp.HPError('Unrecognized Acer package source or model.')


def parse_catalog(target, page):
    if target.brand != 'Acer' or target.model != display_model(target.board):
        raise hp.HPError('The Acer model changed.')
    found = list(DATA.finditer(page))
    if len(found) != 1:
        raise hp.HPError('No unambiguous product page. Check the exact model on Acer Support.')
    data = shared.read_json(found[0][1])
    catalog = data.get('globalDownload') if isinstance(data, dict) else None
    hits = catalog.get('hits') if isinstance(catalog, dict) else None
    if not isinstance(hits, list) or len(hits) != 1 or not isinstance(hits[0], dict):
        raise hp.HPError('Acer did not identify one matching product.')
    product = hits[0].get('_source')
    if not isinstance(product, dict) or shared.clean(product.get('title')) != target.model.upper():
        raise hp.HPError('Acer returned a different model. Nothing was selected.')
    details = shared.read_json(product.get('global_download_details'))
    bios = details.get('bios') if isinstance(details, dict) else None
    files = bios.get('files') if isinstance(bios, dict) else None
    if not isinstance(files, list) or not files:
        raise hp.HPError(f'Acer lists no BIOS for {target.model}. Other downloads were not selected.')
    releases = []
    candidates = []
    for item in files:
        if not isinstance(item, dict) or item.get('category') != 'BIOS' or item.get('vendor') != 'Acer':
            continue
        version = str(item.get('version', ''))
        if not VERSION.fullmatch(version):
            continue
        releases.append(shared.release_key(version))
        size = str(item.get('size', ''))
        link = item.get('link')
        if not re.fullmatch(r'[0-9]{1,9}', size) or not isinstance(link, str):
            continue
        try:
            package = shared.ModelPackage(
                'ZIP ' + version, f'Acer {target.model} BIOS - ZIP only', version,
                shared.catalog_date(item.get('date')), int(size), '', BASE + link.replace(' ', '%20'),
                False, 'Acer', target.board, f'BIOS_Acer_{version}_A_A.zip',
            )
            shared.validate(package, saved=False)
        except ValueError:
            continue
        candidates.append(package)
    return shared.finish_catalog(target, candidates, releases)


def search(identity, cancelled=lambda: False):
    return parse_catalog(identity, shared.fetch_catalog(catalog_url(identity.board), cancelled))


def download(package, folder, cancelled=lambda: False, progress=lambda value: None):
    if package.brand != 'Acer':
        raise hp.HPError('Not an Acer package.')
    return shared.download(package, folder, cancelled, progress)
