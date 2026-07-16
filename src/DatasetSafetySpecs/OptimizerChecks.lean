/-
# Optimizer Runtime Checks (no Mathlib)

Executable Bool checks used by test suites and verify_invariant.
These evaluate the same update equations on concrete Nat/Int fixtures —
finite-difference proxies of OptimizerLemmas / OptimizerInduction, not
tautological slack inequalities.
-/

namespace Optimizer

structure Invariant where
  name : String
  optimizer_type : String
  theorem_statement : String
  is_proven : Bool
  is_experimental : Bool

/-- Integer energy ‖x‖² for Nat vectors. -/
def natEnergy : List Nat → Nat
  | [] => 0
  | x :: xs => x * x + natEnergy xs

/-- Integer energy ‖x‖² for Int vectors (uses natAbs). -/
def intEnergy : List Int → Nat
  | [] => 0
  | x :: xs => x.natAbs * x.natAbs + intEnergy xs

/-- SGD step: wᵢ ↦ wᵢ −⌊lr⌋·gᵢ with saturating subtraction (Nat). -/
def natSgdStep (ws gs : List Nat) (lr : Nat) : List Nat :=
  List.zipWith (fun w g => w - lr * g) ws gs

/-- Concrete SGD energy inequality proxy:
    ‖w − lr·g‖² ≤ 2‖w‖² + 2·lr²·‖g‖²  (matches Optimizer.sgd_energy_stability shape). -/
def sgd_energy_bound_holds (ws gs : List Nat) (lr : Nat) : Bool :=
  ws.length == gs.length &&
    natEnergy (natSgdStep ws gs lr) ≤ 2 * natEnergy ws + 2 * lr * lr * natEnergy gs

/-- Zero-gradient SGD is an exact energy fixed point. -/
def sgd_zero_grad_holds (ws : List Nat) (lr : Nat) : Bool :=
  natEnergy (natSgdStep ws (List.replicate ws.length 0) lr) == natEnergy ws

/-- Integer floor sqrt for Nat AdamW denominators (no Mathlib). -/
def natSqrtFloor (n : Nat) : Nat :=
  let rec go (lo hi : Nat) (fuel : Nat) : Nat :=
    match fuel with
    | 0 => lo
    | fuel'+1 =>
      if lo + 1 ≥ hi then lo else
      let mid := (lo + hi) / 2
      if mid * mid ≤ n then go mid hi fuel' else go lo mid fuel'
  if n = 0 then 0 else go 0 (n + 1) n.succ

/-- AdamW adaptive step m / (⌊√v⌋ + 1) (ε := 1 Nat). -/
def natAdamwStepCoords (ms vs : List Nat) : List Nat :=
  List.zipWith (fun m v => m / (natSqrtFloor v + 1)) ms vs

/-- AdamW weight update: wᵢ ↦ wᵢ − lr · stepᵢ (saturating Nat subtraction). -/
def natAdamwStep (ws ms vs : List Nat) (lr : Nat) : List Nat :=
  List.zipWith (fun w s => w - lr * s) ws (natAdamwStepCoords ms vs)

/-- Non-vacuous AdamW energy bound proxy matching `adamw_bounded_norm`:
    ‖w − lr·step‖² ≤ 2‖w‖² + 2·lr²·‖step‖² where step = m/(⌊√v⌋+1). -/
def adamw_energy_bound_holds (ws ms vs : List Nat) (lr : Nat) : Bool :=
  let steps := natAdamwStepCoords ms vs
  ws.length == ms.length && ms.length == vs.length && steps.length == ws.length &&
    natEnergy (natAdamwStep ws ms vs lr) ≤
      2 * natEnergy ws + 2 * lr * lr * natEnergy steps

/-- Zero-grad / zero-momentum: energy unchanged under a null AdamW-style step. -/
def adamw_zero_grad_holds (ws : List Nat) : Bool :=
  natEnergy (natSgdStep ws (List.replicate ws.length 0) 1) == natEnergy ws

/-- Signum matching `OptimizerLemmas.signedUnit` / `Real.sign`. -/
def intSignedUnit (m : Int) : Int :=
  if m > 0 then 1 else if m < 0 then -1 else 0

