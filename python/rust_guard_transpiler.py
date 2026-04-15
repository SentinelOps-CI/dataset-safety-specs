#!/usr/bin/env python3
"""
Legacy compatibility wrapper for guard extraction.

Guard generation is now Lean-first and must be executed via:
    lake exe extract_guard
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path
from typing import Any, Dict, List


class RustGuardTranspiler:
    """
    Deprecated compatibility shim.

    This class intentionally avoids implementing a parallel transpilation pipeline.
    It exists only to preserve older imports while redirecting generation to Lean.
    """

    def __init__(self) -> None:
        self._stats: Dict[str, Any] = {
            "predicates_processed": 0,
            "functions_generated": 0,
            "errors": 0,
            "warnings": 1,
            "mode": "lean-first",
        }

    def transpile_predicates(self, predicates: List[Dict[str, Any]]) -> str:
        self._stats["predicates_processed"] = len(predicates)
        self._stats["warnings"] = 1
        return (
            "// Deprecated direct transpilation path.\n"
            "// Use `lake exe extract_guard` as the single source of truth.\n"
        )

    def generate_complete_crate(
        self, predicates: List[Dict[str, Any]], output_dir: str
    ) -> bool:
        self._stats["predicates_processed"] = len(predicates)
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(["lake", "exe", "extract_guard"], check=False)
        if result.returncode != 0:
            self._stats["errors"] += 1
            return False
        return True

    def get_transpilation_stats(self) -> Dict[str, Any]:
        return self._stats.copy()


def transpile_lean_predicates(
    predicates: List[Dict[str, Any]], output_dir: str
) -> bool:
    transpiler = RustGuardTranspiler()
    return transpiler.generate_complete_crate(predicates, output_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description="Legacy Rust guard transpiler shim")
    parser.add_argument("--output", type=str, default="extracted/rust")
    parser.parse_args()
    result = subprocess.run(["lake", "exe", "extract_guard"], check=False)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
