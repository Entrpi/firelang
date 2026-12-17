"""Verify ARM64 NEON 16-lane word search and IEEE-754 finite-checked FP32 argmax."""
import argparse
import ctypes as ct
import math
from pathlib import Path
import platform
import random
import re
import struct
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'
BAD_U64 = 0xFFFFFFFFFFFFFFFF

PROGRAM = '''
partial def findPrevWord(p: u64, i: u64, lo: u64, target: u64) : u64 :=
  if i <= lo then 0 else
  if rtWord(p + (i - 1) * 4) = target then i else
  findPrevWord(p, i - 1, lo, target)

partial def findPrevZero(p: u64, i: u64, target: u64) : u64 :=
  if i = 0 then 0 else
  let w := rtWord(p + (i - 1) * 4);
  if w = target then i else findPrevZero(p, i - 1, target)

partial def findWord(p: u64, i: u64, n: u64, target: u64) : u64 :=
  if i >= n then n else
  if rtWord(p + i * 4) = target then i else
  findWord(p, i + 1, n, target)

partial def greedyScan(p: u64, i: u64, n: u64, bestKey: u64, bestIdx: u64) : u64 :=
  if i >= n then bestIdx else
  let bits := rtWord(p + i * 4);
  if (bits / 8388608) % 256 = 255 then 18446744073709551615 else
  let key := if bits < 2147483648 then bits + 2147483648 else 4294967296 - bits;
  let win := key > bestKey;
  greedyScan(p, i + 1, n, if win then key else bestKey, if win then i else bestIdx)

partial def main(op: u64, p: u64, a: u64, b: u64, c: u64) : u64 :=
  if op = 0 then findPrevWord(p, a, b, c) else
  if op = 1 then findPrevZero(p, a, b) else
  if op = 2 then findWord(p, a, b, c) else
  greedyScan(p, a, b, c, 99999)
'''


def f32_key(bits: int) -> int:
    return bits + 0x80000000 if bits < 0x80000000 else 0x100000000 - bits


def ref_greedy(bits_list):
    for b in bits_list:
        if (b >> 23) & 0xFF == 0xFF:
            return BAD_U64
    best_idx, best_key = 0, -1
    for i, b in enumerate(bits_list):
        k = f32_key(b)
        if k > best_key:
            best_key = k
            best_idx = i
    return best_idx


