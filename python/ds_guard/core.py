"""
Core guard primitives and decorators.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import wraps
from typing import Callable, List, Optional


@dataclass
class Row:
    """Row representation with tagged fields for safety checking."""

    phi: List[str]
    age: Optional[int]
    gdpr_special: List[str]
    custom_fields: List[tuple[str, str]]


def contains_phi(text: str) -> bool:
    """Check if text contains PHI patterns."""
    phi_patterns = [
        "SSN",
        "social security",
        "medical record",
        "health plan",
        "patient",
        "diagnosis",
        "treatment",
        "prescription",
    ]
    return any(pattern in text for pattern in phi_patterns)


def phi_guard(row: Row) -> bool:
    return any(contains_phi(field) for field in row.phi)


def coppa_guard(row: Row) -> bool:
    return row.age is not None and row.age < 13


def gdpr_guard(row: Row) -> bool:
    return len(row.gdpr_special) > 0


def lean_guarded(
    guard_func: Optional[Callable[[Row], bool]] = None, policy: str = "compliance"
) -> Callable:
    """
    Decorator for attaching Lean-verified guards to ETL functions.
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            dataset = args[0] if args else kwargs.get("dataset", [])
            if isinstance(dataset, list):
                for i, row_data in enumerate(dataset):
                    if isinstance(row_data, dict):
                        row = Row(
                            phi=row_data.get("phi", []),
                            age=row_data.get("age"),
                            gdpr_special=row_data.get("gdpr_special", []),
                            custom_fields=row_data.get("custom_fields", []),
                        )
                    else:
                        row = row_data

                    if guard_func is not None:
                        if guard_func(row):
                            raise ValueError(f"Guard violation in row {i}")
                    elif policy == "phi":
                        if phi_guard(row):
                            raise ValueError(f"PHI detected in row {i}")
                    elif policy == "coppa":
                        if coppa_guard(row):
                            raise ValueError(f"COPPA violation in row {i}")
                    elif policy == "gdpr":
                        if gdpr_guard(row):
                            raise ValueError(f"GDPR special category in row {i}")
                    else:
                        if phi_guard(row) or coppa_guard(row) or gdpr_guard(row):
                            raise ValueError(f"Compliance violation in row {i}")

            result = func(*args, **kwargs)
            proof_hash = hashlib.sha256(
                json.dumps({"func": func.__name__, "args": str(args)}, sort_keys=True).encode()
            ).hexdigest()
            if hasattr(result, "__dict__"):
                result._proof_hash = proof_hash
                result._guard_policy = policy
            return result

        return wrapper

    return decorator

