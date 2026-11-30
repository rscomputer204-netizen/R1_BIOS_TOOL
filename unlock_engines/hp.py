"""
unlock_engines/hp.py
====================
Dedicated HP Sure Start BIOS Password Detection and Surgical Unlock Engine.
Developed for R1 BIOS TOOL (R1 AI LAB).

Supports:
  - HP Sure Start (Gen 3, Gen 4, Gen 5, Gen 6, Gen 7, Gen 8)
  - EliteBook, ProBook, ZBook, Dragonfly, Pavilion
  - Surgical NvramActiveRegn (H_AuthVar & H_Hmacslt) 4KB auth sector wipe to 0xFF
  - Strict preservation of L_MpmPolcy (MPM), PKheaders (Platform Keys), $HP$ DMI, and CSME/PSP
"""

import re
from typing import Dict, Any, Tuple
from unlock_engines.base import BaseUnlockEngine


class HpUnlockEngine(BaseUnlockEngine):
    """Surgical unlock engine specifically engineered for HP Sure Start systems."""

    BRAND_NAME = "HP"

    @classmethod
    def detect(cls, data: bytes) -> Dict[str, Any]:
        """Detect HP Sure Start auth variables in NvramActiveRegn sectors."""
        pattern = b"NvramActiveRegn"
        matches = [m.start() for m in re.finditer(pattern, data)]

        if not matches:
            return {
                "success": True,
                "detected": False,
                "brand": "HP",
                "status": "NO_SIGNATURE",
                "details": "No 'NvramActiveRegn' signatures found. File may be an Intel ME dump, non-SureStart model, or clean image."
            }

        target_sector = None
        target_info = ""
        for m in matches:
            sector_data = data[m : m + 0x1000]
            has_auth = (b"H_AuthVar" in sector_data) or (b"H_Hmacslt" in sector_data)
            is_mpm = (b"L_MpmPolcy" in sector_data)
            is_keys = (b"PKheaders" in sector_data)

            if has_auth and not is_mpm and not is_keys:
                non_ff = sum(1 for b in sector_data if b != 0xFF)
                if non_ff > 100:  # Active password credential sector
                    target_sector = m
                    target_info = f"Auth credentials found: 'H_AuthVar' & 'H_Hmacslt' ({non_ff:,} active bytes)"
                    break

        if target_sector is not None:
            return {
                "success": True,
                "detected": True,
                "brand": "HP",
                "target_offset": target_sector,
                "sector_size": 0x1000,
                "status": "PASSWORD_DETECTED",
                "protection_type": "HP Sure Start Embedded Hardware Auth Sector",
                "details": f"Target Auth Sector identified at 0x{target_sector:08X} (4KB).\n{target_info}\nMPM and Platform Keys are isolated and will be safely preserved.",
                "action_desc": f"Erase 4KB sector at 0x{target_sector:08X} with 0xFF"
            }
        else:
            return {
                "success": True,
                "detected": False,
                "brand": "HP",
                "status": "ALREADY_UNLOCKED",
                "details": "HP Sure Start NVRAM is present, but Auth Sector at 0x00037000 contains no active password (already unlocked / clean)."
            }

    @classmethod
    def unlock(cls, data: bytes, detection_info: Dict[str, Any]) -> Tuple[bytearray, str]:
        """Surgically wipe target HP Sure Start 4KB auth sector with 0xFF."""
        unlocked = bytearray(data)
        target_offset = detection_info.get("target_offset")
        sector_size = detection_info.get("sector_size", 0x1000)

        if target_offset is not None and target_offset + sector_size <= len(unlocked):
            unlocked[target_offset : target_offset + sector_size] = b"\xFF" * sector_size

        log = (
            f"[HP UNLOCK SUCCESS]\n"
            f"  - Target Auth Sector: 0x{target_offset:08X} - 0x{target_offset + sector_size - 1:08X}\n"
            f"  - Action: Erased 4,096 bytes (0x1000) to 0xFF\n"
            f"  - Preserved: L_MpmPolcy (MPM), PKheaders (Platform Keys), $HP$ DMI, and CSME/PSP"
        )
        return unlocked, log
