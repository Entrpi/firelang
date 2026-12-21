#!/usr/bin/env python3
"""Cross-OS SIMD verification, disassembly audit, differential fuzz, and benchmark.

Covers:
  - Stage 1 (--system vs --system-scalar): sys_bytesum, sys_find, sys_word_search
  - Stage 2 checked (--lib vs --lib-reference) and standalone (default vs --reference):
    byteFind, byteFindEither, byteEqual, byteFill64
  - All 6 targets: macos-arm64, linux-arm64, windows-arm64,
                   macos-x64, linux-x64, windows-x64
  - Header & .text/__text validation for Mach-O 64, ELF64, and PE/COFF
  - SIMD instruction checks (SSE2 on x64, NEON on ARM64), scalar oracle check,
    and Win64 nonvolatile XMM6..XMM15 clobber check
  - Differential fuzz + adversarial boundary tests natively on macos-arm64 and
    via Rosetta 2 (`arch -x86_64`) on macos-x64
  - Optional --benchmark timing table (scalar vs SIMD on ARM64 and Rosetta x64)
"""
from __future__ import annotations

import argparse
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIREC = ROOT / '.fire-build' / 'firec'

TARGETS = (
    'macos-arm64',
    'linux-arm64',
    'windows-arm64',
    'macos-x64',
    'linux-x64',
    'windows-x64',
)
X64_TARGETS = ('macos-x64', 'linux-x64', 'windows-x64')
ARM64_TARGETS = ('macos-arm64', 'linux-arm64', 'windows-arm64')

SYS_KERNELS = {
    'sys_bytesum': '''
partial def main(p: u64, stop: u64, s0: u64) : u64 :=
  if p = stop then s0 else main(p + 1, stop, s0 + rtByte(p))
''',
    'sys_find': '''
partial def sysByteFind(p: u64, i: u64, stop: u64, target: u64) : u64 :=
  if i >= stop then stop else
  if rtByte(p + i) = target then i else
  sysByteFind(p, i + 1, stop, target)

partial def main(p: u64, i: u64, stop: u64, target: u64) : u64 :=
  sysByteFind(p, i, stop, target)
''',
    'sys_word_search': '''
partial def main(p: u64, i: u64, n: u64, target: u64) : u64 :=
  if i >= n then n else
  if rtWord(p + i * 4) = target then i else
  main(p, i + 1, n, target)
''',
}

LIB_KERNELS = {
    'find': '''
partial def byteFind(buf: Bytes, i: u64, stop: u64, target: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then stop else
  if byteGet(buf, i) = target then i else
  byteFind(buf, i + 1, stop, target)

partial def main(buf: Bytes, i: u64, stop: u64, target: u64) : u64 :=
  byteFind(buf, i, stop, target)
''',
    'find_either': '''
partial def byteFindEither(buf: Bytes, i: u64, stop: u64, b0: u64, b1: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then stop else
  if byteGet(buf, i) = b0 || byteGet(buf, i) = b1 then i else
  byteFindEither(buf, i + 1, stop, b0, b1)

partial def main(buf: Bytes, i: u64, stop: u64, b0: u64, b1: u64) : u64 :=
  byteFindEither(buf, i, stop, b0, b1)
''',
    'equal': '''
partial def byteEqual(a: Bytes, aOff: u64, b: Bytes, bOff: u64, n: u64) : bool :=
  if n = 0 then true else
  if aOff >= byteLen(a) || bOff >= byteLen(b) then false else
  if byteGet(a, aOff) != byteGet(b, bOff) then false else
  byteEqual(a, aOff + 1, b, bOff + 1, n - 1)

partial def main(a: Bytes, aOff: u64, b: Bytes, bOff: u64, n: u64) : bool :=
  byteEqual(a, aOff, b, bOff, n)
''',
    'fill64': '''
partial def byteFill64(buf: MutBytes, off: u64, endOff: u64, val: u64) : u64 :=
  if off > endOff || endOff - off < 8 || endOff > byteLen(buf) then off else
  let w := byteSet64(buf, off, val);
  byteFill64(buf, off + 8, endOff, val)

partial def main(buf: MutBytes, off: u64, endOff: u64, val: u64) : u64 :=
  byteFill64(buf, off, endOff, val)
''',
}

STANDALONE_FIRE = '''
partial def byteFind(buf: Bytes, i: u64, stop: u64, target: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then stop else
  if byteGet(buf, i) = target then i else
  byteFind(buf, i + 1, stop, target)

partial def byteFindEither(buf: Bytes, i: u64, stop: u64, b0: u64, b1: u64) : u64 :=
  if i >= stop || i >= byteLen(buf) then stop else
  if byteGet(buf, i) = b0 || byteGet(buf, i) = b1 then i else
  byteFindEither(buf, i + 1, stop, b0, b1)

partial def byteEqual(a: Bytes, aOff: u64, b: Bytes, bOff: u64, n: u64) : bool :=
  if n = 0 then true else
  if aOff >= byteLen(a) || bOff >= byteLen(b) then false else
  if byteGet(a, aOff) != byteGet(b, bOff) then false else
  byteEqual(a, aOff + 1, b, bOff + 1, n - 1)

partial def main() : u64 :=
  let s := lit("0123456789abcdef0123456789abcdefX");
  let a := byteFind(s, 0, byteLen(s), 88);
  let b := byteFindEither(s, 0, byteLen(s), 89, 88);
  let eq := if byteEqual(s, 0, s, 16, 16) then 1 else 0;
  if a <= 100 && b <= 100 then a + b + eq else 0
'''

