// Thin portable POSIX/Darwin C11 OS runtime for pure-Fire standalone CLIs.
#ifdef __APPLE__
#ifndef _DARWIN_C_SOURCE
#define _DARWIN_C_SOURCE
#endif
#else
#define _DEFAULT_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif

#include "os.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { DIR_CHUNK = 64, DIR_CHUNKS = 256, DIR_MAX = DIR_CHUNK * DIR_CHUNKS };
typedef struct { pthread_mutex_t lock; DIR *dp; uint32_t gen; } DirSlot;

static uint64_t g_argc;
static const char *const *g_argv;
static pthread_mutex_t g_dir_lock = PTHREAD_MUTEX_INITIALIZER;
static DirSlot *g_dir_chunks[DIR_CHUNKS];

static _Noreturn void os_fatal(const char *reason) { fprintf(stderr, "Fire os: %s\n", reason); exit(EXIT_FAILURE); }

static uint64_t map_errno(int e) {
    switch (e) {
        case ENOENT: return FIRE_OS_ERR_MISSING;
        case EACCES: case EPERM: case EROFS: return FIRE_OS_ERR_DENIED;
        case EINVAL: case EBADF: case ENAMETOOLONG: case ENOTDIR:
        case EISDIR: case ELOOP: case ESPIPE: case EFAULT: case ERANGE:
            return FIRE_OS_ERR_INVALID;
        default: return FIRE_OS_ERR_FAILURE;
    }
}

static FireBuffer *make_pair(uint64_t value, uint64_t err) {
    FireBuffer *pair = calloc(1, sizeof(FireBuffer) + 2 * sizeof(uint64_t));
    if (!pair) os_fatal("cannot allocate result pair");
    pair->length = 2; pair->words[0] = value; pair->words[1] = err;
    return pair;
}

static uint64_t path_to_cstr(const FireBytes *path, char stack[4096], char **out) {
    if (!path || (path->len > 0 && !path->ptr) || path->len >= FIRE_OS_MAX_BYTES) return FIRE_OS_ERR_INVALID;
    if (path->len > 0 && memchr(path->ptr, '\0', (size_t)path->len) != NULL) return FIRE_OS_ERR_INVALID;
    size_t n = (size_t)path->len;
    char *dst = (n < 4096) ? stack : malloc(n + 1);
    if (!dst) return FIRE_OS_ERR_FAILURE;
    if (n > 0) memcpy(dst, path->ptr, n);
    dst[n] = '\0'; *out = dst;
    return FIRE_OS_OK;
}

static void buf_ensure_cap(FireByteBuf *buf, uint64_t need) {
    if (need > FIRE_OS_MAX_BYTES) os_fatal("ByteBuf capacity overflow");
    if (need <= buf->cap) return;
    uint64_t cap = buf->cap ? buf->cap : 64;
    while (cap < need) cap = (cap <= FIRE_OS_MAX_BYTES / 2) ? cap * 2 : FIRE_OS_MAX_BYTES;
    uint8_t *p = realloc(buf->data, (size_t)cap);
    if (!p) os_fatal("cannot grow ByteBuf");
    buf->data = p; buf->cap = cap;
}

/* Cli */
void fire_os_init_args(int argc, char **argv) {
    g_argc = (argc > 0 && argv) ? (uint64_t)argc : 0;
    g_argv = (argc > 0 && argv) ? (const char *const *)argv : NULL;
}

uint64_t fire_os_argc(void) { return g_argc; }

FireByteBuf *fire_os_arg_copy(uint64_t index, FireByteBuf *dst) {
    if (index >= g_argc || !g_argv) os_fatal("argv index out of bounds");
    const char *s = g_argv[index] ? g_argv[index] : "";
    uint64_t n = (uint64_t)strlen(s);
    if (n > FIRE_OS_MAX_BYTES) os_fatal("argv string too long");
    FireByteBuf *out = dst ? dst : fire_os_buf_alloc(n);
    if (dst) buf_ensure_cap(out, n);
    if (n > 0) memcpy(out->data, s, (size_t)n);
    out->len = n; out->error = 0;
    return out;
}

_Noreturn void fire_os_exit(uint64_t code) { fflush(NULL); exit((int)(code & 0xffU)); }

