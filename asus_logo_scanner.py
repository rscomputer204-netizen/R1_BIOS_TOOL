"""Read-only ASUS BIOS artwork. A splash candidate is not a confirmed active logo."""
import re
from uuid import UUID

from dmi_extractor import DMIExtractor
from firmware_logo_core import FirmwareImageScanner, MAX_INPUT, ScanCancelled, ScanError, ScanResult


CATEGORIES = (
    'Boot logo', 'Setup logo', 'Battery', 'Charging', 'CPU & RAM', 'Fan & cooling',
    'USB & storage', 'Warning', 'Diagnostics', 'Animated GIF', 'Loading', 'Network',
    'Security', 'Brand logo', 'Background', 'Setup UI', 'Other icon', 'Unknown',
)
_MARKERS = (
    b'ASUSTeK', b'ASUSTEK', b'_ASUS_', b'$ASUS$', b'_ASUS_Notebook', b'ASUS_BKLB_NB',
    b'AsusSetup', b'AsusSmbios', b'ASUS BIOS', b'ASUS Notebook', b'ASUS System',
)
# Only board codes in ROM version strings or previously reviewed family tokens.
# Neither the filename nor customer-specific DMI fields are used for this label.
_ROM_MODEL = re.compile(
    rb'(?<![A-Z0-9])((?:[A-Z]{1,3}[0-9]{3,4}[A-Z][A-Z0-9]{0,3})(?=\.[0-9]{3}\b)'
    rb'|TP412FAC?\b|[AE]3202WBA\b|A3402WBA\b)'
)


def _identity(data):
    if not any(marker in data for marker in _MARKERS) or DMIExtractor.detect_brand(data) != 'ASUS':
        raise ScanError('This scanner requires an identifiable ASUS BIOS backup.')
    models = set()
    for match in _ROM_MODEL.finditer(data):
        models.add(match[1].decode('ascii'))
        if len(models) > 4:
            return ''
    suffix = ' family' if len(models) > 1 else ''
    return ' / '.join(sorted(models)) + suffix


# Observed freeform splash resources: raw (0x19) and GUID-subtyped (0x18).
# The AMI badge, 1-pixel placeholder and setup logo are deliberately not here.
_BOOT_SLOTS = {UUID(value).bytes_le for value in (
    '0a22794e-69d4-42f8-b75b-2ebbf612f317',
    '0c6f855a-8b0a-4b35-b5cd-a48fd8279e75',
    '51e778f1-0c9a-48cc-a357-b12055fdff4f',
    '53271d96-0ff7-72b5-0b7d-bca57c754d1d',
    '53271d96-0ff7-72b6-0b7d-bca57c754d1d',
    '53271d96-0ff7-72b7-0b7d-bca57c754d1d',
    '53271d96-0ff7-72b8-0b7d-bca57c754d1d',
    '53271d96-0ff7-72b9-0b7d-bca57c754d1d',
    '55541115-4533-2a77-5bfd-079073c51d2a',
    '55541115-4533-2a78-5bfd-079073c51d2a',
    '55541115-4533-2a79-5bfd-079073c51d2a',
    '55541115-4533-2a7a-5bfd-079073c51d2a',
    '55541115-4533-2a7b-5bfd-079073c51d2a',
    '55541115-4533-2a7c-5bfd-079073c51d2a',
    '55541115-4533-2a7d-5bfd-079073c51d2a',
    '7bb28b99-61bb-11d5-9a5d-0090273fc14d',
    '7d231d9a-55bf-50ba-7ee3-f12b3c59b849',
    '7d231d9a-55bf-50bb-7ee3-f12b3c59b849',
    '7f501118-0afb-087e-4e64-ba1634a98856',
    '7f501118-0afb-087f-4e64-ba1634a98856',
    '7f501118-0afb-0880-4e64-ba1634a98856',
    '7f501118-0afb-0881-4e64-ba1634a98856',
    'd4b11432-b4ef-47bc-af02-0e64d20218ac',
)}
_SETUP_SLOTS = {
    UUID('287593f6-c8f9-47f7-a8af-498e4f3bc6f0').bytes_le,
    UUID('5572cb5f-3124-4945-b38b-50c4e500a212').bytes_le,
}
_INTERFACE_SLOTS = {
    UUID('47f6aebe-844d-45bd-86e6-fc7397032070').bytes_le,
    UUID('751fc580-29a2-4adb-85ca-e2ff7845df25').bytes_le,
    UUID('393487f2-fb4a-4029-bec3-ad901caac0a7').bytes_le,
}
_BOOT_LABELS = {
    'logo', 'asuslogo', 'bootlogo', 'asusbootlogo', 'splash', 'splashscreen',
    'oemlogo', 'startuplogo', 'customlogo', 'custombootlogo',
}

