"""Dataset Safety Guards - generated from Lean Policy predicates."""



from .types import Row

from .core import contains_phi, phi_guard, coppa_guard, gdpr_guard

from .runtime import lean_guarded

from . import data_integration



safe_etl_transform = data_integration.safe_etl_transform_dataframe



__all__ = [

    "Row",

    "contains_phi",

    "phi_guard", "coppa_guard", "gdpr_guard",

    "lean_guarded",

    "safe_etl_transform",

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



ProofHashMetadata = data_integration.ProofHashMetadata

save_with_proofhash = data_integration.save_with_proofhash

load_with_proofhash = data_integration.load_with_proofhash

dataframe_to_rows = data_integration.dataframe_to_rows

rows_to_dataframe = data_integration.rows_to_dataframe

safe_etl_transform_dataframe = data_integration.safe_etl_transform_dataframe

create_proofhash_metadata = data_integration.create_proofhash_metadata

verify_proofhash_metadata = data_integration.verify_proofhash_metadata

verify_proofhash_against_dataframe = data_integration.verify_proofhash_against_dataframe