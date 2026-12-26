"""Read-only Dell BIOS artwork scanner. No flash, firmware edits or active-logo claims."""
import re
from uuid import UUID

from dmi_extractor import DMIExtractor
from firmware_logo_core import FirmwareImageScanner, MAX_INPUT, ScanCancelled, ScanError, ScanResult


CATEGORIES = (
    'Boot logo', 'Battery', 'Adapter', 'Fan & cooling', 'USB & storage',
    'Wi-Fi & network', 'Diagnostics', 'Warning', 'SafeBIOS', 'Brand logo',
    'Startup text', 'Setup UI', 'Security', 'Regulatory', 'Other icon', 'Unknown',
)

# Some machines have additional copies in a second freeform resource. The
# identical-looking PNG in DellUserInterface3Dxe is UI, not a third boot slot.
_LOGO_SLOTS = frozenset({
    UUID('eb3001d5-f827-4938-95e2-5c8f644b966f').bytes_le,
    UUID('b032f8fe-e00e-4d89-ad46-2bc87b526c1d').bytes_le,
})
_MARKERS = (
    b'Dell Inc.', b'DELL INC', b'Dell Computer', b'DELL COMPUTER', b'Dell System', b'DELL SYSTEM',
    b'Dell BIOS', b'DELL BIOS', b'DellSystemIdConfigPei', b'DellVariableService', b'DVAR\xff\x0f',
    b'www.dell.com', b'Alienware', b'Dell Configuration', 'Dell Inc.'.encode('utf-16-le'),
)
_MODEL_NAMES = ('Latitude', 'Inspiron', 'Precision', 'Vostro', 'OptiPlex', 'XPS', 'Alienware')
_MODEL = re.compile(
    r'(Latitude|Inspiron|Precision|Vostro|OptiPlex|XPS|Alienware) +'
    r'((?:(?:Tower|Mobile|Workstation|SFF|Plus|Pro|Ultra|Rugged|AIO|[0-9]{2})[ -]){0,2}'
    r'[A-Z]?[0-9]{3,4})(?![A-Za-z0-9])', re.I,
)


def _models(data):
    # Extract constrained model tokens, not arbitrary SMBIOS text or service
    # tags. Older Latitude dumps may have only UTF-16LE model strings.
    models = set()
    for family in _MODEL_NAMES:
        for encoding in ('ascii', 'utf-16-le'):
            needle = (family + ' ').encode(encoding)
            pos = 0
            for _ in range(96):
                pos = data.find(needle, pos)
                if pos < 0:
                    break
                text = data[pos:pos + 104].decode(encoding, 'replace')
                match = _MODEL.match(text)
                if match:
                    models.add((family, match[2]))
                    if len(models) > 6:
                        return ''
                pos += len(needle)
    if len(models) == 1:
        return ' '.join(next(iter(models)))
    if not models:
        return ''
    families = sorted({name for name, _ in models})
    if len(families) == 1:
        return families[0] + ' ' + ' / '.join(sorted(code for _, code in models)) + ' family'
    if len(models) <= 3:
        return ' / '.join(' '.join(pair) for pair in sorted(models)) + ' family'
    return ' / '.join(families) + ' family'


def _identity(data):
    # A generic "Dell" string is also present in some non-Dell dumps. Neither
    # it nor a filename is enough, even if the app guessed Dell on initial load.
    identified = any(marker in data for marker in _MARKERS) or any(slot in data for slot in _LOGO_SLOTS)
    if not identified or DMIExtractor.detect_brand(data) != 'Dell':
        raise ScanError('This scanner requires an identifiable Dell BIOS backup.')
    return _models(data)


