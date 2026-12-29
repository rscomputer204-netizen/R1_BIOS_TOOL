"""
lenovo_dmi_extractor.py - R1 BIOS Tool
Dedicated DMI and Vital Product Data (VPD) Extractor for Lenovo BIOS Firmware.

Supports:
  1. Lenovo ThinkPad Series (T480, T490, T14, X1 Carbon, E490, P-series, etc.)
  2. Lenovo IdeaPad / Legion / Yoga Series (LCFC, Compal, Quanta, Wistron boards)
  3. Legacy VPD raw block capture (RawBlocks["LENOVO_VPD"])
  4. Separate system models and firmware-family hints
  5. Machine Type Model (MTM) / Product Number (10-character e.g. 20L6..., 81DE...)
  6. Authentic Serial Number extraction (1S barcode, proximity DMI table, or verified prefix)
  7. System UUID (SMBIOS Type 1 or explicitly labelled text)
  8. Board Product / Part Number (SDK... WIN)
  9. Windows OEM Digital License Key (MSDM table & NVRAM store)
  10. Motherboard Tracking ID (Isolated from Serial Number to prevent user confusion)
"""

import os
import re
import uuid
from typing import Union


# Manufacturer strings in Secure Boot certificate subjects are not product records.
_MODEL = re.compile(
    rb'(?<![a-z0-9])(?:ThinkPad|IdeaPad|Legion|Yoga|ThinkBook|ThinkCentre|Lenovo V\d{2})'
    rb'[ \t]+[a-z0-9][a-z0-9 .+_-]{0,62}(?![a-z0-9])', re.I)
_MTM = re.compile(rb'(?:20|21|8[0-3]|90)[A-Z0-9]{8}')
_RELEASE = re.compile(rb'(?:[A-Z0-9]{2}CN\d{2}WW|[A-Z0-9]{3}(?:ET|KT|HT)\d{2}[A-Z])')
_SERIAL = re.compile(rb'(?:GM|PF|MP|YD|PC|PW|R9|L3|8S|MJ|LR|VK|W4|HA|PH|PK|PL|YM|ZN|W8|1S|2S|AA|BA|CA)[A-Z0-9]{6}')
_PLACEHOLDER = re.compile(rb'product|certificate|\b(?:setup|default|support|series|bios|unknown|sample)\b', re.I)


def _real_model(value):
    return (bool(_MODEL.fullmatch(value)) and not _PLACEHOLDER.search(value)
            and any(48 <= b <= 57 for b in value))


def _real_serial(value):
    return (bool(re.fullmatch(rb'[A-Z0-9]{7,12}', value)) and not _RELEASE.fullmatch(value)
            and not _MTM.fullmatch(value) and not value.isdigit() and not value.isalpha()
            and len(set(value)) >= 4 and value not in (b'12345678', b'INVALID0', b'LENOVO00'))


def _one(candidates):
    """Accept equal mirrored copies but never choose a winner between different identities."""
    selected = None
    for value, position in candidates:
        if selected and selected[0] != value:
            return None
        if selected is None:
            selected = (value, position)
    return selected


def _bvdt_records(data):
    # Insyde $BVDT$: fixed-width, NUL-padded BIOS and project fields.
    # Ignore loose version strings in images, certificates and recovery filenames.
    for match in re.finditer(rb'\$BVDT\$', data):
        pos = match.start()
        header = data[pos:pos + 65]
        if len(header) < 65 or header[9] != 36 or header[13] != 36 or header[38] != 36 or header[64] != 36:
            continue
        bios = header[14:38].rstrip(b'\x00')
        platform = header[39:64].rstrip(b'\x00')
        if (re.fullmatch(rb'[A-Z0-9]{2}CN\d{2}WW', bios)
                and re.fullmatch(rb'[A-Z0-9][A-Z0-9._-]{2,22}', platform)
                and not platform.isdigit()):
            yield bios.decode('ascii'), platform.decode('ascii'), pos


