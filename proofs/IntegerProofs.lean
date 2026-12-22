import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Soundness of the integer reading of u64 proof queries (bootstrap/proof.fire,
-- smInts and smWords). Z3 reads one text twice: `bits` is the 64-bit meaning and
-- `ints` the integer meaning. The compiler trusts "unsat" from the integers.
--
-- `ints_eq_bits` says both readings agree on every term whose checked operations
-- fit where they are evaluated. `integer_proof_sound` turns an integer proof into
-- a 64-bit fact. `exact_add_needs_check` shows why the check is needed.
--
-- This is a model of the encoding, not of proof.fire's text or of Z3.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.IntegerProofs

abbrev W := BitVec 64
abbrev Env := Nat → W

def bind (v : W) (ρ : Env) : Env := fun | 0 => v | n + 1 => ρ n
def bindInt (v : Int) (ρ : Nat → Int) : Nat → Int := fun | 0 => v | n + 1 => ρ n

-- Bit operations that the integer reading leaves uninterpreted (`ap`).
inductive Op where
  | mul | shl | and | or | xor | shr
  deriving DecidableEq

mutual
inductive Term where
  | lit (v : W) | var (i : Nat)
  | add (a b : Term) | sub (a b : Term) | mul (a b : Term) | div (a b : Term) | mod (a b : Term)
  | wadd (a b : Term) | wsub (a b : Term)
  | lo (a : Term) (k : Nat) | shlk (a : Term) (k : Nat) | shrk (a : Term) (k : Nat)
  | ap (op : Op) (a b : Term) | ctz (a : Term)
  | ite (c : Cond) (a b : Term) | letE (a b : Term)
inductive Cond where
  | le (a b : Term) | lt (a b : Term) | eq (a b : Term)
  | not (c : Cond) | and (c d : Cond) | or (c d : Cond) | imp (c d : Cond)
end

def opBits : Op → W → W → W
  | .mul, a, b => a * b
  | .shl, a, b => a <<< b
  | .and, a, b => a &&& b
  | .or, a, b => a ||| b
  | .xor, a, b => a ^^^ b
  | .shr, a, b => a >>> b

def ctzBits (a : W) : Nat := ((List.range 64).find? (a.getLsbD ·)).getD 64

abbrev M : Int := 18446744073709551616
def inRange (x : Int) : Prop := 0 ≤ x ∧ x < M
instance (x : Int) : Decidable (inRange x) := inferInstanceAs (Decidable (_ ∧ _))
def clamp (x : Int) : Int := if inRange x then x else 0

-- The bounds smInts puts on each uninterpreted result `r`.
def opInts : Op → Int → Int → Int → Int
  | .mul, r, _, _ => clamp r
  | .shl, r, _, _ => clamp r
  | .and, r, a, b => if 0 ≤ r ∧ r ≤ a ∧ r ≤ b then r else 0
  | .or, r, a, b => if a ≤ r ∧ b ≤ r ∧ r ≤ a + b ∧ inRange r then r else if a ≤ b then b else a
  | .xor, r, a, b => if r ≤ a + b ∧ inRange r then r else 0
  | .shr, r, a, _ => if 0 ≤ r ∧ r ≤ a then r else 0

structure Ap where
  op : Op → Int → Int → Int
  ctz : Int → Int

mutual
def bits (ρ : Env) : Term → W
  | .lit v => v
  | .var i => ρ i
  | .add a b => bits ρ a + bits ρ b
  | .sub a b => bits ρ a - bits ρ b
  | .mul a b => bits ρ a * bits ρ b
  | .div a b => bits ρ a / bits ρ b
  | .mod a b => bits ρ a % bits ρ b
  | .wadd a b => bits ρ a + bits ρ b
  | .wsub a b => bits ρ a - bits ρ b
  | .lo a k => bits ρ a &&& BitVec.ofNat 64 (2 ^ k - 1)
  | .shlk a k => bits ρ a <<< k
  | .shrk a k => bits ρ a >>> k
  | .ap op a b => opBits op (bits ρ a) (bits ρ b)
  | .ctz a => BitVec.ofNat 64 (ctzBits (bits ρ a))
  | .ite c a b => bif holds ρ c then bits ρ a else bits ρ b
  | .letE a b => bits (bind (bits ρ a) ρ) b
