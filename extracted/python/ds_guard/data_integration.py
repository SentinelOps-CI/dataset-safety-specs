"""
Data Integration Module

Handles Parquet/CSV file operations with proofhash metadata for lineage tracking.
Proof hashes align with Lean `Lineage.compute_proof_hash` /
`Hash.hash_strings` on shared string vectors.
"""

import hashlib
import json
import secrets
from pathlib import Path
from typing import Any, Dict, List, Optional, Union, cast

import pandas as pd

from .core import coppa_guard, gdpr_guard, phi_guard
from .runtime import compute_proof_hash, hash_strings, lean_guarded
from .types import Row

GDPR_COLUMN_TO_CATEGORY: Dict[str, str] = {
    "gdpr_health": "health",
    "gdpr_genetic": "genetic",
    "gdpr_biometric": "biometric",
    "gdpr_racial_ethnic": "racial_ethnic",
    "gdpr_political": "political",
    "gdpr_religious": "religious",
    "gdpr_philosophical": "philosophical",
    "gdpr_trade_union": "trade_union",
    "gdpr_sex_life": "sex_life",
    "gdpr_sexual_orientation": "sexual_orientation",
    "gdpr_criminal": "criminal",
}


class ProofHashMetadata:
    """Metadata container for proof hashes and lineage information."""

    def __init__(
        self,
        proof_hash: str,
        guard_policy: str,
        transform_name: str,
        audit_entries: Optional[List[Dict[str, Any]]] = None,
        input_hash: str = "",
        output_hash: str = "",
    ):
        self.proof_hash = proof_hash
        self.guard_policy = guard_policy
        self.transform_name = transform_name
        self.timestamp = pd.Timestamp.now().isoformat()
        self.audit_entries = audit_entries or []
        self.input_hash = input_hash
        self.output_hash = output_hash

    def to_dict(self) -> Dict[str, Any]:
        return {
            "proof_hash": self.proof_hash,
            "guard_policy": self.guard_policy,
            "transform_name": self.transform_name,
            "timestamp": self.timestamp,
            "audit_entries": self.audit_entries,
            "input_hash": self.input_hash,
            "output_hash": self.output_hash,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProofHashMetadata":
        metadata = cls(
            data["proof_hash"],
            data["guard_policy"],
            data["transform_name"],
            data.get("audit_entries", []),
            input_hash=data.get("input_hash", ""),
            output_hash=data.get("output_hash", ""),
        )
        metadata.timestamp = data.get("timestamp", "")
        return metadata


def _hash_dataframe_rows(df: pd.DataFrame, chunk_size: int = 32768) -> str:
    """
    SHA-256 over canonical row JSON lines (Lean-compatible join).

    Uses chunked NumPy iteration and incremental hashing to avoid building a
    giant intermediate string list for large frames. Default chunk_size is
    larger to cut Python loop overhead on wide ETL frames.
    """
    n = len(df)
    if n == 0:
        return hash_strings([])

    hasher = hashlib.sha256()
    sep = b""
    dumps = json.dumps
    encode = str.encode
    # to_numpy avoids per-row Series overhead; object dtype preserves values.
    values = df.to_numpy(dtype=object, copy=False)
    if values.ndim == 1:
        values = values.reshape(-1, 1)
    for start in range(0, n, chunk_size):
        batch = values[start : start + chunk_size]
        for row in batch:
            # tuple(...) matches historical canonicalization; json encodes
            # tuples as arrays (same bytes as list).
            line = dumps(tuple(row), sort_keys=True, default=str)
            hasher.update(sep)
            hasher.update(encode(line, "utf-8"))
            sep = b"\n"
    return hasher.hexdigest()


def save_with_proofhash(
    df: pd.DataFrame, filepath: Union[str, Path], metadata: ProofHashMetadata, **kwargs
) -> None:
    filepath = Path(filepath)
    if filepath.suffix.lower() == ".parquet":
        df.to_parquet(filepath, **kwargs)
    elif filepath.suffix.lower() == ".csv":
        kwargs.setdefault("index", False)
        df.to_csv(filepath, **kwargs)
    else:
        raise ValueError(f"Unsupported file format: {filepath.suffix}")

    metadata_path = filepath.with_suffix(filepath.suffix + ".proofhash")
    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(metadata.to_dict(), f, indent=2)


def load_with_proofhash(
    filepath: Union[str, Path],
) -> tuple[pd.DataFrame, Optional[ProofHashMetadata]]:
    filepath = Path(filepath)
    if filepath.suffix.lower() == ".parquet":
        df = pd.read_parquet(filepath)
    elif filepath.suffix.lower() == ".csv":
        df = pd.read_csv(filepath)
    else:
        raise ValueError(f"Unsupported file format: {filepath.suffix}")

    metadata_path = filepath.with_suffix(filepath.suffix + ".proofhash")
    metadata = None
    if metadata_path.exists():
        with open(metadata_path, "r", encoding="utf-8") as f:
            metadata_data = json.load(f)
            metadata = ProofHashMetadata.from_dict(metadata_data)

    return df, metadata


def _gdpr_category_for_column(col: str) -> Optional[str]:
    lower = col.lower()
    if lower in GDPR_COLUMN_TO_CATEGORY:
        return GDPR_COLUMN_TO_CATEGORY[lower]
    if lower.startswith("gdpr_"):
        return lower.replace("gdpr_", "", 1)
    return None


def dataframe_to_rows(df: pd.DataFrame) -> List[Row]:
    phi_cols = [col for col in df.columns if "phi" in col.lower()]
    gdpr_cols = [col for col in df.columns if "gdpr" in col.lower()]
    custom_cols = [
        col
        for col in df.columns
        if col != "age" and "phi" not in col.lower() and "gdpr" not in col.lower()
    ]

    phi_values = (
        df[phi_cols].where(pd.notna(df[phi_cols]), None).values.tolist()
        if phi_cols
        else []
    )
    gdpr_values = (
        df[gdpr_cols].where(pd.notna(df[gdpr_cols]), None).values.tolist()
        if gdpr_cols
        else []
    )
    custom_values = (
        df[custom_cols].where(pd.notna(df[custom_cols]), None).values.tolist()
        if custom_cols
        else []
    )
    ages = (
        df["age"].where(pd.notna(df["age"]), None).tolist()
        if "age" in df.columns
        else []
    )

    rows: List[Row] = []
    for idx in range(len(df)):
        phi_fields = [
            str(v) for v in (phi_values[idx] if phi_cols else []) if v is not None
        ]
        gdpr_fields: List[str] = []
        if gdpr_cols:
            for col_idx, col_name in enumerate(gdpr_cols):
                value = gdpr_values[idx][col_idx]
                if value is not None:
                    category = _gdpr_category_for_column(col_name)
                    if category:
                        gdpr_fields.append(category)
        custom_fields = [
            (custom_cols[col_idx], str(value))
            for col_idx, value in enumerate(custom_values[idx] if custom_cols else [])
            if value is not None
        ]
        age_value = ages[idx] if ages else None
        age = int(age_value) if age_value is not None else None

        rows.append(
            Row(
                phi=phi_fields,
                age=age,
                gdpr_special=gdpr_fields,
                custom_fields=custom_fields,
            )
        )

    return rows


def rows_to_dataframe(rows: List[Row]) -> pd.DataFrame:
    data = []
    for row in rows:
        row_dict: Dict[str, Any] = {}
        for i, phi_field in enumerate(row.phi):
            row_dict[f"phi_{i}"] = phi_field
        if row.age is not None:
            row_dict["age"] = row.age
        for i, gdpr_field in enumerate(row.gdpr_special):
            row_dict[f"gdpr_{i}"] = gdpr_field
        for key, value in row.custom_fields:
            row_dict[key] = value
        data.append(row_dict)
    return pd.DataFrame(data)


def _filter_compliant_rows(df: pd.DataFrame) -> pd.DataFrame:
    rows = dataframe_to_rows(df)
    keep_indices = [
        idx
        for idx, row in enumerate(rows)
        if not (phi_guard(row) or coppa_guard(row) or gdpr_guard(row))
    ]
    return cast(pd.DataFrame, df.iloc[keep_indices].reset_index(drop=True))


@lean_guarded(policy="compliance")
def safe_etl_transform_dataframe(
    df: pd.DataFrame, transform_name: str, **kwargs
) -> pd.DataFrame:
    filtered = _filter_compliant_rows(df)
    if transform_name == "uppercase_names" and "name" in filtered.columns:
        filtered = filtered.copy()
        filtered["name"] = filtered["name"].astype(str).str.upper()
    elif transform_name == "drop_duplicates":
        filtered = filtered.drop_duplicates().reset_index(drop=True)
    return filtered


def create_proofhash_metadata(
    df: pd.DataFrame,
    transform_name: str,
    guard_policy: str = "compliance",
    input_hash: Optional[str] = None,
    input_df: Optional[pd.DataFrame] = None,
) -> ProofHashMetadata:
    """
    Create lineage metadata with
    `proof_hash = hash_strings([input_hash, transform_name, output_hash])`.
    """
    output_hash = _hash_dataframe_rows(df)
    if input_hash is None:
        if input_df is not None:
            input_hash = _hash_dataframe_rows(input_df)
        else:
            input_hash = output_hash

    proof_hash = compute_proof_hash(input_hash, transform_name, output_hash)

    audit_entries = [
        {
            "event": "proofhash_created",
            "transform_name": transform_name,
            "guard_policy": guard_policy,
            "input_hash": input_hash,
            "output_hash": output_hash,
            "row_count": len(df),
        }
    ]

    return ProofHashMetadata(
        proof_hash,
        guard_policy,
        transform_name,
        audit_entries,
        input_hash=input_hash,
        output_hash=output_hash,
    )


def _consteq(a: str, b: str) -> bool:
    """Constant-time equality that never raises on length mismatch."""
    if len(a) != len(b):
        secrets.compare_digest(b, b)
        return False
    return secrets.compare_digest(a, b)


def verify_proofhash_metadata(metadata: ProofHashMetadata) -> bool:
    """Recompute proof_hash and require equality (tamper check on formula fields)."""
    if (
        not metadata.transform_name
        or not metadata.input_hash
        or not metadata.output_hash
    ):
        return False
    expected = compute_proof_hash(
        metadata.input_hash, metadata.transform_name, metadata.output_hash
    )
    return _consteq(metadata.proof_hash, expected)


def verify_proofhash_against_dataframe(
    df: pd.DataFrame, metadata: ProofHashMetadata
) -> bool:
    """Fail closed if metadata formula is wrong OR output_hash ≠ current frame digest."""
    if not verify_proofhash_metadata(metadata):
        return False
    actual_output = _hash_dataframe_rows(df)
    return _consteq(metadata.output_hash, actual_output)


# Re-export for callers / tests
__all__ = [
    "ProofHashMetadata",
    "hash_strings",
    "compute_proof_hash",
    "save_with_proofhash",
    "load_with_proofhash",
    "dataframe_to_rows",
    "rows_to_dataframe",
    "safe_etl_transform_dataframe",
    "create_proofhash_metadata",
    "verify_proofhash_metadata",
    "verify_proofhash_against_dataframe",
]
