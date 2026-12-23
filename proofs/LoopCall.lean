import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness of a call in an arm of a register loop: `loopCall` in
-- bootstrap/loop.fire (ARM64) and `xlCall` in bootstrap/xloop.fire (x86-64).
--
-- Such a loop keeps its variables in registers that a callee may change. The
-- invariant: when the arm ends, every register that is still in use holds what it held
-- before the call, the result is in its own register, and each cached fact that is kept
-- names a register of the first kind. In use are
--   x0 .. x(n-1)   parameters and slice pointers (cell 262)
--   x8 .. x(r-1)   temporaries; r receives the result
--   x16 and x17    if they hold a parked product (cells 226 and 190)
--   x19 .. x28     which the callee preserves
-- The flags and the Float registers are not on the list. No call may come between a
-- comparison and the code that reads its flags: `lCc` joins two comparisons only if the
-- second one reads variables and literals. A call is refused while a Float register is
-- in use (cell 229 and `lFt`); the constant in d4 is loaded again after the call.
--
-- Registers are numbered 0..30 for x0..x30, 31 for the flags and 32.. for d0.. . The model does
-- not cover the encoding of the instructions, nor the callee's use of its own frame.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.LoopCall

abbrev File := Nat → Nat

def set (m : File) (i v : Nat) : File := fun j => if j = i then v else m j

structure State where
  reg : File
  slot : File

-- The save area: x30 at sp, xN at sp + 16 + 8 * N.
def addr (x : Nat) : Nat := if x = 30 then 0 else 16 + 8 * x

theorem addr_injective {x y : Nat} (h : addr x = addr y) : x = y := by
  unfold addr at h; split at h <;> split at h <;> omega

-- STP and LDP need pairs that lie next to each other, inside the 160 bytes.
theorem addr_pair (j : Nat) (h : j < 9) :
    addr (2 * j + 1) = addr (2 * j) + 8 ∧ addr (2 * j) % 16 = 0 ∧ addr (2 * j + 1) + 8 ≤ 160 := by
  unfold addr; split <;> split <;> omega

def store (at_ : Nat → Nat) (s : State) (x : Nat) : State := { s with slot := set s.slot (at_ x) (s.reg x) }
def load (at_ : Nat → Nat) (s : State) (x : Nat) : State := { s with reg := set s.reg x (s.slot (at_ x)) }

-- `lCv` saves whole pairs.
def saved (n r : Nat) (parked : Bool) (x : Nat) : Bool :=
  let i := x / 2 * 2
  decide (i < n) || (decide (7 < i) && decide (i < r)) || (decide (i = 16) && parked)

def pairs (n r : Nat) (parked : Bool) : List Nat := (List.range 18).filter (saved n r parked)

-- `lCm`: the arguments go to x0, x1, ... in order. A source below the target has been
-- overwritten by then and is read from its save slot.
def moves : List Nat → Nat → State → State
  | [], _, s => s
  | v :: vs, k, s => moves vs (k + 1) { s with reg := set s.reg k (if v < k then s.slot (addr v) else s.reg v) }

-- What a callee may do: anything, except to x19 .. x28.
structure Callee where
  out : File → File
  keeps : ∀ m x, 19 ≤ x → x ≤ 28 → out m x = m x

-- An odd r shares a pair that is loaded again, so its result goes to the slot.
def result (r : Nat) (s : State) : State :=
  if r % 2 = 1 ∧ r < 18 then { s with slot := set s.slot (addr r) (s.reg 0) }
  else { s with reg := set s.reg r (s.reg 0) }

def entry (n r : Nat) (parked : Bool) (args : List Nat) (s : State) : State :=
  moves args 0 ((30 :: pairs n r parked).foldl (store addr) s)

def call (c : Callee) (n r : Nat) (parked : Bool) (args : List Nat) (s : State) : State :=
  let s := entry n r parked args s
  (30 :: pairs n r parked).foldl (load addr) (result r { s with reg := c.out s.reg })

