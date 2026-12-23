"""Fire-specific diagnostics over a successfully checked syntax tree."""
from dataclasses import dataclass

from syntax import Def, Eval, Theorem


# Public rule IDs are also used in JSON diagnostics and editor integrations.
RULES = {
    'F001': 'Unused parameter. Remove it or prefix its name with _ if intentional.',
    'F002': 'Unused let binding. Use the value or prefix its name with _.',
    'F101': 'Duplicate contract clause. Keep only one copy.',
    'F102': 'Vacuous contract or theorem. Replace true with a meaningful property.',
    'F103': 'Postcondition ignores result. State what the returned value guarantees.',
    'F201': 'Literal condition. Remove the unreachable branch.',
    'F202': 'Identical branches. Check for a missing case or simplify the expression.',
    'F203': 'Identical comparison operands. Check that both sides are intended.',
    'F301': 'Non-tail recursion. Consider an accumulator to avoid stack exhaustion.',
    'F302': 'Unnecessary partial definition. Use def if all calls are total.',
}


@dataclass(frozen=True)
class Finding:
    pos: int
    code: str
    message: str


class Rules:
    def __init__(self, checked):
        self.checked = checked
        self.findings = []
        self.shapes = {}

    def warn(self, pos, code, message):
        self.findings.append(Finding(pos, code, message))

    def declaration(self, d):
        self.current = d
        self.calls_partial = False
        used = set()
        if isinstance(d, Def):
            for kind, clauses in [('requires', d.requires), ('ensures', d.ensures)]:
                seen = set()
                for clause in clauses:
                    key, names = self.visit(clause, None)
                    used.update(names)
                    if key in seen:
                        self.warn(clause.pos, 'F101', f'duplicate {kind} clause')
                    elif clause.op == 'bool':
                        self.warn(clause.pos, 'F102', f'{kind} true imposes no constraint')
                    elif kind == 'ensures' and 'result' not in names:
                        self.warn(clause.pos, 'F103', "postcondition does not constrain 'result'")
                    seen.add(key)

            if d.decreases:
                used.update(self.visit(d.decreases, None)[1])

        _, body_names = self.visit(d.body, tail=True)
        used.update(body_names)
        if isinstance(d, Eval):
            return
        if isinstance(d, Theorem) and d.body.op == 'bool':
            self.warn(d.body.pos, 'F102', 'this theorem only proves true')
        if isinstance(d, Def) and d.partial and not self.calls_partial:
            self.warn(d.pos, 'F302', "no partial calls; consider using 'def' instead")
        for (name, _), pos in zip(d.params, d.param_positions):
            if name not in used and not name.startswith('_'):
                self.warn(pos, 'F001', f"unused parameter '{name}'; prefix with _ if intentional")

    def visit(self, e, tail=False):
        """Return a position-independent expression ID and its free variables. tail=None: never runs."""
        children = []
        names = {e.value} if e.op == 'var' else set()
        for index, arg in enumerate(e.args):
            # Match the backend's tail positions: only if arms and let bodies.
            in_tail = tail and e.op in ('if', 'let') and index != 0 if tail is not None else None
            key, refs = self.visit(arg, in_tail)
            children.append(key)
            if e.op == 'let' and index == 1:
                if e.value not in refs and not e.value.startswith('_'):
                    self.warn(e.pos, 'F002', f"unused binding '{e.value}'; prefix with _ if intentional")
                refs.discard(e.value)
            names.update(refs)

        if e.op == 'if':
            if e.args[0].op == 'bool':
                self.warn(e.args[0].pos, 'F201', 'literal condition makes one branch unreachable')
            if children[1] == children[2]:
                self.warn(e.pos, 'F202', 'both branches have the same expression')
        elif e.op in ('==', '!=', '<', '<=', '>', '>=') and children[0] == children[1]:
            self.warn(e.pos, 'F203', 'both sides of this comparison are identical')
        elif e.op == 'call' and e.value != 'printWord' and self.checked.functions[e.value].recursive:
            self.calls_partial |= self.checked.functions[e.value].partial
            if isinstance(self.current, Def) and e.value == self.current.name and tail is False:
                self.warn(e.pos, 'F301', 'non-tail recursion can exhaust the stack; consider an accumulator')

        # Intern small keys so comparing large branches never rebuilds subtrees.
        shape = (e.op, e.value, self.checked.types[e.pos], tuple(children))
        return self.shapes.setdefault(shape, len(self.shapes)), names


def lint(declarations, checked):
    rules = Rules(checked)
    for declaration in declarations:
        rules.declaration(declaration)
    return sorted(rules.findings, key=lambda item: (item.pos, item.code))
