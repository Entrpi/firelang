import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness of the frame planner `cgPlan` in bootstrap/frame.fire.
-- Only one arm of an `if` runs, so both arms take their slots from the same place.
-- The value of a let has a slot in front of the slots that compute it, and those are
-- free again when the value is there. (`cgPlan` keeps the slots of a let that names
-- an array or a part of one, because later code reads its bounds from them.)
-- What outlives all this does not share: `cgPins` gives the header of every literal its
-- own slot below the shared ones, because a self-tail jump may carry the address
-- of the header into the next round. (A `nat` is pinned too: it is initialized at
-- entry and cleared at exit.) A saved register is shared like a slot, so it is one
-- here.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.ArmSlots

-- A word, or the address of the slot that holds a literal's header.
inductive Val where
  | word (n : Nat)
  | at (p : Nat)
  deriving DecidableEq

inductive Exp where
  | var (i : Nat)                          -- 0 is the innermost let
  | const (n : Nat)
  | lit (p : Nat)                          -- header in slot p; the value is its address
  | read (a : Exp)                         -- through an address
  | op (f : Val → Val → Nat) (a b : Exp)
  | bind (a b : Exp)
  | ite (c a b : Exp)

abbrev Slots := Nat → Val

def update (m : Slots) (i : Nat) (v : Val) : Slots := fun j => if j = i then v else m j

def push {α : Type} (x : α) (env : Nat → α) : Nat → α
  | 0 => x
  | i + 1 => env i

-- What a program means. `text p` is what the literal of slot p says.
def eval (text : Nat → Nat) (vars : Nat → Val) : Exp → Val
  | .var i => vars i
  | .const n => .word n
  | .lit p => .at p
  | .read a => match eval text vars a with
    | .at p => .word (text p)
    | .word n => .word n
  | .op f a b => .word (f (eval text vars a) (eval text vars b))
  | .bind a b => eval text (push (eval text vars a) vars) b
  | .ite c a b => if eval text vars c = .word 0 then eval text vars b else eval text vars a

-- The first slot that is free after e, if n is free before it. The arms of an `if`
-- both start behind the condition, and the longer one counts. A let keeps slot n.
def next : Exp → Nat → Nat
  | .var _, n => n
  | .const _, n | .lit _, n => n + 1
  | .read a, n => next a n + 1
  | .op _ a b, n => next b (next a n) + 1
  | .bind _ b, n => next b (n + 1)
  | .ite c a b, n => max (next a (next c n)) (next b (next c n)) + 1

-- The end of all slots that e uses, also those that are free again.
def size : Exp → Nat → Nat
  | .var _, n => n
  | .const _, n | .lit _, n => n + 1
  | .read a, n => max (size a n) (next a n + 1)
  | .op _ a b, n => max (size a n) (max (size b (next a n)) (next b (next a n) + 1))
  | .bind a b, n => max (size a (n + 1)) (max (n + 1) (size b (n + 1)))
  | .ite c a b, n => max (size c n) (max (max (size a (next c n)) (size b (next c n)))
      (max (next a (next c n)) (next b (next c n)) + 1))

-- The slot of the value of e, if its variables live in the slots `env`.
def home (env : Nat → Nat) : Exp → Nat → Nat
  | .var i, _ => env i
  | .const _, n | .lit _, n => n
  | .read a, n => next a n
  | .op _ a b, n => next b (next a n)
  | .bind _ b, n => home (push n env) b (n + 1)
  | .ite c a b, n => max (next a (next c n)) (next b (next c n))

def behind (m : Slots) : Val → Val
  | .at p => m p
  | v => v

def Val.nat : Val → Nat
  | .word n => n
  | .at _ => 0

