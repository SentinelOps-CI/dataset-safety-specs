/-
# Lineage regression executable entrypoint

Exits non-zero when any lineage regression case fails.
-/

import DatasetSafetySpecs.LineageRegressionTest
import DatasetSafetySpecs.Hash
import DatasetSafetySpecs.Policy

/--
  Keep Policy/Hash in the link set (Windows PE export workaround).
  Intentionally avoids Shape so lineage CI can run independently of shape work.
-/
private def _windows_link_pad : Bool :=
  Hash.verify_shared_hash_vectors && decide (Policy.has_phi {
    phi := []
    age := none
    gdpr_special := []
    custom_fields := []
  } = false)

def main : IO Unit := do
  if !_windows_link_pad then
    IO.println "link pad unexpectedly false"
    throw (IO.userError "lineage regression link pad failed")
  let ok ← LineageRegressionTest.run_regression_test
  if !ok then
    throw (IO.userError "lineage regression failed")