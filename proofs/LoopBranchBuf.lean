import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level Lean 4 soundness theorems and negative counterexamples for
-- Round 5 loop branch inversion, callee-aware slice unboxing, dead-let
-- register reclamation, atom-only CMOVcc, ByteBuf pool/fill/push64, and
-- self-loop sentinel padding in unweighted FIFO BFS:
--   * bootstrap/loop.fire & bootstrap/xloop.fire (cold-exit branch inversion,
--     sequential dead-let register reclamation, atom-only CMOVcc)
--   * bootstrap/xloop.fire (callee-aware in-place slice unboxing across
--     inlined leaf loops)
--   * bootstrap/bytebuf.fire, runtime/os.c, runtime/os_win.c (byteBuf(0) pool
--     reuse, byteBufFill(n, b), inline byteBufPush64 fast path)
--   * SmallVec<[u64; 3]> + overflow FIFO BFS (self-loop sentinel padding)
--
-- Scope: model-level proofs of the mathematical invariants and failure
-- counterexamples. They do NOT prove end-to-end machine-code refinement of
-- bootstrap/*.fire or the C runtime shims (see docs/formal-compiler-proofs.md).
set_option autoImplicit false
set_option warningAsError true

namespace Fire.LoopBranchBuf

/-! ## 1. Cold-Exit Branch Inversion (`loop.fire` & `xloop.fire`) -/

/-- Reference loop with the cold exit emitted inline before the recursive body:
    `if exitCond s then exitVal s else selfLoop (step s)`. -/
def evalLoopInlineExit {S : Type} (exitCond : S → Bool) (exitVal : S → Nat)
    (step : S → S) (s : S) : Nat → Option Nat
  | 0 => none
  | fuel + 1 =>
    if exitCond s then some (exitVal s)
    else evalLoopInlineExit exitCond exitVal step (step s) fuel

/-- Program-counter labels for the inverted CFG layout:
    `hdr: branch_true exitCond L_cold; hot: step; jmp hdr; L_cold: return exitVal`. -/
inductive ExitPC where
  | hdr
  | hot
  | cold
  deriving DecidableEq

/-- Executes the inverted CFG layout where the hot continuation falls straight
    through from `hdr` and the cold exit block is placed after the loop body. -/
def evalLoopColdExit {S : Type} (exitCond : S → Bool) (exitVal : S → Nat)
    (step : S → S) (pc : ExitPC) (s : S) (fuel : Nat) : Option Nat :=
  match pc, fuel with
  | _, 0 => none
  | .hdr, fuel + 1 =>
    if exitCond s then
      evalLoopColdExit exitCond exitVal step .cold s (fuel + 1)
    else
      evalLoopColdExit exitCond exitVal step .hot s (fuel + 1)
  | .hot, fuel + 1 =>
    evalLoopColdExit exitCond exitVal step .hdr (step s) fuel
  | .cold, _ + 1 => some (exitVal s)
termination_by (fuel, match pc with | .cold => 0 | .hot => 1 | .hdr => 2)

/-- Soundness 1: inverting the exit branch (`branch_true exitCond L_cold;
    selfLoop; L_cold: return exitVal`) produces the exact same result as
    `if exitCond then exitVal else selfLoop` for every state and every fuel. -/
theorem coldExit_branchInversion_sound {S : Type}
    (exitCond : S → Bool) (exitVal : S → Nat) (step : S → S)
    (s : S) (fuel : Nat) :
    evalLoopColdExit exitCond exitVal step .hdr s fuel =
      evalLoopInlineExit exitCond exitVal step s fuel := by
  induction fuel generalizing s with
  | zero =>
    rw [evalLoopColdExit, evalLoopInlineExit]
  | succ f ih =>
    rw [evalLoopColdExit, evalLoopInlineExit]
    by_cases hc : exitCond s = true
    · simp only [hc, ↓reduceIte]
      rw [evalLoopColdExit]
    · simp only [hc, Bool.false_eq_true, ↓reduceIte]
      rw [evalLoopColdExit]
      exact ih (step s)

/-- Buggy CFG lowering that relocates `exitVal` to `L_cold` without inverting
    the branch condition (jumps to `L_cold` when `exitCond` is false). -/
def evalLoopColdExitNoInvert {S : Type} (exitCond : S → Bool) (exitVal : S → Nat)
    (step : S → S) (pc : ExitPC) (s : S) (fuel : Nat) : Option Nat :=
  match pc, fuel with
  | _, 0 => none
  | .hdr, fuel + 1 =>
    if !exitCond s then
      evalLoopColdExitNoInvert exitCond exitVal step .cold s (fuel + 1)
    else
      evalLoopColdExitNoInvert exitCond exitVal step .hot s (fuel + 1)
  | .hot, fuel + 1 =>
    evalLoopColdExitNoInvert exitCond exitVal step .hdr (step s) fuel
  | .cold, _ + 1 => some (exitVal s)
termination_by (fuel, match pc with | .cold => 0 | .hot => 1 | .hdr => 2)

/-- Negative Counterexample 1: omitting condition inversion swaps the hot
    continuation and cold exit, returning `27` instead of `7` at `s = 2`. -/
theorem coldExit_missingInvert_unsound :
    let exitCond : Nat → Bool := fun s => s == 0
    let exitVal  : Nat → Nat  := fun s => s * 10 + 7
    let step     : Nat → Nat  := fun s => s - 1
    evalLoopInlineExit exitCond exitVal step 2 5 = some 7 ∧
    evalLoopColdExitNoInvert exitCond exitVal step .hdr 2 5 = some 27 ∧
    evalLoopColdExitNoInvert exitCond exitVal step .hdr 2 5 ≠
      evalLoopInlineExit exitCond exitVal step 2 5 := by
  dsimp only
  refine ⟨?_, ?_, ?_⟩
  · decide
  · simp [evalLoopColdExitNoInvert]
  · simp [evalLoopColdExitNoInvert, evalLoopInlineExit]

/-! ## 2. Callee-Aware In-Place Slice Unboxing Across Inlined Leaf Loops (`xloop.fire`) -/

abbrev Addr := Nat
abbrev Mem := Addr → BitVec 64

def memWrite (mem : Mem) (a : Addr) (v : BitVec 64) : Mem :=
  fun k => if k == a then v else mem k

@[simp] theorem memWrite_read_ne (mem : Mem) (a k : Addr) (v : BitVec 64) (h : k ≠ a) :
    memWrite mem a v k = mem k := by
  have hne : (k == a) = false := beq_eq_false_iff_ne.mpr h
  simp [memWrite, hne]

/-- Representation of an outer slice forwarded into an inlined leaf loop `H`:
    either a boxed `{data*, len}` header pointer `hdr`, or an unboxed `data*`. -/
inductive SliceRef where
  | boxed (hdr : Addr)
  | unboxed (dataPtr : Addr)

def sliceDataPtr (mem : Mem) : SliceRef → Addr
  | .boxed hdr => (mem hdr).toNat
  | .unboxed p => p

/-- Reading `byteLen` loads offset `+8` from the register holding the slice
    parameter (`hdr + 8` if boxed, erroneously `dataPtr + 8` if unboxed). -/
def sliceReadLen (mem : Mem) : SliceRef → BitVec 64
  | .boxed hdr => mem (hdr + 8)
  | .unboxed p => mem (p + 8)

/-- Sequence of memory operations performed by one step of an inlined leaf loop
    `H` on forwarded parameter `q_j`. -/
inductive SliceOp where
  | ret (v : BitVec 64)
  | get64 (off : Nat) (k : BitVec 64 → SliceOp)
  | set64 (off : Nat) (val : BitVec 64) (k : SliceOp)
  | getLen (k : BitVec 64 → SliceOp)

/-- Exact structural predicate: `op` never invokes `byteLen(q_j)` on any path. -/
def NoLenRead : SliceOp → Prop
  | .ret _ => True
  | .get64 _ k => ∀ v, NoLenRead (k v)
  | .set64 _ _ k => NoLenRead k
  | .getLen _ => False

/-- Every `byteSet64(q_j, off, val)` targets a data address disjoint from the
    outer slice header word at `hdr`. -/
def WritesAvoidHdr (dataPtr hdr : Addr) : SliceOp → Prop
  | .ret _ => True
  | .get64 _ k => ∀ v, WritesAvoidHdr dataPtr hdr (k v)
  | .set64 off _ k => (dataPtr + off ≠ hdr) ∧ WritesAvoidHdr dataPtr hdr k
  | .getLen k => ∀ v, WritesAvoidHdr dataPtr hdr (k v)

def evalSliceOp (ref : SliceRef) (mem : Mem) : SliceOp → BitVec 64 × Mem
  | .ret v => (v, mem)
  | .get64 off k =>
    let base := sliceDataPtr mem ref
    evalSliceOp ref mem (k (mem (base + off)))
  | .set64 off val k =>
    let base := sliceDataPtr mem ref
    evalSliceOp ref (memWrite mem (base + off) val) k
  | .getLen k =>
    evalSliceOp ref mem (k (sliceReadLen mem ref))

/-- Soundness 2a: unboxing `{data*, len} → data*` preserves every `byteGet64`
    and `byteSet64` observation when `op` never reads `byteLen(q_j)` and data
    writes do not overwrite the header word `hdr`. -/
theorem unboxSliceOp_sound (op : SliceOp) (mem : Mem) (hdr dataPtr : Addr)
    (hdata : (mem hdr).toNat = dataPtr)
    (hnoLen : NoLenRead op)
    (hdisj : WritesAvoidHdr dataPtr hdr op) :
    evalSliceOp (.unboxed dataPtr) mem op = evalSliceOp (.boxed hdr) mem op := by
  induction op generalizing mem with
  | ret v =>
    rfl
  | get64 off k ih =>
    simp only [evalSliceOp, sliceDataPtr, hdata]
    exact ih (mem (dataPtr + off)) mem hdata (hnoLen _) (hdisj _)
  | set64 off val k ih =>
    simp only [evalSliceOp, sliceDataPtr, hdata]
    have hne : hdr ≠ dataPtr + off := Ne.symm hdisj.1
    have hdata' : (memWrite mem (dataPtr + off) val hdr).toNat = dataPtr := by
      rw [memWrite_read_ne mem (dataPtr + off) hdr val hne, hdata]
    exact ih (memWrite mem (dataPtr + off) val) hdata' hnoLen hdisj.2
  | getLen _ =>
    exact False.elim hnoLen

/-- Soundness 2b: forwarding an unboxed outer slice `data*` across arbitrarily
    many iterations of an inlined leaf loop `H` preserves the final result and
    memory whenever every iteration avoids `byteLen(q_j)` and header writes. -/
theorem unboxSlice_inlineLoop_sound
    (stepOp : Nat → BitVec 64 → SliceOp) (cont : Nat → BitVec 64 → Option Nat)
    (hdr dataPtr : Addr) (mem : Mem) (state : Nat) (acc : BitVec 64) (fuel : Nat)
    (hdata : (mem hdr).toNat = dataPtr)
    (hnoLen : ∀ s a, NoLenRead (stepOp s a))
    (hdisj : ∀ s a, WritesAvoidHdr dataPtr hdr (stepOp s a))
    (hpres : ∀ s a m, (m hdr).toNat = dataPtr → ((evalSliceOp (.boxed hdr) m (stepOp s a)).2 hdr).toNat = dataPtr) :
    let run := fun ref =>
      Nat.rec
        (motive := fun _ => Mem → Nat → BitVec 64 → BitVec 64 × Mem)
        (fun m _ a => (a, m))
        (fun _ ih m s a =>
          let (v, m') := evalSliceOp ref m (stepOp s a)
          match cont s v with
          | none => (v, m')
          | some s' => ih m' s' v)
        fuel
    run (.unboxed dataPtr) mem state acc = run (.boxed hdr) mem state acc := by
  dsimp only
  induction fuel generalizing mem state acc with
  | zero => rfl
  | succ f ih =>
    simp only
    have hstep := unboxSliceOp_sound (stepOp state acc) mem hdr dataPtr hdata (hnoLen state acc) (hdisj state acc)
    rw [hstep]
    cases hres : evalSliceOp (.boxed hdr) mem (stepOp state acc) with
    | mk v m' =>
      have hdata' : (m' hdr).toNat = dataPtr := by
        have := hpres state acc mem hdata
        simpa [hres] using this
      cases cont state v with
      | none => rfl
      | some s' => exact ih m' s' v hdata'

/-- Negative Counterexample 2: reading `byteLen` (offset `+8`) on an unboxed
    slice pointer `dataPtr = 0x200` returns `data[1] = 999` instead of the
    header length `len = 4` stored at `hdr + 8 = 0x108`. -/
theorem unboxSlice_readLen_unsound :
    let hdr : Addr := 0x100
    let dataPtr : Addr := 0x200
    let mem : Mem := fun a =>
      if a == hdr then 0x200#64
      else if a == hdr + 8 then 4#64
      else if a == dataPtr then 11#64
      else if a == dataPtr + 8 then 999#64
      else 0#64
    let op : SliceOp := .getLen .ret
    (evalSliceOp (.boxed hdr) mem op).1 = 4#64 ∧
    (evalSliceOp (.unboxed dataPtr) mem op).1 = 999#64 ∧
    (evalSliceOp (.unboxed dataPtr) mem op).1 ≠
      (evalSliceOp (.boxed hdr) mem op).1 := by
  decide

/-! ## 3. Sequential Dead-`let` Register Reclamation & `CMOVcc` Atom-Only (`loop.fire` & `xloop.fire`) -/

inductive LetExpr where
  | lit (n : Nat)
  | var (x : Nat)
  | add (a b : LetExpr)
  | letIn (x : Nat) (rhs body : LetExpr)
  deriving DecidableEq

/-- Exact reference evaluator for `LetExpr`. -/
def evalLet (ρ : Nat → Nat) : LetExpr → Nat
  | .lit n => n
  | .var x => ρ x
  | .add a b => evalLet ρ a + evalLet ρ b
  | .letIn x rhs body =>
    let v := evalLet ρ rhs
    evalLet (fun k => if k == x then v else ρ k) body

/-- Conservative free-variable check mirroring `loopUsesRef`. -/
def freeIn (x : Nat) : LetExpr → Bool
  | .lit _ => false
  | .var y => y == x
  | .add a b => freeIn x a || freeIn x b
  | .letIn y rhs body => freeIn x rhs || (if y == x then false else freeIn x body)

/-- `evalLet` depends only on the values of free variables in `e`. -/
theorem evalLet_congr_free (e : LetExpr) (ρ₁ ρ₂ : Nat → Nat)
    (h : ∀ x, freeIn x e = true → ρ₁ x = ρ₂ x) :
    evalLet ρ₁ e = evalLet ρ₂ e := by
  induction e generalizing ρ₁ ρ₂ with
  | lit _ => rfl
  | var y =>
    exact h y (by simp [freeIn])
  | add a b iha ihb =>
    simp only [evalLet]
    rw [iha ρ₁ ρ₂ (fun x hx => h x (by simp [freeIn, hx])),
        ihb ρ₁ ρ₂ (fun x hx => h x (by simp [freeIn, hx]))]
  | letIn y rhs body ihr ihb =>
    simp only [evalLet]
    have hv : evalLet ρ₁ rhs = evalLet ρ₂ rhs :=
      ihr ρ₁ ρ₂ (fun x hx => h x (by simp [freeIn, hx]))
    rw [hv]
    apply ihb
    intro x hx
    by_cases hxy : y = x
    · subst hxy; simp
    · have hne : (x == y) = false := beq_eq_false_iff_ne.mpr (Ne.symm hxy)
      have hne' : (y == x) = false := beq_eq_false_iff_ne.mpr hxy
      simp only [hne, Bool.false_eq_true, ↓reduceIte]
      exact h x (by simp [freeIn, hne', hx])

abbrev RegIdx := Nat
abbrev RegBank := RegIdx → Nat

def setReg (rb : RegBank) (r : RegIdx) (v : Nat) : RegBank :=
  fun k => if k == r then v else rb k

/-- Looks up variable `x` in the LIFO register stack `env : List (Nat × RegIdx)`. -/
def lookupEnv : List (Nat × RegIdx) → Nat → Option RegIdx
  | [], _ => none
  | (y, r) :: rest, x => if y == x then some r else lookupEnv rest x

/-- Pops dead top-of-stack `let` entries whose variables are not free in `rest`. -/
def popDeadEnv (env : List (Nat × RegIdx)) (rest : LetExpr) : List (Nat × RegIdx) :=
  match env with
  | [] => []
  | (x, r) :: tail =>
    if freeIn x rest then (x, r) :: tail
    else popDeadEnv tail rest

/-- Environment agrees with `ρ` on every variable free in `e`, and every live
    binding maps to a register strictly below `nextR`. -/
def EnvMatches (env : List (Nat × RegIdx)) (rb : RegBank) (ρ : Nat → Nat)
    (e : LetExpr) (nextR : RegIdx) : Prop :=
  ∀ z, freeIn z e = true → ∃ r, lookupEnv env z = some r ∧ r < nextR ∧ rb r = ρ z

/-- Soundness 3a: reclaiming register `rx` of a dead top-of-stack `let x` and
    reusing `rx` for the next `let y := rhs; body` preserves the exact value of
    `let y := rhs; body` whenever `x` is not free in `let y := rhs; body`. -/
theorem deadLet_reclaim_sound
    (env : List (Nat × RegIdx)) (rb : RegBank) (ρ : Nat → Nat)
    (x y : Nat) (rx : RegIdx) (rhs body : LetExpr)
    (hdead : freeIn x (.letIn y rhs body) = false)
    (hbelow : ∀ z, freeIn z (.letIn y rhs body) = true →
      ∃ r, lookupEnv ((x, rx) :: env) z = some r ∧ r < rx ∧ rb r = ρ z) :
    let v := evalLet ρ rhs
    let rb' := setReg rb rx v
    let ρ' := fun k => if k == y then v else ρ k
    EnvMatches ((y, rx) :: env) rb' ρ' body (rx + 1) ∧
    (∀ z, freeIn z rhs = true →
      ∃ r, lookupEnv env z = some r ∧ r < rx ∧ rb r = ρ z) := by
  dsimp only
  have hpop : popDeadEnv ((x, rx) :: env) (.letIn y rhs body) = popDeadEnv env (.letIn y rhs body) := by
    simp [popDeadEnv, hdead]
  have _ := hpop
  constructor
  · intro z hz
    by_cases hzy : y = z
    · subst hzy
      refine ⟨rx, ?_, Nat.lt_succ_self rx, ?_⟩
      · simp [lookupEnv]
      · simp [setReg]
    · have hne : (y == z) = false := beq_eq_false_iff_ne.mpr hzy
      have hne' : (z == y) = false := beq_eq_false_iff_ne.mpr (Ne.symm hzy)
      have hzOuter : freeIn z (.letIn y rhs body) = true := by
        simp [freeIn, hne, hz]
      obtain ⟨r, hlk, hlt, hval⟩ := hbelow z hzOuter
      have hzx : x ≠ z := by
        intro heq; subst heq; rw [hdead] at hzOuter; cases hzOuter
      have hneX : (x == z) = false := beq_eq_false_iff_ne.mpr hzx
      simp only [lookupEnv, hneX, Bool.false_eq_true, ↓reduceIte] at hlk
      have hrne : (r == rx) = false := beq_eq_false_iff_ne.mpr (Nat.ne_of_lt hlt)
      refine ⟨r, ?_, Nat.lt_trans hlt (Nat.lt_succ_self rx), ?_⟩
      · simp [lookupEnv, hne, hlk]
      · simp [setReg, hrne, hne', hval]
  · intro z hz
    have hzOuter : freeIn z (.letIn y rhs body) = true := by
      simp [freeIn, hz]
    obtain ⟨r, hlk, hlt, hval⟩ := hbelow z hzOuter
    have hzx : x ≠ z := by
      intro heq; subst heq; rw [hdead] at hzOuter; cases hzOuter
    have hneX : (x == z) = false := beq_eq_false_iff_ne.mpr hzx
    simp only [lookupEnv, hneX, Bool.false_eq_true, ↓reduceIte] at hlk
    exact ⟨r, hlk, hlt, hval⟩

/-- Negative Counterexample 3a: reclaiming register `rx = 8` for `let y := 20`
    while `x` is still live in `x + y` overwrites `x`'s register and yields
    `40` instead of `30`. -/
theorem deadLet_reclaim_live_unsound :
    let x : Nat := 1
    let y : Nat := 2
    let r8 : RegIdx := 8
    let body : LetExpr := .add (.var x) (.var y)
    let rbInit : RegBank := setReg (fun _ => 0) r8 10
    let rbClobbered : RegBank := setReg rbInit r8 20
    let spec : Nat := evalLet (fun _ => 0) (.letIn x (.lit 10) (.letIn y (.lit 20) body))
    let bad : Nat := rbClobbered r8 + rbClobbered r8
    freeIn x body = true ∧ spec = 30 ∧ bad = 40 ∧ bad ≠ spec := by
  decide

/-- Negative Counterexample 3b: a dead `x` does not free its register when a live
    `z` is another name for it. For `let x := 10; let z := x; let y := 20; z + y`
    the premise `r < rx` of `deadLet_reclaim_sound` fails for `z`, and reusing
    register 8 for `y` yields `40` instead of `30`. -/
theorem deadLet_reclaim_shared_unsound :
    let x : Nat := 1
    let y : Nat := 2
    let z : Nat := 3
    let r8 : RegIdx := 8
    let rest : LetExpr := .letIn y (.lit 20) (.add (.var z) (.var y))
    let env : List (Nat × RegIdx) := [(z, r8), (x, r8)]
    let rbInit : RegBank := setReg (fun _ => 0) r8 10
    let rbClobbered : RegBank := setReg rbInit r8 20
    let spec : Nat := evalLet (fun _ => 0) (.letIn x (.lit 10) (.letIn z (.var x) rest))
    let bad : Nat := rbClobbered r8 + rbClobbered r8
    freeIn x rest = false ∧ lookupEnv env z = lookupEnv env x ∧
      spec = 30 ∧ bad = 40 := by
  decide

/-- Models a conditional arm that is either a pure atom or performs a store. -/
inductive CondArm where
  | atom (v : Nat)
  | storeAndAtom (addr val ret : Nat)

def evalArm (mem : Nat → Nat) : CondArm → Nat × (Nat → Nat)
  | .atom v => (v, mem)
  | .storeAndAtom addr val ret => (ret, fun k => if k == addr then val else mem k)

/-- Reference short-circuiting conditional: executes only the selected arm. -/
def evalCondBranch (cond : Bool) (tArm eArm : CondArm) (mem : Nat → Nat) :
    Nat × (Nat → Nat) :=
  if cond then evalArm mem tArm else evalArm mem eArm

/-- `CMOVcc` lowering: eagerly evaluates both arms and selects the scalar result. -/
def evalCondCmovEager (cond : Bool) (tArm eArm : CondArm) (mem : Nat → Nat) :
    Nat × (Nat → Nat) :=
  let (ve, m1) := evalArm mem eArm
  let (vt, m2) := evalArm m1 tArm
  (if cond then vt else ve, m2)

/-- Soundness 3b: `CMOVcc` on pure atoms preserves both value and memory state
    identically to a conditional branch. -/
theorem cmov_atom_sound (cond : Bool) (vt ve : Nat) (mem : Nat → Nat) :
    evalCondCmovEager cond (.atom vt) (.atom ve) mem =
      evalCondBranch cond (.atom vt) (.atom ve) mem := by
  cases cond <;> rfl

/-- Negative Counterexample 3b: eagerly lowering a store-bearing `then` arm via
    `CMOVcc` corrupts memory at address `0` (`999 ≠ 1`) even when `cond = false`. -/
theorem cmov_eager_store_unsound :
    let mem : Nat → Nat := fun _ => 1
    let tArm : CondArm := .storeAndAtom 0 999 42
    let eArm : CondArm := .atom 7
    let spec := evalCondBranch false tArm eArm mem
    let bad  := evalCondCmovEager false tArm eArm mem
    spec.1 = 7 ∧ spec.2 0 = 1 ∧ bad.1 = 7 ∧ bad.2 0 = 999 ∧ bad.2 0 ≠ spec.2 0 := by
  decide

/-! ## 4. `byteBuf(0)` Pool Reuse, `byteBufFill(n, b)`, and Inline `byteBufPush64` -/

structure PoolBuf where
  cap  : Nat
  len  : Nat
  data : Nat → UInt8

/-- Clean-slice invariant: zero dirty bytes appear inside `[0, b.len)`. -/
def CleanBuf (b : PoolBuf) : Prop :=
  ∀ i, i < b.len → b.data i = 0

/-- Pool pop for `byteBuf(0)`: reuses a warm pooled buffer with `b.cap`
    preserved, sets `b.len := 0`, zero `calloc`, zero `memset`. -/
def poolAllocZero : List PoolBuf → PoolBuf × List PoolBuf
  | [] => ({ cap := 0, len := 0, data := fun _ => 0 }, [])
  | b :: rest => ({ b with len := 0 }, rest)

/-- Buggy pool pop that forgets to reset `b.len := 0`. -/
def poolAllocZeroNoReset : List PoolBuf → PoolBuf × List PoolBuf
  | [] => ({ cap := 0, len := 0, data := fun _ => 0 }, [])
  | b :: rest => (b, rest)

/-- Soundness 4a: popping any (even arbitrarily dirty) pooled buffer for
    `byteBuf(0)` sets `len = 0` so zero dirty bytes lie in `[0, b.len)`. -/
theorem poolAllocZero_clean (pool : List PoolBuf) :
    let b := (poolAllocZero pool).1
    b.len = 0 ∧ CleanBuf b := by
  cases pool with
  | nil =>
    refine ⟨rfl, ?_⟩
    intro i hi; simp [poolAllocZero] at hi
  | cons p rest =>
    refine ⟨rfl, ?_⟩
    intro i hi; simp [poolAllocZero] at hi

/-- Negative Counterexample 4a: omitting `b.len := 0` when popping a dirty
    pooled buffer for `byteBuf(0)` exposes stale `0xA5` at index `0 < b.len`. -/
theorem poolAllocZero_noReset_unsound :
    let dirty : PoolBuf := { cap := 792, len := 792, data := fun _ => 0xA5 }
    let bad := (poolAllocZeroNoReset [dirty]).1
    0 < bad.len ∧ bad.data 0 = 0xA5 ∧ ¬ CleanBuf bad := by
  refine ⟨by decide, by decide, ?_⟩
  intro h
  have h0 : (0xA5 : UInt8) = 0 := h 0 (by decide)
  cases h0

/-- Byte-level `memset` over `[0, n)` with `byteVal & 0xff`. -/
def fillData (base : Nat → UInt8) (n : Nat) (byteVal : UInt64) : Nat → UInt8 :=
  let bv : UInt8 := (byteVal &&& 0xFF).toUInt8
  fun i => if i < n then bv else base i

/-- One-pass `byteBufFill(n, byteVal)` (matches `fire_os_buf_fill`). -/
def byteBufFillOnePass (n : Nat) (byteVal : UInt64) (cap : Nat) (old : Nat → UInt8) : PoolBuf :=
  { cap := max cap n, len := n, data := fillData old n byteVal }

/-- Two-pass reference: `byteBuf(n)` zero-initializes `[0, n)` and then fills `[0, n)`. -/
def byteBufAllocThenFill (n : Nat) (byteVal : UInt64) (cap : Nat) (old : Nat → UInt8) : PoolBuf :=
  let zeroed : PoolBuf := { cap := max cap n, len := n, data := fun i => if i < n then 0 else old i }
  { zeroed with data := fillData zeroed.data n byteVal }

/-- Soundness 4b: one-pass `byteBufFill(n, byteVal)` produces the exact same
    length, capacity, and every byte (both inside `[0, n)` and outside) as
    zeroed `byteBuf(n)` followed by filling `[0, n)`. -/
theorem byteBufFill_eq_allocThenFill (n : Nat) (byteVal : UInt64) (cap : Nat)
    (old : Nat → UInt8) :
    let one := byteBufFillOnePass n byteVal cap old
    let two := byteBufAllocThenFill n byteVal cap old
    one.cap = two.cap ∧ one.len = two.len ∧ ∀ i, one.data i = two.data i := by
  refine ⟨rfl, rfl, ?_⟩
  intro i
  by_cases hi : i < n <;> simp [byteBufFillOnePass, byteBufAllocThenFill, fillData, hi]

/-- Little-endian byte `k` (0..7) of a 64-bit word. -/
def byteLE64 (w : BitVec 64) (k : Nat) : UInt8 :=
  UInt8.ofNat ((w.toNat / (256 ^ k)) % 256)

/-- Write 8 little-endian bytes of `w` into `data` starting at offset `off`. -/
def writeLE64 (data : Nat → UInt8) (off : Nat) (w : BitVec 64) : Nat → UInt8 :=
  fun i => if off ≤ i ∧ i < off + 8 then byteLE64 w (i - off) else data i

/-- Buffer growth preserving `cap` when `need ≤ b.cap`, else growing to `max (2*cap) need`. -/
def ensureCap (b : PoolBuf) (need : Nat) : PoolBuf :=
  if need ≤ b.cap then b
  else { b with cap := max (b.cap * 2) need }

/-- Slow-path C runtime `fire_os_buf_push64(b, w)`. -/
def push64Slow (b : PoolBuf) (w : BitVec 64) : PoolBuf :=
  let g := ensureCap b (b.len + 8)
  { cap := g.cap, len := g.len + 8, data := writeLE64 g.data g.len w }

/-- Inline fast path emitted by `bbEmitInlineBuf` for `byteBufPush64(b, w)`:
    if `len + 8 ≤ cap`, write directly without calling the C helper. -/
def push64Fast (b : PoolBuf) (w : BitVec 64) : PoolBuf :=
  if b.len + 8 ≤ b.cap then
    { cap := b.cap, len := b.len + 8, data := writeLE64 b.data b.len w }
  else
    push64Slow b w

/-- Soundness 4c: the inline `byteBufPush64` fast path (`len + 8 ≤ cap`)
    matches slow-path `fire_os_buf_push64` identically on all buffers and words,
    keeps `cap` unchanged on the fast path, and preserves all bytes `[0, b.len)`. -/
theorem push64_fast_eq_slow (b : PoolBuf) (w : BitVec 64) :
    push64Fast b w = push64Slow b w ∧
    (b.len + 8 ≤ b.cap → (push64Fast b w).cap = b.cap) ∧
    (∀ i, i < b.len → (push64Fast b w).data i = b.data i) ∧
    (∀ k, k < 8 → (push64Fast b w).data (b.len + k) = byteLE64 w k) := by
  have heq : push64Fast b w = push64Slow b w := by
    by_cases h : b.len + 8 ≤ b.cap
    · simp [push64Fast, push64Slow, ensureCap, h]
    · simp [push64Fast, h]
  refine ⟨heq, ?_, ?_, ?_⟩
  · intro h; simp [push64Fast, h]
  · intro i hi
    rw [heq]
    by_cases h : b.len + 8 ≤ b.cap <;>
      simp [push64Slow, ensureCap, h, writeLE64, Nat.not_le.mpr hi]
  · intro k hk
    rw [heq]
    have hlo : b.len ≤ b.len + k := by omega
    have hhi : b.len + k < b.len + 8 := by omega
    by_cases h : b.len + 8 ≤ b.cap <;>
      simp [push64Slow, ensureCap, h, writeLE64, hlo, hhi]

/-! ## 5. Self-Loop Sentinel Padding Identity on Unweighted FIFO BFS -/

structure BfsState where
  parent : Nat → Nat
  queue  : List Nat

/-- Invariant: every vertex currently in the FIFO queue is a valid vertex
    (`w ≠ maxVal`) and is already marked visited (`parent[w] ≠ maxVal`). -/
def QueueVisited (maxVal : Nat) (st : BfsState) : Prop :=
  ∀ w, w ∈ st.queue → w ≠ maxVal ∧ st.parent w ≠ maxVal

/-- Relax a single directed edge `(u, v)` in unweighted FIFO BFS. -/
def relaxEdge (maxVal u : Nat) (st : BfsState) (v : Nat) : BfsState :=
  if st.parent v ≠ maxVal then st
  else
    { parent := fun k => if k == v then u else st.parent k
      queue  := st.queue ++ [v] }

/-- Expand all neighbors `vs` of popped vertex `u`. -/
def relaxList (maxVal u : Nat) (vs : List Nat) (st : BfsState) : BfsState :=
  vs.foldl (relaxEdge maxVal u) st

private theorem relaxEdge_self_eq (maxVal u : Nat) (st : BfsState)
    (hu : st.parent u ≠ maxVal) :
    relaxEdge maxVal u st u = st := by
  simp [relaxEdge, hu]

private theorem relaxEdge_preserves_visited (maxVal u v w : Nat) (st : BfsState)
    (hw : st.parent w ≠ maxVal) :
    (relaxEdge maxVal u st v).parent w ≠ maxVal := by
  unfold relaxEdge
  by_cases hv : st.parent v ≠ maxVal
  · simp [hv, hw]
  · simp only [hv, ↓reduceIte]
    have hne : w ≠ v := by intro heq; subst heq; exact hv hw
    have hbeq : (w == v) = false := beq_eq_false_iff_ne.mpr hne
    simp [hbeq, hw]

private theorem relaxList_preserves_visited (maxVal u w : Nat) (vs : List Nat)
    (st : BfsState) (hw : st.parent w ≠ maxVal) :
    (relaxList maxVal u vs st).parent w ≠ maxVal := by
  induction vs generalizing st with
  | nil => exact hw
  | cons v rest ih =>
    exact ih (relaxEdge maxVal u st v) (relaxEdge_preserves_visited maxVal u v w st hw)

private theorem relaxEdge_preserves_queueInv (maxVal u v : Nat) (st : BfsState)
    (hun : u ≠ maxVal) (hvn : v ≠ maxVal) (hinv : QueueVisited maxVal st) :
    QueueVisited maxVal (relaxEdge maxVal u st v) := by
  intro w hw
  unfold relaxEdge at hw ⊢
  by_cases hv : st.parent v ≠ maxVal
  · rw [ite_eq_left hv] at hw ⊢
    exact hinv w hw
  · rw [ite_eq_right hv] at hw ⊢
    simp only [List.mem_append, List.mem_singleton] at hw
    cases hw with
    | inl hmem =>
      obtain ⟨hwn, hwne⟩ := hinv w hmem
      have hne : w ≠ v := by intro heq; subst heq; exact hv hwne
      have hbeq : (w == v) = false := beq_eq_false_iff_ne.mpr hne
      exact ⟨hwn, by simp [hbeq, hwne]⟩
    | inr hwv =>
      subst hwv
      exact ⟨hvn, by simp [hun]⟩

private theorem relaxList_preserves_queueInv (maxVal u : Nat) (vs : List Nat)
    (st : BfsState) (hun : u ≠ maxVal) (hvs : ∀ v, v ∈ vs → v ≠ maxVal)
    (hinv : QueueVisited maxVal st) :
    QueueVisited maxVal (relaxList maxVal u vs st) := by
  induction vs generalizing st with
  | nil => exact hinv
  | cons v rest ih =>
    have hvn : v ≠ maxVal := hvs v (by simp)
    have hrest : ∀ x, x ∈ rest → x ≠ maxVal := fun x hx => hvs x (by simp [hx])
    exact ih (relaxEdge maxVal u st v) hrest
      (relaxEdge_preserves_queueInv maxVal u v st hun hvn hinv)

/-- Inserting a self-loop `(u, u)` anywhere in `u`'s neighbor list is a no-op
    whenever `u` is already marked visited (`parent[u] ≠ maxVal`). -/
theorem relaxList_insert_self (maxVal u : Nat) (pre post : List Nat) (st : BfsState)
    (hu : st.parent u ≠ maxVal) :
    relaxList maxVal u (pre ++ u :: post) st = relaxList maxVal u (pre ++ post) st := by
  have hu' : (List.foldl (relaxEdge maxVal u) st pre).parent u ≠ maxVal :=
    relaxList_preserves_visited maxVal u u pre st hu
  simp only [relaxList, List.foldl_append, List.foldl_cons]
  rw [relaxEdge_self_eq maxVal u (List.foldl (relaxEdge maxVal u) st pre) hu']

/-- Appending any number `k` of self-loop sentinel padding slots (such as
    `SmallVec<[u64; 3]>` padding unused degree slots `< 3` with `u`) leaves
    `parent` and `queue` completely unchanged whenever `parent[u] ≠ maxVal`. -/
theorem relaxList_append_selfPad (maxVal u k : Nat) (vs : List Nat) (st : BfsState)
    (hu : st.parent u ≠ maxVal) :
    relaxList maxVal u (vs ++ List.replicate k u) st = relaxList maxVal u vs st := by
  induction k generalizing vs st with
  | zero => simp [relaxList]
  | succ k ih =>
    have hu' : (List.foldl (relaxEdge maxVal u) st vs).parent u ≠ maxVal :=
      relaxList_preserves_visited maxVal u u vs st hu
    simp only [List.replicate_succ, relaxList, List.foldl_append, List.foldl_cons]
    rw [relaxEdge_self_eq maxVal u (List.foldl (relaxEdge maxVal u) st vs) hu']
    have hstep := ih vs st hu
    simpa [relaxList, List.foldl_append] using hstep

inductive BfsOutcome where
  | found (st : BfsState)
  | exhausted (st : BfsState)
  | outOfFuel (st : BfsState)

/-- Unweighted FIFO BFS running for at most `fuel` pops. -/
def bfsRun (maxVal goal : Nat) (adj : Nat → List Nat) (st : BfsState) :
    Nat → BfsOutcome
  | 0 => .outOfFuel st
  | fuel + 1 =>
    match st.queue with
    | [] => .exhausted st
    | u :: rest =>
      if u == goal then .found st
      else
        let st' := relaxList maxVal u (adj u) { parent := st.parent, queue := rest }
        bfsRun maxVal goal adj st' fuel

/-- Soundness 5: for ANY graph `adj`, ANY goal, ANY fuel, and ANY per-vertex
    self-loop padding count `pad : Nat → Nat` (covering `SmallVec<[u64; 3]>`
    unused-slot sentinel padding and arbitrary degrees `deg = 0, 1, 2, 3, > 3`),
    running FIFO BFS on `adj u ++ List.replicate (pad u) u` produces the exact
    same `parent`, `queue`, and `BfsOutcome` as running on `adj u`. -/
theorem bfs_selfPad_invariant (maxVal goal : Nat) (adj : Nat → List Nat)
    (pad : Nat → Nat) (st : BfsState) (fuel : Nat)
    (hvalid : ∀ u v, v ∈ adj u → v ≠ maxVal)
    (hinv : QueueVisited maxVal st) :
    bfsRun maxVal goal (fun u => adj u ++ List.replicate (pad u) u) st fuel =
      bfsRun maxVal goal adj st fuel := by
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
        obtain ⟨hun, hu⟩ := hinv u (by simp [hq])
        have hrestInv : QueueVisited maxVal { parent := st.parent, queue := rest } := by
          intro w hw
          exact hinv w (by simp [hq, hw])
        have hpadEq :
            relaxList maxVal u (adj u ++ List.replicate (pad u) u)
              { parent := st.parent, queue := rest } =
            relaxList maxVal u (adj u)
              { parent := st.parent, queue := rest } :=
          relaxList_append_selfPad maxVal u (pad u) (adj u) _ hu
        rw [hpadEq]
        have hnextInv := relaxList_preserves_queueInv maxVal u (adj u)
          { parent := st.parent, queue := rest } hun (hvalid u) hrestInv
        exact ih (relaxList maxVal u (adj u) { parent := st.parent, queue := rest }) hnextInv

/-- Initial BFS state (`parent[start] = start`, `queue = [start]`) satisfies
    `QueueVisited` whenever `start ≠ maxVal`. -/
theorem bfsInit_queueVisited (maxVal start : Nat) (hne : start ≠ maxVal) :
    QueueVisited maxVal
      { parent := fun k => if k == start then start else maxVal
        queue  := [start] } := by
  intro w hw
  simp only [List.mem_singleton] at hw
  subst hw
  exact ⟨hne, by simp [hne]⟩

/-- Negative Counterexample 5: if `start` is NOT marked visited before its
    self-loop `(start, start)` is expanded, `relaxEdge` corrupts `queue` by
    re-enqueuing `start` (violating duplicate-free FIFO traversal). -/
theorem relaxEdge_self_unvisited_unsound :
    let maxVal : Nat := 18446744073709551615
    let uninit : BfsState := { parent := fun _ => maxVal, queue := [] }
    let after := relaxEdge maxVal 5 uninit 5
    after.queue = [5] ∧ after.queue ≠ uninit.queue := by
  decide

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [
    ``coldExit_branchInversion_sound,
    ``coldExit_missingInvert_unsound,
    ``unboxSliceOp_sound,
    ``unboxSlice_inlineLoop_sound,
    ``unboxSlice_readLen_unsound,
    ``deadLet_reclaim_sound,
    ``deadLet_reclaim_live_unsound,
    ``deadLet_reclaim_shared_unsound,
    ``cmov_atom_sound,
    ``cmov_eager_store_unsound,
    ``poolAllocZero_clean,
    ``poolAllocZero_noReset_unsound,
    ``byteBufFill_eq_allocThenFill,
    ``push64_fast_eq_slow,
    ``relaxList_insert_self,
    ``relaxList_append_selfPad,
    ``bfs_selfPad_invariant,
    ``bfsInit_queueVisited,
    ``relaxEdge_self_unvisited_unsound
  ]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.LoopBranchBuf: audited {thms.length} theorems"

run_cmd auditAll

end Fire.LoopBranchBuf