def holds (ρ : Env) : Cond → Bool
  | .le a b => decide ((bits ρ a).toNat ≤ (bits ρ b).toNat)
  | .lt a b => decide ((bits ρ a).toNat < (bits ρ b).toNat)
  | .eq a b => decide (bits ρ a = bits ρ b)
  | .not c => !holds ρ c
  | .and c d => holds ρ c && holds ρ d
  | .or c d => holds ρ c || holds ρ d
  | .imp c d => !holds ρ c || holds ρ d
end

mutual
def ints (I : Ap) (ρ : Nat → Int) : Term → Int
  | .lit v => v.toNat
  | .var i => ρ i
  | .add a b => ints I ρ a + ints I ρ b
  | .sub a b => ints I ρ a - ints I ρ b
  | .mul a b => ints I ρ a * ints I ρ b
  | .div a b => ints I ρ a / ints I ρ b
  | .mod a b => ints I ρ a % ints I ρ b
  | .wadd a b => let x := ints I ρ a; let y := ints I ρ b; if x + y < M then x + y else x + y - M
  | .wsub a b => let x := ints I ρ a; let y := ints I ρ b; if y ≤ x then x - y else x - y + M
  | .lo a k => ints I ρ a % ((2 ^ k : Nat) : Int)
  | .shlk a k => ints I ρ a * ((2 ^ k : Nat) : Int) % M
  | .shrk a k => ints I ρ a / ((2 ^ k : Nat) : Int)
  | .ap op a b => let x := ints I ρ a; let y := ints I ρ b; opInts op (I.op op x y) x y
  | .ctz a => let x := ints I ρ a; let r := I.ctz x; if x = 0 then 64 else if 0 ≤ r ∧ r < 64 then r else 0
  | .ite c a b => bif holdsInt I ρ c then ints I ρ a else ints I ρ b
  | .letE a b => ints I (bindInt (ints I ρ a) ρ) b
def holdsInt (I : Ap) (ρ : Nat → Int) : Cond → Bool
  | .le a b => decide (ints I ρ a ≤ ints I ρ b)
  | .lt a b => decide (ints I ρ a < ints I ρ b)
  | .eq a b => decide (ints I ρ a = ints I ρ b)
  | .not c => !holdsInt I ρ c
  | .and c d => holdsInt I ρ c && holdsInt I ρ d
  | .or c d => holdsInt I ρ c || holdsInt I ρ d
  | .imp c d => !holdsInt I ρ c || holdsInt I ρ d
end

-- What smCheck has proved: each checked operation fits where it is evaluated.
-- Nothing is known about a branch that the guard does not select.
mutual
def Safe (ρ : Env) : Term → Prop
  | .lit _ | .var _ => True
  | .add a b => Safe ρ a ∧ Safe ρ b ∧ (bits ρ a).toNat + (bits ρ b).toNat < 2 ^ 64
  | .sub a b => Safe ρ a ∧ Safe ρ b ∧ (bits ρ b).toNat ≤ (bits ρ a).toNat
  | .mul a b => Safe ρ a ∧ Safe ρ b ∧ (bits ρ a).toNat * (bits ρ b).toNat < 2 ^ 64
  | .div a b | .mod a b => Safe ρ a ∧ Safe ρ b ∧ (bits ρ b).toNat ≠ 0
  | .wadd a b | .wsub a b | .ap _ a b => Safe ρ a ∧ Safe ρ b
  | .lo a k => Safe ρ a ∧ k < 64
  | .shlk a _ | .shrk a _ | .ctz a => Safe ρ a
  | .ite c a b => SafeC ρ c ∧ (holds ρ c = true → Safe ρ a) ∧ (holds ρ c = false → Safe ρ b)
  | .letE a b => Safe ρ a ∧ Safe (bind (bits ρ a) ρ) b
def SafeC (ρ : Env) : Cond → Prop
  | .le a b | .lt a b | .eq a b => Safe ρ a ∧ Safe ρ b
  | .not c => SafeC ρ c
  | .and c d | .imp c d => SafeC ρ c ∧ (holds ρ c = true → SafeC ρ d)
  | .or c d => SafeC ρ c ∧ (holds ρ c = false → SafeC ρ d)
end

theorem or_le_add : ∀ a b : Nat, a ||| b ≤ a + b := by
  intro a
  induction a using Nat.strongRecOn with
  | ind a ih =>
    intro b
    by_cases h : a = 0
    · subst h; simp
    · have half := ih (a / 2) (by omega) (b / 2)
      have d : (a ||| b) / 2 = a / 2 ||| b / 2 := Nat.or_div_two
      have m : (a ||| b) % 2 = 1 ↔ a % 2 = 1 ∨ b % 2 = 1 := Nat.or_mod_two_eq_one
      omega

