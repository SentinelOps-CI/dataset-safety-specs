/-
# Optimizer Invariants Module
-/

import Mathlib.Data.List.Basic
import Mathlib.Data.Real.Basic
import Mathlib.Data.Real.Sqrt
import Mathlib.Tactic.Linarith
import DatasetSafetySpecs.OptimizerLemmas
import DatasetSafetySpecs.OptimizerInduction
import DatasetSafetySpecs.OptimizerChecks

namespace Optimizer

open OptimizerLemmas OptimizerInduction

structure Vector where
  components : List Real

structure Gradient where
  components : List Real

structure MomentumParams where
  beta1 : Real
  beta2 : Real

def energy (w : Vector) : Real := sumSq w.components

def sgd_update (w : Vector) (grad : Gradient) (lr : Real) : Vector :=
  { components := List.zipWith (fun w_i g_i => w_i - lr * g_i) w.components grad.components }

theorem sgd_energy_stability
    (w : Vector) (grad : Gradient) (lr : Real) (h_lr : lr > 0) (_h_lr_bound : lr ≤ 1)
    (h_len : w.components.length = grad.components.length) :
    energy (sgd_update w grad lr) ≤ 2 * energy w + 2 * lr * lr * sumSq grad.components := by
  simp only [sgd_update, energy]
  have hl : 0 ≤ lr := le_of_lt h_lr
  exact list_sgd_energy_bound w.components grad.components lr hl h_len

theorem sgd_energy_stability_zero_grad
    (w : Vector) (lr : Real) (_h_lr : lr > 0) (_h_lr_bound : lr ≤ 1) :
    let grad := { components := List.replicate w.components.length 0 }
    energy (sgd_update w grad lr) = energy w := by
  intro grad
  simp only [sgd_update, energy]
  exact sumSq_zipWith_sub_replicate_zero w.components lr

noncomputable def adamw_update
    (w : Vector) (grad : Gradient) (lr : Real) (params : MomentumParams) (m v : Vector) (t : Nat) :
    Vector × Vector × Vector :=
  let beta1 := params.beta1
  let beta2 := params.beta2
  let m_new : Vector := { components := List.zipWith (fun m_i g_i => beta1 * m_i + (1 - beta1) * g_i) m.components grad.components }
  let v_new : Vector := { components := List.zipWith (fun v_i g_i => beta2 * v_i + (1 - beta2) * g_i * g_i) v.components grad.components }
  let m_hat : Vector := { components := m_new.components.map (fun m_i => m_i / (1 - beta1 ^ t)) }
  let v_hat : Vector := { components := v_new.components.map (fun v_i => v_i / (1 - beta2 ^ t)) }
  let w_new : Vector := { components := zipWith3 (fun w_i m_i v_i => w_i - lr * m_i / (Real.sqrt v_i + adamw_eps)) w.components m_hat.components v_hat.components }
  (w_new, m_new, v_new)

/-- Bias-corrected AdamW moments after one update (m̂, v̂). -/
noncomputable def adamw_hats
    (grad : Gradient) (params : MomentumParams) (m v : Vector) (t : Nat) :
    Vector × Vector :=
  let beta1 := params.beta1
  let beta2 := params.beta2
  let m_new := List.zipWith (fun m_i g_i => beta1 * m_i + (1 - beta1) * g_i) m.components grad.components
  let v_new := List.zipWith (fun v_i g_i => beta2 * v_i + (1 - beta2) * g_i * g_i) v.components grad.components
  ( { components := m_new.map (fun m_i => m_i / (1 - beta1 ^ t)) }
  , { components := v_new.map (fun v_i => v_i / (1 - beta2 ^ t)) } )

theorem adamw_bounded_norm_zero_grad
    (w : Vector) (lr : Real) (params : MomentumParams) (m v : Vector) (t : Nat)
    (_h_lr : lr > 0) (_h_beta1 : params.beta1 > 0 ∧ params.beta1 < 1)
    (_h_beta2 : params.beta2 > 0 ∧ params.beta2 < 1)
    (h_m : energy m = 0)
    (h_len : w.components.length = m.components.length ∧ m.components.length = v.components.length) :
    let grad := { components := List.replicate w.components.length 0 }
    energy (adamw_update w grad lr params m v t).1 = energy w := by
  intro grad
  have hm := all_zero_of_sumSq_zero (by simpa [energy, sumSq] using h_m)
  simp only [adamw_update, energy, grad, sumSq]
  exact sumSq_adamw_zero_grad_step w.components m.components v.components lr params.beta1 params.beta2 t hm h_len

/-- Non-vacuous AdamW energy bound: one adaptive step expands squared energy by at most
    twice the prior energy plus twice the squared adaptive step
    `m̂ / (√v̂ + ε)` (same expansion used for SGD). Length hypotheses are essential;
    the bound fails when the adaptive-step energy is replaced by an unrelated constant. -/
theorem adamw_bounded_norm
    (w : Vector) (grad : Gradient) (lr : Real) (params : MomentumParams) (m v : Vector) (t : Nat)
    (_h_lr : 0 ≤ lr)
    (h_len_wm : w.components.length = m.components.length)
    (h_len_mg : m.components.length = grad.components.length)
    (h_len_mv : m.components.length = v.components.length) :
    energy (adamw_update w grad lr params m v t).1 ≤
      2 * energy w + 2 * lr * lr *
        sumSq (adamw_step
          (adamw_hats grad params m v t).1.components
          (adamw_hats grad params m v t).2.components) := by
  have hlen_m :
      w.components.length = (adamw_hats grad params m v t).1.components.length := by
    simp only [adamw_hats, List.length_map, List.length_zipWith, h_len_mg, Nat.min_self]
    exact h_len_wm.trans h_len_mg
  have hlen_v :
      w.components.length = (adamw_hats grad params m v t).2.components.length := by
    have hv : v.components.length = grad.components.length := h_len_mv.symm.trans h_len_mg
    simp only [adamw_hats, List.length_map, List.length_zipWith, hv, Nat.min_self]
    exact h_len_wm.trans h_len_mg
  simp only [adamw_update, energy, adamw_hats, adamw_step]
  exact sumSq_zipWith3_adamw_le w.components
    (List.map (fun m_i => m_i / (1 - params.beta1 ^ t))
      (List.zipWith (fun m_i g_i => params.beta1 * m_i + (1 - params.beta1) * g_i)
        m.components grad.components))
    (List.map (fun v_i => v_i / (1 - params.beta2 ^ t))
      (List.zipWith (fun v_i g_i => params.beta2 * v_i + (1 - params.beta2) * g_i * g_i)
        v.components grad.components))
    lr hlen_m hlen_v

noncomputable def lion_update
    (w : Vector) (grad : Gradient) (lr : Real) (params : MomentumParams) (m : Vector)
    (weightDecay : Real) :
    Vector × Vector :=
  let p := OptimizerInduction.lion_update { components := w.components } { components := grad.components } lr
    { beta1 := params.beta1, beta2 := params.beta2 } { components := m.components } weightDecay
  ({ components := p.1.components }, { components := p.2.components })

end Optimizer