# These resource identifiers and UI labels describe the containing artwork,
# not the selected display mode. No physical offsets or BIOS version checks.
_MODULES = {
    UUID('af405b70-23a4-11e9-96b9-a0c589ef4e75').bytes_le: 'delldiaguimanager',
    UUID('6fa2994e-144f-404a-adc9-31c3bc7196c9').bytes_le: 'dellgraphics3drv',
    UUID('69dab0b4-5fd9-4fec-aa30-298d2b5a342e').bytes_le: 'dellformbrowser3',
    UUID('7fb30861-8941-4748-953a-2c59d93f9171').bytes_le: 'biosconnectuimanager',
    UUID('ff8124dd-34d8-4cf8-9c6f-df6fce3a9f13').bytes_le: 'delluserinterface3dxe',
    UUID('1b346098-ab0b-4ae7-ddbe-88ab3cd6220d').bytes_le: 'batteryidm',
    UUID('3273feea-ffa2-4eba-a293-9f7efdfeef87').bytes_le: 'fanidm',
    UUID('081c9a43-431f-475d-b84c-93ad6714b80c').bytes_le: 'diskidm',
    UUID('48a2e1df-f2d4-490d-8677-f7a5c6fcc96a').bytes_le: 'usbidm',
    UUID('40d4c281-6fac-4fdb-b1cc-1b61969ac259').bytes_le: 'safebios',
}
_MODULE_ROLES = {
    'delldiaguimanager': ('Diagnostics', 'Diagnostic icon'),
    'dellgraphics3drv': ('Setup UI', 'Interface control'),
    'dellformbrowser3': ('Setup UI', 'Setup control'),
    'delluserinterface3dxe': ('Setup UI', 'Dell interface'),
    'biosconnectuimanager': ('Setup UI', 'Connection UI'),
    'httpsbootuimanager': ('Setup UI', 'HTTP boot UI'),
    'batteryidm': ('Battery', 'Battery status'),
    'adapter': ('Adapter', 'Adapter / power'),
    'power': ('Adapter', 'Adapter / power'),
    'fan': ('Fan & cooling', 'Cooling fan'),
    'fanidm': ('Fan & cooling', 'Fan indicator'),
    'diskidm': ('USB & storage', 'Drive indicator'),
    'usbidm': ('USB & storage', 'USB device'),
    'nicidm': ('Wi-Fi & network', 'Network adapter'),
    'safebios': ('SafeBIOS', 'SafeBIOS banner'),
}
_LOGO_NAMES = {
    'logo', 'bootlogo', 'customlogo', 'custombootlogo', 'oemlogo', 'delllogo',
    'dellbootlogo', 'splash', 'splashscreen', 'startuplogo',
}

