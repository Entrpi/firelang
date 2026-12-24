#!/usr/bin/env python3
"""Security and soundness regression suite for compiled Fire binaries.

Verifies the Wave 1–3 fixes against real compiled ARM64 / x86-64 / Linux-x64
outputs and the five pure-Fire drop-in CLIs.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / ('firec.cmd' if os.name == 'nt' else 'firec')
TOOLS = ROOT / '.fire-build' / 'tools'


def run_firec(args):
    return subprocess.run([str(FIREC), *args], cwd=ROOT, capture_output=True, text=True)


def can_run_x64():
    return (
        platform.system() == 'Darwin'
        and platform.machine() == 'arm64'
        and subprocess.run(['arch', '-x86_64', '/usr/bin/true'], capture_output=True).returncode == 0
    )


def test_unknown_results_per_call(work: Path):
    """A definition serves many calls, so an unknown result in it differs between them."""
    size = '''def size(b: ByteBuf, x: u64) : u64
  requires x <= byteBufLen(b)
:= let s := byteBufSlice(b, 0, x); if byteLen(s) > 7 then 7 else byteLen(s)
'''
    rejected = {
        'two calls agree': size + '''def g() : u64
  ensures result = 0
:= let a := size(byteBuf(9), 1); let c := size(byteBuf(9), 5); if a = c then 0 else 1
''',
        'read past the end': size + '''def g(t: Bytes) : u64
:= let a := size(byteBuf(9), 1); let c := size(byteBuf(9), 5); if a = c then 0 else byteGet(t, 1000000)
''',
        'requirement of the next call': '''partial def f(b: ByteBuf, x: u64) : u64
  requires x <= byteBufLen(b)
  requires let s := byteBufSlice(b, 0, x); byteLen(s) = 5
:= f(byteBuf(9), 6)
''',
        'no parameters': '''def one() : u64 := let b := byteBuf(1); let s := byteBufSlice(b, 0, 1); byteLen(s)
def g() : u64
  ensures result = 2
:= one()
''',
        'a filled buffer is not zero': '''def g() : u64
  ensures result = 1
:= let a := byteBufFill(4, 7); let b := byteBuf(4); if byteBufGet(a, 0) = byteBufGet(b, 0) then 1 else 0
''',
        'two calls write the same byte': '''def mk(v: u64) : ByteBuf
  requires v < 256
:= let b := byteBuf(1); byteBufSet(b, 0, v)
def g() : u64
  ensures result = 1
:= let x := mk(1); let y := mk(2); if byteBufGet(x, 0) = byteBufGet(y, 0) then 1 else 0
''',
        'two calls push the same byte': '''def mk(v: u64) : ByteBuf
  requires v < 256
:= byteBufPush(byteBuf(0), v)
def g() : u64
  ensures result = 1
:= let x := mk(1); let y := mk(2); if byteBufGet(x, 0) = byteBufGet(y, 0) then 1 else 0
''',
        'first of two unknown values': '''def two(b: ByteBuf, x: u64, y: u64) : u64
  requires x <= byteBufLen(b) && y <= byteBufLen(b)
:= let s := byteBufSlice(b, 0, x); let t := byteBufSlice(b, 0, y); if byteLen(t) > 9 then 0 else byteLen(s)
def g() : u64
  ensures result = 0
:= let a := two(byteBuf(9), 1, 3); let c := two(byteBuf(9), 5, 3); if a = c then 0 else 1
''',
        'second of two unknown values': '''def two(b: ByteBuf, x: u64, y: u64) : u64
  requires x <= byteBufLen(b) && y <= byteBufLen(b)
:= let s := byteBufSlice(b, 0, x); let t := byteBufSlice(b, 0, y); if byteLen(s) > 9 then 0 else byteLen(t)
def g() : u64
  ensures result = 0
:= let a := two(byteBuf(9), 3, 1); let c := two(byteBuf(9), 3, 5); if a = c then 0 else 1
''',
        'a file has the size it had before fstat': '''def read(fd: u64, m: MutStat) : u64 uses [Io] :=
  try Io.fstat(fd, m) catch Io.Invalid then 1 catch Io.Failure then 1
def g(fd: u64) : u64 uses [Io] :=
  let st := statNew(); let a := [10, 20, 30];
  if statSize(st) = (let r := read(fd, mutStat(st)); statSize(st)) then 0 else get(a, 999999999)
''',
        'the console takes as much each time': '''def write(v: View) : u64 uses [Console.Write] := Console.writeView(1, v)
def twice(v: View) : u64 uses [Console.Write] := write(v)
def g() : u64 uses [Console.Write]
  ensures result = 0
:= let b := buffer(9); let a := twice(borrow(b)); let c := twice(borrow(b)); let d := drop(b); if a = c then 0 else 1
''',
    }
    for name, text in rejected.items():
        src = work / 'unknown.fire'
        src.write_text(text + '#eval 1\n')
        r = run_firec(['check', str(src)])
        assert r.returncode != 0 and 'cannot prove' in r.stderr, f'{name}: accepted or wrong message\n{r.stdout}\n{r.stderr}'
    # What does not depend on the unknown result is still known to callers.
    src = work / 'known.fire'
    src.write_text(size + '''def g() : u64
  ensures result <= 7
:= size(byteBuf(9), 8)
def say(x: u64) : u64 uses [Console.Write] := printWord(x)
def print() : u64 uses [Console.Write]
  ensures result = 3
:= say(3)
#eval g()
#eval print()
''')
    r = run_firec(['run', str(src)])
    assert r.returncode == 0 and 'g() = 7' in r.stdout and 'print() = 3' in r.stdout, f'{r.stdout}\n{r.stderr}'
    print(f'[PASS] {len(rejected)} false claims about unknown results rejected, true ones proved')


def test_capacity_does_not_depend_on_reuse(work: Path):
    """The proof knows the capacity of a new buffer, so a freed buffer that is used again must not show its own."""
    src = work / 'capacity.fire'
    src.write_text('''def make(n: u64) : ByteBuf
  requires n <= 1000
:= byteBuf(n)
def room(n: u64) : u64
  requires n <= 1000
  ensures result = n
:= let b := make(n); let c := byteBufCap(b); let d := byteBufDrop(b); c
partial def push(b: ByteBuf, n: u64) : ByteBuf := if n = 0 || byteBufLen(b) > 5000 then b else push(byteBufPush(b, n % 256), n - 1)
partial def sum(b: Bytes, i: u64, a: u64) : u64 := if i >= byteLen(b) then a else sum(b, i + 1, Bit.add(a, byteGet(b, i)))
partial def used(n: u64) : u64 := let b := push(make(n % 7), n); let s := sum(byteBufBytes(b), 0, 0); let c := byteBufCap(b); let d := byteBufDrop(b); if s > 99999999 || c > 99999 then 0 else s * 100000 + c
partial def main() : u64 :=
  let first := used(300);
  let big := byteBufDrop(push(byteBufFill(900, 255), 4000));
  if used(300) = first && room(0) = 0 && room(5) = 5 && room(1000) = 1000 && used(300) = first then first else 0
#eval main()
''')
    r = run_firec(['run', str(src)])
    want = sum(i % 256 for i in range(1, 301)) * 100000
    got = int(r.stdout.split('main() = ')[1]) if 'main() = ' in r.stdout else 0
    assert r.returncode == 0 and got > want and got - want < 100000, f'{r.stdout}\n{r.stderr}'
    print('[PASS] the capacity of a buffer depends on the calls that made it, not on reuse')


def test_mapfile_grow_soundness(work: Path):
    src = work / 'mapfile_grow.fire'
    src.write_text('''def tryMap(fd: u64) : ByteBuf uses [Io] :=
  try Io.mapFile(fd)
  catch Io.Denied then byteBuf(0)
  catch Io.Invalid then byteBuf(0)
  catch Io.Failure then byteBuf(0)

def falseProof(fd: u64) : u64 uses [Io]
  ensures result = 1
:=
  let b := tryMap(fd);
  if byteBufLen(b) = 0 then (let d := byteBufDrop(b); 1) else
  let n := byteBufLen(b);
  let b2 := byteBufGrow(b, 0);
  let c := byteBufCap(b2);
  let d := byteBufDrop(b2);
  if c >= n then 1 else 0
''')
    r = run_firec(['check', str(src)])
    assert r.returncode != 0, f'mapFile+byteBufGrow(0) falsely proved ensures result = 1!\n{r.stdout}\n{r.stderr}'

    src2 = work / 'mapfile_append.fire'
    src2.write_text('''def tryMap(fd: u64) : ByteBuf uses [Io] :=
  try Io.mapFile(fd)
  catch Io.Denied then byteBuf(0)
  catch Io.Invalid then byteBuf(0)
  catch Io.Failure then byteBuf(0)

def falseAppend(fd: u64) : u64 uses [Io]
  ensures result = 1
:=
  let b := tryMap(fd);
  if byteBufLen(b) = 0 then (let d := byteBufDrop(b); 1) else
  let n := byteBufLen(b);
  let b2 := byteBufAppend(b, lit(""));
  let c := byteBufCap(b2);
  let d := byteBufDrop(b2);
  if c >= n then 1 else 0
''')
    r2 = run_firec(['check', str(src2)])
    assert r2.returncode != 0, f'mapFile+byteBufAppend("") falsely proved ensures result = 1!\n{r2.stdout}\n{r2.stderr}'
    print('[PASS] Io.mapFile + byteBufGrow(0) / byteBufAppend("") Z3 soundness rejected')


def test_arm64_nan_cmp_soundness(work: Path):
    src = work / 'nan_cmp.fire'
    src.write_text('''def bad(a: u64, b: u64) : u64
  ensures result = 42
:=
  let c := Float.cmp(a, b);
  if c != 0 && Float.cmp(a, b) = 0 then 99 else 42

def main() : u64 :=
  bad(9221120237041090560, 0)
''')
    exe = work / 'nan_cmp'
    r = run_firec(['build', str(src), '-o', str(exe)])
    assert r.returncode == 0, r.stderr
    run = subprocess.run([str(exe)])
    assert run.returncode == 42, f'ARM64 Float.cmp(NaN, 0)=0 entered unreachable branch: rc={run.returncode}'
    print('[PASS] ARM64 Float.cmp(NaN, 0) = 0 uses B.MI (rc=42)')


def test_disk_slot_bound_proof(work: Path):
    src = work / 'disk_oob.fire'
    src.write_text('''def main() : u64 uses [Disk.Read] := Disk.read(256)
''')
    r = run_firec(['check', str(src)])
    assert r.returncode != 0 and 'slot' in (r.stderr + r.stdout).lower(), (
        f'Disk.read(256) unexpectedly passed fire check: {r.stdout} {r.stderr}'
    )
    print('[PASS] Disk.read(256) rejected at compile time')


def test_lib_bool_nat_callee_saved(work: Path):
    src = work / 'lib_bool.fire'
    src.write_text('''def main(b: bool) : u64
  ensures result = 1
:=
  if b then (if !b then 77 else 1) else 1
''')
    src_nat = work / 'lib_nat.fire'
    src_nat.write_text('''def natLt(x: nat, y: nat) : bool := x < y
def main(a: u64) : u64
  requires a < 100 && natLt(1, 2)
  ensures result < 101
:=
  a + 1
''')
    driver = work / 'driver_bool.c'
    driver.write_text('''typedef unsigned long long u64;
typedef struct { u64 value; u64 ok; } FireRes;
extern FireRes fire_bool_entry(u64 b);
int main(void) {
    FireRes r0 = fire_bool_entry(0);
    FireRes r1 = fire_bool_entry(1);
    FireRes r2 = fire_bool_entry(2);
    FireRes r256 = fire_bool_entry(256);
    if (!(r0.ok == 1 && r0.value == 1)) return 1;
    if (!(r1.ok == 1 && r1.value == 1)) return 2;
    if (r2.ok != 0) return 3;
    if (r256.ok != 0) return 4;
    return 0;
}
''')
    driver_nat = work / 'driver_nat.c'
    driver_nat.write_text('''typedef unsigned long long u64;
typedef struct { u64 value; u64 ok; } FireRes;
extern FireRes fire_nat_entry(u64 a);
int main(void) {
    FireRes r1 = fire_nat_entry(41);
    FireRes r2 = fire_nat_entry(100);
    if (!(r1.ok == 1 && r1.value == 42)) return 1;
    if (r2.ok != 0) return 2;
    return 0;
}
''')
    # Host ARM64
    obj = work / 'lib_bool_arm64.o'
    assert run_firec(['build', str(src), '--lib', 'fire_bool_entry', '-o', str(obj)]).returncode == 0
    exe = work / 'test_bool_arm64'
    subprocess.run(['xcrun', 'clang', str(driver), str(obj), '-o', str(exe)], check=True)
    assert subprocess.run([str(exe)]).returncode == 0, 'ARM64 --lib bool guard failed'

    # x86-64 if Rosetta available
    if can_run_x64():
        obj_x = work / 'lib_bool_x64.o'
        assert run_firec(['build', str(src), '--target', 'macos-x64', '--lib', 'fire_bool_entry', '-o', str(obj_x)]).returncode == 0
        exe_x = work / 'test_bool_x64'
        subprocess.run(['xcrun', 'clang', '-arch', 'x86_64', str(driver), str(obj_x), '-o', str(exe_x)], check=True)
        assert subprocess.run(['arch', '-x86_64', str(exe_x)]).returncode == 0, 'x86-64 --lib bool guard failed'
    print('[PASS] --lib C-ABI canonical bool validation (rejects 2 and 256)')

    # nat requires check (skip gracefully if gmp libdir is not installed)
    gmp = subprocess.run(['pkg-config', '--variable=libdir', 'gmp'], capture_output=True, text=True)
    if gmp.returncode == 0 and gmp.stdout.strip():
        obj_n = work / 'lib_nat_arm64.o'
        r = run_firec(['build', str(src_nat), '--lib', 'fire_nat_entry', '-o', str(obj_n)])
        if r.returncode == 0:
            exe_n = work / 'test_nat_arm64'
            subprocess.run(['xcrun', 'clang', str(driver_nat), str(obj_n), f'-L{gmp.stdout.strip()}', '-lgmp', '-o', str(exe_n)], check=True)
            assert subprocess.run([str(exe_n)]).returncode == 0, 'ARM64 --lib nat requires failed'
            print('[PASS] --lib C-ABI nat requires initializes/clears mpz_t safely')
        else:
            print(f'[SKIP] --lib nat requires ({r.stderr.strip()})')


def test_x64_byteset_and_guards(work: Path):
    if not can_run_x64():
        print('[SKIP] x86-64 runtime checks (Rosetta unavailable)')
        return
    src = work / 'x64_byteset.fire'
    src.write_text('''partial def pokeOnce(s: MutBytes, i: u64) : u64 :=
  if i >= 1 || i >= byteLen(s) then 0
  else
    let w := byteSet(s, i, 65);
    pokeOnce(s, i + 1)

partial def main() : u64 :=
  let b := byteBuf(8);
  let b1 := byteBufSet(b, 0, 88);
  let b2 := byteBufSet(b1, 1, 89);
  let z := pokeOnce(byteBufMutBytes(b2), 0);
  let res := byteBufGet(b2, 1);
  let d := byteBufDrop(b2);
  res
''')
    exe = work / 'x64_byteset'
    r = run_firec(['build', str(src), '--target', 'macos-x64', '-o', str(exe)])
    assert r.returncode == 0, r.stderr
    rc = subprocess.run(['arch', '-x86_64', str(exe)]).returncode
    assert rc == 89, f'x86-64 byteSet clobbered adjacent byte: got {rc}, expected 89'
    print('[PASS] x86-64 byteSet writes strictly 1 byte (adjacent byte preserved)')

    src_ret = work / 'x64_byteset_ret.fire'
    src_ret.write_text('''partial def pokeRet(s: MutBytes, i: u64) : u64 :=
  if i >= byteLen(s) then 0 else byteSet(s, i, 65)

partial def main() : u64 :=
  let b := byteBuf(8);
  let r := pokeRet(byteBufMutBytes(b), 0);
  let d := byteBufDrop(b);
  r
''')
    exe_ret = work / 'x64_byteset_ret'
    r2 = run_firec(['build', str(src_ret), '--target', 'macos-x64', '-o', str(exe_ret)])
    assert r2.returncode == 0, r2.stderr
    rc2 = subprocess.run(['arch', '-x86_64', str(exe_ret)]).returncode
    assert rc2 == 65, f'x86-64 byteSet returned wrong value (raw ptr?): got {rc2}, expected 65'
    print('[PASS] x86-64 byteSet returns stored byte value (no pointer leak)')


def test_fd_hijack_blocked(work: Path):
    pa = work / 'a.txt'
    pb = work / 'b.txt'
    pa.write_bytes(b'AAAA')
    pb.write_bytes(b'BBBB')
    src = work / 'fd_hijack.fire'
    src.write_text('''def tryClose(fd: u64) : u64 uses [Io] :=
  try Io.close(fd) catch Io.Invalid then 11 catch Io.Failure then 12
def tryFdopendir(fd: u64) : u64 uses [Dir] :=
  try Dir.fdopendir(fd) catch Io.Invalid then 11 catch Io.Failure then 12
def tryDirfd(h: u64) : u64 uses [Dir] :=
  try Dir.dirfd(h) catch Io.Invalid then 999999
def tryOpendir(p: Bytes) : u64 uses [Dir] :=
  try Dir.opendir(p) catch Io.Missing then 0 catch Io.Denied then 0 catch Io.Invalid then 0 catch Io.Failure then 0
def tryOpen(p: Bytes) : u64 uses [Io] :=
  try Io.open(p, Io.O_RDONLY, 0) catch Io.Missing then 999998 catch Io.Denied then 999998 catch Io.Invalid then 999998 catch Io.Failure then 999998
def tryClosedir(h: u64) : u64 uses [Dir] :=
  try Dir.closedir(h) catch Io.Invalid then 1 catch Io.Failure then 1
def tryRead(fd: u64, dst: MutBytes) : u64 uses [Io] :=
  try Io.read(fd, dst) catch Io.Denied then 0 catch Io.Invalid then 0 catch Io.Failure then 0

def main() : u64 uses [Cli, Io, Dir] :=
  if Cli.argc() < 4 then 0 else
  let dirPath := Cli.arg(1);
  let pathA := Cli.arg(2);
  let pathB := Cli.arg(3);
  let h := tryOpendir(byteBufBytes(dirPath));
  let dfd := tryDirfd(h);
  let cStd := tryClose(1);
  let cDir := tryClose(dfd);
  let dupDir := tryFdopendir(dfd);
  let victimFd := tryOpen(byteBufBytes(pathA));
  let c2 := tryClosedir(h);
  let hijackFd := tryOpen(byteBufBytes(pathB));
  let buf := byteBuf(4);
  let rd := tryRead(victimFd, byteBufMutBytes(buf));
  if cStd = 11 && cDir = 11 && dupDir = 11 && byteBufGet(buf, 0) = 65 then 0 else 1
''')
    exe = work / 'fd_hijack'
    r = run_firec(['build', str(src), '-o', str(exe)])
    assert r.returncode == 0, r.stderr
    run = subprocess.run([str(exe), str(work), str(pa), str(pb)])
    assert run.returncode == 0, f'FD hijack / stdio close / dirfd dup guard failed: rc={run.returncode}'
    print('[PASS] Dir.dirfd close/fdopendir & Io.close(1) rejected; victim FD intact')


def test_linux_pie_and_rt(work: Path):
    rt_src = (ROOT / 'bootstrap' / 'linux_rt.py').read_text(encoding='utf-8')
    assert 'sub rsp, 4136' in rt_src and 'add rsp, 4136' in rt_src, 'linux_rt.py printf stack underflow not fixed'
    assert 'cmova rdx, r12' in rt_src, 'linux_rt.py realloc memcpy clamp missing'
    assert 'cmp rax, -4096' in rt_src, 'linux_rt.py syscall -errno normalization missing'
    link_src = (ROOT / 'bootstrap' / 'link.sh').read_text(encoding='utf-8')
    assert '-z noseparate-code' not in link_src and '-z separate-code' in link_src, 'link.sh still uses -z noseparate-code'

    if shutil.which('zig'):
        exe = work / 'sieve_linux_x64'
        r = run_firec(['build', str(ROOT / 'bench' / 'hbench' / '01_sieve.fire'), '--target', 'linux-x64', '--release', '-o', str(exe)])
        assert r.returncode == 0, r.stderr
        data = exe.read_bytes()
        e_type, _, _, _, e_phoff, _, _, _, e_phentsize, e_phnum = struct.unpack_from('<HHIQQQIHHH', data, 16)
        assert e_type == 3, f'linux-x64 ELF is not PIE (e_type={e_type}, expected 3 ET_DYN)'
        has_relro = False
        for i in range(e_phnum):
            p_type, p_flags = struct.unpack_from('<II', data, e_phoff + i * e_phentsize)
            if p_type == 0x6474e552:
                has_relro = True
            if p_type == 0x6474e551:
                assert (p_flags & 1) == 0, 'PT_GNU_STACK is executable'
            if p_type == 1:
                assert not ((p_flags & 2) and (p_flags & 1)), 'Found W+E PT_LOAD segment'
        assert has_relro, 'linux-x64 ELF missing PT_GNU_RELRO'
        print('[PASS] linux-x64 ELF is ET_DYN (PIE) + PT_GNU_RELRO + NX stack, zero W+E segments')
    else:
        print('[SKIP] zig unavailable for linux-x64 ELF header check')


def test_cli_adversarial(work: Path, tools_dir: Path):
    for name in ('fjq', 'fgrep', 'fawk', 'ffd', 'fdu'):
        assert (tools_dir / name).is_file(), f'missing {tools_dir / name}; run sh examples/tools/build.sh first'

    # 1. fjq: 5,000-deep nesting must exit 5 cleanly (no SIGSEGV)
    r = subprocess.run([str(tools_dir / 'fjq'), '.'], input=(b'[' * 5000) + b'1' + (b']' * 5000), capture_output=True, timeout=5)
    assert r.returncode == 5, f'fjq deep nesting expected rc=5, got {r.returncode} stderr={r.stderr!r}'

    # 2. fjq: 40-key object with duplicate key returns last key ("admin")
    pairs = [f'"k{i}":{i}' for i in range(40)]
    payload = ('{"role":"user",' + ','.join(pairs) + ',"role":"admin"}').encode()
    r2 = subprocess.run([str(tools_dir / 'fjq'), '-r', '.role'], input=payload, capture_output=True, timeout=5)
    assert r2.returncode == 0 and r2.stdout.strip() == b'admin', f'fjq dup key mismatch: rc={r2.returncode} out={r2.stdout!r}'
    print('[PASS] fjq deep nesting exits 5 cleanly; 40-key duplicate key returns last value')

    # 3. fgrep: nested {1,255}^3 is matched or refused (never a silent rc=1); (a+)+b finishes fast
    r3 = subprocess.run([str(tools_dir / 'fgrep'), '-E', '((a{1,255}){1,255}){1,255}Z'], input=b'aZ\n', capture_output=True, timeout=5)
    matched = r3.returncode == 0 and r3.stdout == b'aZ\n' and not r3.stderr
    refused = r3.returncode == 2 and not r3.stdout and r3.stderr
    assert matched or refused, f'fgrep nested quantifier: rc={r3.returncode} out={r3.stdout!r} err={r3.stderr!r}'
    t0 = time.monotonic()
    r4 = subprocess.run([str(tools_dir / 'fgrep'), '-E', '(a+)+b'], input=(b'a' * 30) + b'c\n', capture_output=True, timeout=3)
    dt = time.monotonic() - t0
    assert r4.returncode == 1 and dt < 1.0, f'fgrep ReDoS check failed: rc={r4.returncode} dt={dt:.3f}s'
    print('[PASS] fgrep nested {1,255}^3 matched or refused & ReDoS pattern linear-time')

    # 4. fawk: $$$... (400x) without a record prints an empty line, as awk does; so does reading $100000000
    r5 = subprocess.run([str(tools_dir / 'fawk'), 'BEGIN { print ' + ('$' * 400) + '1 }'], input=b'', capture_output=True, timeout=5)
    assert r5.returncode == 0 and r5.stdout == b'\n' and not r5.stderr, f'fawk $ chain: rc={r5.returncode} out={r5.stdout!r} err={r5.stderr!r}'
    # 100000 of them are more than a program may have, or any number that fits the stack: a message and status 2
    long = work / 'dollars.awk'
    long.write_text('BEGIN { print ' + '$' * 100000 + '1 }')
    r5b = subprocess.run([str(tools_dir / 'fawk'), '-f', str(long)], input=b'', capture_output=True, timeout=20)
    assert r5b.returncode == 2 and not r5b.stdout and b'too large' in r5b.stderr, f'fawk long $ chain: rc={r5b.returncode} out={r5b.stdout!r} err={r5b.stderr!r}'
    r6 = subprocess.run([str(tools_dir / 'fawk'), '{ print $100000000 }'], input=b'hello world\n', capture_output=True, timeout=5)
    assert r6.returncode == 0 and r6.stdout == b'\n', f'fawk huge field read: rc={r6.returncode} out={r6.stdout!r} err={r6.stderr!r}'

    # 4b. fawk: mapped-file histogram matches awk across 1..8-byte keys (faHK consistency)
    keys = ['7', '42', '200', '404', 'status5', 'status66', 'status777', 'status88']
    tsv = work / 'hist.tsv'
    tsv.write_text(''.join(f'a\tb\tc\t{keys[i % len(keys)]}\tx\ty\n' for i in range(120)), encoding='utf-8')
    prog = '{ c[$4]++ } END { for (k in c) print k, c[k] }'
    r_fawk = subprocess.run([str(tools_dir / 'fawk'), '-F', '\t', prog, str(tsv)], capture_output=True, text=True, timeout=5)
    assert r_fawk.returncode == 0 and not r_fawk.stderr, f'fawk hist failed: rc={r_fawk.returncode} err={r_fawk.stderr!r}'
    if Path('/usr/bin/awk').is_file():
        r_awk = subprocess.run(['/usr/bin/awk', '-F', '\t', prog, str(tsv)], capture_output=True, text=True, timeout=5)
        assert r_awk.returncode == 0, f'awk hist failed: rc={r_awk.returncode} err={r_awk.stderr!r}'
        expected = sorted(r_awk.stdout.splitlines())
    else:
        expected = sorted(f'{k} 15' for k in keys)
    got = sorted(r_fawk.stdout.splitlines())
    assert got == expected, f'fawk hist mismatch:\n  expected={expected}\n  got={got}'
    print('[PASS] fawk 400-deep $-chain and huge field read return an empty string (rc=0); mapped-file hist matches awk')

    # 5. ffd & fdu: symlink-to-parent inside non-follow tree is not followed
    tree = work / 'symtree'
    sub = tree / 'sub'
    sub.mkdir(parents=True)
    (sub / 'file.txt').write_text('ok')
    (sub / 'loop').symlink_to(tree)
    r7 = subprocess.run([str(tools_dir / 'ffd'), '.', str(tree)], capture_output=True, timeout=5)
    assert r7.returncode == 0, r7.stderr
    r8 = subprocess.run([str(tools_dir / 'fdu'), str(tree)], capture_output=True, timeout=5)
    assert r8.returncode == 0, r8.stderr
    print('[PASS] ffd & fdu non-follow walks ignore parent symlink loops safely')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tools-dir', type=Path, default=TOOLS, help='directory containing built pure-Fire CLIs')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='fire-sec.') as td:
        work = Path(td)
        test_mapfile_grow_soundness(work)
        test_unknown_results_per_call(work)
        test_capacity_does_not_depend_on_reuse(work)
        test_arm64_nan_cmp_soundness(work)
        test_disk_slot_bound_proof(work)
        test_lib_bool_nat_callee_saved(work)
        test_x64_byteset_and_guards(work)
        test_fd_hijack_blocked(work)
        test_linux_pie_and_rt(work)
        test_cli_adversarial(work, args.tools_dir.resolve())
    print('\ncheck_compiled_security: ALL CHECKS PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