/* ByteBuf */
FireByteBuf *fire_os_buf_alloc(uint64_t len) {
    if (len > FIRE_OS_MAX_BYTES) os_fatal("ByteBuf size overflow");
    FireByteBuf *buf = calloc(1, sizeof(FireByteBuf));
    if (!buf) os_fatal("cannot allocate ByteBuf");
    if (len > 0) {
        buf->data = calloc(1, (size_t)len);
        if (!buf->data) os_fatal("cannot allocate ByteBuf data");
        buf->len = len; buf->cap = len;
    }
    return buf;
}

uint64_t fire_os_buf_len(const FireByteBuf *buf) { if (!buf) os_fatal("null ByteBuf"); return buf->len; }
uint64_t fire_os_buf_cap(const FireByteBuf *buf) { if (!buf) os_fatal("null ByteBuf"); return buf->cap; }

FireByteBuf *fire_os_buf_grow(FireByteBuf *buf, uint64_t new_len) {
    if (!buf || new_len > FIRE_OS_MAX_BYTES) os_fatal("ByteBuf grow invalid");
    if (new_len <= buf->len) return buf;
    buf_ensure_cap(buf, new_len);
    memset(buf->data + buf->len, 0, (size_t)(new_len - buf->len));
    buf->len = new_len;
    return buf;
}

FireByteBuf *fire_os_buf_trunc(FireByteBuf *buf, uint64_t new_len) {
    if (!buf || new_len > buf->len) os_fatal("ByteBuf truncate out of bounds");
    buf->len = new_len; return buf;
}
uint64_t fire_os_buf_free(FireByteBuf *buf) { if (buf) { free(buf->data); free(buf); } return 0; }
uint64_t fire_os_buf_get(const FireByteBuf *buf, uint64_t index) { if (!buf || index >= buf->len) os_fatal("ByteBuf index out of bounds"); return (uint64_t)buf->data[index]; }
FireByteBuf *fire_os_buf_set(FireByteBuf *buf, uint64_t index, uint64_t value) { if (!buf || index >= buf->len) os_fatal("ByteBuf index out of bounds"); buf->data[index] = (uint8_t)(value & 0xffU); return buf; }

FireByteBuf *fire_os_buf_copy(FireByteBuf *dst, uint64_t dst_off,
                              const FireBytes *src, uint64_t src_off, uint64_t n) {
    if (!dst || !src || dst_off > dst->len || n > dst->len - dst_off ||
        src_off > src->len || n > src->len - src_off || (n > 0 && (!dst->data || !src->ptr)))
        os_fatal("ByteBuf copy out of bounds");
    if (n > 0) memmove(dst->data + dst_off, src->ptr + src_off, (size_t)n);
    return dst;
}

FireByteBuf *fire_os_buf_push(FireByteBuf *b, uint64_t byte) {
    if (!b || b->len >= FIRE_OS_MAX_BYTES) os_fatal("ByteBuf push overflow");
    buf_ensure_cap(b, b->len + 1);
    b->data[b->len++] = (uint8_t)(byte & 0xffU);
    return b;
}

FireByteBuf *fire_os_buf_append(FireByteBuf *b, const FireBytes *src) {
    if (!b || !src || (src->len > 0 && !src->ptr)) os_fatal("ByteBuf append invalid");
    if (src->len == 0) return b;
    if (b->len > FIRE_OS_MAX_BYTES || src->len > FIRE_OS_MAX_BYTES - b->len) os_fatal("ByteBuf size overflow");
    buf_ensure_cap(b, b->len + src->len);
    memcpy(b->data + b->len, src->ptr, (size_t)src->len);
    b->len += src->len;
    return b;
}

static uint8_t *buf_word_ptr(const FireByteBuf *b, uint64_t word_idx) {
    if (!b || b->len < 8 || word_idx > (b->len - 8) / 8) os_fatal("ByteBuf word index out of bounds");
    return b->data + word_idx * 8;
}

uint64_t fire_os_buf_get64(const FireByteBuf *b, uint64_t word_idx) {
    const uint8_t *p = buf_word_ptr(b, word_idx);
    uint64_t v = 0;
    for (int i = 0; i < 8; ++i) v |= (uint64_t)p[i] << (i * 8);
    return v;
}

FireByteBuf *fire_os_buf_set64(FireByteBuf *b, uint64_t word_idx, uint64_t val) {
    uint8_t *p = buf_word_ptr(b, word_idx);
    for (int i = 0; i < 8; ++i) p[i] = (uint8_t)(val >> (i * 8));
    return b;
}

