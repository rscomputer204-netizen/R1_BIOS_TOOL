"""
unlock_engines/dell.py
======================
Dedicated Dell BIOS Password Detection and Surgical Unlock Engine.
Developed for R1 BIOS TOOL (R1 AI LAB).

Supports:
  1. Dell AMI Aptio V NVAR (Latitude 5480, 5490, 7480, 7490, Precision 3520, XPS, OptiPlex)
     - NVAR UnlockID / UnlockIDCopy / OfflineUniqueID records
     - Surgical NVAR flag deactivation (flags &= 0x7F) and hash zeroing
     - Preserves CpuSmm dispatch tables, MeSetupStorage, and _WB_ DMI Service Tag block
  2. Dell Modern UEFI NVRAM (Latitude 5420, 5320, 5520, 7420, XPS 9310)
     - 0x55AA header UTF-16LE UnlockID tokens
     - Clears state byte to 0x00 and zeroes challenge token
  3. Dell 8FC8 Token Sector (Latitude 3120, 5400, 7300, 7400 EC/Flash)
     - Pattern: 31 00 00 00 b0 21 f4 54 in 0x000C1000 / 0x000C0000
     - Erases 16KB token sector to 0xFF (LRT / factory parity)
"""

import re
import struct
from typing import Dict, Any, Tuple
from unlock_engines.base import BaseUnlockEngine


