"""
Dataset Safety Guards - Python Library

Auto-generated guards from Lean predicates for dataset safety verification.
"""

from . import data_integration
from .core import Row, coppa_guard, gdpr_guard, lean_guarded, phi_guard


# Example usage
@lean_guarded(policy="compliance")
def safe_etl_transform(dataset: list[Row]) -> list[Row]:
    """Example ETL transform with safety guards."""
    # Transform logic here
    return [row for row in dataset if row.age is None or row.age >= 18]


# Export main functions
__all__ = [
    "Row",
    "phi_guard",
    "coppa_guard",
    "gdpr_guard",
    "lean_guarded",
    "safe_etl_transform",
    # Data integration exports
    "ProofHashMetadata",
    "save_with_proofhash",
    "load_with_proofhash",
    "dataframe_to_rows",
    "rows_to_dataframe",
    "safe_etl_transform_dataframe",
    "create_proofhash_metadata",
]

# Re-export data integration components
ProofHashMetadata = data_integration.ProofHashMetadata
save_with_proofhash = data_integration.save_with_proofhash
load_with_proofhash = data_integration.load_with_proofhash
dataframe_to_rows = data_integration.dataframe_to_rows
rows_to_dataframe = data_integration.rows_to_dataframe
safe_etl_transform_dataframe = data_integration.safe_etl_transform_dataframe
create_proofhash_metadata = data_integration.create_proofhash_metadata
