"""
unlock_engines/base.py
======================
Abstract Base Class for Brand-Specific BIOS Password Detection and Surgical Unlock Engines.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Tuple


class BaseUnlockEngine(ABC):
    """Abstract interface that all brand-specific unlock engines must implement."""

    BRAND_NAME = "UNKNOWN"

    @classmethod
    @abstractmethod
    def detect(cls, data: bytes) -> Dict[str, Any]:
        """
        Analyze BIOS binary data to determine if an active password exists for this brand.
        Returns structured dictionary with detection information.
        """
        pass

    @classmethod
    @abstractmethod
    def unlock(cls, data: bytes, detection_info: Dict[str, Any]) -> Tuple[bytearray, str]:
        """
        Surgically remove or deactivate password while strictly preserving DMI,
        Windows Keys, and critical CPU/platform configuration tables.
        Returns: (unlocked_data_bytearray, log_message_str)
        """
        pass
