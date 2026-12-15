"""Native Levenshtein comparison on Ben Dicken's current and legacy inputs."""
import argparse
from collections import namedtuple
import ctypes as ct
import hashlib
from pathlib import Path
import platform
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / '.fire-build'
REV = '48fce55eef1aab3d88cbc969ae0824d6fca31fcc'
BASE = f'https://raw.githubusercontent.com/bddicken/languages/{REV}/levenshtein'
INPUTS = {
    'current': ('levenshtein-words.txt', 72, 'd56994d755a1c7f7e89a6a35994c58b448ea664e822fb8c81b30d7a7a34967cb'),
    'legacy': ('input.txt', 88, '41052e433aec67a35420b3d2ad6d68a84d7527f3c3cd8426cc7fed9cb14efbeb'),
}


def corpus(case):
    name, count, digest = INPUTS[case]
    path = BUILD / 'levenshtein' / name
    if path.exists():
        raw = path.read_bytes()
    else:
        raw = subprocess.check_output(['curl', '-q', '-fsS', '--max-time', '30',
                                       '--max-filesize', '32768', f'{BASE}/{name}'])
    if hashlib.sha256(raw).hexdigest() != digest:
        raise SystemExit(f'Unexpected checksum for {name}; refusing benchmark input')
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(raw)
    words = raw.splitlines() if case == 'current' else raw.split()
    if len(words) != count or any(not w.isascii() or not 0 < len(w) <= 750 for w in words):
        raise SystemExit(f'Invalid word list: {name}')
    return words


class Word(ct.Structure):
    _fields_ = [('data', ct.c_char_p), ('length', ct.c_size_t)]


free = ct.CDLL(None).free
free.argtypes = [ct.c_void_p]
free.restype = None


def _link(obj):
    sdk = subprocess.check_output(['xcrun', '--sdk', 'macosx', '--show-sdk-path'], text=True).strip()
    version = subprocess.check_output(['xcrun', '--sdk', 'macosx', '--show-sdk-version'], text=True).strip()
    dylib = obj.with_suffix('.dylib')
    subprocess.run(['/usr/bin/ld', '-dylib', '-arch', 'arm64', '-platform_version',
                    'macos', platform.mac_ver()[0], version, '-syslibroot', sdk,
                    obj, '-lSystem', '-o', dylib], check=True)
    return ct.CDLL(str(dylib))


def _kernel(lib, symbol):
    fn = lib[symbol]
    fn._library = lib
    fn.argtypes = [ct.POINTER(Word), ct.c_size_t, ct.c_size_t]
    fn.restype = ct.POINTER(ct.c_uint64)
    return fn


def build_fire(tmp, compiler, kernel='levenshtein', scalar=False):
    flag = '--system-scalar' if scalar else '--system'
    fire = tmp / f'{kernel}{flag}.o'
    src = (ROOT / f'bench/{kernel}.fire').read_bytes() + b'\n' + (ROOT / 'bench/pairs.fire').read_bytes()
    with fire.open('wb') as obj:
        subprocess.run([compiler, flag], input=src, stdout=obj, check=True)
    return _kernel(_link(fire), 'main')


def build_grid(tmp, metal, compiler=None):
    # This descriptor exports exactly the sweeps/shader used by .pairs.map.
    # --grid does not enter the compiler's system dialect.
    obj = tmp / 'grid.o'
    dylib = tmp / 'grid.dylib'
    with (ROOT / 'bench/grid.fire').open('rb') as src, obj.open('wb') as output:
        subprocess.run([compiler or BUILD / 'firec', '--grid'], stdin=src, stdout=output, check=True)
    options = (['-fobjc-arc', '-framework', 'Foundation', '-framework', 'Metal',
                ROOT / 'runtime/metal.m', ROOT / 'bench/levenshtein.m']
               if metal else ['-DFIRE_GRID_CPU_ONLY'])
    subprocess.run(['xcrun', 'clang', '-O3', '-dynamiclib', *options,
                    ROOT / 'runtime/distances.c', obj, '-o', dylib], check=True)
    lib = ct.CDLL(str(dylib))
    desc = (ct.c_void_p * 3)()
    lib.fire_grid_descriptor.argtypes = [ct.POINTER(ct.c_void_p)]
    lib.fire_grid_descriptor.restype = None
    lib.fire_grid_descriptor(desc)
    if not all(desc):
        raise SystemExit('Missing checked grid backend')
    if metal:
        lib.fire_metal_init.argtypes = [ct.c_void_p]
        lib.fire_metal_init.restype = ct.c_int
        if not lib.fire_metal_init(desc[2]):
            raise SystemExit('Metal initialization failed; omit --metal for CPU-only results')
    lib.fire_grid_run.argtypes = [ct.POINTER(Word), ct.c_uint64, ct.c_uint64, ct.c_void_p]
    lib.fire_grid_run.restype = ct.POINTER(ct.c_uint64)
    def kernel(sweep):
        return lambda words, count, ordered: lib.fire_grid_run(words, count, ordered, sweep)
    return kernel(desc[0]), kernel(desc[1]), kernel(None)


