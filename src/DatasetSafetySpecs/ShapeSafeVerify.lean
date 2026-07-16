/-
# Shape Safety Verifier Executable

Command-line tool for verifying shape safety of ONNX models.
-/

import DatasetSafetySpecs.Shape

/-- Lake passes CLI arguments to `main`. -/
def main (args : List String) : IO UInt32 := do
  match args with
  | [] => do
    IO.println "Usage: shapesafe_verify <model.onnx> [--generate-lean <output.lean>]"
    IO.println "Verifies shape safety of ONNX model"
    IO.println ""
    IO.println "Options:"
    IO.println "  --generate-lean <output.lean>  Generate Lean shape specification"
    IO.println ""
    IO.println "Runs Lean + Python parser integrated verification."
    return 1
  | [model_path] => do
    IO.println s!"Verifying shape safety of {model_path}..."
    let parse_result ← Shape.parse_onnx_graph model_path
    if parse_result.parse_success then
      let is_valid := Shape.verify_graph_shapes parse_result.graph
      if is_valid then
        IO.println "Shape safety verification passed!"
        IO.println "  All tensor shapes are consistent"
        return 0
      else
        IO.println "Shape safety verification failed!"
        IO.println "  Inconsistent tensor shapes detected"
        return 1
    else
      IO.println s!"Model parsing failed: {parse_result.errors}"
      return 1
  | [model_path, "--generate-lean", output_path] => do
    IO.println s!"Generating Lean shape specification for {model_path}..."
    IO.println s!"Output: {output_path}"
    let lean_spec ← Shape.generate_lean_shape_spec model_path
    IO.FS.writeFile output_path lean_spec
    IO.println "Lean shape specification generated!"
    return 0
  | _ => do
    IO.println "Error: Invalid arguments"
    IO.println "Usage: shapesafe_verify <model.onnx> [--generate-lean <output.lean>]"
    return 1
