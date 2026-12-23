#!/usr/bin/env python3
"""Check Fire's atomics: rejected programs, exact results under contention,
and the instructions each target emits (LSE, LL/SC or LOCK)."""
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'

WORKER = '''def bump(i: u64, c: Atomics) : u64 uses [Atomic]
  requires len(c) = 1
:= atomicAdd(c, 0, 1)
'''

REJECTED = [
    ('worker without the effect',
     'def w(i: u64, c: Atomics) : u64 requires len(c) = 1 := atomicAdd(c, 0, 1)',
     'atomic operations require uses [Atomic]'),
    ('caller without the effect',
     WORKER + 'def h(n: u64) : Buffer := parFor(buffer(1), n, bump)',
     'atomic operations require uses [Atomic]'),
    ('unproved index',
     'def w(i: u64, c: Atomics) : u64 uses [Atomic] := atomicAdd(c, i, 1)',
     'cannot prove atomic index < len(counters)'),
    ('off-by-one index',
     'def w(i: u64, c: Atomics) : u64 uses [Atomic] requires len(c) = 4 := atomicMax(c, 4, i)',
     'cannot prove atomic index < len(counters)'),
    ('plain read of Atomics',
     'def w(i: u64, c: Atomics) : u64 uses [Atomic] requires len(c) = 1 := get(c, 0)',
     'read Atomics with atomicLoad'),
    ('View of Atomics',
     'def f(v: View) : u64 := len(v)\n'
     'def w(i: u64, c: Atomics) : u64 uses [Atomic] := f(borrow(c))',
     'expected a Buffer or View'),
    ('escaping Atomics',
     'def w(c: Atomics) : Atomics := c',
     'a borrowed slice or View cannot escape its scope'),
    ('A theorem about a def with a partial worker',
     'partial def w(i: u64) : u64 := i\n'
     'def f(n: u64) : u64 := parSum(n, w)\ntheorem t(n: u64) : f(n) < 9 := by decide',
     'a theorem, a contract or a package cannot call `f`'),
    ('pure worker',
     'def w(i: u64) : u64 := i\ndef h(n: u64) : Buffer uses [Atomic] := parFor(buffer(1), n, w)',
     'a parallel worker takes (u64, Atomics) for parFor'),
    ('worker with another effect',
     'def w(i: u64, c: Atomics) : u64 uses [Atomic, Console.Write] := printWord(i)\n'
     'def h(n: u64) : Buffer uses [Atomic] := parFor(buffer(1), n, w)',
     'a parallel worker takes (u64, Atomics) for parFor'),
    ('worker requirement on an index',
     'def w(i: u64, c: Atomics) : u64 uses [Atomic] requires i < 10 requires len(c) = 1 := atomicAdd(c, 0, i)\n'
     'def h() : Buffer uses [Atomic] := parFor(buffer(1), 11, w)',
     "cannot prove the worker's requirement for every index"),
    ('worker requirement on the length',
     WORKER + 'def h(n: u64) : Buffer uses [Atomic] := parFor(buffer(2), n, bump)',
     "cannot prove the worker's requirement for every index"),
    ('atomic in a contract',
     'def w(i: u64, c: Atomics) : u64 uses [Atomic] requires len(c) = 1 requires atomicLoad(c, 0) = 0 := i',
     'atomic operations cannot appear in contracts or theorems'),
    ('Buffer passed as Atomics',
     WORKER + 'def h(b: Buffer) : u64 uses [Atomic] := bump(0, b)',
     'expected Atomics; only parFor lends one'),
    ('View used as Atomics',
     'def w(v: View) : u64 uses [Atomic] := atomicAdd(v, 0, 1)',
     'expected a named Atomics value'),
    ('owner used after parFor',
     WORKER + 'def h(n: u64) : u64 uses [Atomic] :=\n'
     '  let b := buffer(1);\n  let c := parFor(b, n, bump);\n  len(b)',
     'use of moved Buffer'),
    ('two loads are not one value',
     'def w(i: u64, c: Atomics) : u64 uses [Atomic] requires len(c) = 1 := atomicLoad(c, 0) - atomicLoad(c, 0)',
     'cannot prove subtraction stays nonnegative'),
    ('joined words are unknown',
     WORKER + 'def h(n: u64) : u64 uses [Atomic] ensures result = 0 :=\n'
     '  let b := parFor(buffer(1), n, bump);\n  if 0 < len(b) then get(b, 0) else 0',
     'postcondition'),
    ('theorem over atomics',
     WORKER + 'def h(n: u64) : Buffer uses [Atomic] := parFor(buffer(1), n, bump)\n'
     'def first(n: u64) : u64 uses [Atomic] := let b := h(n); if 0 < len(b) then get(b, 0) else 0\n'
     'theorem t() : first(4) = 4 := by decide',
     'a contract or theorem cannot use a service'),
]

