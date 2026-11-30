"""
password_unlock_engine.py
==========================
Unified Multi-Brand BIOS Password Dispatcher & Router Engine.
Developed for R1 BIOS TOOL (R1 AI LAB).

Architecture:
  - Dispatches detection and surgical unlocking to dedicated brand modules in `unlock_engines/`:
      * unlock_engines/dell.py   -> Dell AMI Aptio V NVAR UnlockID & 8FC8 EC/NVRAM
      * unlock_engines/hp.py     -> HP Sure Start G3-G8 NvramActiveRegn 4KB auth wipe
      * unlock_engines/lenovo.py -> Lenovo ThinkPad EVSA SVP & IdeaPad active NVRAM
      * unlock_engines/asus.py   -> ASUS ROG/ZenBook Aptio V dirty NVRAM bank flush
      * unlock_engines/acer.py   -> Acer InsydeH2O VSS NVRAM PasswordCheck wipe
      * unlock_engines/generic.py-> Fallback AMI / Insyde setup variable wipe
"""

import os
import sys

# Ensure both application root and _internal directories are in sys.path
_app_dir = os.path.dirname(os.path.abspath(__file__))
if _app_dir not in sys.path:
    sys.path.insert(0, _app_dir)
_int_dir = os.path.join(_app_dir, "_internal")
if os.path.exists(_int_dir) and _int_dir not in sys.path:
    sys.path.insert(0, _int_dir)

from typing import Dict, Any, Tuple, Optional
from unlock_engines import get_engine, ENGINES
from unlock_engines.dell import DellUnlockEngine
from unlock_engines.hp import HpUnlockEngine
from unlock_engines.lenovo import LenovoUnlockEngine
from unlock_engines.asus import AsusUnlockEngine
from unlock_engines.acer import AcerUnlockEngine
from unlock_engines.generic import GenericUnlockEngine


class PasswordUnlockEngine:
    """Core dispatcher engine for detecting and surgically removing BIOS passwords."""

    @staticmethod
    def detect_brand(data: bytes) -> str:
        """Heuristically identify laptop manufacturer from raw BIOS bytes."""
        if not data:
            return "UNKNOWN"

        # Check HP signatures
        hp_sigs = [b"$HP$", b"HPQOEM", b"Hewlett-Packard", b"H_AuthVar", b"NvramActiveRegn"]
        if any(sig in data for sig in hp_sigs):
            return "HP"

        # Check Dell signatures
        dell_sigs = [b"_WB_", b"Dell System", b"Dell Inc.", b"Dell Computer", b"DellVar01"]
        if any(sig in data for sig in dell_sigs):
            return "DELL"

        # Check Lenovo signatures
        lenovo_sigs = [b"LENOVO", b"LNVN", b"ThinkPad", b"IdeaPad", b"SDK0J40697"]
        if any(sig in data for sig in lenovo_sigs):
            return "LENOVO"

        # Check Asus signatures
        asus_sigs = [b"$ASUS$", b"ASUSTeK", b"ASUS_DMI", b"_SM_ASUS"]
        if any(sig in data for sig in asus_sigs):
            return "ASUS"

        # Check Acer signatures
        acer_sigs = [b"ACER", b"Acer", b"Aspire", b"Nitro 5", b"Predator", b"Swift", b"Spin"]
        if any(sig in data for sig in acer_sigs) and (b"$H2O" in data or b"Insyde" in data):
            return "ACER"

        # Secondary Insyde check often used by Acer
        if b"$H2O" in data and b"Acer" in data:
            return "ACER"

        return "UNKNOWN"

    @classmethod
    def scan_file(cls, file_path_or_bytes, brand: Optional[str] = None) -> Dict[str, Any]:
        """
        Inspect BIOS binary to detect brand and determine if password structures exist.
        Routes to dedicated brand engine in `unlock_engines/`.
        """
        if isinstance(file_path_or_bytes, (str, os.PathLike)):
            if not os.path.exists(file_path_or_bytes):
                return {
                    "success": False,
                    "detected": False,
                    "brand": "UNKNOWN",
                    "status": "FILE_NOT_FOUND",
                    "details": f"File does not exist: {file_path_or_bytes}"
                }
            with open(file_path_or_bytes, "rb") as f:
                data = f.read()
        else:
            data = bytes(file_path_or_bytes)

        detected_brand = brand.upper() if brand and brand.upper() not in ("UNKNOWN", "N/A", "") else cls.detect_brand(data)

        engine_cls = get_engine(detected_brand)
        result = engine_cls.detect(data)
        if "brand" not in result or result["brand"] == "UNKNOWN":
            result["brand"] = detected_brand
        return result

    @classmethod
    def remove_password(cls, data: bytes, brand: Optional[str] = None, detection_info: Optional[Dict[str, Any]] = None) -> Tuple[bytearray, str]:
        """
        Surgically removes detected password while strictly preserving DMI, Windows OEM keys,
        and Intel/AMD platform configurations. Routes to dedicated brand engine.
        Returns: (unlocked_bytearray, log_message)
        """
        if isinstance(brand, dict):
            detection_info = brand
            brand = detection_info.get("brand")

        if detection_info is None or not detection_info.get("detected"):
            detection_info = cls.scan_file(data, brand=brand)

        if not detection_info.get("detected"):
            raise ValueError(f"Cannot remove password: {detection_info.get('details', 'No password detected')}")

        detected_brand = detection_info.get("brand", brand or "UNKNOWN").upper()
        engine_cls = get_engine(detected_brand)
        return engine_cls.unlock(data, detection_info)

    # ── Backward Compatibility Hooks ──
    @classmethod
    def _detect_dell(cls, data: bytes) -> Dict[str, Any]:
        return DellUnlockEngine.detect(data)

    @classmethod
    def _detect_hp(cls, data: bytes) -> Dict[str, Any]:
        return HpUnlockEngine.detect(data)

    @classmethod
    def _detect_lenovo(cls, data: bytes) -> Dict[str, Any]:
        return LenovoUnlockEngine.detect(data)

    @classmethod
    def _detect_asus(cls, data: bytes) -> Dict[str, Any]:
        return AsusUnlockEngine.detect(data)

    @classmethod
    def _detect_acer(cls, data: bytes) -> Dict[str, Any]:
        return AcerUnlockEngine.detect(data)

    @classmethod
    def _detect_generic(cls, data: bytes) -> Dict[str, Any]:
        return GenericUnlockEngine.detect(data)
