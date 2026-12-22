#!/usr/bin/env python3
"""Random self-calling loops against a Python model, on x86-64 and (under qemu) ARM64.

fuzz_regloop.py writes loops with fixed limits and one name per value. This one writes what it
leaves out: limits and strides that change, several cursors in one guard, names bound in front of
it, a second self-call behind a compound test, `let w := p`, values picked by `if`, parameters that
are only passed on or swapped, resets, more live values than registers, 8, 32 and 64-bit accesses,
a base added to the counter, a ByteBuf that the loop hands on, and unused functions in front, which
move the syntax tree. The model evaluates the same tree, so it does not depend on --reference.

usage: fuzz_loops.py [--seed N] [--batches N] [--loops N] [--arm64] [--firec PATH] [--keep DIR]
"""
import argparse
import copy
import platform
import random
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'
M = (1 << 64) - 1
SIZE = 64
STEPS = 4000
PRE = '''partial def fill(b: MutBytes, i: u64, s: u64) : u64 :=
  if i >= byteLen(b) then 0 else
  let s2 := Bit.add(Bit.mul(s, 6364136223846793005), 1442695040888963407);
  let w := byteSet(b, i, Bit.shr(s2, 33));
  fill(b, i + 1, s2)
partial def hash(b: Bytes, i: u64, h: u64) : u64 :=
  if i >= byteLen(b) then h else
  hash(b, i + 1, Bit.mul(Bit.xor(h, byteGet(b, i)), 1099511628211))
'''
OPS = {'add': lambda a, b: a + b & M, 'sub': lambda a, b: a - b & M, 'mul': lambda a, b: a * b & M,
       'xor': lambda a, b: a ^ b, 'and': lambda a, b: a & b, 'or': lambda a, b: a | b,
       'shl': lambda a, b: a << b & M, 'shr': lambda a, b: a >> b}
WIDTH = {'': 1, '32': 4, '64': 8}
CMP = {'>': lambda a, b: a > b, '<': lambda a, b: a < b, '=': lambda a, b: a == b, '>=': lambda a, b: a >= b,
       '<=': lambda a, b: a <= b, '!=': lambda a, b: a != b}


class Stray(Exception):
    """The model itself would leave the buffer: the generator broke its own guard."""


def text(e):
    k = e[0]
    if k == 'v' or k == 'c':
        return str(e[1])
    if k == 'plus':
        return f'{e[1]} {e[2]} 1'
    if k == 'div':
        return f'{text(e[1])} / {e[2]}'
    if k == 'if':
        return f'if {text(e[2])} {e[1]} {text(e[3])} then {text(e[4])} else {text(e[5])}'
    if k == 'bind':
        return f'(let {e[1]} := {text(e[2])}; {text(e[3])})'
    if k == 'get':
        return f'byteGet{e[1]}(m, {text(e[2])})'
    if k == 'word':
        return f'byteBufGet{e[1]}(m, {text(e[2])})'
    if k == 'cmp':
        return f'{text(e[2])} {e[1]} {text(e[3])}'
    if k == '&&' or k == '||':
        return f'({text(e[1])} {k} {text(e[2])})'
    return f'Bit.{k}({text(e[1])}, {text(e[2])})'


def value(e, env, m):
    k = e[0]
    if k == 'v':
        return env[e[1]]
    if k == 'c':
        return e[1]
    if k == 'plus':
        return env[e[1]] + (1 if e[2] == '+' else -1)
    if k == 'div':
        return value(e[1], env, m) // e[2]
    if k == 'if':
        return value(e[4] if CMP[e[1]](value(e[2], env, m), value(e[3], env, m)) else e[5], env, m)
    if k == 'bind':
        return value(e[3], env | {e[1]: value(e[2], env, m)}, m)
    if k == 'get' or k == 'word':
        w = WIDTH[e[1]]
        i = value(e[2], env, m) * (w if k == 'word' else 1)
        if i + w > len(m):
            raise Stray(text(e))
        return int.from_bytes(m[i:i + w], 'little')
    if k == 'cmp':
        return CMP[e[1]](value(e[2], env, m), value(e[3], env, m))
    if k == '&&':
        return value(e[1], env, m) and value(e[2], env, m)
    if k == '||':
        return value(e[1], env, m) or value(e[2], env, m)
    return OPS[k](value(e[1], env, m), value(e[2], env, m))


