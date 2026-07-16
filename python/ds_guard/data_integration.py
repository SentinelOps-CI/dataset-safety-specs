"""Compatibility shim — data integration re-exports from generated package."""

from ds_guard.data_integration import (
    ProofHashMetadata,
    create_proofhash_metadata,
    dataframe_to_rows,
    load_with_proofhash,
    rows_to_dataframe,
    safe_etl_transform_dataframe,
    save_with_proofhash,
    verify_proofhash_against_dataframe,
    verify_proofhash_metadata,
)

__all__ = [
    "ProofHashMetadata",
    "save_with_proofhash",
    "load_with_proofhash",
    "dataframe_to_rows",
    "rows_to_dataframe",
    "safe_etl_transform_dataframe",
    "create_proofhash_metadata",
    "verify_proofhash_metadata",
    "verify_proofhash_against_dataframe",
]
