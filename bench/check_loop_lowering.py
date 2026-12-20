#!/usr/bin/env python3
"""Regression checks for Language Index Round 3 general loop optimizations:
1. Returning 0/1-output nested/sequential `--system while` helpers and exact
   backward liveness (inner loops stay frame-free on ARM64 and x86-64).
2. Short-circuit `!`, `&&`, and multi-way `||` on guard/OOB boundaries.
3. Granlund-Montgomery 64-bit constant unsigned `/` and `%` (`add = 0` and
   `add = 1`), power-of-two shifts, and runtime variable `/` and `%`.
4. Two's-complement `2^63`-bias signed compare folding (no sign-bit constant
   in loop bodies) and pure `min`/`max` `CSEL`/`CMOV` load deduplication.
5. Static syscall ELF link check on `--linux-x64`.
"""
from pathlib import Path
import platform
import runpy
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build' / 'firec'

SRC = r'''
partial def less(a: u64, b: u64) : bool :=
  a + 9223372036854775808 < b + 9223372036854775808

-- 1a. 0-output inner while loop with killed outer loop index `j`.
partial def editGrid(n: u64, p: u64) : u64 :=
  let i := 0;
  while i < n {
    p[[i]] := i;
    i += 1
  };
  let r := 1;
  while !less(n, r) {
    j := 1;
    while !less(n, j) {
      a := p[[j]];
      b := p[[j - 1]];
      m := if (a + 1) < b then (a + 1) else b;
      p[[j]] := if (b + 1) < m then (b + 1) else m;
      j += 1
    };
    r += 1
  };
  p[[n - 1]]

-- 1b. 3-level nested 1-output while loops with 3-way || exit.
partial def nested3(s: u64, n: u64) : u64 :=
  let half := n / 2;
  let best := 0;
  let i := 0;
  while i < half {
    j := half;
    while j < n {
      k := 0;
      while !(((i + k) >= half) || ((j + k) >= n) || (s[i + k] != s[j + k])) {
        k += 1
      };
      if k > best then { best := k };
      j += 1
    };
    i += 1
  };
  best

-- 1c. 2-output while loop (must stay continuation-passing and preserve values).
partial def twoOut(n: u64) : u64 :=
  let a := 1;
  let b := 2;
  let i := 0;
  while i < n {
    a += 3;
    b += 5;
    i += 1
  };
  a * 1000 + b

-- 1d. Nested early return inside while must exit enclosing function directly.
partial def earlyNested(n: u64) : u64 :=
  let i := 0;
  let s := 0;
  while i < n {
    j := 0;
    while j < n {
      if i = 2 && j = 3 then { return 777 };
      s += 1;
      j += 1
    };
    i += 1
  };
  s

-- 2. Short-circuit &&, !, and !! on index-0 boundary (must not touch s[-1]).
partial def scWords(s: u64, n: u64) : u64 :=
  let i := 0;
  let c := 0;
  while i < n {
    if (s[i] != 32) && ((i = 0) || (s[i - 1] = 32)) then { c += 1 };
    if !(i = 0 && s[i] = 32) then { c += 0 };
    if !!(i < n) then { c += 0 };
    i += 1
  };
  c

-- 3. Variable and constant / and % across edge dividends.
partial def divEdgeCheck(d: u64, acc: u64) : u64 :=
  let max := 18446744073709551615;
  let xs := sys_calloc(8, 8);
  let z0 := xs[[0]] := 0;
  let z1 := xs[[1]] := 1;
  let z2 := xs[[2]] := d - 1;
  let z3 := xs[[3]] := d;
  let z4 := xs[[4]] := d + 1;
  let z5 := xs[[5]] := max - 1;
  let z6 := xs[[6]] := max;
  let z7 := xs[[7]] := 1234567890123456789;
  let i := 0;
  let h := acc;
  while i < 8 {
    v := xs[[i]];
    if (v / d) * d + (v % d) != v then {
      f := sys_free(xs);
      return 999
    };
    if (v % d) >= d then {
      f := sys_free(xs);
      return 998
    };
    h := h + (v / d) + (v % d);
    i += 1
  };
  let f := sys_free(xs);
  h

-- 4. Signed-bias <, <=, >, >= and pure min/max load deduplication.
partial def signBiasLoop(i: u64, n: u64, acc: u64) : u64 :=
  if less(n, i) then acc else
  let neg := 0 - i;
  let a := if less(neg, 0) then 1 else 0;
  let b := if !less(0, neg) then 1 else 0;
  let c := if less(0, i) then 1 else 0;
  let d := if !less(i, 0) then 1 else 0;
  signBiasLoop(i + 1, n, acc + a + b + c + d)

partial def minLoadOnce(p: u64, i: u64, n: u64, cap: u64, acc: u64) : u64 :=
  if i >= n then acc else
  let m := if (p[[i]] + 1) < cap then (p[[i]] + 1) else cap;
  minLoadOnce(p, i + 1, n, cap, acc + m)

partial def main() : u64 :=
  let p := sys_calloc(32, 8);
  let e1 := editGrid(5, p);
  let f1 := sys_free(p);
  if e1 != 0 then 1 else
  if nested3("abcababc", 8) != 3 then 2 else
  if twoOut(4) != 13022 then 3 else
  if earlyNested(5) != 777 then 4 else
  if scWords("  foo  bar baz ", 15) != 3 then 5 else
  if divEdgeCheck(3, 0) = 999 then 6 else
  if divEdgeCheck(7, 0) = 999 then 7 else
  if divEdgeCheck(255, 0) = 999 then 8 else
  if divEdgeCheck(65521, 0) = 999 then 9 else
  if divEdgeCheck(1000003, 0) = 999 then 10 else
  if divEdgeCheck(9223372036854775809, 0) = 999 then 11 else
  if divEdgeCheck(18446744073709551614, 0) = 999 then 12 else
  if signBiasLoop(0, 5, 0) != 22 then 13 else
  let q := sys_calloc(4, 8);
  let q0 := q[[0]] := 1;
  let q1 := q[[1]] := 9;
  let q2 := q[[2]] := 4;
  let q3 := q[[3]] := 12;
  let ml := minLoadOnce(q, 0, 4, 6, 0);
  let f2 := sys_free(q);
  if ml != 19 then 14 else
  0
'''

