# Risk Register — Dataset Safety Specifications

Tracks open credibility, compliance, and operational risks. Closed items list what landed; invented “percent complete” metrics are not used.

## Closed / mitigated (Wave 1–2 quality remediation)

| ID | Topic | Resolution |
| --- | --- | --- |
| RISK-010 / TODO-037–039 | Vacuous AdamW + constant `signedUnit`; CI completion-% theater | Non-vacuous `adamw_bounded_norm`; `signedUnit := Real.sign`; Nat/Int fixture checks in `OptimizerChecks`; `scripts/semantic_proof_gate.py` + `lion_proof_gating.yml` |
| Shape soundness | Unsound Gemm fallthrough / permissive `dim_eq` | Constraint unification; fail-closed MatMul/Gemm; wrong-dim fixtures in CI |
| Lineage integrity | Non-empty-string chain checks | Linked recomputed ETL + `proof_hash`; Lean/Python hash vectors; fail-closed lineage exe |
| Compliance honesty | Keyword PHI marketed as formal HIPAA; hardcoded SentinelOps `True` | NHS Mod-11; expanded PHI corpus + P/R gates; evidence-based bundle flags; docs demoted claims |
| CI theater | Import-only Python steps; `\|\| true` on shape convert | Behavioral pytest; lint/test `extracted/python`; `make check` / `scripts/dev_check.sh` |
| RISK-011 Lean NHS | `valid_nhs_number` required length 9 but received 10 digits → always false | `digits.take 9` for Mod-11; `test_suite` policy now PASS |
| RISK-012 soft exit | `IO.Process.exit 1` not always propagated by `lake exe` | Throw `IO.userError` in TestSuite / lineage / PHI corpus exes |

## Open / partial risks

### RISK-001: Dynamic shape support (HIGH) — PARTIAL

**Impact**: Models with unbound batch/sequence dims may still be under-specified after static unification.  
**Status**: PARTIAL — symbolic dim unify + fail-closed symbolic reshape numel (factor cancel) + ONNX `-1` inferred dim + fail-closed symbolic Slice + `Unsupported` op + **numpy.matmul-style batched MatMul** (3D×2D, 2D×3D, 3D×3D batch broadcast, 4D Attention QK) with batch-conflict reject + **Expand** (1-or-unify) + **Tile** (known×known; symbolic only if repeat=1) + **Resize** (integer or fractional scales with ONNX `floor(in·scale)`, or explicit sizes; reject ROI-as-shape / both attrs / symbolic×scale≠1 / non-positive scales) + **Slice to-end** (missing ends or INT_MAX sentinel when axis known; symbolic still reject) + **Softmax** (shape-preserving with axis normalize) + sound **mask Add broadcast** on Attention score path + **KV past∥present Concat** (unify symbolic batch/heads/dim; sum known seq axis; fail-closed on symbolic seq axis or rank/head conflict; signed axis normalize) + ONNX fixtures (`sound_resize_*`, `sound_resize_frac`, `sound_kv_concat`, `sound_slice_to_end`, `sound_attn_softmax_path`, deliberate `bad_*` incl. `bad_fused_mha` / `bad_custom_op` / `bad_resize_roi`) in CI. Gemm remains 2D-only (fail-closed for rank≠2).  
**Owner**: TBD  
**Next / explicit non-goals**: fused MultiHeadAttention / GroupQueryAttention / domain Attention kernels without extractable shape attrs (decomposed QK→Softmax→mask→V path is the supported dialect; fused ops stay `Unsupported` — never Identity); inventing symbolic `past+new` seq lengths; ROI coordinate modes as Resize shape drivers; arbitrary custom/domain ops; spelled-out production exports beyond covered dialects. Do not silent-Identity unknown ops.

### RISK-002: PHI detector robustness (MEDIUM) — PARTIAL

**Impact**: Adversarial obfuscation beyond the corpus can evade executable predicates.  
**Status**: PARTIAL — closed in this wave: ZW/ZWJ strip, finite homoglyph fold, spaced SSN/NHS, bare 9-digit SSN (word-boundary; not mid-run). Corpus + P/R gates + cross-lang parity via extract. Still not claimed: spelled-out digits, full Unicode NFKC/NER, encrypted PHI. Not a formal compliance proof.  
**Owner**: TBD  
**Next**: Spelled-digit lexicon only if FP budget allows; keep non-goals explicit.

### RISK-003: ETL / proofhash throughput (MEDIUM) — PARTIAL

**Impact**: Per-row JSON hashing may not meet large-dataset SLOs.  
**Status**: PARTIAL — chunked hasher (default chunk 32768) + `test_proofhash_perf.py` floor (2000 rows/s, `slow`) + `scripts/soak_scan.py` + `scripts/measure_perf.py` / `make perf`.  
**Owner**: TBD  
**Next**: Columnar digest path if floors slip on CI hardware.

