"""PHI corpus regression, precision/recall gates, and cross-language parity."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ds_guard import contains_phi

REPO_ROOT = Path(__file__).resolve().parents[3]
CORPUS_PATH = REPO_ROOT / "tests" / "fixtures" / "phi_corpus.json"
RUST_DIR = REPO_ROOT / "extracted" / "rust"

POSITIVE_RECALL_MIN = 0.95
NEGATIVE_PRECISION_MIN = 0.90


@pytest.fixture
def phi_corpus() -> dict:
    with open(CORPUS_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def _recall(cases: list[dict]) -> float:
    if not cases:
        return 1.0
    hits = sum(1 for case in cases if contains_phi(case["text"]))
    return hits / len(cases)


def _precision_negatives(cases: list[dict]) -> float:
    if not cases:
        return 1.0
    true_neg = sum(1 for case in cases if not contains_phi(case["text"]))
    return true_neg / len(cases)


@pytest.mark.unit
def test_phi_corpus_size(phi_corpus: dict) -> None:
    total = (
        len(phi_corpus["positive"])
        + len(phi_corpus["negative"])
        + len(phi_corpus["obfuscated"])
    )
    assert total >= 200, f"Expected >=200 corpus cases, got {total}"


@pytest.mark.unit
def test_phi_corpus_positive_recall(phi_corpus: dict) -> None:
    positive = phi_corpus["positive"] + phi_corpus["obfuscated"]
    recall = _recall(positive)
    missed = [c for c in positive if not contains_phi(c["text"])]
    assert (
        recall >= POSITIVE_RECALL_MIN
    ), f"Recall {recall:.3f} below {POSITIVE_RECALL_MIN}; missed={missed[:5]}"


@pytest.mark.unit
def test_phi_corpus_negative_precision(phi_corpus: dict) -> None:
    precision = _precision_negatives(phi_corpus["negative"])
    false_pos = [c for c in phi_corpus["negative"] if contains_phi(c["text"])]
    assert precision >= NEGATIVE_PRECISION_MIN, (
        f"Negative precision {precision:.3f} below {NEGATIVE_PRECISION_MIN}; "
        f"false_pos={false_pos[:5]}"
    )


@pytest.mark.unit
def test_phi_corpus_obfuscated_ssn(phi_corpus: dict) -> None:
    obfuscated = [c for c in phi_corpus["obfuscated"] if "ssn" in c["label"]]
    assert obfuscated, "expected obfuscated SSN cases"
    assert all(contains_phi(c["text"]) for c in obfuscated)


@pytest.mark.unit
def test_phi_adversarial_obfuscation_detected(phi_corpus: dict) -> None:
    """RISK-002: known adversarial spellings still caught by current predicates."""
    labels = {
        "ssn_tab_sep",
        "ssn_equals",
        "ssn_hash_sep",
        "mrn_no_sep",
        "nhs_assignment",
        "diagnosis_upper",
    }
    cases = [c for c in phi_corpus["obfuscated"] if c["label"] in labels]
    assert len(cases) == len(labels), f"missing adversarial fixtures: {labels - {c['label'] for c in cases}}"
    missed = [c["label"] for c in cases if not contains_phi(c["text"])]
    assert not missed, f"adversarial misses: {missed}"


@pytest.mark.unit
def test_phi_false_positive_traps(phi_corpus: dict) -> None:
    traps = [
        c
        for c in phi_corpus["negative"]
        if c["label"]
        in {
            "isbn_lookalike",
            "sku_hyphenated",
            "bad_ssn_shape",
            "mr_too_short",
            "social_club",
        }
    ]
    assert len(traps) >= 5
    false_pos = [c["label"] for c in traps if contains_phi(c["text"])]
    assert not false_pos, f"false positives on traps: {false_pos}"


@pytest.mark.unit
def test_phi_corpus_rust_parity(phi_corpus: dict) -> None:
    if sys.platform == "win32":
        pytest.skip("Rust parity test runs in guards-ci on Linux/macOS")
    result = subprocess.run(
        ["cargo", "test", "phi_corpus_parity", "--", "--nocapture"],
        cwd=RUST_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.unit
def test_phi_corpus_lean_parity() -> None:
    if sys.platform == "win32":
        pytest.skip("Lean phi_corpus_test runs in CI via lake/WSL")
    result = subprocess.run(
        ["lake", "exe", "phi_corpus_test"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
