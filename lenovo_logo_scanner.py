"""Read-only Lenovo firmware graphics. Suggested roles do not imply an active splash.

The same splash resource can contain brand artwork and certification marks.
Keep each physical occurrence separate and leave unfamiliar icons unassigned.
"""
import re
from uuid import UUID

from dmi_extractor import DMIExtractor
from firmware_logo_core import FirmwareImageScanner, MAX_INPUT, ScanCancelled, ScanError, ScanResult


CATEGORIES = (
    'Boot logo', 'Brand logo', 'Battery', 'Temperature', 'Lock warning', 'Charging',
    'Setup logo', 'Boot devices', 'Setup UI', 'Startup text', 'Sign-in', 'Security',
    'Warning', 'Regulatory', 'Other icon', 'Unknown',
)

# Only display model tokens, never DMI serials, product keys or file paths.
_MODEL = re.compile(
    rb'\b(?:ThinkPad (?:[A-Z][0-9]{2,3}[a-z]?|X1 (?:Carbon|Yoga|Nano|Extreme))'
    rb'|ThinkBook [0-9]{2}[a-z]?|IdeaPad [A-Z0-9]{2,4}|Legion [0-9][A-Z]?|Yoga [A-Z]?[0-9]{2,3})'
    rb'(?: Gen [0-9]{1,2})?\b', re.I,
)
# These BIOS families can cover more than one model. Do not guess an exact model
# from a shared release ID, e.g. R1EET is shared by the E14/E15/R14 Gen 2.
_FAMILIES = {
    b'N24ET': 'ThinkPad T480',
    b'N1QET': 'ThinkPad T470 / 25 family',
    b'N32ET': 'ThinkPad X1 Carbon Gen 9 / X1 Yoga Gen 6 family',
    b'R1EET': 'ThinkPad E14 / E15 / R14 Gen 2 family',
}
_MARKERS = (b'LENOVO', b'Lenovo', b'ThinkPad', b'ThinkBook', b'ThinkCentre', b'IdeaPad')


def _identity(data):
    if not any(tag in data for tag in _MARKERS) or DMIExtractor.detect_brand(data) != 'Lenovo':
        raise ScanError('This scanner requires an identifiable Lenovo BIOS backup.')
    models = set()
    for match in _MODEL.finditer(data):
        models.add(match[0].decode('ascii'))
        if len(models) > 1:
            break
    if len(models) == 1:
        return next(iter(models))
    hints = [label for tag, label in _FAMILIES.items() if tag in data]
    return hints[0] if len(hints) == 1 else ''


# Map known firmware resource IDs and readable UI names to the same role.
# The identifier is a hint about the container, not a fixed byte position.
_MODULES = {
    UUID('37087b94-ef41-4977-93e2-3f6adfdd06e1').bytes_le: 'lenovosplashdxe',
    UUID('418e3259-ae5a-4f09-8936-74c78ba27d6c').bytes_le: 'statusbundle',
    UUID('c7351a96-9215-4026-bcbd-12d6e7db36e9').bytes_le: 'systemformbrowsermetroviewdxe',
    UUID('f310c41a-f0f2-49e6-8af5-4b2f6eb495b5').bytes_le: 'lenovosetupstartupdxegui',
    UUID('478c92a0-2622-42b7-a65d-5894169e4d24').bytes_le: 'elabel',
    UUID('73dab30f-3f9c-4160-b064-439ce16c3ede').bytes_le: 'systembootmanagerdxe',
    UUID('83410fc1-2c86-470a-af66-3966a1ed42bd').bytes_le: 'phamtsupport',
    UUID('ee30fd26-1524-4ca2-b56d-345830dc9cdb').bytes_le: 'lenovofingerprintcp',
    UUID('aa382865-12b0-44e5-a731-6def4df34ce7').bytes_le: 'lenovopromptservice',
    UUID('72f9bdac-8ecc-4dea-8ab1-5b593333148f').bytes_le: 'lenovosecuresuiteapp',
}
_MODULE_ROLES = {
    'lenovosplashdxe': ('Splash', 'Splash artwork', 'Lenovo splash resource'),
    'statusbundle': ('Other icon', 'Status graphic', 'Shared status resource'),
    'systemformbrowsermetroviewdxe': ('Setup UI', 'Setup control', 'Setup form browser'),
    'lenovosetupstartupdxegui': ('Boot devices', 'Boot device', 'Setup startup menu'),
    'elabel': ('Regulatory', 'E-label artwork', 'Lenovo regulatory screen'),
    'systembootmanagerdxe': ('Startup text', 'Startup prompt', 'Boot manager resource'),
    'phamtsupport': ('Startup text', 'Shortcut prompt', 'Startup shortcut'),
    'lenovofingerprintcp': ('Sign-in', 'Fingerprint UI', 'Fingerprint interface'),
    'lenovopromptservice': ('Startup text', 'Prompt element', 'Lenovo prompt service'),
    'lenovosecuresuiteapp': ('Security', 'Security UI', 'Lenovo Secure Suite'),
}
_LABELS = {
    'logo', 'lenovologo', 'bootlogo', 'customlogo', 'custombootlogo',
    'splash', 'splashscreen', 'startuplogo', 'oemlogo',
}

