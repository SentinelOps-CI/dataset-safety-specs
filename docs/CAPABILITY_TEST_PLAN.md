# Capability Test Plan

Comprehensive correctness, soak/regression, cost/performance, and
security/compliance evaluation plan for `dataset-safety-specs`.

This document is the source of truth for *what* to test. Executable harnesses
live under `extracted/python/tests/`, `python/`, `scripts/`, and Lean `lake exe`
targets. CI wiring is noted per capability.

Honest scope: policy guards are **executable predicates + corpus evaluation**,
not formal HIPAA/GDPR certification. Shape checks are **fail-closed graph
propagation**, not a proof of every production ONNX dialect. Optimizer
invariants are **machine-checked energy expansion bounds for the modeled update
rules** (Lion includes dual-EMA + decoupled WD; not a convergence-rate claim).

---

## 0. Global gates (run first)

| Gate | Command | Pass criteria |
| --- | --- | --- |
| Semantic proof gate | `python scripts/semantic_proof_gate.py` | Exit 0; no vacuous AdamW, no `sorry`/`axiom` in optimizer modules |
| Unified DX | `make check` or `bash scripts/dev_check.sh` | Extract drift clean; pytest; cargo; Lean tests; proof gate |
| CI | `.github/workflows/ci.yml` | All jobs green on PR/main |

**CI integration**: `ci.yml` already runs proof gate, pytest (`not slow`),
Lean suites, shape fixtures, extract-diff, Rust tests.

---

## 1. Lean formal specifications

### 1.1 Capabilities

| Module | Capability |
| --- | --- |
| `Policy.lean` | PHI/NHS/COPPA/GDPR predicates, filter semantics |
| `Lineage.lean` / `Hash.lean` | SHA-256 proofhash, ETL chain integrity |
| `Shape.lean` | Fail-closed MatMul/Gemm, symbolic dim unify, ONNX parse |
| `Optimizer*.lean` | SGD/AdamW/Lion energy bounds (Lion: dual-EMA + decoupled WD) |
| `Guard.lean` / `ExtractGuard.lean` | Conformance + Rust/Python extraction |
| `TestSuite.lean` / `BenchmarkSuite.lean` | Aggregate Lean checks |
| `LineageRegressionTest.lean` | Fail-closed lineage regression exe |
| `PhiCorpusTest.lean` | Lean corpus parity |

### 1.2 Correctness tests

```bash
# WSL recommended on Windows
lake build
lake exe test_suite
lake exe lineage_regression_test
lake exe phi_corpus_test
lake exe shapesafe_verify test_models/sound_gemm.onnx
# Must fail:
lake exe shapesafe_verify test_models/wrong_gemm_dims.onnx; test $? -ne 0
python scripts/semantic_proof_gate.py
```

**Pass criteria**: all exes exit 0 except wrong-dim (nonzero); proof gate green;
`generate_shape_proof` emits a theorem **only** when `verify_graph_shapes` holds.

### 1.3 Soak / regression

- Re-run `lineage_regression_test` and `test_suite` on every PR (CI).
- Monthly: rebuild with `lake-update` and re-run shape fixtures after Lean bumps.
- Fixture lock: `python/create_shape_fixtures.py --out-dir test_models` then
  wrong-dim reject must remain.

### 1.4 Cost / performance

| Metric | How to measure | Target |
| --- | --- | --- |
| `lake build` wall time | CI job duration / local `time lake build` | Track; alert on >2× baseline |
| `shapesafe_verify` latency | `python scripts/measure_perf.py` or `time lake exe shapesafe_verify <onnx>` | MNIST < 5 min (CI timeout) |
| Optimizer check cost | `lake exe test_suite` | No unbounded `native_decide` on huge graphs |
| Hash / scan latency | `make perf` → `scripts/measure_perf.py` | Hash ≥2000 rows/s; scan ≥20 batches/s (local floors) |

### 1.5 Security / compliance evaluation

- Vacuous proofs: blocked by `semantic_proof_gate.py`.
- Unsound shape fallthrough: wrong-dim fixture must fail.
- Tampered lineage: Lean regression flips a digest byte and expects fail.

---

## 2. Policy / PHI / COPPA / GDPR / NHS

### 2.1 Correctness

```bash
python scripts/generate_phi_corpus.py   # if corpus missing
python -m pytest extracted/python/tests/test_guards.py \
  extracted/python/tests/test_phi_corpus.py -v
# Linux CI also:
lake exe phi_corpus_test
cd extracted/rust && cargo test
```

**Pass criteria**:
- Corpus recall/precision gates in `test_phi_corpus.py` (see file thresholds).
- NHS Mod-11 vectors in Lean `nhs_test_vectors_pass`.
- Rust `phi_corpus_parity` matches Python on shared fixtures.

