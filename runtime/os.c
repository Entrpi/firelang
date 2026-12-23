// Thin portable POSIX/Darwin C11 OS runtime for pure-Fire standalone CLIs.
#ifdef __APPLE__
#ifndef _DARWIN_C_SOURCE
#define _DARWIN_C_SOURCE
#endif
#else
#define _GNU_SOURCE
#endif
#include "os.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#ifdef __linux__
#include <sys/syscall.h>
#endif
#ifdef __APPLE__
#include <sys/attr.h>
enum { FIRE_VREG = 1, FIRE_VDIR = 2, FIRE_VLNK = 5 }; /* documented fsobj_type_t values from getattrlist(2) */
#endif

enum { DIR_CHUNK = 64, DIR_CHUNKS = 1024, BULK_CAP = 65536 };
/* One slot per descriptor, so threads on different descriptors never contend. `own` is the stream that dir_readnames
   made and fire_os_close closes. */
typedef struct { pthread_mutex_t lock; DIR *dp, *own; uint32_t gen; } DirSlot;
static uint64_t g_argc;
static const char *const *g_argv;
static DirSlot *g_dir_chunks[DIR_CHUNKS];
static uint64_t g_writes; /* low half: writes under way in any thread; high half: calls of fire_os_exit */

static _Noreturn void os_fatal(const char *s) { fprintf(stderr, "Fire os: %s\n", s); _Exit(1); }
static uint64_t map_errno(int e) {
    switch (e) {
        case ENOENT: return FIRE_OS_ERR_MISSING;
        case EACCES: case EPERM: case EROFS: return FIRE_OS_ERR_DENIED;
        case EINVAL: case EBADF: case ENAMETOOLONG: case ENOTDIR:
        case EISDIR: case ELOOP: case ESPIPE: case EFAULT: case ERANGE: return FIRE_OS_ERR_INVALID;
        default: return FIRE_OS_ERR_FAILURE;
    }
}
static uint64_t clamp_err(uint64_t err, int allow_missing, int allow_denied) {
    if (err == FIRE_OS_ERR_MISSING && !allow_missing) return FIRE_OS_ERR_FAILURE;
    if (err == FIRE_OS_ERR_DENIED && !allow_denied) return FIRE_OS_ERR_FAILURE;
    return err;
}
/* Generated code reads both words right after the call and never frees the pair. */
static FireBuffer *make_pair(uint64_t v, uint64_t err) {
    static _Thread_local uint64_t pair[4] = {2, 0, 0, 0};
    pair[2] = v; pair[3] = err; return (FireBuffer *)pair;
}
static FireBuffer *invalid(void) { return make_pair(0, FIRE_OS_ERR_INVALID); }
static uint64_t path_to_cstr(const FireBytes *path, char stack[4096], char **out) {
    if (!path || (path->len > 0 && !path->ptr) || path->len >= FIRE_OS_MAX_BYTES) return FIRE_OS_ERR_INVALID;
    if (path->len > 0 && memchr(path->ptr, 0, path->len)) return FIRE_OS_ERR_INVALID;
    size_t n = (size_t)path->len; char *dst = (n < 4096) ? stack : malloc(n + 1);
    if (!dst) return FIRE_OS_ERR_FAILURE;
    if (n > 0) memcpy(dst, path->ptr, n);
    dst[n] = '\0'; *out = dst; return FIRE_OS_OK;
}
static void buf_ensure_cap(FireByteBuf *b, uint64_t need) {
    if (need > FIRE_OS_MAX_BYTES) os_fatal("ByteBuf capacity overflow");
    if (need <= b->cap && !b->error) return;
    uint64_t want = (b->error && b->len > need) ? b->len : need, cap = b->cap ? b->cap : 64;
    while (cap < want) cap = (cap <= FIRE_OS_MAX_BYTES / 2) ? cap * 2 : FIRE_OS_MAX_BYTES;
    uint8_t *p = b->error ? malloc((size_t)cap) : realloc(b->data, (size_t)cap);
    if (!p) os_fatal("cannot grow ByteBuf");
    if (b->error) { if (b->len) memcpy(p, b->data, (size_t)b->len); munmap(b->data, (size_t)b->error); b->error = 0; }
    b->data = p; b->cap = cap;
}

