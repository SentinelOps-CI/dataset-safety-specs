-- Example / fixture: MNIST-style graph structure for Shape module smoke checks.
-- End-to-end ONNX verification: `lake exe shapesafe_verify test_models/mnist-8.onnx`
-- Gemm regression fixtures: `test_models/sound_gemm.onnx`, `test_models/wrong_gemm_dims.onnx`

import DatasetSafetySpecs.Shape

open Shape

namespace GeneratedShapes

def graph : Shape.ONNXGraph := {
  nodes := [
    { name := "node_0", op_type := .Conv, inputs := ["input", "W"], outputs := ["conv_out"],
      attributes := [("kernel_shape", "7,7"), ("pads", "0,0,0,0"), ("strides", "1,1")] },
    { name := "node_1", op_type := .Relu, inputs := ["conv_out"], outputs := ["relu_out"],
      attributes := [] },
    { name := "node_2", op_type := .MaxPool, inputs := ["relu_out"], outputs := ["pool_out"],
      attributes := [("kernel_shape", "2,2"), ("strides", "2,2")] },
    { name := "node_3", op_type := .Flatten, inputs := ["pool_out"], outputs := ["flat_out"],
      attributes := [("axis", "1")] },
    { name := "node_4", op_type := .Gemm, inputs := ["flat_out", "G"], outputs := ["output"],
      attributes := [] }
  ],
  inputs := [
    ("input", { dims := [.known 1, .known 1, .known 28, .known 28] })
  ],
  outputs := [
    ("output", { dims := [.known 1, .known 10] })
  ],
  initializers := [
    ("W", { dims := [.known 8, .known 1, .known 7, .known 7] }),
    ("G", { dims := [.known 1352, .known 10] })
  ]
}

def graph_ok : Bool := Shape.verify_graph_shapes graph

-- Structural unit checks that must hold regardless of full graph propagation.
theorem relu_preserves_shape :
    Shape.infer_shape .Relu [{ dims := [.known 1, .known 8, .known 22, .known 22] }] [] =
      some { dims := [.known 1, .known 8, .known 22, .known 22] } := by
  native_decide

end GeneratedShapes
