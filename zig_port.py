"""Translate a small, pure Zig subset to Fire without invoking Zig."""
import re
from collections.abc import Iterable

from syntax import FireError, _Parser, _Token


_TOKEN = re.compile(r'//[^\n]*|\s+|@?\w+|==|!=|<=|>=|[+*-][%|]|.', re.ASCII)
_RESERVED = set('''
    _ addrspace align allowzero and anyframe anytype asm async await break callconv
    catch comptime const continue defer enum errdefer error export extern fn for
    inline noalias noinline nosuspend opaque or orelse packed pub resume return
    linksection struct suspend switch test threadlocal try union unreachable usingnamespace
    var volatile while null undefined void type usize isize noreturn anyerror anyopaque
    comptime_int comptime_float
'''.split())
_PRECEDENCE = {'or': 1, 'and': 2, '==': 3, '!=': 3, '<': 3, '>': 3, '<=': 3,
               '>=': 3, '+': 4, '-': 4, '*': 5, '/': 5, '%': 5}
_OPERATORS = {'and': '&&', 'or': '||', '==': '='}
_BUILTINS = {'@min': '<', '@max': '>', '@divTrunc': '/', '@divFloor': '/', '@mod': '%', '@rem': '%'}


def _tokens(source):
    for match in _TOKEN.finditer(source):
        text, pos = match.group(), match.start()
        if text.isspace():
            continue
        if text.startswith('//'):
            if not re.match(r'//[ \t]*fire:', text):
                continue
            if source[source.rfind('\n', 0, pos) + 1:pos].strip():
                raise FireError(pos, 'a Fire contract needs its own line')
        yield _Token(text, pos)
    yield _Token('', len(source))


def _contract(token):
    # Accept exactly one Fire expression, not a suffix of a declaration.
    start = token.text.index(':') + 1
    payload = token.text[start:].rstrip('\r')
    try:
        parser = _Parser(payload)
        if parser.current.text not in ('requires', 'ensures'):
            parser.expected("'requires' or 'ensures'")
        kind = parser.advance().text
        parser.expr()
        if parser.current.text:
            parser.expected('end of contract')
        if '--' in payload:
            raise FireError(payload.index('--'), 'unexpected comment in contract')
    except FireError as error:
        raise FireError(token.pos + start + error.pos, str(error)) from None
    return kind, payload.strip()


