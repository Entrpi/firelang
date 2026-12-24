import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness of ByteBuf elements outside register loops on ARM64: `lBE` in
-- bootstrap/loop.fire, called by `aB` for the operations of `bbInl` in bootstrap/bytebuf.fire.
-- The buffer, the index and the value are trees of their own. Each is a home of a variable,
-- which stays where it is, or a temporary.
--
-- The invariants:
--   * an operand is compiled above the temporaries that hold the operands before it (`aU`);
--   * the pointer to the bytes is read from the header last, into x11, which no tree uses. So it
--     is the pointer after all the operands, and no register that a tree may need is lost;
--   * the result of a store is the register of the buffer, so a store can be the buffer of the
--     next one.
-- A header is not one of the bytes of a buffer: the model keeps them apart. Only the operations
-- with a call in them (`byteBufGrow`, `byteBufPush`) change the pointer.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.ByteBufOps

abbrev File := Nat → Nat

def set (m : File) (i v : Nat) : File := fun j => if j = i then v else m j

inductive Expr where
  | const (v : Nat)
  | var (x : Nat)
  | op (f : Nat → Nat → Nat) (a b : Expr)
  | get (b i : Expr)                          -- element i of the buffer b
  | put (b i v : Expr)                        -- the buffer, with v as element i

variable (pointer : File)                      -- header ↦ pointer to the bytes

-- The value of a tree and the memory after it, from left to right.
def Expr.value (env : File) : Expr → File → Nat × File
  | .const v, m => (v, m)
  | .var x, m => (env x, m)
  | .op f a b, m =>
    let u := a.value env m
    let w := b.value env u.2
    (f u.1 w.1, w.2)
  | .get b i, m =>
    let u := b.value env m
    let w := i.value env u.2
    (w.2 (pointer u.1 + w.1), w.2)
  | .put b i v, m =>
    let u := b.value env m
    let w := i.value env u.2
    let z := v.value env w.2
    (u.1, set z.2 (pointer u.1 + w.1) z.1)

structure State where
  reg : File
  mem : File

def next (r a : Nat) : Nat := if r = a then r + 1 else r

-- `aB` and `lBE`: the register of the result and the state behind the code.
def eval (home : Nat → Nat) : Expr → Nat → State → Nat × State
  | .const v, r, s => (r, { s with reg := set s.reg r v })
  | .var x, _, s => (home x, s)
  | .op f a b, r, s =>
    let u := eval home a r s
    let w := eval home b (next r u.1) u.2
    (r, { w.2 with reg := set w.2.reg r (f (w.2.reg u.1) (w.2.reg w.1)) })
  | .get b i, r, s =>
    let u := eval home b r s
    let w := eval home i (next r u.1) u.2
    (r, { w.2 with reg := set w.2.reg r (w.2.mem (pointer (w.2.reg u.1) + w.2.reg w.1)) })
  | .put b i v, r, s =>
    let u := eval home b r s
    let t := next r u.1
    let w := eval home i t u.2
    let z := eval home v (next t w.1) w.2
    (u.1, { z.2 with mem := set z.2.mem (pointer (z.2.reg u.1) + z.2.reg w.1) (z.2.reg z.1) })

def Expr.size : Expr → Nat
  | .const _ => 1
  | .var _ => 1
  | .op _ a b => 2 + a.size + b.size
  | .get b i => 2 + b.size + i.size
  | .put b i v => 3 + b.size + i.size + v.size

-- The registers a tree keeps: those below r, and the callee's from `limit` on.
def Kept (limit r q : Nat) : Prop := q < r ∨ limit ≤ q

theorem next_le (r a : Nat) : next r a ≤ r + 1 := by
  simp only [next]; split <;> omega

theorem next_kept (limit r a q : Nat) (h : Kept limit r q) : Kept limit (next r a) q := by
  simp only [Kept, next] at *; split <;> omega

theorem next_self (limit r a : Nat) (h : a = r ∨ Kept limit r a) : Kept limit (next r a) a := by
  simp only [Kept, next] at *; split <;> omega

