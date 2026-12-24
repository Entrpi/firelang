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
import re
import runpy
import shutil
import struct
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

# Round 4: imperative blocks, def, optional ;, prefix -, signed ops, subscript +=, guard nodup, xlLeafSelect.
R4_SRC = r'''
def clampBlock(x) {
  y := x
  if y <? 0 { y := 0 }
  if y >? 100 { y := 100 }
  y
}

def signedOps(x) {
  c := 0
  if x <? -1 { c += 1 }
  if x <=? 0 { c += 2 }
  if x >? -1 { c += 4 }
  if x >=? 0 { c += 8 }
  if -1 <? x { c += 16 }
  if 0 <=? x { c += 32 }
  c
}

def chainIf(x) {
  if x = 1 { 10 }
  else if x = 2 { 20 }
  else if x = 3 { 30 }
  else { -1 }
}

def bumpCounter(ctr) {
  i := ctr[[0]]
  ctr[[0]] := i + 1
  i
}

def idxOnce(arr, ctr) {
  arr[[bumpCounter(ctr)]] += 7
  arr[8] += 3
  arr[[0]] * 100 + arr[8] + ctr[[0]] * 10000
}

def guard20(x) {
  if x = 0 { return 0 }
  if x = 1 { return 10 }
  if x = 2 { return 20 }
  if x = 3 { return 30 }
  if x = 4 { return 40 }
  if x = 5 { return 50 }
  if x = 6 { return 60 }
  if x = 7 { return 70 }
  if x = 8 { return 80 }
  if x = 9 { return 90 }
  if x = 10 { return 100 }
  if x = 11 { return 110 }
  if x = 12 { return 120 }
  if x = 13 { return 130 }
  if x = 14 { return 140 }
  if x = 15 { return 150 }
  if x = 16 { return 160 }
  if x = 17 { return 170 }
  if x = 18 { return 180 }
  if x = 19 { return 190 }
  999
}

def main() {
  if clampBlock(-5) != 0 { return 1 }
  if clampBlock(42) != 42 { return 2 }
  if clampBlock(200) != 100 { return 3 }
  if clampBlock(9223372036854775808) != 0 { return 4 }
  if signedOps(-2) != 3 { return 5 }
  if signedOps(-1) != 2 { return 6 }
  if signedOps(0) != 62 { return 7 }
  if signedOps(5) != 60 { return 8 }
  if signedOps(9223372036854775808) != 3 { return 9 }
  if signedOps(9223372036854775807) != 60 { return 10 }
  if chainIf(2) != 20 { return 11 }
  if chainIf(9) != -1 { return 12 }
  arr := sys_calloc(4, 8)
  ctr := sys_calloc(2, 8)
  arr[[0]] := 5
  arr[8] := 4
  r := idxOnce(arr, ctr)
  a1 := arr[8]
  f1 := sys_free(arr)
  f2 := sys_free(ctr)
  if r != 11207 { return 13 }
  if a1 != 7 { return 14 }
  if guard20(0) != 0 { return 15 }
  if guard20(13) != 130 { return 16 }
  if guard20(19) != 190 { return 17 }
  if guard20(25) != 999 { return 18 }
  0
}
'''

UNIT_COND_INC = r'''
def countLt(p, n, b) {
  i := 0
  v := 0
  while i < n {
    if p[i] < b { v += 1 }
    i += 1
  }
  v
}
def main(a, b) { countLt(a, b, 50) }
'''

UNIT_GUARD20 = r'''
def guard20(x) {
  if x = 0 { return 0 }
  if x = 1 { return 10 }
  if x = 2 { return 20 }
  if x = 3 { return 30 }
  if x = 4 { return 40 }
  if x = 5 { return 50 }
  if x = 6 { return 60 }
  if x = 7 { return 70 }
  if x = 8 { return 80 }
  if x = 9 { return 90 }
  if x = 10 { return 100 }
  if x = 11 { return 110 }
  if x = 12 { return 120 }
  if x = 13 { return 130 }
  if x = 14 { return 140 }
  if x = 15 { return 150 }
  if x = 16 { return 160 }
  if x = 17 { return 170 }
  if x = 18 { return 180 }
  if x = 19 { return 190 }
  999
}
def main(a, b) { guard20(a) }
'''