class Loop:
    def __init__(s, r, n):
        s.r, s.n, s.names = r, n, 0
        s.products = r.random() < .25               # many products by constants, which compilers cache
        s.buf = r.random() < .3                     # takes and returns a ByteBuf, else writes a MutBytes
        s.down = r.random() < .4                    # counts i to 0, else i up to a limit
        s.vs = ['i', 'n'] + ['j', 'q', 'p', 't'][:r.choice([1, 2, 2, 3, 4])]
        s.tests = []                                # each: ('>=', a, b) that leaves the loop
        s.body = []                                 # ('let', name, e), ('set', width, at, e), ('leave', test)
                                                    # or ('fork', test, body, arguments): a second self-call
        env = [('v', v) for v in s.vs]
        s.head = []                                 # ('let', name, e) in front of the tests, which may use the name
        for q in range(r.choice([0, 0, 0, 1, 1, 2])):
            s.head.append(('let', f'd{q}', s.index() if r.random() < .7 else s.expr(env)))
            env.append(('v', f'd{q}'))
        s.late = r.random() < .5
        first = list(env)
        reads = []
        for _ in range(r.choice([0, 1, 1, 2])):
            at = s.index()
            wide = r.random() < .35
            s.tests.append((at, wide))
            reads.append((at, '64' if wide and s.buf else r.choice(['64', '32']) if wide else ''))
        acc = ('add', ('mul', ('v', 's'), ('c', 31)), r.choice(env))
        for q in range(r.choice([0, 1, 1, 2, 3])):
            x = r.random()
            e = r.choice(env) if x < .3 else s.pick(env) if x < .75 else s.expr(env)
            s.body.append(('let', f'w{q}', e))
            env.append(('v', f'w{q}'))
            if r.random() < .15:                    # `let w := a + b; if w < a then ...`, as after an overflow
                a, b = r.choice(env[:-1]), r.choice(env[:-1])
                s.body[-1] = ('let', f'w{q}', ('add', a, b))
                s.body.append(('leave', ('cmp', '<', ('v', f'w{q}'), r.choice([a, b]))))
        if r.random() < .15:
            s.body.append(('leave', s.test(env, reads)))
        if r.random() < .3:
            more, body = list(env), []
            for q in range(r.choice([0, 1, 2])):
                body.append(('let', f'f{q}', s.pick(more) if r.random() < .5 else s.expr(more)))
                more.append(('v', f'f{q}'))
            sum = ('add', ('mul', ('v', 's'), ('c', 29)), r.choice(more))
            for at, w in [] if s.buf else reads:
                if r.random() < .5:
                    body.append(('set', w, at, r.choice(more + [('c', 66)])))
                else:
                    sum = ('add', sum, ('get', w, at))
            s.body.append(('fork', s.test(env, reads), body, s.arguments(more, sum)))
        writes = []
        for at, w in reads if s.buf else []:
            q = f'r{len(writes)}'
            s.body.append(('let', q, ('word', w, at)))
            env.append(('v', q))
            writes.append(('set', w, at, r.choice(env + [('c', 65)])))
        s.writes = writes
        for at, w in [] if s.buf else reads:
            if r.random() < .5:
                s.body.append(('set', w, at, r.choice(env + [('c', 65)])))
            else:
                acc = ('add', acc, ('get', w, at))
        s.copies = not s.buf and r.random() < .15   # loads many values, then stores them: more than fit in registers
        if s.copies:
            w = r.choice(['', '32', '64'])
            k = r.randrange(3, 1 + SIZE // max(4, WIDTH[w]))
            step = lambda: ('c', WIDTH[w] * r.randrange(SIZE // WIDTH[w]))
            s.body += [('let', f'g{q}', ('get', w, step())) for q in range(k)]
            env += [('v', f'g{q}') for q in range(k)]
            s.body += [('set', r.choice([w, w, w, '', '32', '64']), ('c', 8 * r.randrange(SIZE // 8)), ('v', f'g{q}')) for q in range(k)]
        s.tail = s.arguments(env, acc)
        s.split = r.random() < .4
        s.extra = (r.choice(CMP_SOME), r.choice(first), ('c', r.choice([7, 40, 999]))) if r.random() < .2 else None

    def arguments(s, env, acc):
        r, tail = s.r, []
        for v in s.vs:
            x = r.random()
            if v == 'i':
                e = ('plus', 'i', '-') if s.down else ('plus', 'i', '+') if x < .85 else ('add', ('v', 'i'), ('c', 1))
            elif x < (.5 if v == 'n' else .25):
                e = ('v', v)
            elif s.products and x < .8:
                e = s.expr(env)
            elif x < .7:
                e = r.choice(env)
            elif x < .8:
                e = ('c', r.choice([0, 1, 5, 30]))
            elif x < .92:
                e = ('add', r.choice(env), ('c', r.choice([1, 1, 2, 3, 8])))
            else:
                e = s.expr(env)
            tail.append(e)
        tail.append(acc)
        return tail

    def test(s, env, reads):
        r = s.r
        side = lambda: ('get' if not s.buf else 'word', *reversed(r.choice(reads))) if reads and r.random() < .3 else r.choice(env) if r.random() < .8 else s.expr(env)
        one = lambda: ('cmp', r.choice(CMP_SOME), side(), ('c', r.choice([0, 1, 7, 50])) if r.random() < .5 else side())
        t = one()
        for _ in range(r.choice([0, 1, 1, 2])):
            t = (r.choice(['&&', '||']), *r.sample([t, one()], 2))
        return t

    def index(s):
        r = s.r
        v = ('v', r.choice([v for v in s.vs if v != 'n'] + ['i'] + 3 * [b[1] for b in s.head]))
        c = r.choice([1, 2, 3, 7, 8, 12, 24])
        base = ('v', r.choice(s.vs))
        return r.choice([v, v, v, ('add', v, base), ('add', base, v), ('add', ('c', c), v), ('add', base, ('mul', v, ('c', c))),
                         ('mul', v, ('c', c)), ('add', v, ('c', c)), ('shl', v, ('c', r.choice([1, 3]))),
                         ('add', ('mul', v, ('c', c)), ('c', r.choice([1, 8]))), ('div', v, r.choice([2, 3]))])

    def expr(s, env, deep=2):
        r = s.r
        if s.products and r.random() < .6:
            return ('mul', r.choice(env), ('c', r.choice([3, 5, 7, 24, 56])))
        if deep and r.random() < .25:               # a name inside an expression, whose register is free afterwards
            z = f'z{s.names}'
            s.names += 1
            k = ('c', r.choice([8, 24, 56]))
            of = ('add', ('mul', ('v', z), k), ('mul', ('v', z), k)) if r.random() < .5 else ('mul', ('v', z), k)
            return ('bind', z, s.expr(env, deep - 1), r.choice([of, s.expr(env + [('v', z)], deep - 1)]))
        o = r.choice(['add', 'add', 'xor', 'mul', 'sub', 'and', 'or', 'shr'])
        return (o, r.choice(env), ('c', r.choice([1, 3, 13])) if o == 'shr' else r.choice([r.choice(env), ('c', r.choice([1, 2, 3, 10, 24]))]))

    def pick(s, env):
        r = s.r
        arm = lambda: r.choice([r.choice(env), r.choice(env), ('c', r.choice([0, 1, 9])), s.expr(env)])
        return ('if', r.choice(CMP_SOME), r.choice(env), ('c', r.choice([1, 3, 7])), arm(), arm())

    def source(s):
        n = s.n
        kind = 'ByteBuf' if s.buf else 'MutBytes'
        size = 'byteBufLen(m)' if s.buf else 'byteLen(m)'
        out = f'partial def L{n}(m: {kind}, {", ".join(v + ": u64" for v in s.vs)}, s: u64) : {"ByteBuf" if s.buf else "u64"}\n'
        out += ':=\n' if s.buf else f'  requires byteLen(m) >= {SIZE if s.copies else 8}\n:=\n'
        t = ['i = 0' if s.down else 'i >= n']
        for at, wide in s.tests:
            if wide and s.buf:
                t += [f'{text(at)} > 2199023255551', f'Bit.add(Bit.mul({text(at)}, 8), 8) > {size}']
            else:
                t.append(f'{text(at)} > {size} - 8' if wide else f'{text(at)} >= {size}')
        if s.extra:
            t.append(f'{text(s.extra[1])} {s.extra[0]} {text(s.extra[2])}')
        head = ''.join(f'  let {q} := {text(e)};\n' for _, q, e in s.head)
        for k, c in enumerate(t if s.split else [' || '.join(t)]):
            out += head if k == (s.late and len(t) > 1 and s.split) else ''
            out += f'  if {c} then {"m" if s.buf else "s"} else\n'
        def lines(body, tag='_'):
            for q, b in enumerate(body):
                if b[0] == 'leave':
                    yield f'  if {text(b[1])} then {"m" if s.buf else "s"} else\n'
                elif b[0] == 'fork':
                    yield f'  if {text(b[1])} then\n'
                    yield from ('  ' + x for x in lines(b[2], '_f'))
                    yield f'    L{n}(m, {", ".join(map(text, b[3]))})\n  else\n'
                elif b[0] == 'let':
                    yield f'  let {b[1]} := {text(b[2])};\n'
                else:
                    yield f'  let {tag}{q} := byteSet{b[1]}(m, {text(b[2])}, {text(b[3])});\n'
        out += ''.join(lines(s.body))
        m = 'm'
        for _, w, at, e in s.writes:
            m = f'byteBufSet{w}({m}, {text(at)}, {text(e)})'
        out += f'  L{n}({m}, {", ".join(map(text, s.tail))})\n'
        ps = ', '.join(v + ': u64' for v in s.vs)
        if s.buf:
            return out + f'''partial def W{n}({ps}) : u64 :=
  let b := byteBuf({SIZE});
  let f := fill(byteBufMutBytes(b), 0, 77);
  let c := L{n}(b, {", ".join(s.vs)}, 1);
  let h := hash(byteBufBytes(c), 0, 1);
  let d := byteBufDrop(c);
  h
'''
        return out + f'''partial def W{n}({ps}) : u64 :=
  let b := byteBuf({SIZE});
  let f := fill(byteBufMutBytes(b), 0, 77);
  let r := L{n}(byteBufMutBytes(b), {", ".join(s.vs)}, 1);
  let h := hash(byteBufBytes(b), 0, r);
  let d := byteBufDrop(b);
  h
'''

    def model(s, args):
        m, x = bytearray(SIZE), 77
        for i in range(SIZE):
            x = x * 6364136223846793005 + 1442695040888963407 & M
            m[i] = x >> 33 & 255
        env = dict(zip(s.vs, args)) | {'s': 1}
        for _ in range(STEPS):
            if env['i'] == 0 if s.down else env['i'] >= env['n']:
                break
            for _, q, e in s.head:
                env[q] = value(e, env, m)
            if any((value(at, env, m) >= SIZE // 8 if s.buf else value(at, env, m) > SIZE - 8) if wide else value(at, env, m) >= SIZE
                   for at, wide in s.tests):
                break
            if s.extra and CMP[s.extra[0]](value(s.extra[1], env, m), s.extra[2][1]):
                break
            body, tail, writes = list(s.body), s.tail, s.writes
            left = False
            while body and not left:
                b = body.pop(0)
                if b[0] == 'leave':
                    left = value(b[1], env, m)
                elif b[0] == 'fork':
                    if value(b[1], env, m):
                        body, tail, writes = list(b[2]), b[3], []
                elif b[0] == 'let':
                    env[b[1]] = value(b[2], env, m)
                else:
                    i, w, v = value(b[2], env, m), WIDTH[b[1]], value(b[3], env, m)
                    m[i:i + w] = (v & (1 << 8 * w) - 1).to_bytes(w, 'little')
            if left:
                break
            at = [(value(i, env, m) * WIDTH[w], WIDTH[w], value(v, env, m)) for _, w, i, v in writes]
            for i, w, v in at:                      # no value of the call reads the buffer
                m[i:i + w] = (v & (1 << 8 * w) - 1).to_bytes(w, 'little')
            new = [value(e, env, m) for e in tail]
            env = dict(zip(s.vs + ['s'], new))
        else:
            return None                             # too long: use other arguments
        h = 1 if s.buf else env['s']
        for b in m:
            h = (h ^ b) * 1099511628211 & M
        return h


def swap(x, old, new):
    """x with every subtree equal to `old` replaced, so that an index and its bounds test stay alike."""
    if x == old:
        return new
    return type(x)(swap(y, old, new) for y in x) if isinstance(x, (tuple, list)) else x


def trees(x):
    if isinstance(x, (tuple, list)):
        if x and x[0] in ('v', 'c', 'plus', 'div', 'if', 'bind', 'get', 'word', 'cmp', '&&', '||', *OPS):
            yield x
        for y in x:
            yield from trees(y)


def smaller(l):
    """Simpler variants of a loop: without a part, or with an expression replaced by a part of itself."""
    def variant(**parts):
        n = copy.copy(l)
        n.__dict__.update(parts)
        return n
    if l.extra:
        yield variant(extra=None)
    if not l.split:
        yield variant(split=True)
    for k, (at, wide) in enumerate(l.tests):
        body = [b for b in l.body if not (b[0] == 'set' and b[2] == at)]
        tail = l.tail
        for w in WIDTH:
            body, tail = [swap(swap(x, ('get', w, at), ('c', 5)), ('word', w, at), ('c', 5)) for x in (body, tail)]
        yield variant(tests=l.tests[:k] + l.tests[k + 1:], body=body, tail=tail, writes=[w for w in l.writes if w[2] != at])
    for k, b in enumerate(l.body):
        if b[0] == 'fork':
            yield variant(body=l.body[:k] + b[2], tail=b[3])
            for q in range(len(b[2])):
                yield variant(body=l.body[:k] + [('fork', b[1], b[2][:q] + b[2][q + 1:], b[3])] + l.body[k + 1:])
        if b[0] != 'let':
            yield variant(body=l.body[:k] + l.body[k + 1:])
        else:
            for new in [b[2], ('c', 1)]:
                rest = [swap(x, ('v', b[1]), new) for x in (l.body[k + 1:], l.tail, l.writes)]
                yield variant(body=l.body[:k] + rest[0], tail=rest[1], writes=rest[2])
    for k in range(len(l.writes)):
        yield variant(writes=l.writes[:k] + l.writes[k + 1:])
    for k, b in enumerate(l.head):
        for new in [b[2], ('v', 'i')]:
            rest = {q: swap(getattr(l, q), ('v', b[1]), new) for q in ('tests', 'body', 'writes', 'tail', 'extra')}
            yield variant(head=l.head[:k] + swap(l.head[k + 1:], ('v', b[1]), new), **rest)
    parts = {'head': l.head, 'tests': l.tests, 'body': l.body, 'writes': l.writes, 'tail': l.tail}
    for old in sorted(set(trees(list(parts.values()))), key=lambda x: -len(str(x))):
        parts_of = [x for x in old if isinstance(x, tuple)]
        new = parts_of if old[0] in ('&&', '||') else [] if old[0] == 'cmp' else parts_of + [('c', 1), ('v', 'i')] if old[0] not in 'vc' else [('v', 'i')] if old[0] == 'v' else []
        for x in new:
            if x != old:
                yield variant(**{k: swap(v, old, x) for k, v in parts.items()})


def shrink(loop, args, wrong):
    """The smallest loop, by greedy steps, that is still compiled wrongly for these arguments."""
    size = lambda l: len(l.source())
    progress = True
    while progress:
        progress = False
        for l in smaller(loop):
            try:
                want = l.model(args) if size(l) < size(loop) or l.split != loop.split else None
            except (Stray, KeyError, OverflowError):
                continue
            if want is not None and wrong(l, want):
                loop, progress = l, True
                break
    return loop, loop.model(args)


CMP_SOME = ['>', '<', '=', '>=', '!=']


def program(loops, unused):
    src = ''.join(f'partial def u{i}(a: u64, b: u64) : u64 := if a = 0 then b else u{i}(Bit.sub(a, 1), Bit.add(b, {i}))\n'
                  for i in range(unused)) + PRE
    want = []
    for l, calls in loops:
        src += l.source()
        for args, h in calls:
            src += f'#eval W{l.n}({", ".join(map(str, args))})\n'
            want.append(str(h))
    return src, want


def build_and_run(firec, src, arm64, tmp):
    """The printed values, or a string that says what went wrong."""
    p = subprocess.run([firec, *(['--linux-arm64'] if arm64 else [])], input=src.encode(), capture_output=True)
    if p.returncode or not p.stdout.startswith(b'\x7fELF'):
        return 'rejected: ' + (p.stderr or p.stdout).decode(errors='replace')[:160]
    (tmp / 'a.o').write_bytes(p.stdout)
    cc = ['aarch64-linux-gnu-gcc', '-static'] if arm64 else ['cc']
    subprocess.run([*cc, tmp / 'a.o', *(tmp / f'{n}{int(arm64)}.o' for n in ('os', 'heap', 'float')), '-lm', '-pthread', '-o', tmp / 'a'],
                   check=True, capture_output=True)
    try:
        q = subprocess.run([*(['qemu-aarch64'] if arm64 else []), tmp / 'a'], capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        return 'does not end'
    if q.returncode:
        return f'exit status {q.returncode}'
    return [x.rsplit(' = ', 1)[-1] for x in q.stdout.splitlines()]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--batches', type=int, default=8)
    ap.add_argument('--loops', type=int, default=12)
    ap.add_argument('--arm64', action='store_true', help='also run the Linux ARM64 code under qemu-aarch64')
    ap.add_argument('--firec', type=Path, default=FIREC, help='compiler to test')
    ap.add_argument('--keep', type=Path, help='write each failing program here, cut down')
    a = ap.parse_args()
    cpus = [False] + ([True] if a.arm64 else [])
    r = random.Random(a.seed)
    done, bad, rejected = 0, [], 0
    with tempfile.TemporaryDirectory(prefix='fire-loops-') as d:
        tmp = Path(d)
        for arm64 in cpus:
            for n in ('os', 'heap', 'float'):
                subprocess.run(['aarch64-linux-gnu-gcc' if arm64 else 'cc', '-O1', '-c', ROOT / 'runtime' / f'{n}.c', '-o', tmp / f'{n}{int(arm64)}.o'], check=True)
        for b in range(a.batches):
            loops = []
            for k in range(a.loops):
                l, calls = Loop(r, k), []
                for _ in range(12):
                    args = [r.choice([0, 1, 2, 5, 9, 33]) if v == 'i' else r.choice([0, 1, 4, 9, 40, 100, M]) if v == 'n' else r.choice([0, 1, 3, 8, 50, M, M - 2]) for v in l.vs]
                    h = l.model(args)
                    if h is not None and len(calls) < 5:
                        calls.append((args, h))
                loops.append((l, calls))
            unused = r.randrange(4)
            for arm64 in cpus:
                src, want = program(loops, unused)
                if build_and_run(a.firec, src, arm64, tmp) == want:
                    done += len(loops)
                    continue
                for one in loops:                   # something in the batch differs: find out which
                    src, want = program([one], unused)
                    got = build_and_run(a.firec, src, arm64, tmp)
                    done += 1
                    if isinstance(got, str) and got.startswith('rejected'):
                        rejected += 1
                        if 'prove' not in got and 'inconclusive' not in got:
                            print(got, src, sep='\n')
                    elif got != want:
                        name = f'{"arm64" if arm64 else platform.machine()}_{a.seed}_{b}_{one[0].n}'
                        bad.append(name)
                        print(f'{name}: got {got}, want {want}')
                        if a.keep:
                            def wrong(l, h, args=None):
                                src, want = program([(l, [(args or first, h)])], unused)
                                got = build_and_run(a.firec, src, arm64, tmp)
                                return got != want and not (isinstance(got, str) and got.startswith('rejected'))
                            first = next((x for x, h in one[1] if wrong(one[0], h, x)), None)
                            if first:
                                l, h = shrink(one[0], first, wrong)
                                src, want = program([(l, [(first, h)])], unused)
                            a.keep.mkdir(parents=True, exist_ok=True)
                            (a.keep / f'{name}.fire').write_text(f'-- expect: {" ".join(want)}\n{src}')
    print(f'seed {a.seed}: {done} loops, {len(bad)} wrong, {rejected} rejected by the checker')
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
