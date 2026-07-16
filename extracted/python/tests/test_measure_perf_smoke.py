"""Smoke checks for scripts/measure_perf.py (fast; no slow floors)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "measure_perf.py"


def _load_measure_perf():
    spec = importlib.util.spec_from_file_location("measure_perf", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["measure_perf"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.unit
def test_measure_perf_hash_smoke() -> None:
    mod = _load_measure_perf()
    result = mod.measure_hash(n_rows=500, repeats=1)
    assert result["digest_len"] == 64
    assert result["rows_per_sec"] > 0


@pytest.mark.unit
def test_measure_perf_scan_smoke() -> None:
    mod = _load_measure_perf()
    result = mod.measure_scan(batch_size=16, batches=5)
    assert result["batches_per_sec"] > 0
    assert result["latency"]["n"] == 5.0