# Eight workers and one word maximize contention: any lost update shows.
STRESS = '''def bump(i: u64, c: Atomics) : u64 uses [Atomic]
  requires len(c) = 1
:= atomicAdd(c, 0, 1)

def spread(i: u64, c: Atomics) : u64 uses [Atomic]
  requires i < 16_777_216
  requires len(c) = 2
:= let low := atomicMin(c, 0, i * 7919 % 1_000_003 + 1);
   atomicMax(c, 1, i * 7919 % 1_000_003 + 1)

-- Exactly one index can move each slot from zero; count the winners.
def race(i: u64, c: Atomics) : u64 uses [Atomic]
  requires i < 16_777_216
  requires len(c) = 2
:= if atomicCas(c, 0, 0, i + 1) = 0 then atomicAdd(c, 1, 1) else atomicLoad(c, 1)

-- Exercise len(c) inside a frame-free atomic worker.
def bumpLen(i: u64, c: Atomics) : u64 uses [Atomic]
  requires len(c) = 4
:= atomicAdd(c, i % len(c), 1)

-- Exercise atomicCas whose expected value is a parameter (x0 != scratch).
def casParam(i: u64, c: Atomics) : u64 uses [Atomic]
  requires i < 16_777_216
  requires len(c) = 16
:= atomicCas(c, i % len(c), i, i + 1)

-- Exercise atomicStore, atomicSwap, atomicSub, atomicAnd, atomicOr, atomicXor under contention.
def storeSlot(i: u64, c: Atomics) : u64 uses [Atomic]
  requires len(c) = 1
:= atomicStore(c, 0, 777)

def swapStep(i: u64, c: Atomics) : u64 uses [Atomic]
  requires i < 16_777_216
  requires len(c) = 2
:= let prev := atomicSwap(c, 0, i + 1);
   atomicAdd(c, 1, prev)

def subStep(i: u64, c: Atomics) : u64 uses [Atomic]
  requires len(c) = 1
:= atomicSub(c, 0, 1)

def bitStep(i: u64, c: Atomics) : u64 uses [Atomic]
  requires len(c) = 3
:= let mask := if i % 4 = 0 then 65534 else if i % 4 = 1 then 65533 else if i % 4 = 2 then 65531 else 65527;
   let a := atomicAnd(c, 0, mask);
   let bit := if i % 4 = 0 then 1 else if i % 4 = 1 then 2 else if i % 4 = 2 then 4 else 8;
   let b := atomicOr(c, 1, bit);
   atomicXor(c, 2, 42330)

def total(n: u64) : u64 uses [Atomic] :=
  let b := parFor(buffer(1), n, bump);
  if 0 < len(b) then get(b, 0) else 0

def extreme(n: u64, which: u64) : u64 uses [Atomic]
  requires n <= 16_777_216
:= let b := parFor(set(buffer(2), 0, 18446744073709551615), n, spread);
   if which < len(b) then get(b, which) else 0

def winners(n: u64) : u64 uses [Atomic]
  requires n <= 16_777_216
:= let b := parFor(buffer(2), n, race);
  if 1 < len(b) then get(b, 1) else 0

def buckets(n: u64, slot: u64) : u64 uses [Atomic] :=
  let b := parFor(buffer(4), n, bumpLen);
  if slot < len(b) then get(b, slot) else 0

def paramClaim(n: u64, slot: u64) : u64 uses [Atomic]
  requires n <= 16_777_216
:= let b := parFor(buffer(16), n, casParam);
   if slot < len(b) then get(b, slot) else 0

def storeCheck(n: u64) : u64 uses [Atomic] :=
  let b := parFor(buffer(1), n, storeSlot);
  if 0 < len(b) then get(b, 0) else 0

def swapCheck(n: u64) : u64 uses [Atomic]
  requires n <= 16_777_216
:= let b := parFor(buffer(2), n, swapStep);
   if 1 < len(b) && get(b, 0) <= 1_000_000_000_000 && get(b, 1) <= 1_000_000_000_000 then get(b, 0) + get(b, 1) else 0

def subCheck(n: u64) : u64 uses [Atomic]
  requires n <= 10_000_000
:= let b := parFor(set(buffer(1), 0, 10_000_000), n, subStep);
   if 0 < len(b) then get(b, 0) else 0

def bitCheck(n: u64, slot: u64) : u64 uses [Atomic] :=
  let b := parFor(set(buffer(3), 0, 65535), n, bitStep);
  if slot < len(b) then get(b, slot) else 0

#eval total(8_000_000)
#eval total(0)
#eval extreme(1_000_000, 0)
#eval extreme(1_000_000, 1)
#eval winners(4_000_000)
#eval buckets(4_000_000, 3)
#eval paramClaim(1_600_000, 0)
#eval paramClaim(1_600_000, 1)
#eval storeCheck(100_000)
#eval swapCheck(100_000)
#eval subCheck(1_000_000)
#eval bitCheck(100_001, 0)
#eval bitCheck(100_001, 1)
#eval bitCheck(100_001, 2)
'''


