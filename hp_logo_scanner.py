"""HP firmware image gallery. Decode pictures only; never execute or flash a backup.

Each valid occurrence has a separate entry. Suggested uses describe a resource,
not which graphic the hardware has selected or whether it is factory artwork.
"""
import re
from uuid import UUID

from dmi_extractor import DMIExtractor
from hp_dmi_extractor import HPDMIExtractor
from firmware_logo_core import (
    FirmwareImageScanner, MAX_INPUT, MAX_STREAM, MAX_EXPANDED, ScanCancelled, ScanError,
    ScanResult, Logo, _FFS2, _LZMA,
)


CATEGORIES = (
    'Boot logo', 'Battery', 'Charging', 'Sign-in', 'Setup UI', 'Security',
    'Warning', 'Information', 'Regulatory', 'Other icon', 'Unknown',
)


_MAX_STREAM = MAX_STREAM
_MAX_EXPANDED = MAX_EXPANDED
_FREEFORM, _UI, _RAW = 0x02, 0x15, 0x19

# Observed on the HP sample set. These describe resource slots, not the picture,
# platform identity, active selection or authenticity of the image they contain.
_LOGO_SLOTS = {
    UUID('f9f77f1e-01a7-4ed0-ad0a-0ef426ff3fa8').bytes_le,
    UUID('a44de0a0-2dfa-400c-a707-6d3d67622a8a').bytes_le,
    UUID('49e6875b-cf8b-4937-8197-f0e3577133f2').bytes_le,
}
_LOGO_LABELS = {'logo', 'boot logo', 'bootlogo', 'hp logo', 'hplogo', 'custom logo', 'customlogo'}
_BATTERY = {
    UUID('64a90f93-71ad-cf4d-9c73-cc0a0a725163').bytes_le,
    UUID('d14bffd3-4ec7-4f91-adab-0cfd2d14657f').bytes_le,
}
_CHARGING = {
    UUID('fc41c016-bf28-db49-9aba-1fe3643c428e').bytes_le,
    UUID('db1a4499-b568-43bf-9f3e-7412c711b048').bytes_le,
}
_SIGN_IN = UUID('14702e6f-73fb-46d5-bf5b-f0ad781a17b7').bytes_le
_SETUP = UUID('a97c91d0-6feb-4555-b0da-4e79ec009d68').bytes_le
_SECURITY = UUID('6e7e47dd-c898-ed47-b59a-7f80a622b214').bytes_le
_HP_MUD = HPDMIExtractor.HP_GUIDS['HP_MUD']
_HP_MARKERS = (_HP_MUD, b'HP_MUD', b'HP Inc.', b'Hewlett-Packard', b'Hewlett Packard',
               b'HP System Board', b'HP BIOS')


def _identity(data):
    # No filename hints: a non-HP backup named HP.bin must not enable HP tools.
    if not any(marker in data for marker in _HP_MARKERS) or DMIExtractor.detect_brand(data) != 'HP':
        raise ScanError('This scanner requires an identifiable HP BIOS backup.')
    if data.count(_HP_MUD) > 128:
        return ''
    models = set()
    for _, block in HPDMIExtractor._find_guid_blocks(data, _HP_MUD):
        strings = HPDMIExtractor._decode_utf16le_strings(block) + HPDMIExtractor._decode_ascii_strings(block)
        model = HPDMIExtractor._find_hp_model(strings)
        if model and re.fullmatch(r'HP [A-Za-z0-9 .()+-]{3,72}', model) and re.search(r'\d', model):
            models.add(model)
    return next(iter(models)) if len(models) == 1 else ''


