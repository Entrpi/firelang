import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness theorems and negative counterexamples for:
--   Part A: Branch CSE/LICM save/restore, width checks, and x11 scratch ordering (bootstrap/loop.fire)
--   Part B: Slice handle pinning under in-place mutation vs swap/realloc (bootstrap/xloop.fire)
--   Part C: Pure single-use helper inlining without binder capture (bootstrap/fold.fire)
--   Part D: Cached facts across conditional code, reserved registers, field-load hoisting (bootstrap/loop.fire)
set_option autoImplicit false
set_option warningAsError true

namespace Fire.BranchCse

/-! ## Part A: Branch-local CSE & Hoisted-f64 LICM (bootstrap/loop.fire) -/

structure MState where
  reg : Nat → BitVec 64
  mem : Nat → BitVec 64

structure ImmEntry where
  ptrReg : Nat
  off    : Nat
  dest   : Nat
  width  : Nat
  deriving DecidableEq

structure PtrEntry where
  baseReg : Nat
  idxReg  : Nat
  destReg : Nat
  deriving DecidableEq

structure HoistEntry where
  destReg : Nat
  off     : Nat
  fReg    : Nat
  val     : BitVec 64
  deriving DecidableEq

structure CseCache where
  imm   : Option ImmEntry
  ptr   : Option PtrEntry
  hoist : Option HoistEntry
  deriving DecidableEq

def readWidth (word : BitVec 64) (width : Nat) : BitVec 64 :=
  if width == 8 then word else (word.extractLsb 7 0).setWidth 64

def CacheValid (ms : MState) (c : CseCache) : Prop :=
  (∀ e, c.imm = some e →
    e.width = 8 ∧ ms.reg e.dest = ms.mem ((ms.reg e.ptrReg).toNat + e.off)) ∧
  (∀ p, c.ptr = some p →
    ms.reg p.destReg = ms.reg p.baseReg + ms.reg p.idxReg) ∧
  (∀ h, c.hoist = some h →
    ms.mem ((ms.reg h.destReg).toNat + h.off) = h.val)

-- Theorem 1: Saving branch-local CSE caches before `then` and restoring them
-- before a mutually exclusive `else` preserves CacheValid AND keeps pre-branch
-- hoisted f64 / body-pointer entries intact (Option B: loopSaveCse/loopRestCse).
theorem branch_save_restore_preserves_valid (ms : MState) (c : CseCache)
    (hvalid : CacheValid ms c) (_thenEffect : MState → CseCache → Prop) :
    let saved := c
    let restored := saved
    CacheValid ms restored ∧ restored.hoist = c.hoist :=
  ⟨hvalid, rfl⟩

-- Negative Counterexample 2 (02_nbody RESULT=0): clearing ptrCache while leaving
-- hoistF64Cache populated lets register 21 be reallocated to &body[j] and return
-- body[i].z instead of body[j].z.
theorem partial_clear_breaks_hoist_validity :
    ∃ (msPre msElse : MState) (cPre : CseCache) (bodyIZ bodyJZ : BitVec 64),
      CacheValid msPre cPre ∧
      cPre.hoist = some ⟨21, 16, 19, bodyIZ⟩ ∧
      msElse.mem ((msElse.reg 21).toNat + 16) = bodyJZ ∧
      bodyJZ ≠ bodyIZ ∧
      ¬ CacheValid msElse { cPre with ptr := none } := by
  let bodyIAddr : BitVec 64 := 1000#64
  let bodyJAddr : BitVec 64 := 1056#64
  let bodyIZ : BitVec 64 := 42#64
  let bodyJZ : BitVec 64 := 99#64
  let msPre : MState := {
    reg := fun r => if r = 21 then bodyIAddr else if r = 1 then 1000#64 else 0#64,
    mem := fun a => if a = 1016 then bodyIZ else if a = 1072 then bodyJZ else 0#64
  }
  let msElse : MState := {
    reg := fun r => if r = 21 then bodyJAddr else if r = 1 then 1000#64 else 56#64,
    mem := msPre.mem
  }
  let cPre : CseCache := {
    imm   := none,
    ptr   := some ⟨1, 16, 21⟩,
    hoist := some ⟨21, 16, 19, bodyIZ⟩
  }
  refine ⟨msPre, msElse, cPre, bodyIZ, bodyJZ, ?_, rfl, ?_, ?_, ?_⟩
  · refine ⟨?_, ?_, ?_⟩
    · intro e h
      cases h
    · intro p h
      have hp : p = ⟨1, 16, 21⟩ := Option.some.inj h.symm
      subst hp
      decide
    · intro ho h
      have hh : ho = ⟨21, 16, 19, bodyIZ⟩ := Option.some.inj h.symm
      subst hh
      decide
  · decide
  · decide
  · intro hv
    have hbad := hv.2.2 ⟨21, 16, 19, bodyIZ⟩ rfl
    revert hbad
    decide

