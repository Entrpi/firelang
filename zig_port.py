"""Translate pure Zig and Rust functions to Fire without executing the input."""
import re
from collections.abc import Iterable

from syntax import FireError, _Parser, _Token


_TOKEN = re.compile(r'//[^\n]*|\s+|@?\w+|==|!=|<=|>=|->|::|&&|\|\||[+*-][%|]|.', re.ASCII)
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
_RUST_RESERVED = set('''
    _ as async await break const continue crate dyn enum extern fn for impl in loop
    match mod move mut pub ref return self Self static struct super trait unsafe use
    where while yield usize isize
'''.split())
_RUST_PRECEDENCE = {op: level for op, level in _PRECEDENCE.items() if level >= 3}
_RUST_PRECEDENCE.update({'||': 1, '&&': 2})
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


class _Scalar(_Parser):
    """Reuse Fire's token cursor and identifier checks, not its refinement grammar."""

    reserved = _RESERVED
    precedence = {**_PRECEDENCE, '+|': 4, '-|': 4}
    modifier = 'export'
    result_arrow = False

    def __init__(self, source):
        self.source = source
        self.tokens = _tokens(source)
        self.current = next(self.tokens)
        self.temporary = 0
        # Zig reserves these integer type names, but Rust may bind them.
        self.occupied = set(re.findall(r'\bi[0-9]+\b', source, re.ASCII))

    def identifier(self):
        name = self.current.text
        if not name.isascii() or name in self.reserved or self.is_primitive(name):
            self.expected('an identifier')
        return super().identifier()

    def is_primitive(self, name):
        return re.fullmatch(r'[uif][0-9]+', name)

    def type_name(self):
        if self.current.text not in ('u64', 'bool'):
            self.expected("'u64' or 'bool'")
        return self.advance().text

    def parameter(self):
        name = self.identifier()
        self.expect(':')
        return name, self.type_name()

    def parens(self, item):
        # Both languages permit a trailing comma in parameters and calls.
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
        self.accept(self.modifier)
        self.expect('fn')
        pos = self.current.pos
        name = self.identifier()
        params = self.parens(self.parameter)
        if self.result_arrow:
            self.expect('->')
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

        body = self.body()
        return header + (':= ' if len(body) == 1 else ':=\n  ') + '\n  '.join(body)

    def local(self):
        name = self.identifier()
        if self.accept(':'):
            self.type_name()  # Fire infers the local's type.
        self.expect('=')
        value = self.expr()
        self.expect(';')
        return f'let {name} := {value};'

    def body(self):
        self.expect('{')
        body = []
        while self.current.text in ('const', 'if'):
            if self.accept('const'):
                body.append(self.local())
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
        return body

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
        # Preserve explicit parentheses and reject chained comparisons.
        left = self.prefix()
        while self.precedence.get(self.current.text, 0) >= minimum:
            op = self.advance().text
            level = self.precedence[op]
            right = self.expr(level + 1)
            if op in ('+|', '-|'):
                method = 'saturating_add' if op == '+|' else 'saturating_sub'
                left = self.binary_builtin(method, [left, right])
            else:
                left = f'{left} {_OPERATORS.get(op, op)} {right}'
            if level == 3 and self.precedence.get(self.current.text) == 3:
                self.expected('a boolean operator between comparisons')
        return left

    def builtin(self):
        token = self.advance()
        args = self.parens(self.expr)
        if len(args) != 2:
            raise FireError(token.pos, f'{token.text} expects two u64 arguments')
        return self.binary_builtin(_BUILTINS[token.text], args)

    def binary_builtin(self, op, args):
        if op in ('/', '%'):
            # For unsigned operands these coincide; Fire still proves a nonzero divisor.
            return f'(({args[0]}) {op} ({args[1]}))'

        # Keep variable/literal selects eligible for vectorization. Evaluate every
        # other operand once, before the comparison, even if it won't be selected.
        bindings = ''
        for i, arg in enumerate(args):
            if not re.fullmatch(r'\w+', arg, re.ASCII):
                while f'i{self.temporary}' in self.occupied:
                    self.temporary += 1
                name = f'i{self.temporary}'
                self.temporary += 1
                bindings += f'let {name} := {arg}; '
                args[i] = name
        a, b = args
        if op == 'saturating_sub':
            return f'({bindings}if {a} < {b} then 0 else {a} - {b})'
        if op == 'saturating_add':
            top = 2**64 - 1
            return f'({bindings}if {a} > {top} - {b} then {top} else {a} + {b})'
        if op == 'abs_diff':
            return f'({bindings}if {a} < {b} then {b} - {a} else {a} - {b})'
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
        return self.atom(text)

    def atom(self, text):
        if text == '(':
            return f'({self.group()})'
        if re.fullmatch(r'0(?:x[0-9a-fA-F](?:_?[0-9a-fA-F])*|b[01](?:_?[01])*|o[0-7](?:_?[0-7])*)', text):
            value = int(text, 0)
            if value >= 2**64:
                raise FireError(self.current.pos, 'integer does not fit u64')
            self.advance()
            return str(value)
        if text in ('true', 'false') or re.fullmatch(r'0|[1-9][0-9]*(?:_[0-9]+)*', text):
            if len(text.replace('_', '')) > 20 or (text[0].isdigit() and int(text) >= 2**64):
                raise FireError(self.current.pos, 'integer does not fit u64')
            self.advance()
            return text
        name = self.identifier()
        if self.current.text == '(':
            name += '(' + ', '.join(self.parens(self.expr)) + ')'
        return name