-- The generated code: every value goes through its slot.
def run (text : Nat → Nat) (env : Nat → Nat) : Exp → Nat → Slots → Slots
  | .var _, _, m => m
  | .const w, n, m => update m n (.word w)
  | .lit p, n, m => update (update m p (.word (text p))) n (.at p)
  | .read a, n, m =>
    let m := run text env a n m
    update m (next a n) (behind m (m (home env a n)))
  | .op f a b, n, m =>
    let m := run text env b (next a n) (run text env a n m)
    update m (next b (next a n)) (.word (f (m (home env a n)) (m (home env b (next a n)))))
  | .bind a b, n, m =>
    let m := run text env a (n + 1) m
    run text (push n env) b (n + 1) (update m n (m (home env a (n + 1))))
  | .ite c a b, n, m =>
    let m := run text env c n m
    let last := max (next a (next c n)) (next b (next c n))
    if m (home env c n) = .word 0 then
      let m := run text env b (next c n) m
      update m last (m (home env b (next c n)))
    else
      let m := run text env a (next c n) m
      update m last (m (home env a (next c n)))

-- Every header lies below P, where nothing else is stored.
def Pinned (P : Nat) : Exp → Prop
  | .var _ | .const _ => True
  | .lit p => p < P
  | .read a => Pinned P a
  | .op _ a b | .bind a b => Pinned P a ∧ Pinned P b
  | .ite c a b => Pinned P c ∧ Pinned P a ∧ Pinned P b

-- An address in use points to a header below P that has been written.
def Good (text : Nat → Nat) (P : Nat) (m : Slots) (v : Val) : Prop :=
  ∀ p, v = .at p → p < P ∧ m p = .word (text p)

