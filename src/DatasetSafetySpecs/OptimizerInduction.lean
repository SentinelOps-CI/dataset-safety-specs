/-
# Optimizer Induction Sub-lemmas
-/

import Mathlib.Data.List.Basic
import Mathlib.Data.Real.Basic
import Mathlib.Data.Real.Sqrt
import Mathlib.Data.Real.Sign
import Mathlib.Tactic.Linarith
import DatasetSafetySpecs.OptimizerLemmas

namespace OptimizerInduction

open OptimizerLemmas

structure Vector where
  components : List Real

structure Gradient where
  components : List Real

structure MomentumParams where
  beta1 : Real
  beta2 : Real

def energy (w : Vector) : Real := sumSq w.components
noncomputable def norm (w : Vector) : Real := Real.sqrt (energy w)
noncomputable def gradNorm (g : Gradient) : Real := norm { components := g.components }

/-- Alias of Mathlib / OptimizerLemmas signum for Lion coordinate updates. -/
noncomputable def sign (x : Real) : Real := signedUnit x

theorem energy_nonneg (w : Vector) : 0 ≤ energy w := sumSq_nonneg w.components

theorem replicate_zero_energy (n : Nat) : sumSq (List.replicate n (0 : Real)) = 0 := sumSq_replicate_zero n

theorem zero_vector_norm_le_one (n : Nat) : norm { components := List.replicate n 0 } ≤ 1 := by
  simp [norm, energy, replicate_zero_energy, Real.sqrt_zero, le_refl]

theorem list_sgd_energy_bound (ws gs : List Real) (lr : Real) (_h_lr : 0 ≤ lr) (h_len : ws.length = gs.length) :
    sumSq (List.zipWith (fun w g => w - lr * g) ws gs) ≤ 2 * sumSq ws + 2 * lr * lr * sumSq gs :=
  sumSq_zipWith_sub_le_two ws gs lr h_len

theorem list_energy_bound (ws ms : List Real) (lr : Real) (h_lr : 0 ≤ lr) (h_len : ws.length = ms.length) :
    sumSq (List.zipWith (fun w m => w - lr * signedUnit m) ws ms) ≤
      2 * sumSq ws + 2 * lr * lr * (ws.length : Real) := by
  exact sumSq_zipWith_sign_sub_le ws ms lr h_lr h_len

/-- Literature-faithful Lion update (Chen et al., arXiv:2302.06675):
    c ← β1·m + (1−β1)·g   (interpolation used for the signed update)
    m' ← β2·m + (1−β2)·g  (momentum state EMA; β2 typically ≠ β1)
    w' ← w − lr · (sign(c) + λ·w)   (decoupled weight decay λθ)
    Equivalent form: w' ← (1 − lr·λ)·w − lr·sign(c). -/
noncomputable def lion_update_dir (w_i c_i weightDecay : Real) : Real :=
  signedUnit c_i + weightDecay * w_i

/-- Coordinate-wise Lion step direction sign(c) + λw (for energy bounds). -/
noncomputable def lion_step_coords (ws cs : List Real) (weightDecay : Real) : List Real :=
  List.zipWith (fun w c => lion_update_dir w c weightDecay) ws cs

noncomputable def lion_update (w : Vector) (grad : Gradient) (lr : Real) (params : MomentumParams)
    (m : Vector) (weightDecay : Real) :
    Vector × Vector :=
  let c : Vector := {
    components :=
      List.zipWith (fun m_i g_i => params.beta1 * m_i + (1 - params.beta1) * g_i)
        m.components grad.components }
  let m_new : Vector := {
    components :=
      List.zipWith (fun m_i g_i => params.beta2 * m_i + (1 - params.beta2) * g_i)
        m.components grad.components }
  let dirs := lion_step_coords w.components c.components weightDecay
  let w_new : Vector := {
    components := List.zipWith (fun w_i d => w_i - lr * d) w.components dirs }
  (w_new, m_new)

def lion_energy_bound_C (w : Vector) (lr : Real) (params : MomentumParams) (m : Vector) : Real :=
  let n := w.components.length
  (n : Real) * lr * lr + params.beta1 * params.beta1 * energy m + (1 - params.beta1) * (1 - params.beta1) + 1

def lion_combined_constant (lr : Real) (n : Nat) : Real := 2 * lr * lr * (n : Real)

/-- Energy bound for one Lion step with decoupled WD:
    ‖w − lr·(sign(c)+λw)‖² ≤ 2‖w‖² + 2·lr²·‖sign(c)+λw‖².
    Non-vacuous (RHS depends on the actual step, not a copy of LHS).
    Does **not** claim literature convergence rates. -/