def Live (n r : Nat) (parked : Bool) (x : Nat) : Prop :=
  x < n ∨ (8 ≤ x ∧ x < r ∧ x < 18) ∨ ((x = 16 ∨ x = 17) ∧ parked = true) ∨ (19 ≤ x ∧ x ≤ 28) ∨ x = 30

theorem stores_reg (at_ : Nat → Nat) (l : List Nat) (s : State) : (l.foldl (store at_) s).reg = s.reg := by
  induction l generalizing s with
  | nil => rfl
  | cons x l ih => simp only [List.foldl_cons, ih, store]

theorem stores_slot (l : List Nat) (s : State) (x : Nat) :
    (l.foldl (store addr) s).slot (addr x) = if x ∈ l then s.reg x else s.slot (addr x) := by
  induction l generalizing s with
  | nil => simp
  | cons y l ih =>
    simp only [List.foldl_cons, ih, List.mem_cons]
    by_cases h : x ∈ l
    · simp [h, store]
    · by_cases e : x = y
      · subst e; simp [h, store, set]
      · have : addr x ≠ addr y := fun a => e (addr_injective a)
        simp [h, e, store, set, this]

theorem loads_slot (l : List Nat) (s : State) : (l.foldl (load addr) s).slot = s.slot := by
  induction l generalizing s with
  | nil => rfl
  | cons x l ih => simp only [List.foldl_cons, ih, load]

theorem loads_reg (l : List Nat) (s : State) (x : Nat) :
    (l.foldl (load addr) s).reg x = if x ∈ l then s.slot (addr x) else s.reg x := by
  induction l generalizing s with
  | nil => simp
  | cons y l ih =>
    simp only [List.foldl_cons, ih, List.mem_cons]
    by_cases h : x ∈ l
    · simp [h, load]
    · by_cases e : x = y
      · subst e; simp [h, load, set]
      · simp [h, e, load, set]

theorem moves_slot (vs : List Nat) (k : Nat) (s : State) : (moves vs k s).slot = s.slot := by
  induction vs generalizing k s with
  | nil => rfl
  | cons v vs ih => simp only [moves, ih]

theorem moves_other (vs : List Nat) (k : Nat) (s : State) (x : Nat) (h : x < k ∨ k + vs.length ≤ x) :
    (moves vs k s).reg x = s.reg x := by
  induction vs generalizing k s with
  | nil => rfl
  | cons v vs ih =>
    simp only [List.length_cons] at h
    simp only [moves]
    rw [ih (k + 1) _ (by omega)]
    simp only [set]
    rw [ite_eq_right (by omega)]

-- Every argument register gets what its source held before the first move.
theorem moves_sound (old : File) (vs : List Nat) (k : Nat) (s : State)
    (above : ∀ x, k ≤ x → s.reg x = old x)
    (kept : ∀ v ∈ vs, v < k + vs.length → s.slot (addr v) = old v) :
    ∀ j v, vs[j]? = some v → (moves vs k s).reg (k + j) = old v := by
  induction vs generalizing k s with
  | nil => intro j v h; simp at h
  | cons w vs ih =>
    intro j v h
    simp only [moves]
    cases j with
    | zero =>
      simp only [List.getElem?_cons_zero, Option.some.injEq] at h
      subst h
      rw [moves_other _ _ _ _ (by omega)]
      simp only [Nat.add_zero, set, ite_true]
      split
      · exact kept _ (by simp) (by simp only [List.length_cons]; omega)
      · exact above _ (by omega)
    | succ j =>
      simp only [List.getElem?_cons_succ] at h
      have := ih (k + 1) { s with reg := set s.reg k (if w < k then s.slot (addr w) else s.reg w) }
        (fun x hx => by simp only [set]; rw [ite_eq_right (by omega)]; exact above x (by omega))
        (fun v hv hl => kept v (by simp [hv]) (by simp only [List.length_cons]; omega)) j v h
      rw [← this]; congr 1; omega

