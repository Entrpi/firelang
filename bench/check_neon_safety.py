#!/usr/bin/env python3
"""Safety harness for ARM64 NEON lowering: register canaries, dual guard pages, and differential fuzzing."""
import argparse
from pathlib import Path
import platform
import subprocess as sp
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIREC = ROOT / '.fire-build/firec'
if str(ROOT / 'bench') not in sys.path:
    sys.path.insert(0, str(ROOT / 'bench'))

from check_checked_slices import (  # noqa: E402
    FILTER_GE_FIRE,
    GREEDY_FIRE,
    NEXT_GE_FIRE,
    WORD_ACCEPT_FIRE,
    WORD_SEARCH_FIRE,
)
from check_neon_word import ACCEPT_PROGRAM, PROGRAM  # noqa: E402

TRAMPOLINE_ASM = r'''
.text
.p2align 2

.macro FILL_AND_SAVE
    stp x19, x20, [sp, #-160]!
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x26, [sp, #48]
    stp x27, x28, [sp, #64]
    stp x29, x30, [sp, #80]
    stp d8,  d9,  [sp, #96]
    stp d10, d11, [sp, #112]
    stp d12, d13, [sp, #128]
    stp d14, d15, [sp, #144]
    mov x29, sp
    stp x29, x29, [sp, #-16]!

    movz x19, #0x1119, lsl #48
    movk x19, #0x9191, lsl #32
    movk x19, #0x1919, lsl #16
    movk x19, #0x0019
    add x20, x19, #1
    add x21, x19, #2
    add x22, x19, #3
    add x23, x19, #4
    add x24, x19, #5
    add x25, x19, #6
    add x26, x19, #7
    add x27, x19, #8
    add x28, x19, #9

    movz x9,  #0xdd08, lsl #48
    movk x9,  #0x8888, lsl #32
    movk x9,  #0x0808, lsl #16
    movk x9,  #0x0008
    fmov d8,  x9
    add x9, x9, #1
    fmov d9,  x9
    add x9, x9, #1
    fmov d10, x9
    add x9, x9, #1
    fmov d11, x9
    add x9, x9, #1
    fmov d12, x9
    add x9, x9, #1
    fmov d13, x9
    add x9, x9, #1
    fmov d14, x9
    add x9, x9, #1
    fmov d15, x9
.endm

.macro CHECK_REG reg, off, tag
    movz x10, #0x1119, lsl #48
    movk x10, #0x9191, lsl #32
    movk x10, #0x1919, lsl #16
    movk x10, #(\off + 0x0019)
    cmp \reg, x10
    b.eq L_reg_\tag\()_\off
    mov x0, #\off
    mov x1, x10
    mov x2, \reg
    bl _canary_abort
L_reg_\tag\()_\off:
.endm

.macro CHECK_FREG reg, id, off, tag
    movz x10, #0xdd08, lsl #48
    movk x10, #0x8888, lsl #32
    movk x10, #0x0808, lsl #16
    movk x10, #(\off + 0x0008)
    fmov x11, \reg
    cmp x11, x10
    b.eq L_freg_\tag\()_\off
    mov x0, #\id
    mov x1, x10
    mov x2, x11
    bl _canary_abort
L_freg_\tag\()_\off:
.endm

.macro CHECK_AND_RESTORE id
    mov x9, sp
    ldp x10, x11, [x9]
    cmp x29, x10
    b.eq L_fp_\id
    mov x0, #29
    mov x1, x10
    mov x2, x29
    bl _canary_abort
L_fp_\id:
    add x12, x9, #16
    cmp x12, x11
    b.eq L_sp_\id
    mov x0, #31
    mov x1, x11
    mov x2, x12
    bl _canary_abort
L_sp_\id:
    add sp, sp, #16
    CHECK_REG x19, 0,  \id
    CHECK_REG x20, 1,  \id
    CHECK_REG x21, 2,  \id
    CHECK_REG x22, 3,  \id
    CHECK_REG x23, 4,  \id
    CHECK_REG x24, 5,  \id
    CHECK_REG x25, 6,  \id
    CHECK_REG x26, 7,  \id
    CHECK_REG x27, 8,  \id
    CHECK_REG x28, 9,  \id
    CHECK_FREG d8,  108, 0, \id
    CHECK_FREG d9,  109, 1, \id
    CHECK_FREG d10, 110, 2, \id
    CHECK_FREG d11, 111, 3, \id
    CHECK_FREG d12, 112, 4, \id
    CHECK_FREG d13, 113, 5, \id
    CHECK_FREG d14, 114, 6, \id
    CHECK_FREG d15, 115, 7, \id

    ldp d14, d15, [sp, #144]
    ldp d12, d13, [sp, #128]
    ldp d10, d11, [sp, #112]
    ldp d8,  d9,  [sp, #96]
    ldp x29, x30, [sp, #80]
    ldp x27, x28, [sp, #64]
    ldp x25, x26, [sp, #48]
    ldp x23, x24, [sp, #32]
    ldp x21, x22, [sp, #16]
    ldp x19, x20, [sp], #160
    ret
.endm

.globl _tramp_neon_op
_tramp_neon_op:
    FILL_AND_SAVE
    bl _neon_op
    CHECK_AND_RESTORE 0

.globl _tramp_neon_acc
_tramp_neon_acc:
    FILL_AND_SAVE
    bl _neon_acc
    CHECK_AND_RESTORE 1

.globl _tramp_lib_greedy
_tramp_lib_greedy:
    FILL_AND_SAVE
    bl _lib_greedy
    CHECK_AND_RESTORE 2

.globl _tramp_lib_nextge
_tramp_lib_nextge:
    FILL_AND_SAVE
    bl _lib_nextge
    CHECK_AND_RESTORE 3

.globl _tramp_lib_filterge
_tramp_lib_filterge:
    FILL_AND_SAVE
    bl _lib_filterge
    CHECK_AND_RESTORE 4

.globl _tramp_lib_wsearch
_tramp_lib_wsearch:
    FILL_AND_SAVE
    bl _lib_wsearch
    CHECK_AND_RESTORE 5

.globl _tramp_lib_waccept
_tramp_lib_waccept:
    FILL_AND_SAVE
    bl _lib_waccept
    CHECK_AND_RESTORE 6
'''