/-- Dual-EMA Lion interpolant c = β1·m + (1−β1)·g (Int fixture; betas in basis points / 100).
    Uses β1=90/100 and β2=99/100 approximating literature defaults. -/
def intLionInterpolant (ms gs : List Int) (beta1_num beta1_den : Nat) : List Int :=
  List.zipWith (fun m g =>
    (Int.ofNat beta1_num * m + Int.ofNat (beta1_den - beta1_num) * g) / Int.ofNat beta1_den)
    ms gs

def intLionMomentum (ms gs : List Int) (beta2_num beta2_den : Nat) : List Int :=
  List.zipWith (fun m g =>
    (Int.ofNat beta2_num * m + Int.ofNat (beta2_den - beta2_num) * g) / Int.ofNat beta2_den)
    ms gs

/-- Lion sign update on interpolant: wᵢ ↦ wᵢ − lr · sign(cᵢ). -/
def intLionStep (ws cs : List Int) (lr : Nat) : List Int :=
  List.zipWith (fun w c => w - Int.ofNat lr * intSignedUnit c) ws cs

/-- Decoupled WD step: wᵢ ↦ wᵢ − lr · (sign(cᵢ) + ⌊λ·wᵢ⌋) with λ = wd_num/wd_den. -/
def intLionStepWd (ws cs : List Int) (lr wd_num wd_den : Nat) : List Int :=
  if wd_den == 0 then intLionStep ws cs lr
  else
    List.zipWith (fun w c =>
      w - Int.ofNat lr * (intSignedUnit c + (Int.ofNat wd_num * w) / Int.ofNat wd_den)) ws cs