# Hashes of individual reviewed pictures, never whole BIOS images. Identical
# dimensions alone cannot distinguish a CPU, RAM, fan, battery or menu button.
_REVIEWED = {
    '952dedb05a0fd809add61dd779f8b8afb9e6c6b6868f4cebb417a27046c73eb2': ('Background', 'Setup background'),
    '2ca053ce9cb15416b3804e0ec646b5462b00f87d0e7a76b60094ceac8f039c22': ('Background', 'Setup background'),
    '5cbfdc4b04a176bca8cc4c67897a05c0026a1fcbd159fb58797e56f0535c58f0': ('Background', 'Setup background'),
    'bfb53487d421e887e6e9410aa76f3b4d6ffa2dfc32b24827f4c52c25364c7f98': ('Background', 'Setup background'),
    'b53228ddc240c32204379ba6eccbbfc88faef259d112edc30069583b3f537947': ('Background', 'Setup background'),
    '738685743002de8af58d051a135c8a06ea9175a4005571af4e307876ca96b5fd': ('Background', 'Setup background'),
    'e2b63d8b3bf9341e37ede1ea7c4af78f13e14115c7d6af1e16703de27afa059a': ('Background', 'Setup background'),
    '871bc8a49d56958f8a7bda3ab4002a1a41a3ba262ed55eceb57320711dc90fe0': ('Background', 'Setup background'),
    'b99a396ed6f73cd2f1eeae20fc51feb559be90c73793b97e1e7838a92101ed1a': ('Background', 'Setup background'),
    '97e30bf9c7d6d046f6792019a803077d34aef9520782b49bfdc86b7fbd317306': ('Battery', 'Battery outline'),
    '192d511e18c417ba6253056490319cf31d9a7e6488588ee21c0b6d88ce139815': ('Battery', 'Battery outline'),
    '69e333d5a4e2fd349db3e31693ae79cba3b9bddd52937ce5dc31024aa7077595': ('Battery', 'Battery outline'),
    '91a3043bcbb6653baf5405ee8475bccef450cff9e54fee16c8a6b6535dd4615f': ('Battery', 'Cyan indicator'),
    'fd65cab32d9f3eb678b0606f86fd8dc07b76659c20322625be26aa6d074f5c0e': ('Battery', 'Cyan indicator'),
    'c10983b54d826eb57efffb17a8b714cf0daccec917c552d03a90e9cd7d5a14a1': ('Battery', 'Red indicator'),
    '25b3afc7cbfb37c3706e154b8d0a19b6bcc0d15adb371206ef42764081733f9f': ('Battery', 'Red indicator'),
    'c830b7f6afe4ec2624a155019e2e7cf142d91c88890fe4caaaa714775a7c329c': ('Battery', 'Yellow indicator'),
    'd1383ccc5d560219a572206859972cbe5abb0e537726e13c0fdf8fbdf8db6813': ('Battery', 'Yellow indicator'),
    '7ecb205792b0c9930431911ca6f163c61aa2966a60303baa7f62546180091c7f': ('Brand logo', 'AMI logo'),
    '6caa299b294dde06045cdeeea8a572d7eae6de4ab400e60a6dd6556cdf3d8624': ('Brand logo', 'AMI logo'),
    'a3a2318e49e8ad0382b5c05f9911e986d93d717e2f093ad9a3be9a6ea530d199': ('CPU & RAM', 'Chip check'),
    '99548e89a837a9efba6662d4986b4744c6e199d28c606090051b68d2f5aa2ffa': ('CPU & RAM', 'Chipset'),
    'd687d2a1a47c89c9e66f9f8d6804ea25b01583409b24dc934850c26d834d5d05': ('CPU & RAM', 'Chipset'),
    '4013bb21e4f133eeb1f9ebd8d0a86e01df3ce5058b67d80e8c9c7b5d7dba04b8': ('CPU & RAM', 'Memory check'),
    'dfb6b6fb7a38d14a9abdd871e6863042b14c1cf40a766c95f1c24a98298c092d': ('CPU & RAM', 'Processor'),
    '2b41a93c4bbba03b69dfad1b0916d66f9d2157368fb36b33f74144b67ce2ca28': ('CPU & RAM', 'RAM module'),
    'b2f174fc4af036c96953db0c73fe8be69eb94691f6466b4e05ddbb77c0c1f065': ('Charging', 'Battery charging'),
    '279877c234ed8c4e3ee56260d95c2d866da36366bb41c6dd019811668a94834d': ('Charging', 'Charging symbol'),
    'a32107bd3a118a27abc355824166e0bbc6fc4397e2db304ec5bbce97315d983e': ('Diagnostics', 'Check passed'),
    '8356451ce1914e71aee6625acd4475804a7cf380d502d993407850cb3ce78bb4': ('Diagnostics', 'Check passed'),
    '1500f821c6b522b5c7ad8b20597dd4ee91b248f0448a1b324f8099d438c5908e': ('Diagnostics', 'Display check'),
    '42d914fbb982884fc48d856504567eac2c333ffd1287a923d66ccdad272dd043': ('Diagnostics', 'Health check'),
    '4b1455b18e2aec5711f4de8dd78e1f6aae82658ec2fdc8a0e1f618a1eb79c88f': ('Diagnostics', 'Keyboard check'),
    '64c79c17e79c8c7286ec60cf91e52aded6e735cf9bb2f26e7f8af738247f9308': ('Diagnostics', 'Repair tools'),
    'c945c51a73533e6f8c7b5e9dee2277c3d4e5621e0b43aa5b71fe01cdf6a0c257': ('Diagnostics', 'Touchpad'),
    'a3640543665097cdccf4c8a8c4273119f16507e46a0470c6a5f7a6d15892917d': ('Diagnostics', 'Touchscreen'),
    'b614e824f2ce2ddac47c7273cc287c78433ccad8fa6e2e7347748950ec161a30': ('Fan & cooling', 'Fan'),
    '6431369dd206df101f46a1eb04f327b123603fda663beacb08a213d6d0c68168': ('Fan & cooling', 'Fan check'),
    '7c2af7e9e754af4b3be2d1a5e48203d4114d1a86f58e45984947059c0fe555af': ('Fan & cooling', 'Fan frame'),
    '5af190eb3d5096d75b3b6b91f3634c5ec33752219647fba598be7909f6883707': ('Fan & cooling', 'Fan frame'),
    '520240e401e0ae5c314477e6190f0eb3da872ea3d35f0360f2745a5c696fda3a': ('Fan & cooling', 'Fan frame'),
    '506cad482ca3f79f1ace2bef437b4fd4a9379c167d00983cd220f79d50a401f0': ('Fan & cooling', 'Fan frame'),
    '27b84de5ef386b7b56229f5b842614310707a67ed095637e6aa53da2dc5816ee': ('Fan & cooling', 'Fan frame'),
    'a8703fc4f07fe0959e355a506239535bb6cd1afd2dc50afb559fc840cf913572': ('Fan & cooling', 'Fan frame'),
    '003c0f7ebce1955c0c91a12196ce4088aba9127943ebe5a510b76a18eff8247c': ('Fan & cooling', 'Fan frame'),
    '90f9d2077f89fdb0a1fe0819099330d744c9f2d462e5a8e437667349937c2083': ('Fan & cooling', 'Fan frame'),
    '9941947a1fbc0c3f0546f1f3f37ef6802333e6b7d5905de26dbfe59104cadff7': ('Fan & cooling', 'Fan frame'),
    '5e43c6c143e22cd940a867d9da6cde8cebe57f875c15e119846a909c312ff3f8': ('Fan & cooling', 'Fan frame'),
    '11735c7eb79ce3aa184fbd4cc90a537350c42350346b407ed2087738cb6b2d91': ('Loading', 'Hourglass'),
    '481c9a5e7e37f9ef468a00d75e53e5d79bc1316480ff81a9db4e25a99a9b2f5c': ('Loading', 'Hourglass'),
    '121565ad612ce4ec5c2105ad8b4886e09966c11797e2bcd9409ab52dd9b17e21': ('Network', 'Wireless router'),
    '3ada2d7194ff2fa75bca56abc85735034625d73833ecceef98765d9b2d170a64': ('Security', 'Identity panel'),
    '74fde357a5679f6a211c824e12bed56f05781d98feb4af2bbf5e5dffd7dabbf9': ('Setup UI', 'QR graphic'),
    'ff456f2fc7cff84d035572efda7cfe547a50f53ac23d7fb3a3ad19264bc27f3a': ('Setup UI', 'QR graphic'),
    'c7b30ba542acdbddd8eb6a685f67ec4a321d0204172f086d1c526da2f2975108': ('Setup UI', 'Setup control'),
    '08cf3028416b34cb3322a8b847a16aa5dad4b2978d8f87b9913859cd4afba195': ('Setup UI', 'Setup control'),
    'a0b3aa0436fe65a758baf06e3bd572c0971561ecdd8af0b893b6fd1daeafb4c8': ('Setup UI', 'Setup control'),
    '0bd2184f65b2f6248c1352147a582d3d4b71f6b16abfd4bf371e2d21a23b4ef6': ('Setup UI', 'Setup control'),
    '6d44dadcc67afe1b62751d9bd1c5ee889a34f9b5d93b80b7b1e52161780926d4': ('Setup UI', 'Setup control'),
    'efb761f93da12327898d04bb5bf0c13537cf3ffd2948ca6e9addd93a13536214': ('Setup UI', 'Setup control'),
    '157881212d26830e034f9ea3886582731a35595d2c527b1a11a04a51ed48d45f': ('Setup UI', 'Setup control'),
    '2f964cf0606cb92ff14c1b56fd17380a31194a3bda03df91ceee841d468e3083': ('Setup UI', 'Setup control'),
    '24c7c357d736f4e48f21cc174c0b2fe0777142202332f9962a68e758174ddf17': ('Setup UI', 'Setup control'),
    'fe14e00ac6d78dadfb6025bc439e05ce5704c37a4842543b0855c6e5f2700ee6': ('Setup UI', 'Setup options'),
    '89d10c4d449f2489637b876c4bb25663fe9a807e15d907829098f44af87458d4': ('Setup logo', 'ASUS setup logo'),
    '84bea40234a9de6558dfd873ad4d83df4244056eeca0b230d96f4df09a3e3a59': ('Setup logo', 'Setup badge'),
    '82d3048a58ec1112186bc8eaf0c069cfab1b794f9e71bf2a718f84275b05ff62': ('Setup logo', 'Setup badge'),
    'bdbab57ad1d5109683d72b4263086751d6668e2ad94aaf94cb710a0813c4e3c6': ('USB & storage', 'Hard drive'),
    '25c6709f0aae2a526d41181e33ab312e815674d37b0cdd3f74bd5fd80ae5c482': ('USB & storage', 'Hard drive'),
    '331412f57d97941329976a3ddd12a919c0373dc0aa1d086ef8a0a6ddb9923a82': ('USB & storage', 'Hard drive'),
    '387128635ae770e3149f22669f2141dedb3a1d691262cef13c1b9ccef31670c6': ('USB & storage', 'Hard drive'),
    '96f2e74d137e099dcc7c1aafb95231f6891d2050ade4f4b919b24f281efa6aad': ('USB & storage', 'Hard drive'),
    '718c59d379eb97095f1f3c4409582d2f12a34bcfc814e6e1ff00e96d9295e295': ('USB & storage', 'Hard drive'),
    'd3f22d407ba773e7772dd939e5a1c7734f3b4b88136670b9e7745bc905778254': ('USB & storage', 'Hard drive'),
    '2bb57c9eec19d527565a7d1855f250da134ee1000c75d2bb51978703d02fefdf': ('USB & storage', 'Optical drive'),
    'd56831fa243a623f259d57afe5ede72b675e9c6c0f17039c241383ec40be891a': ('USB & storage', 'Optical drive'),
    'f6d8450ea4db4d206e63b3e66901a1a88ac93358f0be7475c7df78228065d6a0': ('USB & storage', 'Optical drive'),
    'a193085d1ed92d3ebac90330ab0c50a99fb2fc5320f687ff226d1823650cbffe': ('USB & storage', 'Optical drive'),
    '2ef5acf9c9b8da74a39f8a487bc0ba45d1530d6bd364edb6ecf6b45015313eb1': ('USB & storage', 'Optical drive'),
    '0ec5fcf725ecc0988746982468a6477dd334ffd3390a6b3de71c9fc1d5c35508': ('USB & storage', 'Optical drive'),
    'c46410b32bbaba9faf35703bed9a6cd2d6489180f0a42f88b8acdf8f58ea4673': ('USB & storage', 'Optical drive'),
    'd04097f9b31b494affbb361c91855e6942d12eb1df61af57597336ecadd4afb0': ('USB & storage', 'Storage check'),
    '3e56ddd45f657689db171a64b33278895080e8c43deb234c6e9ccd99122870a4': ('USB & storage', 'Storage device'),
    'f141ffcb111a29f6d1c4d081f066df01dc1f845496607840ed1878b2a965e0bc': ('USB & storage', 'Storage device'),
    'aa808161a85ebabdb93a6853c446dd496a1ba8d4046d7fa494b3ab74fedb23b6': ('USB & storage', 'Storage device'),
    'ff1ce2aca472d171f71f3cd4212033c5e2789ca848168c5467e20842440c07b9': ('USB & storage', 'Storage device'),
    '8617e90eacadefa2f556534fcbc320c28dacc219fd1157274be4dc670f9ecadd': ('USB & storage', 'Storage device'),
    'fe53f6727e7b7bb66f98b6d62319a3b3be57417f49769de9d2c30a5dadfed6b4': ('USB & storage', 'Storage device'),
    '725603926a5417fe28468461511143df5a72d2bec80dd4cdd92b54968be149af': ('USB & storage', 'Storage device'),
    'be75eae15e0c8f48576614396db00de5aa562ccd6e84e0e59afc6fdd1cd39e16': ('USB & storage', 'Storage device'),
    'da024cbe83bf37c60da3287a026d67d90e1c1d26afd581e1a6e957b5d3a706c5': ('USB & storage', 'Storage device'),
    '63d64a0328079e351883c54f7a533b033a937b1a4b222638e0d41fe91b11f870': ('USB & storage', 'Storage device'),
    '96c3539e1f15e84f98842ec32f3e9777d08c7581a114e14c8e95b025abe81d37': ('USB & storage', 'USB check'),
    '86360cb634ba228386db6ff383852e27c18ff80fe685dd28c403a1213d225b13': ('USB & storage', 'USB device'),
    '974ba77c4184b9df1b5d7681086fd630b73be2addcbeb6253406e7c1d52e0d8b': ('USB & storage', 'USB device'),
    '7ab2f26e6390c346de3e508aeda36c4ade924651adc3ad2aa8b8aa58c8a4051c': ('USB & storage', 'USB device'),
    '29fe6a62c122c3feeb58583994d2a93a5322dbc517d5e01035ae62abfb84da02': ('USB & storage', 'USB device'),
    '884dc7c1c0c269e2569e1e216b3bdfae9e714be0c1e394762f3db6fb6db64b2c': ('USB & storage', 'USB device'),
    'b9bb548b127ad6f76b8c1a5750993c9c6b0dd7344df95c2dfbf78a81443758d1': ('USB & storage', 'USB device'),
    '0d630eac3e86d95c5e2ef73fdaedce18b1c417ae4643632e5a305bef9e17d22b': ('USB & storage', 'USB device'),
    '70d73c4c0384493e41b7378181658a6fc6c5e4bc49ec74d6228cdd3a34ce01fe': ('USB & storage', 'USB device'),
    'cb83766fec4e8540b49b80d0c99af3e64c340fcca74af5d14bc2112282b72a31': ('USB & storage', 'USB device'),
    '63b2d600a64918771f2dc4efefc1b4546745e9a04c51c0ec4cdd43d42dbde214': ('USB & storage', 'USB device'),
    '733fe5b376cb782d90685a4e567c4a573f9a5c21e482d13972c3aa95bccb29cf': ('USB & storage', 'USB device'),
    '5b1c4da66d821b1e754b233465feaaf753e62514fdf6279873450c2a81be4ba0': ('Warning', 'Caution'),
    'ac0ddef869f95f097254e0826ea38933bac796a91d2ae525a671f777dfdc5f06': ('Warning', 'Caution'),
    'e68ead888f7a34e3c09ef021673f3a267f50b185576072a4bb958dd1ac2eb6fb': ('Warning', 'Error indicator'),
    'd98f3271b18b45a752c6debe00fac9966309f2efda535e0b42d098b27d952565': ('Warning', 'Error indicator'),
}


