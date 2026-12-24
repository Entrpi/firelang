import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level Lean 4 soundness theorems and negative counterexamples for
--   * byteCount: bootstrap/xbytes.fire (`xbCt`, `xbCb`, `xbFs`) and
--     bootstrap/neon_bytes.fire (`nbCount`)
--   * the 32-byte vectors of the x86-64-v3 targets: bootstrap/xbytes.fire
--     (`xbCr`, `xbAl`, `xbMl`, `xbBi`, `xbWd`)
--
-- Scope: model-level proofs of the arithmetic, the loop schedule and the address
-- bounds. They do NOT prove end-to-end machine-code refinement of
-- bootstrap/*.fire (see docs/formal-compiler-proofs.md).
set_option autoImplicit false
set_option warningAsError true

namespace Fire.WideBytes

/-! ## Counting: byte lanes that a horizontal sum empties in time

`v j` says that the byte at index `j` equals the wanted byte. -/

/-- The result of `byteCount`: how many of the `n` places from `i` on hit. -/
def countFrom (v : Nat → Bool) (i : Nat) : Nat → Nat
  | 0 => 0
  | n + 1 => countFrom v i n + (if v (i + n) then 1 else 0)

/-- What the prover may use: a count is at most the number of places. -/
theorem countFrom_le (v : Nat → Bool) (i n : Nat) : countFrom v i n ≤ n := by
  induction n with
  | zero => exact Nat.le_refl 0
  | succ n ih => simp only [countFrom]; split <;> omega

theorem countFrom_add (v : Nat → Bool) (i a b : Nat) :
    countFrom v i (a + b) = countFrom v i a + countFrom v (i + a) b := by
  induction b with
  | zero => rfl
  | succ b ih =>
    rw [← Nat.add_assoc]
    simp only [countFrom, ih, Nat.add_assoc]

theorem countFrom_congr (p q : Nat → Bool) (i j n : Nat)
    (h : ∀ k, k < n → p (i + k) = q (j + k)) : countFrom p i n = countFrom q j n := by
  induction n with
  | zero => rfl
  | succ n ih =>
    simp only [countFrom]
    rw [ih (fun k hk => h k (by omega)), h n (by omega)]

/-- Hits of byte lane `l` in the first `r` vectors of `w` bytes. -/
def laneHits (v : Nat → Bool) (i w l : Nat) : Nat → Nat
  | 0 => 0
  | r + 1 => laneHits v i w l r + (if v (i + r * w + l) then 1 else 0)

/-- One lane of the accumulator. A compare gives 0xFF or 0. PADDB adds the four of a
    round and PSUBB subtracts them, all modulo 256; NEON adds and subtracts alike. -/
def hitByte (b : Bool) : BitVec 8 := if b then 0xFF#8 else 0#8

def laneAcc (v : Nat → Bool) (i w l : Nat) : Nat → BitVec 8
  | 0 => 0#8
  | r + 1 => laneAcc v i w l r -
      (hitByte (v (i + 4 * r * w + l)) + hitByte (v (i + (4 * r + 1) * w + l)) +
       hitByte (v (i + (4 * r + 2) * w + l)) + hitByte (v (i + (4 * r + 3) * w + l)))

/-- PSADBW against zero, then the sum of the 64-bit lanes; UADDLV on ARM64. -/
def sumLanes (f : Nat → Nat) : Nat → Nat
  | 0 => 0
  | l + 1 => sumLanes f l + f l

theorem laneHits_le (v : Nat → Bool) (i w l r : Nat) : laneHits v i w l r ≤ r := by
  induction r with
  | zero => exact Nat.le_refl 0
  | succ r ih => simp only [laneHits]; split <;> omega

private theorem sub_hits (a : BitVec 8) (p q r s : Bool) :
    (a - (hitByte p + hitByte q + hitByte r + hitByte s)).toNat =
      (a.toNat + ((((if p then 1 else 0) + (if q then 1 else 0)) + (if r then 1 else 0)) +
        (if s then 1 else 0))) % 256 := by
  have ha : a.toNat < 256 := a.isLt
  cases p <;> cases q <;> cases r <;> cases s <;>
    simp [hitByte, BitVec.toNat_sub] <;> omega

/-- The accumulator holds the hits of its lane modulo 256. -/
theorem laneAcc_toNat (v : Nat → Bool) (i w l r : Nat) :
    (laneAcc v i w l r).toNat = laneHits v i w l (4 * r) % 256 := by
  induction r with
  | zero => rfl
  | succ r ih =>
    have h : 4 * (r + 1) = 4 * r + 1 + 1 + 1 + 1 := by omega
    rw [h]
    simp only [laneAcc, laneHits, sub_hits, ih]
    omega

private theorem sumLanes_congr (f g : Nat → Nat) (n : Nat) (h : ∀ l, l < n → f l = g l) :
    sumLanes f n = sumLanes g n := by
  induction n with
  | zero => rfl
  | succ n ih =>
    simp only [sumLanes]
    rw [ih (fun l hl => h l (by omega)), h n (by omega)]

private theorem sumLanes_add (f g : Nat → Nat) (n : Nat) :
    sumLanes (fun l => f l + g l) n = sumLanes f n + sumLanes g n := by
  induction n with
  | zero => rfl
  | succ n ih => simp only [sumLanes, ih]; omega

private theorem sumLanes_hits (v : Nat → Bool) (i n : Nat) :
    sumLanes (fun l => if v (i + l) then 1 else 0) n = countFrom v i n := by
  induction n with
  | zero => rfl
  | succ n ih => simp only [sumLanes, countFrom, ih]

theorem sumLanes_laneHits (v : Nat → Bool) (i w r : Nat) :
    sumLanes (fun l => laneHits v i w l r) w = countFrom v i (r * w) := by
  induction r with
  | zero =>
    have : ∀ n, sumLanes (fun l => laneHits v i w l 0) n = 0 := by
      intro n
      induction n with
      | zero => rfl
      | succ n ih => rw [sumLanes, ih]; rfl
    rw [this, Nat.zero_mul]; rfl
  | succ r ih =>
    simp only [laneHits]
    rw [sumLanes_add, ih, sumLanes_hits, Nat.succ_mul, countFrom_add]

/-- Soundness 1: after at most 63 rounds of four vectors no lane has wrapped, so the
    horizontal sum is the number of hits in all of these bytes. -/
theorem blockSum_sound (v : Nat → Bool) (i w r : Nat) (hr : r ≤ 63) :
    sumLanes (fun l => (laneAcc v i w l r).toNat) w = countFrom v i (4 * r * w) := by
  rw [← sumLanes_laneHits]
  apply sumLanes_congr
  intro l _
  rw [laneAcc_toNat]
  have := laneHits_le v i w l (4 * r)
  exact Nat.mod_eq_of_lt (by omega)

/-- UADDLV returns 16 bits: 16 lanes of at most 255 fit. PSADBW needs 11 bits for
    eight lanes and adds them to 64 bits. -/
theorem laneSum_fits (f : Nat → Nat) (h : ∀ l, f l ≤ 255) (n : Nat) (hn : n ≤ 16) :
    sumLanes f n < 2 ^ 16 := by
  have : ∀ m, sumLanes f m ≤ 255 * m := by
    intro m
    induction m with
    | zero => exact Nat.le_refl 0
    | succ m ih => have := h m; simp only [sumLanes]; omega
  have := this n
  omega

/-- Counterexample 1: 64 rounds without a sum in between are one too many. When every
    byte hits, each lane is back at 0 and the block counts nothing. -/
theorem blockSum_64_rounds_unsound :
    (laneAcc (fun _ => true) 0 16 0 63).toNat = 252 ∧
    (laneAcc (fun _ => true) 0 16 0 64).toNat = 0 ∧
    laneHits (fun _ => true) 0 16 0 (4 * 64) = 256 := by
  have h := laneAcc_toNat (fun _ => true) 0 16 0
  have hits : ∀ r, laneHits (fun _ => true) 0 16 0 r = r := by
    intro r
    induction r with
    | zero => rfl
    | succ r ih => simp [laneHits, ih]
  exact ⟨by rw [h, hits], by rw [h, hits], hits _⟩

/-- The loads of the counter. `none` is a load outside `[0, limit)`. A block is
    `min 63 (rem / (4 * w))` rounds of four vectors and one sum; then vectors one by
    one (at most three, so they may share one accumulator); then byte by byte. -/
def countSteps (w : Nat) (v : Nat → Bool) (limit : Nat) : Nat → Nat → Nat → Nat → Option Nat
  | 0, i, rem, acc => some (acc + countFrom v i rem)
  | f + 1, i, rem, acc =>
    if rem < 4 * w then
      let n := rem / w * w
      if i + n ≤ limit then some (acc + countFrom v i n + countFrom v (i + n) (rem - n)) else none
    else
      let r := min 63 (rem / (4 * w))
      let n := 4 * r * w
      if i + n ≤ limit then
        countSteps w v limit f (i + n) (rem - n) (acc + sumLanes (fun l => (laneAcc v i w l r).toNat) w)
      else none

/-- Soundness 2: for every vector width the steps stay inside `[i, i + rem)` and add
    up to the count of the byte loop. -/
theorem countSteps_sound (w : Nat) (v : Nat → Bool) (limit : Nat) :
    ∀ fuel i rem acc, i + rem ≤ limit →
      countSteps w v limit fuel i rem acc = some (acc + countFrom v i rem) := by
  intro fuel
  induction fuel with
  | zero => intro i rem acc _; rfl
  | succ f ih =>
    intro i rem acc h
    simp only [countSteps]
    split
    · have hle : rem / w * w ≤ rem := Nat.div_mul_le_self rem w
      have hin : i + rem / w * w ≤ limit := by omega
      simp only [hin, ↓reduceIte]
      have hs := countFrom_add v i (rem / w * w) (rem - rem / w * w)
      rw [show rem / w * w + (rem - rem / w * w) = rem by omega] at hs
      rw [hs, Nat.add_assoc]
    · have hle : 4 * min 63 (rem / (4 * w)) * w ≤ rem := by
        have h1 : 4 * min 63 (rem / (4 * w)) * w = min 63 (rem / (4 * w)) * (4 * w) := by
          rw [Nat.mul_comm 4, Nat.mul_assoc]
        rw [h1]
        exact Nat.le_trans (Nat.mul_le_mul_right _ (Nat.min_le_right _ _)) (Nat.div_mul_le_self _ _)
      have hin : i + 4 * min 63 (rem / (4 * w)) * w ≤ limit := by omega
      simp only [hin, ↓reduceIte]
      rw [ih _ _ _ (by omega), blockSum_sound v i w _ (Nat.min_le_left _ _)]
      have hs := countFrom_add v i (4 * min 63 (rem / (4 * w)) * w)
        (rem - 4 * min 63 (rem / (4 * w)) * w)
      rw [show 4 * min 63 (rem / (4 * w)) * w + (rem - 4 * min 63 (rem / (4 * w)) * w) = rem by
        omega] at hs
      rw [hs, Nat.add_assoc]

/-! ## Masks of 32 lanes -/

/-- `vpmovmskb`: bit `j` is lane `j`. -/
def maskOf (p : Nat → Bool) : Nat → Nat
  | 0 => 0
  | n + 1 => maskOf p n ||| (if p n then 2 ^ n else 0)

theorem maskOf_testBit (p : Nat → Bool) (n j : Nat) :
    (maskOf p n).testBit j = (decide (j < n) && p j) := by
  induction n with
  | zero => simp [maskOf]
  | succ k ih =>
    simp only [maskOf, Nat.testBit_or, ih]
    by_cases hj : j = k
    · subst hj
      by_cases hp : p j = true
      · simp [hp, Nat.testBit_two_pow_self]
      · have hpf : p j = false := by cases h : p j <;> simp_all
        simp [hpf]
    · have hpow : (if p k = true then 2 ^ k else 0).testBit j = false := by
        split
        · rw [Nat.testBit_two_pow]; simp [Ne.symm hj]
        · simp
      rw [hpow, Bool.or_false]
      by_cases hlt : j < k
      · have hlt' : j < k + 1 := by omega
        simp [hlt, hlt']
      · have hge : ¬ (j < k + 1) := by omega
        simp [hlt, hge]

/-- Soundness 3: two masks of 32 lanes with the second one shifted by 32 are the mask
    of 64 lanes. So `byteEqMask` and the hit in 64 bytes are the same word for both
    vector widths, whose join of four masks is `join64_testBit` in SimdBytes.lean. -/
theorem join32_testBit (p : Nat → Bool) (j : Nat) :
    (maskOf p 32 ||| maskOf (fun k => p (32 + k)) 32 <<< 32).testBit j =
      (decide (j < 64) && p j) := by
  rw [Nat.testBit_or, Nat.testBit_shiftLeft, maskOf_testBit, maskOf_testBit]
  by_cases a : j < 32
  · have h1 : ¬ 32 ≤ j := by omega
    have h2 : j < 64 := by omega
    simp [a, h1, h2]
  · have h1 : 32 ≤ j := by omega
    have h3 : 32 + (j - 32) = j := by omega
    by_cases b : j < 64
    · have h2 : j - 32 < 32 := by omega
      simp [a, b, h1, h2, h3]
    · have h2 : ¬ j - 32 < 32 := by omega
      simp [a, b, h1, h2]

/-- What `vpbroadcastb` gives, and what the SSE sequence ending in PSHUFD gives in a
    32-byte register: AVX2 shuffles inside each half, and the upper one was empty. -/
def broadcast32 (c : UInt8) (_ : Nat) : UInt8 := c
def shuffle32 (c : UInt8) (k : Nat) : UInt8 := if k < 16 then c else 0

/-- Counterexample 2: with the SSE broadcast the upper 16 lanes look for 0 instead of
    the wanted byte. -/
theorem shuffle32_unsound :
    let buf : Nat → UInt8 := fun _ => 88
    maskOf (fun k => buf k == broadcast32 88 k) 32 = 2 ^ 32 - 1 ∧
    maskOf (fun k => buf k == shuffle32 88 k) 32 = 2 ^ 16 - 1 := by
  decide

/-! ## Scans: 32-byte steps and the step to a multiple of 32 -/

/-- First `k` in `[start, start + fuel)` with `p k`. -/
def firstHit (p : Nat → Bool) (start : Nat) : Nat → Option Nat
  | 0 => none
  | fuel + 1 => if p start then some start else firstHit p (start + 1) fuel

/-- The byte loop. -/
def scalarFind (v : Nat → Bool) (stop i : Nat) : Nat → Nat
  | 0 => stop
  | fuel + 1 => if v i then i else scalarFind v stop (i + 1) fuel

theorem firstHit_none (p : Nat → Bool) (n : Nat) : ∀ s,
    firstHit p s n = none → ∀ k, s ≤ k → k < s + n → p k = false := by
  induction n with
  | zero => intro s _ k h1 h2; omega
  | succ n ih =>
    intro s h k h1 h2
    simp only [firstHit] at h
    split at h
    · cases h
    · rename_i hs
      by_cases he : k = s
      · subst he; simpa using hs
      · exact ih (s + 1) h k (by omega) (by omega)

theorem scalarFind_skip (v : Nat → Bool) (stop : Nat) : ∀ d i rem,
    (∀ k, k < d → v (i + k) = false) →
    scalarFind v stop i (d + rem) = scalarFind v stop (i + d) rem := by
  intro d
  induction d with
  | zero => intro i rem _; rw [Nat.zero_add]; rfl
  | succ d ih =>
    intro i rem h
    rw [show d + 1 + rem = (d + rem) + 1 by omega]
    have h0 : v i = false := h 0 (by omega)
    simp only [scalarFind, h0, Bool.false_eq_true, ↓reduceIte]
    rw [ih (i + 1) rem (fun k hk => by
      have := h (k + 1) (by omega)
      rwa [show i + (k + 1) = i + 1 + k by omega] at this)]
    rw [show i + 1 + d = i + (d + 1) by omega]

theorem scalarFind_hit (v : Nat → Bool) (stop : Nat) : ∀ n i s k rem, n ≤ rem →
    firstHit (fun k => v (i + k)) s n = some k → scalarFind v stop (i + s) rem = i + k := by
  intro n
  induction n with
  | zero => intro i s k rem _ h; cases h
  | succ n ih =>
    intro i s k rem hr h
    obtain ⟨m, rfl⟩ : ∃ m, rem = m + 1 := ⟨rem - 1, by omega⟩
    simp only [firstHit] at h
    simp only [scalarFind]
    split at h
    · rename_i hs
      cases h
      simp [hs]
    · rename_i hs
      simp only [hs, Bool.false_eq_true, ↓reduceIte]
      have := ih i (s + 1) k m (by omega) h
      rwa [show i + (s + 1) = i + s + 1 by omega] at this

/-- The schedule of `xbCr` with 32-byte vectors for a slice that starts at address
    `base`. State 0 tests 32 bytes at any address and moves on by the 1 to 32 bytes
    that lead to a multiple of 32. State 1 tests 32 bytes, state 2 tests 128. With less
    than 32 bytes left, `narrow` takes over: the 16-byte schedule of SimdBytes.lean. -/
def wideSteps (base : Nat) (v : Nat → Bool) (limit : Nat) (narrow : Nat → Nat → Option Nat) :
    Nat → Nat → Nat → Nat → Option Nat
  | 0, _, i, rem => narrow i rem
  | f + 1, s, i, rem =>
    if rem < 32 then narrow i rem
    else
      let n := if s = 2 ∧ 128 ≤ rem then 128 else 32
      let d := if s = 0 then 32 - (base + i) % 32 else n
      if i + n ≤ limit then
        match firstHit (fun k => v (i + k)) 0 n with
        | some k => some (i + k)
        | none => wideSteps base v limit narrow f (if rem - d < 128 then 1 else 2) (i + d) (rem - d)
      else none

/-- Soundness 4: the schedule loads only inside `[i, i + rem)` and returns what the
    byte loop returns, whatever the address of the slice is. -/
theorem wideSteps_sound (base : Nat) (v : Nat → Bool) (limit stop : Nat)
    (narrow : Nat → Nat → Option Nat)
    (hn : ∀ i rem, i + rem ≤ limit → narrow i rem = some (scalarFind v stop i rem)) :
    ∀ fuel s i rem, i + rem ≤ limit →
      wideSteps base v limit narrow fuel s i rem = some (scalarFind v stop i rem) := by
  intro fuel
  induction fuel with
  | zero => intro s i rem h; exact hn i rem h
  | succ f ih =>
    intro s i rem h
    simp only [wideSteps]
    split
    · exact hn i rem h
    · have hnr : (if s = 2 ∧ 128 ≤ rem then 128 else 32) ≤ rem := by split <;> omega
      have hd : (if s = 0 then 32 - (base + i) % 32
          else (if s = 2 ∧ 128 ≤ rem then 128 else 32)) ≤
          (if s = 2 ∧ 128 ≤ rem then 128 else 32) := by split <;> split <;> omega
      generalize (if s = 2 ∧ 128 ≤ rem then 128 else 32) = n at hnr hd
      generalize (if s = 0 then 32 - (base + i) % 32 else n) = d at hd
      have hin : i + n ≤ limit := by omega
      simp only [hin, ↓reduceIte]
      cases hh : firstHit (fun k => v (i + k)) 0 n with
      | some k =>
        have := scalarFind_hit v stop n i 0 k rem hnr hh
        rw [Nat.add_zero] at this
        simp only [this]
      | none =>
        simp only
        rw [ih _ (i + d) (rem - d) (by omega)]
        have hz := firstHit_none _ n 0 hh
        have := scalarFind_skip v stop d i (rem - d) (fun k hk => hz k (by omega) (by omega))
        rw [show d + (rem - d) = rem by omega] at this
        rw [this]

/-- After the first step the loads start at multiples of 32, so no load of 32 bytes
    lies in two cache lines of 64, and the step is never empty. -/
theorem alignStep_aligned (a : Nat) :
    (a + (32 - a % 32)) % 32 = 0 ∧ 1 ≤ 32 - a % 32 ∧ 32 - a % 32 ≤ 32 := by
  omega

/-- Counterexample 3: the step to a multiple of 32 without the test before it passes
    over the hits in front of that address. -/
theorem alignStep_untested_unsound :
    let v : Nat → Bool := fun j => j == 3
    scalarFind v 64 0 64 = 3 ∧ scalarFind v 64 (0 + (32 - (8 + 0) % 32)) 40 = 64 := by
  decide

/-! ## The first vector of the counter on x86-64-v3 -/

/-- SHLX of the 32-bit mask by `s`, then POPCNT. -/
def popcount (m : Nat) : Nat → Nat
  | 0 => 0
  | n + 1 => popcount m n + (if m.testBit n then 1 else 0)

def headCount (p : Nat → Bool) (s : Nat) : Nat := popcount (maskOf p 32 <<< s % 2 ^ 32) 32

/-- Soundness 5: with `s = address % 32` this counts exactly the bytes in front of the
    next multiple of 32, where the aligned steps begin. -/
theorem headCount_sound (p : Nat → Bool) (s : Nat) (hs : s < 32) :
    headCount p s = countFrom p 0 (32 - s) := by
  have hbit : ∀ j, j < 32 → (maskOf p 32 <<< s % 2 ^ 32).testBit j =
      (decide (s ≤ j) && p (j - s)) := by
    intro j hj
    rw [Nat.testBit_mod_two_pow, Nat.testBit_shiftLeft, maskOf_testBit]
    have h1 : j - s < 32 := by omega
    simp [hj, h1]
  have hall : ∀ n, n ≤ 32 → popcount (maskOf p 32 <<< s % 2 ^ 32) n = countFrom p 0 (n - s) := by
    intro n
    induction n with
    | zero => intro _; rw [Nat.zero_sub]; rfl
    | succ n ih =>
      intro hn
      simp only [popcount]
      rw [ih (by omega), hbit n (by omega)]
      by_cases h : s ≤ n
      · rw [show n + 1 - s = (n - s) + 1 by omega]
        simp [countFrom, h]
      · rw [show n + 1 - s = 0 by omega, show n - s = 0 by omega]
        simp [h]
  exact hall 32 (by omega)

/-- Soundness 6: the head and the steps after it count every byte once. -/
theorem count_head_then_steps (v : Nat → Bool) (base limit i rem w fuel : Nat)
    (h32 : 32 ≤ rem) (hl : i + rem ≤ limit) :
    let s := (base + i) % 32
    countSteps w v limit fuel (i + (32 - s)) (rem - (32 - s)) (headCount (fun k => v (i + k)) s) =
      some (countFrom v i rem) := by
  intro s
  have hs : s < 32 := Nat.mod_lt _ (by decide)
  rw [countSteps_sound _ _ _ _ _ _ _ (by omega), headCount_sound _ _ hs]
  have ha := countFrom_add v i (32 - s) (rem - (32 - s))
  rw [show 32 - s + (rem - (32 - s)) = rem by omega] at ha
  rw [ha, countFrom_congr (fun k => v (i + k)) v 0 i (32 - s) (fun k _ => by simp)]

/-- Counterexample 4: without the shift the bytes behind the multiple of 32 are
    counted by the head and again by the steps after it. -/
theorem headCount_no_shift_unsound :
    let v : Nat → Bool := fun _ => true
    popcount (maskOf v 32) 32 + countFrom v 24 (64 - 24) = 72 ∧
    headCount v 8 + countFrom v 24 (64 - 24) = 64 ∧ countFrom v 0 64 = 64 := by
  decide

/-! ## The byte operand -/

/-- The vectors compare with the low 8 bits of the operand. A value above 255 jumps
    past them with the count 0, which is what the comparison of the source gives. -/
theorem count_guard_sound (buf : Nat → UInt8) (c i n : Nat) (hc : 255 < c) :
    countFrom (fun j => (buf j).toNat == c) i n = 0 := by
  induction n with
  | zero => rfl
  | succ n ih =>
    have := (buf (i + n)).toNat_lt
    have h : ((buf (i + n)).toNat == c) = false := by simp; omega
    simp only [countFrom, ih, h, Bool.false_eq_true, ↓reduceIte]

/-- Counterexample 5: without the guard `c = 256 + 88` counts the bytes 88. -/
theorem count_no_guard_unsound :
    let buf : Nat → UInt8 := fun _ => 88
    countFrom (fun j => buf j == UInt8.ofNat (256 + 88)) 0 16 = 16 ∧
    countFrom (fun j => (buf j).toNat == 256 + 88) 0 16 = 0 := by
  decide

/-! ## TZCNT and BSF -/

/-- `ctz` of the source: the first set bit, or 64. TZCNT returns this. BSF leaves the
    target as it was for 0, so the code before x86-64-v3 puts 64 there afterwards. -/
def ctz64 (m : Nat) : Nat := (firstHit (fun k => m.testBit k) 0 64).getD 64
def bsf64 (m old : Nat) : Nat := if m = 0 then old else ctz64 m

theorem bsf_cmov_sound (m old : Nat) :
    (if m = 0 then 64 else bsf64 m old) = ctz64 m := by
  by_cases h : m = 0
  · subst h
    simp only [↓reduceIte]
    decide
  · simp [h, bsf64]

/-- Counterexample 6: BSF alone keeps an old value where `ctz 0 = 64`. -/
theorem bsf_alone_unsound : bsf64 0 7 = 7 ∧ ctz64 0 = 64 := by
  decide

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [
    ``countFrom_le,
    ``countFrom_add,
    ``laneAcc_toNat,
    ``sumLanes_laneHits,
    ``blockSum_sound,
    ``laneSum_fits,
    ``countSteps_sound,
    ``maskOf_testBit,
    ``join32_testBit,
    ``wideSteps_sound,
    ``alignStep_aligned,
    ``headCount_sound,
    ``count_head_then_steps,
    ``count_guard_sound,
    ``bsf_cmov_sound,
    ``blockSum_64_rounds_unsound,
    ``shuffle32_unsound,
    ``alignStep_untested_unsound,
    ``headCount_no_shift_unsound,
    ``count_no_guard_unsound,
    ``bsf_alone_unsound
  ]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.WideBytes: audited {thms.length} theorems"

run_cmd auditAll

end Fire.WideBytes
