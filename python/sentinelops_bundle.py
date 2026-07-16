#!/usr/bin/env python3
"""
SentinelOps Compliance Bundle Generator

Generates compliance bundles matching SentinelOps schema for:
- Dataset bundles with safety guarantees
- Performance metrics and audit trails
- Compliance validation reports
"""

import json
import time
import hashlib
import zipfile
from pathlib import Path
from typing import Dict, List, Any, Optional, Union
from dataclasses import dataclass, asdict
import pandas as pd

from ds_guard import (
    save_with_proofhash,
    load_with_proofhash,
    create_proofhash_metadata,
    dataframe_to_rows,
    Row,
    phi_guard,
    coppa_guard,
    gdpr_guard,
)


@dataclass
class SentinelOpsBundle:
    """SentinelOps compliance bundle structure."""

    version: str
    timestamp: str
    dataset: Dict[str, Any]
    safety_guarantees: Dict[str, bool]
    performance_metrics: Dict[str, Any]
    audit_trail: Dict[str, Any]
    compliance_report: Dict[str, Any]
    model_assets: List[str]
    schema_version: str = "1.0.0"


@dataclass
class ComplianceReport:
    """Compliance validation report."""

    overall_compliance: bool
    phi_compliance: bool
    coppa_compliance: bool
    gdpr_compliance: bool
    shape_safety: bool
    optimizer_stability: bool
    violations: List[Dict[str, Any]]
    recommendations: List[str]


