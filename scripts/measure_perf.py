#!/usr/bin/env python3
"""Per-op latency / throughput measurements for capability cost tracking.

Measures:
  - proofhash / dataframe row hashing
  - PHI/COPPA/GDPR local scan batches
  - optional shapesafe_verify wall time (skipped if lake unavailable)

Usage:
  python scripts/measure_perf.py
  python scripts/measure_perf.py --json-out artifacts/perf.json
  python scripts/measure_perf.py --hash-rows 20000 --scan-batches 200
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

_REPO = Path(__file__).resolve().parents[1]
_EXTRACTED = _REPO / "extracted" / "python"
if str(_EXTRACTED) not in sys.path:
    sys.path.insert(0, str(_EXTRACTED))

from ds_guard import Row, coppa_guard, gdpr_guard, phi_guard  # noqa: E402
from ds_guard.data_integration import _hash_dataframe_rows  # noqa: E402


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = (len(sorted_vals) - 1) * pct
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def _summarize(samples_ms: List[float]) -> Dict[str, float]:
    ordered = sorted(samples_ms)
    return {
        "n": float(len(ordered)),
        "mean_ms": statistics.fmean(ordered) if ordered else 0.0,
        "p50_ms": _percentile(ordered, 0.50),
        "p95_ms": _percentile(ordered, 0.95),
        "min_ms": ordered[0] if ordered else 0.0,
        "max_ms": ordered[-1] if ordered else 0.0,
    }


def measure_hash(n_rows: int, repeats: int) -> Dict[str, Any]:
    df = pd.DataFrame(
        {
            "id": range(n_rows),
            "name": [f"user_{i}" for i in range(n_rows)],
            "score": [float(i % 100) for i in range(n_rows)],
        }
    )
    samples: List[float] = []
    digest = ""
    for _ in range(repeats):
        start = time.perf_counter()
        digest = _hash_dataframe_rows(df)
        samples.append((time.perf_counter() - start) * 1000.0)
    mean_s = statistics.fmean(samples) / 1000.0 if samples else 0.0
    rows_per_sec = n_rows / mean_s if mean_s > 0 else 0.0
    return {
        "op": "hash_dataframe_rows",
        "n_rows": n_rows,
        "digest_len": len(digest),
        "rows_per_sec": rows_per_sec,
        "latency": _summarize(samples),
    }


def measure_scan(batch_size: int, batches: int) -> Dict[str, Any]:
    mix = [
        Row(phi=[], age=30, gdpr_special=[], custom_fields=[]),
        Row(phi=["123-45-6789"], age=30, gdpr_special=[], custom_fields=[]),
        Row(phi=[], age=10, gdpr_special=[], custom_fields=[]),
        Row(phi=[], age=30, gdpr_special=["health"], custom_fields=[]),
    ]
    rows = [mix[i % len(mix)] for i in range(batch_size)]
    samples: List[float] = []
    for _ in range(batches):
        start = time.perf_counter()
        for row in rows:
            _ = phi_guard(row)
            _ = coppa_guard(row)
            _ = gdpr_guard(row)
        samples.append((time.perf_counter() - start) * 1000.0)
    mean_s = statistics.fmean(samples) / 1000.0 if samples else 0.0
    batches_per_sec = 1.0 / mean_s if mean_s > 0 else 0.0
    rows_per_sec = (batch_size / mean_s) if mean_s > 0 else 0.0
    return {
        "op": "policy_scan_batch",
        "batch_size": batch_size,
        "batches": batches,
        "batches_per_sec": batches_per_sec,
        "rows_per_sec": rows_per_sec,
        "latency": _summarize(samples),
    }


def measure_shape(onnx_path: Path) -> Optional[Dict[str, Any]]:
    lake = shutil.which("lake")
    if lake is None or not onnx_path.is_file():
        return None
    start = time.perf_counter()
    proc = subprocess.run(
        [lake, "exe", "shapesafe_verify", str(onnx_path)],
        cwd=_REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return {
        "op": "shapesafe_verify",
        "model": str(onnx_path),
        "exit_code": proc.returncode,
        "latency_ms": elapsed_ms,
        "skipped": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hash-rows", type=int, default=20_000)
    parser.add_argument("--hash-repeats", type=int, default=3)
    parser.add_argument("--scan-batch-size", type=int, default=64)
    parser.add_argument("--scan-batches", type=int, default=200)
    parser.add_argument(
        "--onnx",
        type=Path,
        default=_REPO / "test_models" / "sound_gemm.onnx",
        help="ONNX path for optional shapesafe_verify timing",
    )
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument(
        "--min-hash-rows-per-sec",
        type=float,
        default=0.0,
        help="Optional floor (0 disables). Suggested local floor: 2000.",
    )
    parser.add_argument(
        "--min-scan-batches-per-sec",
        type=float,
        default=0.0,
        help="Optional floor (0 disables). Suggested local floor: 20.",
    )
    args = parser.parse_args()

    results: Dict[str, Any] = {
        "hash": measure_hash(args.hash_rows, args.hash_repeats),
        "scan": measure_scan(args.scan_batch_size, args.scan_batches),
    }
    shape = measure_shape(args.onnx)
    if shape is None:
        results["shape"] = {
            "op": "shapesafe_verify",
            "skipped": True,
            "reason": "lake or onnx fixture unavailable",
        }
    else:
        results["shape"] = shape

    print("=== measure_perf ===")
    print(
        f"hash: {results['hash']['rows_per_sec']:.0f} rows/s "
        f"(n={args.hash_rows}, p50={results['hash']['latency']['p50_ms']:.2f} ms)"
    )
    print(
        f"scan: {results['scan']['batches_per_sec']:.1f} batches/s "
        f"(batch={args.scan_batch_size}, p50={results['scan']['latency']['p50_ms']:.2f} ms)"
    )
    if results["shape"].get("skipped"):
        print(f"shape: SKIPPED ({results['shape'].get('reason')})")
    else:
        print(
            f"shape: {results['shape']['latency_ms']:.1f} ms "
            f"(exit={results['shape']['exit_code']}, model={results['shape']['model']})"
        )

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.json_out}")

    failures: List[str] = []
    if args.min_hash_rows_per_sec > 0:
        got = results["hash"]["rows_per_sec"]
        if got < args.min_hash_rows_per_sec:
            failures.append(
                f"hash throughput {got:.0f} < floor {args.min_hash_rows_per_sec}"
            )
    if args.min_scan_batches_per_sec > 0:
        got = results["scan"]["batches_per_sec"]
        if got < args.min_scan_batches_per_sec:
            failures.append(
                f"scan throughput {got:.1f} < floor {args.min_scan_batches_per_sec}"
            )
    if failures:
        for msg in failures:
            print(f"FAIL: {msg}", file=sys.stderr)
        return 1
    print("PASS: measure_perf completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
