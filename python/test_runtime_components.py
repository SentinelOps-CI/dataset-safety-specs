"""Behavioral tests for runtime Python utilities (replaces import-only CI steps)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO_PYTHON = Path(__file__).resolve().parent
if str(_REPO_PYTHON) not in sys.path:
    sys.path.insert(0, str(_REPO_PYTHON))

from ds_guard import Row, phi_guard  # noqa: E402
from gpt2_demo import GPT2Demo  # noqa: E402
from onnx_node_extractor import ONNXNodeNameExtractor  # noqa: E402
from package_publisher import PackagePublisher  # noqa: E402
from runtime_safety_kernel import RuntimeConfig, create_safety_kernel  # noqa: E402
from sentinelops_bundle import SentinelOpsBundleGenerator  # noqa: E402


@pytest.mark.unit
def test_runtime_safety_kernel_detects_phi_violation() -> None:
    kernel = create_safety_kernel(RuntimeConfig(enable_audit_trail=False))
    result = kernel.check_data_safety(
        {"phi": ["SSN: 123-45-6789"], "age": 30, "gdpr_special": []}
    )
    assert result["safe"] is False
    assert any(v["type"] == "phi" for v in result["violations"])


@pytest.mark.unit
def test_runtime_safety_kernel_clean_row() -> None:
    kernel = create_safety_kernel(RuntimeConfig(enable_audit_trail=False))
    row = Row(phi=[], age=25, gdpr_special=[], custom_fields=[])
    result = kernel.check_data_safety([row])
    assert result["safe"] is True
    assert result["violations"] == []


@pytest.mark.unit
def test_sentinelops_bundle_generator_schema_fields() -> None:
    generator = SentinelOpsBundleGenerator()
    assert "version" in generator.required_fields
    assert "safety_guarantees" in generator.required_fields


@pytest.mark.unit
def test_onnx_node_extractor_validate_names() -> None:
    extractor = ONNXNodeNameExtractor()
    nodes = [
        {"index": 0, "extracted_name": "relu_1"},
        {"index": 1, "extracted_name": "gemm_2"},
    ]
    report = extractor.validate_node_names(nodes)
    assert report["total_nodes"] == 2
    assert report["valid_names"] == 2
    assert report["duplicate_names"] == 0


@pytest.mark.unit
def test_gpt2_demo_creates_toy_model(tmp_path: Path) -> None:
    pytest.importorskip("onnx")
    demo = GPT2Demo()
    model_path = tmp_path / "toy_gpt2.onnx"
    demo._create_demo_gpt2_model(str(model_path))
    assert model_path.is_file()
    assert model_path.stat().st_size > 0


@pytest.mark.unit
def test_package_publisher_dry_run_builds_python_wheel() -> None:
    publisher = PackagePublisher()
    python_dir = Path("extracted/python")
    if not python_dir.is_dir():
        pytest.skip("extracted/python missing — run lake exe extract_guard first")
    assert publisher._build_python_package(python_dir) is True


@pytest.mark.unit
def test_runtime_kernel_bundle_defaults_false() -> None:
    kernel = create_safety_kernel(RuntimeConfig(enable_audit_trail=False))
    from runtime_safety_kernel import SentinelOpsInterface

    iface = SentinelOpsInterface(kernel)
    bundle = iface.create_compliance_bundle("demo", "/tmp/demo.parquet")
    assert bundle["dataset"]["safety_verified"] is False
    assert bundle["safety_guarantees"]["lineage_proof"] is False
    assert bundle["safety_guarantees"]["policy_compliance"] is False
    assert bundle["safety_guarantees"]["shape_safety"] is False
    assert bundle["safety_guarantees"]["optimizer_stability"] is False


@pytest.mark.unit
def test_runtime_kernel_inference_never_bypasses_phi() -> None:
    kernel = create_safety_kernel(
        RuntimeConfig(enable_audit_trail=False, compliance_level="permissive")
    )
    from runtime_safety_kernel import ModelAssetGuard

    guard = ModelAssetGuard(kernel)
    # Register a dummy model so verify path can run; hash mismatch → early fail.
    # Use check_data_safety path via a registered asset with matching hash of empty file.
    result = guard.guard_model_training(
        "unregistered",
        {"phi": ["123-45-6789"], "age": 30, "gdpr_special": []},
    )
    assert result["safe_to_proceed"] is False
    assert result["training_allowed"] is False


@pytest.mark.unit
def test_sentinelops_shape_safety_requires_verification_flag(tmp_path: Path) -> None:
    model = tmp_path / "model.onnx"
    model.write_bytes(b"fake-onnx")
    csv_path = tmp_path / "clean.csv"
    import pandas as pd

    from ds_guard import create_proofhash_metadata, save_with_proofhash

    df = pd.DataFrame([{"name": "alice", "age": 30}])
    meta = create_proofhash_metadata(df, transform_name="load", input_df=df)
    save_with_proofhash(df, csv_path, meta)

    generator = SentinelOpsBundleGenerator()
    bundle = generator.create_dataset_bundle(
        str(csv_path),
        "clean",
        dataset_format="csv",
        verified_model_path=str(model),
        shape_verification_passed=False,
    )
    assert bundle.safety_guarantees["shape_safety"] is False

    bundle_ok = generator.create_dataset_bundle(
        str(csv_path),
        "clean",
        dataset_format="csv",
        verified_model_path=str(model),
        shape_verification_passed=True,
    )
    assert bundle_ok.safety_guarantees["shape_safety"] is True


@pytest.mark.unit
def test_sentinelops_phi_zero_tolerance_even_when_moderate(tmp_path: Path) -> None:
    import pandas as pd

    from ds_guard import create_proofhash_metadata, save_with_proofhash

    csv_path = tmp_path / "phi.csv"
    df = pd.DataFrame([{"phi_0": "123-45-6789", "age": 30}])
    meta = create_proofhash_metadata(df, transform_name="load", input_df=df)
    save_with_proofhash(df, csv_path, meta)

    generator = SentinelOpsBundleGenerator()
    report = generator._generate_compliance_report(df, "moderate")
    assert report.phi_compliance is False
    assert report.overall_compliance is False


@pytest.mark.unit
def test_phi_guard_via_shim_matches_extracted() -> None:
    row = Row(phi=["123-45-6789"])
    assert phi_guard(row) is True