class SentinelOpsBundleGenerator:
    """Generator for SentinelOps compliance bundles."""

    def __init__(self):
        self.schema_version = "1.0.0"
        self.required_fields = [
            "version",
            "timestamp",
            "dataset",
            "safety_guarantees",
            "performance_metrics",
            "audit_trail",
            "compliance_report",
        ]

    def create_dataset_bundle(
        self,
        dataset_path: str,
        dataset_name: str,
        dataset_format: str = "parquet",
        compliance_level: str = "strict",
        verified_model_path: Optional[str] = None,
        shape_verification_passed: bool = False,
    ) -> SentinelOpsBundle:
        """Create a complete SentinelOps compliance bundle.

        ``shape_verification_passed`` must be True only after an external
        fail-closed shape check (e.g. ``lake exe shapesafe_verify``) succeeded
        for ``verified_model_path``. Path existence alone is not evidence.
        """

        # Load dataset
        df, metadata = load_with_proofhash(dataset_path)

        # Generate safety guarantees
        safety_guarantees = self._generate_safety_guarantees(
            df,
            metadata,
            verified_model_path=verified_model_path,
            shape_verification_passed=shape_verification_passed,
        )

        # Generate performance metrics
        performance_metrics = self._generate_performance_metrics(df)

        # Generate audit trail
        audit_trail = self._generate_audit_trail(dataset_path, df, metadata)

        # Generate compliance report
        compliance_report = self._generate_compliance_report(
            df,
            compliance_level,
            metadata,
            verified_model_path=verified_model_path,
            shape_verification_passed=shape_verification_passed,
        )

        # Create bundle
        bundle = SentinelOpsBundle(
            version="1.0.0",
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            dataset={
                "name": dataset_name,
                "path": dataset_path,
                "format": dataset_format,
                "size": len(df),
                "hash": self._calculate_dataset_hash(df),
                "metadata": metadata.to_dict() if metadata else {},
                "compliance_level": compliance_level,
            },
            safety_guarantees=safety_guarantees,
            performance_metrics=performance_metrics,
            audit_trail=audit_trail,
            compliance_report=asdict(compliance_report),
            model_assets=[],  # Will be populated if models are associated
        )

        return bundle

    @staticmethod
    def _shape_safety_evidence(
        verified_model_path: Optional[str],
        shape_verification_passed: bool,
    ) -> bool:
        """Shape safety requires explicit verification success plus a real model path."""
        if not shape_verification_passed or verified_model_path is None:
            return False
        return Path(verified_model_path).is_file()

    def _generate_safety_guarantees(
        self,
        df: pd.DataFrame,
        metadata: Optional[Any],
        verified_model_path: Optional[str] = None,
        shape_verification_passed: bool = False,
    ) -> Dict[str, bool]:
        """Generate safety guarantees backed by measured evidence only."""
        from ds_guard.data_integration import verify_proofhash_metadata

        rows = dataframe_to_rows(df)
        counts = self._scan_policy_violations(rows)
        phi_violations = counts["phi"]
        coppa_violations = counts["coppa"]
        gdpr_violations = counts["gdpr"]

        lineage_proof = (
            metadata is not None and verify_proofhash_metadata(metadata)
        )
        shape_safety = self._shape_safety_evidence(
            verified_model_path, shape_verification_passed
        )

        return {
            "lineage_proof": lineage_proof,
            "policy_compliance": phi_violations == 0
            and coppa_violations == 0
            and gdpr_violations == 0,
            "shape_safety": shape_safety,
            "optimizer_stability": False,
            "phi_compliance": phi_violations == 0,
            "coppa_compliance": coppa_violations == 0,
            "gdpr_compliance": gdpr_violations == 0,
        }

    def _generate_performance_metrics(self, df: pd.DataFrame) -> Dict[str, Any]:
        """Generate performance metrics for the dataset."""
        start_time = time.time()

        rows = dataframe_to_rows(df)
        policy_start = time.time()
        counts = self._scan_policy_violations(rows)
        policy_time = time.time() - policy_start

        total_time = time.time() - start_time

        return {
            "dataset_size": len(df),
            "processing_time_seconds": total_time,
            "throughput_rows_per_second": len(df) / total_time if total_time > 0 else 0,
            "policy_scan_time": policy_time,
            "violations_detected": {
                "phi": counts["phi"],
                "coppa": counts["coppa"],
                "gdpr": counts["gdpr"],
            },
            "memory_usage_mb": self._estimate_memory_usage(df),
        }

    def _generate_audit_trail(
        self, dataset_path: str, df: pd.DataFrame, metadata: Optional[Any] = None
    ) -> Dict[str, Any]:
        """Generate audit trail for the dataset."""
        from ds_guard.data_integration import verify_proofhash_metadata

        lineage_checked = metadata is not None and verify_proofhash_metadata(metadata)
        return {
            "dataset_path": dataset_path,
            "processing_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "operations_performed": [
                "dataset_loaded",
                "safety_checks_executed",
                "compliance_validation_completed",
                "bundle_generated",
            ],
            "checks_performed": {
                "phi_detection": True,
                "coppa_detection": True,
                "gdpr_detection": True,
                "lineage_proofhash_verification": lineage_checked,
                "shape_verification": False,
            },
            "user": "sentinelops_bundle_generator",
            "version": "1.0.0",
        }

    def _generate_compliance_report(
        self,
        df: pd.DataFrame,
        compliance_level: str,
        metadata: Optional[Any] = None,
        verified_model_path: Optional[str] = None,
        shape_verification_passed: bool = False,
    ) -> ComplianceReport:
        """Generate compliance validation report.

        PHI and COPPA never use soft thresholds — zero violations required.
        Moderate/permissive may only relax GDPR special-category tolerance.
        """
        rows = dataframe_to_rows(df)
        detailed = self._scan_policy_violations(rows, include_indices=True)
        phi_violations = detailed["phi_indices"]
        coppa_violations = detailed["coppa_indices"]
        gdpr_violations = detailed["gdpr_indices"]

        # PHI / COPPA: always fail-closed (zero tolerance)
        phi_compliant = len(phi_violations) == 0
        coppa_compliant = len(coppa_violations) == 0

        # GDPR: threshold only for non-strict levels (documented honesty)
        if compliance_level == "strict":
            gdpr_compliant = len(gdpr_violations) == 0
        elif compliance_level == "moderate":
            gdpr_compliant = len(gdpr_violations) <= len(rows) * 0.05
        else:  # permissive / unknown
            gdpr_compliant = len(gdpr_violations) <= len(rows) * 0.10

        overall_compliant = phi_compliant and coppa_compliant and gdpr_compliant

        # Generate violations list
        violations = []
        if phi_violations:
            violations.append(
                {
                    "type": "phi",
                    "indices": phi_violations,
                    "count": len(phi_violations),
                    "severity": "high",
                }
            )
        if coppa_violations:
            violations.append(
                {
                    "type": "coppa",
                    "indices": coppa_violations,
                    "count": len(coppa_violations),
                    "severity": "critical",
                }
            )
        if gdpr_violations:
            violations.append(
                {
                    "type": "gdpr",
                    "indices": gdpr_violations,
                    "count": len(gdpr_violations),
                    "severity": "high",
                }
            )

        # Generate recommendations
        recommendations = []
        if not phi_compliant:
            recommendations.append("Remove or mask PHI data before processing")
        if not coppa_compliant:
            recommendations.append("Remove data from users under 13 years old")
        if not gdpr_compliant:
            recommendations.append("Review GDPR special category data handling")
        if compliance_level != "strict":
            recommendations.append(
                f"compliance_level={compliance_level!r} softens GDPR thresholds only; "
                "PHI/COPPA remain zero-tolerance"
            )

        if overall_compliant:
            recommendations.append("Dataset meets configured policy scan thresholds")

        shape_safety = self._shape_safety_evidence(
            verified_model_path, shape_verification_passed
        )

        return ComplianceReport(
            overall_compliance=overall_compliant,
            phi_compliance=phi_compliant,
            coppa_compliance=coppa_compliant,
            gdpr_compliance=gdpr_compliant,
            shape_safety=shape_safety,
            optimizer_stability=False,
            violations=violations,
            recommendations=recommendations,
        )

    def _calculate_dataset_hash(self, df: pd.DataFrame) -> str:
        """Calculate SHA256 hash of dataset content."""
        hasher = hashlib.sha256()
        for row in df.itertuples(index=False, name=None):
            hasher.update(json.dumps(row, sort_keys=True, default=str).encode())
        return hasher.hexdigest()

    def _scan_policy_violations(
        self, rows: List[Row], include_indices: bool = False
    ) -> Dict[str, Any]:
        phi_indices: List[int] = []
        coppa_indices: List[int] = []
        gdpr_indices: List[int] = []
        for idx, row in enumerate(rows):
            if phi_guard(row):
                phi_indices.append(idx)
            if coppa_guard(row):
                coppa_indices.append(idx)
            if gdpr_guard(row):
                gdpr_indices.append(idx)

        result: Dict[str, Any] = {
            "phi": len(phi_indices),
            "coppa": len(coppa_indices),
            "gdpr": len(gdpr_indices),
        }
        if include_indices:
            result.update(
                {
                    "phi_indices": phi_indices,
                    "coppa_indices": coppa_indices,
                    "gdpr_indices": gdpr_indices,
                }
            )
        return result

    def _estimate_memory_usage(self, df: pd.DataFrame) -> float:
        """Estimate memory usage in MB."""
        try:
            return df.memory_usage(deep=True).sum() / 1024 / 1024
        except:
            return len(df) * 0.001  # Rough estimate: 1KB per row

    def validate_bundle(self, bundle: SentinelOpsBundle) -> Dict[str, Any]:
        """Validate bundle against SentinelOps schema."""
        validation_result = {"valid": True, "errors": [], "warnings": []}

        # Check required fields
        bundle_dict = asdict(bundle)
        for field in self.required_fields:
            if field not in bundle_dict:
                validation_result["valid"] = False
                validation_result["errors"].append(f"Missing required field: {field}")

        # Check schema version
        if bundle.schema_version != self.schema_version:
            validation_result["warnings"].append(
                f"Schema version mismatch: expected {self.schema_version}, got {bundle.schema_version}"
            )

        # Check timestamp format
        try:
            time.strptime(bundle.timestamp, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            validation_result["errors"].append("Invalid timestamp format")
            validation_result["valid"] = False

        # Check dataset information
        if not bundle.dataset.get("name"):
            validation_result["errors"].append("Dataset name is required")
            validation_result["valid"] = False

        if not bundle.dataset.get("hash"):
            validation_result["errors"].append("Dataset hash is required")
            validation_result["valid"] = False

        # Check safety guarantees
        required_guarantees = [
            "lineage_proof",
            "policy_compliance",
            "shape_safety",
            "optimizer_stability",
        ]
        for guarantee in required_guarantees:
            if guarantee not in bundle.safety_guarantees:
                validation_result["errors"].append(
                    f"Missing safety guarantee: {guarantee}"
                )
                validation_result["valid"] = False

        return validation_result

    def export_bundle(self, bundle: SentinelOpsBundle, output_path: str) -> bool:
        """Export bundle to file."""
        try:
            # Validate bundle first
            validation = self.validate_bundle(bundle)
            if not validation["valid"]:
                print(f"Bundle validation failed: {validation['errors']}")
                return False

            # Create output directory if needed
            output_dir = Path(output_path).parent
            output_dir.mkdir(parents=True, exist_ok=True)

            # Export as JSON
            with open(output_path, "w") as f:
                json.dump(asdict(bundle), f, indent=2)

            return True
        except Exception as e:
            print(f"Failed to export bundle: {e}")
            return False

    def create_zipped_bundle(
        self, bundle: SentinelOpsBundle, dataset_path: str, output_path: str
    ) -> bool:
        """Create a zipped bundle containing the compliance report and dataset."""
        try:
            # Validate bundle
            validation = self.validate_bundle(bundle)
            if not validation["valid"]:
                print(f"Bundle validation failed: {validation['errors']}")
                return False

            # Create temporary bundle file
            bundle_json = asdict(bundle)
            bundle_path = output_path.replace(".zip", "_bundle.json")

            with open(bundle_path, "w") as f:
                json.dump(bundle_json, f, indent=2)

            # Create zip file
            with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zipf:
                # Add bundle JSON
                zipf.write(bundle_path, "compliance_bundle.json")

                # Add dataset file
                if Path(dataset_path).exists():
                    zipf.write(dataset_path, Path(dataset_path).name)

                # Add README
                readme_content = f"""# SentinelOps Compliance Bundle

Generated: {bundle.timestamp}
Dataset: {bundle.dataset['name']}
Compliance Level: {bundle.dataset['compliance_level']}

## Contents
- compliance_bundle.json: Full compliance report
- {Path(dataset_path).name}: Dataset file

## Safety Guarantees
- Lineage Proof: {bundle.safety_guarantees['lineage_proof']}
- Policy Compliance: {bundle.safety_guarantees['policy_compliance']}
- Shape Safety: {bundle.safety_guarantees['shape_safety']}
- Optimizer Stability: {bundle.safety_guarantees['optimizer_stability']}

## Compliance Status
Overall Compliance: {bundle.compliance_report['overall_compliance']}
"""
                zipf.writestr("README.md", readme_content)

            # Clean up temporary file
            Path(bundle_path).unlink()

            return True
        except Exception as e:
            print(f"Failed to create zipped bundle: {e}")
            return False


def create_sentinelops_bundle(
    dataset_path: str,
    dataset_name: str,
    output_path: str,
    compliance_level: str = "strict",
    create_zip: bool = True,
) -> bool:
    """Convenience function to create and export a SentinelOps bundle."""

    generator = SentinelOpsBundleGenerator()

    # Create bundle
    bundle = generator.create_dataset_bundle(
        dataset_path=dataset_path,
        dataset_name=dataset_name,
        compliance_level=compliance_level,
    )

    # Validate bundle
    validation = generator.validate_bundle(bundle)
    if not validation["valid"]:
        print(f"Bundle validation failed: {validation['errors']}")
        return False

    # Export bundle
    if create_zip:
        return generator.create_zipped_bundle(bundle, dataset_path, output_path)
    else:
        return generator.export_bundle(bundle, output_path)


# Example usage
if __name__ == "__main__":
    # Example: Create a compliance bundle
    success = create_sentinelops_bundle(
        dataset_path="test_dataset.parquet",
        dataset_name="test_dataset",
        output_path="sentinelops_bundle.zip",
        compliance_level="strict",
    )

    if success:
        print("✓ SentinelOps compliance bundle created successfully!")
    else:
        print("✗ Failed to create compliance bundle")
