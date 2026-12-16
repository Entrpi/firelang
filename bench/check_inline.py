"""Small proven helpers are copied into checked ARM64 callers.

Regression for a self-tail loop that called a four-instruction helper and was
compiled on the stack-frame path: the call survived and every loop variable
lived in memory. Run from the checkout root on Apple Silicon:

    python3 -B bench/check_inline.py
"""
import json
from pathlib import Path
import platform
import re
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT/'.fire-build/firec'
M = 1 << 32

RING = '''def next(i: u64, n: u64) : u64
  requires i < n
  ensures result < n
:= (i + 1) % n

partial def spin(k: u64, i: u64, n: u64, acc: u64) : u64
  requires i < n && acc < 4294967296
:= if k = 0 then acc else
   let j := next(i, n);
   spin(k - 1, j, n, (acc + j % 4294967296) % 4294967296)
'''
BELOW = '''def below(a: u64, b: u64) : bool := a < b

def pick(a: u64, b: u64) : u64 := if below(a, b) then a else b
'''
# Seven nodes: over the helper budget, so the call must survive.
LARGE = '''def halves(a: u64, b: u64) : u64 := a / 2 + b / 2

def twice(a: u64, b: u64) : u64 := halves(a, b) / 2 + halves(b, a) / 2
'''
# A compound argument is not an atom: copying it could duplicate work.
COMPOUND = '''def bump(a: u64) : u64
  requires a < 1000
:= a * 3 + 1

def outer(a: u64) : u64
  requires a < 500
:= bump(a + a)
'''


def spin(k, n):
    i = acc = 0
    for _ in range(k):
        i = (i + 1) % n
        acc = (acc + i) % M
    return acc


# name, source, calls copied, [(call text, expected value)]
CASES = [
    ('ring', RING, 1, [(f'spin({k}, 0, {n}, 0)', spin(k, n))
                       for k, n in [(0, 1), (1, 1), (9, 1), (7, 8), (8, 8), (1000, 7), (100000, 1000003),
                                    (5, 18446744073709551615)]]),
    ('bool', BELOW, 1, [(f'pick({a}, {b})', min(a, b))
                        for a, b in [(0, 0), (1, 2), (2, 1), (18446744073709551615, 0), (7, 18446744073709551615)]]),
    ('large', LARGE, 0, [(f'twice({a}, {b})', (a // 2 + b // 2) // 2 * 2)
                         for a, b in [(0, 0), (9, 5), (18446744073709551615, 18446744073709551615)]]),
    ('compound', COMPOUND, 0, [(f'outer({a})', (a + a) * 3 + 1) for a in [0, 1, 499]]),
]


def calls(source, flag, tmp):
    """Count BL instructions in the object firec emits for this mode."""
    obj = Path(tmp)/'case.o'
    obj.write_bytes(sp.run([FIREC, *flag], input=source.encode(), stdout=sp.PIPE, check=True, timeout=60).stdout)
    text = sp.run(['/usr/bin/otool', '-tv', obj], stdout=sp.PIPE, text=True, check=True).stdout
    return len(re.findall(r'\tbl\t', text)), text


def main():
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise SystemExit('check_inline requires Apple Silicon macOS')
    report = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, body, copied, evals in CASES:
            source = body + ''.join(f'#eval {call}\n' for call, _ in evals)
            path = Path(tmp)/f'{name}.fire'
            path.write_text(source)
            out = sp.run(['/bin/sh', ROOT/'fire', 'run', path], stdout=sp.PIPE, text=True, check=True, timeout=120).stdout
            want = ''.join(f'{call} = {value}\n' for call, value in evals)
            assert out == want, f'{name}: got {out!r}, want {want!r}'
            optimized, text = calls(source, [], tmp)
            reference, _ = calls(source, ['--reference'], tmp)
            assert reference - optimized == copied, f'{name}: {reference} reference calls, {optimized} optimized'
            report[name] = dict(evals=len(evals), reference_calls=reference, optimized_calls=optimized)
            if name == 'ring':
                # The loop must be frame-free: no load or store between its entry and return.
                loop = text.split('\tret\n')[1]
                assert 'sp' not in loop and '\tudiv\t' not in loop, f'ring loop left the register path:\n{loop}'
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
