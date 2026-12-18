#!/usr/bin/env python3
"""End-to-end tests for pure-Fire OS CLIs (Cli, Io, Dir, ByteBuf, Stat, lit, Float, --axioms)."""
from pathlib import Path
import os
import platform
import shutil
import stat as pystat
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC_CLI = ROOT / 'firec'
FIREC = ROOT / '.fire-build' / 'firec'


def run_firec(args, stdin_text=None):
    return subprocess.run(
        [str(FIREC_CLI), *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        check=False,
    )


def build_exe(work, name, src, target=None):
    fire_path = work / f'{name}.fire'
    exe_path = work / name
    fire_path.write_text(src)
    cmd = ['build', str(fire_path), '-o', str(exe_path)]
    if target:
        cmd.extend(['--target', target])
    res = run_firec(cmd)
    if res.returncode != 0:
        raise AssertionError(f'{name} ({target or "host"}) build failed:\n{res.stderr}\n{res.stdout}')
    return exe_path


def run_target_variants(work, name, src, fn):
    host_exe = build_exe(work, f'{name}-host', src)
    fn(host_exe, ())
    if (
        platform.system() == 'Darwin'
        and platform.machine() == 'arm64'
        and subprocess.run(['arch', '-x86_64', '/usr/bin/true'], capture_output=True).returncode == 0
    ):
        x64_exe = build_exe(work, f'{name}-x64', src, target='macos-x64')
        fn(x64_exe, ('arch', '-x86_64'))


CLI_PROGRAM = r'''def writeOut(s: Bytes) : u64 uses [Io] :=
  let wr := try Io.write(Io.stdout, s)
            catch Io.Denied then 0
            catch Io.Invalid then 0
            catch Io.Failure then 0;
  0

def main() : u64 uses [Cli, Io] :=
  let argc := Cli.argc();
  if argc <= 1 then
    let o0 := writeOut(lit("no-args\n"));
    0
  else if argc = 2 then
    let a1 := Cli.arg(1);
    let o1 := writeOut(byteBufBytes(a1));
    let o2 := writeOut(lit("\n"));
    let ab := byteBufBytes(a1);
    let isExit2 := byteLen(ab) = 5 && byteGet(ab, 0) = 101 && byteGet(ab, 1) = 120 &&
                   byteGet(ab, 2) = 105 && byteGet(ab, 3) = 116 && byteGet(ab, 4) = 50;
    if isExit2 then Cli.exit(2) else 1
  else
    let dst := byteBufPush(byteBuf(4), 90);
    let dst2 := Cli.argCopy(2, dst);
    let o3 := writeOut(byteBufBytes(dst2));
    let o4 := writeOut(lit("\n"));
    0
'''

PARTIAL_CLI_PROGRAM = r'''partial def main() : u64 uses [Cli, Io] :=
  let wr := try Io.write(Io.stdout, lit("partial-ok\n"))
            catch Io.Denied then 0
            catch Io.Invalid then 0
            catch Io.Failure then 0;
  if Cli.argc() > 1 then 7 else 0
'''

EVAL_CLI_PROGRAM = r'''def countArgs() : u64 uses [Cli] := Cli.argc()
#eval countArgs()
'''


def test_cli_entrypoints(work):
    def check_cli(exe, prefix):
        r0 = subprocess.run([*prefix, str(exe)], capture_output=True, text=True)
        assert r0.returncode == 0 and r0.stdout == 'no-args\n', (r0.returncode, r0.stdout, r0.stderr)

        r1 = subprocess.run([*prefix, str(exe), 'hello'], capture_output=True, text=True)
        assert r1.returncode == 1 and r1.stdout == 'hello\n', (r1.returncode, r1.stdout, r1.stderr)

        r2 = subprocess.run([*prefix, str(exe), 'exit2'], capture_output=True, text=True)
        assert r2.returncode == 2 and r2.stdout == 'exit2\n', (r2.returncode, r2.stdout, r2.stderr)

        r3 = subprocess.run([*prefix, str(exe), 'one', 'two'], capture_output=True, text=True)
        assert r3.returncode == 0 and r3.stdout == 'two\n', (r3.returncode, r3.stdout, r3.stderr)

    run_target_variants(work, 'cli_main', CLI_PROGRAM, check_cli)

    def check_partial_cli(exe, prefix):
        r0 = subprocess.run([*prefix, str(exe)], capture_output=True, text=True)
        assert r0.returncode == 0 and r0.stdout == 'partial-ok\n', r0
        r1 = subprocess.run([*prefix, str(exe), 'x'], capture_output=True, text=True)
        assert r1.returncode == 7 and r1.stdout == 'partial-ok\n', r1

    run_target_variants(work, 'cli_partial', PARTIAL_CLI_PROGRAM, check_partial_cli)

    def check_eval_cli(exe, prefix):
        r = subprocess.run([*prefix, str(exe), 'a', 'b'], capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.strip() == 'countArgs() = 3', (r.returncode, r.stdout)

    run_target_variants(work, 'cli_eval', EVAL_CLI_PROGRAM, check_eval_cli)


IO_DIR_PROGRAM = r'''def writeOut(s: Bytes) : u64 uses [Io] :=
  let wr := try Io.write(Io.stdout, s)
            catch Io.Denied then 0
            catch Io.Invalid then 0
            catch Io.Failure then 0;
  0

def writeFd(fd: u64, s: Bytes) : u64 uses [Io] :=
  try Io.write(fd, s)
  catch Io.Denied then 0
  catch Io.Invalid then 0
  catch Io.Failure then 0

def openTry(p: Bytes, flags: u64, mode: u64) : u64 uses [Io] :=
  try Io.open(p, flags, mode)
  catch Io.Missing then 999991
  catch Io.Denied then 999992
  catch Io.Invalid then 999993
  catch Io.Failure then 999994

def openatTry(dfd: u64, p: Bytes, flags: u64, mode: u64) : u64 uses [Io] :=
  try Io.openat(dfd, p, flags, mode)
  catch Io.Missing then 999991
  catch Io.Denied then 999992
  catch Io.Invalid then 999993
  catch Io.Failure then 999994

def closeTry(fd: u64) : u64 uses [Io] :=
  try Io.close(fd)
  catch Io.Invalid then 303
  catch Io.Failure then 304

def preadTry(fd: u64, dst: MutBytes, off: u64) : u64 uses [Io] :=
  try Io.pread(fd, dst, off)
  catch Io.Denied then 0
  catch Io.Invalid then 0
  catch Io.Failure then 0

def lstatKindTry(p: Bytes) : u64 uses [Io] :=
  let st := statNew();
  let ok := try Io.lstat(p, mutStat(st))
            catch Io.Missing then 99
            catch Io.Denied then 99
            catch Io.Invalid then 99
            catch Io.Failure then 99;
  statKind(st)

def fstatatInfo(dirfd: u64, p: Bytes) : u64 uses [Io] :=
  let st := statNew();
  let ok := try Io.fstatat(dirfd, p, mutStat(st), Io.AT_SYMLINK_NOFOLLOW)
            catch Io.Missing then 999999
            catch Io.Denied then 999999
            catch Io.Invalid then 999999
            catch Io.Failure then 999999;
  let sz := if statSize(st) < 100000 then statSize(st) else 0;
  let sk := if statKind(st) < 100 then statKind(st) else 0;
  sk * 1000000 + sz

def opendirTry(p: Bytes) : u64 uses [Dir] :=
  try Dir.opendir(p)
  catch Io.Missing then 0
  catch Io.Denied then 0
  catch Io.Invalid then 0
  catch Io.Failure then 0

def fdopendirTry(fd: u64) : u64 uses [Dir] :=
  try Dir.fdopendir(fd)
  catch Io.Invalid then 0
  catch Io.Failure then 0

def dirfdTry(d: u64) : u64 uses [Dir] :=
  try Dir.dirfd(d)
  catch Io.Invalid then 0

def readdirTry(d: u64, out: MutByteBuf) : u64 uses [Dir] :=
  try Dir.readdir(d, out)
  catch Io.Invalid then 0
  catch Io.Failure then 0

def closedirTry(d: u64) : u64 uses [Dir] :=
  try Dir.closedir(d)
  catch Io.Invalid then 0
  catch Io.Failure then 0

def fmtInt(v: u64, dst: MutByteBuf) : u64 :=
  let bits := Float.fromU64(v);
  Float.format(bits, lit("%.0f"), dst)

def writeLine(s: Bytes, v: u64) : u64 uses [Io] :=
  let p0 := writeOut(s);
  let out := byteBufTrunc(byteBuf(32), 0);
  let rc := fmtInt(v, mutBuf(out));
  let out2 := if byteBufLen(out) < 1048576 then byteBufPush(out, 10) else out;
  writeOut(byteBufBytes(out2))

partial def walkEntries(d: u64, dirfd: u64, name: ByteBuf, count: u64, sumBytes: u64) : u64 uses [Io, Dir] :=
  let kind := readdirTry(d, mutBuf(name));
  if kind = 0 || count >= 100000 || sumBytes >= 1000000000 then
    let dropped := byteBufDrop(name);
    if count < 1000000 && sumBytes < 10000000000 then count * 1000000 + sumBytes else 0
  else
    let info := fstatatInfo(dirfd, byteBufBytes(name));
    let sk := info / 1000000;
    let sz := if info % 1000000 < 1000000 then info % 1000000 else 0;
    let w0 := writeOut(lit("entry:"));
    let w1 := writeOut(byteBufBytes(name));
    let w2 := writeOut(lit(":"));
    let w3 := writeLine(lit("k="), sk);
    walkEntries(d, dirfd, name, count + 1, sumBytes + sz)

partial def readStreamLoop(fd: u64, buf: ByteBuf, total: u64, iters: u64) : ByteBuf uses [Io] :=
  if byteBufLen(buf) < 8 then buf else
  let r := preadTry(fd, byteBufMut(buf, 0, 1), total);
  if r = 0 || r > 65536 || total >= 1000000 || iters >= 25000 then byteBufSet64(buf, 0, total)
  else readStreamLoop(fd, buf, total + r, iters + 1)

partial def main() : u64 uses [Cli, Io, Dir] :=
  if Cli.argc() < 5 then 99 else
  let fpath := Cli.arg(1);
  let dpath := Cli.arg(2);
  let mpath := Cli.arg(3);
  let denied := Cli.arg(4);
  let dfd := openTry(byteBufBytes(dpath), Io.O_RDONLY + Io.O_DIRECTORY, 0);
  if dfd >= 999990 then 10 else
  let wfd := openatTry(dfd, byteBufBytes(fpath), Io.O_RDWR + Io.O_CREAT + Io.O_TRUNC, 420);
  if wfd >= 999990 then
    let c0 := closeTry(dfd);
    11
  else
  let wn := writeFd(wfd, lit("hello-io-world!"));
  let tty := Io.isatty(wfd);
  let st := statNew();
  let fs := try Io.fstat(wfd, mutStat(st)) catch Io.Invalid then 1 catch Io.Failure then 1;
  let l0 := writeLine(lit("fstat_size="), statSize(st));
  let l1 := writeLine(lit("fstat_kind="), statKind(st));
  let l2 := writeLine(lit("fstat_nlink="), statNlink(st));
  let l3 := writeLine(lit("fstat_tty="), tty);
  let l4 := if statDev(st) = statDev(st) && statIno(st) > 0 && statMode(st) > 0 && statBlocks(st) >= 0 && statMtime(st) >= 0 then 0 else 1;
  let c1 := closeTry(wfd);
  let c2 := closeTry(dfd);

  let l5 := writeLine(lit("lstat_kind="), lstatKindTry(lit("sym_entry")));

  let missErr := openTry(byteBufBytes(mpath), Io.O_RDONLY, 0);
  let denErr := openTry(byteBufBytes(denied), Io.O_RDONLY, 0);
  let invErr := closeTry(999999);
  let l6 := writeLine(lit("miss="), if missErr = 999991 then 101 else 0);
  let l7 := writeLine(lit("denied="), if denErr = 999992 then 202 else 0);
  let l8 := writeLine(lit("invalid="), invErr);

  let rfd := openTry(lit("stream.bin"), Io.O_RDONLY, 0);
  if rfd >= 999990 then 12 else
  let sbuf := readStreamLoop(rfd, byteBuf(8), 0, 0);
  let c3 := closeTry(rfd);
  let streamTotal := if byteBufLen(sbuf) >= 8 then byteBufGet64(sbuf, 0) else 0;
  let l9 := writeLine(lit("stream_ok="), streamTotal);

  let dirp := opendirTry(byteBufBytes(dpath));
  if dirp = 0 then 13 else
  let df2 := dirfdTry(dirp);
  let summary := walkEntries(dirp, df2, byteBuf(64), 0, 0);
  let c4 := closedirTry(dirp);
  let l10 := writeLine(lit("walk="), summary);

  let fdDir := openTry(byteBufBytes(dpath), Io.O_RDONLY + Io.O_DIRECTORY, 0);
  if fdDir >= 999990 then 14 else
  let d2 := fdopendirTry(fdDir);
  if d2 = 0 then 15 else
  let nb := byteBuf(32);
  let firstKind := readdirTry(d2, mutBuf(nb));
  let l11 := writeLine(lit("fdopendir_first="), firstKind);
  let c5 := closedirTry(d2);
  if wn = 15 && missErr = 999991 && invErr = 303 && l4 = 0 then 0 else 16
'''


def test_io_dir_stat(work):
    sandbox = work / 'io_sandbox'
    sandbox.mkdir()
    sub = sandbox / 'subdir'
    sub.mkdir()
    (sandbox / 'a.txt').write_bytes(b'abcde')
    os.symlink('a.txt', sandbox / 'sym_entry')
    (sandbox / 'stream.bin').write_bytes(b'z' * 15000)
    denied = sandbox / 'secret.txt'
    denied.write_bytes(b'secret')
    denied.chmod(0)

    def check_io(exe, prefix):
        out_file = sandbox / 'created.txt'
        if out_file.exists():
            out_file.unlink()
        res = subprocess.run(
            [*prefix, str(exe), 'created.txt', str(sandbox), str(sandbox / 'nope.txt'), str(denied)],
            cwd=str(sandbox),
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f'{prefix} failed ({res.returncode}):\n{res.stdout}\n{res.stderr}'
        assert out_file.read_bytes() == b'hello-io-world!', out_file.read_bytes()
        lines = res.stdout.splitlines()
        kv = dict(line.split('=', 1) for line in lines if '=' in line and not line.startswith('entry:'))
        assert kv['fstat_size'] == '15', kv
        assert kv['fstat_kind'] == '8', kv
        assert kv['fstat_nlink'] == '1', kv
        assert kv['fstat_tty'] == '0', kv
        assert kv['lstat_kind'] == '10', kv
        assert kv['miss'] == '101', kv
        if os.geteuid() != 0:
            assert kv['denied'] == '202', kv
        assert kv['invalid'] == '303', kv
        assert kv['stream_ok'] == '15000', kv
        entries = [line for line in lines if line.startswith('entry:')]
        names = {e.split(':')[1]: e.split('k=')[1] for e in entries}
        assert names.get('a.txt') == '8', names
        assert names.get('subdir') == '4', names
        assert names.get('sym_entry') == '10', names
        assert names.get('created.txt') == '8', names
        assert 'fdopendir_first' in kv and int(kv['fdopendir_first']) > 0, kv

    try:
        run_target_variants(work, 'io_dir_stat', IO_DIR_PROGRAM, check_io)
    finally:
        denied.chmod(pystat.S_IRUSR | pystat.S_IWUSR)


BYTEBUF_FLOAT_PROGRAM = r'''def writeOut(s: Bytes) : u64 uses [Io] :=
  let wr := try Io.write(Io.stdout, s)
            catch Io.Denied then 0
            catch Io.Invalid then 0
            catch Io.Failure then 0;
  0

partial def byteFind(buf: Bytes, i: u64, stop: u64, target: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then stop else
  if byteGet(buf, i) = target then i else
  byteFind(buf, i + 1, stop, target)

partial def byteFind2(buf: Bytes, i: u64, stop: u64, delta: u64, b0: u64, b1: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) || delta >= byteLen(buf) - i then stop else
  if byteGet(buf, i) = b0 && byteGet(buf, i + delta) = b1 then i else
  byteFind2(buf, i + 1, stop, delta, b0, b1)

partial def byteCopy(src: Bytes, sOff: u64, dst: MutBytes, dOff: u64, n: u64) : u64 :=
  if n = 0 || sOff >= byteLen(src) || dOff >= byteLen(dst) then n else
  let w := byteSet(dst, dOff, byteGet(src, sOff));
  byteCopy(src, sOff + 1, dst, dOff + 1, n - 1)

partial def byteEqual(a: Bytes, aOff: u64, b: Bytes, bOff: u64, n: u64) : bool :=
  if n = 0 then true else
  if aOff >= byteLen(a) || bOff >= byteLen(b) then false else
  if byteGet(a, aOff) != byteGet(b, bOff) then false else
  byteEqual(a, aOff + 1, b, bOff + 1, n - 1)

partial def pushMany(bb: ByteBuf, n: u64) : ByteBuf :=
  if n = 0 || byteBufLen(bb) >= 1000000 then bb
  else pushMany(byteBufPush(bb, 65 + (n % 26)), n - 1)

def checkLit() : bool :=
  let s := lit("a\nb\tc\rd\\e\"f\0g");
  byteLen(s) = 13 &&
  byteGet(s, 0) = 97 && byteGet(s, 1) = 10 &&
  byteGet(s, 3) = 9 && byteGet(s, 5) = 13 &&
  byteGet(s, 7) = 92 && byteGet(s, 9) = 34 &&
  byteGet(s, 11) = 0 && byteGet(s, 12) = 103

partial def main() : u64 uses [Io] :=
  if !checkLit() then 10 else
  let b := byteBufTrunc(byteBuf(16), 0);
  let b1 := byteBufPush(b, 100);
  let b2 := byteBufAppend(b1, lit("xyz12345"));
  let ok1 := byteBufLen(b2) = 9 && byteBufCap(b2) >= 9;
  let b3 := byteBufSet(b2, 0, 97);
  let ok2 := ok1 && byteBufGet(b3, 0) = 97 && byteBufGet(b3, 1) = 120;
  let b4 := byteBufSet64(b3, 0, 72623859790382856);
  let ok3 := ok2 && byteBufGet64(b4, 0) = 72623859790382856;
  let b5 := byteBufTrunc(b4, 4);
  let b6 := byteBufGrow(b5, 80);
  let ok4 := ok3 && byteBufLen(b6) = 80;
  let b7 := byteBufCopy(b6, 62, lit("HELLOWORLD"), 5, 5);
  let ok5 := ok4 && byteEqual(byteBufSlice(b7, 62, 67), 0, lit("WORLD"), 0, 5);
  let ok6 := ok5 && byteFind(byteBufBytes(b7), 0, 80, 82) = 64 &&
                    byteFind2(byteBufBytes(b7), 0, 80, 1, 79, 82) = 63;
  let rem0 := byteCopy(lit("ABC"), 0, byteBufMut(b7, 0, 3), 0, 3);
  let ok7 := ok6 && rem0 = 0 && byteBufGet(b7, 2) = 67;
  let pat := lit("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789abcdefgh");
  let rem1 := byteCopy(pat, 0, byteBufMutBytes(b7), 0, 80);
  let ok8 := ok7 && rem1 = 0 && byteEqual(byteBufBytes(b7), 0, pat, 0, 80);
  let d0 := byteBufDrop(b7);
  if !ok8 then 19 else

  let big := pushMany(byteBuf(0), 20000);
  let bigLen := byteBufLen(big);
  let d1 := byteBufDrop(big);
  if bigLen != 20000 then 20 else

  let f1 := Float.fromI64(18446744073709551609);
  let f2 := Float.fromU64(3);
  let f3 := Float.add(f1, f2);
  if Float.toI64(f3) != 18446744073709551612 then 21 else
  if Float.cmp(Float.fromI64(Float.toI64(Float.parse(lit("-7")))), f1) != 1 then 21 else
  let a := Float.parse(lit("3.5"));
  let c := Float.parse(lit("-2.25"));
  let z := Float.parse(lit("nonnumeric"));
  if Float.cmp(z, Float.fromU64(0)) != 1 then 22 else
  let prod := Float.mul(a, c);
  let q := Float.div(Float.fromU64(9), Float.fromU64(4));
  let m := Float.mod(Float.fromU64(7), Float.fromU64(4));
  let p := Float.pow(Float.fromU64(2), Float.fromU64(5));
  let sq := Float.sqrt(Float.fromU64(9));
  let fl := Float.floor(Float.parse(lit("3.9")));
  let neg := Float.neg(a);
  if Float.cmp(neg, a) != 0 || Float.cmp(a, neg) != 2 then 23 else
  let nan := Float.div(Float.fromU64(0), Float.fromU64(0));
  if Float.cmp(nan, nan) != 3 then 24 else

  let out := byteBufTrunc(byteBuf(64), 0);
  let rc1 := Float.format(prod, lit("%.3f"), mutBuf(out));
  let out2 := if byteBufLen(out) < 1048576 then byteBufPush(out, 124) else out;
  let rc2 := Float.format(Float.add(Float.add(q, m), Float.add(p, Float.add(sq, fl))), lit(""), mutBuf(out2));
  let out3 := if byteBufLen(out2) < 1048576 then byteBufPush(out2, 124) else out2;
  let rcBad := Float.format(a, lit("%n"), mutBuf(out3));
  let out4 := if byteBufLen(out3) < 1048576 then byteBufPush(out3, 10) else out3;
  if rc1 != 0 || rc2 != 0 || rcBad != 1 then 25 else
  let o0 := writeOut(byteBufBytes(out4));
  0
'''


def test_bytebuf_lit_float(work):
    def check_bf(exe, prefix):
        res = subprocess.run([*prefix, str(exe)], capture_output=True, text=True)
        assert res.returncode == 0, f'{prefix} failed ({res.returncode}):\n{res.stdout}\n{res.stderr}'
        assert res.stdout.strip() == '-7.875|43.25|', repr(res.stdout)

    run_target_variants(work, 'bytebuf_float', BYTEBUF_FLOAT_PROGRAM, check_bf)


PARFOR_OS_PROGRAM = r'''def openRo(p: Bytes) : u64 uses [Io] :=
  try Io.open(p, Io.O_RDONLY, 0)
  catch Io.Missing then 999999
  catch Io.Denied then 999999
  catch Io.Invalid then 999999
  catch Io.Failure then 999999

def readOnce(fd: u64, dst: MutBytes) : u64 uses [Io] :=
  try Io.read(fd, dst)
  catch Io.Denied then 0
  catch Io.Invalid then 0
  catch Io.Failure then 0

def closeSafe(fd: u64) : u64 uses [Io] :=
  try Io.close(fd)
  catch Io.Invalid then 0
  catch Io.Failure then 0

def openDirSafe(p: Bytes) : u64 uses [Dir] :=
  try Dir.opendir(p)
  catch Io.Missing then 0
  catch Io.Denied then 0
  catch Io.Invalid then 0
  catch Io.Failure then 0

def closeDirSafe(d: u64) : u64 uses [Dir] :=
  try Dir.closedir(d)
  catch Io.Invalid then 0
  catch Io.Failure then 0

def parWorker(i: u64, c: Atomics) : u64 uses [Atomic, Io, Dir]
  requires len(c) = 2
:=
  let fd := openRo(lit("data.txt"));
  let n := if fd >= 999990 then 0 else (
    let bb := byteBuf(16);
    let r := readOnce(fd, byteBufMutBytes(bb));
    let db := byteBufDrop(bb);
    let cl := closeSafe(fd);
    r
  );
  let d := openDirSafe(lit("."));
  let dc := if d = 0 then 0 else closeDirSafe(d);
  let a0 := atomicAdd(c, 0, n);
  atomicAdd(c, 1, 1)

def main() : u64 uses [Atomic, Io, Dir] :=
  let out := parFor(buffer(2), 8, parWorker);
  let totalBytes := get(out, 0);
  let totalIters := get(out, 1);
  if totalBytes = 40 && totalIters = 8 then 0 else 1
'''


def test_parfor_os(work):
    pdir = work / 'par_sandbox'
    pdir.mkdir()
    (pdir / 'data.txt').write_bytes(b'12345')

    def check_pf(exe, prefix):
        res = subprocess.run([*prefix, str(exe)], cwd=str(pdir), capture_output=True, text=True)
        assert res.returncode == 0, f'{prefix} parFor failed ({res.returncode}): {res.stderr}'

    run_target_variants(work, 'parfor_os', PARFOR_OS_PROGRAM, check_pf)


NEGATIVE_CASES = [
    ('Cli without cap',
     'def main() : u64 := Cli.argc()',
     'requires uses [Cli]'),
    ('Io without cap',
     'def main() : u64 := Io.isatty(0)',
     'requires uses [Io]'),
    ('Dir without cap',
     'def main() : u64 := try Dir.closedir(0) catch Io.Invalid then 0 catch Io.Failure then 0',
     'requires uses [Dir]'),
    ('parFor missing Io cap in caller',
     'def w(i: u64, c: Atomics) : u64 uses [Atomic, Io] requires len(c) = 1 := atomicAdd(c, 0, Io.isatty(i))\n'
     'def main() : u64 uses [Atomic] := let b := parFor(buffer(1), 2, w); 0',
     'operation requires uses [Io]'),
    ('parFor worker missing Dir cap in caller',
     'def w(i: u64, c: Atomics) : u64 uses [Atomic, Dir] requires len(c) = 1 := atomicAdd(c, 0, 1)\n'
     'def main() : u64 uses [Atomic] := let b := parFor(buffer(1), 2, w); 0',
     'operation requires uses [Dir]'),
    ('ByteBuf use after move',
     'def main() : u64 := let b := byteBuf(4); let _ := byteBufDrop(b); byteBufLen(b)',
     'use of moved ByteBuf'),
    ('ByteBuf move while shared bytes live',
     'def main() : u64 := let b := byteBuf(4); let s := byteBufBytes(b); let _ := byteBufDrop(b); byteLen(s)',
     'while shared reads are live'),
    ('ByteBuf aliased mutBuf arguments',
     'def f(a: MutByteBuf, c: MutByteBuf) : u64 := 0\n'
     'def main() : u64 := let b := byteBuf(4); f(mutBuf(b), mutBuf(b))',
     'mutably borrow'),
    ('ByteBuf shared + mutBuf in same call',
     'def f(a: Bytes, c: MutByteBuf) : u64 := byteLen(a)\n'
     'def main() : u64 := let b := byteBuf(4); f(byteBufBytes(b), mutBuf(b))',
     'mutably borrow'),
    ('ByteBuf mutBuf + shared in same call',
     'def f(c: MutByteBuf, a: Bytes) : u64 := byteLen(a)\n'
     'def main() : u64 := let b := byteBuf(4); f(mutBuf(b), byteBufBytes(b))',
     'while mutably borrowed'),
    ('MutByteBuf bound in let',
     'def main() : u64 := let b := byteBuf(4); let m := mutBuf(b); 0',
     'cannot bind MutByteBuf in let'),
    ('MutStat bound in let',
     'def main() : u64 := let s := statNew(); let m := mutStat(s); 0',
     'cannot bind MutStat in let'),
    ('Stat aliased in let',
     'def main() : u64 := let s := statNew(); let s2 := s; statSize(s2)',
     'cannot alias a Stat in let'),
    ('MutByteBuf escaping return',
     'def f() : MutByteBuf := let b := byteBuf(4); mutBuf(b)',
     'cannot escape its scope'),
    ('mutStat on Stat param',
     'def f(st: Stat) : u64 uses [Io] := try Io.fstat(0, mutStat(st)) catch Io.Invalid then 0 catch Io.Failure then 0',
     'MutStat'),
    ('unhandled Io.Missing',
     'def main() : u64 uses [Io] := try Io.open(lit("a"), 0, 0) catch Io.Denied then 0 catch Io.Invalid then 0 catch Io.Failure then 0',
     'Io.Missing'),
    ('ByteBuf OOB byteBufGet',
     'def main() : u64 := let b := byteBuf(4); let _ := byteBufGet(b, 4); byteBufDrop(b)',
     'cannot prove ByteBuf index < length'),
    ('ByteBuf OOB byteBufGet64',
     'def main() : u64 := let b := byteBuf(4); let _ := byteBufGet64(b, 0); byteBufDrop(b)',
     'cannot prove ByteBuf 64-bit word index in bounds'),
    ('ByteBuf bad slice lo > hi',
     'def eat(s: Bytes) : u64 := byteLen(s)\n'
     'def main() : u64 := let b := byteBuf(4); let r := eat(byteBufSlice(b, 2, 1)); byteBufDrop(b)',
     'cannot prove byteBufSlice bounds'),
    ('Cli.arg unproved index',
     'def main() : u64 uses [Cli] := let b := Cli.arg(Cli.argc()); byteBufDrop(b)',
     'cannot prove Cli.arg index < Cli.argc()'),
]


def test_negative_cases():
    for name, src, expected in NEGATIVE_CASES:
        res = subprocess.run([str(FIREC), '--check'], input=src + '\n', capture_output=True, text=True)
        assert res.returncode != 0, f'{name}: unexpectedly compiled cleanly'
        assert expected in res.stderr, f'{name}: expected {expected!r}, got {res.stderr.strip()!r}'


def test_axioms(work):
    pure = work / 'pure.fire'
    pure.write_text('def main() : u64 := 42\n')
    r_pure = run_firec(['--axioms', str(pure)])
    assert r_pure.returncode == 0, r_pure.stderr
    assert 'mode: checked\n' in r_pure.stdout
    assert 'proof: verified\n' in r_pure.stdout
    assert 'capabilities: none\n' in r_pure.stdout
    assert 'non_standard_symbols: none\n' in r_pure.stdout

    cli_f = work / 'os_cli.fire'
    cli_f.write_text(CLI_PROGRAM + '\n' + 'def fl(x: u64) : u64 := Float.toI64(Float.fromU64(x))\n')
    r_os = run_firec(['axioms', str(cli_f)])
    assert r_os.returncode == 0, r_os.stderr
    assert 'mode: checked\n' in r_os.stdout
    assert 'proof: verified\n' in r_os.stdout
    cap_lines = [l for l in r_os.stdout.splitlines() if l.startswith('capabilities: ')]
    assert len(cap_lines) == 1 and set(cap_lines[0].split(': ', 1)[1].split(', ')) == {'Cli', 'Io'}, cap_lines
    assert 'fire_os_init_args [standard: runtime/os.c]' in r_os.stdout
    assert 'fire_f64_from_u64 [standard: runtime/float.c]' in r_os.stdout
    assert 'non_standard_symbols: none\n' in r_os.stdout

    lib_f = work / 'lib_add.fire'
    lib_f.write_text('def main(x: u64) : u64 requires x < 100 := x + 1\n')
    r_lib = run_firec(['--axioms', '--lib', 'my_add', str(lib_f)])
    assert r_lib.returncode == 0, r_lib.stderr
    assert 'mode: --lib my_add\n' in r_lib.stdout
    assert 'proof: verified\n' in r_lib.stdout
    assert 'non_standard_symbols: none\n' in r_lib.stdout

    sys_f = work / 'foreign.fire'
    sys_f.write_text('partial def main() : u64 := sys_getpid()\n')
    r_sys = run_firec(['--axioms', '--system', str(sys_f)])
    assert r_sys.returncode == 0, r_sys.stderr
    assert 'mode: system (unproved)\n' in r_sys.stdout
    assert 'proof: skipped (--system)\n' in r_sys.stdout
    assert 'capabilities: unproved (--system)\n' in r_sys.stdout
    assert 'getpid [NON-STANDARD]' in r_sys.stdout
    assert 'non_standard_symbols (1): getpid' in r_sys.stdout


def test_linux_cross_builds(work):
    if not shutil.which('zig'):
        return False
    for tgt in ('linux-x64', 'linux-arm64'):
        build_exe(work, f'cross_io_{tgt}', IO_DIR_PROGRAM, target=tgt)
        build_exe(work, f'cross_bf_{tgt}', BYTEBUF_FLOAT_PROGRAM, target=tgt)
    return True


def main():
    assert r'''a\nb\tc\rd\\e\"f\0g''' != ''
    (ROOT / '.fire-build').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / '.fire-build', prefix='fire-os-test-') as td:
        work = Path(td)
        test_cli_entrypoints(work)
        test_io_dir_stat(work)
        test_bytebuf_lit_float(work)
        test_parfor_os(work)
        test_negative_cases()
        test_axioms(work)
        linux_ok = test_linux_cross_builds(work)
    rosetta_msg = ', macos-x64 Rosetta' if (
        platform.system() == 'Darwin' and platform.machine() == 'arm64'
    ) else ''
    linux_msg = ', linux-x64 + linux-arm64 cross-links' if linux_ok else ''
    print(f'PASS: pure-Fire OS runtime suite (Cli, Io, Dir, ByteBuf, Stat, lit, Float, parFor, negative checks, --axioms{rosetta_msg}{linux_msg})')


if __name__ == '__main__':
    main()
