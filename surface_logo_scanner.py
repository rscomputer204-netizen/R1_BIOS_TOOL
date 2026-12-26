"""Read-only Surface gallery. Image labels never establish the device brand."""
from firmware_logo_core import FirmwareImageScanner, ScanError, ScanResult
from surface_identity import identify

CATEGORIES = (
    'Boot logo', 'Battery', 'Temperature', 'Warning', 'Brand logo', 'Update',
    'Setup UI', 'Background', 'Animated GIF', 'Other icon', 'Unknown',
)

# Fingerprints of reviewed artwork, not entire BIOS images. Battery and logo
# resources can be identical in dimensions, and setup artwork may be third-party.
_REVIEWED = {
    '4ac16b2606d1a4ad6971015cc0e8a22e159d6d0986fe9e980d20e52358fa5fa7': ('Boot logo', 'Surface logo'),
    '478ec2c77e60048a6cb7e3f7e16ee47a1d09aba80ab4205f0af63e0fb81628a1': ('Temperature', 'Temperature warning'),
    '419e411f53d3d95b9fd97f2949e2c01d4faa2224d2052fb703ebc6e907502842': ('Battery', 'Low battery'),
    'd26dcea03f5ab93cdbd70243b7bcafac466e18f03be0d826ae784315daef2ce6': ('Warning', 'Drive warning'),
    'ae34ea55bb1ae58217dc2466e558133a1447275c98602a6cd444baa19baed1a3': ('Warning', 'Drive check'),
    'af700d239f536dbdeddf10fd1ac243d1423c09d4cab7fa53c0011bea1f109d20': ('Update', 'Cloud update'),
    '1ed18cd80e30d1e21934bffef874bbaf161968275ac8368b69d7deaa54e305ee': ('Other icon', 'Volume and power'),
    '6a1a60927775d7dd5c7b2a14ca6e14f8ce8d375eb4e74255f447319d915e350c': ('Other icon', 'Device settings'),
    'f5eb59857c014360a2279a25399fd96ce7f40190cb238adb73a1322f7fa206c6': ('Brand logo', 'Microsoft logo'),
    'e119d7d6f423183fa6e4a20eae4376887a029ece3b65447b871fff1678239655': ('Boot logo', 'Surface logo'),
    'af46f9f80f887e46416ad2fd1dbd83ccd2b7f7e2a200fae427d49f76cbef3665': ('Update', 'Progress segment'),
    '615c54cc1b180c1e12a8485276d15967cdeaee0a17509ebf9d177d4400c392a9': ('Update', 'Progress bar'),
    '2236e9e3be9d543eeb27d536b696888fcbaa44f30d10fe6334a49905f32ef5de': ('Update', 'System update message'),
    'acf4991b9f137a9f3492da909e06906a0969e1be5df1aa49cf8612ec88b91fa6': ('Background', 'Background'),
    'f290407c2516154c8166e06a7d29930c3c06bec468bf195b1140b28c5667d471': ('Warning', 'Firmware warning'),
    '5d05fef66cec3eb6375ac3c4eee7653e8b830e60d11f8e6905ea8c5f54346aaf': ('Brand logo', 'Intel badge'),
    '79a180b306e2708b0fc32696b691c34655b1ea54e34fb2035abda10ac1d0894d': ('Warning', 'Lock indicator'),
    '58c295c08b93ec4d5b71495bbaaadeeaac4b162dd470056780a5ff5c8a912a50': ('Boot logo', 'Surface logo'),
    'a351b0ad2e423981625e3ef79dacdb9a1e9dbb0611230e5fd999d2ede0f49141': ('Temperature', 'Temperature warning'),
    '056f83ad3fa5b50332ff8b49b5f5e860145929a91596d88f07638269c96ca824': ('Battery', 'Low battery'),
    '73ce3659476636ffb0e053c50ec935574d512948e06a44afaeda7dbc52b67a7c': ('Brand logo', 'Microsoft logo'),
}


class _SurfaceScanner(FirmwareImageScanner):
    brand = 'Surface'
    categories = CATEGORIES
    read_standard = True
    compact_previews = True
    animate_gifs = True

    def identify(self, data):
        info = identify(data)
        if not info:
            raise ScanError('Could not confirm a Microsoft Surface backup from its contents.')
        if not info.model:
            return 'Microsoft Surface · model unknown'
        return info.model if info.sku else f'{info.model} family'

    def regions(self, kind, slot, base, body, sections):
        for tag, _, _, part in sections:
            if tag != 0x15 or len(part) > 128:
                continue
            label = bytes(part).decode('utf-16le', 'ignore').rstrip('\0')
            if label == 'SetupBrowser':
                yield base, base + len(body), ('Setup UI', 'Setup graphic', 'Setup browser resource')
                return
            if label == 'Logo':
                for code, offset, _, content in sections:
                    if code in (0x18, 0x19):
                        role = ('Boot logo', 'Logo candidate', 'Firmware logo label')
                        yield base + offset, base + offset + len(content), role
                return

    def classify(self, picture, hint):
        if picture.gif and picture.gif.animated:
            return 'Animated GIF', 'Animated GIF', 'Multi-frame GIF resource'
        if hint and hint[0] == 'Setup UI':
            return hint
        known = _REVIEWED.get(picture.sha256)
        if known:
            evidence = 'Surface splash candidate' if known[0] == 'Boot logo' else 'Reviewed Surface image'
            return (*known, evidence)
        if hint:
            return hint
        if max(picture.width, picture.height) <= 64:
            return 'Other icon', 'Interface icon', 'Small graphic · use unknown'
        return 'Unknown', 'Unidentified image', 'No known resource label'


def scan_surface_logos(data: bytes, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _SurfaceScanner(cancelled, progress).scan(data)


def scan_file(path, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _SurfaceScanner(cancelled, progress).scan_file(path)