HARNESS_C = r'''
#include <assert.h>
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef struct { uint64_t value; uint64_t ok; } FireResult;
typedef struct { const uint32_t *ptr; uint64_t len; } Words;
typedef struct { uint32_t *ptr; uint64_t len; } MutWords;

extern uint64_t tramp_neon_op(uint64_t op, uint64_t p, uint64_t a, uint64_t b, uint64_t c);
extern uint64_t tramp_neon_acc(uint64_t p, uint64_t q, uint64_t s, uint64_t lim, uint64_t bud, uint64_t idx, uint64_t exp);
extern FireResult tramp_lib_greedy(const Words *w);
extern FireResult tramp_lib_nextge(const Words *w, uint64_t start, uint64_t threshBits, uint64_t strict);
extern FireResult tramp_lib_filterge(const Words *w, uint64_t threshBits, MutWords *out);
extern FireResult tramp_lib_wsearch(const Words *h, uint64_t cur, uint64_t stop, uint64_t target);
extern FireResult tramp_lib_waccept(const Words *p, const Words *a, uint64_t eos, uint64_t lim, uint64_t bud, uint64_t exp0);

typedef uint64_t (*op_fn_t)(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
typedef uint64_t (*acc_fn_t)(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
typedef FireResult (*lib_greedy_t)(const Words *);
typedef FireResult (*lib_nextge_t)(const Words *, uint64_t, uint64_t, uint64_t);
typedef FireResult (*lib_filterge_t)(const Words *, uint64_t, MutWords *);
typedef FireResult (*lib_wsearch_t)(const Words *, uint64_t, uint64_t, uint64_t);
typedef FireResult (*lib_waccept_t)(const Words *, const Words *, uint64_t, uint64_t, uint64_t, uint64_t);

static op_fn_t scalar_op = NULL;
static acc_fn_t scalar_acc = NULL;
static lib_greedy_t ref_lib_greedy = NULL;
static lib_nextge_t ref_lib_nextge = NULL;
static lib_filterge_t ref_lib_filterge = NULL;
static lib_wsearch_t ref_lib_wsearch = NULL;
static lib_waccept_t ref_lib_waccept = NULL;

__attribute__((noreturn))
void canary_abort(uint64_t reg_id, uint64_t expected, uint64_t got) {
    fprintf(stderr, "CANARY CLOBBER reg=%llu expected=0x%016llx got=0x%016llx\n",
            (unsigned long long)reg_id, (unsigned long long)expected, (unsigned long long)got);
    abort();
}

typedef struct {
    uint8_t *base;
    uint8_t *rw;
    size_t page_sz;
    size_t total_sz;
} GuardBuf;

static GuardBuf make_guard_buf(void) {
    size_t ps = (size_t)sysconf(_SC_PAGESIZE);
    size_t tot = ps * 3;
    uint8_t *base = mmap(NULL, tot, PROT_NONE, MAP_ANON | MAP_PRIVATE, -1, 0);
    if (base == MAP_FAILED) { perror("mmap"); exit(1); }
    uint8_t *rw = base + ps;
    if (mprotect(rw, ps, PROT_READ | PROT_WRITE) != 0) { perror("mprotect"); exit(1); }
    return (GuardBuf){ .base = base, .rw = rw, .page_sz = ps, .total_sz = tot };
}

static void free_guard_buf(GuardBuf *g) {
    munmap(g->base, g->total_sz);
}

static uint32_t *pin_end(GuardBuf *g, size_t n_u32) {
    size_t bytes = n_u32 * 4;
    assert(bytes <= g->page_sz);
    return (uint32_t *)(g->rw + g->page_sz - bytes);
}

static uint32_t *pin_start(GuardBuf *g, size_t byte_off) {
    return (uint32_t *)(g->rw + byte_off);
}

static uint64_t xorshift64(uint64_t *s) {
    uint64_t x = *s;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    *s = x;
    return x;
}

static uint64_t f32_key(uint32_t bits) {
    return bits < 0x80000000u ? ((uint64_t)bits + 0x80000000ULL) : (0x100000000ULL - (uint64_t)bits);
}

static uint64_t ref_find_prev_word(const uint32_t *p, uint64_t cur, uint64_t lo, uint64_t target) {
    while (cur > lo) {
        if ((uint64_t)p[cur - 1] == target) return cur;
        cur--;
    }
    return 0;
}

static uint64_t ref_find_word(const uint32_t *p, uint64_t i, uint64_t n, uint64_t target) {
    while (i < n) {
        if ((uint64_t)p[i] == target) return i;
        i++;
    }
    return n;
}

static uint64_t ref_greedy(const uint32_t *p, uint64_t i, uint64_t n, uint64_t best_key, uint64_t best_idx) {
    while (i < n) {
        uint32_t bits = p[i];
        if (((bits >> 23) & 0xFFu) == 0xFFu) return UINT64_MAX;
        uint64_t key = f32_key(bits);
        if (key > best_key) {
            best_key = key;
            best_idx = i;
        }
        i++;
    }
    return best_idx;
}

static uint64_t ref_ge_f32(const uint32_t *p, uint64_t i, uint64_t n, uint64_t thresh_key) {
    while (i < n) {
        if (f32_key(p[i]) >= thresh_key) return i;
        i++;
    }
    return n;
}

static uint64_t ref_accept(const uint32_t *prop, const uint32_t *aft, uint64_t eos_enc,
                           uint64_t lim, uint64_t bud, uint64_t idx, uint64_t expected) {
    while (idx < lim) {
        uint64_t tok = (uint64_t)prop[idx];
        if (tok != expected) {
            uint64_t eos = (expected == eos_enc) ? 1ULL : 0ULL;
            return expected + (idx << 32) + (1ULL << 40) + (eos << 41);
        }
        if (tok == eos_enc) {
            return ((idx + 1) << 32) + (1ULL << 41);
        }
        expected = (uint64_t)aft[idx];
        idx++;
    }
    if (idx < bud) {
        uint64_t eos = (expected == eos_enc) ? 1ULL : 0ULL;
        return expected + (idx << 32) + (1ULL << 40) + (eos << 41);
    }
    return idx << 32;
}

static void check_search_eq(const char *tag, uint64_t op, uint32_t *buf, uint64_t a, uint64_t b, uint64_t c, size_t *cases) {
    uint64_t got = tramp_neon_op(op, (uint64_t)buf, a, b, c);
    uint64_t sca = scalar_op(op, (uint64_t)buf, a, b, c);
    uint64_t ref = (op == 0) ? ref_find_prev_word(buf, a, b, c)
                 : (op == 1) ? ref_find_prev_word(buf, a, 0, b)
                             : ref_find_word(buf, a, b, c);
    if (got != sca || got != ref) {
        fprintf(stderr, "MISMATCH %s op=%llu a=%llu b=%llu c=0x%llx neon=%llu scalar=%llu ref=%llu\n",
                tag, (unsigned long long)op, (unsigned long long)a, (unsigned long long)b,
                (unsigned long long)c, (unsigned long long)got, (unsigned long long)sca, (unsigned long long)ref);
        abort();
    }
    (*cases)++;
}

static void check_greedy_eq(const char *tag, uint32_t *buf, uint64_t i, uint64_t n, uint64_t best_key, size_t *cases) {
    uint64_t got = tramp_neon_op(3, (uint64_t)buf, i, n, best_key);
    uint64_t sca = scalar_op(3, (uint64_t)buf, i, n, best_key);
    uint64_t ref = ref_greedy(buf, i, n, best_key, 99999ULL);
    if (got != sca || got != ref) {
        fprintf(stderr, "GREEDY MISMATCH %s i=%llu n=%llu bestKey=%llu neon=0x%llx scalar=0x%llx ref=0x%llx\n",
                tag, (unsigned long long)i, (unsigned long long)n, (unsigned long long)best_key,
                (unsigned long long)got, (unsigned long long)sca, (unsigned long long)ref);
        abort();
    }
    (*cases)++;
}

static void check_ge_eq(const char *tag, uint32_t *buf, uint64_t i, uint64_t n, uint64_t thresh_key, size_t *cases) {
    uint64_t got = tramp_neon_op(4, (uint64_t)buf, i, n, thresh_key);
    uint64_t sca = scalar_op(4, (uint64_t)buf, i, n, thresh_key);
    uint64_t ref = ref_ge_f32(buf, i, n, thresh_key);
    if (got != sca || got != ref) {
        fprintf(stderr, "GE_F32 MISMATCH %s i=%llu n=%llu threshKey=%llu neon=%llu scalar=%llu ref=%llu\n",
                tag, (unsigned long long)i, (unsigned long long)n, (unsigned long long)thresh_key,
                (unsigned long long)got, (unsigned long long)sca, (unsigned long long)ref);
        abort();
    }
    (*cases)++;
}

static void check_accept_eq(const char *tag, uint32_t *prop, uint32_t *aft, uint64_t eos,
                            uint64_t lim, uint64_t bud, uint64_t idx, uint64_t exp0, size_t *cases) {
    uint64_t got = tramp_neon_acc((uint64_t)prop, (uint64_t)aft, eos, lim, bud, idx, exp0);
    uint64_t sca = scalar_acc((uint64_t)prop, (uint64_t)aft, eos, lim, bud, idx, exp0);
    uint64_t ref = ref_accept(prop, aft, eos, lim, bud, idx, exp0);
    if (got != sca || got != ref) {
        fprintf(stderr, "ACCEPT MISMATCH %s eos=0x%llx lim=%llu bud=%llu idx=%llu exp=%llu neon=0x%llx scalar=0x%llx ref=0x%llx\n",
                tag, (unsigned long long)eos, (unsigned long long)lim, (unsigned long long)bud,
                (unsigned long long)idx, (unsigned long long)exp0,
                (unsigned long long)got, (unsigned long long)sca, (unsigned long long)ref);
        abort();
    }
    (*cases)++;
}

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "usage: %s scalar_op.dylib scalar_acc.dylib ref_lib.dylib\n", argv[0]);
        return 2;
    }
    void *h1 = dlopen(argv[1], RTLD_NOW);
    void *h2 = dlopen(argv[2], RTLD_NOW);
    void *h3 = dlopen(argv[3], RTLD_NOW);
    if (!h1 || !h2 || !h3) { fprintf(stderr, "dlopen failed: %s\n", dlerror()); return 2; }
    scalar_op = (op_fn_t)dlsym(h1, "main");
    scalar_acc = (acc_fn_t)dlsym(h2, "main");
    ref_lib_greedy = (lib_greedy_t)dlsym(h3, "ref_greedy");
    ref_lib_nextge = (lib_nextge_t)dlsym(h3, "ref_nextge");
    ref_lib_filterge = (lib_filterge_t)dlsym(h3, "ref_filterge");
    ref_lib_wsearch = (lib_wsearch_t)dlsym(h3, "ref_wsearch");
    ref_lib_waccept = (lib_waccept_t)dlsym(h3, "ref_waccept");
    if (!scalar_op || !scalar_acc || !ref_lib_greedy || !ref_lib_nextge ||
        !ref_lib_filterge || !ref_lib_wsearch || !ref_lib_waccept) {
        fprintf(stderr, "dlsym failed\n");
        return 2;
    }

    GuardBuf g1 = make_guard_buf();
    GuardBuf g2 = make_guard_buf();
    size_t max_u32 = g1.page_sz / 4;
    size_t guard_cases = 0, fuzz_cases = 0;

    /* 1. Guard-page boundary tests: lengths 0..129, 255..257, 511..513, 1024, max_u32. */
    size_t lens[140];
    size_t n_lens = 0;
    for (size_t l = 0; l <= 129; l++) lens[n_lens++] = l;
    size_t extras[] = { 255, 256, 257, 511, 512, 513, 1024, max_u32 };
    for (size_t k = 0; k < sizeof(extras) / sizeof(extras[0]); k++) {
        if (extras[k] <= max_u32) lens[n_lens++] = extras[k];
    }

    for (size_t li = 0; li < n_lens; li++) {
        size_t len = lens[li];
        uint32_t *pe = pin_end(&g1, len);
        uint32_t *ps = pin_start(&g1, (li % 32) * 4);
        if ((li % 32) * 4 + len * 4 > g1.page_sz) ps = pin_start(&g1, 0);
        uint32_t *ptrs[2] = { pe, ps };
        for (int pi = 0; pi < 2; pi++) {
            uint32_t *buf = ptrs[pi];
            for (size_t k = 0; k < len; k++) buf[k] = (uint32_t)(0x3F000000u + (uint32_t)(k * 131));
            /* Misses on guard edges. */
            check_search_eq("guard_miss", 0, buf, len, 0, 9999999u, &guard_cases);
            check_search_eq("guard_miss", 1, buf, len, 9999999u, 0, &guard_cases);
            check_search_eq("guard_miss", 2, buf, 0, len, 9999999u, &guard_cases);
            check_greedy_eq("guard_g", buf, 0, len, 0, &guard_cases);
            check_ge_eq("guard_ge_miss", buf, 0, len, f32_key(0x50000000u), &guard_cases);
            check_ge_eq("guard_ge_bound0", buf, 0, len, 8388609ULL, &guard_cases);
            /* Hit at edge lanes. */
            if (len > 0) {
                buf[0] = 42u;
                buf[len - 1] = 42u;
                check_search_eq("guard_hit", 0, buf, len, 0, 42u, &guard_cases);
                check_search_eq("guard_hit", 1, buf, len, 42u, 0, &guard_cases);
                check_search_eq("guard_hit", 2, buf, 0, len, 42u, &guard_cases);
                check_ge_eq("guard_ge_hit", buf, 0, len, f32_key(0x3F000000u), &guard_cases);
                /* Target >= 2^32 with low 32 bits matching element! */
                check_search_eq("guard_hi32", 0, buf, len, 0, 0x100000000ULL | 42u, &guard_cases);
                check_search_eq("guard_hi32", 1, buf, len, 0x100000000ULL | 42u, 0, &guard_cases);
                check_search_eq("guard_hi32", 2, buf, 0, len, 0x100000000ULL | 42u, &guard_cases);
            }
        }
        /* Pin both proposed and afterEach flush to end guard pages (and start guard pages). */
        uint32_t *p_end = pin_end(&g1, len);
        uint32_t *q_end = pin_end(&g2, len);
        uint32_t *p_beg = pin_start(&g1, (li % 16) * 4);
        uint32_t *q_beg = pin_start(&g2, (li % 16) * 4);
        if ((li % 16) * 4 + len * 4 > g1.page_sz) { p_beg = pin_start(&g1, 0); q_beg = pin_start(&g2, 0); }
        uint32_t *pairs[2][2] = { { p_end, q_end }, { p_beg, q_beg } };
        for (int pi = 0; pi < 2; pi++) {
            uint32_t *p = pairs[pi][0], *q = pairs[pi][1];
            for (size_t k = 0; k < len; k++) {
                p[k] = (uint32_t)(k + 10);
                q[k] = (uint32_t)(k + 11);
            }
            if (len <= 40) {
                check_accept_eq("guard_acc", p, q, UINT64_MAX, len, len, 0, 10, &guard_cases);
                check_accept_eq("guard_acc", p, q, UINT64_MAX, len, len + 2, 0, 10, &guard_cases);
            } else {
                check_accept_eq("guard_acc_long", p, q, UINT64_MAX, len, len + 1, 0, 10, &guard_cases);
            }
        }
    }

    /* 2. Exhaustive 32-lane offset pinning (+0..+124 bytes from page start & exact end pin). */
    for (size_t off = 0; off < 32; off++) {
        uint32_t *ps = pin_start(&g1, off * 4);
        size_t n = 67;
        for (size_t k = 0; k < n; k++) ps[k] = 0x40000000u + (uint32_t)k;
        ps[off] = 0x7FC00000u; /* +qNaN at varying mod-32 alignment */
        check_greedy_eq("align_nan", ps, 0, n, 0, &guard_cases);
        ps[off] = 0x40000000u + (uint32_t)off;
        ps[n - 1] = 0x41000000u;
        check_greedy_eq("align_ok", ps, 0, n, 0, &guard_cases);
        check_search_eq("align_search", 2, ps, 0, n, 0x41000000u, &guard_cases);
        check_ge_eq("align_ge", ps, 0, n, f32_key(0x41000000u), &guard_cases);
    }

    /* 3. Special FP32 bit patterns at every lane 0..31 and tail + differential fuzzing (5,000+ cases). */
    const uint32_t special_bad[] = {
        0x7FC00000u, 0xFFC00000u, 0x7F800001u, 0xFF800001u, 0x7F800000u, 0xFF800000u
    };
    const uint32_t special_fin[] = {
        0x00000000u, 0x80000000u, 0x00000001u, 0x80000001u,
        0x00800000u, 0x80800000u, 0x7F7FFFFFu, 0xFF7FFFFFu,
        0x3F800000u, 0xBF800000u
    };
    uint32_t fbuf[512];
    for (size_t bi = 0; bi < 6; bi++) {
        size_t n = 97;
        for (size_t pos = 0; pos < n; pos++) {
            for (size_t k = 0; k < n; k++) fbuf[k] = 0x3F800000u;
            fbuf[pos] = special_bad[bi];
            check_greedy_eq("spec_bad", fbuf, 0, n, 0, &fuzz_cases);
            if (pos >= 32 && pos < 64) {
                check_greedy_eq("spec_bad_nz_i", fbuf, 31, n, 0, &fuzz_cases);
            }
        }
    }
    for (size_t fi = 0; fi < sizeof(special_fin) / sizeof(special_fin[0]); fi++) {
        size_t n = 97;
        for (size_t k = 0; k < n; k++) fbuf[k] = 0x80000000u;
        fbuf[0] = special_fin[fi];
        fbuf[31] = special_fin[fi];
        fbuf[63] = special_fin[fi];
        fbuf[96] = special_fin[fi];
        check_greedy_eq("spec_fin", fbuf, 0, n, 0, &fuzz_cases);
        check_greedy_eq("spec_fin_nz_i", fbuf, 1, n, 0, &fuzz_cases);
    }

    uint64_t rng = 0x9e3779b97f4a7c15ULL;
    /* Random FP32 differential fuzzing (~1,200 cases). */
    for (int iter = 0; iter < 1200; iter++) {
        size_t len = (size_t)(xorshift64(&rng) % 256);
        size_t start_i = (len > 0 && (iter % 5 == 0)) ? (size_t)(xorshift64(&rng) % len) : 0;
        uint32_t *ptr = (iter & 1) ? pin_end(&g1, len) : pin_start(&g1, 0);
        for (size_t k = 0; k < len; k++) {
            uint32_t w = (uint32_t)xorshift64(&rng);
            if ((iter % 8 != 0) && ((w & 0x7F800000u) == 0x7F800000u)) w ^= 0x00800000u;
            ptr[k] = w;
        }
        uint64_t init_bk = 0;
        if (iter % 7 == 1) init_bk = 42ULL;
        else if (iter % 7 == 2) init_bk = 1ULL << 32;
        else if (iter % 7 == 3) init_bk = 0xFFFFFFFFULL;
        else if (iter % 7 == 4) init_bk = f32_key(0xC0000000u);
        check_greedy_eq("fuzz_greedy", ptr, start_i, len, init_bk, &fuzz_cases);
    }

    /* nextGeF32 special values (NaNs, +/-Inf, +/-0.0, subnormals, boundary threshKey) & 2,000+ differential fuzz cases. */
    const uint64_t bound_thresh[] = {
        0ULL, 8388608ULL, 8388609ULL, 2147483648ULL, 4286578687ULL, 4286578688ULL, UINT64_MAX
    };
    for (size_t ti = 0; ti < sizeof(bound_thresh) / sizeof(bound_thresh[0]); ti++) {
        uint64_t tk = bound_thresh[ti];
        for (size_t pos = 0; pos < 66; pos++) {
            for (size_t k = 0; k < 66; k++) fbuf[k] = 0xC1200000u; /* -10.0 */
            fbuf[pos] = special_bad[pos % 6];
            check_ge_eq("ge_spec_bad", fbuf, 0, 66, tk, &fuzz_cases);
            fbuf[pos] = special_fin[pos % (sizeof(special_fin) / sizeof(special_fin[0]))];
            check_ge_eq("ge_spec_fin", fbuf, 0, 66, tk, &fuzz_cases);
        }
    }
    for (int iter = 0; iter < 1500; iter++) {
        size_t len = (size_t)(xorshift64(&rng) % 256);
        size_t start_i = (len > 0 && (iter % 4 == 0)) ? (size_t)(xorshift64(&rng) % len) : 0;
        uint32_t *ptr = (iter & 1) ? pin_end(&g1, len) : pin_start(&g1, 0);
        for (size_t k = 0; k < len; k++) {
            uint32_t w = (uint32_t)xorshift64(&rng);
            if ((iter % 9 != 0) && ((w & 0x7F800000u) == 0x7F800000u)) w ^= 0x00800000u;
            ptr[k] = w;
        }
        uint64_t tk = (iter % 10 < 7)
            ? f32_key(((uint32_t)xorshift64(&rng)) & ~0x00800000u)
            : bound_thresh[iter % (sizeof(bound_thresh) / sizeof(bound_thresh[0]))];
        check_ge_eq("fuzz_ge", ptr, start_i, len, tk, &fuzz_cases);
    }

    /* Random word search fuzzing (~1,800 cases across findPrevWord/findPrevZero/findWord). */
    for (int iter = 0; iter < 600; iter++) {
        size_t len = (size_t)(xorshift64(&rng) % 256);
        uint32_t *ptr = (iter & 1) ? pin_end(&g1, len) : pin_start(&g1, 0);
        for (size_t k = 0; k < len; k++) ptr[k] = (uint32_t)(xorshift64(&rng) % 24);
        size_t lo = (len > 0 && (iter % 3 == 0)) ? (size_t)(xorshift64(&rng) % len) : 0;
        size_t cur = (len > 0 && (iter % 4 == 0)) ? (size_t)(xorshift64(&rng) % (len + 1)) : len;
        uint64_t target = (iter % 5 == 0) ? 999u
                        : (iter % 7 == 0) ? (0x100000000ULL | (xorshift64(&rng) % 24))
                        : (xorshift64(&rng) % 24);
        check_search_eq("fuzz_s0", 0, ptr, cur, lo, target, &fuzz_cases);
        check_search_eq("fuzz_s1", 1, ptr, cur, target, 0, &fuzz_cases);
        check_search_eq("fuzz_s2", 2, ptr, lo, len, target, &fuzz_cases);
    }

    /* Exhaustive + random acceptLoop fuzzing (~1,700 cases). */
    for (size_t len = 0; len <= 36; len++) {
        uint32_t *p = pin_end(&g1, len);
        uint32_t *q = pin_end(&g2, len);
        for (size_t k = 0; k < len; k++) { p[k] = (uint32_t)((k + 1) * 7); q[k] = (uint32_t)((k + 2) * 7); }
        uint64_t eos_vals[] = { UINT64_MAX, 1ULL << 32, 0x100000000ULL | 14ULL, 7u, 28u, 0xFFFFFFFFULL };
        for (size_t ei = 0; ei < sizeof(eos_vals) / sizeof(eos_vals[0]); ei++) {
            uint64_t eos = eos_vals[ei];
            if (len >= 6 && eos == 0xFFFFFFFFULL) { p[5] = 0xFFFFFFFFu; q[4] = 0xFFFFFFFFu; }
            check_accept_eq("acc_eos", p, q, eos, len, len + 2, 0, 7u, &fuzz_cases);
            if (len > 0) check_accept_eq("acc_sub", p, q, eos, len - 1, len, 0, 7u, &fuzz_cases);
            if (len >= 6 && eos == 0xFFFFFFFFULL) { p[5] = (uint32_t)(6 * 7); q[4] = (uint32_t)(6 * 7); }
        }
        if (len > 0) {
            for (size_t mp = 0; mp < len && mp < 16; mp++) {
                uint32_t exp0 = (mp == 0) ? 999u : 7u;
                if (mp > 0) q[mp - 1] = 999u;
                check_accept_eq("acc_mis", p, q, UINT64_MAX, len, len + 1, 0, exp0, &fuzz_cases);
                if (mp > 0) q[mp - 1] = (uint32_t)((mp + 1) * 7);
            }
        }
    }
    for (int iter = 0; iter < 1000; iter++) {
        size_t len = (size_t)(xorshift64(&rng) % 64);
        uint32_t *p = pin_end(&g1, len);
        uint32_t *q = pin_end(&g2, len);
        for (size_t k = 0; k < len; k++) {
            p[k] = (uint32_t)(xorshift64(&rng) % 100);
            q[k] = (iter % 3 == 0 && k + 1 < len) ? p[k + 1] : (uint32_t)(xorshift64(&rng) % 100);
        }
        uint64_t bud = (size_t)(xorshift64(&rng) % (len + 8));
        uint64_t lim = (len < bud) ? len : bud;
        uint64_t idx = (lim > 0 && (iter % 4 == 0)) ? (uint64_t)(xorshift64(&rng) % lim) : 0;
        uint64_t eos = (iter % 5 == 0) ? UINT64_MAX : (iter % 5 == 1) ? (1ULL << 32) : (xorshift64(&rng) % 100);
        uint64_t exp0 = (iter & 1) && lim > 0 ? p[idx] : (xorshift64(&rng) % 100);
        check_accept_eq("fuzz_acc", p, q, eos, lim, bud, idx, exp0, &fuzz_cases);
    }

    /* 4. Checked --lib kernels: guard pages, AAPCS64 canaries, IEEE-754 edge cases & differential fuzzing. */
    uint32_t *out_a = (uint32_t *)malloc(2048 * sizeof(uint32_t));
    uint32_t *out_b = (uint32_t *)malloc(2048 * sizeof(uint32_t));
    for (size_t li = 0; li < n_lens; li++) {
        size_t len = lens[li];
        uint32_t *buf = (li & 1) ? pin_end(&g1, len) : pin_start(&g1, (li % 16) * 4);
        if (!(li & 1) && (li % 16) * 4 + len * 4 > g1.page_sz) buf = pin_start(&g1, 0);
        for (size_t k = 0; k < len; k++) buf[k] = (k % 37 == 0) ? 0x41200000u : (uint32_t)(0xBF800000u + (uint32_t)(k * 97));
        if (len > 19) buf[19] = 0x7FC00000u; /* qNaN */
        Words wl = { buf, len };

        FireResult r1 = tramp_lib_greedy(&wl);
        FireResult r0 = ref_lib_greedy(&wl);
        assert(r1.ok == 1 && r0.ok == 1 && r1.value == r0.value);
        guard_cases++;

        uint64_t tbits = 0x40000000u;
        for (uint64_t st = 0; st < 2; st++) {
            FireResult n1 = tramp_lib_nextge(&wl, 0, tbits, st);
            FireResult n0 = ref_lib_nextge(&wl, 0, tbits, st);
            assert(n1.ok == 1 && n0.ok == 1 && n1.value == n0.value);
            guard_cases++;
        }

        size_t cap = (len > 64) ? 16 : (len + 1);
        if (cap > 0) {
            uint32_t *optr = pin_end(&g2, cap);
            MutWords mo1 = { optr, cap };
            MutWords mo0 = { out_b, cap };
            FireResult f1 = tramp_lib_filterge(&wl, tbits, &mo1);
            FireResult f0 = ref_lib_filterge(&wl, tbits, &mo0);
            assert(f1.ok == 1 && f0.ok == 1 && f1.value == f0.value);
            size_t wr = (f1.value > cap) ? cap : (size_t)f1.value;
            assert(memcmp(optr, out_b, wr * 4) == 0);
            guard_cases++;
        }
    }

    for (int iter = 0; iter < 1500; iter++) {
        size_t len = (size_t)(xorshift64(&rng) % 200);
        uint32_t *buf = (iter & 1) ? pin_end(&g1, len) : pin_start(&g1, 0);
        for (size_t k = 0; k < len; k++) {
            uint32_t w = (uint32_t)xorshift64(&rng);
            if ((iter % 6 != 0) && ((w & 0x7F800000u) == 0x7F800000u)) w ^= 0x00800000u;
            buf[k] = w;
        }
        if (iter % 11 == 0 && len > 0) buf[xorshift64(&rng) % len] = special_bad[iter % 6];
        Words wl = { buf, len };

        FireResult g_opt = tramp_lib_greedy(&wl);
        FireResult g_ref = ref_lib_greedy(&wl);
        assert(g_opt.ok == 1 && g_ref.ok == 1 && g_opt.value == g_ref.value);
        uint64_t g_c = (len == 0) ? (UINT64_MAX - 1) : ref_greedy(buf, 0, len, 0, 0);
        assert(g_opt.value == g_c);
        fuzz_cases++;

        uint32_t tb = (iter % 8 == 0) ? special_bad[iter % 6]
                    : (iter % 8 == 1) ? special_fin[iter % 10]
                    : (uint32_t)xorshift64(&rng);
        uint64_t start = (len > 0 && (iter % 5 == 0)) ? (uint64_t)(xorshift64(&rng) % (len + 3)) : 0;
        uint64_t strict = (uint64_t)(iter & 1);
        FireResult ng_opt = tramp_lib_nextge(&wl, start, (uint64_t)tb, strict);
        FireResult ng_ref = ref_lib_nextge(&wl, start, (uint64_t)tb, strict);
        assert(ng_opt.ok == 1 && ng_ref.ok == 1 && ng_opt.value == ng_ref.value);
        fuzz_cases++;

        size_t cap = (iter % 19 == 0) ? 0 : (size_t)(xorshift64(&rng) % 64);
        MutWords mo1 = { out_a, cap }, mo0 = { out_b, cap };
        FireResult fg_opt = tramp_lib_filterge(&wl, (uint64_t)tb, &mo1);
        FireResult fg_ref = ref_lib_filterge(&wl, (uint64_t)tb, &mo0);
        assert(fg_opt.ok == 1 && fg_ref.ok == 1 && fg_opt.value == fg_ref.value);
        size_t wr = (fg_opt.value > cap) ? cap : (size_t)fg_opt.value;
        if (wr > 0) assert(memcmp(out_a, out_b, wr * 4) == 0);
        fuzz_cases++;

        uint64_t target = (len > 0 && (iter % 3 == 0)) ? (uint64_t)buf[xorshift64(&rng) % len] : 999999ULL;
        FireResult ws_opt = tramp_lib_wsearch(&wl, len, 0, target);
        FireResult ws_ref = ref_lib_wsearch(&wl, len, 0, target);
        assert(ws_opt.ok == 1 && ws_ref.ok == 1 && ws_opt.value == ws_ref.value);
        fuzz_cases++;

        size_t alen = len % 48;
        uint32_t *pa = pin_end(&g2, alen);
        for (size_t k = 0; k < alen; k++) pa[k] = (iter % 2 == 0 && k + 1 < len) ? buf[k + 1] : (uint32_t)(xorshift64(&rng) % 50);
        Words wa = { pa, alen };
        uint64_t lim = (len < alen) ? len : alen;
        uint64_t bud = lim + (xorshift64(&rng) % 3);
        FireResult acc_opt = tramp_lib_waccept(&wl, &wa, 999, lim, bud, lim > 0 ? buf[0] : 0);
        FireResult acc_ref = ref_lib_waccept(&wl, &wa, 999, lim, bud, lim > 0 ? buf[0] : 0);
        assert(acc_opt.ok == 1 && acc_ref.ok == 1 && acc_opt.value == acc_ref.value);
        fuzz_cases++;
    }
    free(out_a);
    free(out_b);

    free_guard_buf(&g1);
    free_guard_buf(&g2);
    printf("PASS: ARM64 NEON safety verified (%zu guard-page checks, %zu differential/fuzz checks, AAPCS64 canaries clean)\n",
           guard_cases, fuzz_cases);
    return 0;
}
'''