/* Cli */
void fire_os_init_args(int argc, char **argv) { g_argc = (argc > 0 && argv) ? (uint64_t)argc : 0; g_argv = (argc > 0 && argv) ? (const char *const *)argv : NULL; }
uint64_t fire_os_argc(void) { return g_argc; }
const char *fire_os_argv_raw(uint64_t i) { return (i < g_argc && g_argv) ? g_argv[i] : NULL; }
FireByteBuf *fire_os_arg_copy(uint64_t i, FireByteBuf *dst) {
    if (i >= g_argc || !g_argv) os_fatal("argv index out of bounds");
    const char *s = g_argv[i] ? g_argv[i] : ""; uint64_t n = (uint64_t)strlen(s);
    if (n > FIRE_OS_MAX_BYTES) os_fatal("argv string too long");
    FireByteBuf *out = dst ? dst : fire_os_buf_alloc(n);
    if (dst) { out->len = 0; buf_ensure_cap(out, n); }
    if (n > 0) memcpy(out->data, s, (size_t)n);
    out->len = n; out->error = 0; return out;
}
/* The processors this process may run on. */
uint64_t fire_os_cpus(void) {
#ifdef __linux__
    cpu_set_t set;
    if (sched_getaffinity(0, sizeof(set), &set) == 0) return (uint64_t)CPU_COUNT(&set);
#endif
    long n = sysconf(_SC_NPROCESSORS_ONLN); return n > 0 ? (uint64_t)n : 1;
}
_Noreturn void fire_os_exit(uint64_t code) { /* the first call ends the process, once the writes of other threads are complete */
    if (__atomic_fetch_add(&g_writes, 1ULL << 32, __ATOMIC_SEQ_CST) >> 32) for (;;) pause();
    while ((uint32_t)__atomic_load_n(&g_writes, __ATOMIC_SEQ_CST)) nanosleep(&(struct timespec){0, 50000}, NULL);
    fflush(NULL); exit((int)(code & 0xffU));
}