def _resource_role(slot, sections):
    if slot in _BOOT_SLOTS:
        return 'Boot logo', 'Boot logo', 'ASUS splash resource'
    if slot in _SETUP_SLOTS:
        return 'Setup logo', 'ASUS setup logo', 'ASUS setup resource'
    if slot in _INTERFACE_SLOTS:
        return 'Setup UI', 'Interface element', 'ASUS interface artwork'
    for tag, _, _, content in sections:
        if tag != 0x15 or not 2 <= len(content) <= 128 or len(content) % 2:
            continue
        name = bytes(content).decode('utf-16-le', 'replace').strip('\0 ').casefold()
        name = re.sub(r'[ ._-]', '', name)
        if name in _BOOT_LABELS:
            title = 'Custom boot logo' if 'custom' in name else 'Boot logo'
            return 'Boot logo', title, 'Firmware splash label'
        for words, category, title in (
            (('setuplogo', 'ezmodelogo', 'bioslogo'), 'Setup logo', 'Setup logo'),
            (('charging', 'poweradapter', 'charger'), 'Charging', 'Charging symbol'),
            (('battery',), 'Battery', 'Battery status'),
            (('cooling', 'fan', 'thermal'), 'Fan & cooling', 'Fan / cooling'),
            (('cpu', 'memory', 'processor', 'ramicon'), 'CPU & RAM', 'Processor / RAM'),
            (('usb', 'driveicon', 'diskicon', 'storage'), 'USB & storage', 'Device icon'),
            (('wireless', 'wifi', 'network'), 'Network', 'Network icon'),
            (('warning', 'caution', 'erroricon'), 'Warning', 'Warning icon'),
            (('diagnostic', 'healthcheck'), 'Diagnostics', 'Diagnostic icon'),
            (('hourglass', 'loading'), 'Loading', 'Loading symbol'),
            (('background', 'wallpaper'), 'Background', 'Background'),
        ):
            if any(word in name for word in words):
                return category, title, 'Firmware image label'
    return None