theorem xor_le_add (a b : Nat) : a ^^^ b ≤ a + b := by
  induction a using Nat.strongRecOn generalizing b with
  | ind a ih =>
    by_cases h : a = 0
    · subst h; simp
    · have half := ih (a / 2) (by omega) (b / 2)
      have d : (a ^^^ b) / 2 = a / 2 ^^^ b / 2 := Nat.xor_div_two
      have m : (a ^^^ b) % 2 = 1 ↔ ¬(a % 2 = 1 ↔ b % 2 = 1) := Nat.xor_mod_two_eq_one
      omega

theorem ctz_bounds (a : W) : (a = 0 → ctzBits a = 64) ∧ (a ≠ 0 → ctzBits a < 64) := by
  constructor
  · intro h; subst h; decide
  · intro h
    unfold ctzBits
    cases e : (List.range 64).find? (a.getLsbD ·) with
    | some i => have := List.mem_of_find?_eq_some e; simpa using this
    | none =>
      exfalso; apply h
      apply BitVec.eq_of_getLsbD_eq
      intro i hi
      have := List.find?_eq_none.mp e i (by simpa using hi)
      simpa using this

-- The integer model that a 64-bit model induces: `ap` is the real operation.
def real : Ap where
  op := fun o x y => ((opBits o (BitVec.ofNat 64 x.toNat) (BitVec.ofNat 64 y.toNat)).toNat : Int)
  ctz := fun x => (ctzBits (BitVec.ofNat 64 x.toNat) : Int)

theorem nat_range (v : W) : inRange (v.toNat : Int) := by
  have := v.isLt; unfold inRange M; omega

theorem back (v : W) : BitVec.ofNat 64 ((v.toNat : Int)).toNat = v := by simp

