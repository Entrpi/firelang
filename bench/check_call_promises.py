#!/usr/bin/env python3
"""Callers may use the postconditions of calls that the prover cannot unfold.

A definition with services ([Io], [Atomic]) or a mutable slice parameter is an
opaque value to its callers. They see its `ensures`, and nothing else about it.
Also covers facts that must outlive a `let`, and guards for a * b.
"""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = str(ROOT / ('firec.cmd' if os.name == 'nt' else 'firec'))
READ = '''def rd(dst: MutBytes) : u64 uses [Io]
  ensures result <= byteLen(dst)
:= try Io.read(Io.stdin, dst)
  catch Io.Denied then 0 catch Io.Invalid then 0 catch Io.Failure then 0
'''
SET = '''def put(dst: MutBytes, x: u64) : u64
  requires byteLen(dst) > 0
  ensures result = x
:= let a := byteSet(dst, 0, x); x
'''
LEN = '''def f(b: Bytes) : u64
  ensures result <= byteLen(b)
:= byteLen(b)
'''
GROW = '''def grow(b: ByteBuf, n: u64) : u64 uses [Io]
  requires n < 10 && byteBufLen(b) = n
  ensures result = byteBufLen(b)
:= let p := Float.format(0, lit("%.6g"), mutBuf(b)); byteBufLen(b)
'''
MUL = 'def mul(a: u64, b: u64) : u64 := if {} then a * b else 0\n'
MAX = 18446744073709551615
ACCEPT = {
    'service': READ + '''def two(b: ByteBuf) : u64 uses [Io]
  requires byteBufLen(b) = 100
  ensures result <= 200
:= let x := rd(byteBufMutBytes(b)); let y := rd(byteBufMutBytes(b)); x + y
''',
    'atomics': '''def w(i: u64, c: Atomics) : u64 uses [Atomic]
  requires len(c) = 4
:= atomicAdd(c, 0, 1)
def count(n: u64) : Buffer uses [Atomic]
  ensures len(result) = 4
:= parFor(buffer(4), n, w)
def g(n: u64) : u64 uses [Atomic]
  ensures result = 4
:= let b := count(n); len(b)
''',
    'mutable slice': SET + '''def g(b: ByteBuf) : u64
  requires byteBufLen(b) = 100
  ensures result = 7
:= put(byteBufMutBytes(b), 7)
''',
    'unused let': LEN + '''def g(b: ByteBuf) : u64
  requires byteBufLen(b) = 100
  ensures result <= 100
:= let x := 5; f(byteBufBytes(b))
''',
    'product guard': MUL.format(f'b = 0 || a <= {MAX} / b'),
    'product guard, other side': MUL.format(f'a != 0 && b <= {MAX} / a'),
}
REJECT = {
    # Two calls are two values: equal arguments do not make equal results.
    'calls are distinct': READ + '''def bad(b: ByteBuf) : u64 uses [Io]
  requires byteBufLen(b) = 100
  ensures result = 0
:= let x := rd(byteBufMutBytes(b)); let y := rd(byteBufMutBytes(b)); if x > y then x - y else y - x
''',
    'tight bound': READ + '''def bad(b: ByteBuf) : u64 uses [Io]
  requires byteBufLen(b) = 100
  ensures result <= 99
:= rd(byteBufMutBytes(b))
''',
    'false service promise': READ.replace('<= byteLen', '< byteLen'),
    'false slice promise': SET.replace('0, x); x', '0, x); 0'),
    # `b` in a promise is the buffer that was passed, not what the body made of it.
    'length before growth': GROW,
    'branch leak': LEN + '''def bad(b: ByteBuf, x: u64) : u64
  requires byteBufLen(b) = 100
  ensures result = 0
:= let a := (let s := byteBufSlice(b, 0, if x < 50 then x else 0); 3); if x < 50 then 0 else a
''',
    'skipped call': SET + '''def bad(b: ByteBuf, x: u64) : u64
  requires byteBufLen(b) = 100
  ensures result = 7
:= let y := if x = 7 then put(byteBufMutBytes(b), x) else 7; x
''',
    'product off by one': MUL.format(f'b > 1 && a <= {MAX} / b + 1'),
    'product by zero': MUL.format(f'a <= {MAX} / b'),
}


def main() -> None:
    with tempfile.TemporaryDirectory(prefix='fire-calls-') as scratch:
        src = Path(scratch) / 'main.fire'
        for name, text in [*ACCEPT.items(), *REJECT.items()]:
            src.write_text(text)
            r = subprocess.run([FIREC, 'check', str(src)], cwd=ROOT, capture_output=True, text=True, timeout=300)
            out = r.stdout + r.stderr
            assert 'inconclusive' not in out, f'{name}: {out}'
            if name in ACCEPT:
                assert r.returncode == 0, f'{name}: {out}'
            else:
                assert r.returncode != 0 and 'firec: byte' in out and 'cannot prove' in out, f'{name}: {out}'
        # Errors name the line, the column and the source text.
        src.write_text('def f(x: u64) : u64 := x\n\ndef g(by: u64) : u64 := by\n')
        r = subprocess.run([FIREC, 'check', str(src)], cwd=ROOT, capture_output=True, text=True)
        assert 'firec: byte 32: ' in r.stderr and '(line 3, column 7): def g(by: u64)' in r.stderr, r.stderr
    print(f'call promises: {len(ACCEPT)} accepted, {len(REJECT)} rejected, error positions OK')


if __name__ == '__main__':
    main()
