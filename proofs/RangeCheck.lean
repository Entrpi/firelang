import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Soundness of the condition rewrites in bootstrap/fold.fire (rB, rF, rL, rH) and
-- of the selects in loop.fire (lStp) and xloop.fire (xlLSp).
--
-- `inside` and `outside`: two comparisons of a variable with literals a <= b are
-- one comparison of x - a with b - a, because the subtraction wraps below a.
-- `above` and `below` turn strict bounds into the inclusive ones that rB returns.
-- `empty_range` and `below_zero` show why rF needs a <= b and rB refuses x < 0.
-- `select_step` lets both arms of an if be ready before the choice, and
-- `bind_test` moves a binding from a condition to the statement around it.
--
-- This is a model of the rewrites, not of fold.fire's text.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.RangeCheck

abbrev W := BitVec 64

theorem inside (x a b : W) (h : a ≤ b) : (a ≤ x ∧ x ≤ b) ↔ x - a ≤ b - a := by
  simp only [BitVec.le_def, BitVec.toNat_sub] at *
  have := x.isLt; have := a.isLt; have := b.isLt
  omega

theorem outside (x a b : W) (h : a ≤ b) : (x < a ∨ b < x) ↔ b - a < x - a := by
  simp only [BitVec.le_def, BitVec.lt_def, BitVec.toNat_sub] at *
  have := x.isLt; have := a.isLt; have := b.isLt
  omega

-- rB accepts literals up to 4000 only, so k + 1 cannot wrap.
theorem above (x k : W) (h : k.toNat ≤ 4000) : k < x ↔ k + 1 ≤ x := by
  simp only [BitVec.le_def, BitVec.lt_def, BitVec.toNat_add]
  have := x.isLt
  simp
  omega

theorem below (x k : W) (h : k ≠ 0) : x < k ↔ x ≤ k - 1 := by
  have hk : k.toNat ≠ 0 := fun e => h (BitVec.eq_of_toNat_eq (by simpa using e))
  simp only [BitVec.le_def, BitVec.lt_def, BitVec.toNat_sub]
  have := x.isLt; have := k.isLt
  simp
  omega

theorem empty_range : ∃ x a b : W, ¬(a ≤ x ∧ x ≤ b) ∧ x - a ≤ b - a :=
  ⟨100, 5, 3, by decide⟩

theorem below_zero : ∃ x : W, ¬(x < 0) ∧ x ≤ (0 : W) - 1 := ⟨0, by decide⟩

-- The step is computed even when it is not chosen. It cannot fail or be seen.
theorem select_step (c : Bool) (x k y : W) :
    (if c then x + k else y) = (let t := x + k; if c then t else y) := rfl

theorem bind_test {α β : Type} (a : α) (test : α → Bool) (x y : β) :
    (if (let t := a; test t) then x else y) = (let t := a; if test t then x else y) := rfl

open Lean Elab Command in
elab "#audit_range_check" : command => do
  let allowed := [``propext, ``Classical.choice, ``Quot.sound]
  for name in [``inside, ``outside, ``above, ``below, ``empty_range, ``below_zero, ``select_step, ``bind_test] do
    let axioms ← liftCoreM (collectAxioms name)
    for ax in axioms do
      unless allowed.contains ax do throwError "{name} uses {ax}"

#audit_range_check

end Fire.RangeCheck
