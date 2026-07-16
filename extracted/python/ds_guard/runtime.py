"""Runtime helpers for attaching Lean-verified guards to ETL functions."""

from __future__ import annotations

import hashlib
import json
from functools import wraps
from typing import Any, Callable, List, Optional, Sequence

from .core import coppa_guard, gdpr_guard, phi_guard
from .types import Row


def hash_strings(parts: Sequence[str]) -> str:
    """Match Lean `Hash.hash_strings`: SHA-256 of parts joined by newline."""
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def compute_proof_hash(input_hash: str, transform_name: str, output_hash: str) -> str:
    """Match Lean `Lineage.compute_proof_hash`."""
    return hash_strings([input_hash, transform_name, output_hash])


def _row_to_canonical(row: Any) -> Any:
    if isinstance(row, Row):
        return {
            "phi": list(row.phi),
            "age": row.age,
            "gdpr_special": list(row.gdpr_special),
            "custom_fields": list(row.custom_fields),
        }
    if isinstance(row, dict):
        return row
    return row


def _canonical_data_digest(data: Any) -> str:
    """
    Hash canonical row/data payloads (not `str(args)`).

    - list[str]: Lean-compatible `hash_strings`
    - list[Row|dict]: sorted JSON per row, then `hash_strings`
    - DataFrame-like: sorted JSON per row tuple
    - other: stable JSON dump
    """
    if data is None:
        return hash_strings([])

    # pandas DataFrame without importing pandas at module load
    if hasattr(data, "itertuples") and hasattr(data, "columns"):
        lines: List[str] = []
        for row in data.itertuples(index=False, name=None):
            lines.append(json.dumps(row, sort_keys=True, default=str))
        return hash_strings(lines)

    if isinstance(data, list):
        if not data:
            return hash_strings([])
        if all(isinstance(x, str) for x in data):
            return hash_strings(data)
        lines = [
            json.dumps(_row_to_canonical(x), sort_keys=True, default=str) for x in data
        ]
        return hash_strings(lines)

    return hashlib.sha256(
        json.dumps(data, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()


def _extract_data_payload(args: tuple, kwargs: dict) -> Any:
    if args:
        return args[0]
    for key in ("df", "dataset", "data", "rows"):
        if key in kwargs:
            return kwargs[key]
    return None


def lean_guarded(
    guard_func: Optional[Callable[[Row], bool]] = None, policy: str = "compliance"
) -> Callable:
    """Decorator for attaching Lean-verified guards to ETL functions."""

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

            input_payload = _extract_data_payload(args, kwargs)
            input_hash = _canonical_data_digest(input_payload)
            result = func(*args, **kwargs)
            output_payload = result if result is not None else input_payload
            output_hash = _canonical_data_digest(output_payload)
            proof_hash = compute_proof_hash(input_hash, func.__name__, output_hash)
            if hasattr(result, "__dict__") or hasattr(result, "__setattr__"):
                try:
                    result._proof_hash = proof_hash
                    result._guard_policy = policy
                    result._input_hash = input_hash
                    result._output_hash = output_hash
                except (AttributeError, TypeError):
                    pass
            return result

        return wrapper

    return decorator