EXPECTED_X64_SIMD = {
    'sys_bytesum': ('movdqu', 'paddw'),
    'find': ('pcmpeqb', 'pmovmskb'),
    'find_either': ('pcmpeqb', 'por', 'pmovmskb'),
    'equal': ('pcmpeqb', 'pmovmskb'),
}
EXPECTED_ARM64_SIMD = {
    'sys_word_search': ('cmeq', 'xtn', 'shrn'),
    'find': ('cmeq', 'umaxv', 'shrn'),
    'find_either': ('cmeq', 'orr', 'umaxv', 'shrn'),
    'equal': ('cmeq', 'uminv'),
}
SCALAR_FORBIDDEN_X64 = ('pcmpeqb', 'pmovmskb')
SCALAR_FORBIDDEN_ARM64 = ('cmeq', 'umaxv', 'uminv')
XMM_NONVOL_RE = re.compile(r'(?:%|\b)xmm(?:[6-9]|1[0-5])\b', re.I)

DIFF_C = r'''
#include <assert.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct { uint64_t value; uint64_t ok; } FireResult;
typedef struct { const uint8_t *ptr; uint64_t len; } Bytes;
typedef struct { uint8_t *ptr; uint64_t len; } MutBytes;

extern FireResult simd_find(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t target);
extern FireResult ref_find(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t target);
extern FireResult simd_find_either(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t b0, uint64_t b1);
extern FireResult ref_find_either(const Bytes *buf, uint64_t i, uint64_t stop, uint64_t b0, uint64_t b1);
extern FireResult simd_equal(const Bytes *a, uint64_t aOff, const Bytes *b, uint64_t bOff, uint64_t n);
extern FireResult ref_equal(const Bytes *a, uint64_t aOff, const Bytes *b, uint64_t bOff, uint64_t n);
extern FireResult simd_fill64(MutBytes *buf, uint64_t off, uint64_t endOff, uint64_t val);
extern FireResult ref_fill64(MutBytes *buf, uint64_t off, uint64_t endOff, uint64_t val);

extern uint64_t sys_bytesum(uint64_t p, uint64_t stop, uint64_t s0);
extern uint64_t sys_find(uint64_t p, uint64_t i, uint64_t stop, uint64_t target);
extern uint64_t sys_word_search(uint64_t p, uint64_t i, uint64_t n, uint64_t target);

typedef uint64_t (*bytesum_fn)(uint64_t, uint64_t, uint64_t);
typedef uint64_t (*sysfind_fn)(uint64_t, uint64_t, uint64_t, uint64_t);
typedef uint64_t (*sysws_fn)(uint64_t, uint64_t, uint64_t, uint64_t);

static uint64_t rng = 0xd1b54a32d192ed03ULL;
static uint64_t next64(void) {
    rng ^= rng >> 12;
    rng ^= rng << 25;
    rng ^= rng >> 27;
    return rng * 0x2545F4914F6CDD1DULL;
}

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

static void check_sys(bytesum_fn ref_sum, sysfind_fn ref_sfind, sysws_fn ref_ws) {
    uint8_t buf[300];
    for (size_t i = 0; i < sizeof(buf); i++) buf[i] = (uint8_t)((i * 37 + 13) & 0xff);

    for (size_t len = 0; len <= 260; len++) {
        for (size_t align = 0; align < 16 && align + len <= sizeof(buf); align += 5) {
            uint64_t p = (uint64_t)(buf + align);
            uint64_t seed = (len & 1) ? 0xFFFFFFFFFFFFFFF0ULL : 17ULL;
            uint64_t got = sys_bytesum(p, p + len, seed);
            uint64_t exp = ref_sum(p, p + len, seed);
            assert(got == exp);
        }
    }

    size_t hits[] = {0, 7, 15, 16, 31, 32, 63, 64};
    for (size_t len = 0; len <= 131; len++) {
        for (size_t align = 0; align < 16 && align + len <= sizeof(buf); align += 3) {
            uint8_t *p = buf + align;
            memset(p, 'a', len);
            if (len > 0) p[len - 1] = 'Z';
            uint64_t stops[] = {0, len > 0 ? len - 1 : 0, len};
            uint64_t tgts[] = {'Z', 'q', 256, 300};
            for (int si = 0; si < 3; si++) {
                for (int ti = 0; ti < 4; ti++) {
                    assert(sys_find((uint64_t)p, 0, stops[si], tgts[ti]) ==
                           ref_sfind((uint64_t)p, 0, stops[si], tgts[ti]));
                }
            }
            for (size_t hi = 0; hi < sizeof(hits) / sizeof(hits[0]); hi++) {
                size_t h = hits[hi];
                if (h >= len) continue;
                memset(p, 'a', len);
                p[h] = 'Z';
                assert(sys_find((uint64_t)p, 0, h, 'Z') == h);
                assert(sys_find((uint64_t)p, 0, h + 1, 'Z') == h);
                assert(sys_find((uint64_t)p, 0, len, 'Z') == h);
                assert(sys_find((uint64_t)p, 0, len, 256) == len);
                assert(sys_find((uint64_t)p, 0, len, 300) == len);
            }
        }
    }

    uint32_t words[140];
    for (size_t i = 0; i < 140; i++) words[i] = (uint32_t)(1000 + i);
    for (size_t n = 0; n <= 131; n += (n < 40 ? 1 : 13)) {
        assert(sys_word_search((uint64_t)words, 0, n, 999999) ==
               ref_ws((uint64_t)words, 0, n, 999999));
        if (n > 0) {
            words[n - 1] = 42;
            assert(sys_word_search((uint64_t)words, 0, n, 42) ==
                   ref_ws((uint64_t)words, 0, n, 42));
            words[n - 1] = (uint32_t)(1000 + n - 1);
        }
    }
}

static void check_find_and_either(void) {
    uint8_t buf[300];
    Bytes empty = { NULL, 0 };
    uint64_t wide_tgts[] = {0, '\n', 256, 300, UINT64_MAX};
    for (int ti = 0; ti < 5; ti++) {
        FireResult a = simd_find(&empty, 0, 10, wide_tgts[ti]);
        FireResult c = ref_find(&empty, 0, 10, wide_tgts[ti]);
        assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
        FireResult ae = simd_find_either(&empty, 0, 10, wide_tgts[ti], 300);
        FireResult ce = ref_find_either(&empty, 0, 10, wide_tgts[ti], 300);
        assert(ae.ok == 1 && ce.ok == 1 && ae.value == ce.value);
    }

    size_t hits[] = {0, 7, 15, 16, 31, 32, 63, 64};
    for (size_t len = 0; len <= 131; len++) {
        for (size_t align = 0; align < 16; align++) {
            uint8_t *p = buf + align;
            Bytes b = { p, len };
            memset(p, 'a', len);
            if (len > 0) p[0] = 0;

            /* Wide targets > 255 must never match byte 0 or 'a' */
            uint64_t tgts[] = {0, 'a', 'z', 256, 256 + 'a', 300, UINT64_MAX};
            uint64_t stops[] = {0, len > 0 ? len - 1 : 0, len, len + 7, UINT64_MAX};
            for (int si = 0; si < 5; si++) {
                for (int ti = 0; ti < 7; ti++) {
                    FireResult a = simd_find(&b, 0, stops[si], tgts[ti]);
                    FireResult c = ref_find(&b, 0, stops[si], tgts[ti]);
                    assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
                }
                FireResult ae0 = simd_find_either(&b, 0, stops[si], 256, 300);
                FireResult ce0 = ref_find_either(&b, 0, stops[si], 256, 300);
                assert(ae0.ok == 1 && ce0.ok == 1 && ae0.value == ce0.value);
                FireResult ae1 = simd_find_either(&b, 0, stops[si], 256, 'a');
                FireResult ce1 = ref_find_either(&b, 0, stops[si], 256, 'a');
                assert(ae1.ok == 1 && ce1.ok == 1 && ae1.value == ce1.value);
            }

            /* Adversarial hits at lane 0, 7, 15, 16, ..., stop-1, stop, stop+1 */
            if (len > 0) {
                for (size_t hi = 0; hi < sizeof(hits) / sizeof(hits[0]); hi++) {
                    size_t h = hits[hi];
                    if (h >= len) continue;
                    memset(p, 'a', len);
                    p[h] = '\n';
                    uint64_t hstops[] = {h > 0 ? h - 1 : 0, h, h + 1, len, len + 10};
                    for (int si = 0; si < 5; si++) {
                        FireResult a = simd_find(&b, 0, hstops[si], '\n');
                        FireResult c = ref_find(&b, 0, hstops[si], '\n');
                        assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
                        FireResult ae = simd_find_either(&b, 0, hstops[si], ',', '\n');
                        FireResult ce = ref_find_either(&b, 0, hstops[si], ',', '\n');
                        assert(ae.ok == 1 && ce.ok == 1 && ae.value == ce.value);
                    }
                    p[h] = ',';
                    if (h + 1 < len) p[h + 1] = '\n';
                    for (int si = 0; si < 5; si++) {
                        FireResult ae = simd_find_either(&b, 0, hstops[si], ',', '\n');
                        FireResult ce = ref_find_either(&b, 0, hstops[si], ',', '\n');
                        assert(ae.ok == 1 && ce.ok == 1 && ae.value == ce.value);
                    }
                }
            }
        }
    }

    for (int trial = 0; trial < 1500; trial++) {
        size_t len = (size_t)(next64() % 220);
        size_t align = (size_t)(next64() % 16);
        uint8_t *p = buf + align;
        for (size_t k = 0; k < len; k++) p[k] = (uint8_t)(next64() & 0xff);
        Bytes b = { p, len };
        uint64_t i = next64() % (len + 6);
        uint64_t stop = (trial % 7 == 0) ? UINT64_MAX : (next64() % (len + 12));
        uint64_t t0 = (trial % 8 == 0) ? (256 + (next64() & 0xff)) : (next64() & 0xff);
        uint64_t t1 = (trial % 9 == 0) ? (256 + (next64() & 0xff)) : (next64() & 0xff);
        FireResult a = simd_find(&b, i, stop, t0);
        FireResult c = ref_find(&b, i, stop, t0);
        assert(a.ok == 1 && c.ok == 1 && a.value == c.value);
        FireResult ae = simd_find_either(&b, i, stop, t0, t1);
        FireResult ce = ref_find_either(&b, i, stop, t0, t1);
        assert(ae.ok == 1 && ce.ok == 1 && ae.value == ce.value);
    }
}

static void check_equal_and_fill64(void) {
    uint8_t a[320], b[320];
    uint8_t f1[320], f2[320];
    for (size_t i = 0; i < sizeof(a); i++) a[i] = (uint8_t)(next64() & 0xff);

    for (size_t len = 0; len <= 131; len++) {
        for (size_t ao = 0; ao < 16; ao += 5) {
            for (size_t bo = 0; bo < 16; bo += 5) {
                memcpy(b + bo, a + ao, len);
                Bytes ba = { a, 240 }, bb = { b, 240 };
                FireResult eq = simd_equal(&ba, ao, &bb, bo, len);
                FireResult rq = ref_equal(&ba, ao, &bb, bo, len);
                assert(eq.ok == 1 && rq.ok == 1 && eq.value == rq.value && eq.value == 1);
                if (len > 0) {
                    /* Mutation right past n must not affect equality */
                    b[bo + len] ^= 0xAA;
                    assert(simd_equal(&ba, ao, &bb, bo, len).value == 1);
                    b[bo + len] ^= 0xAA;

                    size_t flips[] = {0, 7, 15, 16, 31, 32, len - 1};
                    for (int fi = 0; fi < 7; fi++) {
                        if (flips[fi] >= len) continue;
                        b[bo + flips[fi]] ^= 1;
                        FireResult ne = simd_equal(&ba, ao, &bb, bo, len);
                        FireResult nr = ref_equal(&ba, ao, &bb, bo, len);
                        assert(ne.ok == 1 && nr.ok == 1 && ne.value == nr.value && ne.value == 0);
                        b[bo + flips[fi]] ^= 1;
                    }
                }
            }
        }
    }

    Bytes short_a = { a, 12 }, short_b = { b, 20 };
    assert(simd_equal(&short_a, 0, &short_b, 0, 13).value ==
           ref_equal(&short_a, 0, &short_b, 0, 13).value);

    /* Odd & even u64 fill lengths, unaligned offsets, and canary guard bytes */
    size_t fill_bytes[] = {0, 1, 7, 8, 9, 15, 16, 17, 24, 32, 40, 48, 56, 64, 72, 128, 136};
    uint64_t val = 0x0102030405060708ULL;
    for (size_t fi = 0; fi < sizeof(fill_bytes) / sizeof(fill_bytes[0]); fi++) {
        size_t span = fill_bytes[fi];
        for (size_t off = 0; off < 16; off++) {
            memset(f1, 0xCC, sizeof(f1));
            memset(f2, 0xCC, sizeof(f2));
            MutBytes m1 = { f1, sizeof(f1) };
            MutBytes m2 = { f2, sizeof(f2) };
            FireResult r1 = simd_fill64(&m1, off, off + span, val);
            FireResult r2 = ref_fill64(&m2, off, off + span, val);
            assert(r1.ok == 1 && r2.ok == 1 && r1.value == r2.value);
            assert(memcmp(f1, f2, sizeof(f1)) == 0);
            for (size_t k = 0; k < off; k++) assert(f1[k] == 0xCC);
            for (size_t k = off + span; k < sizeof(f1); k++) assert(f1[k] == 0xCC);
        }
    }

    for (int trial = 0; trial < 1000; trial++) {
        size_t len = (size_t)(next64() % 260);
        size_t off = next64() % (len + 8);
        size_t endOff = next64() % (len + 8);
        uint64_t v = next64();
        memset(f1, 0xA5, sizeof(f1));
        memset(f2, 0xA5, sizeof(f2));
        MutBytes m1 = { f1, len };
        MutBytes m2 = { f2, len };
        FireResult r1 = simd_fill64(&m1, off, endOff, v);
        FireResult r2 = ref_fill64(&m2, off, endOff, v);
        assert(r1.ok == 1 && r2.ok == 1 && r1.value == r2.value);
        assert(memcmp(f1, f2, sizeof(f1)) == 0);
    }
}

static int cmp_u64(const void *a, const void *b) {
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return (x > y) - (x < y);
}

static double median_ms(uint64_t *samples, int n) {
    qsort(samples, (size_t)n, sizeof(uint64_t), cmp_u64);
    return (double)samples[n / 2] / 1e6;
}

static void run_bench(bytesum_fn ref_sum, const char *arch_label) {
    const size_t N = 4 * 1024 * 1024;
    const int RUNS = 7;
    uint8_t *a = (uint8_t *)malloc(N);
    uint8_t *b = (uint8_t *)malloc(N);
    assert(a && b);
    memset(a, 'x', N);
    memset(b, 'x', N);
    a[N - 1] = '\n';
    Bytes ba = { a, N }, bb = { b, N };
    MutBytes ma = { a, N };
    uint64_t ts[RUNS], tr[RUNS];
    volatile uint64_t sink = 0;

    printf("BENCH %s (4 MiB, median of %d runs)\n", arch_label, RUNS);

    for (int r = -1; r < RUNS; r++) {
        uint64_t t0 = now_ns();
        sink ^= simd_find(&ba, 0, N, '\n').value;
        uint64_t t1 = now_ns();
        sink ^= ref_find(&ba, 0, N, '\n').value;
        uint64_t t2 = now_ns();
        if (r >= 0) { ts[r] = t1 - t0; tr[r] = t2 - t1; }
    }
    double sm = median_ms(ts, RUNS), rm = median_ms(tr, RUNS);
    printf("  %-14s scalar=%7.3f ms  simd=%7.3f ms  speedup=%5.2fx\n", "find", rm, sm, rm / sm);

    for (int r = -1; r < RUNS; r++) {
        uint64_t t0 = now_ns();
        sink ^= simd_find_either(&ba, 0, N, ',', '\n').value;
        uint64_t t1 = now_ns();
        sink ^= ref_find_either(&ba, 0, N, ',', '\n').value;
        uint64_t t2 = now_ns();
        if (r >= 0) { ts[r] = t1 - t0; tr[r] = t2 - t1; }
    }
    sm = median_ms(ts, RUNS); rm = median_ms(tr, RUNS);
    printf("  %-14s scalar=%7.3f ms  simd=%7.3f ms  speedup=%5.2fx\n", "find_either", rm, sm, rm / sm);

    for (int r = -1; r < RUNS; r++) {
        uint64_t t0 = now_ns();
        sink ^= simd_equal(&ba, 0, &bb, 0, N - 1).value;
        uint64_t t1 = now_ns();
        sink ^= ref_equal(&ba, 0, &bb, 0, N - 1).value;
        uint64_t t2 = now_ns();
        if (r >= 0) { ts[r] = t1 - t0; tr[r] = t2 - t1; }
    }
    sm = median_ms(ts, RUNS); rm = median_ms(tr, RUNS);
    printf("  %-14s scalar=%7.3f ms  simd=%7.3f ms  speedup=%5.2fx\n", "equal", rm, sm, rm / sm);

    for (int r = -1; r < RUNS; r++) {
        uint64_t t0 = now_ns();
        sink ^= simd_fill64(&ma, 0, N, 0x0102030405060708ULL).value;
        uint64_t t1 = now_ns();
        sink ^= ref_fill64(&ma, 0, N, 0x0102030405060708ULL).value;
        uint64_t t2 = now_ns();
        if (r >= 0) { ts[r] = t1 - t0; tr[r] = t2 - t1; }
    }
    sm = median_ms(ts, RUNS); rm = median_ms(tr, RUNS);
    printf("  %-14s scalar=%7.3f ms  simd=%7.3f ms  speedup=%5.2fx\n", "fill64", rm, sm, rm / sm);

    for (int r = -1; r < RUNS; r++) {
        uint64_t t0 = now_ns();
        sink ^= sys_bytesum((uint64_t)a, (uint64_t)(a + N), 0);
        uint64_t t1 = now_ns();
        sink ^= ref_sum((uint64_t)a, (uint64_t)(a + N), 0);
        uint64_t t2 = now_ns();
        if (r >= 0) { ts[r] = t1 - t0; tr[r] = t2 - t1; }
    }
    sm = median_ms(ts, RUNS); rm = median_ms(tr, RUNS);
    printf("  %-14s scalar=%7.3f ms  simd=%7.3f ms  speedup=%5.2fx\n", "sys_bytesum", rm, sm, rm / sm);

    if (sink == 0xdeadbeefcafebabeULL) puts("unreachable");
    free(a);
    free(b);
}

int main(int argc, char **argv) {
    assert(argc >= 5);
    void *h_sum = dlopen(argv[1], RTLD_NOW);
    void *h_find = dlopen(argv[2], RTLD_NOW);
    void *h_ws = dlopen(argv[3], RTLD_NOW);
    assert(h_sum && h_find && h_ws);
    bytesum_fn ref_sum = (bytesum_fn)dlsym(h_sum, "main");
    sysfind_fn ref_sfind = (sysfind_fn)dlsym(h_find, "main");
    sysws_fn ref_ws = (sysws_fn)dlsym(h_ws, "main");
    assert(ref_sum && ref_sfind && ref_ws);

    check_sys(ref_sum, ref_sfind, ref_ws);
    check_find_and_either();
    check_equal_and_fill64();
    if (argc >= 6 && strcmp(argv[5], "--bench") == 0) {
        run_bench(ref_sum, argv[4]);
    }
    printf("OK %s\n", argv[4]);
    return 0;
}
'''