def check(compiler=FIREC):
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        raise RuntimeError('check_neon_safety.py requires macOS arm64')
    with tempfile.TemporaryDirectory(prefix='fire-neon-safety-') as scratch:
        tmp = Path(scratch)
        neon_op_o = tmp / 'neon_op.o'
        neon_acc_o = tmp / 'neon_acc.o'
        scalar_op_o = tmp / 'scalar_op.o'
        scalar_acc_o = tmp / 'scalar_acc.o'

        neon_op_o.write_bytes(sp.check_output(
            [compiler, '--macos-arm64', '--system', 'neon_op'], input=PROGRAM.encode(), timeout=30))
        neon_acc_o.write_bytes(sp.check_output(
            [compiler, '--macos-arm64', '--system', 'neon_acc'], input=ACCEPT_PROGRAM.encode(), timeout=30))
        scalar_op_o.write_bytes(sp.check_output(
            [compiler, '--macos-arm64', '--system-scalar'], input=PROGRAM.encode(), timeout=30))
        scalar_acc_o.write_bytes(sp.check_output(
            [compiler, '--macos-arm64', '--system-scalar'], input=ACCEPT_PROGRAM.encode(), timeout=30))

        lib_specs = [
            ('greedy', GREEDY_FIRE),
            ('nextge', NEXT_GE_FIRE),
            ('filterge', FILTER_GE_FIRE),
            ('wsearch', WORD_SEARCH_FIRE),
            ('waccept', WORD_ACCEPT_FIRE),
        ]
        lib_objs, ref_objs = [], []
        for name, src in lib_specs:
            lo = tmp / f'lib_{name}.o'
            ro = tmp / f'ref_{name}.o'
            lo.write_bytes(sp.check_output(
                [compiler, '--macos-arm64', '--lib', f'lib_{name}'], input=src.encode(), timeout=30))
            ro.write_bytes(sp.check_output(
                [compiler, '--macos-arm64', '--lib-reference', f'ref_{name}'], input=src.encode(), timeout=30))
            lib_objs.append(str(lo))
            ref_objs.append(str(ro))

        tramp_s = tmp / 'tramp.s'
        harness_c = tmp / 'harness.c'
        tramp_s.write_text(TRAMPOLINE_ASM)
        harness_c.write_text(HARNESS_C)

        scalar_op_so = tmp / 'scalar_op.dylib'
        scalar_acc_so = tmp / 'scalar_acc.dylib'
        ref_lib_so = tmp / 'ref_lib.dylib'
        harness_bin = tmp / 'harness'

        sp.run(['cc', '-arch', 'arm64', '-dynamiclib', str(scalar_op_o), '-o', str(scalar_op_so)], check=True)
        sp.run(['cc', '-arch', 'arm64', '-dynamiclib', str(scalar_acc_o), '-o', str(scalar_acc_so)], check=True)
        sp.run(['cc', '-arch', 'arm64', '-dynamiclib', *ref_objs, '-o', str(ref_lib_so)], check=True)
        sp.run(['cc', '-arch', 'arm64', '-O2', str(harness_c), str(tramp_s), str(neon_op_o), str(neon_acc_o),
                *lib_objs, '-o', str(harness_bin)], check=True)

        out = sp.check_output([str(harness_bin), str(scalar_op_so), str(scalar_acc_so), str(ref_lib_so)], text=True)
        print(out.strip())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('compiler', nargs='?', type=Path, default=FIREC)
    check(parser.parse_args().compiler)
