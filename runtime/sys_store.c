// Bounds-checked Store handle table (zero codecs/algorithms; pure allocation + bounds checks).
#include "sys_services.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void fire_sys_fatal(const char *reason) {
    fprintf(stderr, "Fire runtime error: %s\n", reason ? reason : "fatal");
    _Exit(EXIT_FAILURE);
}

typedef struct {
    uint8_t *ptr;
    uint64_t len;
    uint8_t alive;
    uint8_t readonly;
} FireStoreSlot;

typedef struct {
    uint64_t ptr_val;
    uint64_t len;
    uint64_t handle;
} FireLitEntry;

enum {
    FIRE_STORE_INIT_CAP = 4096,
    FIRE_STORE_MAX_CAP = 1048576
};

static FireStoreSlot *g_stores = NULL;
static uint64_t g_store_cap = 0;
static uint64_t g_store_next = 1;
static uint64_t *g_store_free = NULL;
static uint64_t g_store_free_len = 0;
static uint64_t g_store_free_cap = 0;

static FireLitEntry *g_lits = NULL;
static uint64_t g_lit_cap = 0;
static uint64_t g_lit_count = 0;

static void ensure_store_capacity(void) {
    if (!g_stores) {
        g_store_cap = FIRE_STORE_INIT_CAP;
        g_stores = calloc((size_t)g_store_cap, sizeof(*g_stores));
        if (!g_stores) fire_sys_fatal("out of memory initializing Store table");
        g_store_next = 1;
    }
    if (g_store_next >= g_store_cap) {
        uint64_t ncap = g_store_cap * 2;
        if (ncap > FIRE_STORE_MAX_CAP) fire_sys_fatal("Store handle table limit exceeded");
        FireStoreSlot *next = realloc(g_stores, (size_t)ncap * sizeof(*next));
        if (!next) fire_sys_fatal("out of memory growing Store table");
        memset(next + g_store_cap, 0, (size_t)(ncap - g_store_cap) * sizeof(*next));
        g_stores = next;
        g_store_cap = ncap;
    }
}

static uint64_t alloc_store_slot(uint8_t *ptr, uint64_t len, uint8_t readonly) {
    uint64_t h = 0;
    if (g_store_free_len > 0) {
        h = g_store_free[--g_store_free_len];
    } else {
        ensure_store_capacity();
        h = g_store_next++;
    }
    g_stores[h].ptr = ptr;
    g_stores[h].len = len;
    g_stores[h].alive = 1;
    g_stores[h].readonly = readonly;
    return h;
}

uint64_t fire_sys_store_register_owned(void *ptr, uint64_t len) {
    if (!ptr && len > 0) fire_sys_fatal("null buffer registered in Store");
    return alloc_store_slot((uint8_t *)ptr, len, 0);
}

static FireStoreSlot *get_store(uint64_t h) {
    if (h == 0 || h >= g_store_next || !g_stores || !g_stores[h].alive) {
        fire_sys_fatal("invalid or freed Store handle");
    }
    return &g_stores[h];
}

void *fire_sys_store_ptr(uint64_t h, uint64_t off, uint64_t len, int need_write) {
    FireStoreSlot *s = get_store(h);
    if (need_write && s->readonly) fire_sys_fatal("write attempted on read-only Store literal");
    if (off > s->len || len > s->len - off) fire_sys_fatal("Store access out of bounds");
    return s->ptr + off;
}

int fire_sys_store_cstr(uint64_t h, uint64_t off, uint64_t len, char *out, size_t cap) {
    if (!out || cap == 0 || len >= cap) return 0;
    const uint8_t *p = (const uint8_t *)fire_sys_store_ptr(h, off, len, 0);
    if (len > 0 && memchr(p, '\0', (size_t)len) != NULL) return 0;
    if (len > 0) memcpy(out, p, (size_t)len);
    out[len] = '\0';
    return 1;
}

void fire_sys_check_view(const FireBuffer *v) {
    if (!v || v->error || v->length > ((SIZE_MAX - sizeof(FireBuffer)) / sizeof(uint64_t))) {
        fire_sys_fatal("invalid View");
    }
    for (uint64_t i = 0; i < v->length; ++i) {
        if (v->words[i] > 255) fire_sys_fatal("View byte > 255");
    }
}

