import Std
import Lean.Elab.Command
import Lean.Util.CollectAxioms

-- Model-level soundness of `foldHelper` in bootstrap/fold.fire. A call of a small
-- helper becomes its body: an argument that is a constant or a variable replaces
-- the parameter, and so does one that writes nothing if the body is arithmetic; any
-- other argument becomes a let in front of the body. Bindings are identified by
-- node, so binders of the caller and of a fresh copy never clash.
set_option autoImplicit false
set_option warningAsError true

namespace Fire.HelperInline

abbrev Word := BitVec 64
abbrev Env := Nat → Word
abbrev Mem := Word → Word

inductive Exp where
  | const (w : Word)
  | var (x : Nat)
  | op (f : Word → Word → Word) (a b : Exp)
  | ite (c a b : Exp)
  | letE (x : Nat) (v b : Exp)
  | read (a : Exp)
  | write (a v : Exp)

def set (e : Env) (x : Nat) (w : Word) : Env := fun y => if y = x then w else e y

def store (m : Mem) (a w : Word) : Mem := fun b => if b = a then w else m b

-- Strict, left to right, with memory threaded through.
def eval : Exp → Env → Mem → Word × Mem
  | .const w, _, m => (w, m)
  | .var x, e, m => (e x, m)
  | .op f a b, e, m => let r := eval a e m; let s := eval b e r.2; (f r.1 s.1, s.2)
  | .ite c a b, e, m => let r := eval c e m; if r.1 = 0 then eval b e r.2 else eval a e r.2
  | .letE x v b, e, m => let r := eval v e m; eval b (set e x r.1) r.2
  | .read a, e, m => let r := eval a e m; (r.2 r.1, r.2)
  | .write a v, e, m => let r := eval a e m; let s := eval v e r.2; (s.1, store s.2 r.1 s.1)

-- `x` is neither read nor bound.
def Fresh (x : Nat) : Exp → Prop
  | .const _ => True
  | .var y => y ≠ x
  | .op _ a b => Fresh x a ∧ Fresh x b
  | .ite c a b => Fresh x c ∧ Fresh x a ∧ Fresh x b
  | .letE y v b => y ≠ x ∧ Fresh x v ∧ Fresh x b
  | .read a => Fresh x a
  | .write a v => Fresh x a ∧ Fresh x v

def Unbound (x : Nat) : Exp → Prop
  | .const _ => True
  | .var _ => True
  | .op _ a b => Unbound x a ∧ Unbound x b
  | .ite c a b => Unbound x c ∧ Unbound x a ∧ Unbound x b
  | .letE y v b => y ≠ x ∧ Unbound x v ∧ Unbound x b
  | .read a => Unbound x a
  | .write a v => Unbound x a ∧ Unbound x v

theorem set_comm (e : Env) (x y : Nat) (v w : Word) (h : y ≠ x) :
    set (set e x v) y w = set (set e y w) x v := by
  funext z; simp only [set]; split <;> split <;> simp_all

theorem eval_fresh (b : Exp) (x : Nat) (w : Word) (h : Fresh x b) :
    ∀ e m, eval b (set e x w) m = eval b e m := by
  induction b with
  | const _ => intros; rfl
  | var y => intro e m; simp [eval, set, show y ≠ x from h]
  | op f a b iha ihb => intro e m; simp only [eval, iha h.1, ihb h.2]
  | ite c a b ihc iha ihb => intro e m; simp only [eval, ihc h.1, iha h.2.1, ihb h.2.2]
  | letE y v b ihv ihb =>
    intro e m
    simp only [eval, ihv h.2.1]
    rw [set_comm _ _ _ _ _ h.1, ihb h.2.2]
  | read a iha => intro e m; simp only [eval, iha h]
  | write a v iha ihv => intro e m; simp only [eval, iha h.1, ihv h.2]

-- A call: evaluate the arguments in order, bind them all, then run the body.
def args : List (Nat × Exp) → Env → Mem → List (Nat × Word) × Mem
  | [], _, m => ([], m)
  | (p, a) :: rest, e, m =>
    let r := eval a e m; let s := args rest e r.2; ((p, r.1) :: s.1, s.2)

def bind (e : Env) : List (Nat × Word) → Env
  | [] => e
  | (p, w) :: rest => bind (set e p w) rest

def call (ps : List (Nat × Exp)) (body : Exp) (e : Env) (m : Mem) : Word × Mem :=
  let r := args ps e m; eval body (bind e r.1) r.2

def lets : List (Nat × Exp) → Exp → Exp
  | [], body => body
  | (p, a) :: rest, body => .letE p a (lets rest body)

