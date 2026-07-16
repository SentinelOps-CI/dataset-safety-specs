"""Proofhash throughput load tests (slow marker)."""

from __future__ import annotations

import time

import pandas as pd
import pytest

from ds_guard.data_integration import (
    _hash_dataframe_rows,
    create_proofhash_metadata,
    verify_proofhash_metadata,
)


def _make_frame(n: int) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": range(n),
            "name": [f"user_{i}" for i in range(n)],
            "score": [float(i % 100) for i in range(n)],
        }
    )


@pytest.mark.slow
@pytest.mark.parametrize(
    "n_rows,min_rows_per_sec",
    [
        (10_000, 2_000),
        (100_000, 2_000),
    ],
)
def test_proofhash_throughput_floor(n_rows: int, min_rows_per_sec: int) -> None:
    df = _make_frame(n_rows)
    start = time.perf_counter()
    digest = _hash_dataframe_rows(df)
    elapsed = time.perf_counter() - start
    assert len(digest) == 64
    assert elapsed > 0
    rows_per_sec = n_rows / elapsed
    assert rows_per_sec >= min_rows_per_sec, (
        f"proofhash throughput {rows_per_sec:.0f} rows/s below floor "
        f"{min_rows_per_sec} for n={n_rows} (elapsed={elapsed:.3f}s)"
    )


@pytest.mark.slow
def test_create_proofhash_metadata_100k_roundtrip() -> None:
    df = _make_frame(100_000)
    meta = create_proofhash_metadata(df, transform_name="load_test", input_df=df)
    assert verify_proofhash_metadata(meta)
    assert meta.output_hash == _hash_dataframe_rows(df)
