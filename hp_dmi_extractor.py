import os
import re
import struct

class HPDMIExtractor:
    """
    HP BIOS DMI Extractor — Targeted, GUID-based extraction.

    Discovered from real HP BIOS firmware analysis:
    All HP DMI data is stored inside the BIOS Region's VSS/VSS2 NVRAM store
    as EFI variables identified by specific GUIDs.

    Variable Name (title bar)     GUID                                        Fields contained
    ──────────────────────────────────────────────────────────────────────────────────────────
    HP_MUD    20AB3EB1-3C8F-4A4C-B87E-372426066D97  Serial, Model, SKU, Feature Byte
    HP_CSN    C7DD7777-DE65-8A2F-6545-6642A65539EC  Serial Number (alternate)
    HP_SKU    C7331678-1F65-2A2F-6545-6642A65539EC  SKU / Product Number
    HP_MODEL  05299C28-3958-4C60-084B-A53675B6FF3B  Product Model name
    HP_TAGS   FB3B9ECE-4ABA-4933-B49D-B4D67D892351  Secondary tags
    HP_MAC    3F02B9F8-9810-4560-9738-2394020E6FD1  MAC Address
    BuildId   GfxFactoryConfigFlags (ASCII name)    Build ID string
    """

    # ──────────────────────────────────────────────────────────────────────────
    # GUID bytes in little-endian EFI binary format
    # Each GUID is stored as: DWORD(LE) WORD(LE) WORD(LE) 8-BYTES(BE)
    # ──────────────────────────────────────────────────────────────────────────
    HP_GUIDS = {
        "HP_MUD":   bytes.fromhex("B13EAB20 8F3C 4C4A B87E372426066D97".replace(" ", "")),
        "HP_CSN":   bytes.fromhex("7777DDC7 65DE 2F8A 65456642A65539EC".replace(" ", "")),
        "HP_SKU":   bytes.fromhex("783631C7 651F 2F2A 65456642A65539EC".replace(" ", "")),
        "HP_MODEL": bytes.fromhex("289C2905 5839 604C 084BA53675B6FF3B".replace(" ", "")),
        "HP_TAGS":  bytes.fromhex("CE9E3BFB BA4A 3349 B49DB4D67D892351".replace(" ", "")),
        "HP_MAC":   bytes.fromhex("F8B9023F 1098 6045 97382394020E6FD1".replace(" ", "")),
    }

    # HP_MUD data structure — fixed offsets observed from screenshots:
    # All screenshots showed the SAME internal layout for HP_MUD:
    #
    # Offset  Size  Field
    # 0x00    2     Header/flags (AA 55)
    # 0x02    2     Data length / version
    # 0x04    N     Padding (00 bytes)
    # ...
    # The actual text fields are UTF-16LE encoded, separated by 00 00
    # Observed field order in HP_MUD (from ASCII column analysis):
    #   1. #U? (control header)
    #   2. Padding
    #   3. ~7$& marker then H.P. (HP manufacturer string)
    #   4. _M.U.D... (MUD identifier)
    #   5. S.C.G. / C.N.D. etc. → Serial Number prefix
    #   6. Numbers → Serial Number digits
    #   7. Y.F. / K.5. / Q.1. etc → model sub-version
    #   8. Padding
    #   9. A.B. → Feature Byte / SKU portion
    #   10. _  → separator
    #   11. System block strings (Book model, ProBook, EliteBook etc.)
    #   12. P.G... → Product Number (e.g. P.G.S.M.A.0.0.W.)
    #   13. B... → another serial variant
    #   14. P . E l i t e B o o k → model name in UTF16

    # Serial Number known prefixes (HP factory codes)
    HP_SN_PREFIXES = [
        "5CD", "5CG", "CND", "CNU", "CNF", "CNX",
        "8CG", "CZC", "SGH", "MXL", "TRF", "G6S",
        "BRG", "JPH", "INI", "TW",  "6CM", "2UA",
        "3CR", "7CR", "G3C", "2VQ", "HNT", "NTB",
        "1WT", "4CE", "6CE", "3CE", "PQ", "JP",
    ]

    # Common HP MAC OUI prefixes (first 3 bytes)
    HP_MAC_OUIS = [
        "0c:96:e6", "98:fa:9b", "b4:b6:86", "a8:97:dc",
        "40:b0:34", "d8:9e:f3", "10:02:b5", "5c:b9:01",
        "3c:a6:f6", "e4:e7:49",
    ]

    @staticmethod
    def _guid_bytes(guid_str: str) -> bytes:
        """Convert GUID string (xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx) to EFI LE binary."""
        parts = guid_str.replace("-", "")
        # EFI GUID: first 3 groups LE, last group big-endian
        d1 = int(parts[0:8], 16)
        d2 = int(parts[8:12], 16)
        d3 = int(parts[12:16], 16)
        d4 = bytes.fromhex(parts[16:32])
        return struct.pack("<IHH", d1, d2, d3) + d4

    @staticmethod
    def _find_guid_blocks(content: bytes, guid_bytes: bytes, window: int = 512) -> list:
        """Find all occurrences of a GUID and return (offset, data_chunk) pairs."""
        results = []
        start = 0
        total_len = len(content)
        while True:
            pos = content.find(guid_bytes, start)
            if pos == -1:
                break
            # Grab data before and after the GUID (NVRAM variables have name before GUID)
            block_start = max(0, pos - 64)
            block_end = min(total_len, pos + len(guid_bytes) + window)
            # When inside a valid EFI variable header, clamp strictly to this variable's payload end
            # so adjacent variables (e.g. BuildId right before HP_MUD) cannot bleed in or get sliced mid-string.
            for hdr_off in (44, 48, 60, 32):
                if pos >= hdr_off and content[pos - hdr_off : pos - hdr_off + 2] == b"\xAA\x55":
                    name_sz = int.from_bytes(content[pos - 8 : pos - 4], "little")
                    data_sz = int.from_bytes(content[pos - 4 : pos], "little")
                    if 2 <= name_sz <= 128 and 1 <= data_sz <= 4096:
                        block_end = min(total_len, pos + len(guid_bytes) + name_sz + data_sz)
                    break
            results.append((pos, content[block_start:block_end]))
            start = pos + 1
        return results

    @staticmethod
    def _decode_utf16le_strings(data: bytes, min_len: int = 3) -> list:
        """Extract all printable UTF-16LE strings from a binary block."""
        strings = []
        i = 0
        current = []
        while i < len(data) - 1:
            ch = data[i] | (data[i+1] << 8)
            if 0x20 <= ch <= 0x7E:
                current.append(chr(ch))
            else:
                if len(current) >= min_len:
                    s = ''.join(current).strip()
                    if s:
                        strings.append(s)
                current = []
            i += 2
        if len(current) >= min_len:
            s = ''.join(current).strip()
            if s:
                strings.append(s)
        return strings

    @staticmethod
    def _decode_ascii_strings(data: bytes, min_len: int = 3) -> list:
        """Extract all printable ASCII strings from a binary block."""
        strings = []
        current = []
        for b in data:
            if 0x20 <= b <= 0x7E:
                current.append(chr(b))
            else:
                if len(current) >= min_len:
                    s = ''.join(current).strip()
                    if s:
                        strings.append(s)
                current = []
        if len(current) >= min_len:
            s = ''.join(current).strip()
            if s:
                strings.append(s)
        return strings

    @staticmethod
    def _find_hp_serial(strings: list) -> str | None:
        """Identify HP serial number from a list of decoded strings."""
        prefixes = HPDMIExtractor.HP_SN_PREFIXES
        for s in strings:
            s_upper = s.upper().strip()
            for pref in prefixes:
                if s_upper.startswith(pref) and 8 <= len(s_upper) <= 15:
                    # Validate: serial should be alphanumeric only
                    if re.match(r'^[A-Z0-9]+$', s_upper):
                        return s_upper
        return None

    HP_MODEL_KEYWORDS = (
        "elitebook", "probook", "zbook", "elitedesk", "eliteone",
        "prodesk", "proone", "omnibook", "spectre", "envy", "pavilion",
        "omen", "victus", "dragonfly", "folio", "elite", "stream",
        "chromebook", "workstation", "notebook", "mini", "tower",
        "desktop", "laptop",
    )

    @staticmethod
    def _has_model_keyword(s_lower: str) -> bool:
        """Return True only if string contains a complete (non-truncated) HP family keyword."""
        for kw in HPDMIExtractor.HP_MODEL_KEYWORDS:
            if re.search(rf'(?<![a-z0-9]){kw}(?![a-z0-9])', s_lower):
                return True
        return False

    @staticmethod
    def _score_hp_model(s: str) -> float:
        """
        Calculates a confidence score for an HP model candidate.
        Higher score = genuine commercial product model (e.g. 'HP EliteBook 830 G6').
        Lower score = internal board/config ID (e.g. '103C_5336AN HP EliteBook').
        """
        score = 0.0
        s_clean = s.strip()
        s_lower = s_clean.lower()

        if not HPDMIExtractor._has_model_keyword(s_lower):
            return 0.0
        score += 100.0

        # Commercial generation and model number bonus (e.g. '830 G6', '450 G8', 'G5', 'x360')
        if re.search(r'\b[0-9]{3,4}\s+G[0-9]{1,2}\b', s_clean, re.IGNORECASE):
            score += 250.0
        elif re.search(r'\bG[0-9]{1,2}\b', s_clean, re.IGNORECASE):
            score += 150.0
        elif re.search(r'\b[0-9]{3,4}\b', s_clean):
            score += 100.0
        elif re.search(r'\b(?:13|14|15|16|17)-[a-z0-9]+\b', s_lower):
            score += 180.0

        # Starts with 'HP ' or 'Hewlett-Packard'
        if s_clean.startswith("HP "):
            score += 50.0

        # PENALTY: starts with internal Board ID / SKU prefix like '101C_5J36AN ' or '103C_5336AN '
        if re.match(r'^[A-Z0-9]{4,6}_[A-Z0-9]{4,8}\b', s_clean, re.IGNORECASE):
            score -= 150.0

        # PENALTY: contains internal underscore notation
        if "_" in s_clean:
            score -= 40.0

        return score

    @staticmethod
    def _find_hp_models(strings: list) -> list:
        """
        Identify ALL HP model name candidates from decoded strings,
        sorted by quality score descending.
        Returns list of (candidate_string, score).
        """
        candidates = []
        seen = set()
        for s in strings:
            if len(s) >= 6 and HPDMIExtractor._has_model_keyword(s.lower()):
                cleaned = re.sub(r'[^a-zA-Z0-9\s\-\(\)\/_]', '', s).strip()
                if cleaned and cleaned not in seen:
                    seen.add(cleaned)
                    score = HPDMIExtractor._score_hp_model(cleaned)
                    candidates.append((cleaned, score))

        candidates.sort(key=lambda x: x[1], reverse=True)
        return candidates

    @staticmethod
    def _find_hp_model(strings: list) -> str | None:
        """Legacy compatibility helper: returns highest ranked model."""
        models = HPDMIExtractor._find_hp_models(strings)
        return models[0][0] if models else None

    @staticmethod
    def _locate_field_in_block(block: bytes, block_start: int, val: str):
        """Locates exact absolute byte offset, end offset, byte length, and encoding for a string value in a block."""
        if not val or not isinstance(val, str):
            return None
        val_clean = val.strip()
        for enc in ['utf-16-le', 'ascii']:
            candidates = [val_clean]
            if ' ' in val_clean:
                candidates.append(val_clean.replace(' ', '_'))
                parts = val_clean.split()
                if len(parts) >= 2:
                    candidates.append(parts[0] + '_' + ' '.join(parts[1:]))
            for cand in candidates:
                try:
                    b = cand.encode(enc)
                    rel = block.find(b)
                    if rel != -1:
                        abs_s = block_start + rel
                        abs_e = abs_s + len(b)
                        enc_name = "UTF-16LE" if enc == 'utf-16-le' else "ASCII"
                        return abs_s, abs_e, len(b), enc_name
                except Exception:
                    pass
        return None

    @staticmethod
    def _find_hp_sku(strings: list) -> str | None:
        """HP SKU/Product Number: format like XXXXXX#YYY or 7+ alphanumeric chars."""
        for s in strings:
            s = s.strip()
            # Format: e.g. "8BN35UA#ABA" or "Z4B44AV"
            if re.match(r'^[A-Z0-9]{6,8}#[A-Z]{3}$', s):
                return s
            # Alternative: pure alphanumeric 7-char (product number)
            if re.match(r'^[A-Z0-9]{7}$', s) and s.isupper():
                return s
        return None

    @staticmethod
    def _find_hp_mac(data: bytes) -> tuple | None:
        """Find first valid unicast 6-byte MAC and return (mac_str, rel_offset)."""
        i = 0
        while i <= len(data) - 6:
            mac = data[i:i+6]
            if (mac not in (b'\xff'*6, b'\x00'*6)
                    and mac[:3] not in (b'\x00\x00\x00', b'\xff\xff\xff')
                    and mac[-3:] not in (b'\x00\x00\x00', b'\xff\xff\xff')
                    and len(set(mac)) > 2
                    and (mac[0] & 0x01) == 0):
                # Reject obvious ASCII strings (e.g. "$CPD/..." or "HP...")
                if not all(0x20 <= b <= 0x7E or b == 0x00 for b in mac):
                    return ':'.join(f'{b:02X}' for b in mac), i
            i += 1
        return None

    @staticmethod
    def _find_board_ct(strings: list, sn: str | None = None, sku: str | None = None) -> str | None:
        """Identify HP 14-char System Board CT inside HP_MUD (e.g. PGWGK018JB51O3)."""
        for s in strings:
            s_c = s.strip()
            if s_c in (sn, sku):
                continue
            # System Board CT is strictly 12-16 uppercase alphanumeric chars, contains digits and letters, no dots/spaces/#/_
            if re.match(r'^[A-Z0-9]{12,16}$', s_c) and any(c.isdigit() for c in s_c) and any(c.isalpha() for c in s_c):
                if s_c.upper() not in ("HEWLETTPACKARD", "COMMONBUILTIN", "FACTORYCONFIG"):
                    return s_c
        return None

    @staticmethod
    def _find_efi_vars(content: bytes, var_name: str, expected_guid: bytes = None) -> list:
        """
        Find EFI NVRAM variable records by exact UTF-16LE name.
        Supports 60-byte EDK2 Auth header (StartId AA 55 at name_off - 60)
        and 48-byte standard EDK2 header.
        Returns sorted list of dicts (active state==0x3F with real payload first).
        """
        sig = (var_name + "\x00").encode("utf-16le")
        found = []
        pos = 0
        while True:
            idx = content.find(sig, pos)
            if idx == -1:
                break
            pos = idx + len(sig)
            if idx < 48:
                continue

            name_sz = int.from_bytes(content[idx-24:idx-20], "little")
            data_sz = int.from_bytes(content[idx-20:idx-16], "little")
            guid_b = content[idx-16:idx]
            if name_sz != len(sig) or not (1 <= data_sz <= 4096):
                continue
            if expected_guid and guid_b != expected_guid:
                continue

            val_start = idx + name_sz
            if val_start + data_sz > len(content):
                continue

            # Detect EDK2 / Insyde variable header start (60B Auth, 48B, 44B, or 32B standard EFI_VARIABLE_HEADER)
            hdr_start = None
            state = 0xFF
            if idx >= 60 and content[idx-60:idx-58] == b"\xAA\x55":
                hdr_start = idx - 60
                state = content[hdr_start + 2]
            elif idx >= 48 and content[idx-48:idx-46] == b"\xAA\x55":
                hdr_start = idx - 48
                state = content[hdr_start + 2]
            elif idx >= 44 and content[idx-44:idx-42] == b"\xAA\x55":
                hdr_start = idx - 44
                state = content[hdr_start + 2]
            elif idx >= 32 and content[idx-32:idx-30] == b"\xAA\x55":
                hdr_start = idx - 32
                state = content[hdr_start + 2]

            payload = content[val_start : val_start + data_sz]
            is_active = (state == 0x3F)
            has_data = any(b not in (0x00, 0xFF) for b in payload)
            found.append({
                "name": var_name,
                "name_offset": idx,
                "guid_offset": idx - 16,
                "hdr_offset": hdr_start if hdr_start is not None else (idx - 60),
                "total_len": (val_start + data_sz) - (hdr_start if hdr_start is not None else (idx - 60)),
                "val_offset": val_start,
                "data_size": data_sz,
                "state": state,
                "is_active": is_active,
                "has_data": has_data,
                "payload": payload,
            })

        found.sort(key=lambda x: (1 if x["is_active"] else 0, 1 if x["has_data"] else 0), reverse=True)
        return found

    @staticmethod
    def _assemble_feature_byte_segments(segments: list) -> str | None:
        """
        Combine HP Feature Byte segments cleanly across all HP formats:
        - Single segment ending with .XX -> return as-is.
        - Multi-segment where each segment ends with .XX -> join with space ('Part1.NB Part2.tY').
        - Multi-segment split at a fixed buffer boundary (first has no .XX, remainder ends with .XX, even short e.g. 'k8.Eg' or '.Eg') -> join directly.
        """
        valid = []
        for idx_s, s in enumerate(segments):
            s_c = s.strip().rstrip(";")
            is_short_suffix = bool(valid) and re.match(r'^[A-Za-z0-9]{0,5}\.[A-Za-z0-9]{2}$', s_c)
            is_segment = len(s_c) >= 6 and re.match(r'^[A-Za-z0-9]+(?:\.[A-Za-z0-9]{2})?$', s_c)
            if not (is_segment or is_short_suffix):
                continue
            if any(x in s_c.lower() for x in ["factoryconfig", "buildid", "mud", "options", "setup", "default", "bornondate", "systemids", "manufacturing"]):
                continue
            # Filter out BuildID / Serial / Model / Board CT noise before first FeatureByte chunk
            if not valid and len(s_c) < 12 and not re.search(r'\.[A-Za-z0-9]{2}$', s_c):
                continue
            valid.append(s_c)

        if not valid:
            return None

        if len(valid) == 1:
            return valid[0] if (len(valid[0]) >= 12 and re.search(r'\.[A-Za-z0-9]{2}$', valid[0])) else None

        # Combine consecutive segments belonging to the Feature Byte
        assembled = valid[0]
        for nxt in valid[1:]:
            if re.search(r'\.[A-Za-z0-9]{2}$', assembled):
                # Previous block already completed its .XX checksum -> separate with space
                if re.search(r'\.[A-Za-z0-9]{2}$', nxt):
                    assembled += " " + nxt
            else:
                # Split across fixed buffer (e.g. 40 chars + remainder ending in .XX)
                assembled += nxt

        return assembled if (len(assembled) >= 12 and re.search(r'\.[A-Za-z0-9]{2}$', assembled)) else None

    @staticmethod
    def _extract_feature_byte(content: bytes) -> dict:
        """
        Extract authentic HP Feature Byte across ALL HP models & firmware types:
          1. EDK2 / Insyde 'FactoryConfig' EFI variable (HP_MUD GUID or any GUID, 32/44/48/60B header)
          2. AMI NVAR 'FactoryConfig' / 'FeatureByte' variable
          3. AMI / Insyde 'FBYTE#...' OEM string (ASCII & UTF-16LE, single or multi-part)
          4. HP 'SystemIds' UTF-16LE block (desktops / workstations)
          5. Generic NVRAM UTF-16LE Feature Byte fallback (long code + '.XX' suffix inside NVRAM)
        """
        # 1. Primary: EDK2 / Insyde FactoryConfig EFI variable
        fc_vars = HPDMIExtractor._find_efi_vars(content, "FactoryConfig", HPDMIExtractor.HP_GUIDS["HP_MUD"])
        if not fc_vars:
            fc_vars = HPDMIExtractor._find_efi_vars(content, "FactoryConfig")

        for fv in fc_vars:
            if not fv["has_data"]:
                continue
            u16_segs = HPDMIExtractor._decode_utf16le_strings(fv["payload"], min_len=3)
            fb_str = HPDMIExtractor._assemble_feature_byte_segments(u16_segs)
            if not fb_str:
                asc_segs = HPDMIExtractor._decode_ascii_strings(fv["payload"], min_len=3)
                fb_str = HPDMIExtractor._assemble_feature_byte_segments(asc_segs)
                enc_used = "ASCII"
                segs_used = asc_segs
            else:
                enc_used = "UTF-16LE"
                segs_used = u16_segs

            if fb_str:
                first_seg = segs_used[0].strip() if segs_used else fb_str
                last_seg = segs_used[-1].strip() if segs_used else first_seg
                codec = "utf-16le" if enc_used == "UTF-16LE" else "ascii"
                last_b = last_seg.encode(codec)
                last_rel = fv["payload"].find(last_b)
                span_end = (fv["val_offset"] + last_rel + len(last_b)) if last_rel != -1 else (fv["val_offset"] + len(first_seg.encode(codec)))
                return {
                    "value": fb_str,
                    "offset": fv["val_offset"],
                    "end_offset": span_end,
                    "length": span_end - fv["val_offset"],
                    "encoding": enc_used,
                    "source": "FactoryConfig_Var",
                    "raw_block": {
                        "name": "HP_FACTORY_CONFIG",
                        "start_offset": f"0x{fv['hdr_offset']:X}",
                        "guid_offset": f"0x{fv['guid_offset']:X}",
                        "length": fv["total_len"],
                        "hex": content[fv["hdr_offset"] : fv["hdr_offset"] + fv["total_len"]].hex(),
                        "guid": "HP_MUD",
                    },
                }

        # 2. AMI NVAR 'FactoryConfig' (ASCII header inside AMI Aptio NVAR store)
        pos = 0
        while True:
            n_idx = content.find(b"FactoryConfig\x00", pos)
            if n_idx == -1:
                break
            pos = n_idx + 14
            nvar_idx = content.rfind(b"NVAR", max(0, n_idx - 24), n_idx)
            if nvar_idx != -1:
                rec_sz = int.from_bytes(content[nvar_idx+4:nvar_idx+6], "little")
                flags = content[nvar_idx+9]
                if (flags & 0x80) and 24 <= rec_sz <= 1024 and nvar_idx + rec_sz <= len(content):
                    v_off = n_idx + 14
                    payload = content[v_off : nvar_idx + rec_sz]
                    u16_segs = HPDMIExtractor._decode_utf16le_strings(payload, min_len=3)
                    fb_str = HPDMIExtractor._assemble_feature_byte_segments(u16_segs)
                    enc_used = "UTF-16LE"
                    if not fb_str:
                        asc_segs = HPDMIExtractor._decode_ascii_strings(payload, min_len=3)
                        fb_str = HPDMIExtractor._assemble_feature_byte_segments(asc_segs)
                        enc_used = "ASCII"
                    if fb_str:
                        return {
                            "value": fb_str,
                            "offset": v_off,
                            "end_offset": nvar_idx + rec_sz,
                            "length": (nvar_idx + rec_sz) - v_off,
                            "encoding": enc_used,
                            "source": "FactoryConfig_NVAR",
                        }

        # 3. AMI NVAR / Insyde / SMBIOS Type 11 'FBYTE#...' (ASCII single or multi-part)
        for fb_m in re.finditer(rb'FBYTE#([A-Za-z0-9]{8,100}\.[A-Za-z0-9]{2}(?:\s+[A-Za-z0-9]{4,100}\.[A-Za-z0-9]{2})*)', content):
            fb_str = " ".join(fb_m.group(1).decode("ascii", errors="ignore").split())
            if len(fb_str) >= 12:
                return {
                    "value": fb_str,
                    "offset": fb_m.start(1),
                    "end_offset": fb_m.end(1),
                    "length": fb_m.end(1) - fb_m.start(1),
                    "encoding": "ASCII",
                    "source": "FBYTE_NVAR",
                }

        # UTF-16LE FBYTE# variant
        u16_fbyte = "FBYTE#".encode("utf-16le")
        pos = 0
        while True:
            fi = content.find(u16_fbyte, pos)
            if fi == -1:
                break
            pos = fi + len(u16_fbyte)
            chunk = content[pos : min(len(content), pos + 256)]
            u16_segs = HPDMIExtractor._decode_utf16le_strings(chunk, min_len=3)
            if u16_segs:
                raw_fb = u16_segs[0].rstrip(";").strip()
                if len(raw_fb) >= 12 and re.search(r'\.[A-Za-z0-9]{2}$', raw_fb):
                    raw_b = raw_fb.encode("utf-16le")
                    return {
                        "value": raw_fb,
                        "offset": pos,
                        "end_offset": pos + len(raw_b),
                        "length": len(raw_b),
                        "encoding": "UTF-16LE",
                        "source": "FBYTE_UTF16",
                    }

        # 4. SystemIds UTF-16LE block (HP AMI desktops / workstations)
        sys_idx = content.find("SystemIds\x00".encode("utf-16le"))
        if sys_idx != -1:
            chunk = content[sys_idx : min(len(content), sys_idx + 1280)]
            u16_segs = HPDMIExtractor._decode_utf16le_strings(chunk, min_len=3)
            fb_str = HPDMIExtractor._assemble_feature_byte_segments(u16_segs)
            if fb_str:
                # Find offset of first matching feature segment
                fb_start_seg = next((s for s in u16_segs if s.strip() in fb_str and len(s.strip()) >= 8), u16_segs[0])
                first_b = fb_start_seg.encode("utf-16le")
                rel = chunk.find(first_b)
                off = sys_idx + rel if rel != -1 else sys_idx
                return {
                    "value": fb_str,
                    "offset": off,
                    "end_offset": off + len(first_b),
                    "length": len(first_b),
                    "encoding": "UTF-16LE",
                    "source": "SystemIds_Var",
                }

        # 5. Deep NVRAM Fallback: Strict HP Feature Byte shape (even code pairs >= 16 chars + .XX) in UTF-16LE
        # Look only in NVRAM-like blocks near HP_MUD or BuildId to prevent code false positives
        for anchor_b in (HPDMIExtractor.HP_GUIDS["HP_MUD"], b"BuildId", b"B\x00u\x00i\x00l\x00d\x00I\x00d\x00"):
            a_pos = 0
            while True:
                ai = content.find(anchor_b, a_pos)
                if ai == -1:
                    break
                a_pos = ai + len(anchor_b)
                win_start = max(0, ai - 512)
                win = content[win_start : min(len(content), ai + 2048)]
                for m in re.finditer(rb'(?:[A-Za-z0-9]\x00){16,85}\.\x00[A-Za-z0-9]\x00[A-Za-z0-9]\x00', win):
                    cand = m.group(0).decode("utf-16le", errors="ignore")
                    if not any(w in cand.lower() for w in ("http", "setup", "driver", "intel", "system", "version", "efi", "inf", "dll", "exe", "com", "org", "bios")):
                        abs_off = win_start + m.start()
                        return {
                            "value": cand,
                            "offset": abs_off,
                            "end_offset": abs_off + len(m.group(0)),
                            "length": len(m.group(0)),
                            "encoding": "UTF-16LE",
                            "source": "HP_NVRAM_Fallback",
                        }

        return {}

    @staticmethod
    def _extract_from_mud_block(data: bytes) -> dict:
        result = {}
        ascii_strings = HPDMIExtractor._decode_ascii_strings(data)
        utf16_strings = HPDMIExtractor._decode_utf16le_strings(data)
        all_strings = utf16_strings + ascii_strings

        sn = HPDMIExtractor._find_hp_serial(all_strings)
        if sn: result["Serial Number"] = sn
        models = HPDMIExtractor._find_hp_models(all_strings)
        if models:
            result["System Model"] = models[0][0]
            alt_list = [m[0] for m in models[1:]]
            if alt_list:
                result["Alt Models"] = alt_list
        sku = HPDMIExtractor._find_hp_sku(all_strings)
        if sku: result["Product Number"] = sku
        ct = HPDMIExtractor._find_board_ct(all_strings, sn=sn, sku=sku)
        if ct: result["System Board CT"] = ct
        return result

    @staticmethod
    def _extract_csn_block(data: bytes) -> dict:
        result = {}
        utf16_strings = HPDMIExtractor._decode_utf16le_strings(data, min_len=6)
        sn = HPDMIExtractor._find_hp_serial(utf16_strings)
        if sn: result["Serial Number (CSN)"] = sn
        return result

    @staticmethod
    def _extract_sku_block(data: bytes) -> dict:
        result = {}
        utf16_strings = HPDMIExtractor._decode_utf16le_strings(data, min_len=4)
        ascii_strings = HPDMIExtractor._decode_ascii_strings(data, min_len=4)
        sku = HPDMIExtractor._find_hp_sku(utf16_strings + ascii_strings)
        if sku: result["SKU Number"] = sku
        return result

    @staticmethod
    def _extract_model_block(data: bytes) -> dict:
        result = {}
        utf16_strings = HPDMIExtractor._decode_utf16le_strings(data, min_len=5)
        model = HPDMIExtractor._find_hp_model(utf16_strings)
        if model: result["System Model"] = model
        return result

    @staticmethod
    def _extract_mac_block(data: bytes, base_offset: int = 0) -> dict:
        """Extract 6-byte MAC and exact absolute offset from an HP_MAC block."""
        result = {}
        ff_end = 0
        for i in range(len(data) - 1):
            if data[i] == 0xFF and data[i+1] == 0xFF:
                ff_end = i + 2
        search_data = data[ff_end:ff_end + 64]
        found = HPDMIExtractor._find_hp_mac(search_data)
        if found:
            mac_str, rel_i = found
            result["MAC Address"] = mac_str
            result["_mac_abs_offset"] = base_offset + ff_end + rel_i
        else:
            found2 = HPDMIExtractor._find_hp_mac(data)
            if found2:
                mac_str, rel_i = found2
                result["MAC Address"] = mac_str
                result["_mac_abs_offset"] = base_offset + rel_i
        return result

    @staticmethod
    def _extract_build_id(content: bytes) -> dict:
        """Extract Build ID from active UTF-16LE 'BuildId' EFI var or ASCII 'BUILDID#'."""
        result = {}

        # 1. Active EDK2 BuildId EFI variable (UTF-16LE)
        bid_vars = HPDMIExtractor._find_efi_vars(content, "BuildId", HPDMIExtractor.HP_GUIDS["HP_MUD"])
        if not bid_vars:
            bid_vars = HPDMIExtractor._find_efi_vars(content, "BuildId")
        for bv in bid_vars:
            if not bv["has_data"]:
                continue
            u16 = HPDMIExtractor._decode_utf16le_strings(bv["payload"], min_len=6)
            for s in u16:
                cleaned = s.replace('#', '').replace('.', '').strip()
                if len(cleaned) >= 8 and re.match(r'^[A-Za-z0-9#\.]+$', s):
                    raw_b = s.encode("utf-16le")
                    rel = bv["payload"].find(raw_b)
                    off = bv["val_offset"] + (rel if rel != -1 else 0)
                    result["Build ID"] = s
                    result["Build ID Offset"] = f"0x{off:X}"
                    result["Build ID EndOffset"] = f"0x{off + len(raw_b):X}"
                    result["Build ID Length"] = len(raw_b)
                    result["Build ID Encoding"] = "UTF-16LE"
                    result["_raw_block"] = {
                        "name": "HP_BUILD_ID",
                        "start_offset": f"0x{bv['hdr_offset']:X}",
                        "guid_offset": f"0x{bv['guid_offset']:X}",
                        "length": bv["total_len"],
                        "hex": content[bv["hdr_offset"] : bv["hdr_offset"] + bv["total_len"]].hex(),
                        "guid": "HP_MUD",
                    }
                    return result

        # 2. ASCII AMI NVAR: BUILDID#17WWF2ET601#SACJ#DACJ
        m_asc = re.search(rb'BUILDID#([A-Za-z0-9#]{8,40})', content)
        if m_asc:
            val = m_asc.group(1).decode("ascii", errors="ignore").strip()
            result["Build ID"] = val
            result["Build ID Offset"] = f"0x{m_asc.start(1):X}"
            result["Build ID EndOffset"] = f"0x{m_asc.end(1):X}"
            result["Build ID Length"] = len(val)
            result["Build ID Encoding"] = "ASCII"
            return result

        return result

    @classmethod
    def extract(cls, bios_path: str, log_cb=None) -> dict:
        results = {
            "Brand": "HP",
            "Details": {},
            "Offsets": {},
            "EndOffsets": {},
            "Lengths": {},
            "Encodings": {},
            "Source": {},
            "RawBlocks": {}
        }

        if not os.path.exists(bios_path):
            if log_cb: log_cb("[HP_DMI] File not found.")
            return results

        try:
            with open(bios_path, 'rb') as f:
                content = f.read()
        except Exception as e:
            if log_cb: log_cb(f"[HP_DMI] Failed to read file: {e}")
            return results

        if log_cb: log_cb("[HP_DMI] Starting GUID-based targeted extraction...")

        mud_guid = cls.HP_GUIDS["HP_MUD"]
        mud_blocks = cls._find_guid_blocks(content, mud_guid, window=512)
        if mud_blocks:
            if log_cb: log_cb(f"[HP_DMI] Found HP_MUD GUID at {len(mud_blocks)} location(s).")
            def _rank(b_item):
                p, blk = b_item
                ext = cls._extract_from_mud_block(blk)
                sc = 0.0
                if "Serial Number" in ext: sc += 100.0
                if "Product Number" in ext: sc += 50.0
                if "System Model" in ext: sc += 25.0 + max(0.0, cls._score_hp_model(ext["System Model"]))
                return sc
            mud_blocks.sort(key=_rank, reverse=True)
            for (off, block) in mud_blocks:
                b_start = max(0, off - 64)
                extracted = cls._extract_from_mud_block(block)

                # Capture active raw EFI variable block for full-structure migration
                if ("Serial Number" in extracted or "System Model" in extracted) and "HP_MUD" not in results["RawBlocks"]:
                    hdr_start = off - 44 if (off >= 44 and content[off-44:off-42] == b"\xAA\x55") else (off - 32)
                    if hdr_start >= 0 and off >= 8:
                        name_sz = int.from_bytes(content[off-8:off-4], 'little')
                        data_sz = int.from_bytes(content[off-4:off], 'little')
                        hdr_len = (off - hdr_start)
                        if 4 <= name_sz <= 64 and 10 <= data_sz <= 4096:
                            total_len = hdr_len + 16 + name_sz + data_sz
                            if hdr_start + total_len <= len(content):
                                raw_bytes = content[hdr_start : hdr_start + total_len]
                                results["RawBlocks"]["HP_MUD"] = {
                                    "start_offset": f"0x{hdr_start:X}",
                                    "guid_offset": f"0x{off:X}",
                                    "length": total_len,
                                    "hex": raw_bytes.hex(),
                                    "guid": "HP_MUD"
                                }

                for key, val in extracted.items():
                    if "Offset" in key or not val: continue
                    if key == "Alt Models":
                        # Record alt/board model locations
                        if isinstance(val, list):
                            for alt_m in val:
                                loc = cls._locate_field_in_block(block, b_start, alt_m)
                                if loc and "Board Model" not in results["Details"]:
                                    s, e, l, enc = loc
                                    results["Details"]["Board Model"] = alt_m
                                    results["Offsets"]["Board Model"] = f"0x{s:X}"
                                    results["EndOffsets"]["Board Model"] = f"0x{e:X}"
                                    results["Lengths"]["Board Model"] = l
                                    results["Encodings"]["Board Model"] = enc
                                    results["Source"]["Board Model"] = "HP_MUD"
                        continue

                    replace_model = (
                        key == "System Model"
                        and cls._score_hp_model(val) > cls._score_hp_model(results["Details"].get(key, ""))
                    )
                    if key not in results["Details"] or replace_model:
                        loc = cls._locate_field_in_block(block, b_start, val)
                        if loc:
                            s, e, l, enc = loc
                            results["Details"][key] = val
                            results["Offsets"][key] = f"0x{s:X}"
                            results["EndOffsets"][key] = f"0x{e:X}"
                            results["Lengths"][key] = l
                            results["Encodings"][key] = enc
                            results["Source"][key] = "HP_MUD"
        else:
            if log_cb: log_cb("[HP_DMI] HP_MUD GUID not found. Falling back...")

        csn_guid = cls.HP_GUIDS["HP_CSN"]
        csn_blocks = cls._find_guid_blocks(content, csn_guid, window=256)
        for (off, block) in csn_blocks:
            b_start = max(0, off - 64)
            extracted = cls._extract_csn_block(block)
            for key, val in extracted.items():
                if not val: continue
                loc = cls._locate_field_in_block(block, b_start, val)
                if "Serial Number" not in results["Details"]:
                    if loc:
                        s, e, l, enc = loc
                        results["Details"]["Serial Number"] = val
                        results["Offsets"]["Serial Number"] = f"0x{s:X}"
                        results["EndOffsets"]["Serial Number"] = f"0x{e:X}"
                        results["Lengths"]["Serial Number"] = l
                        results["Encodings"]["Serial Number"] = enc
                        results["Source"]["Serial Number"] = "HP_CSN"
                if key not in results["Details"] and loc:
                    s, e, l, enc = loc
                    results["Details"][key] = val
                    results["Offsets"][key] = f"0x{s:X}"
                    results["EndOffsets"][key] = f"0x{e:X}"
                    results["Lengths"][key] = l
                    results["Encodings"][key] = enc
                    results["Source"][key] = "HP_CSN"

        sku_guid = cls.HP_GUIDS["HP_SKU"]
        sku_blocks = cls._find_guid_blocks(content, sku_guid, window=256)
        for (off, block) in sku_blocks:
            b_start = max(0, off - 64)
            extracted = cls._extract_sku_block(block)
            for key, val in extracted.items():
                if not val or key in results["Details"]: continue
                loc = cls._locate_field_in_block(block, b_start, val)
                if loc:
                    s, e, l, enc = loc
                    results["Details"][key] = val
                    results["Offsets"][key] = f"0x{s:X}"
                    results["EndOffsets"][key] = f"0x{e:X}"
                    results["Lengths"][key] = l
                    results["Encodings"][key] = enc
                    results["Source"][key] = "HP_SKU"

        model_guid = cls.HP_GUIDS["HP_MODEL"]
        model_blocks = cls._find_guid_blocks(content, model_guid, window=256)
        for (off, block) in model_blocks:
            b_start = max(0, off - 64)
            extracted = cls._extract_model_block(block)
            for key, val in extracted.items():
                if not val: continue
                loc = cls._locate_field_in_block(block, b_start, val)
                if loc:
                    s, e, l, enc = loc
                    # Only replace if higher quality or not present
                    if key not in results["Details"] or cls._score_hp_model(val) > cls._score_hp_model(results["Details"].get(key, "")):
                        results["Details"][key] = val
                        results["Offsets"][key] = f"0x{s:X}"
                        results["EndOffsets"][key] = f"0x{e:X}"
                        results["Lengths"][key] = l
                        results["Encodings"][key] = enc
                        results["Source"][key] = "HP_MODEL"

        # ── Authentic HP Feature Byte (FactoryConfig / FBYTE# / SystemIds) ───
        fb_info = cls._extract_feature_byte(content)
        if fb_info and "Feature Byte" not in results["Details"]:
            results["Details"]["Feature Byte"] = fb_info["value"]
            results["Offsets"]["Feature Byte"] = f"0x{fb_info['offset']:X}"
            results["EndOffsets"]["Feature Byte"] = f"0x{fb_info['end_offset']:X}"
            results["Lengths"]["Feature Byte"] = fb_info["length"]
            results["Encodings"]["Feature Byte"] = fb_info["encoding"]
            results["Source"]["Feature Byte"] = fb_info["source"]
            if "raw_block" in fb_info:
                rb = fb_info["raw_block"]
                results["RawBlocks"][rb["name"]] = rb

        # ── AMI NVAR DmiVar fallback (HP Desktops e.g. 280 G3) ───────────────
        ami_dmi_map = [
            (b"DmiVar0100010500\x00", "System Model"),
            (b"DmiVar0100010700\x00", "Serial Number"),
            (b"DmiVar0100011900\x00", "Product Number"),
            (b"DmiVar0200020500\x00", "Board ID"),
            (b"DmiVar0200020700\x00", "System Board CT"),
        ]
        for d_sig, d_key in ami_dmi_map:
            if d_key in results["Details"]:
                continue
            d_idx = content.find(d_sig)
            if d_idx != -1:
                v_start = d_idx + len(d_sig)
                v_end = content.find(b"\x00", v_start, min(len(content), v_start + 96))
                if v_end != -1 and v_end > v_start:
                    d_val = content[v_start:v_end].decode("ascii", errors="ignore").strip()
                    if d_val and len(d_val) >= 3:
                        results["Details"][d_key] = d_val
                        results["Offsets"][d_key] = f"0x{v_start:X}"
                        results["EndOffsets"][d_key] = f"0x{v_end:X}"
                        results["Lengths"][d_key] = v_end - v_start
                        results["Encodings"][d_key] = "ASCII"
                        results["Source"][d_key] = "AMI_DmiVar"

        # ── HP Embedded / Host-Based LAN MAC EFI Variables ────────────────────
        def _is_valid_mac6(mb: bytes) -> bool:
            return (
                len(mb) == 6
                and mb not in (b"\x00" * 6, b"\xFF" * 6)
                and (mb[0] & 0x01) == 0
                and len(set(mb)) > 2
                and not all(0x20 <= b <= 0x7E or b == 0x00 for b in mb)
            )

        def _record_hp_mac(ev: dict, mac_off: int, mac_bytes: bytes, source_name: str, raw_name: str):
            results["Details"]["MAC Address"] = ":".join(f"{b:02X}" for b in mac_bytes)
            results["Offsets"]["MAC Address"] = f"0x{mac_off:X}"
            results["EndOffsets"]["MAC Address"] = f"0x{mac_off + 6:X}"
            results["Lengths"]["MAC Address"] = 6
            results["Encodings"]["MAC Address"] = "HEX"
            results["Source"]["MAC Address"] = source_name
            results["RawBlocks"][raw_name] = {
                "start_offset": f"0x{ev['hdr_offset']:X}",
                "guid_offset": f"0x{ev['guid_offset']:X}",
                "length": ev["total_len"],
                "hex": content[ev["hdr_offset"] : ev["hdr_offset"] + ev["total_len"]].hex(),
                "guid": "HP_TAGS",
            }

        elan_vars = cls._find_efi_vars(content, "HpHBMAEmbeddedLanConfig")
        for ev in elan_vars:
            if ev["data_size"] >= 7:
                # Byte 0 is flag (0x00), bytes 1..6 are the 6-byte hardware MAC
                mac_bytes = ev["payload"][1:7]
                if _is_valid_mac6(mac_bytes):
                    _record_hp_mac(ev, ev["val_offset"] + 1, mac_bytes, "HpHBMAEmbeddedLanConfig", "HP_EMB_LAN")
                    break

        mac_guid = cls.HP_GUIDS["HP_MAC"]
        mac_blocks = cls._find_guid_blocks(content, mac_guid, window=128)
        for (off, block) in mac_blocks:
            b_start = max(0, off - 64)
            extracted = cls._extract_mac_block(block, base_offset=b_start)
            val = extracted.get("MAC Address")
            abs_mac_off = extracted.get("_mac_abs_offset")
            if val and abs_mac_off is not None and "MAC Address" not in results["Details"]:
                results["Details"]["MAC Address"] = val
                results["Offsets"]["MAC Address"] = f"0x{abs_mac_off:X}"
                results["EndOffsets"]["MAC Address"] = f"0x{abs_mac_off + 6:X}"
                results["Lengths"]["MAC Address"] = 6
                results["Encodings"]["MAC Address"] = "HEX"
                results["Source"]["MAC Address"] = "HP_MAC_ADDRESS"

        # Thin-and-light HP models without onboard RJ45 (e.g. EliteBook 840 G8 / 850 G7 / Firefly G7)
        # store their HP Host-Based MAC Address in HpHBMAAddressSubmit (2x 6-byte MAC + padding).
        if "MAC Address" not in results["Details"]:
            for ev in cls._find_efi_vars(content, "HpHBMAAddressSubmit"):
                if ev["data_size"] >= 12:
                    mac1 = ev["payload"][0:6]
                    mac2 = ev["payload"][6:12]
                    if _is_valid_mac6(mac1) and (mac1 == mac2 or mac2 == b"\x00" * 6):
                        _record_hp_mac(ev, ev["val_offset"], mac1, "HpHBMAAddressSubmit", "HP_HBMA_ADDR")
                        break

        build = cls._extract_build_id(content)
        for key, val in build.items():
            if key == "_raw_block":
                results["RawBlocks"][val["name"]] = val
                continue
            if "Offset" not in key and "Length" not in key and "Encoding" not in key and key not in results["Details"]:
                results["Details"][key] = val
                if f"{key} Offset" in build: results["Offsets"][key] = build[f"{key} Offset"]
                if f"{key} EndOffset" in build: results["EndOffsets"][key] = build[f"{key} EndOffset"]
                if f"{key} Length" in build: results["Lengths"][key] = build[f"{key} Length"]
                if f"{key} Encoding" in build: results["Encodings"][key] = build[f"{key} Encoding"]
                results["Source"][key] = "BuildId_Var"

        # ── 7. MULTI-OCCURRENCE DISCOVERY (Scan whole binary for all locations) ─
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
                except:
                    pass

            for enc in ['utf-16-le', 'ascii']:
                try:
                    b_target = val_clean.encode(enc)
                    enc_label = "UTF-16LE" if enc == 'utf-16-le' else "ASCII"
                    pos = 0
                    while True:
                        idx = content.find(b_target, pos)
                        if idx == -1: break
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
                except:
                    pass

        # Scan instances for main fields
        if "System Model" in results["Details"]:
            _record_all_instances(
                "System Model",
                results["Details"]["System Model"],
                results["Offsets"].get("System Model", ""),
                "Model"
            )

        if "Board Model" in results["Details"]:
            _record_all_instances(
                "System Model",
                results["Details"]["Board Model"],
                results["Offsets"].get("Board Model", ""),
                "Board / Config Model"
            )

        if "Serial Number" in results["Details"]:
            _record_all_instances(
                "Serial Number",
                results["Details"]["Serial Number"],
                results["Offsets"].get("Serial Number", ""),
                "Serial"
            )

        if "Feature Byte" in results["Details"]:
            fb_val = results["Details"]["Feature Byte"]
            # For multi-part space-separated Feature Bytes, search each part as well
            for fb_part in fb_val.split():
                if len(fb_part) >= 6:
                    _record_all_instances(
                        "Feature Byte",
                        fb_part,
                        results["Offsets"].get("Feature Byte", ""),
                        "Feature Byte"
                    )

        if "System Board CT" in results["Details"]:
            _record_all_instances(
                "System Board CT",
                results["Details"]["System Board CT"],
                results["Offsets"].get("System Board CT", ""),
                "System Board CT"
            )

        if "Build ID" in results["Details"]:
            _record_all_instances(
                "Build ID",
                results["Details"]["Build ID"],
                results["Offsets"].get("Build ID", ""),
                "Build ID"
            )

        # ── 8. Summary log ─────────────────────────────────────────────────────
        if log_cb:
            found = len(results["Details"])
            if found > 0:
                log_cb(f"[HP_DMI] Extraction complete. {found} field(s) found:")
                for k, v in results["Details"].items():
                    src = results["Source"].get(k, "?")
                    off = results["Offsets"].get(k, "?")
                    log_cb(f"  [{src}] {k}: {v}  (@ {off})")
                if results["AllOccurrences"]:
                    for fk, occurrences in results["AllOccurrences"].items():
                        if len(occurrences) > 1:
                            log_cb(f"  [MULTI-LOCATION] {fk} exists at {len(occurrences)} location(s) in firmware:")
                            for occ in occurrences:
                                log_cb(f"    - {occ['value']} @ {occ['offset']} ({occ['encoding']} | {occ['role']})")
            else:
                log_cb("[HP_DMI] No HP DMI fields could be extracted from this file.")

        return results


# ─── Backward-compatible wrapper for dmi_extractor.py ────────────────────────

def extract_hp_targeted(bios_path: str, log_cb=None) -> dict:
    """Drop-in replacement for DMIExtractor._extract_hp()."""
    return HPDMIExtractor.extract(bios_path, log_cb=log_cb)


if __name__ == "__main__":
    import sys
    import json

    if len(sys.argv) < 2:
        print("Usage: python hp_dmi_extractor.py <bios_file.bin>")
        sys.exit(1)

    def log(msg): print(msg)

    info = HPDMIExtractor.extract(sys.argv[1], log_cb=log)
    print("\n─── RESULT ───────────────────────────────────────────────────")
    print(json.dumps(info, indent=4))