theorem mem_pairs {n r : Nat} {parked : Bool} {x : Nat} :
    x ∈ pairs n r parked ↔ x < 18 ∧ saved n r parked x = true := by
  simp [pairs, List.mem_filter, List.mem_range]

theorem live_saved {n r : Nat} {parked : Bool} {x : Nat} (h : Live n r parked x)
    (low : x < 18) : x ∈ pairs n r parked := by
  refine mem_pairs.2 ⟨low, ?_⟩
  simp only [saved, Bool.or_eq_true, Bool.and_eq_true, decide_eq_true_eq]
  rcases h with h | h | h | h | h
  · omega
  · omega
  · exact .inr ⟨by omega, h.2⟩
  · omega
  · omega

-- An even r is not loaded again, provided no product is parked in it.
theorem even_result_free {n r : Nat} {parked : Bool} (_ : n ≤ 8) (h8 : 8 ≤ r)
    (free : parked = true → r ≠ 16) (even : ¬(r % 2 = 1 ∧ r < 18)) : r ∉ pairs n r parked := by
  intro h
  obtain ⟨low, h⟩ := mem_pairs.1 h
  simp only [saved, Bool.or_eq_true, Bool.and_eq_true, decide_eq_true_eq] at h
  rcases h with (h | h) | h
  · exact absurd h (by omega)
  · omega
  · exact free h.2 (by omega)

-- The callee gets its arguments, the result arrives in r, and every register in use
-- keeps its value. `free` holds because `aZ` skips x16 and x17 in a loop that parks products.
theorem call_sound (c : Callee) (n r : Nat) (parked : Bool) (args : List Nat) (s : State)
    (hn : n ≤ 8) (h8 : 8 ≤ r) (h30 : r ≤ 28) (len : args.length ≤ 8)
    (free : parked = true → r ≠ 16) (src : ∀ v ∈ args, v < n ∨ 8 ≤ v) :
    (∀ j v, args[j]? = some v → (entry n r parked args s).reg j = s.reg v) ∧
    (call c n r parked args s).reg r = c.out (entry n r parked args s).reg 0 ∧
    ∀ x, Live n r parked x → x ≠ r → (call c n r parked args s).reg x = s.reg x := by
  have slots : ∀ x, x ∈ 30 :: pairs n r parked → (entry n r parked args s).slot (addr x) = s.reg x := by
    intro x hx
    simp only [entry, moves_slot, stores_slot, hx, ite_true]
  refine ⟨?_, ?_, ?_⟩
  · intro j v h
    have := moves_sound s.reg args 0 ((30 :: pairs n r parked).foldl (store addr) s)
      (fun x _ => by rw [stores_reg])
      (fun v hv hl => by
        rw [stores_slot, ite_eq_left]
        have : v < n := by have := src v hv; omega
        exact List.mem_cons_of_mem _ (live_saved (.inl this) (by omega))) j v h
    simpa [entry] using this
  · simp only [call, loads_reg, result]
    by_cases odd : r % 2 = 1 ∧ r < 18
    · have : r ∈ 30 :: pairs n r parked := by
        refine List.mem_cons_of_mem _ (mem_pairs.2 ⟨odd.2, ?_⟩)
        simp only [saved, Bool.or_eq_true, Bool.and_eq_true, decide_eq_true_eq]; omega
      simp [this, odd, set]
    · have : r ∉ 30 :: pairs n r parked := by
        simp only [List.mem_cons, not_or]
        exact ⟨by omega, even_result_free hn h8 free odd⟩
      simp [this, odd, set]
  · intro x live ne
    simp only [call, loads_reg]
    by_cases h : x ∈ 30 :: pairs n r parked
    · rw [ite_eq_left h, ← slots x h]
      simp only [result]
      split
      · have : addr x ≠ addr r := fun a => ne (addr_injective a)
        simp [set, this]
      · rfl
    · have high : 19 ≤ x ∧ x ≤ 28 := by
        simp only [List.mem_cons, not_or] at h
        by_cases low : x < 18
        · exact absurd (live_saved live low) h.2
        · rcases live with l | l | l | l | l <;> omega
      rw [ite_eq_right h]
      have : (result r { entry n r parked args s with reg := c.out (entry n r parked args s).reg }).reg x
          = c.out (entry n r parked args s).reg x := by
        simp only [result]; split
        · rfl
        · simp [set, ne]
      rw [this, c.keeps _ _ high.1 high.2]
      simp only [entry]
      rw [moves_other _ _ _ _ (by omega), stores_reg]

