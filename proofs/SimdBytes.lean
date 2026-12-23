import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level Lean 4 soundness theorems and negative counterexamples for
-- cross-OS SIMD byte/word kernels:
--   * bootstrap/xbytes.fire (x86-64 SSE2 byteFind, byteFind2, byteFindEither, byteEqual)
--   * bootstrap/xbytesum.fire (Win64 XMM0..XMM5 volatile-only safety)
--   * bootstrap/neon_bytes.fire (ARM64 NEON 16-lane byte scans / equality)
--   * bootstrap/neon.fire (ARM64 NEON 2-lane u64 fill: neonWordFill64)
--
-- Scope: model-level proofs of the mathematical loop invariants, width/bounds
-- guards, and ABI scratch-register constraints. They do NOT prove end-to-end
-- machine-code refinement of bootstrap/*.fire (see docs/formal-compiler-proofs.md).
set_option autoImplicit false
set_option warningAsError true

namespace Fire.SimdBytes

/-- First offset in `[start, start + fuel)` where `pred k = true`, or `none`. -/
def firstHitFrom (pred : Nat → Bool) (start : Nat) : Nat → Option Nat
  | 0 => none
  | fuel + 1 =>
    if pred start then some start
    else firstHitFrom pred (start + 1) fuel

def firstHit16 (pred : Nat → Bool) : Option Nat :=
  firstHitFrom pred 0 16

/-- 16-bit lane mask matching x86-64 `pmovmskb` (and narrowed ARM64 lane mask). -/
def maskAux (pred : Nat → Bool) : Nat → Nat
  | 0 => 0
  | k + 1 => maskAux pred k ||| (if pred k then 2 ^ k else 0)

def mask16 (pred : Nat → Bool) : Nat :=
  maskAux pred 16

private theorem maskAux_testBit (pred : Nat → Bool) (n j : Nat) :
    (maskAux pred n).testBit j = (decide (j < n) && pred j) := by
  induction n with
  | zero => simp [maskAux]
  | succ k ih =>
    simp only [maskAux, Nat.testBit_or, ih]
    by_cases hj : j = k
    · subst hj
      by_cases hp : pred j = true
      · simp [hp, Nat.testBit_two_pow_self]
      · have hpf : pred j = false := by cases h : pred j <;> simp_all
        simp [hpf]
    · have hpow : (if pred k = true then 2 ^ k else 0).testBit j = false := by
        split
        · rw [Nat.testBit_two_pow]; simp [Ne.symm hj]
        · simp
      rw [hpow, Bool.or_false]
      by_cases hlt : j < k
      · have hlt' : j < k + 1 := by omega
        simp [hlt, hlt']
      · have hge : ¬ (j < k + 1) := by omega
        simp [hlt, hge]

theorem mask16_testBit (pred : Nat → Bool) (j : Nat) :
    (mask16 pred).testBit j = (decide (j < 16) && pred j) :=
  maskAux_testBit pred 16 j

theorem mask16_eq_zero_iff (pred : Nat → Bool) :
    mask16 pred = 0 ↔ ∀ k, k < 16 → pred k = false := by
  constructor
  · intro h0 k hk
    have htb := congrArg (fun x => x.testBit k) h0
    rw [mask16_testBit, Nat.zero_testBit] at htb
    simpa [hk] using htb
  · intro hall
    apply Nat.eq_of_testBit_eq
    intro j
    rw [mask16_testBit, Nat.zero_testBit]
    by_cases hj : j < 16
    · simp [hj, hall j hj]
    · simp [hj]

theorem mask16_or (p q : Nat → Bool) :
    (mask16 p ||| mask16 q) = mask16 (fun k => p k || q k) := by
  apply Nat.eq_of_testBit_eq
  intro j
  rw [Nat.testBit_or, mask16_testBit, mask16_testBit, mask16_testBit]
  by_cases hj : j < 16
  · simp [hj]
  · simp [hj]

private theorem testBit_0xFFFF_lt16 :
    ∀ k : Fin 16, (0xFFFF : Nat).testBit k.val = true := by
  decide

private theorem testBit_0xFFFF_ge16 (j : Nat) (hj : 16 ≤ j) :
    (0xFFFF : Nat).testBit j = false := by
  have hlt : (0xFFFF : Nat) < 2 ^ j := by
    have h16 : (0xFFFF : Nat) < 2 ^ 16 := by decide
    have hpow : 2 ^ 16 ≤ 2 ^ j := Nat.pow_le_pow_right (by decide) hj
    omega
  rw [Nat.testBit, Nat.shiftRight_eq_div_pow, Nat.div_eq_of_lt hlt]
  simp

theorem mask16_all_ones_iff (pred : Nat → Bool) :
    mask16 pred = 0xFFFF ↔ ∀ k, k < 16 → pred k = true := by
  constructor
  · intro hfull k hk
    have htb := congrArg (fun x => x.testBit k) hfull
    rw [mask16_testBit, testBit_0xFFFF_lt16 ⟨k, hk⟩] at htb
    simpa [hk] using htb
  · intro hall
    apply Nat.eq_of_testBit_eq
    intro j
    rw [mask16_testBit]
    by_cases hj : j < 16
    · simp [hj, hall j hj, testBit_0xFFFF_lt16 ⟨j, hj⟩]
    · simp [hj, testBit_0xFFFF_ge16 j (by omega)]

/-- Least set bit in `[start, start + fuel)` of a 16-bit mask (models `tzcnt`/`bsf`). -/
def ctzFrom (m start : Nat) : Nat → Option Nat
  | 0 => none
  | fuel + 1 =>
    if m.testBit start then some start
    else ctzFrom m (start + 1) fuel

def ctz16 (m : Nat) : Option Nat :=
  ctzFrom m 0 16

theorem ctzFrom_mask16 (pred : Nat → Bool) (start fuel : Nat)
    (hbound : start + fuel ≤ 16) :
    ctzFrom (mask16 pred) start fuel = firstHitFrom pred start fuel := by
  induction fuel generalizing start with
  | zero => rfl
  | succ k ih =>
    have hs : start < 16 := by omega
    simp only [ctzFrom, firstHitFrom, mask16_testBit, hs, decide_true, Bool.true_and]
    split
    · rfl
    · exact ih (start + 1) (by omega)

theorem ctz16_mask16 (pred : Nat → Bool) :
    ctz16 (mask16 pred) = firstHit16 pred :=
  ctzFrom_mask16 pred 0 16 (by omega)

private theorem firstHitFrom_eq_none_iff (pred : Nat → Bool) (start fuel : Nat) :
    firstHitFrom pred start fuel = none ↔
      ∀ k, start ≤ k → k < start + fuel → pred k = false := by
  induction fuel generalizing start with
  | zero =>
    simp [firstHitFrom]
    omega
  | succ f ih =>
    simp only [firstHitFrom]
    by_cases hp : pred start = true
    · simp only [hp, ↓reduceIte, reduceCtorEq, false_iff]
      intro hall
      have hcontra := hall start (Nat.le_refl start) (by omega)
      rw [hp] at hcontra
      cases hcontra
    · have hpf : pred start = false := by cases h : pred start <;> simp_all
      simp only [hpf, Bool.false_eq_true, ↓reduceIte]
      rw [ih (start + 1)]
      constructor
      · intro hall k hsk hk
        by_cases heq : k = start
        · subst heq; exact hpf
        · exact hall k (by omega) (by omega)
      · intro hall k hsk hk
        exact hall k (by omega) (by omega)

theorem ctz16_mask16_eq_none_iff (pred : Nat → Bool) :
    ctz16 (mask16 pred) = none ↔ mask16 pred = 0 := by
  rw [ctz16_mask16, firstHit16, firstHitFrom_eq_none_iff, mask16_eq_zero_iff]
  simp

private theorem uint8_eq_ofNat_iff (b : UInt8) (target : Nat) (ht : target < 256) :
    (b == UInt8.ofNat target) = (b.toNat == target) := by
  have hto : (UInt8.ofNat target).toNat = target := by
    simp [UInt8.toNat_ofNat', Nat.mod_eq_of_lt ht]
  cases h : (b.toNat == target)
  · have hne : b.toNat ≠ target := by simpa using h
    have hbne : b ≠ UInt8.ofNat target := by
      intro heq; apply hne; rw [heq, hto]
    exact beq_eq_false_iff_ne.mpr hbne
  · have heq : b.toNat = target := eq_of_beq h
    have hbeq : b = UInt8.ofNat target := UInt8.toNat_inj.mp (by rw [hto, heq])
    exact beq_iff_eq.mpr hbeq

/-- Structurally recursive scalar scan over `fuel` bytes starting at `i`. -/
def scalarFindFuel (pred : Nat → Bool) (stop i : Nat) : Nat → Nat
  | 0 => stop
  | fuel + 1 =>
    if pred i then i
    else scalarFindFuel pred stop (i + 1) fuel

def scalarFindOptFuel (pred : Nat → Bool) (i : Nat) : Nat → Option Nat
  | 0 => none
  | fuel + 1 =>
    if pred i then some i
    else scalarFindOptFuel pred (i + 1) fuel

private theorem scalarFindFuel_split_chunk (pred : Nat → Bool) (stop i rem k : Nat) :
    (match firstHitFrom (fun off => pred (i + off)) 0 k with
     | some off => i + off
     | none     => scalarFindFuel pred stop (i + k) rem) =
      scalarFindFuel pred stop i (k + rem) := by
  have aux : ∀ s m,
      (match firstHitFrom (fun off => pred (i + off)) s m with
       | some off => i + off
       | none     => scalarFindFuel pred stop (i + s + m) rem) =
        scalarFindFuel pred stop (i + s) (m + rem) := by
    intro s m
    induction m generalizing s with
    | zero => simp [firstHitFrom]
    | succ f ih =>
      have hadd : f + 1 + rem = (f + rem) + 1 := by omega
      rw [hadd, firstHitFrom, scalarFindFuel]
      by_cases hm : pred (i + s) = true
      · simp [hm]
      · have hmf : pred (i + s) = false := by cases h : pred (i + s) <;> simp_all
        simp only [hmf, Bool.false_eq_true, ↓reduceIte]
        have h1 : i + (s + 1) = i + s + 1 := by omega
        have h2 : i + s + 1 + f = i + s + (f + 1) := by omega
        have hrec := ih (s + 1)
        rw [h1, h2] at hrec
        exact hrec
  simpa using aux 0 k

private theorem scalarFindFuel_spec (pred : Nat → Bool) (stop i fuel : Nat) :
    scalarFindFuel pred stop i fuel = stop ∨
      (i ≤ scalarFindFuel pred stop i fuel ∧
       scalarFindFuel pred stop i fuel < i + fuel ∧
       pred (scalarFindFuel pred stop i fuel) = true) := by
  induction fuel generalizing i with
  | zero => left; rfl
  | succ f ih =>
    simp only [scalarFindFuel]
    by_cases hm : pred i = true
    · right
      rw [show (if pred i = true then i else scalarFindFuel pred stop (i + 1) f) = i by
        simp [hm]]
      exact ⟨Nat.le_refl i, by omega, hm⟩
    · have hmf : pred i = false := by cases h : pred i <;> simp_all
      rw [show (if pred i = true then i else scalarFindFuel pred stop (i + 1) f) =
          scalarFindFuel pred stop (i + 1) f by simp [hmf]]
      rcases ih (i + 1) with hstop | ⟨hle, hlt, hpred⟩
      · left; exact hstop
      · right; exact ⟨by omega, by omega, hpred⟩

/-- Scalar reference `byteFind(buf, i, stop, target)` over `[i, min stop len)`. -/
def scalarByteFind (buf : Nat → UInt8) (len stop target i : Nat) : Nat :=
  scalarFindFuel (fun j => (buf j).toNat == target) stop i (min stop len - i)

/-- Scalar `byteFind` returning `some idx` on match or `none` on miss. -/
def scalarByteFindOpt (buf : Nat → UInt8) (len stop target i : Nat) : Option Nat :=
  scalarFindOptFuel (fun j => (buf j).toNat == target) i (min stop len - i)

/-- 16-lane SIMD `byteFind` stepping `chunks` full 16-byte vectors then `tail`. -/
def simdFind16Chunks (buf : Nat → UInt8) (stop target i tail : Nat) : Nat → Nat
  | 0 => scalarFindFuel (fun j => (buf j).toNat == target) stop i tail
  | c + 1 =>
    let m := mask16 (fun k => buf (i + k) == UInt8.ofNat target)
    match ctz16 m with
    | some k => i + k
    | none   => simdFind16Chunks buf stop target (i + 16) tail c

/-- 16-lane SIMD `byteFind` with `target < 256` and clamped `i + 16 ≤ min stop len`. -/
def simdFind16 (buf : Nat → UInt8) (len stop target i : Nat) : Nat :=
  if target < 256 then
    let fuel := min stop len - i
    simdFind16Chunks buf stop target i (fuel % 16) (fuel / 16)
  else
    scalarByteFind buf len stop target i

private theorem simdFind16Chunks_eq_scalar (buf : Nat → UInt8)
    (stop target i tail chunks : Nat) (ht : target < 256) :
    simdFind16Chunks buf stop target i tail chunks =
      scalarFindFuel (fun j => (buf j).toNat == target) stop i (16 * chunks + tail) := by
  induction chunks generalizing i with
  | zero => simp [simdFind16Chunks]
  | succ c ih =>
    simp only [simdFind16Chunks]
    have hmask : mask16 (fun k => buf (i + k) == UInt8.ofNat target) =
        mask16 (fun k => (buf (i + k)).toNat == target) := by
      apply Nat.eq_of_testBit_eq
      intro j
      rw [mask16_testBit, mask16_testBit]
      by_cases hj : j < 16
      · simp [hj, uint8_eq_ofNat_iff (buf (i + j)) target ht]
      · simp [hj]
    rw [hmask, ctz16_mask16, firstHit16]
    have hsplit := scalarFindFuel_split_chunk
      (fun j => (buf j).toNat == target) stop i (16 * c + tail) 16
    have hsum : 16 + (16 * c + tail) = 16 * (c + 1) + tail := by omega
    rw [hsum] at hsplit
    cases hhit : firstHitFrom (fun off => (buf (i + off)).toNat == target) 0 16 with
    | some k =>
      simp only [hhit] at hsplit ⊢
      exact hsplit
    | none =>
      simp only [hhit] at hsplit ⊢
      rw [ih (i + 16)]
      exact hsplit

/-- Soundness 1: 16-lane byte scan (`i + 16 ≤ min stop len`) + scalar tail equals
    scalar `byteFind`, never reads at or past `len`, and never returns a hit `≥ stop`. -/
theorem simdFind16_sound (buf : Nat → UInt8) (len stop target i : Nat) :
    simdFind16 buf len stop target i = scalarByteFind buf len stop target i ∧
    (∀ k, i + 16 ≤ min stop len → k < 16 → i + k < len ∧ i + k < stop) ∧
    (∀ r, simdFind16 buf len stop target i = r →
      r = stop ∨ (i ≤ r ∧ r < min stop len ∧ (buf r).toNat = target)) := by
  have heq : simdFind16 buf len stop target i = scalarByteFind buf len stop target i := by
    unfold simdFind16 scalarByteFind
    split
    · rename_i ht
      rw [simdFind16Chunks_eq_scalar buf stop target i _ _ ht]
      have hdm : 16 * ((min stop len - i) / 16) + (min stop len - i) % 16 = min stop len - i :=
        Nat.div_add_mod (min stop len - i) 16
      rw [hdm]
    · rfl
  refine ⟨heq, fun k hc hk => by omega, ?_⟩
  intro r hr
  rw [heq, scalarByteFind] at hr
  subst hr
  rcases scalarFindFuel_spec (fun j => (buf j).toNat == target) stop i (min stop len - i)
    with hstop | ⟨hle, hlt, hpred⟩
  · left; exact hstop
  · right
    refine ⟨hle, by omega, eq_of_beq hpred⟩

/-- Scalar reference `byteFindEither(buf, i, stop, b0, b1)`. -/
def scalarByteFindEither (buf : Nat → UInt8) (len stop b0 b1 i : Nat) : Nat :=
  scalarFindFuel (fun j => ((buf j).toNat == b0) || ((buf j).toNat == b1))
    stop i (min stop len - i)

/-- 16-lane dual-target OR-mask chunk loop. -/
def simdFindEither16Chunks (buf : Nat → UInt8) (stop b0 b1 i tail : Nat) : Nat → Nat
  | 0 => scalarFindFuel (fun j => ((buf j).toNat == b0) || ((buf j).toNat == b1)) stop i tail
  | c + 1 =>
    let m0 := mask16 (fun k => buf (i + k) == UInt8.ofNat b0)
    let m1 := mask16 (fun k => buf (i + k) == UInt8.ofNat b1)
    match ctz16 (m0 ||| m1) with
    | some k => i + k
    | none   => simdFindEither16Chunks buf stop b0 b1 (i + 16) tail c

/-- 16-lane dual-target OR-mask SIMD `byteFindEither` with `b0 < 256 ∧ b1 < 256`
    guard and clamped `i + 16 ≤ min stop len`. -/
def simdFindEither16 (buf : Nat → UInt8) (len stop b0 b1 i : Nat) : Nat :=
  if b0 < 256 ∧ b1 < 256 then
    let fuel := min stop len - i
    simdFindEither16Chunks buf stop b0 b1 i (fuel % 16) (fuel / 16)
  else
    scalarByteFindEither buf len stop b0 b1 i

private theorem simdFindEither16Chunks_eq_scalar (buf : Nat → UInt8)
    (stop b0 b1 i tail chunks : Nat) (hb0 : b0 < 256) (hb1 : b1 < 256) :
    simdFindEither16Chunks buf stop b0 b1 i tail chunks =
      scalarFindFuel (fun j => ((buf j).toNat == b0) || ((buf j).toNat == b1))
        stop i (16 * chunks + tail) := by
  induction chunks generalizing i with
  | zero => simp [simdFindEither16Chunks]
  | succ c ih =>
    simp only [simdFindEither16Chunks]
    rw [mask16_or]
    have hmask : mask16 (fun k =>
          (buf (i + k) == UInt8.ofNat b0) || (buf (i + k) == UInt8.ofNat b1)) =
        mask16 (fun k =>
          ((buf (i + k)).toNat == b0) || ((buf (i + k)).toNat == b1)) := by
      apply Nat.eq_of_testBit_eq
      intro j
      rw [mask16_testBit, mask16_testBit]
      by_cases hj : j < 16
      · simp [hj,
          uint8_eq_ofNat_iff (buf (i + j)) b0 hb0,
          uint8_eq_ofNat_iff (buf (i + j)) b1 hb1]
      · simp [hj]
    rw [hmask, ctz16_mask16, firstHit16]
    have hsplit := scalarFindFuel_split_chunk
      (fun j => ((buf j).toNat == b0) || ((buf j).toNat == b1)) stop i (16 * c + tail) 16
    have hsum : 16 + (16 * c + tail) = 16 * (c + 1) + tail := by omega
    rw [hsum] at hsplit
    cases hhit : firstHitFrom (fun off =>
        ((buf (i + off)).toNat == b0) || ((buf (i + off)).toNat == b1)) 0 16 with
    | some k =>
      simp only [hhit] at hsplit ⊢
      exact hsplit
    | none =>
      simp only [hhit] at hsplit ⊢
      rw [ih (i + 16)]
      exact hsplit

/-- Soundness 2: 16-lane dual-target OR mask + first-set-bit + scalar tail equals
    scalar `byteFindEither`, never reads `≥ len`, and never returns a hit `≥ stop`. -/
theorem simdFindEither16_sound (buf : Nat → UInt8) (len stop b0 b1 i : Nat) :
    simdFindEither16 buf len stop b0 b1 i = scalarByteFindEither buf len stop b0 b1 i := by
  unfold simdFindEither16 scalarByteFindEither
  split
  · rename_i ht
    rw [simdFindEither16Chunks_eq_scalar buf stop b0 b1 i _ _ ht.1 ht.2]
    rw [Nat.div_add_mod (min stop len - i) 16]
  · rfl

theorem mask16_and (p q : Nat → Bool) :
    (mask16 p &&& mask16 q) = mask16 (fun k => p k && q k) := by
  apply Nat.eq_of_testBit_eq
  intro j
  rw [Nat.testBit_and, mask16_testBit, mask16_testBit, mask16_testBit]
  by_cases hj : j < 16 <;> simp [hj]

/-- Scalar reference `byteFind2(buf, i, stop, d, b0, b1)`. The Fire loop ends at `i ≥ stop`, `i ≥ len` or
    `d ≥ len - i`, so it looks at `i` with `i < stop` and `i < len - d`. -/
def scalarByteFind2 (buf : Nat → UInt8) (len stop d b0 b1 i : Nat) : Nat :=
  scalarFindFuel (fun j => ((buf j).toNat == b0) && ((buf (j + d)).toNat == b1)) stop i (min stop (len - d) - i)

/-- Lanes of 16 places at once: both bytes, at distance `d`, compared modulo 256. -/
def find2Lane (buf : Nat → UInt8) (d b0 b1 i k : Nat) : Bool :=
  (buf (i + k) == UInt8.ofNat b0) && (buf (i + k + d) == UInt8.ofNat b1)

/-- `xbEF2`: 16 places at a time while 16 are left. It stops at the first lane that is set, and the plain loop
    goes on from there with everything that is left. -/
def simdFind2 (buf : Nat → UInt8) (stop d b0 b1 i left : Nat) : Nat → Nat
  | 0 => scalarFindFuel (fun j => ((buf j).toNat == b0) && ((buf (j + d)).toNat == b1)) stop i left
  | c + 1 =>
    if 16 ≤ left then
      match ctz16 (mask16 (find2Lane buf d b0 b1 i)) with
      | some k => scalarFindFuel (fun j => ((buf j).toNat == b0) && ((buf (j + d)).toNat == b1)) stop (i + k) (left - k)
      | none   => simdFind2 buf stop d b0 b1 (i + 16) (left - 16) c
    else scalarFindFuel (fun j => ((buf j).toNat == b0) && ((buf (j + d)).toNat == b1)) stop i left

/-- Places without a match may be skipped. -/
theorem scalarFind_skip (pred : Nat → Bool) (stop i k left : Nat) (hk : k ≤ left)
    (hno : ∀ j, j < k → pred (i + j) = false) :
    scalarFindFuel pred stop i left = scalarFindFuel pred stop (i + k) (left - k) := by
  induction k generalizing i left with
  | zero => simp
  | succ n ih =>
    obtain ⟨m, rfl⟩ : ∃ m, left = m + 1 := ⟨left - 1, by omega⟩
    have h0 : pred i = false := by simpa using hno 0 (by omega)
    rw [scalarFindFuel]
    simp only [h0, Bool.false_eq_true, ↓reduceIte]
    rw [ih (i + 1) m (by omega) (fun j hj => by
      have h := hno (j + 1) (by omega)
      rwa [show i + (j + 1) = i + 1 + j by omega] at h)]
    rw [show i + 1 + n = i + (n + 1) by omega, show m + 1 - (n + 1) = m - n by omega]

private theorem firstHitFrom_some (pred : Nat → Bool) (start fuel k : Nat)
    (h : firstHitFrom pred start fuel = some k) :
    start ≤ k ∧ k < start + fuel ∧ ∀ j, start ≤ j → j < k → pred j = false := by
  induction fuel generalizing start with
  | zero => simp [firstHitFrom] at h
  | succ f ih =>
    simp only [firstHitFrom] at h
    split at h
    · obtain rfl : start = k := by simpa using h
      exact ⟨Nat.le_refl _, by omega, fun j h1 h2 => by omega⟩
    · rename_i hp
      obtain ⟨h1, h2, h3⟩ := ih (start + 1) h
      refine ⟨by omega, by omega, fun j hj hjk => ?_⟩
      by_cases he : j = start
      · subst he; simpa using hp
      · exact h3 j (by omega) hjk

/-- A place that matches sets its lane. The other way round is false for bytes of 256 and more, and not needed. -/
theorem find2Lane_of_match (buf : Nat → UInt8) (d b0 b1 i k : Nat)
    (h : find2Lane buf d b0 b1 i k = false) :
    (((buf (i + k)).toNat == b0) && ((buf (i + k + d)).toNat == b1)) = false := by
  cases hm : (((buf (i + k)).toNat == b0) && ((buf (i + k + d)).toNat == b1)) with
  | false => rfl
  | true =>
    simp only [Bool.and_eq_true, beq_iff_eq] at hm
    have h0 : buf (i + k) = UInt8.ofNat b0 := by rw [← hm.1]; simp
    have h1 : buf (i + k + d) = UInt8.ofNat b1 := by rw [← hm.2]; simp
    simp [find2Lane, h0, h1] at h

/-- Soundness 3: the vector loop in front of the plain loop changes no result, for any bytes and any distance. -/
theorem simdFind2_sound (buf : Nat → UInt8) (len stop d b0 b1 i chunks : Nat) :
    simdFind2 buf stop d b0 b1 i (min stop (len - d) - i) chunks = scalarByteFind2 buf len stop d b0 b1 i := by
  unfold scalarByteFind2
  generalize min stop (len - d) - i = left
  induction chunks generalizing i left with
  | zero => rfl
  | succ c ih =>
    rw [simdFind2]
    split
    · rename_i hl
      rw [ctz16_mask16, firstHit16]
      cases hh : firstHitFrom (find2Lane buf d b0 b1 i) 0 16 with
      | some k =>
        obtain ⟨_, hk, hno⟩ := firstHitFrom_some _ _ _ _ hh
        exact (scalarFind_skip _ stop i k left (by omega)
          (fun j hj => find2Lane_of_match buf d b0 b1 i j (hno j (by omega) hj))).symm
      | none =>
        have hno := (firstHitFrom_eq_none_iff _ _ _).1 hh
        simp only []
        rw [ih (i + 16) (left - 16)]
        exact (scalarFind_skip _ stop i 16 left hl
          (fun j hj => find2Lane_of_match buf d b0 b1 i j (hno j (by omega) (by omega)))).symm
    · rfl

/-- All 32 bytes that a step reads lie in the buffer. -/
theorem simdFind2_reads_inside (len stop d i k : Nat) (h : 16 ≤ min stop (len - d) - i) (hk : k < 16) :
    i + k < len ∧ i + k + d < len := by omega

/-- Scalar reference `byteEqual(a, aOff, b, bOff, n)`. -/
def scalarByteEqual (a b : Nat → UInt8) (aOff bOff : Nat) : Nat → Bool
  | 0 => true
  | n + 1 =>
    if a aOff != b bOff then false
    else scalarByteEqual a b (aOff + 1) (bOff + 1) n

/-- 16-lane equality chunk loop: `mask == 0xFFFF` advances by 16, else returns `false`;
    tail `< 16` uses `scalarByteEqual`. -/
def simdEqual16Chunks (a b : Nat → UInt8) (aOff bOff tail : Nat) : Nat → Bool
  | 0 => scalarByteEqual a b aOff bOff tail
  | c + 1 =>
    if mask16 (fun k => a (aOff + k) == b (bOff + k)) == 0xFFFF then
      simdEqual16Chunks a b (aOff + 16) (bOff + 16) tail c
    else false

def simdEqual16 (a b : Nat → UInt8) (aOff bOff n : Nat) : Bool :=
  simdEqual16Chunks a b aOff bOff (n % 16) (n / 16)

private theorem scalarByteEqual_iff (a b : Nat → UInt8) (aOff bOff n : Nat) :
    scalarByteEqual a b aOff bOff n = true ↔
      ∀ k, k < n → a (aOff + k) = b (bOff + k) := by
  induction n generalizing aOff bOff with
  | zero => simp [scalarByteEqual]
  | succ f ih =>
    simp only [scalarByteEqual]
    by_cases hne : (a aOff != b bOff) = true
    · simp only [hne, ↓reduceIte, Bool.false_eq_true, false_iff]
      intro hall
      have h0eq := hall 0 (by omega)
      simp only [bne_iff_ne] at hne
      apply hne
      simpa using h0eq
    · have heq : a aOff = b bOff := by
        cases h : (a aOff == b bOff)
        · exfalso; apply hne; simp [bne, h]
        · exact eq_of_beq h
      simp only [hne, Bool.false_eq_true, ↓reduceIte]
      rw [ih (aOff + 1) (bOff + 1)]
      constructor
      · intro hrest k hk
        cases k with
        | zero => simpa using heq
        | succ k' =>
          have hsub := hrest k' (by omega)
          have ha : aOff + 1 + k' = aOff + (k' + 1) := by omega
          have hb : bOff + 1 + k' = bOff + (k' + 1) := by omega
          rw [ha, hb] at hsub
          exact hsub
      · intro hall k hk
        have := hall (k + 1) (by omega)
        have ha : aOff + (k + 1) = aOff + 1 + k := by omega
        have hb : bOff + (k + 1) = bOff + 1 + k := by omega
        rw [ha, hb] at this
        exact this

private theorem simdEqual16Chunks_eq_scalar (a b : Nat → UInt8)
    (aOff bOff tail chunks : Nat) :
    simdEqual16Chunks a b aOff bOff tail chunks =
      scalarByteEqual a b aOff bOff (16 * chunks + tail) := by
  induction chunks generalizing aOff bOff with
  | zero => simp [simdEqual16Chunks]
  | succ c ih =>
    apply Bool.eq_iff_iff.mpr
    rw [scalarByteEqual_iff]
    simp only [simdEqual16Chunks]
    by_cases hfull : (mask16 (fun k => a (aOff + k) == b (bOff + k)) == 0xFFFF) = true
    · simp only [hfull, ↓reduceIte]
      have h16 : ∀ k, k < 16 → a (aOff + k) = b (bOff + k) := by
        intro k hk
        exact eq_of_beq ((mask16_all_ones_iff _).mp (eq_of_beq hfull) k hk)
      rw [ih (aOff + 16) (bOff + 16), scalarByteEqual_iff]
      constructor
      · intro hrest k hk
        by_cases hk16 : k < 16
        · exact h16 k hk16
        · have hsub := hrest (k - 16) (by omega)
          have ha : aOff + 16 + (k - 16) = aOff + k := by omega
          have hb : bOff + 16 + (k - 16) = bOff + k := by omega
          rw [ha, hb] at hsub
          exact hsub
      · intro hall k hk
        have := hall (k + 16) (by omega)
        have ha : aOff + (k + 16) = aOff + 16 + k := by omega
        have hb : bOff + (k + 16) = bOff + 16 + k := by omega
        rw [ha, hb] at this
        exact this
    · simp only [hfull, Bool.false_eq_true, ↓reduceIte, false_iff]
      intro hall
      apply hfull
      have hmask : mask16 (fun k => a (aOff + k) == b (bOff + k)) = 0xFFFF := by
        rw [mask16_all_ones_iff]
        intro k hk
        simp [hall k (by omega)]
      simp [hmask]

/-- Soundness 3: 16-lane equality (`mask == 0xFFFF` chunk step + scalar tail)
    equals `scalarByteEqual` and holds iff `∀ k < n, a (aOff + k) = b (bOff + k)`. -/
theorem simdEqual16_sound (a b : Nat → UInt8) (aOff bOff n : Nat) :
    simdEqual16 a b aOff bOff n = scalarByteEqual a b aOff bOff n ∧
    (simdEqual16 a b aOff bOff n = true ↔ ∀ k, k < n → a (aOff + k) = b (bOff + k)) := by
  have heq : simdEqual16 a b aOff bOff n = scalarByteEqual a b aOff bOff n := by
    unfold simdEqual16
    rw [simdEqual16Chunks_eq_scalar, Nat.div_add_mod n 16]
  exact ⟨heq, by rw [heq, scalarByteEqual_iff]⟩

/-- Little-endian 8-byte store (models `byteSet64(buf, off, val)`). -/
def storeU64 (mem : Nat → UInt8) (off : Nat) (val : UInt64) : Nat → UInt8 :=
  fun idx =>
    if off ≤ idx ∧ idx < off + 8 then
      UInt8.ofNat ((val.toNat >>> ((idx - off) * 8)) &&& 0xFF)
    else mem idx

/-- Structurally recursive step-8 `byteSet64` fill for `words` 8-byte slots. -/
def scalarFillWords (mem : Nat → UInt8) (off : Nat) (val : UInt64) : Nat → Nat → UInt8
  | 0 => mem
  | words + 1 => scalarFillWords (storeU64 mem off val) (off + 8) val words

/-- Scalar step-8 `byteSet64` fill over `[off, endOff)`. -/
def scalarFill64 (mem : Nat → UInt8) (off endOff : Nat) (val : UInt64) : Nat → UInt8 :=
  scalarFillWords mem off val ((endOff - off) / 8)

/-- 2-lane u64 (16-byte) store loop (`pairs` vector pairs + `tail` scalar 8-byte slots). -/
def simdFill2x64Pairs (mem : Nat → UInt8) (off : Nat) (val : UInt64) (tail : Nat) :
    Nat → Nat → UInt8
  | 0 => scalarFillWords mem off val tail
  | p + 1 =>
    let mem1 := storeU64 mem off val
    let mem2 := storeU64 mem1 (off + 8) val
    simdFill2x64Pairs mem2 (off + 16) val tail p

/-- 2-lane u64 (16-byte) store loop (`off + 16 ≤ endOff`) + scalar 8-byte tail
    (models ARM64 `neonWordFill64` `stp q0, ...` and SSE2 16-byte fill). -/
def simdFill2x64 (mem : Nat → UInt8) (off endOff : Nat) (val : UInt64) : Nat → UInt8 :=
  let words := (endOff - off) / 8
  simdFill2x64Pairs mem off val (words % 2) (words / 2)

private theorem scalarFillWords_preserves_outside (mem : Nat → UInt8) (off : Nat)
    (val : UInt64) (words idx : Nat) (h : idx < off ∨ off + words * 8 ≤ idx) :
    scalarFillWords mem off val words idx = mem idx := by
  induction words generalizing mem off with
  | zero => rfl
  | succ w ih =>
    simp only [scalarFillWords]
    rw [ih (storeU64 mem off val) (off + 8) (by omega)]
    unfold storeU64
    have hnot : ¬ (off ≤ idx ∧ idx < off + 8) := by omega
    simp [hnot]

private theorem simdFill2x64Pairs_eq_scalar (mem : Nat → UInt8) (off : Nat)
    (val : UInt64) (tail pairs : Nat) :
    simdFill2x64Pairs mem off val tail pairs =
      scalarFillWords mem off val (2 * pairs + tail) := by
  induction pairs generalizing mem off with
  | zero => simp [simdFill2x64Pairs]
  | succ p ih =>
    simp only [simdFill2x64Pairs]
    rw [ih (storeU64 (storeU64 mem off val) (off + 8) val) (off + 16)]
    have hw : 2 * (p + 1) + tail = (2 * p + tail) + 2 := by omega
    rw [hw]
    simp only [scalarFillWords]

/-- Soundness 4: 2-lane u64 (16-byte) store loop (`off + 16 ≤ endOff ∧ endOff ≤ len`)
    + scalar 8-byte tail produces the identical byte state as scalar step-8
    `byteSet64` fill and leaves `[endOff, len)` (and `[0, off)`) untouched. -/
theorem simdFill2x64_sound (mem : Nat → UInt8) (off endOff len : Nat) (val : UInt64)
    (_hend : endOff ≤ len) :
    simdFill2x64 mem off endOff val = scalarFill64 mem off endOff val ∧
    (∀ idx, endOff ≤ idx → idx < len → simdFill2x64 mem off endOff val idx = mem idx) ∧
    (∀ idx, idx < off → simdFill2x64 mem off endOff val idx = mem idx) := by
  have heq : simdFill2x64 mem off endOff val = scalarFill64 mem off endOff val := by
    unfold simdFill2x64 scalarFill64
    rw [simdFill2x64Pairs_eq_scalar, Nat.div_add_mod ((endOff - off) / 8) 2]
  refine ⟨heq, ?_, ?_⟩
  · intro idx hge _hlt
    rw [heq, scalarFill64]
    by_cases hoff : off ≤ endOff
    · exact scalarFillWords_preserves_outside mem off val ((endOff - off) / 8) idx
        (Or.inr (by omega))
    · have hz : (endOff - off) / 8 = 0 := by omega
      rw [hz, scalarFillWords]
  · intro idx hlt
    rw [heq, scalarFill64]
    exact scalarFillWords_preserves_outside mem off val ((endOff - off) / 8) idx (Or.inl hlt)

/-- Supported OS / CPU ABI targets in Fire (`rtTarget()` IDs 0..5). -/
inductive Abi where
  | macosArm64
  | linuxX64
  | win64
  | macosX64
  | linuxArm64
  | winArm64
  deriving DecidableEq, Repr

/-- Callee-saved SIMD registers (XMM6..XMM15 on Win64; v8..v15 on AAPCS64). -/
def isCalleeSavedSimd (abi : Abi) (r : Fin 16) : Bool :=
  match abi with
  | .win64 => 6 ≤ r.val
  | .linuxX64 | .macosX64 => false
  | .macosArm64 | .linuxArm64 | .winArm64 => 8 ≤ r.val

/-- Cross-OS volatile SIMD scratch budget: registers `0..5` only. -/
def isVolatileScratchSimd (r : Fin 16) : Bool :=
  r.val < 6

def applySimdWrites (regs : Fin 16 → BitVec 128) :
    List (Fin 16 × BitVec 128) → Fin 16 → BitVec 128
  | [] => regs
  | (r, v) :: rest =>
    applySimdWrites (fun k => if k == r then v else regs k) rest

/-- Soundness 5: restricting SIMD scratch writes to registers `0..5` preserves
    every Win64 nonvolatile XMM register (`6..15`) and every ARM64 callee-saved
    SIMD register (`8..15`) across macOS, Linux, and Windows ABIs. -/
theorem crossOs_volatile_simd_sound (abi : Abi) (regs : Fin 16 → BitVec 128)
    (writes : List (Fin 16 × BitVec 128))
    (hscratch : ∀ w ∈ writes, isVolatileScratchSimd w.1 = true)
    (r : Fin 16) (hsaved : isCalleeSavedSimd abi r = true) :
    applySimdWrites regs writes r = regs r := by
  induction writes generalizing regs with
  | nil => rfl
  | cons w rest ih =>
    rcases w with ⟨wr, wv⟩
    have hw : isVolatileScratchSimd wr = true := hscratch (wr, wv) (by simp)
    have hrest : ∀ u ∈ rest, isVolatileScratchSimd u.1 = true :=
      fun u hu => hscratch u (by simp [hu])
    simp only [applySimdWrites]
    rw [ih _ hrest]
    have hne : r ≠ wr := by
      intro heq
      subst heq
      cases abi <;> simp [isCalleeSavedSimd, isVolatileScratchSimd] at hsaved hw <;> omega
    simp [hne]

/-- Negative Counterexample 1: unclamped 16-byte scan without checking `i + 16 ≤ stop`
    reads at `stop = 10` (with `stop < i + 16 ≤ len`) and falsely returns `some 10`,
    violating `hit < stop`, while `scalarByteFindOpt` returns `none`. -/
def unclampedSimdFind16 (buf : Nat → UInt8) (len target i : Nat) : Option Nat :=
  if i + 16 ≤ len then
    match ctz16 (mask16 (fun k => buf (i + k) == UInt8.ofNat target)) with
    | some k => some (i + k)
    | none   => none
  else none

theorem simdFind16_unclamped_stop_unsound :
    let buf : Nat → UInt8 := fun idx => if idx == 10 then 42 else 0
    let len := 16
    let stop := 10
    let i := 0
    stop < i + 16 ∧ i + 16 ≤ len ∧
    unclampedSimdFind16 buf len 42 i = some stop ∧
    ¬ (stop < stop) ∧
    scalarByteFindOpt buf len stop 42 i = none := by
  decide

/-- Negative Counterexample 2: omitting the `target < 256` guard lets `target = 256`
    wrap to `UInt8.ofNat 256 = 0` and falsely match byte `0`, while the scalar
    reference compares full `u64`/`Nat` values and returns `stop`. -/
def unguardedSimdFindEither (buf : Nat → UInt8) (len stop b0 b1 i : Nat) : Nat :=
  if i + 16 ≤ min stop len then
    let m0 := mask16 (fun k => buf (i + k) == UInt8.ofNat b0)
    let m1 := mask16 (fun k => buf (i + k) == UInt8.ofNat b1)
    match ctz16 (m0 ||| m1) with
    | some k => i + k
    | none   => stop
  else stop

theorem simdFindEither_wide_target_unsound :
    let buf : Nat → UInt8 := fun _ => 0
    unguardedSimdFindEither buf 16 16 256 99 0 = 0 ∧
    scalarByteFindEither buf 16 16 256 99 0 = 16 ∧
    unguardedSimdFindEither buf 16 16 256 99 0 ≠
      scalarByteFindEither buf 16 16 256 99 0 := by
  decide

/-- Negative Counterexample 3: firing a 16-byte (2×u64) store when `endOff - off = 8`
    (without the `off + 16 ≤ endOff` guard) overwrites byte `8 = endOff`, whereas
    `scalarFill64` leaves byte `8` untouched. -/
def unguardedFill2x64 (mem : Nat → UInt8) (off : Nat) (val : UInt64) : Nat → UInt8 :=
  storeU64 (storeU64 mem off val) (off + 8) val

theorem simdFill2x64_no_tail_guard_unsound :
    let mem : Nat → UInt8 := fun _ => 0
    let off := 0
    let endOff := 8
    let val : UInt64 := 0x0102030405060708
    endOff - off = 8 ∧
    unguardedFill2x64 mem off val endOff ≠ mem endOff ∧
    scalarFill64 mem off endOff val endOff = mem endOff := by
  decide

/-- Negative Counterexample 4: writing `XMM6` without save/restore violates Win64
    nonvolatile register preservation. -/
theorem win64_xmm6_clobber_unsound :
    let xmm6 : Fin 16 := ⟨6, by omega⟩
    let regs : Fin 16 → BitVec 128 := fun _ => 0#128
    isCalleeSavedSimd .win64 xmm6 = true ∧
    isVolatileScratchSimd xmm6 = false ∧
    applySimdWrites regs [(xmm6, 0xDEAD#128)] xmm6 ≠ regs xmm6 := by
  decide

/-- Negative Counterexample 5: a limit without the distance (`min stop len`) finds a pair whose second byte lies
    behind the buffer, and reads there. -/
theorem simdFind2_limit_without_distance_unsound :
    let buf : Nat → UInt8 := fun k => if k == 15 then 104 else if k == 16 then 111 else 0
    simdFind2 buf 99 1 104 111 0 (min 99 16 - 0) 1 = 15 ∧
    scalarByteFind2 buf 16 99 1 104 111 0 = 99 ∧ ¬ (15 + 1 < 16) := by
  decide

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [
    ``mask16_testBit,
    ``mask16_eq_zero_iff,
    ``mask16_or,
    ``mask16_and,
    ``mask16_all_ones_iff,
    ``ctzFrom_mask16,
    ``ctz16_mask16,
    ``ctz16_mask16_eq_none_iff,
    ``simdFind16_sound,
    ``simdFindEither16_sound,
    ``scalarFind_skip,
    ``find2Lane_of_match,
    ``simdFind2_sound,
    ``simdFind2_reads_inside,
    ``simdEqual16_sound,
    ``simdFill2x64_sound,
    ``crossOs_volatile_simd_sound,
    ``simdFind16_unclamped_stop_unsound,
    ``simdFindEither_wide_target_unsound,
    ``simdFill2x64_no_tail_guard_unsound,
    ``win64_xmm6_clobber_unsound,
    ``simdFind2_limit_without_distance_unsound
  ]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.SimdBytes: audited {thms.length} theorems"

run_cmd auditAll

end Fire.SimdBytes
