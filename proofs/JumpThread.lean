import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness theorems and negative counterexamples for tail-recursive
-- state-machine jump-threading in bootstrap/loop.fire (cell 165, loopInvCond,
-- loopArmPush) and bootstrap/xloop.fire + xgenerate.fire (xlTR, xlIv, xlBI).
set_option autoImplicit false
set_option warningAsError true

namespace Fire.JumpThread

structure State where
  param : Nat
  idx   : Nat
  acc   : Nat
  deriving DecidableEq, Repr

inductive Outcome where
  | exit (v : Nat)
  | tail (s : State)
  deriving DecidableEq, Repr

inductive Guard where
  | eqParam (k : Nat)
  | neqParam (k : Nat)
  | invGuard (p : State → Bool)
  | mutGuard (p : State → Bool)

def Guard.eval (g : Guard) (s : State) : Bool :=
  match g with
  | .eqParam k   => s.param == k
  | .neqParam k  => s.param != k
  | .invGuard p  => p s
  | .mutGuard p  => p s

structure Arm where
  guard : Guard
  body  : State → Outcome

structure Loop where
  preamble : List Arm
  dispatch : List Arm
  fallback : State → Outcome

def stepArms (arms : List Arm) (fb : State → Outcome) (s : State) : Outcome :=
  match arms with
  | []      => fb s
  | a :: as => if a.guard.eval s then a.body s else stepArms as fb s

def evalLoop (L : Loop) : Nat → State → Option Nat
  | 0,     _ => none
  | n + 1, s =>
    match stepArms (L.preamble ++ L.dispatch) L.fallback s with
    | .exit v  => some v
    | .tail s' => evalLoop L n s'

abbrev JumpTable := Nat → Option (State → Outcome)

def evalThreaded (L : Loop) (tbl : JumpTable) : Nat → State → Option Nat
  | 0,     _ => none
  | n + 1, s =>
    let step := match tbl s.param with
      | some body => body s
      | none      => stepArms (L.preamble ++ L.dispatch) L.fallback s
    match step with
    | .exit v  => some v
    | .tail s' => evalThreaded L tbl n s'

-- Every guard in the preamble is invariant and evaluates to false on states in Inv.
def PreambleSkipped (arms : List Arm) (Inv : State → Prop) : Prop :=
  ∀ a ∈ arms, (∃ p, a.guard = .invGuard p) ∧ ∀ s, Inv s → a.guard.eval s = false

def InvPreserved (L : Loop) (Inv : State → Prop) : Prop :=
  ∀ s s', Inv s → stepArms (L.preamble ++ L.dispatch) L.fallback s = .tail s' → Inv s'

def TableSound (L : Loop) (tbl : JumpTable) : Prop :=
  ∀ s body, tbl s.param = some body → body s = stepArms L.dispatch L.fallback s

theorem stepArms_append_skipped (pre disp : List Arm) (fb : State → Outcome) (s : State)
    (hskip : ∀ a ∈ pre, a.guard.eval s = false) :
    stepArms (pre ++ disp) fb s = stepArms disp fb s := by
  induction pre with
  | nil => rfl
  | cons a as ih =>
    simp only [List.cons_append, stepArms]
    have ha : a.guard.eval s = false := hskip a (by simp)
    rw [ha]
    exact ih (fun x hx => hskip x (by simp [hx]))