theorem args_fresh (ps : List (Nat × Exp)) (x : Nat) (w : Word)
    (h : ∀ q ∈ ps, Fresh x q.2) : ∀ e m, args ps (set e x w) m = args ps e m := by
  induction ps with
  | nil => intros; rfl
  | cons q rest ih =>
    intro e m
    simp only [args, eval_fresh q.2 x w (h q (by simp)), ih fun r hr => h r (by simp [hr])]

-- Every argument may become a let: same value, same memory effects, same order.
theorem lets_sound (ps : List (Nat × Exp)) (body : Exp)
    (fresh : ∀ p ∈ ps, ∀ q ∈ ps, Fresh p.1 q.2) :
    ∀ e m, eval (lets ps body) e m = call ps body e m := by
  induction ps with
  | nil => intros; rfl
  | cons p rest ih =>
    intro e m
    have later := ih fun q hq r hr => fresh q (by simp [hq]) r (by simp [hr])
    have quiet := args_fresh rest p.1 (eval p.2 e m).1 fun q hq => fresh p (by simp) q (by simp [hq])
    simp only [lets, eval, later, call, args, bind, quiet]

inductive Atom where
  | const (w : Word)
  | var (x : Nat)

def Atom.exp : Atom → Exp
  | .const w => .const w
  | .var x => .var x

def Atom.val (e : Env) : Atom → Word
  | .const w => w
  | .var x => e x

def Atom.Unbound (b : Exp) : Atom → Prop
  | .const _ => True
  | .var x => HelperInline.Unbound x b

def subst (p : Nat) (a : Atom) : Exp → Exp
  | .const w => .const w
  | .var x => if x = p then a.exp else .var x
  | .op f b c => .op f (subst p a b) (subst p a c)
  | .ite c b d => .ite (subst p a c) (subst p a b) (subst p a d)
  | .letE x v b => .letE x (subst p a v) (subst p a b)
  | .read b => .read (subst p a b)
  | .write b v => .write (subst p a b) (subst p a v)

theorem val_set (a : Atom) (e : Env) (y : Nat) (w : Word) (b v : Exp)
    (h : a.Unbound (.letE y v b)) : a.val (set e y w) = a.val e := by
  cases a with
  | const _ => rfl
  | var x => simp [Atom.val, set, Ne.symm h.1]

-- An atom may replace its parameter: neither a store nor a let of the body can
-- change it.
theorem atom_sound (p : Nat) (a : Atom) (b : Exp) (hp : Unbound p b) (ha : a.Unbound b) :
    ∀ e m, eval (subst p a b) e m = eval b (set e p (a.val e)) m := by
  induction b with
  | const _ => intros; rfl
  | var x =>
    intro e m
    by_cases h : x = p
    · cases a <;> simp [subst, h, Atom.exp, eval, set, Atom.val]
    · simp [subst, h, eval, set]
  | op f b c ihb ihc =>
    have hb : a.Unbound b := by cases a; trivial; exact ha.1
    have hc : a.Unbound c := by cases a; trivial; exact ha.2
    intro e m; simp only [subst, eval, ihb hp.1 hb, ihc hp.2 hc]
  | ite c b d ihc ihb ihd =>
    have hc : a.Unbound c := by cases a; trivial; exact ha.1
    have hb : a.Unbound b := by cases a; trivial; exact ha.2.1
    have hd : a.Unbound d := by cases a; trivial; exact ha.2.2
    intro e m; simp only [subst, eval, ihc hp.1 hc, ihb hp.2.1 hb, ihd hp.2.2 hd]
  | letE x v b ihv ihb =>
    have hv : a.Unbound v := by cases a; trivial; exact ha.2.1
    have hb : a.Unbound b := by cases a; trivial; exact ha.2.2
    intro e m
    simp only [subst, eval, ihv hp.2.1 hv, ihb hp.2.2 hb, val_set a e x _ b v ha]
    rw [set_comm _ _ _ _ _ hp.1]
  | read b ihb => intro e m; simp only [subst, eval, ihb hp ha]
  | write b v ihb ihv =>
    have hb : a.Unbound b := by cases a; trivial; exact ha.1
    have hv : a.Unbound v := by cases a; trivial; exact ha.2
    intro e m; simp only [subst, eval, ihb hp.1 hb, ihv hp.2 hv]

-- `foldOk`: evaluation changes no memory.
def Quiet : Exp → Prop
  | .const _ => True
  | .var _ => True
  | .op _ a b => Quiet a ∧ Quiet b
  | .ite c a b => Quiet c ∧ Quiet a ∧ Quiet b
  | .letE _ v b => Quiet v ∧ Quiet b
  | .read a => Quiet a
  | .write _ _ => False

