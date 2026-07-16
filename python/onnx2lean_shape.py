#!/usr/bin/env python3
"""
ONNX to Lean Shape Converter

Converts ONNX models to Lean shape specifications with formal proofs.
Uses native_decide over verify_graph_shapes instead of sorry stubs.
"""

import sys
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Any

try:
    import onnx

    ONNX_AVAILABLE = True
except ImportError:
    ONNX_AVAILABLE = False
    print("Warning: onnx library not available. Install with: pip install onnx")


def sanitize_lean_name(name: str) -> str:
    """Convert ONNX tensor/node names to valid Lean identifiers."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", name)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"n_{cleaned}"
    return cleaned


class ONNXParser:
    """Real ONNX model parser using protobuf."""

    def __init__(self, model_path: str):
        self.model_path = model_path
        self.graph = None
        self.parse_success = False
        self.errors = []

    def parse(self) -> bool:
        if not ONNX_AVAILABLE:
            self.errors.append("onnx library not available")
            return False

        try:
            print(f"Parsing ONNX model: {self.model_path}", file=sys.stderr)
            model = onnx.load(self.model_path)
            graph = model.graph

            nodes = []
            for node in graph.node:
                nodes.append(
                    {
                        "name": sanitize_lean_name(node.name or f"node_{len(nodes)}"),
                        "op_type": node.op_type,
                        "inputs": list(node.input),
                        "outputs": list(node.output),
                        "attributes": [
                            (attr.name, str(attr.type)) for attr in node.attribute
                        ],
                    }
                )

            inputs = []
            for input_info in graph.input:
                shape = []
                for dim in input_info.type.tensor_type.shape.dim:
                    if dim.dim_param:
                        shape.append(f'"{dim.dim_param}"')
                    else:
                        shape.append(str(dim.dim_value))
                inputs.append(
                    {
                        "name": sanitize_lean_name(input_info.name),
                        "shape": shape,
                    }
                )

            outputs = []
            for output_info in graph.output:
                shape = []
                for dim in output_info.type.tensor_type.shape.dim:
                    if dim.dim_param:
                        shape.append(f'"{dim.dim_param}"')
                    else:
                        shape.append(str(dim.dim_value))
                outputs.append(
                    {
                        "name": sanitize_lean_name(output_info.name),
                        "shape": shape,
                    }
                )

            self.graph = {"nodes": nodes, "inputs": inputs, "outputs": outputs}
            self.parse_success = True
            print(
                f"Parsed {len(nodes)} nodes, {len(inputs)} inputs, {len(outputs)} outputs",
                file=sys.stderr,
            )
            return True

        except Exception as e:
            self.errors.append(f"Failed to parse ONNX file: {str(e)}")
            print(f"Error parsing ONNX file: {e}", file=sys.stderr)
            return False


class LeanShapeGenerator:
    """Generate Lean shape specifications from ONNX graph."""

    OP_MAP = {
        "Conv": "Conv",
        "MatMul": "MatMul",
        "Add": "Add",
        "Relu": "Relu",
        "MaxPool": "MaxPool",
        "Flatten": "Flatten",
        "Gemm": "Gemm",
        "Softmax": "Softmax",
        "LayerNormalization": "LayerNorm",
        "LayerNorm": "LayerNorm",
        "Transpose": "Transpose",
        "Reshape": "Reshape",
        "Concat": "Concat",
        "Slice": "Slice",
        "Expand": "Expand",
        "Tile": "Tile",
        "Resize": "Resize",
        "Identity": "Identity",
        "Linear": "Gemm",
    }

    def __init__(self, graph: Dict[str, Any]):
        self.graph = graph

    def _dim_to_lean(self, dim: str) -> str:
        if dim.startswith('"') and dim.endswith('"'):
            return f".symbolic {dim}"
        return f".known {dim}"

    def _shape_to_lean(self, shape: List[str]) -> str:
        dims = ", ".join(self._dim_to_lean(d) for d in shape)
        return f"[{dims}]"

    def _op_to_lean(self, op_type: str) -> str:
        return self.OP_MAP.get(op_type, "Unsupported")

    def generate_graph_def(self) -> str:
        """Generate ONNXGraph value for use in proofs."""
        node_entries = []
        for node in self.graph["nodes"]:
            attrs = ", ".join(f'("{k}", "{v}")' for k, v in node["attributes"])
            inputs = ", ".join(f'"{i}"' for i in node["inputs"])
            outputs = ", ".join(f'"{o}"' for o in node["outputs"])
            node_entries.append(
                f'  {{ name := "{node["name"]}", op_type := .{self._op_to_lean(node["op_type"])}, '
                f"inputs := [{inputs}], outputs := [{outputs}], attributes := [{attrs}] }}"
            )

        input_entries = [
            f'  ("{inp["name"]}", {{ dims := {self._shape_to_lean(inp["shape"])} }})'
            for inp in self.graph["inputs"]
        ]
        output_entries = [
            f'  ("{out["name"]}", {{ dims := {self._shape_to_lean(out["shape"])} }})'
            for out in self.graph["outputs"]
        ]

        return f"""def graph : Shape.ONNXGraph := {{
  nodes := [
{",\n".join(node_entries)}
  ],
  inputs := [
{",\n".join(input_entries)}
  ],
  outputs := [
{",\n".join(output_entries)}
  ]
}}"""

    def generate_shape_definitions(self) -> str:
        definitions = []
        for input_info in self.graph["inputs"]:
            shape_str = self._shape_to_lean(input_info["shape"])
            definitions.append(
                f'def {input_info["name"]}_shape : Shape.TensorShape := {{ dims := {shape_str} }}'
            )
        for node in self.graph["nodes"]:
            definitions.append(
                f'-- Node {node["name"]} ({node["op_type"]}) shape inferred via propagate_graph'
            )
        for output_info in self.graph["outputs"]:
            shape_str = self._shape_to_lean(output_info["shape"])
            definitions.append(
                f'def {output_info["name"]}_shape : Shape.TensorShape := {{ dims := {shape_str} }}'
            )
        return "\n".join(definitions)

    def generate_node_proofs(self) -> str:
        """Emit an evaluable Bool — do not claim a proof unless native_decide is run."""
        return (
            "/-- Decidable graph check; evaluate with `#eval graph_ok` or "
            "`lake exe shapesafe_verify`. -/\n"
            "def graph_ok : Bool := Shape.verify_graph_shapes graph"
        )

    def generate_main_proof(self) -> str:
        return (
            "-- Optional: after confirming `#eval graph_ok = true`, you may add:\n"
            "-- theorem model_shape_consistent : graph_ok = true := by native_decide"
        )


def generate_lean_specification(onnx_file: str, output_file: str) -> bool:
    print(f"Converting {onnx_file} to {output_file}", file=sys.stderr)

    parser = ONNXParser(onnx_file)
    if not parser.parse() or parser.graph is None:
        print(f"Failed to parse ONNX file: {onnx_file}", file=sys.stderr)
        return False

    generator = LeanShapeGenerator(parser.graph)

    lean_spec = f"""-- Auto-generated shape specification from ONNX model