# Fingerprints are of individual, visually reviewed graphics only. In particular
# the three 400 x 400 icons share both dimensions and container. They must not
# be classified by size or position in the list. Unknown variants stay visible.
_RECOGNIZED = {
    'b923ec82c57afe3c70de0fc732e7267b18a3f8815fbedf401583182d66522230': ('Brand logo', 'Lenovo · white'),
    'bdc88c064b7419c2d18567bb72c8cf80eb2fab9e88145ccbe154a8127f5f3619': ('Brand logo', 'TianoCore'),
    'f14a962f9daa8f21ea8b901cca1472a249e50a90a8473225ec4aa220e200193e': ('Brand logo', 'Phoenix logo'),
    '1cb25de7c51774fe5a854ae776dadbf4abef7222532ec0998c5c8572bc9e075d': ('Brand logo', 'Phoenix badge'),
    '4f2812a946f552be80fa1e164bf403a8d029cd287b95f58757481cd50ef78de7': ('Lock warning', 'Lock warning'),
    'f3e838b8224b7f48ab27f76416590db9e71a19ca753d4327f280e41074a567d8': ('Battery', 'Low battery'),
    '7abd620efbd9f31044491ae7d6f01df474e6e08a763598b444a5a0a59b6911e6': ('Temperature', 'Temperature alert'),
    'bd68793ee56695f239b027d8911235bca6f87d2f447dc4d198d1e80fd64a014b': ('Setup logo', 'ThinkPad setup'),
    '1e47e336590096340fe4faf38434f11751cc91b287c0a2325ba87a4595f9b96f': ('Setup logo', 'Lenovo setup'),
    '85ce8f37c02a6267d40e9c78d9e4f73854d1364ddd594c24c47e7d59b48cde71': ('Boot devices', 'Optical drive'),
    '98273cdff1b7c6827ab540081b77a2a9337f09598662ae4298e4ac9ddf81b647': ('Boot devices', 'USB hard drive'),
    '98d85e34f689cdb20bd0f9dc7f7c486955dd5c5a97708795cdec87fedf11d993': ('Boot devices', 'USB floppy'),
    '7000e92dda71622f6f96a9b94a13a2a12ab80cabf014cb0a2249a526074f6d07': ('Boot devices', 'USB optical drive'),
    '9446c0d241a4bbc849a9f29cb965876d2f56019b98b4c88224e74517de70e77c': ('Boot devices', 'Command console'),
    '3c6704becc5a88455760ea6f9ec5abb7aff907b74dfaa245f9e1ef60062960d2': ('Boot devices', 'Network boot'),
    'bc7f08d4f37368a9043961a62ecc52afc987637608451ab65de3e0794c67287d': ('Boot devices', 'Internal drive'),
    'b8d0e22361581d1f7fe22536736886a84edb932f676d8f66e2d3ccf63502ea34': ('Boot devices', 'Power control'),
    'cae3bb58632895fb51b33620b92d2d0de20c4662c2e95a530c186e158fea8bbf': ('Regulatory', 'TCO Certified'),
    'a91627c3bc0d03e5bc53d8422accb2a82125340ba9c6fdfb52849c58f59c0da4': ('Regulatory', 'TCO Certified'),
    'fde757c25d0450fdca4ac6432f6735c291240801fd3e692ec6600500c72f4285': ('Regulatory', 'TCO Certified'),
    '35657902742765335ee4edbb45f61924d2e26fba6bd2fc6f0565b61aeb66afc9': ('Regulatory', 'TCO Certified'),
    '6d0d158581776e23de5c24e85423e5bbbefa4a2baf7224d175f4bb1b399575d0': ('Regulatory', 'TCO Certified'),
    '24162d1ddd2ee1b51d6f54ed6ede84b5548591893860365778b29935ab0c0af4': ('Regulatory', 'TCO Certified'),
    '0ea627ef435b8286718879723f4993fa0013c0e8b97aa585e56fe5c85cbecc35': ('Regulatory', 'TCO Certified'),
}