-- A fact: this register holds this value. `loopRestCse` and `lMt` bring the facts from
-- before the `if` back at its end, so they must hold in both arms.
def Holds (facts : List (Nat × Nat)) (m : File) : Prop := ∀ f ∈ facts, m f.1 = f.2

theorem join_sound (c : Callee) (n r : Nat) (parked taken : Bool) (args : List Nat) (s : State)
    (facts : List (Nat × Nat)) (hn : n ≤ 8) (h8 : 8 ≤ r) (h30 : r ≤ 28) (len : args.length ≤ 8)
    (free : parked = true → r ≠ 16) (src : ∀ v ∈ args, v < n ∨ 8 ≤ v)
    (before : Holds facts s.reg) (live : ∀ f ∈ facts, Live n r parked f.1 ∧ f.1 ≠ r) (other : Nat) :
    Holds facts (if taken then (call c n r parked args s).reg else set s.reg r other) := by
  intro f hf
  obtain ⟨l, ne⟩ := live f hf
  cases taken with
  | true => simp only [ite_true]; rw [(call_sound c n r parked args s hn h8 h30 len free src).2.2 _ l ne]; exact before f hf
  | false => simp [set, ne, before f hf]

-- x86-64. `xlCsPR` pushes the caller-saved registers and `xlToAbi` pushes each argument
-- before the first POP writes an argument register. `abi` numbers those registers.
structure Machine where
  reg : File
  stack : List Nat

def push (m : Machine) (x : Nat) : Machine := { m with stack := m.reg x :: m.stack }
def pop (m : Machine) (x : Nat) : Machine := { reg := set m.reg x (m.stack.headD 0), stack := m.stack.tail }

def toAbi (abi : Nat → Nat) : List Nat → Nat → Machine → Machine
  | [], _, m => m
  | v :: vs, k, m => pop (toAbi abi vs (k + 1) (push m v)) (abi k)

theorem toAbi_stack (abi : Nat → Nat) (vs : List Nat) (k : Nat) (m : Machine) :
    (toAbi abi vs k m).stack = m.stack := by
  induction vs generalizing k m with
  | nil => rfl
  | cons v vs ih => simp [toAbi, pop, push, ih]

theorem toAbi_other (abi : Nat → Nat) (vs : List Nat) (k : Nat) (m : Machine) (x : Nat)
    (h : ∀ j, k ≤ j → j < k + vs.length → abi j ≠ x) : (toAbi abi vs k m).reg x = m.reg x := by
  induction vs generalizing k m with
  | nil => rfl
  | cons v vs ih =>
    simp only [List.length_cons] at h
    simp only [toAbi, pop, set]
    rw [ite_eq_right (fun e => h k (by omega) (by omega) e.symm), ih (k + 1) _ (fun j a b => h j (by omega) (by omega))]
    rfl

theorem toAbi_sound (abi : Nat → Nat) (vs : List Nat) (k : Nat) (m : Machine)
    (inj : ∀ i j, i < k + vs.length → j < k + vs.length → abi i = abi j → i = j) :
    ∀ j v, vs[j]? = some v → (toAbi abi vs k m).reg (abi (k + j)) = m.reg v := by
  induction vs generalizing k m with
  | nil => intro j v h; simp at h
  | cons w vs ih =>
    intro j v h
    simp only [List.length_cons] at inj
    simp only [toAbi, pop, set, toAbi_stack, push, List.headD_cons]
    cases j with
    | zero => simp at h; simp [h]
    | succ j =>
      simp only [List.getElem?_cons_succ] at h
      have lt : j < vs.length := (List.getElem?_eq_some_iff.1 h).1
      rw [ite_eq_right (fun e => by have := inj _ _ (by omega) (by omega) e; omega)]
      have := ih (k + 1) (push m w) (fun i j a b => inj i j (by omega) (by omega)) j v h
      rw [show k + (j + 1) = k + 1 + j by omega]
      exact this