-- Theorem 1: Top-level jump-threading (loop.fire cell 165 + loopInvCond;
-- xloop.fire xlTR + xlIv + xlBI) preserves semantics for all fuel and states.
theorem jumpThread_topLevel_sound (L : Loop) (tbl : JumpTable) (Inv : State → Prop)
    (hpre : PreambleSkipped L.preamble Inv)
    (hpres : InvPreserved L Inv)
    (htbl : TableSound L tbl) :
    ∀ n s, Inv s → evalThreaded L tbl n s = evalLoop L n s := by
  intro n
  induction n with
  | zero =>
    intro s _
    rfl
  | succ n ih =>
    intro s hs
    have hstep :
        (match tbl s.param with
         | some body => body s
         | none      => stepArms (L.preamble ++ L.dispatch) L.fallback s) =
        stepArms (L.preamble ++ L.dispatch) L.fallback s := by
      cases h : tbl s.param with
      | none => rfl
      | some body =>
        have h1 : body s = stepArms L.dispatch L.fallback s := htbl s body h
        have h2 : stepArms (L.preamble ++ L.dispatch) L.fallback s =
            stepArms L.dispatch L.fallback s :=
          stepArms_append_skipped L.preamble L.dispatch L.fallback s (fun a ha => (hpre a ha).2 s hs)
        exact h1.trans h2.symm
    simp only [evalThreaded, evalLoop, hstep]
    cases hres : stepArms (L.preamble ++ L.dispatch) L.fallback s with
    | exit v => rfl
    | tail s' => exact ih s' (hpres s s' hs hres)

-- Theorem 2: Jumping to the catch-all else branch when no earlier eqParam arm
-- matches the supplied constant k equals dispatching through L.dispatch.
theorem jumpThread_catchall_sound (arms : List Arm) (fb : State → Outcome) (s : State)
    (heq : ∀ a ∈ arms, ∃ k, a.guard = .eqParam k ∧ s.param ≠ k) :
    stepArms arms fb s = fb s := by
  induction arms with
  | nil => rfl
  | cons a as ih =>
    obtain ⟨k, hg, hne⟩ := heq a (by simp)
    simp only [stepArms, hg, Guard.eval]
    have hfalse : (s.param == k) = false := beq_false_of_ne hne
    rw [hfalse]
    exact ih (fun x hx => heq x (by simp [hx]))

-- Negative Counterexample 3 (scan / scanReg): jump-threading past a mutable
-- bounds guard (i >= len) disagrees with the unthreaded loop semantics.
def scanLoop : Loop where
  preamble := [⟨.mutGuard (fun s => decide (s.idx ≥ 2)), fun s => .exit s.acc⟩]
  dispatch :=
    [ ⟨.eqParam 0, fun s => .tail ⟨1, s.idx + 1, s.acc + 1⟩⟩
    , ⟨.eqParam 1, fun s => .tail ⟨0, s.idx + 1, s.acc + 10⟩⟩ ]
  fallback := fun s => .exit s.acc

def scanBadTbl : JumpTable
  | 0 => some (fun s => .tail ⟨1, s.idx + 1, s.acc + 1⟩)
  | 1 => some (fun s => .tail ⟨0, s.idx + 1, s.acc + 10⟩)
  | _ => none

theorem mutGuard_bypass_unsound :
    ∃ n s, evalThreaded scanLoop scanBadTbl n s ≠ evalLoop scanLoop n s := by
  refine ⟨3, ⟨0, 1, 0⟩, ?_⟩
  decide

-- Negative Counterexample 4 (neqLoop): treating `!=` (op 16) as `=` (op 15)
-- binds param = 0 to the `!= 0` arm and diverges from evalLoop.
def neqLoop : Loop where
  preamble := []
  dispatch := [⟨.neqParam 0, fun s => .tail ⟨0, s.idx, s.acc + 10⟩⟩]
  fallback := fun s => .exit s.acc

def neqBadTbl : JumpTable
  | 0 => some (fun s => .tail ⟨0, s.idx, s.acc + 10⟩)
  | _ => none

theorem neq_as_eq_unsound :
    ∃ n s, evalThreaded neqLoop neqBadTbl n s ≠ evalLoop neqLoop n s := by
  refine ⟨2, ⟨0, 0, 0⟩, ?_⟩
  decide

-- Negative Counterexample 5 (loopArmPush `if live then 0 else put(172+k, at)`):
-- overwriting an already-bound arm k with a later arm breaks dispatch order.
def dupLoop : Loop where
  preamble := []
  dispatch :=
    [ ⟨.eqParam 0, fun _ => .exit 1⟩
    , ⟨.eqParam 0, fun _ => .exit 2⟩ ]
  fallback := fun _ => .exit 0

def dupBadTbl : JumpTable
  | 0 => some (fun _ => .exit 2)
  | _ => none

theorem duplicate_arm_overwrite_unsound :
    ∃ n s, evalThreaded dupLoop dupBadTbl n s ≠ evalLoop dupLoop n s := by
  refine ⟨1, ⟨0, 0, 0⟩, ?_⟩
  decide

-- Theorem 6 (xloop.fire xlThRec keep-store / xlTG): a hop to arm `body` may leave
-- the old value in `param` when `body` never reads it.
def IgnoresParam (body : State → Outcome) : Prop :=
  ∀ s p, body { s with param := p } = body s

theorem skipStore_unread_sound (body : State → Outcome) (h : IgnoresParam body)
    (stale next : Nat) (s : State) :
    body { s with param := stale } = body { s with param := next } :=
  (h s stale).trans (h s next).symm

-- Negative Counterexample 7 (arm_reads_state): an arm that returns `param`
-- observes the skipped store.
theorem skipStore_read_unsound :
    ∃ (body : State → Outcome) (stale next : Nat) (s : State),
      body { s with param := stale } ≠ body { s with param := next } :=
  ⟨fun s => .exit s.param, 2, 1, ⟨0, 0, 0⟩, by decide⟩

-- An arm `if g then exit x else rest`, and what remains when its label sits
-- behind the guard (loop.fire `172+k`, xloop.fire xlThBind after a length peel).
def guardedArm (g : State → Bool) (x : Nat) (rest : State → Outcome) : State → Outcome :=
  fun s => if g s then .exit x else rest s

-- Theorem 8: hopping behind the guard is sound only for states that pass it.
theorem hopBehindGuard_sound_iff (g : State → Bool) (x : Nat) (rest : State → Outcome)
    (s : State) (hrest : rest s ≠ .exit x) :
    rest s = guardedArm g x rest s ↔ g s = false := by
  unfold guardedArm
  cases h : g s with
  | true => simp [hrest]
  | false => simp

-- Negative Counterexample 9 (arm_length_guard, arm_back_edge_guard): arm 0 hops
-- into arm 1 behind `len < 8`; the guard never ran, and `acc` stands for the read.
def lenLoop (len : Nat) : Loop where
  preamble := []
  dispatch :=
    [ ⟨.eqParam 0, fun s => .tail ⟨1, s.idx, s.acc⟩⟩
    , ⟨.eqParam 1, guardedArm (fun _ => decide (len < 8)) 5 (fun s => .exit (s.acc + 100))⟩ ]
  fallback := fun s => .exit s.idx

def lenBadTbl : JumpTable
  | 1 => some (fun s => .exit (s.acc + 100))
  | _ => none

theorem hopBehindGuard_unsound :
    ∃ n s, evalThreaded (lenLoop 0) lenBadTbl n s ≠ evalLoop (lenLoop 0) n s := by
  refine ⟨2, ⟨0, 7, 0⟩, ?_⟩
  decide

-- Theorem 10 (loop.fire lSk/lCe): skipping a guard needs that same guard decided
-- false on this path. Counterexample: another slice's length guard decides nothing.
theorem skipKnownGuard_sound (g : State → Bool) (x : Nat) (rest : State → Outcome)
    (s : State) (hknown : g s = false) : guardedArm g x rest s = rest s := by
  simp [guardedArm, hknown]

theorem skipOtherGuard_unsound :
    ∃ (g₁ g₂ : State → Bool) (rest : State → Outcome) (s : State),
      g₁ s = false ∧ guardedArm g₂ 7 rest s ≠ rest s :=
  ⟨fun _ => false, fun _ => true, fun s => .exit s.acc, ⟨0, 0, 0⟩, by decide, by decide⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [
    ``jumpThread_topLevel_sound,
    ``jumpThread_catchall_sound,
    ``mutGuard_bypass_unsound,
    ``neq_as_eq_unsound,
    ``duplicate_arm_overwrite_unsound,
    ``skipStore_unread_sound,
    ``skipStore_read_unsound,
    ``hopBehindGuard_sound_iff,
    ``hopBehindGuard_unsound,
    ``skipKnownGuard_sound,
    ``skipOtherGuard_unsound
  ]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.JumpThread: audited {thms.length} theorems"

run_cmd auditAll

end Fire.JumpThread