def _label_role(label):
    if label in _MODULE_ROLES:
        return _MODULE_ROLES[label]
    if label in _LABELS:
        title = 'Custom boot logo' if 'custom' in label else 'Boot logo'
        return 'Boot logo', title, 'Firmware logo label'
    for keyword, category in (
        ('charging', 'Charging'), ('charger', 'Charging'), ('battery', 'Battery'),
        ('temperature', 'Temperature'), ('thermal', 'Temperature'),
        ('lockwarning', 'Lock warning'), ('warning', 'Warning'), ('regulatory', 'Regulatory'),
    ):
        if keyword in label:
            return category, category, 'Firmware image label'
    return None


def _module_role(slot, sections):
    name = _MODULES.get(slot)
    if name:
        return _MODULE_ROLES[name]
    for tag, _, _, part in sections:
        if tag == 0x15 and 2 <= len(part) <= 128 and len(part) % 2 == 0:
            name = bytes(part).decode('utf-16-le', 'replace').strip('\0 ').casefold()
            role = _label_role(re.sub(r'[ _.-]', '', name))
            if role:
                return role
    return None


def _classify(picture, hint):
    exact = _RECOGNIZED.get(picture.sha256)
    if exact:
        category, title = exact
        return category, title, 'Matches a reviewed Lenovo image'
    if hint and hint[0] == 'Splash':
        # The splash module also contains TCO badges. A module ID alone (or a
        # matching aspect ratio without the module) is not enough for a logo.
        w, h = picture.width, picture.height
        if w >= 240 and 2.3 * h <= w <= 6 * h:
            return 'Boot logo', 'Boot logo', 'Lenovo splash · wide artwork'
        return 'Unknown', 'Splash artwork', 'Other splash graphic · use unknown'
    if hint:
        return hint
    if picture.format == 'ICO' or max(picture.width, picture.height) <= 64:
        return 'Other icon', 'Interface icon', 'Small graphic · use unknown'
    return 'Unknown', 'Unidentified image', 'No known resource label'


class _LenovoScanner(FirmwareImageScanner):
    brand = 'Lenovo'
    categories = CATEGORIES
    read_standard = True
    identify = staticmethod(_identity)
    classify = staticmethod(_classify)

    def regions(self, kind, slot, base, body, sections):
        role = _module_role(slot, sections)
        if not role:
            return
        if kind == 2:
            # Freeform files may contain raw images beside unrelated metadata.
            for tag, offset, _, part in sections:
                if tag == 0x19:
                    yield base + offset, base + offset + len(part), role
        else:
            # A driver may contain an entire menu of embedded pictures.
            yield base, base + len(body), role


def scan_lenovo_logos(data: bytes, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _LenovoScanner(cancelled, progress).scan(data)


def scan_file(path, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _LenovoScanner(cancelled, progress).scan_file(path)
