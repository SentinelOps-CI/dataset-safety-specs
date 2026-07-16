/-
# Shape Safety Verifier Module

Formal verification of tensor shape consistency in computation graphs.
Implements DSS-4: Shape-Safety Verifier.
-/

import Lean.Data.Json

namespace Shape

/-- A dimension may be a known natural number or a symbolic name (dynamic shape). -/
inductive ShapeDim where
  | known (n : Nat)
  | symbolic (name : String)
  deriving Repr, BEq, Inhabited

/-- Tensor shape representation with optional symbolic dimensions. -/
structure TensorShape where
  dims : List ShapeDim
  deriving Repr, BEq, Inhabited

def static_dims (shape : TensorShape) : List Nat :=
  shape.dims.filterMap fun
    | .known n => some n
    | .symbolic _ => none

def has_symbolic (shape : TensorShape) : Bool :=
  shape.dims.any fun
    | .symbolic _ => true
    | .known _ => false

/-- Shape constraint for symbolic dimension propagation. -/
structure ShapeConstraint where
  name : String
  value : Nat
  deriving Repr, BEq

def apply_constraints (shape : TensorShape) (constraints : List ShapeConstraint) : TensorShape :=
  let resolve (dim : ShapeDim) : ShapeDim :=
    match dim with
    | .known n => .known n
    | .symbolic name =>
      match constraints.find? (fun c => c.name == name) with
      | some c => .known c.value
      | none => .symbolic name
  { dims := shape.dims.map resolve }

def dim_mul (dims : List ShapeDim) : Option Nat :=
  dims.foldlM (fun acc d =>
    match d with
    | .known n => some (acc * n)
    | .symbolic _ => none) 1

/-- Multiset-remove the first occurrence of `x` from `xs`, if present. -/
def remove_one_dim (xs : List ShapeDim) (x : ShapeDim) : Option (List ShapeDim) :=
  match xs with
  | [] => none
  | y :: ys =>
    if y == x then some ys
    else
      match remove_one_dim ys x with
      | some zs => some (y :: zs)
      | none => none

/-- Cancel identical factors (knowns by value, symbolics by name) from both sides. -/
partial def cancel_matching_dims (as bs : List ShapeDim) : List ShapeDim × List ShapeDim :=
  match as with
  | [] => ([], bs)
  | a :: rest =>
    match remove_one_dim bs a with
    | some bs' => cancel_matching_dims rest bs'
    | none =>
      let (as', bs') := cancel_matching_dims rest bs
      (a :: as', bs')

/-- Product of remaining known dims; `none` if any symbolic remains. -/
def known_product (dims : List ShapeDim) : Option Nat :=
  dims.foldlM (fun acc d =>
    match d with
    | .known n => some (acc * n)
    | .symbolic _ => none) 1

/-- Reshape element-count check: accept only when equality is provable.
    - Fully static: compare `dim_mul` products.
    - Partially symbolic: cancel matching known/symbolic factors; require both
      remainders empty of symbolics and equal known products.
    - Otherwise fail-closed (no silent accept). -/
def reshape_numel_ok (input out : TensorShape) : Bool :=
  match dim_mul input.dims, dim_mul out.dims with
  | some inN, some outN => inN == outN
  | _, _ =>
    let (left, right) := cancel_matching_dims input.dims out.dims
    match known_product left, known_product right with
    | some l, some r => l == r
    | _, _ => false

/-- ONNX operation types (alias OpType retained for generated specs).
    `Unsupported` is fail-closed: never treated as Identity.
    `Expand` / `Tile` / `Resize` (integer or fractional scales with ONNX floor, or sizes)
    and `Concat` (incl. KV past/present on a known seq axis with unified batch) are
    first-class when sound.
    Non-goals: fused MultiHeadAttention / GroupQueryAttention / domain Attention kernels
    without extractable shape attrs; ROI-as-shape for Resize; arbitrary custom ops. -/
inductive ONNXOp where
  | Conv | MatMul | Add | Relu | MaxPool | Flatten | Linear | Gemm | Softmax | LayerNorm | Identity
  | Transpose | Reshape | Concat | Slice | Expand | Tile | Resize | Unsupported
  deriving Repr, BEq, Inhabited

abbrev OpType := ONNXOp

/-- ONNX node in computation graph -/
structure ONNXNode where
  name : String
  op_type : ONNXOp
  inputs : List String
  outputs : List String
  attributes : List (String × String)
  symbolic_hints : List ShapeConstraint := []
  deriving Repr, Inhabited

/-- ONNX graph -/
structure ONNXGraph where
  nodes : List ONNXNode
  inputs : List (String × TensorShape)
  outputs : List (String × TensorShape)
  initializers : List (String × TensorShape) := []
  inferred_shapes : List (String × TensorShape) := []
  deriving Repr, Inhabited

structure ONNXParseResult where
  graph : ONNXGraph
  parse_success : Bool
  errors : List String
  deriving Repr, Inhabited

namespace JsonParse

def jsonArray (j : Lean.Json) : Option (Array Lean.Json) :=
  match j with
  | Lean.Json.arr a => Option.some a
  | _ => Option.none

def jsonStr (j : Lean.Json) : Option String :=
  match j with
  | Lean.Json.str s => Option.some s
  | _ => Option.none

def parseDim (j : Lean.Json) : ShapeDim :=
  match j with
  | Lean.Json.num n =>
    if n.exponent == 0 then
      match n.mantissa with
      | Int.ofNat k => ShapeDim.known k
      | Int.negSucc _ => ShapeDim.known 0
    else
      ShapeDim.known 0
  | Lean.Json.str s =>
    match String.toNat? s with
    | Option.some v => ShapeDim.known v
    | Option.none => ShapeDim.symbolic s
  | _ => ShapeDim.known 1

def parseShape (j : Lean.Json) : TensorShape :=
  match jsonArray j with
  | Option.some arr => TensorShape.mk (List.map parseDim arr.toList)
  | Option.none => TensorShape.mk []

def parseStringList (j : Lean.Json) : List String :=
  match jsonArray j with
  | Option.none => []
  | Option.some arr => List.filterMap jsonStr arr.toList

def parseAttrPair (j : Lean.Json) : Option (String × String) :=
  match jsonArray j with
  | Option.none => Option.none
  | Option.some arr =>
    if arr.size < 2 then Option.none
    else
      match jsonStr (arr.get! 0), jsonStr (arr.get! 1) with
      | Option.some k, Option.some v => Option.some (k, v)
      | _, _ => Option.none

def parseNamedShape (j : Lean.Json) : Option (String × TensorShape) :=
  match jsonArray j with
  | Option.none => Option.none
  | Option.some arr =>
    if arr.size < 2 then Option.none
    else
      match jsonStr (arr.get! 0) with
      | Option.some name => Option.some (name, parseShape (arr.get! 1))
      | Option.none => Option.none

def parseOpType (s : String) : ONNXOp :=
  match s with
  | "Conv" => ONNXOp.Conv
  | "MatMul" => ONNXOp.MatMul
  | "Add" => ONNXOp.Add
  | "Relu" => ONNXOp.Relu
  | "MaxPool" => ONNXOp.MaxPool
  | "Flatten" => ONNXOp.Flatten
  | "Gemm" | "Linear" => ONNXOp.Gemm
  | "Softmax" => ONNXOp.Softmax
  | "LayerNormalization" | "LayerNorm" => ONNXOp.LayerNorm
  | "Transpose" => ONNXOp.Transpose
  | "Reshape" => ONNXOp.Reshape
  | "Concat" => ONNXOp.Concat
  | "Slice" => ONNXOp.Slice
  | "Expand" => ONNXOp.Expand
  | "Tile" => ONNXOp.Tile
  | "Resize" => ONNXOp.Resize
  | "Identity" => ONNXOp.Identity
  | _ => ONNXOp.Unsupported

def parseNode (j : Lean.Json) : Option ONNXNode :=
  match j with
  | Lean.Json.obj obj =>
    let name := (obj.find compare "name" |>.bind jsonStr).getD "node"
    let opStr := (obj.find compare "op_type" |>.bind jsonStr).getD "Identity"
    let inputs :=
      match obj.find compare "inputs" with
      | Option.some ij => parseStringList ij
      | Option.none => []
    let outputs :=
      match obj.find compare "outputs" with
      | Option.some oj => parseStringList oj
      | Option.none => []
    let attrs :=
      match obj.find compare "attributes" with
      | Option.some attrJson =>
        match jsonArray attrJson with
        | Option.none => []
        | Option.some arr => List.filterMap parseAttrPair arr.toList
      | Option.none => []
    Option.some {
      name := name
      op_type := parseOpType opStr
      inputs := inputs
      outputs := outputs
      attributes := attrs
    }
  | _ => Option.none

def parseGraphObj (j : Lean.Json) : Option ONNXGraph :=
  match j with
  | Lean.Json.obj obj =>
    let nodes :=
      match obj.find compare "nodes" with
      | Option.none => []
      | Option.some nj =>
        match jsonArray nj with
        | Option.none => []
        | Option.some arr => List.filterMap parseNode arr.toList
    let inputs :=
      match obj.find compare "inputs" with
      | Option.none => []
      | Option.some ij =>
        match jsonArray ij with
        | Option.none => []
        | Option.some arr => List.filterMap parseNamedShape arr.toList
    let outputs :=
      match obj.find compare "outputs" with
      | Option.none => []
      | Option.some oj =>
        match jsonArray oj with
        | Option.none => []
        | Option.some arr => List.filterMap parseNamedShape arr.toList
    let initializers :=
      match obj.find compare "initializers" with
      | Option.none => []
      | Option.some ij =>
        match jsonArray ij with
        | Option.none => []
        | Option.some arr => List.filterMap parseNamedShape arr.toList
    let inferred :=
      match obj.find compare "inferred_shapes" with
      | Option.none => []
      | Option.some ij =>
        match jsonArray ij with
        | Option.none => []
        | Option.some arr => List.filterMap parseNamedShape arr.toList
    Option.some {
      nodes := nodes, inputs := inputs, outputs := outputs
      initializers := initializers, inferred_shapes := inferred
    }
  | _ => Option.none