def _type1_fields(data):
    """Find bounded SMBIOS type 1 records naming LENOVO in the manufacturer slot."""
    # A Lenovo manufacturer string must occur in the record's own string table.
    # Look backwards only near actual vendor strings, not across all possible UUIDs.
    visited = set()
    for vendor in re.finditer(rb'LENOVO\x00', data, re.I):
        start = max(0, vendor.start() - 256)
        for marker in re.finditer(rb'\x01[\x19\x1a\x1b]', data[start:vendor.start()]):
            pos = start + marker.start()
            if pos in visited:
                continue
            visited.add(pos)
            table = pos + data[pos + 1]
            if table > vendor.start() or data[pos + 24] > 8:
                continue
            end = data.find(b'\0\0', table, min(len(data), table + 1024))
            if end < vendor.end() - 1:
                continue
            values = data[table:end].split(b'\0')
            if not 2 <= len(values) <= 32 or any(not re.fullmatch(rb'[ -~]{1,128}', s) for s in values):
                continue
            indices = list(data[pos + 4:pos + 8]) + list(data[pos + 25:table])
            if max(indices) > len(values) or not indices[0] or not indices[1]:
                continue
            slots = [(b'', 0)]
            cursor = table
            for value in values:
                slots.append((value, cursor))
                cursor += len(value) + 1
            if slots[indices[0]] != (vendor.group()[:-1], vendor.start()):
                continue
            product, version, serial = (slots[i] for i in indices[1:4])
            model = next((field for field in (version, product) if _real_model(field[0])), None)
            mtm = product if _MTM.fullmatch(product[0]) and not product[0].isdigit() else None
            if not model and not mtm:
                continue
            fields = {}
            if model:
                fields['System Model'] = model
            if mtm:
                fields['MTM'] = mtm
            if _real_serial(serial[0]):
                fields['Serial Number'] = serial
            binary_id = data[pos + 8:pos + 24]
            if len(set(binary_id)) > 2:
                fields['UUID'] = (binary_id, pos + 8)
            yield fields


def _write_field(result, name, value, position, encoding='ASCII'):
    if encoding == 'BINARY':
        text = str(uuid.UUID(bytes_le=value)).upper()
    else:
        text = value.decode('ascii')
    result['Details'][name] = text
    result['Offsets'][name] = f'0x{position:X}'
    result['EndOffsets'][name] = f'0x{position + len(value):X}'
    result['Lengths'][name] = len(value)
    result['Encodings'][name] = encoding