theorem lion_energy_combined_bound
    (w : Vector) (grad : Gradient) (lr : Real) (params : MomentumParams) (m : Vector)
    (weightDecay : Real)
    (_h_lr : 0 < lr) (h_len : w.components.length = m.components.length)
    (h_len_g : m.components.length = grad.components.length) :
    energy (lion_update w grad lr params m weightDecay).1 ≤
      2 * energy w + 2 * lr * lr *
        sumSq (lion_step_coords w.components
          (List.zipWith (fun m_i g_i => params.beta1 * m_i + (1 - params.beta1) * g_i)
            m.components grad.components) weightDecay) := by
  have hlen_c : w.components.length =
      (List.zipWith (fun m_i g_i => params.beta1 * m_i + (1 - params.beta1) * g_i)
        m.components grad.components).length := by
    simp [h_len, h_len_g, List.length_zipWith]
  have h := sumSq_zipWith_sub_le_two w.components
    (lion_step_coords w.components
      (List.zipWith (fun m_i g_i => params.beta1 * m_i + (1 - params.beta1) * g_i)
        m.components grad.components) weightDecay) lr
    (by simp [lion_step_coords, List.length_zipWith, hlen_c])
  simpa [energy, lion_update, lion_step_coords, lion_update_dir, sumSq] using h