UNIT_CLAMP0 = r'''
def clampLoop(i, n, x, acc) {
  if i >= n { return acc }
  c := if x <? 0 then 0 else x
  clampLoop(i + 1, n, x, acc + c)
}
def main(a, b) { clampLoop(0, a, b, 0) }
'''

UNIT_SETZ_RSI = r'''
def setBpl(i, n, p, a, b, acc) {
  if i >= n { return acc }
  t := p[i]
  x := if t < a then 1 else 0
  setBpl(i + 1, n, p, a, b, acc + x)
}
def main(a, b) { setBpl(0, a, b, 50, 0, 0) }
'''

UNIT_PRINTF = r'''
def main() {
  sys_printf("ok=%d\n", 42)
  0
}
'''


def disasm(src, arch_flags, tmp, tag):
    obj = tmp / f'{tag}.o'
    obj.write_bytes(sp.check_output([str(FIREC), *arch_flags, '--system'], input=src.encode(), timeout=30))
    objdump_bin = shutil.which('llvm-objdump') or shutil.which('objdump')
    if not objdump_bin:
        raise RuntimeError('expected llvm-objdump or objdump on PATH')
    args = [objdump_bin, '-d', str(obj)]
    if '--linux-x64' in arch_flags:
        args.insert(2, '--x86-asm-syntax=intel')
    return obj, sp.check_output(args, text=True, timeout=30)


