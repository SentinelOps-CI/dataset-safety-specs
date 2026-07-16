/-
# Benchmark Suite Executable

Performance benchmarks for dataset safety specifications.
Reports wall-clock milliseconds (not just iteration counts).
-/

import DatasetSafetySpecs.Lineage
import DatasetSafetySpecs.Policy
import DatasetSafetySpecs.Shape

def nowMs : IO Nat :=
  IO.monoMsNow

def benchmark_lineage (iterations : Nat) : IO (Nat × Nat) := do
  let t0 ← nowMs
  let test_data := List.range iterations |>.map toString
  let dataset := Lineage.mk_dataset test_data
  for i in List.range iterations do
    let transform : Lineage.Transform := {
      name := s!"transform_{i}"
      params := [toString i]
      transform_fn := fun d =>
        { data := d.data.map (fun row => row ++ "_transformed")
          hash := d.hash
          metadata := d.metadata }
    }
    let _ := Lineage.apply_transform transform dataset
  let t1 ← nowMs
  return (iterations, t1 - t0)

def benchmark_policy (iterations : Nat) : IO (Nat × Nat) := do
  let t0 ← nowMs
  let test_rows := List.range iterations |>.map (fun i =>
    { phi := [s!"SSN: {i}-45-6789"]
      age := some (i % 20)
      gdpr_special := if i % 10 = 0 then ["health"] else []
      custom_fields := [] : Policy.Row })
  for row in test_rows do
    let _ := Policy.apply_filter Policy.compliance_filter row
  let t1 ← nowMs
  return (iterations, t1 - t0)

def benchmark_shape (iterations : Nat) : IO (Nat × Nat) := do
  let t0 ← nowMs
  for _ in List.range iterations do
    let _ := Shape.verify_gpt2_shapes
  let t1 ← nowMs
  return (iterations, t1 - t0)

def main : IO Unit := do
  IO.println "Running Dataset Safety Specifications Benchmark Suite"
  IO.println "============================================================"
  let iterations := 5000
  IO.println s!"Benchmarking with {iterations} iterations..."
  let (lineage_count, lineage_ms) ← benchmark_lineage iterations
  let (policy_count, policy_ms) ← benchmark_policy iterations
  let (shape_count, shape_ms) ← benchmark_shape iterations
  IO.println "\nBenchmark Results:"
  IO.println "------------------------------"
  let fmt (n ms : Nat) :=
    if ms = 0 then s!"{n} in <1 ms" else s!"{n} in {ms} ms"
  IO.println s!"Lineage operations: {fmt lineage_count lineage_ms}"
  IO.println s!"Policy operations:  {fmt policy_count policy_ms}"
  IO.println s!"Shape operations:  {fmt shape_count shape_ms}"
  IO.println "\nBenchmark suite completed."
  IO.Process.exit 0
