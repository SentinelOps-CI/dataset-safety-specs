"""Lineage / proofhash integrity tests for extracted Python guards."""

from __future__ import annotations

import pandas as pd

from ds_guard.data_integration import (
    create_proofhash_metadata,
    verify_proofhash_metadata,
)
from ds_guard.runtime import (
    _canonical_data_digest,
    compute_proof_hash,
    hash_strings,
    lean_guarded,
)


def test_create_proofhash_uses_input_name_output():
    input_df = pd.DataFrame([{"name": "alice", "age": 30}])
    output_df = pd.DataFrame([{"name": "ALICE", "age": 30}])
    meta = create_proofhash_metadata(
        output_df,
        transform_name="uppercase_names",
        input_df=input_df,
    )
    assert meta.input_hash
    assert meta.output_hash
    assert meta.input_hash != meta.output_hash
    assert meta.proof_hash == compute_proof_hash(
        meta.input_hash, "uppercase_names", meta.output_hash
    )
    assert verify_proofhash_metadata(meta)


def test_tampered_proofhash_rejected():
    df = pd.DataFrame([{"name": "bob", "age": 40}])
    meta = create_proofhash_metadata(df, transform_name="noop", input_df=df)
    meta.proof_hash = "0" + meta.proof_hash[1:]
    assert not verify_proofhash_metadata(meta)


def test_tampered_dataframe_fails_content_bound_verify():
    from ds_guard.data_integration import verify_proofhash_against_dataframe

    df = pd.DataFrame([{"name": "bob", "age": 40}])
    meta = create_proofhash_metadata(df, transform_name="noop", input_df=df)
    assert verify_proofhash_against_dataframe(df, meta)
    tampered = pd.DataFrame([{"name": "eve", "age": 40}])
    assert not verify_proofhash_against_dataframe(tampered, meta)


def test_runtime_decorator_hashes_canonical_data_not_str_args():
    @lean_guarded(policy="compliance")
    def identity_df(df):
        return df.copy()

    df = pd.DataFrame([{"name": "carol", "age": 28}])
    result = identity_df(df)
    assert hasattr(result, "_proof_hash")
    data_digest = _canonical_data_digest(df)
    expected = compute_proof_hash(
        data_digest, "identity_df", _canonical_data_digest(result)
    )
    assert result._proof_hash == expected
    # Must not be a hash of str(args)
    bad = hash_strings([str((df,))])
    assert result._proof_hash != bad


def test_canonical_digest_string_list_matches_lean_hash_strings():
    data = ["a", "b"]
    assert _canonical_data_digest(data) == hash_strings(data)


def test_chunked_hash_matches_hash_strings_join():
    """Incremental hasher must match Lean-compatible hash_strings join."""
    import json

    from ds_guard.data_integration import _hash_dataframe_rows

    df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    lines = [
        json.dumps(row, sort_keys=True, default=str)
        for row in df.itertuples(index=False, name=None)
    ]
    assert _hash_dataframe_rows(df) == hash_strings(lines)
    assert _hash_dataframe_rows(df, chunk_size=1) == hash_strings(lines)
    assert len(_hash_dataframe_rows(pd.DataFrame())) == 64
