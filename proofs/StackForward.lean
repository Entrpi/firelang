import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness of the ordinary (not loop-pass) x86-64 lowering:
-- `xTake` in bootstrap/x64.fire reads a value that was stored just now from its
-- register and takes the store back when the slot has no other reader; `xRebind`
-- in bootstrap/xgenerate.fire assigns self-tail arguments in one pass; `cgLends`
-- in bootstrap/frame.fire keeps the frame when an argument borrows from it; `xJump`
-- and `cgJump` (ARM64) branch on conditions without computing their value.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.StackForward

abbrev Word := BitVec 64

-- Private frame slots and registers. Neither aliases the other.
structure State where
  reg  : Nat → Word
  slot : Nat → Word

inductive Ins where
  | store (k a : Nat)                 -- slot k := reg a
  | load (b k : Nat)                  -- reg b := slot k
  | move (b a : Nat)                  -- reg b := reg a
  | op (b : Nat) (f : (Nat → Word) → Word)  -- reg b := f registers

def update (m : Nat → Word) (i : Nat) (v : Word) : Nat → Word :=
  fun j => if j = i then v else m j

def Ins.step (s : State) : Ins → State
  | .store k a => { s with slot := update s.slot k (s.reg a) }
  | .load b k  => { s with reg := update s.reg b (s.slot k) }
  | .move b a  => { s with reg := update s.reg b (s.reg a) }
  | .op b f    => { s with reg := update s.reg b (f s.reg) }

def run (s : State) (code : List Ins) : State := code.foldl Ins.step s

def Ins.reads (k : Nat) : Ins → Bool
  | .load _ j => j == k
  | _ => false

-- Same registers, same slots except slot k.
def AgreeBut (k : Nat) (s t : State) : Prop :=
  s.reg = t.reg ∧ ∀ j, j ≠ k → s.slot j = t.slot j

-- The reload becomes a register move. The store stays, so nothing else changes.
theorem forward (s : State) (k a b : Nat) :
    run s [.store k a, .load b k] = run s [.store k a, .move b a] := by
  simp [run, Ins.step, update]

theorem step_agree (k : Nat) (i : Ins) (s t : State) (h : AgreeBut k s t)
    (quiet : i.reads k = false) : AgreeBut k (i.step s) (i.step t) := by
  obtain ⟨regs, slots⟩ := h
  cases i with
  | store j a =>
    refine ⟨regs, fun n hn => ?_⟩
    simp only [Ins.step, update, regs]
    split
    · rfl
    · exact slots n hn
  | load b j =>
    have hj : j ≠ k := by simpa [Ins.reads] using quiet
    exact ⟨by simp only [Ins.step, regs, slots j hj], slots⟩
  | move b a => exact ⟨by simp only [Ins.step, regs], slots⟩
  | op b f => exact ⟨by simp only [Ins.step, regs], slots⟩

theorem run_agree (k : Nat) (code : List Ins) (s t : State) (h : AgreeBut k s t)
    (quiet : ∀ i ∈ code, i.reads k = false) : AgreeBut k (run s code) (run t code) := by
  induction code generalizing s t with
  | nil => exact h
  | cons i rest ih =>
    exact ih _ _ (step_agree k i s t h (quiet i (by simp))) fun j hj => quiet j (by simp [hj])

-- The store is taken back: whatever runs next cannot tell, unless it reads slot k.
theorem take_back (s : State) (k a b : Nat) (code : List Ins)
    (quiet : ∀ i ∈ code, i.reads k = false) :
    AgreeBut k (run (run s [.store k a, .load b k]) code) (run (run s [.move b a]) code) := by
  apply run_agree k code _ _ _ quiet
  constructor
  · simp [run, Ins.step, update]
  · intro j hj
    simp [run, Ins.step, update, hj]

-- Why `aS` forgets the last store: another path may jump to the reload with
-- something else in the register.
theorem jump_target_counterexample :
    ∃ s : State, (run s [.load 1 0]).reg 1 ≠ (run s [.move 1 0]).reg 1 :=
  ⟨⟨fun _ => 0, fun _ => 1⟩, by simp [run, Ins.step, update]⟩

-- Why `xTemp` excludes variables: a later use still reads the slot.
theorem variable_counterexample :
    ∃ s : State, (run (run s [.store 0 0, .load 1 0]) [.load 2 0]).reg 2 ≠
      (run (run s [.move 1 0]) [.load 2 0]).reg 2 :=
  ⟨⟨fun _ => 1, fun _ => 0⟩, by simp [run, Ins.step, update]⟩

-- Self-tail arguments. `one` assigns them in order, `both` all at once.
def one (m : Nat → Word) : List (Nat × Nat) → Nat → Word
  | [] => m
  | (d, s) :: rest => one (update m d (m s)) rest

def both (m : Nat → Word) (moves : List (Nat × Nat)) : Nat → Word :=
  fun j => match moves.find? (·.1 == j) with
    | some (_, s) => m s
    | none => m j