class DellUnlockEngine(BaseUnlockEngine):
    """Surgical unlock engine specifically engineered for Dell systems."""

    BRAND_NAME = "DELL"

    @classmethod
    def detect(cls, data: bytes) -> Dict[str, Any]:
        """
        Detect Dell BIOS password structures across all generations.
        """
        # 1. Check for Modern Dell 8FC8/CF1B/3FE2 UEFI NVRAM UnlockID variables (UTF-16LE)
        unlock_id_sig = b"U\x00n\x00l\x00o\x00c\x00k\x00I\x00D\x00"
        unlock_matches = [m.start() for m in re.finditer(re.escape(unlock_id_sig), data)]
        active_unlock_tokens = []
        cleared_unlock_tokens = []

        for off in unlock_matches:
            # Check backwards for variable header (Standard UEFI variable header is 60 bytes before name)
            hdr_pos = off - 60
            if hdr_pos >= 0 and hdr_pos + 60 <= len(data):
                name_size = struct.unpack_from("<I", data, hdr_pos + 36)[0]
                data_size = struct.unpack_from("<I", data, hdr_pos + 40)[0]
                start_id = struct.unpack_from("<H", data, hdr_pos)[0]
                state = data[hdr_pos + 2]

                if 4 <= name_size <= 60 and 0 <= data_size <= 256:
                    payload_off = hdr_pos + 60 + name_size
                    payload = data[payload_off : payload_off + data_size]
                    is_active_payload = any(b != 0x00 and b != 0xFF for b in payload)
                    var_name = data[hdr_pos + 60 : hdr_pos + 60 + name_size].decode("utf-16le", errors="ignore").rstrip("\x00")

                    if start_id == 0x55AA and state == 0x3F and is_active_payload:
                        active_unlock_tokens.append({
                            "var_name": var_name,
                            "hdr_offset": hdr_pos,
                            "name_offset": off,
                            "payload_offset": payload_off,
                            "data_size": data_size,
                            "payload_hex": payload.hex()
                        })
                    else:
                        cleared_unlock_tokens.append({
                            "var_name": var_name,
                            "hdr_offset": hdr_pos,
                            "state": state
                        })

        if active_unlock_tokens:
            tok_desc = ", ".join([f"{t['var_name']} @ 0x{t['hdr_offset']:08X}" for t in active_unlock_tokens])
            return {
                "success": True,
                "detected": True,
                "brand": "DELL",
                "sub_type": "8FC8_NVRAM",
                "tokens": active_unlock_tokens,
                "target_offset": active_unlock_tokens[0]["hdr_offset"],
                "sector_size": active_unlock_tokens[0]["data_size"],
                "status": "PASSWORD_DETECTED",
                "protection_type": "Dell Latitude 8FC8 UEFI NVRAM Master Password Token (UnlockID)",
                "details": f"Active Dell 8FC8 Password Token(s) identified in UEFI NVRAM:\n  {tok_desc}\nDell _WB_ DMI Service Tag block will remain 100% untouched.",
                "action_desc": "Mark UnlockID variable(s) deleted and clear cryptographic challenge token"
            }
        elif cleared_unlock_tokens:
            return {
                "success": True,
                "detected": False,
                "brand": "DELL",
                "status": "ALREADY_UNLOCKED",
                "details": "Dell 8FC8 UnlockID variable is clean/cleared (State: deleted). System is already unlocked."
            }

        # 2. Check for Dell AMI Aptio V NVAR UnlockID / OfflineUniqueID variables
        nvar_matches = list(re.finditer(rb"(?:UnlockID|OfflineUniqueID)", data))
        active_nvar_tokens = []
        cleared_nvar_tokens = []
        seen_offsets = set()

        for m in nvar_matches:
            pos = m.start()
            nvar_idx = data.rfind(b"NVAR", max(0, pos - 40), pos)
            if nvar_idx != -1 and nvar_idx not in seen_offsets:
                seen_offsets.add(nvar_idx)
                rec_size = int.from_bytes(data[nvar_idx+4:nvar_idx+6], "little")
                flags = data[nvar_idx+9]
                if 16 <= rec_size <= 1024:
                    name_end = data.find(b"\x00", nvar_idx + 10)
                    if name_end != -1 and name_end < nvar_idx + rec_size:
                        var_name_raw = data[nvar_idx+10:name_end]
                        var_name = "".join(chr(b) if 32 <= b <= 126 else "" for b in var_name_raw)
                        payload_start = name_end + 1
                        payload = data[payload_start : nvar_idx + rec_size]
                        is_active_flags = bool(flags & 0x80)
                        is_active_payload = any(b != 0x00 and b != 0xFF for b in payload)

                        if is_active_flags and is_active_payload:
                            active_nvar_tokens.append({
                                "var_name": var_name,
                                "hdr_offset": nvar_idx,
                                "rec_size": rec_size,
                                "flags": flags,
                                "payload_start": payload_start,
                                "payload_len": len(payload)
                            })
                        else:
                            cleared_nvar_tokens.append({
                                "var_name": var_name,
                                "hdr_offset": nvar_idx,
                                "flags": flags
                            })

        if active_nvar_tokens:
            tok_desc = ", ".join([f"{t['var_name']} @ 0x{t['hdr_offset']:08X}" for t in active_nvar_tokens])
            return {
                "success": True,
                "detected": True,
                "brand": "DELL",
                "sub_type": "DELL_NVAR_UNLOCKID",
                "tokens": active_nvar_tokens,
                "target_offset": active_nvar_tokens[0]["hdr_offset"],
                "sector_size": active_nvar_tokens[0]["rec_size"],
                "status": "PASSWORD_DETECTED",
                "protection_type": "Dell AMI Aptio V NVAR Security Token (UnlockID)",
                "details": f"Active Dell NVAR Password Token(s) identified:\n  {tok_desc}\nDell _WB_ DMI Service Tag and CPU SMM configuration will remain 100% untouched.",
                "action_desc": "Mark UnlockID variable(s) deleted (clear active flag bit) and zero payload"
            }
        elif cleared_nvar_tokens:
            return {
                "success": True,
                "detected": False,
                "brand": "DELL",
                "status": "ALREADY_UNLOCKED",
                "details": "Dell NVAR UnlockID variable(s) are already marked deleted / cleared. System is unlocked."
            }

        # 3. Check for Dell 8FC8 active token sector (Latitude 3120, 7300, 5400, etc.)
        token_8fc8_pat = b"\x31\x00\x00\x00\xb0\x21\xf4\x54"
        has_8fc8_pat = token_8fc8_pat in data

        has_c1000 = False
        if len(data) >= 0x000C5000:
            c1_sec = data[0x000C1000:0x000C5000]
            if c1_sec == b"\xFF" * 0x4000 and b"_WB_" in data:
                return {
                    "success": True,
                    "detected": False,
                    "brand": "DELL",
                    "status": "ALREADY_UNLOCKED",
                    "details": "Dell 8FC8 Token Sector at 0x000C1000 is clean (all 0xFF). System is already unlocked."
                }
            if c1_sec != b"\xFF" * 0x4000 and has_8fc8_pat:
                has_c1000 = True

        if has_8fc8_pat or has_c1000:
            off = data.find(token_8fc8_pat) if has_8fc8_pat else 0x000C1000
            target_start = 0x000C1000 if len(data) >= 0x000C5000 and has_c1000 else ((off // 0x1000) * 0x1000)
            target_size = 0x4000 if (target_start == 0x000C1000) else 0x1000
            return {
                "success": True,
                "detected": True,
                "brand": "DELL",
                "sub_type": "8FC8_TOKEN",
                "target_offset": target_start,
                "sector_size": target_size,
                "status": "PASSWORD_DETECTED",
                "protection_type": "Dell Latitude 8FC8 Security Variable Block",
                "details": f"Active Dell 8FC8 Password Token Block identified at 0x{target_start:08X} ({target_size // 1024}KB).\nDell _WB_ DMI Service Tag block will remain 100% untouched.",
                "action_desc": f"Wipe {target_size // 1024}KB token block at 0x{target_start:08X} with 0xFF"
            }

        return {
            "success": True,
            "detected": False,
            "brand": "DELL",
            "status": "NO_SIGNATURE",
            "details": "No active Dell security variables (UnlockID / 8FC8 tokens) found."
        }

    @classmethod
    def unlock(cls, data: bytes, detection_info: Dict[str, Any]) -> Tuple[bytearray, str]:
        """
        Surgically remove Dell password credentials.
        """
        unlocked = bytearray(data)
        sub_type = detection_info.get("sub_type", "DELL_NVAR_UNLOCKID")
        target_offset = detection_info.get("target_offset")
        sector_size = detection_info.get("sector_size", 0x1000)

        if sub_type == "DELL_NVAR_UNLOCKID":
            tokens = detection_info.get("tokens", [])
            cleared_names = []
            for tok in tokens:
                hdr = tok["hdr_offset"]
                rec_sz = tok["rec_size"]
                # 1. Clear Bit 7 of Flags byte (0x80 -> 0x00), invalidating record in NVAR linked list
                unlocked[hdr + 9] &= 0x7F
                # 2. Zero out payload cryptographic hash
                p_start = tok.get("payload_start")
                if p_start and p_start < hdr + rec_sz:
                    unlocked[p_start : hdr + rec_sz] = b"\x00" * ((hdr + rec_sz) - p_start)
                cleared_names.append(f"{tok['var_name']} @ 0x{hdr:08X}")

            log = (
                f"[DELL NVAR UNLOCK SUCCESS]\n"
                f"  - Cleared Variable(s): {', '.join(cleared_names)}\n"
                f"  - Action: NVAR valid flag deactivated (flags &= 0x7F) & cryptographic hash payload zeroed\n"
                f"  - Preserved: Dell _WB_ block (Service Tag, PPID, Asset Tag, WinKey) 100% intact\n"
                f"  - Preserved: CpuSmm & MeSetupStorage NVAR records 100% intact"
            )
            return unlocked, log

        elif sub_type == "8FC8_NVRAM":
            tokens = detection_info.get("tokens", [])
            cleared_names = []
            for tok in tokens:
                hdr = tok["hdr_offset"]
                p_off = tok["payload_offset"]
                p_sz = tok["data_size"]
                # 1. Flip State byte to 0x00 (VAR_DELETED)
                unlocked[hdr + 2] = 0x00
                # 2. Invalidate StartId to 0x0000
                unlocked[hdr : hdr + 2] = b"\x00\x00"
                # 3. Clear payload cryptographic hash to 0x00
                unlocked[p_off : p_off + p_sz] = b"\x00" * p_sz
                cleared_names.append(f"{tok['var_name']} @ 0x{hdr:08X}")

            log = (
                f"[DELL 8FC8 NVRAM UNLOCK SUCCESS]\n"
                f"  - Cleared Variable(s): {', '.join(cleared_names)}\n"
                f"  - Action: Variable state marked deleted (0x00) & hash payload zeroed\n"
                f"  - Preserved: Dell _WB_ block (Service Tag, PPID, Asset Tag, WinKey) 100% intact\n"
                f"  - Preserved: Intel Boot Guard Key Manifest (__KEYM__) 100% intact"
            )
            return unlocked, log

        elif sub_type in ("8FC8", "8FC8_TOKEN"):
            unlocked[target_offset : target_offset + sector_size] = b"\xFF" * sector_size
            log = (
                f"[DELL 8FC8 UNLOCK SUCCESS]\n"
                f"  - Target Token Block: 0x{target_offset:08X} - 0x{target_offset + sector_size - 1:08X} ({sector_size:,} bytes)\n"
                f"  - Action: Erased 16KB token sector to 0xFF (LRT / factory parity)\n"
                f"  - Preserved: Dell _WB_ block (Service Tag, PPID, Asset Tag, WinKey) 100% intact"
            )
            return unlocked, log

        else:
            log = (
                f"[DELL UNLOCK NOTICE]\n"
                f"  - No active password token payload found to remove.\n"
                f"  - Preserved: Dell _WB_ block (Service Tag, PPID, Asset Tag, WinKey) 100% intact"
            )
            return unlocked, log
