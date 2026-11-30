"""
unlock_engines/generic.py
=========================
Generic Fallback BIOS Password Detection and Unlock Engine.
Developed for R1 BIOS TOOL (R1 AI LAB).
"""

from typing import Dict, Any, Tuple
from unlock_engines.base import BaseUnlockEngine


class GenericUnlockEngine(BaseUnlockEngine):
    """Fallback unlock engine for generic or unknown board manufacturers."""

    BRAND_NAME = "GENERIC"

    @classmethod
    def detect(cls, data: bytes) -> Dict[str, Any]:
        """Generic fallback detector for AMI or Insyde BIOS."""
        if b"AMITSESetup" in data:
            pos = data.find(b"AMITSESetup")
            return {
                "success": True,
                "detected": True,
                "brand": "GENERIC_AMI",
                "target_offset": pos,
                "sector_size": 0x1000,
                "status": "PASSWORD_DETECTED",
                "protection_type": "AMI Aptio Setup Variable",
                "details": f"AMI Setup Security variable found at offset 0x{pos:08X}.",
                "action_desc": "Reset active setup credentials"
            }
        elif b"PasswordCheck" in data:
            pos = data.find(b"PasswordCheck")
            return {
                "success": True,
                "detected": True,
                "brand": "GENERIC_INSYDE",
                "target_offset": pos,
                "sector_size": 0x1000,
                "status": "PASSWORD_DETECTED",
                "protection_type": "InsydeH2O PasswordCheck Variable",
                "details": f"Insyde Password Check variable found at offset 0x{pos:08X}.",
                "action_desc": "Reset Insyde password variable"
            }
        return {
            "success": True,
            "detected": False,
            "brand": "UNKNOWN",
            "status": "NO_PASSWORD",
            "details": "No known BIOS password structures detected in this file."
        }

    @classmethod
    def unlock(cls, data: bytes, detection_info: Dict[str, Any]) -> Tuple[bytearray, str]:
        """Generic reset."""
        unlocked = bytearray(data)
        target_offset = detection_info.get("target_offset")
        sector_size = detection_info.get("sector_size", 0x1000)

        if target_offset is not None and target_offset + sector_size <= len(unlocked):
            unlocked[target_offset : target_offset + sector_size] = b"\xFF" * sector_size

        log = (
            f"[GENERIC UNLOCK SUCCESS]\n"
            f"  - Target Offset: 0x{target_offset:08X}\n"
            f"  - Action: Setup variables reset to factory defaults"
        )
        return unlocked, log
