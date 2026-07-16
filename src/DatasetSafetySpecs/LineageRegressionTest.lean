/-
# Lineage Regression Test Module

Comprehensive regression test for ETL DAG hash-chain consistency.
Tests DSS-1 success metric: hash-chain nodes match formal spec.
Fails the process (exit 1) when any case fails.
-/

import DatasetSafetySpecs.Lineage
import DatasetSafetySpecs.Hash

namespace LineageRegressionTest

open Lineage
open Hash

def generate_test_dataset (num_rows : Nat) : Dataset :=
  let test_data := List.range num_rows |>.map (fun i => s!"row_{i}:test_data_{i}")
  mk_dataset test_data "regression_test_dataset"

def filter_transform : Transform :=
  { name := "filter_even_rows"
    params := ["even_only"]
    transform_fn := fun d =>
      { data := d.data.filter (fun row =>
          let row_num := row.splitOn ":" |>.headD "0" |>.toNat? |>.getD 0
          row_num % 2 = 0)
        hash := d.hash
        metadata := d.metadata } }

def map_transform : Transform :=
  { name := "map_uppercase"
    params := ["to_upper"]
    transform_fn := fun d =>
      { data := d.data.map String.toUpper
        hash := d.hash
        metadata := d.metadata } }

def join_transform : Transform :=
  { name := "join_prefix"
    params := ["prefix:processed_"]
    transform_fn := fun d =>
      { data := d.data.map (fun row => s!"processed_{row}")
        hash := d.hash
        metadata := d.metadata } }

def deduplicate_transform : Transform :=
  { name := "deduplicate"
    params := ["remove_duplicates"]
    transform_fn := fun d =>
      { data := d.data.eraseDups
        hash := d.hash
        metadata := d.metadata } }

def create_test_etl_dag : List Transform :=
  [filter_transform, map_transform, join_transform, deduplicate_transform]

def test_shared_hash_vectors : IO Bool := do
  let passed := verify_shared_hash_vectors
  IO.println s!"  Shared hash vectors: {if passed then "PASSED" else "FAILED"}"
  return passed

def test_single_transform (transform : Transform) (dataset : Dataset) : IO Bool := do
  let transformed := apply_transform transform dataset
  let expected_hash := hash_dataset transformed.data
  let actual_hash := transformed.hash
  let passed := expected_hash = actual_hash
  IO.println s!"  Testing {transform.name}: {if passed then "PASSED" else "FAILED"}"
  return passed

def test_etl_chain (transforms : List Transform) (dataset : Dataset) : IO Bool := do
  let mut current_dataset := dataset
  let mut chain_nodes : List ETLNode := []
  for transform in transforms do
    let (node, next) := mk_etl_node transform current_dataset
    let recompute_ok := verify_etl_node_recompute node current_dataset
    if !recompute_ok then
      IO.println s!"  Recompute failed for {transform.name}"
      return false
    chain_nodes := chain_nodes ++ [node]
    current_dataset := next
  let chain := { nodes := chain_nodes, final_hash := current_dataset.hash }
  let chain_valid := verify_etl_chain chain
  IO.println s!"  ETL Chain ({chain_nodes.length} nodes): {if chain_valid then "PASSED" else "FAILED"}"
  return chain_valid

def test_tampered_proof_hash (dataset : Dataset) : IO Bool := do
  let (node, _) := mk_etl_node filter_transform dataset
  -- Prefix guarantees a different digest even if the original started with '0'.
  let bad : ETLNode := { node with proof_hash := "TAMPERED_" ++ node.proof_hash }
  let rejected := !verify_etl_node bad
  IO.println s!"  Tampered proof_hash rejected: {if rejected then "PASSED" else "FAILED"}"
  return rejected

def test_broken_chain_link (dataset : Dataset) : IO Bool := do
  let (n1, d1) := mk_etl_node filter_transform dataset
  let (n2, d2) := mk_etl_node map_transform d1
  let broken : ETLNode := { n2 with input_hash := "deadbeef" ++ n2.input_hash.drop 8 }
  -- Keep proof_hash consistent with the *tampered* input so only the link fails.
  let brokenLinked : ETLNode := {
    broken with
    proof_hash := compute_proof_hash broken.input_hash broken.transform.name broken.output_hash
  }
  let chain : ETLChain := { nodes := [n1, brokenLinked], final_hash := d2.hash }
  let rejected := !verify_etl_chain chain
  IO.println s!"  Broken chain link rejected: {if rejected then "PASSED" else "FAILED"}"
  return rejected

def test_hash_chain_theorem (dataset : Dataset) : IO Bool := do
  let d1 := apply_transform filter_transform dataset
  let d2 := apply_transform map_transform d1
  let expected_hash := hash_dataset d2.data
  let theorem_holds := d2.hash = expected_hash
  IO.println s!"  Hash Chain Theorem: {if theorem_holds then "PASSED" else "FAILED"}"
  return theorem_holds

/-- Run all lineage regression cases. Returns true iff every case passed. -/
def run_regression_test : IO Bool := do
  IO.println "Running Lineage Regression Test (DSS-1)"
  IO.println "============================================================"
  let mut overall := true
  let vectors_ok ← test_shared_hash_vectors
  overall := overall && vectors_ok
  let test_sizes := [100, 1000, 10000]
  for size in test_sizes do
    IO.println s!"\nTesting with {size}-row dataset:"
    IO.println "----------------------------------------"
    let dataset := generate_test_dataset size
    let transforms := create_test_etl_dag
    let mut all_passed := true
    for transform in transforms do
      let passed ← test_single_transform transform dataset
      all_passed := all_passed && passed
    let chain_passed ← test_etl_chain transforms dataset
    all_passed := all_passed && chain_passed
    let theorem_passed ← test_hash_chain_theorem dataset
    all_passed := all_passed && theorem_passed
    let tamper_passed ← test_tampered_proof_hash dataset
    all_passed := all_passed && tamper_passed
    let link_passed ← test_broken_chain_link dataset
    all_passed := all_passed && link_passed
    IO.println s!"\n{size}-row dataset: {if all_passed then "ALL TESTS PASSED" else "SOME TESTS FAILED"}"
    overall := overall && all_passed
  IO.println ("\n" ++ "============================================================")
  if overall then
    IO.println "Regression test completed successfully!"
  else
    IO.println "Regression test FAILED!"
  return overall

def main : IO Unit := do
  let ok ← run_regression_test
  unless ok do
    throw (IO.userError "lineage regression failed")

end LineageRegressionTest
