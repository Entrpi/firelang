"""SMT-LIB interface: machine words are bitvectors; naturals are nonnegative Ints."""
import re
import subprocess
import time

from syntax import FireError

SORT = {"u64": "(_ BitVec 64)", "bool": "Bool", "nat": "Int"}
ZERO = "(_ bv0 64)"


def apply(name, terms):
    return f"({name} {' '.join(terms)})" if terms else name


class Inconclusive(FireError):
    """Z3 returned unknown on a required universal obligation, not a counterexample."""


class Solver:
    def __init__(self):
        self.definitions = []
        self.params = []
        self.facts = []
        self.proved = 0
        self.deadline = time.monotonic() + 30

    def define(self, name, ty, term):
        args = " ".join(f"(arg_{k} {SORT[t]})" for k, t in self.params)
        self.definitions.append(f"(define-fun {name} ({args}) {SORT[ty]} {term})")

    def opaque(self, name, ty):
        args = " ".join(SORT[t] for _, t in self.params)
        self.definitions.append(f"(declare-fun {name} ({args}) {SORT[ty]})")

    def assumptions(self):
        return [f'(>= arg_{k} 0)' for k, ty in self.params if ty == 'nat'] + self.facts

    def script(self, extra=(), model=False):
        lines = ["(set-logic ALL)", "(set-option :timeout 3000)", *self.definitions]
        for k, t in self.params:
            lines.append(f"(declare-const arg_{k} {SORT[t]})")
        lines.extend(f"(assert {fact})" for fact in [*self.assumptions(), *extra])
        lines.append("(check-sat)")
        if model:
            names = " ".join(f"arg_{k}" for k, _ in self.params)
            lines.append(f"(get-value ({names}))")
        return '\n'.join(lines)

    def query(self, extra=(), model=False):
        script = self.script(extra, model)
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError('proof time budget exhausted')
        p = subprocess.run(["z3", "-in", "-smt2", "-memory:512"], input=script,
                           capture_output=True, text=True, timeout=min(8, remaining))
        output = p.stdout.strip()
        if p.returncode or not output or output.splitlines()[0] not in ("sat", "unsat", "unknown"):
            raise RuntimeError(f"Z3 error: {output or p.stderr}")
        return output

    def consistent(self, pos):
        status = self.query()
        if status == "unsat":
            raise FireError(pos, "no input satisfies these requirements")
        if status == "unknown":
            raise FireError(pos, "could not establish that these requirements are satisfiable")

    def prove(self, goal, pos, description, optional=False):
        """Prove by excluding counterexamples. Never accept 'unknown' as a proof."""
        negation = [f"(not {goal})"]
        status = self.query(negation)
        if status == "unsat":
            self.proved += 1
            return True
        if optional:
            return False
        if status == "unknown":
            raise Inconclusive(pos, f"could not prove {description} (solver inconclusive)")
        message = f"cannot prove {description}"
        if self.params:
            model = self.query(negation, model=True)
            values = re.findall(r"\(arg_(\w+)\s+(#x[0-9a-f]+|[0-9]+|true|false)\)", model)
            example = [f"{k} = {int(v[2:], 16) if v.startswith('#x') else v}" for k, v in values]
            if example:
                message += "\n  counterexample: " + ", ".join(example)
        raise FireError(pos, message)