# SHA-256 of individual images reviewed in the Dell sample set. For example,
# the AC plug, battery, drive and fan share dimensions and sometimes a module.
# Matching only size, list position or the name of the PC would mix them up.
_REVIEWED = {
    '10128f0c002145ac670e4b850af3856401e10c64303c81d930ca5d33837f0df3': ('Battery', 'Battery / charging'),
    'e341b7863b342f1fa8eac5f569ca2ed49b8aba97c84da9668ee3f33661017936': ('Battery', 'Battery status'),
    '5319ec266baf14cd60b141aed65a3b3764195425e6799a17edb50675885eebf3': ('Adapter', 'Adapter / power'),
    'a2261ad0f47ae7f669072b15780294eca3777ba93815e7a61bd609e04c50494a': ('Fan & cooling', 'Cooling fan'),
    '59d690242cb9d8be073403878ca13962862c536800d0948d312001ccb1394b1a': ('Fan & cooling', 'Graphics fan'),
    '2832722f17c8607af06e3fd142c33d1707af211b81ae0317bdde29b2a79fba3f': ('Fan & cooling', 'Thermal service'),
    'ee88ea046e13916835395a41cf37a9d4458530cc81a1b1fc49cd64257a11426a': ('USB & storage', 'USB cable'),
    'c2171849305aa465f4d3a993dcb8601d806368ebc677f7c17b9eb880473f6e70': ('USB & storage', 'USB port'),
    'de7b7687b92731ad22151b172e92b75d9cc9b6e2f5dc10bf8ef8e5a1ed16291c': ('USB & storage', 'USB port'),
    'faadb7d1a488d8d46bb17785efcbae7491ea0e3a351354d05b37c8a5e7d8c84c': ('USB & storage', 'USB port'),
    '34cc6564fbedaedf0fbf8fc198cbeec5f378b21b03d267590f928a68d33fdc17': ('USB & storage', 'Storage drive'),
    '08ed7aca07a80c8b204f52684d71a8059d0c0f9ce935b8088042cf15dcae6b4c': ('USB & storage', 'Storage drive'),
    'ee289edd5f4de4a24631ba563e8a3d8512a3f94b249aff21799ad8e12fecfcee': ('USB & storage', 'Storage drive'),
    '9874a3a11227fc1f23cddfc69e7e7bb31769d0132c5624c05e7c364579ccdad6': ('USB & storage', 'USB device'),
    '9b8242c92d4a303e6edc19a5e0189881b80af0267bb8c51ca73691befc33aaf9': ('USB & storage', 'Drive check'),
    'e5d6cb80fb795ab0fc7525ccd8f5f58e1e44ec752828e4f53abc0903b615b102': ('USB & storage', 'Drive check'),
    '39017845b58704c942879f1023414376be3a8ae5bca71ce1a8b591aaec15caed': ('USB & storage', 'Drive check'),
    'c3fcc5e2f9c3b77bf9518607ae3eebc0a342087825397766fa67ce5360e146be': ('Wi-Fi & network', 'Network'),
    '0c54287bd717d4e5dbcc781430a7d3e286adb113b0a2dda72aa77aa2e5e18565': ('Wi-Fi & network', 'Network'),
    '3c9365e3d0310abc30454f7e565415c783d9c2e21162ff5ecb21d0961552a0bd': ('Wi-Fi & network', 'Network'),
    '2a598371c84f7d94a4e0f2347a25463563cb00202a4564b432fde9017fd1a7b4': ('Wi-Fi & network', 'Network'),
    '358a95c17513ebfc2424b831c2817d1f838fd936e3e72b3b73c17fab55bbde5c': ('Wi-Fi & network', 'Network'),
    '14dcf4131ae2527c9c9df76979a362fe5914d625ccbd806b192d08c69228ff86': ('Wi-Fi & network', 'Network'),
    '916b338d02ebbbf5f389befcc63327f9233d0b1830125807dcfb0cfa9a4a169b': ('Wi-Fi & network', 'Add Wi-Fi'),
    '920860d3e5cd3e9e35d9802752419ce6afba6ef2bcd5ce5812073199af682d06': ('Wi-Fi & network', 'Wi-Fi signal'),
    '4da0d59b14e64b6fce82e7c17d8307a1bf797779a51f77d55e97a1151672350e': ('Wi-Fi & network', 'Wi-Fi signal'),
    '8a41a0d222a21b8df26b214e1c3a2f4dbbf0837d25c129fb85f1298821b67259': ('Wi-Fi & network', 'Wi-Fi signal'),
    '5bc73913ea8b818cc2147f263d7faf8155f0c63689d85964f62bc7ca4b42036a': ('Wi-Fi & network', 'Wi-Fi signal'),
    '9c8e1830dd2bfc7d5abe08fee6020c5672c38519f22fd30ad64191dd002f74f7': ('Wi-Fi & network', 'Secured Wi-Fi'),
    '8c4fa8424fcdd64bb86654761721871cc0342b0abd64c877b2358b5583651e9f': ('Wi-Fi & network', 'Secured Wi-Fi'),
    '12863fb6969149955beead5830aed4eced6a04c4f2581436ee7dfae399d5fe1e': ('Wi-Fi & network', 'Secured Wi-Fi'),
    '79608131cd965d5f8a8fb6c8cc1bd5de4ff5f22ba30abe2d1a3572dc7e8d992f': ('Wi-Fi & network', 'Secured Wi-Fi'),
    '0bf53e8340597e5e62fc0e6a070dd3ae00d31f227311b8f74a09e96cd739ff71': ('Diagnostics', 'Check passed'),
    '9b63068a862dd943bc09a7647212a07098be1b4203f35642b4a1c00e6e0650f3': ('Diagnostics', 'Check passed'),
    '82e0a90f814df6ad8e37a7fffba90d2ad2b03df3c3147f87e10bad2c084b5ef7': ('Diagnostics', 'Check passed'),
    '653937aba4c1bb9ac4a6991247c61cd01877731288d3fe591c75e63ba58905f0': ('Diagnostics', 'Check passed'),
    '424f483a63c7e1071702d03e93bf763f2073a666aec4b88e5faeb5dd69569842': ('Diagnostics', 'Keyboard'),
    '43bf64b610e336c6f175fbfdd68cc22d5864ada13bb6c32b9b747fbaa3bf4ce9': ('Diagnostics', 'Display'),
    '525964b0f5007232a4543bbbaf78072ac84562f22e1b84d9df27e004ee987ce8': ('Diagnostics', 'RAM module'),
    'a00c3fdc4cbd90a1c92145a18c041cd386d11ff0187b681db900e11465dc69e1': ('Diagnostics', 'PCIe card'),
    '1cfb5293bc655dbd65e03aff96543ca0fac1200d041a82043a0821f26b2b85d1': ('Diagnostics', 'Processor'),
    '8b2f19969ef8ba9cddf65a6f73a4856981ebf97d496d20e0246707759dd1a6b8': ('Diagnostics', 'Audio'),
    '953e514d37368bd824c1f309c2f47a3887aa80377deb4f3f684add4846a5c3f1': ('Diagnostics', 'Health check'),
    '7ec9326bbaa53b02d313d7cfe1e10341d4b958ee83f088a2d3c3d6b7335518b2': ('Diagnostics', 'Health check'),
    '45d4f3f8fb63339823ab8e2c5e086a07145bcb1d0b23bf02468c899255faa476': ('Diagnostics', 'Video card'),
    'a9524adbb3751952c340ab0ee498e4c543743e08e782e4080cb347bababdecb2': ('Warning', 'Error indicator'),
    'abf95f0289bcc0bdc2e43eac90159b5d8800e32e8f6bfb54120c5e04a39593b5': ('Warning', 'Error indicator'),
    '6d10e1f1e794ed8a68a71f56731899829171de34f7a4cde233697f6b67d402ff': ('Warning', 'Error indicator'),
    '917239c6411ae38d1b157819845bd6194cd3ca639d953edc5c941dd63e6f069d': ('Warning', 'Warning triangle'),
    'a18c9e171b72a6a8e73a6a899de27fc4f4014581d7646e31b94989af7217831c': ('Warning', 'Warning triangle'),
    '9010d81cf1073b3cb947402a77c985639d6ba05cf3d7be40f3ec838e6257c8bf': ('Warning', 'Caution'),
    '79cb2705f3c6cff916a977bcd40698ef2618aec7c7fa6dbe62bb8cf272dbf61e': ('Warning', 'Caution'),
    '3f121a70c3961331f9fa9e8f6d73108e56662f0c8f5c307b0da9178fd19402fc': ('Brand logo', 'Alienware'),
    '7e7cc98a361460130b42c59bdf3cda8dd2c477ad05c999bc3ba0e9111f786ca9': ('Brand logo', 'Alienware'),
    '8d076ce8722952996c836acba45e7d6ad8dbfdb97d1ef323ab95360ed211df3d': ('Brand logo', 'Dell UI logo'),
    '43aacb5ef5d6508239ec647f48ae70258045158c6ebb59793445c8227e0f60f8': ('Brand logo', 'Dell UI logo'),
    '445770c23f184efa4773340a334bde3fdcacdd55f07c64d1485eace83624f472': ('Brand logo', 'Dell UI logo'),
    '7dd324439001cc9441ecc44ceebddab1f4b022e9515c8e32c8c36aeac16b8a4f': ('Brand logo', 'Dell UI logo'),
    '80a6647454ae21555e17a9a2b4fe1dbdfc0d72ec068e1fa62b2a7ef9b3ec74fe': ('Brand logo', 'Dell UI logo'),
    '3cb845852cc0d1be45c1d92481853f3eb386033872d60f7eddaeda69bc859f96': ('Brand logo', 'Dell UI logo'),
    '3ca8ba0af006ff984d8e1669f5f5b1d5045d06932979f2fedd85eca69a954543': ('Brand logo', 'Dell wordmark'),
    '045c2b6b78b087ba61fe1c8da63f33bf27b8aea6e0a5688a52285e861a75fbab': ('Brand logo', 'Dell wordmark'),
    '5ed98c6d2a2b60181511cb638b56573ce3099012ab7c55ae6a5256c030f24703': ('Security', 'Lock icon'),
    'f3ae61668d9c048f3901b97b9ced03fc52927b40e3884c81afe224602de7e70b': ('Security', 'Lock icon'),
    '475e72f64eb629d33b96d56c1442d415c5195c01efffeb92edf868eb86f21500': ('Startup text', 'F12 Boot Options'),
    '2776520837a0e65e6653ef73920cebf3ed4cb6176718b285126f198d8624f54e': ('Regulatory', 'Energy Star'),
    '8607769557c2a70ccd7400e0db1cf329e6cf61647cee93b695426ee23dba0cd3': ('Startup text', 'System name'),
    'ad29474cfeda59a6f72a909e580a8b516abbe2e9d93ff3b39252de24334d32e6': ('Startup text', 'Boot menu'),
    '6bba1f715dde16cdeaf585f8831178d6a0efd23c0a428f435975bef25b730fda': ('Startup text', 'Enter setup'),
    'fdbf188dba03ce2e337c80efa68b83af6216f6428a687ccf46af56611280df7e': ('Startup text', 'Diagnostic boot'),
    '5e9a86421c6404d0ffb3a96a8ecda3e3ab4d5b460cec971c6f34d922251c72a0': ('Startup text', 'MEBx menu'),
    '1d03ac132160f6656fb9dfbad7fb81a76027ddbe04f78238edf5a0b9e72aad7f': ('Security', 'Input marker'),
    '2a061c6831d52e974d7c4c95290b91df48edfb5a84162a065d61a4ac2c876bf2': ('SafeBIOS', 'SafeBIOS banner'),
    'f8f31114704ce463b4a62f71172c7acdb08d118305d6b5921d3ca72b3cb4f60b': ('SafeBIOS', 'SafeBIOS banner'),
    'bb1bdda70ce695a510ac2d2e2e7305806cd781eda9ff7e6457689956b2f5d031': ('Security', 'Fingerprint'),
    'ec04003c3ffa07b389650cdbc67cdb73bbeb68f1f79986b0f69484f66c55ba32': ('Warning', 'System notice'),
    '64960637fb52d15b25109777874c7bb873cc14a7e2499a419ecccdd92559bcc2': ('Startup text', 'F12 Boot Options'),
    '35943b43f8ca81c0d7f866c74f7131e3b5c6ef9fb663cfef63f7f8e991dc4e41': ('Brand logo', 'Dell UI logo'),
}


