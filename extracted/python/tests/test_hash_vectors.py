"""Shared Lean/Python SHA-256 hash_strings test vectors.

These are implementation conformance checks against hashlib.sha256,
not a FIPS proof of SHA-256.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ds_guard.runtime import compute_proof_hash, hash_strings

# Keep in sync with Hash.shared_hash_vectors in src/DatasetSafetySpecs/Hash.lean
SHARED_HASH_VECTORS = [
    {
        "label": "empty_list",
        "input": [],
        "expected": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    },
    {
        "label": "empty_string",
        "input": [""],
        "expected": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    },
    {
        "label": "single_a",
        "input": ["a"],
        "expected": "ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb",
    },
    {
        "label": "abc",
        "input": ["abc"],
        "expected": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    },
    {
        "label": "two_lines_a_b",
        "input": ["a", "b"],
        "expected": "7e18f737311b2dc3b2f269dd78396b0351f14fb66efa879f768cb23181883c78",
    },
    {
        "label": "proof_components",
        "input": ["inh", "filter", "outh"],
        "expected": "d5031d67e5443bb85d7c10110fd1d6b489e4d2855e2ce944f1380130aee892c5",
    },
]

FIXTURE_PATH = (
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "hash_vectors.json"
)


@pytest.mark.parametrize("vector", SHARED_HASH_VECTORS, ids=lambda v: v["label"])
def test_hash_strings_shared_vectors(vector):
    assert hash_strings(vector["input"]) == vector["expected"]


def test_compute_proof_hash_matches_vector():
    expected = "d5031d67e5443bb85d7c10110fd1d6b489e4d2855e2ce944f1380130aee892c5"
    assert compute_proof_hash("inh", "filter", "outh") == expected


def test_fixture_file_matches_embedded_vectors():
    if not FIXTURE_PATH.exists():
        pytest.skip("hash_vectors.json fixture not present")
    with open(FIXTURE_PATH, encoding="utf-8") as f:
        fixture = json.load(f)
    assert fixture["vectors"] == SHARED_HASH_VECTORS