theorem op_real (o : Op) (a b : W) :
    opInts o (real.op o a.toNat b.toNat) a.toNat b.toNat = ((opBits o a b).toNat : Int) := by
  have e : real.op o a.toNat b.toNat = ((opBits o a b).toNat : Int) := by simp [real]
  rw [e]
  have r := nat_range (opBits o a b)
  cases o
  · simp [opInts, clamp, r]
  · simp [opInts, clamp, r]
  · have h1 : (a &&& b).toNat ≤ a.toNat := by rw [BitVec.toNat_and]; exact Nat.and_le_left
    have h2 : (a &&& b).toNat ≤ b.toNat := by rw [BitVec.toNat_and]; exact Nat.and_le_right
    change (if _ then _ else _) = _; split
    · rfl
    · rename_i n; exact absurd ⟨by omega, by simp only [opBits]; omega, by simp only [opBits]; omega⟩ n
  · have h1 : a.toNat ≤ (a ||| b).toNat := by rw [BitVec.toNat_or]; exact Nat.left_le_or
    have h2 : b.toNat ≤ (a ||| b).toNat := by rw [BitVec.toNat_or]; exact Nat.right_le_or
    have h3 : (a ||| b).toNat ≤ a.toNat + b.toNat := by rw [BitVec.toNat_or]; exact or_le_add _ _
    change (if _ then _ else _) = _; split
    · rfl
    · rename_i n; exact absurd ⟨by simp only [opBits]; omega, by simp only [opBits]; omega, by simp only [opBits]; omega, r⟩ n
  · have h3 : (a ^^^ b).toNat ≤ a.toNat + b.toNat := by rw [BitVec.toNat_xor]; exact xor_le_add _ _
    change (if _ then _ else _) = _; split
    · rfl
    · rename_i n; exact absurd ⟨by simp only [opBits]; omega, r⟩ n
  · have h1 : (a >>> b).toNat ≤ a.toNat := by
      rw [BitVec.ushiftRight_eq', BitVec.toNat_ushiftRight, Nat.shiftRight_eq_div_pow]; exact Nat.div_le_self _ _
    change (if _ then _ else _) = _; split
    · rfl
    · rename_i n; exact absurd ⟨by omega, by simp only [opBits]; omega⟩ n

theorem ctz_real (a : W) :
    (let r := real.ctz a.toNat; if (a.toNat : Int) = 0 then 64 else if 0 ≤ r ∧ r < 64 then r else 0) =
      ((BitVec.ofNat 64 (ctzBits a)).toNat : Int) := by
  have e : real.ctz a.toNat = (ctzBits a : Int) := by simp [real]
  have h := ctz_bounds a
  have small : ctzBits a ≤ 64 := by
    by_cases z : a = 0
    · exact Nat.le_of_eq (h.1 z)
    · exact Nat.le_of_lt (h.2 z)
  rw [e, BitVec.toNat_ofNat, Nat.mod_eq_of_lt (by omega)]
  by_cases z : a = 0
  · rw [h.1 z]; simp [z]
  · have nz : a.toNat ≠ 0 := fun e => z (BitVec.eq_of_toNat_eq (by simpa using e))
    have lt := h.2 z
    show (if _ then _ else if _ then _ else _) = _
    split
    · omega
    · split <;> omega

def up (ρ : Env) : Nat → Int := fun i => ((ρ i).toNat : Int)

theorem up_bind (v : W) (ρ : Env) : up (bind v ρ) = bindInt v.toNat (up ρ) := by
  funext i; cases i <;> rfl

mutual
theorem ints_eq_bits (ρ : Env) : ∀ t : Term, Safe ρ t → ints real (up ρ) t = ((bits ρ t).toNat : Int)
  | .lit _, _ => rfl
  | .var _, _ => rfl
  | .add a b, ⟨ha, hb, fits⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb, BitVec.toNat_add]
    rw [Nat.mod_eq_of_lt fits]; omega
  | .sub a b, ⟨ha, hb, fits⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb]
    rw [BitVec.toNat_sub_of_le (BitVec.le_def.mpr fits)]; omega
  | .mul a b, ⟨ha, hb, fits⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb, BitVec.toNat_mul]
    rw [Nat.mod_eq_of_lt fits]; simp
  | .div a b, ⟨ha, hb, _⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb, BitVec.toNat_udiv]; simp
  | .mod a b, ⟨ha, hb, _⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb, BitVec.toNat_umod]; simp
  | .wadd a b, ⟨ha, hb⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb, BitVec.toNat_add]
    have := (bits ρ a).isLt; have := (bits ρ b).isLt
    unfold M; split <;> omega
  | .wsub a b, ⟨ha, hb⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb, BitVec.toNat_sub]
    have := (bits ρ a).isLt; have := (bits ρ b).isLt
    unfold M; split <;> omega
  | .lo a k, ⟨ha, hk⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, BitVec.toNat_and, BitVec.toNat_ofNat]
    have : 2 ^ k ≤ 2 ^ 64 := Nat.pow_le_pow_right (by decide) (by omega)
    have : 0 < 2 ^ k := Nat.two_pow_pos k
    rw [Nat.mod_eq_of_lt (by omega), Nat.and_two_pow_sub_one_eq_mod]; simp
  | .shlk a k, ha => by
    simp only [ints, bits, ints_eq_bits ρ a ha, BitVec.toNat_shiftLeft, Nat.shiftLeft_eq]
    simp [M]
  | .shrk a k, ha => by
    simp only [ints, bits, ints_eq_bits ρ a ha, BitVec.toNat_ushiftRight, Nat.shiftRight_eq_div_pow]
    simp
  | .ap o a b, ⟨ha, hb⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb]; exact op_real o _ _
  | .ctz a, ha => by
    simp only [ints, bits, ints_eq_bits ρ a ha]; exact ctz_real _
  | .ite c a b, ⟨hc, ha, hb⟩ => by
    simp only [ints, bits, holds_eq ρ c hc]
    cases h : holds ρ c
    · simpa using ints_eq_bits ρ b (hb h)
    · simpa using ints_eq_bits ρ a (ha h)
  | .letE a b, ⟨ha, hb⟩ => by
    simp only [ints, bits, ints_eq_bits ρ a ha, ← up_bind]
    exact ints_eq_bits _ b hb
theorem holds_eq (ρ : Env) : ∀ c : Cond, SafeC ρ c → holdsInt real (up ρ) c = holds ρ c
  | .le a b, ⟨ha, hb⟩ => by simp [holdsInt, holds, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb]
  | .lt a b, ⟨ha, hb⟩ => by simp [holdsInt, holds, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb]
  | .eq a b, ⟨ha, hb⟩ => by
    simp only [holdsInt, holds, ints_eq_bits ρ a ha, ints_eq_bits ρ b hb]
    congr 1; apply propext; constructor
    · intro h; exact BitVec.eq_of_toNat_eq (by omega)
    · intro h; rw [h]
  | .not c, hc => by simp [holdsInt, holds, holds_eq ρ c hc]
  | .and c d, ⟨hc, hd⟩ => by
    simp only [holdsInt, holds, holds_eq ρ c hc]
    cases h : holds ρ c <;> simp
    exact holds_eq ρ d (hd h)
  | .or c d, ⟨hc, hd⟩ => by
    simp only [holdsInt, holds, holds_eq ρ c hc]
    cases h : holds ρ c <;> simp
    exact holds_eq ρ d (hd h)
  | .imp c d, ⟨hc, hd⟩ => by
    simp only [holdsInt, holds, holds_eq ρ c hc]
    cases h : holds ρ c <;> simp
    exact holds_eq ρ d (hd h)