def build(tmp, tuned=False, blocked=False, neon=False, metal=False):
    scalar, vector, gpu = build_grid(tmp, metal)
    zig = tmp / 'zig.o'
    subprocess.run(['zig', 'build-obj', ROOT / 'bench/levenshtein.zig', '-O', 'fast',
                    '-target', 'native', '-mcpu', 'native', '-fno-lto', '-lc',
                    '-femit-bin=' + str(zig)], check=True)
    z = _link(zig)
    funcs = {'Fire scalar': scalar, 'Zig u64': _kernel(z, 'distances'), 'Zig u32': _kernel(z, 'distances32')}
    if tuned:
        funcs.update({'Tuned Zig u64': _kernel(z, 'tuned'), 'Tuned Zig u32': _kernel(z, 'tuned32')})
    if blocked:
        for rows in (3, 4):
            funcs[f'Zig {rows}r u64'] = _kernel(z, f'block{rows}')
            funcs[f'Zig {rows}r u32'] = _kernel(z, f'block{rows}_32')
    if neon:
        funcs['Fire NEON'] = vector
        funcs['Zig SIMD'] = _kernel(z, 'simd')
    if metal:
        funcs['Fire+Metal'] = gpu
    return funcs


# Independent Myers bit-vector oracle, never used by the timed implementations.
def reference(a, b):
    masks = {}
    for i, char in enumerate(a):
        masks[char] = masks.get(char, 0) | (1 << i)
    top = 1 << (len(a) - 1)
    plus, minus, score = -1, 0, len(a)
    for char in b:
        eq = masks.get(char, 0)
        vertical = eq | minus
        horizontal = (((eq & plus) + plus) ^ plus) | eq
        inc = minus | ~(horizontal | plus)
        dec = plus & horizontal
        score += bool(inc & top) - bool(dec & top)
        inc = (inc << 1) | 1
        plus = (dec << 1) | ~(vertical | inc)
        minus = inc & vertical
    return score


Prepared = namedtuple('Prepared', 'case words storage count ordered pairs expected cells')


def prepare(case):
    words = corpus(case)
    count = len(words)
    storage = (Word * count)(*(Word(w, len(w)) for w in words))
    ordered = case == 'legacy'
    pairs = [(i, j) for i in range(count) for j in range(count) if i < j or (ordered and i > j)]
    expected = [reference(words[i], words[j]) for i, j in pairs]
    if (ordered and (len(expected), min(expected)) != (7656, 7)) or (not ordered and sum(expected) != 554324):
        raise SystemExit('Reference failed the upstream check')
    cells = sum(len(words[i]) * len(words[j]) for i, j in pairs)
    return Prepared(case, words, storage, count, ordered, pairs, expected, cells)


def measure(data, funcs, rounds):
    storage, count, ordered = data.storage, data.count, data.ordered
    pairs, expected = data.pairs, data.expected
    names = list(funcs)
    times = {name: [] for name in names}
    for r in range(-1, rounds):
        start = r % len(names)
        for name in names[start:] + names[:start]:
            fn = funcs[name]
            begin = perf_counter_ns()
            out = fn(storage, count, ordered)
            elapsed = perf_counter_ns() - begin
            if not out:
                raise SystemExit(f'{name}: kernel failed to return results')
            try:
                actual = out[:len(expected)]
            finally:
                free(out)
            if actual != expected:
                k = next(i for i, (a, b) in enumerate(zip(actual, expected)) if a != b)
                raise SystemExit(f'{name}: pair {pairs[k]} got {actual[k]}, expected {expected[k]}')
            if r >= 0:
                times[name].append(elapsed / 1e6)
    return times