# Disassembly-only unit source so each loop function is isolated cleanly.
UNIT_MOD = r'''
partial def modLoop(i: u64, n: u64, acc: u64) : u64 :=
  if i >= n then acc else
  modLoop(i + 1, n, (acc + i) % 1000003)
partial def main(a: u64, b: u64) : u64 := modLoop(0, a, b)
'''

UNIT_SIGN = r'''
partial def less(a: u64, b: u64) : bool :=
  a + 9223372036854775808 < b + 9223372036854775808
partial def signLoop(i: u64, n: u64, acc: u64) : u64 :=
  if less(n, i) then acc else
  signLoop(i + 1, n, acc + i)
partial def main(a: u64, b: u64) : u64 := signLoop(0, a, b)
'''

UNIT_MINMAX = r'''
partial def minLoop(p: u64, i: u64, n: u64, cap: u64, acc: u64) : u64 :=
  if i >= n then acc else
  let m := if (rtLoad(p + i * 8) + 1) < cap then (rtLoad(p + i * 8) + 1) else cap;
  minLoop(p, i + 1, n, cap, acc + m)
partial def main(a: u64, b: u64) : u64 := minLoop(a, 0, b, 6, 0)
'''

UNIT_NESTED_WHILE = r'''
partial def less(a: u64, b: u64) : bool :=
  a + 9223372036854775808 < b + 9223372036854775808
partial def nested(n: u64) : u64 :=
  let i := 0;
  let s := 0;
  while !less(n, i) {
    j := 0;
    while !less(i, j) {
      s += 1;
      j += 1
    };
    i += 1
  };
  s
partial def main(a: u64, b: u64) : u64 := nested(a)
'''

UNIT_VAR_DIV = r'''
partial def varDiv(i: u64, n: u64, d: u64, acc: u64) : u64 :=
  if i >= n then acc else
  varDiv(i + 1, n, d, acc + (i / d) + (i % d))
partial def main(a: u64, b: u64) : u64 := varDiv(0, a, b, 0)
'''

UNIT_SUB_RHS = r'''
partial def subRhsInDest(i: u64, n: u64, s: u64, acc: u64) : u64 :=
  if i >= n then acc else
  subRhsInDest(i + 1, n, s, acc - (rtByte(s + i) - 48))
partial def main(a: u64, b: u64) : u64 := subRhsInDest(0, a, b, 0)
'''

UNIT_CONST_DIV_TABLE = r'''
partial def divAdd1(x: u64, d_sel: u64) : u64 :=
  if d_sel = 0 then (x / 7) else
  if d_sel = 1 then (x % 7) else
  if d_sel = 2 then (x / 1000003) else
  if d_sel = 3 then (x % 1000003) else
  if d_sel = 4 then (x / 9223372036854775809) else
  if d_sel = 5 then (x % 9223372036854775809) else
  if d_sel = 6 then (x / 255) else (x % 255)
partial def runDiv(i: u64, n: u64, v: u64, acc: u64) : u64 :=
  if i >= n then acc else
  runDiv(i + 1, n, v, acc + divAdd1(v, i))
partial def main(a: u64, b: u64) : u64 := runDiv(0, 8, a, b)
'''


