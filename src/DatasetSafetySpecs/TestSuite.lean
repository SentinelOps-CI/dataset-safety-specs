/-
# Test Suite Executable

Comprehensive test suite for dataset safety specifications.
-/

import DatasetSafetySpecs.Hash
import DatasetSafetySpecs.Lineage
import DatasetSafetySpecs.Policy
import DatasetSafetySpecs.OptimizerChecks
import DatasetSafetySpecs.Shape

def test_lineage : IO Bool := do
  IO.println "Testing Dataset Lineage Module..."
  let test_data := ["row1", "row2", "row3"]
  let dataset := Lineage.mk_dataset test_data "test"
  let transform := {
    name := "test_transform"
    params := ["param1"]
    transform_fn := fun d =>
      { data := d.data.map (fun row => row ++ "_transformed")
        hash := d.hash
        metadata := d.metadata }
  }
  let transformed := Lineage.apply_transform transform dataset
  let success := transformed.data.length = dataset.data.length
  IO.println ("  Dataset lineage tests: " ++ (if success then "PASSED" else "FAILED"))
  return success

def test_lineage_regression : IO Bool := do
  IO.println "Testing Lineage Regression (DSS-1)..."
  let dataset := Lineage.mk_dataset (List.range 100 |>.map (fun i => s!"row_{i}")) "suite"
  let filterT : Lineage.Transform := {
    name := "filter_even"
    params := ["even"]
    transform_fn := fun d =>
      { data := d.data.filter (fun row =>
          match (row.splitOn "_" |>.getD 1 "0").toNat? with
          | some n => n % 2 = 0
          | none => false)
        hash := d.hash
        metadata := d.metadata }
  }
  let mapT : Lineage.Transform := {
    name := "map_suffix"
    params := ["_x"]
    transform_fn := fun d =>
      { data := d.data.map (fun row => row ++ "_x")
        hash := d.hash
        metadata := d.metadata }
  }
  let (n1, d1) := Lineage.mk_etl_node filterT dataset
  let (n2, d2) := Lineage.mk_etl_node mapT d1
  let hash_ok := d2.hash = Lineage.hash_dataset d2.data
  let recompute_ok :=
    Lineage.verify_etl_node_recompute n1 dataset &&
    Lineage.verify_etl_node_recompute n2 d1
  let chain : Lineage.ETLChain := {
    nodes := [n1, n2]
    final_hash := d2.hash
  }
  let chain_ok := Lineage.verify_etl_chain chain
  let success :=
    hash_ok && recompute_ok && chain_ok && d1.data.length ≤ dataset.data.length &&
    Hash.verify_shared_hash_vectors
  IO.println ("  Lineage regression: " ++ (if success then "PASSED" else "FAILED"))
  return success

def test_policy : IO Bool := do
  IO.println "Testing Data Policy Filters..."
  let phi_row := {
    phi := ["SSN: 123-45-6789", "medical record"]
    age := none
    gdpr_special := []
    custom_fields := []
  }
  let has_phi := Policy.has_phi phi_row
  let minor_row := {
    phi := []
    age := some 12
    gdpr_special := []
    custom_fields := []
  }
  let is_minor := Policy.is_minor minor_row
  let filters_ok := Policy.verify_all_filters
  let success := has_phi && is_minor && filters_ok
  IO.println ("  Policy filter tests: " ++ (if success then "PASSED" else "FAILED"))
  return success

def test_optimizer : IO Bool := do
  IO.println "Testing Optimizer Invariants..."
  let sgd_inv := Optimizer.sgd_invariant
  let sgd_ok := Optimizer.verify_invariant sgd_inv
  let adamw_inv := Optimizer.adamw_invariant
  let adamw_ok := Optimizer.verify_invariant adamw_inv
  let lion_inv := Optimizer.lion_invariant
  let lion_ok := Optimizer.verify_invariant lion_inv
  let success := sgd_ok && adamw_ok && lion_ok
  IO.println ("  Optimizer invariant tests: " ++ (if success then "PASSED" else "FAILED"))
  return success

def test_shape : IO Bool := do
  IO.println "Testing Shape Safety Verifier..."
  -- verify_gpt2_shapes includes toy fixture + constraint/op/fail-closed unit cases
  let success := Shape.verify_gpt2_shapes
  IO.println ("  Shape safety tests: " ++ (if success then "PASSED" else "FAILED"))
  return success

def main : IO Unit := do
  IO.println "Running Dataset Safety Specifications Test Suite"
  IO.println "=================================================="
  let lineage_ok ← test_lineage
  let lineage_regression_ok ← test_lineage_regression
  let policy_ok ← test_policy
  let optimizer_ok ← test_optimizer
  let shape_ok ← test_shape
  IO.println "=================================================="
  let all_passed := lineage_ok && lineage_regression_ok && policy_ok && optimizer_ok && shape_ok
  if all_passed then
    IO.println "All tests PASSED!"
  else
    IO.println "Some tests FAILED!"
    -- Prefer userError so lake/exe wrappers reliably propagate non-zero status.
    throw (IO.userError "test suite failed")
