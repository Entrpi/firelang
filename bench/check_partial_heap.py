#!/usr/bin/env python3
"""Check owned storage in partial definitions: a self-tail call may reuse the
frame only when no argument borrows from that frame or from an owner it frees."""
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'
RUNTIME = [str(ROOT / 'runtime' / name) for name in ('heap.c', 'os.c', 'float.c')]

LSTAT = ('try Io.lstat(lit("."), mutStat({0})) catch Io.Missing then 1 catch Io.Denied then 1 '
         'catch Io.Invalid then 1 catch Io.Failure then 1')

# name, source, printed values
RUNS = [
    ('a borrow of the owner that the jump would free', '''
partial def last(n: u64, b: ByteBuf, s: Bytes) : u64 :=
  if n = 0 then (if byteLen(s) > 0 then byteGet(s, 0) else 999) else
  let c := byteBufSet(byteBuf(100000), 0, 7);
  if n = 1 then last(n - 1, c, byteBufBytes(b)) else last(n - 1, c, s)
partial def start(n: u64) : u64 := last(n, byteBufSet(byteBuf(100000), 0, 65), lit("zz"))
#eval start(0)
#eval start(1)
#eval start(3)
''', ['122', '65', '7']),
    ('a Stat slot that the next iteration would clear', f'''
partial def step(n: u64, old: Stat) : u64 uses [Io] :=
  let before := statMode(old);
  let new := statNew();
  let after := statMode(old);
  if n = 0 then (if before = after then 1 else 777) else
  let r := {LSTAT.format('new')};
  step(n - 1, new)
partial def start(n: u64) : u64 uses [Io] :=
  let s := statNew();
  let r := {LSTAT.format('s')};
  step(n, s)
#eval start(3)
''', ['1']),
    ('a slice slot that the next iteration would overwrite', '''
partial def lens(n: u64, b: ByteBuf, s: Bytes, acc: u64) : u64 :=
  if n = 0 then acc else
  if n <= byteBufLen(b) then lens(n - 1, byteBuf(5), byteBufSlice(b, 0, n), Bit.add(Bit.mul(acc, 10), byteLen(s)))
  else lens(n - 1, byteBuf(5), s, acc)
#eval lens(5, byteBuf(5), lit("1234567"), 0)
''', ['75432']),
]


def variants():
    """Every way this host can run one checked program."""
    cc = shutil.which('clang') or shutil.which('gcc')
    yield 'native', [], [cc], []
    yield 'reference', ['--reference'], [cc], []
    cross, qemu = shutil.which('aarch64-linux-gnu-gcc'), shutil.which('qemu-aarch64-static')
    if platform.machine() == 'x86_64' and cross and qemu:
        yield 'linux-arm64', ['--linux-arm64'], [cross, '-static'], [qemu]


def run_program(work, src):
    for name, flags, cc, prefix in variants():
        compiled = subprocess.run([str(FIREC), *flags], input=src.encode(), capture_output=True)
        assert compiled.returncode == 0, f'{name}: {compiled.stderr.decode().strip()}\n{src}'
        obj, exe = work / 'program.o', work / 'program'
        obj.write_bytes(compiled.stdout)
        subprocess.run([*cc, '-O1', str(obj), *RUNTIME, '-pthread', '-lm', '-o', str(exe)], check=True)
        done = subprocess.run([*prefix, str(exe)], capture_output=True, text=True, cwd=work, timeout=60)
        assert done.returncode == 0, f'{name}: exit {done.returncode}\n{done.stderr}\n{src}'
        yield name, [line.split(' = ')[-1] for line in done.stdout.splitlines()]


def main():
    names = [v[0] for v in variants()]
    with tempfile.TemporaryDirectory(prefix='fire-partial-heap-') as td:
        for what, src, want in RUNS:
            for name, got in run_program(Path(td), src):
                assert got == want, f'{what} ({name}): got {got}, want {want}'
    print(f'PASS: {len(RUNS)} self-tail borrow cases on {", ".join(names)}')


if __name__ == '__main__':
    main()