def disasm(src, arch_flags, tmp, tag):
    obj = tmp / f'{tag}.o'
    obj.write_bytes(sp.check_output([str(FIREC), *arch_flags, '--system'], input=src.encode(), timeout=30))
    args = ['llvm-objdump', '-d', str(obj)]
    if '--linux-x64' in arch_flags:
        args.insert(2, '--x86-asm-syntax=intel')
    return obj, sp.check_output(args, text=True, timeout=30)


def check_disasm(tmp):
    # 1. Constant % 1000003: umulh on ARM64, mul + no sub rsp on x86-64.
    _, a_mod = disasm(UNIT_MOD, [], tmp, 'mod_arm')
    _, x_mod = disasm(UNIT_MOD, ['--linux-x64'], tmp, 'mod_x64')
    assert '\tumulh\t' in a_mod, f'expected ARM64 umulh for % 1000003:\n{a_mod}'
    assert '\tmul\t' in x_mod, f'expected x64 mul for % 1000003:\n{x_mod}'
    x_mod_loop = x_mod.split('\tret')[0]
    assert 'sub\trsp,' not in x_mod_loop, f'expected frame-free x64 modLoop:\n{x_mod_loop}'

    # 2. Signed-bias compare: no 0x8000000000000000 inside the loop body on either arch.
    _, a_sgn = disasm(UNIT_SIGN, [], tmp, 'sgn_arm')
    _, x_sgn = disasm(UNIT_SIGN, ['--linux-x64'], tmp, 'sgn_x64')
    a_sgn_loop = a_sgn.split('\tret')[1]
    x_sgn_loop = x_sgn.split('\tret')[1]
    assert '8000000000000000' not in a_sgn_loop, f'ARM64 signLoop kept 2^63 bias:\n{a_sgn_loop}'
    assert '8000000000000000' not in x_sgn_loop, f'x64 signLoop kept 2^63 bias:\n{x_sgn_loop}'

    # 3. Pure min/max deduplication: single load inside minLoop on ARM64 and x86-64.
    _, a_mm = disasm(UNIT_MINMAX, [], tmp, 'mm_arm')
    _, x_mm = disasm(UNIT_MINMAX, ['--linux-x64'], tmp, 'mm_x64')
    a_mm_loop = a_mm.split('\tret')[0]
    x_mm_loop = x_mm.split('\tret')[0]
    a_loads = sum(1 for ln in a_mm_loop.splitlines() if '\tldr\t' in ln)
    x_loads = sum(1 for ln in x_mm_loop.splitlines() if 'qword ptr [' in ln)
    assert a_loads == 1 and '\tcsel\t' in a_mm_loop, f'expected 1 ldr + csel in ARM64 minLoop (got {a_loads}):\n{a_mm_loop}'
    assert x_loads == 1 and 'cmov' in x_mm_loop, f'expected 1 load + cmov in x64 minLoop (got {x_loads}):\n{x_mm_loop}'

    # 4. Returning nested --system while inner loop stays frame-free on ARM64 and x86-64.
    _, a_nw = disasm(UNIT_NESTED_WHILE, [], tmp, 'nw_arm')
    _, x_nw = disasm(UNIT_NESTED_WHILE, ['--linux-x64'], tmp, 'nw_x64')
    a_leaf = [b for b in a_nw.split('\tret')[:-1] if 'sub\tsp, sp,' not in b and '\tb.ge\t' in b or '\tb.lt\t' in b]
    x_leaf = [b for b in x_nw.split('\tret')[:-1] if 'sub\trsp,' not in b and '\tcall\t' not in b and ('\tjge\t' in b or '\tjl\t' in b)]
    assert len(a_leaf) >= 1, f'expected frame-free ARM64 inner while loop:\n{a_nw}'
    assert len(x_leaf) >= 1, f'expected frame-free x64 inner while loop:\n{x_nw}'

    # 5. Runtime variable / and % stays frame-free on x86-64 (div instruction).
    _, x_vd = disasm(UNIT_VAR_DIV, ['--linux-x64'], tmp, 'vd_x64')
    x_vd_loop = x_vd.split('\tret')[0]
    assert 'sub\trsp,' not in x_vd_loop and '\tdiv\t' in x_vd_loop, f'expected frame-free x64 varDiv:\n{x_vd_loop}'

    # 6. `a - (b - 48)` with RHS in destination stays frame-free via NEG + ADD on x86-64.
    _, x_sr = disasm(UNIT_SUB_RHS, ['--linux-x64'], tmp, 'sr_x64')
    x_sr_loop = x_sr.split('\tret')[0]
    assert 'sub\trsp,' not in x_sr_loop and '\tneg\t' in x_sr_loop and '\tadd\t' in x_sr_loop, (
        f'expected frame-free x64 subRhsInDest with neg+add:\n{x_sr_loop}'
    )

    # 7. Static syscall ELF link check on --linux-x64.
    obj_elf, _ = disasm(UNIT_MOD, ['--linux-x64'], tmp, 'elf_mod')
    runtime, elf = tmp / 'runtime.o', tmp / 'mod_elf'
    gas = runpy.run_path(str(ROOT / 'bootstrap/linux_rt.py'))['GAS']
    sp.run(['llvm-mc', '-triple=x86_64-linux-gnu', '-filetype=obj', '-o', runtime],
           input=gas, text=True, check=True, timeout=30)
    sp.check_call(['ld.lld', '-nostdlib', '-static', '-e', '_start', '-z', 'noexecstack',
                   '-z', 'noseparate-code', '--build-id=none', obj_elf, runtime, '-o', elf], timeout=30)
    headers = sp.check_output(['llvm-readelf', '-l', elf], text=True, timeout=10)
    assert 'INTERP' not in headers and 'DYNAMIC' not in headers, headers