### RISK-004: Regulatory change tracking (MEDIUM)

**Impact**: Predicate set may lag new privacy rules.  
**Status**: OPEN — modular `Policy.lean` helps; no automated regulatory monitor.  
**Owner**: TBD

### RISK-005: Audit trail depth (MEDIUM)

**Impact**: Auditors may want richer transform justification than proofhash links alone.  
**Status**: PARTIAL — proofhash + audit metadata present; report UX incomplete.  
**Owner**: TBD

### RISK-006: Runtime safety kernel wiring (MEDIUM)

**Impact**: Server/K8s may not exercise kernel env vars end-to-end.  
**Status**: CLOSED (Wave 4) — `RUNTIME_SAFETY_KERNEL` wired in `ds_guard.server`; `/ready` fail-closed; integration tests in `test_server.py`; Docker/K8s set env.  
**Owner**: TBD

### RISK-007: Packaging / image honesty (HIGH)

**Impact**: Dockerfile historically expected a missing Rust binary; readiness may be theatrical.  
**Status**: CLOSED (Wave 4) — Python-primary image; real `/ready`; hardened K8s; `bundle-push` requires CI success for all events + container smoke.  
**Owner**: TBD

### RISK-008: Literature-faithful Lion (MEDIUM) — CLOSED (energy bound)

**Impact**: Dual-EMA + decoupled WD must match Chen et al.; vacuous “proven” flags are forbidden.  
**Status**: CLOSED for modeled update + energy expansion — `lion_update` uses `c = β₁m+(1−β₁)g`, `m' = β₂m+(1−β₂)g`, `w' = w − lr·(sign(c)+λw)`; non-vacuous bound `‖w'‖² ≤ 2‖w‖² + 2·lr²·‖sign(c)+λw‖²`; `is_proven := true`, `experimental_flag := false`. Semantic gate requires dual-EMA + WD and blocks proven-without-WD. Does **not** claim literature convergence rates.  
**Owner**: TBD  
**Next**: Optional convergence / Lyapunov analysis is out of scope for this register item.

### RISK-009: ONNX edge naming / parser recovery (LOW)

**Impact**: Unusual node names or incomplete JSON contracts may fail parse.  
**Status**: OPEN.  
**Owner**: TBD

### RISK-010: Bundle / kernel false confidence (HIGH) — closed Wave 4

**Impact**: Hardcoded `True` SentinelOps guarantees; path-exists shape_safety; PHI soft thresholds.  
**Status**: CLOSED — evidence-only guarantees; shape requires `shape_verification_passed`; PHI/COPPA zero-tolerance always; content-bound proofhash verify.

### Windows PE / native lake (MEDIUM) — DOCUMENTED

**Impact**: Native Windows `lake exe` PE link may fail; not a policy bug.  
**Status**: Documented in README + `docs/CAPABILITY_TEST_PLAN.md` §15; WSL/Linux is canonical. Do not fake link success.

## Monitoring

- Monthly: review open risks; close only with evidence (PR/CI/fixtures).
- Do not report fake “regulatory alignment %”.
- Capability matrix: `docs/CAPABILITY_TEST_PLAN.md`.
- Wave 4 focus completed: RISK-007, RISK-006, RISK-010.
- Wave 5 (this pass): RISK-001/002/003 deepened (still partial); RISK-008 kept experimentally honest; Windows PE limits documented; `measure_perf` harness added.
- Wave 6: RISK-001 reshape numel fail-closed + ONNX reshape CI; RISK-002 ZW/homoglyph/spaced/bare-9; RISK-008 dual-EMA Lion modeled (λ:=0 experimental).
- Wave 6 residuals: RISK-001 `-1` reshape + fail-closed symbolic Slice + infer ONNX fixtures; RISK-008 decoupled WD modeled, energy bound proven, `is_proven := true` (not convergence).
- Wave 7 (RISK-001 push): batched MatMul / Attention-4D / Expand / Tile + dyn-batch ONNX fixtures; Resize remains Unsupported by design.
- Wave 8 (RISK-001 residuals): Resize (integer scales / sizes), Slice to-end (INT_MAX / missing ends), Softmax axis + Attention Softmax/mask Add path; fused MHA / KV-cache remain Unsupported non-goals.
- Wave 9 (RISK-001 residuals): fractional Resize with ONNX floor + ROI reject; KV past∥present Concat (known seq sum + symbolic batch unify); fused MHA/GQA/custom domain stay Unsupported with CI reject fixtures; decomposed Attention path remains the supported dialect.
