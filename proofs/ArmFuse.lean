import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness of two instructions as one on ARM64: `brSlot`, `brTo` in
-- bootstrap/arm.fire and `loopBit` in bootstrap/loop.fire.
--
-- The invariants:
--   1. `cmp x,#0` and a branch on eq, ne, hi or ls is cbz or cbnz, if every way to the branch
--      comes through that cmp, and nothing reads the flags later. No emitter of the loop pass
--      reads flags behind a branch: each condition starts with a compare of its own.
--   2. lsr and an and with g low ones is ubfx of the bits s to min 63 (s+g-1).
--   3. lsl and lsr by a register use the amount modulo 64, so `Bit.and(n, 63)` is not needed.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.ArmFuse

-- 1. The flags of `cmp a,b`, and the conditions as the instruction numbers them.
structure Flags where
  z : Bool
  n : Bool
  c : Bool
  v : Bool

def cmp (a b : BitVec 64) : Flags :=
  { z := a == b, n := (a - b).msb, c := decide (b.toNat ≤ a.toNat), v := (a.msb != b.msb) && ((a - b).msb != a.msb) }

def taken (cond : Nat) (f : Flags) : Bool :=
  match cond with
  | 0 => f.z
  | 1 => !f.z
  | 2 => f.c
  | 3 => !f.c
  | 8 => f.c && !f.z
  | 9 => !(f.c && !f.z)
  | 10 => f.n == f.v
  | 11 => f.n != f.v
  | 12 => !f.z && f.n == f.v
  | 13 => !(!f.z && f.n == f.v)
  | _ => true

-- `brSlot` admits these conditions, and `brTo` makes 1 and 8 a cbnz.
def fused (cond : Nat) (x : BitVec 64) : Bool := if cond = 1 ∨ cond = 8 then x != 0#64 else x == 0#64

theorem branch_sound (cond : Nat) (x : BitVec 64) (h : cond < 16) (ok : cond % 8 < 2) :
    taken cond (cmp x 0#64) = fused cond x := by
  have : cond = 0 ∨ cond = 1 ∨ cond = 8 ∨ cond = 9 := by omega
  rcases this with rfl | rfl | rfl | rfl <;> simp [taken, cmp, fused, bne]

-- The branch may be turned round after its place is chosen: `b3` stays among these conditions.
theorem flip_sound (cond : Nat) (ok : cond % 8 < 2) :
    (if cond % 2 = 0 then cond + 1 else cond - 1) % 8 < 2 := by
  split <;> omega

-- 2. The bits s to e of x.
def ubfx (x s e : Nat) : Nat := x / 2 ^ s % 2 ^ (e - s + 1)

theorem field_sound (x s g : Nat) (h : x < 2 ^ 64) (hs : s < 64) (hg : 0 < g) :
    x / 2 ^ s % 2 ^ g = ubfx x s (if s + g > 63 then 63 else s + g - 1) := by
  unfold ubfx
  split
  · have lt : x / 2 ^ s < 2 ^ (64 - s) := by
      rw [Nat.div_lt_iff_lt_mul (Nat.two_pow_pos s), ← Nat.pow_add]
      rwa [show 64 - s + s = 64 by omega]
    have le : 2 ^ (64 - s) ≤ 2 ^ g := Nat.pow_le_pow_right (by decide) (by omega)
    rw [Nat.mod_eq_of_lt (Nat.lt_of_lt_of_le lt le), show 63 - s + 1 = 64 - s by omega, Nat.mod_eq_of_lt lt]
  · rw [show s + g - 1 - s + 1 = g by omega]

-- 3. What the processor does with an amount in a register.
def lsl (x n : Nat) : Nat := x * 2 ^ (n % 64) % 2 ^ 64
def lsr (x n : Nat) : Nat := x / 2 ^ (n % 64)

theorem amount_sound (x n : Nat) : lsl x (n &&& 63) = lsl x n ∧ lsr x (n &&& 63) = lsr x n := by
  have : (n &&& 63) % 64 = n % 64 := by
    rw [show (63 : Nat) = 2 ^ 6 - 1 from rfl, Nat.and_two_pow_sub_one_eq_mod]; omega
  unfold lsl lsr
  rw [this]; exact ⟨rfl, rfl⟩

-- `lt` (11) reads the sign and `lo` (3) the carry.
theorem signed_counterexample : ∃ x : BitVec 64, taken 11 (cmp x 0#64) ≠ fused 11 x := ⟨1#64 <<< 63, by decide⟩
theorem carry_counterexample : ∃ x : BitVec 64, taken 3 (cmp x 0#64) ≠ fused 3 x := ⟨0#64, by decide⟩

-- A way that enters behind the cmp brings the flags of another compare.
theorem join_counterexample : ∃ x y : BitVec 64, taken 0 (cmp y 0#64) ≠ fused 0 x := ⟨0#64, 1#64, by decide⟩

-- Four bits above bit 62 end at bit 65, which the instruction reads as bit 1.
theorem field_end_counterexample : ∃ x s g : Nat, x < 2 ^ 64 ∧ s < 64 ∧ x / 2 ^ s % 2 ^ g ≠ ubfx x s ((s + g - 1) % 64) :=
  ⟨2 ^ 63, 62, 4, by decide⟩

theorem amount_counterexample : ∃ x n : Nat, lsl x (n &&& 31) ≠ lsl x n := ⟨1, 32, by decide⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [``branch_sound, ``flip_sound, ``field_sound, ``amount_sound, ``signed_counterexample, ``carry_counterexample,
    ``join_counterexample, ``field_end_counterexample, ``amount_counterexample]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.ArmFuse: audited {thms.length} theorems"

run_cmd auditAll

end Fire.ArmFuse
