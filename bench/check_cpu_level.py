#!/usr/bin/env python3
"""A linux-x64-v3 program on a CPU that it cannot use.

It must end with status 127, one line on stderr and nothing on stdout, before
any instruction of its level runs. Where it does run, the test must leave the
arguments and the registers of the caller alone. A virtual machine traps CPUID
(9 us or more), so there may be two in a program and none in one for linux-x64.

QEMU plays the CPUs: old models, and Haswell without one feature at a time. It
has no CPU whose system does not save the AVX registers; there XGETBV is
replaced in the program by code that says so. With Zig on PATH the program that
`firec build` links is checked as well: static, no loader, the same answers.

--mutations also builds compilers with one part of the test broken each and
requires that this check fails on them.
"""
import argparse
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

from check_byte_masks import ROOT, DEFAULT_FIREC, mutant

# The answer needs all arguments and two kinds of 32-byte scans.
PROGRAM = '''
partial def scan(b: Bytes, i: u64, c: u64) : u64 :=
  if i >= byteLen(b) then byteLen(b) else
  if byteGet(b, i) = c then i else scan(b, i + 1, c)
def count(b: Bytes) : u64 := byteCount(b, 0, byteLen(b), 97)
partial def main() : u64 uses [Cli] :=
  if Cli.argc() != 4 then 1 else
  let a := Cli.arg(1);
  if count(byteBufBytes(a)) = 97 && scan(byteBufBytes(a), 0, 98) = 77 then 42 else 2
'''
ARGS = ['a' * 77 + 'b' + 'a' * 20, 'second', '']
STATUS = 42
MESSAGE = re.compile(rb'this program needs an x86-64-v3 CPU [ -~]*linux-x64 build\n')
CPUID, XGETBV = b'\x0f\xa2', b'\x0f\x01\xd0'
# Nehalem has no AVX, Sandy Bridge has no MOVBE, Haswell has all of v3.
OLD = ['qemu64', 'Nehalem', 'SandyBridge', 'IvyBridge'] + ['Haswell,-' + f for f in (
    'avx', 'avx2', 'bmi1', 'bmi2', 'abm', 'movbe', 'popcnt', 'xsave')]
NEW = ['Haswell', 'max']
# What takes the place of XGETBV: xor eax, eax or mov al, n, and a nop.
UNSAVED = {'no answer': b'\x31\xc0\x90', 'XMM only': b'\xb0\x03\x90', 'YMM only': b'\xb0\x05\x90'}

# (what is broken, code, broken code)
MUTATIONS = [
    ('no test at all', '(if cell(9)=0 then 0 else xCpu())', '0'),
    ('MOVBE', 'xNeed(1,415236096)', 'xNeed(1,411041792)'),
    ('POPCNT', 'xNeed(1,415236096)', 'xNeed(1,406847488)'),
    ('AVX and OSXSAVE', 'xNeed(1,415236096)', 'xNeed(1,12582912)'),
    ('XMM registers', 'xNeed(0,6)', 'xNeed(0,4)'),
    ('YMM registers', 'xNeed(0,6)', 'xNeed(0,2)'),
    ('BMI1', 'xNeed(3,296)', 'xNeed(3,288)'),
    ('AVX2', 'xNeed(3,296)', 'xNeed(3,264)'),
    ('BMI2', 'xNeed(3,296);let h:=jF(243,15,189,219);let d:=xNeed(3,23)', 'xNeed(3,40);let h:=jF(243,15,189,219);let d:=xNeed(3,26)'),
    ('LZCNT', 'xNeed(3,23)', 'xNeed(3,0)'),
    ('LZCNT as BSR', 'jF(243,15,189,219)', 'jF(144,15,189,219)'),
    ('subleaf of leaf 7', 'bF(0,7)+bF(1,0)', 'bF(0,7)+bF(1,1)'),
    ('stdout', 'bF(7,2)+bF(2', 'bF(7,1)+bF(2'),
    ('end of the line', 'bF(2,length(s)+1)', 'bF(2,length(s))'),
    ('status', 'bF(7,127)', 'bF(7,126)'),
    ('rbx of the caller', 'let i:=a3(76,137,195)', 'let i:=0'),
    ('argc', 'let e:=a3(73,137,216)', 'let e:=a3(73,137,216)+bF(7,1)'),
    ('a third CPUID', 'let h:=jF(243', 'let h:=bA(15,162)+jF(243'),
]

# Values that live across the call fill all registers that a function has to keep.
SHIM = '''
#include <stdint.h>
uint64_t fire_main(int, char **);
volatile uint64_t v[8] = {11, 22, 33, 44, 55, 66, 77, 88};
int main(int argc, char **argv) {
  uint64_t a = v[0], b = v[1], c = v[2], d = v[3], e = v[4], f = v[5], g = v[6], h = v[7];
  uint64_t r = fire_main(argc, argv);
  if (a != v[0] || b != v[1] || c != v[2] || d != v[3] || e != v[4] || f != v[5] || g != v[6] || h != v[7]) return 99;
  return (int)r;
}
'''


def tool(*args):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, check=True).stdout


def compile_obj(firec, target):
    res = subprocess.run([str(firec), '--' + target], input=PROGRAM.encode(), capture_output=True)
    assert res.returncode == 0, f'{target}: {res.stderr.decode().strip()}'
    return res.stdout