### 2.2 Soak / regression

```bash
python scripts/soak_scan.py --seconds 60 --batch-size 64 --min-batches-per-sec 20
```

**Pass criteria**: zero correctness errors; throughput ≥ floor.

### 2.3 Cost / performance

| Op | Measure | Notes |
| --- | --- | --- |
| `contains_phi` | soak `rows_per_sec` | Keyword + regex + NHS scan |
| Corpus eval | pytest duration | Keep corpus ≥200 cases |

### 2.4 Security / adversarial

| Attack | Fixture / test | Expected |
| --- | --- | --- |
| Valid SSN / MRN / NHS | corpus positives | Detected |
| Invalid NHS check digit | NHS vectors | Not flagged as NHS |
| COPPA age 12 vs 13 | unit tests | 12 blocked, 13 allowed |
| GDPR category spelling | `VALID_GDPR_CATEGORIES` | Only listed categories |

**Limitation (RISK-002, partial)**: keyword + structured scanners (not NER).
Closed in corpus/gates this wave: ZW/ZWJ strip, finite homoglyph fold, spaced
SSN/NHS groups, bare 9-digit SSN with digit-run boundaries. **Still not claimed**:
spelled-out digits, full Unicode NFKC, named-entity recognition, encrypted PHI.

---

## 3. Lineage / proofhash / ETL

### 3.1 Correctness

```bash
python -m pytest extracted/python/tests/test_lineage.py \
  extracted/python/tests/test_hash_vectors.py -v
lake exe lineage_regression_test
```

**Pass criteria**:
- `verify_proofhash_metadata` rejects flipped proof_hash.
- `verify_proofhash_against_dataframe` rejects content edits with intact formula.
- Shared hash vectors match Lean `Hash.hash_strings`.

### 3.2 Soak / regression

```bash
python -m pytest extracted/python/tests/test_proofhash_perf.py -m slow -v
```

**Pass criteria**: throughput ≥ 2000 rows/s for 10k and 100k frames (marker `slow`).

### 3.3 Cost / performance

| Op | Harness | Floor |
| --- | --- | --- |
| `_hash_dataframe_rows` | `test_proofhash_perf.py` (`slow`) + `scripts/measure_perf.py` | 2000 rows/s |
| Chunk size | vary `chunk_size` (default 32768) | Correctness equal to `hash_strings` join |
| Local DX | `make perf` / `make perf-slow` | Optional; not in default `make check` |

### 3.4 Security

| Attack | Expected |
| --- | --- |
| Flip proof_hash nibble | `verify_proofhash_metadata` → False |
| Edit dataframe, keep metadata | `verify_proofhash_against_dataframe` → False |
| Empty transform/input/output | False |

---

## 4. Shape verify / ONNX tooling

### 4.1 Correctness

```bash
python python/create_shape_fixtures.py --out-dir test_models
lake exe shapesafe_verify test_models/sound_gemm.onnx
lake exe shapesafe_verify test_models/sound_matmul_3d2d.onnx
lake exe shapesafe_verify test_models/sound_matmul_dyn_batch.onnx
lake exe shapesafe_verify test_models/sound_expand.onnx
lake exe shapesafe_verify test_models/sound_resize_scales.onnx
lake exe shapesafe_verify test_models/sound_resize_frac.onnx
lake exe shapesafe_verify test_models/sound_slice_to_end.onnx
lake exe shapesafe_verify test_models/sound_attn_softmax_path.onnx
lake exe shapesafe_verify test_models/sound_kv_concat.onnx
# expect fail:
lake exe shapesafe_verify test_models/wrong_gemm_dims.onnx
lake exe shapesafe_verify test_models/bad_matmul_batch.onnx
lake exe shapesafe_verify test_models/bad_expand.onnx
lake exe shapesafe_verify test_models/bad_resize.onnx
lake exe shapesafe_verify test_models/bad_resize_roi.onnx
lake exe shapesafe_verify test_models/bad_slice_oob.onnx
lake exe shapesafe_verify test_models/bad_kv_concat.onnx
lake exe shapesafe_verify test_models/bad_custom_op.onnx
lake exe shapesafe_verify test_models/bad_fused_mha.onnx
python python/onnx2lean_shape.py test_models/sound_gemm.onnx /tmp/out.lean
```

**Pass criteria**: sound passes; wrong dims / bad batch Expand / bad Resize / ROI Resize / OOB Slice / bad KV Concat / custom & fused MHA fail; emitted Lean does
**not** claim `native_decide` theorems without a true `graph_ok`.

### 4.2 Soak / regression

- CI `shape-verify` job: MNIST + fixtures.
- Keep toy GPT-2 helpers labeled toy (not full export).