-- Negative Counterexample 3: serving a 1-byte load from an 8-byte cached word
-- returns the wrong value when upper bytes are nonzero.
theorem width_mismatch_cse_unsound :
    ∃ word : BitVec 64, readWidth word 8 ≠ readWidth word 1 := by
  refine ⟨0x1234#64, ?_⟩
  decide

-- Negative Counterexample 4 (fawk loopLoad/loopStore x11 clobber): loading the
-- store base pointer into scratch x11 before evaluating a nested value that also
-- writes x11 corrupts the store destination.
def storeAddrFirst (s0 s1 val : Nat) (mem : Nat → Nat) : Nat → Nat :=
  let _x11 := s0
  let x11' := s1 -- nested byteGet64(st, s1) clobbers x11
  fun a => if a = x11' then val else mem a

def storeValFirst (s0 _s1 val : Nat) (mem : Nat → Nat) : Nat → Nat :=
  let x11 := s0
  fun a => if a = x11 then val else mem a

theorem scratch_clobber_store_addr_unsound :
    ∃ s0 s1 val mem addr,
      storeAddrFirst s0 s1 val mem addr ≠ storeValFirst s0 s1 val mem addr := by
  refine ⟨40, 72, 100, (fun _ => 0), 40, ?_⟩
  decide

/-! ## Part B: Slice Handle Pinning (bootstrap/xloop.fire xlSH / xlPK / xlHoist) -/

structure Handle where
  ptr : BitVec 64
  len : BitVec 64
  deriving DecidableEq, Repr

inductive HExpr where
  | var (id : Nat)
  | inPlaceStore (e : HExpr)
  | realloc (e : HExpr)
  deriving Repr

def evalH (env : Nat → Handle) : HExpr → Handle
  | .var id          => env id
  | .inPlaceStore e  => evalH env e
  | .realloc e       => let h := evalH env e; ⟨h.ptr + 64#64, h.len + 64#64⟩

def sameHandle (p : Nat) : HExpr → Bool
  | .var id         => id == p
  | .inPlaceStore e => sameHandle p e
  | .realloc _      => false

-- Theorem 5: Any tail argument accepted by sameHandle (xlSH) preserves the
-- exact (ptr, len) handle, so pinning (r12, r13) across self-tails is sound.
theorem sameHandle_preserves_pin (env : Nat → Handle) (p : Nat) (e : HExpr)
    (hok : sameHandle p e = true) :
    evalH env e = env p := by
  induction e with
  | var id =>
    simp only [sameHandle, beq_iff_eq] at hok
    simp [evalH, hok]
  | inPlaceStore inner ih =>
    simp only [sameHandle] at hok
    exact ih hok
  | realloc _ =>
    simp [sameHandle] at hok

-- Negative Counterexample 6 (swapBytesLoop / byteBufPush): swapping two slice
-- parameters or reallocating changes the handle and breaks pinned (r12, r13).
theorem swap_and_realloc_break_pin :
    let env : Nat → Handle := fun id => if id = 0 then ⟨100#64, 8#64⟩ else ⟨200#64, 16#64⟩
    evalH env (.var 1) ≠ env 0 ∧ evalH env (.realloc (.var 0)) ≠ env 0 := by
  decide

/-! ## Part C: Pure Helper Inlining Without Capture (bootstrap/fold.fire) -/

