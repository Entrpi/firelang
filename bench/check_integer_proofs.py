#!/usr/bin/env python3
"""Check that proving with integers first never changes a verdict.

bootstrap/proof.fire asks Z3 about integers and falls back to 64-bit vectors.
This check builds variants of the same compiler from bootstrap/*.fire:

  words   skips the integers, so its verdict is the reference.
  ints    has no fallback. It must still settle the ordinary programs.
  starved gives the integers no budget, so every proof must survive the fallback.
  faults  each breaks one integer rule. A false program below must expose it.

Then it compares verdicts, messages and objects with `words` on random programs
at the edges of u64 and on mutated examples. Run it after bootstrap/build.sh. For
a longer search use --count 5000 --seed N.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAX = 2**64 - 1
EDGES = [0, 1, 2, 3, 5, 7, 8, 16, 31, 32, 63, 64, 100, 255, 256, 65535, 2**31, 2**32 - 1, 2**32, 2**33 + 5,
         2**62, 2**63 - 1, 2**63, 2**63 + 1, 2**64 - 256, 2**64 - 3, 2**64 - 2, MAX]

INTS_FIRST = 'let i:=cell(155)!=0&&cell(159)=0;'
FALLBACK = 'then t else smBits();'
BUDGET = '(set-option :reproducible-resource-limit 6000000) (define-sort'


def law(claim, params='a: u64, b: u64'):
    return f'theorem claim({params}): {claim} := by decide\n'


# (name, rule in the source, broken rule, a false program that only the broken rule accepts)
FAULTS = [
    ('checked sum may overflow', 'Bool (< (+ a b) 18446744073709551616)', 'Bool (<= 0 (+ a b))', 'def f(a: u64, b: u64) : u64 := a + b\n'),
    ('checked product may overflow', 'Bool (< (* a b) 18446744073709551616)', 'Bool (<= 0 (* a b))', 'def f(a: u64) : u64 := a * 3\n'),
    ('Bit.add does not wrap', '(ite (okadd a b) (+ a b) (- (+ a b) 18446744073709551616))', '(+ a b)', law('Bit.add(a, b) >= a')),
    ('Bit.sub does not wrap', '(ite (<= b a) (- a b) (+ (- a b) 18446744073709551616))', '(- a b)', law('Bit.sub(a, b) <= a')),
    ('Bit.or at most b', '(<= r (+ a b)) (rng r)) r (ite (<= a b) b a))', '(<= r b) (rng r)) r b)', law('Bit.or(a, b) <= b')),
    ('Bit.and is zero', '(and (<= 0 r) (<= r a) (<= r b)) r 0)', '(and (<= 0 r) (<= r 0) (<= r b)) r 0)', law('Bit.and(a, b) = 0')),
    ('Bit.xor at most a', '(and (<= r (+ a b)) (rng r)) r 0)', '(and (<= r a) (rng r)) r 0)', law('Bit.xor(a, b) <= a')),
    ('Bit.shr below its input', '(let ((r (ap 5 a b))) (ite (and (<= 0 r) (<= r a)) r 0))', '(let ((r (ap 5 a b))) (ite (and (<= 0 r) (< r a)) r 0))', law('b < 64 && a > 0 -> Bit.shr(a, b) < a')),
    ('Bit.shl keeps lost bits', '(mod (* a p) 18446744073709551616)', '(* a p)', law('Bit.shl(a, 3) >= a')),
    ('mask one bit short', '(mod a (+ b 1))', '(mod a b)', law('Bit.and(a, 7) < 7')),
    ('ctz(0) below 64', '(ite (= a 0) 64 ', '(ite (= a 0) 63 ', law('ctz(a) < 64', 'a: u64')),
    ('u64 range too small', '(and (<= 0 a) (< a 18446744073709551616))', '(and (<= 0 a) (< a 9223372036854775808))', law('a < 9223372036854775808', 'a: u64')),
    ('spurious model accepted', '(t=2&&o=2&&cell(295)=0)', '(t=2&&o=2)', 'def f(a: u64) : u64\n  requires Bit.and(a, 2) = 1\n:= a\n'),
    ('spurious model accepted in all', '+(if cell(b+20)=0 then 0 else put(295,1));a2(" (cl (select', ';a2(" (cl (select',
     'def odd(x: u64) : bool := Bit.xor(x, x) = 1\ndef f(b: View) : u64\n  requires len(b) > 0 && all(b, odd)\n  ensures false\n:= 0\n'),
]

# True programs that integers alone must settle, one for each kind of obligation.
SETTLED = [
    'def f(a: u64, b: u64) : u64\n  requires a <= 1000 && b <= 1000\n  ensures result <= 1001000\n:= a * b + a\n',
    'def f(a: u64, b: u64) : u64\n  requires b <= a\n  ensures result + b = a\n:= a - b\n',
    'def f(a: u64, n: u64) : u64\n  requires a < n\n  ensures result < n\n:= (a + 1) % n\n',
    law('Bit.and(a, b) <= a && Bit.or(a, b) >= b'), law('Bit.shr(a, 3) * 8 <= a', 'a: u64'), law('Bit.and(a, 255) < 256', 'a: u64'),
    law('a < 100 && b < 100 -> Bit.add(a, b) = a + b'), law('a != 0 -> ctz(a) < 64', 'a: u64'),
    'def f(s: Bytes, i: u64) : u64\n  requires byteLen(s) >= 8 && i <= byteLen(s) - 8\n:= byteGet64(s, i) / 256 + byteGet(s, i + 7)\n',
    'def f(n: u64) : u64\n  requires n < 1000\n:= let b := buffer(n + 1); let c := set(b, n, 7); get(c, n)\n',
]
# Deep nesting exhausts the integer budget. Z3 then reports an error, not unknown.
NESTED = ('def f(x: u64) : u64 := Bit.add(Bit.xor(Bit.mul(x, 2654435761), Bit.shr(x, 7)), 1)\n'
          'def g(n: u64) : u64\n  requires 0 < n && n <= 1000\n:= let b := ' + 'parMapInPlace(' * 17 + 'buffer(n)' + ', f)' * 17
          + '; if n - 1 < len(b) then get(b, n - 1) else 0\n')
EXAMPLES = ['ring', 'stride', 'queens', 'midpoint', 'slices', 'buffer_contracts', 'word_accept', 'word_search', 'f32_next_ge',
            'counters', 'atomics', 'ownership', 'factorial']


def expression(r, names, depth):
    if depth <= 0 or r.random() < .15:
        return r.choice(names) if r.random() < .65 else str(r.choice(EDGES))
    kind, sub = r.random(), lambda: expression(r, names, depth - 1)
    if kind < .30:
        return f'({sub()} {r.choice("+-*+-")} {sub()})'
    if kind < .42:
        return f'({sub()} {r.choice("/%")} {r.choice([str(r.choice(EDGES[1:])), sub()])})'
    if kind < .62:
        return f'(if {condition(r, names, depth - 1)} then {sub()} else {sub()})'
    if kind < .80:
        return f'Bit.{r.choice(["add", "sub", "mul", "and", "or", "xor"])}({sub()}, {sub()})'
    if kind < .88:
        return f'Bit.{r.choice(["shl", "shr"])}({sub()}, {r.choice([0, 1, 3, 8, 31, 32, 63])})'
    name = f'q{r.randrange(10**6)}'
    return f'(let {name} := {sub()}; {expression(r, names + [name], depth - 1)})'


def condition(r, names, depth):
    if depth <= 0 or r.random() < .75:
        return f'{expression(r, names, depth - 1)} {r.choice(["<", "<=", ">", ">=", "=", "!="])} {expression(r, names, depth - 1)}'
    return f'({condition(r, names, depth - 1)} {r.choice(["&&", "||"])} {condition(r, names, depth - 1)})'


def random_program(r):
    names = ['a', 'b']
    text = ''.join(f'  requires {condition(r, names, 1)}\n' for _ in range(r.randrange(3)))
    if r.random() < .7:
        text += f'  requires a <= {r.choice(EDGES)} && b <= {r.choice(EDGES)}\n'
    if r.random() < .5:
        text += f'  ensures {condition(r, names + ["result"], 1)}\n'
    text = f'def f(a: u64, b: u64) : u64\n{text}:= {expression(r, names, r.randrange(1, 4))}\n'
    if r.random() < .4:
        text += law(f'{condition(r, names, 1)} -> {condition(r, names, 1)}')
    if r.random() < .3:
        text += f'def g(a: u64) : u64 := if {condition(r, ["a"], 1)} then f(a, {r.choice(EDGES)}) else {expression(r, ["a"], 1)}\n'
    return text


SWAPS = {'<': ['<=', '>'], '<=': ['<'], '>': ['>='], '>=': ['>'], '=': ['<=', '!='], '+': ['-', '*'], '-': ['+'], '*': ['+'], '&&': ['||'], '||': ['&&']}


def mutant(r):
    text = (ROOT / 'examples' / f'{r.choice(EXAMPLES)}.fire').read_text()
    for _ in range(r.choice([1, 1, 1, 2, 3])):
        found = [m for m in re.finditer(r'<=|>=|<|>|(?<![:<>!=])=(?!=)|\+|(?<!-)-(?![->])|\*|&&|\|\||\b\d+\b', text)
                 if not text[text.rfind('\n', 0, m.start()) + 1:].startswith('--')]
        m = r.choice(found)
        new = str(r.choice([max(0, int(m[0]) - 1), int(m[0]) + 1, r.choice(EDGES)])) if m[0].isdigit() else r.choice(SWAPS[m[0]])
        text = text[:m.start()] + new + text[m.end():]
    return text


def compile_fire(compiler, source, *mode):
    r = subprocess.run([str(compiler), *mode], input=source.encode(), capture_output=True, timeout=120)
    return r.returncode, r.stdout, r.stderr.decode('utf-8', 'replace').strip()


def sources():
    """The bootstrap source as build.sh compiles it, without comments."""
    return ''.join(line for f in sorted((ROOT / 'bootstrap').glob('*.fire'))
                   for line in f.read_text().splitlines(True) if not re.match(r'[ \t]*--', line))


def build(job):
    """Compile the bootstrap source with one replacement and link it."""
    compiler, source, work, name, old, new = job
    if source.count(old) != 1:
        raise SystemExit(f'{name}: expected one {old!r} in bootstrap, found {source.count(old)}')
    code, obj, error = compile_fire(compiler, source.replace(old, new), '--system')
    if code:
        raise SystemExit(f'{name}: {error}')
    path = work / re.sub(r'\W+', '-', name)
    path.with_suffix('.o').write_bytes(obj)
    subprocess.run(['sh', str(ROOT / 'bootstrap/link.sh'), 'compiler', str(path.with_suffix('.o')), str(path)], check=True)
    return path


def compare(job):
    compiler, words, starved, name, source = job
    want, got = compile_fire(words, source, '--check'), compile_fire(compiler, source, '--check')
    if 'inconclusive' in want[2]:
        return name, 'skipped', source  # The reference ran out of time.
    if want != got:
        return name, f'words: {want[0]} {want[2]!r}, this compiler: {got[0]} {got[2]!r}', source
    if starved:
        fallen = compile_fire(starved, source, '--check')
        if want != fallen:
            return name, f'words: {want[0]} {want[2]!r}, starved: {fallen[0]} {fallen[2]!r}', source
    if want[0]:
        return name, 'rejected', source
    # Error IDs may differ between variants, so compare code only without them.
    if 'throw' not in source and compile_fire(words, source) != compile_fire(compiler, source):
        return name, 'objects differ', source
    return name, 'accepted', source


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--compiler', type=Path, default=ROOT / '.fire-build/firec')
    parser.add_argument('--count', type=int, default=600, help='random programs; a sixth as many mutants')
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--jobs', type=int, default=min(4, os.cpu_count() or 1))
    opts = parser.parse_args()
    source = sources()
    failed = []
    with tempfile.TemporaryDirectory(prefix='fire-ints-') as tmp, ThreadPoolExecutor(opts.jobs) as pool:
        variants = [('words', INTS_FIRST, 'let i:=false;'), ('ints', FALLBACK, 'then t else 0;'),
                    ('starved', BUDGET, BUDGET.replace('6000000', '1')), *(f[:3] for f in FAULTS)]
        words, ints, starved, *broken = pool.map(build, [(opts.compiler, source, Path(tmp), *v) for v in variants])

        for (name, *_, false), bad in zip(FAULTS, broken):
            if compile_fire(opts.compiler, false, '--check')[0] == 0:
                failed.append(f'accepts a false program ({name}):\n{false}')
            if compile_fire(bad, false, '--check')[0] != 0:
                failed.append(f'this check cannot see the fault "{name}":\n{false}')
        print(f'{len(FAULTS)} false programs rejected; each planted fault accepts its own', flush=True)

        settled = SETTLED + [(ROOT / 'examples/tools/pure/fdu.fire').read_text()]
        for text in settled:
            for compiler in (opts.compiler, ints):
                code, _, error = compile_fire(compiler, text, '--check')
                if code:
                    failed.append(f'{"integers alone do" if compiler == ints else "compiler does"} not prove ({error}):\n{text[:400]}')
        for text in SETTLED + [NESTED]:
            for label, compiler in (('the fallback does', starved), ('compiler does', opts.compiler)):
                code, out, error = compile_fire(compiler, text, '--check')
                if code:
                    failed.append(f'{label} not prove ({error or out.decode()}):\n{text[:400]}')
        print(f'{len(settled)} true programs settled by integers alone, {len(SETTLED) + 1} by the fallback alone', flush=True)

        jobs = [(opts.compiler, words, starved if i % 4 == 0 else None, f'random-{opts.seed}-{i}', random_program(random.Random(f'random{opts.seed}.{i}'))) for i in range(opts.count)]
        jobs += [(opts.compiler, words, starved, f'mutant-{opts.seed}-{i}', mutant(random.Random(f'mutant{opts.seed}.{i}'))) for i in range(opts.count // 6)]
        seen = {}
        for name, result, text in pool.map(compare, jobs):
            key = result if result in ('accepted', 'rejected', 'skipped') else 'different'
            seen[key] = seen.get(key, 0) + 1
            if key == 'different':
                failed.append(f'{name}: {result}\n{text}')
        print(f'{len(jobs)} random and mutated programs against 64-bit proofs: {seen}', flush=True)
        if min(seen.get('accepted', 0), seen.get('rejected', 0)) < len(jobs) // 10 or seen.get('skipped', 0) > len(jobs) // 20:
            failed.append(f'too few useful programs: {seen}')
    for f in failed[:4]:
        print('FAIL:', f)
    if failed:
        raise SystemExit(f'FAIL: {len(failed)} problems')
    print('PASS: integer proofs agree with 64-bit proofs')


if __name__ == '__main__':
    main()
