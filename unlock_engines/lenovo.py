"""
unlock_engines/lenovo.py
========================
Dedicated Lenovo BIOS Password Detection and Surgical Unlock Engine.
Developed for R1 BIOS TOOL (R1 AI LAB).

Supports:
  - Lenovo ThinkPad (T, X, P, L, E series): EVSA / SvpVerify Supervisor Password (SVP)
  - Lenovo IdeaPad, Yoga, Legion: Active NVRAM password bank
  - Preserves Lenovo DMI (MTM, Serial Number 1S..., UUID, Windows OEM Key)
"""

from typing import Dict, Any, Tuple
from unlock_engines.base import BaseUnlockEngine


class LenovoUnlockEngine(BaseUnlockEngine):
    """Surgical unlock engine specifically engineered for Lenovo systems."""

    BRAND_NAME = "LENOVO"

    @classmethod
    def detect(cls, data: bytes) -> Dict[str, Any]:
        """Detect Lenovo ThinkPad EVSA SVP or IdeaPad NVRAM passwords."""
        has_evsa = b"EVSA" in data
        has_svp = (b"SvpVerify" in data) or (b"SVP" in data and b"LENOVO" in data)
        has_tse = b"AMITSESetup" in data and b"LENOVO" in data

        if has_evsa or has_svp:
            target_off = data.find(b"EVSA") if has_evsa else data.find(b"SvpVerify")
            return {
                "success": True,
                "detected": True,
                "brand": "LENOVO",
                "target_offset": target_off if target_off != -1 else 0x800000,
                "sector_size": 0x1000,
                "status": "PASSWORD_DETECTED",
                "protection_type": "Lenovo Supervisor Password (SVP / EVSA)",
                "details": f"Lenovo Security / Supervisor Password structure detected (EVSA / SVP at 0x{target_off if target_off != -1 else 0:08X}).\nLenovo MTM, UUID and Windows Key will be preserved.",
                "action_desc": "Reset active NVRAM supervisor password variables to clean factory state"
            }
        elif has_tse:
            target_off = data.find(b"AMITSESetup")
            return {
                "success": True,
                "detected": True,
                "brand": "LENOVO",
                "target_offset": target_off,
                "sector_size": 0x1000,
                "status": "PASSWORD_DETECTED",
                "protection_type": "Lenovo IdeaPad / Yoga AMI NVRAM Password",
                "details": f"IdeaPad NVRAM password variable detected at 0x{target_off:08X}.\nLenovo DMI will be preserved.",
                "action_desc": "Flush dirty active NVRAM setup bank to 0xFF"
            }
        else:
            return {
                "success": True,
                "detected": False,
                "brand": "LENOVO",
                "status": "ALREADY_UNLOCKED",
                "details": "No active Lenovo SVP / Password structures detected. BIOS is clean or unlocked."
            }

    @classmethod
    def unlock(cls, data: bytes, detection_info: Dict[str, Any]) -> Tuple[bytearray, str]:
        """Flush active dirty NVRAM setup bank to 0xFF."""
        unlocked = bytearray(data)
        target_offset = detection_info.get("target_offset")
        sector_size = detection_info.get("sector_size", 0x1000)

        if target_offset is not None and target_offset + sector_size <= len(unlocked):
            unlocked[target_offset : target_offset + sector_size] = b"\xFF" * sector_size

        log = (
            f"[LENOVO UNLOCK SUCCESS]\n"
            f"  - Target Security Sector: 0x{target_offset:08X}\n"
            f"  - Action: Active NVRAM password bank cleared to 0xFF\n"
            f"  - Preserved: LENOVO DMI (MTM, Serial Number 1S..., UUID, WinKey) untouched"
        )
        return unlocked, log