def benchmark(case, funcs, rounds):
    data = prepare(case)
    print(f'\n{case}: {data.count} words, {len(data.pairs):,} pairs, {data.cells:,} cells, '
          f'sum {sum(data.expected):,}, min {min(data.expected)}', flush=True)
    times = measure(data, funcs, rounds)
    baseline = median(times['Zig u64'])
    for name, values in times.items():
        ms = median(values)
        print(f'{name:13} median {ms:9.2f} ms  range [{min(values):.2f}, {max(values):.2f}] ms  '
              f'{ms / baseline:.2f}x Zig u64 time', flush=True)
    fastest = min((name for name in times if 'Zig' in name), key=lambda name: median(times[name]))
    for name in ('Fire scalar', 'Fire NEON', 'Fire+Metal'):
        if name in times:
            change = median(times[name]) / median(times[fastest]) - 1
            print(f'{name} median time vs fastest Zig CPU ({fastest}): {change:+.1%}', flush=True)
    if 'Fire NEON' in times:
        speedup = median(times['Fire scalar']) / median(times['Fire NEON'])
        print(f'Automatic NEON speedup on identical diagonal Fire source: {speedup:.2f}x')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', choices=['both', *INPUTS], default='both')
    parser.add_argument('--emit-grid', action='store_true', help='emit a checked standalone Fire program for both corpora')
    parser.add_argument('--rounds', type=int)
    parser.add_argument('--tuned', action='store_true', help='include the tuned single-row Zig controls')
    parser.add_argument('--blocked', action='store_true', help='include in-place Zig with Fire’s three-row update and a four-row alternative')
    parser.add_argument('--neon', action='store_true', help='include auto-vectorized checked Fire and Zig SIMD')
    parser.add_argument('--metal', action='store_true', help='include Fire with a Metal compute shader (requires GPU)')
    args = parser.parse_args()
    if args.emit_grid:
        print((ROOT / 'bench/grid.fire').read_text())
        for case, method in [('current', 'pairs'), ('legacy', 'orderedPairs')]:
            words = corpus(case)
            if any(b'"' in w for w in words):
                raise SystemExit('word is not a Fire string literal')
            data = ', '.join('"' + w.decode('ascii') + '"' for w in words)
            print(f'#eval [{data}].{method}.map(edit).sum()')
        return
    variants = 3 + 2 * args.tuned + 4 * args.blocked + 2 * args.neon + args.metal
    if args.rounds is None:
        args.rounds = 2 * variants
    if args.rounds <= 0 or args.rounds % variants:
        parser.error(f'rounds must be a positive multiple of {variants} for balanced ordering')
    if platform.system() != 'Darwin' or platform.machine() != 'arm64' or not (BUILD / 'firec').is_file():
        parser.error('requires Apple Silicon and ./bootstrap/build.sh')
    version = subprocess.check_output(['zig', 'version'], text=True).strip()
    cpu = subprocess.check_output(['sysctl', '-n', 'machdep.cpu.brand_string'], text=True).strip()
    print(f'{cpu}, macOS {platform.mac_ver()[0]}, checked Fire loops vs Zig {version} -O fast native')
    print(f'Wagner-Fischer, 1 warm-up + {args.rounds} rotated rounds; all distances checked.')
    if args.metal:
        print('Metal: warm buffers; includes packing, dispatch, wait and readback; excludes pipeline setup.')
    with tempfile.TemporaryDirectory(dir=BUILD, prefix='lev-') as folder:
        funcs = build(Path(folder), args.tuned, args.blocked, args.neon, args.metal)
        for case in INPUTS if args.case == 'both' else [args.case]:
            benchmark(case, funcs, args.rounds)


if __name__ == '__main__':
    main()
