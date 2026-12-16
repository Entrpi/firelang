"""Check Fire's paired ARM64 grid lowering, including the raw sweep ABI.

Run python3 -B bench/check_grid_emitter.py [--compiler PATH] [--baseline PATH].
An optional pre-optimization compiler checks byte-for-byte fallback stability.
"""
import argparse
import ctypes as ct
import json
from pathlib import Path
import platform
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
COMPILER = ROOT / '.fire-build/firec'
MAX_WIDTH = 750
WORD = ct.POINTER(ct.c_uint16)
BYTE = ct.POINTER(ct.c_uint8)
SWEEP = ct.CFUNCTYPE(None, WORD, WORD, WORD, WORD, BYTE, BYTE, ct.c_uint64)
RENAMED = """@grid def independent(a:u64,b:u64,c:u64,h:u64,j:u64) : u64
  requires a <= 1498 && b <= 1499 && c <= 1499
:= a + (if h != j && b >= a && c >= a then 1 else 0)
"""


def cases():
    matrix = (ROOT / 'bench/grid.fire').read_bytes()
    yield 'matrix', matrix, True
    yield 'swapped_matrix', matrix.replace(b'columns[c - 1] != rows[r - 1]',
                                           b'rows[r - 1] != columns[c - 1]'), True
    yield 'renamed', RENAMED.encode(), True
    yield 'mirrored', (RENAMED.replace('h != j', 'j != h').replace('b >= a', 'a <= b')
                       .replace('c >= a', 'a <= c')).encode(), True
    for name, before, after in [
        ('equal_bytes', 'h != j', 'h = j'),
        ('strict_above', 'b >= a', 'b > a'),
        ('reverse_left', 'c >= a', 'a >= c'),
        ('mixed_width', 'h != j', 'h != c'),
        ('same_operand', 'b >= a', 'a >= a'),
        ('different_addend', 'a +', 'b +'),
        ('other_addend', 'a +', 'c +'),
        ('repeated_above', 'c >= a', 'b >= a'),
    ]:
        yield name, RENAMED.replace(before, after).encode(), False


def inputs():
    # Cover all eight truth masks in different positions across paired blocks.
    # This calls the sweep directly. High bytes exercise byte equality even
    # though the public pair scheduler accepts only ASCII strings.
    for i in range(MAX_WIDTH):
        mask = (i + i // 16) % 8
        d = 1 + 97 * i % 1497
        u = d + (i // 8 % 2 if mask & 2 else -1)
        l = d + (i // 32 % 2 if mask & 4 else -1)
        x = i * 139 % 256
        y = x ^ (128 if mask & 1 else 0)
        yield d, u, l, x, y


def run_widths(name, scalar, vector, paired):
    rows = list(inputs())
    buffers, args = [], []
    for k, values in enumerate(zip(*rows)):
        elem = ct.c_uint16 if k < 3 else ct.c_uint8
        # Different misalignments for every stream, with padding on both sides.
        offset = 1 + k
        buf = (elem * (MAX_WIDTH + 32))()
        buf[offset:offset + MAX_WIDTH] = values
        buffers.append(buf)
        args.append(ct.cast(ct.byref(buf, offset * ct.sizeof(elem)), ct.POINTER(elem)))
    saved = [bytes(buf) for buf in buffers]
    expected = (ct.c_uint16 * MAX_WIDTH)()
    scalar(expected, *args, MAX_WIDTH)
    edit = [d + int(x != y and u >= d and l >= d) for d, u, l, x, y in rows]
    if (expected[:] == edit) != paired:
        raise AssertionError(f'{name}: scalar result does not distinguish the intended case')

    out = (ct.c_uint16 * (MAX_WIDTH + 48))()
    prefix = 34
    dst = ct.cast(ct.byref(out, prefix), WORD)
    reference = bytes(expected)
    guard = b'\xa5' * ct.sizeof(out)
    for width in range(MAX_WIDTH + 1):
        want = guard[:prefix] + reference[:2 * width] + guard[prefix + 2 * width:]
        for path, sweep in [('scalar', scalar), ('vector', vector)]:
            ct.memset(out, 0xa5, ct.sizeof(out))
            sweep(dst, *args, width)
            if bytes(out) != want:
                raise AssertionError(f'{name} {path} width {width}: result or destination sentinel mismatch')
    if [bytes(buf) for buf in buffers] != saved:
        raise AssertionError(f'{name}: modified input')


def compile_grid(compiler, source):
    return subprocess.check_output([str(Path(compiler).resolve()), '--grid'], input=source, timeout=30)


def check(compiler=COMPILER, baseline=None):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise RuntimeError('native grid emitter checks require Apple silicon macOS')
    matched, fallback = [], []
    with tempfile.TemporaryDirectory(prefix='fire-grid-emitter-') as directory:
        for name, source, paired in cases():
            obj = Path(directory) / f'{name}.o'
            dylib = obj.with_suffix('.dylib')
            obj.write_bytes(compile_grid(compiler, source))
            if not paired and baseline is not None and obj.read_bytes() != compile_grid(baseline, source):
                raise AssertionError(f'{name}: fallback object changed')
            asm = subprocess.check_output(['otool', '-tvV', str(obj)], text=True)
            # Only inspect the sweeps, excluding the descriptor and shader bytes.
            if ('cmeq.16b' in asm.split('_fire_grid_descriptor:')[0]) != paired:
                raise AssertionError(f'{name}: unexpected selection of the paired byte comparison')
            subprocess.run(['xcrun', 'clang', '-dynamiclib', obj, '-o', dylib], check=True)
            lib = ct.CDLL(str(dylib))
            descriptor = (ct.c_void_p * 3)()
            lib.fire_grid_descriptor.argtypes = [ct.POINTER(ct.c_void_p)]
            lib.fire_grid_descriptor.restype = None
            lib.fire_grid_descriptor(descriptor)
            if not all(descriptor):
                raise AssertionError(f'{name}: missing descriptor entry')
            run_widths(name, SWEEP(descriptor[0]), SWEEP(descriptor[1]), paired)
            (matched if paired else fallback).append(name)
    return dict(matched=matched, fallback=fallback, widths_per_case=MAX_WIDTH + 1,
                sweep_calls=2 * (len(matched) + len(fallback)) * (MAX_WIDTH + 1),
                baseline_objects_checked=len(fallback) if baseline is not None else 0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', type=Path, default=COMPILER)
    parser.add_argument('--baseline', type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.compiler, args.baseline), indent=2))