def _module_role(slot, sections):
    if slot in _LOGO_SLOTS:
        return 'Boot logo', 'Boot logo', 'Dell splash resource'
    name = _MODULES.get(slot)
    if name:
        return (*_MODULE_ROLES[name], 'Dell image resource')
    for tag, _, _, part in sections:
        if tag != 0x15 or not 2 <= len(part) <= 128 or len(part) % 2:
            continue
        label = bytes(part).decode('utf-16-le', 'replace').strip('\0 ').casefold()
        name = re.sub(r'[ ._-]', '', label)
        if name in _LOGO_NAMES:
            title = 'Custom boot logo' if 'custom' in name else 'Boot logo'
            return 'Boot logo', title, 'Firmware splash label'
        if name in _MODULE_ROLES:
            return (*_MODULE_ROLES[name], 'Dell interface label')
        for tokens, category, title in (
            (('safebios',), 'SafeBIOS', 'SafeBIOS banner'),
            (('acadapter', 'poweradapter', 'acpower', 'charger'), 'Adapter', 'Adapter / power'),
            (('battery', 'charging'), 'Battery', 'Battery / charging'),
            (('cooling', 'thermal', 'fanicon', 'cpufan'), 'Fan & cooling', 'Cooling indicator'),
            (('usb', 'disk', 'storage'), 'USB & storage', 'Device icon'),
            (('wifi', 'wireless', 'network'), 'Wi-Fi & network', 'Network icon'),
            (('warning', 'caution', 'alert'), 'Warning', 'Warning icon'),
            (('diagnostic',), 'Diagnostics', 'Diagnostic icon'),
            (('startup', 'bootmenu'), 'Startup text', 'Startup prompt'),
        ):
            if any(token in name for token in tokens):
                return category, title, 'Firmware image label'
    return None