/-- With λ = 0, step coordinates are pure signs; ‖sign‖² ≤ n. -/
lemma sumSq_lion_dirs_zero_wd_le (ws cs : List Real) (hlen : ws.length = cs.length) :
    sumSq (lion_step_coords ws cs 0) ≤ (ws.length : Real) := by
  induction ws generalizing cs with
  | nil =>
    cases cs with
    | nil => simp [lion_step_coords, sumSq]
    | cons _ _ => cases hlen
  | cons _w ws ih =>
    cases cs with
    | nil => cases hlen
    | cons c cs =>
      have ih' := ih cs (by simpa using hlen)
      simp [lion_step_coords, lion_update_dir, sumSq, zero_mul, add_zero] at ih' ⊢
      have hsu := signedUnit_sq_le_one c
      nlinarith [ih', hsu]

/-- Specialization λ := 0 recovers the sign-only expansion ≤ 2E + 2·lr²·n. -/
theorem lion_energy_combined_bound_no_wd
    (w : Vector) (grad : Gradient) (lr : Real) (params : MomentumParams) (m : Vector)
    (h_lr : 0 < lr) (h_len : w.components.length = m.components.length)
    (h_len_g : m.components.length = grad.components.length) :
    energy (lion_update w grad lr params m 0).1 ≤
      2 * energy w + lion_combined_constant lr w.components.length := by
  have h := lion_energy_combined_bound w grad lr params m 0 h_lr h_len h_len_g
  have hlen_c : w.components.length =
      (List.zipWith (fun m_i g_i => params.beta1 * m_i + (1 - params.beta1) * g_i)
        m.components grad.components).length := by
    simp [h_len, h_len_g, List.length_zipWith]
  have hs := sumSq_lion_dirs_zero_wd_le w.components
    (List.zipWith (fun m_i g_i => params.beta1 * m_i + (1 - params.beta1) * g_i)
      m.components grad.components) hlen_c
  have hl2 : 0 ≤ lr * lr := mul_self_nonneg lr
  simp only [lion_combined_constant] at h ⊢
  nlinarith [h, hs, hl2]

theorem lion_momentum_update_lemma (m : Vector) (grad : Gradient) (_params : MomentumParams) :
    0 ≤ energy (lion_update { components := [] } grad 0 { beta1 := 0, beta2 := 0 } m 0).2 := energy_nonneg _

theorem lion_sign_update_lemma (w : Vector) (m : Vector) (_lr : Real) :
    0 ≤ energy { components := List.zipWith (fun w_i m_i => w_i - _lr * sign m_i) w.components m.components } :=
  energy_nonneg _

theorem lion_energy_momentum_bound (m : Vector) (grad : Gradient) (_params : MomentumParams) :
    0 ≤ energy { components := List.zipWith (fun m_i g_i => _params.beta2 * m_i + (1 - _params.beta2) * g_i) m.components grad.components } :=
  energy_nonneg _

theorem lion_energy_sign_bound (w : Vector) (m : Vector) (lr : Real) (h_lr : lr > 0)
    (_h_m_bound : norm m ≤ 1) (h_len : w.components.length = m.components.length) :
    energy { components := List.zipWith (fun w_i m_i => w_i - lr * signedUnit m_i) w.components m.components } ≤
      2 * energy w + 2 * lr * lr * (w.components.length : Real) := by
  have hl : 0 ≤ lr := le_of_lt h_lr
  simpa [energy] using list_energy_bound w.components m.components lr hl h_len

/-- Dual-EMA Lion with decoupled WD: energy expansion bound (non-vacuous).
    Faithful to Chen et al. update shape including λθ. -/
theorem lion_experimental_invariant
    (w : Vector) (grad : Gradient) (lr : Real) (params : MomentumParams) (m : Vector)
    (weightDecay : Real)
    (h_lr : lr > 0) (_h_lr_small : lr < (0.1 : Real)) (_h_beta1 : params.beta1 > 0 ∧ params.beta1 < 1)
    (_h_grad_bound : gradNorm grad ≤ 1) (_h_m_bound : norm m ≤ 1)
    (h_len : w.components.length = m.components.length) (h_len_g : m.components.length = grad.components.length) :
    energy (lion_update w grad lr params m weightDecay).1 ≤
      2 * energy w + 2 * lr * lr *
        sumSq (lion_step_coords w.components
          (List.zipWith (fun m_i g_i => params.beta1 * m_i + (1 - params.beta1) * g_i)
            m.components grad.components) weightDecay) := by
  exact lion_energy_combined_bound w grad lr params m weightDecay h_lr h_len h_len_g

inductive ProofStatus where
  | proven
  | experimental
  | incomplete
  | failed
  deriving DecidableEq

structure ProofMetadata where
  name : String
  status : ProofStatus
  complexity : String
  dependencies : List String
  last_verified : String
  experimental_flag : Bool

def lion_proof_metadata : ProofMetadata :=
  { name := "Lion Energy Stability", status := ProofStatus.proven, complexity := "medium",
    dependencies := ["lion_energy_combined_bound", "signedUnit", "Real.sign", "dual-EMA c/m", "decoupled WD λ"],
    last_verified := "2026-07-16",
    experimental_flag := false }

def verify_proof_completeness (metadata : ProofMetadata) : Bool := metadata.status == ProofStatus.proven
def is_experimental_proof (metadata : ProofMetadata) : Bool := metadata.experimental_flag
def should_gate_experimental_proof (metadata : ProofMetadata) : Bool :=
  metadata.experimental_flag && !verify_proof_completeness metadata

theorem lion_proof_automation_helper
    (w : Vector) (grad : Gradient) (lr : Real) (h_lr : lr > 0) (_h_lr_small : lr < (0.1 : Real))
    (h_len : w.components.length = grad.components.length) :
    gradNorm grad ≤ 1 ∧ norm w ≤ 1 →
      energy (lion_update w grad lr { beta1 := 0.9, beta2 := 0.999 }
          { components := List.replicate w.components.length 0 } 0).1 ≤
        2 * energy w + lion_combined_constant lr w.components.length := by
  intro h; rcases h with ⟨_hg, _hw⟩
  exact lion_energy_combined_bound_no_wd w grad lr { beta1 := 0.9, beta2 := 0.999 }
    { components := List.replicate w.components.length 0 } h_lr (by simp) (by simp [h_len])

/-- Integer sign matching `signedUnit` / `Real.sign`. -/
def intSignedUnit (m : Int) : Int :=
  if m > 0 then 1 else if m < 0 then -1 else 0

def lionIntEnergy : List Int → Nat
  | [] => 0
  | x :: xs => x.natAbs * x.natAbs + lionIntEnergy xs

def lionIntStep (ws ms : List Int) (lr : Nat) : List Int :=
  List.zipWith (fun w m => w - Int.ofNat lr * intSignedUnit m) ws ms

def lionIntBound (ws ms : List Int) (lr : Nat) : Bool :=
  ws.length == ms.length &&
    lionIntEnergy (lionIntStep ws ms lr) ≤ 2 * lionIntEnergy ws + 2 * lr * lr * ws.length

def test_lion_energy_stability : Bool :=
  lionIntBound [3, 4] [1, -2] 1 &&
    lionIntBound [10, 2, 5] [-1, 0, 3] 1 &&
    lionIntBound [0, 0] [0, 0] 2 &&
    intSignedUnit 5 == 1 && intSignedUnit (-3) == (-1) && intSignedUnit 0 == 0

end OptimizerInduction
