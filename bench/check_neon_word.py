"""Verify ARM64 NEON 32-lane word search, 32-float FP32 argmax, and 4-lane prefix accept."""
import argparse
import ctypes as ct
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

partial def nextGeF32(p: u64, i: u64, n: u64, threshKey: u64) : u64 :=
  if i >= n then n else
  let bits := rtWord(p + i * 4);
  let key := if bits < 2147483648 then bits + 2147483648 else 4294967296 - bits;
  if key >= threshKey then i else nextGeF32(p, i + 1, n, threshKey)

partial def main(op: u64, p: u64, a: u64, b: u64, c: u64) : u64 :=
  if op = 0 then findPrevWord(p, a, b, c) else
  if op = 1 then findPrevZero(p, a, b) else
  if op = 2 then findWord(p, a, b, c) else
  if op = 4 then nextGeF32(p, a, b, c) else
  greedyScan(p, a, b, c, 99999)
'''

ACCEPT_PROGRAM = '''
partial def acceptLoop(proposed: u64, afterEach: u64, eosEnc: u64, limit: u64, budget: u64, idx: u64, expected: u64) : u64 :=
  if idx >= limit then (
    if idx < budget then
      expected + idx * 4294967296 + 1099511627776 + (if expected = eosEnc then 2199023255552 else 0)
    else idx * 4294967296) else
  let token := rtWord(proposed + idx * 4);
  if token != expected then
    expected + idx * 4294967296 + 1099511627776 + (if expected = eosEnc then 2199023255552 else 0) else
  if token = eosEnc then
    (idx + 1) * 4294967296 + 2199023255552 else
  acceptLoop(proposed, afterEach, eosEnc, limit, budget, idx + 1, rtWord(afterEach + idx * 4))

partial def main(proposed: u64, afterEach: u64, eosEnc: u64, limit: u64, budget: u64, idx: u64, expected: u64) : u64 :=
  acceptLoop(proposed, afterEach, eosEnc, limit, budget, idx, expected)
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


def ref_accept(proposed, after_each, eos_enc, limit, budget, expected):
    idx = 0
    while idx < limit:
        tok = proposed[idx]
        if tok != expected:
            eos = 1 if expected == eos_enc else 0
            return (idx, 1, expected, eos)
        idx += 1
        if tok == eos_enc:
            return (idx, 0, 0, 1)
        expected = after_each[idx - 1]
    if idx < budget:
        eos = 1 if expected == eos_enc else 0
        return (idx, 1, expected, eos)
    return (idx, 0, 0, 0)


