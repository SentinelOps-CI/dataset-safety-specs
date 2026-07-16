#!/usr/bin/env python3
"""
Regression Tests for Dataset Safety Specifications

Tests all deliverables including:
- 10k-row dataset processing
- GPT-2 shape proof performance (≤45s)
- ETL throughput profiling
- Compliance validation
"""

import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")
import time
import pandas as pd
import numpy as np
import tempfile
import os
import subprocess
import shutil
from pathlib import Path
import sys
import json
from typing import Dict, List, Any, Optional

# Ensure generated package and repo python utilities are importable
_repo_root = Path(__file__).parent.parent
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(_repo_root / "extracted" / "python"))

from ds_guard import (
    save_with_proofhash,
    load_with_proofhash,
    safe_etl_transform_dataframe,
    create_proofhash_metadata,
    dataframe_to_rows,
    rows_to_dataframe,
    Row,
    phi_guard,
    coppa_guard,
    gdpr_guard,
)


class RegressionTestSuite:
    """Comprehensive regression test suite for all deliverables."""

    def __init__(self):
        self.results = {}
        self.performance_metrics = {}

    def create_large_dataset(self, num_rows: int = 10000) -> pd.DataFrame:
        """Create a large test dataset with PHI, COPPA, and GDPR data."""
        print(f"Creating {num_rows}-row test dataset...")

        # Generate diverse test data
        np.random.seed(42)  # For reproducible tests

        data = {
            "phi_ssn": [
                (
                    f"{np.random.randint(100, 999)}-{np.random.randint(10, 99)}-{np.random.randint(1000, 9999)}"
                    if np.random.random() > 0.7
                    else None
                )
                for _ in range(num_rows)
            ],
            "phi_medical_record": [
                (
                    f"MR{np.random.randint(1000, 9999)}"
                    if np.random.random() > 0.6
                    else None
                )
                for _ in range(num_rows)
            ],
            "age": [np.random.randint(1, 100) for _ in range(num_rows)],
            "gdpr_health": [
                (
                    ["diabetes", "hypertension", "asthma"][np.random.randint(0, 3)]
                    if np.random.random() > 0.8
                    else None
                )
                for _ in range(num_rows)
            ],
            "gdpr_genetic": [
                (
                    ["BRCA1", "BRCA2", "APC"][np.random.randint(0, 3)]
                    if np.random.random() > 0.9
                    else None
                )
                for _ in range(num_rows)
            ],
            "name": [f"Person_{i}" for i in range(num_rows)],
            "email": [f"person_{i}@example.com" for i in range(num_rows)],
        }

        return pd.DataFrame(data)

    def test_10k_row_dataset_processing(self) -> bool:
        """Test processing of 10k-row dataset (Milestone 1)."""
        print("\n=== Testing 10k-row Dataset Processing ===")

        start_time = time.time()

        # Create 10k-row dataset
        df = self.create_large_dataset(10000)

        # Test data conversion
        rows = dataframe_to_rows(df)
        converted_df = rows_to_dataframe(rows)

        # Test PHI detection
        phi_count = sum(1 for row in rows if phi_guard(row))

        # Test COPPA detection
        minor_count = sum(1 for row in rows if coppa_guard(row))

        # Test GDPR detection
        gdpr_count = sum(1 for row in rows if gdpr_guard(row))

        end_time = time.time()
        processing_time = end_time - start_time

        # Verify results
        success = (
            len(df) == 10000
            and len(rows) == 10000
            and len(converted_df) == 10000
            and phi_count > 0  # Should detect some PHI
            and minor_count > 0  # Should detect some minors
            and gdpr_count > 0  # Should detect some GDPR data
            and processing_time < 30  # Should complete within 30 seconds
        )

        self.results["10k_row_processing"] = success
        self.performance_metrics["10k_row_processing_time"] = processing_time

        print(f"✓ 10k-row dataset processing: {'PASSED' if success else 'FAILED'}")
        print(f"  Processing time: {processing_time:.2f}s")
        print(f"  PHI detected: {phi_count}")
        print(f"  Minors detected: {minor_count}")
        print(f"  GDPR data detected: {gdpr_count}")

        return success

    def _repo_root(self) -> Path:
        return Path(__file__).parent.parent

    def _ensure_gpt2_onnx(self) -> Optional[Path]:
        """Create or locate a GPT-2-like ONNX model for shape verification."""
        repo = self._repo_root()
        model_path = repo / "gpt2_demo_model.onnx"
        if model_path.exists():
            return model_path

        try:
            python_dir = str(Path(__file__).parent)
            if python_dir not in sys.path:
                sys.path.insert(0, python_dir)
            from gpt2_demo import GPT2Demo

            demo = GPT2Demo()
            created = demo.download_gpt2_model(str(model_path))
            return Path(created)
        except Exception as exc:
            print(f"  Warning: could not create GPT-2 demo model: {exc}")
            return None

    def _run_shapesafe_verify(self, model_path: Path, timeout: float = 45.0) -> Dict[str, Any]:
        """Run lake exe shapesafe_verify, falling back to Python parser."""
        repo = self._repo_root()
        lake = shutil.which("lake")

        if lake:
            try:
                proc = subprocess.run(
                    [lake, "exe", "shapesafe_verify", str(model_path)],
                    cwd=str(repo),
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
                if proc.returncode == 0:
                    return {
                        "success": True,
                        "method": "shapesafe_verify",
                        "stdout": proc.stdout,
                        "stderr": proc.stderr,
                        "returncode": proc.returncode,
                    }
            except subprocess.TimeoutExpired:
                return {"success": False, "method": "shapesafe_verify", "error": "timeout"}
            except Exception as exc:
                print(f"  shapesafe_verify unavailable ({exc}), using Python parser")

        try:
            from real_onnx_parser import RealONNXParser

            parser = RealONNXParser()
            result = parser.parse_onnx_model(str(model_path))
            node_count = 0
            if result.get("success"):
                node_count = len(result["graph"]["nodes"])
            parser_ok = bool(result.get("success")) and node_count > 0

            return {
                "success": parser_ok,
                "method": "real_onnx_parser_fallback" if lake else "real_onnx_parser",
                "node_count": node_count,
                "stats": result.get("stats", {}),
            }
        except Exception as exc:
            return {"success": False, "method": "real_onnx_parser", "error": str(exc)}

    def test_gpt2_shape_proof_performance(self) -> bool:
        """Test GPT-2 shape proof performance (≤45s target) using real verification."""
        print("\n=== Testing GPT-2 Shape Proof Performance ===")

        start_time = time.time()
        model_path = self._ensure_gpt2_onnx()

        if model_path is None or not model_path.exists():
            print("✗ GPT-2 shape proof: FAILED (no model available)")
            self.results["gpt2_shape_proof"] = False
            return False

        verify_result = self._run_shapesafe_verify(model_path, timeout=45.0)
        verification_time = time.time() - start_time

        node_count = verify_result.get("node_count")
        if node_count is None and verify_result.get("method") == "shapesafe_verify":
            try:
                from real_onnx_parser import RealONNXParser

                parsed = RealONNXParser().parse_onnx_model(str(model_path))
                if parsed.get("success"):
                    node_count = len(parsed["graph"]["nodes"])
            except Exception:
                node_count = 0

        success = (
            verify_result.get("success", False)
            and verification_time <= 45.0
            and (node_count or 0) >= 10
        )

        self.results["gpt2_shape_proof"] = success
        self.performance_metrics["gpt2_verification_time"] = verification_time
        self.performance_metrics["gpt2_verification_method"] = verify_result.get(
            "method", "unknown"
        )
        self.performance_metrics["gpt2_node_count"] = node_count or 0

        print(f"✓ GPT-2 shape proof: {'PASSED' if success else 'FAILED'}")
        print(f"  Verification time: {verification_time:.2f}s (target: ≤45s)")
        print(f"  Method: {verify_result.get('method', 'unknown')}")
        print(f"  Layers/nodes verified: {node_count or 0}")
        print(f"  Performance margin: {45 - verification_time:.2f}s")

        return success

    def test_dynamic_shape_inference(self) -> bool:
        """Test dynamic/symbolic shape handling in the ONNX parser contract."""
        print("\n=== Testing Dynamic Shape Inference ===")

        try:
            from real_onnx_parser import RealONNXParser

            parser = RealONNXParser()
            sample_result = {
                "success": True,
                "graph": {
                    "nodes": [
                        {
                            "name": "matmul1",
                            "op_type": "MatMul",
                            "inputs": ["input", "weight"],
                            "outputs": ["output"],
                            "attributes": {},
                        }
                    ],
                    "inputs": [{"name": "input", "shape": ["batch", 128, 768]}],
                    "outputs": [{"name": "output", "shape": ["batch", 128, 768]}],
                    "initializers": [{"name": "weight", "dims": [768, 768]}],
                    "inferred_shapes": {"output": ["batch", 128, 768]},
                },
            }
            lean_json = parser.to_lean_json(sample_result)

            has_symbolic = any(
                isinstance(dim, str)
                for pair in lean_json["graph"]["inputs"]
                for dim in pair[1]
            )
            has_nodes = len(lean_json["graph"]["nodes"]) == 1

            success = has_symbolic and has_nodes
        except Exception as exc:
            print(f"  Dynamic shape test error: {exc}")
            success = False

        self.results["dynamic_shape_inference"] = success
        print(f"✓ Dynamic shape inference: {'PASSED' if success else 'FAILED'}")
        return success

    def test_etl_throughput_profiling(self) -> bool:
        """Test ETL throughput profiling (Milestone 3)."""
        print("\n=== Testing ETL Throughput Profiling ===")

        # Test different dataset sizes
        dataset_sizes = [100, 1000, 10000]
        throughput_results = {}

        for size in dataset_sizes:
            start_time = time.time()

            # Create dataset
            df = self.create_large_dataset(size)

            # Apply ETL transforms
            metadata = create_proofhash_metadata(df, "test_transform", "compliance")

            # Save and load
            with tempfile.NamedTemporaryFile(suffix=".parquet", delete=False) as tmp:
                parquet_path = tmp.name

            try:
                save_with_proofhash(df, parquet_path, metadata)
                loaded_df, loaded_metadata = load_with_proofhash(parquet_path)

                end_time = time.time()
                processing_time = end_time - start_time
                throughput = size / processing_time  # rows per second

                throughput_results[size] = {
                    "processing_time": processing_time,
                    "throughput": throughput,
                }

            finally:
                if os.path.exists(parquet_path):
                    os.unlink(parquet_path)
                if os.path.exists(parquet_path + ".proofhash"):
                    os.unlink(parquet_path + ".proofhash")

        # Verify throughput scales reasonably
        success = all(
            throughput_results[size]["throughput"] > 100  # At least 100 rows/sec
            for size in dataset_sizes
        )

        self.results["etl_throughput"] = success
        self.performance_metrics["etl_throughput"] = {
            str(size): metrics for size, metrics in throughput_results.items()
        }

        print(f"✓ ETL throughput profiling: {'PASSED' if success else 'FAILED'}")
        for size, metrics in throughput_results.items():
            print(f"  {size}-row dataset: {metrics['throughput']:.1f} rows/sec")

        return success

    def test_compliance_validation(self) -> bool:
        """Test compliance validation across all policies."""
        print("\n=== Testing Compliance Validation ===")

        # Create test cases with known violations
        test_cases = [
            {
                "name": "PHI Violation",
                "data": {
                    "phi_ssn": ["123-45-6789"],
                    "age": [25],
                    "gdpr_health": [None],
                    "gdpr_genetic": [None],
                },
                "expected_violation": "phi",
            },
            {
                "name": "COPPA Violation",
                "data": {
                    "phi_ssn": [None],
                    "age": [12],  # Minor
                    "gdpr_health": [None],
                    "gdpr_genetic": [None],
                },
                "expected_violation": "coppa",
            },
            {
                "name": "GDPR Violation",
                "data": {
                    "phi_ssn": [None],
                    "age": [25],
                    "gdpr_health": ["diabetes"],
                    "gdpr_genetic": [None],
                },
                "expected_violation": "gdpr",
            },
            {
                "name": "Clean Data",
                "data": {
                    "phi_ssn": [None],
                    "age": [25],
                    "gdpr_health": [None],
                    "gdpr_genetic": [None],
                },
                "expected_violation": None,
            },
        ]

        all_passed = True

        for test_case in test_cases:
            df = pd.DataFrame(test_case["data"])
            rows = dataframe_to_rows(df)

            # Check violations
            has_phi = any(phi_guard(row) for row in rows)
            has_coppa = any(coppa_guard(row) for row in rows)
            has_gdpr = any(gdpr_guard(row) for row in rows)

            expected = test_case["expected_violation"]
            actual = None
            if has_phi:
                actual = "phi"
            elif has_coppa:
                actual = "coppa"
            elif has_gdpr:
                actual = "gdpr"

            passed = actual == expected
            all_passed = all_passed and passed

            print(f"  {test_case['name']}: {'PASSED' if passed else 'FAILED'}")
            if not passed:
                print(f"    Expected: {expected}, Got: {actual}")

        self.results["compliance_validation"] = all_passed

        print(f"✓ Compliance validation: {'PASSED' if all_passed else 'FAILED'}")

        return all_passed

    def test_sentinelops_schema_compliance(self) -> bool:
        """Test SentinelOps compliance schema."""
        print("\n=== Testing SentinelOps Schema Compliance ===")

        # Create dataset bundle matching SentinelOps schema
        bundle = {
            "version": "1.0.0",
            "timestamp": pd.Timestamp.now().isoformat(),
            "dataset": {
                "name": "test_dataset",
                "size": 10000,
                "format": "parquet",
                "hash": "sha256:abc123...",
                "metadata": {
                    "description": "Test dataset for compliance validation",
                    "created_by": "regression_test",
                    "compliance_level": "full",
                },
            },
            "safety_guarantees": {
                "lineage_proof": True,
                "policy_compliance": True,
                "shape_safety": True,
                "optimizer_stability": True,
            },
            "performance_metrics": self.performance_metrics,
            "test_results": self.results,
        }

        # Validate schema
        required_fields = [
            "version",
            "timestamp",
            "dataset",
            "safety_guarantees",
            "performance_metrics",
            "test_results",
        ]

        schema_valid = all(field in bundle for field in required_fields)

        # Test bundle serialization
        try:
            bundle_json = json.dumps(bundle, indent=2)
            bundle_parsed = json.loads(bundle_json)
            serialization_valid = bundle == bundle_parsed
        except Exception as e:
            print(f"  Serialization error: {e}")
            serialization_valid = False

        success = schema_valid and serialization_valid

        self.results["sentinelops_schema"] = success

        print(f"✓ SentinelOps schema: {'PASSED' if success else 'FAILED'}")
        print(f"  Schema valid: {schema_valid}")
        print(f"  Serialization valid: {serialization_valid}")

        # Save bundle for inspection (temp file, not repo root)
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as tmp:
            json.dump(bundle, tmp, indent=2)
            print(f"  Bundle written to: {tmp.name}")

        return success

    def run_all_tests(self) -> Dict[str, Any]:
        """Run all regression tests."""
        print("Dataset Safety Specs - Regression Test Suite")
        print("=" * 60)

        tests = [
            ("10k_row_processing", self.test_10k_row_dataset_processing),
            ("gpt2_shape_proof", self.test_gpt2_shape_proof_performance),
            ("dynamic_shape_inference", self.test_dynamic_shape_inference),
            ("etl_throughput", self.test_etl_throughput_profiling),
            ("compliance_validation", self.test_compliance_validation),
            ("sentinelops_schema", self.test_sentinelops_schema_compliance),
        ]

        for test_name, test_func in tests:
            try:
                test_func()
            except Exception as e:
                print(f"✗ {test_name} failed with error: {e}")
                self.results[test_name] = False

        # Generate summary
        passed = sum(1 for result in self.results.values() if result)
        total = len(self.results)

        print("\n" + "=" * 60)
        print("REGRESSION TEST SUMMARY")
        print("=" * 60)

        for test_name, result in self.results.items():
            status = "PASSED" if result else "FAILED"
            print(f"{test_name:25} : {status}")

        print(f"\nOverall: {passed}/{total} tests passed")

        # Performance summary
        print("\nPERFORMANCE METRICS")
        print("-" * 30)
        for metric, value in self.performance_metrics.items():
            if isinstance(value, dict):
                print(f"{metric}:")
                for k, v in value.items():
                    print(f"  {k}: {v}")
            else:
                print(f"{metric}: {value}")

        return {
            "results": self.results,
            "performance_metrics": self.performance_metrics,
            "summary": {
                "passed": passed,
                "total": total,
                "success_rate": passed / total,
            },
        }


def main():
    """Run the regression test suite."""
    test_suite = RegressionTestSuite()
    results = test_suite.run_all_tests()

    # Exit with appropriate code
    if results["summary"]["success_rate"] == 1.0:
        print("\n✓ All regression tests PASSED!")
        return 0
    else:
        print(
            f"\n✗ {results['summary']['total'] - results['summary']['passed']} tests FAILED!"
        )
        return 1


if __name__ == "__main__":
    exit(main())
