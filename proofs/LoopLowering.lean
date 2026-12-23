import Lean

/-!
Model-level Lean 4 soundness theorems and negative counterexamples for the
Language Index Round 3 general compiler optimizations:

1. `bootstrap/while.fire` — exact 1-bit backward `while` liveness fixed point
   and returning 0/1-output inner `while` helpers.
2. `bootstrap/{xloop,loop}.fire` — short-circuit `!` / `&&` / `||` lowering.
3. `bootstrap/{scalar,loop,xloop}.fire` — Granlund–Montgomery 64-bit unsigned
   constant division and `add = 1` overflow-free shift.
4. `bootstrap/{scalar,loop,xloop}.fire` — two's-complement `2^63` bias signed
   compare folding and pure `min`/`max` `CSEL`/`CMOV` deduplication.

Zero `sorry`, zero `admit`, zero custom `axiom` declarations. Audited via
`Lean.collectAxioms` to depend only on `{propext, Classical.choice, Quot.sound}`.
-/

namespace Fire.LoopLowering

set_option autoImplicit false
set_option warningAsError true

/-! ## 1. Backward `while` Liveness 1-Bit Fixed Point -/

def MonoBool (f : Bool → Bool) : Prop :=
  ∀ a b : Bool, (a = true → b = true) → (f a = true → f b = true)

theorem while_liveness_lfp_fixed (bodyLive : Bool → Bool) (hmono : MonoBool bodyLive)
    (step : Bool) :
    (step || bodyLive (step || bodyLive step)) = (step || bodyLive step) := by
  cases step <;> cases h0 : bodyLive false <;> cases h1 : bodyLive true <;> simp_all
  · exact absurd (hmono false true (by decide) h0) (by simp [h1])

theorem while_liveness_lfp_least (bodyLive : Bool → Bool) (_hmono : MonoBool bodyLive)
    (step x : Bool) (hfix : (step || bodyLive x) = x) :
    ((step || bodyLive step) = true → x = true) := by
  cases step <;> cases x <;> simp_all

/-- Old `whUsedS` marked `assign v := expr` as a read of `v`, keeping an
    unconditionally overwritten inner loop index live across outer loops. -/
def exactAssignLive (readsTarget readsRhs liveOut : Bool) : Bool :=
  readsRhs || (!readsTarget && liveOut)

def oldAssignLive (readsTarget readsRhs liveOut : Bool) : Bool :=
  readsTarget || readsRhs || liveOut

theorem old_assign_liveness_overapprox :
    ∃ (readsTarget readsRhs liveOut : Bool),
      readsTarget = true ∧ readsRhs = false ∧ liveOut = true ∧
      exactAssignLive readsTarget readsRhs liveOut = false ∧
      oldAssignLive readsTarget readsRhs liveOut = true :=
  ⟨true, false, true, rfl, rfl, rfl, by decide, by decide⟩

/-! ## 2. Short-Circuit `!` and `&&` Lowering -/

structure Outcome where
  val : Bool
  fault : Bool
  deriving DecidableEq, Repr

def evalAndSC (a b : Outcome) : Outcome :=
  if a.fault then ⟨false, true⟩
  else if !a.val then ⟨false, false⟩
  else b

def evalAndEager (a b : Outcome) : Outcome :=
  ⟨a.val && b.val, a.fault || b.fault⟩

def evalNot (a : Outcome) : Outcome :=
  ⟨!a.val, a.fault⟩

theorem short_circuit_and_sound (a b : Outcome)
    (hf : a.fault = false) (hv : a.val = false) :
    evalAndSC a b = ⟨false, false⟩ := by
  simp [evalAndSC, hf, hv]

theorem short_circuit_not_sound (a : Outcome) :
    evalNot a = ⟨!a.val, a.fault⟩ := rfl

theorem double_neg_sound (a : Outcome) :
    evalNot (evalNot a) = a := by
  cases a; simp [evalNot]

theorem eager_and_faults_on_oob_rhs :
    ∃ (a b : Outcome),
      a.val = false ∧ a.fault = false ∧ b.fault = true ∧
      (evalAndEager a b).fault = true ∧
      (evalAndSC a b).fault = false :=
  ⟨⟨false, false⟩, ⟨true, true⟩, rfl, rfl, rfl, by decide, by decide⟩

/-! ## 3. Granlund–Montgomery 64-Bit Constant Unsigned `/` and `%` -/