def elf64_info(path):
    data = path.read_bytes()
    e_phoff, e_shoff = struct.unpack_from('<QQ', data, 32)
    e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from('<HHHHH', data, 54)
    ptypes = [struct.unpack_from('<I', data, e_phoff + i * e_phentsize)[0] for i in range(e_phnum)]
    shstr_off, shstr_sz = struct.unpack_from('<QQ', data, e_shoff + e_shstrndx * e_shentsize + 24)
    shstr = data[shstr_off:shstr_off + shstr_sz]
    snames = []
    for i in range(e_shnum):
        noff, = struct.unpack_from('<I', data, e_shoff + i * e_shentsize)
        snames.append(shstr[noff:shstr.find(b'\0', noff)].decode())
    return ptypes, snames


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

    # 5. Runtime variable / and % stays frame-free on x86-64, in 32 bits if both operands fit.
    _, x_vd = disasm(UNIT_VAR_DIV, ['--linux-x64'], tmp, 'vd_x64')
    x_vd_loop = x_vd.split('\tret')[0]
    divisors = re.findall(r'\tdiv\t(\w+)', x_vd_loop)
    short = [r for r in divisors if r[0] == 'e' or r[-1] == 'd']
    assert 'sub\trsp,' not in x_vd_loop and 0 < len(short) < len(divisors), f'expected frame-free x64 varDiv:\n{x_vd_loop}'

    # 6. `a - (b - 48)` with RHS in destination stays frame-free via NEG + ADD on x86-64.
    _, x_sr = disasm(UNIT_SUB_RHS, ['--linux-x64'], tmp, 'sr_x64')
    x_sr_loop = x_sr.split('\tret')[0]
    assert 'sub\trsp,' not in x_sr_loop and '\tneg\t' in x_sr_loop and '\tadd\t' in x_sr_loop, (
        f'expected frame-free x64 subRhsInDest with neg+add:\n{x_sr_loop}'
    )

    # 7. Static syscall ELF link check with --gc-sections on --linux-x64.
    obj_elf, _ = disasm(UNIT_MOD, ['--linux-x64'], tmp, 'elf_mod')
    runtime, elf = tmp / 'runtime.o', tmp / 'mod_elf'
    gas = runpy.run_path(str(ROOT / 'bootstrap/linux_rt.py'))['GAS']
    if shutil.which('llvm-mc'):
        asm_cmd = ['llvm-mc', '-triple=x86_64-linux-gnu', '-filetype=obj', '-o', str(runtime)]
    elif shutil.which('zig'):
        asm_cmd = ['zig', 'cc', '-target', 'x86_64-linux-gnu', '-c', '-x', 'assembler', '-', '-o', str(runtime)]
    else:
        raise RuntimeError('expected llvm-mc or zig on PATH')
    sp.run(asm_cmd, input=gas, text=True, check=True, timeout=30)
    lld_cmd = ['ld.lld'] if shutil.which('ld.lld') else ['zig', 'ld.lld']
    sp.check_call([*lld_cmd, '-nostdlib', '-static', '-e', '_start', '-z', 'noexecstack',
                   '-z', 'separate-code', '--gc-sections', '--build-id=none', obj_elf, runtime, '-o', elf], timeout=30)
    ptypes, snames = elf64_info(elf)
    assert 3 not in ptypes and 2 not in ptypes, f'unexpected PT_INTERP/PT_DYNAMIC: {ptypes}'
    assert not any(s.startswith('.rodata') for s in snames), f'expected unused printf/.rodata GCd: {snames}'

    # 8. With printf used, .rodata is retained cleanly.
    obj_pf, _ = disasm(UNIT_PRINTF, ['--linux-x64'], tmp, 'elf_pf')
    elf_pf = tmp / 'pf_elf'
    sp.check_call([*lld_cmd, '-nostdlib', '-static', '-e', '_start', '-z', 'noexecstack',
                   '-z', 'separate-code', '--gc-sections', '--build-id=none', obj_pf, runtime, '-o', elf_pf], timeout=30)
    _, snames_pf = elf64_info(elf_pf)
    assert any(s.startswith('.rodata') for s in snames_pf), f'expected .rodata retained when printf used: {snames_pf}'

    # 9. Round 4: non-exponential guard20, conditional inc SETcc+MOVZX+ADD, and clamp0 signed CMP 0.
    obj_g20, _ = disasm(UNIT_GUARD20, ['--linux-x64'], tmp, 'g20_x64')
    assert obj_g20.stat().st_size < 4096, f'guard20 blew up object size: {obj_g20.stat().st_size}'
    _, x_inc = disasm(UNIT_COND_INC, ['--linux-x64'], tmp, 'inc_x64')
    x_inc_loop = x_inc.split('\tret')[1]
    assert 'sub\trsp,' not in x_inc_loop and '\tset' in x_inc_loop and 'movzx' in x_inc_loop, (
        f'expected branchless SETcc+MOVZX+ADD in x64 countLt:\n{x_inc_loop}'
    )
    _, x_cl0 = disasm(UNIT_CLAMP0, ['--linux-x64'], tmp, 'cl0_x64')
    x_cl0_loop = x_cl0.split('\tret')[0]
    assert '8000000000000000' not in x_cl0_loop and 'cmov' in x_cl0_loop, (
        f'expected unbias + cmov in x64 clampLoop:\n{x_cl0_loop}'
    )
    _, x_rsi = disasm(UNIT_SETZ_RSI, ['--linux-x64'], tmp, 'rsi_x64')
    x_rsi_loop = x_rsi.split('\tret')[0]
    assert '\tset' in x_rsi_loop and 'movzx' in x_rsi_loop, (
        f'expected SETcc+MOVZX in x64 setBpl:\n{x_rsi_loop}'
    )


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

        obj3 = tmp / 'r4.o'
        obj3.write_bytes(sp.check_output([str(FIREC), '--system'], input=R4_SRC.encode(), timeout=30))
        exe3 = tmp / 'r4'
        sp.check_call(['/bin/sh', str(ROOT / 'bootstrap/link.sh'), 'program', str(obj3), str(exe3)], timeout=60)
        rc3 = sp.run([str(exe3)], timeout=30).returncode
        if rc3 != 0:
            raise SystemExit(f'FAIL: Round 4 runtime check returned exit code {rc3}')

        check_disasm(tmp)
    print('PASS: loop lowering (nested while, short-circuit !/&&/||, magic div/mod, signed-bias cmp, min/max csel/cmov, static ELF)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