/* Io */
static int translate_flags(uint64_t flags, int *oflags) {
    static const struct { uint64_t f; int p; } map[] = {
        {FIRE_O_CREAT, O_CREAT}, {FIRE_O_EXCL, O_EXCL}, {FIRE_O_TRUNC, O_TRUNC},
        {FIRE_O_APPEND, O_APPEND}, {FIRE_O_DIRECTORY, O_DIRECTORY},
        {FIRE_O_NOFOLLOW, O_NOFOLLOW}, {FIRE_O_NONBLOCK, O_NONBLOCK}
    };
    uint64_t acc = flags & FIRE_O_ACCMODE;
    if (flags > 1023ULL || acc == 3ULL) return -1;
    int f = (acc == FIRE_O_RDONLY) ? O_RDONLY : (acc == FIRE_O_WRONLY) ? O_WRONLY : O_RDWR;
    for (size_t i = 0; i < sizeof(map) / sizeof(map[0]); ++i)
        if (flags & map[i].f) f |= map[i].p;
    *oflags = f | O_CLOEXEC;
    return 0;
}

static int parse_dirfd(uint64_t dirfd, int *out) {
    if (dirfd == FIRE_OS_AT_FDCWD) { *out = AT_FDCWD; return 0; }
    if (dirfd > (uint64_t)INT_MAX) return -1;
    *out = (int)dirfd;
    return 0;
}

FireBuffer *fire_os_openat(uint64_t dirfd, const FireBytes *path, uint64_t flags, uint64_t mode) {
    int dfd = 0, oflags = 0, fd;
    if (parse_dirfd(dirfd, &dfd) != 0 || translate_flags(flags, &oflags) != 0)
        return make_pair(0, FIRE_OS_ERR_INVALID);
    char stack[4096], *cpath = NULL;
    uint64_t perr = path_to_cstr(path, stack, &cpath);
    if (perr) return make_pair(0, perr);
    do {
        fd = (flags & FIRE_O_CREAT) ? openat(dfd, cpath, oflags, (mode_t)(mode & 07777U)) : openat(dfd, cpath, oflags);
    } while (fd < 0 && errno == EINTR);
    int saved = errno;
    if (cpath != stack) free(cpath);
    return (fd < 0) ? make_pair(0, map_errno(saved)) : make_pair((uint64_t)fd, 0);
}

FireBuffer *fire_os_open(const FireBytes *path, uint64_t flags, uint64_t mode) {
    return fire_os_openat(FIRE_OS_AT_FDCWD, path, flags, mode);
}

uint64_t fire_os_close(uint64_t fd) {
    return (fd > (uint64_t)INT_MAX) ? FIRE_OS_ERR_INVALID : (close((int)fd) == 0 ? 0 : map_errno(errno));
}

static FireBuffer *do_io(int kind, uint64_t fd, void *buf, uint64_t len, uint64_t offset) {
    if (fd > (uint64_t)INT_MAX || (len > 0 && !buf) || (kind == 1 && offset > (uint64_t)INT64_MAX))
        return make_pair(0, FIRE_OS_ERR_INVALID);
    uint8_t dummy = 0;
    void *p = len ? buf : &dummy;
    size_t n = len > (uint64_t)INT_MAX ? (size_t)INT_MAX : (size_t)len;
    ssize_t rc;
    do {
        rc = (kind == 0) ? read((int)fd, p, n) : (kind == 1) ? pread((int)fd, p, n, (off_t)offset) : write((int)fd, p, n);
    } while (rc < 0 && errno == EINTR);
    return (rc < 0) ? make_pair(0, map_errno(errno)) : make_pair((uint64_t)rc, 0);
}

FireBuffer *fire_os_read(uint64_t fd, const FireMutBytes *dst) { return dst ? do_io(0, fd, dst->ptr, dst->len, 0) : make_pair(0, FIRE_OS_ERR_INVALID); }
FireBuffer *fire_os_pread(uint64_t fd, const FireMutBytes *dst, uint64_t off) { return dst ? do_io(1, fd, dst->ptr, dst->len, off) : make_pair(0, FIRE_OS_ERR_INVALID); }
FireBuffer *fire_os_write(uint64_t fd, const FireBytes *src) { return src ? do_io(2, fd, (void *)(uintptr_t)src->ptr, src->len, 0) : make_pair(0, FIRE_OS_ERR_INVALID); }

