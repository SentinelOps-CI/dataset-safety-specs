#!/usr/bin/env bash
# Local quality gate: extract drift, pytest, cargo test, Lean test_suite.
# On Windows, Lean executables should run under WSL/Linux when available.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "==> Guard extraction drift gate"
lake exe extract_guard
git diff --exit-code extracted/

echo "==> Python install + behavioral pytest"
python -m pip install --upgrade pip -q
pip install -r requirements.txt -q
pip install -e . -q
python -m pytest python/ extracted/python/tests -m "not slow" \
  --ignore=python/regression_tests.py -v --tb=short

echo "==> Extracted Python lint"
black --check extracted/python/
flake8 extracted/python/ --max-line-length=88 --extend-ignore=E203,W503
mypy extracted/python/ds_guard --ignore-missing-imports

echo "==> Rust guards"
(
  cd extracted/rust
  cargo test
)

echo "==> Lean test_suite"
run_lean_tests() {
  lake exe test_suite
  lake exe lineage_regression_test
}

if command -v wsl >/dev/null 2>&1; then
  WIN_ROOT="$(cd "$ROOT" && pwd -W 2>/dev/null || pwd)"
  if wsl test -f /proc/version 2>/dev/null; then
    wsl bash -lc "cd \"$(wsl wslpath -u "$WIN_ROOT" 2>/dev/null || echo "$ROOT")\" && lake exe test_suite && lake exe lineage_regression_test"
  else
    run_lean_tests
  fi
else
  run_lean_tests
fi

echo "==> Semantic proof gate"
python scripts/semantic_proof_gate.py

echo "All dev checks passed."
