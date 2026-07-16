#!/usr/bin/env python3
"""Soak / load harness for ds_guard scan paths.

Runs repeated PHI/COPPA/GDPR scans for a wall-clock duration and reports
throughput plus correctness invariants (known-good and known-bad fixtures).

Usage:
  python scripts/soak_scan.py --seconds 30 --batch-size 64
  python scripts/soak_scan.py --seconds 120 --via-http --base-url http://127.0.0.1:8080
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REPO = Path(__file__).resolve().parents[1]
_EXTRACTED = _REPO / "extracted" / "python"
if str(_EXTRACTED) not in sys.path:
    sys.path.insert(0, str(_EXTRACTED))
_PYTHON = _REPO / "python"
if str(_PYTHON) not in sys.path:
    sys.path.insert(0, str(_PYTHON))

from ds_guard import Row, coppa_guard, gdpr_guard, phi_guard  # noqa: E402


CLEAN = Row(phi=[], age=30, gdpr_special=[], custom_fields=[])
PHI = Row(phi=["123-45-6789"], age=30, gdpr_special=[], custom_fields=[])
MINOR = Row(phi=[], age=10, gdpr_special=[], custom_fields=[])
GDPR = Row(phi=[], age=30, gdpr_special=["health"], custom_fields=[])


def _scan_local(rows: List[Row]) -> Dict[str, Any]:
    violations = []
    for idx, row in enumerate(rows):
        hits = []
        if phi_guard(row):
            hits.append("phi")
        if coppa_guard(row):
            hits.append("coppa")
        if gdpr_guard(row):
            hits.append("gdpr")
        if hits:
            violations.append({"index": idx, "types": hits})
    return {"safe": len(violations) == 0, "violations": violations, "rows": len(rows)}


def _scan_http(base_url: str, rows: List[Row], api_key: Optional[str]) -> Dict[str, Any]:
    payload = {
        "rows": [
            {
                "phi": list(r.phi),
                "age": r.age,
                "gdpr_special": list(r.gdpr_special),
            }
            for r in rows
        ]
    }
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["X-API-Key"] = api_key
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/scan", data=data, headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            body = json.loads(resp.read().decode("utf-8"))
            return {"status": resp.status, **body}
    except urllib.error.HTTPError as err:
        body = json.loads(err.read().decode("utf-8") or "{}")
        return {"status": err.code, **body}


def _batch(size: int) -> Tuple[List[Row], bool]:
    """Return a mixed batch and whether it must be unsafe."""
    pattern = [CLEAN, PHI, CLEAN, MINOR, CLEAN, GDPR]
    rows = [pattern[i % len(pattern)] for i in range(size)]
    unsafe = any(
        phi_guard(r) or coppa_guard(r) or gdpr_guard(r) for r in rows
    )
    return rows, unsafe


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=30.0)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--via-http", action="store_true")
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--api-key", default=None)
    parser.add_argument(
        "--min-batches-per-sec",
        type=float,
        default=5.0,
        help="Fail if sustained batch throughput is below this floor",
    )
    args = parser.parse_args()

    latencies: List[float] = []
    batches = 0
    rows_total = 0
    errors = 0
    deadline = time.perf_counter() + args.seconds

    # Correctness probes once up front
    clean_res = _scan_local([CLEAN])
    phi_res = _scan_local([PHI])
    if not clean_res["safe"] or phi_res["safe"]:
        print("FAIL: local correctness probe failed", file=sys.stderr)
        return 1

    while time.perf_counter() < deadline:
        rows, expect_unsafe = _batch(args.batch_size)
        t0 = time.perf_counter()
        try:
            if args.via_http:
                result = _scan_http(args.base_url, rows, args.api_key)
                ok = (not expect_unsafe and result.get("safe") is True) or (
                    expect_unsafe and result.get("safe") is False
                )
                if not ok:
                    errors += 1
            else:
                result = _scan_local(rows)
                if result["safe"] == expect_unsafe:
                    errors += 1
        except Exception as exc:  # noqa: BLE001
            print(f"error: {exc}", file=sys.stderr)
            errors += 1
        elapsed = time.perf_counter() - t0
        latencies.append(elapsed)
        batches += 1
        rows_total += args.batch_size

    wall = max(sum(latencies), 1e-9)
    bps = batches / wall
    rps = rows_total / wall
    p50 = statistics.median(latencies) if latencies else 0.0
    p95 = (
        statistics.quantiles(latencies, n=20)[18]
        if len(latencies) >= 20
        else max(latencies or [0.0])
    )

    report = {
        "batches": batches,
        "rows_total": rows_total,
        "errors": errors,
        "batches_per_sec": round(bps, 2),
        "rows_per_sec": round(rps, 2),
        "latency_p50_ms": round(p50 * 1000, 2),
        "latency_p95_ms": round(p95 * 1000, 2),
        "min_batches_per_sec": args.min_batches_per_sec,
        "via_http": args.via_http,
    }
    print(json.dumps(report, indent=2))

    if errors:
        print(f"FAIL: {errors} correctness errors during soak", file=sys.stderr)
        return 1
    if bps < args.min_batches_per_sec:
        print(
            f"FAIL: throughput {bps:.2f} batches/s below floor "
            f"{args.min_batches_per_sec}",
            file=sys.stderr,
        )
        return 1
    print("PASS: soak completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