static void rehash_lits(uint64_t ncap) {
    FireLitEntry *nt = calloc((size_t)ncap, sizeof(*nt));
    if (!nt) fire_sys_fatal("out of memory growing Store.lit table");
    uint64_t mask = ncap - 1;
    for (uint64_t i = 0; i < g_lit_cap; ++i) {
        if (g_lits[i].handle == 0) continue;
        uint64_t h = ((g_lits[i].ptr_val * 11400714819323198485ull) ^ (g_lits[i].len * 0x9e3779b97f4a7c15ull)) & mask;
        while (nt[h].handle != 0) h = (h + 1) & mask;
        nt[h] = g_lits[i];
    }
    free(g_lits);
    g_lits = nt;
    g_lit_cap = ncap;
}

uint64_t fire_sys_store_lit(uint64_t ptr_u64, uint64_t len) {
    if (!g_lits) rehash_lits(2048);
    if ((g_lit_count + 1) * 10 >= g_lit_cap * 7) rehash_lits(g_lit_cap * 2);
    uint64_t mask = g_lit_cap - 1;
    uint64_t idx = ((ptr_u64 * 11400714819323198485ull) ^ (len * 0x9e3779b97f4a7c15ull)) & mask;
    while (g_lits[idx].handle != 0) {
        if (g_lits[idx].ptr_val == ptr_u64 && g_lits[idx].len == len) {
            return g_lits[idx].handle;
        }
        idx = (idx + 1) & mask;
    }
    uint8_t *p = (uint8_t *)(uintptr_t)ptr_u64;
    if (!p && len > 0) fire_sys_fatal("null Store.lit pointer");
    uint64_t handle = alloc_store_slot(p, len, 1);
    g_lits[idx].ptr_val = ptr_u64;
    g_lits[idx].len = len;
    g_lits[idx].handle = handle;
    g_lit_count++;
    return handle;
}

uint64_t fire_sys_store_alloc(uint64_t bytes) {
    if (bytes > (uint64_t)SIZE_MAX) fire_sys_fatal("Store.alloc size overflow");
    size_t sz = bytes == 0 ? 1 : (size_t)bytes;
    uint8_t *p = calloc(1, sz);
    if (!p) fire_sys_fatal("out of memory in Store.alloc");
    return alloc_store_slot(p, bytes, 0);
}

uint64_t fire_sys_store_free(uint64_t h) {
    if (h == 0) return 0;
    FireStoreSlot *s = get_store(h);
    if (s->readonly) fire_sys_fatal("Store.free attempted on read-only literal");
    free(s->ptr);
    memset(s, 0, sizeof(*s));
    if (g_store_free_len == g_store_free_cap) {
        uint64_t ncap = g_store_free_cap ? g_store_free_cap * 2 : 1024;
        uint64_t *nf = realloc(g_store_free, (size_t)ncap * sizeof(*nf));
        if (!nf) fire_sys_fatal("out of memory in Store free-list");
        g_store_free = nf;
        g_store_free_cap = ncap;
    }
    g_store_free[g_store_free_len++] = h;
    return 0;
}

uint64_t fire_sys_store_len(uint64_t h) {
    return get_store(h)->len;
}

uint64_t fire_sys_store_u8(uint64_t h, uint64_t off) {
    return ((const uint8_t *)fire_sys_store_ptr(h, off, 1, 0))[0];
}

uint64_t fire_sys_store_set_u8(uint64_t h, uint64_t off, uint64_t val) {
    ((uint8_t *)fire_sys_store_ptr(h, off, 1, 1))[0] = (uint8_t)val;
    return val & 0xffu;
}

uint64_t fire_sys_store_u16(uint64_t h, uint64_t off) {
    uint16_t v = 0;
    memcpy(&v, fire_sys_store_ptr(h, off, 2, 0), 2);
    return v;
}

uint64_t fire_sys_store_set_u16(uint64_t h, uint64_t off, uint64_t val) {
    uint16_t v = (uint16_t)val;
    memcpy(fire_sys_store_ptr(h, off, 2, 1), &v, 2);
    return v;
}

