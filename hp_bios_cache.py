"""Local firmware selections. Only Download Now changes the saved choice."""
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import hp_bios_download as hp
import model_bios_download as model_catalog

SUPPORTED_BRANDS = ('HP', 'Dell', 'Lenovo', *model_catalog.BRANDS)


def _root(brand='HP'):
    if brand not in SUPPORTED_BRANDS:
        raise ValueError('Unsupported firmware library.')
    local = os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local'
    return Path(local) / 'R1_BIOS_TOOL' / 'Firmware' / brand


def _valid_board(board):
    return re.fullmatch(r'[0-9A-F]{4}', board) and board not in ('0000', 'FFFF')


def _valid_group(ids, brand):
    if not ids or len(set(ids)) != len(ids):
        return False
    if brand in model_catalog.BRANDS:
        return len(ids) == 1 and hp.provider_for(brand).valid_board(ids[0])
    if brand == 'Lenovo':
        # A Lenovo model index entry can pin one installer for multiple Machine Types.
        from lenovo_bios_download import TYPE
        return all(TYPE.fullmatch(item) and item != '0000' for item in ids)
    # HP and Dell search only return releases shared by ALL matching System IDs.
    limit = hp.MAX_MATCHED_BOARDS if brand == 'HP' else (12 if brand == 'Dell' else 1)
    return len(ids) <= limit and all(map(_valid_board, ids))


def _target(identity, brand):
    """Return the catalog ID, exact model key and any required BIOS family."""
    provider = hp.provider_for(brand)
    if brand in model_catalog.BRANDS:
        if not isinstance(identity, model_catalog.Target) or identity.brand != brand:
            raise hp.HPError('Firmware vendor mismatch.')
        confirmed = provider.from_dmi({'Brand': brand, 'Details': {'System Model': identity.model}})
        if confirmed != identity:
            raise hp.HPError('Firmware model mismatch.')
        return identity.board, identity.model.upper(), ''
    if brand == 'Lenovo':
        machine = identity.machine.upper()
        family = identity.family
        if family and not provider.FAMILY_CODE.fullmatch(family):
            raise provider.LenovoError('Invalid Lenovo BIOS family.')
        if not machine and not family:
            raise provider.LenovoError('Confirm the Lenovo Machine Type or BIOS ID first.')
        return machine, provider._key(identity.model), family
    return identity.board.upper(), provider._model_key(identity.model), ''


def _filename(package, brand):
    if brand in model_catalog.BRANDS:
        if not isinstance(package, model_catalog.ModelPackage) or package.brand != brand:
            raise hp.HPError('Package vendor mismatch.')
        return model_catalog.validate(package)
    if (not re.fullmatch(r'[0-9a-f]{64}', package.digest)
            or type(package.size) is not int or not 0 < package.size <= hp.MAX_PACKAGE):
        raise hp.HPError(f'Invalid {brand} package metadata.')
    if brand in ('Dell', 'Lenovo'):
        return hp.provider_for(brand).package_filename(package)
    if type(package) is not hp.Package or not re.fullmatch(r'sp[0-9]{1,9}', package.number):
        raise hp.HPError('Invalid HP SoftPaq.')
    return package.number + '.exe'


def _read_record(folder, brand):
    try:
        with (folder / 'selection.json').open('rb') as stream:
            data = stream.read(65537)
        if len(data) <= 65536:
            record = json.loads(data)
            # Older HP selections predate the brand field.
            if (isinstance(record, dict) and record.get('brand', 'HP') == brand
                    and record.get('board') == folder.name):
                return record
    except (OSError, ValueError, RecursionError):
        pass
    return {}


@dataclass
class PendingDownload:
    package: hp.Package
    staging: TemporaryDirectory
    filename: str

    def publish(self):
        # The picker calls this only after rechecking the active DMI source.
        # Both renames are local; a failed download cannot displace a good selection.
        with self.staging as directory:
            stage = Path(directory)
            suffix = Path(self.filename).suffix.lower()
            (stage / self.filename).replace(stage.parent / f'{self.package.digest}{suffix}')
            (stage / 'selection.json').replace(stage.parent / 'selection.json')