def pushAll (l : List Nat) (m : Machine) : Machine := l.foldl push m
def popAll (l : List Nat) (m : Machine) : Machine := l.foldr (fun x m => pop m x) m

theorem pop_reg (m : Machine) (x : Nat) : (pop m x).reg = set m.reg x (m.stack.headD 0) := rfl
theorem pop_stack (m : Machine) (x : Nat) : (pop m x).stack = m.stack.tail := rfl
theorem push_stack (m : Machine) (x : Nat) : (push m x).stack = m.reg x :: m.stack := rfl

theorem pushAll_reg (l : List Nat) (m : Machine) : (pushAll l m).reg = m.reg := by
  induction l generalizing m with
  | nil => rfl
  | cons x l ih => simp only [pushAll, List.foldl_cons] at *; rw [ih]; rfl

-- What was pushed comes back, whatever happened to the registers in between.
theorem popAll_pushAll (l : List Nat) (m : Machine) (after : File) :
    (popAll l { reg := after, stack := (pushAll l m).stack }).stack = m.stack ∧
    ∀ x, (popAll l { reg := after, stack := (pushAll l m).stack }).reg x = if x ∈ l then m.reg x else after x := by
  induction l generalizing m with
  | nil => exact ⟨rfl, fun x => by simp [popAll]⟩
  | cons y l ih =>
    obtain ⟨st, rg⟩ := ih (push m y)
    simp only [pushAll, popAll, List.foldl_cons, List.foldr_cons] at *
    refine ⟨by rw [pop_stack, st, push_stack, List.tail_cons], fun x => ?_⟩
    rw [pop_reg, st, push_stack, List.headD_cons]
    by_cases e : x = y
    · simp [set, e]
    · simp only [set, e, List.mem_cons, ite_false, false_or]; rw [rg x]; rfl

-- The result waits in an SSE register, outside all this, and then goes to r.
def callX64 (out : File → File) (abi : Nat → Nat) (l args : List Nat) (r : Nat) (m : Machine) : Machine :=
  let e := toAbi abi args 0 (pushAll l m)
  let after := out e.reg
  let m := popAll l { reg := after, stack := e.stack }
  { m with reg := set m.reg r (after 0) }

theorem callX64_sound (out : File → File) (abi : Nat → Nat) (l args : List Nat) (r : Nat) (m : Machine)
    (inj : ∀ i j, i < args.length → j < args.length → abi i = abi j → i = j) :
    (∀ j v, args[j]? = some v → (toAbi abi args 0 (pushAll l m)).reg (abi j) = m.reg v) ∧
    (callX64 out abi l args r m).stack = m.stack ∧
    (callX64 out abi l args r m).reg r = out (toAbi abi args 0 (pushAll l m)).reg 0 ∧
    ∀ x ∈ l, x ≠ r → (callX64 out abi l args r m).reg x = m.reg x := by
  have p := popAll_pushAll l m (out (toAbi abi args 0 (pushAll l m)).reg)
  refine ⟨fun j v h => ?_, ?_, ?_, fun x hx ne => ?_⟩
  · have := toAbi_sound abi args 0 (pushAll l m) (by simpa using inj) j v h
    rw [Nat.zero_add, pushAll_reg] at this; exact this
  · simp only [callX64, toAbi_stack]; exact p.1
  · simp [callX64, set]
  · simp only [callX64, toAbi_stack, set, ne, ite_false]; rw [p.2 x, ite_eq_left hx]