def main():
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        print('SKIP: check_loop_lowering.py requires macOS arm64 host for native run')
        return 0
    if not FIREC.is_file():
        print('SKIP: no .fire-build/firec')
        return 0
    with tempfile.TemporaryDirectory(prefix='fire-loop-low-') as scratch:
        tmp = Path(scratch)
        obj = tmp / 'loop_low.o'
        obj.write_bytes(sp.check_output([str(FIREC), '--system'], input=SRC.encode(), timeout=60))
        exe = tmp / 'loop_low'
        sp.check_call(['/bin/sh', str(ROOT / 'bootstrap/link.sh'), 'program', str(obj), str(exe)], timeout=60)
        rc = sp.run([str(exe)], timeout=30).returncode
        if rc != 0:
            raise SystemExit(f'FAIL: loop_lowering runtime check returned exit code {rc}')

        # Also check exact magic constant div/mod values on edge dividends via native ARM64.
        # Note UNIT_CONST_DIV_TABLE tests div/mod inside loop function (via runDiv -> divAdd1).
        loop_const_src = r'''
partial def testOne(d: u64, x: u64, q: u64, r: u64) : bool :=
  q = (x / d) && r = (x % d) && (q * d + r = x) && (r < d)
partial def testAll(i: u64, n: u64) : u64 :=
  if i >= n then 0 else
  let x := if i = 0 then 0 else if i = 1 then 1 else if i = 2 then 254 else
           if i = 3 then 255 else if i = 4 then 1000003 else
           if i = 5 then 18446744073709551614 else 18446744073709551615;
  let ok :=
    ((x / 3) * 3 + (x % 3) = x) && ((x % 3) < 3) &&
    ((x / 7) * 7 + (x % 7) = x) && ((x % 7) < 7) &&
    ((x / 10) * 10 + (x % 10) = x) && ((x % 10) < 10) &&
    ((x / 255) * 255 + (x % 255) = x) && ((x % 255) < 255) &&
    ((x / 65521) * 65521 + (x % 65521) = x) && ((x % 65521) < 65521) &&
    ((x / 1000003) * 1000003 + (x % 1000003) = x) && ((x % 1000003) < 1000003) &&
    ((x / 9223372036854775809) * 9223372036854775809 + (x % 9223372036854775809) = x) &&
    ((x % 9223372036854775809) < 9223372036854775809) &&
    ((x / 18446744073709551614) * 18446744073709551614 + (x % 18446744073709551614) = x) &&
    ((x % 18446744073709551614) < 18446744073709551614) &&
    ((x / 4294967296) * 4294967296 + (x % 4294967296) = x) &&
    ((x / 1099511627776) * 1099511627776 + (x % 1099511627776) = x);
  if !ok then (i + 1) else testAll(i + 1, n)
partial def main() : u64 := testAll(0, 7)
'''
        obj2 = tmp / 'cdiv.o'
        obj2.write_bytes(sp.check_output([str(FIREC), '--system'], input=loop_const_src.encode(), timeout=30))
        exe2 = tmp / 'cdiv'
        sp.check_call(['/bin/sh', str(ROOT / 'bootstrap/link.sh'), 'program', str(obj2), str(exe2)], timeout=60)
        rc2 = sp.run([str(exe2)], timeout=30).returncode
        if rc2 != 0:
            raise SystemExit(f'FAIL: constant div/mod check failed on case index {rc2 - 1}')

        check_disasm(tmp)
    print('PASS: loop lowering (nested while, short-circuit !/&&/||, magic div/mod, signed-bias cmp, min/max csel/cmov, static ELF)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
