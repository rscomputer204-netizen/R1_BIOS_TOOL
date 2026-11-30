"""
unlock_engines package
======================
Modular brand-specific BIOS password unlock engines.
"""

from typing import Type
from unlock_engines.base import BaseUnlockEngine
from unlock_engines.dell import DellUnlockEngine
from unlock_engines.hp import HpUnlockEngine
from unlock_engines.lenovo import LenovoUnlockEngine
from unlock_engines.asus import AsusUnlockEngine
from unlock_engines.acer import AcerUnlockEngine
from unlock_engines.generic import GenericUnlockEngine

ENGINES = {
    "DELL": DellUnlockEngine,
    "HP": HpUnlockEngine,
    "LENOVO": LenovoUnlockEngine,
    "ASUS": AsusUnlockEngine,
    "ACER": AcerUnlockEngine,
    "GENERIC": GenericUnlockEngine,
}


def get_engine(brand: str) -> Type[BaseUnlockEngine]:
    """Retrieve dedicated engine class for given brand name."""
    normalized = (brand or "").upper().strip()
    return ENGINES.get(normalized, GenericUnlockEngine)