def check(compiler=FIREC):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise RuntimeError('check_neon_word.py requires macOS arm64')
    with tempfile.TemporaryDirectory(prefix='fire-neon-word-') as scratch:
        tmp = Path(scratch)
        obj = tmp / 'neon_word.o'
        obj.write_bytes(sp.check_output([compiler, '--macos-arm64', '--system', 'neon_test'],
                                        input=PROGRAM.encode(), timeout=30))
        asm = sp.check_output(['/usr/bin/otool', '-tv', str(obj)], text=True)
        for pat in (
            r'\bldp\tq1, q2, \[x9\]',
            r'\bcmeq\.4s\tv1, v1, v0',
            r'\bfmax\.4s\tv5, v5, v1',
            r'\bfmin\.4s\tv6, v6, v1',
            r'\bfcmgt\.4s\tv16, v1, v0',
            r'\bxtn\.4h\tv1[67], v',
        ):
            assert re.search(pat, asm), f'missing NEON instruction matching {pat}:\n{asm}'

        # Native C caller checking v8..v15 callee-saved preservation + core calls.
        driver = tmp / 'driver.c'
        driver.write_text('''#include <assert.h>
#include <stdint.h>
extern uint64_t neon_test(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);

__attribute__((noinline))
uint64_t call_preserve_simd(uint64_t op, uint64_t p, uint64_t a, uint64_t b, uint64_t c) {
    uint64_t d8 = 0x1111111111110008ULL, d9 = 0x2222222222220009ULL;
    uint64_t d10 = 0x333333333333000aULL, d11 = 0x444444444444000bULL;
    uint64_t d12 = 0x555555555555000cULL, d13 = 0x666666666666000dULL;
    uint64_t d14 = 0x777777777777000eULL, d15 = 0x888888888888000fULL;
    register uint64_t v8 __asm__("d8") = d8;
    register uint64_t v9 __asm__("d9") = d9;
    register uint64_t v10 __asm__("d10") = d10;
    register uint64_t v11 __asm__("d11") = d11;
    register uint64_t v12 __asm__("d12") = d12;
    register uint64_t v13 __asm__("d13") = d13;
    register uint64_t v14 __asm__("d14") = d14;
    register uint64_t v15 __asm__("d15") = d15;
    __asm__ volatile("" : "+w"(v8), "+w"(v9), "+w"(v10), "+w"(v11), "+w"(v12), "+w"(v13), "+w"(v14), "+w"(v15));
    uint64_t out = neon_test(op, p, a, b, c);
    __asm__ volatile("" : "+w"(v8), "+w"(v9), "+w"(v10), "+w"(v11), "+w"(v12), "+w"(v13), "+w"(v14), "+w"(v15));
    uint64_t r8 = v8, r9 = v9, r10 = v10, r11 = v11;
    uint64_t r12 = v12, r13 = v13, r14 = v14, r15 = v15;
    assert(r8 == d8 && r9 == d9 && r10 == d10 && r11 == d11);
    assert(r12 == d12 && r13 == d13 && r14 == d14 && r15 == d15);
    return out;
}
''')
        dylib = tmp / 'neon_test.dylib'
        sp.run(['cc', '-arch', 'arm64', '-O2', '-dynamiclib', str(driver), str(obj), '-o', str(dylib)], check=True)
        lib = ct.CDLL(str(dylib))
        fn = lib.call_preserve_simd
        fn.argtypes = [ct.c_uint64] * 5
        fn.restype = ct.c_uint64

        # 1. Word search tests (backward & forward across every position 0..79 and 16K).
        n = 80
        arr = (ct.c_uint32 * n)()
        addr = ct.addressof(arr)
        for i in range(n):
            arr[i] = 1000 + i
        assert fn(0, addr, n, 0, 999999) == 0
        assert fn(1, addr, n, 999999, 0) == 0
        assert fn(2, addr, 0, n, 999999) == n
        for pos in range(n):
            arr[pos] = 42
            assert fn(0, addr, n, 0, 42) == pos + 1
            assert fn(1, addr, n, 42, 0) == pos + 1
            assert fn(2, addr, 0, n, 42) == pos
            # Bounded lo: ignored if pos < lo
            assert fn(0, addr, n, pos + 1, 42) == 0
            assert fn(0, addr, n, pos, 42) == pos + 1
            arr[pos] = 1000 + pos

        # Multiple matches: backward picks rightmost, forward picks leftmost.
        arr[5] = 777
        arr[47] = 777
        assert fn(0, addr, n, 0, 777) == 48
        assert fn(2, addr, 0, n, 777) == 5

        # Large 16K word search.
        big_u32 = (ct.c_uint32 * 16384)()
        for i in range(16384):
            big_u32[i] = i + 10
        assert fn(0, ct.addressof(big_u32), 16384, 5, 9999999) == 0
        big_u32[17] = 555555
        assert fn(0, ct.addressof(big_u32), 16384, 5, 555555) == 18
        assert fn(2, ct.addressof(big_u32), 0, 16384, 555555) == 17

        # 2. Greedy FP32 argmax exhaustive tests.
        rng = random.Random(2026)
        fbuf = (ct.c_uint32 * 97)()
        faddr = ct.addressof(fbuf)
        for length in range(1, 98):
            bits = []
            for k in range(length):
                b = rng.getrandbits(32)
                if (b & 0x7F800000) == 0x7F800000:
                    b ^= 0x00800000
                fbuf[k] = b
                bits.append(b)
            assert fn(3, faddr, 0, length, 0) == ref_greedy(bits)
            # Exhaustive single winner at every position across all -100.0f.
            neg100 = struct.unpack('<I', struct.pack('<f', -100.0))[0]
            neg1 = struct.unpack('<I', struct.pack('<f', -1.0))[0]
            for winner in range(length):
                for k in range(length):
                    fbuf[k] = neg100
                fbuf[winner] = neg1
                assert fn(3, faddr, 0, length, 0) == winner

        # Non-finite IEEE values at every single position 0..64.
        invalids = [0x7FC00000, 0xFFC00000, 0x7F800000, 0xFF800000, 0x7F800001, 0xFF800001]
        one = struct.unpack('<I', struct.pack('<f', 1.0))[0]
        nbuf = (ct.c_uint32 * 65)()
        naddr = ct.addressof(nbuf)
        for bad in invalids:
            for length in range(1, 66):
                for pos in range(length):
                    for k in range(length):
                        nbuf[k] = one
                    nbuf[pos] = bad
                    assert fn(3, naddr, 0, length, 0) == BAD_U64

        # Special float semantics: -0.0 == +0.0 tie, +/-FLT_MAX, +/-FLT_TRUE_MIN.
        for k in range(49):
            nbuf[k] = 0x80000000  # -0.0
        nbuf[16] = 0x00000000  # +0.0
        nbuf[48] = 0x00000000
        assert fn(3, naddr, 0, 49, 0) == 0  # earliest wins even when -0.0 precedes +0.0

        for k in range(49):
            nbuf[k] = 0x80000001  # -FLT_TRUE_MIN (negative subnormal)
        nbuf[32] = 0x00000001  # +FLT_TRUE_MIN
        assert fn(3, naddr, 0, 49, 0) == 32

        for k in range(49):
            nbuf[k] = 0xFF7FFFFF  # -FLT_MAX
        assert fn(3, naddr, 0, 49, 0) == 0
        nbuf[31] = 0x7F7FFFFF  # +FLT_MAX
        nbuf[32] = 0x7F7FFFFF
        assert fn(3, naddr, 0, 49, 0) == 31

        # Pre-seeded bestKey (nonzero): negative key, positive key, and out-of-range key.
        nbuf[0] = struct.unpack('<I', struct.pack('<f', -50.0))[0]
        for k in range(1, 49):
            nbuf[k] = struct.unpack('<I', struct.pack('<f', -10.0))[0]
        assert fn(3, naddr, 1, 49, f32_key(struct.unpack('<I', struct.pack('<f', -5.0))[0])) == 99999
        nbuf[35] = struct.unpack('<I', struct.pack('<f', -2.0))[0]
        assert fn(3, naddr, 1, 49, f32_key(struct.unpack('<I', struct.pack('<f', -5.0))[0])) == 35
        assert fn(3, naddr, 1, 49, 42) == 35  # bestKey=42 (< MIN finite key) fallback updates to 35 (-2.0)
        assert fn(3, naddr, 1, 49, 1 << 32) == 99999  # bestKey=2^32 (> MAX finite key) fallback preserves bestIdx

        # Full Flint 150,144-vocab test + tail NaN rejection.
        vocab = (ct.c_uint32 * 150144)()
        vaddr = ct.addressof(vocab)
        neg20 = struct.unpack('<I', struct.pack('<f', -20.0))[0]
        pos5 = struct.unpack('<I', struct.pack('<f', 5.0))[0]
        pos6 = struct.unpack('<I', struct.pack('<f', 6.0))[0]
        for k in range(150144):
            vocab[k] = neg20
        vocab[131071] = pos5
        vocab[131072] = pos5
        vocab[150143] = pos5
        assert fn(3, vaddr, 0, 150144, 0) == 131071
        vocab[150143] = pos6
        assert fn(3, vaddr, 0, 150144, 0) == 150143
        vocab[150140] = 0x7FC00001
        assert fn(3, vaddr, 0, 150144, 0) == BAD_U64

    print('PASS: ARM64 NEON word search and IEEE-754 finite FP32 argmax verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('compiler', nargs='?', type=Path, default=FIREC)
    check(parser.parse_args().compiler)