inductive IExpr where
  | lit (n : Nat)
  | var (id : Nat)
  | add (a b : IExpr)
  | readMut
  | writeMut (v : IExpr)
  deriving Repr

def isPure : IExpr → Bool
  | .lit _      => true
  | .var _      => true
  | .add a b    => isPure a && isPure b
  | .readMut    => false
  | .writeMut _ => false

def evalI (env : Nat → Nat) (mem : Nat) : IExpr → Nat × Nat
  | .lit n      => (n, mem)
  | .var id     => (env id, mem)
  | .add a b    =>
    let (va, m1) := evalI env mem a
    let (vb, m2) := evalI env m1 b
    (va + vb, m2)
  | .readMut    => (mem, mem)
  | .writeMut v =>
    let (vv, m1) := evalI env mem v
    (vv, m1 + vv)

theorem evalI_pure_mem (env : Nat → Nat) (mem : Nat) (e : IExpr) (hp : isPure e = true) :
    (evalI env mem e).2 = mem := by
  induction e generalizing mem with
  | lit _ => rfl
  | var _ => rfl
  | add a b iha ihb =>
    simp only [isPure, Bool.and_eq_true] at hp
    simp only [evalI]
    have ha := iha mem hp.1
    rw [ha]
    exact ihb mem hp.2
  | readMut => simp [isPure] at hp
  | writeMut _ => simp [isPure] at hp

theorem evalI_pure_val_indep (env : Nat → Nat) (m1 m2 : Nat) (e : IExpr) (hp : isPure e = true) :
    (evalI env m1 e).1 = (evalI env m2 e).1 := by
  induction e generalizing m1 m2 with
  | lit _ => rfl
  | var _ => rfl
  | add a b iha ihb =>
    simp only [isPure, Bool.and_eq_true] at hp
    simp only [evalI]
    rw [iha m1 m2 hp.1, ihb (evalI env m1 a).2 (evalI env m2 a).2 hp.2]
  | readMut => simp [isPure] at hp
  | writeMut _ => simp [isPure] at hp

-- Matches foldCopy(cell(b+3), dst, false, 0): do not re-substitute inside arg.
def substNoCapture (p : Nat) (arg : IExpr) : IExpr → IExpr
  | .lit n      => .lit n
  | .var id     => if id == p then arg else .var id
  | .add a b    => .add (substNoCapture p arg a) (substNoCapture p arg b)
  | .readMut    => .readMut
  | .writeMut v => .writeMut (substNoCapture p arg v)

-- Theorem 7: Inlining a pure argument with params=0 preserves exact semantics.
theorem inline_pure_no_capture_sound (env : Nat → Nat) (mem : Nat) (p : Nat)
    (arg body : IExpr) (hp : isPure arg = true) :
    evalI env mem (substNoCapture p arg body) =
      evalI (fun id => if id == p then (evalI env mem arg).1 else env id) mem body := by
  induction body generalizing mem with
  | lit _ => rfl
  | var id =>
    by_cases h : (id == p) = true
    · simp only [substNoCapture, evalI, h, ↓reduceIte]
      have hm : (evalI env mem arg).2 = mem := evalI_pure_mem env mem arg hp
      exact Prod.ext rfl hm
    · simp [substNoCapture, evalI, h]
  | add a b iha ihb =>
    simp only [substNoCapture, evalI]
    rw [iha mem]
    have hm : ∀ m, (evalI env m arg).1 = (evalI env mem arg).1 :=
      fun m => evalI_pure_val_indep env m mem arg hp
    have hb := ihb (evalI (fun id => if id == p then (evalI env mem arg).1 else env id) mem a).2
    simp only [hm] at hb
    rw [hb]
  | readMut => rfl
  | writeMut v ih =>
    simp only [substNoCapture, evalI]
    rw [ih mem]

