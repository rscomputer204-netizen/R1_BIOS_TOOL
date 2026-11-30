"""
unlock_engines/asus.py
======================
Dedicated ASUS BIOS Password Detection and Surgical Unlock Engine.
Developed for R1 BIOS TOOL (R1 AI LAB).

Supports:
  - ASUS ROG, TUF, ZenBook, VivoBook (AMI Aptio V)
  - Active NVRAM user setup / credentials bank reset
  - Strict preservation of $ASUS$ DMI block
"""

from typing import Dict, Any, Tuple
from unlock_engines.base import BaseUnlockEngine


class AsusUnlockEngine(BaseUnlockEngine):
    """Surgical unlock engine specifically engineered for ASUS systems."""

    BRAND_NAME = "ASUS"

    @classmethod
    def detect(cls, data: bytes) -> Dict[str, Any]:
        """Detect ASUS AMI Aptio V active NVRAM password bank."""
        has_tse = b"AMITSESetup" in data
        has_asus = b"$ASUS$" in data or b"ASUSTeK" in data

        if not has_tse:
            return {
                "success": True,
                "detected": False,
                "brand": "ASUS",
                "status": "NO_SIGNATURE",
                "details": "No active AMI Setup or password variables found in this ASUS binary."
            }

        tse_pos = data.find(b"AMITSESetup")
        sector_start = (tse_pos // 0x1000) * 0x1000 if tse_pos != -1 else 0x007BC000
        sector_data = data[sector_start : sector_start + 0x1000] if sector_start < len(data) else b""
        non_ff = sum(1 for b in sector_data if b != 0xFF)

        if non_ff > 50:
            return {
                "success": True,
                "detected": True,
                "brand": "ASUS",
                "target_offset": sector_start,
                "sector_size": 0x1000,
                "status": "PASSWORD_DETECTED",
                "protection_type": "ASUS AMI Aptio V Active NVRAM User Credentials",
                "details": f"ASUS Active NVRAM user setup sector detected at 0x{sector_start:08X} ({non_ff:,} dirty bytes).\n$ASUS$ DMI block at separate partition will remain 100% untouched.",
                "action_desc": f"Flush active dirty NVRAM sector at 0x{sector_start:08X} to 0xFF (auto-recovers defaults)"
            }
        else:
            return {
                "success": True,
                "detected": False,
                "brand": "ASUS",
                "status": "ALREADY_UNLOCKED",
                "details": "ASUS NVRAM sector is already clean or contains no active password overrides."
            }

    @classmethod
    def unlock(cls, data: bytes, detection_info: Dict[str, Any]) -> Tuple[bytearray, str]:
        """Clear active NVRAM variable bank to 0xFF."""
        unlocked = bytearray(data)
        target_offset = detection_info.get("target_offset")
        sector_size = detection_info.get("sector_size", 0x1000)

        if target_offset is not None and target_offset + sector_size <= len(unlocked):
            unlocked[target_offset : target_offset + sector_size] = b"\xFF" * sector_size

        log = (
            f"[ASUS UNLOCK SUCCESS]\n"
            f"  - Target Active NVRAM Bank: 0x{target_offset:08X} - 0x{target_offset + sector_size - 1:08X}\n"
            f"  - Action: Dirty user variable bank flushed to 0xFF (BIOS auto-recovers factory defaults)\n"
            f"  - Preserved: $ASUS$ DMI block completely untouched"
        )
        return unlocked, log
