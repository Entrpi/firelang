#!/usr/bin/env python3
"""Compare compiled functions that are not simple loops with a model in Python.

Random programs mix what general code has to get right: nested ifs with && || and
!, lets, calls with up to eight arguments, state machines whose self-calls swap
their parameters, and reads and writes of a buffer between other operations. The
same tree is evaluated here with exact u64 arithmetic. Programs run on the host
and, on macOS, also for x64 under Rosetta.

--faults breaks the x64 generator in several ways and expects each to be found.
Run it after bootstrap/build.sh. For a longer search use --count 2000 --seed N.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import platform
import random
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
M = 2**64 - 1
EDGES = [0, 1, 2, 3, 7, 8, 16, 63, 100, 127, 128, 255, 256, 4096, 2**31 - 1, 2**31, 2**32, 2**63, M - 1, M]
BIT = {'add': lambda a, b: a + b & M, 'sub': lambda a, b: a - b & M, 'mul': lambda a, b: a * b & M,
       'and': lambda a, b: a & b, 'or': lambda a, b: a | b, 'xor': lambda a, b: a ^ b}
CMP = {'<': lambda a, b: a < b, '<=': lambda a, b: a <= b, '>': lambda a, b: a > b, '>=': lambda a, b: a >= b,
       '=': lambda a, b: a == b, '!=': lambda a, b: a != b}
SIZE = 64  # bytes in the buffer


class Gen:
    """Each method returns Fire text and a function from (environment, buffer) to its value."""

    def __init__(self, r):
        self.r, self.names, self.calls = r, 0, []

    def fresh(self):
        self.names += 1
        return f'v{self.names}'

    def word(self, scope, depth, buffer):
        r, kind = self.r, self.r.random()
        if depth <= 0 or kind < .12:
            if scope and r.random() < .75:
                name = r.choice(scope)
                return name, lambda e, b: e[name]
            value = r.choice(EDGES) if r.random() < .8 else r.getrandbits(64)
            return str(value), lambda e, b: value
        sub = lambda: self.word(scope, depth - 1, buffer)
        if kind < .42:
            op, (at, af), (bt, bf) = r.choice(list(BIT)), sub(), sub()
            return f'Bit.{op}({at}, {bt})', lambda e, b: BIT[op](af(e, b), bf(e, b))
        if kind < .50:
            k, (at, af) = r.choice([0, 1, 3, 8, 31, 63]), sub()
            return (f'Bit.shl({at}, {k})', lambda e, b: af(e, b) << k & M) if r.random() < .5 else (f'Bit.shr({at}, {k})', lambda e, b: af(e, b) >> k)
        if kind < .58:
            k, (at, af) = r.choice([1, 2, 3, 7, 8, 10, 16, 100, 2**32]), sub()
            return (f'({at} / {k})', lambda e, b: af(e, b) // k) if r.random() < .5 else (f'({at} % {k})', lambda e, b: af(e, b) % k)
        if kind < .72:
            (ct, cf), (at, af), (bt, bf) = self.test(scope, depth - 1, buffer), sub(), sub()
            return f'(if {ct} then {at} else {bt})', lambda e, b: af(e, b) if cf(e, b) else bf(e, b)
        if kind < .78:
            name, (at, af) = self.fresh(), sub()
            bt, bf = self.word(scope + [name], depth - 1, buffer)
            return f'(let {name} := {at}; {bt})', lambda e, b: bf({**e, name: af(e, b)}, b)
        if kind < .92 and self.calls:
            name, count, body = r.choice(self.calls)
            args = [self.word(scope, min(depth - 2, 1), buffer) for _ in range(count)]
            return (f'{name}({", ".join(["b"] * bool(buffer) + [t for t, _ in args])})' if buffer else f'{name}({", ".join(t for t, _ in args)})',
                    lambda e, b: body([f(e, b) for _, f in args], b))
        if buffer:
            at, af = sub()
            if r.random() < .6:
                return f'byteGet(b, {at} % {SIZE})', lambda e, b: b[af(e, b) % SIZE]
            return f'byteGet64(b, {at} % {SIZE - 7})', lambda e, b: int.from_bytes(b[af(e, b) % (SIZE - 7):][:8], 'little')
        return sub()

    def test(self, scope, depth, buffer):
        r, kind = self.r, self.r.random()
        if depth > 0 and kind < .4:
            op, (at, af), (bt, bf) = r.choice(['&&', '||']), self.test(scope, depth - 1, buffer), self.test(scope, depth - 1, buffer)
            return f'({at} {op} {bt})', (lambda e, b: af(e, b) and bf(e, b)) if op == '&&' else (lambda e, b: af(e, b) or bf(e, b))
        if depth > 0 and kind < .5:
            at, af = self.test(scope, depth - 1, buffer)
            return f'!{at}' if at[0] == '(' else f'!({at})', lambda e, b: not af(e, b)
        op, (at, af), (bt, bf) = r.choice(list(CMP)), self.word(scope, depth - 1, buffer), self.word(scope, depth - 1, buffer)
        return f'({at} {op} {bt})', lambda e, b: CMP[op](af(e, b), bf(e, b))

    def helper(self, i):
        count = self.r.choice([1, 2, 3, 6, 7])
        params = [f'p{k}' for k in range(count)]
        text, value = self.word(params, 4 if i else 3, True)
        self.calls.append((f'h{i}', count, lambda args, b: value(dict(zip(params, args)), b)))
        return f'def h{i}(b: MutBytes, {", ".join(p + ": u64" for p in params)}) : u64\n  requires byteLen(b) = {SIZE}\n:= {text}\n'

    def machine(self):
        """A loop over modes. Each arm may write the buffer, then calls itself or stops."""
        r, count = self.r, self.r.choice([1, 2, 4, 5])
        params, modes = [f'q{k}' for k in range(count)], r.choice([1, 2, 3])
        arms = []
        for mode in range(modes):
            lets, scope, steps = [], list(params), []
            for _ in range(r.randrange(4)):
                name = self.fresh()
                if r.random() < .4:
                    (at, af), (vt, vf) = self.word(scope, 1, True), self.word(scope, 1, True)
                    lets.append(f'let {name} := byteSet(b, {at} % {SIZE}, {vt} % 256);')
                    steps.append((name, 'set', af, vf))
                else:
                    vt, vf = self.word(scope, 2, True)
                    lets.append(f'let {name} := {vt};')
                    steps.append((name, 'let', None, vf))
                    scope.append(name)
            args = [self.word(scope, r.choice([0, 0, 1, 2]), True) for _ in params]
            goto = r.randrange(modes)
            stop, stopped = self.test(scope, 1, True)
            out, value = self.word(scope, 1, True)
            again = f'm(b, n - 1, {goto}, {", ".join(t for t, _ in args)})'
            leave = r.random() < .3
            arms.append((' '.join(lets) + (f' if {stop} then {out} else {again}' if leave else f' {again}'), steps, args, goto, stopped if leave else None, value))
        text = arms[-1][0]
        for mode in range(modes - 2, -1, -1):
            text = f'if mode = {mode} then ({arms[mode][0].strip()})\n  else ({text.strip()})'
        end, last = self.word(params, 2, True)

        def run(args, b):
            env, mode, n = dict(zip(params, args[2:])), args[1], args[0]
            while n:
                _, steps, following, goto, stopped, value = arms[min(mode, modes - 1)]
                e = dict(env)
                for name, what, at, v in steps:
                    if what == 'set':
                        place, byte = at(e, b) % SIZE, v(e, b) % 256
                        b[place] = byte
                    else:
                        e[name] = v(e, b)
                if stopped and stopped(e, b):
                    return value(e, b)
                env, mode, n = dict(zip(params, [f(e, b) for _, f in following])), goto, n - 1
            return last(env, b)
        return (f'partial def m(b: MutBytes, n: u64, mode: u64, {", ".join(p + ": u64" for p in params)}) : u64\n'
                f'  requires byteLen(b) = {SIZE}\n:= if n = 0 then {end} else\n  {text}\n'), count, run


def program(r, evals=6):
    g = Gen(r)
    text = ''.join(g.helper(i) for i in range(r.randrange(1, 5)))
    machine, count, run = g.machine()
    sums = ' '.join(f'let s{k} := Bit.add(Bit.mul({"x" if k == 0 else f"s{k - 1}"}, 31), byteBufGet64(d, {k}));' for k in range(SIZE // 8))
    params = ['n', 'mode'] + [f'a{k}' for k in range(count)]
    text += machine + (f'partial def check({", ".join(p + ": u64" for p in params)}) : u64 := let d := byteBuf({SIZE});\n'
                       f'  if byteBufLen(d) != {SIZE} then 0 else let x := m(byteBufMutBytes(d), {", ".join(params)}); {sums} s{SIZE // 8 - 1}\n')
    want = []
    for _ in range(evals):
        args = [r.choice([0, 1, 2, 5, 40]), r.randrange(3)] + [r.choice(EDGES) if r.random() < .6 else r.getrandbits(64) for _ in range(count)]
        text += f'#eval check({", ".join(map(str, args))})\n'
        b = bytearray(SIZE)
        x = run(args, b)
        for k in range(SIZE // 8):
            x = x * 31 + int.from_bytes(b[k * 8:k * 8 + 8], 'little') & M
        want.append(str(x))
    return text, want


def execute(compiler, target, text, path, runtimes, seconds):
    """Return the printed values, or a word that says what went wrong."""
    flags, arch = target
    r = subprocess.run([str(compiler), *flags], input=text.encode(), capture_output=True)
    if r.returncode:
        return 'rejected ' + r.stderr.decode('utf-8', 'replace').strip()
    path.with_suffix('.o').write_bytes(r.stdout)
    subprocess.run([os.environ.get('CC', 'cc'), *arch, '-w', str(path.with_suffix('.o')), *runtimes[target[0] and 1 or 0], '-o', str(path), '-lm', '-pthread'], check=True, capture_output=True)
    try:
        r = subprocess.run([str(path)], capture_output=True, text=True, timeout=seconds)
    except subprocess.TimeoutExpired:
        return 'timeout'
    return [line.rpartition(' = ')[2] for line in r.stdout.splitlines()] if r.returncode == 0 else f'exit {r.returncode}'


FAULTS = [
    ('a label does not store the value in rax', 'x64.fire', 'let b:=put(311,0)+put(313,0);if a=0 then cell(250)', 'let b:=put(311,0)+put(313,0);if a=0||a%16=8 then cell(250)+put(310,0)'),
    ('a stale rax is trusted', 'x64.fire', 'let b:=put(311,0)+put(313,0);', 'let b:=put(313,0);', '&&cell(312)=cell(250))', ')'),
    ('operands in the wrong registers', 'x64.fire', 'let c:=put(310,0);aJ(1,b))else let c:=aJ(1,b);aJ(0,a)', 'let c:=put(310,0);aJ(1,b))else let c:=aJ(1,a);aJ(0,b)'),
    ('self-call arguments not staged', 'xgenerate.fire', 'let h:=!k&&xH(cell(cell(202)+2),s);', 'let h:=false;'),
    ('one saved register not restored', 'x64.fire', 'let a:=if l then aJ(r,24+i*8)', 'let a:=if l&&i!=2 then aJ(r,24+i*8)'),
    ('|| jumps like &&', 'xgenerate.fire', '(if(if p=22 then w else!w)then', '(if!w then'),
    ('a let that is read is dropped', 'xgenerate.fire', 'if cell(310)=h&&cell(e+12)=0&&', 'if cell(310)=h&&'),
    ('an earlier operand is dropped with a let', 'xgenerate.fire', 'if cell(310)=h&&cell(e+12)=0&&', 'if cell(310)!=0&&cell(e+12)=0&&'),
    ('a dead position after a label', 'x64.fire', 'let b:=put(311,0)+put(313,0);', 'let b:=put(311,0);'),
    ('an operand that is not first', 'xscalar.fire', 'if!b&&xU(c)then a=8 else', 'if!b&&xU(c)then a<11 else'),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--compiler', type=Path, default=ROOT / '.fire-build/firec')
    parser.add_argument('--count', type=int, default=150)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--jobs', type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument('--faults', action='store_true', help='also break the x64 generator on purpose (needs an x64 target)')
    opts = parser.parse_args()
    if os.name == 'nt':
        print('SKIP: needs a POSIX C compiler')
        return
    failed = []
    with tempfile.TemporaryDirectory(prefix='fire-general-') as tmp, ThreadPoolExecutor(opts.jobs) as pool:
        tmp, cc = Path(tmp), os.environ.get('CC', 'cc')
        targets, runtimes = [([], [])], []
        if platform.system() == 'Darwin' and platform.machine() == 'arm64':
            (tmp / 'one.c').write_text('int main(void) { return 0; }\n')
            built = subprocess.run([cc, '-arch', 'x86_64', str(tmp / 'one.c'), '-o', str(tmp / 'one')], capture_output=True).returncode == 0
            if built and subprocess.run([str(tmp / 'one')], capture_output=True).returncode == 0:
                targets.append((['--macos-x64'], ['-arch', 'x86_64']))
        for i, (_, arch) in enumerate(targets):
            objects = []
            for name in ('heap', 'os', 'float'):
                objects.append(str(tmp / f'{name}{i}.o'))
                subprocess.run([cc, *arch, '-w', '-O2', '-c', str(ROOT / f'runtime/{name}.c'), '-o', objects[-1]], check=True)
            runtimes.append(objects)
        programs = [program(random.Random(f'general{opts.seed}.{i}')) for i in range(opts.count)]

        def run(job):
            compiler, target, i, tag, *limit = job
            text, want = programs[i]
            got = execute(compiler, target, text, tmp / f'{tag}-{i}', runtimes, *(limit or [20]))
            return None if got == want else (i, got, want, text)

        for target in targets:
            name = ' '.join(target[0]) or f'{platform.system()} {platform.machine()}'
            wrong = [w for w in pool.map(run, [(opts.compiler, target, i, 'x' if target[0] else 'h') for i in range(opts.count)]) if w]
            rejected = sum(isinstance(w[1], str) and w[1].startswith('rejected') for w in wrong)
            print(f'{name}: {opts.count} programs, {len(wrong) - rejected} wrong, {rejected} rejected', flush=True)
            for i, got, want, text in wrong[:2]:
                failed.append(f'{name} program {i}: got {got}, want {want}\n{text}')

        target = targets[-1]
        if opts.faults and not target[0] and platform.machine() not in ('x86_64', 'AMD64'):
            print('SKIP: the faults are in the x64 generator, and this host cannot run x64 programs')
        elif opts.faults:
            files = {f.name: ''.join(line for line in f.read_text().splitlines(True) if not re.match(r'[ \t]*--', line)) for f in sorted((ROOT / 'bootstrap').glob('*.fire'))}

            def plant(job):
                k, (what, file, *edits) = job
                broken = files[file]
                for old, new in zip(edits[::2], edits[1::2]):
                    if broken.count(old) != 1:
                        raise SystemExit(f'{what}: expected one {old!r} in {file}')
                    broken = broken.replace(old, new)
                source = ''.join(broken if f == file else text for f, text in files.items())
                r = subprocess.run([str(opts.compiler), '--system'], input=source.encode(), capture_output=True)
                if r.returncode:
                    raise SystemExit(f'{what}: {r.stderr.decode()}')
                path = tmp / f'fault{k}'
                path.with_suffix('.o').write_bytes(r.stdout)
                subprocess.run(['sh', str(ROOT / 'bootstrap/link.sh'), 'compiler', str(path.with_suffix('.o')), str(path)], check=True, capture_output=True)
                return what, next((i + 1 for i in range(opts.count) if run((path, target, i, f'f{k}', 1))), 0)
            for what, found in pool.map(plant, enumerate(FAULTS)):
                print(f'planted: {what}: ' + (f'found by program {found}' if found else 'not found'), flush=True)
                if not found:
                    failed.append(f'this check cannot see: {what}')
    for f in failed[:3]:
        print('FAIL:', f)
    if failed:
        raise SystemExit(f'FAIL: {len(failed)} problems')
    print('PASS: general code matches the model')


if __name__ == '__main__':
    main()