def parse_macho64(data: bytes, target: str) -> dict:
    assert len(data) >= 32, f'{target}: Mach-O truncated'
    magic, cputype, _cpusub, filetype, ncmds, sizeofcmds, _flags, _res = struct.unpack_from('<8I', data, 0)
    assert magic == 0xFEEDFACF, f'{target}: bad Mach-O magic {magic:#x}'
    want_cpu = 0x01000007 if target in X64_TARGETS else 0x0100000C
    assert cputype == want_cpu, f'{target}: bad Mach-O cputype {cputype:#x} != {want_cpu:#x}'
    assert filetype == 1, f'{target}: expected MH_OBJECT (1), got {filetype}'
    assert 32 + sizeofcmds <= len(data), f'{target}: load commands truncated'
    off = 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from('<2I', data, off)
        if cmd == 25:  # LC_SEGMENT_64
            nsects = struct.unpack_from('<I', data, off + 64)[0]
            sect_off = off + 72
            for _ in range(nsects):
                sectname = data[sect_off:sect_off + 16].split(b'\0', 1)[0].decode('ascii', 'replace')
                segname = data[sect_off + 16:sect_off + 32].split(b'\0', 1)[0].decode('ascii', 'replace')
                _addr, size, fileoff = struct.unpack_from('<QQI', data, sect_off + 32)
                if sectname == '__text' and segname == '__TEXT':
                    assert size > 0 and fileoff + size <= len(data), f'{target}: invalid __text bounds'
                    return {'format': 'Mach-O64', 'text_off': fileoff, 'text_size': size}
                sect_off += 80
        off += cmdsize
    raise AssertionError(f'{target}: missing __TEXT,__text section')


