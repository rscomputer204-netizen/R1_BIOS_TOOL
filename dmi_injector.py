"""
dmi_injector.py  -  R1 BIOS Tool
Smart Selective DMI/SMBIOS Injection Engine.

Features:
  - Smart Differential Pre-Check: Checks target BIOS before writing.
    * If field/block is already present and intact -> PRESERVES it untouched!
    * If field/block is missing, blank (0x00/0xFF), or default placeholder -> INJECTS it!
  - Supports three progressively aggressive injection strategies:
    1. PROFILE OFFSET  -- use the exact byte offset saved in the .dmi profile
    2. STRING SEARCH   -- find the original slot/placeholder in the target binary
    3. SMBIOS ANCHOR   -- locate the SMBIOS structure and write into string slots
                          (works on factory-clean / FF-wiped BIOS images)
"""

import re
import struct

# SMBIOS field name -> (table_type, byte_offset_of_string_index_in_struct)
FIELD_TO_SMBIOS = {
    "System Manufacturer": (1, 0x04),
    "Manufacturer":        (1, 0x04),
    "System Model":        (1, 0x05),
    "Product Name":        (1, 0x05),
    "Model":               (1, 0x05),
    "System Version":      (1, 0x06),
    "Serial Number":       (1, 0x07),
    "System Serial Number":(1, 0x07),
    "Service Tag":         (1, 0x07),
    "SKU Number":          (1, 0x19),
    "SNID":                (1, 0x19),
    "Family":              (1, 0x1A),
    "Board Manufacturer":  (2, 0x04),
    "Board Product":       (2, 0x05),
    "Board Version":       (2, 0x06),
    "Board Serial":        (2, 0x07),
    "PPID":                (2, 0x07),
    "Board Asset Tag":     (2, 0x08),
    "Asset Tag":           (3, 0x08),
}

# Generic dummy / placeholder strings used by OEMs or factory unconfigured boards
PLACEHOLDER_STRINGS = {
    "default string", "to be filled by o.e.m.", "to be filled by oem",
    "none", "system serial number", "system product name", "system version",
    "product name", "all series", "chassis serial number", "base board serial number",
    "0123456789", "1234567890", "invalid", "n/a", "not applicable", "unknown",
    "00000000-0000-0000-0000-000000000000", "ffffffff-ffff-ffff-ffff-ffffffffffff",
    "00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff"
}


