import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness of byte masks that share a block on ARM64: `loopMask` and `lMk` in
-- bootstrap/loop.fire, `insKind` in bootstrap/arm.fire. A mask of 64 bytes loads them into four
-- vector registers; a later mask of the same bytes compares what is still there.
--
-- The invariant: walking back from the second mask to the load, no instruction writes memory, the
-- registers of the slice and of the index, or one of the four vector registers; no branch lands
-- behind the load; and the load used the same slice, index and vector registers.
-- So the block is dropped
--   * at every store, whatever its address is: two slices can be the same bytes,
--   * at every call, which stores and which uses the vector registers,
--   * at a join (`patch`) and at a back edge (`lTop`, before the code of the loop is compiled),
--   * at a write of the slice, the index or the vectors, and at anything `insKind` does not know.
-- A branch to a trap does not come back.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.MaskBlock

structure State where
  reg : Nat → Nat
  vec : Nat → Nat
  mem : Nat → Nat

def set (m : Nat → Nat) (i v : Nat) : Nat → Nat := fun j => if j = i then v else m j

inductive Ins where
  | block (v s i : Nat)                         -- vectors v+1..v+4 := 64 bytes at slice s, index i
  | write (r : Nat) (f : State → Nat)           -- one general register
  | vector (r : Nat) (f : State → Nat)          -- one vector register
  | branch                                      -- forward and not taken: nothing changes
  | other (f : State → State)                   -- a store, a call, anything else

-- Part k (0 to 3) of the block: which bytes these are does not matter here.
def part (s : State) (a b k : Nat) : Nat := s.mem ((s.reg a + s.reg b) * 4 + k)

def step (s : State) : Ins → State
  | .block v a b => { s with vec := fun r => if v < r ∧ r ≤ v + 4 then part s a b (r - v - 1) else s.vec r }
  | .write r f => { s with reg := set s.reg r (f s) }
  | .vector r f => { s with vec := set s.vec r (f s) }
  | .branch => s
  | .other f => f s

def run (code : List Ins) (s : State) : State := code.foldl step s

-- `lMk` on the instructions since the last label, the latest one first.
def scan (v a b : Nat) : List Ins → Bool
  | [] => false
  | .block w c d :: _ => w = v && c = a && d = b
  | .write r _ :: rest => r ≠ a && r ≠ b && scan v a b rest
  | .vector r _ :: rest => (r ≤ v || v + 4 < r) && scan v a b rest
  | .branch :: rest => scan v a b rest
  | .other _ :: _ => false

def Holds (v a b : Nat) (s : State) : Prop := ∀ k, k < 4 → s.vec (v + 1 + k) = part s a b k

theorem run_append (a b : List Ins) (s : State) : run (a ++ b) s = run b (run a s) := List.foldl_append

-- Whatever the state at the label is, the vector registers hold the block behind the code.
theorem block_sound (v a b : Nat) (back : List Ins) (s : State) (h : scan v a b back = true) :
    Holds v a b (run back.reverse s) := by
  induction back with
  | nil => simp [scan] at h
  | cons i rest ih =>
    rw [List.reverse_cons, run_append]
    cases i with
    | block w c d =>
      simp only [scan, Bool.and_eq_true, decide_eq_true_eq] at h
      obtain ⟨⟨rfl, rfl⟩, rfl⟩ := h
      intro k hk
      have inside : w < w + 1 + k ∧ w + 1 + k ≤ w + 4 := by omega
      have place : w + 1 + k - w - 1 = k := by omega
      show (if _ then _ else _) = _
      rw [ite_eq_left inside, place]; rfl
    | write r f =>
      simp only [scan, Bool.and_eq_true, decide_eq_true_eq] at h
      obtain ⟨⟨ha, hb⟩, h⟩ := h
      intro k hk
      have same := ih h k hk
      simpa [run, step, part, set, Ne.symm ha, Ne.symm hb] using same
    | vector r f =>
      simp only [scan, Bool.and_eq_true, Bool.or_eq_true, decide_eq_true_eq] at h
      obtain ⟨hr, h⟩ := h
      intro k hk
      have same := ih h k hk
      have ne : v + 1 + k ≠ r := by omega
      show (if _ then _ else _) = _
      rw [ite_eq_right ne]; exact same
    | branch => exact ih h
    | other f => simp [scan] at h

-- So the second mask sees what a load of its own would give it.
theorem share_sound (v a b : Nat) (back : List Ins) (s : State) (h : scan v a b back = true) :
    step (run back.reverse s) (.block v a b) = run back.reverse s := by
  have holds := block_sound v a b back s h
  show State.mk _ _ _ = _
  congr 1
  funext r
  split
  · rename_i inside
    have at_r := holds (r - v - 1) (by omega)
    rw [show v + 1 + (r - v - 1) = r by omega] at at_r
    exact at_r.symm
  · rfl

def start : State := ⟨fun i => i, fun _ => 0, fun i => i⟩

-- A store changes the bytes.
theorem store_counterexample :
    ∃ (store : State → State), ¬ Holds 16 0 1 (run [.block 16 0 1, .other store] start) :=
  ⟨fun s => { s with mem := fun _ => 0 }, fun h => absurd (h 0 (by decide)) (by decide)⟩

-- The register of the index gets the next index.
theorem index_counterexample : ¬ Holds 16 0 1 (run [.block 16 0 1, .write 1 (fun _ => 9)] start) :=
  fun h => absurd (h 0 (by decide)) (by decide)

-- One of the vector registers gets another value.
theorem vector_counterexample : ¬ Holds 16 0 1 (run [.block 16 0 1, .vector 18 (fun _ => 9)] start) :=
  fun h => absurd (h 1 (by decide)) (by decide)

-- The head of a loop: the first round comes from the load, the second one from a load at index 2.
theorem head_counterexample :
    ∃ (enter round : List Ins), Holds 16 0 1 (run enter start) ∧ ¬ Holds 16 0 1 (run (enter ++ round) start) :=
  ⟨[.block 16 0 1], [.block 16 0 2], block_sound 16 0 1 [.block 16 0 1] start (by decide),
    fun h => absurd (h 0 (by decide)) (by decide)⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [``run_append, ``block_sound, ``share_sound, ``store_counterexample, ``index_counterexample,
    ``vector_counterexample, ``head_counterexample]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.MaskBlock: audited {thms.length} theorems"

run_cmd auditAll

end Fire.MaskBlock