theorem one_frame (moves : List (Nat × Nat)) (m : Nat → Word) (j : Nat)
    (h : ∀ p ∈ moves, p.1 ≠ j) : one m moves j = m j := by
  induction moves generalizing m with
  | nil => rfl
  | cons p rest ih =>
    rw [one, ih _ fun q hq => h q (by simp [hq])]
    have := h p (by simp)
    simp [update, Ne.symm this]

-- `xClash` is false: no source is a destination, and destinations are distinct.
theorem rebind (moves : List (Nat × Nat)) (m : Nat → Word)
    (distinct : (moves.map (·.1)).Nodup)
    (clear : ∀ p ∈ moves, ∀ q ∈ moves, p.2 ≠ q.1) : one m moves = both m moves := by
  induction moves generalizing m with
  | nil => rfl
  | cons p rest ih =>
    obtain ⟨d, s⟩ := p
    simp only [List.map_cons, List.nodup_cons, List.mem_map, not_exists, not_and] at distinct
    have hd : ∀ q ∈ rest, q.1 ≠ d := fun q hq h => distinct.1 q hq h
    funext j
    rw [one]
    by_cases hj : j = d
    · subst hj
      rw [one_frame rest _ j hd]
      simp [both, update]
    · rw [ih _ distinct.2 fun q hq r hr => clear q (by simp [hq]) r (by simp [hr])]
      have hne : (d == j) = false := by simpa using Ne.symm hj
      simp only [both, List.find?_cons, hne]
      cases found : rest.find? (·.1 == j) with
      | none => simp [update, hj]
      | some q =>
        have hq := List.mem_of_find?_eq_some found
        have : q.2 ≠ d := clear q (by simp [hq]) (d, s) (by simp)
        simp [update, this]

-- Swapped parameters need the two passes of `xSwap`.
theorem swap_counterexample :
    ∃ m : Nat → Word, one m [(0, 1), (1, 0)] 1 ≠ both m [(0, 1), (1, 0)] 1 :=
  ⟨fun j => if j = 0 then 1 else 0, by simp [one, both, update]⟩

-- Storage of the running activation. A jump frees its owners; a call does not.
def freed (live : Nat → Option Word) (owners : List Nat) : Nat → Option Word :=
  fun j => if j ∈ owners then none else live j

theorem jump_keeps_unlent (live : Nat → Option Word) (owners args : List Nat)
    (unlent : ∀ a ∈ args, a ∉ owners) : ∀ a ∈ args, freed live owners a = live a := by
  intro a ha
  simp [freed, unlent a ha]

theorem lent_counterexample :
    ∃ (live : Nat → Option Word) (owners args : List Nat), ∃ a ∈ args, freed live owners a ≠ live a :=
  ⟨fun _ => some 0, [0], [0], 0, by simp, by simp [freed]⟩

-- Conditions over atoms whose truth is already known.
inductive Cond where
  | atom (b : Bool)
  | not (a : Cond)
  | and (a b : Cond)
  | or (a b : Cond)
  | imp (a b : Cond)

def Cond.value : Cond → Bool
  | .atom b => b
  | .not a => !a.value
  | .and a b => a.value && b.value
  | .or a b => a.value || b.value
  | .imp a b => !a.value || b.value

-- Is the branch "e is w" taken? A pair either branches on each operand in turn, or
-- the first operand jumps over the branch of the second.
def Cond.taken : Cond → Bool → Bool
  | .atom b, w => b == w
  | .not a, w => a.taken (!w)
  | .and a b, true => !a.taken false && b.taken true
  | .and a b, false => a.taken false || b.taken false
  | .or a b, true => a.taken true || b.taken true
  | .or a b, false => !a.taken true && b.taken false
  | .imp a b, true => a.taken false || b.taken true
  | .imp a b, false => !a.taken false && b.taken false

theorem taken_iff_value (e : Cond) (w : Bool) : e.taken w = (e.value == w) := by
  induction e generalizing w with
  | atom b => rfl
  | not a ih => simp only [Cond.taken, Cond.value, ih]; cases a.value <;> cases w <;> rfl
  | and a b iha ihb =>
    cases w <;> simp only [Cond.taken, Cond.value, iha, ihb] <;> cases a.value <;> cases b.value <;> rfl
  | or a b iha ihb =>
    cases w <;> simp only [Cond.taken, Cond.value, iha, ihb] <;> cases a.value <;> cases b.value <;> rfl
  | imp a b iha ihb =>
    cases w <;> simp only [Cond.taken, Cond.value, iha, ihb] <;> cases a.value <;> cases b.value <;> rfl

-- An implication is not a disjunction of the same operands: its first one is negated.
theorem implication_polarity_counterexample :
    ∃ a b : Cond, (a.taken true || b.taken true) ≠ ((Cond.imp a b).value == true) :=
  ⟨.atom true, .atom false, by decide⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [``forward, ``take_back, ``jump_target_counterexample, ``variable_counterexample,
    ``rebind, ``swap_counterexample, ``jump_keeps_unlent, ``lent_counterexample,
    ``taken_iff_value, ``implication_polarity_counterexample]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.StackForward: audited {thms.length} theorems"

run_cmd auditAll

end Fire.StackForward
