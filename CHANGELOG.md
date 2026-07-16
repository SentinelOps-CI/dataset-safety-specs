# Changelog

All notable changes to this project are documented in this file.

## [Unreleased]

### Added

- Fractional Resize scales with ONNX `floor(in·scale)` policy; ROI-as-shape rejected
- KV past∥present Concat: unify symbolic batch/heads/dim; sum known seq; fail-closed on symbolic seq / rank conflict
- ONNX fixtures: `sound_resize_frac`, `sound_kv_concat`, `bad_resize_roi`, `bad_kv_concat`, `bad_custom_op`, `bad_fused_mha`
- Lean unit cases for fractional Resize floor, KV Concat, custom/domain Unsupported graphs
- Resize shape rules: integer scales or explicit sizes (fail-closed on both / symbolic×scale≠1)
- Slice to-end: missing ends or INT_MAX sentinel when axis known; symbolic axes still reject
- Softmax axis normalize (incl. negative); Attention QK→Softmax→mask Add→V path unit + ONNX fixture
- ONNX fixtures: `sound_resize_{scales,sizes}`, `sound_slice_to_end`, `sound_attn_softmax_path`, `bad_resize`, `bad_slice_oob`
- Batched MatMul (numpy.matmul): 3D×2D, 2D×3D, 3D×3D batch broadcast, 4D Attention QK
- Expand (1-or-unify) and Tile (fail-closed on symbolic×repeat>1)
- ONNX fixtures: `sound_matmul_{3d2d,batched,dyn_batch,attn4d}`, `sound_expand`/`tile`, deliberate `bad_*`
- CI `shapesafe_verify` accept/reject wiring for MatMul/Expand/Tile/Resize/Slice/Softmax/KV/custom path
- ONNX reshape `-1` inferred-dim resolution (unique missing dim when products divide)
- Fail-closed symbolic Slice (reject unbound axes; accept when subst resolves to known)
- ONNX fixtures: `sound_reshape_infer`, `sound_reshape_infer_flat`, `bad_reshape_infer`
- Decoupled Lion weight decay `λθ` in update; Int WD fixtures; semantic gate WD honesty
- Symbolic reshape numel checking with factor cancellation; ONNX reshape fixtures + CI
- Fail-closed `Unsupported` ONNX op (unknown ops no longer Identity-passthrough)
- PHI normalize: ZW/ZWJ strip, finite homoglyph fold, spaced SSN/NHS, bare 9-digit SSN
- Literature dual-EMA Lion update (`sign(c)` + β2 momentum + λθ); gate requires betas + WD
- `docs/CAPABILITY_TEST_PLAN.md` — full capability matrix (correctness, soak, cost, security)
- `scripts/soak_scan.py` — local/HTTP soak harness with throughput floors
- `scripts/measure_perf.py` — hash/scan/shape latency + optional floors (`make perf`)
- Expanded Shape.lean symbolic-dim / fail-closed fixtures (batch/seq graphs, unify conflicts)
- Adversarial PHI corpus cases + false-positive traps; capability plan §15 Windows PE limits
- `verify_proofhash_against_dataframe` — content-bound lineage tamper check
- Constant-time API key compare in `ds_guard.server`

### Changed

- Concat no longer invents symbolic `concat_axis` when seq lens are unbound (fail-closed)
- Resize scales parse positive rationals; fractional accepted when dims known under floor policy
- Fused MHA/GQA/domain Attention remain Unsupported by design (decomposed path covered)
- Gemm inference is 2D-only (rank≠2 fail-closed); MatMul owns batched dialects
- Softmax is shape-preserving with mandatory in-range axis (no longer blind passthrough)
- Python `real_onnx_parser` lifts Resize scales/sizes/ROI + Slice starts/ends + Concat proxy; unknown ops stay non-Identity
- SentinelOps `shape_safety` requires explicit `shape_verification_passed` (path alone insufficient)
- PHI/COPPA remain zero-tolerance at all compliance levels; only GDPR may soft-threshold
- Runtime kernel compliance bundles default all guarantees to False unless evidence supplied
- `generate_shape_proof` emits theorems only when `verify_graph_shapes` holds
- `bundle-push` requires CI success for tags and workflow_dispatch (no skip)
- Proofhash hasher default chunk size 32768; RISK_REGISTER reflects Wave 5–9 residual closes
- Lion: dual-EMA + decoupled WD; `is_proven := true` for non-vacuous energy expansion (not convergence)
- `shapesafe_verify` prefers `python3` then `python` for ONNX parse

### Fixed

- Lean NHS Mod-11 `valid_nhs_number` now uses first 9 digits for the check (was always false on 10-digit numbers)
- Lean test executables throw `IO.userError` on failure so lake propagates non-zero exit codes
- Symbolic reshape no longer silently accepts unprovable numel equality
- Symbolic Slice no longer invents unverified `slice_*` output dims
- Slice INT_MAX / missing ends now mean to-end on known axes (still fail-closed on symbolic)
- Rust bare-SSN scan avoids lookaround (regex crate limitation)
- Concat with symbolic axis length no longer invents an unverified `concat_axis` dim
- Resize with ROI input/attr no longer ignores ROI for shape (fail-closed)

### Added (earlier)

- Lean-first PHI detection with case folding, structured SSN/MR/NHS patterns, and `PHIIdentifier` enum wiring
- GDPR category validation against `GDPRCategory` enum in Policy.lean and generated guards
- Real `verify_filter` semantics validation in Policy.lean
- SHA-256 lineage hashing in `Hash.lean` replacing placeholder `simple_hash`
- Audit trail entries in proofhash metadata and SentinelOps bundles
- Real `safe_etl_transform_dataframe` with compliance filtering and named transforms
- Optimizer proofs without axioms; `verify_invariant` uses decidable runtime checks
- PHI corpus fixture at `tests/fixtures/phi_corpus.json`
- JSON Schema validation for SentinelOps bundles (`schemas/sentinelops_bundle.schema.json`)
- Consolidated CI workflow with optional formal-only dispatch job

### Changed (earlier)

- Generated Python guards emit regex-based PHI detection aligned with Lean Policy
- `dataframe_to_rows` maps GDPR column names to valid category strings
- Regression tests use UTF-8 stdout and temp files for bundle output
- Mypy target Python version bumped to 3.9

### Fixed (earlier)

- `python/ds_guard/__init__.py` circular import shim now re-exports from `extracted/python`
- SentinelOps schema serialization with string keys in nested throughput metrics
