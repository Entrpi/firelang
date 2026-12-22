#!/usr/bin/env python3
"""Programs that Fire 0.0.3.12, or a version since then, accepted and compiled wrongly, with the value they should print.

bench/miscompiled/*.fire hold one program each: `-- expect:` has the values, checked against
--reference and by hand or in Python. They run on the host, and with --arm64 on the Linux
ARM64 backend under qemu-aarch64. Each also runs behind one and three functions that nothing
calls: they move its syntax tree, and generated code must not depend on where that sits.
"""
import argparse
import os
import platform
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIREC = str(ROOT / ('firec.cmd' if os.name == 'nt' else 'firec'))
RUNTIME = [ROOT / 'runtime' / f'{n}.c' for n in ('os', 'heap', 'float')]

UNUSED = ('partial def unused{0}(a: u64, b: u64) : u64 :='
          ' if a = 0 then b else unused{0}(Bit.sub(a, 1), Bit.add(b, {0}))\n')

NEEDS_GMP = 'not run: links GMP, which this machine does not have for the target'


def run(path: Path, arm64: bool, flags: list[str], unused: int) -> str:
    with tempfile.TemporaryDirectory(prefix='fire-miscompiled-') as scratch:
        exe = Path(scratch) / 'main'
        source = Path(scratch) / 'main.fire'
        source.write_text(''.join(UNUSED.format(i) for i in range(unused)) + path.read_text())
        if arm64:
            r = subprocess.run([ROOT / '.fire-build/firec', '--linux-arm64'], input=source.read_bytes(), capture_output=True)
            if r.returncode or not r.stdout:
                return 'rejected: ' + r.stderr.decode()[-200:]
            if b'__gmpz_' in r.stdout:
                return NEEDS_GMP
            (Path(scratch) / 'main.o').write_bytes(r.stdout)
            subprocess.run(['aarch64-linux-gnu-gcc', '-static', Path(scratch) / 'main.o', *RUNTIME, '-lm', '-pthread', '-o', exe],
                           check=True, capture_output=True)
        else:
            r = subprocess.run([FIREC, 'build', *flags, str(source), '-o', str(exe)], cwd=ROOT, capture_output=True, text=True)
            if 'cannot find -lgmp' in r.stderr:
                return NEEDS_GMP
            if r.returncode:
                return 'rejected: ' + r.stderr[-200:]
        try:
            r = subprocess.run((['qemu-aarch64'] if arm64 else []) + [str(exe)], capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            return 'does not end'
        if r.returncode:
            return f'exit status {r.returncode}'
        return ' '.join(line.rsplit(' = ', 1)[-1] for line in r.stdout.splitlines() if line.strip())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--arm64', action='store_true')
    args = ap.parse_args()
    files = sorted((ROOT / 'bench/miscompiled').glob('*.fire'))
    assert files, 'no programs found'
    modes = [([], n) for n in (0, 1, 3)] + ([] if args.arm64 else [(['--release'], 0)])
    jobs = [(f, m) for f in files for m in modes]
    with ThreadPoolExecutor(2) as pool:
        got = list(pool.map(lambda j: run(j[0], args.arm64, *j[1]), jobs))
    bad, skipped = 0, set()
    for (f, m), value in zip(jobs, got):
        want = next(l for l in f.read_text().splitlines() if l.startswith('-- expect: '))[11:]
        if value == NEEDS_GMP:
            skipped.add(f'{f.name} {value}')
        elif value != want:
            bad += 1
            print(f'{f.name} {m[0]} behind {m[1]} functions: {value} instead of {want}')
    assert not bad, f'{bad} of {len(jobs)} runs are wrong'
    print(*sorted(skipped), sep='\n', end='\n' if skipped else '')
    print(f'{len(files) - len(skipped)} formerly miscompiled programs OK on {"Linux arm64 (qemu)" if args.arm64 else platform.system() + " " + platform.machine()}')


if __name__ == '__main__':
    main()