def answer(command):
    res = subprocess.run([str(c) for c in command] + ARGS, capture_output=True)
    # QEMU itself warns about features of a CPU model that it cannot play.
    err = b''.join(x for x in res.stderr.splitlines(True) if b'warning: TCG' not in x)
    return res.returncode, res.stdout, err


def runs(label, command):
    got = answer(command)
    assert got == (STATUS, b'', b''), f'{label}: {got}'


def refuses(label, command):
    code, out, err = answer(command)
    assert code == 127 and out == b'' and MESSAGE.fullmatch(err), f'{label}: status {code}, stdout {out}, stderr {err}'


def check(firec, work, qemu, native, quiet=False):
    say = (lambda *_: None) if quiet else (lambda *a: print(*a, flush=True))
    shim = work / 'shim.c'
    shim.write_text(SHIM)

    def link(name, code):
        obj, exe = work / f'{name}.o', work / name
        obj.write_bytes(code)
        tool('objcopy', '--redefine-sym', 'main=fire_main', obj)
        tool('cc', '-O2', shim, obj, ROOT / 'runtime/os.c', '-pthread', '-o', exe)
        return exe
    code = compile_obj(firec, 'linux-x64-v3')
    assert (code.count(CPUID), code.count(XGETBV)) == (2, 1), f'{code.count(CPUID)} CPUID and {code.count(XGETBV)} XGETBV'
    plain = compile_obj(firec, 'linux-x64')
    assert CPUID not in plain and XGETBV not in plain, 'the plain target asks the CPU'
    say('PASS two CPUID and one XGETBV in linux-x64-v3, none in linux-x64')
    exe = link('v3', code)
    unsaved = {name: link('v3-' + name.replace(' ', '-'), code.replace(XGETBV, patch)) for name, patch in UNSAVED.items()}
    if native:
        runs('this CPU', [exe])
        for name, other in unsaved.items():
            refuses(f'this CPU, saved: {name}', [other])
        say('PASS this CPU: runs; refused when the system saves too little')
    if qemu:
        for cpu in OLD:
            refuses(cpu, [qemu, '-cpu', cpu, exe])
        for cpu in NEW:
            runs(cpu, [qemu, '-cpu', cpu, exe])
            for name, other in unsaved.items():
                refuses(f'{cpu}, saved: {name}', [qemu, '-cpu', cpu, other])
        runs('plain on qemu64', [qemu, '-cpu', 'qemu64', link('plain', plain)])
        say(f'PASS QEMU: {", ".join(OLD)} refused; {", ".join(NEW)} run')


def check_linked(firec, work, qemu, native):
    """What `firec build` makes with Zig: a static file that needs no loader."""
    source, exe = work / 'program.fire', work / 'program'
    source.write_text(PROGRAM)
    tool(firec, 'build', '--release', '--target', 'linux-x64-v3', source, '-o', exe)
    text = tool('readelf', '-lWd', exe)
    assert 'INTERP' not in text and 'NEEDED' not in text, text
    if native:
        runs('static, this CPU', [exe])
    if qemu:
        refuses('static, Nehalem', [qemu, '-cpu', 'Nehalem', exe])
        runs('static, Haswell', [qemu, '-cpu', 'Haswell', exe])
    print('PASS firec build --target linux-x64-v3: static, the same answers', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--firec', type=Path, default=DEFAULT_FIREC)
    parser.add_argument('--mutations', action='store_true', help='also check that broken tests of the CPU are caught')
    args = parser.parse_args()
    if (platform.system(), platform.machine()) != ('Linux', 'x86_64'):
        print('SKIP needs an x86-64 Linux host')
        return 0
    flags = set(re.search(r'^flags\s*:(.*)', Path('/proc/cpuinfo').read_text(), re.M)[1].split())
    native = {'avx2', 'bmi1', 'bmi2', 'popcnt', 'abm', 'movbe'} <= flags
    qemu = shutil.which('qemu-x86_64') or shutil.which('qemu-x86_64-static')
    if not native:
        print('SKIP runs on this CPU, which is below x86-64-v3')
    if not qemu:
        print('SKIP other CPUs (needs qemu-x86_64)')
    (ROOT / '.fire-build').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / '.fire-build', prefix='fire-cpu-level-') as td:
        work, firec = Path(td), args.firec.resolve()
        check(firec, work, qemu, native)
        if shutil.which('zig'):
            check_linked(ROOT / 'firec', work, qemu, native)
        else:
            print('SKIP the linked program (needs zig)')
        if args.mutations:
            sources = {p.name: p.read_text() for p in sorted((ROOT / 'bootstrap').glob('*.fire'))}
            for name, old, new in MUTATIONS:
                broken = mutant(firec, work, sources, 'xfunction.fire', old, new)
                try:
                    check(broken, work, qemu, native, quiet=True)
                except AssertionError as e:
                    print(f'CAUGHT {name}: {e}', flush=True)
                    continue
                raise AssertionError(f'NOT CAUGHT: {name}: {old!r} -> {new!r}')
    print('OK CPU level')
    return 0


if __name__ == '__main__':
    sys.exit(main())