-- Negative Counterexample 8 (foldCopy non-zero params capture bug): substituting
-- with fuel > 1 rewrites a reference inside the already-substituted argument.
def substCapture (fuel p : Nat) (arg : IExpr) (body : IExpr) : IExpr :=
  match fuel, body with
  | 0,     e           => e
  | _ + 1, .lit n      => .lit n
  | k + 1, .var id     => if id == p then substCapture k p arg arg else .var id
  | k + 1, .add a b    => .add (substCapture k p arg a) (substCapture k p arg b)
  | _ + 1, .readMut    => .readMut
  | k + 1, .writeMut v => .writeMut (substCapture k p arg v)

theorem inline_resubst_capture_unsound :
    let env : Nat → Nat := fun id => if id = 0 then 5 else 10
    let arg : IExpr := .add (.var 0) (.lit 1)
    let body : IExpr := .var 0
    evalI env 0 (substCapture 3 0 arg body) ≠ evalI env 0 (substNoCapture 0 arg body) := by
  decide

-- Model 9 (loopFloatD d-register live-range preservation): evaluating a rhs
-- operand into register `fd` (with lhs live in `d < fd`) must only clobber
-- registers `>= fd`. Falling back to `loopExpr` / `bbLoopFloat` at `fd > 0`
-- overwrites `d0` (used as the accumulator), turning `sum + (-v)` into `(-v) + (-v)`.
abbrev DRegs := Nat → Int

def dWrite (rs : DRegs) (r : Nat) (v : Int) : DRegs :=
  fun k => if k = r then v else rs k

def evalFloatRhs (safe : Bool) (fd : Nat) (v : Int) (rs : DRegs) : DRegs :=
  if safe then dWrite rs fd (-v)
  else dWrite (dWrite rs 0 (-v)) fd (-v)

theorem floatD_preserves_live_sound (rs : DRegs) (fd : Nat) (v : Int) (hfd : fd > 0) :
    let rs1 := evalFloatRhs true fd v rs
    rs1 0 + rs1 fd = rs 0 + (-v) := by
  simp only [evalFloatRhs, ↓reduceIte, dWrite]
  have hne : (0 : Nat) ≠ fd := Nat.ne_of_lt hfd
  simp [hne]

theorem floatD_clobber_d0_unsound :
    let rs : DRegs := fun r => if r = 0 then 1000 else 0
    let rsBad := evalFloatRhs false 1 14 rs
    rsBad 0 + rsBad 1 ≠ rs 0 + (-14) := by
  decide

/-! ## Part D: What a cached fact may outlive (bootstrap/loop.fire `lMt`, `lTx`/285, `lIl`, `lQf`) -/

abbrev Regs := Nat → Nat
-- A cache maps a slot to the value its register is claimed to hold.
abbrev Facts := Nat → Option Nat

def Holds (rf : Regs) (c : Facts) : Prop := ∀ r v, c r = some v → rf r = v

-- `lMt`: keep a fact only if it is the same before and after code that may have been skipped.
def meet (before after : Facts) : Facts := fun r => if before r = after r then after r else none

theorem meet_sound_on_both_paths (skipped ran : Regs) (before after : Facts)
    (h1 : Holds skipped before) (h2 : Holds ran after) :
    Holds skipped (meet before after) ∧ Holds ran (meet before after) := by
  constructor <;> intro r v hv <;> unfold meet at hv <;> split at hv
  · next he => exact h1 r v (he ▸ hv)
  · cases hv
  · exact h2 r v hv
  · cases hv

-- Restoring the facts from before is wrong on the path that ran the code: it took register 19.
theorem restore_after_conditional_unsound :
    ∃ (skipped ran : Regs) (before after : Facts),
      Holds skipped before ∧ Holds ran after ∧ ¬ Holds ran before := by
  refine ⟨fun _ => 1, fun _ => 2, fun r => if r = 19 then some 1 else none,
    fun r => if r = 19 then some 2 else none, ?_, ?_, ?_⟩
  · intro r v h; dsimp only at h; split at h <;> simp_all
  · intro r v h; dsimp only at h; split at h <;> simp_all
  · intro h; exact absurd (h 19 1 rfl) (by decide)

def setReg (rf : Regs) (r v : Nat) : Regs := fun k => if k = r then v else rf k