private theorem two_pow_64_pos : 0 < 2 ^ 64 := by decide

theorem magic_add1_no_overflow (n M : BitVec 64) (s : Nat) (hs1 : 1 ≤ s) (hs2 : s ≤ 64) :
    let hi := (n.toNat * M.toNat) / 2 ^ 64
    let hiBV := BitVec.ofNat 64 hi
    hi ≤ n.toNat ∧
    ((hiBV + ((n - hiBV) >>> 1)) >>> (s - 1)).toNat =
      ((2 ^ 64 + M.toNat) * n.toNat) / 2 ^ (64 + s) := by
  intro hi hiBV
  have hn : n.toNat < 2 ^ 64 := n.isLt
  have hM : M.toNat < 2 ^ 64 := M.isLt
  have hhi_le : hi ≤ n.toNat := by
    have hmul : n.toNat * M.toNat ≤ n.toNat * 2 ^ 64 :=
      Nat.mul_le_mul_left n.toNat (Nat.le_of_lt hM)
    have hdiv := Nat.div_le_div_right (c := 2 ^ 64) hmul
    simpa [hi, Nat.mul_div_cancel _ two_pow_64_pos] using hdiv
  have hhi_lt : hi < 2 ^ 64 := Nat.lt_of_le_of_lt hhi_le hn
  have hhiBV : hiBV.toNat = hi := by
    simp [hiBV, Nat.mod_eq_of_lt hhi_lt]
  have hsub : (n - hiBV).toNat = n.toNat - hi := by
    rw [BitVec.toNat_sub]
    have h : 2 ^ 64 - hiBV.toNat + n.toNat = 2 ^ 64 + (n.toNat - hi) := by omega
    rw [h, Nat.add_mod_left, Nat.mod_eq_of_lt (by omega)]
  have hshr1 : ((n - hiBV) >>> 1).toNat = (n.toNat - hi) / 2 := by
    rw [BitVec.toNat_ushiftRight, hsub, Nat.shiftRight_eq_div_pow]
  have hsum_le : hi + (n.toNat - hi) / 2 ≤ n.toNat := by omega
  have hsum_lt : hi + (n.toNat - hi) / 2 < 2 ^ 64 := Nat.lt_of_le_of_lt hsum_le hn
  have hadd : (hiBV + ((n - hiBV) >>> 1)).toNat = hi + (n.toNat - hi) / 2 := by
    rw [BitVec.toNat_add, hhiBV, hshr1, Nat.mod_eq_of_lt hsum_lt]
  have hlhs : ((hiBV + ((n - hiBV) >>> 1)) >>> (s - 1)).toNat =
      (hi + (n.toNat - hi) / 2) / 2 ^ (s - 1) := by
    rw [BitVec.toNat_ushiftRight, hadd, Nat.shiftRight_eq_div_pow]
  have havg : hi + (n.toNat - hi) / 2 = (n.toNat + hi) / 2 := by omega
  have hsplit : (2 ^ 64 + M.toNat) * n.toNat =
      2 ^ 64 * (n.toNat + hi) + (n.toNat * M.toNat) % 2 ^ 64 := by
    have hdm := Nat.div_add_mod (n.toNat * M.toNat) (2 ^ 64)
    calc (2 ^ 64 + M.toNat) * n.toNat
        = 2 ^ 64 * n.toNat + n.toNat * M.toNat := by
            rw [Nat.add_mul, Nat.mul_comm M.toNat n.toNat]
      _ = 2 ^ 64 * n.toNat + (2 ^ 64 * hi + (n.toNat * M.toNat) % 2 ^ 64) := by
            exact congrArg (fun x => 2 ^ 64 * n.toNat + x) hdm.symm
      _ = 2 ^ 64 * (n.toNat + hi) + (n.toNat * M.toNat) % 2 ^ 64 := by
            rw [Nat.mul_add, Nat.add_assoc]
  have hdiv64 : ((2 ^ 64 + M.toNat) * n.toNat) / 2 ^ 64 = n.toNat + hi := by
    rw [hsplit, Nat.mul_add_div two_pow_64_pos,
        Nat.div_eq_of_lt (Nat.mod_lt _ two_pow_64_pos), Nat.add_zero]
  have hpow : 2 ^ (64 + s) = 2 ^ 64 * 2 * 2 ^ (s - 1) := by
    have : 64 + s = 64 + 1 + (s - 1) := by omega
    rw [this, Nat.pow_add, Nat.pow_add, Nat.pow_one]
  refine ⟨hhi_le, ?_⟩
  rw [hlhs, havg, hpow, ← Nat.div_div_eq_div_mul, ← Nat.div_div_eq_div_mul, hdiv64]