class DMIInjector:

    @staticmethod
    def _normalize_mac(val_str: str):
        """
        Parse MAC address string (e.g. '84:2A:FD:87:9B:4B', '842AFD879B4B', '84-2A-...')
        Returns (mac_6b, mac_12asc, mac_17colon, mac_formatted) or None.
        """
        if not val_str:
            return None
        clean_hex = re.sub(r'[^0-9a-fA-F]', '', str(val_str)).upper()
        if len(clean_hex) != 12:
            return None
        try:
            mac_6b = bytes.fromhex(clean_hex)
        except Exception:
            return None
        if mac_6b in (b"\x00" * 6, b"\xFF" * 6) or (mac_6b[0] & 0x01) != 0:
            return None
        mac_12asc = clean_hex.encode("ascii")
        mac_formatted = ":".join(clean_hex[i:i+2] for i in range(0, 12, 2))
        mac_17colon = mac_formatted.encode("ascii")
        return mac_6b, mac_12asc, mac_17colon, mac_formatted

    @staticmethod
    def _find_gbe_region(data: bytearray, regions_map: dict = None):
        """Locate Intel GbE region (offset, size) from regions_map or Flash Descriptor."""
        if regions_map:
            for r_k, r_v in regions_map.items():
                if str(r_k).lower() in ("gbe", "gbe_region"):
                    off = r_v.get("offset")
                    sz = r_v.get("size", 0x2000)
                    if off is not None and off + 0x1000 <= len(data):
                        return off, sz

        fd_idx = data.find(b"\x5A\xA5\xF0\x0F")
        if fd_idx != -1 and fd_idx >= 0x10:
            try:
                desc_base = fd_idx - 0x10
                flmap0 = struct.unpack_from("<I", data, desc_base + 0x14)[0]
                frba = desc_base + (((flmap0 >> 16) & 0xFF) << 4)
                if frba + 16 <= len(data):
                    reg_val = struct.unpack_from("<I", data, frba + 12)[0]
                    base_raw = reg_val & 0x7FFF
                    limit_raw = (reg_val >> 16) & 0x7FFF
                    if limit_raw >= base_raw and limit_raw > 0:
                        gbe_off = base_raw << 12
                        gbe_sz = ((limit_raw + 1) << 12) - gbe_off
                        if gbe_off + 0x1000 <= len(data):
                            return gbe_off, gbe_sz
            except Exception:
                pass
        return None, 0

    @staticmethod
    def _is_gbe_checksum_valid(data: bytearray, bank_off: int) -> bool:
        """Check if 4KB Intel GbE NVM bank checksum (sum of words 0x00..0x3F & 0xFFFF == 0xBABA)."""
        if bank_off < 0 or bank_off + 0x80 > len(data):
            return False
        words = struct.unpack_from("<64H", data, bank_off)
        return (sum(words) & 0xFFFF) == 0xBABA

    @staticmethod
    def _fix_gbe_checksum(data: bytearray, bank_off: int) -> bool:
        """Recalculate Intel GbE 4KB NVM checksum word 0x3F so sum(words[0..63]) & 0xFFFF == 0xBABA."""
        if bank_off < 0 or bank_off + 0x80 > len(data):
            return False
        words = struct.unpack_from("<63H", data, bank_off)
        new_word_3f = (0xBABA - (sum(words) & 0xFFFF)) & 0xFFFF
        struct.pack_into("<H", data, bank_off + 0x7E, new_word_3f)
        return DMIInjector._is_gbe_checksum_valid(data, bank_off)

    @staticmethod
    def _find_active_efi_vars(data: bytearray, var_name: str):
        """Find active/matching EDK2 EFI variable slots in target binary by UTF-16LE name."""
        sig = (var_name + "\x00").encode("utf-16le")
        hits = []
        pos = 0
        while True:
            idx = data.find(sig, pos)
            if idx == -1:
                break
            pos = idx + len(sig)
            if idx < 48:
                continue
            name_sz = int.from_bytes(data[idx-24:idx-20], "little")
            data_sz = int.from_bytes(data[idx-20:idx-16], "little")
            if name_sz != len(sig) or not (1 <= data_sz <= 4096):
                continue
            val_off = idx + name_sz
            if val_off + data_sz > len(data):
                continue
            hdr_off = None
            state = 0xFF
            if idx >= 60 and data[idx-60:idx-58] == b"\xAA\x55":
                hdr_off = idx - 60
                state = data[hdr_off + 2]
            elif idx >= 48 and data[idx-48:idx-46] == b"\xAA\x55":
                hdr_off = idx - 48
                state = data[hdr_off + 2]
            elif idx >= 44 and data[idx-44:idx-42] == b"\xAA\x55":
                hdr_off = idx - 44
                state = data[hdr_off + 2]
            if hdr_off is not None and state in (0x3F, 0x7F, 0xFE):
                hits.append({
                    "hdr_off": hdr_off,
                    "name_off": idx,
                    "val_off": val_off,
                    "data_size": data_sz,
                    "state": state,
                })
        hits.sort(key=lambda h: 1 if h["state"] == 0x3F else 0, reverse=True)
        return hits

    @staticmethod
    def _is_slot_blank_or_dummy(data: bytearray, off: int, length: int = 16) -> bool:
        """
        Checks if a target byte region is unprogrammed (all 0xFF),
        zero-filled (all 0x00), or contains a generic OEM placeholder string
        or Intel default dummy MAC (88:88:88:88:87:88).
        """
        if off < 0 or off >= len(data):
            return False

        # Intel default unprogrammed GbE MAC
        if off + 6 <= len(data) and bytes(data[off:off+6]) in (b"\x88\x88\x88\x88\x87\x88", b"\x00"*6, b"\xFF"*6):
            if length <= 8:
                return True

        chk_len = max(length, 16)
        chunk = data[off : min(len(data), off + chk_len)]
        if not chunk:
            return False

        # All 0x00 or all 0xFF
        if all(b == 0x00 for b in chunk) or all(b == 0xFF for b in chunk):
            return True

        # High density of 0x00 or 0xFF (>= 85%)
        null_or_ff = sum(1 for b in chunk if b in (0x00, 0xFF))
        if (null_or_ff / len(chunk)) >= 0.85:
            return True

        # Check for known OEM placeholder strings
        for enc in ("utf-16le", "latin1", "utf-8"):
            try:
                txt = chunk.decode(enc, errors="ignore").split("\x00")[0].strip().lower()
                if txt in PLACEHOLDER_STRINGS:
                    return True
            except Exception:
                pass

        return False

    @staticmethod
    def check_field_presence(data: bytearray, field_name: str, val_str: str,
                             target_off: int = None, explicit_enc: str = None,
                             end_off: int = None) -> tuple:
        """
        Smart Pre-Injection Differential Check:
        Examines if the field value is already present and intact in the target BIOS.

        Returns:
            (status: str, msg: str, found_off: int)
            status can be:
              - 'ALREADY_PRESENT_OFFSET': Value is already at target_off.
              - 'ALREADY_PRESENT_GLOBAL': Value is found elsewhere in target firmware.
              - 'TARGET_BLANK': Target slot is blank (0x00/0xFF) or dummy placeholder.
              - 'TARGET_DIFFERENT': Target has a different value (needs injection/restore).
              - 'NOT_FOUND': Value is not present in target.
        """
        if not val_str or str(val_str).strip() in ("", "N/A", "None", "Unknown"):
            return ("INVALID_VALUE", "Value is empty or unknown", None)

        val_str = str(val_str).strip()
        is_hex = bool(explicit_enc and explicit_enc.upper() in ("HEX", "BYTE", "RAW"))

        ascii_b = val_str.encode("latin1", errors="replace")
        utf16_b = val_str.encode("utf-16le")
        hex_b = None

        if is_hex or field_name == "MAC Address":
            try:
                clean_hex = re.sub(r'[^0-9a-fA-F]', '', val_str)
                if len(clean_hex) % 2 == 0 and len(clean_hex) >= 4:
                    hex_b = bytes.fromhex(clean_hex)
            except Exception:
                pass
        elif field_name == "UUID" or re.match(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$', val_str):
            try:
                import uuid
                u_obj = uuid.UUID(val_str)
                hex_b = u_obj.bytes_le
            except Exception:
                try:
                    clean_hex = re.sub(r'[^0-9a-fA-F]', '', val_str)
                    if len(clean_hex) == 32:
                        hex_b = bytes.fromhex(clean_hex)
                except Exception:
                    pass

        # 1. Check exact expected target_off first
        if target_off is not None and 0 <= target_off < len(data):
            # Check ASCII
            v_len = len(ascii_b)
            if target_off + v_len <= len(data) and data[target_off : target_off + v_len] == ascii_b:
                return ("ALREADY_PRESENT_OFFSET", f"Matched ASCII at 0x{target_off:X}", target_off)

            # Check UTF-16LE
            u_len = len(utf16_b)
            if target_off + u_len <= len(data) and data[target_off : target_off + u_len] == utf16_b:
                return ("ALREADY_PRESENT_OFFSET", f"Matched UTF-16LE at 0x{target_off:X}", target_off)

            # Check HEX
            if hex_b and target_off + len(hex_b) <= len(data) and data[target_off : target_off + len(hex_b)] == hex_b:
                return ("ALREADY_PRESENT_OFFSET", f"Matched HEX at 0x{target_off:X}", target_off)

            # Check if target slot is blank / placeholder
            slot_len = max(v_len, (end_off - target_off) if end_off and end_off > target_off else 16)
            if DMIInjector._is_slot_blank_or_dummy(data, target_off, slot_len):
                return ("TARGET_BLANK", f"Target slot at 0x{target_off:X} is blank/erased", target_off)
            else:
                return ("TARGET_DIFFERENT", f"Target has different data at 0x{target_off:X}", target_off)

        # 2. If target_off is None, check globally
        p_asc = data.find(ascii_b) if len(ascii_b) >= 4 else -1
        if p_asc != -1:
            return ("ALREADY_PRESENT_GLOBAL", f"Value already exists at 0x{p_asc:X}", p_asc)
        p_utf = data.find(utf16_b) if len(utf16_b) >= 8 else -1
        if p_utf != -1:
            return ("ALREADY_PRESENT_GLOBAL", f"Value already exists at 0x{p_utf:X}", p_utf)
        if hex_b and len(hex_b) >= 6:
            p_hex = data.find(hex_b)
            if p_hex != -1:
                return ("ALREADY_PRESENT_GLOBAL", f"Value already exists at 0x{p_hex:X}", p_hex)

        return ("NOT_FOUND", "Value not found in target binary", None)

    @staticmethod
    def _resolve_offset(off_str, end_str="", rel_str="", reg_name="", regions_map=None):
        """Resolve (target_off, target_end) from region-relative metadata or absolute hex string."""
        target_off = None
        target_end = None
        if rel_str and reg_name and regions_map:
            for r_n, r_i in regions_map.items():
                if r_n.upper() == reg_name.upper():
                    try:
                        rel_int = int(rel_str, 16) if str(rel_str).lower().startswith("0x") else int(rel_str)
                        target_off = r_i["offset"] + rel_int
                        if end_str and off_str:
                            s_o = int(off_str, 16) if str(off_str).lower().startswith("0x") else int(off_str)
                            e_o = int(end_str, 16) if str(end_str).lower().startswith("0x") else int(end_str)
                            target_end = target_off + (e_o - s_o)
                        break
                    except Exception:
                        pass
        if target_off is None and off_str and str(off_str).strip() not in ("N/A", "UNKNOWN", "None", ""):
            try:
                s = str(off_str).strip()
                target_off = int(s, 16) if s.lower().startswith("0x") else int(s)
                if end_str and str(end_str).strip() not in ("N/A", "UNKNOWN", "None", ""):
                    es = str(end_str).strip()
                    target_end = int(es, 16) if es.lower().startswith("0x") else int(es)
            except Exception:
                pass
        return target_off, target_end

    @staticmethod
    def _is_in_vss_free_tail(data: bytearray, off: int) -> bool:
        """Return True if `off` points into unallocated 0xFF tail space of a UEFI $VSS NVRAM store."""
        if off < 0 or off + 16 > len(data):
            return False
        if data[off : off + 16] != b"\xff" * 16:
            return False
        # Look backward up to 128 KB for a $VSS store signature
        win_start = max(0, off - 0x20000)
        vss_idx = bytes(data).rfind(b"$VSS", win_start, off)
        if vss_idx == -1:
            return False
        # Check if off sits inside an active/deleted AA 55 variable before off
        last_aa55 = bytes(data).rfind(b"\xaa\x55", vss_idx, off)
        if last_aa55 != -1 and last_aa55 + 44 <= off:
            state = data[last_aa55 + 2]
            if state in (0x3F, 0x7F, 0xFE):
                # Estimate payload end from standard 44/48/60-byte EFI header
                for hsz in (60, 48, 44):
                    if last_aa55 + hsz <= off:
                        nsz = int.from_bytes(data[last_aa55 + hsz - 24 : last_aa55 + hsz - 20], "little")
                        dsz = int.from_bytes(data[last_aa55 + hsz - 20 : last_aa55 + hsz - 16], "little")
                        if 2 <= nsz <= 128 and 1 <= dsz <= 4096 and last_aa55 + hsz + nsz + dsz > off:
                            return False
        return True

    @staticmethod
    def _is_safe_string_slot(data: bytearray, off: int, val_str: str,
                             explicit_enc: str = None, end_off: int = None,
                             has_native_slot: bool = False) -> bool:
        """
        Guard against corrupting unrelated firmware code/headers or polluting $VSS NVRAM
        free 0xFF space when an old .dmi offset does not match a shifted target BIOS layout.
        """
        if off is None or off < 0 or off >= len(data):
            return False
        if data[off : off + 2] == b"\xAA\x55":
            return False
        if has_native_slot and DMIInjector._is_in_vss_free_tail(data, off):
            return False
        is_hex = bool(explicit_enc and explicit_enc.upper() in ("HEX", "BYTE", "RAW", "UUID", "ASCII_HEX12"))
        chk_len = (end_off - off) if (end_off and end_off > off) else max(8, min(len(val_str), 16))
        if DMIInjector._is_slot_blank_or_dummy(data, off, chk_len):
            return True
        if is_hex:
            # Allow hex slot only if not printable ASCII text header or EFI signature
            probe = bytes(data[off : min(len(data), off + chk_len)])
            return not probe.startswith((b"_FVH", b"$FPT", b"NVAR", b"$VSS", b"DVAR"))

        # Check whether target bytes at `off` actually contain printable UTF-16LE or ASCII text
        probe = bytes(data[off : min(len(data), off + 16)])
        if len(probe) >= 6:
            # UTF-16LE readable prefix: pairs of (printable ASCII, 0x00)
            u16_ok = sum(
                1 for i in range(0, len(probe) - 1, 2)
                if (0x20 <= probe[i] <= 0x7E and probe[i + 1] == 0x00)
            )
            if u16_ok >= 3:
                return True
            # ASCII readable prefix (at least 4 printable chars before null/padding)
            asc_run = 0
            for b in probe:
                if 0x20 <= b <= 0x7E:
                    asc_run += 1
                else:
                    break
            if asc_run >= 4:
                return True
        return False

    @staticmethod
    def _discover_target_slots(data: bytearray) -> dict:
        """
        Dynamically locate DMI slots (including shifted NVRAM copies & mirrors) inside target binary.
        Returns {field_name: [(offset, end_offset, encoding, current_val_str), ...]}.
        """
        slots = {}
        seen_by_field = {}
        raw_bytes = bytes(data)

        def _add_slot(fname: str, off: int, end_o: int, enc: str, cur_val: str):
            if off is None or off < 0 or off >= len(data):
                return
            seen = seen_by_field.setdefault(fname, set())
            if off in seen:
                return
            seen.add(off)
            slots.setdefault(fname, []).append((off, end_o, enc, cur_val))

        # 1. HP GUID-based blocks (captures multiple NVRAM/VSS copies at shifted offsets)
        try:
            from hp_dmi_extractor import HPDMIExtractor
            for gname, extract_fn, win in (
                ("HP_MUD", HPDMIExtractor._extract_from_mud_block, 512),
                ("HP_CSN", HPDMIExtractor._extract_csn_block, 256),
                ("HP_SKU", HPDMIExtractor._extract_sku_block, 256),
                ("HP_MODEL", HPDMIExtractor._extract_model_block, 256),
            ):
                guid_b = HPDMIExtractor.HP_GUIDS.get(gname)
                if not guid_b:
                    continue
                for g_off, blk in HPDMIExtractor._find_guid_blocks(raw_bytes, guid_b, window=win):
                    b_start = max(0, g_off - 64)
                    ext = extract_fn(blk)
                    for k, v in ext.items():
                        if not v:
                            continue
                        if k == "Alt Models" and isinstance(v, list):
                            for alt_m in v:
                                loc = HPDMIExtractor._locate_field_in_block(blk, b_start, alt_m)
                                if loc:
                                    _add_slot("Board Model", loc[0], loc[1], loc[3], alt_m)
                            continue
                        if k == "Serial Number (CSN)":
                            loc = HPDMIExtractor._locate_field_in_block(blk, b_start, v)
                            if loc:
                                _add_slot("Serial Number", loc[0], loc[1], loc[3], v)
                            continue
                        if isinstance(v, str):
                            loc = HPDMIExtractor._locate_field_in_block(blk, b_start, v)
                            if loc:
                                _add_slot(k, loc[0], loc[1], loc[3], v)
        except Exception:
            pass

        # 2. AMI NVAR DmiVar slots (all occurrences in target)
        ami_dmi_map = (
            (b"DmiVar0100010500\x00", "System Model"),
            (b"DmiVar0100010700\x00", "Serial Number"),
            (b"DmiVar0100011900\x00", "Product Number"),
            (b"DmiVar0200020500\x00", "Board ID"),
            (b"DmiVar0200020700\x00", "System Board CT"),
        )
        for d_sig, d_key in ami_dmi_map:
            pos = 0
            while True:
                d_idx = raw_bytes.find(d_sig, pos)
                if d_idx == -1:
                    break
                pos = d_idx + len(d_sig)
                v_start = d_idx + len(d_sig)
                v_end = raw_bytes.find(b"\x00", v_start, min(len(raw_bytes), v_start + 96))
                if v_end != -1 and v_end > v_start:
                    d_val = raw_bytes[v_start:v_end].decode("ascii", errors="ignore").strip()
                    if d_val and len(d_val) >= 3:
                        _add_slot(d_key, v_start, v_end, "ASCII", d_val)

        return slots

    @staticmethod
    def _sync_mirror_occurrences(data: bytearray, field_name: str, write_val: str,
                                 all_occ_list: list, target_slots_list: list,
                                 donor_old_vals: set, regions_map: dict,
                                 written_offsets: set, explicit_enc: str,
                                 log_cb=None) -> tuple:
        """
        Synchronize all mirror & shifted target copies of a DMI field.
        Returns (injected_inc, preserved_inc).
        """
        inj_inc = 0
        pres_inc = 0

        # A. Write to all discovered native slots in the target BIOS (handles shifted NVRAM offsets & dual VSS copies)
        for t_off, t_end, t_enc, t_cur in target_slots_list:
            if t_off in written_offsets:
                continue
            m_st, _, _ = DMIInjector.check_field_presence(
                data, f"{field_name} (native)", write_val,
                target_off=t_off, explicit_enc=t_enc, end_off=t_end
            )
            if m_st == "ALREADY_PRESENT_OFFSET":
                pres_inc += 1
                written_offsets.add(t_off)
                continue
            # Ensure new value fits within current slot allocation + trailing null/FF slack
            use_u16 = (t_enc.upper() == "UTF-16LE")
            req_b = len(write_val.encode("utf-16le" if use_u16 else "latin1", errors="replace"))
            avail = DMIInjector._find_alloc(data, t_off, use_u16, 0)
            slack_end = t_off + avail
            term_bytes = (0x00, 0xFF)
            while slack_end < min(len(data), t_off + avail + 64) and data[slack_end] in term_bytes:
                slack_end += 1
            max_cap = slack_end - t_off - (2 if use_u16 else 1)
            if req_b > max(avail, max_cap):
                continue
            if DMIInjector._write_at(
                data, t_off, write_val, f"{field_name} (shifted slot)",
                end_off=max(t_end or 0, t_off + req_b), explicit_enc=t_enc,
                label="shifted native slot", log_cb=log_cb
            ):
                written_offsets.add(t_off)
                inj_inc += 1

        # B. Write to saved AllOccurrences mirror locations (when safe / unshifted / region-relative aligned)
        for occ in all_occ_list:
            occ_off_str = occ.get("offset", "")
            occ_type = occ.get("type", "secondary")
            occ_val = occ.get("value", write_val)
            occ_enc = occ.get("encoding", explicit_enc)
            occ_reg = occ.get("location", "")
            occ_rel = occ.get("relative_offset", "")

            target_val = occ_val if occ_type == "board" else write_val
            if not target_val or str(target_val).strip() in ("", "N/A", "None", "Unknown"):
                continue

            target_occ_off, _ = DMIInjector._resolve_offset(
                occ_off_str, "", occ_rel, occ_reg, regions_map
            )
            if target_occ_off is None or target_occ_off in written_offsets:
                continue

            m_st, _, _ = DMIInjector.check_field_presence(
                data, f"{field_name} ({occ_type})", target_val,
                target_off=target_occ_off, explicit_enc=occ_enc
            )
            if m_st == "ALREADY_PRESENT_OFFSET":
                pres_inc += 1
                written_offsets.add(target_occ_off)
                continue

            if not DMIInjector._is_safe_string_slot(
                data, target_occ_off, target_val, occ_enc, has_native_slot=bool(target_slots_list)
            ):
                continue

            lbl_occ = f"mirror occurrence ({occ_reg})" if occ_type != "board" else f"board SKU ({occ_reg})"
            if DMIInjector._write_at(
                data, target_occ_off, target_val, f"{field_name} ({occ_type})",
                explicit_enc=occ_enc, label=lbl_occ, log_cb=log_cb
            ):
                written_offsets.add(target_occ_off)
                inj_inc += 1

        # C. Replace remaining occurrences of old/donor strings discovered in target (shifted mirror broadcast)
        for d_old in donor_old_vals:
            if not d_old or d_old.strip() == write_val.strip() or len(d_old.strip()) < 6:
                continue
            d_clean = d_old.strip()
            for enc_name, codec in (("UTF-16LE", "utf-16le"), ("ASCII", "latin1")):
                old_b = d_clean.encode(codec, errors="replace")
                new_b = write_val.encode(codec, errors="replace")
                if len(new_b) > len(old_b):
                    # Check slack per hit if longer
                    pass
                pos = 0
                hits = 0
                while hits < 16:
                    idx = data.find(old_b, pos)
                    if idx == -1:
                        break
                    pos = idx + len(old_b)
                    if idx in written_offsets:
                        continue
                    # Only replace if new string fits within old slot + trailing null/FF slack
                    term_check_end = idx + len(old_b)
                    while term_check_end < min(len(data), idx + len(new_b) + 4) and data[term_check_end] in (0x00, 0xFF):
                        term_check_end += 1
                    if idx + len(new_b) > term_check_end and len(new_b) > len(old_b):
                        continue
                    if DMIInjector._write_at(
                        data, idx, write_val, f"{field_name} (donor mirror)",
                        end_off=max(idx + len(old_b), idx + len(new_b)),
                        explicit_enc=enc_name, label=f"donor mirror ({enc_name})", log_cb=log_cb
                    ):
                        written_offsets.add(idx)
                        inj_inc += 1
                        hits += 1

        return inj_inc, pres_inc

    @staticmethod
    def inject_fields(data: bytearray, fields: dict, regions_map: dict = None,
                      raw_blocks: dict = None, all_occurrences: dict = None,
                      log_cb=None) -> int:
        """
        Smart Selective DMI Injection:
        - Evaluates each field against target BIOS before writing.
        - Preserves already-present, intact DMI data (skips overwriting).
        - Injects only genuinely missing, blank, or different fields.
        """
        def _log(m):
            if log_cb:
                log_cb(m)

        _log("<font color='#00f3ff'><b>[SMART DMI INJECTION]</b> Pre-checking target BIOS data...</font>")
        _log("  - Only missing or blank fields will be injected; existing intact DMI will be preserved.")

        preserved_count = 0
        injected_count = 0
        skipped_count = 0
        block_preserved = 0
        block_injected = 0
        written_offsets = set()

        # Pre-discover native shifted slots & existing donor values inside target BIOS before mutation
        target_native_slots = DMIInjector._discover_target_slots(data)
        donor_vals_by_field = {}
        for fn, slist in target_native_slots.items():
            donor_vals_by_field[fn] = {s[3] for s in slist if s[3]}

        # ─── STRATEGY 0: RAW EFI VARIABLE BLOCKS (e.g. HP_MUD, DELL_DVAR, LENOVO_VPD) ───
        hp_raw_var_map = {
            "HP_MUD": "HP_MUD",
            "HP_FACTORY_CONFIG": "FactoryConfig",
            "HP_BUILD_ID": "BuildId",
            "HP_EMB_LAN": "HpHBMAEmbeddedLanConfig",
            "HP_HBMA_ADDR": "HpHBMAAddressSubmit",
        }
        if raw_blocks:
            for b_name, b_info in raw_blocks.items():
                hex_data = b_info.get("hex", "")
                if not hex_data:
                    continue
                block_bytes = bytes.fromhex(hex_data)

                target_b_off, _ = DMIInjector._resolve_offset(
                    b_info.get("start_offset", ""), "", b_info.get("relative_offset", ""),
                    b_info.get("region", ""), regions_map
                )

                # HP Raw EFI variable auto-alignment across ALL active/backup variable copies
                if b_name in hp_raw_var_map:
                    hp_vname = hp_raw_var_map[b_name]
                    target_vars = DMIInjector._find_active_efi_vars(data, hp_vname)
                    if target_vars:
                        if b_name == "HP_FACTORY_CONFIG" and "Feature Byte" in fields:
                            continue
                        if b_name == "HP_EMB_LAN" and "MAC Address" in fields:
                            continue
                        vname_u16 = (hp_vname + "\x00").encode("utf-16le")
                        v_idx_in_blk = block_bytes.find(vname_u16)
                        if v_idx_in_blk != -1:
                            donor_payload = block_bytes[v_idx_in_blk + len(vname_u16):]
                            handled_any_hp_var = False
                            for tv in target_vars:
                                t_off = tv["val_off"]
                                t_dsz = tv["data_size"]
                                hx_t = f"<a href='hexjump:///0x{t_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{t_off:X}</a>"
                                cur_payload = bytes(data[t_off : t_off + t_dsz])
                                write_p = donor_payload[:t_dsz] + (b"\x00" * max(0, t_dsz - len(donor_payload)))
                                if cur_payload == write_p:
                                    _log(f"  - <font color='#00ff41'><b>[BLOCK PRESERVED]</b></font> {b_name} ({hp_vname}) already identical @ {hx_t}")
                                    block_preserved += 1
                                    handled_any_hp_var = True
                                    continue
                                is_t_wiped = all(b in (0x00, 0xFF) for b in cur_payload)
                                if is_t_wiped or b_name == "HP_BUILD_ID":
                                    data[t_off : t_off + t_dsz] = write_p
                                    _log(f"  - <font color='#ffd600'><b>[BLOCK RESTORED]</b></font> {b_name} ({hp_vname} payload) updated @ {hx_t}")
                                    block_injected += 1
                                    handled_any_hp_var = True
                                    continue
                                else:
                                    has_any = any(
                                        (str(fv.get("value", "")).strip().encode("utf-16le") in cur_payload)
                                        for _, fv in fields.items() if len(str(fv.get("value", "")).strip()) >= 6
                                    )
                                    if has_any:
                                        _log(f"  - <font color='#00ff41'><b>[BLOCK PRESERVED]</b></font> {b_name} populated @ {hx_t}")
                                        block_preserved += 1
                                        handled_any_hp_var = True
                                        continue
                            if handled_any_hp_var:
                                continue

                # Dell DVAR auto-alignment
                if b_name == "DELL_DVAR":
                    t_dvar = data.find(b"DVAR")
                    if t_dvar != -1 and (t_dvar % 0x1000 == 0 or data[t_dvar:t_dvar+8].startswith(b"DVAR\xff\x0f")):
                        if 0 <= t_dvar + len(block_bytes) <= len(data):
                            target_b_off = t_dvar

                # Lenovo VPD auto-alignment
                if b_name == "LENOVO_VPD":
                    t_vpd = data.find(b"\xaa\x55VPD\x00")
                    if t_vpd == -1:
                        t_vpd = data.find(b"VPD\x00")
                    if t_vpd != -1 and 0 <= t_vpd + len(block_bytes) <= len(data):
                        target_b_off = t_vpd

                # Acer BVD auto-alignment
                if b_name == "ACER_BVD":
                    t_bvd = data.find(b"$BVD$")
                    if t_bvd != -1 and 0 <= t_bvd + len(block_bytes) <= len(data):
                        target_b_off = t_bvd

                # Acer DMI variable store auto-alignment
                if b_name == "ACER_DMI":
                    for s in [b"CustomDmiVar", b"DmiVar", b'\x2F\x83\x90\x2F\x0B\x65\x13\x48\x8E\x5A\xA6\x1F\x03\x35\x80\x04']:
                        t_dmi = data.find(s)
                        if t_dmi != -1:
                            start_align = max(0, (t_dmi // 0x100) * 0x100)
                            if 0 <= start_align + len(block_bytes) <= len(data):
                                target_b_off = start_align
                                break

                # ASUS EFI variable block auto-alignment
                if b_name == "ASUS_OEM_DATA":
                    asus_guid = b'\x4A\x10\x59\x7B\x0D\xC0\x58\x41\x87\xFF\xF0\x4D\x63\x96\xA9\x15'
                    t_g = data.find(asus_guid)
                    if t_g != -1:
                        start_align = max(0, (t_g // 0x100) * 0x100)
                        if 0 <= start_align + len(block_bytes) <= len(data):
                            target_b_off = start_align

                if b_name == "ASUS_SMBIOS_VAR":
                    asus_sg = b'\x58\x64\xBD\xC2\x3B\x4B\x00\x49\x87\x7A\xD4\x6A\x4D\xBE\xAA\xCC'
                    t_sg = data.find(asus_sg)
                    if t_sg != -1:
                        start_align = max(0, (t_sg // 0x100) * 0x100)
                        if 0 <= start_align + len(block_bytes) <= len(data):
                            target_b_off = start_align

                if b_name == "ASUS_TAG":
                    t_tag = data.find(b"$ASUS$")
                    if t_tag != -1 and 0 <= t_tag + len(block_bytes) <= len(data):
                        target_b_off = t_tag

                if target_b_off is not None and 0 <= target_b_off + len(block_bytes) <= len(data):
                    hx = f"<a href='hexjump:///0x{target_b_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{target_b_off:X}</a>"
                    target_chunk = data[target_b_off : target_b_off + len(block_bytes)]

                    # SMART CHECK: If target already has the exact identical block
                    if target_chunk == block_bytes:
                        _log(f"  - <font color='#00ff41'><b>[BLOCK PRESERVED]</b></font> {b_name} structure ({len(block_bytes)}B) already 100% identical @ {hx} (Untouched)")
                        block_preserved += 1
                        continue

                    # Safety guard for HP blocks if NVRAM layout differs and target_b_off holds an unrelated variable
                    if b_name in hp_raw_var_map and not all(b == 0xFF for b in target_chunk):
                        hp_sig_u16 = (hp_raw_var_map[b_name] + "\x00").encode("utf-16le")
                        if hp_sig_u16 not in target_chunk:
                            _log(f"  - <font color='#38bdf8'>[INFO]</font> {b_name} offset shifted in target BIOS; deferring to field-level injection.")
                            continue

                    # SMART CHECK: If target block is NOT wiped and already populated
                    is_wiped = all(b in (0x00, 0xFF) for b in target_chunk)
                    null_or_ff_count = sum(1 for b in target_chunk if b in (0x00, 0xFF))
                    if not is_wiped and (null_or_ff_count / len(target_chunk)) < 0.70:
                        field_found_in_target = False
                        for fn, fv in fields.items():
                            val_check = str(fv.get("value", "")).strip()
                            if len(val_check) >= 6:
                                if val_check.encode("utf-16le") in target_chunk or val_check.encode("latin1") in target_chunk:
                                    field_found_in_target = True
                                    break
                        if field_found_in_target:
                            _log(f"  - <font color='#00ff41'><b>[BLOCK PRESERVED]</b></font> {b_name} is already valid and populated in target @ {hx} (Untouched)")
                            block_preserved += 1
                            continue

                    # Target block is wiped or missing -> Restore it!
                    data[target_b_off : target_b_off + len(block_bytes)] = block_bytes
                    _log(f"  - <font color='#ffd600'><b>[BLOCK RESTORED]</b></font> {b_name} structure ({len(block_bytes)}B) restored @ {hx}")
                    block_injected += 1

        # ─── STRATEGY 1, 2, 3: INDIVIDUAL DMI FIELDS ───
        for field_name, finfo in fields.items():
            if field_name == "Platform":
                continue
            val = finfo.get("value")
            if not val or str(val).strip() in ("", "N/A", "None", "Unknown"):
                continue
            val_str = str(val).strip()

            off_str = finfo.get("offset", "")
            end_str = finfo.get("end_offset", "")
            rel_str = finfo.get("relative_offset", "")
            reg_name = finfo.get("region", "")
            explicit_enc = finfo.get("encoding", None)

            # Resolve expected target offset
            target_off, target_end = DMIInjector._resolve_offset(
                off_str, end_str, rel_str, reg_name, regions_map
            )

            # ── DEDICATED HANDLER: MAC ADDRESS (GbE + NVRAM + Checksum) ──────────
            if field_name == "MAC Address":
                mac_inj, mac_pres, mac_offs = DMIInjector._inject_mac_address(
                    data, val_str, regions_map=regions_map, target_off=target_off,
                    explicit_enc=explicit_enc, end_off=target_end,
                    all_occ_macs=(all_occurrences.get("MAC Address") if all_occurrences else None),
                    log_cb=log_cb
                )
                injected_count += mac_inj
                preserved_count += mac_pres
                written_offsets.update(mac_offs)
                if mac_inj == 0 and mac_pres == 0:
                    _log(f"  - <font color='#ff4444'><b>[SKIPPED]</b></font> MAC Address = '{val_str}': no valid GbE or LAN MAC slot located in target binary.")
                    skipped_count += 1
                continue

            # ── DEDICATED HANDLER: HP FEATURE BYTE (FactoryConfig / FBYTE#) ──────
            if field_name == "Feature Byte":
                fb_status = DMIInjector._inject_feature_byte(
                    data, val_str, target_off=target_off, end_off=target_end,
                    explicit_enc=explicit_enc, log_cb=log_cb
                )
                if fb_status == "PRESERVED":
                    preserved_count += 1
                    continue
                elif fb_status == "INJECTED":
                    injected_count += 1
                    if target_off is not None:
                        written_offsets.add(target_off)
                    continue

            # ─── SMART DIFFERENTIAL PRE-CHECK ───
            status, detail_msg, found_off = DMIInjector.check_field_presence(
                data, field_name, val_str, target_off=target_off,
                explicit_enc=explicit_enc, end_off=target_end
            )

            # If primary field is already present in target BIOS -> preserve primary, STILL sync mirrors/shifted slots!
            if status in ("ALREADY_PRESENT_OFFSET", "ALREADY_PRESENT_GLOBAL"):
                hx = f"<a href='hexjump:///0x{found_off:X}' style='color:#00ff41;text-decoration:underline;'>0x{found_off:X}</a>"
                _log(
                    f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> "
                    f"{field_name} = '{val_str}' already intact @ {hx} (Untouched)"
                )
                preserved_count += 1
                if found_off is not None:
                    written_offsets.add(found_off)
            else:
                # Field is MISSING or TARGET IS BLANK/DIFFERENT -> Selectively inject it!
                ok = False

                # Strategy 1: Profile offset (guarded against shifted binary/EFI header/$VSS free-tail corruption)
                if target_off is not None and DMIInjector._is_safe_string_slot(
                    data, target_off, val_str, explicit_enc=explicit_enc, end_off=target_end,
                    has_native_slot=bool(target_native_slots.get(field_name))
                ):
                    lbl = f"profile relative({reg_name})" if rel_str and regions_map else "profile offset"
                    ok = DMIInjector._write_at(
                        data, target_off, val_str, field_name,
                        end_off=target_end, explicit_enc=explicit_enc,
                        label=lbl, log_cb=log_cb
                    )
                    if ok:
                        written_offsets.add(target_off)

                # Strategy 2: search binary for slot / placeholder / MSDM / PPID
                if not ok:
                    ok = DMIInjector._search_and_write(data, val_str, field_name, log_cb)

                # Strategy 3: SMBIOS anchor
                if not ok:
                    ok = DMIInjector._smbios_inject(data, field_name, val_str, log_cb)

                if ok:
                    injected_count += 1
                else:
                    # Native shifted slots may still rescue this field cleanly below
                    has_native = bool(target_native_slots.get(field_name))
                    if not has_native:
                        is_companion = (str(off_str).strip().lower() in ("companion", "n/a (companion)") or
                                        "companion" in str(explicit_enc or "").lower())
                        if is_companion:
                            _log(
                                f"  - <font color='#38bdf8'><b>[INFO - DELL FACTORY STOCK]</b></font> "
                                f"{field_name} = '{val_str}': Target is a clean/virgin BIOS (no pre-existing slot to overwrite). "
                                f"Flash this BIOS to the chip, and on first boot the Dell screen will prompt to enter '{val_str}'."
                            )
                        else:
                            _log(
                                f"  - <font color='#ff4444'><b>[SKIPPED]</b></font> "
                                f"{field_name} = '{val_str}': could not locate slot in target binary."
                            )
                        skipped_count += 1

            # ─── Synchronize ALL native shifted slots + saved mirrors + donor mirrors ───
            m_inj, m_pres = DMIInjector._sync_mirror_occurrences(
                data=data,
                field_name=field_name,
                write_val=val_str,
                all_occ_list=(all_occurrences.get(field_name, []) if all_occurrences else []),
                target_slots_list=target_native_slots.get(field_name, []),
                donor_old_vals=donor_vals_by_field.get(field_name, set()),
                regions_map=regions_map,
                written_offsets=written_offsets,
                explicit_enc=explicit_enc,
                log_cb=log_cb,
            )
            injected_count += m_inj
            preserved_count += m_pres

        # ─── Synchronize extra fields in all_occurrences ───
        if all_occurrences:
            for extra_key, occ_list in all_occurrences.items():
                if extra_key in fields:
                    continue
                if extra_key == "Platform":
                    continue
                for occ in occ_list:
                    occ_off_str = occ.get("offset", "")
                    occ_type = occ.get("type", "secondary")
                    occ_val = occ.get("value", "")
                    occ_enc = occ.get("encoding", None)
                    occ_reg = occ.get("location", "")
                    occ_rel = occ.get("relative_offset", "")

                    if not occ_val or str(occ_val).strip() in ("", "N/A", "None", "Unknown"):
                        continue

                    target_occ_off, _ = DMIInjector._resolve_offset(
                        occ_off_str, "", occ_rel, occ_reg, regions_map
                    )

                    if target_occ_off is not None and target_occ_off not in written_offsets:
                        lbl_occ = f"extra DMI ({occ_reg})"
                        m_status, _, _ = DMIInjector.check_field_presence(
                            data, extra_key, occ_val,
                            target_off=target_occ_off, explicit_enc=occ_enc
                        )
                        if m_status == "ALREADY_PRESENT_OFFSET":
                            preserved_count += 1
                            written_offsets.add(target_occ_off)
                            continue
                        if not DMIInjector._is_safe_string_slot(data, target_occ_off, occ_val, occ_enc):
                            continue

                        occ_ok = DMIInjector._write_at(
                            data, target_occ_off, occ_val, extra_key,
                            explicit_enc=occ_enc, label=lbl_occ, log_cb=log_cb
                        )
                        if occ_ok:
                            written_offsets.add(target_occ_off)
                            injected_count += 1

        # ─── SUMMARY REPORT ───
        _log("<font color='#00c8ff'><b>" + "━" * 52 + "</b></font>")
        _log("<b>📊 SMART DMI INJECTION REPORT</b>")
        _log(f"  • Already Present (Preserved): <font color='#00ff41'><b>{preserved_count} field(s)</b></font> (Untouched)")
        _log(f"  • Missing / Blank (Injected):   <font color='#ffd600'><b>{injected_count} field(s)</b></font> (Injected)")
        if block_preserved or block_injected:
            _log(f"  • Raw Blocks Preserved:         <font color='#00ff41'><b>{block_preserved} block(s)</b></font>")
            _log(f"  • Raw Blocks Restored:          <font color='#ffd600'><b>{block_injected} block(s)</b></font>")
        if skipped_count:
            _log(f"  • Skipped / Unlocated:          <font color='#ff4444'><b>{skipped_count} field(s)</b></font>")
        _log("<font color='#00c8ff'><b>" + "━" * 52 + "</b></font>")

        return injected_count if injected_count > 0 else block_injected

    @staticmethod
    def _inject_mac_address(data: bytearray, val_str: str, regions_map: dict = None,
                            target_off: int = None, explicit_enc: str = None,
                            end_off: int = None, all_occ_macs: list = None,
                            log_cb=None):
        """
        Comprehensive multi-target LAN MAC Address injector:
          1. Intel GbE Region (Bank 0 / Bank 1) WITH mandatory 16-bit 0xBABA NVM checksum update.
          2. HP HpHBMAEmbeddedLanConfig / EmbeddedLanConfig / HP_MAC GUID EFI variables.
          3. Dell LOM_MAC / PassthroughMAC / 12-char ASCII hex DVAR slots.
          4. Validated profile / mirror offsets (handling 6-byte HEX vs 12-char ASCII_HEX12 vs 17-char ASCII).
        """
        def _log(m):
            if log_cb:
                log_cb(m)

        norm = DMIInjector._normalize_mac(val_str)
        if not norm:
            return 0, 0, set()
        mac_6b, mac_12asc, mac_17colon, mac_fmt = norm

        injected = 0
        preserved = 0
        written_offs = set()

        # ── A. Intel GbE Region (Primary hardware LAN NVM + 0xBABA checksum) ───
        gbe_base, gbe_size = DMIInjector._find_gbe_region(data, regions_map)
        gbe_bank_ranges = []
        if gbe_base is not None:
            banks = [gbe_base]
            if gbe_size >= 0x2000 and gbe_base + 0x1080 <= len(data):
                banks.append(gbe_base + 0x1000)

            valid_banks = [b for b in banks if DMIInjector._is_gbe_checksum_valid(data, b)]
            target_banks = valid_banks if valid_banks else [
                b for b in banks if sum(1 for x in data[b:b+0x80] if x != 0xFF) > 16
            ]

            for b_off in target_banks:
                gbe_bank_ranges.append((b_off, b_off + 0x1000))
                cur_mac = bytes(data[b_off : b_off + 6])
                csum_ok = DMIInjector._is_gbe_checksum_valid(data, b_off)
                hx = f"<a href='hexjump:///0x{b_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{b_off:X}</a>"

                if cur_mac == mac_6b and csum_ok:
                    _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> GbE MAC = '{mac_fmt}' intact @ {hx} (Checksum 0xBABA OK)")
                    preserved += 1
                    written_offs.add(b_off)
                    continue

                data[b_off : b_off + 6] = mac_6b
                fixed_ok = DMIInjector._fix_gbe_checksum(data, b_off)
                written_offs.add(b_off)
                if data[b_off : b_off + 6] == mac_6b and fixed_ok:
                    _log(f"  - <font color='#ffd600'><b>[INJECTED GbE]</b></font> MAC Address = '{mac_fmt}' @ {hx} (NVM Checksum 0xBABA recalculated OK)")
                    injected += 1
                else:
                    _log(f"  - <font color='#ff8c00'><b>[WARNING]</b></font> GbE MAC written @ {hx}, checksum verification={fixed_ok}")
                    injected += 1

        # ── B. HP HpHBMAEmbeddedLanConfig / EmbeddedLanConfig / HpHBMAAddressSubmit ─
        hbma_submit_vars = DMIInjector._find_active_efi_vars(data, "HpHBMAAddressSubmit")
        elan_had_mac = False
        for hp_vname in ("HpHBMAEmbeddedLanConfig", "EmbeddedLanConfig"):
            for hv in DMIInjector._find_active_efi_vars(data, hp_vname):
                if hv["data_size"] < 7:
                    continue
                mac_off = hv["val_off"] + 1  # Byte 0 is flag (0x00), bytes 1..6 are MAC
                if mac_off in written_offs or mac_off + 6 > len(data):
                    continue
                cur_mac = bytes(data[mac_off : mac_off + 6])
                if cur_mac not in (b"\x00" * 6, b"\xFF" * 6):
                    elan_had_mac = True
                elif gbe_base is None and hbma_submit_vars and target_off != mac_off:
                    # HBMA-only systems (e.g. EliteBook 840 G8) keep EmbeddedLanConfig all zeros
                    continue
                hx = f"<a href='hexjump:///0x{mac_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{mac_off:X}</a>"
                if cur_mac == mac_6b:
                    _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> {hp_vname} MAC = '{mac_fmt}' intact @ {hx}")
                    preserved += 1
                    written_offs.add(mac_off)
                else:
                    data[mac_off : mac_off + 6] = mac_6b
                    written_offs.add(mac_off)
                    _log(f"  - <font color='#ffd600'><b>[INJECTED HEX]</b></font> {hp_vname} MAC = '{mac_fmt}' @ {hx} (6B)")
                    injected += 1

        for hv in hbma_submit_vars:
            if hv["data_size"] < 12 or hv["val_off"] in written_offs or hv["val_off"] + 12 > len(data):
                continue
            v_off = hv["val_off"]
            cur_mac1 = bytes(data[v_off : v_off + 6])
            cur_mac2 = bytes(data[v_off + 6 : v_off + 12])
            is_blank = cur_mac1 in (b"\x00" * 6, b"\xFF" * 6)
            if not (is_blank or (gbe_base is None and not elan_had_mac) or target_off == v_off):
                continue
            hx = f"<a href='hexjump:///0x{v_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{v_off:X}</a>"
            if cur_mac1 == mac_6b and cur_mac2 == mac_6b:
                _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> HpHBMAAddressSubmit MAC = '{mac_fmt}' intact @ {hx}")
                preserved += 1
                written_offs.add(v_off)
            else:
                data[v_off : v_off + 6] = mac_6b
                data[v_off + 6 : v_off + 12] = mac_6b
                written_offs.add(v_off)
                _log(f"  - <font color='#ffd600'><b>[INJECTED HEX]</b></font> HpHBMAAddressSubmit MAC = '{mac_fmt}' @ {hx} (2x6B)")
                injected += 1

        # ── C. HP_MAC GUID (3F02B9F8-9810-4560-9738-2394020E6FD1) ──────────────
        hp_mac_guid = bytes.fromhex("F8B9023F1098604597382394020E6FD1")
        pos = 0
        while True:
            g_idx = data.find(hp_mac_guid, pos)
            if g_idx == -1:
                break
            pos = g_idx + 16
            if g_idx >= 44 and data[g_idx-44:g_idx-42] == b"\xAA\x55" and data[g_idx-42] == 0x3F:
                nsz = int.from_bytes(data[g_idx-8:g_idx-4], "little")
                dsz = int.from_bytes(data[g_idx-4:g_idx], "little")
                v_off = g_idx + 16 + nsz
                if 6 <= dsz <= 128 and v_off + 6 <= len(data):
                    # Locate non-FF offset (if 7+ bytes with leading flag, check byte 0)
                    slot_off = v_off + (1 if (dsz == 7 and data[v_off] in (0x00, 0x01)) else 0)
                    if slot_off not in written_offs and slot_off + 6 <= len(data):
                        hx = f"<a href='hexjump:///0x{slot_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{slot_off:X}</a>"
                        if bytes(data[slot_off:slot_off+6]) == mac_6b:
                            _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> HP_MAC = '{mac_fmt}' intact @ {hx}")
                            preserved += 1
                        else:
                            data[slot_off:slot_off+6] = mac_6b
                            _log(f"  - <font color='#ffd600'><b>[INJECTED HEX]</b></font> HP_MAC = '{mac_fmt}' @ {hx} (6B)")
                            injected += 1
                        written_offs.add(slot_off)

        # ── D. Dell LOM_MAC / PassthroughMAC & explicit profile/occurrence offsets ─
        for lom_sig in (b"LOM_MAC", b"PassthroughMAC", b"LOM MAC"):
            l_pos = 0
            while True:
                l_idx = data.find(lom_sig, l_pos)
                if l_idx == -1:
                    break
                l_pos = l_idx + len(lom_sig)
                w_start = l_idx + len(lom_sig)
                w_i = 0
                while w_start + w_i < len(data) and w_i < 24 and data[w_start + w_i] in (0x00, 0x20, 0x3A, 0x3D):
                    w_i += 1
                s_off = w_start + w_i
                if s_off in written_offs or s_off + 12 > len(data):
                    continue
                if re.match(rb'^[0-9A-Fa-f]{12}(?![0-9A-Fa-f])', bytes(data[s_off:s_off+13])):
                    hx = f"<a href='hexjump:///0x{s_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{s_off:X}</a>"
                    if bytes(data[s_off:s_off+12]).upper() == mac_12asc:
                        _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> {lom_sig.decode()} = '{mac_fmt}' intact @ {hx}")
                        preserved += 1
                    else:
                        data[s_off:s_off+12] = mac_12asc
                        _log(f"  - <font color='#ffd600'><b>[INJECTED ASCII_HEX12]</b></font> {lom_sig.decode()} = '{mac_fmt}' @ {hx}")
                        injected += 1
                    written_offs.add(s_off)

        # Gather explicit candidate offsets from profile/all_occurrences (filtering out bogus ME/Descriptor offsets)
        cand_slots = []
        if target_off is not None:
            cand_slots.append((target_off, end_off, explicit_enc or "HEX", "profile offset"))
        if all_occ_macs:
            for occ in all_occ_macs:
                o_s = occ.get("offset", "")
                if o_s and str(o_s).startswith("0x"):
                    try:
                        o_i = int(o_s, 16)
                        cand_slots.append((o_i, None, occ.get("encoding", "HEX"), occ.get("location", "occurrence")))
                    except Exception:
                        pass

        for c_off, c_end, c_enc, c_lbl in cand_slots:
            if c_off in written_offs or c_off < 0 or c_off + 6 > len(data):
                continue
            # Reject offsets inside GbE (already handled cleanly with checksum above)
            if any(gs <= c_off < ge for gs, ge in gbe_bank_ranges):
                continue
            # Safety Guard: Reject Flash Descriptor or Intel ME $CPD headers (false positives from older profiles)
            if bytes(data[c_off:c_off+4]) in (b"$CPD", b"$FPT", b"\x5A\xA5\xF0\x0F", b"\xAA\x55\x00\x00"):
                continue
            if gbe_base is None and c_off < 0x10000:
                continue

            hx = f"<a href='hexjump:///0x{c_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{c_off:X}</a>"
            slot_slice = bytes(data[c_off : min(len(data), c_off + 18)])

            # Detect exact format of target slot
            if re.match(rb'^[0-9A-Fa-f]{12}(?:[\x00\xff]|$)', slot_slice[:13]):
                if slot_slice[:12].upper() == mac_12asc:
                    _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> MAC Address = '{mac_fmt}' intact @ {hx}")
                    preserved += 1
                else:
                    data[c_off : c_off + 12] = mac_12asc
                    _log(f"  - <font color='#ffd600'><b>[INJECTED ASCII_HEX12]</b></font> via {c_lbl}: MAC = '{mac_fmt}' @ {hx} (12B)")
                    injected += 1
                written_offs.add(c_off)
            elif re.match(rb'^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}', slot_slice[:17]):
                if slot_slice[:17].upper().replace(b"-", b":") == mac_17colon:
                    _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> MAC Address = '{mac_fmt}' intact @ {hx}")
                    preserved += 1
                else:
                    data[c_off : c_off + 17] = mac_17colon
                    _log(f"  - <font color='#ffd600'><b>[INJECTED ASCII]</b></font> via {c_lbl}: MAC = '{mac_fmt}' @ {hx} (17B)")
                    injected += 1
                written_offs.add(c_off)
            elif str(c_enc).upper() in ("HEX", "BYTE", "RAW") and (c_end is None or c_end - c_off == 6):
                # Only write raw 6B HEX to target_off if target slot is blank/FF/00 or previously populated 6B MAC slot
                # Avoid blind overwrite of unrelated code/data if NVRAM shifted
                if bytes(data[c_off:c_off+6]) == mac_6b:
                    _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> MAC Address = '{mac_fmt}' intact @ {hx}")
                    preserved += 1
                    written_offs.add(c_off)

        return injected, preserved, written_offs

    @staticmethod
    def _inject_feature_byte(data: bytearray, val_str: str, target_off: int = None,
                             end_off: int = None, explicit_enc: str = None, log_cb=None) -> str:
        """
        Dedicated HP Feature Byte injector supporting:
          1. EDK2 'FactoryConfig' EFI Variable (UTF-16LE, handles multi-part space-separated blocks cleanly)
          2. AMI NVAR 'FBYTE#...' OEM string
          Returns: 'PRESERVED', 'INJECTED', or 'NOT_FOUND'.
        """
        def _log(m):
            if log_cb:
                log_cb(m)

        val_clean = val_str.strip().rstrip(";")
        if not val_clean:
            return "NOT_FOUND"

        # Build UTF-16LE payload for FactoryConfig (split space-separated segments into null-terminated UTF-16LE strings)
        parts = [p.strip() for p in val_clean.split() if p.strip()]
        fc_payload_parts = b"\x00\x00".join(p.encode("utf-16le") for p in parts) + b"\x00\x00"

        # ── 1. EDK2 FactoryConfig EFI Variable ─────────────────────────────────
        fc_vars = DMIInjector._find_active_efi_vars(data, "FactoryConfig")
        if fc_vars:
            for fv in fc_vars:
                v_off = fv["val_off"]
                dsz = fv["data_size"]
                if len(fc_payload_parts) > dsz:
                    continue
                cur_slice = bytes(data[v_off : v_off + dsz])
                # Check if already present
                if all(p.encode("utf-16le") in cur_slice for p in parts):
                    hx = f"<a href='hexjump:///0x{v_off:X}' style='color:#00ff41;text-decoration:underline;'>0x{v_off:X}</a>"
                    _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> Feature Byte = '{val_clean}' intact in FactoryConfig @ {hx}")
                    return "PRESERVED"

                new_payload = fc_payload_parts + b"\x00" * (dsz - len(fc_payload_parts))
                data[v_off : v_off + dsz] = new_payload
                hx = f"<a href='hexjump:///0x{v_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{v_off:X}</a>"
                _log(f"  - <font color='#ffd600'><b>[INJECTED UTF-16LE]</b></font> via FactoryConfig: Feature Byte = '{val_clean}' @ {hx} ({dsz}B)")
                return "INJECTED"

        # ── 2. AMI NVAR FBYTE# slot ────────────────────────────────────────────
        fb_m = re.search(rb'FBYTE#([^\x00]{1,120})\x00', bytes(data))
        if fb_m:
            slot_off = fb_m.start(1)
            old_raw = fb_m.group(1)
            has_semi = old_raw.endswith(b";")
            asc_bytes = val_clean.encode("ascii", errors="ignore") + (b";" if has_semi else b"")
            if len(asc_bytes) <= len(old_raw):
                if old_raw.rstrip(b";") == val_clean.encode("ascii", errors="ignore"):
                    hx = f"<a href='hexjump:///0x{slot_off:X}' style='color:#00ff41;text-decoration:underline;'>0x{slot_off:X}</a>"
                    _log(f"  - <font color='#00ff41'><b>[EXISTS - PRESERVED]</b></font> Feature Byte = '{val_clean}' intact in FBYTE# @ {hx}")
                    return "PRESERVED"
                pad_len = len(old_raw) - len(asc_bytes)
                data[slot_off : slot_off + len(old_raw)] = asc_bytes + b"\x00" * pad_len
                hx = f"<a href='hexjump:///0x{slot_off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{slot_off:X}</a>"
                _log(f"  - <font color='#ffd600'><b>[INJECTED ASCII]</b></font> via FBYTE# NVAR: Feature Byte = '{val_clean}' @ {hx}")
                return "INJECTED"

        return "NOT_FOUND"

    @staticmethod
    def _write_at(data, off, val_str, field_name, end_off=None, explicit_enc=None, label="offset", log_cb=None):
        def _log(m):
            if log_cb:
                log_cb(m)
        if off < 0 or off >= len(data):
            return False

        is_hex = bool(explicit_enc and explicit_enc.upper() in ("HEX", "BYTE", "RAW"))
        use_utf16le = False

        if is_hex:
            try:
                clean_hex = re.sub(r'[^0-9a-fA-F]', '', val_str)
                val_bytes = bytes.fromhex(clean_hex)
            except Exception:
                val_bytes = val_str.encode("latin1", errors="replace")
        elif explicit_enc and explicit_enc.upper() == "ASCII_HEX12":
            clean_hex = re.sub(r'[^0-9a-fA-F]', '', val_str).upper()
            val_bytes = clean_hex.encode("ascii")
        elif field_name.startswith("MAC Address") and re.match(rb'^[0-9A-Fa-f]{12}(?:[\x00\xff]|$)', bytes(data[off:min(len(data), off+13)])):
            clean_hex = re.sub(r'[^0-9a-fA-F]', '', val_str).upper()
            val_bytes = clean_hex.encode("ascii")
        elif explicit_enc:
            use_utf16le = (explicit_enc.upper() == "UTF-16LE")
            val_bytes = val_str.encode("utf-16le") if use_utf16le else val_str.encode("latin1", errors="replace")
        else:
            probe_len = min(len(val_str) * 2 + 4, 64, len(data) - off)
            probe = data[off:off + probe_len]
            even_b = probe[0::2][:len(val_str)]
            odd_b  = probe[1::2][:len(val_str)]
            printable_even = sum(0x20 <= b <= 0x7E for b in even_b)
            use_utf16le = (
                probe_len >= 4
                and all(b == 0 for b in odd_b)
                and printable_even >= max(2, len(val_str) // 2)
            )
            val_bytes = val_str.encode("utf-16le") if use_utf16le else val_str.encode("latin1", errors="replace")

        val_byte_len = len(val_bytes)
        if off + val_byte_len > len(data):
            return False

        if end_off and end_off > off:
            slot_len = end_off - off
            write_len = max(val_byte_len, slot_len)
        else:
            orig_alloc = DMIInjector._find_alloc(data, off, use_utf16le, val_byte_len) if not is_hex else val_byte_len
            write_len = max(val_byte_len, orig_alloc)

        if off + write_len > len(data):
            write_len = len(data) - off

        write_buf = val_bytes + b"\x00" * (write_len - val_byte_len)
        data[off:off + write_len] = write_buf

        if is_hex:
            rb_bytes = data[off:off + val_byte_len]
            ok = (rb_bytes == val_bytes)
            rb = ':'.join(f"{b:02X}" for b in rb_bytes)
            enc = "HEX"
        elif (explicit_enc and explicit_enc.upper() == "ASCII_HEX12") or (field_name.startswith("MAC Address") and val_byte_len == 12):
            rb_bytes = data[off:off + val_byte_len]
            ok = (rb_bytes == val_bytes)
            rb = rb_bytes.decode("latin1", errors="replace")
            enc = "ASCII_HEX12"
        else:
            rb = (data[off:off + val_byte_len].decode("utf-16le", errors="replace")
                  if use_utf16le
                  else data[off:off + val_byte_len].decode("latin1", errors="replace"))
            ok = rb.rstrip("\x00") == val_str
            enc = "UTF-16LE" if use_utf16le else "ASCII"
        hx = f"<a href='hexjump:///0x{off:X}' style='color:#00f3ff;text-decoration:underline;'>0x{off:X}</a>"

        if ok:
            bounds_str = f" [0x{off:X} - 0x{off+write_len:X}] ({write_len}B)"
            _log(
                f"  - <font color='#ffd600'><b>[INJECTED {enc}]</b></font> "
                f"via {label}: {field_name} = '{val_str}' @ {hx}{bounds_str}"
            )
        else:
            _log(
                f"  - <font color='#ff8c00'><b>[VERIFY FAIL]</b></font> "
                f"{field_name} @ {hx}: wrote '{val_str}', readback '{rb}'"
            )
        return ok

    @staticmethod
    def _search_and_write(data, val_str, field_name, log_cb=None):
        def _log(m):
            if log_cb:
                log_cb(m)

        # 1. Direct exact string search (ASCII or UTF-16LE)
        for enc_bytes, enc_name in [
            (val_str.encode("latin1", errors="replace"), "ASCII"),
            (val_str.encode("utf-16le"),                 "UTF-16LE"),
        ]:
            found = data.find(enc_bytes)
            if found != -1:
                _log(
                    f"  - <font color='#ffd600'>[SEARCH]</font> "
                    f"'{val_str}' found @ 0x{found:X} ({enc_name}) - writing..."
                )
                return DMIInjector._write_at(data, found, val_str, field_name,
                                             label=f"search({enc_name})", log_cb=log_cb)

        # 2. Targeted replacement for Windows OEM Key (MSDM pattern)
        if field_name == "Windows OEM Key" or re.match(r'^[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}$', val_str):
            m = re.search(rb'[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}', bytes(data))
            if m:
                found = m.start()
                _log(f"  - <font color='#ffd600'>[MSDM KEY REPLACE]</font> Found existing Windows Key @ 0x{found:X} - replacing with original...")
                return DMIInjector._write_at(data, found, val_str, field_name, end_off=found + len(val_str),
                                             label="MSDM key slot", log_cb=log_cb)

        # 3. Targeted replacement for PPID / Board Serial (CN0 pattern)
        if field_name in ["PPID", "Board Serial"] or val_str.startswith("CN0"):
            m = re.search(rb'CN0[A-Z0-9]{20,23}', bytes(data))
            if m:
                found = m.start()
                _log(f"  - <font color='#ffd600'>[PPID REPLACE]</font> Found motherboard PPID @ 0x{found:X} - replacing with original...")
                return DMIInjector._write_at(data, found, val_str, field_name, end_off=found + len(val_str),
                                             label="PPID slot", log_cb=log_cb)

        # 4. Targeted search for Service Tag labels (Service Tag: or ServiceTag)
        if field_name in ["Service Tag", "Serial Number"] and len(val_str) == 7:
            for lbl in [b'Service Tag:', b'Service Tag', b'ServiceTag:', b'ServiceTag']:
                p = data.find(lbl)
                if p != -1:
                    slot_off = p + len(lbl)
                    while slot_off < len(data) and data[slot_off] in (0x20, 0x3A, 0x00, 0xFF):
                        slot_off += 1
                    if slot_off + 7 <= len(data):
                        _log(f"  - <font color='#ffd600'>[SERVICE TAG LABEL]</font> Found '{lbl.decode()}' @ 0x{p:X} -> writing to 0x{slot_off:X}...")
                        return DMIInjector._write_at(data, slot_off, val_str, field_name, end_off=slot_off + 7,
                                                     label="Service Tag label slot", log_cb=log_cb)

        # 5. Targeted replacement for Lenovo MTM / Product Number
        if field_name in ["MTM", "Product Number"] and re.match(r'^(?:20[A-Z0-9]{8}|21[A-Z0-9]{8}|8[0-3][A-Z0-9]{8})$', val_str):
            m = re.search(rb'\b(?:20[A-Z0-9]{8}|21[A-Z0-9]{8}|8[0-3][A-Z0-9]{8})\b', bytes(data))
            if m:
                found = m.start()
                _log(f"  - <font color='#ffd600'>[LENOVO MTM REPLACE]</font> Found MTM slot @ 0x{found:X} - replacing with original...")
                return DMIInjector._write_at(data, found, val_str, field_name, end_off=found + len(val_str),
                                             label="Lenovo MTM slot", log_cb=log_cb)

        # 5b. Targeted replacement for Lenovo Serial Number (8 chars: GM, PF, MP, YD, PC, PW, PK, MJ, LR, R9, W8, etc.)
        if field_name in ["Serial Number", "System Serial Number"] and len(val_str) == 8 and re.match(r'^(?:GM|PF|MP|YD|PC|PW|PK|MJ|LR|R9|W8|L3|8S|VK|W4|HA|PH|PL|YM|ZN)[A-Z0-9]{6}$', val_str):
            m = re.search(rb'\b(?:GM|PF|MP|YD|PC|PW|PK|MJ|LR|R9|W8|L3|8S|VK|W4|HA|PH|PL|YM|ZN)[A-Z0-9]{6}\b', bytes(data))
            if m:
                found = m.start()
                _log(f"  - <font color='#ffd600'>[LENOVO SERIAL REPLACE]</font> Found serial slot @ 0x{found:X} - replacing with original...")
                return DMIInjector._write_at(data, found, val_str, field_name, end_off=found + 8,
                                             label="Lenovo Serial Number slot", log_cb=log_cb)

        # 6. Targeted replacement for Lenovo Barcode (1S... pattern)
        if field_name == "Barcode" and val_str.startswith("1S"):
            m = re.search(rb'1S[A-Z0-9]{18,25}', bytes(data))
            if m:
                found = m.start()
                _log(f"  - <font color='#ffd600'>[LENOVO BARCODE REPLACE]</font> Found barcode slot @ 0x{found:X} - replacing with original...")
                return DMIInjector._write_at(data, found, val_str, field_name, end_off=found + len(val_str),
                                             label="Lenovo Barcode slot", log_cb=log_cb)

        # 7. Targeted replacement for Lenovo Board Product (SDK... WIN pattern)
        if field_name == "Board Product" or val_str.startswith("SDK"):
            m = re.search(rb'SDK[A-Z0-9]{6,12}\s+WIN', bytes(data))
            if m:
                found = m.start()
                _log(f"  - <font color='#ffd600'>[LENOVO BOARD PRODUCT]</font> Found board slot @ 0x{found:X} - replacing with original...")
                return DMIInjector._write_at(data, found, val_str, field_name, end_off=found + len(val_str),
                                             label="Lenovo Board Product slot", log_cb=log_cb)

        # 8. Targeted replacement for Acer 22-character Serial Number
        if field_name in ["Serial Number", "System Serial Number"] and len(val_str) == 22:
            for pref in [b'NX', b'NH', b'UN', b'DT', b'NC', b'LU', b'LX']:
                m = re.search(rb'\b' + re.escape(pref) + rb'[A-Z0-9]{20}\b', bytes(data))
                if m:
                    found = m.start()
                    _log(f"  - <font color='#ffd600'>[ACER SERIAL REPLACE]</font> Found serial slot @ 0x{found:X} - replacing with original...")
                    return DMIInjector._write_at(data, found, val_str, field_name, end_off=found + 22,
                                                 label="Acer Serial Number slot", log_cb=log_cb)

        # 9. Targeted replacement for Acer SNID (11 or 12 digits)
        if field_name == "SNID" or (re.match(r'^[0-9]{11,12}$', val_str) and field_name != "UUID"):
            for lbl in [b'SNID:', b'SNID =', b'SNID ']:
                p = data.find(lbl)
                if p != -1:
                    slot_off = p + len(lbl)
                    while slot_off < len(data) and data[slot_off] in (0x20, 0x3A, 0x00):
                        slot_off += 1
                    if slot_off + len(val_str) <= len(data):
                        _log(f"  - <font color='#ffd600'>[ACER SNID LABEL]</font> Found '{lbl.decode()}' @ 0x{p:X} -> writing to 0x{slot_off:X}...")
                        return DMIInjector._write_at(data, slot_off, val_str, field_name, end_off=slot_off + len(val_str),
                                                     label="Acer SNID label slot", log_cb=log_cb)
            m = re.search(rb'\b[0-9]{11,12}\b', bytes(data))
            if m:
                found = m.start()
                _log(f"  - <font color='#ffd600'>[ACER SNID REPLACE]</font> Found SNID slot @ 0x{found:X} - replacing with original...")
                return DMIInjector._write_at(data, found, val_str, field_name, end_off=found + len(val_str),
                                             label="Acer SNID slot", log_cb=log_cb)

        # 10. Targeted replacement for ASUS Serial Number
        if field_name in ["Serial Number", "System Serial Number"] and len(val_str) >= 10:
            for lbl in [b'S/N:', b'S/N =', b'S/N ', b'Serial Number:', b'Serial Number =']:
                p = data.find(lbl)
                if p != -1:
                    slot_off = p + len(lbl)
                    while slot_off < len(data) and data[slot_off] in (0x20, 0x3A, 0x00):
                        slot_off += 1
                    if slot_off + len(val_str) <= len(data):
                        _log(f"  - <font color='#ffd600'>[ASUS S/N LABEL]</font> Found '{lbl.decode()}' @ 0x{p:X} -> writing to 0x{slot_off:X}...")
                        return DMIInjector._write_at(data, slot_off, val_str, field_name, end_off=slot_off + len(val_str),
                                                     label="ASUS S/N label slot", log_cb=log_cb)

            for anchor in [b'ASUSTeK COMPUTER INC.', b'ASUSTeK']:
                pos = 0
                while True:
                    p = data.find(anchor, pos)
                    if p == -1:
                        break
                    pos = p + len(anchor)
                    window = bytes(data[p : min(len(data), p + 0x2000)])
                    m = re.search(rb'\b[A-Za-z0-9]{10,16}\b', window)
                    if m:
                        rel_off = m.start()
                        abs_off = p + rel_off
                        _log(f"  - <font color='#ffd600'>[ASUS SN PROXIMITY]</font> Found serial near ASUSTeK @ 0x{abs_off:X} - replacing...")
                        return DMIInjector._write_at(data, abs_off, val_str, field_name, end_off=abs_off + len(val_str),
                                                     label="ASUS Serial proximity slot", log_cb=log_cb)

        return False

    @staticmethod
    def _smbios_inject(data, field_name, val_str, log_cb=None):
        def _log(m):
            if log_cb:
                log_cb(m)

        if field_name not in FIELD_TO_SMBIOS:
            return False

        smbios_type, str_idx_off = FIELD_TO_SMBIOS[field_name]
        content = bytes(data)

        for anchor in [b"_SM_", b"_SM3_", b"_DMI_"]:
            for m in re.finditer(re.escape(anchor), content):
                anchor_off  = m.start()
                search_reg  = content[anchor_off: anchor_off + 0x2000]

                for rel in range(0, len(search_reg) - 32):
                    if search_reg[rel] != smbios_type:
                        continue
                    struct_len = search_reg[rel + 1]
                    if not (8 <= struct_len <= 0x80):
                        continue

                    struct_off = anchor_off + rel

                    if rel + str_idx_off >= len(search_reg):
                        continue
                    str_slot_idx = search_reg[rel + str_idx_off]
                    if str_slot_idx == 0:
                        data[struct_off + str_idx_off] = 1
                        str_slot_idx = 1

                    str_area_off = anchor_off + rel + struct_len
                    if str_area_off >= len(data):
                        continue

                    target_str_off = DMIInjector._walk_string_area(
                        content, str_area_off, str_slot_idx
                    )
                    if target_str_off is None:
                        target_str_off = str_area_off

                    _log(
                        f"  - <font color='#00bfff'>[SMBIOS T{smbios_type}]</font> "
                        f"{field_name}: slot {str_slot_idx} @ 0x{target_str_off:X}"
                    )
                    return DMIInjector._write_at(
                        data, target_str_off, val_str, field_name,
                        label=f"SMBIOS Type{smbios_type} slot{str_slot_idx}",
                        log_cb=log_cb,
                    )

        _log(
            f"  - <font color='#888'>[SMBIOS]</font> "
            f"No SMBIOS anchor found for '{field_name}' in this binary."
        )
        return False

    @staticmethod
    def _find_alloc(data, off, utf16le, min_len):
        if utf16le:
            pos, limit = off, min(off + 512, len(data) - 1)
            alloc = min_len
            while pos + 1 < limit:
                if data[pos] == 0 and data[pos + 1] == 0:
                    alloc = pos - off
                    break
                pos += 2
            else:
                alloc = max(min_len, pos - off)
        else:
            pos, limit = off, min(off + 256, len(data))
            alloc = min_len
            while pos < limit:
                if data[pos] == 0:
                    alloc = pos - off
                    break
                pos += 1
            else:
                alloc = max(min_len, pos - off)
        return max(alloc, min_len)

    @staticmethod
    def _walk_string_area(content, str_area_off, target_idx):
        pos   = str_area_off
        limit = min(str_area_off + 0x400, len(content))
        cur   = 1

        while pos < limit:
            b = content[pos]
            if b in (0x00, 0xFF):
                nxt = content[pos + 1] if pos + 1 < limit else 0x00
                if b == 0xFF or nxt == 0x00:
                    return pos if cur <= target_idx else None
                if cur == target_idx:
                    return pos
                cur += 1
                pos += 1
            else:
                start = pos
                while pos < limit and content[pos] not in (0x00, 0xFF):
                    pos += 1
                if cur == target_idx:
                    return start
                cur += 1
                pos += 1

        return None