-- A register handed out as a value is taken again only if it is not reserved.
theorem reserved_value_survives (rf : Regs) (reserved : List Nat) (live r v : Nat)
    (hl : live ∈ reserved) (hr : r ∉ reserved) : setReg rf r v live = rf live := by
  have hne : live ≠ r := fun h => hr (h ▸ hl)
  simp [setReg, hne]

-- "No cache entry names it" does not mean "free": the entry was dropped, the value is still read.
theorem dropped_entry_is_not_free_unsound :
    ∃ (rf : Regs) (c : Facts) (live v : Nat), c live = none ∧ setReg rf live v live ≠ rf live :=
  ⟨fun _ => 7, fun _ => none, 19, 10, rfl, by decide⟩

-- `lQf`, in 8-byte words: field k of record p never overlaps field k' of record q.
theorem distinct_fields_disjoint (p q m k k' : Nat) (hk : k < m) (hk' : k' < m) (hne : k ≠ k') :
    p * m + k ≠ q * m + k' := by
  intro h
  have h2 := congrArg (· % m) h
  simp only [Nat.mul_add_mod_self_right, Nat.mod_eq_of_lt hk, Nat.mod_eq_of_lt hk'] at h2
  exact hne h2

-- With wrapping arithmetic the stride must divide the address space.
theorem distinct_fields_disjoint_wrapping (p q m k k' N : Nat) (hd : m ∣ N)
    (hk : k < m) (hk' : k' < m) (hne : k ≠ k') :
    (p * m + k) % N ≠ (q * m + k') % N := by
  intro h
  have h2 := congrArg (· % m) h
  simp only [Nat.mod_mod_of_dvd _ hd, Nat.mul_add_mod_self_right, Nat.mod_eq_of_lt hk,
    Nat.mod_eq_of_lt hk'] at h2
  exact hne h2

theorem wrapping_stride_aliases_unsound :
    ∃ p q k k' : Nat, k < 7 ∧ k' < 7 ∧ k ≠ k' ∧ (p * 7 + k) % 16 = (q * 7 + k') % 16 :=
  ⟨7, 0, 0, 1, by decide⟩

theorem different_strides_alias_unsound :
    ∃ p q k k' : Nat, k < 2 ∧ k' < 3 ∧ k ≠ k' ∧ p * 2 + k = q * 3 + k' :=
  ⟨1, 0, 0, 2, by decide⟩

-- `lIl`: a load moved in front of a loop runs only if the loop's own guard passes.
def runLoop (load : Option Nat) (guard : Bool) : Option Nat := if guard then load else some 0
def hoistGuarded (load : Option Nat) (guard : Bool) : Option Nat :=
  let early := if guard then load else some 0
  early.bind fun v => if guard then some v else some 0
def hoistUnguarded (load : Option Nat) (guard : Bool) : Option Nat :=
  load.bind fun v => if guard then some v else some 0

theorem hoist_after_guard_sound (load : Option Nat) (guard : Bool) :
    hoistGuarded load guard = runLoop load guard := by
  cases guard <;> cases load <;> rfl

theorem hoist_before_guard_unsound :
    ∃ (load : Option Nat) (guard : Bool), hoistUnguarded load guard ≠ runLoop load guard :=
  ⟨none, false, by decide⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [
    ``branch_save_restore_preserves_valid,
    ``partial_clear_breaks_hoist_validity,
    ``width_mismatch_cse_unsound,
    ``scratch_clobber_store_addr_unsound,
    ``sameHandle_preserves_pin,
    ``swap_and_realloc_break_pin,
    ``inline_pure_no_capture_sound,
    ``inline_resubst_capture_unsound,
    ``floatD_preserves_live_sound,
    ``floatD_clobber_d0_unsound,
    ``meet_sound_on_both_paths,
    ``restore_after_conditional_unsound,
    ``reserved_value_survives,
    ``dropped_entry_is_not_free_unsound,
    ``distinct_fields_disjoint,
    ``distinct_fields_disjoint_wrapping,
    ``wrapping_stride_aliases_unsound,
    ``different_strides_alias_unsound,
    ``hoist_after_guard_sound,
    ``hoist_before_guard_unsound
  ]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.BranchCse: audited {thms.length} theorems"

run_cmd auditAll

end Fire.BranchCse