def parse_elf64(data: bytes, target: str) -> dict:
    assert len(data) >= 64, f'{target}: ELF64 truncated'
    assert data[:4] == b'\x7fELF', f'{target}: bad ELF magic'
    assert data[4] == 2 and data[5] == 1, f'{target}: expected ELFCLASS64 little-endian'
    e_type, e_machine = struct.unpack_from('<HH', data, 16)
    assert e_type == 1, f'{target}: expected ET_REL (1), got {e_type}'
    want_mach = 62 if target in X64_TARGETS else 183
    assert e_machine == want_mach, f'{target}: bad e_machine {e_machine} != {want_mach}'
    e_shoff = struct.unpack_from('<Q', data, 40)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from('<HHH', data, 58)
    assert e_shoff + e_shentsize * e_shnum <= len(data), f'{target}: ELF section headers truncated'
    shstr_hdr = e_shoff + e_shstrndx * e_shentsize
    shstr_off = struct.unpack_from('<Q', data, shstr_hdr + 24)[0]
    for i in range(e_shnum):
        hdr = e_shoff + i * e_shentsize
        sh_name, sh_type, sh_flags = struct.unpack_from('<IIQ', data, hdr)
        sh_offset, sh_size = struct.unpack_from('<QQ', data, hdr + 24)
        end = data.index(b'\0', shstr_off + sh_name)
        name = data[shstr_off + sh_name:end].decode('ascii', 'replace')
        if name == '.text':
            assert sh_type == 1 and (sh_flags & 0x4), f'{target}: .text not PROGBITS|EXECINSTR'
            assert sh_size > 0 and sh_offset + sh_size <= len(data), f'{target}: invalid .text bounds'
            return {'format': 'ELF64', 'text_off': sh_offset, 'text_size': sh_size}
    raise AssertionError(f'{target}: missing .text section')