def _classify(picture, hint):
    if hint and hint[0] == 'Boot logo':
        return hint
    reviewed = _REVIEWED.get(picture.sha256)
    if reviewed:
        return (*reviewed, 'Matches a reviewed Dell image')
    if hint:
        return hint
    if picture.format == 'ICO' or max(picture.width, picture.height) <= 64:
        return 'Other icon', 'Interface icon', 'Small graphic · use unknown'
    return 'Unknown', 'Unidentified image', 'No known resource label'


class _DellScanner(FirmwareImageScanner):
    brand = 'Dell'
    categories = CATEGORIES
    read_standard = True
    large_bitmap_slots = _LOGO_SLOTS
    identify = staticmethod(_identity)
    classify = staticmethod(_classify)

    def regions(self, kind, slot, base, body, sections):
        role = _module_role(slot, sections)
        if not role:
            return
        if kind == 2 and sections:
            # The compressed wrapper itself has no image. The core revisits
            # the owner's raw section after decoding EFI or LZMA in memory.
            for tag, offset, _, part in sections:
                if tag == 0x19:
                    yield base + offset, base + offset + len(part), role
        else:
            yield base, base + len(body), role


def scan_dell_logos(data: bytes, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _DellScanner(cancelled, progress).scan(data)


def scan_file(path, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _DellScanner(cancelled, progress).scan_file(path)
