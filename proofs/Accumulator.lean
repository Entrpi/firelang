import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Soundness of the x64 expression lowering in bootstrap/x64.fire (xPc, xK, aJ)
-- and bootstrap/xgenerate.fire (xSwap, xBr).
--
-- `State`: a value can wait in rax for its stack slot. `view` is what the program
-- means by a slot. `flush` stores the value before any other instruction or label,
-- and changes no view. `take` hands it to its one reader without a store.
-- `second_reader` and `no_flush` show why there may be one reader only, and why
-- every instruction has to flush.
--
-- `commit`: a self-call writes its parameters one by one. An argument that lives in
-- a parameter is copied to a stage before the first write. `swap` shows why.
--
-- `jumps`: whether the code of xBr jumps, for a tree of && || and !.
--
-- This is a model of the rules, not of the text of the compiler.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.Accumulator

abbrev W := BitVec 64

structure State where
  rax : W
  slot : Nat → W
  held : Option Nat

def store (f : Nat → W) (i : Nat) (v : W) : Nat → W := fun j => if j = i then v else f j

def view (s : State) (i : Nat) : W := if s.held = some i then s.rax else s.slot i

-- xPc: any instruction or label asks for the position, and stores rax first.
def flush (s : State) : State :=
  match s.held with
  | none => s
  | some h => { s with slot := store s.slot h s.rax, held := none }

-- xK after an instruction that left v in rax.
def keep (s : State) (i : Nat) (v : W) : State := { flush s with rax := v, held := some i }

-- aJ for the slot that waits in rax.
def take (s : State) : State := { s with held := none }

theorem flush_view (s : State) (i : Nat) : view (flush s) i = view s i := by
  unfold flush view
  split
  · rfl
  · rename_i h e
    by_cases c : i = h
    · subst c; simp [store, e]
    · have : ¬ h = i := fun x => c x.symm
      simp [store, e, c, this]

theorem flush_empty (s : State) : (flush s).held = none := by
  unfold flush
  split <;> simp_all

-- Once nothing waits, an instruction may overwrite rax.
theorem clobber (s : State) (v : W) (i : Nat) : view { flush s with rax := v } i = view s i := by
  rw [← flush_view s i]
  simp [view, flush_empty]

theorem keep_value (s : State) (i : Nat) (v : W) : view (keep s i v) i = v := by simp [view, keep]

theorem keep_others (s : State) (i j : Nat) (v : W) (h : j ≠ i) : view (keep s i v) j = view s j := by
  rw [← flush_view s j]
  have : ¬ i = j := fun x => h x.symm
  simp [view, keep, flush_empty, this]

theorem take_value (s : State) (i : Nat) (h : s.held = some i) : s.rax = view s i := by simp [view, h]

theorem take_others (s : State) (i j : Nat) (h : s.held = some i) (n : j ≠ i) : view (take s) j = view s j := by
  have : ¬ i = j := fun x => n x.symm
  simp [view, take, h, this]

theorem second_reader : ∃ (s : State) (i : Nat), s.held = some i ∧ view (take s) i ≠ view s i :=
  ⟨⟨1, fun _ => 0, some 0⟩, 0, rfl, by decide⟩

theorem no_flush : ∃ (s : State) (v : W) (i : Nat), view { s with rax := v } i ≠ view s i :=
  ⟨⟨1, fun _ => 0, some 0⟩, 2, 0, by decide⟩

inductive Source where
  | param (i : Nat)
  | temp (i : Nat)

def meaning (p t : Nat → W) : Source → W
  | .param i => p i
  | .temp i => t i

-- The stage is filled from the old parameters. The writes read it or a temporary.
def commit (p t : Nat → W) (src : Nat → Source) (order : List Nat) : Nat → W :=
  let stage := fun i => match src i with | .param j => p j | .temp _ => 0
  order.foldl (fun q i => store q i (match src i with | .param _ => stage i | .temp j => t j)) p

theorem foldl_store (f : Nat → W) (order : List Nat) (q : Nat → W) (i : Nat) :
    (order.foldl (fun q i => store q i (f i)) q) i = if i ∈ order then f i else q i := by
  induction order generalizing q with
  | nil => simp
  | cons a l ih =>
    simp only [List.foldl_cons, ih, List.mem_cons]
    by_cases m : i ∈ l
    · simp [m]
    · by_cases e : i = a
      · subst e; simp [m, store]
      · simp [m, e, store]

-- In any order, each parameter gets what its argument meant before the call.
theorem commit_simultaneous (p t : Nat → W) (src : Nat → Source) (order : List Nat) (i : Nat) (h : i ∈ order) :
    commit p t src order i = meaning p t (src i) := by
  simp only [commit, foldl_store, h]
  cases src i <;> rfl

theorem swap : ∃ (p : Nat → W) (src : Nat → Nat),
    ([0, 1].foldl (fun q i => store q i (q (src i))) p) 1 ≠ p (src 1) :=
  ⟨fun i => if i = 0 then 7 else 9, fun i => 1 - i, by decide⟩

inductive Test where
  | atom (b : Bool)
  | not (a : Test)
  | both (a b : Test)
  | either (a b : Test)

def eval : Test → Bool
  | .atom b => b
  | .not a => !eval a
  | .both a b => eval a && eval b
  | .either a b => eval a || eval b

-- xBr(f, w): does the code jump? The other branch falls through.
def jumps : Test → Bool → Bool
  | .atom b, w => b == w
  | .not a, w => jumps a !w
  | .both a b, w => if w then (if jumps a !w then false else jumps b w) else (if jumps a w then true else jumps b w)
  | .either a b, w => if w then (if jumps a w then true else jumps b w) else (if jumps a !w then false else jumps b w)

theorem jumps_eq (t : Test) (w : Bool) : jumps t w = (eval t == w) := by
  induction t generalizing w with
  | atom b => rfl
  | not a ih => simp only [jumps, eval, ih]; cases eval a <;> cases w <;> rfl
  | both a b iha ihb => simp only [jumps, eval, iha, ihb]; cases eval a <;> cases eval b <;> cases w <;> rfl
  | either a b iha ihb => simp only [jumps, eval, iha, ihb]; cases eval a <;> cases eval b <;> cases w <;> rfl

theorem wrong_chain : ∃ a b w : Bool, (if (a == w) then true else (b == w)) ≠ ((a && b) == w) := ⟨true, false, true, by decide⟩

open Lean Elab Command in
elab "#audit_accumulator" : command => do
  let allowed := [``propext, ``Classical.choice, ``Quot.sound]
  for name in [``flush_view, ``flush_empty, ``clobber, ``keep_value, ``keep_others, ``take_value, ``take_others, ``second_reader, ``no_flush,
      ``foldl_store, ``commit_simultaneous, ``swap, ``jumps_eq, ``wrong_chain] do
    let axioms ← liftCoreM (collectAxioms name)
    for ax in axioms do
      unless allowed.contains ax do throwError "{name} uses {ax}"

#audit_accumulator

end Fire.Accumulator
