"""Compare native word code from two or more Fire compilers on macOS.

Use the trusted named-export ABI for these fixed, wrapping u64 programs only.
The C expressions are correctness oracles, not additional timing contestants.
"""
import argparse
import platform
import statistics
import struct
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIGNATURE = '(x: u64, y: u64) : u64 := '
# name, Fire body, independent unsigned C reference. Loop inputs are bounded.
CASES = [
    ('scale', 'x * 8 + y', '8*x+y'),
    ('scale_rev', 'y + 8 * x', '8*x+y'),
    ('mul', 'x * 9 * 17 * 5 * 3', '2295*x'),
    ('shift', 'x - y / 16', 'x-(y>>4)'),
    ('extract', 'x / 256 % 1024', '(x>>8)&1023'),
    ('div', 'x / 10', 'x/10'),
    ('mod', 'x % 37', 'x%37'),
    ('distance', 'if x >= y then x - y else y - x', 'x>=y ? x-y : y-x'),
    ('clamp', 'if y > x then 0 else x - y', 'x<y ? 0 : x-y'),
    ('offset', 'if x < y then x + 17 else y + 17', '(x<y ? x : y)+17'),
    ('range', 'if x < y && x > 7 then x else y', 'x<y && x>7 ? x : y'),
    ('either', 'if x = y || 31 >= y then x else y', 'x==y || y<=31 ? x : y'),
    ('guard', 'if x < y then x else y', 'x<y ? x : y'),
    ('short', 'if y = 0 || x / y > 4 then x else y', 'y==0 || x/y>4 ? x : y'),
    ('other', 'if x <= y then y - x else x - 1', 'x<=y ? y-x : x-1'),
    ('wide', 'x * 9223372036854775809 + y / 9223372036854775808',
     'x*UINT64_C(9223372036854775809)+(y>>63)'),
    ('let', 'let z := x + y * 8; if z < y then y - z else z - y',
     'x+8*y<y ? y-(x+8*y) : x+8*y-y'),
    ('frame', 'step(x * 9 + y, y) + x * 5', '(9*x+y) / 3 + y / 7 + 5*x'),
    ('loop', 'if x = 0 then y else main(x - 1, y + x * 8)', 'y+4*x*(x+1)'),
    ('loop_mul', 'if x = 0 then y else main(x - 1, y * 9 + x)', 'recurrence(x,y)'),
    ('loop_swap', 'if x = 0 then y else main(0, x)', 'x ? x : y'),
]


def run(args, tmp):
    arch = 'x86_64' if args.x64 else 'arm64'
    target = '--macos-x64' if args.x64 else '--macos-arm64'
    objects, rows, sizes = [], [], []
    for i, (name, body, oracle) in enumerate(CASES):
        source = 'partial def main' + SIGNATURE + body + '\n'
        if name == 'frame':
            source = 'partial def step' + SIGNATURE + 'x / 3 + y / 7\n' + source
        names, lengths = [], []
        for j, compiler in enumerate(args.compilers):
            symbol = f'scalar_{i}_{j}'
            obj = subprocess.check_output([compiler.resolve(), target, '--system', symbol],
                                          input=source.encode(), timeout=30)
            if obj[104:110] != b'__text':
                raise ValueError('expected Mach-O text')
            lengths.append(struct.unpack_from('<Q', obj, 144)[0])
            path = tmp / (symbol + '.o')
            path.write_bytes(obj)
            objects.append(path)
            names.append(symbol)
        sizes.append(lengths)
        rows.append(f'extern word {", ".join(n+"(word,word)" for n in names)};\n'
                    f'check({i}, ((kernel[]){{{", ".join(names)}}}), {int(name.startswith("loop"))}, '
                    f'{oracle});')
    driver = tmp / 'driver.c'
    driver.write_text((ROOT / 'bench/scalar.c').read_text().replace('/* CASES */', '\n'.join(rows)))
    exe = tmp / 'driver'
    subprocess.run(['clang', '-arch', arch, '-O3', '-std=c11', f'-DCOUNT={len(args.compilers)}',
                    f'-DROUNDS={args.rounds}', driver, *objects, '-o', exe], check=True)
    output = subprocess.check_output([exe, str(args.seed), str(int(args.ordered))], text=True, timeout=120)
    samples = [[[] for _ in args.compilers] for _ in CASES]
    for line in output.splitlines():
        i, j, ns = line.split()
        samples[int(i)][int(j)].append(float(ns))
    print(arch, 'ordered' if args.ordered else 'mixed', 'seed', args.seed, 'rounds', args.rounds)
    print('case         text bytes / median ns per call / speedup over first compiler')
    for (name, _, _), lengths, row in zip(CASES, sizes, samples):
        times = list(map(statistics.median, row))
        print(f'{name:12}', *lengths, '/', *(f'{v:.3f}' for v in times), '/',
              *(f'{times[0]/v:.2f}x' for v in times[1:]))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compilers', type=Path, nargs='+')
    parser.add_argument('--rounds', type=int, default=12)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--ordered', action='store_true', help='predictable comparisons for validation')
    parser.add_argument('--x64', action='store_true', help='run x64 objects (Rosetta on Apple silicon)')
    args = parser.parse_args()
    if platform.system() != 'Darwin' or args.rounds < 1 or args.seed < 1:
        parser.error('requires macOS and positive rounds and seed')
    with tempfile.TemporaryDirectory() as tmp:
        run(args, Path(tmp))
