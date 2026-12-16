"""Exercise the checked integer square-root rewrite and its fallback on macOS ARM64."""
import argparse
import ctypes as ct
import json
import math
from pathlib import Path
import platform
import random
import struct
import subprocess
import tempfile

from upstream_int.run import FIREC, HERE, export_fire

MAX = (1 << 64) - 1


def uses_root(obj):
    length, off = struct.unpack_from('<QI', obj, 144)
    words = struct.iter_unpack('<I', obj[off:off+length])
    return any(word == 0x1e61c000 for word, in words)


def variants(source):
    yield 'original', source, True
    yield 'renamed', source.replace('refine', 'advance').replace('isqrt', 'root'), True
    yield 'exchanged average', source.replace('q + y', 'y + q'), True
    yield 'inclusive base', source.replace('x < 2 then', 'x <= 1 then'), True
    yield 'mirrored guards', (source.replace('q >= y', 'y <= q')
                              .replace('half > 0 then half else 1', 'half < 1 then 1 else half')
                              .replace('x < 4 then 2 else 4', '3 < x then 4 else 2')
                              .replace('x < 2 then', '1 >= x then')), True
    yield 'looser upper bound', source.replace('then 2 else 4', 'then 3 else 4'), True
    for name, old, new in [
        ('base case', 'x < 2 then x', 'x < 3 then x'),
        ('too small seed', 'then 2 else 4', 'then 1 else 4'),
        ('reversed bounds', 'x < 4 then 2', 'x >= 4 then 2'),
        ('wrapped bound', 'x < 4 then 2', f'x <= {MAX} then 2'),
        ('wrong operand', 'q + y', 'y + y'),
        ('short interval', 'x < 4 then 2', 'x < 7 then 2'),
        ('helper predicate', 'q >= y', 'q > y'),
        ('other exit', 'then y else', 'then q else'),
        ('different average', '(q + y) / 2', '(q + y) / 3'),
        ('clamp', 'half > 0', 'half > 2'),
        ('recursive argument', 'next, x / next', 'next, x / y'),
        ('different dividend', 'next, x / next', 'next, y / next'),
        ('initial quotient', 'y, x / y', 'y, y / y'),
        ('initial argument', 'refine(x, y, x / y)', 'refine(y, y, x / y)'),
    ]:
        if source.count(old) != 1:
            raise ValueError(f'Update test fixture for {name}')
        yield name, source.replace(old, new), False


def cases():
    # Small exact roots, both ends of the u64 domain and near rounding boundaries.
    yield from range(1 << 16)
    yield from range(MAX - 4095, MAX + 1)
    rng = random.Random(0x5A17)
    for bit in range(1, 33):
        for root in ((1 << bit)-1, 1 << bit, (1 << bit)+1):
            for delta in (-2,-1,0,1,2):
                if 0 <= root*root+delta <= MAX:
                    yield root*root+delta
    for _ in range(50000):
        k = rng.getrandbits(32)
        yield rng.getrandbits(64)
        yield max(0,k*k-1)
        yield k*k
        yield k*k+1
        yield k*k+k
        yield k*k+k+1


def check(baseline=None):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise RuntimeError('requires macOS on Apple silicon')
    src = HERE / 'isqrt.fire'
    matched, skipped = [], []
    for name, text, enable in variants(src.read_text()):
        def compile_obj(*flags, compiler=FIREC):
            return subprocess.check_output([compiler,*flags], input=text.encode(),timeout=30)
        obj = compile_obj()
        if uses_root(obj) != enable:
            raise AssertionError(f'{name} unexpected optimization decision')
        if not enable and baseline and obj != compile_obj(compiler=baseline):
            raise AssertionError(f'{name} fallback changed')
        (matched if enable else skipped).append(name)
    if uses_root(subprocess.check_output([FIREC,'--reference'],input=src.read_bytes())):
        raise AssertionError('reference compiler must preserve the loop')

    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp)/'root.o'
        lib = obj.with_suffix('.dylib')
        export_fire(src,'fsqt',1,obj)
        subprocess.run(['xcrun','clang','-dynamiclib',obj,'-o',lib],check=True)
        kernel = ct.CDLL(str(lib)).fsqt
        kernel.argtypes = [ct.c_uint64]
        kernel.restype = ct.c_uint64
        for count, x in enumerate(cases(),1):
            got = kernel(x)
            if got != math.isqrt(x):
                raise AssertionError(f'floor sqrt({x}) returned {got}')
    return dict(samples=count, matched=matched, fallback=skipped,
                unchanged_objects=len(skipped) if baseline else 0, reference_preserved=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.baseline),indent=2))