-- A callee that uses the scratch registers: the worst that is allowed.
def busy : Callee where
  out m x := if 19 ≤ x ∧ x ≤ 28 then m x else if x = 0 then m 0 + 10 * m 1 else 99
  keeps := by intro m x a b; simp [a, b]

def plain : State := { reg := fun x => x + 1, slot := fun _ => 0 }

-- f(x1, x0) with moves that never look at the save area: x1 gets the new x0.
theorem argument_swap_counterexample :
    ∃ (s : State), (set (set s.reg 0 (s.reg 1)) 1 (set s.reg 0 (s.reg 1) 0)) 1 ≠ s.reg 0 :=
  ⟨plain, by decide⟩

-- x30 at sp and xN at sp + 8 * N: x0 overwrites the return address.
theorem link_slot_counterexample :
    ∃ (s : State), let at_ := fun x => if x = 30 then 0 else 8 * x
      ([30, 0, 1].foldl (load at_) ([30, 0, 1].foldl (store at_) s)).reg 30 ≠ s.reg 30 :=
  ⟨plain, by decide⟩

-- The compiler parked p * k in x16 before the `if`, but the call did not count it as in
-- use. The code after the `if` still takes x16 for the product.
theorem parked_product_counterexample :
    ∃ (c : Callee) (s : State) (facts : List (Nat × Nat)),
      Holds facts s.reg ∧ (∀ f ∈ facts, Live 2 9 true f.1) ∧ ¬Holds facts (call c 2 9 false [0, 1] s).reg := by
  refine ⟨busy, plain, [(16, 17)], by simp [Holds, plain], by simp [Live], fun h => ?_⟩
  have := h (16, 17) (by simp)
  revert this; decide

-- The first operand of a Float operation waits in d0 (32) while the index of the second
-- one calls. The callee may write d0, and nothing saves it.
theorem float_operand_counterexample :
    ∃ (c : Callee) (s : State), (call c 2 9 true [0, 1] s).reg 32 ≠ s.reg 32 :=
  ⟨busy, plain, by decide⟩

-- The same for a comparison whose flags are read after the call.
theorem pending_flags_counterexample :
    ∃ (c : Callee) (s : State), (call c 2 9 true [0, 1] s).reg 31 ≠ s.reg 31 :=
  ⟨busy, plain, by decide⟩

-- The result in an odd register before the pairs are loaded: LDP x8, x9 overwrites it.
theorem odd_result_counterexample :
    ∃ (c : Callee) (s : State), let e := entry 2 9 false [0, 1] s
      let after := c.out e.reg
      ((30 :: pairs 2 9 false).foldl (load addr) { e with reg := set after 9 (after 0) }).reg 9 ≠ after 0 :=
  ⟨busy, plain, by decide⟩

-- The result in x16 while a product is parked there: why `free` is needed.
theorem parked_result_counterexample :
    ∃ (c : Callee) (s : State),
      (call c 2 16 true [0, 1] s).reg 16 ≠ c.out (entry 2 16 true [0, 1] s).reg 0 :=
  ⟨busy, plain, by decide⟩

-- x86-64 with one move after the other, for the arguments (r1, r0).
theorem x64_order_counterexample :
    ∃ (m : Machine), let a := pop (push m 1) 0
      (pop (push a 0) 1).reg 1 ≠ m.reg 0 :=
  ⟨{ reg := fun x => x + 1, stack := [] }, by decide⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [``addr_injective, ``addr_pair, ``moves_sound, ``call_sound, ``join_sound, ``toAbi_sound,
    ``popAll_pushAll, ``callX64_sound, ``argument_swap_counterexample, ``link_slot_counterexample,
    ``parked_product_counterexample, ``float_operand_counterexample, ``pending_flags_counterexample, ``odd_result_counterexample,
    ``parked_result_counterexample, ``x64_order_counterexample]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.LoopCall: audited {thms.length} theorems"

run_cmd auditAll

end Fire.LoopCall
