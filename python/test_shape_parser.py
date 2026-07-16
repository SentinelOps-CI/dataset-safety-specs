#!/usr/bin/env python3
"""Unit tests for ONNX parser ↔ Lean JSON contract (Phase 4)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from real_onnx_parser import RealONNXParser


def test_lean_json_stdout_format():
    """Parser contract uses graph wrapper with list-of-pairs for named shapes."""
    parser = RealONNXParser()
    payload = parser.to_lean_json(
        {
            "success": True,
            "graph": {
                "nodes": [
                    {
                        "name": "relu1",
                        "op_type": "Relu",
                        "inputs": ["x"],
                        "outputs": ["y"],
                        "attributes": {},
                    }
                ],
                "inputs": [{"name": "x", "shape": [1, 3, 28, 28]}],
                "outputs": [{"name": "y", "shape": [1, 3, 28, 28]}],
                "initializers": [],
                "inferred_shapes": {"y": [1, 3, 28, 28]},
            },
        }
    )
    assert payload["success"] is True
    assert payload["graph"]["inputs"][0] == ["x", [1, 3, 28, 28]]
    assert payload["graph"]["nodes"][0]["op_type"] == "Relu"
    json.dumps(payload)


def test_dynamic_shape_serialization():
    parser = RealONNXParser()
    payload = parser.to_lean_json(
        {
            "success": True,
            "graph": {
                "nodes": [],
                "inputs": [{"name": "input", "shape": ["batch", 768]}],
                "outputs": [],
                "initializers": [],
                "inferred_shapes": {},
            },
        }
    )
    assert payload["graph"]["inputs"][0][1][0] == "batch"


if __name__ == "__main__":
    test_lean_json_stdout_format()
    test_dynamic_shape_serialization()
    print("shape parser tests passed")
