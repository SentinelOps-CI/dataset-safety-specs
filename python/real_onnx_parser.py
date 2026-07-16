#!/usr/bin/env python3
"""
Real ONNX Parser

Real implementation using protobuf to parse ONNX files and extract computation graphs.
Emits Lean-compatible JSON on stdout; human-readable stats go to stderr.

Usage:
    python real_onnx_parser.py model.onnx
    python real_onnx_parser.py model.onnx output.json  # also write JSON to file
"""

import sys
import os
import json
import math
import time
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple, Union
import logging

try:
    import onnx
    from onnx import numpy_helper
    import numpy as np

    ONNX_AVAILABLE = True
except ImportError:
    ONNX_AVAILABLE = False


class RealONNXParser:
    """Real ONNX model parser using protobuf."""

    def __init__(self):
        self.logger = logging.getLogger("RealONNXParser")
        self.parsing_stats = {
            "parse_time": 0.0,
            "nodes_extracted": 0,
            "inputs_extracted": 0,
            "outputs_extracted": 0,
            "shape_inference_time": 0.0,
            "errors": [],
            "warnings": [],
        }
        self.shape_cache = {}

    def parse_onnx_model(self, model_path: str) -> Dict[str, Any]:
        """Parse ONNX model and extract computation graph."""
        if not ONNX_AVAILABLE:
            return self._handle_missing_onnx()

        start_time = time.time()

        try:
            self.logger.info(f"Parsing ONNX model: {model_path}")

            model = onnx.load(model_path)
            graph = model.graph

            nodes = self._extract_nodes(graph.node)
            inputs = self._extract_inputs(graph.input)
            outputs = self._extract_outputs(graph.output)
            initializers = self._extract_initializers(graph.initializer)

            shape_inference_start = time.time()
            inferred_shapes = self._infer_shapes(nodes, inputs, initializers)
            self.parsing_stats["shape_inference_time"] = (
                time.time() - shape_inference_start
            )

            computation_graph = {
                "nodes": nodes,
                "inputs": inputs,
                "outputs": outputs,
                "initializers": initializers,
                "inferred_shapes": inferred_shapes,
                "model_info": {
                    "ir_version": model.ir_version,
                    "producer_name": model.producer_name,
                    "producer_version": model.producer_version,
                    "domain": model.domain,
                    "model_version": model.model_version,
                    "doc_string": model.doc_string,
                },
            }

            self.parsing_stats["parse_time"] = time.time() - start_time
            self.parsing_stats["nodes_extracted"] = len(nodes)
            self.parsing_stats["inputs_extracted"] = len(inputs)
            self.parsing_stats["outputs_extracted"] = len(outputs)

            self.logger.info(
                f"Successfully parsed {len(nodes)} nodes, {len(inputs)} inputs, {len(outputs)} outputs"
            )

            return {
                "success": True,
                "graph": computation_graph,
                "stats": self.parsing_stats.copy(),
            }

        except Exception as e:
            error_msg = f"Failed to parse ONNX file: {str(e)}"
            self.logger.error(error_msg)
            self.parsing_stats["errors"].append(error_msg)
            return {
                "success": False,
                "error": error_msg,
                "stats": self.parsing_stats.copy(),
            }

    def to_lean_json(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """Convert parse result to Lean-compatible JSON contract."""
        if not result.get("success"):
            return {"success": False, "error": result.get("error", "parse failed")}

        graph = result["graph"]
        init_values = {
            init["name"]: init.get("int_values")
            for init in graph.get("initializers", [])
            if init.get("int_values") is not None
        }
        init_floats = {
            init["name"]: init.get("float_values")
            for init in graph.get("initializers", [])
            if init.get("float_values") is not None
        }

        lean_nodes = []
        for node in graph["nodes"]:
            attrs = dict(node.get("attributes", {}))
            op = node.get("op_type")
            inputs = node.get("inputs", [])
            # Reshape / Expand often take target dims from a constant initializer input
            if op in ("Reshape", "Expand") and len(inputs) >= 2:
                shape_name = inputs[1]
                if shape_name in init_values and "shape" not in attrs:
                    attrs["shape"] = {
                        "type": "INTS",
                        "value": init_values[shape_name],
                    }
            # Tile takes repeats from a constant initializer input
            if op == "Tile" and len(inputs) >= 2:
                reps_name = inputs[1]
                if reps_name in init_values and "repeats" not in attrs:
                    attrs["repeats"] = {
                        "type": "INTS",
                        "value": init_values[reps_name],
                    }
            # Resize: scales (floats) or sizes (ints) from initializer inputs.
            # ROI is lifted so Lean can fail-closed (ROI is not a shape driver).
            if op == "Resize":
                # ONNX Resize inputs: X, roi, scales, sizes (roi/scales/sizes optional)
                if len(inputs) >= 2 and inputs[1]:
                    if "roi" not in attrs:
                        if inputs[1] in init_floats:
                            attrs["roi"] = {
                                "type": "FLOATS",
                                "value": init_floats[inputs[1]],
                            }
                        elif inputs[1] in init_values:
                            attrs["roi"] = {
                                "type": "INTS",
                                "value": init_values[inputs[1]],
                            }
                        else:
                            # Named but non-constant ROI still marks presence.
                            attrs["roi"] = {"type": "STRING", "value": inputs[1]}
                if len(inputs) >= 3 and inputs[2]:
                    if inputs[2] in init_floats and "scales" not in attrs:
                        # Keep fractional floats as decimals for Lean parse_rat_scale_list;
                        # whole-number floats coerce to ints for stable printing.
                        raw = init_floats[inputs[2]]
                        coerced = []
                        for x in raw:
                            fx = float(x)
                            if abs(fx - round(fx)) < 1e-9 and fx > 0:
                                coerced.append(int(round(fx)))
                            else:
                                # Limit decimal places so Lean rational parse is exact.
                                coerced.append(round(fx, 6))
                        attrs["scales"] = {"type": "FLOATS", "value": coerced}
                    elif inputs[2] in init_values and "scales" not in attrs:
                        attrs["scales"] = {
                            "type": "INTS",
                            "value": init_values[inputs[2]],
                        }
                if len(inputs) >= 4 and inputs[3] and inputs[3] in init_values:
                    if "sizes" not in attrs:
                        attrs["sizes"] = {
                            "type": "INTS",
                            "value": init_values[inputs[3]],
                        }
            # Slice (opset 10+): starts/ends/axes from constant initializer inputs
            if op == "Slice" and len(inputs) >= 3:
                if inputs[1] in init_values and "starts" not in attrs:
                    attrs["starts"] = {
                        "type": "INTS",
                        "value": init_values[inputs[1]],
                    }
                if inputs[2] in init_values and "ends" not in attrs:
                    attrs["ends"] = {
                        "type": "INTS",
                        "value": init_values[inputs[2]],
                    }
                if len(inputs) >= 4 and inputs[3] in init_values and "axes" not in attrs:
                    attrs["axes"] = {
                        "type": "INTS",
                        "value": init_values[inputs[3]],
                    }
            lean_nodes.append(
                {
                    "name": node["name"],
                    "op_type": node["op_type"],
                    # ONNX optional inputs use ""; drop them so Lean lookup is fail-closed
                    # only on real missing tensors (not empty placeholders).
                    "inputs": [i for i in node["inputs"] if i],
                    "outputs": node["outputs"],
                    "attributes": self._lean_attributes(attrs),
                }
            )

        lean_graph = {
            "nodes": lean_nodes,
            "inputs": [
                [inp["name"], self._lean_shape(inp["shape"])]
                for inp in graph["inputs"]
            ],
            "outputs": [
                [out["name"], self._lean_shape(out["shape"])]
                for out in graph["outputs"]
            ],
            "initializers": [
                [init["name"], self._lean_shape(init["dims"])]
                for init in graph.get("initializers", [])
            ],
            "inferred_shapes": [
                [name, self._lean_shape(shape)]
                for name, shape in graph.get("inferred_shapes", {}).items()
            ],
        }
        return {"success": True, "graph": lean_graph}

    def _lean_shape(self, shape: List[Any]) -> List[Any]:
        """Convert shape list for Lean (ints or symbolic strings)."""
        out: List[Any] = []
        for dim in shape:
            if isinstance(dim, str):
                out.append(dim)
            elif isinstance(dim, int):
                out.append(dim)
            else:
                try:
                    out.append(int(dim))
                except (TypeError, ValueError):
                    out.append(str(dim))
        return out

    def _lean_attributes(self, attrs: Dict[str, Any]) -> List[List[str]]:
        """Flatten attributes to [[key, value], ...] for Lean parsing."""
        result: List[List[str]] = []
        for key, val in attrs.items():
            if isinstance(val, dict) and "value" in val:
                raw = val["value"]
                if isinstance(raw, list):
                    result.append([key, ",".join(str(x) for x in raw)])
                else:
                    result.append([key, str(raw)])
            else:
                result.append([key, str(val)])
        return result

    def _extract_nodes(self, graph_nodes) -> List[Dict[str, Any]]:
        """Extract nodes from ONNX graph."""
        nodes = []

        for i, node in enumerate(graph_nodes):
            node_info = {
                "index": i,
                "name": node.name or f"node_{i}",
                "op_type": node.op_type,
                "inputs": list(node.input),
                "outputs": list(node.output),
                "attributes": self._extract_attributes(node.attribute),
                "domain": node.domain or "",
            }
            nodes.append(node_info)

        return nodes

    def _extract_inputs(self, graph_inputs) -> List[Dict[str, Any]]:
        """Extract input tensors with shapes."""
        inputs = []

        for input_info in graph_inputs:
            shape = []
            for dim in input_info.type.tensor_type.shape.dim:
                if dim.dim_param:
                    shape.append(dim.dim_param)
                else:
                    shape.append(dim.dim_value)

            input_data = {
                "name": input_info.name,
                "shape": shape,
                "type": str(input_info.type.tensor_type.elem_type),
            }
            inputs.append(input_data)

        return inputs

    def _extract_outputs(self, graph_outputs) -> List[Dict[str, Any]]:
        """Extract output tensors with shapes."""
        outputs = []

        for output_info in graph_outputs:
            shape = []
            for dim in output_info.type.tensor_type.shape.dim:
                if dim.dim_param:
                    shape.append(dim.dim_param)
                else:
                    shape.append(dim.dim_value)

            output_data = {
                "name": output_info.name,
                "shape": shape,
                "type": str(output_info.type.tensor_type.elem_type),
            }
            outputs.append(output_data)

        return outputs

    def _extract_initializers(self, graph_initializers) -> List[Dict[str, Any]]:
        """Extract initializer tensors (weights), including 1D int/float vector values."""
        initializers = []

        for init in graph_initializers:
            init_data: Dict[str, Any] = {
                "name": init.name,
                "dims": list(init.dims),
                "data_type": str(init.data_type),
                "raw_data_size": len(init.raw_data) if init.raw_data else 0,
            }
            try:
                arr = numpy_helper.to_array(init)
                if arr.ndim == 1 and np.issubdtype(arr.dtype, np.integer):
                    init_data["int_values"] = [int(x) for x in arr.tolist()]
                elif arr.ndim == 1 and np.issubdtype(arr.dtype, np.floating):
                    init_data["float_values"] = [float(x) for x in arr.tolist()]
            except Exception as e:
                self.logger.warning(f"Could not decode initializer {init.name}: {e}")
            initializers.append(init_data)

        return initializers

    def _extract_attributes(self, node_attributes) -> Dict[str, Any]:
        """Extract node attributes using ONNX AttributeProto type tags."""
        from onnx import AttributeProto

        attr_dict = {}

        for attr in node_attributes:
            try:
                attr_name = attr.name
                if attr.type == AttributeProto.INT:
                    attr_value = attr.i
                    attr_type = "INT"
                elif attr.type == AttributeProto.FLOAT:
                    attr_value = attr.f
                    attr_type = "FLOAT"
                elif attr.type == AttributeProto.STRING:
                    attr_value = attr.s.decode("utf-8")
                    attr_type = "STRING"
                elif attr.type == AttributeProto.INTS:
                    attr_value = list(attr.ints)
                    attr_type = "INTS"
                elif attr.type == AttributeProto.FLOATS:
                    attr_value = list(attr.floats)
                    attr_type = "FLOATS"
                elif attr.type == AttributeProto.STRINGS:
                    attr_value = [s.decode("utf-8") for s in attr.strings]
                    attr_type = "STRINGS"
                else:
                    attr_value = f"unsupported:{attr.type}"
                    attr_type = str(attr.type)

                attr_dict[attr_name] = {"type": attr_type, "value": attr_value}

            except Exception as e:
                self.logger.warning(f"Failed to extract attribute: {e}")
                continue

        return attr_dict

    def _infer_shapes(
        self,
        nodes: List[Dict[str, Any]],
        inputs: List[Dict[str, Any]],
        initializers: List[Dict[str, Any]],
    ) -> Dict[str, List[Any]]:
        """Infer shapes for all nodes in the graph."""
        shape_map: Dict[str, List[Any]] = {}

        for input_info in inputs:
            shape_map[input_info["name"]] = input_info["shape"]

        for init in initializers:
            shape_map[init["name"]] = init["dims"]

        for node in nodes:
            try:
                output_shapes = self._infer_node_shapes(node, shape_map)
                for i, output_name in enumerate(node["outputs"]):
                    if i < len(output_shapes):
                        shape_map[output_name] = output_shapes[i]
            except Exception as e:
                self.logger.warning(
                    f"Failed to infer shapes for node {node['name']}: {e}"
                )
                for output_name in node["outputs"]:
                    shape_map[output_name] = ["unknown"]

        return shape_map

    def _infer_node_shapes(
        self, node: Dict[str, Any], shape_map: Dict[str, List[Any]]
    ) -> List[List[Any]]:
        """Infer output shapes for a single node."""
        op_type = node["op_type"]
        inputs = node["inputs"]
        attributes = node["attributes"]

        input_shapes = []
        for input_name in inputs:
            if input_name in shape_map:
                input_shapes.append(shape_map[input_name])
            else:
                input_shapes.append(["unknown"])

        if op_type == "Conv":
            return self._infer_conv_shapes(input_shapes, attributes)
        elif op_type == "MatMul":
            return self._infer_matmul_shapes(input_shapes)
        elif op_type == "Gemm":
            return self._infer_gemm_shapes(input_shapes, attributes)
        elif op_type == "Add":
            return self._infer_add_shapes(input_shapes)
        elif op_type == "Relu":
            return [input_shapes[0]] if input_shapes else [[]]
        elif op_type == "MaxPool":
            return self._infer_maxpool_shapes(input_shapes, attributes)
        elif op_type == "Flatten":
            return self._infer_flatten_shapes(input_shapes, attributes)
        elif op_type in ("LayerNormalization", "Softmax", "Identity"):
            return [input_shapes[0]] if input_shapes else [[]]
        elif op_type == "Reshape":
            return self._infer_reshape_shapes(input_shapes, attributes, node)
        elif op_type == "Expand":
            return self._infer_expand_shapes(input_shapes, attributes, node)
        elif op_type == "Tile":
            return self._infer_tile_shapes(input_shapes, attributes, node)
        elif op_type == "Resize":
            return self._infer_resize_shapes(input_shapes, attributes, node)
        elif op_type == "Slice":
            return self._infer_slice_shapes(input_shapes, attributes, node)
        elif op_type == "Concat":
            return self._infer_concat_shapes(input_shapes, attributes, node)
        else:
            # Fail-closed for Python cache: unknown ops get "unknown", never silent copy.
            return [["unknown"] for _ in node.get("outputs", ["out"])]

    def _infer_conv_shapes(
        self, input_shapes: List[List[Any]], attributes: Dict[str, Any]
    ) -> List[List[Any]]:
        """Infer convolution output shapes."""
        if len(input_shapes) < 2:
            return [[]]

        input_shape = input_shapes[0]
        kernel_shape = input_shapes[1]

        if len(input_shape) != 4 or len(kernel_shape) != 4:
            return [input_shape]

        strides = attributes.get("strides", {"value": [1, 1]})["value"]
        pads = attributes.get("pads", {"value": [0, 0, 0, 0]})["value"]

        batch, in_channels, height, width = input_shape
        out_channels, _, kernel_h, kernel_w = kernel_shape

        if all(isinstance(x, int) for x in [height, width, kernel_h, kernel_w]):
            out_height = (height + pads[0] + pads[2] - kernel_h) // strides[0] + 1
            out_width = (width + pads[1] + pads[3] - kernel_w) // strides[1] + 1
            return [[batch, out_channels, out_height, out_width]]

        return [[batch, out_channels, "H_out", "W_out"]]

    def _infer_matmul_shapes(self, input_shapes: List[List[Any]]) -> List[List[Any]]:
        """Infer MatMul via numpy.matmul batch broadcast (rank ≥ 2)."""
        if len(input_shapes) < 2:
            return [["unknown"]]

        a_shape = input_shapes[0]
        b_shape = input_shapes[1]
        if len(a_shape) < 2 or len(b_shape) < 2:
            return [["unknown"]]

        k1, k2 = a_shape[-1], b_shape[-2]
        if (
            isinstance(k1, int)
            and isinstance(k2, int)
            and k1 != k2
        ):
            return [["unknown"]]

        m, n = a_shape[-2], b_shape[-1]
        batch_a = a_shape[:-2]
        batch_b = b_shape[:-2]
        batch = self._broadcast_batch(batch_a, batch_b)
        if batch is None:
            return [["unknown"]]
        return [batch + [m, n]]

    def _broadcast_batch(
        self, a: List[Any], b: List[Any]
    ) -> Optional[List[Any]]:
        """Right-align batch broadcast; None on conflict."""
        n = max(len(a), len(b))
        a_pad = [1] * (n - len(a)) + list(a)
        b_pad = [1] * (n - len(b)) + list(b)
        out: List[Any] = []
        for da, db in zip(a_pad, b_pad):
            if da == 1:
                out.append(db)
            elif db == 1:
                out.append(da)
            elif da == db:
                out.append(da)
            elif isinstance(da, int) and isinstance(db, int):
                return None
            else:
                # Symbolic vs known / symbolic: keep left (Lean unifies authoritatively)
                out.append(da if da != 1 else db)
        return out

    def _infer_gemm_shapes(
        self, input_shapes: List[List[Any]], attributes: Dict[str, Any]
    ) -> List[List[Any]]:
        """Infer GEMM output shapes (2D only; fail-closed otherwise)."""
        if len(input_shapes) < 2:
            return [["unknown"]]

        a_shape = input_shapes[0]
        b_shape = input_shapes[1]

        if len(a_shape) != 2 or len(b_shape) != 2:
            return [["unknown"]]

        m, n1 = a_shape
        n2, p = b_shape
        if isinstance(n1, int) and isinstance(n2, int) and n1 != n2:
            return [["unknown"]]
        return [[m, p]]

    def _attr_int_list(
        self, attributes: Dict[str, Any], key: str, node: Dict[str, Any]
    ) -> Optional[List[int]]:
        if key in attributes and isinstance(attributes[key], dict):
            raw = attributes[key].get("value")
            if isinstance(raw, list):
                try:
                    return [int(x) for x in raw]
                except (TypeError, ValueError):
                    return None
        return None

    def _infer_reshape_shapes(
        self,
        input_shapes: List[List[Any]],
        attributes: Dict[str, Any],
        node: Dict[str, Any],
    ) -> List[List[Any]]:
        target = self._attr_int_list(attributes, "shape", node)
        if target is None or not input_shapes:
            return [["unknown"]]
        # Defer full -1 / symbolic cancel to Lean; static proxy only.
        if all(isinstance(d, int) and d > 0 for d in target):
            return [target]
        return [["unknown"]]

    def _infer_expand_shapes(
        self,
        input_shapes: List[List[Any]],
        attributes: Dict[str, Any],
        node: Dict[str, Any],
    ) -> List[List[Any]]:
        target = self._attr_int_list(attributes, "shape", node)
        if target is None:
            return [["unknown"]]
        return [target]

    def _infer_tile_shapes(
        self,
        input_shapes: List[List[Any]],
        attributes: Dict[str, Any],
        node: Dict[str, Any],
    ) -> List[List[Any]]:
        if not input_shapes:
            return [["unknown"]]
        reps = self._attr_int_list(attributes, "repeats", node)
        inp = input_shapes[0]
        if reps is None or len(reps) != len(inp):
            return [["unknown"]]
        out: List[Any] = []
        for d, r in zip(inp, reps):
            if isinstance(d, int):
                out.append(d * r)
            elif r == 1:
                out.append(d)
            else:
                return [["unknown"]]
        return [out]

    def _infer_resize_shapes(
        self,
        input_shapes: List[List[Any]],
        attributes: Dict[str, Any],
        node: Dict[str, Any],
    ) -> List[List[Any]]:
        """Proxy Resize: sizes, or scales with ONNX floor(in*scale). Lean is authoritative.
        ROI present → unknown (fail-closed; Lean rejects)."""
        if not input_shapes:
            return [["unknown"]]
        if "roi" in attributes:
            return [["unknown"]]
        inp = input_shapes[0]
        sizes = self._attr_int_list(attributes, "sizes", node)
        if sizes is not None:
            return [sizes] if len(sizes) == len(inp) else [["unknown"]]
        scales_attr = attributes.get("scales")
        if not isinstance(scales_attr, dict):
            return [["unknown"]]
        raw = scales_attr.get("value")
        if not isinstance(raw, list) or len(raw) != len(inp):
            return [["unknown"]]
        out: List[Any] = []
        for d, sc in zip(inp, raw):
            try:
                sc_f = float(sc)
            except (TypeError, ValueError):
                return [["unknown"]]
            if sc_f <= 0:
                return [["unknown"]]
            if isinstance(d, int):
                # ONNX scales mode: floor(input_dim * scale)
                out.append(int(math.floor(d * sc_f + 1e-12)))
            elif abs(sc_f - 1.0) < 1e-9:
                out.append(d)
            else:
                return [["unknown"]]
        return [out]

    def _infer_concat_shapes(
        self,
        input_shapes: List[List[Any]],
        attributes: Dict[str, Any],
        node: Dict[str, Any],
    ) -> List[List[Any]]:
        """Proxy Concat: unify non-axis ranks; sum known axis dims. Lean is authoritative."""
        if len(input_shapes) < 2:
            return [["unknown"]]
        axis_attr = attributes.get("axis", {"value": 0})
        raw_axis = axis_attr.get("value", 0) if isinstance(axis_attr, dict) else axis_attr
        try:
            axis = int(raw_axis)
        except (TypeError, ValueError):
            return [["unknown"]]
        rank = len(input_shapes[0])
        if axis < 0:
            axis += rank
        if axis < 0 or axis >= rank:
            return [["unknown"]]
        if any(len(s) != rank for s in input_shapes):
            return [["unknown"]]
        # Non-axis dims must match (int equality or identical string)
        for i in range(rank):
            if i == axis:
                continue
            ref = input_shapes[0][i]
            for s in input_shapes[1:]:
                if s[i] != ref:
                    return [["unknown"]]
        axis_dims = [s[axis] for s in input_shapes]
        if not all(isinstance(d, int) for d in axis_dims):
            return [["unknown"]]
        out = list(input_shapes[0])
        out[axis] = sum(axis_dims)
        return [out]

    def _infer_slice_shapes(
        self,
        input_shapes: List[List[Any]],
        attributes: Dict[str, Any],
        node: Dict[str, Any],
    ) -> List[List[Any]]:
        """Proxy Slice; INT_MAX ends clamp to dim. Lean is authoritative."""
        if not input_shapes:
            return [["unknown"]]
        inp = list(input_shapes[0])
        starts = self._attr_int_list(attributes, "starts", node)
        if starts is None:
            return [["unknown"]]
        ends = self._attr_int_list(attributes, "ends", node)
        axes = self._attr_int_list(attributes, "axes", node)
        if axes is None:
            axes = list(range(len(starts)))
        if ends is None:
            ends = [2147483647] * len(starts)
        if len(starts) != len(ends) or len(starts) != len(axes):
            return [["unknown"]]
        out = list(inp)
        for start, end, axis in zip(starts, ends, axes):
            if axis < 0 or axis >= len(out):
                return [["unknown"]]
            dim = out[axis]
            if not isinstance(dim, int):
                return [["unknown"]]
            effective_end = dim if end >= 2147483647 else end
            if start > dim or effective_end > dim or effective_end < start:
                return [["unknown"]]
            out[axis] = effective_end - start
        return [out]

    def _infer_add_shapes(self, input_shapes: List[List[Any]]) -> List[List[Any]]:
        """Infer addition output shapes."""
        if not input_shapes:
            return [[]]
        return [input_shapes[0]]

    def _infer_maxpool_shapes(
        self, input_shapes: List[List[Any]], attributes: Dict[str, Any]
    ) -> List[List[Any]]:
        """Infer max pooling output shapes."""
        if not input_shapes:
            return [[]]

        input_shape = input_shapes[0]
        if len(input_shape) != 4:
            return [input_shape]

        kernel_shape = attributes.get("kernel_shape", {"value": [2, 2]})["value"]
        strides = attributes.get("strides", {"value": [2, 2]})["value"]

        batch, channels, height, width = input_shape
        kernel_h, kernel_w = kernel_shape
        stride_h, stride_w = strides

        if all(isinstance(x, int) for x in [height, width]):
            out_height = height // stride_h
            out_width = width // stride_w
            return [[batch, channels, out_height, out_width]]

        return [[batch, channels, "H_out", "W_out"]]

    def _infer_flatten_shapes(
        self, input_shapes: List[List[Any]], attributes: Dict[str, Any]
    ) -> List[List[Any]]:
        """Infer flatten output shapes."""
        if not input_shapes:
            return [[]]

        input_shape = input_shapes[0]
        axis = attributes.get("axis", {"value": 1})["value"]

        if isinstance(axis, int) and axis < 0:
            axis = len(input_shape) + axis

        known_dims = [d for d in input_shape if isinstance(d, int)]
        if len(known_dims) == len(input_shape):
            flattened = 1
            for i in range(axis, len(input_shape)):
                flattened *= input_shape[i]
            return [input_shape[:axis] + [flattened]]

        return [input_shape[: max(axis, 1)] + ["flat"]]

    def _handle_missing_onnx(self) -> Dict[str, Any]:
        """Handle case when ONNX library is not available."""
        return {
            "success": False,
            "error": "ONNX library is not available",
            "stats": self.parsing_stats.copy(),
        }

    def export_graph_json(self, graph: Dict[str, Any], output_path: str) -> bool:
        """Export computation graph to JSON."""
        try:
            with open(output_path, "w") as f:
                json.dump(graph, f, indent=2)
            return True
        except Exception as e:
            self.logger.error(f"Failed to export graph: {e}")
            return False


def parse_onnx_model(
    model_path: str, output_json: Optional[str] = None
) -> Dict[str, Any]:
    """Convenience function to parse ONNX model."""
    parser = RealONNXParser()
    result = parser.parse_onnx_model(model_path)

    if result["success"] and output_json:
        lean_payload = parser.to_lean_json(result)
        with open(output_json, "w") as f:
            json.dump(lean_payload, f, indent=2)

    return result


def main():
    """Main function: JSON on stdout, stats on stderr."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",
        stream=sys.stderr,
    )

    if len(sys.argv) < 2:
        print("Usage: python real_onnx_parser.py <model.onnx> [output.json]", file=sys.stderr)
        sys.exit(1)

    model_path = sys.argv[1]
    output_json = sys.argv[2] if len(sys.argv) > 2 else None

    parser = RealONNXParser()
    result = parser.parse_onnx_model(model_path)
    lean_payload = parser.to_lean_json(result)

    print(json.dumps(lean_payload))

    if result["success"]:
        stats = result["stats"]
        print(f"ONNX model parsed successfully", file=sys.stderr)
        print(f"  Nodes: {stats['nodes_extracted']}", file=sys.stderr)
        print(f"  Inputs: {stats['inputs_extracted']}", file=sys.stderr)
        print(f"  Outputs: {stats['outputs_extracted']}", file=sys.stderr)
        print(f"  Parse time: {stats['parse_time']:.3f}s", file=sys.stderr)
        if output_json:
            with open(output_json, "w") as f:
                json.dump(lean_payload, f, indent=2)
            print(f"  Exported to: {output_json}", file=sys.stderr)
        sys.exit(0)
    else:
        print(f"Failed to parse ONNX model: {result.get('error')}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