def _resource_use(kind, slot, sections):
    """Use the file identifier and human-readable UI section, not raw image size."""
    if slot in _BATTERY:
        return 'Battery', 'Battery indicator', 'HP battery resource'
    if slot in _CHARGING:
        return 'Charging', 'Charging / adapter', 'HP charging message resource'
    if slot == _SIGN_IN:
        return 'Sign-in', 'Sign-in graphic', 'HP sign-in interface'
    if slot == _SETUP:
        return 'Setup UI', 'Setup control', 'HP setup interface'
    if slot == _SECURITY:
        return 'Security', 'Security graphic', 'HP security interface'
    if kind != _FREEFORM:
        return None
    for tag, _, _, part in sections:
        if tag != _UI or not 2 <= len(part) <= 128 or len(part) % 2:
            continue
        label = bytes(part).decode('utf-16-le', errors='replace').rstrip('\0').strip().casefold()
        if label in _LOGO_LABELS or label in ('splash', 'splash screen', 'startup logo'):
            evidence = 'HP resource + logo label' if slot in _LOGO_SLOTS else 'Logo label'
            title = 'Custom boot logo' if 'custom' in label else 'Boot logo'
            return 'Boot logo', title, evidence
        for token, category in [('charg', 'Charging'), ('adapter', 'Charging'), ('battery', 'Battery'),
                                ('warning', 'Warning'), ('shield', 'Security'), ('regulatory', 'Regulatory')]:
            if token in label:
                return category, category, 'Firmware image label'
    if slot in _LOGO_SLOTS:
        return 'Boot logo', 'Boot logo', 'HP resource ID'
    return None


def _classify(picture, role):
    w, h = picture.width, picture.height
    if role:
        category, title, reason = role
        if category == 'Setup UI':
            if w >= 640 and h >= 480:
                title = 'Setup background'
            elif h >= 3 * w:
                title = 'Status icons'
            elif w > 4 * h:
                title = 'Setup bar'
        elif category == 'Sign-in':
            title = 'Sign-in prompt' if w > 2 * h else 'User accounts'
        elif category == 'Security':
            # Distinguish triangular alert badges from shields and the round
            # information mark. Ambiguous graphics stay in the parent group.
            alpha = picture.alpha
            if alpha and w > h and w >= 64:
                return 'Warning', 'Warning symbol', 'Security interface · alert shape'
            if alpha and w == h:
                top_left = alpha[(h // 8) * w + w // 8]
                bottom = alpha[(h * 7 // 8) * w + w // 2]
                if top_left > 160 and bottom < 32:
                    if sum(picture.rgb[2::3]) > sum(picture.rgb[0::3]):
                        return 'Information', 'Information badge', 'Security interface · blue corner badge'
                    return 'Warning', 'Warning badge', 'Security interface · corner badge'
                if top_left < 40 and bottom > 160 and w >= 48:
                    return 'Information', 'Information symbol', 'Security interface · round icon'
            title = 'Security shield' if w == h else title
        return category, title, reason
    if picture.format == 'JPEG' and (w, h) == (800, 480):
        luminance = picture.as_image().convert('L').histogram()
        if sum(luminance[239:]) > w * h * 0.72:
            return 'Regulatory', 'Compliance label', 'Likely HP e-label · light background and layout'
    if picture.format == 'ICO' or max(w, h) <= 64:
        return 'Other icon', 'Interface icon', 'Small graphic · use not identified'
    return 'Unknown', 'Unidentified image', 'No known resource label'


class _Scanner(FirmwareImageScanner):
    brand = 'HP'
    categories = CATEGORIES
    identify = staticmethod(_identity)
    classify = staticmethod(_classify)

    def __init__(self, cancelled, progress):
        super().__init__(cancelled, progress, max_stream=_MAX_STREAM, max_expanded=_MAX_EXPANDED)

    def regions(self, kind, slot, base, body, sections):
        use = _resource_use(kind, slot, sections)
        if not use:
            return
        if use[0] in ('Setup UI', 'Security', 'Sign-in'):
            yield base, base + len(body), use
        elif kind == _FREEFORM:
            for tag, offset, _, part in sections:
                if tag == _RAW:
                    yield base + offset, base + offset + len(part), use


def scan_hp_logos(data: bytes, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _Scanner(cancelled, progress).scan(data)


def scan_file(path, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _Scanner(cancelled, progress).scan_file(path)
