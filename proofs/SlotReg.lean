import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness of loads from frame slots on ARM64: `slotReg` and `aE` in
-- bootstrap/arm.fire. A load of a slot becomes a move from the register that still holds it.
--
-- The invariant: walking back from the load, the first instruction that stores the slot from a
-- register, or loads it into one, tells which register holds it, if no instruction behind it
-- writes that register or the slot. A pair of registers stored at once is two stores.
-- What ends it, so that nothing is remembered beyond:
--   * a join, the last place where a branch can land. `patch` records it, since each branch gets
--     its target when the target is the next instruction;
--   * a back edge: `cgStart` records the head of a function that calls itself last;
--   * a call, which writes many registers. One that waits for its address must not look like a
--     branch, so `cgLink` and `callSlot` emit the call instruction at once;
--   * a store through a pointer, also a pair, unless its base is the stack pointer: it could
--     reach the frame, and the offset in it says nothing about the slot;
--   * anything else that writes more than one register or that `insKind` does not know.
-- A write of the register that was found forgets it. A branch to a trap does not come back, so
-- the code behind it is reached only when it is not taken. A slot that is read in the middle of
-- an expression is a let or a parameter: nothing writes it before the expression ends, and
-- `cgLift` may leave it in its register (GeneralPath.lean).
set_option autoImplicit false
set_option warningAsError true

namespace Fire.SlotReg

structure State where
  reg : Nat → Nat
  slot : Nat → Nat

def set (m : Nat → Nat) (i v : Nat) : Nat → Nat := fun j => if j = i then v else m j

inductive Ins where
  | store (n r : Nat)                          -- slot n := register r
  | load (r n : Nat)                           -- register r := slot n
  | write (r : Nat) (f : State → Nat)          -- one register, from anything
  | branch                                     -- not taken: nothing changes
  | other (f : State → State)                  -- a call, a store through a pointer

def step (s : State) : Ins → State
  | .store n r => { s with slot := set s.slot n (s.reg r) }
  | .load r n => { s with reg := set s.reg r (s.slot n) }
  | .write r f => { s with reg := set s.reg r (f s) }
  | .branch => s
  | .other f => f s

def run (code : List Ins) (s : State) : State := code.foldl step s

-- `slotReg` on the instructions since the last label, the latest one first.
def scan (n : Nat) : List Ins → Option Nat
  | [] => none
  | .store m r :: rest => if m = n then some r else scan n rest
  | .load r m :: rest => if m = n then some r else keep r (scan n rest)
  | .write r _ :: rest => keep r (scan n rest)
  | .branch :: rest => scan n rest
  | .other _ :: _ => none
where
  keep (r : Nat) : Option Nat → Option Nat
    | some q => if q = r then none else some q
    | none => none

theorem run_append (a b : List Ins) (s : State) : run (a ++ b) s = run b (run a s) := List.foldl_append

theorem keep_some (r q : Nat) (o : Option Nat) (h : scan.keep r o = some q) : o = some q ∧ q ≠ r := by
  cases o with
  | none => simp [scan.keep] at h
  | some p =>
    simp only [scan.keep] at h
    split at h
    · simp at h
    · simp only [Option.some.injEq] at h; subst h; exact ⟨rfl, by assumption⟩

-- Whatever the state at the label is, the register holds the slot behind the code.
theorem scan_sound (n q : Nat) (back : List Ins) (s : State) (h : scan n back = some q) :
    (run back.reverse s).reg q = (run back.reverse s).slot n := by
  induction back with
  | nil => simp [scan] at h
  | cons i rest ih =>
    rw [List.reverse_cons, run_append]
    have after (r v : Nat) (ne : q ≠ r) : set (run rest.reverse s).reg r v q = (run rest.reverse s).reg q := by
      simp [set, ne]
    cases i with
    | store m r =>
      simp only [scan] at h
      split at h
      · simp only [Option.some.injEq] at h; subst h
        rename_i e; subst e
        simp [run, step, set]
      · have := ih h
        rename_i ne
        simp only [run, List.foldl_cons, List.foldl_nil, step, set] at *
        rw [ite_eq_right (fun e => ne e.symm)]; exact this
    | load r m =>
      simp only [scan] at h
      split at h
      · simp only [Option.some.injEq] at h; subst h
        rename_i e; subst e
        simp [run, step, set]
      · obtain ⟨h, ne⟩ := keep_some _ _ _ h
        show set _ r _ q = _
        rw [after r _ ne]; exact ih h
    | write r f =>
      simp only [scan] at h
      obtain ⟨h, ne⟩ := keep_some _ _ _ h
      show set _ r _ q = _
      rw [after r _ ne]; exact ih h
    | branch => exact ih h
    | other f => simp [scan] at h

-- So the move does what the load does.
theorem load_sound (n q r : Nat) (back : List Ins) (s : State) (h : scan n back = some q) :
    step (run back.reverse s) (.load r n) = step (run back.reverse s) (.write r (fun s => s.reg q)) := by
  simp only [step, scan_sound n q back s h]

-- One way stores register 9, the other one register 10, and both meet at the load.
theorem label_counterexample :
    ∃ (one two : List Ins) (first : Bool) (s : State), scan 0 two.reverse = some 10 ∧
      (run (if first then one else two) s).reg 10 ≠ (run (if first then one else two) s).slot 0 :=
  ⟨[.store 0 9], [.store 0 10], true, ⟨fun i => i, fun _ => 0⟩, by decide⟩

-- The register got another value since.
theorem overwritten_counterexample :
    ∃ (code : List Ins) (s : State), code.head? = some (.store 0 9) ∧ (run code s).reg 9 ≠ (run code s).slot 0 :=
  ⟨[.store 0 9, .write 9 (fun _ => 7)], ⟨fun i => i, fun _ => 0⟩, rfl, by decide⟩

-- A call that is taken for a branch, because its place still holds 0.
theorem call_counterexample :
    ∃ (call : State → State) (s : State), scan 0 [.branch, .store 0 9] = some 9 ∧
      (run [.store 0 9, .other call] s).reg 9 ≠ (run [.store 0 9, .other call] s).slot 0 :=
  ⟨fun s => { s with reg := fun _ => 1 }, ⟨fun i => i, fun _ => 0⟩, by decide⟩

-- A store through a pointer that points to the slot.
theorem pointer_counterexample :
    ∃ (store : State → State) (s : State),
      (run [.store 0 9, .other store] s).reg 9 ≠ (run [.store 0 9, .other store] s).slot 0 :=
  ⟨fun s => { s with slot := set s.slot 0 5 }, ⟨fun i => i, fun _ => 0⟩, by decide⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [``run_append, ``keep_some, ``scan_sound, ``load_sound, ``label_counterexample, ``overwritten_counterexample,
    ``call_counterexample, ``pointer_counterexample]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.SlotReg: audited {thms.length} theorems"

run_cmd auditAll

end Fire.SlotReg
