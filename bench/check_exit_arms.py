#!/usr/bin/env python3
"""Ways out of a loop, functions without a loop and names inside a test, in x86-64 registers.

The rules are proved for a small model in proofs/ExitArms.lean. This breaks each of them in a copy of
the compiler, and random loops (fuzz_loops.py) must notice. Without the break they must all be right.

usage: check_exit_arms.py [--arm64]
"""
import argparse
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'
FUZZ = [sys.executable, '-B', ROOT / 'bench/fuzz_loops.py']

# (name, code, broken code). xlRx also restores the names, but no loop is known that needs it: its callers do so too.
BROKEN = [
    ('the names keep the registers they had in the first arm', 'let o:=xlEx(xl3(e),i);let r:=xlRs(S);if!o', 'let o:=xlEx(xl3(e),i);let r:=0;if!o'),
    ('the names keep the registers of a failed attempt', '+put(248,m)+xlRs(S);0)', '+put(248,m);0)'),
    ('a test that may be skipped moves a name', 'if v=32||(S!=0&&!xlKp(ce(S+2)))then 99', 'if v=32 then 99'),
    ('a way out does not return', 'let a:=aF(0,l);let b:=xlRet();true', 'let a:=aF(0,l);true'),
    ('a stored byte answers with all 64 bits', 'else if n=133 then u else let t:=xlT(i)', 'else if n!=135 then u else let t:=xlT(i)'),
    ('a stored 32-bit word answers with all 64 bits', 'else if n=133 then u else let t:=xlT(i)', 'else if n!=83 then u else let t:=xlT(i)'),
]


def fuzz(firec, *more):
    r = subprocess.run([*FUZZ, '--firec', firec, '--seed', '1', '--batches', '60', *more], capture_output=True, text=True)
    return r.returncode, (r.stdout.splitlines() or [r.stderr])[-1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--arm64', action='store_true', help='also run the unbroken compiler on Linux ARM64')
    a = ap.parse_args()
    if platform.machine() not in ('x86_64', 'AMD64'):
        print('NOT RUN: these rules are for the x86-64 code; the random loops run in fuzz_loops.py')
        return
    bad, got = fuzz(FIREC, *(['--arm64'] if a.arm64 else []))
    assert not bad, got
    print(got)
    parts = sorted((ROOT / 'bootstrap').glob('*.fire'), key=lambda p: p.name.encode())
    source = ''.join(l for p in parts for l in p.read_text().splitlines(True) if not l.lstrip(' \t').startswith('--'))
    with tempfile.TemporaryDirectory(prefix='fire-exits-') as d:
        for name, old, new in BROKEN:
            assert source.count(old) == 1, f'{name}: the rule is not where this test expects it'
            work = Path(d)
            (work / 'c.fire').write_text(source.replace(old, new))
            with open(work / 'c.fire') as i, open(work / 'c.o', 'wb') as o:
                subprocess.run([FIREC, '--system'], stdin=i, stdout=o, check=True)
            subprocess.run(['/bin/sh', ROOT / 'bootstrap/link.sh', 'compiler', work / 'c.o', work / 'firec'], check=True, cwd=ROOT)
            bad, got = fuzz(work / 'firec', '--first')
            assert bad and 'wrong' in got, f'{name}: not noticed ({got})'
            print(f'  noticed: {name} ({got})', flush=True)


if __name__ == '__main__':
    main()