end

-- `facts → goal` proved over the integers, for every in-range input and every
-- choice of the uninterpreted operations, holds for 64-bit words.
theorem integer_proof_sound (facts goal : Cond)
    (proof : ∀ (I : Ap) (ρ : Nat → Int), (∀ i, inRange (ρ i)) →
      holdsInt I ρ facts = true → holdsInt I ρ goal = true)
    (ρ : Env) (hf : SafeC ρ facts) (hg : holds ρ facts = true → SafeC ρ goal)
    (h : holds ρ facts = true) : holds ρ goal = true := by
  rw [← holds_eq ρ goal (hg h)]
  exact proof real (up ρ) (fun i => nat_range (ρ i)) (by rw [holds_eq ρ facts hf]; exact h)

-- Obligations are proved over the integers too. Each one extends Safe.
theorem fits_add (ρ : Env) (a b : Term) (ha : Safe ρ a) (hb : Safe ρ b)
    (h : ints real (up ρ) a + ints real (up ρ) b < M) : Safe ρ (.add a b) := by
  rw [ints_eq_bits ρ a ha, ints_eq_bits ρ b hb] at h
  exact ⟨ha, hb, by unfold M at h; omega⟩
theorem fits_sub (ρ : Env) (a b : Term) (ha : Safe ρ a) (hb : Safe ρ b)
    (h : ints real (up ρ) b ≤ ints real (up ρ) a) : Safe ρ (.sub a b) := by
  rw [ints_eq_bits ρ a ha, ints_eq_bits ρ b hb] at h
  exact ⟨ha, hb, by omega⟩
theorem fits_mul (ρ : Env) (a b : Term) (ha : Safe ρ a) (hb : Safe ρ b)
    (h : ints real (up ρ) a * ints real (up ρ) b < M) : Safe ρ (.mul a b) := by
  rw [ints_eq_bits ρ a ha, ints_eq_bits ρ b hb] at h
  rw [← Int.natCast_mul] at h
  exact ⟨ha, hb, by unfold M at h; omega⟩

-- Counterexample: `a ≤ a + b` holds for all integers but not for all words, so
-- an exact `+` may be used only where it was proved to fit.
theorem exact_add_needs_check :
    let goal := Cond.le (.var 0) (.add (.var 0) (.var 1))
    (∀ (I : Ap) (ρ : Nat → Int), (∀ i, inRange (ρ i)) → holdsInt I ρ goal = true) ∧
    ∃ ρ : Env, holds ρ goal = false := by
  refine ⟨fun I ρ h => ?_, fun _ => 18446744073709551615#64, by decide⟩
  have := (h 1).1
  show decide (ρ 0 ≤ ρ 0 + ρ 1) = true
  exact decide_eq_true (by omega)

-- Counterexample: 1 &&& 3 is 1, but an arbitrary `ap` can make it 0. So integer
-- "sat" is no witness once `ap` occurs, and the compiler asks the words again.
theorem ap_sat_is_spurious :
    let c := Cond.eq (.ap .and (.lit 1) (.lit 3)) (.lit 0)
    (∃ (I : Ap) (ρ : Nat → Int), holdsInt I ρ c = true) ∧ ∀ ρ : Env, holds ρ c = false := by
  refine ⟨⟨⟨fun _ _ _ => 0, fun _ => 0⟩, fun _ => 0, by decide⟩, fun ρ => ?_⟩
  simp [holds, bits, opBits]

end Fire.IntegerProofs

open Lean Elab Command in
run_cmd do
  let allowed := [``propext, ``Classical.choice, ``Quot.sound]
  for name in [``Fire.IntegerProofs.ints_eq_bits, ``Fire.IntegerProofs.holds_eq,
      ``Fire.IntegerProofs.integer_proof_sound, ``Fire.IntegerProofs.fits_add,
      ``Fire.IntegerProofs.fits_sub, ``Fire.IntegerProofs.fits_mul,
      ``Fire.IntegerProofs.exact_add_needs_check, ``Fire.IntegerProofs.ap_sat_is_spurious] do
    for ax in ← Lean.collectAxioms name do
      unless allowed.contains ax do throwError "{name} depends on {ax}"
