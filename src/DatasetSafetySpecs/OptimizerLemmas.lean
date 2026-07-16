/-
# Optimizer List and Energy Lemmas
-/

import Mathlib.Data.List.Basic
import Mathlib.Data.Real.Basic
import Mathlib.Data.Real.Sqrt
import Mathlib.Data.Real.Sign
import Mathlib.Data.Nat.Cast.Defs
import Mathlib.Tactic.Linarith

namespace OptimizerLemmas

def sumSq : List Real → Real
  | [] => 0
  | x :: xs => x * x + sumSq xs

@[simp] lemma sumSq_nil : sumSq [] = 0 := rfl

@[simp] lemma sumSq_cons (x : Real) (xs : List Real) : sumSq (x :: xs) = x * x + sumSq xs := rfl

lemma sumSq_nonneg (xs : List Real) : 0 ≤ sumSq xs := by
  induction xs with
  | nil => simp
  | cons x xs ih => simp [sumSq_cons]; nlinarith [sq_nonneg x, ih]

lemma sq_sub_le_two_sq (a b : Real) : (a - b) ^ 2 ≤ 2 * a ^ 2 + 2 * b ^ 2 := by
  nlinarith [sq_nonneg (a - b), sq_nonneg (a + b)]

lemma sumSq_zipWith_sub_le_two (ws gs : List Real) (lr : Real)
    (hlen : ws.length = gs.length) :
    sumSq (List.zipWith (fun w g => w - lr * g) ws gs) ≤
      2 * sumSq ws + 2 * lr * lr * sumSq gs := by
  induction ws generalizing gs with
  | nil =>
    cases gs with
    | nil => simp [sumSq]
    | cons _ _ => cases hlen
  | cons w ws ih =>
    cases gs with
    | nil => cases hlen
    | cons g gs =>
      have hlen' : ws.length = gs.length := by simpa using hlen
      simp [sumSq, List.zipWith, sumSq_cons]
      have hcomp := sq_sub_le_two_sq w (lr * g)
      have ih' := ih gs hlen'
      nlinarith [sq_nonneg (lr * g), ih', hcomp]

/-- Mathlib signum: −1 / 0 / +1. Used by Lion as the coordinate-wise sign of momentum. -/
noncomputable def signedUnit (m : Real) : Real := Real.sign m

lemma signedUnit_sq_le_one (m : Real) : signedUnit m ^ 2 ≤ (1 : Real) := by
  rcases Real.sign_apply_eq m with h | h | h <;> simp [signedUnit, h]

lemma signedUnit_eq_sign (m : Real) : signedUnit m = Real.sign m := rfl

lemma sumSq_zipWith_sign_sub_le (ws ms : List Real) (lr : Real) (_hlr : 0 ≤ lr)
    (hlen : ws.length = ms.length) :
    sumSq (List.zipWith (fun w m => w - lr * signedUnit m) ws ms) ≤
      2 * sumSq ws + 2 * lr * lr * (ws.length : Real) := by
  induction ws generalizing ms with
  | nil =>
    cases ms with
    | nil => simp [sumSq]
    | cons _ _ => cases hlen
  | cons w ws ih =>
    cases ms with
    | nil => cases hlen
    | cons m ms =>
      have ih' := ih ms (by simpa using hlen)
      simp [List.zipWith, sumSq_cons] at ih' ⊢
      have hsu := signedUnit_sq_le_one m
      have hc := sq_sub_le_two_sq w (lr * signedUnit m)
      -- (w − lr·sign m)² ≤ 2w² + 2(lr·sign m)² ≤ 2w² + 2 lr²
      nlinarith [ih', hc, sq_nonneg lr, hsu]

lemma sumSq_replicate_zero (n : Nat) : sumSq (List.replicate n 0) = 0 := by
  induction n with
  | zero => simp [sumSq]
  | succ n ih => simp [List.replicate, sumSq_cons, ih]

lemma sumSq_zipWith_sub_replicate_zero (ws : List Real) (lr : Real) :
    sumSq (List.zipWith (fun w g => w - lr * g) ws (List.replicate ws.length 0)) = sumSq ws := by
  induction ws with
  | nil => simp [sumSq]
  | cons w ws ih =>
    simp [List.zipWith, List.replicate, sumSq_cons, ih, zero_mul, sub_zero]

lemma all_zero_of_sumSq_zero {xs : List Real} (h : sumSq xs = 0) :
    ∀ x ∈ xs, x = 0 := by
  induction xs with
  | nil => intro x hx; cases hx
  | cons x xs ih =>
    simp [sumSq_cons] at h
    have hx0 : x = 0 := by nlinarith [sq_nonneg x, sumSq_nonneg xs]
    intro y hy
    cases hy with
    | head _ => exact hx0
    | tail _ hy' => exact ih (by nlinarith [sq_nonneg x, sumSq_nonneg xs]) y hy'

def zipWith3 {α β γ δ} (f : α → β → γ → δ) (as : List α) (bs : List β) (cs : List γ) : List δ :=
  List.zipWith3 f as bs cs

noncomputable def adamw_eps : Real := 1e-8

/-- Per-coordinate AdamW adaptive step m / (√v + ε). -/
noncomputable def adamw_step (ms vs : List Real) : List Real :=
  List.zipWith (fun m v => m / (Real.sqrt v + adamw_eps)) ms vs

lemma sumSq_zipWith3_adamw_le (ws ms vs : List Real) (lr : Real)
    (hlen_m : ws.length = ms.length) (hlen_v : ws.length = vs.length) :
    sumSq (zipWith3 (fun w m v => w - lr * m / (Real.sqrt v + adamw_eps)) ws ms vs) ≤
      2 * sumSq ws + 2 * lr * lr * sumSq (adamw_step ms vs) := by
  induction ws generalizing ms vs with
  | nil =>
    cases ms with
    | nil =>
      cases vs with
      | nil => simp [sumSq, zipWith3, adamw_step]
      | cons _ _ => cases hlen_v
    | cons _ _ => cases hlen_m
  | cons w ws ih =>
    cases ms with
    | nil => cases hlen_m
    | cons m ms =>
      cases vs with
      | nil => cases hlen_v
      | cons v vs =>
        have hlen_m' : ws.length = ms.length := Nat.succ.inj hlen_m
        have hlen_v' : ws.length = vs.length := Nat.succ.inj hlen_v
        have ih' := ih ms vs hlen_m' hlen_v'
        simp only [zipWith3, List.zipWith3, adamw_step, List.zipWith, sumSq_cons] at ih' ⊢
        have hstep :
            (m / (Real.sqrt v + adamw_eps)) ^ 2 =
              m / (Real.sqrt v + adamw_eps) * (m / (Real.sqrt v + adamw_eps)) := by ring
        have hcomp := sq_sub_le_two_sq w (lr * m / (Real.sqrt v + adamw_eps))
        have hlr_sq :
            (lr * m / (Real.sqrt v + adamw_eps)) ^ 2 =
              lr ^ 2 * (m / (Real.sqrt v + adamw_eps)) ^ 2 := by ring
        nlinarith [ih', hcomp, hstep, hlr_sq, sq_nonneg (m / (Real.sqrt v + adamw_eps))]

lemma map_zipWith_momentum_zero (ms : List Real) (beta1 : Real) (t : Nat) (hm : ∀ x ∈ ms, x = 0) :
    List.map (fun m_i => m_i / (1 - beta1 ^ t))
        (List.zipWith (fun m_i g_i => beta1 * m_i + (1 - beta1) * g_i) ms (List.replicate ms.length 0)) =
      List.replicate ms.length 0 := by
  induction ms with
  | nil => simp
  | cons m ms ih =>
    have hm0 := hm m (by simp)
    simp [List.zipWith, List.replicate, List.map, hm0, zero_mul, add_zero, zero_div]
    exact ih (fun x hx => hm x (by simp [hx]))

lemma zipWith3_preserves_ws (ws vs : List Real) (lr : Real)
    (hlen : ws.length = vs.length) :
    zipWith3 (fun w_i m_i v_i => w_i - lr * m_i / (Real.sqrt v_i + adamw_eps)) ws
      (List.replicate ws.length 0) vs = ws := by
  induction ws generalizing vs with
  | nil =>
    cases vs with
    | nil => simp [zipWith3]
    | cons _ _ => simp at hlen
  | cons w ws ih =>
    cases vs with
    | nil => simp at hlen
    | cons v vs =>
      have hlen' : ws.length = vs.length := Nat.succ.inj hlen
      have heps : (0 : Real) < adamw_eps := by norm_num [adamw_eps]
      have hden : Real.sqrt v + adamw_eps ≠ 0 := by nlinarith [Real.sqrt_nonneg v, heps]
      have ih' := ih vs hlen'
      have hdiv : lr * (0 : Real) / (Real.sqrt v + adamw_eps) = 0 := by field_simp [hden]
      have hhead : w - lr * (0 : Real) / (Real.sqrt v + adamw_eps) = w := by rw [hdiv, sub_zero]
      simp only [zipWith3, List.zipWith3, List.replicate, hhead, Nat.add_zero]
      exact congrArg (List.cons w) ih'

lemma sumSq_zipWith3_preserves (ws vs : List Real) (lr : Real)
    (hlen : ws.length = vs.length) :
    sumSq (zipWith3 (fun w_i m_i v_i => w_i - lr * m_i / (Real.sqrt v_i + adamw_eps)) ws
      (List.replicate ws.length 0) vs) = sumSq ws := by
  rw [zipWith3_preserves_ws ws vs lr hlen]

lemma sumSq_adamw_zero_grad_step
    (ws ms vs : List Real) (lr beta1 beta2 : Real) (t : Nat)
    (hm : ∀ x ∈ ms, x = 0)
    (hlen : ws.length = ms.length ∧ ms.length = vs.length) :
    sumSq (zipWith3 (fun w_i m_i v_i => w_i - lr * m_i / (Real.sqrt v_i + adamw_eps)) ws
      (List.map (fun m_i => m_i / (1 - beta1 ^ t))
        (List.zipWith (fun m_i g_i => beta1 * m_i + (1 - beta1) * g_i) ms (List.replicate ws.length 0)))
      (List.map (fun v_i => v_i / (1 - beta2 ^ t))
        (List.zipWith (fun v_i g_i => beta2 * v_i + (1 - beta2) * g_i * g_i) vs (List.replicate ws.length 0)))) =
      sumSq ws := by
  have hm_map := map_zipWith_momentum_zero ms beta1 t hm
  have hzip :
      List.zipWith (fun m_i g_i => beta1 * m_i + (1 - beta1) * g_i) ms (List.replicate ws.length 0) =
      List.zipWith (fun m_i g_i => beta1 * m_i + (1 - beta1) * g_i) ms (List.replicate ms.length 0) := by
    congr 1
    exact congrArg (List.replicate · (0 : Real)) hlen.1
  have hmid :
      List.map (fun m_i => m_i / (1 - beta1 ^ t))
          (List.zipWith (fun m_i g_i => beta1 * m_i + (1 - beta1) * g_i) ms (List.replicate ws.length 0)) =
        List.replicate ws.length 0 := by
    calc
      _ = List.map (fun m_i => m_i / (1 - beta1 ^ t))
            (List.zipWith (fun m_i g_i => beta1 * m_i + (1 - beta1) * g_i) ms (List.replicate ms.length 0)) :=
        congrArg (List.map _) hzip
      _ = List.replicate ms.length 0 := hm_map
      _ = List.replicate ws.length 0 := by rw [hlen.1]
  let v_hat :=
    List.map (fun v_i => v_i / (1 - beta2 ^ t))
      (List.zipWith (fun v_i g_i => beta2 * v_i + (1 - beta2) * g_i * g_i) vs (List.replicate ws.length 0))
  have hlen_vs : ws.length = v_hat.length := by
    simp [v_hat, List.length_map, List.length_zipWith, ← hlen.2, ← hlen.1]
  rw [hmid]
  exact sumSq_zipWith3_preserves ws v_hat lr hlen_vs


end OptimizerLemmas
