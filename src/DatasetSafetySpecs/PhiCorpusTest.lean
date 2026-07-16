/-
# PHI Corpus Parity Test

Runs the shared PHI corpus through Lean `Policy.contains_phi` and fails on mismatch.
-/

import Lean.Data.Json
import DatasetSafetySpecs.Policy

open Policy

namespace PhiCorpusTest

structure CorpusCase where
  text : String
  expectPhi : Bool
  label : String

def jsonStr (j : Lean.Json) : Option String :=
  match j with
  | Lean.Json.str s => some s
  | _ => none

def jsonArray (j : Lean.Json) : Option (Array Lean.Json) :=
  match j with
  | Lean.Json.arr a => some a
  | _ => none

def parse_case (obj : Lean.Json) (expectPhi : Bool) : Option CorpusCase :=
  match obj with
  | Lean.Json.obj fields =>
    let text := fields.find compare "text" |>.bind jsonStr
    let label := fields.find compare "label" |>.bind jsonStr
    match text, label with
    | some text, some label => some { text, expectPhi, label }
    | _, _ => none
  | _ => none

def parse_cases (j : Lean.Json) (expectPhi : Bool) : List CorpusCase :=
  match jsonArray j with
  | none => []
  | some arr => arr.toList.filterMap (parse_case · expectPhi)

def load_corpus (path : System.FilePath) : IO (List CorpusCase) := do
  let contents ← IO.FS.readFile path
  match Lean.Json.parse contents with
  | .error err =>
    IO.eprintln s!"Failed to parse corpus JSON: {err}"
    return []
  | .ok json =>
    match json with
    | Lean.Json.obj fields =>
      let pos := parse_cases (fields.find compare "positive" |>.getD (Lean.Json.arr #[])) true
      let neg := parse_cases (fields.find compare "negative" |>.getD (Lean.Json.arr #[])) false
      let obf := parse_cases (fields.find compare "obfuscated" |>.getD (Lean.Json.arr #[])) true
      return pos ++ neg ++ obf
    | _ =>
      IO.eprintln "Corpus root must be a JSON object"
      return []

def run_cases (cases : List CorpusCase) : IO Bool := do
  let mut failures : List String := []
  for case in cases do
    let got := contains_phi case.text
    if got ≠ case.expectPhi then
      failures := failures ++
        [s!"{case.label}: expected={case.expectPhi} got={got} text={case.text}"]
  if failures.isEmpty then
    IO.println s!"  PHI corpus ({cases.length} cases): PASSED"
    return true
  else
    IO.eprintln s!"  PHI corpus: FAILED ({failures.length} mismatches)"
    for msg in failures.take 20 do
      IO.eprintln s!"    {msg}"
    return false

end PhiCorpusTest

open PhiCorpusTest

def main : IO Unit := do
  let path := System.FilePath.mk "tests/fixtures/phi_corpus.json"
  unless ← path.pathExists do
    throw (IO.userError s!"Missing corpus fixture: {path}")
  let cases ← load_corpus path
  if cases.isEmpty then
    throw (IO.userError "PHI corpus is empty")
  let ok ← run_cases cases
  unless ok do
    throw (IO.userError "PHI corpus mismatches")