def parseGraphJson (json_str : String) : Except String ONNXGraph :=
  match Lean.Json.parse json_str with
  | Except.error e => Except.error e
  | Except.ok root =>
    match root with
    | Lean.Json.obj obj =>
      match obj.find compare "graph" with
      | Option.some g =>
        match parseGraphObj g with
        | Option.some graph => Except.ok graph
        | Option.none => Except.error "invalid graph object"
      | Option.none =>
        match parseGraphObj root with
        | Option.some graph => Except.ok graph
        | Option.none => Except.error "missing graph fields"
    | _ => Except.error "expected JSON object"

end JsonParse

def emptyGraph : ONNXGraph :=
  { nodes := [], inputs := [], outputs := [] }

def parse_onnx_json (json_str : String) : IO ONNXGraph := do
  match JsonParse.parseGraphJson json_str.trim with
  | .ok graph => return graph
  | .error err =>
    IO.eprintln s!"Failed to parse ONNX JSON: {err}"
    return emptyGraph

def parse_pytorch_fx_json (json_str : String) : IO ONNXGraph :=
  parse_onnx_json json_str

def parse_onnx_graph (filepath : String) : IO ONNXParseResult := do
  IO.eprintln s!"Parsing ONNX graph from {filepath}"
  -- Prefer `python3` (WSL/Linux); fall back to `python` (CI setup-python / Windows).
  let which3 ← IO.Process.output { cmd := "which", args := #["python3"] }
  let pythonCmd := if which3.exitCode = 0 then "python3" else "python"
  let result ← IO.Process.output {
    cmd := pythonCmd
    args := #["python/real_onnx_parser.py", filepath]
  }
  if result.exitCode = 0 then
    let parsed_graph ← parse_onnx_json result.stdout
    let ok := !(parsed_graph.nodes.isEmpty && parsed_graph.inputs.isEmpty)
    return {
      graph := parsed_graph
      parse_success := ok
      errors := if ok then [] else ["parsed empty graph from parser stdout"]
    }
  else
    return {
      graph := emptyGraph
      parse_success := false
      errors := [result.stderr]
    }

def parse_pytorch_fx_graph (filepath : String) : IO ONNXParseResult := do
  IO.eprintln s!"Parsing PyTorch FX graph from {filepath}"
  let result ← IO.Process.output {
    cmd := "python"
    args := #["python/pytorch_fx_parser.py", filepath]
  }
  if result.exitCode = 0 then
    let parsed_graph ← parse_pytorch_fx_json result.stdout
    let ok := !(parsed_graph.nodes.isEmpty && parsed_graph.inputs.isEmpty)
    return {
      graph := parsed_graph
      parse_success := ok
      errors := if ok then [] else ["parsed empty FX graph from parser stdout"]
    }
  else
    return {
      graph := emptyGraph
      parse_success := false
      errors := [result.stderr]
    }

def get_attr (attrs : List (String × String)) (key : String) : Option String :=
  attrs.find? (fun p => p.1 == key) |>.map Prod.snd

def parse_int_list (s : String) : List Nat :=
  s.splitOn "," |>.filterMap String.toNat?

/-- Parse a decimal Nat, or a whole-number float token (`2.0` → 2). Rejects fractions. -/
def parse_nat_or_whole_float (t : String) : Option Nat :=
  let t := t.trim
  if t.isEmpty then none
  else
    match String.toNat? t with
    | some n => some n
    | none =>
      if t.endsWith ".0" then String.toNat? (t.dropRight 2).trim
      else none

/-- Positive rational `num/den` with `den > 0`, `num > 0`, reduced by gcd. -/
def parse_pos_rat (t : String) : Option (Nat × Nat) :=
  let t := t.trim
  if t.isEmpty then none
  else if t.front == '-' then none
  else
    let parts := t.splitOn "."
    match parts with
    | [whole] =>
      match String.toNat? whole with
      | some n => if n == 0 then none else some (n, 1)
      | none => none
    | [whole, frac] =>
      if frac.isEmpty then
        match String.toNat? whole with
        | some n => if n == 0 then none else some (n, 1)
        | none => none
      else
        match String.toNat? (if whole.isEmpty then "0" else whole), String.toNat? frac with
        | some w, some f =>
          let den := 10 ^ frac.length
          let num := w * den + f
          if num == 0 then none
          else
            let g := Nat.gcd num den
            some (num / g, den / g)
        | _, _ => none
    | _ => none

/-- Integer sizes for Resize: each token must be a positive whole number. -/
def parse_scale_list (s : String) : Option (List Nat) :=
  let parts := s.splitOn "," |>.map String.trim |>.filter (fun t => !t.isEmpty)
  if parts.isEmpty then none
  else
    parts.foldlM (fun acc t =>
      match parse_nat_or_whole_float t with
      | some n => if n == 0 then none else some (acc ++ [n])
      | none => none) []

/-- Resize scales as positive rationals (`1.5` → 3/2, `2` → 2/1). -/
def parse_rat_scale_list (s : String) : Option (List (Nat × Nat)) :=
  let parts := s.splitOn "," |>.map String.trim |>.filter (fun t => !t.isEmpty)
  if parts.isEmpty then none
  else
    parts.foldlM (fun acc t =>
      match parse_pos_rat t with
      | some r => some (acc ++ [r])
      | none => none) []

/-- Signed integer for Softmax/axis attributes (`-1`, `3`). -/
def parse_signed_int (s : String) : Option Int :=
  let t := s.trim
  if t.isEmpty then none
  else if t.front == '-' then
    match String.toNat? (t.drop 1).trim with
    | some n => some (Int.neg (Int.ofNat n))
    | none => none
  else
    match String.toNat? t with
    | some n => some (Int.ofNat n)
    | none => none

/-- Normalize ONNX axis into `[0, rank)` (negative counts from the end). -/
def normalize_axis (axis : Int) (rank : Nat) : Option Nat :=
  if rank == 0 then none
  else
    let a : Int := if axis < 0 then axis + Int.ofNat rank else axis
    match a with
    | Int.ofNat n => if n < rank then some n else none
    | Int.negSucc _ => none

/-- ONNX Slice exclusive-end sentinel: INT32_MAX and above mean “to end of axis”. -/
def slice_to_end_sentinel : Nat := 2147483647

def is_slice_to_end (endVal : Nat) : Bool :=
  endVal >= slice_to_end_sentinel

/-- One token of an ONNX reshape target: known, symbolic, or `-1` (infer). -/
inductive ReshapeTok where
  | known (n : Nat)
  | symbolic (name : String)
  | infer
  deriving Repr, BEq, DecidableEq

def parse_reshape_tok (t : String) : Option ReshapeTok :=
  let t := t.trim
  if t.isEmpty then none
  else if t == "-1" then some .infer
  else
    match String.toNat? t with
    | some n => some (.known n)
    | none => some (.symbolic t)

def parse_reshape_toks (s : String) : List ReshapeTok :=
  s.splitOn "," |>.filterMap parse_reshape_tok

def count_infer (toks : List ReshapeTok) : Nat :=
  toks.foldl (fun acc t => match t with | .infer => acc + 1 | _ => acc) 0

/-- Non-infer tokens as `ShapeDim` (used for factor cancel against the input). -/
def reshape_toks_without_infer (toks : List ReshapeTok) : List ShapeDim :=
  toks.filterMap fun
    | .known n => some (.known n)
    | .symbolic name => some (.symbolic name)
    | .infer => none

def fill_infer (toks : List ReshapeTok) (d : ShapeDim) : List ShapeDim :=
  toks.map fun
    | .known n => .known n
    | .symbolic name => .symbolic name
    | .infer => d

def reshape_toks_to_dims (toks : List ReshapeTok) : List ShapeDim :=
  toks.map fun
    | .known n => .known n
    | .symbolic name => .symbolic name
    | .infer => .known 0

/-- Parse reshape target dims: numeric → known, `-1` → infer sentinel consumed by
    `resolve_reshape_target`, other non-empty → symbolic. Empty tokens skipped. -/
def parse_shape_dims (s : String) : List ShapeDim :=
  reshape_toks_to_dims (parse_reshape_toks s |>.filter (· != .infer))

/-- Resolve reshape target including at most one ONNX `-1` inferred dim.
    Computes the missing dim when remaining known/symbolic products allow a unique
    nonnegative integer solution (factor cancel); otherwise fail-closed. -/
def resolve_reshape_target (input : TensorShape) (s : String) : Option (List ShapeDim) :=
  let toks := parse_reshape_toks s
  if toks.isEmpty then none
  else
    let nInfer := count_infer toks
    if nInfer > 1 then none
    else if nInfer == 0 then
      some (reshape_toks_to_dims toks)
    else
      let nonInfer := reshape_toks_without_infer toks
      let (left, right) := cancel_matching_dims input.dims nonInfer
      match known_product left, known_product right with
      | some inRem, some outRem =>
        if outRem == 0 then none
        else if inRem % outRem != 0 then none
        else some (fill_infer toks (.known (inRem / outRem)))
      | _, _ => none

def lookup_shape (env : List (String × TensorShape)) (name : String) : Option TensorShape :=
  env.find? (fun p => p.1 == name) |>.map Prod.snd

def insert_shape (env : List (String × TensorShape)) (name : String) (shape : TensorShape) :
    List (String × TensorShape) :=
  (name, shape) :: env.filter (fun p => p.1 != name)

def init_shape_env (graph : ONNXGraph) : List (String × TensorShape) :=
  let fromInputs := graph.inputs
  let fromInits := graph.initializers
  fromInits.foldl (fun acc p => insert_shape acc p.1 p.2)
    (fromInputs.foldl (fun acc p => insert_shape acc p.1 p.2) graph.inferred_shapes)

/-- Substitution map for symbolic dimension unification. -/
abbrev DimSubst := List (String × ShapeDim)

def bind_subst (subst : DimSubst) (name : String) (d : ShapeDim) : DimSubst :=
  (name, d) :: subst.filter (fun p => p.1 != name)

/-- Resolve a dimension under substitution (bounded chase). -/
def resolve_dim (subst : DimSubst) (d : ShapeDim) : ShapeDim :=
  let rec go (fuel : Nat) (cur : ShapeDim) : ShapeDim :=
    match fuel, cur with
    | 0, _ => cur
    | _fuel + 1, .known n => .known n
    | fuel + 1, .symbolic name =>
      match subst.find? (fun p => p.1 == name) with
      | none => .symbolic name
      | some (_, d') => go fuel d'
  go 64 d

def apply_subst_shape (subst : DimSubst) (shape : TensorShape) : TensorShape :=
  { dims := shape.dims.map (resolve_dim subst) }

/-- Unify two dims: known≠known fails; symbolic binds to known/symbolic; consistent re-use required. -/
def unify_dim (subst : DimSubst) (a b : ShapeDim) : Option DimSubst :=
  let a' := resolve_dim subst a
  let b' := resolve_dim subst b
  match a', b' with
  | .known na, .known nb => if na == nb then some subst else none
  | .symbolic sa, .symbolic sb =>
    if sa == sb then some subst else some (bind_subst subst sa (.symbolic sb))
  | .symbolic sa, kb@(.known _) => some (bind_subst subst sa kb)
  | ka@(.known _), .symbolic sb => some (bind_subst subst sb ka)

def unify_dim_list (subst : DimSubst) (as bs : List ShapeDim) : Option DimSubst :=
  if as.length != bs.length then none
  else (as.zip bs).foldlM (fun s p => unify_dim s p.1 p.2) subst

/-- Structural equality without binding: known≠known fails; identical symbolic names match;
    mixed symbolic↔known is *not* auto-equal (use `unify_dim`). -/
def dim_eq (a b : ShapeDim) : Bool :=
  match a, b with
  | .known na, .known nb => na == nb
  | .symbolic sa, .symbolic sb => sa == sb
  | _, _ => false

def dims_eq_list (as bs : List ShapeDim) : Bool :=
  as.length == bs.length && (as.zip bs).all fun (a, b) => dim_eq a b

def is_perm (perm : List Nat) (n : Nat) : Bool :=
  perm.length == n &&
    (List.range n).all fun i => (perm.filter (· == i)).length == 1

def sum_known_dims (dims : List ShapeDim) : Option Nat :=
  dims.foldlM (fun acc d =>
    match d with
    | .known n => some (acc + n)
    | .symbolic _ => none) 0

/-- Ceil division for spatial auto_pad output sizing. -/
def ceil_div (a b : Nat) : Nat :=
  if b == 0 then 0 else (a + b - 1) / b

/-- ONNX `auto_pad` SAME_UPPER / SAME_LOWER pad split (NCHW spatial axes). -/
def auto_pad_split (inSz k stride : Nat) (sameUpper : Bool) : Nat × Nat :=
  let out := ceil_div inSz stride
  let total := Nat.max 0 ((out - 1) * stride + k - inSz)
  if sameUpper then (total / 2, total - total / 2) else (total - total / 2, total / 2)

def conv_spatial_out (inSz k stride padBegin padEnd : Nat) : Nat :=
  if stride == 0 then 0 else (inSz + padBegin + padEnd - k) / stride + 1

def resolve_conv_pads (height width kH kW strideH strideW : Nat) (pads : List Nat)
    (autoPad : Option String) : Option (Nat × Nat × Nat × Nat) :=
  match autoPad with
  | some ap =>
    if ap == "SAME_UPPER" then
      let (pbH, peH) := auto_pad_split height kH strideH true
      let (pbW, peW) := auto_pad_split width kW strideW true
      some (pbH, peH, pbW, peW)
    else if ap == "SAME_LOWER" then
      let (pbH, peH) := auto_pad_split height kH strideH false
      let (pbW, peW) := auto_pad_split width kW strideW false
      some (pbH, peH, pbW, peW)
    else if ap == "VALID" then
      some (0, 0, 0, 0)
    else
      if pads.length >= 4 then
        some (pads.getD 0 0, pads.getD 2 0, pads.getD 1 0, pads.getD 3 0)
      else
        some (0, 0, 0, 0)
  | none =>
    if pads.length >= 4 then
      some (pads.getD 0 0, pads.getD 2 0, pads.getD 1 0, pads.getD 3 0)
    else
      some (0, 0, 0, 0)

def set_dim (dims : List ShapeDim) (idx : Nat) (d : ShapeDim) : List ShapeDim :=
  (List.range dims.length).map fun i =>
    if i == idx then d else dims.getD i (.known 0)

/-- Numpy-style right-aligned broadcast unify; returns broadcasted result dims. -/
def broadcast_unify (subst : DimSubst) (a b : List ShapeDim) :
    Option (List ShapeDim × DimSubst) :=
  let n := Nat.max a.length b.length
  let padLeft (dims : List ShapeDim) : List ShapeDim :=
    List.replicate (n - dims.length) (.known 1) ++ dims
  let a' := padLeft a
  let b' := padLeft b
  (List.range n).foldlM (fun acc i =>
    let s := acc.2
    let da := resolve_dim s (a'.getD i (.known 1))
    let db := resolve_dim s (b'.getD i (.known 1))
    match da, db with
    | .known 1, other => some (acc.1 ++ [other], s)
    | other, .known 1 => some (acc.1 ++ [other], s)
    | _, _ =>
      match unify_dim s da db with
      | none => none
      | some s' => some (acc.1 ++ [resolve_dim s' da], s')) ([], subst)

/-- Split rank≥2 dims into (batch_prefix, rows, cols) for MatMul. -/
def matmul_matrix_parts (dims : List ShapeDim) :
    Option (List ShapeDim × ShapeDim × ShapeDim) :=
  match dims with
  | [] => none
  | [_] => none
  | _ =>
    let cols := dims.getLast!
    let withoutCols := dims.dropLast
    let rows := withoutCols.getLast!
    let batch := withoutCols.dropLast
    some (batch, rows, cols)

/-- ONNX/numpy.matmul: unify contracting dims; broadcast batch prefixes.
    Covers 2D×2D, 3D×2D / 2D×3D, batched 3D×3D, and 4D Attention QK-style. -/
def infer_matmul (a b : TensorShape) (subst : DimSubst) :
    Option (TensorShape × DimSubst) :=
  match matmul_matrix_parts a.dims, matmul_matrix_parts b.dims with
  | some (batchA, m, k1), some (batchB, k2, n) =>
    match unify_dim subst k1 k2 with
    | none => none
    | some s =>
      match broadcast_unify s batchA batchB with
      | none => none
      | some (batchOut, s') =>
        some ({ dims := batchOut ++ [resolve_dim s' m, resolve_dim s' n] }, s')
  | _, _ => none

/-- ONNX Gemm is 2D×2D only (fail-closed for higher rank). -/
def infer_gemm (a b : TensorShape) (subst : DimSubst) :
    Option (TensorShape × DimSubst) :=
  match a.dims, b.dims with
  | [m, n1], [n2, p] =>
    match unify_dim subst n1 n2 with
    | some s => some ({ dims := [resolve_dim s m, resolve_dim s p] }, s)
    | none => none
  | _, _ => none

/-- ONNX Expand: right-pad input with leading 1s to target rank; each dim must be
    1 (expand) or unify with the target dim. Otherwise fail-closed. -/
def expand_to_shape (subst : DimSubst) (input target : List ShapeDim) :
    Option (List ShapeDim × DimSubst) :=
  if target.length < input.length then none
  else
    let pad := List.replicate (target.length - input.length) (.known 1) ++ input
    (List.range target.length).foldlM (fun acc i =>
      let s := acc.2
      let di := resolve_dim s (pad.getD i (.known 1))
      let dt := resolve_dim s (target.getD i (.known 1))
      match di with
      | .known 1 => some (acc.1 ++ [dt], s)
      | _ =>
        match unify_dim s di dt with
        | none => none
        | some s' => some (acc.1 ++ [resolve_dim s' dt], s')) ([], subst)

/-- Tile along each axis: known×known multiplies; symbolic only when repeat=1. -/
def tile_dims (subst : DimSubst) (dims : List ShapeDim) (repeats : List Nat) :
    Option (List ShapeDim) :=
  if dims.length != repeats.length then none
  else
    (dims.zip repeats).foldlM (fun acc p =>
      let d := p.1
      let r := p.2
      if r == 0 then none
      else
        match resolve_dim subst d with
        | .known n => some (acc ++ [.known (n * r)])
        | .symbolic name =>
          if r == 1 then some (acc ++ [.symbolic name]) else none) []

/-- Unify all non-`axis` dims of `first` against every shape in `rest`. -/
def unify_concat_non_axis (subst : DimSubst) (first : TensorShape) (rest : List TensorShape)
    (axis rank : Nat) : Option DimSubst :=
  rest.foldlM (fun s sh =>
    (List.range rank).foldlM (fun s i =>
      if i == axis then some s
      else unify_dim s (first.dims.getD i (.known 0)) (sh.dims.getD i (.known 0))) s) subst

/-- Apply static Slice starts/ends along axes.
    Known dims: reject out-of-range bounds (strict), except ONNX INT_MAX / missing
    ends which clamp to the axis length (“to-end”).
    Symbolic dims (unresolved): fail-closed — cannot prove start/end ≤ dim.
    (If subst resolves a symbolic to known, the known path applies.) -/
def apply_slice_dims (subst : DimSubst) (dims : List ShapeDim)
    (starts ends axes : List Nat) : Option (List ShapeDim) :=
  (List.range starts.length).foldlM (fun outDims i =>
    let axis := axes.getD i 0
    let start := starts.getD i 0
    let endVal := ends.getD i 0
    let toEnd := is_slice_to_end endVal
    match resolve_dim subst (outDims.getD axis (.known 0)) with
    | .known n =>
      let effectiveEnd := if toEnd then n else endVal
      if effectiveEnd < start then none
      else if start > n || effectiveEnd > n then none
      else some (set_dim outDims axis (.known (effectiveEnd - start)))
    | .symbolic _ => none) dims

/-- Resize via `scales` as positive rationals.
    ONNX policy (scales mode): `out = floor(in * scale)` = `(n * num) / den` (Nat div).
    Symbolic dims only when scale is exactly 1 (`num == den`). -/
def resize_by_scales (subst : DimSubst) (dims : List ShapeDim) (scales : List (Nat × Nat)) :
    Option (List ShapeDim) :=
  if dims.length != scales.length then none
  else
    (dims.zip scales).foldlM (fun acc p =>
      let d := p.1
      let num := p.2.1
      let den := p.2.2
      if num == 0 || den == 0 then none
      else
        match resolve_dim subst d with
        | .known n => some (acc ++ [.known ((n * num) / den)])
        | .symbolic name =>
          if num == den then some (acc ++ [.symbolic name]) else none) []

/-- Resize via explicit `sizes`: each size is a known Nat; rank must match.
    Symbolic input dims are allowed (sizes fully determine the output rank/shape). -/
def resize_by_sizes (sizes : List Nat) : Option (List ShapeDim) :=
  if sizes.isEmpty then none
  else if sizes.any (· == 0) then none
  else some (sizes.map ShapeDim.known)

/-- Softmax preserves shape; axis must normalize into `[0, rank)`. -/
def infer_softmax (input : TensorShape) (attrs : List (String × String)) (subst : DimSubst) :
    Option (TensorShape × DimSubst) :=
  if input.dims.isEmpty then none
  else
    let axisRaw := (get_attr attrs "axis").getD "-1"
    match parse_signed_int axisRaw with
    | none => none
    | some ax =>
      match normalize_axis ax input.dims.length with
      | none => none
      | some _ => some (input, subst)

/-- Infer output shape for a single op; threads a constraint substitution environment. -/
def infer_shape (op : ONNXOp) (input_shapes : List TensorShape) (attrs : List (String × String))
    (subst : DimSubst) : Option (TensorShape × DimSubst) :=
  match op, input_shapes with
  | .Identity, (input :: _) => some (input, subst)
  | .Transpose, (input :: _) =>
    match get_attr attrs "perm" with
    | some s =>
      let perm := parse_int_list s
      let n := input.dims.length
      if !(is_perm perm n) then none
      else
        let out := perm.map fun i => input.dims.getD i (.known 0)
        some ({ dims := out }, subst)
    | none =>
      some ({ dims := input.dims.reverse }, subst)
  | .Reshape, (input :: _) =>
    match get_attr attrs "shape" with
    | some s =>
      match resolve_reshape_target input s with
      | none => none
      | some target =>
        if target.isEmpty then none
        else
          let out : TensorShape := { dims := target }
          if reshape_numel_ok input out then some (out, subst) else none
    | none => none
  | .Unsupported, _ => none
  | .Concat, first :: rest =>
    -- Axis via Softmax-style signed normalize; non-axis dims must unify; axis dims
    -- must all resolve to known Nats (sum). Symbolic axis lengths → fail-closed
    -- (no invented `concat_axis` size — KV past+present only when seq lens are known).
    let axisRaw := (get_attr attrs "axis").getD "0"
    match parse_signed_int axisRaw with
    | none => none
    | some ax =>
      match normalize_axis ax first.dims.length with
      | none => none
      | some axis =>
        let rank := first.dims.length
        if !(rest.all fun sh => sh.dims.length == rank) then none
        else
          match unify_concat_non_axis subst first rest axis rank with
          | none => none
          | some s =>
            let axisDims :=
              (first :: rest).map fun sh => resolve_dim s (sh.dims.getD axis (.known 0))
            match sum_known_dims axisDims with
            | some total =>
              let outDims := (List.range rank).map fun i =>
                if i == axis then ShapeDim.known total
                else resolve_dim s (first.dims.getD i (.known 0))
              some ({ dims := outDims }, s)
            | none => none
  | .Slice, (input :: _) =>
    let starts := parse_int_list (get_attr attrs "starts" |>.getD "")
    if starts.isEmpty then none
    else
      -- Missing ends ⇒ to-end on every listed start (ONNX clamp-to-dim).
      let ends :=
        match get_attr attrs "ends" with
        | none => starts.map (fun _ => slice_to_end_sentinel)
        | some s =>
          let parsed := parse_int_list s
          if parsed.isEmpty then starts.map (fun _ => slice_to_end_sentinel)
          else parsed
      if starts.length != ends.length then none
      else
        let axes :=
          match get_attr attrs "axes" with
          | some ax => parse_int_list ax
          | none => List.range starts.length
        if axes.length != starts.length then none
        else if !(axes.all fun a => a < input.dims.length) then none
        else
          match apply_slice_dims subst input.dims starts ends axes with
          | some outDims => some ({ dims := outDims }, subst)
          | none => none
  | .Resize, (input :: _) =>
    -- Exactly one of sizes / scales. ROI is not a shape driver → reject if present.
    -- Scales use ONNX floor(in * scale); mode/coordinate attrs ignored for shape.
    if (get_attr attrs "roi").isSome then none
    else
      let hasSizes := (get_attr attrs "sizes").isSome
      let hasScales := (get_attr attrs "scales").isSome
      if hasSizes && hasScales then none
      else if hasSizes then
        match get_attr attrs "sizes" |>.bind parse_scale_list with
        | none => none
        | some sizes =>
          if sizes.length != input.dims.length then none
          else
            match resize_by_sizes sizes with
            | some dims => some ({ dims := dims }, subst)
            | none => none
      else if hasScales then
        match get_attr attrs "scales" |>.bind parse_rat_scale_list with
        | none => none
        | some scales =>
          match resize_by_scales subst input.dims scales with
          | some dims => some ({ dims := dims }, subst)
          | none => none
      else none
  | .Conv, [input, kernel] =>
    match input.dims, kernel.dims with
    | [batch, channels, height, width], [out_ch, in_ch, k_h, k_w] =>
      match unify_dim subst channels in_ch with
      | none => none
      | some s =>
        match resolve_dim s height, resolve_dim s width,
              resolve_dim s k_h, resolve_dim s k_w with
        | .known h, .known w, .known kh, .known kw =>
          let strides := parse_int_list (get_attr attrs "strides" |>.getD "1,1")
          let strideH := strides.getD 0 1
          let strideW := strides.getD 1 1
          let pads := parse_int_list (get_attr attrs "pads" |>.getD "")
          let autoPad := get_attr attrs "auto_pad"
          match resolve_conv_pads h w kh kw strideH strideW pads autoPad with
          | none => none
          | some (padH0, padH1, padW0, padW1) =>
            let out_h := conv_spatial_out h kh strideH padH0 padH1
            let out_w := conv_spatial_out w kw strideW padW0 padW1
            some ({ dims := [resolve_dim s batch, resolve_dim s out_ch, .known out_h, .known out_w] }, s)
        | _, _, _, _ =>
          some ({ dims := [resolve_dim s batch, resolve_dim s out_ch,
                           .symbolic "H_out", .symbolic "W_out"] }, s)
    | _, _ => none
  | .MatMul, [a, b] => infer_matmul a b subst
  | .Gemm, [a, b] => infer_gemm a b subst
  | .Gemm, [a, b, _bias] => infer_shape .Gemm [a, b] attrs subst
  | .Expand, (input :: _) =>
    match get_attr attrs "shape" with
    | some s =>
      let target := parse_reshape_toks s |>.filterMap fun
        | .known n => some (.known n)
        | .symbolic name => some (.symbolic name)
        | .infer => none
      if target.isEmpty then none
      else
        match expand_to_shape subst input.dims target with
        | some (dims, s') => some ({ dims := dims }, s')
        | none => none
    | none => none
  | .Tile, (input :: _) =>
    match get_attr attrs "repeats" with
    | some s =>
      let reps := parse_int_list s
      if reps.isEmpty then none
      else
        match tile_dims subst input.dims reps with
        | some dims => some ({ dims := dims }, subst)
        | none => none
    | none => none
  | .Add, (a :: b :: _) =>
    match broadcast_unify subst a.dims b.dims with
    | some (dims, s) => some ({ dims := dims }, s)
    | none => none
  | .Add, (a :: _) => some (a, subst)
  | .Relu, [input] => some (input, subst)
  | .Softmax, [input] => infer_softmax input attrs subst
  | .LayerNorm, [input] => some (input, subst)
  | .MaxPool, [input] =>
    match input.dims with
    | [batch, channels, height, width] =>
      match resolve_dim subst height, resolve_dim subst width with
      | .known h, .known w =>
        let kernel := parse_int_list (get_attr attrs "kernel_shape" |>.getD "2,2")
        let strides := parse_int_list (get_attr attrs "strides" |>.getD "2,2")
        let sh := strides.getD 0 (kernel.getD 0 2)
        let sw := strides.getD 1 (kernel.getD 1 2)
        some ({ dims := [batch, channels, .known (h / sh), .known (w / sw)] }, subst)
      | _, _ =>
        some ({ dims := [batch, channels, .symbolic "H_out", .symbolic "W_out"] }, subst)
    | _ => none
  | .Flatten, [input] =>
    match input.dims with
    | batch :: rest =>
      match dim_mul (rest.map (resolve_dim subst)) with
      | some flattened => some ({ dims := [batch, .known flattened] }, subst)
      | none => some ({ dims := [batch, .symbolic "flat"] }, subst)
    | _ => none
  | .Linear, [input, weight] =>
    match input.dims, weight.dims with
    | batch :: inDim :: [], [out_features, in_features] =>
      match unify_dim subst inDim in_features with
      | some s => some ({ dims := [batch, resolve_dim s out_features] }, s)
      | none => none
    | _, _ => none
  | .Linear, [input] =>
    match get_attr attrs "out_features" with
    | some s =>
      match String.toNat? s with
      | some out => some ({ dims := (input.dims.take 1) ++ [.known out] }, subst)
      | none => none
    | none => none
  | _, _ => none

def verify_node_shape (node : ONNXNode) (input_shapes : List TensorShape) : Bool :=
  (infer_shape node.op_type input_shapes node.attributes []).isSome

/-- Propagate shapes through the graph with a shared DimSubst.
    Fail-closed: missing inputs or failed inference yields none (no silent skip). -/
partial def propagate_graph (graph : ONNXGraph) :
    Option (List (String × TensorShape) × DimSubst) :=
  let rec go (env : List (String × TensorShape)) (subst : DimSubst)
      (remaining : List ONNXNode) : Option (List (String × TensorShape) × DimSubst) :=
    match remaining with
    | [] => some (env, subst)
    | node :: rest =>
      let input_shapes :=
        node.inputs.filter (fun n => !n.isEmpty) |>.filterMap (lookup_shape env)
      let required := node.inputs.filter (fun n => !n.isEmpty)
      if input_shapes.length != required.length then
        none
      else
        match infer_shape node.op_type input_shapes node.attributes subst with
        | none => none
        | some (out, subst') =>
          let out' := apply_subst_shape subst' out
          let env' := node.outputs.foldl (fun e o => insert_shape e o out') env
          go env' subst' rest
  go (init_shape_env graph) [] graph.nodes

/-- Fail-closed: empty graphs fail; every declared output must resolve and unify with expected. -/
def verify_graph_shapes (graph : ONNXGraph) : Bool :=
  if graph.nodes.isEmpty || graph.outputs.isEmpty then
    false
  else
    match propagate_graph graph with
    | none => false
    | some (env, subst) =>
      graph.outputs.all fun (name, expected) =>
        match lookup_shape env name with
        | none => false
        | some got =>
          let got' := apply_subst_shape subst got
          let exp' := apply_subst_shape subst expected
          match unify_dim_list subst got'.dims exp'.dims with
          | some _ => true
          | none => false

def verify_dynamic_shape_case : Bool :=
  let input := { dims := [.known 1, .known 128, .known 768] }
  let weight := { dims := [.known 768, .known 768] }
  match infer_shape .MatMul [input, weight] [] [] with
  | some (out, _) => out.dims == [.known 1, .known 128, .known 768]
  | none => false

def verify_symbolic_batch_case : Bool :=
  let input := { dims := [.symbolic "batch", .known 768] }
  match infer_shape .Relu [input] [] [] with
  | some (out, _) => out == input
  | none => false

/-- Constraint unification: symbolic contracting dim binds to known weight dim. -/
def verify_constraint_unify_case : Bool :=
  let input := { dims := [.known 1, .known 128, .symbolic "H"] }
  let weight := { dims := [.known 768, .known 64] }
  match infer_shape .MatMul [input, weight] [] [] with
  | some (out, subst) =>
    resolve_dim subst (.symbolic "H") == .known 768 &&
      out.dims == [.known 1, .known 128, .known 64]
  | none => false

/-- Constraint conflict: known≠known contracting dims must fail. -/
def verify_constraint_conflict_case : Bool :=
  let input := { dims := [.known 2, .known 3] }
  let weight := { dims := [.known 4, .known 5] }
  (infer_shape .Gemm [input, weight] [] []).isNone

/-- Symbolic batch + contracting dim: batch preserved, H binds to weight in-features. -/
def verify_symbolic_batch_matmul_case : Bool :=
  let input := { dims := [.symbolic "B", .known 128, .symbolic "H"] }
  let weight := { dims := [.known 768, .known 64] }
  match infer_shape .MatMul [input, weight] [] [] with
  | some (out, subst) =>
    resolve_dim subst (.symbolic "H") == .known 768 &&
      out.dims == [.symbolic "B", .known 128, .known 64]
  | none => false

/-- Two symbolic contracting names unify (linked), output rank preserved. -/
def verify_symbolic_pair_unify_case : Bool :=
  let input := { dims := [.known 2, .symbolic "K"] }
  let weight := { dims := [.symbolic "K2", .known 5] }
  match infer_shape .Gemm [input, weight] [] [] with
  | some (out, subst) =>
    out.dims == [.known 2, .known 5] &&
      -- After unify, resolving either name yields the same representative.
      resolve_dim subst (.symbolic "K") == resolve_dim subst (.symbolic "K2")
  | none => false

/-- Substitution conflict: H already bound to 768 cannot unify with 512. -/
def verify_unify_conflict_case : Bool :=
  let subst0 : DimSubst := [("H", ShapeDim.known 768)]
  (unify_dim subst0 (.symbolic "H") (.known 512)).isNone

/-- Broadcast Add with incompatible trailing known dims fails closed. -/
def verify_broadcast_conflict_rejected : Bool :=
  (infer_shape .Add
    [{ dims := [.known 2, .known 3] }, { dims := [.known 2, .known 4] }] [] []).isNone

/-- Concat on axis 1 requires matching non-axis dims (fail-closed). -/
def verify_concat_rank_conflict_rejected : Bool :=
  let a := { dims := [.known 2, .known 3] }
  let b := { dims := [.known 3, .known 5] }
  (infer_shape .Concat [a, b] [("axis", "1")] []).isNone

/-- End-to-end graph: symbolic batch/seq through Relu + MatMul, expected output unifies. -/
def verify_symbolic_seq_graph_case : Bool :=
  let graph : ONNXGraph := {
    nodes := [
      { name := "relu", op_type := .Relu, inputs := ["x"],
        outputs := ["h"], attributes := [] },
      { name := "mm", op_type := .MatMul, inputs := ["h", "w"],
        outputs := ["y"], attributes := [] }
    ]
    inputs := [("x", { dims := [.symbolic "batch", .symbolic "seq", .known 32] })]
    outputs := [("y", { dims := [.symbolic "batch", .symbolic "seq", .known 16] })]
    initializers := [("w", { dims := [.known 32, .known 16] })]
  }
  verify_graph_shapes graph

/-- Fail-closed: wrong static output feature dim with symbolic batch still rejects. -/
def verify_symbolic_wrong_output_rejected : Bool :=
  let graph : ONNXGraph := {
    nodes := [
      { name := "mm", op_type := .MatMul, inputs := ["x", "w"],
        outputs := ["y"], attributes := [] }
    ]
    inputs := [("x", { dims := [.symbolic "B", .known 8, .known 16] })]
    outputs := [("y", { dims := [.symbolic "B", .known 8, .known 64] })]
    initializers := [("w", { dims := [.known 16, .known 32] })]
  }
  !(verify_graph_shapes graph)

/-- Fail-closed: symbolic input numel vs static target without a cancellable
    shared factor cannot prove element-count equality → reject. -/
def verify_symbolic_reshape_unproven_rejected : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  (infer_shape .Reshape [input] [("shape", "2,2")] []).isNone

/-- Partial-known reshape OK when shared symbolic factors cancel and known
    products match: `[N,4] → [N,2,2]`. -/
def verify_symbolic_reshape_cancel_ok : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  match infer_shape .Reshape [input] [("shape", "N,2,2")] [] with
  | some (out, _) => out.dims == [.symbolic "N", .known 2, .known 2]
  | none => false

/-- Partial-known reshape rejected when known products disagree after cancel:
    `[N,4] → [N,3,3]`. -/
def verify_symbolic_reshape_cancel_bad : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  (infer_shape .Reshape [input] [("shape", "N,3,3")] []).isNone

/-- Batch/seq dialect: `[B,S,H] → [B,S*H]` via factor cancel of `B`. -/
def verify_symbolic_reshape_batch_seq : Bool :=
  let input := { dims := [.symbolic "B", .symbolic "S", .known 64] }
  match infer_shape .Reshape [input] [("shape", "B,S,8,8")] [] with
  | some (out, _) =>
      out.dims == [.symbolic "B", .symbolic "S", .known 8, .known 8]
  | none => false

/-- ONNX `-1` inferred dim: `[2,3] → [3,-1]` resolves to `[3,2]`. -/
def verify_reshape_infer_dim_ok : Bool :=
  let input := { dims := [.known 2, .known 3] }
  match infer_shape .Reshape [input] [("shape", "3,-1")] [] with
  | some (out, _) => out.dims == [.known 3, .known 2]
  | none => false

/-- ONNX `-1` rejected when product does not divide: `[2,3] → [5,-1]`. -/
def verify_reshape_infer_dim_bad : Bool :=
  let input := { dims := [.known 2, .known 3] }
  (infer_shape .Reshape [input] [("shape", "5,-1")] []).isNone

/-- Multiple `-1` dims are illegal in ONNX reshape → fail-closed. -/
def verify_reshape_multi_infer_rejected : Bool :=
  let input := { dims := [.known 2, .known 3] }
  (infer_shape .Reshape [input] [("shape", "-1,-1")] []).isNone

/-- Symbolic cancel + `-1`: `[N,4] → [N,-1]` resolves inferred dim to 4. -/
def verify_reshape_infer_after_cancel : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  match infer_shape .Reshape [input] [("shape", "N,-1")] [] with
  | some (out, _) => out.dims == [.symbolic "N", .known 4]
  | none => false

/-- `-1` with leftover symbolic on input remainder cannot be inferred → reject. -/
def verify_reshape_infer_symbolic_unproven : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  (infer_shape .Reshape [input] [("shape", "-1,2")] []).isNone

/-- Static Slice OK. -/
def verify_slice_static_case : Bool :=
  let input := { dims := [.known 10, .known 4] }
  match infer_shape .Slice [input] [("starts", "2"), ("ends", "7"), ("axes", "0")] [] with
  | some (out, _) => out.dims == [.known 5, .known 4]
  | none => false

/-- Symbolic Slice axis: bounds cannot be proven → fail-closed. -/
def verify_slice_symbolic_rejected : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  (infer_shape .Slice [input] [("starts", "0"), ("ends", "2"), ("axes", "0")] []).isNone

/-- Slice on a symbolic axis that subst binds to known: bounds checked statically. -/
def verify_slice_symbolic_resolved_ok : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  let subst : DimSubst := [("N", .known 10)]
  match infer_shape .Slice [input] [("starts", "2"), ("ends", "7"), ("axes", "0")] subst with
  | some (out, _) => out.dims == [.known 5, .known 4]
  | none => false

/-- Out-of-range static Slice rejected (non-sentinel ends stay strict). -/
def verify_slice_oob_rejected : Bool :=
  let input := { dims := [.known 5, .known 4] }
  (infer_shape .Slice [input] [("starts", "0"), ("ends", "9"), ("axes", "0")] []).isNone

/-- Slice to-end via INT_MAX sentinel when axis known. -/
def verify_slice_to_end_intmax : Bool :=
  let input := { dims := [.known 10, .known 4] }
  match infer_shape .Slice [input]
      [("starts", "3"), ("ends", "2147483647"), ("axes", "0")] [] with
  | some (out, _) => out.dims == [.known 7, .known 4]
  | none => false

/-- Missing ends attribute ⇒ to-end on known axis. -/
def verify_slice_missing_ends_to_end : Bool :=
  let input := { dims := [.known 8, .known 3] }
  match infer_shape .Slice [input] [("starts", "2"), ("axes", "0")] [] with
  | some (out, _) => out.dims == [.known 6, .known 3]
  | none => false

/-- To-end on unresolved symbolic axis remains fail-closed. -/
def verify_slice_to_end_symbolic_rejected : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  (infer_shape .Slice [input]
    [("starts", "0"), ("ends", "2147483647"), ("axes", "0")] []).isNone

/-- Softmax preserves shape; default axis=-1 OK. -/
def verify_softmax_preserves : Bool :=
  let input := { dims := [.symbolic "B", .known 12, .symbolic "S", .symbolic "T"] }
  match infer_shape .Softmax [input] [] [] with
  | some (out, _) => out.dims == input.dims
  | none => false

/-- Softmax rejects axis out of rank. -/
def verify_softmax_bad_axis_rejected : Bool :=
  let input := { dims := [.known 2, .known 3] }
  (infer_shape .Softmax [input] [("axis", "5")] []).isNone &&
    (infer_shape .Softmax [input] [("axis", "-3")] []).isNone

/-- Softmax accepts negative axis that normalizes into range. -/
def verify_softmax_neg_axis_ok : Bool :=
  let input := { dims := [.known 2, .known 4, .known 8] }
  match infer_shape .Softmax [input] [("axis", "-1")] [] with
  | some (out, _) => out.dims == input.dims
  | none => false

/-- Attention-style path: QK MatMul → Softmax → mask Add (broadcast) → Attn·V MatMul. -/
def verify_attention_softmax_mask_path : Bool :=
  let graph : ONNXGraph := {
    nodes := [
      { name := "qk", op_type := .MatMul, inputs := ["q", "kT"],
        outputs := ["scores"], attributes := [] },
      { name := "sm", op_type := .Softmax, inputs := ["scores"],
        outputs := ["probs"], attributes := [("axis", "-1")] },
      { name := "mask", op_type := .Add, inputs := ["probs", "attn_mask"],
        outputs := ["masked"], attributes := [] },
      { name := "av", op_type := .MatMul, inputs := ["masked", "v"],
        outputs := ["ctx"], attributes := [] }
    ]
    inputs := [
      ("q", { dims := [.symbolic "B", .known 12, .symbolic "S", .known 64] }),
      ("kT", { dims := [.symbolic "B", .known 12, .known 64, .symbolic "T"] }),
      ("attn_mask", { dims := [.known 1, .known 1, .symbolic "S", .symbolic "T"] }),
      ("v", { dims := [.symbolic "B", .known 12, .symbolic "T", .known 64] })
    ]
    outputs := [("ctx", { dims := [.symbolic "B", .known 12, .symbolic "S", .known 64] })]
  }
  verify_graph_shapes graph

/-- Fused / domain Attention ops stay Unsupported (explicit non-goal).
    Never Identity-passthrough: infer returns none; graph verify fails. -/
def verify_fused_attn_kv_unsupported : Bool :=
  JsonParse.parseOpType "MultiHeadAttention" == .Unsupported &&
    JsonParse.parseOpType "Attention" == .Unsupported &&
    JsonParse.parseOpType "GroupQueryAttention" == .Unsupported &&
    JsonParse.parseOpType "com.microsoft.MultiHeadAttention" == .Unsupported &&
    JsonParse.parseOpType "com.microsoft.GroupQueryAttention" == .Unsupported &&
    JsonParse.parseOpType "com.microsoft.Attention" == .Unsupported &&
    (infer_shape .Unsupported
      [{ dims := [.known 1, .known 8, .known 16, .known 64] }] [] []).isNone &&
    !(verify_graph_shapes {
      nodes := [
        { name := "mha", op_type := .Unsupported, inputs := ["q", "k", "v"],
          outputs := ["ctx"], attributes := [] }
      ]
      inputs := [
        ("q", { dims := [.known 1, .known 8, .known 16, .known 64] }),
        ("k", { dims := [.known 1, .known 8, .known 16, .known 64] }),
        ("v", { dims := [.known 1, .known 8, .known 16, .known 64] })
      ]
      outputs := [("ctx", { dims := [.known 1, .known 8, .known 16, .known 64] })]
    })

/-- Custom / unknown domain ops fail verify_graph_shapes (no silent Identity). -/
def verify_custom_domain_op_rejected : Bool :=
  JsonParse.parseOpType "ai.onnx.contrib.FancyOp" == .Unsupported &&
    JsonParse.parseOpType "mydomain.CustomKernel" == .Unsupported &&
    !(verify_graph_shapes {
      nodes := [
        { name := "custom", op_type := .Unsupported, inputs := ["x"],
          outputs := ["y"], attributes := [] }
      ]
      inputs := [("x", { dims := [.known 2, .known 3] })]
      outputs := [("y", { dims := [.known 2, .known 3] })]
    })

/-- KV-cache past∥present Concat on seq axis: unify symbolic batch/heads/dim; sum known seq. -/
def verify_kv_concat_seq_ok : Bool :=
  let past := { dims := [.symbolic "B", .known 8, .known 16, .known 64] }
  let neu := { dims := [.symbolic "B", .known 8, .known 1, .known 64] }
  match infer_shape .Concat [past, neu] [("axis", "2")] [] with
  | some (out, subst) =>
      out.dims == [.symbolic "B", .known 8, .known 17, .known 64] &&
        resolve_dim subst (.symbolic "B") == .symbolic "B"
  | none => false

/-- KV Concat graph: past+new → present with symbolic batch. -/
def verify_kv_concat_graph_ok : Bool :=
  let graph : ONNXGraph := {
    nodes := [
      { name := "kv_cat", op_type := .Concat, inputs := ["past", "new"],
        outputs := ["present"], attributes := [("axis", "2")] }
    ]
    inputs := [
      ("past", { dims := [.symbolic "B", .known 4, .known 8, .known 32] }),
      ("new", { dims := [.symbolic "B", .known 4, .known 2, .known 32] })
    ]
    outputs := [("present", { dims := [.symbolic "B", .known 4, .known 10, .known 32] })]
  }
  verify_graph_shapes graph

/-- KV Concat rejects head/rank conflict (non-axis dims must unify). -/
def verify_kv_concat_conflict_rejected : Bool :=
  let past := { dims := [.symbolic "B", .known 8, .known 16, .known 64] }
  let neu := { dims := [.symbolic "B", .known 4, .known 1, .known 64] }
  (infer_shape .Concat [past, neu] [("axis", "2")] []).isNone &&
    (infer_shape .Concat
      [{ dims := [.known 2, .known 3] }, { dims := [.known 2, .known 3, .known 1] }]
      [("axis", "1")] []).isNone

/-- Symbolic seq axis on Concat is unprovable (cannot invent past+new length) → reject. -/
def verify_kv_concat_symbolic_seq_rejected : Bool :=
  let past := { dims := [.symbolic "B", .known 8, .symbolic "S_past", .known 64] }
  let neu := { dims := [.symbolic "B", .known 8, .known 1, .known 64] }
  (infer_shape .Concat [past, neu] [("axis", "2")] []).isNone

/-- Concat accepts negative axis that normalizes into range. -/
def verify_concat_neg_axis_ok : Bool :=
  let a := { dims := [.known 2, .known 3] }
  let b := { dims := [.known 2, .known 5] }
  match infer_shape .Concat [a, b] [("axis", "-1")] [] with
  | some (out, _) => out.dims == [.known 2, .known 8]
  | none => false

/-- Resize by integer scales on known spatial dims. -/
def verify_resize_scales_ok : Bool :=
  let input := { dims := [.known 1, .known 3, .known 8, .known 8] }
  match infer_shape .Resize [input] [("scales", "1,1,2,2")] [] with
  | some (out, _) => out.dims == [.known 1, .known 3, .known 16, .known 16]
  | none => false

/-- Fractional scales with ONNX floor: 8×1.5 → floor(12)=12. -/
def verify_resize_fractional_floor_ok : Bool :=
  let input := { dims := [.known 1, .known 3, .known 8, .known 8] }
  match infer_shape .Resize [input] [("scales", "1,1,1.5,1.5")] [] with
  | some (out, _) => out.dims == [.known 1, .known 3, .known 12, .known 12]
  | none => false

/-- Fractional scale where floor ≠ naive round: 5×1.5 → floor(7.5)=7. -/
def verify_resize_fractional_floor_odd : Bool :=
  let input := { dims := [.known 1, .known 1, .known 5, .known 5] }
  match infer_shape .Resize [input] [("scales", "1,1,1.5,1.5")] [] with
  | some (out, _) => out.dims == [.known 1, .known 1, .known 7, .known 7]
  | none => false

/-- Resize by sizes when rank matches. -/
def verify_resize_sizes_ok : Bool :=
  let input := { dims := [.known 1, .known 3, .known 8, .known 8] }
  match infer_shape .Resize [input] [("sizes", "1,3,16,16")] [] with
  | some (out, _) => out.dims == [.known 1, .known 3, .known 16, .known 16]
  | none => false

/-- Resize scales on symbolic spatial dim (scale≠1) is unprovable → reject. -/
def verify_resize_symbolic_scale_rejected : Bool :=
  let input := { dims := [.known 1, .known 3, .symbolic "H", .symbolic "W"] }
  (infer_shape .Resize [input] [("scales", "1,1,2,2")] []).isNone &&
    (infer_shape .Resize [input] [("scales", "1,1,1.5,1.5")] []).isNone

/-- Resize rejects both scales and sizes, empty attrs, or ROI-as-shape. -/
def verify_resize_ambiguous_rejected : Bool :=
  let input := { dims := [.known 1, .known 3, .known 8, .known 8] }
  (infer_shape .Resize [input] [("scales", "1,1,2,2"), ("sizes", "1,3,16,16")] []).isNone &&
    (infer_shape .Resize [input] [] []).isNone &&
    (infer_shape .Resize [input] [("roi", "0,0,0,0,1,1,1,1"), ("scales", "1,1,2,2")] []).isNone &&
    (infer_shape .Resize [input] [("scales", "1,1,-1,2")] []).isNone

/-- ROI alone (no sizes/scales) is not a shape driver → reject. -/
def verify_resize_roi_unsupported : Bool :=
  let input := { dims := [.known 1, .known 3, .known 8, .known 8] }
  (infer_shape .Resize [input] [("roi", "0,0,1,1")] []).isNone

/-- Resize with scale=1 preserves symbolic batch. -/
def verify_resize_symbolic_batch_scale1 : Bool :=
  let input := { dims := [.symbolic "N", .known 3, .known 4, .known 4] }
  match infer_shape .Resize [input] [("scales", "1,1,2,2")] [] with
  | some (out, _) => out.dims == [.symbolic "N", .known 3, .known 8, .known 8]
  | none => false

/-- Batched MatMul 3D×3D: `[B,M,K]×[B,K,N] → [B,M,N]`. -/
def verify_matmul_batched_3d : Bool :=
  let a := { dims := [.symbolic "B", .known 4, .known 8] }
  let b := { dims := [.symbolic "B", .known 8, .known 16] }
  match infer_shape .MatMul [a, b] [] [] with
  | some (out, _) => out.dims == [.symbolic "B", .known 4, .known 16]
  | none => false

/-- Attention-style 4D MatMul: `[B,H,S,D]×[B,H,D,T] → [B,H,S,T]`. -/
def verify_matmul_attention_4d : Bool :=
  let q := { dims := [.symbolic "B", .known 12, .symbolic "S", .known 64] }
  let kT := { dims := [.symbolic "B", .known 12, .known 64, .symbolic "T"] }
  match infer_shape .MatMul [q, kT] [] [] with
  | some (out, _) =>
      out.dims == [.symbolic "B", .known 12, .symbolic "S", .symbolic "T"]
  | none => false

/-- 2D×3D MatMul broadcasts batch from B: `[M,K]×[B,K,N] → [B,M,N]`. -/
def verify_matmul_broadcast_2d3d : Bool :=
  let a := { dims := [.known 4, .known 8] }
  let b := { dims := [.symbolic "B", .known 8, .known 16] }
  match infer_shape .MatMul [a, b] [] [] with
  | some (out, _) => out.dims == [.symbolic "B", .known 4, .known 16]
  | none => false

/-- Mismatched static batch dims on MatMul fail-closed. -/
def verify_matmul_batch_conflict_rejected : Bool :=
  let a := { dims := [.known 2, .known 4, .known 8] }
  let b := { dims := [.known 3, .known 8, .known 16] }
  (infer_shape .MatMul [a, b] [] []).isNone

/-- Gemm rejects 3D inputs (ONNX Gemm is 2D-only). -/
def verify_gemm_rank3_rejected : Bool :=
  let a := { dims := [.known 2, .known 4, .known 8] }
  let b := { dims := [.known 8, .known 16] }
  (infer_shape .Gemm [a, b] [] []).isNone

/-- Expand `[1,4] → [3,4]`. -/
def verify_expand_ok : Bool :=
  let input := { dims := [.known 1, .known 4] }
  match infer_shape .Expand [input] [("shape", "3,4")] [] with
  | some (out, _) => out.dims == [.known 3, .known 4]
  | none => false

/-- Expand cannot stretch a non-1 known dim. -/
def verify_expand_conflict_rejected : Bool :=
  let input := { dims := [.known 2, .known 4] }
  (infer_shape .Expand [input] [("shape", "3,4")] []).isNone

/-- Expand with symbolic batch target: `[1,H] → [B,H]` binds/preserves. -/
def verify_expand_symbolic_batch : Bool :=
  let input := { dims := [.known 1, .symbolic "H"] }
  match infer_shape .Expand [input] [("shape", "B,H")] [] with
  | some (out, subst) =>
      out.dims == [.symbolic "B", .symbolic "H"] &&
        resolve_dim subst (.symbolic "H") == .symbolic "H"
  | none => false

/-- Tile multiplies known dims; symbolic only when repeat=1. -/
def verify_tile_ok : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  match infer_shape .Tile [input] [("repeats", "1,2")] [] with
  | some (out, _) => out.dims == [.symbolic "N", .known 8]
  | none => false

/-- Tile with repeat>1 on symbolic dim is unprovable → reject. -/
def verify_tile_symbolic_rejected : Bool :=
  let input := { dims := [.symbolic "N", .known 4] }
  (infer_shape .Tile [input] [("repeats", "2,1")] []).isNone

/-- End-to-end: dyn-batch MatMul graph with expected output. -/
def verify_dyn_batch_matmul_graph : Bool :=
  let graph : ONNXGraph := {
    nodes := [
      { name := "mm", op_type := .MatMul, inputs := ["x", "w"],
        outputs := ["y"], attributes := [] }
    ]
    inputs := [("x", { dims := [.symbolic "N", .known 4, .known 8] })]
    outputs := [("y", { dims := [.symbolic "N", .known 4, .known 16] })]
    initializers := [("w", { dims := [.known 8, .known 16] })]
  }
  verify_graph_shapes graph

/-- Unknown ONNX ops must not Identity-passthrough. -/
def verify_unsupported_op_rejected : Bool :=
  let graph : ONNXGraph := {
    nodes := [
      { name := "weird", op_type := .Unsupported, inputs := ["x"],
        outputs := ["y"], attributes := [] }
    ]
    inputs := [("x", { dims := [.known 2, .known 3] })]
    outputs := [("y", { dims := [.known 2, .known 3] })]
  }
  !(verify_graph_shapes graph) &&
    (infer_shape .Unsupported [{ dims := [.known 2] }] [] []).isNone &&
    JsonParse.parseOpType "CustomMagicOp" == .Unsupported &&
    JsonParse.parseOpType "Identity" == .Identity &&
    JsonParse.parseOpType "Expand" == .Expand &&
    JsonParse.parseOpType "Tile" == .Tile &&
    JsonParse.parseOpType "Resize" == .Resize

def verify_wrong_gemm_rejected : Bool :=
  let graph : ONNXGraph := {
    nodes := [
      { name := "bad_gemm", op_type := .Gemm, inputs := ["a", "b"],
        outputs := ["c"], attributes := [] }
    ]
    inputs := [("a", { dims := [.known 2, .known 3] })]
    outputs := [("c", { dims := [.known 2, .known 5] })]
    initializers := [("b", { dims := [.known 4, .known 5] })]
  }
  !(verify_graph_shapes graph)

def verify_empty_graph_fails : Bool :=
  !(verify_graph_shapes { nodes := [], inputs := [], outputs := [] })

def verify_missing_output_fails : Bool :=
  let graph : ONNXGraph := {
    nodes := [
      { name := "id", op_type := .Identity, inputs := ["x"],
        outputs := ["y"], attributes := [] }
    ]
    inputs := [("x", { dims := [.known 1, .known 2] })]
    outputs := [("missing", { dims := [.known 1, .known 2] })]
  }
  !(verify_graph_shapes graph)

def verify_transpose_perm_case : Bool :=
  let input := { dims := [.known 2, .known 3, .known 4] }
  match infer_shape .Transpose [input] [("perm", "0,2,1")] [] with
  | some (out, _) => out.dims == [.known 2, .known 4, .known 3]
  | none => false

def verify_concat_axis_case : Bool :=
  let a := { dims := [.known 2, .known 3] }
  let b := { dims := [.known 2, .known 5] }
  match infer_shape .Concat [a, b] [("axis", "1")] [] with
  | some (out, _) => out.dims == [.known 2, .known 8]
  | none => false

def verify_reshape_numel_case : Bool :=
  let input := { dims := [.known 2, .known 3] }
  match infer_shape .Reshape [input] [("shape", "3,2")] [] with
  | some (out, _) => out.dims == [.known 3, .known 2]
  | none => false

def verify_reshape_bad_numel_rejected : Bool :=
  let input := { dims := [.known 2, .known 3] }
  (infer_shape .Reshape [input] [("shape", "3,3")] []).isNone

structure Verification where
  name : String
  is_valid : Bool
  deriving Repr

def verify (v : Verification) : Bool := v.is_valid

/-- Toy GPT-2-*like* Gemm/MatMul chain (not a full GPT-2 ONNX export).
    Unit-test fixture for static shape propagation only.
    Real models: `lake exe shapesafe_verify` on ONNX (e.g. MNIST under `test_models/`). -/
def verify_gpt2_toy_fixture : Bool :=
  let hidden := 768
  let graph : ONNXGraph := {
    nodes := [
      { name := "embedding", op_type := .Gemm, inputs := ["input", "embed_weight"],
        outputs := ["embed_out"], attributes := [] },
      { name := "pos_embed", op_type := .Add, inputs := ["embed_out", "pos_emb"],
        outputs := ["pos_out"], attributes := [] },
      { name := "layer_norm_0", op_type := .LayerNorm, inputs := ["pos_out"],
        outputs := ["ln0_out"], attributes := [] },
      { name := "attention_0", op_type := .MatMul, inputs := ["ln0_out", "attn_weight_0"],
        outputs := ["attn0_out"], attributes := [] },
      { name := "ffn_0", op_type := .Gemm, inputs := ["attn0_out", "ffn_weight_0"],
        outputs := ["ffn0_out"], attributes := [] },
      { name := "output_proj", op_type := .Gemm, inputs := ["ffn0_out", "proj_weight"],
        outputs := ["output"], attributes := [] }
    ]
    inputs := [("input", { dims := [.known 1, .known 1024] })]
    outputs := [("output", { dims := [.known 1, .known 50257] })]
    initializers := [
      ("embed_weight", { dims := [.known 1024, .known hidden] }),
      ("pos_emb", { dims := [.known 1, .known hidden] }),
      ("attn_weight_0", { dims := [.known hidden, .known hidden] }),
      ("ffn_weight_0", { dims := [.known hidden, .known (hidden * 4)] }),
      ("proj_weight", { dims := [.known (hidden * 4), .known 50257] })
    ]
  }
  verify_graph_shapes graph

/-- Alias retained for callers; evaluates the toy fixture plus core shape unit cases. -/
def verify_gpt2_shapes : Bool :=
  verify_gpt2_toy_fixture &&
    verify_dynamic_shape_case &&
    verify_symbolic_batch_case &&
    verify_constraint_unify_case &&
    verify_constraint_conflict_case &&
    verify_symbolic_batch_matmul_case &&
    verify_symbolic_pair_unify_case &&
    verify_unify_conflict_case &&
    verify_broadcast_conflict_rejected &&
    verify_concat_rank_conflict_rejected &&
    verify_symbolic_seq_graph_case &&
    verify_symbolic_wrong_output_rejected &&
    verify_symbolic_reshape_unproven_rejected &&
    verify_symbolic_reshape_cancel_ok &&
    verify_symbolic_reshape_cancel_bad &&
    verify_symbolic_reshape_batch_seq &&
    verify_reshape_infer_dim_ok &&
    verify_reshape_infer_dim_bad &&
    verify_reshape_multi_infer_rejected &&
    verify_reshape_infer_after_cancel &&
    verify_reshape_infer_symbolic_unproven &&
    verify_unsupported_op_rejected &&
    verify_wrong_gemm_rejected &&
    verify_empty_graph_fails &&
    verify_missing_output_fails &&
    verify_transpose_perm_case &&
    verify_concat_axis_case &&
    verify_reshape_numel_case &&
    verify_reshape_bad_numel_rejected &&
    verify_slice_static_case &&
    verify_slice_symbolic_rejected &&
    verify_slice_symbolic_resolved_ok &&
    verify_slice_oob_rejected &&
    verify_slice_to_end_intmax &&
    verify_slice_missing_ends_to_end &&
    verify_slice_to_end_symbolic_rejected &&
    verify_softmax_preserves &&
    verify_softmax_bad_axis_rejected &&
    verify_softmax_neg_axis_ok &&
    verify_attention_softmax_mask_path &&
    verify_fused_attn_kv_unsupported &&
    verify_custom_domain_op_rejected &&
    verify_kv_concat_seq_ok &&
    verify_kv_concat_graph_ok &&
    verify_kv_concat_conflict_rejected &&
    verify_kv_concat_symbolic_seq_rejected &&
    verify_concat_neg_axis_ok &&
    verify_resize_scales_ok &&
    verify_resize_fractional_floor_ok &&
    verify_resize_fractional_floor_odd &&
    verify_resize_sizes_ok &&
    verify_resize_symbolic_scale_rejected &&
    verify_resize_ambiguous_rejected &&
    verify_resize_roi_unsupported &&
    verify_resize_symbolic_batch_scale1 &&
    verify_matmul_batched_3d &&
    verify_matmul_attention_4d &&
    verify_matmul_broadcast_2d3d &&
    verify_matmul_batch_conflict_rejected &&
    verify_gemm_rank3_rejected &&
    verify_expand_ok &&
    verify_expand_conflict_rejected &&
    verify_expand_symbolic_batch &&
    verify_tile_ok &&
    verify_tile_symbolic_rejected &&
    verify_dyn_batch_matmul_graph

theorem gpt2_toy_fixture_shape_safety : verify_gpt2_toy_fixture = true := by
  native_decide

theorem gpt2_shape_safety : verify_gpt2_shapes = true := by
  native_decide

theorem dynamic_matmul_shape : verify_dynamic_shape_case = true := by
  native_decide

theorem symbolic_batch_preserved : verify_symbolic_batch_case = true := by
  native_decide

theorem constraint_unify_binds : verify_constraint_unify_case = true := by
  native_decide

theorem constraint_conflict_rejected : verify_constraint_conflict_case = true := by
  native_decide

theorem symbolic_batch_matmul_binds : verify_symbolic_batch_matmul_case = true := by
  native_decide

theorem symbolic_pair_unifies : verify_symbolic_pair_unify_case = true := by
  native_decide

theorem unify_conflict_rejected : verify_unify_conflict_case = true := by
  native_decide

theorem broadcast_conflict_rejected : verify_broadcast_conflict_rejected = true := by
  native_decide

theorem concat_rank_conflict_rejected : verify_concat_rank_conflict_rejected = true := by
  native_decide

theorem symbolic_seq_graph_ok : verify_symbolic_seq_graph_case = true := by
  native_decide

theorem symbolic_wrong_output_rejected : verify_symbolic_wrong_output_rejected = true := by
  native_decide

theorem symbolic_reshape_unproven_rejected : verify_symbolic_reshape_unproven_rejected = true := by
  native_decide

theorem symbolic_reshape_cancel_ok : verify_symbolic_reshape_cancel_ok = true := by
  native_decide

theorem symbolic_reshape_cancel_bad : verify_symbolic_reshape_cancel_bad = true := by
  native_decide

theorem symbolic_reshape_batch_seq : verify_symbolic_reshape_batch_seq = true := by
  native_decide

theorem reshape_infer_dim_ok : verify_reshape_infer_dim_ok = true := by
  native_decide

theorem reshape_infer_dim_bad : verify_reshape_infer_dim_bad = true := by
  native_decide

theorem reshape_multi_infer_rejected : verify_reshape_multi_infer_rejected = true := by
  native_decide

theorem reshape_infer_after_cancel : verify_reshape_infer_after_cancel = true := by
  native_decide

theorem reshape_infer_symbolic_unproven : verify_reshape_infer_symbolic_unproven = true := by
  native_decide

theorem unsupported_op_rejected : verify_unsupported_op_rejected = true := by
  native_decide

theorem wrong_gemm_rejected : verify_wrong_gemm_rejected = true := by
  native_decide

theorem empty_graph_fails : verify_empty_graph_fails = true := by
  native_decide

theorem transpose_perm_sound : verify_transpose_perm_case = true := by
  native_decide

theorem concat_axis_sound : verify_concat_axis_case = true := by
  native_decide

theorem reshape_numel_sound : verify_reshape_numel_case = true := by
  native_decide

theorem slice_static_sound : verify_slice_static_case = true := by
  native_decide

theorem slice_symbolic_rejected : verify_slice_symbolic_rejected = true := by
  native_decide

theorem slice_symbolic_resolved_ok : verify_slice_symbolic_resolved_ok = true := by
  native_decide

theorem slice_oob_rejected : verify_slice_oob_rejected = true := by
  native_decide

theorem slice_to_end_intmax : verify_slice_to_end_intmax = true := by
  native_decide

theorem slice_missing_ends_to_end : verify_slice_missing_ends_to_end = true := by
  native_decide

theorem slice_to_end_symbolic_rejected : verify_slice_to_end_symbolic_rejected = true := by
  native_decide

theorem softmax_preserves : verify_softmax_preserves = true := by
  native_decide

theorem softmax_bad_axis_rejected : verify_softmax_bad_axis_rejected = true := by
  native_decide

theorem softmax_neg_axis_ok : verify_softmax_neg_axis_ok = true := by
  native_decide

theorem attention_softmax_mask_path : verify_attention_softmax_mask_path = true := by
  native_decide

theorem fused_attn_kv_unsupported : verify_fused_attn_kv_unsupported = true := by
  native_decide

theorem custom_domain_op_rejected : verify_custom_domain_op_rejected = true := by
  native_decide

theorem kv_concat_seq_ok : verify_kv_concat_seq_ok = true := by
  native_decide

theorem kv_concat_graph_ok : verify_kv_concat_graph_ok = true := by
  native_decide

theorem kv_concat_conflict_rejected : verify_kv_concat_conflict_rejected = true := by
  native_decide

theorem kv_concat_symbolic_seq_rejected : verify_kv_concat_symbolic_seq_rejected = true := by
  native_decide

theorem concat_neg_axis_ok : verify_concat_neg_axis_ok = true := by
  native_decide

theorem resize_scales_ok : verify_resize_scales_ok = true := by
  native_decide

theorem resize_fractional_floor_ok : verify_resize_fractional_floor_ok = true := by
  native_decide

theorem resize_fractional_floor_odd : verify_resize_fractional_floor_odd = true := by
  native_decide

theorem resize_sizes_ok : verify_resize_sizes_ok = true := by
  native_decide

theorem resize_symbolic_scale_rejected : verify_resize_symbolic_scale_rejected = true := by
  native_decide

theorem resize_ambiguous_rejected : verify_resize_ambiguous_rejected = true := by
  native_decide

theorem resize_roi_unsupported : verify_resize_roi_unsupported = true := by
  native_decide

theorem resize_symbolic_batch_scale1 : verify_resize_symbolic_batch_scale1 = true := by
  native_decide

theorem matmul_batched_3d : verify_matmul_batched_3d = true := by
  native_decide

theorem matmul_attention_4d : verify_matmul_attention_4d = true := by
  native_decide

theorem matmul_broadcast_2d3d : verify_matmul_broadcast_2d3d = true := by
  native_decide

theorem matmul_batch_conflict_rejected : verify_matmul_batch_conflict_rejected = true := by
  native_decide

theorem gemm_rank3_rejected : verify_gemm_rank3_rejected = true := by
  native_decide

theorem expand_ok : verify_expand_ok = true := by
  native_decide

theorem expand_conflict_rejected : verify_expand_conflict_rejected = true := by
  native_decide

theorem expand_symbolic_batch : verify_expand_symbolic_batch = true := by
  native_decide

theorem tile_ok : verify_tile_ok = true := by
  native_decide

theorem tile_symbolic_rejected : verify_tile_symbolic_rejected = true := by
  native_decide

theorem dyn_batch_matmul_graph : verify_dyn_batch_matmul_graph = true := by
  native_decide

def onnx_to_lean_spec (graph : ONNXGraph) : String :=
  let node_specs := graph.nodes.map fun node =>
    s!"-- node {node.name} inputs={node.inputs.length} outputs={node.outputs.length}"
  String.join (node_specs.intersperse "\n")

def generate_shape_proof (graph : ONNXGraph) : String :=
  -- Only emit a native_decide theorem when verify_graph_shapes holds.
  -- Otherwise emit a Bool witness without claiming a false theorem.
  let verified := verify_graph_shapes graph
  if verified then
    "theorem model_shape_consistent : Shape.verify_graph_shapes graph = true := by\n  native_decide"
  else
    "-- Graph did not verify; no false theorem emitted.\n" ++
    "def model_shape_ok : Bool := false\n"

def generate_lean_shape_spec (filepath : String) : IO String := do
  let parse_result ← parse_onnx_graph filepath
  if parse_result.parse_success then
    let g := parse_result.graph
    let header :=
      "-- Auto-generated shape specification\n" ++
      "import DatasetSafetySpecs.Shape\nopen Shape\nnamespace GeneratedShapes\n\n"
    let verified := verify_graph_shapes g
    let body :=
      s!"-- nodes={g.nodes.length} inputs={g.inputs.length} outputs={g.outputs.length}\n" ++
      s!"-- verify_graph_shapes (at generation time) = {verified}\n" ++
      onnx_to_lean_spec g ++ "\n\n" ++
      s!"def generation_time_valid : Bool := {verified}\n\n"
    let proof :=
      "theorem generation_time_valid_holds : generation_time_valid = true := by\n  native_decide\n"
    if verified then
      return header ++ body ++ proof ++ "end GeneratedShapes\n"
    else
      return header ++ body ++
        "-- Graph did not verify; no false theorem emitted.\nend GeneratedShapes\n"
  else
    return s!"-- Failed to parse {filepath}\n-- Errors: {parse_result.errors}"

end Shape