static uint64_t mode_to_kind(mode_t m) {
    static const struct { mode_t f; uint64_t k; } t[] = {
        {S_IFREG, FIRE_DT_REG}, {S_IFDIR, FIRE_DT_DIR}, {S_IFLNK, FIRE_DT_LNK},
        {S_IFIFO, FIRE_DT_FIFO}, {S_IFCHR, FIRE_DT_CHR}, {S_IFBLK, FIRE_DT_BLK}, {S_IFSOCK, FIRE_DT_SOCK}
    };
    for (size_t i = 0; i < sizeof(t) / sizeof(t[0]); ++i) if ((m & S_IFMT) == t[i].f) return t[i].k;
    return FIRE_DT_UNKNOWN;
}

static uint64_t finish_stat(int rc, int saved, const struct stat *st, FireStat *out) {
    if (rc != 0) return map_errno(saved);
    out->dev = (uint64_t)st->st_dev; out->ino = (uint64_t)st->st_ino;
    out->mode = (uint64_t)st->st_mode; out->nlink = (uint64_t)st->st_nlink;
    out->size = st->st_size >= 0 ? (uint64_t)st->st_size : 0;
    out->blocks = st->st_blocks >= 0 ? (uint64_t)st->st_blocks : 0;
#ifdef __APPLE__
    out->mtime_sec = (uint64_t)st->st_mtimespec.tv_sec;
#else
    out->mtime_sec = (uint64_t)st->st_mtim.tv_sec;
#endif
    out->kind = mode_to_kind(st->st_mode);
    return 0;
}

uint64_t fire_os_fstat(uint64_t fd, FireStat *out) {
    if (!out) return FIRE_OS_ERR_INVALID;
    memset(out, 0, sizeof(*out));
    if (fd > (uint64_t)INT_MAX) return FIRE_OS_ERR_INVALID;
    struct stat st;
    int rc = fstat((int)fd, &st);
    return finish_stat(rc, errno, &st, out);
}

uint64_t fire_os_fstatat(uint64_t dirfd, const FireBytes *path, FireStat *out, uint64_t flags) {
    if (!out) return FIRE_OS_ERR_INVALID;
    memset(out, 0, sizeof(*out));
    int dfd = 0;
    if (parse_dirfd(dirfd, &dfd) != 0 || (flags & ~(uint64_t)FIRE_AT_SYMLINK_NOFOLLOW) != 0)
        return FIRE_OS_ERR_INVALID;
    char stack[4096], *cpath = NULL;
    uint64_t perr = path_to_cstr(path, stack, &cpath);
    if (perr) return perr;
    struct stat st;
    int rc = fstatat(dfd, cpath, &st, (flags & FIRE_AT_SYMLINK_NOFOLLOW) ? AT_SYMLINK_NOFOLLOW : 0);
    int saved = errno;
    if (cpath != stack) free(cpath);
    return finish_stat(rc, saved, &st, out);
}

uint64_t fire_os_lstat(const FireBytes *path, FireStat *out) {
    return fire_os_fstatat(FIRE_OS_AT_FDCWD, path, out, FIRE_AT_SYMLINK_NOFOLLOW);
}

uint64_t fire_os_isatty(uint64_t fd) {
    return (fd <= (uint64_t)INT_MAX && isatty((int)fd) == 1) ? 1ULL : 0ULL;
}

/* Dir */
static DirSlot *dir_alloc_chunk(uint32_t c) {
    DirSlot *chunk = calloc(DIR_CHUNK, sizeof(DirSlot));
    if (!chunk) return NULL;
    for (uint32_t i = 0; i < DIR_CHUNK; ++i) {
        pthread_mutex_init(&chunk[i].lock, NULL);
        chunk[i].gen = 1;
    }
    return (g_dir_chunks[c] = chunk);
}