### 4.3 Cost

Track CI minutes for MNIST download + verify; cache models when possible.

### 4.4 Security

Fail-closed: unknown/uninferable ops must not silently succeed (`Unsupported`,
not Identity). Wrong contracting dims must reject. Symbolic batch/seq MatMul
graphs, unify conflicts, **symbolic reshape numel** (factor cancel; reject when
unprovable), **ONNX `-1` inferred reshape**, **fail-closed symbolic Slice** with
**to-end** (missing ends / INT_MAX when axis known), **batched MatMul** (3D×2D /
2D×3D / 3D×3D broadcast / 4D Attention QK; batch conflict reject), **Expand**
(dim is 1 or unifies with target), **Tile** (known products; symbolic only when
repeat=1), **Resize** (integer or fractional scales with ONNX `floor(in·scale)`,
or explicit sizes; reject ROI-as-shape / both attrs / symbolic×scale≠1 /
non-positive scales), **Softmax** (shape-preserving + axis normalize) plus sound
**mask Add broadcast** on the QK→Softmax→mask→V path, and **KV past∥present
Concat** (unify non-axis symbolic batch/heads/dim; sum known seq; reject symbolic
seq axis or rank/head conflict) are covered in Lean unit cases + ONNX fixtures
(`sound_resize_*`, `sound_resize_frac`, `sound_kv_concat`, `sound_slice_to_end`,
`sound_attn_softmax_path`, `sound_matmul_*`, `sound_expand`/`tile`, `bad_*` incl.
`bad_fused_mha` / `bad_custom_op` / `bad_resize_roi` / `bad_kv_concat`) in CI.
**Remaining non-goals (RISK-001)**: fused MultiHeadAttention / GroupQueryAttention /
domain Attention kernels without extractable shape attrs (decomposed path only);
inventing `past+new` when seq dims are symbolic; ROI coordinate modes as Resize
shape drivers; arbitrary custom/domain ops; any dialect that would require
inventing unverified symbolic sizes.

---

## 5. Guard extract (Lean → Rust/Python)

### 5.1 Correctness

```bash
lake exe extract_guard
git diff --exit-code extracted/
```

**Pass criteria**: no drift; `Guard.verify_conformance` true inside extractor.

### 5.2 Regression

CI `extract-guards` + `guards-ci.yml` on path changes.

### 5.3 Cost

Extraction should be seconds, not minutes; gate fails on any silent rewrite.

---

## 6. Runtime safety kernel

### 6.1 Correctness

```bash
python -m pytest python/test_runtime_components.py -v
```

**Pass criteria**:
- PHI violations detected.
- `SentinelOpsInterface.create_compliance_bundle` defaults guarantees to **False**
  unless evidence flags passed.
- `ModelAssetGuard` never treats `compliance_level=permissive` as a bypass.

### 6.2 Soak

Reuse `scripts/soak_scan.py` (local path uses same predicates as kernel guards).

### 6.3 Security

Hardcoded `True` guarantees are forbidden; tests assert defaults False.

---

## 7. SentinelOps compliance bundle

### 7.1 Correctness

```bash
python -m pytest python/test_runtime_components.py -k sentinelops -v
```

**Pass criteria**:
- `shape_safety` requires `shape_verification_passed=True` **and** model file.
- Path existence alone → `shape_safety=False`.
- PHI/COPPA zero-tolerance even for `moderate`/`permissive`.
- GDPR may soft-threshold only under non-strict levels (documented).

### 7.2 Security / compliance honesty

Bundles must never claim formal HIPAA/GDPR certification. Evidence-backed flags
only.

---

## 8. HTTP server (`ds_guard.server`)

### 8.1 Correctness

```bash
python -m pytest extracted/python/tests/test_server.py -v
```

**Pass criteria**: `/ready` fail-closed when kernel enabled but missing;
`/v1/scan` returns 422 on PHI; metrics increment; API key enforced when set
(constant-time compare).

### 8.2 Soak

```bash
# Terminal A
RUNTIME_SAFETY_KERNEL=enabled python -m ds_guard.server
# Terminal B
python scripts/soak_scan.py --via-http --seconds 60 --base-url http://127.0.0.1:8080
```

### 8.3 Security

| Check | Expected |
| --- | --- |
| Missing API key when configured | 401 |
| Wrong API key | 401 |
| `/ready` with broken kernel import | 503 |
| No auth by default | Documented; set `DS_GUARD_API_KEY` in prod |

---

## 9. Rust CLI / library

### 9.1 Correctness

```bash
cd extracted/rust && cargo test && cargo build --release
echo '{"phi":["123-45-6789"],"age":30}' | ./target/release/ds_guard; test $? -eq 1
echo '{"phi":[],"age":30}' | ./target/release/ds_guard; test $? -eq 0
```