def unpack_accept(val: int):
    return (
        (val >> 32) & 0xFF,
        (val >> 40) & 1,
        val & 0xFFFFFFFF if ((val >> 40) & 1) else 0,
        (val >> 41) & 1,
    )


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
            r'\bldp\tq20, q21, \[x9, #0x40\]',
            r'\bcmeq\.4s\tv1, v1, v0',
            r'\bshrn\.8b\tv',
            r'\bclz\tx10, x10',
            r'\brbit\tx10, x10',
            r'\bfmax\.4s\tv5, v5, v16',
            r'\bumax\.4s\tv24, v1, v2',
            r'\bumaxv\.4s\ts6, v6',
            r'\bfcmgt\.4s\tv17, v16, v0',
            r'\bfcmgt\.4s\tv1, v0, v1',
            r'\bfcmgt\.4s\tv20, v0, v20',
            r'\band\.16b\tv18, v5, v16',
            r'\bmvn\.16b\tv18, v18',
            r'\bmvn\tx10, x10',
        ):
            assert re.search(pat, asm), f'missing NEON instruction matching {pat}:\n{asm}'

        acc_obj = tmp / 'neon_accept.o'
        acc_obj.write_bytes(sp.check_output([compiler, '--macos-arm64', '--system', 'neon_accept_test'],
                                            input=ACCEPT_PROGRAM.encode(), timeout=30))
        acc_asm = sp.check_output(['/usr/bin/otool', '-tv', str(acc_obj)], text=True)
        for pat in (
            r'\bcmeq\.4s\tv3, v1, v2',
            r'\bbic\.16b\tv3, v3, v4',
            r'\brbit\tx10, x10',
            r'\bclz\tx10, x10',
        ):
            assert re.search(pat, acc_asm), f'missing NEON accept instruction matching {pat}:\n{acc_asm}'

        driver = tmp / 'driver.c'
        driver.write_text('''#include <assert.h>
#include <stdint.h>
extern uint64_t neon_test(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
extern uint64_t neon_accept_test(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);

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

__attribute__((noinline))
uint64_t call_preserve_accept(uint64_t p, uint64_t q, uint64_t s, uint64_t lim, uint64_t bud, uint64_t idx, uint64_t exp) {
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
    uint64_t out = neon_accept_test(p, q, s, lim, bud, idx, exp);
    __asm__ volatile("" : "+w"(v8), "+w"(v9), "+w"(v10), "+w"(v11), "+w"(v12), "+w"(v13), "+w"(v14), "+w"(v15));
    uint64_t r8 = v8, r9 = v9, r10 = v10, r11 = v11;
    uint64_t r12 = v12, r13 = v13, r14 = v14, r15 = v15;
    assert(r8 == d8 && r9 == d9 && r10 == d10 && r11 == d11);
    assert(r12 == d12 && r13 == d13 && r14 == d14 && r15 == d15);
    return out;
}
''')
        dylib = tmp / 'neon_test.dylib'
        sp.run(['cc', '-arch', 'arm64', '-O2', '-dynamiclib', str(driver), str(obj), str(acc_obj), '-o', str(dylib)], check=True)
        lib = ct.CDLL(str(dylib))
        fn = lib.call_preserve_simd
        fn.argtypes = [ct.c_uint64] * 5
        fn.restype = ct.c_uint64
        afn = lib.call_preserve_accept
        afn.argtypes = [ct.c_uint64] * 7
        afn.restype = ct.c_uint64

        # 1. Word search tests (0..129 lengths, every position, upper/lower half hits, 16K).
        for n in (64, 80, 129):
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
                assert fn(0, addr, n, pos + 1, 42) == 0
                assert fn(0, addr, n, pos, 42) == pos + 1
                arr[pos] = 1000 + pos

            # Multiple hits inside the same 32-word block (lower-16 vs upper-16, and within same half).
            arr[3] = 777
            arr[29] = 777
            assert fn(0, addr, n, 0, 777) == 30
            assert fn(2, addr, 0, n, 777) == 3
            arr[3] = 1003
            arr[29] = 1029
            arr[2] = 777
            arr[14] = 777
            assert fn(0, addr, n, 0, 777) == 15
            assert fn(2, addr, 0, n, 777) == 2

        big_u32 = (ct.c_uint32 * 16384)()
        for i in range(16384):
            big_u32[i] = i + 10
        assert fn(0, ct.addressof(big_u32), 16384, 5, 9999999) == 0
        big_u32[17] = 555555
        big_u32[16380] = 666666
        assert fn(0, ct.addressof(big_u32), 16384, 5, 555555) == 18
        assert fn(2, ct.addressof(big_u32), 0, 16384, 555555) == 17
        assert fn(0, ct.addressof(big_u32), 16384, 5, 666666) == 16381
        assert fn(2, ct.addressof(big_u32), 0, 16384, 666666) == 16380

        # 2. Greedy FP32 argmax exhaustive tests across 32-float boundaries (1..129).
        rng = random.Random(2026)
        fbuf = (ct.c_uint32 * 129)()
        faddr = ct.addressof(fbuf)
        neg100 = struct.unpack('<I', struct.pack('<f', -100.0))[0]
        neg1 = struct.unpack('<I', struct.pack('<f', -1.0))[0]
        for length in range(1, 130):
            bits = []
            for k in range(length):
                b = rng.getrandbits(32)
                if (b & 0x7F800000) == 0x7F800000:
                    b ^= 0x00800000
                fbuf[k] = b
                bits.append(b)
            assert fn(3, faddr, 0, length, 0) == ref_greedy(bits)
            if length <= 70 or length in (96, 97, 127, 128, 129):
                for winner in range(length):
                    for k in range(length):
                        fbuf[k] = neg100
                    fbuf[winner] = neg1
                    assert fn(3, faddr, 0, length, 0) == winner

        # Non-finite IEEE values (+qNaN, -qNaN, +Inf, -Inf, +sNaN, -sNaN) at every position 0..99.
        invalids = [0x7FC00000, 0xFFC00000, 0x7F800000, 0xFF800000, 0x7F800001, 0xFF800001]
        one = struct.unpack('<I', struct.pack('<f', 1.0))[0]
        nbuf = (ct.c_uint32 * 100)()
        naddr = ct.addressof(nbuf)
        for bad in invalids:
            for length in list(range(1, 67)) + [96, 97, 100]:
                for pos in range(length):
                    for k in range(length):
                        nbuf[k] = one
                    nbuf[pos] = bad
                    assert fn(3, naddr, 0, length, 0) == BAD_U64

        # Special float semantics + negative-only arrays through loop32.
        for k in range(97):
            nbuf[k] = 0x80000000  # -0.0
        nbuf[16] = 0x00000000  # +0.0
        nbuf[64] = 0x00000000
        assert fn(3, naddr, 0, 97, 0) == 0

        for k in range(97):
            nbuf[k] = 0x80000001  # -FLT_TRUE_MIN
        nbuf[65] = 0x00000001  # +FLT_TRUE_MIN
        assert fn(3, naddr, 0, 97, 0) == 65

        for k in range(97):
            nbuf[k] = 0xFF7FFFFF  # -FLT_MAX
        assert fn(3, naddr, 0, 97, 0) == 0
        nbuf[63] = 0x7F7FFFFF  # +FLT_MAX
        nbuf[64] = 0x7F7FFFFF
        assert fn(3, naddr, 0, 97, 0) == 63

        nbuf[0] = struct.unpack('<I', struct.pack('<f', -50.0))[0]
        for k in range(1, 65):
            nbuf[k] = struct.unpack('<I', struct.pack('<f', -10.0))[0]
        assert fn(3, naddr, 1, 65, f32_key(struct.unpack('<I', struct.pack('<f', -5.0))[0])) == 99999
        nbuf[35] = struct.unpack('<I', struct.pack('<f', -2.0))[0]
        assert fn(3, naddr, 1, 65, f32_key(struct.unpack('<I', struct.pack('<f', -5.0))[0])) == 35
        assert fn(3, naddr, 1, 65, 42) == 35
        assert fn(3, naddr, 1, 65, 1 << 32) == 99999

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
        vocab[150140] = 0xFF800000  # -Inf in tail
        assert fn(3, vaddr, 0, 150144, 0) == BAD_U64
        vocab[150140] = neg20
        vocab[70003] = 0xFF800000  # -Inf inside loop32 body
        assert fn(3, vaddr, 0, 150144, 0) == BAD_U64

        # 2b. 32-float NEON nextGeF32 threshold scan across lanes, tails, -0.0, NaN/Inf, and boundary keys.
        thresh_neg10 = f32_key(struct.unpack('<I', struct.pack('<f', -10.0))[0])
        thresh_pos4 = f32_key(struct.unpack('<I', struct.pack('<f', 4.0))[0])
        vocab[70003] = neg20
        vocab[131071] = neg20
        vocab[131072] = neg20
        vocab[150143] = neg20
        assert fn(4, vaddr, 0, 150144, thresh_pos4) == 150144
        vocab[131071] = pos5
        vocab[131072] = pos5
        assert fn(4, vaddr, 0, 150144, thresh_pos4) == 131071
        assert fn(4, vaddr, 131072, 150144, thresh_pos4) == 131072
        ge_buf = (ct.c_uint32 * 97)()
        gaddr = ct.addressof(ge_buf)
        for pos in range(97):
            for k in range(97):
                ge_buf[k] = neg100
            ge_buf[pos] = neg1
            assert fn(4, gaddr, 0, 97, thresh_neg10) == pos
        for k in range(97):
            ge_buf[k] = neg100
        ge_buf[5] = neg1
        ge_buf[29] = neg1
        assert fn(4, gaddr, 0, 97, thresh_neg10) == 5
        assert fn(4, gaddr, 6, 97, thresh_neg10) == 29
        for k in range(97):
            ge_buf[k] = neg1
        ge_buf[40] = 0x80000000  # -0.0 matches thresh +0.0
        assert fn(4, gaddr, 0, 97, 2147483648) == 40
        for tk in (0, 8388608, 8388609, 2147483648, 4286578687, 4286578688, BAD_U64):
            for k in range(65):
                ge_buf[k] = neg100
            ge_buf[41] = 0xFF800000  # -Inf
            ge_buf[42] = 0xFFC00000  # -qNaN (key = 0x400000 < 8388609)
            ge_buf[43] = 0x7F7FFFFF  # +FLT_MAX
            ge_buf[44] = 0x7FC00000  # +qNaN
            expected = next((i for i in range(65) if f32_key(ge_buf[i]) >= tk), 65)
            assert fn(4, gaddr, 0, 65, tk) == expected, (tk, expected)

        # 3. 4-lane NEON acceptLoop tests across lengths 0..40.
        prop = (ct.c_uint32 * 40)()
        aft = (ct.c_uint32 * 40)()
        paddr, qaddr = ct.addressof(prop), ct.addressof(aft)
        for length in range(0, 41):
            for k in range(length):
                prop[k] = (k + 1) * 10
                aft[k] = (k + 2) * 10
            exp0 = 10
            for budget in (0, length - 1 if length > 0 else 0, length, length + 5):
                lim = min(length, budget)
                got = unpack_accept(afn(paddr, qaddr, BAD_U64, lim, budget, 0, exp0))
                want = ref_accept(list(prop[:length]), list(aft[:length]), BAD_U64, lim, budget, exp0)
                assert got == want, (length, budget, got, want)
            # Mismatch at every position 0..length-1.
            for mpos in range(length):
                if mpos == 0:
                    exp_test = 999
                else:
                    exp_test = exp0
                    aft[mpos - 1] = 999
                got = unpack_accept(afn(paddr, qaddr, BAD_U64, length, length + 5, 0, exp_test))
                want = ref_accept(list(prop[:length]), list(aft[:length]), BAD_U64, length, length + 5, exp_test)
                assert got == want, (length, mpos, got, want)
                if mpos > 0:
                    aft[mpos - 1] = (mpos + 1) * 10
            # EOS at every position 0..length-1 (and bonus when all accepted).
            for epos in range(length):
                eos_tok = (epos + 1) * 10
                got = unpack_accept(afn(paddr, qaddr, eos_tok, length, length + 5, 0, exp0))
                want = ref_accept(list(prop[:length]), list(aft[:length]), eos_tok, length, length + 5, exp0)
                assert got == want, (length, epos, got, want)
            # No-EOS mode (UINT64_MAX) when real tokens contain 0xFFFFFFFF!
            if length >= 8:
                prop[6] = 0xFFFFFFFF
                aft[5] = 0xFFFFFFFF
                got = unpack_accept(afn(paddr, qaddr, BAD_U64, length, length + 5, 0, exp0))
                want = ref_accept(list(prop[:length]), list(aft[:length]), BAD_U64, length, length + 5, exp0)
                assert got == want, ('u32_max', length, got, want)

    print('PASS: ARM64 NEON 32-word search, 32-float argmax, and 4-lane accept verified')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('compiler', nargs='?', type=Path, default=FIREC)
    check(parser.parse_args().compiler)