def parse_coff(data: bytes, target: str) -> dict:
    assert len(data) >= 20, f'{target}: COFF header truncated'
    machine, nsects, _ts, _symptr, _nsyms, opt_sz, _chars = struct.unpack_from('<HHIIIHH', data, 0)
    want_mach = 0x8664 if target in X64_TARGETS else 0xAA64
    assert machine == want_mach, f'{target}: bad COFF machine {machine:#x} != {want_mach:#x}'
    assert nsects >= 1, f'{target}: COFF has no sections'
    off = 20 + opt_sz
    for _ in range(nsects):
        assert off + 40 <= len(data), f'{target}: COFF section header truncated'
        name = data[off:off + 8].split(b'\0', 1)[0].decode('ascii', 'replace')
        raw_sz, raw_ptr = struct.unpack_from('<II', data, off + 16)
        chars = struct.unpack_from('<I', data, off + 36)[0]
        if name == '.text':
            assert (chars & 0x20) and raw_sz > 0 and raw_ptr + raw_sz <= len(data), (
                f'{target}: invalid COFF .text section'
            )
            return {'format': 'PE-COFF', 'text_off': raw_ptr, 'text_size': raw_sz}
        off += 40
    raise AssertionError(f'{target}: missing COFF .text section')


def validate_object(data: bytes, target: str) -> dict:
    if target.startswith('macos-'):
        return parse_macho64(data, target)
    if target.startswith('linux-'):
        return parse_elf64(data, target)
    return parse_coff(data, target)