uint64_t fire_sys_store_u32(uint64_t h, uint64_t off) {
    uint32_t v = 0;
    memcpy(&v, fire_sys_store_ptr(h, off, 4, 0), 4);
    return v;
}

uint64_t fire_sys_store_set_u32(uint64_t h, uint64_t off, uint64_t val) {
    uint32_t v = (uint32_t)val;
    memcpy(fire_sys_store_ptr(h, off, 4, 1), &v, 4);
    return v;
}

uint64_t fire_sys_store_u64(uint64_t h, uint64_t off) {
    uint64_t v = 0;
    memcpy(&v, fire_sys_store_ptr(h, off, 8, 0), 8);
    return v;
}

uint64_t fire_sys_store_set_u64(uint64_t h, uint64_t off, uint64_t val) {
    memcpy(fire_sys_store_ptr(h, off, 8, 1), &val, 8);
    return val;
}

uint64_t fire_sys_store_word(uint64_t h, uint64_t idx) {
    if (idx > (UINT64_MAX - 8) / 8) fire_sys_fatal("Store.word index overflow");
    return fire_sys_store_u64(h, idx * 8);
}

uint64_t fire_sys_store_set_word(uint64_t h, uint64_t idx, uint64_t val) {
    if (idx > (UINT64_MAX - 8) / 8) fire_sys_fatal("Store.setWord index overflow");
    return fire_sys_store_set_u64(h, idx * 8, val);
}

uint64_t fire_sys_store_word32(uint64_t h, uint64_t idx) {
    if (idx > (UINT64_MAX - 4) / 4) fire_sys_fatal("Store.word32 index overflow");
    return fire_sys_store_u32(h, idx * 4);
}

uint64_t fire_sys_store_set_word32(uint64_t h, uint64_t idx, uint64_t val) {
    if (idx > (UINT64_MAX - 4) / 4) fire_sys_fatal("Store.setWord32 index overflow");
    return fire_sys_store_set_u32(h, idx * 4, val);
}

uint64_t fire_sys_store_copy(uint64_t dst_h, uint64_t dst_off, uint64_t src_h, uint64_t src_off, uint64_t n) {
    void *dst = fire_sys_store_ptr(dst_h, dst_off, n, 1);
    const void *src = fire_sys_store_ptr(src_h, src_off, n, 0);
    if (n > 0) memmove(dst, src, (size_t)n);
    return 0;
}

uint64_t fire_sys_store_cmp(uint64_t ah, uint64_t aoff, uint64_t bh, uint64_t boff, uint64_t n) {
    const void *a = fire_sys_store_ptr(ah, aoff, n, 0);
    const void *b = fire_sys_store_ptr(bh, boff, n, 0);
    if (n == 0) return 0;
    return memcmp(a, b, (size_t)n) == 0 ? 0 : 1;
}

uint64_t fire_sys_store_from_view(const FireBuffer *v) {
    fire_sys_check_view(v);
    size_t sz = v->length == 0 ? 1 : (size_t)v->length;
    uint8_t *p = calloc(1, sz);
    if (!p) fire_sys_fatal("out of memory in Store.fromView");
    for (uint64_t i = 0; i < v->length; ++i) p[i] = (uint8_t)v->words[i];
    return alloc_store_slot(p, v->length, 0);
}

uint64_t fire_sys_store_cmp_view(uint64_t h, uint64_t off, uint64_t n, const FireBuffer *v) {
    fire_sys_check_view(v);
    const uint8_t *p = (const uint8_t *)fire_sys_store_ptr(h, off, n, 0);
    if (n != v->length) return 1;
    for (uint64_t i = 0; i < n; ++i) {
        if (p[i] != (uint8_t)v->words[i]) return 1;
    }
    return 0;
}

uint64_t fire_sys_store_copy_view(uint64_t h, uint64_t off, const FireBuffer *v) {
    fire_sys_check_view(v);
    uint8_t *dst = (uint8_t *)fire_sys_store_ptr(h, off, v->length, 1);
    for (uint64_t i = 0; i < v->length; ++i) dst[i] = (uint8_t)v->words[i];
    return v->length;
}