/* ByteBuf */
typedef struct { FireByteBuf *b[8]; uint32_t n; } BufPool;
static _Thread_local BufPool *g_pool;
static pthread_key_t g_pool_key;
static pthread_once_t g_pool_once = PTHREAD_ONCE_INIT;
static void pool_drain(void *p) { BufPool *pl = p; while (pl->n) { FireByteBuf *b = pl->b[--pl->n]; free(b->data); free(b); } free(pl); }
static void pool_key(void) { if (pthread_key_create(&g_pool_key, pool_drain)) os_fatal("cannot create thread key"); }
static BufPool *pool_open(void) { /* the key frees a worker's spare buffers when its thread ends */
    BufPool *pl = calloc(1, sizeof(*pl)); pthread_once(&g_pool_once, pool_key);
    if (!pl || pthread_setspecific(g_pool_key, pl)) os_fatal("cannot allocate buffer pool");
    return (g_pool = pl);
}
static inline BufPool *pool(void) { return g_pool ? g_pool : pool_open(); }
static FireByteBuf *buf_alloc_fill(uint64_t len, int val) {
    if (len > FIRE_OS_MAX_BYTES) os_fatal("ByteBuf size overflow");
    BufPool *pl = pool();
    if (len <= BULK_CAP && pl->n > 0) {
        FireByteBuf *b = pl->b[--pl->n];
        if (len > b->cap) { uint8_t *p = realloc(b->data, (size_t)len); if (!p) os_fatal("cannot allocate ByteBuf data"); b->data = p; b->cap = len; }
        if (len > 0) memset(b->data, val, (size_t)len);
        b->len = len; b->error = 0; return b;
    }
    FireByteBuf *b = calloc(1, sizeof(FireByteBuf)); if (!b) os_fatal("cannot allocate ByteBuf");
    if (len > 0) { if (!(b->data = val ? malloc((size_t)len) : calloc(1, (size_t)len))) os_fatal("cannot allocate ByteBuf data"); if (val) memset(b->data, val, (size_t)len); b->len = b->cap = len; }
    return b;
}
FireByteBuf *fire_os_buf_alloc(uint64_t len) {
    BufPool *pl = pool();
    if (len == 0 && pl->n > 0) { FireByteBuf *b = pl->b[--pl->n]; b->len = 0; b->error = 0; return b; }
    return buf_alloc_fill(len, 0);
}
FireByteBuf *fire_os_buf_fill(uint64_t len, uint64_t v) { return buf_alloc_fill(len, (int)(v & 0xffU)); }
uint64_t fire_os_buf_len(const FireByteBuf *b) { if (!b) os_fatal("null ByteBuf"); return b->len; }
uint64_t fire_os_buf_cap(const FireByteBuf *b) { if (!b) os_fatal("null ByteBuf"); return b->cap; }
FireByteBuf *fire_os_buf_grow(FireByteBuf *b, uint64_t n) {
    if (!b || n > FIRE_OS_MAX_BYTES) os_fatal("ByteBuf grow invalid");
    if (n <= b->len) return b;
    buf_ensure_cap(b, n); memset(b->data + b->len, 0, (size_t)(n - b->len)); b->len = n; return b;
}
FireByteBuf *fire_os_buf_reserve(FireByteBuf *b, uint64_t cap) {
    if (!b || cap > FIRE_OS_MAX_BYTES) os_fatal("ByteBuf reserve invalid");
    if (cap > b->cap || b->error) buf_ensure_cap(b, cap);
    return b;
}
FireByteBuf *fire_os_buf_trunc(FireByteBuf *b, uint64_t n) { if (!b || n > b->len) os_fatal("ByteBuf truncate out of bounds"); b->len = n; return b; }
uint64_t fire_os_buf_free(FireByteBuf *b) {
    if (!b) return 0;
    BufPool *pl = pool();
    if (!b->error && b->cap > 0 && b->cap <= BULK_CAP && pl->n < 8) { pl->b[pl->n++] = b; return 0; }
    if (b->error) munmap(b->data, (size_t)b->error); else free(b->data);
    free(b); return 0;
}
uint64_t fire_os_buf_get(const FireByteBuf *b, uint64_t i) { if (!b || i >= b->len) os_fatal("ByteBuf index out of bounds"); return (uint64_t)b->data[i]; }
FireByteBuf *fire_os_buf_set(FireByteBuf *b, uint64_t i, uint64_t v) { if (!b || i >= b->len) os_fatal("ByteBuf index out of bounds"); b->data[i] = (uint8_t)(v & 0xffU); return b; }
FireByteBuf *fire_os_buf_copy(FireByteBuf *dst, uint64_t d, const FireBytes *src, uint64_t s, uint64_t n) {
    if (!dst || !src || d > dst->len || n > dst->len - d || s > src->len || n > src->len - s ||
        (n > 0 && (!dst->data || !src->ptr))) os_fatal("ByteBuf copy out of bounds");
    if (n > 0) memmove(dst->data + d, src->ptr + s, (size_t)n);
    return dst;
}
FireByteBuf *fire_os_buf_push(FireByteBuf *b, uint64_t byte) {
    if (!b || b->len >= FIRE_OS_MAX_BYTES) os_fatal("ByteBuf push overflow");
    buf_ensure_cap(b, b->len + 1); b->data[b->len++] = (uint8_t)(byte & 0xffU); return b;
}
FireByteBuf *fire_os_buf_push64(FireByteBuf *b, uint64_t val) {
    if (!b || b->len > FIRE_OS_MAX_BYTES - 8) os_fatal("ByteBuf push64 overflow");
    buf_ensure_cap(b, b->len + 8); memcpy(b->data + b->len, &val, 8); b->len += 8; return b;
}
FireByteBuf *fire_os_buf_append(FireByteBuf *b, const FireBytes *src) {
    if (!b || !src || (src->len > 0 && !src->ptr)) os_fatal("ByteBuf append invalid");
    if (src->len == 0) return b;
    if (b->len > FIRE_OS_MAX_BYTES || src->len > FIRE_OS_MAX_BYTES - b->len) os_fatal("ByteBuf size overflow");
    buf_ensure_cap(b, b->len + src->len); memcpy(b->data + b->len, src->ptr, src->len); b->len += src->len; return b;
}
static uint8_t *buf_word_ptr(const FireByteBuf *b, uint64_t wi) { if (!b || b->len < 8 || wi > (b->len - 8) / 8) os_fatal("ByteBuf word index out of bounds"); return b->data + wi * 8; }
uint64_t fire_os_buf_get64(const FireByteBuf *b, uint64_t wi) { const uint8_t *p = buf_word_ptr(b, wi); uint64_t v; memcpy(&v, p, 8); return v; }
FireByteBuf *fire_os_buf_set64(FireByteBuf *b, uint64_t wi, uint64_t val) { uint8_t *p = buf_word_ptr(b, wi); memcpy(p, &val, 8); return b; }

/* Appends the environment, each NAME=value with its NUL. */
extern char **environ;
uint64_t fire_os_environ(FireByteBuf *dst) {
    uint64_t n = 0;
    for (char **e = environ; e && *e; ++e, ++n) fire_os_buf_append(dst, &(FireBytes){(uint8_t *)*e, strlen(*e) + 1});
    return n;
}

