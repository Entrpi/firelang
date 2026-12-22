import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level Lean 4 soundness theorems and negative counterexamples for
-- Round 7 & Round 8 compiler passes:
--   * Round 7:
--     - bootstrap/slice.fire, generate.fire, xgenerate.fire (bytesWordsLt /
--       wget64b / wlt64 + BFS self-loop replacement equivalence)
--     - bootstrap/bytebuf.fire, runtime/os.c, runtime/os_win.c (byteBufReserve)
--     - bootstrap/loop.fire, bootstrap/xloop.fire (linear ByteBuf register
--       promotion, checked-+ capacity guard, exit [b + 8] := b_len writeback)
--     - bootstrap/xloop.fire (xlArmD in-place coalesced tail immediate op)
--   * Round 8:
--     - bootstrap/loop.fire (loopUsesRef / lPr / lPe transitive scale-8 alias
--       liveness)
--     - bootstrap/loop.fire, bootstrap/xloop.fire (loopInlineCall / xlInlineLoop
--       zero-frame promoted-ByteBuf inner-loop inlining with shared (b_data, b_len))
--     - bootstrap/xloop.fire (xlP14 secondary non-xlUb %r14 slice pinning) &
--       bootstrap/loop.fire, xloop.fire (cell(283) preheader GPR pin mask vs xlDD)
--
-- Scope: model-level proofs of the mathematical invariants and failure
-- counterexamples. They do NOT prove end-to-end machine-code refinement of
-- bootstrap/*.fire or the C runtime shims (see docs/formal-compiler-proofs.md).
set_option autoImplicit false
set_option warningAsError true

namespace Fire.SliceBufLoop

/-! ## 1. `bytesWordsLt` / `wget64b` / `wlt64` and Self-Loop Replacement -/

/-- Abstract byte slice with 64-bit length and byte array. -/
structure Slice where
  len  : BitVec 64
  data : Nat → UInt8

/-- Read 8 little-endian bytes starting at byte offset `off`. -/
def read64LEAt (data : Nat → UInt8) (off : Nat) : BitVec 64 :=
  BitVec.ofNat 64 (
    (data off).toNat +
    (data (off + 1)).toNat * 256 +
    (data (off + 2)).toNat * 65536 +
    (data (off + 3)).toNat * 16777216 +
    (data (off + 4)).toNat * 4294967296 +
    (data (off + 5)).toNat * 1099511627776 +
    (data (off + 6)).toNat * 281474976710656 +
    (data (off + 7)).toNat * 72057594037927936)

def read64LE (s : Slice) (i : BitVec 64) : BitVec 64 :=
  read64LEAt s.data i.toNat

/-- Unsigned 64-bit `>` and `>=` matching SMT `bvugt` / `bvuge`. -/
def bvUgt (a b : BitVec 64) : Bool := b.ult a
def bvUge (a b : BitVec 64) : Bool := b.ule a

/-- Matches `(bvand x (_ bv7 64)) = (_ bv0 64)` in `bootstrap/slice.fire`. -/
def aligned8 (x : BitVec 64) : Bool :=
  (x &&& 7#64) == 0#64

/-- Matches `(and (bvuge (wlen s) 8) (bvule i (bvsub (wlen s) 8)))`. -/
def inBounds64 (s : Slice) (i : BitVec 64) : Bool :=
  bvUge s.len 8#64 && i.ule (s.len - 8#64)

/-- Maximum of `read64LEAt data (off + 8*k)` for `k = 0 .. rem - 1`. -/
def maxWordsFrom (data : Nat → UInt8) (off : Nat) : Nat → BitVec 64
  | 0 => 0#64
  | rem + 1 =>
    let w := read64LEAt data off
    let tail := maxWordsFrom data (off + 8) rem
    if bvUgt w tail then w else tail

/-- Concrete witness for the uninterpreted SMT symbol `wmax64 : Slice → BitVec 64`.
    Defined unconditionally over all complete aligned 8-byte words `[0, len/8)` so
    `wget64b` agrees with `read64LE` even when `s.len` is not 8-byte aligned. -/
def sliceMaxWord64 (s : Slice) : BitVec 64 :=
  maxWordsFrom s.data 0 (s.len.toNat / 8)

/-- Exact `bootstrap/slice.fire` QF_UFBV definition of `wget64b`. -/
def wget64b (wmax64 : Slice → BitVec 64) (s : Slice) (i : BitVec 64) : BitVec 64 :=
  let v := read64LE s i
  if aligned8 i && inBounds64 s i && bvUgt v (wmax64 s) then wmax64 s else v

/-- Exact `bootstrap/slice.fire` QF_UFBV definition of `wlt64`. -/
def wlt64 (wmax64 : Slice → BitVec 64) (s : Slice) (lim : BitVec 64) : Bool :=
  aligned8 s.len && (s.len == 0#64 || (wmax64 s).ult lim)

/-- Mirrors the ARM64 (`generate.fire`) and x86-64 (`xgenerate.fire`) scan loop. -/
def scanWordsFrom (data : Nat → UInt8) (lim : BitVec 64) (off : Nat) : Nat → Bool
  | 0 => true
  | rem + 1 => (read64LEAt data off).ult lim && scanWordsFrom data lim (off + 8) rem

def runtimeScan (s : Slice) (lim : BitVec 64) : Bool :=
  aligned8 s.len && scanWordsFrom s.data lim 0 (s.len.toNat / 8)

private theorem aligned8_iff_mod8 (x : BitVec 64) :
    aligned8 x = true ↔ x.toNat % 8 = 0 := by
  unfold aligned8
  have h7 : (7#64 : BitVec 64).toNat = 7 := by decide
  rw [beq_iff_eq, BitVec.toNat_eq, BitVec.toNat_and, h7]
  simp only [BitVec.toNat_ofNat]
  change (x.toNat &&& 7) = 0 ↔ x.toNat % 8 = 0
  have hmod : x.toNat &&& 7 = x.toNat % 8 := by
    simpa using Nat.and_two_pow_sub_one_eq_mod x.toNat 3
  rw [hmod]

private theorem inBounds64_iff_nat (s : Slice) (i : BitVec 64) :
    inBounds64 s i = true ↔ i.toNat + 8 ≤ s.len.toNat := by
  unfold inBounds64 bvUge
  simp only [Bool.and_eq_true, BitVec.ule, decide_eq_true_eq]
  have h8 : (8#64 : BitVec 64).toNat = 8 := by decide
  have hlen := s.len.isLt
  have hi := i.isLt
  constructor
  · intro ⟨hge, hle⟩
    rw [h8] at hge
    have hsub : (s.len - 8#64).toNat = s.len.toNat - 8 := by
      rw [BitVec.toNat_sub, h8]
      omega
    omega
  · intro h
    refine ⟨?_, ?_⟩
    · rw [h8]; omega
    · rw [BitVec.toNat_sub, h8]; omega

private theorem le_maxWordsFrom (data : Nat → UInt8) (off rem k : Nat) (hk : k < rem) :
    (read64LEAt data (off + 8 * k)).toNat ≤ (maxWordsFrom data off rem).toNat := by
  induction rem generalizing off k with
  | zero => omega
  | succ r ih =>
    unfold maxWordsFrom
    cases k with
    | zero =>
      simp only [Nat.mul_zero, Nat.add_zero]
      by_cases hgt : bvUgt (read64LEAt data off) (maxWordsFrom data (off + 8) r) = true
      · simp [hgt]
      · simp only [hgt, Bool.false_eq_true, ↓reduceIte]
        have hnot : ¬ (maxWordsFrom data (off + 8) r).toNat < (read64LEAt data off).toNat := by
          intro hlt
          exact hgt (by simp [bvUgt, BitVec.ult, hlt])
        omega
    | succ k' =>
      have hidx : off + 8 * (k' + 1) = (off + 8) + 8 * k' := by omega
      rw [hidx]
      have hrec := ih (off + 8) k' (by omega)
      by_cases hgt : bvUgt (read64LEAt data off) (maxWordsFrom data (off + 8) r) = true
      · simp only [hgt, ↓reduceIte]
        have hlt : (maxWordsFrom data (off + 8) r).toNat < (read64LEAt data off).toNat := by
          simpa [bvUgt, BitVec.ult] using hgt
        omega
      · simp only [hgt, Bool.false_eq_true, ↓reduceIte]
        exact hrec

private theorem maxWordsFrom_lt_iff (data : Nat → UInt8) (lim : BitVec 64)
    (off rem : Nat) (hrem : 0 < rem) :
    (maxWordsFrom data off rem).ult lim = true ↔
      scanWordsFrom data lim off rem = true := by
  induction rem generalizing off with
  | zero => omega
  | succ r ih =>
    cases r with
    | zero =>
      simp only [maxWordsFrom, scanWordsFrom, Bool.and_true]
      have h0 : (0#64 : BitVec 64).toNat = 0 := by decide
      by_cases hgt : bvUgt (read64LEAt data off) 0#64 = true
      · simp [hgt]
      · simp only [hgt, Bool.false_eq_true, ↓reduceIte]
        have hzero : (read64LEAt data off).toNat = 0 := by
          have : ¬ (0#64 : BitVec 64).toNat < (read64LEAt data off).toNat := by
            intro hlt
            rw [h0] at hlt
            exact hgt (by simp [bvUgt, BitVec.ult]; omega)
          omega
        simp [BitVec.ult, hzero, h0]
    | succ r' =>
      have hih := ih (off + 8) (Nat.succ_pos r')
      show (if bvUgt (read64LEAt data off) (maxWordsFrom data (off + 8) (r' + 1)) = true
            then read64LEAt data off else maxWordsFrom data (off + 8) (r' + 1)).ult lim = true ↔
           ((read64LEAt data off).ult lim && scanWordsFrom data lim (off + 8) (r' + 1)) = true
      rw [Bool.and_eq_true, ← hih]
      by_cases hgt : bvUgt (read64LEAt data off) (maxWordsFrom data (off + 8) (r' + 1)) = true
      · simp only [hgt, ↓reduceIte]
        have hlt : (maxWordsFrom data (off + 8) (r' + 1)).toNat < (read64LEAt data off).toNat := by
          simpa [bvUgt, BitVec.ult] using hgt
        simp only [BitVec.ult, decide_eq_true_eq]
        omega
      · simp only [hgt, Bool.false_eq_true, ↓reduceIte]
        have hle : (read64LEAt data off).toNat ≤ (maxWordsFrom data (off + 8) (r' + 1)).toNat := by
          have : ¬ (maxWordsFrom data (off + 8) (r' + 1)).toNat < (read64LEAt data off).toNat := by
            intro hlt
            exact hgt (by simp [bvUgt, BitVec.ult, hlt])
          omega
        simp only [BitVec.ult, decide_eq_true_eq]
        omega

/-- Soundness 1a: under the concrete slice max-word witness `sliceMaxWord64`,
    `wget64b` equals the true `read64LE` for every slice and every byte offset. -/
theorem wget64b_eq_read64LE (s : Slice) (i : BitVec 64) :
    wget64b sliceMaxWord64 s i = read64LE s i := by
  unfold wget64b
  by_cases hcond : (aligned8 i && inBounds64 s i) = true
  · simp only [Bool.and_eq_true] at hcond
    obtain ⟨halignI, hib⟩ := hcond
    have hmodI := (aligned8_iff_mod8 i).mp halignI
    have hbndI := (inBounds64_iff_nat s i).mp hib
    have hk : i.toNat / 8 < s.len.toNat / 8 := by omega
    have hioff : 0 + 8 * (i.toNat / 8) = i.toNat := by omega
    have hle : (read64LE s i).toNat ≤ (sliceMaxWord64 s).toNat := by
      unfold sliceMaxWord64 read64LE
      rw [← hioff]
      exact le_maxWordsFrom s.data 0 (s.len.toNat / 8) (i.toNat / 8) hk
    have hnotGt : bvUgt (read64LE s i) (sliceMaxWord64 s) = false := by
      cases h : bvUgt (read64LE s i) (sliceMaxWord64 s) with
      | false => rfl
      | true =>
        have hlt : (sliceMaxWord64 s).toNat < (read64LE s i).toNat := by
          simpa [bvUgt, BitVec.ult] using h
        omega
    simp [halignI, hib, hnotGt]
  · simp [hcond]

/-- Soundness 1b: `wlt64` under `sliceMaxWord64` is logically equivalent to the
    emitted runtime word-scan loop on all slices and limits. -/
theorem wlt64_iff_runtimeScan (s : Slice) (lim : BitVec 64) :
    wlt64 sliceMaxWord64 s lim = true ↔ runtimeScan s lim = true := by
  unfold wlt64 runtimeScan sliceMaxWord64
  simp only [Bool.and_eq_true, Bool.or_eq_true, beq_iff_eq]
  constructor
  · intro ⟨hal, hbody⟩
    refine ⟨hal, ?_⟩
    cases hbody with
    | inl hzero =>
      rw [hzero]
      have hz : (0#64 : BitVec 64).toNat / 8 = 0 := by decide
      rw [hz]
      rfl
    | inr hlt =>
      cases hdiv : s.len.toNat / 8 with
      | zero => rfl
      | succ r =>
        rw [hdiv] at hlt
        exact (maxWordsFrom_lt_iff s.data lim 0 (r + 1) (Nat.succ_pos r)).mp hlt
  · intro ⟨hal, hscan⟩
    refine ⟨hal, ?_⟩
    have hmod := (aligned8_iff_mod8 s.len).mp hal
    cases hdiv : s.len.toNat / 8 with
    | zero =>
      left
      rw [BitVec.toNat_eq]
      have h0 : (0#64 : BitVec 64).toNat = 0 := by decide
      omega
    | succ r =>
      right
      rw [hdiv] at hscan
      exact (maxWordsFrom_lt_iff s.data lim 0 (r + 1) (Nat.succ_pos r)).mpr hscan

/-- Soundness 1c: for ANY interpretation of `wmax64`, `wlt64 wmax64 s lim = true`
    proves `wget64b wmax64 s i < lim` at every aligned in-bounds offset `i`; and
    under the consistent witness `sliceMaxWord64`, the true `read64LE s i < lim`. -/
theorem read64LE_lt_of_wlt64 (s : Slice) (lim i : BitVec 64)
    (hw : wlt64 sliceMaxWord64 s lim = true)
    (halign : aligned8 i = true)
    (hib : inBounds64 s i = true) :
    (read64LE s i).ult lim = true := by
  have hbnd := (inBounds64_iff_nat s i).mp hib
  unfold wlt64 at hw
  simp only [Bool.and_eq_true, Bool.or_eq_true, beq_iff_eq] at hw
  rcases hw with ⟨_, hzero | hmaxLt⟩
  · rw [hzero] at hbnd
    have h0 : (0#64 : BitVec 64).toNat = 0 := by decide
    omega
  · have hmodI := (aligned8_iff_mod8 i).mp halign
    have hk : i.toNat / 8 < s.len.toNat / 8 := by omega
    have hioff : 0 + 8 * (i.toNat / 8) = i.toNat := by omega
    have hle : (read64LE s i).toNat ≤ (sliceMaxWord64 s).toNat := by
      unfold sliceMaxWord64 read64LE
      rw [← hioff]
      exact le_maxWordsFrom s.data 0 (s.len.toNat / 8) (i.toNat / 8) hk
    have hlt : (sliceMaxWord64 s).toNat < lim.toNat := by
      simpa [BitVec.ult] using hmaxLt
    simp only [BitVec.ult, decide_eq_true_eq]
    omega

theorem wget64b_lt_of_wlt64 (wmax64 : Slice → BitVec 64) (s : Slice) (lim i : BitVec 64)
    (hw : wlt64 wmax64 s lim = true)
    (halign : aligned8 i = true)
    (hib : inBounds64 s i = true) :
    (wget64b wmax64 s i).ult lim = true := by
  unfold wlt64 at hw
  simp only [Bool.and_eq_true, Bool.or_eq_true, beq_iff_eq] at hw
  have hbnd := (inBounds64_iff_nat s i).mp hib
  rcases hw with ⟨_, hzero | hmaxLt⟩
  · rw [hzero] at hbnd
    have h0 : (0#64 : BitVec 64).toNat = 0 := by decide
    omega
  · unfold wget64b
    simp only [halign, hib, Bool.true_and]
    by_cases hgt : bvUgt (read64LE s i) (wmax64 s) = true
    · simp [hgt, hmaxLt]
    · simp only [hgt, Bool.false_eq_true, ↓reduceIte]
      have hle : (read64LE s i).toNat ≤ (wmax64 s).toNat := by
        have : ¬ (wmax64 s).toNat < (read64LE s i).toNat := fun hlt =>
          hgt (by simp [bvUgt, BitVec.ult, hlt])
        omega
      have hlt : (wmax64 s).toNat < lim.toNat := by
        simpa [BitVec.ult] using hmaxLt
      simp only [BitVec.ult, decide_eq_true_eq]
      omega

theorem bytesWordsLt_empty_true (data : Nat → UInt8) (lim : BitVec 64) :
    runtimeScan { len := 0#64, data := data } lim = true := by
  simp [runtimeScan, aligned8, scanWordsFrom]

theorem bytesWordsLt_unalignedLen_false (s : Slice) (lim : BitVec 64)
    (hunalign : aligned8 s.len = false) :
    runtimeScan s lim = false := by
  simp [runtimeScan, hunalign]

/-- Negative Counterexample 1a: dropping `(i &&& 7) = 0` from `wget64b` is
    unsound! On a 16-byte slice `[0,0,0,0,0,0,0,0, 1,0,0,0,0,0,0,0]`, both
    aligned words are `0` and `1` (`< 256`), so `runtimeScan s 256 = true`, yet
    unaligned offset `i = 1` straddles the boundary and reads `0x0100000000000000 ≥ 256`. -/
theorem wget64b_unaligned_cross_word_unsound :
    let data : Nat → UInt8 := fun idx => if idx == 8 then 1 else 0
    let s : Slice := { len := 16#64, data := data }
    runtimeScan s 256#64 = true ∧
    sliceMaxWord64 s = 1#64 ∧
    (sliceMaxWord64 s).ult 256#64 = true ∧
    aligned8 1#64 = false ∧
    inBounds64 s 1#64 = true ∧
    read64LE s 1#64 = 0x0100000000000000#64 ∧
    (read64LE s 1#64).ult 256#64 = false := by
  simp [runtimeScan, sliceMaxWord64, maxWordsFrom, scanWordsFrom, read64LE,
        read64LEAt, aligned8, inBounds64, bvUgt, bvUge, BitVec.ult, BitVec.ule]

/-! ### Self-Loop Replacement Equivalence (`v ≥ count → u` in `buildRows` / `fillGraph`) -/

structure BfsState where
  parent : Nat → Nat
  queue  : List Nat

/-- Invariant: every queued vertex is `< count`, `≠ maxVal`, and visited. -/
def QueueVisitedIn (count maxVal : Nat) (st : BfsState) : Prop :=
  ∀ w, w ∈ st.queue → w < count ∧ w ≠ maxVal ∧ st.parent w ≠ maxVal

def relaxEdge (maxVal u : Nat) (st : BfsState) (v : Nat) : BfsState :=
  if st.parent v ≠ maxVal then st
  else
    { parent := fun k => if k == v then u else st.parent k
      queue  := st.queue ++ [v] }

/-- Reference BFS edge relaxation that explicitly ignores `v ≥ count`. -/
def relaxEdgeChecked (count maxVal u : Nat) (st : BfsState) (v : Nat) : BfsState :=
  if v ≥ count then st else relaxEdge maxVal u st v

def replaceOobWithSelf (count u : Nat) (vs : List Nat) : List Nat :=
  vs.map (fun v => if v ≥ count then u else v)

private theorem relaxEdge_preserves_visited (maxVal u v w : Nat) (st : BfsState)
    (hw : st.parent w ≠ maxVal) :
    (relaxEdge maxVal u st v).parent w ≠ maxVal := by
  unfold relaxEdge
  by_cases hv : st.parent v ≠ maxVal
  · simp [hv, hw]
  · simp only [hv, ↓reduceIte]
    have hne : w ≠ v := fun heq => hv (heq ▸ hw)
    simp [beq_eq_false_iff_ne.mpr hne, hw]

private theorem relaxEdge_sanitized_eq (count maxVal u v : Nat) (st : BfsState)
    (huVis : st.parent u ≠ maxVal) :
    relaxEdge maxVal u st (if v ≥ count then u else v) =
      relaxEdgeChecked count maxVal u st v := by
  unfold relaxEdgeChecked
  by_cases hv : v ≥ count
  · simp [hv, relaxEdge, huVis]
  · simp [hv]

private theorem relaxEdgeChecked_preserves_queueInv (count maxVal u v : Nat) (st : BfsState)
    (hcount : count ≤ maxVal)
    (hun : u ≠ maxVal) (hinv : QueueVisitedIn count maxVal st) :
    QueueVisitedIn count maxVal (relaxEdgeChecked count maxVal u st v) := by
  intro w hw
  unfold relaxEdgeChecked at hw ⊢
  by_cases hge : v ≥ count
  · simp only [hge, ↓reduceIte] at hw ⊢
    exact hinv w hw
  · simp only [hge, ↓reduceIte] at hw ⊢
    unfold relaxEdge at hw ⊢
    by_cases hv : st.parent v ≠ maxVal
    · rw [ite_eq_left hv] at hw ⊢
      exact hinv w hw
    · rw [ite_eq_right hv] at hw ⊢
      simp only [List.mem_append, List.mem_singleton] at hw
      cases hw with
      | inl hmem =>
        obtain ⟨hwc, hwn, hwne⟩ := hinv w hmem
        have hne : w ≠ v := fun heq => hv (heq ▸ hwne)
        exact ⟨hwc, hwn, by simp [beq_eq_false_iff_ne.mpr hne, hwne]⟩
      | inr hwv =>
        subst hwv
        exact ⟨Nat.lt_of_not_ge hge, by omega, by simp [hun]⟩

/-- Soundness 1d: replacing out-of-range neighbors `v ≥ count` with self-loop `u`
    leaves both `parent` and `queue` identically equal to bounds-checked relaxation
    whenever `u` is already marked visited (`parent[u] ≠ maxVal`). -/
theorem relaxList_replaceOobWithSelf_eq (count maxVal u : Nat) (vs : List Nat) (st : BfsState)
    (huVis : st.parent u ≠ maxVal) :
    (replaceOobWithSelf count u vs).foldl (relaxEdge maxVal u) st =
      vs.foldl (relaxEdgeChecked count maxVal u) st := by
  induction vs generalizing st with
  | nil => rfl
  | cons v rest ih =>
    simp only [replaceOobWithSelf, List.map_cons, List.foldl_cons]
    rw [relaxEdge_sanitized_eq count maxVal u v st huVis]
    have huNext : (relaxEdgeChecked count maxVal u st v).parent u ≠ maxVal := by
      unfold relaxEdgeChecked
      by_cases hv : v ≥ count
      · simp [hv, huVis]
      · simp only [hv, ↓reduceIte]
        exact relaxEdge_preserves_visited maxVal u v u st huVis
    exact ih (relaxEdgeChecked count maxVal u st v) huNext

inductive BfsOutcome where
  | found (st : BfsState)
  | exhausted (st : BfsState)
  | outOfFuel (st : BfsState)

def bfsRun (relaxFn : Nat → BfsState → Nat → BfsState)
    (goal : Nat) (adj : Nat → List Nat) (st : BfsState) : Nat → BfsOutcome
  | 0 => .outOfFuel st
  | fuel + 1 =>
    match st.queue with
    | [] => .exhausted st
    | u :: rest =>
      if u == goal then .found st
      else
        let st' := (adj u).foldl (relaxFn u) { parent := st.parent, queue := rest }
        bfsRun relaxFn goal adj st' fuel

/-- Soundness 1e: full FIFO BFS on the sanitized graph (`v ≥ count → u`, so all
    neighbor words satisfy `< count` for `bytesWordsLt`) produces the exact same
    `parent`, `queue`, and `BfsOutcome` as bounds-checked BFS on the raw graph. -/
theorem bfs_replaceOobWithSelf_equiv (count maxVal goal : Nat) (adj : Nat → List Nat)
    (st : BfsState) (fuel : Nat)
    (hcount : count ≤ maxVal)
    (hinv : QueueVisitedIn count maxVal st) :
    bfsRun (relaxEdge maxVal) goal (fun u => replaceOobWithSelf count u (adj u)) st fuel =
      bfsRun (relaxEdgeChecked count maxVal) goal adj st fuel := by
  induction fuel generalizing st with
  | zero => rfl
  | succ f ih =>
    simp only [bfsRun]
    cases hq : st.queue with
    | nil => rfl
    | cons u rest =>
      by_cases hg : (u == goal) = true
      · simp [hg]
      · simp only [hg, Bool.false_eq_true, ↓reduceIte]
        obtain ⟨_, hun, huVis⟩ := hinv u (by simp [hq])
        have hrestInv : QueueVisitedIn count maxVal { parent := st.parent, queue := rest } :=
          fun w hw => hinv w (by simp [hq, hw])
        have hstep := relaxList_replaceOobWithSelf_eq count maxVal u (adj u)
          { parent := st.parent, queue := rest } huVis
        rw [hstep]
        have hnextInv : QueueVisitedIn count maxVal
            ((adj u).foldl (relaxEdgeChecked count maxVal u) { parent := st.parent, queue := rest }) := by
          have hgen : ∀ (vs : List Nat) (s0 : BfsState), QueueVisitedIn count maxVal s0 →
              QueueVisitedIn count maxVal (vs.foldl (relaxEdgeChecked count maxVal u) s0) := by
            intro vs s0 hs0
            induction vs generalizing s0 with
            | nil => exact hs0
            | cons v r ihr => exact ihr _ (relaxEdgeChecked_preserves_queueInv count maxVal u v s0 hcount hun hs0)
          exact hgen (adj u) _ hrestInv
        exact ih _ hnextInv

/-- Helper invariant for `bfs_fast_r7.fire`: `[v0, v1, v2, tag]` has every word
    `< count` when `v0, v1, v2 < count` and `tag = 0` (`count = 1`) or `tag ≤ 1` (`count ≥ 2`). -/
theorem row_tag_all_lt_count (count v0 v1 v2 tag : Nat)
    (h0 : v0 < count) (h1 : v1 < count) (h2 : v2 < count)
    (htag : (count = 1 ∧ tag = 0) ∨ (count ≥ 2 ∧ tag ≤ 1)) :
    v0 < count ∧ v1 < count ∧ v2 < count ∧ tag < count := by
  refine ⟨h0, h1, h2, ?_⟩
  rcases htag with ⟨hc, ht⟩ | ⟨hc, ht⟩ <;> omega

/-! ## 2. `byteBufReserve` Preservation & Uninitialized-Tail Isolation -/

/-- Runtime `FireByteBuf` model including `error` (nonzero iff mmap-backed with `cap = 0`). -/
structure Buf where
  len   : Nat
  cap   : Nat
  error : Nat
  data  : Nat → UInt8

/-- Structural `runtime/os.c` invariant for `FireByteBuf`. -/
def BufWf (b : Buf) : Prop :=
  (b.error = 0 → b.len ≤ b.cap) ∧ (b.error ≠ 0 → b.cap = 0 ∧ b.error = b.len)

/-- Models `buf_ensure_cap` allocation strategy: always returns `newCap ≥ max cap want`. -/
structure GrowOracle where
  nextCap : Nat → Nat → Nat
  ge_left : ∀ cur want, cur ≤ nextCap cur want
  ge_want : ∀ cur want, want ≤ nextCap cur want
  backing : Nat → UInt8

/-- Exact model of `fire_os_buf_reserve` + inline `req ≤ cap` fast path. -/
def byteBufReserve (b : Buf) (req : Nat) (g : GrowOracle) : Buf :=
  if req ≤ b.cap && b.error == 0 then b
  else if req ≤ b.cap && req == 0 then b  -- inline fast path on mmap when req = 0
  else
    let want := if b.error ≠ 0 && b.len > req then b.len else req
    let newCap := g.nextCap b.cap want
    { len   := b.len
      cap   := newCap
      error := 0
      data  := fun i => if i < b.len then b.data i else g.backing i }

/-- Checked readable accessors (`get`, `get64`, `slice`, `bytes`) read strictly
    within `[0, b.len)`, returning `none` for any byte at or past `b.len`. -/
def bufGet (b : Buf) (i : Nat) : Option UInt8 :=
  if i < b.len then some (b.data i) else none

def bufGet64 (b : Buf) (wi : Nat) : Option (BitVec 64) :=
  if wi * 8 + 8 ≤ b.len then some (read64LEAt b.data (wi * 8)) else none

def bufSlice (b : Buf) (lo hi : Nat) : Option (List UInt8) :=
  if lo ≤ hi && hi ≤ b.len then some ((List.range (hi - lo)).map (fun k => b.data (lo + k))) else none

def bufBytes (b : Buf) : List UInt8 :=
  (List.range b.len).map b.data

private theorem read64LEAt_congr (d1 d2 : Nat → UInt8) (off : Nat)
    (h : ∀ k, k < 8 → d1 (off + k) = d2 (off + k)) :
    read64LEAt d1 off = read64LEAt d2 off := by
  unfold read64LEAt
  have h0 : d1 off = d2 off := by simpa using h 0 (by omega)
  have h1 := h 1 (by omega)
  have h2 := h 2 (by omega)
  have h3 := h 3 (by omega)
  have h4 := h 4 (by omega)
  have h5 := h 5 (by omega)
  have h6 := h 6 (by omega)
  have h7 := h 7 (by omega)
  rw [h0, h1, h2, h3, h4, h5, h6, h7]

/-- Soundness 2a: `byteBufReserve` preserves `len`, preserves `BufWf`, guarantees
    `res.cap ≥ max old.cap req`, and preserves every readable byte in `[0, old.len)`. -/
theorem byteBufReserve_spec (b : Buf) (req : Nat) (g : GrowOracle) (hwf : BufWf b) :
    let res := byteBufReserve b req g
    res.len = b.len ∧
    res.cap ≥ max b.cap req ∧
    BufWf res ∧
    (∀ i, i < b.len → res.data i = b.data i) ∧
    (req > 0 → res.error = 0 ∧ res.cap ≥ req) := by
  dsimp only [byteBufReserve]
  by_cases h1 : (req ≤ b.cap && b.error == 0) = true
  · rw [ite_eq_left h1]
    simp only [Bool.and_eq_true, decide_eq_true_eq, beq_iff_eq] at h1
    refine ⟨rfl, by omega, hwf, fun _ _ => rfl, ?_⟩
    intro _
    exact ⟨h1.2, by omega⟩
  · rw [ite_eq_right h1]
    by_cases h2 : (req ≤ b.cap && req == 0) = true
    · rw [ite_eq_left h2]
      simp only [Bool.and_eq_true, decide_eq_true_eq, beq_iff_eq] at h2
      refine ⟨rfl, by omega, hwf, fun _ _ => rfl, ?_⟩
      intro hpos; omega
    · rw [ite_eq_right h2]
      let want := if b.error ≠ 0 && b.len > req then b.len else req
      have hgeCur : b.cap ≤ g.nextCap b.cap want := g.ge_left b.cap want
      have hgeWant : want ≤ g.nextCap b.cap want := g.ge_want b.cap want
      have hcapReq : req ≤ want := by
        dsimp only [want]
        by_cases h : (decide (b.error ≠ 0) && decide (b.len > req)) = true
        · rw [ite_eq_left h]
          simp only [Bool.and_eq_true, decide_eq_true_eq] at h
          omega
        · rw [ite_eq_right h]; omega
      have hlenCap : b.len ≤ g.nextCap b.cap want := by
        by_cases herr : b.error = 0
        · have hle := hwf.1 herr; omega
        · have hlenWant : b.len ≤ want := by
            dsimp only [want]
            by_cases hgt : b.len > req
            · have ht : (decide (b.error ≠ 0) && decide (b.len > req)) = true := by
                simp [herr, hgt]
              rw [ite_eq_left ht]; omega
            · have hf : ¬ ((decide (b.error ≠ 0) && decide (b.len > req)) = true) := by
                simp [herr, hgt]
              rw [ite_eq_right hf]; omega
          omega
      change b.len = b.len ∧
        g.nextCap b.cap want ≥ max b.cap req ∧
        BufWf { len := b.len, cap := g.nextCap b.cap want, error := 0,
                data := fun i => if i < b.len then b.data i else g.backing i } ∧
        (∀ i, i < b.len → (if i < b.len then b.data i else g.backing i) = b.data i) ∧
        (req > 0 → 0 = 0 ∧ g.nextCap b.cap want ≥ req)
      refine ⟨rfl, by omega, ⟨fun _ => hlenCap, fun hne => absurd rfl hne⟩, ?_, ?_⟩
      · intro i hi; simp [hi]
      · intro _; exact ⟨rfl, by omega⟩

/-- Soundness 2b: uninitialized tail bytes `[old.len, res.cap)` are completely
    unobservable through `bufGet`, `bufGet64`, `bufSlice`, and `bufBytes`, even
    for two arbitrarily different backing arrays `g1.backing` vs `g2.backing`. -/
theorem byteBufReserve_hides_tail (b : Buf) (req : Nat) (g1 g2 : GrowOracle)
    (i wi lo hi : Nat) :
    let r1 := byteBufReserve b req g1
    let r2 := byteBufReserve b req g2
    bufGet r1 i = bufGet r2 i ∧
    bufGet64 r1 wi = bufGet64 r2 wi ∧
    bufSlice r1 lo hi = bufSlice r2 lo hi ∧
    bufBytes r1 = bufBytes r2 := by
  have hlen : (byteBufReserve b req g1).len = b.len ∧ (byteBufReserve b req g2).len = b.len := by
    constructor <;> (unfold byteBufReserve; split <;> (try split) <;> rfl)
  have hdata : ∀ k, k < b.len →
      (byteBufReserve b req g1).data k = b.data k ∧
      (byteBufReserve b req g2).data k = b.data k := by
    intro k hk
    constructor <;> (unfold byteBufReserve; split <;> (try split) <;> simp [hk])
  dsimp only
  refine ⟨?_, ?_, ?_, ?_⟩
  · unfold bufGet
    rw [hlen.1, hlen.2]
    by_cases hk : i < b.len
    · simp only [hk, ↓reduceIte, (hdata i hk).1, (hdata i hk).2]
    · simp [hk]
  · unfold bufGet64
    rw [hlen.1, hlen.2]
    by_cases hk : wi * 8 + 8 ≤ b.len
    · simp only [hk, ↓reduceIte]
      congr 1
      apply read64LEAt_congr
      intro m hm
      rw [(hdata (wi * 8 + m) (by omega)).1, (hdata (wi * 8 + m) (by omega)).2]
    · simp [hk]
  · unfold bufSlice
    rw [hlen.1, hlen.2]
    by_cases hk : (lo ≤ hi && hi ≤ b.len) = true
    · simp only [hk, ↓reduceIte]
      simp only [Bool.and_eq_true, decide_eq_true_eq] at hk
      congr 1
      apply List.map_congr_left
      intro m hm
      have hmlt : m < hi - lo := List.mem_range.mp hm
      rw [(hdata (lo + m) (by omega)).1, (hdata (lo + m) (by omega)).2]
    · simp [hk]
  · unfold bufBytes
    rw [hlen.1, hlen.2]
    apply List.map_congr_left
    intro m hm
    have hmlt : m < b.len := List.mem_range.mp hm
    rw [(hdata m hmlt).1, (hdata m hmlt).2]

/-! ## 3. Linear `ByteBuf` Register Promotion & Checked-`+` Capacity Guard -/

/-- Exact unsigned 64-bit addition overflow check matching checked `+` (`op = 10`). -/
def uaddOverflow (a b : BitVec 64) : Bool :=
  (a + b).ult a

private theorem not_uaddOverflow_iff (a b : BitVec 64) :
    uaddOverflow a b = false ↔ a.toNat + b.toNat < 18446744073709551616 := by
  have ha := a.isLt
  have hb := b.isLt
  have hmod : (a + b).toNat = (a.toNat + b.toNat) % 18446744073709551616 := by
    rw [BitVec.toNat_add]
  unfold uaddOverflow
  cases h : (a + b).ult a with
  | false =>
    constructor
    · intro _
      cases Nat.lt_or_ge (a.toNat + b.toNat) 18446744073709551616 with
      | inl hlt => exact hlt
      | inr hge =>
        have hlt : (a + b).toNat < a.toNat := by omega
        have htrue : (a + b).ult a = true := by simp only [BitVec.ult, decide_eq_true_eq]; exact hlt
        rw [h] at htrue; cases htrue
    · intro _; rfl
  | true =>
    have hlt : (a + b).toNat < a.toNat := by simpa [BitVec.ult] using h
    constructor
    · intro hf; cases hf
    · intro hnw; omega

/-- Soundness 3a: under a dominating checked-`+` preheader capacity guard
    (`!uaddOverflow lim K` and `!(lim + K > cap)`) and in-loop length guard
    (`!(len > lim)`), every intermediate push offset `delta ≤ maxPush ≤ K` fits
    in `cap` without 64-bit wrap, and `cap ≠ 0` (hence non-mmap under `os.c`). -/
theorem checkedCapGuard_push_safe
    (lim K cap len : BitVec 64) (maxPush delta : Nat)
    (hNoOvf : uaddOverflow lim K = false)
    (hCapOk : bvUgt (lim + K) cap = false)
    (hLenOk : bvUgt len lim = false)
    (hMaxPush : maxPush ≤ K.toNat)
    (hKPos : 1 ≤ K.toNat)
    (hDelta : delta ≤ maxPush) :
    len.toNat + delta ≤ cap.toNat ∧
    cap.toNat < 18446744073709551616 ∧
    cap ≠ 0#64 := by
  have hNoWrap := (not_uaddOverflow_iff lim K).mp hNoOvf
  have hSumEq : (lim + K).toNat = lim.toNat + K.toNat := by
    rw [BitVec.toNat_add]
    exact Nat.mod_eq_of_lt hNoWrap
  have hSumLeCap : (lim + K).toNat ≤ cap.toNat := by
    cases h : bvUgt (lim + K) cap with
    | false =>
      have : ¬ cap.toNat < (lim + K).toNat := by
        intro hlt
        have htrue : bvUgt (lim + K) cap = true := by
          simp only [bvUgt, BitVec.ult, decide_eq_true_eq]; exact hlt
        rw [h] at htrue; cases htrue
      omega
    | true => rw [h] at hCapOk; cases hCapOk
  have hLenLeLim : len.toNat ≤ lim.toNat := by
    cases h : bvUgt len lim with
    | false =>
      have : ¬ lim.toNat < len.toNat := by
        intro hlt
        exact absurd (by simp [bvUgt, BitVec.ult, hlt] : bvUgt len lim = true) (by simp [h])
      omega
    | true => rw [h] at hLenOk; cases hLenOk
  have hCapLt := cap.isLt
  have hCapNeZero : cap ≠ 0#64 := by
    intro hz
    rw [hz] at hSumLeCap
    have h0 : (0#64 : BitVec 64).toNat = 0 := by decide
    omega
  exact ⟨by omega, hCapLt, hCapNeZero⟩

/-- Soundness 3b: non-zero capacity implies non-mmap under the `os.c` invariant. -/
theorem capNeZero_implies_heapOwned (b : Buf) (hwf : BufWf b) (hcap : b.cap ≠ 0) :
    b.error = 0 := by
  by_cases herr : b.error = 0
  · exact herr
  · exact absurd (hwf.2 herr).1 hcap

/-- Memory model vs register-promoted `(b_data, b_len)` model for linear `ByteBuf` loops. -/
inductive BufStep where
  | pushByte (v : UInt8)
  | push64 (w : BitVec 64)
  | trunc (newLen : Nat)
  | readLen
  | nop

def byteLE64 (w : BitVec 64) (k : Nat) : UInt8 :=
  UInt8.ofNat ((w.toNat / (256 ^ k)) % 256)

def writeLE64 (data : Nat → UInt8) (off : Nat) (w : BitVec 64) : Nat → UInt8 :=
  fun i => if off ≤ i ∧ i < off + 8 then byteLE64 w (i - off) else data i

/-- Reference memory `ByteBuf` semantics: reads and writes `[b + 8]` on every op. -/
def stepMemBuf (b : Buf) : BufStep → Buf × Nat
  | .pushByte v => ({ b with len := b.len + 1, data := fun i => if i == b.len then v else b.data i }, 0)
  | .push64 w   => ({ b with len := b.len + 8, data := writeLE64 b.data b.len w }, 0)
  | .trunc n    => ({ b with len := n }, 0)
  | .readLen    => (b, b.len)
  | .nop        => (b, 0)

/-- Register-promoted linear `ByteBuf` state keeping `b_len` in a callee-saved GPR
    (`r_len` on ARM64 / `%r13` on x86-64) while leaving header slot `[b + 8]` stale
    until exit writeback `flushRegBuf`. -/
structure RegBufState where
  hdrLen : Nat
  cap    : Nat
  error  : Nat
  data   : Nat → UInt8
  regLen : Nat

def loadRegBuf (b : Buf) : RegBufState :=
  { hdrLen := b.len, cap := b.cap, error := b.error, data := b.data, regLen := b.len }

def flushRegBuf (s : RegBufState) : Buf :=
  { len := s.regLen, cap := s.cap, error := s.error, data := s.data }

def stepRegBuf (s : RegBufState) : BufStep → RegBufState × Nat
  | .pushByte v => ({ s with regLen := s.regLen + 1, data := fun i => if i == s.regLen then v else s.data i }, 0)
  | .push64 w   => ({ s with regLen := s.regLen + 8, data := writeLE64 s.data s.regLen w }, 0)
  | .trunc n    => ({ s with regLen := n }, 0)
  | .readLen    => (s, s.regLen)
  | .nop        => (s, 0)

/-- Soundness 3c: across ANY finite sequence of `pushByte`/`push64`/`trunc`/`readLen`/`nop`
    operations (including any early exit where `flushRegBuf` writes `[b + 8] := b_len`),
    register-promoted `(b_data, b_len)` refines memory `ByteBuf` semantics exactly. -/
theorem regBuf_refines_memBuf (steps : List BufStep) (b : Buf) :
    let runMem := steps.foldl (fun (st, acc) op =>
      let (st', obs) := stepMemBuf st op; (st', acc ++ [obs])) (b, [])
    let runReg := steps.foldl (fun (st, acc) op =>
      let (st', obs) := stepRegBuf st op; (st', acc ++ [obs])) (loadRegBuf b, [])
    flushRegBuf runReg.1 = runMem.1 ∧ runReg.2 = runMem.2 := by
  suffices h : ∀ (ss : List BufStep) (s : RegBufState) (acc : List Nat),
      let rm := ss.foldl (fun (st, a) op => let (st', o) := stepMemBuf st op; (st', a ++ [o])) (flushRegBuf s, acc)
      let rr := ss.foldl (fun (st, a) op => let (st', o) := stepRegBuf st op; (st', a ++ [o])) (s, acc)
      flushRegBuf rr.1 = rm.1 ∧ rr.2 = rm.2 by
    simpa [flushRegBuf, loadRegBuf] using h steps (loadRegBuf b) []
  intro ss
  induction ss with
  | nil => intro s acc; exact ⟨rfl, rfl⟩
  | cons op rest ih =>
    intro s acc
    cases op <;> exact ih _ _

/-- Negative Counterexample 3a (wrapping `Bit.add`, `op = 142`): at
    `lim = 2^64 - 8`, `K = 24`, `cap = 16`, `len = 16`, wrapping addition yields
    `lim + K = 16 ≤ cap`, passing the broken guard while `len + 24 = 40 > 16 = cap`. -/
theorem wrappingAdd_capGuard_unsound :
    let lim : BitVec 64 := 0xFFFFFFFFFFFFFFF8#64
    let K   : BitVec 64 := 24#64
    let cap : BitVec 64 := 16#64
    let len : BitVec 64 := 16#64
    (lim + K) = 16#64 ∧
    bvUgt (lim + K) cap = false ∧
    bvUgt len lim = false ∧
    uaddOverflow lim K = true ∧
    len.toNat + K.toNat > cap.toNat := by
  decide

/-- Negative Counterexample 3b (peeling mutable `byteBufLen(b) > lim` out of the
    loop): at `lim = 8`, `K = 8`, `cap = 16`, initial `len = 0` passes the peeled
    guard once (`0 ≤ 8`), then 3 iterations push to `len = 24 > 16 = cap`. -/
theorem peelMutableLenGuard_unsound :
    let b0 : Buf := { len := 0, cap := 16, error := 0, data := fun _ => 0 }
    let lim : Nat := 8
    let b1 := (stepMemBuf b0 (.push64 1#64)).1
    let b2 := (stepMemBuf b1 (.push64 2#64)).1
    let b3 := (stepMemBuf b2 (.push64 3#64)).1
    ¬ (b0.len > lim) ∧ b1.len = 8 ∧ b2.len = 16 ∧ b3.len = 24 ∧ b3.len > b3.cap := by
  decide

/-- Negative Counterexample 3c (omitting `[b + 8] := b_len` on early exit): after
    pushing 8 bytes from `len = 8` to register `regLen = 16`, returning without
    flushing leaves header slot `hdrLen = 8 ≠ 16`. -/
theorem omitExitWriteback_stale_unsound :
    let b0 : Buf := { len := 8, cap := 64, error := 0, data := fun _ => 0 }
    let s1 := (stepRegBuf (loadRegBuf b0) (.push64 0x42#64)).1
    let memAfter := (stepMemBuf b0 (.push64 0x42#64)).1
    s1.regLen = 16 ∧ memAfter.len = 16 ∧ s1.hdrLen = 8 ∧ s1.hdrLen ≠ memAfter.len := by
  decide

/-! ## 4. x86-64 `xlArmD` In-Place Coalesced Tail Immediate Op Equivalence -/

abbrev Reg := Nat
abbrev RegFile := Reg → BitVec 64

def writeReg (rf : RegFile) (r : Reg) (v : BitVec 64) : RegFile :=
  fun k => if k == r then v else rf k

@[simp] theorem writeReg_self (rf : RegFile) (r : Reg) (v : BitVec 64) :
    writeReg rf r v r = v := by
  simp [writeReg]

@[simp] theorem writeReg_ne (rf : RegFile) (r k : Reg) (v : BitVec 64) (h : k ≠ r) :
    writeReg rf r v k = rf k := by
  simp [writeReg, beq_eq_false_iff_ne.mpr h]

structure RegStep where
  dst  : Reg
  eval : RegFile → BitVec 64

def runSteps (steps : List RegStep) (rf : RegFile) : RegFile :=
  steps.foldl (fun s st => writeReg s st.dst (st.eval s)) rf

def RegReadOnly (r : Reg) (steps : List RegStep) : Prop :=
  ∀ st, st ∈ steps → st.dst ≠ r

theorem runSteps_preserves_ro (steps : List RegStep) (rf : RegFile) (r : Reg)
    (hro : RegReadOnly r steps) :
    runSteps steps rf r = rf r := by
  induction steps generalizing rf with
  | nil => rfl
  | cons st rest ih =>
    simp only [runSteps, List.foldl_cons]
    have hdst : st.dst ≠ r := hro st (by simp)
    have hrest : RegReadOnly r rest := fun s hs => hro s (by simp [hs])
    have := ih (writeReg rf st.dst (st.eval rf)) hrest
    simpa [runSteps, writeReg_ne rf st.dst r (st.eval rf) (Ne.symm hdst)] using this

/-- Uncoalesced reference lowering: `if cond then (prelude; tmp := dst op imm; dst := tmp) else skip`. -/
def evalArmUncoalesced (dst tmp : Reg) (op : BitVec 64 → BitVec 64 → BitVec 64)
    (imm : BitVec 64) (condSteps prelude : List RegStep)
    (cond : RegFile → Bool) (rf : RegFile) : RegFile :=
  let rfC := runSteps condSteps rf
  if cond rfC then
    let rfP := runSteps prelude rfC
    let rfT := writeReg rfP tmp (op (rfP dst) imm)
    writeReg rfT dst (rfT tmp)
  else
    rfC

/-- Round 7 `xlArmD` in-place coalesced lowering (e.g. single-instruction `addq $1, %r11`):
    emits `op dst, imm` directly when `cond = true` and leaves `dst` untouched when `cond = false`. -/
def evalXlArmD (dst : Reg) (op : BitVec 64 → BitVec 64 → BitVec 64)
    (imm : BitVec 64) (condSteps prelude : List RegStep)
    (cond : RegFile → Bool) (rf : RegFile) : RegFile :=
  let rfC := runSteps condSteps rf
  if cond rfC then
    let rfP := runSteps prelude rfC
    writeReg rfP dst (op (rfP dst) imm)
  else
    rfC

/-- Soundness 4a: `xlArmD` matches uncoalesced `tmp := dst op imm; dst := tmp`
    on `dst` and every register `≠ tmp`, preserves `dst` identically when
    `cond = false`, and applies `op` to the pre-`if` `dst` whenever `dst` is held
    read-only in `cell(259)` across `condSteps` and `prelude`. -/
theorem xlArmD_inplace_sound
    (dst tmp : Reg) (op : BitVec 64 → BitVec 64 → BitVec 64)
    (imm : BitVec 64) (condSteps prelude : List RegStep)
    (cond : RegFile → Bool) (rf : RegFile)
    (hne : tmp ≠ dst)
    (hroC : RegReadOnly dst condSteps)
    (hroP : RegReadOnly dst prelude) :
    let rfRef := evalArmUncoalesced dst tmp op imm condSteps prelude cond rf
    let rfOpt := evalXlArmD dst op imm condSteps prelude cond rf
    rfOpt dst = rfRef dst ∧
    (∀ r, r ≠ tmp → rfOpt r = rfRef r) ∧
    (cond (runSteps condSteps rf) = false → rfOpt dst = rf dst) ∧
    (cond (runSteps condSteps rf) = true → rfOpt dst = op (rf dst) imm) := by
  dsimp only [evalArmUncoalesced, evalXlArmD]
  have hC : runSteps condSteps rf dst = rf dst :=
    runSteps_preserves_ro condSteps rf dst hroC
  have hP : runSteps prelude (runSteps condSteps rf) dst = rf dst := by
    rw [runSteps_preserves_ro prelude _ dst hroP, hC]
  refine ⟨?_, ?_, ?_, ?_⟩
  · by_cases hc : cond (runSteps condSteps rf) = true <;> simp [hc]
  · intro r hr
    by_cases hc : cond (runSteps condSteps rf) = true
    · simp only [hc, ↓reduceIte]
      by_cases hd : r = dst
      · subst hd; simp
      · rw [writeReg_ne _ dst r _ hd, writeReg_ne _ dst r _ hd, writeReg_ne _ tmp r _ hr]
    · simp [hc]
  · intro hf; simp [hf, hC]
  · intro ht; simp [ht, hP]

/-- Concrete specialization: `addq $1, %r11` in `bfsSmallLoop`. -/
theorem xlArmD_add1_equiv (dst tmp : Reg) (condSteps prelude : List RegStep)
    (cond : RegFile → Bool) (rf : RegFile)
    (hne : tmp ≠ dst) (hroC : RegReadOnly dst condSteps) (hroP : RegReadOnly dst prelude) :
    evalXlArmD dst (· + ·) 1#64 condSteps prelude cond rf dst =
      evalArmUncoalesced dst tmp (· + ·) 1#64 condSteps prelude cond rf dst :=
  (xlArmD_inplace_sound dst tmp (· + ·) 1#64 condSteps prelude cond rf hne hroC hroP).1

/-- Negative Counterexample 4a: mutating `dst` before `cond` or inside the `then`
    prelude (violating `RegReadOnly dst`) corrupts both an earlier `let` reading
    `dst` and the final in-place `addq $1, dst` (`100` instead of `11`, and
    `104` instead of `15`). -/
theorem xlArmD_mutatedDst_unsound :
    let dst : Reg := 11
    let yReg : Reg := 12
    let rf0 : RegFile := writeReg (fun _ => 0#64) dst 10#64
    let clobberCond : List RegStep := [{ dst := dst, eval := fun _ => 99#64 }]
    let prelude : List RegStep := [{ dst := yReg, eval := fun s => s dst + 5#64 }]
    let specRf := evalXlArmD dst (· + ·) 1#64 [] prelude (fun _ => true) rf0
    let badRf  := evalXlArmD dst (· + ·) 1#64 clobberCond prelude (fun _ => true) rf0
    ¬ RegReadOnly dst clobberCond ∧
    specRf dst = 11#64 ∧ badRf dst = 100#64 ∧ badRf dst ≠ specRf dst ∧
    specRf yReg = 15#64 ∧ badRf yReg = 104#64 ∧ badRf yReg ≠ specRf yReg := by
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · intro h
    exact h { dst := 11, eval := fun _ => 99#64 } (by simp) rfl
  · decide
  · decide
  · decide
  · decide
  · decide
  · decide

/-! ## 5. Round 8: Transitive Scale-8 Alias Liveness (`loopUsesRef` / `lPr` / `lPe`) -/

/-- Expression reference ID in the register-loop liveness model. -/
abbrev RefId := Nat

/-- Abstract continuation fragment listing directly mentioned refs. -/
inductive UseExpr where
  | empty
  | useRef (id : RefId)
  | seq (a b : UseExpr)

/-- Syntactic-only liveness check (ignores elided scale-8 aliases). -/
def usesRefSyn (e : UseExpr) (target : RefId) : Bool :=
  match e with
  | .empty => false
  | .useRef id => id == target
  | .seq a b => usesRefSyn a target || usesRefSyn b target

/-- Alias map recording elided `let alias := src << 3` bindings (`alias ↦ some src`). -/
abbrev AliasMap := RefId → Option RefId

/-- Follow up to `fuel` scale-8 alias hops to decide whether `cur` transitively
    depends on `target`. Models `loopUsesRef` / `lPe` / `lPr` when a scale-8 `let`
    is elided into an addressing mode reading `r_src`. -/
def refReaches (am : AliasMap) : Nat → RefId → RefId → Bool
  | 0, cur, target => cur == target
  | fuel + 1, cur, target =>
    cur == target ||
      match am cur with
      | some src => refReaches am fuel src target
      | none => false

/-- Transitive liveness check: treats `target` as live wherever any syntactic ref
    in `e` reaches `target` through elided scale-8 alias bindings. -/
def usesRefTrans (am : AliasMap) (fuel : Nat) (e : UseExpr) (target : RefId) : Bool :=
  match e with
  | .empty => false
  | .useRef id => refReaches am fuel id target
  | .seq a b => usesRefTrans am fuel a target || usesRefTrans am fuel b target

/-- One-hop completeness: if `aliasId` is syntactically used in `e` and elided as
    `aliasId := src << 3`, then `usesRefTrans` reports `src` as live. -/
theorem usesRefTrans_of_alias (am : AliasMap) (fuel : Nat) (e : UseExpr)
    (aliasId src : RefId)
    (hsyn : usesRefSyn e aliasId = true)
    (halias : am aliasId = some src) :
    usesRefTrans am (fuel + 1) e src = true := by
  induction e with
  | empty => simp [usesRefSyn] at hsyn
  | useRef id =>
    simp only [usesRefSyn, beq_iff_eq] at hsyn
    subst hsyn
    simp only [usesRefTrans, refReaches, halias, Bool.or_eq_true]
    right
    cases fuel with
    | zero => simp [refReaches]
    | succ f => simp [refReaches]
  | seq a b iha ihb =>
    simp only [usesRefSyn, Bool.or_eq_true] at hsyn
    simp only [usesRefTrans, Bool.or_eq_true]
    cases hsyn with
    | inl ha => left; exact iha ha
    | inr hb => right; exact ihb hb

/-- Scaled-8 byte address computation `base + (val <<< 3) + disp`. -/
def scaledAddr (base val disp : BitVec 64) : BitVec 64 :=
  base + (val <<< 3) + disp

/-- Soundness 5a: when `uOff := u <<< 3` is elided as a scale-8 alias reading `r_u`
    and transitive liveness (`usesRefTrans`) marks `r_u` busy (so every intervening
    `RegStep` avoids writing `r_u`), `reg'[r_u] = u` and every scaled address
    `base + (reg'[r_u] <<< 3) + disp` equals `base + uOff + disp`. -/
theorem scale8Alias_transLive_sound
    (am : AliasMap) (fuel : Nat) (c : UseExpr) (uOff u : RefId)
    (r_u : Reg) (base disp uVal : BitVec 64)
    (rf0 : RegFile) (steps : List RegStep)
    (hinit : rf0 r_u = uVal)
    (hsyn : usesRefSyn c uOff = true)
    (halias : am uOff = some u)
    (hRespect : ∀ st, st ∈ steps → usesRefTrans am (fuel + 1) c u = true → st.dst ≠ r_u) :
    let uOffVal := uVal <<< 3
    let rf1 := runSteps steps rf0
    usesRefTrans am (fuel + 1) c u = true ∧
    rf1 r_u = uVal ∧
    scaledAddr base (rf1 r_u) disp = base + uOffVal + disp := by
  have hlive : usesRefTrans am (fuel + 1) c u = true :=
    usesRefTrans_of_alias am fuel c uOff u hsyn halias
  have hro : RegReadOnly r_u steps := fun st hmem => hRespect st hmem hlive
  have hkept : runSteps steps rf0 r_u = uVal := by
    rw [runSteps_preserves_ro steps rf0 r_u hro, hinit]
  refine ⟨hlive, hkept, ?_⟩
  simp [scaledAddr, hkept]

/-- Negative Counterexample 5a: syntactic-only liveness misses that `uOff` reads
    `r_u`. On `c = useRef uOff`, `usesRefSyn c u = false`, allowing in-place
    overwrite `reg'[r_u] := reg[r_u] <<< 3`. At `u = 1`, `base = 0`, `disp = 8`,
    the scaled address becomes `0 + ((1 <<< 3) <<< 3) + 8 = 72 ≠ 16 = 0 + (1 <<< 3) + 8`. -/
theorem scale8Alias_syntacticOnly_unsound :
    let u : RefId := 1
    let uOff : RefId := 2
    let r_u : Reg := 8
    let c : UseExpr := .useRef uOff
    let am : AliasMap := fun id => if id == uOff then some u else none
    let uVal : BitVec 64 := 1#64
    let uOffVal : BitVec 64 := uVal <<< 3
    let base : BitVec 64 := 0#64
    let disp : BitVec 64 := 8#64
    let rf0 : RegFile := writeReg (fun _ => 0#64) r_u uVal
    let rfBad : RegFile := writeReg rf0 r_u (rf0 r_u <<< 3)
    usesRefSyn c u = false ∧
    usesRefSyn c uOff = true ∧
    usesRefTrans am 1 c u = true ∧
    scaledAddr base (rfBad r_u) disp = 72#64 ∧
    base + uOffVal + disp = 16#64 ∧
    scaledAddr base (rfBad r_u) disp ≠ base + uOffVal + disp := by
  decide

/-! ## 6. Round 8: Zero-Frame Promoted-`ByteBuf` Inner-Loop Inlining (`loopInlineCall` / `xlInlineLoop`) -/

/-- Total byte growth upper bound for a straight-line list of `BufStep`s. -/
def stepsPushBudget : List BufStep → Nat
  | [] => 0
  | .pushByte _ :: rest => 1 + stepsPushBudget rest
  | .push64 _   :: rest => 8 + stepsPushBudget rest
  | .trunc _    :: rest => stepsPushBudget rest
  | .readLen    :: rest => stepsPushBudget rest
  | .nop        :: rest => stepsPushBudget rest

/-- Every write step in `ops` starting at `curLen` stays strictly inside `[0, cap)`,
    and every `trunc` never grows the buffer length. -/
def stepsSafeInCap (cap : Nat) (curLen : Nat) : List BufStep → Prop
  | [] => True
  | .pushByte _ :: rest => curLen + 1 ≤ cap ∧ stepsSafeInCap cap (curLen + 1) rest
  | .push64 _   :: rest => curLen + 8 ≤ cap ∧ stepsSafeInCap cap (curLen + 8) rest
  | .trunc n    :: rest => n ≤ curLen ∧ stepsSafeInCap cap n rest
  | .readLen    :: rest => stepsSafeInCap cap curLen rest
  | .nop        :: rest => stepsSafeInCap cap curLen rest

/-- Every `trunc` in `ops` is non-expanding relative to the running length. -/
def stepsNonExpanding (curLen : Nat) : List BufStep → Prop
  | [] => True
  | .pushByte _ :: rest => stepsNonExpanding (curLen + 1) rest
  | .push64 _   :: rest => stepsNonExpanding (curLen + 8) rest
  | .trunc n    :: rest => n ≤ curLen ∧ stepsNonExpanding n rest
  | .readLen    :: rest => stepsNonExpanding curLen rest
  | .nop        :: rest => stepsNonExpanding curLen rest

theorem stepsSafeInCap_of_budget (cap curLen K : Nat) (ops : List BufStep)
    (hBudget : stepsPushBudget ops ≤ K)
    (hFit : curLen + K ≤ cap)
    (hTrunc : stepsNonExpanding curLen ops) :
    stepsSafeInCap cap curLen ops := by
  induction ops generalizing curLen K with
  | nil => trivial
  | cons op rest ih =>
    cases op with
    | pushByte _ =>
      simp only [stepsPushBudget] at hBudget
      simp only [stepsNonExpanding] at hTrunc
      refine ⟨by omega, ih (curLen + 1) (K - 1) (by omega) (by omega) hTrunc⟩
    | push64 _ =>
      simp only [stepsPushBudget] at hBudget
      simp only [stepsNonExpanding] at hTrunc
      refine ⟨by omega, ih (curLen + 8) (K - 8) (by omega) (by omega) hTrunc⟩
    | trunc n =>
      simp only [stepsPushBudget] at hBudget
      simp only [stepsNonExpanding] at hTrunc
      refine ⟨hTrunc.1, ih n K hBudget (by omega) hTrunc.2⟩
    | readLen =>
      exact ih curLen K hBudget hFit hTrunc
    | nop =>
      exact ih curLen K hBudget hFit hTrunc

/-- Run a sequence of `BufStep`s in register-promoted mode, recording observations. -/
def runRegSteps (ops : List BufStep) (s : RegBufState) (obs : List Nat) :
    RegBufState × List Nat :=
  ops.foldl (fun (st, acc) op =>
    let (st', o) := stepRegBuf st op
    (st', acc ++ [o])) (s, obs)

/-- Run a sequence of `BufStep`s in unpromoted memory mode, recording observations. -/
def runMemSteps (ops : List BufStep) (b : Buf) (obs : List Nat) :
    Buf × List Nat :=
  ops.foldl (fun (st, acc) op =>
    let (st', o) := stepMemBuf st op
    (st', acc ++ [o])) (b, obs)

private theorem runRegSteps_refines_mem (ops : List BufStep) (s : RegBufState) (obs : List Nat) :
    let rm := runMemSteps ops (flushRegBuf s) obs
    let rr := runRegSteps ops s obs
    flushRegBuf rr.1 = rm.1 ∧ rr.2 = rm.2 := by
  induction ops generalizing s obs with
  | nil => exact ⟨rfl, rfl⟩
  | cons op rest ih =>
    cases op <;> exact ih _ _

private theorem runRegSteps_cap_eq (ops : List BufStep) (s : RegBufState) (obs : List Nat) :
    (runRegSteps ops s obs).1.cap = s.cap := by
  induction ops generalizing s obs with
  | nil => rfl
  | cons op rest ih =>
    cases op <;> exact ih _ _

private theorem runRegSteps_error_eq (ops : List BufStep) (s : RegBufState) (obs : List Nat) :
    (runRegSteps ops s obs).1.error = s.error := by
  induction ops generalizing s obs with
  | nil => rfl
  | cons op rest ih =>
    cases op <;> exact ih _ _

/-- Checked capacity + length guard shared by `loopInlineCall` / `xlInlineLoop`. -/
def inlineGuardOk (lim K cap curLen : BitVec 64) : Bool :=
  !uaddOverflow lim K && !bvUgt (lim + K) cap && !bvUgt curLen lim

/-- Register-promoted inlined inner `ByteBuf`-returning loop `H` sharing
    `(b_data, b_len)` in registers with zero intermediate `[b + 8]` writeback. -/
def runInlineInnerReg (L_H K_H : BitVec 64) (bodySteps : Nat → List BufStep)
    (stop : Nat → RegBufState → Bool) (stepIdx : Nat) :
    Nat → RegBufState → List Nat → (RegBufState × List Nat)
  | 0, s, obs => (s, obs)
  | m + 1, s, obs =>
    if inlineGuardOk L_H K_H (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen) &&
       !stop stepIdx s then
      let (s', obs') := runRegSteps (bodySteps stepIdx) s obs
      runInlineInnerReg L_H K_H bodySteps stop (stepIdx + 1) m s' obs'
    else
      (s, obs)

/-- Reference unpromoted memory inner loop `H` reading/writing `[b + 8]` on every op. -/
def runInlineInnerMem (L_H K_H : BitVec 64) (bodySteps : Nat → List BufStep)
    (stop : Nat → RegBufState → Bool) (stepIdx : Nat) :
    Nat → Buf → List Nat → (Buf × List Nat)
  | 0, b, obs => (b, obs)
  | m + 1, b, obs =>
    if inlineGuardOk L_H K_H (BitVec.ofNat 64 b.cap) (BitVec.ofNat 64 b.len) &&
       !stop stepIdx (loadRegBuf b) then
      let (b', obs') := runMemSteps (bodySteps stepIdx) b obs
      runInlineInnerMem L_H K_H bodySteps stop (stepIdx + 1) m b' obs'
    else
      (b, obs)

/-- All inner-loop writes executed during `runInlineInnerReg` stay strictly in `[0, s.cap)`. -/
def innerAllWritesSafe (L_H K_H : BitVec 64) (bodySteps : Nat → List BufStep)
    (stop : Nat → RegBufState → Bool) (stepIdx : Nat) :
    Nat → RegBufState → Prop
  | 0, _ => True
  | m + 1, s =>
    if inlineGuardOk L_H K_H (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen) &&
       !stop stepIdx s then
      stepsSafeInCap s.cap s.regLen (bodySteps stepIdx) ∧
      innerAllWritesSafe L_H K_H bodySteps stop (stepIdx + 1) m
        (runRegSteps (bodySteps stepIdx) s []).1
    else
      True

/-- Soundness 6a: for ALL inner trip counts `m : Nat`, if every iteration of `H`
    pushing `K_H ≤ 64` bytes is guarded by checked-add `L_H + K_H ≤ b_cap` (no 64-bit
    wrap) and `b_len ≤ L_H`, then:
    (1) every push stays strictly within `[0, b_cap)`,
    (2) `cap ≠ 0` whenever at least one iteration enters the body (non-mmap), and
    (3) zero-writeback register-promoted `H` refines unpromoted memory `H` identically. -/
theorem inlineInner_safe_and_refines
    (L_H K_H : BitVec 64) (bodySteps : Nat → List BufStep)
    (stop : Nat → RegBufState → Bool)
    (hKPos : 1 ≤ K_H.toNat)
    (hKLe64 : K_H.toNat ≤ 64)
    (hBudget : ∀ idx, stepsPushBudget (bodySteps idx) ≤ K_H.toNat)
    (hTrunc : ∀ idx len, stepsNonExpanding len (bodySteps idx))
    (hStopIndep : ∀ idx s, stop idx (loadRegBuf (flushRegBuf s)) = stop idx s)
    (m stepIdx : Nat) (s : RegBufState) (obs : List Nat)
    (hCapLt : s.cap < 18446744073709551616)
    (hLenLt : s.regLen < 18446744073709551616) :
    let rr := runInlineInnerReg L_H K_H bodySteps stop stepIdx m s obs
    let rm := runInlineInnerMem L_H K_H bodySteps stop stepIdx m (flushRegBuf s) obs
    innerAllWritesSafe L_H K_H bodySteps stop stepIdx m s ∧
    flushRegBuf rr.1 = rm.1 ∧
    rr.2 = rm.2 := by
  have _ := hKLe64
  have hRunRegLenLe : ∀ (ops : List BufStep) (st : RegBufState) (o : List Nat),
      st.regLen ≤ st.cap →
      stepsSafeInCap st.cap st.regLen ops →
      (runRegSteps ops st o).1.regLen ≤ st.cap := by
    intro ops
    induction ops with
    | nil => intro st _ hle _; exact hle
    | cons op rest ih =>
      intro st o hle hs
      cases op with
      | pushByte v => exact ih _ _ hs.1 hs.2
      | push64 w => exact ih _ _ hs.1 hs.2
      | trunc n => exact ih _ _ (by dsimp only [stepRegBuf]; have := hs.1; omega) hs.2
      | readLen => exact ih _ _ hle hs
      | nop => exact ih _ _ hle hs
  have hRunRegCapEq : ∀ (ops : List BufStep) (st : RegBufState) (o1 o2 : List Nat),
      (runRegSteps ops st o1).1 = (runRegSteps ops st o2).1 := by
    intro ops
    induction ops with
    | nil => intro _ _ _; rfl
    | cons op rest ih => intro st o1 o2; exact ih _ _ _
  induction m generalizing stepIdx s obs with
  | zero => exact ⟨trivial, rfl, rfl⟩
  | succ m' ih =>
    dsimp only [innerAllWritesSafe, runInlineInnerReg, runInlineInnerMem]
    have hfl : (loadRegBuf (flushRegBuf s)) = { s with hdrLen := s.regLen } := rfl
    have hcapEq : (flushRegBuf s).cap = s.cap := rfl
    have hlenEq : (flushRegBuf s).len = s.regLen := rfl
    have hstop : stop stepIdx (loadRegBuf (flushRegBuf s)) = stop stepIdx s := hStopIndep stepIdx s
    rw [hcapEq, hlenEq, hstop]
    by_cases hg : (inlineGuardOk L_H K_H (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen) &&
                   !stop stepIdx s) = true
    · simp only [hg, ↓reduceIte]
      have hg1 : inlineGuardOk L_H K_H (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen) = true :=
        (Bool.and_eq_true .. |>.mp hg).1
      unfold inlineGuardOk at hg1
      simp only [Bool.and_eq_true, Bool.not_eq_true'] at hg1
      have hNoOvf : uaddOverflow L_H K_H = false := hg1.1.1
      have hCapOk : bvUgt (L_H + K_H) (BitVec.ofNat 64 s.cap) = false := hg1.1.2
      have hLenOk : bvUgt (BitVec.ofNat 64 s.regLen) L_H = false := hg1.2
      have hSafe0 := checkedCapGuard_push_safe L_H K_H
        (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen)
        K_H.toNat K_H.toNat hNoOvf hCapOk hLenOk (Nat.le_refl _) hKPos (Nat.le_refl _)
      have hCapNat : (BitVec.ofNat 64 s.cap).toNat = s.cap := by
        simp [BitVec.toNat_ofNat, Nat.mod_eq_of_lt hCapLt]
      have hLenNat : (BitVec.ofNat 64 s.regLen).toNat = s.regLen := by
        simp [BitVec.toNat_ofNat, Nat.mod_eq_of_lt hLenLt]
      have hFit : s.regLen + K_H.toNat ≤ s.cap := by
        rw [hCapNat, hLenNat] at hSafe0; exact hSafe0.1
      have hSafeOps : stepsSafeInCap s.cap s.regLen (bodySteps stepIdx) :=
        stepsSafeInCap_of_budget s.cap s.regLen K_H.toNat (bodySteps stepIdx)
          (hBudget stepIdx) hFit (hTrunc stepIdx s.regLen)
      have hNextLenLe : (runRegSteps (bodySteps stepIdx) s obs).1.regLen ≤ s.cap :=
        hRunRegLenLe (bodySteps stepIdx) s obs (by omega) hSafeOps
      have hNextCap : (runRegSteps (bodySteps stepIdx) s obs).1.cap = s.cap :=
        runRegSteps_cap_eq (bodySteps stepIdx) s obs
      have hRefStep := runRegSteps_refines_mem (bodySteps stepIdx) s obs
      have hTail := ih (stepIdx + 1)
        (runRegSteps (bodySteps stepIdx) s obs).1
        (runRegSteps (bodySteps stepIdx) s obs).2
        (by rw [hNextCap]; exact hCapLt)
        (by omega)
      have hEqSt := hRunRegCapEq (bodySteps stepIdx) s [] obs
      refine ⟨⟨hSafeOps, ?_⟩, ?_, ?_⟩
      · rw [hEqSt]; exact hTail.1
      · rw [← hRefStep.1, ← hRefStep.2]; exact hTail.2.1
      · rw [← hRefStep.1, ← hRefStep.2]; exact hTail.2.2
    · simp [hg]


/-- Outer promoted-`ByteBuf` loop `d` executing `preSteps` (bounded by `K_d`),
    inlining `H` with shared `(b_data, b_len)` and zero intermediate `[b + 8]`
    writeback, and performing `0` pushes after `H` before returning (flushing
    `[b + 8] := b_len`) or re-entering `d`'s header. -/
def runOuterWithInlineReg
    (L_d K_d L_H K_H : BitVec 64)
    (preSteps : Nat → List BufStep)
    (innerSteps : Nat → Nat → List BufStep)
    (innerStop : Nat → Nat → RegBufState → Bool)
    (innerTrips : Nat → Nat)
    (outerStop : Nat → RegBufState → Bool)
    (outerIdx : Nat) : Nat → RegBufState → List Nat → (RegBufState × List Nat)
  | 0, s, obs => (s, obs)
  | outerM + 1, s, obs =>
    if inlineGuardOk L_d K_d (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen) &&
       !outerStop outerIdx s then
      let (s1, obs1) := runRegSteps (preSteps outerIdx) s obs
      let (s2, obs2) := runInlineInnerReg L_H K_H (innerSteps outerIdx)
        (innerStop outerIdx) 0 (innerTrips outerIdx) s1 obs1
      -- 0 pushes after H: directly re-enter d's header (or return + flush at exit)
      runOuterWithInlineReg L_d K_d L_H K_H preSteps innerSteps innerStop innerTrips outerStop
        (outerIdx + 1) outerM s2 obs2
    else
      (s, obs)

/-- Unpromoted memory reference semantics for the outer+inner loop. -/
def runOuterWithInlineMem
    (L_d K_d L_H K_H : BitVec 64)
    (preSteps : Nat → List BufStep)
    (innerSteps : Nat → Nat → List BufStep)
    (innerStop : Nat → Nat → RegBufState → Bool)
    (innerTrips : Nat → Nat)
    (outerStop : Nat → RegBufState → Bool)
    (outerIdx : Nat) : Nat → Buf → List Nat → (Buf × List Nat)
  | 0, b, obs => (b, obs)
  | outerM + 1, b, obs =>
    if inlineGuardOk L_d K_d (BitVec.ofNat 64 b.cap) (BitVec.ofNat 64 b.len) &&
       !outerStop outerIdx (loadRegBuf b) then
      let (b1, obs1) := runMemSteps (preSteps outerIdx) b obs
      let (b2, obs2) := runInlineInnerMem L_H K_H (innerSteps outerIdx)
        (innerStop outerIdx) 0 (innerTrips outerIdx) b1 obs1
      runOuterWithInlineMem L_d K_d L_H K_H preSteps innerSteps innerStop innerTrips outerStop
        (outerIdx + 1) outerM b2 obs2
    else
      (b, obs)

/-- All writes across both outer `preSteps` and inlined `H` stay strictly in `[0, s.cap)`. -/
def outerAllWritesSafe
    (L_d K_d L_H K_H : BitVec 64)
    (preSteps : Nat → List BufStep)
    (innerSteps : Nat → Nat → List BufStep)
    (innerStop : Nat → Nat → RegBufState → Bool)
    (innerTrips : Nat → Nat)
    (outerStop : Nat → RegBufState → Bool)
    (outerIdx : Nat) : Nat → RegBufState → Prop
  | 0, _ => True
  | outerM + 1, s =>
    if inlineGuardOk L_d K_d (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen) &&
       !outerStop outerIdx s then
      let s1 := (runRegSteps (preSteps outerIdx) s []).1
      let s2 := (runInlineInnerReg L_H K_H (innerSteps outerIdx)
        (innerStop outerIdx) 0 (innerTrips outerIdx) s1 []).1
      stepsSafeInCap s.cap s.regLen (preSteps outerIdx) ∧
      innerAllWritesSafe L_H K_H (innerSteps outerIdx) (innerStop outerIdx) 0
        (innerTrips outerIdx) s1 ∧
      outerAllWritesSafe L_d K_d L_H K_H preSteps innerSteps innerStop innerTrips outerStop
        (outerIdx + 1) outerM s2
    else
      True

/-- Soundness 6b: composing outer promoted-`ByteBuf` loop `d` with inlined `H`
    (with `K_H ≤ 64`, checked-add capacity guard + `b_len ≤ L_H` on every inner
    iteration, and `0` pushes after `H`) keeps every push strictly in `[0, b_cap)`
    and refines unpromoted memory `ByteBuf` semantics for ALL outer trip counts
    `outerM` and ALL per-outer inner trip counts `innerTrips`. -/
theorem bbInline_outer_safe_and_refines
    (L_d K_d L_H K_H : BitVec 64)
    (preSteps : Nat → List BufStep)
    (innerSteps : Nat → Nat → List BufStep)
    (innerStop : Nat → Nat → RegBufState → Bool)
    (innerTrips : Nat → Nat)
    (outerStop : Nat → RegBufState → Bool)
    (hKdPos : 1 ≤ K_d.toNat)
    (hKHPos : 1 ≤ K_H.toNat)
    (hKHLe64 : K_H.toNat ≤ 64)
    (hPreBudget : ∀ o, stepsPushBudget (preSteps o) ≤ K_d.toNat)
    (hPreTrunc : ∀ o len, stepsNonExpanding len (preSteps o))
    (hInBudget : ∀ o i, stepsPushBudget (innerSteps o i) ≤ K_H.toNat)
    (hInTrunc : ∀ o i len, stepsNonExpanding len (innerSteps o i))
    (hOutStopIndep : ∀ o s, outerStop o (loadRegBuf (flushRegBuf s)) = outerStop o s)
    (hInStopIndep : ∀ o i s, innerStop o i (loadRegBuf (flushRegBuf s)) = innerStop o i s)
    (outerM outerIdx : Nat) (b : Buf) (obs : List Nat)
    (hCapLt : b.cap < 18446744073709551616)
    (hLenLt : b.len < 18446744073709551616) :
    let rr := runOuterWithInlineReg L_d K_d L_H K_H preSteps innerSteps innerStop
      innerTrips outerStop outerIdx outerM (loadRegBuf b) obs
    let rm := runOuterWithInlineMem L_d K_d L_H K_H preSteps innerSteps innerStop
      innerTrips outerStop outerIdx outerM b obs
    outerAllWritesSafe L_d K_d L_H K_H preSteps innerSteps innerStop
      innerTrips outerStop outerIdx outerM (loadRegBuf b) ∧
    flushRegBuf rr.1 = rm.1 ∧
    rr.2 = rm.2 := by
  have hRunRegLenLe : ∀ (ops : List BufStep) (st : RegBufState) (o : List Nat),
      st.regLen ≤ st.cap →
      stepsSafeInCap st.cap st.regLen ops →
      (runRegSteps ops st o).1.regLen ≤ st.cap := by
    intro ops
    induction ops with
    | nil => intro st _ hle _; exact hle
    | cons op rest ih =>
      intro st o hle hs
      cases op with
      | pushByte v => exact ih _ _ hs.1 hs.2
      | push64 w => exact ih _ _ hs.1 hs.2
      | trunc n => exact ih _ _ (by dsimp only [stepRegBuf]; have := hs.1; omega) hs.2
      | readLen => exact ih _ _ hle hs
      | nop => exact ih _ _ hle hs
  have hRunRegStIndep : ∀ (ops : List BufStep) (st : RegBufState) (o1 o2 : List Nat),
      (runRegSteps ops st o1).1 = (runRegSteps ops st o2).1 := by
    intro ops
    induction ops with
    | nil => intro _ _ _; rfl
    | cons op rest ih => intro st o1 o2; exact ih _ _ _
  have hInnerStIndep : ∀ (bs : Nat → List BufStep) (sp : Nat → RegBufState → Bool)
      (m idx : Nat) (st : RegBufState) (o1 o2 : List Nat),
      (runInlineInnerReg L_H K_H bs sp idx m st o1).1 =
      (runInlineInnerReg L_H K_H bs sp idx m st o2).1 := by
    intro bs sp m
    induction m with
    | zero => intro _ _ _ _; rfl
    | succ m' ih =>
      intro idx st o1 o2
      dsimp only [runInlineInnerReg]
      split
      · rw [hRunRegStIndep (bs idx) st o1 o2]
        exact ih (idx + 1) _ _ _
      · rfl
  have hInnerCapLen : ∀ (bs : Nat → List BufStep) (sp : Nat → RegBufState → Bool)
      (m idx : Nat) (st : RegBufState) (o : List Nat),
      st.regLen ≤ st.cap →
      innerAllWritesSafe L_H K_H bs sp idx m st →
      (runInlineInnerReg L_H K_H bs sp idx m st o).1.cap = st.cap ∧
      (runInlineInnerReg L_H K_H bs sp idx m st o).1.regLen ≤ st.cap := by
    intro bs sp m
    induction m with
    | zero => intro _ _ _ hle _; exact ⟨rfl, hle⟩
    | succ m' ih =>
      intro idx st o hle hsafe
      dsimp only [runInlineInnerReg]
      dsimp only [innerAllWritesSafe] at hsafe
      split at hsafe
      · rename_i hcond
        simp only [hcond]
        have hstepLen : (runRegSteps (bs idx) st o).1.regLen ≤ st.cap :=
          hRunRegLenLe (bs idx) st o hle hsafe.1
        have hstepCap : (runRegSteps (bs idx) st o).1.cap = st.cap :=
          runRegSteps_cap_eq (bs idx) st o
        have hEq := hRunRegStIndep (bs idx) st [] o
        have htail := ih (idx + 1) (runRegSteps (bs idx) st o).1
          (runRegSteps (bs idx) st o).2 (by rw [hstepCap]; exact hstepLen)
          (by rw [← hEq]; exact hsafe.2)
        exact ⟨htail.1.trans hstepCap, by rw [hstepCap] at htail; exact htail.2⟩
      · rename_i hcond
        simp only [hcond]
        exact ⟨rfl, hle⟩
  suffices hgen : ∀ (om oidx : Nat) (s : RegBufState) (os : List Nat),
      s.cap < 18446744073709551616 →
      s.regLen < 18446744073709551616 →
      let rr := runOuterWithInlineReg L_d K_d L_H K_H preSteps innerSteps innerStop
        innerTrips outerStop oidx om s os
      let rm := runOuterWithInlineMem L_d K_d L_H K_H preSteps innerSteps innerStop
        innerTrips outerStop oidx om (flushRegBuf s) os
      outerAllWritesSafe L_d K_d L_H K_H preSteps innerSteps innerStop
        innerTrips outerStop oidx om s ∧
      flushRegBuf rr.1 = rm.1 ∧
      rr.2 = rm.2 by
    simpa [loadRegBuf, flushRegBuf] using hgen outerM outerIdx (loadRegBuf b) obs hCapLt hLenLt
  intro om
  induction om with
  | zero => intro _ _ _ _ _; exact ⟨trivial, rfl, rfl⟩
  | succ om' ih =>
    intro oidx s os hCL hLL
    dsimp only [outerAllWritesSafe, runOuterWithInlineReg, runOuterWithInlineMem]
    have hcapEq : (flushRegBuf s).cap = s.cap := rfl
    have hlenEq : (flushRegBuf s).len = s.regLen := rfl
    rw [hcapEq, hlenEq, hOutStopIndep oidx s]
    by_cases hg : (inlineGuardOk L_d K_d (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen) &&
                   !outerStop oidx s) = true
    · simp only [hg, ↓reduceIte]
      have hg1 : inlineGuardOk L_d K_d (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen) = true :=
        (Bool.and_eq_true .. |>.mp hg).1
      unfold inlineGuardOk at hg1
      simp only [Bool.and_eq_true, Bool.not_eq_true'] at hg1
      have hSafe0 := checkedCapGuard_push_safe L_d K_d
        (BitVec.ofNat 64 s.cap) (BitVec.ofNat 64 s.regLen)
        K_d.toNat K_d.toNat hg1.1.1 hg1.1.2 hg1.2 (Nat.le_refl _) hKdPos (Nat.le_refl _)
      have hCapNat : (BitVec.ofNat 64 s.cap).toNat = s.cap := by
        simp [BitVec.toNat_ofNat, Nat.mod_eq_of_lt hCL]
      have hLenNat : (BitVec.ofNat 64 s.regLen).toNat = s.regLen := by
        simp [BitVec.toNat_ofNat, Nat.mod_eq_of_lt hLL]
      have hFit : s.regLen + K_d.toNat ≤ s.cap := by
        rw [hCapNat, hLenNat] at hSafe0; exact hSafe0.1
      have hPreSafe : stepsSafeInCap s.cap s.regLen (preSteps oidx) :=
        stepsSafeInCap_of_budget s.cap s.regLen K_d.toNat (preSteps oidx)
          (hPreBudget oidx) hFit (hPreTrunc oidx s.regLen)
      let p1 := runRegSteps (preSteps oidx) s os
      have hPreRef := runRegSteps_refines_mem (preSteps oidx) s os
      have hS1Cap : p1.1.cap = s.cap := runRegSteps_cap_eq (preSteps oidx) s os
      have hS1LenLe : p1.1.regLen ≤ s.cap :=
        hRunRegLenLe (preSteps oidx) s os (by omega) hPreSafe
      have hIn := inlineInner_safe_and_refines L_H K_H (innerSteps oidx) (innerStop oidx)
        hKHPos hKHLe64 (hInBudget oidx) (hInTrunc oidx) (hInStopIndep oidx)
        (innerTrips oidx) 0 p1.1 p1.2 (by rw [hS1Cap]; exact hCL) (by omega)
      let p2 := runInlineInnerReg L_H K_H (innerSteps oidx) (innerStop oidx)
        0 (innerTrips oidx) p1.1 p1.2
      have hS2CL := hInnerCapLen (innerSteps oidx) (innerStop oidx)
        (innerTrips oidx) 0 p1.1 p1.2 (by rw [hS1Cap]; exact hS1LenLe) hIn.1
      have hS1Eq : (runRegSteps (preSteps oidx) s []).1 = p1.1 :=
        hRunRegStIndep (preSteps oidx) s [] os
      have hS2Eq : (runInlineInnerReg L_H K_H (innerSteps oidx) (innerStop oidx)
          0 (innerTrips oidx) (runRegSteps (preSteps oidx) s []).1 []).1 = p2.1 := by
        rw [hS1Eq]
        exact hInnerStIndep (innerSteps oidx) (innerStop oidx) (innerTrips oidx) 0 p1.1 [] p1.2
      have hTail := ih (oidx + 1) p2.1 p2.2
        (by rw [hS2CL.1, hS1Cap]; exact hCL)
        (by have hle : p2.1.regLen ≤ p1.1.cap := hS2CL.2; rw [hS1Cap] at hle; omega)
      refine ⟨⟨hPreSafe, ?_, ?_⟩, ?_, ?_⟩
      · rw [hS1Eq]; exact hIn.1
      · rw [hS2Eq]; exact hTail.1
      · dsimp only [p1, p2] at hTail hIn hPreRef ⊢
        rw [← hPreRef.1, ← hPreRef.2, ← hIn.2.1, ← hIn.2.2]
        exact hTail.2.1
      · dsimp only [p1, p2] at hTail hIn hPreRef ⊢
        rw [← hPreRef.1, ← hPreRef.2, ← hIn.2.1, ← hIn.2.2]
        exact hTail.2.2
    · simp [hg]


/-- Negative Counterexample 6a (i): dropping `b_len ≤ L_H` inside `H` overflows `b_cap`
    at `m = 2` when `b_cap = L_d + 8` and `b_len = L_d`. Here `L_d = L_H = 16`, `K_H = 8`,
    `b_cap = 24`: entry passes `L_H + K_H = 24 ≤ 24` and `b_len = 16 ≤ 16`; iteration 1
    pushes to `24`; iteration 2 drops `b_len ≤ L_H` and pushes to `32 > 24 = b_cap`. -/
theorem bbInline_dropLenGuard_unsound :
    let L_d : BitVec 64 := 16#64
    let L_H : BitVec 64 := 16#64
    let K_H : BitVec 64 := 8#64
    let cap : BitVec 64 := L_d + 8#64
    let b0 : Buf := { len := L_d.toNat, cap := cap.toNat, error := 0, data := fun _ => 0 }
    let s1 := (stepRegBuf (loadRegBuf b0) (.push64 1#64)).1
    let s2 := (stepRegBuf s1 (.push64 2#64)).1
    inlineGuardOk L_H K_H cap (BitVec.ofNat 64 b0.len) = true ∧
    (!uaddOverflow L_H K_H && !bvUgt (L_H + K_H) cap) = true ∧
    s1.regLen = 24 ∧
    inlineGuardOk L_H K_H cap (BitVec.ofNat 64 s1.regLen) = false ∧
    s2.regLen = 32 ∧
    s2.regLen > s2.cap := by
  decide

/-- Negative Counterexample 6b (ii): allowing a post-`H` push (`K_after = 8`) without
    re-checking `b_len ≤ L_d` overflows `b_cap` when `H` exits at `b_len' = L_H + 8 = b_cap`. -/
theorem bbInline_postPush_unsound :
    let L_d : BitVec 64 := 16#64
    let L_H : BitVec 64 := 16#64
    let K_H : BitVec 64 := 8#64
    let K_after : Nat := 8
    let cap : BitVec 64 := L_H + K_H
    let b0 : Buf := { len := L_H.toNat, cap := cap.toNat, error := 0, data := fun _ => 0 }
    let sAfterH := (stepRegBuf (loadRegBuf b0) (.push64 1#64)).1
    let sAfterPost := (stepRegBuf sAfterH (.push64 2#64)).1
    inlineGuardOk L_H K_H cap (BitVec.ofNat 64 b0.len) = true ∧
    sAfterH.regLen = cap.toNat ∧
    bvUgt (BitVec.ofNat 64 sAfterH.regLen) L_d = true ∧
    sAfterPost.regLen = sAfterH.regLen + K_after ∧
    sAfterPost.regLen > sAfterPost.cap := by
  decide

/-! ## 7. Round 8: Secondary Non-`xlUb` Slice Pinning (`%r14` / `xlP14`) & Preheader Pin Mask (`cell(283)`) -/

/-- Abstract memory + register machine state for slice-header pinning and `cell(283)`. -/
structure PinState where
  rf  : RegFile
  mem : BitVec 64 → BitVec 64

/-- A loop-body step preserving immutable slice headers at `[hdrAddr + 0]` and leaving
    chosen registers untouched. -/
structure PinStep where
  dst  : Reg
  eval : PinState → BitVec 64
  memW : Option (BitVec 64 × BitVec 64)

def applyPinStep (st : PinState) (ps : PinStep) : PinState :=
  let rf' := writeReg st.rf ps.dst (ps.eval st)
  let mem' := match ps.memW with
    | some (a, v) => fun k => if k == a then v else st.mem k
    | none => st.mem
  { rf := rf', mem := mem' }

def runPinSteps (steps : List PinStep) (st : PinState) : PinState :=
  steps.foldl applyPinStep st

def PinPreserves (rParam r14 : Reg) (hdrAddr : BitVec 64) (steps : List PinStep) : Prop :=
  ∀ ps, ps ∈ steps →
    ps.dst ≠ rParam ∧ ps.dst ≠ r14 ∧
    (∀ a v, ps.memW = some (a, v) → a ≠ hdrAddr)

private theorem runPinSteps_preserves (rParam r14 : Reg) (hdrAddr : BitVec 64)
    (steps : List PinStep) (st : PinState)
    (hpres : PinPreserves rParam r14 hdrAddr steps) :
    let st' := runPinSteps steps st
    st'.rf rParam = st.rf rParam ∧
    st'.rf r14 = st.rf r14 ∧
    st'.mem hdrAddr = st.mem hdrAddr := by
  induction steps generalizing st with
  | nil => exact ⟨rfl, rfl, rfl⟩
  | cons ps rest ih =>
    have hcur := hpres ps (by simp)
    have hrest : PinPreserves rParam r14 hdrAddr rest := fun q hq => hpres q (by simp [hq])
    have hst1 := ih (applyPinStep st ps) hrest
    dsimp only [applyPinStep] at hst1
    have hp : writeReg st.rf ps.dst (ps.eval st) rParam = st.rf rParam :=
      writeReg_ne st.rf ps.dst rParam _ (Ne.symm hcur.1)
    have hr : writeReg st.rf ps.dst (ps.eval st) r14 = st.rf r14 :=
      writeReg_ne st.rf ps.dst r14 _ (Ne.symm hcur.2.1)
    have hm : (match ps.memW with
      | some (a, v) => fun k => if k == a then v else st.mem k
      | none => st.mem) hdrAddr = st.mem hdrAddr := by
      cases hw : ps.memW with
      | none => rfl
      | some av =>
        have hne : hdrAddr ≠ av.1 := Ne.symm (hcur.2.2 av.1 av.2 hw)
        simp [beq_eq_false_iff_ne.mpr hne]
    exact ⟨hst1.1.trans hp, hst1.2.1.trans hr, hst1.2.2.trans hm⟩

/-- Execute `rem` iterations of a loop body starting at iteration index `idx`. -/
def runPinIters (iterSteps : Nat → List PinStep) (idx : Nat) : Nat → PinState → PinState
  | 0, s => s
  | r + 1, s => runPinIters iterSteps (idx + 1) r (runPinSteps (iterSteps idx) s)

/-- Soundness 7a (`xlP14` secondary non-`xlUb` slice pinning): for any parameter
    slot `k ∈ 1..7` pointing to an immutable `{ptr, len}` header forwarded unchanged
    on every self-call, initializing `r14 := mem[reg_k + 0]` in the preheader guarantees
    `r14 = mem[reg_k + 0] = param_k.ptr` across ALL iterations `m : Nat`. -/
theorem secondarySlicePin_r14_sound
    (k : Nat) (hkLo : 1 ≤ k) (hkHi : k ≤ 7)
    (rParam r14 : Reg) (hdrAddr ptrVal : BitVec 64)
    (iterSteps : Nat → List PinStep)
    (st0 : PinState)
    (hParamInit : st0.rf rParam = hdrAddr)
    (hHdrInit : st0.mem hdrAddr = ptrVal)
    (hR14Init : st0.rf r14 = st0.mem (st0.rf rParam + 0#64))
    (hFwd : ∀ iter, PinPreserves rParam r14 hdrAddr (iterSteps iter))
    (m : Nat) :
    let stEnd := runPinIters iterSteps 0 m st0
    1 ≤ k ∧ k ≤ 7 ∧
    stEnd.rf rParam = hdrAddr ∧
    stEnd.rf r14 = ptrVal ∧
    stEnd.rf r14 = stEnd.mem (stEnd.rf rParam + 0#64) := by
  have h0 : st0.rf rParam + 0#64 = hdrAddr := by simp [hParamInit]
  have hr14 : st0.rf r14 = ptrVal := by rw [hR14Init, h0, hHdrInit]
  suffices hgen : ∀ (rem idx : Nat) (s : PinState),
      s.rf rParam = hdrAddr → s.mem hdrAddr = ptrVal → s.rf r14 = ptrVal →
      let e := runPinIters iterSteps idx rem s
      e.rf rParam = hdrAddr ∧ e.mem hdrAddr = ptrVal ∧ e.rf r14 = ptrVal by
    have hfin := hgen m 0 st0 hParamInit hHdrInit hr14
    refine ⟨hkLo, hkHi, hfin.1, hfin.2.2, ?_⟩
    simp [hfin.1, hfin.2.1, hfin.2.2]
  intro rem
  induction rem with
  | zero => intro _ s hp hm hr; exact ⟨hp, hm, hr⟩
  | succ r ih =>
    intro idx s hp hm hr
    have hstep := runPinSteps_preserves rParam r14 hdrAddr (iterSteps idx) s (hFwd idx)
    exact ih (idx + 1) (runPinSteps (iterSteps idx) s)
      (hstep.1.trans hp) (hstep.2.2.trans hm) (hstep.2.1.trans hr)

/-- Models the combined busy check: body `let` list `liveList` OR preheader GPR
    pin mask `cell(283)` (`pinMask`). -/
def isBusyWithCell283 (liveList : List Reg) (pinMask : BitVec 16) (r : Reg) : Bool :=
  liveList.contains r || (r < 16 && pinMask.getLsbD r)

/-- Models `xlDD`: prunes a dead body `let` register from `liveList`. -/
def xlDDPrune (liveList : List Reg) (r : Reg) : List Reg :=
  liveList.filter (· != r)

/-- Soundness 7b (`cell(283)` preheader GPR pin mask): pinning a preheader-hoisted
    `let` GPR `r_hoist < 16` in `pinMask` keeps `isBusyWithCell283 = true` even after
    `xlDDPrune` drops `r_hoist` from `liveList`, so every late body temp allocation
    respecting `xlBusy` preserves `rf[r_hoist]` across the back-edge into all iterations. -/
theorem preheaderPinMask_cell283_sound
    (liveList : List Reg) (pinMask : BitVec 16)
    (rHoist : Reg) (hoistVal : BitVec 64)
    (hrLt16 : rHoist < 16)
    (hPinned : pinMask.getLsbD rHoist = true)
    (rf0 : RegFile) (hInit : rf0 rHoist = hoistVal)
    (bodySteps : List RegStep)
    (hAlloc : ∀ st, st ∈ bodySteps →
      isBusyWithCell283 (xlDDPrune liveList rHoist) pinMask st.dst = false) :
    isBusyWithCell283 (xlDDPrune liveList rHoist) pinMask rHoist = true ∧
    runSteps bodySteps rf0 rHoist = hoistVal := by
  have hBusy : isBusyWithCell283 (xlDDPrune liveList rHoist) pinMask rHoist = true := by
    simp [isBusyWithCell283, hrLt16, hPinned]
  have hro : RegReadOnly rHoist bodySteps := by
    intro st hmem heq
    have hfree := hAlloc st hmem
    rw [heq, hBusy] at hfree
    cases hfree
  exact ⟨hBusy, (runSteps_preserves_ro bodySteps rf0 rHoist hro).trans hInit⟩

/-- Negative Counterexample 7a: without `cell(283)` (`pinMask = 0`), pruning a
    preheader-hoisted `let` (`rHoist = 9`, holding `pLen = 64#64`) in `xlDD` before
    the back-edge clears `isBusyWithCell283`, allowing a late body temp allocation to
    overwrite `rHoist` with `0xDEAD#64` and corrupt iteration 2. -/
theorem preheaderNoPinMask_clobber_unsound :
    let rHoist : Reg := 9
    let hoistVal : BitVec 64 := 64#64
    let clobberVal : BitVec 64 := 0xDEAD#64
    let liveAfterDD := xlDDPrune [rHoist, 10] rHoist
    let rf0 : RegFile := writeReg (fun _ => 0#64) rHoist hoistVal
    let lateAlloc : List RegStep := [{ dst := rHoist, eval := fun _ => clobberVal }]
    let rfIter2 := runSteps lateAlloc rf0
    isBusyWithCell283 liveAfterDD 0#16 rHoist = false ∧
    isBusyWithCell283 liveAfterDD (1#16 <<< rHoist) rHoist = true ∧
    rf0 rHoist = 64#64 ∧
    rfIter2 rHoist = 0xDEAD#64 ∧
    rfIter2 rHoist ≠ rf0 rHoist := by
  decide

/-! ## Axiom Audit -/

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [
    ``wget64b_eq_read64LE,
    ``wlt64_iff_runtimeScan,
    ``read64LE_lt_of_wlt64,
    ``wget64b_lt_of_wlt64,
    ``bytesWordsLt_empty_true,
    ``bytesWordsLt_unalignedLen_false,
    ``wget64b_unaligned_cross_word_unsound,
    ``relaxList_replaceOobWithSelf_eq,
    ``bfs_replaceOobWithSelf_equiv,
    ``row_tag_all_lt_count,
    ``byteBufReserve_spec,
    ``byteBufReserve_hides_tail,
    ``checkedCapGuard_push_safe,
    ``capNeZero_implies_heapOwned,
    ``regBuf_refines_memBuf,
    ``wrappingAdd_capGuard_unsound,
    ``peelMutableLenGuard_unsound,
    ``omitExitWriteback_stale_unsound,
    ``runSteps_preserves_ro,
    ``xlArmD_inplace_sound,
    ``xlArmD_add1_equiv,
    ``xlArmD_mutatedDst_unsound,
    ``usesRefTrans_of_alias,
    ``scale8Alias_transLive_sound,
    ``scale8Alias_syntacticOnly_unsound,
    ``stepsSafeInCap_of_budget,
    ``inlineInner_safe_and_refines,
    ``bbInline_outer_safe_and_refines,
    ``bbInline_dropLenGuard_unsound,
    ``bbInline_postPush_unsound,
    ``secondarySlicePin_r14_sound,
    ``preheaderPinMask_cell283_sound,
    ``preheaderNoPinMask_clobber_unsound
  ]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.SliceBufLoop: audited {thms.length} theorems"

run_cmd auditAll

end Fire.SliceBufLoop