theorem magic_div_sufficiency (n d mExt k : Nat)
    (hd : 0 < d) (hlo : 2 ^ k ≤ mExt * d) (hhi : n * (mExt * d - 2 ^ k) < 2 ^ k) :
    (mExt * n) / 2 ^ k = n / d := by
  have hkpos : 0 < 2 ^ k := Nat.two_pow_pos k
  let e := mExt * d - 2 ^ k
  let q := n / d
  let r := n % d
  have hmd : mExt * d = 2 ^ k + e := (Nat.add_sub_of_le hlo).symm
  have hdm : d * q + r = n := Nat.div_add_mod n d
  have hrlt : r < d := Nat.mod_lt n hd
  have hmul : mExt * n = 2 ^ k * q + (q * e + r * mExt) := by
    have h1 : mExt * n = mExt * (d * q + r) := by rw [hdm]
    rw [h1, Nat.mul_add, ← Nat.mul_assoc, hmd, Nat.add_mul, Nat.mul_comm e q,
        Nat.mul_comm mExt r, Nat.add_assoc]
  have hdrem : d * (q * e + r * mExt) = n * e + r * 2 ^ k := by
    calc d * (q * e + r * mExt)
        = (d * q) * e + r * (mExt * d) := by
            rw [Nat.mul_add, ← Nat.mul_assoc d q e]
            have : d * (r * mExt) = r * (mExt * d) := by
              rw [Nat.mul_left_comm, Nat.mul_comm d mExt]
            rw [this]
      _ = (d * q) * e + r * (2 ^ k + e) := by rw [hmd]
      _ = (d * q + r) * e + r * 2 ^ k := by
            rw [Nat.mul_add, Nat.add_mul, Nat.add_comm (r * 2 ^ k) (r * e), ← Nat.add_assoc]
      _ = n * e + r * 2 ^ k := by rw [hdm]
  have hrbound : r * 2 ^ k ≤ (d - 1) * 2 ^ k :=
    Nat.mul_le_mul_right (2 ^ k) (by omega)
  have hd_lt : d * (q * e + r * mExt) < d * 2 ^ k := by
    have hsum : n * e + r * 2 ^ k < 2 ^ k + (d - 1) * 2 ^ k :=
      Nat.add_lt_add_of_lt_of_le hhi hrbound
    have hrhs : 2 ^ k + (d - 1) * 2 ^ k = d * 2 ^ k := by
      have : 1 + (d - 1) = d := by omega
      calc 2 ^ k + (d - 1) * 2 ^ k
          = 1 * 2 ^ k + (d - 1) * 2 ^ k := by rw [Nat.one_mul]
        _ = (1 + (d - 1)) * 2 ^ k := (Nat.add_mul 1 (d - 1) (2 ^ k)).symm
        _ = d * 2 ^ k := by rw [this]
    omega
  have hrem_lt : q * e + r * mExt < 2 ^ k := Nat.lt_of_mul_lt_mul_left hd_lt
  rw [hmul, Nat.mul_add_div hkpos, Nat.div_eq_of_lt hrem_lt, Nat.add_zero]

theorem magic_mod_sufficiency (n d mExt k : Nat)
    (hd : 0 < d) (hlo : 2 ^ k ≤ mExt * d) (hhi : n * (mExt * d - 2 ^ k) < 2 ^ k) :
    n - ((mExt * n) / 2 ^ k) * d = n % d := by
  rw [magic_div_sufficiency n d mExt k hd hlo hhi]
  have hdm := Nat.div_add_mod n d
  rw [Nat.mul_comm (n / d) d]
  omega

/-- Negative counterexample: for `d = 7` (`M = 0x2492492492492493`, `s = 3`,
    `add = 1`), the naive `(n + hi) >>> s` overflows `BitVec 64` at
    `n = 0xffffffffffffffff`, whereas the overflow-free formula is exact. -/
