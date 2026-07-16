/-
# Guard Extractor Lake Plugin

Lake plugin for extracting Rust and Python guards from Lean predicates.
Implements DSS-5: ETL Guard Extractor.

Usage:
    lake exe extract_guard
-/

import DatasetSafetySpecs.Guard

def main : IO Unit := do
  IO.println "Dataset Safety Specs - Guard Extractor"
  IO.println "====================================="

  unless Guard.verify_conformance do
    IO.eprintln "✗ Lean conformance fixtures failed"
    return

  IO.println "Creating output directories..."
  IO.FS.createDirAll "extracted/rust/src"
  IO.FS.createDirAll "extracted/python/ds_guard"
  IO.FS.createDirAll "extracted/python/tests"

  IO.println "Extracting guards from Lean predicates..."
  let bundle := Guard.extract_all_guards

  IO.println "Generating Rust guard module..."
  IO.FS.writeFile "extracted/rust/src/lib.rs" bundle.rust_module
  IO.FS.writeFile "extracted/rust/Cargo.toml" bundle.cargo_toml

  IO.println "Generating Python guard modules..."
  IO.FS.writeFile "extracted/python/ds_guard/core.py" bundle.python_core
  IO.FS.writeFile "extracted/python/ds_guard/__init__.py" bundle.python_init
  IO.FS.writeFile "extracted/python/setup.py" bundle.setup_py

  IO.println "✓ Guard extraction completed!"
  IO.println ""
  IO.println "To build and test:"
  IO.println "  cd extracted/rust && cargo test"
  IO.println "  cd extracted/python && pip install -e . && python -m pytest"
