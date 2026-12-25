"""HP Firmware Library selections. Only Download Now may change the saved choice."""
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import hp_bios_download as hp


def _root():
    local = os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local'
    return Path(local) / 'R1_BIOS_TOOL' / 'Firmware' / 'HP'


def _valid_board(board):
    return re.fullmatch(r'[0-9A-F]{4}', board) and board not in ('0000', 'FFFF')


def _read_record(folder):
    try:
        with (folder / 'selection.json').open('rb') as stream:
            data = stream.read(65537)
        if len(data) <= 65536:
            record = json.loads(data)
            if isinstance(record, dict) and record.get('board') == folder.name:
                return record
    except (OSError, ValueError, RecursionError):
        pass
    return {}


@dataclass
class PendingDownload:
    package: hp.Package
    staging: TemporaryDirectory

    def publish(self):
        # The picker calls this only after rechecking the active DMI source.
        # Both renames are local; a failed download cannot displace a good selection.
        with self.staging as directory:
            stage = Path(directory)
            (stage / f'{self.package.number}.exe').replace(stage.parent / f'{self.package.digest}.exe')
            (stage / 'selection.json').replace(stage.parent / 'selection.json')


def prepare_download(identity, board, models, package, cancelled, progress):
    board = board.upper()
    if not _valid_board(board) or (identity.board and identity.board.upper() != board):
        raise hp.HPError('HP System ID changed. Run the lookup again.')
    names = {hp._model_key(name) for name in models}
    model = hp._model_key(identity.model)
    if model and model not in names:
        raise hp.HPError('HP model does not match this catalog.')
    folder = _root() / board
    folder.mkdir(parents=True, exist_ok=True)
    staging = TemporaryDirectory(dir=folder, prefix='.download-', ignore_cleanup_errors=True)
    try:
        hp.download(package, staging.name, cancelled, progress)
        # Only a model-only search proves the model resolves to ONE System ID.
        # Preserve those exact matches when selecting another release for that board.
        previous = _read_record(folder).get('resolved_models', [])
        resolved = {name for name in names if isinstance(previous, list) and name in previous}
        if not identity.board and model:
            resolved.add(model)
        record = {'board': board, 'models': sorted(names), 'resolved_models': sorted(resolved),
                  'package': asdict(package)}
        (Path(staging.name) / 'selection.json').write_text(json.dumps(record), encoding='utf-8')
        if cancelled():
            raise hp.HPError('Download cancelled.')
        return PendingDownload(package, staging)
    except Exception:
        staging.cleanup()
        raise


def saved_selection(identity):
    """Read only local metadata, never guess from a filename or query HP on open."""
    board = identity.board.upper()
    model = hp._model_key(identity.model)
    if (board and not _valid_board(board)) or (not board and not model):
        return None
    folders = [_root() / board] if board else _root().glob('????')
    match = None
    for folder in folders:
        if not _valid_board(folder.name):
            continue
        record = _read_record(folder)
        names = record.get('models' if board else 'resolved_models')
        if not record or (model and (not isinstance(names, list) or model not in names)):
            continue
        if match is not None:
            return None  # Ambiguous model-only match.
        try:
            package = hp.Package(**record['package'])
            if (not re.fullmatch(r'sp[0-9]{1,9}', package.number)
                    or not re.fullmatch(r'[0-9a-f]{64}', package.digest)
                    or type(package.size) is not int or not 0 < package.size <= hp.MAX_PACKAGE):
                return None
        except (KeyError, TypeError):
            return None
        match = (folder.name, package)
    return match


def verified_copy(selection, workspace, cancelled):
    """Stage a verified private copy; RG extracts beside its input and cleans that workspace."""
    board, package = selection
    source = _root() / board / f'{package.digest}.exe'
    destination = Path(workspace) / f'{package.number}.exe'
    if not source.is_file() or source.stat().st_size != package.size:
        raise hp.HPError('Saved HP BIOS is missing or incomplete. Download it again.')
    digest = hashlib.sha256()
    with source.open('rb') as incoming, destination.open('xb') as outgoing:
        while block := incoming.read(128 << 10):
            if cancelled():
                raise hp.HPError('Load cancelled.')
            digest.update(block)
            outgoing.write(block)
    if destination.stat().st_size != package.size or digest.hexdigest() != package.digest:
        raise hp.HPError('Saved HP BIOS failed verification. Download it again.')
    hp._verify_publisher(destination)
    return destination