# Workers and callers with loops of their own.
LOOPS = '''
partial def spread(i: u64, c: Atomics) : u64 uses [Atomic]
  requires len(c) = 16
:= bins(0, i, c)
partial def bins(j: u64, i: u64, c: Atomics) : u64 uses [Atomic]
  requires len(c) = 16
:= if j >= 40 then 0 else
  let q := atomicAdd(c, Bit.add(i, j) % 16, 1);
  bins(j + 1, i, c)
partial def squares(i: u64, c: Atomics) : u64 uses [Atomic]
  requires i < len(c)
:= atomicStore(c, i, sumTo(0, 1000 + i % 7, 0))
partial def sumTo(i: u64, n: u64, s: u64) : u64 :=
  if i >= n then s else sumTo(i + 1, n, Bit.add(s, Bit.mul(i, i)))
partial def fill(b: Buffer, i: u64) : Buffer
  ensures len(result) = len(b)
:= if i >= len(b) then b else fill(set(b, i, Bit.mul(i, 3) % 100), i + 1)
partial def total(v: View, i: u64, s: u64) : u64 :=
  if i >= len(v) then s else total(v, i + 1, Bit.add(s, get(v, i)))
partial def run(which: u64) : u64 uses [Atomic] :=
  let b := if which = 0 then parFor(buffer(16), 5000, spread) else
           if which = 1 then parFor(buffer(2000), 2000, squares) else fill(buffer(50), 0);
  total(borrow(b), 0, 0)
#eval run(0)
#eval run(1)
#eval run(2)
'''


def expected_loops():
    return ['run(0) = 200000', f'run(1) = {sum(j * j for i in range(2000) for j in range(1000 + i % 7))}',
            f'run(2) = {sum(i * 3 % 100 for i in range(50))}']