-- What code from slot n on may do to the frame.
structure Keeps (text : Nat → Nat) (P n : Nat) (m m' : Slots) : Prop where
  slots : ∀ j, P ≤ j → j < n → m' j = m j
  pins : ∀ p, p < P → m' p = m p ∨ m' p = .word (text p)

theorem Keeps.refl (text : Nat → Nat) (P n : Nat) (m : Slots) : Keeps text P n m m :=
  ⟨fun _ _ _ => rfl, fun _ _ => .inl rfl⟩

theorem Keeps.trans {text : Nat → Nat} {P n k : Nat} {m m' m'' : Slots} (le : n ≤ k)
    (h : Keeps text P n m m') (h' : Keeps text P k m' m'') : Keeps text P n m m'' where
  slots j hp hj := (h'.slots j hp (by omega)).trans (h.slots j hp hj)
  pins p hp := by
    cases h'.pins p hp with
    | inl e => rw [e]; exact h.pins p hp
    | inr e => exact .inr e

theorem Keeps.write {text : Nat → Nat} {P n k : Nat} {m m' : Slots} (le : n ≤ k) (pk : P ≤ k)
    (h : Keeps text P n m m') (v : Val) : Keeps text P n m (update m' k v) where
  slots j hp hj := by simp [update, Nat.ne_of_lt (Nat.lt_of_lt_of_le hj le), h.slots j hp hj]
  pins p hp := by simp [update, Nat.ne_of_lt (Nat.lt_of_lt_of_le hp pk), h.pins p hp]

theorem Good.keep {text : Nat → Nat} {P n : Nat} {m m' : Slots} {v : Val}
    (h : Keeps text P n m m') (g : Good text P m v) : Good text P m' v := by
  intro p hv
  obtain ⟨hp, hm⟩ := g p hv
  refine ⟨hp, ?_⟩
  cases h.pins p hp with
  | inl e => rw [e, hm]
  | inr e => exact e

theorem good_word (text : Nat → Nat) (P : Nat) (m : Slots) (n : Nat) : Good text P m (.word n) :=
  fun _ h => by cases h

theorem next_le (e : Exp) (n : Nat) : n ≤ next e n := by
  induction e generalizing n with
  | var i => exact Nat.le_refl _
  | const w => simp [next]
  | lit p => simp [next]
  | read a ih => have := ih n; simp only [next]; omega
  | op f a b iha ihb => have := iha n; have := ihb (next a n); simp only [next]; omega
  | bind a b _ ihb => have := ihb (n + 1); simp only [next]; omega
  | ite c a b ihc iha ihb =>
    have := ihc n; have := iha (next c n); simp only [next]; omega

-- Where the variables are, and that the slots hold their values.
structure Env (text : Nat → Nat) (P n : Nat) (env : Nat → Nat) (vars : Nat → Val) (m : Slots) : Prop where
  low : ∀ i, P ≤ env i ∧ env i < n
  holds : ∀ i, m (env i) = vars i
  good : ∀ i, Good text P m (vars i)

theorem Env.keep {text : Nat → Nat} {P n k : Nat} {env : Nat → Nat} {vars : Nat → Val} {m m' : Slots}
    (h : Env text P n env vars m) (le : n ≤ k) (s : Keeps text P n m m') : Env text P k env vars m' where
  low i := ⟨(h.low i).1, Nat.lt_of_lt_of_le (h.low i).2 le⟩
  holds i := (s.slots _ (h.low i).1 (h.low i).2).trans (h.holds i)
  good i := (h.good i).keep s

theorem home_range (P : Nat) (e : Exp) (n : Nat) (env : Nat → Nat) (pn : P ≤ n)
    (low : ∀ i, P ≤ env i ∧ env i < n) : P ≤ home env e n ∧ home env e n < next e n := by
  induction e generalizing n env with
  | var i => exact low i
  | const w | lit p => simp only [home, next]; omega
  | read a ih => have := next_le a n; simp only [home, next]; omega
  | op f a b iha ihb => have := next_le a n; have := next_le b (next a n); simp only [home, next]; omega
  | bind a b _ ihb =>
    apply ihb _ _ (by omega)
    intro i
    cases i with
    | zero => simp only [push]; omega
    | succ i => have := low i; simp only [push]; omega
  | ite c a b ihc iha ihb =>
    have := next_le c n; have := next_le a (next c n); simp only [home, next]; omega

-- Code for e computes its value, keeps every slot below n, and leaves nothing in
-- the headers but what their literals say.
theorem plan_sound (text : Nat → Nat) (P : Nat) (e : Exp) (n : Nat) (env : Nat → Nat)
    (vars : Nat → Val) (m : Slots) (pn : P ≤ n) (pinned : Pinned P e) (h : Env text P n env vars m) :
    run text env e n m (home env e n) = eval text vars e ∧ Keeps text P n m (run text env e n m) ∧
      Good text P (run text env e n m) (eval text vars e) := by
  induction e generalizing n env vars m with
  | var i => exact ⟨h.holds i, .refl .., h.good i⟩
  | const w =>
    exact ⟨by simp [run, home, eval, update], (Keeps.refl ..).write (Nat.le_refl n) pn _, good_word _ _ _ _⟩
  | lit p =>
    have hp : p < P := pinned
    have ne : p ≠ n := by omega
    refine ⟨by simp [run, home, eval, update], ⟨fun j hj hn => ?_, fun q hq => ?_⟩, fun q hq => ?_⟩
    · have : j ≠ p := by omega
      have : j ≠ n := by omega
      simp [run, update, *]
    · have : q ≠ n := by omega
      by_cases e : q = p <;> simp [run, update, *]
    · cases hq
      exact ⟨hp, by simp [run, update, ne]⟩
  | read a ih =>
    obtain ⟨value, keeps, good⟩ := ih n env vars m pn pinned h
    have le := next_le a n
    refine ⟨?_, keeps.write le (by omega) _, ?_⟩
    · simp only [run, home, eval, update, value]
      cases ev : eval text vars a with
      | word w => simp [behind]
      | «at» p => simp [behind, (good p ev).2]
    · simp only [eval]; split <;> exact good_word _ _ _ _
  | op f a b iha ihb =>
    have la := next_le a n
    have lb := next_le b (next a n)
    obtain ⟨va, ka, ga⟩ := iha n env vars m pn pinned.1 h
    obtain ⟨vb, kb, gb⟩ := ihb (next a n) env vars _ (by omega) pinned.2 (h.keep la ka)
    have ra := home_range P a n env pn h.low
    refine ⟨?_, (ka.trans la kb).write (by omega) (by omega) _, good_word _ _ _ _⟩
    simp only [run, home, eval, update, vb, kb.slots _ ra.1 ra.2, va]
    simp
  | bind a b iha ihb =>
    obtain ⟨va, ka, ga⟩ := iha (n + 1) env vars m (by omega) pinned.1 (h.keep (Nat.le_succ n) (.refl ..))
    have k := ((Keeps.refl text P n m).trans (Nat.le_succ n) ka).write (Nat.le_refl n) pn
      (run text env a (n + 1) m (home env a (n + 1)))
    have keep := h.keep (Nat.le_succ n) k
    obtain ⟨vb, kb, gb⟩ := ihb (n + 1) (push n env) (push (eval text vars a) vars)
      (update (run text env a (n + 1) m) n (run text env a (n + 1) m (home env a (n + 1)))) (by omega) pinned.2
      ⟨fun i => by cases i with | zero => simp only [push]; omega | succ i => exact keep.low i,
        fun i => by cases i with | zero => simp [push, update, va] | succ i => exact keep.holds i,
        fun i => by cases i with
          | zero => exact ga.keep ((Keeps.refl ..).write (Nat.le_refl n) pn _)
          | succ i => exact keep.good i⟩
    exact ⟨vb, k.trans (Nat.le_succ n) kb, gb⟩
  | ite c a b ihc iha ihb =>
    have lc := next_le c n
    have la := next_le a (next c n)
    have lb := next_le b (next c n)
    obtain ⟨vc, kc, gc⟩ := ihc n env vars m pn pinned.1 h
    have keep := h.keep lc kc
    simp only [run, home, eval, vc]
    split
    · obtain ⟨vb, kb, gb⟩ := ihb (next c n) env vars _ (by omega) pinned.2.2 keep
      have k := kc.trans lc kb
      exact ⟨by simp [update, vb], k.write (by omega) (by omega) _,
        by rw [vb]; exact gb.keep ((Keeps.refl ..).write (Nat.le_max_right ..) (by omega) _)⟩
    · obtain ⟨va, ka, ga⟩ := iha (next c n) env vars _ (by omega) pinned.2.1 keep
      have k := kc.trans lc ka
      exact ⟨by simp [update, va], k.write (by omega) (by omega) _,
        by rw [va]; exact ga.keep ((Keeps.refl ..).write (Nat.le_max_left ..) (by omega) _)⟩

-- A frame of `size e n` slots holds everything that the code writes.
theorem size_covers (text : Nat → Nat) (P : Nat) (e : Exp) (n : Nat) (env : Nat → Nat) (m : Slots)
    (pn : P ≤ n) (pinned : Pinned P e) (j : Nat) (out : size e n ≤ j) : run text env e n m j = m j := by
  induction e generalizing n env m with
  | var i => rfl
  | const w => simp only [size] at out; simp [run, update, show j ≠ n by omega]
  | lit p =>
    have hp : p < P := pinned
    simp only [size] at out
    simp [run, update, show j ≠ n by omega, show j ≠ p by omega]
  | read a ih =>
    simp only [size] at out
    simp [run, update, show j ≠ next a n by omega, ih n env m pn pinned (by omega)]
  | op f a b iha ihb =>
    have := next_le a n
    simp only [size] at out
    simp [run, update, show j ≠ next b (next a n) by omega, iha n env m pn pinned.1 (by omega),
      ihb (next a n) env _ (by omega) pinned.2 (by omega)]
  | bind a b iha ihb =>
    simp only [size] at out
    simp [run, update, show j ≠ n by omega, iha (n + 1) env m (by omega) pinned.1 (by omega),
      ihb (n + 1) (push n env) _ (by omega) pinned.2 (by omega)]
  | ite c a b ihc iha ihb =>
    have := next_le c n
    simp only [size] at out
    simp only [run]
    split <;> simp [update, show j ≠ max (next a (next c n)) (next b (next c n)) by omega,
      ihc n env m pn pinned.1 (by omega), iha (next c n) env _ (by omega) pinned.2.1 (by omega),
      ihb (next c n) env _ (by omega) pinned.2.2 (by omega)]

-- A self-tail loop with one parameter, in slot P. A jump writes the argument there,
-- also if it is the address of a header that this round wrote.
def rounds (text : Nat → Nat) (P : Nat) (step : Exp) : Nat → Slots → Slots
  | 0, m => m
  | k + 1, m =>
    let m := run text (fun _ => P) step (P + 1) m
    rounds text P step k (update m P (m (home (fun _ => P) step (P + 1))))

def iterate (text : Nat → Nat) (step : Exp) : Nat → Val → Val
  | 0, v => v
  | k + 1, v => iterate text step k (eval text (fun _ => v) step)

theorem rounds_sound (text : Nat → Nat) (P : Nat) (step : Exp) (pinned : Pinned P step) (k : Nat)
    (m : Slots) (good : Good text P m (m P)) : rounds text P step k m P = iterate text step k (m P) := by
  induction k generalizing m with
  | zero => rfl
  | succ k ih =>
    obtain ⟨value, _, g⟩ := plan_sound text P step (P + 1) (fun _ => P) (fun _ => m P) m (by omega) pinned
      ⟨fun _ => by omega, fun _ => rfl, fun _ => good⟩
    have jump : ∀ (m' : Slots) (v : Val), Good text P m' v → Good text P (update m' P v) v :=
      fun m' v g p hv => ⟨(g p hv).1, by have := g p hv; simp [update, Nat.ne_of_lt this.1, this.2]⟩
    simp only [rounds, iterate, value]
    rw [ih _ (by simpa [update] using jump _ _ g)]
    simp [update]

-- A slot that is live across the `if` must lie below both arms: planned from its own
-- slot, an arm overwrites it.
theorem live_across_counterexample :
    ∃ (e : Exp) (m : Slots), run (fun _ => 0) (fun _ => 1) e 1 m 1 ≠ m 1 :=
  ⟨.ite (.var 0) (.const 7) (.const 8), fun _ => .word 5, by decide⟩

-- The slot of a let must not be among those that are free again: here x is in slot 1,
-- and the code for `2 + x` starts there too.
theorem let_word_counterexample :
    ∃ (e : Exp) (m : Slots), run (fun _ => 0) (fun _ => 1) e 1 m (home (fun _ => 1) e 1) ≠
      eval (fun _ => 0) (fun _ => m 1) e :=
  ⟨.op (fun a b => a.nat + b.nat) (.const 2) (.var 0), fun _ => .word 5, by decide⟩

-- What a frame must hold is not what is free at the end: `let x := 1 + 2; 3` uses three
-- slots and one more for the let, and only two are taken when it is done.
theorem last_word_counterexample :
    ∃ (e : Exp) (n : Nat), next e n < size e n :=
  ⟨.bind (.op (fun _ _ => 0) (.const 1) (.const 2)) (.const 3), 0, by decide⟩

-- What follows the `if` must start behind the longer arm, not behind the last one.
-- Here the sum of `if x then (1 + 2) + 4 else 8` and 16 would put 16 where the arm
-- put its value.
theorem longer_arm_counterexample :
    ∃ (a b : Exp) (n : Nat), next b n ≤ home (fun _ => 0) a n :=
  ⟨.op (fun _ _ => 0) (.const 1) (.const 2), .const 8, 1, by decide⟩

-- The header of a literal in a slot that the other arm uses too (slot 3, with P = 0).
-- The first round takes the address of "2" as its argument. The second round takes the
-- other arm, whose words overwrite the header before it is read.
theorem carried_literal_counterexample :
    ∃ (step : Exp) (m : Slots),
      rounds (fun _ => 2) 0 step 2 m 0 ≠ iterate (fun _ => 2) step 2 (m 0) :=
  ⟨.ite (.op (fun x _ => if x = .at 3 then 0 else 1) (.var 0) (.var 0)) (.lit 3)
      (.op (fun _ y => y.nat) (.op (fun _ _ => 9) (.const 9) (.const 9)) (.read (.var 0))),
    fun _ => .word 0, by decide⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [``next_le, ``home_range, ``plan_sound, ``size_covers, ``rounds_sound,
    ``live_across_counterexample, ``let_word_counterexample, ``last_word_counterexample,
    ``longer_arm_counterexample, ``carried_literal_counterexample]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.ArmSlots: audited {thms.length} theorems"

run_cmd auditAll

end Fire.ArmSlots
