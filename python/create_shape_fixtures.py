#!/usr/bin/env python3
"""Create ONNX fixtures for shape-safety regression (sound / deliberately wrong)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence, Union

try:
    import numpy as np
    from onnx import TensorProto, helper, numpy_helper, save
except ImportError as exc:
    print(f"onnx/numpy required: {exc}", file=sys.stderr)
    sys.exit(1)

Dim = Union[int, str]


def _gemm_model(
    *,
    a_shape: tuple[int, int],
    b_shape: tuple[int, int],
    out_shape: tuple[int, int],
    name: str,
) -> object:
    """Build a single-Gemm ONNX model with static initializer weight B."""
    a = helper.make_tensor_value_info("A", TensorProto.FLOAT, list(a_shape))
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, list(out_shape))
    b_init = numpy_helper.from_array(
        np.zeros(b_shape, dtype=np.float32), name="B"
    )
    node = helper.make_node("Gemm", inputs=["A", "B"], outputs=["Y"], name="gemm")
    graph = helper.make_graph([node], name, [a], [y], [b_init])
    return helper.make_model(graph, producer_name="create_shape_fixtures")


def write_sound_gemm(path: Path) -> None:
    """A[2,3] @ B[3,5] -> Y[2,5] (contracting dims match)."""
    model = _gemm_model(
        a_shape=(2, 3), b_shape=(3, 5), out_shape=(2, 5), name="sound_gemm"
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_wrong_gemm(path: Path) -> None:
    """A[2,3] @ B[4,5] -> Y[2,5] (3 != 4); verifier must reject."""
    model = _gemm_model(
        a_shape=(2, 3), b_shape=(4, 5), out_shape=(2, 5), name="wrong_gemm_dims"
    )
    save(model, str(path))
    print(f"Wrote {path}")


def _reshape_model(
    *,
    in_shape: list[int],
    out_shape: list[int],
    target: list[int],
    name: str,
) -> object:
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, in_shape)
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, out_shape)
    shape_init = numpy_helper.from_array(
        np.array(target, dtype=np.int64), name="shape"
    )
    node = helper.make_node(
        "Reshape", inputs=["X", "shape"], outputs=["Y"], name="reshape"
    )
    graph = helper.make_graph([node], name, [x], [y], [shape_init])
    return helper.make_model(graph, producer_name="create_shape_fixtures")


def write_sound_reshape(path: Path) -> None:
    """Reshape [2,3] -> [3,2] (numel match); verifier must accept."""
    model = _reshape_model(
        in_shape=[2, 3], out_shape=[3, 2], target=[3, 2], name="sound_reshape"
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_reshape(path: Path) -> None:
    """Reshape [2,3] -> [3,3] (numel mismatch); verifier must reject."""
    model = _reshape_model(
        in_shape=[2, 3],
        out_shape=[3, 3],
        target=[3, 3],
        name="bad_reshape_numel",
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_reshape_batch(path: Path) -> None:
    """Concrete batch reshape [3,4] -> [3,2,2] (proxy for dyn cancel dialect)."""
    model = _reshape_model(
        in_shape=[3, 4],
        out_shape=[3, 2, 2],
        target=[3, 2, 2],
        name="sound_reshape_batch",
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_reshape_infer(path: Path) -> None:
    """Reshape [2,3] -> [3,-1] (ONNX inferred dim); verifier must accept as [3,2]."""
    model = _reshape_model(
        in_shape=[2, 3],
        out_shape=[3, 2],
        target=[3, -1],
        name="sound_reshape_infer",
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_reshape_infer(path: Path) -> None:
    """Reshape [2,3] -> [5,-1] (does not divide); verifier must reject."""
    model = _reshape_model(
        in_shape=[2, 3],
        out_shape=[5, 2],  # claimed output; inference still fails on numel
        target=[5, -1],
        name="bad_reshape_infer",
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_reshape_infer_flat(path: Path) -> None:
    """Reshape [2,3,4] -> [-1] (single inferred dim = 24)."""
    model = _reshape_model(
        in_shape=[2, 3, 4],
        out_shape=[24],
        target=[-1],
        name="sound_reshape_infer_flat",
    )
    save(model, str(path))
    print(f"Wrote {path}")


def _matmul_model(
    *,
    a_shape: Sequence[Dim],
    b_shape: Sequence[Dim],
    out_shape: Sequence[Dim],
    name: str,
    b_is_initializer: bool = True,
) -> object:
    """MatMul with optional symbolic dim_param (strings) and static weight B."""
    a = helper.make_tensor_value_info("A", TensorProto.FLOAT, list(a_shape))
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, list(out_shape))
    initializers = []
    inputs = [a]
    if b_is_initializer:
        # Initializers require concrete dims; use numeric proxy when symbolic.
        concrete_b = [d if isinstance(d, int) else 1 for d in b_shape]
        b_init = numpy_helper.from_array(
            np.zeros(concrete_b, dtype=np.float32), name="B"
        )
        initializers.append(b_init)
        b_inputs = ["B"]
    else:
        b = helper.make_tensor_value_info("B", TensorProto.FLOAT, list(b_shape))
        inputs.append(b)
        b_inputs = ["B"]
    node = helper.make_node(
        "MatMul", inputs=["A"] + b_inputs, outputs=["Y"], name="matmul"
    )
    graph = helper.make_graph([node], name, inputs, [y], initializers)
    return helper.make_model(graph, producer_name="create_shape_fixtures")


def write_sound_matmul_3d2d(path: Path) -> None:
    """MatMul [2,4,8] @ [8,16] -> [2,4,16] (production 3D×2D dialect)."""
    model = _matmul_model(
        a_shape=(2, 4, 8),
        b_shape=(8, 16),
        out_shape=(2, 4, 16),
        name="sound_matmul_3d2d",
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_matmul_batched(path: Path) -> None:
    """MatMul [2,4,8] @ [2,8,16] -> [2,4,16] (batched 3D×3D)."""
    model = _matmul_model(
        a_shape=(2, 4, 8),
        b_shape=(2, 8, 16),
        out_shape=(2, 4, 16),
        name="sound_matmul_batched",
        b_is_initializer=False,
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_matmul_dyn_batch(path: Path) -> None:
    """MatMul [N,4,8] @ [8,16] -> [N,4,16] (ONNX dim_param batch)."""
    model = _matmul_model(
        a_shape=("N", 4, 8),
        b_shape=(8, 16),
        out_shape=("N", 4, 16),
        name="sound_matmul_dyn_batch",
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_matmul_batch(path: Path) -> None:
    """MatMul [2,4,8] @ [3,8,16] mismatched batch; verifier must reject."""
    model = _matmul_model(
        a_shape=(2, 4, 8),
        b_shape=(3, 8, 16),
        out_shape=(2, 4, 16),
        name="bad_matmul_batch",
        b_is_initializer=False,
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_matmul_attn4d(path: Path) -> None:
    """Attention-style [2,12,7,64] @ [2,12,64,7] -> [2,12,7,7]."""
    model = _matmul_model(
        a_shape=(2, 12, 7, 64),
        b_shape=(2, 12, 64, 7),
        out_shape=(2, 12, 7, 7),
        name="sound_matmul_attn4d",
        b_is_initializer=False,
    )
    save(model, str(path))
    print(f"Wrote {path}")


def _expand_model(
    *,
    in_shape: list[int],
    out_shape: list[int],
    target: list[int],
    name: str,
) -> object:
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, in_shape)
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, out_shape)
    shape_init = numpy_helper.from_array(
        np.array(target, dtype=np.int64), name="shape"
    )
    node = helper.make_node(
        "Expand", inputs=["X", "shape"], outputs=["Y"], name="expand"
    )
    graph = helper.make_graph([node], name, [x], [y], [shape_init])
    return helper.make_model(graph, producer_name="create_shape_fixtures")


def write_sound_expand(path: Path) -> None:
    """Expand [1,4] -> [3,4]; verifier must accept."""
    model = _expand_model(
        in_shape=[1, 4], out_shape=[3, 4], target=[3, 4], name="sound_expand"
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_expand(path: Path) -> None:
    """Expand [2,4] -> [3,4] (cannot stretch 2→3); verifier must reject."""
    model = _expand_model(
        in_shape=[2, 4], out_shape=[3, 4], target=[3, 4], name="bad_expand"
    )
    save(model, str(path))
    print(f"Wrote {path}")


def _tile_model(
    *,
    in_shape: list[int],
    out_shape: list[int],
    repeats: list[int],
    name: str,
) -> object:
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, in_shape)
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, out_shape)
    # Prefer attribute form so Lean sees repeats without initializer lift.
    node = helper.make_node(
        "Tile",
        inputs=["X", "repeats"],
        outputs=["Y"],
        name="tile",
    )
    reps_init = numpy_helper.from_array(
        np.array(repeats, dtype=np.int64), name="repeats"
    )
    graph = helper.make_graph([node], name, [x], [y], [reps_init])
    return helper.make_model(graph, producer_name="create_shape_fixtures")


def write_sound_tile(path: Path) -> None:
    """Tile [2,4] repeats [1,2] -> [2,8]."""
    model = _tile_model(
        in_shape=[2, 4], out_shape=[2, 8], repeats=[1, 2], name="sound_tile"
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_tile(path: Path) -> None:
    """Tile claiming wrong output numel/shape; verifier must reject."""
    model = _tile_model(
        in_shape=[2, 4],
        out_shape=[2, 16],  # wrong vs repeats [1,2] → [2,8]
        repeats=[1, 2],
        name="bad_tile",
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_resize_scales(path: Path) -> None:
    """Resize [1,3,8,8] scales 1,1,2,2 → [1,3,16,16]."""
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, [1, 3, 8, 8])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [1, 3, 16, 16])
    scales = numpy_helper.from_array(
        np.array([1.0, 1.0, 2.0, 2.0], dtype=np.float32), name="scales"
    )
    node = helper.make_node(
        "Resize",
        inputs=["X", "", "scales"],
        outputs=["Y"],
        mode="nearest",
        name="resize",
    )
    graph = helper.make_graph([node], "sound_resize_scales", [x], [y], [scales])
    model = helper.make_model(graph, producer_name="create_shape_fixtures", opset_imports=[helper.make_opsetid("", 13)])
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_resize_sizes(path: Path) -> None:
    """Resize [1,3,8,8] sizes [1,3,16,16]."""
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, [1, 3, 8, 8])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [1, 3, 16, 16])
    sizes = numpy_helper.from_array(
        np.array([1, 3, 16, 16], dtype=np.int64), name="sizes"
    )
    node = helper.make_node(
        "Resize",
        inputs=["X", "", "", "sizes"],
        outputs=["Y"],
        mode="nearest",
        name="resize",
    )
    graph = helper.make_graph([node], "sound_resize_sizes", [x], [y], [sizes])
    model = helper.make_model(graph, producer_name="create_shape_fixtures", opset_imports=[helper.make_opsetid("", 13)])
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_resize(path: Path) -> None:
    """Resize with scales producing [1,3,16,16] but claimed [1,3,8,8]; reject."""
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, [1, 3, 8, 8])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [1, 3, 8, 8])
    scales = numpy_helper.from_array(
        np.array([1.0, 1.0, 2.0, 2.0], dtype=np.float32), name="scales"
    )
    node = helper.make_node(
        "Resize",
        inputs=["X", "", "scales"],
        outputs=["Y"],
        mode="nearest",
        name="resize",
    )
    graph = helper.make_graph([node], "bad_resize", [x], [y], [scales])
    model = helper.make_model(graph, producer_name="create_shape_fixtures", opset_imports=[helper.make_opsetid("", 13)])
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_slice_to_end(path: Path) -> None:
    """Slice start=3, ends=INT_MAX on axis 0: [10,4] → [7,4]."""
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, [10, 4])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [7, 4])
    starts = numpy_helper.from_array(np.array([3], dtype=np.int64), name="starts")
    ends = numpy_helper.from_array(
        np.array([np.iinfo(np.int64).max], dtype=np.int64), name="ends"
    )
    axes = numpy_helper.from_array(np.array([0], dtype=np.int64), name="axes")
    node = helper.make_node(
        "Slice", inputs=["X", "starts", "ends", "axes"], outputs=["Y"], name="slice"
    )
    graph = helper.make_graph(
        [node], "sound_slice_to_end", [x], [y], [starts, ends, axes]
    )
    model = helper.make_model(graph, producer_name="create_shape_fixtures")
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_slice_oob(path: Path) -> None:
    """Slice ends beyond dim (non-sentinel); verifier must reject."""
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, [5, 4])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [5, 4])
    starts = numpy_helper.from_array(np.array([0], dtype=np.int64), name="starts")
    ends = numpy_helper.from_array(np.array([9], dtype=np.int64), name="ends")
    axes = numpy_helper.from_array(np.array([0], dtype=np.int64), name="axes")
    node = helper.make_node(
        "Slice", inputs=["X", "starts", "ends", "axes"], outputs=["Y"], name="slice"
    )
    graph = helper.make_graph(
        [node], "bad_slice_oob", [x], [y], [starts, ends, axes]
    )
    model = helper.make_model(graph, producer_name="create_shape_fixtures")
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_attn_softmax_path(path: Path) -> None:
    """QK MatMul → Softmax → mask Add → Attn·V MatMul (static proxy for fused path)."""
    b, h, s, t, d = 2, 4, 7, 7, 8
    q = helper.make_tensor_value_info("Q", TensorProto.FLOAT, [b, h, s, d])
    kT = helper.make_tensor_value_info("KT", TensorProto.FLOAT, [b, h, d, t])
    mask = helper.make_tensor_value_info("MASK", TensorProto.FLOAT, [1, 1, s, t])
    v = helper.make_tensor_value_info("V", TensorProto.FLOAT, [b, h, t, d])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [b, h, s, d])
    nodes = [
        helper.make_node("MatMul", ["Q", "KT"], ["scores"], name="qk"),
        helper.make_node("Softmax", ["scores"], ["probs"], axis=-1, name="sm"),
        helper.make_node("Add", ["probs", "MASK"], ["masked"], name="mask"),
        helper.make_node("MatMul", ["masked", "V"], ["Y"], name="av"),
    ]
    graph = helper.make_graph(
        nodes, "sound_attn_softmax_path", [q, kT, mask, v], [y], []
    )
    model = helper.make_model(graph, producer_name="create_shape_fixtures")
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_kv_concat(path: Path) -> None:
    """KV past∥new Concat on seq axis: [2,4,8,32]+[2,4,2,32] → [2,4,10,32]."""
    past = helper.make_tensor_value_info("past", TensorProto.FLOAT, [2, 4, 8, 32])
    new = helper.make_tensor_value_info("new", TensorProto.FLOAT, [2, 4, 2, 32])
    present = helper.make_tensor_value_info(
        "present", TensorProto.FLOAT, [2, 4, 10, 32]
    )
    node = helper.make_node(
        "Concat", ["past", "new"], ["present"], axis=2, name="kv_cat"
    )
    graph = helper.make_graph(
        [node], "sound_kv_concat", [past, new], [present], []
    )
    model = helper.make_model(graph, producer_name="create_shape_fixtures")
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_kv_concat(path: Path) -> None:
    """KV Concat with head-dim conflict; verifier must reject."""
    past = helper.make_tensor_value_info("past", TensorProto.FLOAT, [2, 8, 8, 32])
    new = helper.make_tensor_value_info("new", TensorProto.FLOAT, [2, 4, 2, 32])
    present = helper.make_tensor_value_info(
        "present", TensorProto.FLOAT, [2, 8, 10, 32]
    )
    node = helper.make_node(
        "Concat", ["past", "new"], ["present"], axis=2, name="kv_cat"
    )
    graph = helper.make_graph(
        [node], "bad_kv_concat", [past, new], [present], []
    )
    model = helper.make_model(graph, producer_name="create_shape_fixtures")
    save(model, str(path))
    print(f"Wrote {path}")


def write_sound_resize_frac(path: Path) -> None:
    """Resize fractional scales 1.5 with ONNX floor: [1,3,8,8] → [1,3,12,12]."""
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, [1, 3, 8, 8])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [1, 3, 12, 12])
    scales = numpy_helper.from_array(
        np.array([1.0, 1.0, 1.5, 1.5], dtype=np.float32), name="scales"
    )
    node = helper.make_node(
        "Resize",
        inputs=["X", "", "scales"],
        outputs=["Y"],
        mode="nearest",
        name="resize",
    )
    graph = helper.make_graph([node], "sound_resize_frac", [x], [y], [scales])
    model = helper.make_model(
        graph,
        producer_name="create_shape_fixtures",
        opset_imports=[helper.make_opsetid("", 13)],
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_resize_roi(path: Path) -> None:
    """Resize with ROI attr and no usable sizes/scales as sole driver; reject.
    Uses both roi initializer and scales so Lean sees roi attr when lifted —
    Lean rejects any Resize that carries an `roi` attribute."""
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, [1, 3, 8, 8])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [1, 3, 16, 16])
    # roi: [start...][end...] length 8 for 4-D (N,C,H,W)
    roi = numpy_helper.from_array(
        np.array([0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0], dtype=np.float32),
        name="roi",
    )
    scales = numpy_helper.from_array(
        np.array([1.0, 1.0, 2.0, 2.0], dtype=np.float32), name="scales"
    )
    node = helper.make_node(
        "Resize",
        inputs=["X", "roi", "scales"],
        outputs=["Y"],
        mode="nearest",
        name="resize",
    )
    graph = helper.make_graph([node], "bad_resize_roi", [x], [y], [roi, scales])
    model = helper.make_model(
        graph,
        producer_name="create_shape_fixtures",
        opset_imports=[helper.make_opsetid("", 13)],
    )
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_custom_op(path: Path) -> None:
    """Unknown custom op_type; shapesafe_verify must reject (no Identity passthrough)."""
    x = helper.make_tensor_value_info("X", TensorProto.FLOAT, [2, 3])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [2, 3])
    node = helper.make_node("CustomMagicOp", ["X"], ["Y"], name="custom")
    graph = helper.make_graph([node], "bad_custom_op", [x], [y], [])
    model = helper.make_model(graph, producer_name="create_shape_fixtures")
    save(model, str(path))
    print(f"Wrote {path}")


def write_bad_fused_mha(path: Path) -> None:
    """Fused MultiHeadAttention op_type; must reject (decomposed path is the supported dialect)."""
    q = helper.make_tensor_value_info("Q", TensorProto.FLOAT, [1, 8, 16, 64])
    k = helper.make_tensor_value_info("K", TensorProto.FLOAT, [1, 8, 16, 64])
    v = helper.make_tensor_value_info("V", TensorProto.FLOAT, [1, 8, 16, 64])
    y = helper.make_tensor_value_info("Y", TensorProto.FLOAT, [1, 8, 16, 64])
    node = helper.make_node(
        "MultiHeadAttention", ["Q", "K", "V"], ["Y"], name="mha"
    )
    graph = helper.make_graph([node], "bad_fused_mha", [q, k, v], [y], [])
    model = helper.make_model(graph, producer_name="create_shape_fixtures")
    save(model, str(path))
    print(f"Wrote {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("test_models"),
        help="Directory for fixture ONNX files",
    )
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    write_sound_gemm(args.out_dir / "sound_gemm.onnx")
    write_wrong_gemm(args.out_dir / "wrong_gemm_dims.onnx")
    write_sound_reshape(args.out_dir / "sound_reshape.onnx")
    write_bad_reshape(args.out_dir / "bad_reshape_numel.onnx")
    write_sound_reshape_batch(args.out_dir / "sound_reshape_batch.onnx")
    write_sound_reshape_infer(args.out_dir / "sound_reshape_infer.onnx")
    write_bad_reshape_infer(args.out_dir / "bad_reshape_infer.onnx")
    write_sound_reshape_infer_flat(args.out_dir / "sound_reshape_infer_flat.onnx")
    write_sound_matmul_3d2d(args.out_dir / "sound_matmul_3d2d.onnx")
    write_sound_matmul_batched(args.out_dir / "sound_matmul_batched.onnx")
    write_sound_matmul_dyn_batch(args.out_dir / "sound_matmul_dyn_batch.onnx")
    write_bad_matmul_batch(args.out_dir / "bad_matmul_batch.onnx")
    write_sound_matmul_attn4d(args.out_dir / "sound_matmul_attn4d.onnx")
    write_sound_expand(args.out_dir / "sound_expand.onnx")
    write_bad_expand(args.out_dir / "bad_expand.onnx")
    write_sound_tile(args.out_dir / "sound_tile.onnx")
    write_bad_tile(args.out_dir / "bad_tile.onnx")
    write_sound_resize_scales(args.out_dir / "sound_resize_scales.onnx")
    write_sound_resize_sizes(args.out_dir / "sound_resize_sizes.onnx")
    write_sound_resize_frac(args.out_dir / "sound_resize_frac.onnx")
    write_bad_resize(args.out_dir / "bad_resize.onnx")
    write_bad_resize_roi(args.out_dir / "bad_resize_roi.onnx")
    write_sound_slice_to_end(args.out_dir / "sound_slice_to_end.onnx")
    write_bad_slice_oob(args.out_dir / "bad_slice_oob.onnx")
    write_sound_attn_softmax_path(args.out_dir / "sound_attn_softmax_path.onnx")
    write_sound_kv_concat(args.out_dir / "sound_kv_concat.onnx")
    write_bad_kv_concat(args.out_dir / "bad_kv_concat.onnx")
    write_bad_custom_op(args.out_dir / "bad_custom_op.onnx")
    write_bad_fused_mha(args.out_dir / "bad_fused_mha.onnx")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