class _Rust(_Scalar):
    reserved = _RUST_RESERVED
    precedence = _RUST_PRECEDENCE
    modifier = 'const'
    result_arrow = True
    methods = {'min': '<', 'max': '>', 'abs_diff': 'abs_diff',
               'saturating_sub': 'saturating_sub', 'saturating_add': 'saturating_add'}

    def is_primitive(self, name):
        return re.fullmatch(r'[ui](?:8|16|32|64|128)|f(?:32|64)', name)

    def body(self):
        return self.block(tail=True)[0]

    def block(self, tail):
        # Only a tail block may return from the function. In an initializer
        # or argument, treating `return` as a block value would lose control flow.
        self.expect('{')
        lines = []
        while True:
            if self.accept('let'):
                lines.append(self.local())
                continue
            if tail and self.accept('if'):
                cond = self.expr()
                yes, exits = self.block(tail=True)
                lines.append(f'if {cond} then {" ".join(yes)} else')
                if not self.accept('else'):
                    if not exits:
                        self.expected("'else' or an early return in the preceding branch")
                    self.accept(';')
                    continue
                if self.current.text == 'if':
                    continue
                no, exits_no = self.block(tail=True)
                lines.extend(no)
                exits = exits and exits_no
            else:
                exits = tail and self.accept('return')
                lines.append(self.expr())
            if exits:
                self.accept(';')
            self.expect('}')
            return lines, exits

    def conditional(self):
        cond = self.expr()
        yes = ' '.join(self.block(tail=False)[0])
        self.expect('else')
        no = self.conditional() if self.accept('if') else ' '.join(self.block(tail=False)[0])
        return f'(if {cond} then {yes} else {no})'

    def prefix(self):
        if self.accept('!'):
            return '!' + self.prefix()
        if self.accept('if'):
            value = self.conditional()
        elif self.accept('u64'):
            self.expect('::')
            self.expect('MAX')
            value = str(2**64 - 1)
        else:
            text = self.current.text
            if text[:1].isdigit() and text.endswith('u64'):
                text = text[:-3].rstrip('_')
            value = self.atom(text)
        while self.accept('.'):
            method = self.current
            if method.text not in self.methods:
                self.expected('a supported u64 method (' + ', '.join(self.methods) + ')')
            self.advance()
            args = self.parens(self.expr)
            if len(args) != 1:
                raise FireError(method.pos, f'{method.text} expects one argument')
            value = self.binary_builtin(self.methods[method.text], [value, args[0]])
        return value


def port(source: str, maps: Iterable[tuple[str, int]] = (), *, language='zig') -> str:
    """Translate one source, optionally requesting checked parallel range sums."""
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

    if language not in ('zig', 'rust'):
        raise FireError(0, 'expected zig or rust')
    parser = (_Rust if language == 'rust' else _Scalar)(source)
    if not parser.current.text:
        raise FireError(0, 'expected at least one function')
    functions = []
    while parser.current.text:
        functions.append(parser.function(pending))
    if pending:
        raise FireError(0, f'unknown map function {min(pending)!r}')
    if evals:
        functions.append('\n'.join(evals))
    return '\n\n'.join(functions) + '\n'
