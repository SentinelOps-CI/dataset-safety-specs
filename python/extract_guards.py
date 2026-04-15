#!/usr/bin/env python3
"""
Guard extraction entrypoint.

This script preserves backwards compatibility while enforcing Lean-first generation.
"""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class GuardExtractionResult:
    success: bool
    return_code: int
    command: str
    error: str = ""


class GuardExtractor:
    """Runs the canonical Lean extraction pipeline."""

    def __init__(self) -> None:
        self.logger = logging.getLogger("GuardExtractor")

    def extract_all_guards(self) -> Dict[str, Any]:
        command = ["lake", "exe", "extract_guard"]
        self.logger.info("Running canonical Lean guard extraction: %s", " ".join(command))
        result = subprocess.run(command, check=False)
        payload = GuardExtractionResult(
            success=result.returncode == 0,
            return_code=result.returncode,
            command=" ".join(command),
            error="" if result.returncode == 0 else "Lean extraction command failed.",
        )
        return payload.__dict__

def main():
    """Main function."""
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    extractor = GuardExtractor()
    result = extractor.extract_all_guards()
    if result["success"]:
        print("Guard extraction completed through Lean canonical pipeline.")
        return 0
    print(f"Guard extraction failed: {result.get('error')}")
    return 1


if __name__ == "__main__":
    exit(main())