static FireBuffer *dir_wrap(DIR *dp, int saved_errno) {
    if (!dp) return make_pair(0, map_errno(saved_errno));
    pthread_mutex_lock(&g_dir_lock);
    for (uint32_t c = 0; c < DIR_CHUNKS; ++c) {
        DirSlot *chunk = g_dir_chunks[c] ? g_dir_chunks[c] : dir_alloc_chunk(c);
        if (!chunk) break;
        for (uint32_t i = 0; i < DIR_CHUNK; ++i) {
            if (!chunk[i].dp) {
                chunk[i].dp = dp;
                uint64_t h = ((uint64_t)chunk[i].gen << 16) | (uint64_t)(c * DIR_CHUNK + i);
                pthread_mutex_unlock(&g_dir_lock);
                return make_pair(h, 0);
            }
        }
    }
    pthread_mutex_unlock(&g_dir_lock);
    closedir(dp);
    return make_pair(0, FIRE_OS_ERR_FAILURE);
}

static DirSlot *dir_acquire(uint64_t handle, int release) {
    uint32_t idx = (uint32_t)(handle & 0xffffU), gen = (uint32_t)(handle >> 16);
    if (gen == 0 || idx >= DIR_MAX) return NULL;
    pthread_mutex_lock(&g_dir_lock);
    DirSlot *chunk = g_dir_chunks[idx / DIR_CHUNK];
    DirSlot *s = chunk ? &chunk[idx % DIR_CHUNK] : NULL;
    if (!s) { pthread_mutex_unlock(&g_dir_lock); return NULL; }
    pthread_mutex_lock(&s->lock);
    if (!s->dp || s->gen != gen) {
        pthread_mutex_unlock(&s->lock); pthread_mutex_unlock(&g_dir_lock); return NULL;
    }
    if (!release) pthread_mutex_unlock(&g_dir_lock);
    return s;
}

FireBuffer *fire_os_opendir(const FireBytes *path) {
    char stack[4096], *cpath = NULL;
    uint64_t perr = path_to_cstr(path, stack, &cpath);
    if (perr) return make_pair(0, perr);
    DIR *dp = opendir(cpath);
    int saved = errno;
    if (cpath != stack) free(cpath);
    return dir_wrap(dp, saved);
}

FireBuffer *fire_os_fdopendir(uint64_t fd) {
    if (fd > (uint64_t)INT_MAX) return make_pair(0, FIRE_OS_ERR_INVALID);
    DIR *dp = fdopendir((int)fd);
    return dir_wrap(dp, errno);
}

FireBuffer *fire_os_dirfd(uint64_t dir_handle) {
    DirSlot *s = dir_acquire(dir_handle, 0);
    if (!s) return make_pair(0, FIRE_OS_ERR_INVALID);
    int fd = dirfd(s->dp);
    int saved = errno;
    pthread_mutex_unlock(&s->lock);
    return (fd < 0) ? make_pair(0, map_errno(saved)) : make_pair((uint64_t)fd, 0);
}

FireBuffer *fire_os_readdir(uint64_t dir_handle, FireByteBuf *name_out) {
    if (!name_out) return make_pair(0, FIRE_OS_ERR_INVALID);
    name_out->len = 0;
    DirSlot *s = dir_acquire(dir_handle, 0);
    if (!s) return make_pair(0, FIRE_OS_ERR_INVALID);
    errno = 0;
    struct dirent *de = readdir(s->dp);
    int saved = errno;
    if (!de) { pthread_mutex_unlock(&s->lock); return saved ? make_pair(0, map_errno(saved)) : make_pair(0, 0); }
    uint64_t n = (uint64_t)strlen(de->d_name), tag = 1ULL + (uint64_t)(unsigned char)de->d_type;
    if (n > FIRE_OS_MAX_BYTES) { pthread_mutex_unlock(&s->lock); return make_pair(0, FIRE_OS_ERR_FAILURE); }
    buf_ensure_cap(name_out, n);
    if (n > 0) memcpy(name_out->data, de->d_name, (size_t)n);
    name_out->len = n; pthread_mutex_unlock(&s->lock);
    return make_pair(tag, 0);
}

uint64_t fire_os_closedir(uint64_t dir_handle) {
    DirSlot *s = dir_acquire(dir_handle, 1);
    if (!s) return FIRE_OS_ERR_INVALID;
    DIR *dp = s->dp;
    s->dp = NULL;
    if (++s->gen == 0) s->gen = 1;
    pthread_mutex_unlock(&s->lock);
    pthread_mutex_unlock(&g_dir_lock);
    return closedir(dp) == 0 ? 0 : map_errno(errno);
}