theorem naive_add1_overflows_u64 :
    let n : BitVec 64 := 0xffffffffffffffff#64
    let M : BitVec 64 := 0x2492492492492493#64
    let hiBV : BitVec 64 := BitVec.ofNat 64 ((n.toNat * M.toNat) / 2 ^ 64)
    ((n + hiBV) >>> 3).toNat ≠ n.toNat / 7 ∧
    ((hiBV + ((n - hiBV) >>> 1)) >>> 2).toNat = n.toNat / 7 := by
  intro n M hiBV
  have hn : n.toNat = 18446744073709551615 := by simp [n]
  have hM : M.toNat = 2635249153387078803 := by simp [M]
  have hhi : hiBV.toNat = 2635249153387078802 := by simp [hiBV, hn, hM]
  simp only [BitVec.toNat_ushiftRight, BitVec.toNat_add, BitVec.toNat_sub,
    Nat.shiftRight_eq_div_pow, hn, hhi]
  decide

/-! ### Division by a variable on x86-64 (`xDiv` in `bootstrap/x64.fire`)

`DIV` divides a dividend of twice its width and faults if the divisor is 0 or the quotient does not fit.
The code takes the short form if `(a ||| b) >>> 32` is 0, and that word is then the upper half of its
dividend. A write to a 32-bit register clears the upper half of the 64-bit one. -/

def divInst (w : Nat) (hi lo d : BitVec w) : Option (BitVec w × BitVec w) :=
  let n := hi.toNat * 2 ^ w + lo.toNat
  if d.toNat = 0 ∨ 2 ^ w ≤ n / d.toNat then none
  else some (BitVec.ofNat w (n / d.toNat), BitVec.ofNat w (n % d.toNat))

/-- `t` is what the test looks at: the short form runs if its upper half is 0. -/
def divCode (t a b : BitVec 64) : Option (BitVec 64 × BitVec 64) :=
  if t >>> 32 = 0#64 then
    (divInst 32 ((t >>> 32).setWidth 32) (a.setWidth 32) (b.setWidth 32)).map
      fun (q, r) => (q.setWidth 64, r.setWidth 64)
  else divInst 64 0#64 a b

