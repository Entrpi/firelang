"""Exercise optimized and fallback Fire threshold trees through native #eval."""
import argparse
from bisect import bisect_right
import json
from pathlib import Path
import platform
import random
import struct
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAX = (1 << 64) - 1
DECIMAL = [10**i for i in range(1, 20)]
CLZ_X9_X0 = struct.pack('<I', 0xdac01009)


def tree(cuts, results=None, *, deep=False, rng=None):
    values = list(range(len(cuts) + 1)) if results is None else results

    def make(i, j):
        if i == j:
            return str(values[i])
        mid = i if deep else (i + j) // 2
        k = cuts[mid]
        low, high = make(i, mid), make(mid+1, j)
        test = f'x < {k}'
        if rng:
            if rng.randrange(2):
                low, high = high, low
                test = rng.choice([f'x >= {k}', f'{k} <= x', f'x > {k-1}', f'{k-1} < x'])
            else:
                test = rng.choice([test, f'{k} > x', f'x <= {k-1}', f'{k-1} >= x'])
        return f'(if {test} then {low} else {high})'

    return f'def bucket(x: u64) : u64 := {make(0, len(cuts))}\n'


def programs():
    # Changing the length of the preceding helper exercises every alignment: no literal is an immediate of ORR.
    for i, literal in enumerate((1, 0x20001, 0x300020001, 0x4000300020001)):
        prefix = f'def prefix(u: u64) : u64 := {literal}\n'
        yield f'decimal-{i}', prefix+tree(DECIMAL), DECIMAL, None, True
    boundaries = [1 << i for i in range(64)]
    constants = [MAX-i**2 for i in range(65)]
    yield 'constant-buckets', tree(boundaries, constants), boundaries, constants, True
    uneven = [(1 << i) + (1 << (i-1)) for i in range(1, 63)] + [MAX]
    large = [MAX-len(uneven)+i for i in range(len(uneven)+1)]
    yield 'high-output', tree(uneven, large), uneven, large, True
    # Distinguish ineligible shapes from a valid pattern with new inputs.
    for name, cuts in [('small', DECIMAL[:10]), ('double', [9] + DECIMAL)]:
        yield name, tree(cuts), cuts, None, False
    for name, replacement in [('jump', 2), ('decrease', 0)]:
        values = list(range(20))
        values[1] = replacement
        yield name, tree(DECIMAL, values), DECIMAL, values, False
    wrapped = [MAX] + list(range(19))
    yield 'wrapped', tree(DECIMAL, wrapped), DECIMAL, wrapped, False
    yield 'depth', tree(DECIMAL, deep=True), DECIMAL, None, False
    source = tree(DECIMAL)
    yield 'comparison', source.replace('x < 10 then', 'x <= 9 then'), DECIMAL, None, True
    mixed = random.Random(947)
    for i in range(4):
        cuts = [mixed.randrange(1 << bit, 1 << (bit+1)) for bit in range(63)] + [MAX]
        yield f'mixed-{i}', tree(cuts, rng=mixed), cuts, None, True
    for name, test in [('all', f'x <= {MAX}'), ('none', '0 > x')]:
        # An otherwise eligible subtree makes a bad split observable even
        # when the compiler requires a minimum of sixteen leaves.
        body = source.split(':= ', 1)[1].strip()
        yes, no = (body, '99') if name == 'all' else ('99', body)
        guarded = f'def bucket(x: u64) : u64 := if {test} then {yes} else {no}\n'
        yield name, guarded, DECIMAL, None, False
    yield 'expression', source.replace('then 0 else', 'then (x - x) else'), DECIMAL, None, False


def compile_source(compiler, source):
    return sp.check_output([compiler], input=source.encode(), timeout=30)


def check(compiler=ROOT/'.fire-build/firec', baseline=None):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise RuntimeError('Native threshold tests require Apple silicon macOS')
    rng = random.Random(312)
    optimized, fallback, offsets = [], [], set()
    total = 0
    with tempfile.TemporaryDirectory(prefix='fire-threshold-') as scratch:
        directory = Path(scratch)
        for name, definition, cuts, values, expected in programs():
            points = cuts + [1 << i for i in range(65)]
            cases = {v + delta for v in points for delta in (-1, 0, 1) if 0 <= v + delta <= MAX}
            cases.update(rng.getrandbits(64) for _ in range(64))
            inputs = sorted(cases)
            source = definition + ''.join(f'#eval bucket({x})\n' for x in inputs)
            obj = compile_source(compiler, source)
            # Allow room for the optional console writer and small prefix.
            _, base = struct.unpack_from('<QI', obj, 144)
            start = obj[base:base+512].find(CLZ_X9_X0)
            if (start >= 0) != expected:
                raise AssertionError(f'{name}: wrong lowering')
            if expected:
                offsets.add(start % 16)
                optimized.append(name)
            else:
                fallback.append(name)
                if baseline is not None and obj != compile_source(baseline, source):
                    raise AssertionError(f'{name}: nonmatching compiler output changed')
            path, exe = directory/'case.o', directory/'case'
            path.write_bytes(obj)
            sp.run(['xcrun', 'clang', path, '-o', exe], check=True, timeout=20)
            rows = sp.check_output([exe], text=True, timeout=5).splitlines()
            if len(rows) != len(inputs):
                raise AssertionError(f'{name}: unexpected line count')
            for x, row in zip(inputs, rows):
                index = bisect_right(cuts, x)
                want = index if values is None else values[index]
                if row != f'bucket({x}) = {want}':
                    raise AssertionError(f'{name}: {row}, expected {want}')
            total += len(inputs)
    if offsets != {0, 4, 8, 12}:
        raise AssertionError('Expected all four instruction alignments')
    return dict(optimized=optimized, fallback=fallback, cases=total,
                fallback_objects_checked=len(fallback) if baseline is not None else 0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', type=Path, default=ROOT/'.fire-build/firec')
    parser.add_argument('--baseline', type=Path)
    opts = parser.parse_args()
    print(json.dumps(check(opts.compiler, opts.baseline), indent=2))