def expected_stress():
    values = [i * 7919 % 1_000_003 + 1 for i in range(1_000_000)]
    return [
        'total(8_000_000) = 8000000',
        'total(0) = 0',
        f'extreme(1_000_000, 0) = {min(values)}',
        f'extreme(1_000_000, 1) = {max(values)}',
        'winners(4_000_000) = 1',
        'buckets(4_000_000, 3) = 1000000',
        'paramClaim(1_600_000, 0) = 1',
        'paramClaim(1_600_000, 1) = 0',
        'storeCheck(100_000) = 777',
        f'swapCheck(100_000) = {100_000 * 100_001 // 2}',
        'subCheck(1_000_000) = 9000000',
        'bitCheck(100_001, 0) = 65520',
        'bitCheck(100_001, 1) = 15',
        'bitCheck(100_001, 2) = 42330',
    ]


def compile_program(src, *flags):
    return subprocess.run([str(FIREC), *flags], input=src.encode(), capture_output=True)


def check_rejections():
    for name, src, message in REJECTED:
        result = compile_program(src + '\n')
        err = result.stderr.decode()
        if result.returncode == 0:
            raise AssertionError(f'{name}: compiled, expected {message!r}')
        if message not in err:
            raise AssertionError(f'{name}: expected {message!r}, got {err.strip()!r}')
    lib = compile_program('def main(c: Atomics) : u64 := len(c)\n', '--lib', 'fire_atomics')
    if lib.returncode == 0 or 'library parameters must be' not in lib.stderr.decode():
        raise AssertionError('an Atomics library parameter was accepted')


def build(work, name, src):
    path = work / f'{name}.fire'
    path.write_text(src)
    exe = work / name
    result = subprocess.run([str(ROOT / 'firec'), 'build', str(path), '-o', str(exe)], capture_output=True, text=True)
    if result.returncode != 0:
        raise AssertionError(f'{name} failed to build: {result.stderr.strip()}')
    return exe


def disassembly(obj, x86=False):
    flags = ['-d']
    if x86:
        flags += ['-M', 'intel'] if platform.system() == 'Linux' else ['--x86-asm-syntax=intel']
    return subprocess.check_output(['objdump', *flags, str(obj)], text=True)


def check_native(work):
    example = build(work, 'example', (ROOT / 'examples/atomics.fire').read_text())
    lines = subprocess.check_output([str(example)], text=True).splitlines()
    assert lines == ['binCount(1_600_000, 3) = 100000', 'highest(1_000_000) = 65535',
                     'claimed(1_000_000, 63) = true'], lines
    stress = build(work, 'stress', STRESS)
    want = expected_stress()
    for _ in range(5):
        got = subprocess.check_output([str(stress)], text=True).splitlines()
        assert got == want, (got, want)
    loops = subprocess.check_output([str(build(work, 'loops', LOOPS))], text=True).splitlines()
    assert loops == expected_loops(), loops
    if platform.machine() == 'arm64' and platform.system() == 'Darwin':
        text = disassembly(stress)
        for ins in ('ldaddal', 'ldumaxal', 'lduminal', 'casal', 'ldar',
                    'stlr', 'swpal', 'ldclral', 'ldsetal', 'ldeoral'):
            assert re.search(rf'\b{ins}\b', text), f'missing {ins}'
        assert re.search(r'_?fire_heap_for_range\b', text), 'missing fire_heap_for_range'
        assert re.search(r'\bldaddal\s+x\d+,\s*xzr,', text), 'expected Rt=xzr on pure single-op RMW'
        assert re.search(r'\bldaddal\s+x\d+,\s*x(?:[0-9]|1[0-7]|2[0-9]|30)\b,', text), \
            'expected real return register when value is read'
        assert 'ldaxr' not in text and 'stlxr' not in text
        # Verify atomic workers compile frame-free (no stack prologue before ret).
        for chunk in re.split(r'\n[^\n]*\bret\b[^\n]*', text):
            if re.search(r'\b(ldaddal|ldumaxal|lduminal|casal|swpal|ldclral|ldsetal|ldeoral)\b', chunk):
                assert not re.search(r'\bstp\s+x29,\s*x30\b', chunk), f'atomic worker spilled frame:\n{chunk}'
    elif platform.system() == 'Linux':
        if platform.machine() in ('x86_64', 'amd64'):
            text = disassembly(stress, True)
            assert len(re.findall(r'\block\b', text)) >= 8, 'linux-x64: expected LOCK prefixes'
            assert 'xchg' in text, 'linux-x64: expected xchg for atomicStore/atomicSwap'
            assert 'cmova' in text and 'cmovb' in text, 'linux-x64: expected max and min loops'
        elif platform.machine() in ('aarch64', 'arm64'):
            text = disassembly(stress)
            for ins in ('ldaxr', 'stlxr', 'clrex', 'ldar', 'stlr'):
                assert re.search(rf'\b{ins}\b', text), f'linux-arm64: missing {ins}'
            assert re.search(r'\bfire_heap_for_range\b', text), 'linux-arm64: missing fire_heap_for_range'
            assert not re.search(r'\b(ldaddal|ldumaxal|lduminal|casal|swpal|ldclral|ldsetal|ldeoral)\b', text), \
                'linux-arm64: unexpected LSE'


