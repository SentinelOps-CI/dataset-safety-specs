"""Compatibility shim — canonical guards live in extracted/python/ds_guard."""

from ds_guard.types import Row
from ds_guard.core import contains_phi, coppa_guard, gdpr_guard, phi_guard
from ds_guard.runtime import lean_guarded

__all__ = [
    "Row",
    "contains_phi",
    "phi_guard",
    "coppa_guard",
    "gdpr_guard",
    "lean_guarded",
]