### 9.2 Soak

Pipe batches via shell loop; compare exit codes to Python soak.

### 9.3 Cost

`cargo test` < 1 min; release binary size tracked optionally.

---

## 10. Docker / Kubernetes

### 10.1 Correctness

```bash
docker build -f extracted/Dockerfile -t ds-guard:local .
docker run --rm -d --name ds-guard-local -p 18080:8080 ds-guard:local
curl -fsS http://127.0.0.1:18080/ready | grep ready
curl -fsS -X POST http://127.0.0.1:18080/v1/scan \
  -H 'Content-Type: application/json' \
  -d '{"phi":["123-45-6789"],"age":25,"gdpr_special":[]}'
# expect HTTP 422
docker rm -f ds-guard-local
```

K8s: apply `extracted/k8s/deployment.yaml` against a cluster with image present;
readiness/liveness must use `/ready` and `/health`.

### 10.2 CI

`bundle-push.yml` `container-smoke` + CI success gate (all events, including tags).

### 10.3 Security

Non-root user, dropped caps, read-only root FS, optional API key secret.

---

## 11. CI / DX / packaging

| Check | Command / workflow |
| --- | --- |
| Format/lint | black, isort, flake8, mypy (ci.yml) |
| Security | `security.yml` CodeQL, pip-audit, cargo-audit, TruffleHog |
| Proof gating | `lion_proof_gating.yml` + semantic gate |
| Bundle | `bundle.sh` + `bundle-push.yml` |
| Pre-commit | `.pre-commit-config.yaml` |

**Pass criteria**: no `continue-on-error` soft-fails on safety gates; extract
diff exit-code enforced.

---

## 12. Hashing / ETL performance summary

| Capability | Correctness | Perf floor | Soak |
| --- | --- | --- | --- |
| `hash_strings` | `test_hash_vectors.py` | N/A (vector equality) | — |
| DF proofhash | `test_lineage.py` | ≥2000 rows/s (`slow`) | perf test |
| Policy scan | guards + soak | soak batches/s floor | `soak_scan.py` |
| Shape verify | fixtures + CI | CI timeout | MNIST job |

---

## 13. Recommended local full matrix

```bash
python scripts/semantic_proof_gate.py
python -m pytest python/ extracted/python/tests -m "not slow" \
  --ignore=python/regression_tests.py -v
python -m pytest extracted/python/tests/test_proofhash_perf.py -m slow -v
python scripts/soak_scan.py --seconds 30
python scripts/measure_perf.py --hash-rows 20000 --min-hash-rows-per-sec 2000
cd extracted/rust && cargo test
# WSL / Linux (canonical for lake exe):
lake build && lake exe test_suite && lake exe lineage_regression_test
lake exe extract_guard && git diff --exit-code extracted/
make check   # if lake available on PATH (Linux/macOS/WSL)
make soak && make perf
```

---

## 14. Deferred / known gaps

| Item | Severity | Reason |
| --- | --- | --- |
| Dynamic-shape production graphs | High (RISK-001) | Batched MatMul / Expand / Tile / Resize (int|frac floor scales|sizes; ROI reject) / `-1` reshape / Slice to-end / Softmax+mask path / KV Concat (known seq) closed in Lean+ONNX CI; fused MHA/GQA without attrs, symbolic past+new seq, ROI-as-shape, custom domains remain non-goals |
| Adversarial PHI obfuscation | Medium (RISK-002) | ZW/homoglyph/spaced/bare-9 closed in Policy+corpus; spelled digits / NER / encrypted PHI remain non-goals |
| Literature Lion convergence | Low | Dual-EMA + WD energy bound proven (`is_proven := true`); convergence rates not claimed |
| Regulatory auto-monitor | Medium (RISK-004) | Process, not code |
| Windows native `lake` PE link | Medium | Use WSL; see §15 — do not treat native Windows link success as required |

Close risks only with evidence (PR + CI fixtures), never with invented %.

---

## 15. Windows PE / native `lake exe` (honest limits)

**Canonical path**: Linux CI and WSL2. `make check` / `scripts/dev_check.sh` prefer WSL
when `wsl` is present.

**What fails on some native Windows setups**: linking Lean executables into PE
binaries (export/table limits, long object paths under `.lake/`). This is an
toolchain/host issue, not a proof or policy defect.

**Do not**:
- Claim Windows native `lake exe test_suite` is green without a local log
- Soft-pass CI by ignoring Lean exit codes
- Check in fake PE binaries

**Do**:
- Run Lean targets under WSL from the mounted repo
- Keep Python/Rust pytest + cargo on native Windows where useful
- Document any PE workaround comments in Lean exes as footnotes only