/* Io */
uint64_t fire_os_now(void) { return (uint64_t)time(NULL); }
static int translate_flags(uint64_t flags, int *oflags) {
    static const struct { uint64_t f; int p; } map[] = {
        {FIRE_O_CREAT, O_CREAT}, {FIRE_O_EXCL, O_EXCL}, {FIRE_O_TRUNC, O_TRUNC}, {FIRE_O_APPEND, O_APPEND},
        {FIRE_O_DIRECTORY, O_DIRECTORY}, {FIRE_O_NOFOLLOW, O_NOFOLLOW}, {FIRE_O_NONBLOCK, O_NONBLOCK}
    };
    uint64_t acc = flags & FIRE_O_ACCMODE;
    if (flags > 1023 || acc == 3) return -1;
    int f = acc == FIRE_O_RDONLY ? O_RDONLY : acc == FIRE_O_WRONLY ? O_WRONLY : O_RDWR;
    for (size_t i = 0; i < sizeof(map) / sizeof(map[0]); ++i) if (flags & map[i].f) f |= map[i].p;
    *oflags = f | O_CLOEXEC; return 0;
}
static int parse_dirfd(uint64_t dfd, int *out) {
    if (dfd == FIRE_OS_AT_FDCWD) { *out = AT_FDCWD; return 0; }
    return dfd > INT_MAX ? -1 : (*out = (int)dfd, 0);
}
FireBuffer *fire_os_openat(uint64_t dirfd, const FireBytes *path, uint64_t flags, uint64_t mode) {
    int dfd = 0, oflags = 0, fd;
    if (parse_dirfd(dirfd, &dfd) || translate_flags(flags, &oflags)) return invalid();
    char stack[4096], *cpath = NULL; uint64_t perr = path_to_cstr(path, stack, &cpath);
    if (perr) return make_pair(0, perr);
    do fd = openat(dfd, cpath, oflags, (mode_t)(mode & 07777U)); while (fd < 0 && errno == EINTR);
    int saved = errno; if (cpath != stack) free(cpath);
    return fd < 0 ? make_pair(0, map_errno(saved)) : make_pair((uint64_t)fd, 0);
}
FireBuffer *fire_os_open(const FireBytes *p, uint64_t f, uint64_t m) { return fire_os_openat(FIRE_OS_AT_FDCWD, p, f, m); }
static DirSlot *dir_slot(int fd, int create) {
    if (fd < 0 || fd >= DIR_CHUNK * DIR_CHUNKS) return NULL;
    DirSlot **at = &g_dir_chunks[fd / DIR_CHUNK], *ch = __atomic_load_n(at, __ATOMIC_ACQUIRE);
    if (!ch && create) {
        DirSlot *fresh = calloc(DIR_CHUNK, sizeof(*fresh)); if (!fresh) return NULL;
        for (int i = 0; i < DIR_CHUNK; ++i) { pthread_mutex_init(&fresh[i].lock, NULL); fresh[i].gen = 1; }
        if (__atomic_compare_exchange_n(at, &ch, fresh, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) ch = fresh; else free(fresh);
    }
    return ch ? &ch[fd % DIR_CHUNK] : NULL;
}
uint64_t fire_os_close(uint64_t fd) {
    if (fd <= 2 || fd > INT_MAX) return FIRE_OS_ERR_INVALID;
    DirSlot *s = dir_slot((int)fd, 1);
    if (s) pthread_mutex_lock(&s->lock);
    int owned = s && s->dp, rc, saved; DIR *own = s ? s->own : NULL; /* only closedir may close a stream's fd */
    if (own) s->own = NULL;
    rc = owned ? 0 : own ? closedir(own) : close((int)fd); saved = errno;
    if (s) pthread_mutex_unlock(&s->lock);
    return owned ? FIRE_OS_ERR_INVALID : rc ? clamp_err(map_errno(saved), 0, 0) : 0;
}

static FireBuffer *do_io(int kind, uint64_t fd, void *buf, uint64_t len, uint64_t off) {
    if (fd > INT_MAX || (len > 0 && !buf) || (kind == 1 && off > (uint64_t)INT64_MAX)) return invalid();
    uint8_t dummy = 0; void *p = len ? buf : &dummy;
    size_t n = len > INT_MAX ? INT_MAX : len; ssize_t rc;
    if (kind == 2 && __atomic_fetch_add(&g_writes, 1, __ATOMIC_SEQ_CST) >> 32) { __atomic_fetch_sub(&g_writes, 1, __ATOMIC_SEQ_CST); for (;;) pause(); }
    do { rc = (kind == 0) ? read((int)fd, p, n) : (kind == 1) ? pread((int)fd, p, n, (off_t)off) : write((int)fd, p, n); }
    while (rc < 0 && errno == EINTR);
    if (kind == 2) __atomic_fetch_sub(&g_writes, 1, __ATOMIC_SEQ_CST);
    return rc < 0 ? make_pair(0, clamp_err(map_errno(errno), 0, 1)) : make_pair((uint64_t)rc, 0);
}
FireBuffer *fire_os_read(uint64_t fd, const FireMutBytes *d) { return d ? do_io(0, fd, d->ptr, d->len, 0) : invalid(); }
FireBuffer *fire_os_pread(uint64_t fd, const FireMutBytes *d, uint64_t off) { return d ? do_io(1, fd, d->ptr, d->len, off) : invalid(); }
FireBuffer *fire_os_write(uint64_t fd, const FireBytes *s) { return s ? do_io(2, fd, (void *)(uintptr_t)s->ptr, s->len, 0) : invalid(); }

FireBuffer *fire_os_map_file(uint64_t fd) {
    struct stat st; if (fd > INT_MAX) return invalid();
    if (fstat((int)fd, &st) != 0) return make_pair(0, clamp_err(map_errno(errno), 0, 1));
    if (!S_ISREG(st.st_mode)) return invalid();
    if (st.st_size <= 0) return make_pair((uint64_t)(uintptr_t)fire_os_buf_alloc(0), 0);
    uint64_t sz = (uint64_t)st.st_size; if (sz > FIRE_OS_MAX_BYTES) return invalid();
    void *m = mmap(NULL, sz, PROT_READ | PROT_WRITE, MAP_PRIVATE, (int)fd, 0);
    if (m == MAP_FAILED) return make_pair(0, clamp_err(map_errno(errno), 0, 1));
    FireByteBuf *b = calloc(1, sizeof(FireByteBuf));
    if (!b) { munmap(m, sz); return make_pair(0, FIRE_OS_ERR_FAILURE); }
    b->data = m; b->len = sz; b->cap = 0; b->error = sz;
    return make_pair((uint64_t)(uintptr_t)b, 0);
}
uint64_t fire_os_getcwd(FireByteBuf *dst) {
    if (!dst) return FIRE_OS_ERR_INVALID;
    dst->len = 0;
    for (uint64_t cap = 4096;; cap *= 2) {
        buf_ensure_cap(dst, cap);
        if (getcwd((char *)dst->data, cap)) { dst->len = strlen((char *)dst->data); return 0; }
        if (errno != ERANGE || cap >= (1U << 20)) return clamp_err(map_errno(errno), 0, 0);
    }
}

static uint64_t finish_stat(int rc, int saved, const struct stat *st, FireStat *out) {
    if (rc != 0) return map_errno(saved);
    out->dev = st->st_dev; out->ino = st->st_ino; out->mode = st->st_mode; out->nlink = st->st_nlink;
    out->size = st->st_size >= 0 ? (uint64_t)st->st_size : 0;
    out->blocks = st->st_blocks >= 0 ? (uint64_t)st->st_blocks : 0;
    out->mtime_sec = st->st_mtime; out->kind = (st->st_mode & S_IFMT) >> 12; /* d_type */ return 0;
}
uint64_t fire_os_fstat(uint64_t fd, FireStat *out) {
    if (!out) return FIRE_OS_ERR_INVALID;
    struct stat st; memset(out, 0, sizeof(*out)); if (fd > INT_MAX) return FIRE_OS_ERR_INVALID;
    return fstat((int)fd, &st) ? clamp_err(map_errno(errno), 0, 0) : finish_stat(0, 0, &st, out);
}
uint64_t fire_os_fstatat(uint64_t dirfd, const FireBytes *path, FireStat *out, uint64_t flags) {
    if (!out) return FIRE_OS_ERR_INVALID;
    memset(out, 0, sizeof(*out)); int dfd = 0;
    if (parse_dirfd(dirfd, &dfd) || (flags & ~(uint64_t)FIRE_AT_SYMLINK_NOFOLLOW)) return FIRE_OS_ERR_INVALID;
    char stack[4096], *cpath = NULL; uint64_t perr = path_to_cstr(path, stack, &cpath);
    if (perr) return perr;
    struct stat st; int rc = fstatat(dfd, cpath, &st, flags ? AT_SYMLINK_NOFOLLOW : 0), saved = errno;
    if (cpath != stack) free(cpath);
    return finish_stat(rc, saved, &st, out);
}
uint64_t fire_os_lstat(const FireBytes *p, FireStat *out) { return fire_os_fstatat(FIRE_OS_AT_FDCWD, p, out, FIRE_AT_SYMLINK_NOFOLLOW); }
uint64_t fire_os_isatty(uint64_t fd) { return fd <= INT_MAX && isatty((int)fd) == 1; }

/* Dir */
/* A handle is generation << 32 | fd: a closed or invented one never matches its slot. */
static DirSlot *dir_acquire(uint64_t h) {
    DirSlot *s = (h & 0xffffffffU) > INT_MAX ? NULL : dir_slot((int)(h & 0xffffffffU), 0);
    if (!s) return NULL;
    pthread_mutex_lock(&s->lock);
    if (s->dp && s->gen == h >> 32) return s;
    pthread_mutex_unlock(&s->lock); return NULL;
}
static FireBuffer *dir_adopt(DirSlot *s, int fd, DIR *dp, int saved) {
    s->dp = dp;
    uint64_t h = ((uint64_t)s->gen << 32) | (uint64_t)fd;
    pthread_mutex_unlock(&s->lock);
    return dp ? make_pair(h, 0) : make_pair(0, clamp_err(map_errno(saved), 0, 0));
}
FireBuffer *fire_os_opendir(const FireBytes *path) {
    char stack[4096], *cpath = NULL; uint64_t perr = path_to_cstr(path, stack, &cpath);
    if (perr) return make_pair(0, perr);
    DIR *dp = opendir(cpath); int saved = errno;
    if (cpath != stack) free(cpath);
    if (!dp) return make_pair(0, map_errno(saved));
    int fd = dirfd(dp); DirSlot *s = dir_slot(fd, 1);
    if (s) { pthread_mutex_lock(&s->lock); if (!s->dp) return dir_adopt(s, fd, dp, 0); pthread_mutex_unlock(&s->lock); }
    closedir(dp); return make_pair(0, FIRE_OS_ERR_FAILURE);
}
FireBuffer *fire_os_fdopendir(uint64_t fd) {
    if (fd <= 2 || fd > (uint64_t)INT_MAX) return invalid();
    DirSlot *s = dir_slot((int)fd, 1); if (!s) return make_pair(0, FIRE_OS_ERR_FAILURE);
    pthread_mutex_lock(&s->lock);
    if (s->dp || s->own) { pthread_mutex_unlock(&s->lock); return invalid(); }
    DIR *dp = fdopendir((int)fd);
    return dir_adopt(s, (int)fd, dp, errno);
}
FireBuffer *fire_os_dirfd(uint64_t h) {
    DirSlot *s = dir_acquire(h);
    if (!s) return invalid();
    int fd = dirfd(s->dp); pthread_mutex_unlock(&s->lock); return (fd < 0) ? invalid() : make_pair((uint64_t)fd, 0);
}
FireBuffer *fire_os_readdir(uint64_t h, FireByteBuf *out) {
    if (!out) return invalid();
    out->len = 0; DirSlot *s = dir_acquire(h);
    if (!s) return invalid();
    errno = 0; struct dirent *de = readdir(s->dp); int saved = errno;
    if (!de) { pthread_mutex_unlock(&s->lock); return saved ? make_pair(0, clamp_err(map_errno(saved), 0, 0)) : make_pair(0, 0); }
    uint64_t n = strlen(de->d_name), tag = 1ULL + (uint64_t)(unsigned char)de->d_type;
    buf_ensure_cap(out, n); if (n > 0) memcpy(out->data, de->d_name, (size_t)n);
    out->len = n; pthread_mutex_unlock(&s->lock); return make_pair(tag, 0);
}
static void pack_rec(FireByteBuf *dst, const uint64_t *hdr, uint64_t bytes, const char *name, uint64_t n) {
    uint64_t rec = bytes + ((n + 7ULL) & ~7ULL);
    buf_ensure_cap(dst, dst->len + rec); uint8_t *p = dst->data + dst->len;
    memmove(p + bytes, name, n); memset(p + bytes + n, 0, rec - bytes - n); memcpy(p, hdr, bytes); dst->len += rec;
}
static int is_dot(const char *n, uint64_t len) { return n[0] == '.' && (len == 1 || (len == 2 && n[1] == '.')); }
static int pack_stat_rec(FireByteBuf *dst, uint64_t fd, const char *name, uint64_t n) {
    FireStat f; if (fire_os_fstatat(fd, &(FireBytes){(const uint8_t *)name, n}, &f, FIRE_AT_SYMLINK_NOFOLLOW)) return 0;
    pack_rec(dst, (uint64_t[]){f.kind, f.mode, f.nlink, f.dev, f.ino, f.size, f.blocks, n}, 64, name, n); return 1;
}
#ifdef __APPLE__
static int bulk_take(const char **p, const char *eend, uint32_t on, void *dst, size_t sz) {
    if (!on || (size_t)(eend - *p) < sz) return 0;
    memcpy(dst, *p, sz); *p += sz; return 1;
}
static uint64_t readbulk_apple(int fd, FireByteBuf *dst, uint64_t *err) {
    const uint32_t nc = ATTR_CMN_DEVID | ATTR_CMN_OBJTYPE | ATTR_CMN_ACCESSMASK | ATTR_CMN_FLAGS | ATTR_CMN_FILEID,
                   nd = ATTR_DIR_MOUNTSTATUS | ATTR_DIR_ALLOCSIZE, nf = ATTR_FILE_LINKCOUNT | ATTR_FILE_TOTALSIZE | ATTR_FILE_ALLOCSIZE;
    struct attrlist al = {ATTR_BIT_MAP_COUNT, 0, ATTR_CMN_RETURNED_ATTRS | ATTR_CMN_ERROR | ATTR_CMN_NAME | nc, 0, nd, nf, 0};
    /* Read into the second half. No record gets twice as long, so those made of it never reach what is left. The pool
       keeps a buffer of this size, so one lasts for a whole walk. */
    enum { HALF = BULK_CAP / 2 }; buf_ensure_cap(dst, BULK_CAP);
    const char *raw = (char *)dst->data + HALF, *end = raw + HALF; int nent; uint64_t count = 0;
    while (!count && !*err && (nent = getattrlistbulk(fd, &al, dst->data + HALF, HALF, 0)) != 0) {
        if (nent < 0) { *err = clamp_err(map_errno(errno), 0, 0); break; }
        const char *cur = raw;
        for (int i = 0; i < nent && end - cur >= 4; ++i) {
            uint32_t elen = 0; memcpy(&elen, cur, 4);
            if (elen < 36 || elen > (size_t)(end - cur)) { *err = FIRE_OS_ERR_FAILURE; break; }
            const char *eend = cur + elen, *p = cur + 4, *name = NULL;
            attribute_set_t r; memcpy(&r, p, sizeof(r)); p += sizeof(r);
            attrreference_t nr = {0}; dev_t dev = 0; uint32_t bad = 0, obj = 0, acc = 0, flags = 0, links = 0;
            uint64_t ino = 0, nlen = 0; off_t size = 0, alloc = 0;
            bulk_take(&p, eend, r.commonattr & ATTR_CMN_ERROR, &bad, 4);
            if (bulk_take(&p, eend, r.commonattr & ATTR_CMN_NAME, &nr, 8)) {
                int64_t at = p - 8 - cur + nr.attr_dataoffset, n = nr.attr_length;
                if (at >= 0 && n > 0 && at + n <= elen && !cur[at + n - 1] && !memchr(cur + at, 0, (size_t)n - 1))
                    { name = cur + at; nlen = (uint64_t)n - 1; }
            }
            bulk_take(&p, eend, r.commonattr & ATTR_CMN_DEVID, &dev, 4);
            bulk_take(&p, eend, r.commonattr & ATTR_CMN_OBJTYPE, &obj, 4);
            bulk_take(&p, eend, r.commonattr & ATTR_CMN_ACCESSMASK, &acc, 4);
            bulk_take(&p, eend, r.commonattr & ATTR_CMN_FLAGS, &flags, 4);
            bulk_take(&p, eend, r.commonattr & ATTR_CMN_FILEID, &ino, 8);
            bulk_take(&p, eend, r.dirattr & ATTR_DIR_MOUNTSTATUS, &bad, 4);
            bulk_take(&p, eend, r.dirattr & ATTR_DIR_ALLOCSIZE, &alloc, 8);
            bulk_take(&p, eend, r.fileattr & ATTR_FILE_LINKCOUNT, &links, 4);
            bulk_take(&p, eend, r.fileattr & ATTR_FILE_TOTALSIZE, &size, 8);
            bulk_take(&p, eend, r.fileattr & ATTR_FILE_ALLOCSIZE, &alloc, 8);
            cur = eend; if (!name) continue;
            /* Leads to another directory than the one described here: a mount point (`bad` as well) or a firmlink. */
            int dir = obj == FIRE_VDIR && (r.dirattr & nd) == nd && !(flags & SF_FIRMLINK);
            if (!bad && (r.commonattr & nc) == nc && (dir || ((obj == FIRE_VREG || obj == FIRE_VLNK) && (r.fileattr & nf) == nf))) {
                uint64_t kind = dir ? FIRE_DT_DIR : obj == FIRE_VREG ? FIRE_DT_REG : FIRE_DT_LNK;
                pack_rec(dst, (uint64_t[]){kind, kind << 12 | (acc & 07777U), links, (uint64_t)dev, ino, size > 0 ? (uint64_t)size : 0,
                    alloc > 0 ? ((uint64_t)alloc + 511) / 512 : 0, nlen}, 64, name, nlen); ++count;
            } else count += (uint64_t)pack_stat_rec(dst, (uint64_t)fd, name, nlen);
        }
    }
    return count;
}
#endif
/* The next entries of the open directory fd, each with its stat. */
FireBuffer *fire_os_dir_readbulk(uint64_t fd, FireByteBuf *dst) {
    if (!dst || fd > INT_MAX) return invalid();
    uint64_t count = 0, err = 0; dst->len = 0;
#ifdef __APPLE__
    count = readbulk_apple((int)fd, dst, &err);
#else
    FireByteBuf *names = fire_os_buf_alloc(0); err = fire_os_dir_readnames(fd, names)->words[1];
    for (uint64_t at = 0, n; at < names->len; at += 8 + ((n + 7ULL) & ~7ULL)) {
        memcpy(&n, names->data + at, 8); n >>= 8; count += (uint64_t)pack_stat_rec(dst, fd, (char *)names->data + at + 8, n);
    }
    fire_os_buf_free(names);
#endif
    return err ? make_pair(0, err) : make_pair(count, 0);
}
static int pack_name(FireByteBuf *dst, const struct dirent *de) {
    uint64_t n = strlen(de->d_name), tag = n << 8 | de->d_type; int real = !is_dot(de->d_name, n);
    if (real) pack_rec(dst, &tag, 8, de->d_name, n);
    return real;
}
/* Appends all that is left of the open directory fd. */
FireBuffer *fire_os_dir_readnames(uint64_t fd, FireByteBuf *dst) {
    if (!dst || fd > INT_MAX || dst->len % 8) return invalid();
    uint64_t count = 0; int err = 0; const struct dirent *de;
#ifdef __linux__
    for (long got = 1; got > 0;) {
        buf_ensure_cap(dst, dst->len + 32768); uint8_t *in = dst->data + dst->len, *end = in;
        if ((got = syscall(SYS_getdents64, (int)fd, in, 32768)) < 0) err = errno; else end += got;
        while (in < end) { de = (void *)in; in += de->d_reclen; count += pack_name(dst, de); } /* in place: never longer */
    }
#else
    /* The stream stays until fire_os_close: it cannot be closed without the descriptor. */
    DirSlot *s = dir_slot((int)fd, 1); if (!s) return make_pair(0, FIRE_OS_ERR_FAILURE);
    pthread_mutex_lock(&s->lock); if (!s->dp && !s->own) s->own = fdopendir((int)fd);
    DIR *dp = s->dp ? s->dp : s->own;
    while (dp && (errno = 0, de = readdir(dp))) count += pack_name(dst, de);
    err = errno; pthread_mutex_unlock(&s->lock);
#endif
    return err ? make_pair(0, clamp_err(map_errno(err), 0, 0)) : make_pair(count, 0);
}
uint64_t fire_os_closedir(uint64_t h) {
    DirSlot *s = dir_acquire(h);
    if (!s) return FIRE_OS_ERR_INVALID;
    DIR *dp = s->dp; s->dp = NULL;
    if (++s->gen == 0) s->gen = 1;
    int rc = closedir(dp), saved = errno; pthread_mutex_unlock(&s->lock); /* not earlier: the fd may be reused at once */
    return rc == 0 ? 0 : clamp_err(map_errno(saved), 0, 0);
}