class _Zig(_Parser):
    """Reuse Fire's token cursor, identifier checks and parameter lists."""

    def __init__(self, source):
        self.source = source
        self.tokens = _tokens(source)
        self.current = next(self.tokens)
        self.temporary = 0

    def identifier(self):
        name = self.current.text
        if not name.isascii() or name in _RESERVED or re.fullmatch(r'[uif][0-9]+', name):
            self.expected('an identifier')
        return super().identifier()

    def type_name(self):
        if self.current.text not in ('u64', 'bool'):
            self.expected("'u64' or 'bool'")
        return self.advance().text

    def parens(self, item):
        # Zig permits a trailing comma in both parameters and calls.
        self.expect('(')
        items = []
        while not self.accept(')'):
            items.append(item())
            if not self.accept(','):
                self.expect(')')
                break
        return items

    def function(self, pending_maps):
        contracts = []
        while self.current.text.startswith('//'):
            token = self.advance()
            kind, clause = _contract(token)
            if kind == 'requires' and contracts and contracts[-1].startswith('ensures'):
                raise FireError(token.pos, "'requires' must come before 'ensures'")
            if self.source[token.pos:self.current.pos].count('\n') != 1:
                raise FireError(token.pos, 'contracts must immediately precede a function')
            contracts.append(clause)

        self.accept('pub')
        self.accept('export')
        self.expect('fn')
        pos = self.current.pos
        name = self.identifier()
        params = self.parens(self.parameter)
        result = self.type_name()
        signature = ', '.join(f'{n}: {t}' for n, t in params)
        header = f'def {name}({signature}) : {result}'
        if name in pending_maps:
            if len(params) != 1 or params[0][1] != 'u64' or result != 'u64':
                raise FireError(pos, f'map function {name!r} must take one u64 and return u64')
            pending_maps.remove(name)
            header = '@parallel\n' + header
        if contracts:
            header += '\n  ' + '\n  '.join(contracts) + '\n'
        else:
            header += ' '

        self.expect('{')
        body = []
        while self.current.text in ('const', 'if'):
            if self.accept('const'):
                local = self.identifier()
                if self.accept(':'):
                    self.type_name()  # Fire infers the local's type.
                self.expect('=')
                body.append(f'let {local} := {self.expr()};')
                self.expect(';')
            else:
                self.expect('if')
                cond = self.group()
                braced = self.accept('{')
                self.expect('return')
                body.append(f'if {cond} then {self.expr()} else')
                self.expect(';')
                if braced:
                    self.expect('}')
        if self.accept('var'):
            body.append(self.remainder_loop())
        else:
            self.expect('return')
            body.append(self.expr())
            self.expect(';')
        self.expect('}')
        return header + (':= ' if len(body) == 1 else ':=\n  ') + '\n  '.join(body)

    def remainder_loop(self):
        # Only a terminal, single-update loop. The divisor must be invariant:
        # no calls, no reassignment, and no reference to the induction variable.
        # Fire must prove it nonzero on this path, or conversion fails.
        value = self.identifier()
        if self.accept(':'):
            self.expect('u64')
        self.expect('=')
        start = self.expr()
        self.expect(';')
        self.expect('while')
        self.expect('(')
        self.expect(value)
        self.expect('>=')
        if self.current.text == value:
            self.expected('a loop-invariant divisor')
        divisor = self.advance().text if self.current.text.isdecimal() else self.identifier()
        self.expect(')')
        braced = self.accept('{')
        self.expect(value)
        self.expect('-')
        self.expect('=')
        self.expect(divisor)
        self.expect(';')
        if braced:
            self.expect('}')
        self.expect('return')
        self.expect(value)
        self.expect(';')
        return f'({start}) % {divisor}'

    def group(self):
        self.expect('(')
        value = self.expr()
        self.expect(')')
        return value

    def expr(self, minimum=1):
        # Both languages agree on precedence except that Zig forbids chaining
        # comparisons. Preserve explicit parentheses, including around ifs.
        left = self.prefix()
        while _PRECEDENCE.get(self.current.text, 0) >= minimum:
            op = self.advance().text
            level = _PRECEDENCE[op]
            right = self.expr(level + 1)
            left = f'{left} {_OPERATORS.get(op, op)} {right}'
            if level == 3 and _PRECEDENCE.get(self.current.text) == 3:
                self.expected('a boolean operator between comparisons')
        return left

    def builtin(self):
        token = self.advance()
        args = self.parens(self.expr)
        if len(args) != 2:
            raise FireError(token.pos, f'{token.text} expects two u64 arguments')
        op = _BUILTINS[token.text]
        if op in ('/', '%'):
            # For unsigned operands these coincide; Fire still proves a nonzero divisor.
            return f'(({args[0]}) {op} ({args[1]}))'

        # Keep variable/literal selects eligible for vectorization. Evaluate every
        # other operand once, before the comparison, even if it won't be selected.
        bindings = ''
        for i, arg in enumerate(args):
            if not re.fullmatch(r'\w+', arg, re.ASCII):
                # i0, i1, ... are integer types, never identifiers in this subset.
                name = f'i{self.temporary}'
                self.temporary += 1
                bindings += f'let {name} := {arg}; '
                args[i] = name
        a, b = args
        return f'({bindings}if {a} {op} {b} then {a} else {b})'

    def prefix(self):
        if self.accept('!'):
            return '!' + self.prefix()
        if self.accept('if'):
            cond = self.group()
            yes = self.expr()
            self.expect('else')
            return f'if {cond} then {yes} else {self.expr()}'
        text = self.current.text
        if text in _BUILTINS:
            return self.builtin()
        if text == '(':
            return f'({self.group()})'
        if re.fullmatch(r'0(?:x[0-9a-fA-F](?:_?[0-9a-fA-F])*|b[01](?:_?[01])*|o[0-7](?:_?[0-7])*)', text):
            value = int(text, 0)
            if value >= 2**64:
                raise FireError(self.current.pos, 'integer does not fit u64')
            self.advance()
            return str(value)
        if text in ('true', 'false') or re.fullmatch(r'0|[1-9][0-9]*(?:_[0-9]+)*', text):
            return self.advance().text
        name = self.identifier()
        if self.current.text == '(':
            name += '(' + ', '.join(self.parens(self.expr)) + ')'
        return name


def port(source: str, maps: Iterable[tuple[str, int]] = ()) -> str:
    """Translate Zig, optionally requesting ordered range sums for the self-hosted checker."""
    pending = set()
    evals = []
    for request in maps:
        try:
            name, count = request
        except (TypeError, ValueError):
            raise FireError(0, 'expected a map function name and range count') from None
        if type(name) is not str or not name.isascii() or not name.isidentifier():
            raise FireError(0, 'invalid map function name')
        if type(count) is not int or not 1 <= count <= 16777216:
            raise FireError(0, 'map range count must be an integer from 1 to 16777216')
        pending.add(name)
        evals.append(f'#eval range({count}).map({name}).sum()')

    parser = _Zig(source)
    functions = []
    while parser.current.text:
        functions.append(parser.function(pending))
    if pending:
        raise FireError(0, f'unknown map function {min(pending)!r}')
    if evals:
        functions.append('\n'.join(evals))
    return '\n\n'.join(functions) + '\n'