def find_disassembler() -> list[str]:
    for cand in ('llvm-objdump', 'objdump'):
        path = shutil.which(cand)
        if path:
            ver = subprocess.run([path, '--version'], capture_output=True, text=True).stdout
            is_llvm = 'llvm' in cand or 'LLVM' in ver
            return [path, '-d', '--no-show-raw-insn'] if is_llvm else [path, '-d']
    otool = shutil.which('otool')
    if otool:
        return [otool, '-tv']
    raise RuntimeError('no disassembler found (need llvm-objdump, objdump, or otool)')


def disassemble(dis_cmd: list[str], obj: Path) -> str:
    return subprocess.check_output(dis_cmd + [str(obj)], text=True)


def has_instructions(dis: str, required: tuple[str, ...]) -> list[str]:
    low = dis.lower()
    return [ins for ins in required if not re.search(rf'\b{re.escape(ins)}\b', low)]


def compile_obj(firec: Path, work: Path, name: str, src: str, target: str, args: list[str]) -> tuple[Path, dict]:
    cmd = [str(firec), f'--{target}', *args]
    res = subprocess.run(cmd, input=src.encode(), capture_output=True, timeout=60)
    if res.returncode != 0:
        raise AssertionError(f'{target} {name} ({args}) failed: {res.stderr.decode("utf-8", "replace").strip()}')
    obj = work / f'{target}-{name}.o'
    obj.write_bytes(res.stdout)
    info = validate_object(res.stdout, target)
    return obj, info