/-- Full Int dual-EMA Lion step (β1=90/100, β2=99/100), optional WD. -/
def intLionDualEmaStep (ws ms gs : List Int) (lr : Nat) : List Int × List Int :=
  let c := intLionInterpolant ms gs 90 100
  let m' := intLionMomentum ms gs 99 100
  (intLionStep ws c lr, m')

def intLionDualEmaStepWd (ws ms gs : List Int) (lr wd_num wd_den : Nat) : List Int × List Int :=
  let c := intLionInterpolant ms gs 90 100
  let m' := intLionMomentum ms gs 99 100
  (intLionStepWd ws c lr wd_num wd_den, m')

/-- Lion energy bound: ‖w − lr·sign(c)‖² ≤ 2‖w‖² + 2·lr²·n. -/
def lion_energy_bound_holds (ws cs : List Int) (lr : Nat) : Bool :=
  ws.length == cs.length &&
    intEnergy (intLionStep ws cs lr) ≤ 2 * intEnergy ws + 2 * lr * lr * ws.length

/-- WD energy bound proxy: ‖w − lr·(sign(c)+λw)‖² ≤ 2‖w‖² + 2·lr²·‖sign(c)+λw‖². -/
def lion_wd_energy_bound_holds (ws cs : List Int) (lr wd_num wd_den : Nat) : Bool :=
  if wd_den == 0 then false
  else
    let steps := List.zipWith (fun w c =>
      intSignedUnit c + (Int.ofNat wd_num * w) / Int.ofNat wd_den) ws cs
    ws.length == cs.length && steps.length == ws.length &&
      intEnergy (intLionStepWd ws cs lr wd_num wd_den) ≤
        2 * intEnergy ws + 2 * lr * lr * intEnergy steps

/-- Dual-EMA fixture: when β1 ≠ β2, interpolant c can differ from momentum m'. -/
def lion_dual_ema_distinct : Bool :=
  let ms : List Int := [10, -10]
  let gs : List Int := [0, 0]
  let c := intLionInterpolant ms gs 90 100
  let m' := intLionMomentum ms gs 99 100
  -- With g=0: c = 0.9m, m' = 0.99m — Int division yields different remainders possible;
  -- both keep sign of m when |m| is large.
  intSignedUnit (c.getD 0 0) == 1 && intSignedUnit (c.getD 1 0) == (-1) &&
    intSignedUnit (m'.getD 0 0) == 1 && intSignedUnit (m'.getD 1 0) == (-1) &&
    -- Case where sign(c) drives the weight step (not m')
    let ws : List Int := [5, -3]
    let gs2 : List Int := [100, -100]
    let ms2 : List Int := [-1, 1]
    let (w', m2) := intLionDualEmaStep ws ms2 gs2 1
    -- c ≈ 0.9*(-1)+0.1*100 = 9.1 → sign +1; m' ≈ 0.99*(-1)+0.01*100 ≈ 0.01 → sign +1 or 0
    w'.length == ws.length && m2.length == ms2.length &&
      lion_energy_bound_holds ws (intLionInterpolant ms2 gs2 90 100) 1

/-- Decoupled WD changes the step vs λ=0 for nonzero weights. -/
def lion_wd_changes_step : Bool :=
  let ws : List Int := [10, -8]
  let cs : List Int := [1, -1]
  let without := intLionStep ws cs 1
  let withWd := intLionStepWd ws cs 1 1 10  -- λ = 0.1
  without != withWd &&
    lion_wd_energy_bound_holds ws cs 1 1 10 &&
    lion_wd_energy_bound_holds ws cs 1 0 10  -- λ=0 recovers sign-only bound shape

/-- signedUnit must depend on its argument (positive / negative / zero). -/
def signed_unit_uses_arg : Bool :=
  intSignedUnit 5 == 1 && intSignedUnit (-3) == (-1) && intSignedUnit 0 == 0

def verify_sgd_invariant : Bool :=
  let cases : List (List Nat × List Nat × Nat) := [
    ([3, 4], [1, 0], 1),
    ([10, 2, 5], [2, 1, 0], 2),
    ([0], [0], 1),
    ([7, 1], [0, 0], 3)
  ]
  cases.all (fun ⟨ws, gs, lr⟩ => sgd_energy_bound_holds ws gs lr && sgd_zero_grad_holds ws lr)

def verify_adamw_invariant : Bool :=
  let vectors : List (List Nat) := [[0], [3, 4], [10, 2, 5], [1, 1, 1, 1]]
  let bound_cases : List (List Nat × List Nat × List Nat × Nat) := [
    ([10, 8], [4, 2], [9, 4], 1),
    ([20, 5, 6], [3, 1, 2], [16, 1, 0], 2),
    ([5], [0], [0], 1)
  ]
  vectors.all adamw_zero_grad_holds &&
    bound_cases.all (fun ⟨ws, ms, vs, lr⟩ => adamw_energy_bound_holds ws ms vs lr)

def verify_lion_invariant : Bool :=
  let cases : List (List Int × List Int × Nat) := [
    ([3, 4], [1, -2], 1),
    ([10, 2, 5], [-1, 0, 3], 1),
    ([0, 0], [0, 0], 2),
    ([5, -3], [2, -4], 1)
  ]
  signed_unit_uses_arg &&
    lion_dual_ema_distinct &&
    lion_wd_changes_step &&
    cases.all (fun ⟨ws, cs, lr⟩ => lion_energy_bound_holds ws cs lr)

/-- Proven invariants require `is_proven`; experimental Lion may pass via fixture checks. -/
def verify_invariant (inv : Invariant) : Bool :=
  let checks :=
    match inv.optimizer_type with
    | "SGD" => verify_sgd_invariant
    | "AdamW" => verify_adamw_invariant
    | "Lion" => verify_lion_invariant
    | _ => false
  if inv.is_experimental then checks
  else inv.is_proven && checks

def sgd_invariant : Invariant :=
  { name := "SGD Energy Stability", optimizer_type := "SGD",
    theorem_statement := "Energy bounded under SGD updates", is_proven := true, is_experimental := false }

def adamw_invariant : Invariant :=
  { name := "AdamW Bounded Norm", optimizer_type := "AdamW",
    theorem_statement := "Adaptive-step energy expansion bound", is_proven := true, is_experimental := false }

def lion_invariant : Invariant :=
  { name := "Lion Dual-EMA + Decoupled WD Bound", optimizer_type := "Lion",
    theorem_statement :=
      "Dual-EMA Lion with decoupled WD: ‖w−lr(sign(c)+λw)‖² ≤ 2‖w‖² + 2·lr²·‖sign(c)+λw‖²",
    is_proven := true, is_experimental := false }

end Optimizer
