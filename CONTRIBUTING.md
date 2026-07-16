# Contributing to Dataset Safety Specifications

Thank you for your interest in contributing. This document is the developer contract for the Lean-first layout used by CI.

## Architecture (read first)

| Path | Role |
| --- | --- |
| `src/DatasetSafetySpecs/` | **Source of truth** — Lean specs (lineage, policy, optimizer, shape, extract) |
| `extracted/python/` | **Install target** — generated `ds_guard` package (what `pip install -e .` uses) |
| `extracted/rust/` | Generated Rust guards |
| `python/` | Parsers, SentinelOps tooling, regression drivers; `python/ds_guard/` is a **shim only** |

Do not hand-edit generated guard bodies under `extracted/` except via `lake exe extract_guard`. CI fails on drift (`git diff --exit-code extracted/`).

On Windows, prefer **WSL/Linux** for `lake build` and `lake exe …`. Native Windows PE/linker quirks are footnotes, not the canonical path.

## Prerequisites

1. **Lean 4** (pin in `lean-toolchain`) via [elan](https://github.com/leanprover/elan)
2. **Python 3.9+** — `pip install -r requirements-dev.txt && pip install -e .`
3. **Rust** (optional) — for `extracted/rust` tests
4. **WSL2** on Windows — recommended for Lean executables

## Local quality gate

One command (Linux/macOS/WSL, or Git Bash with `make`):

```bash
make check
# equivalent:
bash scripts/dev_check.sh
```

This runs: extract-diff, behavioral pytest, extracted/python lint (black/flake8/mypy), cargo test, Lean `test_suite` + lineage regression, and `scripts/semantic_proof_gate.py`.

## Development workflow

1. Branch from `main`: `git checkout -b feature/your-feature`
2. Change Lean specs under `src/DatasetSafetySpecs/` (or Python tooling under `python/` when appropriate)
3. Regenerate guards when Policy/Guard extract surfaces change:
   ```bash
   lake exe extract_guard
   ```
4. Verify:
   ```bash
   lake build
   lake exe test_suite
   python -m pytest python/ extracted/python/tests -m "not slow" \
     --ignore=python/regression_tests.py -v
   python scripts/semantic_proof_gate.py
   ```
5. Open a PR with a clear description and test evidence

## Coding standards

### Lean

- One module per file; snake_case defs, PascalCase types
- No `sorry` in production optimizer/policy/shape modules
- Document temporary axioms with rationale and a tracking risk id
- Optimizer theorems must be non-vacuous (CI rejects `x ≤ x + slack` patterns)

### Python

- Format with Black; lint with flake8; type-check with mypy
- Behavioral tests preferred over import-only smoke checks
- Install and test the package from `extracted/python` (via root `pyproject.toml`)

### Rust

- `cargo fmt` / `cargo clippy` / `cargo test` under `extracted/rust`

## Testing guidelines

- Lean: `lake exe test_suite`, `lake exe lineage_regression_test`, shape fixtures via `shapesafe_verify`
- Python: pytest under `python/` and `extracted/python/tests` (PHI corpus, lineage hash vectors, guards)
- Perf / soak: `make soak`, `make perf`, `make perf-slow` (see `docs/CAPABILITY_TEST_PLAN.md`)
- Rust: `cd extracted/rust && cargo test`
- Optimizer honesty: `python scripts/semantic_proof_gate.py` (also in `lion_proof_gating.yml`)
- Windows: prefer WSL for Lean; see capability plan §15

## Documentation

- Update `README.md` for user-facing install/claim changes
- Update `docs/index.md` for API surface changes
- Keep compliance language honest: executable predicates + corpus evaluation, not “formally verified HIPAA/GDPR”
- Close finished items in `RISK_REGISTER.md`; do not invent completion percentages

## Issue reporting

Use the templates under `.github/ISSUE_TEMPLATE/` (`[POLICY]`, `[SHAPE]`, `[BUG]`, `[FEATURE]`). Include repro steps, versions, and fixtures when possible.

## License

By contributing, you agree that your contributions are licensed under the MIT License.
