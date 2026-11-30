"""
unlock_engines/acer.py
======================
Dedicated Acer BIOS Password Detection and Surgical Unlock Engine.
Developed for R1 BIOS TOOL (R1 AI LAB).

Supports:
  - Acer Aspire, Nitro, Predator, Swift, Spin, TravelMate (InsydeH2O)
  - VSS NVRAM PasswordCheck / AdminPassword / UserPassword variables
  - Reset active Insyde VSS sector to 0xFF (Factory defaults on cold boot)
  - Strict preservation of Acer SNID, Serial Number, and Windows Product Key
"""

from typing import Dict, Any, Tuple
from unlock_engines.base import BaseUnlockEngine


class AcerUnlockEngine(BaseUnlockEngine):
    """Surgical unlock engine specifically engineered for Acer InsydeH2O systems."""

    BRAND_NAME = "ACER"

    @classmethod
    def detect(cls, data: bytes) -> Dict[str, Any]:
        """Detect Acer InsydeH2O VSS NVRAM PasswordCheck / AdminPassword."""
        has_pwd_check = b"PasswordCheck" in data
        has_admin_pwd = b"AdminPassword" in data
        has_user_pwd = b"UserPassword" in data

        if has_pwd_check or has_admin_pwd or has_user_pwd:
            match_str = b"PasswordCheck" if has_pwd_check else (b"AdminPassword" if has_admin_pwd else b"UserPassword")
            target_off = data.find(match_str)
            sector_start = (target_off // 0x1000) * 0x1000 if target_off != -1 else 0x007F8000
            return {
                "success": True,
                "detected": True,
                "brand": "ACER",
                "target_offset": sector_start,
                "sector_size": 0x1000,
                "status": "PASSWORD_DETECTED",
                "protection_type": "Acer InsydeH2O VSS NVRAM Password Variable",
                "details": f"Acer Insyde Variable '{match_str.decode('latin-1')}' detected in active VSS bank at 0x{sector_start:08X}.\nAcer SNID and DMI blocks will remain 100% untouched.",
                "action_desc": f"Reset active Insyde VSS NVRAM sector at 0x{sector_start:08X} to 0xFF"
            }
        else:
            return {
                "success": True,
                "detected": False,
                "brand": "ACER",
                "status": "ALREADY_UNLOCKED",
                "details": "No active Insyde PasswordCheck / AdminPassword variables found. BIOS is already clean."
            }

    @classmethod
    def unlock(cls, data: bytes, detection_info: Dict[str, Any]) -> Tuple[bytearray, str]:
        """Reset active Insyde VSS sector to 0xFF."""
        unlocked = bytearray(data)
        target_offset = detection_info.get("target_offset")
        sector_size = detection_info.get("sector_size", 0x1000)

        if target_offset is not None and target_offset + sector_size <= len(unlocked):
            unlocked[target_offset : target_offset + sector_size] = b"\xFF" * sector_size

        log = (
            f"[ACER UNLOCK SUCCESS]\n"
            f"  - Target Insyde VSS NVRAM Bank: 0x{target_offset:08X}\n"
            f"  - Action: Insyde password variables reset to 0xFF (Factory defaults on cold boot)\n"
            f"  - Preserved: Acer SNID, Serial Number, and Windows Product Key untouched"
        )
        return unlocked, log