class LenovoDMIExtractor:
    # ThinkPad BIOS Family Mapping for firmware where the model name is resolved via BIOS ID
    THINKPAD_BIOS_MAP = {
        "N24ET": "ThinkPad T480",
        "N24HT": "ThinkPad T480",
        "N27ET": "ThinkPad T490",
        "N2IET": "ThinkPad T490 / T590",
        "N2EET": "ThinkPad P1 / X1 Extreme",
        "N2BET": "ThinkPad P52",
        "N1MET": "ThinkPad X131e",
        "N1UET": "ThinkPad T470s",
        "N1QET": "ThinkPad T470",
        "N1OET": "ThinkPad T570",
        "R0YET": "ThinkPad E490 / E590",
        "R0UET": "ThinkPad E480 / E580",
        "R15ET": "ThinkPad E14 / E15 Gen 2",
        "R1EET": "ThinkPad E14 / E15 Gen 3",
        "R1FET": "ThinkPad E14 / E15 Gen 4",
        "N34ET": "ThinkPad T14 Gen 2",
        "N3MET": "ThinkPad T14 Gen 3",
        "N3CET": "ThinkPad T14 Gen 4",
    }

    # Retained for callers that inspect Lenovo serial prefixes.
    LENOVO_SERIAL_PREFIXES = [
        b'PF', b'MP', b'YD', b'PC', b'PW', b'R9', b'L3', b'8S',
        b'MJ', b'LR', b'VK', b'W4', b'HA', b'PH', b'PK', b'PL',
        b'YM', b'ZN', b'1S', b'SN'
    ]

    @staticmethod
    def has_consumer_identity(data):
        return (b'$BVDT$' in data and next(_bvdt_records(data), None) is not None
                and (b'LENV' in data or 'EFI\\Lenovo\\BIOS'.encode('utf-16le') in data
                     or b'LENOVO' in data or b'Lenovo' in data))

    @staticmethod
    def extract(bios_input: Union[str, bytes, bytearray], log_cb=None) -> dict:
        results = {
            "Brand": "Lenovo",
            "Details": {},
            "Offsets": {},
            "EndOffsets": {},
            "Lengths": {},
            "Encodings": {},
            "Regions": {},
            "RelativeOffsets": {},
            "RawBlocks": {}
        }

        def _log(m):
            if log_cb:
                log_cb(m)

        if isinstance(bios_input, (bytes, bytearray)):
            data = bytes(bios_input)
        elif isinstance(bios_input, str):
            if not os.path.exists(bios_input):
                return results
            try:
                with open(bios_input, 'rb') as f:
                    data = f.read()
            except Exception as e:
                _log(f"[Lenovo] Failed to read BIOS file: {e}")
                return results
        else:
            return results

        file_len = len(data)
        if file_len < 0x1000:
            return results

        # ── 1. DETECT VPD / LENV RAW BLOCK ─────────────────────────────────
        vpd_off = -1
        for p in [data.find(b'\xaa\x55VPD\x00'), data.find(b'LENV\x00'), data.find(b'LENC\x00')]:
            if p != -1:
                vpd_off = p
                break

        if vpd_off != -1:
            vpd_size = 0x1000  # 4KB standard for VPD
            if vpd_off + vpd_size <= file_len:
                vpd_bytes = data[vpd_off : vpd_off + vpd_size]
                results["RawBlocks"]["LENOVO_VPD"] = {
                    "start_offset": f"0x{vpd_off:X}",
                    "length": vpd_size,
                    "hex": vpd_bytes.hex(),
                    "region": "BIOS",
                    "relative_offset": f"0x{vpd_off:X}"
                }
                _log(f"[Lenovo] Found VPD Vital Product Data Block @ 0x{vpd_off:X} (Size: {vpd_size}B)")

        # Board firmware is not a chassis identity. These fields are display-only:
        # never put their offsets in the editable DMI map or the serial mirror list.
        releases = {(code, platform) for code, platform, _ in _bvdt_records(data)}
        firmware_fields = {}
        if len(releases) == 1:
            code, platform = next(iter(releases))
            firmware_fields = {'BIOS ID': code, 'Platform ID': platform}
            _log(f'[Lenovo] Insyde firmware: {code} / {platform} (read-only).')
        elif releases:
            _log('[Lenovo] Conflicting BIOS records. Firmware identity not confirmed.')

        # Use actual type 1 slots first, then only bounded product, barcode and serial records.
        rows = list(_type1_fields(data))
        def from_table(field):
            return _one(row[field] for row in rows if field in row)

        if rows:
            model = from_table('System Model')
        else:
            model = _one((match.group().rstrip(), match.start()) for match in _MODEL.finditer(data)
                         if _real_model(match.group().rstrip())
                         and data[match.end():match.end() + 1] in (b'', b'\0', b'\xff', b'\r', b'\n'))
        if model:
            _write_field(results, 'System Model', *model)

        # The 1S barcode has its own explicit MTM and serial slots.
        barcodes = {}
        for match in re.finditer(rb'(?<![A-Z0-9])1S([A-Z0-9]{10})([A-Z0-9]{8})(?![A-Z0-9])', data):
            if _MTM.fullmatch(match[1]) and _real_serial(match[2]):
                barcodes.setdefault(match.group(), match.start())
                if len(barcodes) > 1:
                    break
        barcode = next(iter(barcodes.items())) if len(barcodes) == 1 else None
        mtm = from_table('MTM')
        serial = from_table('Serial Number')
        if not rows and not barcodes:
            mtm = _one((m.group(), m.start()) for m in re.finditer(
                rb'(?<![A-Za-z0-9])(?:20|21|8[0-3]|90)[A-Z0-9]{8}(?![A-Za-z0-9])', data)
                if not m.group().isdigit() and not _RELEASE.fullmatch(m.group()))
        if barcode:
            code, start = barcode
            if ((mtm and mtm[0] != code[2:12]) or (serial and serial[0] != code[12:])
                    or (rows and any(k in r and not from_table(k) for r in rows for k in ('MTM', 'Serial Number')))):
                _log('[Lenovo] Conflicting system / barcode identities; no barcode imported.')
            else:
                _write_field(results, 'Barcode', code, start)
                mtm = mtm or (code[2:12], start + 2)
                serial = serial or (code[12:], start + 12)
        if mtm:
            for key in ('MTM', 'Product Number'):
                _write_field(results, key, *mtm)

        if not serial and not rows and not barcodes:
            # Validated, explicitly named serial slots and the known ThinkPad model layout.
            candidates = []
            for m in re.finditer(rb'(?i)\b(?:System Serial Number|Serial Number|Chassis Serial|SerialNumber|S/N)'
                                 rb'(?:[ \t]*[:=][ \t]*|\x00{1,2})([A-Z0-9]{7,12})(?![a-z0-9])', data):
                if _real_serial(m[1]):
                    candidates.append((m[1], m.start(1)))
            if model and model[0].lower().startswith(b'thinkpad'):
                for distance in (0x42, 0x43, 0x44, 0x45):
                    position = model[1] + distance
                    value = data[position:position + 8]
                    if (len(value) == 8 and _real_serial(value)
                            and data[position-1] in (0, 255) and data[position+8:position+9] in (b'\0', b'\xff')):
                        candidates.append((value, position))
            if not candidates and (model or mtm):
                anchor = (mtm or model)[1]
                for m in _SERIAL.finditer(data, max(0, anchor - 2048), min(file_len, anchor + 2048)):
                    if (_real_serial(m.group()) and data[m.end():m.end() + 1] in (b'\x00', b'\xff')
                            and (not m.start() or data[m.start() - 1] in (0, 255))):
                        candidates.append((m.group(), m.start()))
            serial = _one(candidates)
        if serial:
            for key in ('Serial Number', 'Chassis Serial'):
                _write_field(results, key, *serial)
        if not model or not serial:
            _log('[Lenovo] Missing device fields are unconfirmed, not inferred from firmware names.')

        # ── 5. BOARD TRACKING ID / PART BARCODE (Isolated from Serial Number) ──
        # 13-digit tracking code (e.g. 3305146554645, 3556191310685) from manufacturing / MSDM block
        trk_m = re.search(rb'\b(3[0-9]{12})\b', data)
        if trk_m:
            trk_val = trk_m.group(1).decode('ascii')
            results["Details"]["Board Tracking ID"] = trk_val
            results["Offsets"]["Board Tracking ID"] = f"0x{trk_m.start():X}"
            results["EndOffsets"]["Board Tracking ID"] = f"0x{trk_m.start() + len(trk_val):X}"
            results["Lengths"]["Board Tracking ID"] = len(trk_val)
            results["Encodings"]["Board Tracking ID"] = "ASCII"
            _log(f"[Lenovo] Board Tracking ID: {trk_val} @ 0x{trk_m.start():X}")

        if not releases:
            release = _one((m[1], m.start(1)) for m in re.finditer(
                rb'(?<![A-Z0-9])(?:RESERVE)?([A-Z0-9]{3}(?:ET|KT)\d{2}[A-Z])(?![A-Z0-9])', data))
            if release:
                code, pos = release
                value = code.decode('ascii')
                firmware_fields['BIOS ID'] = value
                version = re.match(rb'\s*\(([0-9][0-9A-Za-z ._-]{0,27})\)', data[pos+len(code):pos+len(code)+34])
                if version:
                    firmware_fields['BIOS Version'] = version[1].decode('ascii')
                date = re.search(rb'\b\d{2}/\d{2}/\d{4}\b', data[max(0, pos-64):pos+128])
                if date:
                    firmware_fields['BIOS Date'] = date.group().decode('ascii')
                family = LenovoDMIExtractor.THINKPAD_BIOS_MAP.get(value[:5])
                if family and not model:
                    firmware_fields['Model family'] = family
        results['Details'].update(firmware_fields)
        results['ReadOnlyFields'] = list(firmware_fields)

        # A valid UUID version alone does not distinguish a system ID from a firmware GUID.
        if rows:
            system_id = from_table('UUID')
            if system_id:
                _write_field(results, 'UUID', *system_id, encoding='BINARY')
        else:
            system_id = _one((m[1], m.start(1)) for m in re.finditer(
                rb'(?i)\b(?:System[ _-]?)?UUID(?:[ \t]*[:=][ \t]*|\x00{1,2})'
                rb'([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})(?![a-f0-9])', data))
            if system_id and uuid.UUID(system_id[0].decode('ascii')).int not in (0, (1 << 128)-1):
                _write_field(results, 'UUID', *system_id)

        # ── 7. BOARD PRODUCT / PART NUMBER ─────────────────────────────────
        sdk_m = re.search(rb'(SDK[A-Z0-9]{6,12}\s+WIN)', data)
        if sdk_m:
            sdk_val = sdk_m.group(1).decode('ascii').strip()
            results["Details"]["Board Product"] = sdk_val
            results["Offsets"]["Board Product"] = f"0x{sdk_m.start():X}"
            results["EndOffsets"]["Board Product"] = f"0x{sdk_m.start() + len(sdk_val):X}"
            results["Lengths"]["Board Product"] = len(sdk_val)
            results["Encodings"]["Board Product"] = "ASCII"
            _log(f"[Lenovo] Board Product: {sdk_val} @ 0x{sdk_m.start():X}")

        # ── 8. WINDOWS OEM DIGITAL LICENSE KEY (MSDM) ──────────────────────
        key_m = re.search(rb'([A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5})', data)
        if key_m:
            key_val = key_m.group(1).decode('ascii')
            results["Details"]["Windows OEM Key"] = key_val
            results["Offsets"]["Windows OEM Key"] = f"0x{key_m.start():X}"
            results["EndOffsets"]["Windows OEM Key"] = f"0x{key_m.start() + len(key_val):X}"
            results["Lengths"]["Windows OEM Key"] = len(key_val)
            results["Encodings"]["Windows OEM Key"] = "ASCII"
            _log(f"[Lenovo] Windows OEM Key: {key_val} @ 0x{key_m.start():X}")

        # ── 9. MULTI-OCCURRENCE SCANNER ────────────────────────────────────
        results["AllOccurrences"] = {}

        def _record_all_instances(field_name, search_val, primary_off_str, role_desc):
            if not search_val or not isinstance(search_val, str) or len(search_val.strip()) < 4:
                return
            val_clean = search_val.strip()
            if field_name not in results["AllOccurrences"]:
                results["AllOccurrences"][field_name] = []

            seen_offsets = set()
            p_off = None
            if primary_off_str and str(primary_off_str).strip() not in ("N/A", "UNKNOWN", "None", ""):
                try:
                    p_off = int(str(primary_off_str), 16) if str(primary_off_str).lower().startswith("0x") else int(primary_off_str)
                except Exception:
                    pass

            for enc in ['utf-16-le', 'ascii']:
                try:
                    b_target = val_clean.encode(enc)
                    enc_label = "UTF-16LE" if enc == 'utf-16-le' else "ASCII"
                    pos = 0
                    while True:
                        idx = data.find(b_target, pos)
                        if idx == -1:
                            break
                        if idx not in seen_offsets:
                            seen_offsets.add(idx)
                            is_primary = (p_off is not None and idx == p_off)
                            role = f"Primary {role_desc}" if is_primary else f"Secondary {role_desc} (Mirror)"
                            results["AllOccurrences"][field_name].append({
                                "value": val_clean,
                                "offset": f"0x{idx:X}",
                                "end_offset": f"0x{idx + len(b_target):X}",
                                "length": len(b_target),
                                "encoding": enc_label,
                                "role": role,
                                "is_primary": is_primary
                            })
                        pos = idx + 1
                except Exception:
                    pass

        for fld, role_name in [
            ("System Model", "Model"),
            ("Serial Number", "Serial"),
            ("MTM", "MTM"),
            ("Board Tracking ID", "Board Tracking ID"),
            ("UUID", "UUID"),
            ("Windows OEM Key", "Windows Key")
        ]:
            if fld in results["Details"]:
                _record_all_instances(fld, results["Details"][fld], results["Offsets"].get(fld, ""), role_name)

        return results