theorem quiet_mem (a : Exp) (h : Quiet a) : ∀ e m, (eval a e m).2 = m := by
  induction a with
  | const _ => intros; rfl
  | var _ => intros; rfl
  | op f a b iha ihb => intro e m; simp only [eval, iha h.1, ihb h.2]
  | ite c a b ihc iha ihb =>
    intro e m; simp only [eval, ihc h.1]; split
    · exact ihb h.2.2 e m
    · exact iha h.2.1 e m
  | letE x v b ihv ihb => intro e m; simp only [eval, ihv h.1, ihb h.2]
  | read a iha => intro e m; simp only [eval, iha h]
  | write _ _ => exact h.elim

-- `foldPure`: word arithmetic. `ite` stands for the short-circuit operators, which
-- may skip an operand.
def Arith : Exp → Prop
  | .const _ => True
  | .var _ => True
  | .op _ a b => Arith a ∧ Arith b
  | .ite c a b => Arith c ∧ Arith a ∧ Arith b
  | _ => False

theorem arith_quiet (b : Exp) (h : Arith b) : Quiet b := by
  induction b with
  | const _ => trivial
  | var _ => trivial
  | op _ _ _ iha ihb => exact ⟨iha h.1, ihb h.2⟩
  | ite _ _ _ ihc iha ihb => exact ⟨ihc h.1, iha h.2.1, ihb h.2.2⟩
  | letE _ _ _ => exact h.elim
  | read _ => exact h.elim
  | write _ _ => exact h.elim

def replace (p : Nat) (a : Exp) : Exp → Exp
  | .var x => if x = p then a else .var x
  | .op f b c => .op f (replace p a b) (replace p a c)
  | .ite c b d => .ite (replace p a c) (replace p a b) (replace p a d)
  | b => b

-- An argument that writes nothing may replace its parameter in an arithmetic body,
-- however often the body reads it.
theorem quiet_sound (p : Nat) (a b : Exp) (ha : Quiet a) (hb : Arith b) :
    ∀ e m, eval (replace p a b) e m = eval b (set e p (eval a e m).1) m := by
  induction b with
  | const _ => intros; rfl
  | var x =>
    intro e m
    by_cases h : x = p
    · simp [replace, h, eval, set, Prod.ext_iff, quiet_mem a ha e m]
    · simp [replace, h, eval, set]
  | op f b c ihb ihc =>
    intro e m
    simp only [replace, eval, ihb hb.1, quiet_mem b (arith_quiet b hb.1), ihc hb.2]
  | ite c b d ihc ihb ihd =>
    intro e m
    simp only [replace, eval, ihc hb.1, quiet_mem c (arith_quiet c hb.1), ihb hb.2.1, ihd hb.2.2]
  | letE _ _ _ => exact hb.elim
  | read _ => exact hb.elim
  | write _ _ => exact hb.elim

-- Why such an argument may not write: used twice, it would write twice.
def bump : Exp := .write (.const 0) (.op (· + ·) (.read (.const 0)) (.const 1))

theorem repeated_write_counterexample :
    ∃ e m, (eval (replace 0 bump (.op (· + ·) (.var 0) (.var 0))) e m).1 ≠
      (call [(0, bump)] (.op (· + ·) (.var 0) (.var 0)) e m).1 :=
  ⟨fun _ => 0, fun _ => 0, by decide⟩

-- Why the body must be arithmetic: moving a read behind a store of the body
-- returns the new word instead of the old one.
def swap : Exp := .letE 1 (.write (.const 0) (.const 7)) (.var 0)
def swapped : Exp := .letE 1 (.write (.const 0) (.const 7)) (.read (.const 0))

theorem substituted_read_counterexample :
    ∃ e m, (eval swapped e m).1 ≠ (call [(0, .read (.const 0))] swap e m).1 :=
  ⟨fun _ => 0, fun _ => 0, by decide⟩

-- Why the arguments keep their order.
theorem reordered_arguments_counterexample :
    ∃ e m, (eval (lets [(1, .write (.const 0) (.const 7)), (0, .read (.const 0))] (.var 0)) e m).1 ≠
      (call [(0, .read (.const 0)), (1, .write (.const 0) (.const 7))] (.var 0) e m).1 :=
  ⟨fun _ => 0, fun _ => 0, by decide⟩

def auditAll : Lean.Elab.Command.CommandElabM Unit := do
  let thms := [``lets_sound, ``atom_sound, ``quiet_sound, ``substituted_read_counterexample,
    ``repeated_write_counterexample, ``reordered_arguments_counterexample]
  for name in thms do
    let some (.thmInfo _) := (← Lean.getEnv).find? name | throwError "missing theorem {name}"
    for ax in ← Lean.collectAxioms name do
      unless #[``propext, ``Classical.choice, ``Quot.sound].contains ax do
        throwError "{name} depends on forbidden axiom {ax}"
  Lean.logInfo m!"Fire.HelperInline: audited {thms.length} theorems"

run_cmd auditAll

end Fire.HelperInline
