import Lake
open Lake DSL

require mathlib from git
  "https://github.com/leanprover-community/mathlib4.git" @ "v4.7.0"

package dataset_safety_specs { srcDir := "src" }

@[default_target]
lean_lib DatasetSafetySpecs {
  roots := #[`DatasetSafetySpecs.DatasetSafetySpecs, `DatasetSafetySpecs.Hash, `DatasetSafetySpecs.Lineage, `DatasetSafetySpecs.Policy, `DatasetSafetySpecs.OptimizerLemmas, `DatasetSafetySpecs.OptimizerInduction, `DatasetSafetySpecs.OptimizerChecks, `DatasetSafetySpecs.Optimizer, `DatasetSafetySpecs.Shape, `DatasetSafetySpecs.Guard, `DatasetSafetySpecs.LineageRegressionTest, `DatasetSafetySpecs.LineageRegressionExe]
}

lean_exe extract_guard { root := `DatasetSafetySpecs.ExtractGuard, supportInterpreter := false }
lean_exe shapesafe_verify { root := `DatasetSafetySpecs.ShapeSafeVerify, supportInterpreter := false }
lean_exe test_suite { root := `DatasetSafetySpecs.TestSuite, supportInterpreter := false }
lean_exe benchmark_suite { root := `DatasetSafetySpecs.BenchmarkSuite, supportInterpreter := false }
lean_exe lineage_regression_test { root := `DatasetSafetySpecs.LineageRegressionExe, supportInterpreter := false }
lean_exe phi_corpus_test { root := `DatasetSafetySpecs.PhiCorpusTest, supportInterpreter := false }