def check_cross(work):
    """Every target compiles; ARM64 outside macOS uses exclusive pairs."""
    host_linux_target = ('linux-x64' if platform.machine() in ('x86_64', 'amd64')
                         else 'linux-arm64' if platform.machine() in ('aarch64', 'arm64') else None)
    for target in ('linux-arm64', 'windows-arm64', 'linux-x64', 'windows-x64', 'macos-x64'):
        result = compile_program(STRESS, f'--{target}')
        if result.returncode != 0:
            raise AssertionError(f'{target}: {result.stderr.decode()}')
        obj = work / f'stress-{target}.o'
        obj.write_bytes(result.stdout)
        if platform.system() == 'Linux' and target != host_linux_target:
            continue
        if platform.system() not in ('Darwin', 'Linux'):
            continue
        text = disassembly(obj, 'x64' in target)
        if 'arm64' in target:
            for ins in ('ldaxr', 'stlxr', 'clrex', 'ldar', 'stlr'):
                assert re.search(rf'\b{ins}\b', text), f'{target}: missing {ins}'
            assert not re.search(r'\b(ldaddal|ldumaxal|lduminal|casal|swpal|ldclral|ldsetal|ldeoral)\b', text), \
                f'{target}: uses LSE'
        else:
            assert len(re.findall(r'\block\b', text)) >= 8, f'{target}: expected LOCK prefixes'
            assert 'xchg' in text, f'{target}: expected xchg for atomicStore/atomicSwap'
            assert 'cmova' in text and 'cmovb' in text, f'{target}: expected the max and min loops'


def check_rosetta(work):
    if not (platform.system() == 'Darwin' and platform.machine() == 'arm64'):
        return False
    if subprocess.run(['arch', '-x86_64', '/usr/bin/true'], capture_output=True).returncode != 0:
        return False
    exe = work / 'stress-x64'
    subprocess.run(['clang', '-arch', 'x86_64', '-O2', '-pthread', str(ROOT / 'runtime/heap.c'),
                    str(work / 'stress-macos-x64.o'), '-o', str(exe)], check=True)
    got = subprocess.check_output(['arch', '-x86_64', str(exe)], text=True).splitlines()
    assert got == expected_stress(), got
    return True


def main():
    check_rejections()
    with tempfile.TemporaryDirectory(prefix='fire-atomics-') as td:
        work = Path(td)
        check_native(work)
        check_cross(work)
        rosetta = check_rosetta(work)
    print('PASS: atomics rejections, exact results under contention, per-target instructions'
          + (', x86-64 under Rosetta' if rosetta else ''))


if __name__ == '__main__':
    sys.exit(main())