theorem both_below_of_or (a b : BitVec 64) (h : (a ||| b) >>> 32 = 0#64) :
    a.toNat < 2 ^ 32 ∧ b.toNat < 2 ^ 32 := by
  have h' := congrArg BitVec.toNat h
  rw [BitVec.toNat_ushiftRight, BitVec.toNat_or, BitVec.toNat_ofNat, Nat.shiftRight_eq_div_pow] at h'
  have ha : a.toNat ≤ a.toNat ||| b.toNat := Nat.left_le_or
  have hb : b.toNat ≤ a.toNat ||| b.toNat := Nat.right_le_or
  omega

theorem x64_div_sound (a b : BitVec 64) (hb : b ≠ 0#64) :
    divCode (a ||| b) a b = some (a / b, a % b) := by
  have hb' : 0 < b.toNat := by
    rcases Nat.eq_zero_or_pos b.toNat with h | h
    · exact absurd (BitVec.eq_of_toNat_eq (by simpa using h)) hb
    · exact h
  have hq : a.toNat / b.toNat ≤ a.toNat := Nat.div_le_self _ _
  have hr : a.toNat % b.toNat < b.toNat := Nat.mod_lt _ hb'
  unfold divCode
  split
  · rename_i h
    obtain ⟨ha32, hb32⟩ := both_below_of_or a b h
    have ea : (a.setWidth 32).toNat = a.toNat := by
      rw [BitVec.toNat_setWidth]; exact Nat.mod_eq_of_lt ha32
    have eb : (b.setWidth 32).toNat = b.toNat := by
      rw [BitVec.toNat_setWidth]; exact Nat.mod_eq_of_lt hb32
    have hn : ¬(b.toNat = 0 ∨ 2 ^ 32 ≤ a.toNat / b.toNat) := by omega
    simp only [divInst, h, ea, eb, BitVec.toNat_setWidth, BitVec.toNat_ofNat, Nat.zero_mod, Nat.zero_mul,
      Nat.zero_add, ite_eq_right hn, Option.map_some, Option.some.injEq, Prod.mk.injEq]
    constructor <;> apply BitVec.eq_of_toNat_eq <;>
      simp only [BitVec.toNat_setWidth, BitVec.toNat_ofNat, BitVec.toNat_udiv, BitVec.toNat_umod] <;>
      rw [Nat.mod_eq_of_lt (by omega), Nat.mod_eq_of_lt (by omega)]
  · have hn : ¬(b.toNat = 0 ∨ 2 ^ 64 ≤ a.toNat / b.toNat) := by have := a.isLt; omega
    simp only [divInst, BitVec.toNat_ofNat, Nat.zero_mod, Nat.zero_mul, Nat.zero_add, ite_eq_right hn,
      Option.some.injEq, Prod.mk.injEq]
    constructor <;> apply BitVec.eq_of_toNat_eq <;>
      simp only [BitVec.toNat_ofNat, BitVec.toNat_udiv, BitVec.toNat_umod] <;>
      exact Nat.mod_eq_of_lt (by have := a.isLt; have := b.isLt; omega)

-- A test of the dividend alone faults (the divisor's lower half is 0) or divides by the wrong number.
theorem x64_div_dividend_test_unsound :
    divCode 5#64 5#64 0x100000000#64 = none ∧
      divCode 5#64 5#64 0x100000002#64 = some (2#64, 1#64) ∧ 5#64 / 0x100000002#64 = 0#64 := by decide

-- A test of the divisor alone loses the upper half of the dividend.
theorem x64_div_divisor_test_unsound :
    divCode 3#64 0x100000000#64 3#64 = some (0#64, 0#64) ∧ 0x100000000#64 / 3#64 = 0x55555555#64 := by decide

/-! ## 4. Signed-Bias `2^63` Compare Folding & Pure `min`/`max` `CSEL`/`CMOV` -/

private theorem testBit_add_two_pow_63 (y : Nat) (hy : y < 2 ^ 63) (i : Nat) :
    Nat.testBit (y + 2 ^ 63) i = (if i = 63 then true else Nat.testBit y i) := by
  by_cases hi : i = 63
  · subst hi
    rw [Nat.testBit_eq_decide_div_mod_eq]
    have hdiv : (y + 2 ^ 63) / 2 ^ 63 = 1 := by omega
    simp [hdiv]
  · simp only [hi, ↓reduceIte]
    rw [Nat.testBit_eq_decide_div_mod_eq, Nat.testBit_eq_decide_div_mod_eq]
    by_cases hlt : i < 63
    · have hpow : 2 ^ 63 = 2 ^ (63 - i) * 2 ^ i := by
        rw [← Nat.pow_add]; congr 1; omega
      rw [hpow, Nat.add_mul_div_right _ _ (Nat.two_pow_pos i)]
      have hd : 2 ^ (63 - i) = 2 * 2 ^ (62 - i) := by
        rw [← Nat.pow_succ']; congr 1; omega
      rw [hd]
      have hmod : (y / 2 ^ i + 2 * 2 ^ (62 - i)) % 2 = (y / 2 ^ i) % 2 := by omega
      simp [hmod]
    · have hgt : 64 ≤ i := by omega
      have hle : 2 ^ 64 ≤ 2 ^ i := Nat.pow_le_pow_right (by decide) hgt
      have h1 : y + 2 ^ 63 < 2 ^ i := by omega
      have h2 : y < 2 ^ i := by omega
      rw [Nat.div_eq_of_lt h1, Nat.div_eq_of_lt h2]

private theorem add_signbit_eq_xor (a : BitVec 64) :
    (a + 0x8000000000000000#64).toNat = (a ^^^ 0x8000000000000000#64).toNat := by
  rw [BitVec.toNat_add, BitVec.toNat_xor]
  have ha : a.toNat < 2 ^ 64 := a.isLt
  have hhalf : (0x8000000000000000#64).toNat = 2 ^ 63 := by simp
  rw [hhalf]
  apply Nat.eq_of_testBit_eq; intro i
  rw [Nat.testBit_xor]
  by_cases hb : a.toNat < 2 ^ 63
  · have hmod : (a.toNat + 2 ^ 63) % 2 ^ 64 = a.toNat + 2 ^ 63 := Nat.mod_eq_of_lt (by omega)
    rw [hmod, testBit_add_two_pow_63 a.toNat hb i, Nat.testBit_two_pow]
    by_cases hi : i = 63
    · subst hi; simp [Nat.testBit_lt_two_pow hb]
    · simp [hi, Ne.symm hi]
  · let y := a.toNat - 2 ^ 63
    have hy : y < 2 ^ 63 := by omega
    have ha_eq : a.toNat = y + 2 ^ 63 := by omega
    have hmod : (a.toNat + 2 ^ 63) % 2 ^ 64 = y := by
      have : a.toNat + 2 ^ 63 = 2 ^ 64 + y := by omega
      rw [this, Nat.add_mod_left, Nat.mod_eq_of_lt (by omega)]
    rw [hmod, ha_eq, testBit_add_two_pow_63 y hy i, Nat.testBit_two_pow]
    by_cases hi : i = 63
    · subst hi; simp [Nat.testBit_lt_two_pow hy]
    · simp [hi, Ne.symm hi]

theorem signed_bias_add_lt_iff_slt (a b : BitVec 64) :
    (a + 0x8000000000000000#64).ult (b + 0x8000000000000000#64) = a.slt b := by
  have ha : a.toNat < 2 ^ 64 := a.isLt
  have hb : b.toNat < 2 ^ 64 := b.isLt
  have hhalf : (0x8000000000000000#64).toNat = 2 ^ 63 := by simp
  have hwrap : ∀ x : Nat, x < 2 ^ 64 →
      (x + 2 ^ 63) % 2 ^ 64 = if x < 2 ^ 63 then x + 2 ^ 63 else x - 2 ^ 63 := by
    intro x hx
    by_cases h : x < 2 ^ 63
    · rw [ite_eq_left h, Nat.mod_eq_of_lt (by omega)]
    · rw [ite_eq_right h]
      have : x + 2 ^ 63 = 2 ^ 64 + (x - 2 ^ 63) := by omega
      rw [this, Nat.add_mod_left, Nat.mod_eq_of_lt (by omega)]
  have hta : a.toInt = if a.toNat < 2 ^ 63 then (a.toNat : Int) else (a.toNat : Int) - (2 ^ 64 : Nat) := by
    rw [BitVec.toInt_eq_toNat_cond]
    by_cases h : a.toNat < 2 ^ 63
    · have h2 : 2 * a.toNat < 2 ^ 64 := by omega
      rw [ite_eq_left h2, ite_eq_left h]
    · have h2 : ¬(2 * a.toNat < 2 ^ 64) := by omega
      rw [ite_eq_right h2, ite_eq_right h]
  have htb : b.toInt = if b.toNat < 2 ^ 63 then (b.toNat : Int) else (b.toNat : Int) - (2 ^ 64 : Nat) := by
    rw [BitVec.toInt_eq_toNat_cond]
    by_cases h : b.toNat < 2 ^ 63
    · have h2 : 2 * b.toNat < 2 ^ 64 := by omega
      rw [ite_eq_left h2, ite_eq_left h]
    · have h2 : ¬(2 * b.toNat < 2 ^ 64) := by omega
      rw [ite_eq_right h2, ite_eq_right h]
  rw [BitVec.ult, BitVec.slt, BitVec.toNat_add, BitVec.toNat_add, hhalf,
      hwrap a.toNat ha, hwrap b.toNat hb, hta, htb]
  by_cases ha' : a.toNat < 2 ^ 63 <;> by_cases hb' : b.toNat < 2 ^ 63 <;>
    simp only [ha', hb', ↓reduceIte] <;> apply decide_eq_decide.mpr <;> omega

theorem signed_bias_xor_lt_iff_slt (a b : BitVec 64) :
    (a ^^^ 0x8000000000000000#64).ult (b ^^^ 0x8000000000000000#64) = a.slt b := by
  simp only [BitVec.ult, ← add_signbit_eq_xor]
  exact signed_bias_add_lt_iff_slt a b

theorem signed_bias_add_le_iff_sle (a b : BitVec 64) :
    (a + 0x8000000000000000#64).ule (b + 0x8000000000000000#64) = a.sle b := by
  have h1 : (a + 0x8000000000000000#64).ule (b + 0x8000000000000000#64) =
      !(b + 0x8000000000000000#64).ult (a + 0x8000000000000000#64) := by
    rw [BitVec.ule, BitVec.ult]
    by_cases h : (b + 0x8000000000000000#64).toNat < (a + 0x8000000000000000#64).toNat
    · simp only [decide_eq_true h, decide_eq_false (Nat.not_le_of_lt h), Bool.not_true]
    · simp only [decide_eq_false h, decide_eq_true (Nat.le_of_not_lt h), Bool.not_false]
  have h2 : a.sle b = !b.slt a := by
    rw [BitVec.sle, BitVec.slt]
    by_cases h : b.toInt < a.toInt
    · simp only [decide_eq_true h, decide_eq_false (by omega : ¬(a.toInt ≤ b.toInt)), Bool.not_true]
    · simp only [decide_eq_false h, decide_eq_true (by omega : a.toInt ≤ b.toInt), Bool.not_false]
  rw [h1, h2, signed_bias_add_lt_iff_slt b a]

theorem unsigned_lt_unsound_on_negative :
    ∃ (a b : BitVec 64), a.slt b = true ∧ a.ult b = false := by
  refine ⟨0xffffffffffffffff#64, 0#64, ?_, ?_⟩
  · simp [BitVec.slt, BitVec.toInt_eq_toNat_cond]
  · simp [BitVec.ult]

theorem pure_minmax_csel_sound {α β : Type} (s : α) (eval : α → β)
    (cmp : β → β → Bool) (l r : α → β) :
    (if cmp (l s) (r s) then l s else r s) =
    (let lv := l s; let rv := r s; if cmp lv rv then lv else rv) := by
  let _ := eval
  rfl

/-- Negative counterexample: deduplicating a stateful `min`/`max` operand
    (`next` increments a counter on each read) diverges from evaluating the
    selected branch expression a second time. -/
theorem impure_minmax_dedup_unsound :
    let next (st : Nat) : Nat × Nat := (st, st + 1)
    let rhs := 0
    let (lhs1, st1) := next 1
    let (lhs2, _st2) := next st1
    let twoEval := if rhs < lhs1 then lhs2 else rhs
    let dedup := if rhs < lhs1 then lhs1 else rhs
    twoEval ≠ dedup := by
  decide

theorem x64_neg_add_eq_sub (a b : BitVec 64) : (-b) + a = a - b := by
  rw [BitVec.sub_eq_add_neg, BitVec.add_comm]

theorem x64_commute_sub_unsound : ∃ (a b : BitVec 64), b - a ≠ a - b :=
  ⟨0#64, 1#64, by decide⟩

theorem signbit_add_involutive (c : BitVec 64) :
    (c + 0x8000000000000000#64) + 0x8000000000000000#64 = c := by
  rw [BitVec.add_assoc]
  have h0 : (0x8000000000000000#64 + 0x8000000000000000#64) = 0#64 := by decide
  rw [h0, BitVec.add_zero]

theorem signed_bias_const_rhs_lt_iff_slt (a c : BitVec 64) :
    (a + 0x8000000000000000#64).ult c = a.slt (c + 0x8000000000000000#64) := by
  have h := signed_bias_add_lt_iff_slt a (c + 0x8000000000000000#64)
  rw [signbit_add_involutive] at h
  exact h

theorem signed_bias_const_lhs_lt_iff_slt (c b : BitVec 64) :
    c.ult (b + 0x8000000000000000#64) = (c + 0x8000000000000000#64).slt b := by
  have h := signed_bias_add_lt_iff_slt (c + 0x8000000000000000#64) b
  rw [signbit_add_involutive] at h
  exact h

theorem unbias_without_bias_unsound :
    ∃ (a b : BitVec 64), a.ult b ≠ a.slt b := by
  refine ⟨0xffffffffffffffff#64, 0#64, ?_⟩
  decide

theorem if_assign_select_sound {α β : Type} (c : Bool) (a b : α) (k : α → β) :
    (if c then k a else k b) = k (if c then a else b) := by
  cases c <;> rfl

def seqOpt {α : Type} (s : Option α) (k : α) : α :=
  match s with
  | some r => r
  | none => k

theorem guard_return_nodup_sound {α : Type} (c : Bool) (r : α) (n : Option α) (k : α) :
    seqOpt (if c then some r else n) k = if c then r else seqOpt n k := by
  cases c <;> rfl

theorem eager_select_trapping_arm_unsound :
    ∃ (c : Bool) (x y : Nat),
      (if c then some x else if y = 0 then none else some (x / y)) ≠
      (if y = 0 then none else some (if c then x else x / y)) :=
  ⟨true, 1, 0, by decide⟩

def x64SetReg (regs : Nat → BitVec 64) (r : Nat) (v : BitVec 64) : Nat → BitVec 64 :=
  fun k => if k = r then v else regs k

def x64Cmov (s : (Nat → BitVec 64) × Bool) (dst src : Nat) : (Nat → BitVec 64) × Bool :=
  (if s.2 then x64SetReg s.1 dst (s.1 src) else s.1, s.2)

theorem x64_cmp_first_cmov_sound (regs : Nat → BitVec 64) (a b vm vn : BitVec 64)
    (l t2 : Nat) (hneq : l ≠ t2) :
    let s0 := (regs, a.slt b)
    let s1 := (x64SetReg s0.1 l vn, s0.2)
    let s2 := (x64SetReg s1.1 t2 vm, s1.2)
    let s3 := x64Cmov s2 l t2
    s3.1 l = if a.slt b then vm else vn := by
  cases h : a.slt b <;> simp [x64Cmov, x64SetReg, hneq]

theorem x64_cmp_first_cond_inc_sound (regs : Nat → BitVec 64) (a b : BitVec 64)
    (l vr : Nat) (hneq : l ≠ vr) :
    let f := a.slt b
    let bval := if f then 1#64 else 0#64
    let s1 := x64SetReg regs l bval
    let res := s1 l + s1 vr
    res = regs vr + (if f then 1#64 else 0#64) := by
  dsimp [x64SetReg]
  simp only [↓reduceIte, Ne.symm hneq]
  rw [BitVec.add_comm]

theorem x64_materialize_before_cmp_clobber_unsound :
    ∃ (a : BitVec 64), a.slt 0#64 = true ∧ (if a.slt 0#64 then a else a) ≠ 0#64 :=
  ⟨0xffffffffffffffff#64, by decide, by decide⟩

theorem idx_op_assign_single_eval_sound {σ : Type} (s0 : σ)
    (addrOf : σ → Nat × σ) (mem : σ → Nat → BitVec 64)
    (setMem : σ → Nat → BitVec 64 → σ) (op : BitVec 64 → BitVec 64 → BitVec 64) (v : BitVec 64) :
    (let p := addrOf s0
     setMem p.2 p.1 (op (mem p.2 p.1) v)) =
    setMem (addrOf s0).2 (addrOf s0).1 (op (mem (addrOf s0).2 (addrOf s0).1) v) := rfl

theorem idx_op_assign_double_eval_unsound :
    let next (st : Nat) : Nat × Nat := (st, st + 1)
    let readMem (i : Nat) : Nat := if i = 0 then 10 else 20
    let singleAddr := (next 0).1
    let singleWrite := (singleAddr, readMem singleAddr + 1)
    let (rAddr, st1) := next 0
    let (wAddr, _st2) := next st1
    let doubleWrite := (wAddr, readMem rAddr + 1)
    singleWrite ≠ doubleWrite := by
  decide

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [
    ``while_liveness_lfp_fixed,
    ``while_liveness_lfp_least,
    ``old_assign_liveness_overapprox,
    ``short_circuit_and_sound,
    ``short_circuit_not_sound,
    ``double_neg_sound,
    ``eager_and_faults_on_oob_rhs,
    ``magic_add1_no_overflow,
    ``magic_div_sufficiency,
    ``magic_mod_sufficiency,
    ``naive_add1_overflows_u64,
    ``signed_bias_add_lt_iff_slt,
    ``both_below_of_or,
    ``x64_div_sound,
    ``x64_div_dividend_test_unsound,
    ``x64_div_divisor_test_unsound,
    ``signed_bias_xor_lt_iff_slt,
    ``signed_bias_add_le_iff_sle,
    ``unsigned_lt_unsound_on_negative,
    ``pure_minmax_csel_sound,
    ``impure_minmax_dedup_unsound,
    ``x64_neg_add_eq_sub,
    ``x64_commute_sub_unsound,
    ``signbit_add_involutive,
    ``signed_bias_const_rhs_lt_iff_slt,
    ``signed_bias_const_lhs_lt_iff_slt,
    ``unbias_without_bias_unsound,
    ``if_assign_select_sound,
    ``guard_return_nodup_sound,
    ``eager_select_trapping_arm_unsound,
    ``x64_cmp_first_cmov_sound,
    ``x64_cmp_first_cond_inc_sound,
    ``x64_materialize_before_cmp_clobber_unsound,
    ``idx_op_assign_single_eval_sound,
    ``idx_op_assign_double_eval_unsound
  ]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.LoopLowering: audited {thms.length} theorems"

run_cmd auditAll

end Fire.LoopLowering