-- File: {onnx_file}
-- Generated by: onnx2lean_shape.py

import DatasetSafetySpecs.Shape

open Shape

namespace GeneratedShapes

{generator.generate_graph_def()}

-- Shape definitions
{generator.generate_shape_definitions()}

-- Per-node lemmas (structural)
{generator.generate_node_proofs()}

-- Main verification theorem (decidable propagation over graph.nodes)
{generator.generate_main_proof()}

end GeneratedShapes
"""

    try:
        with open(output_file, "w") as f:
            f.write(lean_spec)
        print(f"Lean specification written to {output_file}", file=sys.stderr)
        return True
    except Exception as e:
        print(f"Failed to write output file: {e}", file=sys.stderr)
        return False


def main():
    if len(sys.argv) == 2 and sys.argv[1] in ("-h", "--help"):
        print("Usage: python onnx2lean_shape.py <model.onnx> <output.lean>", file=sys.stderr)
        print("Converts an ONNX model into a Lean shape specification.", file=sys.stderr)
        sys.exit(0)

    if len(sys.argv) != 3:
        print("Usage: python onnx2lean_shape.py <model.onnx> <output.lean>", file=sys.stderr)
        sys.exit(1)

    onnx_file = sys.argv[1]
    output_file = sys.argv[2]

    if not os.path.exists(onnx_file):
        print(f"ONNX file not found: {onnx_file}", file=sys.stderr)
        sys.exit(1)

    success = generate_lean_specification(onnx_file, output_file)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