def prepare_download(identity, board, models, package, cancelled, progress, *, brand='HP'):
    root = _root(brand)
    provider = hp.provider_for(brand)
    target, model, family = _target(identity, brand)
    ids = sorted(board.upper().split(' / '))
    if not _valid_group(ids, brand) or (target and ids != [target]):
        raise hp.HPError(f'{brand} target changed. Run the lookup again.')
    if brand in model_catalog.BRANDS:
        if (not isinstance(package, model_catalog.ModelPackage) or package.board != target
                or package.brand != brand or list(models) != [identity.model]):
            raise hp.HPError('The package does not belong to the current catalog.')
        names = {model}
        filename = model_catalog.validate(package, saved=False)
    else:
        model_key = provider._key if brand == 'Lenovo' else provider._model_key
        names = {model_key(name) for name in models}
        filename = _filename(package, brand)
    if (not target and not model) or (model and model not in names):
        raise hp.HPError(f'{brand} model does not match this catalog.')
    folder = root / '+'.join(ids)
    folder.mkdir(parents=True, exist_ok=True)
    staging = TemporaryDirectory(dir=folder, prefix='.download-', ignore_cleanup_errors=True)
    try:
        if brand in model_catalog.BRANDS:
            _, package = model_catalog.receive(package, staging.name, cancelled, progress)
        else:
            provider.download(package, staging.name, cancelled, progress)
        # A board-filtered search alone does not prove a model-only match.
        previous = _read_record(folder, brand)
        known = previous.get('resolved_models') if previous.get('family', '') == family else None
        resolved = {name for name in names if isinstance(known, list) and name in known}
        if not target and model:
            resolved.add(model)
        record = {
            'brand': brand, 'board': folder.name, 'models': sorted(names),
            'resolved_models': sorted(resolved), 'package': asdict(package),
        }
        if brand == 'Lenovo':
            # The catalog verified this family against its installer metadata.
            # Never infer compatibility from the installer name or a partial MTM.
            record['family'] = family
        (Path(staging.name) / 'selection.json').write_text(json.dumps(record), encoding='utf-8')
        if cancelled():
            raise hp.HPError('Download cancelled.')
        return PendingDownload(package, staging, filename)
    except Exception:
        staging.cleanup()
        raise


def saved_selection(identity, *, brand='HP'):
    """Look up a verified selection locally, never a filename guess or a new download."""
    root = _root(brand)
    provider = hp.provider_for(brand)
    try:
        board, model, family = _target(identity, brand)
    except ValueError:
        return None
    if (board and not _valid_group([board], brand)) or (not board and not model):
        return None
    folders = [root / board] if board else root.glob('????*')
    if board and brand in ('HP', 'Dell', 'Lenovo'):
        folders.extend(root.glob('????+*'))
    matches = []
    for folder in folders:
        ids = folder.name.split('+')
        if not _valid_group(ids, brand) or (board and board not in ids):
            continue
        record = _read_record(folder, brand)
        if brand == 'Lenovo' and record.get('family') != family:
            continue
        names = record.get('models' if board else 'resolved_models')
        if not record or (model and (not isinstance(names, list) or model not in names)):
            continue
        if matches and not board:
            return None  # Ambiguous model-only match.
        matches.append((folder, record))
    if not matches:
        return None
    try:
        # A confirmed ID can have both a direct and a common-package selection.
        folder, record = max(matches, key=lambda pair: (pair[0] / 'selection.json').stat().st_mtime_ns)
        if brand in model_catalog.BRANDS:
            package_type = model_catalog.ModelPackage
        elif brand == 'Lenovo':
            package_type = provider.LenovoPackage
        elif brand == 'Dell':
            package_type = provider.DellPackage
        else:
            package_type = hp.Package
        package = package_type(**record['package'])
        _filename(package, brand)
        if brand in model_catalog.BRANDS and (package.board != board or record.get('models') != [model]):
            return None
    except (KeyError, TypeError, ValueError, OSError):
        return None
    return folder.name.replace('+', ' / '), package


def verified_copy(selection, workspace, cancelled, *, brand='HP'):
    """Stage a verified private copy; RG extracts beside its input and cleans that workspace."""
    board, package = selection
    ids = board.split(' / ')
    if not _valid_group(ids, brand):
        raise hp.HPError(f'Invalid {brand} target.')
    filename = _filename(package, brand)
    destination = Path(workspace) / filename
    source = _root(brand) / '+'.join(ids) / f'{package.digest}{destination.suffix.lower()}'
    if brand in model_catalog.BRANDS:
        if package.board != board:
            raise hp.HPError('The saved model changed. Select the BIOS again.')
        return model_catalog.copy_checked(package, source, workspace, cancelled)
    if not source.is_file() or source.stat().st_size != package.size:
        raise hp.HPError(f'Saved {brand} BIOS is missing or incomplete. Download it again.')
    digest = hashlib.sha256()
    with source.open('rb') as incoming, destination.open('xb') as outgoing:
        while block := incoming.read(128 << 10):
            if cancelled():
                raise hp.HPError('Load cancelled.')
            digest.update(block)
            outgoing.write(block)
    if destination.stat().st_size != package.size or digest.hexdigest() != package.digest:
        raise hp.HPError(f'Saved {brand} BIOS failed verification. Download it again.')
    hp._verify_publisher(destination, brand)
    return destination