theorem eval_sound (limit : Nat) (home env : File) (e : Expr) (r : Nat) (s : State)
    (homes : ∀ x, Kept limit r (home x)) (holds : ∀ x, s.reg (home x) = env x) (room : r + e.size ≤ limit) :
    let t := eval pointer home e r s
    t.2.reg t.1 = (e.value pointer env s.mem).1 ∧ t.2.mem = (e.value pointer env s.mem).2 ∧
    (t.1 = r ∨ Kept limit r t.1) ∧ ∀ q, Kept limit r q → t.2.reg q = s.reg q := by
  -- The operands of one operation, the second one above the first.
  have two (a b : Expr) (r : Nat) (s : State)
      (iha : ∀ (r : Nat) (s : State), (∀ x, Kept limit r (home x)) → (∀ x, s.reg (home x) = env x) → r + a.size ≤ limit →
        let t := eval pointer home a r s
        t.2.reg t.1 = (a.value pointer env s.mem).1 ∧ t.2.mem = (a.value pointer env s.mem).2 ∧
        (t.1 = r ∨ Kept limit r t.1) ∧ ∀ q, Kept limit r q → t.2.reg q = s.reg q)
      (ihb : ∀ (r : Nat) (s : State), (∀ x, Kept limit r (home x)) → (∀ x, s.reg (home x) = env x) → r + b.size ≤ limit →
        let t := eval pointer home b r s
        t.2.reg t.1 = (b.value pointer env s.mem).1 ∧ t.2.mem = (b.value pointer env s.mem).2 ∧
        (t.1 = r ∨ Kept limit r t.1) ∧ ∀ q, Kept limit r q → t.2.reg q = s.reg q)
      (homes : ∀ x, Kept limit r (home x)) (holds : ∀ x, s.reg (home x) = env x) (room : r + 1 + a.size + b.size ≤ limit) :
      let u := eval pointer home a r s
      let w := eval pointer home b (next r u.1) u.2
      let l := a.value pointer env s.mem
      let k := b.value pointer env l.2
      w.2.reg u.1 = l.1 ∧ w.2.reg w.1 = k.1 ∧ w.2.mem = k.2 ∧ (u.1 = r ∨ Kept limit r u.1) ∧
      (w.1 = next r u.1 ∨ Kept limit (next r u.1) w.1) ∧ Kept limit (next r u.1) u.1 ∧
      ∀ q, Kept limit r q → w.2.reg q = s.reg q := by
    obtain ⟨va, ma, pa, ka⟩ := iha r s homes holds (by omega)
    have nr := next_le r (eval pointer home a r s).1
    obtain ⟨vb, mb, pb, kb⟩ := ihb (next r (eval pointer home a r s).1) (eval pointer home a r s).2
      (fun x => next_kept _ _ _ _ (homes x)) (fun x => by rw [ka _ (homes x)]; exact holds x) (by omega)
    have own := next_self limit r _ pa
    refine ⟨by rw [kb _ own, va], by rw [vb, ma], by rw [mb, ma], pa, pb, own, fun q hq => ?_⟩
    rw [kb q (next_kept _ _ _ _ hq), ka q hq]
  induction e generalizing r s with
  | const v =>
    simp only [Expr.size] at room
    refine ⟨by simp [eval, set, Expr.value], rfl, .inl rfl, fun q hq => ?_⟩
    simp only [eval, set]; simp only [Kept] at hq; rw [ite_eq_right (by omega)]
  | var x => exact ⟨holds x, rfl, .inr (homes x), fun _ _ => rfl⟩
  | op f a b iha ihb =>
    simp only [Expr.size] at room
    obtain ⟨va, vb, mb, _, _, _, k⟩ := two a b r s iha ihb homes holds (by omega)
    refine ⟨?_, by simp only [eval, Expr.value]; exact mb, .inl rfl, fun q hq => ?_⟩
    · simp only [eval, set, Expr.value, ite_true]; rw [va, vb]
    · simp only [eval, set]; have := hq; simp only [Kept] at this; rw [ite_eq_right (by omega)]; exact k q hq
  | get b i ihb ihi =>
    simp only [Expr.size] at room
    obtain ⟨vb, vi, mi, _, _, _, k⟩ := two b i r s ihb ihi homes holds (by omega)
    refine ⟨?_, by simp only [eval, Expr.value]; exact mi, .inl rfl, fun q hq => ?_⟩
    · simp only [eval, set, Expr.value, ite_true]; rw [vb, vi, mi]
    · simp only [eval, set]; have := hq; simp only [Kept] at this; rw [ite_eq_right (by omega)]; exact k q hq
  | put b i v ihb ihi ihv =>
    simp only [Expr.size] at room
    obtain ⟨vb, vi, mi, pb, pi, own, k⟩ := two b i r s ihb ihi homes holds (by omega)
    generalize hu : eval pointer home b r s = u at *
    generalize hw : eval pointer home i (next r u.1) u.2 = w at *
    have n2 := next_le (next r u.1) w.1
    have n1 := next_le r u.1
    have keep (q : Nat) (hq : Kept limit r q) : Kept limit (next (next r u.1) w.1) q := next_kept _ _ _ _ (next_kept _ _ _ _ hq)
    obtain ⟨vv, mv, _, kv⟩ := ihv (next (next r u.1) w.1) w.2 (fun x => keep _ (homes x))
      (fun x => by rw [k _ (homes x)]; exact holds x) (by omega)
    have wown := next_self limit (next r u.1) w.1 pi
    have uown := next_kept limit (next r u.1) w.1 u.1 own
    simp only [eval, hu, hw, Expr.value]
    refine ⟨by rw [kv _ uown, vb], ?_, pb, fun q hq => by rw [kv q (keep q hq), k q hq]⟩
    rw [kv _ uown, kv _ wown, vb, vi, vv, mv, mi]

-- put (put b 0 5) 1 7 with b in x9: the inner store leaves b there, and x8 is free for the index.
-- If the buffer is computed in x8, the index must not go there.
theorem buffer_overwritten_counterexample :
    ∃ (regs : File), let one := set regs 8 (regs 9)    -- the buffer, in the first temporary
      let two := set one 8 1                            -- the index, in the same register
      two 8 ≠ one 8 :=
  ⟨fun _ => 7, by decide⟩

-- The value takes the register of the index: the store goes to element 7 and not to element 1.
theorem index_overwritten_counterexample :
    ∃ (mem : File), let regs := set (fun _ => 0) 8 1
      let two := set regs 8 7
      set mem (two 8) (two 8) 1 ≠ set mem (regs 8) 7 1 :=
  ⟨fun _ => 0, by decide⟩

-- The pointer is read before an operand that makes the buffer grow.
theorem pointer_first_counterexample :
    ∃ (before after mem : File), mem (before 3 + 0) ≠ mem (after 3 + 0) :=
  ⟨fun _ => 0, fun _ => 1, fun x => x, by decide⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [``next_le, ``next_kept, ``next_self, ``eval_sound, ``buffer_overwritten_counterexample, ``index_overwritten_counterexample,
    ``pointer_first_counterexample]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.ByteBufOps: audited {thms.length} theorems"

run_cmd auditAll

end Fire.ByteBufOps