def _classify(picture, hint):
    exact = _REVIEWED.get(picture.sha256)
    if picture.gif and picture.gif.animated:
        title = exact[1] if exact else 'Animated GIF'
        return 'Animated GIF', title, 'Multi-frame GIF resource'
    if exact:
        return (*exact, 'Matches a reviewed ASUS image')
    if hint:
        return hint
    if picture.format == 'ICO' or max(picture.width, picture.height) <= 64:
        return 'Other icon', 'Interface icon', 'Small graphic · use unknown'
    return 'Unknown', 'Unidentified image', 'No known resource label'


class _ASUSScanner(FirmwareImageScanner):
    brand = 'ASUS'
    categories = CATEGORIES
    read_standard = True
    compact_previews = True
    animate_gifs = True
    identify = staticmethod(_identity)
    classify = staticmethod(_classify)

    def regions(self, kind, slot, base, body, sections):
        role = _resource_role(slot, sections)
        if not role:
            return
        if kind == 2 and sections:
            # Compressed wrappers are visited again with their original owner.
            # Do not mark the wrapper or an adjacent section as the splash.
            for tag, offset, _, content in sections:
                if tag in (0x18, 0x19):
                    yield base + offset, base + offset + len(content), role
        elif not sections or role[0] != 'Boot logo':
            yield base, base + len(body), role


def scan_asus_logos(data: bytes, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _ASUSScanner(cancelled, progress).scan(data)


def scan_file(path, *, cancelled=lambda: False, progress=lambda message: None) -> ScanResult:
    return _ASUSScanner(cancelled, progress).scan_file(path)