def run_native_suite(work: Path, objs: dict[tuple[str, str], Path], target: str, benchmark: bool) -> None:
    arch = 'arm64' if target == 'macos-arm64' else 'x86_64'
    label = 'macos-arm64' if arch == 'arm64' else 'macos-x64 (Rosetta)'
    c_path = work / 'diff.c'
    c_path.write_text(DIFF_C)

    # Compile --system-scalar objects into dylibs so _main symbols never collide.
    scalar_sos = []
    for k in ('sys_bytesum', 'sys_find', 'sys_word_search'):
        so = work / f'{target}-{k}-scalar.dylib'
        subprocess.run(
            ['cc', '-arch', arch, '-dynamiclib', str(objs[(target, f'{k}-scalar')]), '-o', str(so)],
            check=True,
        )
        scalar_sos.append(str(so))

    link_objs = [
        str(objs[(target, 'sys_bytesum-simd')]),
        str(objs[(target, 'sys_find-simd')]),
        str(objs[(target, 'sys_word_search-simd')]),
        str(objs[(target, 'find-simd')]),
        str(objs[(target, 'find-ref')]),
        str(objs[(target, 'find_either-simd')]),
        str(objs[(target, 'find_either-ref')]),
        str(objs[(target, 'equal-simd')]),
        str(objs[(target, 'equal-ref')]),
        str(objs[(target, 'fill64-simd')]),
        str(objs[(target, 'fill64-ref')]),
    ]
    exe = work / f'diff-{target}'
    subprocess.run(
        ['cc', '-arch', arch, '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
         str(c_path), *link_objs, '-o', str(exe)],
        check=True,
    )
    run_cmd = [str(exe), *scalar_sos, label]
    if benchmark:
        run_cmd.append('--bench')
    if arch == 'x86_64' and platform.machine() == 'arm64':
        run_cmd = ['arch', '-x86_64', *run_cmd]
    out = subprocess.check_output(run_cmd, text=True, timeout=180).strip()
    print(out, flush=True)
    assert out.splitlines()[-1] == f'OK {label}', f'{target} unexpected output:\n{out}'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--firec', type=Path, default=DEFAULT_FIREC,
                        help='Path to firec binary (default: .fire-build/firec)')
    parser.add_argument('--require-simd', action='store_true',
                        help='Fail if any x64 target lacks SSE2 or ARM64 target lacks NEON.')
    parser.add_argument('--benchmark', action='store_true',
                        help='Run scalar vs SIMD timing table on macos-arm64 and macos-x64.')
    args = parser.parse_args()

    firec = args.firec.resolve()
    if not firec.is_file():
        print(f'ERROR: firec not found at {firec}', file=sys.stderr)
        return 1
    dis_cmd = find_disassembler()

    (ROOT / '.fire-build').mkdir(exist_ok=True)
    missing_simd: list[str] = []
    objs: dict[tuple[str, str], Path] = {}
    summary_rows: list[str] = []

    with tempfile.TemporaryDirectory(dir=ROOT / '.fire-build', prefix='cross-os-simd-') as td:
        work = Path(td)
        for target in TARGETS:
            is_x64 = target in X64_TARGETS
            expected_map = EXPECTED_X64_SIMD if is_x64 else EXPECTED_ARM64_SIMD
            forbidden = SCALAR_FORBIDDEN_X64 if is_x64 else SCALAR_FORBIDDEN_ARM64
            fmt_label = ''

            # Stage 1: --system vs --system-scalar
            for key, src in SYS_KERNELS.items():
                s_obj, info = compile_obj(firec, work, f'{key}-simd', src, target, ['--system', key])
                r_obj, _ = compile_obj(firec, work, f'{key}-scalar', src, target, ['--system-scalar'])
                objs[(target, f'{key}-simd')] = s_obj
                objs[(target, f'{key}-scalar')] = r_obj
                fmt_label = info['format']

                r_dis = disassemble(dis_cmd, r_obj)
                bad_scalar = [ins for ins in forbidden if re.search(rf'\b{re.escape(ins)}\b', r_dis.lower())]
                assert not bad_scalar, f'{target} {key} --system-scalar leaked SIMD ops: {bad_scalar}'

                if key in expected_map:
                    s_dis = disassemble(dis_cmd, s_obj)
                    miss = has_instructions(s_dis, expected_map[key])
                    status = 'SIMD' if not miss else f'BASELINE(missing:{",".join(miss)})'
                    if miss:
                        missing_simd.append(f'{target}:{key}:{",".join(miss)}')
                    if target == 'windows-x64':
                        clob = sorted(set(XMM_NONVOL_RE.findall(s_dis)))
                        assert not clob, f'windows-x64 {key} touched nonvolatile XMM regs: {clob}'
                    summary_rows.append(f'  {target:13s} {fmt_label:8s} {key:15s} {info["text_size"]:5d} B  {status}')

            # Stage 2: checked --lib vs --lib-reference
            for key, src in LIB_KERNELS.items():
                s_obj, info = compile_obj(firec, work, f'{key}-simd', src, target, ['--lib', f'simd_{key}'])
                r_obj, _ = compile_obj(firec, work, f'{key}-ref', src, target, ['--lib-reference', f'ref_{key}'])
                objs[(target, f'{key}-simd')] = s_obj
                objs[(target, f'{key}-ref')] = r_obj

                r_dis = disassemble(dis_cmd, r_obj)
                bad_scalar = [ins for ins in forbidden if re.search(rf'\b{re.escape(ins)}\b', r_dis.lower())]
                assert not bad_scalar, f'{target} {key} --lib-reference leaked SIMD ops: {bad_scalar}'

                s_dis = disassemble(dis_cmd, s_obj)
                if key in expected_map:
                    miss = has_instructions(s_dis, expected_map[key])
                    status = 'SIMD' if not miss else f'BASELINE(missing:{",".join(miss)})'
                    if miss:
                        missing_simd.append(f'{target}:{key}:{",".join(miss)}')
                    summary_rows.append(f'  {target:13s} {fmt_label:8s} {key:15s} {info["text_size"]:5d} B  {status}')
                elif key == 'fill64':
                    if is_x64:
                        has_vec = bool(re.search(r'\bmovdqu\b', s_dis.lower()))
                    else:
                        has_vec = bool(re.search(r'\bstp\s+q\d+', s_dis.lower()))
                    status = 'VEC' if has_vec else 'SCALAR'
                    summary_rows.append(f'  {target:13s} {fmt_label:8s} {key:15s} {info["text_size"]:5d} B  {status}')

                if target == 'windows-x64':
                    clob = sorted(set(XMM_NONVOL_RE.findall(s_dis)))
                    assert not clob, f'windows-x64 {key} touched nonvolatile XMM regs: {clob}'

            # Stage 2 standalone: default vs --reference
            st_obj, st_info = compile_obj(firec, work, 'standalone', STANDALONE_FIRE, target, [])
            st_ref, _ = compile_obj(firec, work, 'standalone-ref', STANDALONE_FIRE, target, ['--reference'])
            st_dis = disassemble(dis_cmd, st_obj)
            st_ref_dis = disassemble(dis_cmd, st_ref)
            bad_st_ref = [ins for ins in forbidden if re.search(rf'\b{re.escape(ins)}\b', st_ref_dis.lower())]
            assert not bad_st_ref, f'{target} standalone --reference leaked SIMD ops: {bad_st_ref}'
            st_req = expected_map['find_either']
            st_miss = has_instructions(st_dis, st_req)
            st_status = 'SIMD' if not st_miss else f'BASELINE(missing:{",".join(st_miss)})'
            if st_miss:
                missing_simd.append(f'{target}:standalone:{",".join(st_miss)}')
            if target == 'windows-x64':
                clob = sorted(set(XMM_NONVOL_RE.findall(st_dis)))
                assert not clob, f'windows-x64 standalone touched nonvolatile XMM regs: {clob}'
            summary_rows.append(f'  {target:13s} {fmt_label:8s} {"standalone":15s} {st_info["text_size"]:5d} B  {st_status}')

        print('OBJECT & SIMD MATRIX (6 targets):')
        for row in summary_rows:
            print(row)

        if platform.system() == 'Darwin' and platform.machine() == 'arm64':
            run_native_suite(work, objs, 'macos-arm64', args.benchmark)
            rosetta = subprocess.run(['arch', '-x86_64', 'true'], capture_output=True)
            if rosetta.returncode == 0:
                run_native_suite(work, objs, 'macos-x64', args.benchmark)
            else:
                print('SKIP macos-x64 (Rosetta 2 unavailable)')
        else:
            print(f'SKIP native Darwin differential suite on {platform.system()} {platform.machine()}')

    if missing_simd:
        if args.require_simd:
            print('FAIL: --require-simd missing expected SIMD instructions:', file=sys.stderr)
            for item in missing_simd:
                print(f'  - {item}', file=sys.stderr)
            return 1
        print(f'PASS (baseline mode; {len(missing_simd)} kernel/target pairs awaiting SIMD merge)')
        return 0

    print('PASS: all 6 OS/CPU targets emitted verified SIMD instructions, scalar oracles stayed clean, differential fuzz matched')
    return 0


if __name__ == '__main__':
    sys.exit(main())
