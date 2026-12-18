#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#if defined(__x86_64__)
#include <emmintrin.h>
#elif defined(__aarch64__)
#include <arm_neon.h>
#endif

uint64_t fire_os_errno(void) {
    return (uint64_t)(unsigned int)errno;
}

uint64_t fire_os_clear_errno(void) {
    errno = 0;
    return 0;
}

uint64_t fire_os_error_code(void) {
    int e = errno;
    if (e == ENOENT) return 5;
    if (e == EPERM || e == EACCES || e == ENOTDIR || e == EISDIR || e == ELOOP) return 6;
    return 8;
}

uint64_t fire_os_open_dir_at(uint64_t parent, const char *name) {
    int dirfd = (parent == (uint64_t)-2) ? AT_FDCWD : (int)(uint32_t)parent;
    int fd = openat(dirfd, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    return fd < 0 ? 4294967295ULL : (uint64_t)(uint32_t)fd;
}

uint64_t fire_os_open_file_at(uint64_t parent, const char *name) {
    int dirfd = (parent == (uint64_t)-2) ? AT_FDCWD : (int)(uint32_t)parent;
    int fd = openat(dirfd, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
    return fd < 0 ? 4294967295ULL : (uint64_t)(uint32_t)fd;
}

static uint64_t pack_stat(const struct stat *st, uint64_t *out) {
    out[0] = (uint64_t)st->st_dev;
    out[1] = (uint64_t)st->st_ino;
    out[2] = (uint64_t)((st->st_mode >> 12) & 0xfU);
    out[3] = (uint64_t)st->st_nlink;
    out[4] = (uint64_t)st->st_size;
    out[5] = (uint64_t)st->st_mtim.tv_sec;
    out[6] = (uint64_t)st->st_mtim.tv_nsec;
    return 0;
}

uint64_t fire_os_stat_fd(uint64_t fd, uint64_t *out) {
    struct stat st;
    if (fstat((int)(uint32_t)fd, &st) != 0) return 1;
    return pack_stat(&st, out);
}

uint64_t fire_os_stat_at(uint64_t fd, const char *name, uint64_t *out) {
    int dirfd = (fd == (uint64_t)-2) ? AT_FDCWD : (int)(uint32_t)fd;
    struct stat st;
    if (fstatat(dirfd, name, &st, AT_SYMLINK_NOFOLLOW) != 0) return 1;
    return pack_stat(&st, out);
}

const char *fire_os_dirent_name(const struct dirent *entry) {
    return entry->d_name;
}

uint64_t fire_os_dirent_type(const struct dirent *entry) {
    return (uint64_t)(unsigned char)entry->d_type;
}

#if defined(__aarch64__)
static inline uint32_t neon_movemask(uint8x16_t v) {
    static const uint8_t bits[16] = {1, 2, 4, 8, 16, 32, 64, 128, 1, 2, 4, 8, 16, 32, 64, 128};
    uint8x16_t masked = vandq_u8(v, vld1q_u8(bits));
    uint32_t lo = (uint32_t)vaddv_u8(vget_low_u8(masked));
    uint32_t hi = (uint32_t)vaddv_u8(vget_high_u8(masked));
    return lo | (hi << 8);
}
#endif

// Count lines matching a literal of width 1..4 bytes (patterns never contain LF).
uint64_t fire_count_lines(const uint8_t *p, uint64_t n, const uint8_t *pat, uint64_t width) {
    if (n < width || width == 0 || width > 4) return 0;
    uint64_t count = n - width + 1;
    uint64_t hits = 0;
    uint32_t borrow = 0;
    uint64_t i = 0;

#if defined(__x86_64__)
    const __m128i vlf = _mm_set1_epi8('\n');
    const __m128i vp0 = _mm_set1_epi8((char)pat[0]);
    const __m128i vp1 = _mm_set1_epi8(width >= 2 ? (char)pat[1] : 0);
    const __m128i vp2 = _mm_set1_epi8(width >= 3 ? (char)pat[2] : 0);
    const __m128i vp3 = _mm_set1_epi8(width == 4 ? (char)pat[3] : 0);
    for (; i + 16 <= count; i += 16) {
        __m128i v0 = _mm_loadu_si128((const __m128i *)(const void *)(p + i));
        uint32_t lf_mask = (uint32_t)_mm_movemask_epi8(_mm_cmpeq_epi8(v0, vlf));
        __m128i match = _mm_cmpeq_epi8(v0, vp0);
        if (width >= 2) {
            __m128i v1 = _mm_loadu_si128((const __m128i *)(const void *)(p + i + 1));
            match = _mm_and_si128(match, _mm_cmpeq_epi8(v1, vp1));
        }
        if (width >= 3) {
            __m128i v2 = _mm_loadu_si128((const __m128i *)(const void *)(p + i + 2));
            match = _mm_and_si128(match, _mm_cmpeq_epi8(v2, vp2));
        }
        if (width == 4) {
            __m128i v3 = _mm_loadu_si128((const __m128i *)(const void *)(p + i + 3));
            match = _mm_and_si128(match, _mm_cmpeq_epi8(v3, vp3));
        }
        uint32_t hit_mask = (uint32_t)_mm_movemask_epi8(match);
        uint32_t diff = lf_mask - hit_mask - borrow;
        hits += (uint64_t)__builtin_popcount(diff & hit_mask);
        borrow = (diff >> 16) & 1U;
    }
#elif defined(__aarch64__)
    const uint8x16_t vlf = vdupq_n_u8('\n');
    const uint8x16_t vp0 = vdupq_n_u8(pat[0]);
    const uint8x16_t vp1 = vdupq_n_u8(width >= 2 ? pat[1] : 0);
    const uint8x16_t vp2 = vdupq_n_u8(width >= 3 ? pat[2] : 0);
    const uint8x16_t vp3 = vdupq_n_u8(width == 4 ? pat[3] : 0);
    for (; i + 16 <= count; i += 16) {
        uint8x16_t v0 = vld1q_u8(p + i);
        uint32_t lf_mask = neon_movemask(vceqq_u8(v0, vlf));
        uint8x16_t match = vceqq_u8(v0, vp0);
        if (width >= 2) match = vandq_u8(match, vceqq_u8(vld1q_u8(p + i + 1), vp1));
        if (width >= 3) match = vandq_u8(match, vceqq_u8(vld1q_u8(p + i + 2), vp2));
        if (width == 4) match = vandq_u8(match, vceqq_u8(vld1q_u8(p + i + 3), vp3));
        uint32_t hit_mask = neon_movemask(match);
        uint32_t diff = lf_mask - hit_mask - borrow;
        hits += (uint64_t)__builtin_popcount(diff & hit_mask);
        borrow = (diff >> 16) & 1U;
    }
#endif

    for (; i < count; ++i) {
        if (p[i] == '\n') {
            borrow = 0;
        } else if (!borrow && memcmp(p + i, pat, (size_t)width) == 0) {
            ++hits;
            borrow = 1;
        }
    }
    return hits;
}

typedef void (*FireParallelWorker)(void *, uint64_t);

typedef struct {
    void *ctx;
    uint64_t index;
    FireParallelWorker worker;
} ParallelTask;

static void *parallel_start(void *arg) {
    ParallelTask *t = (ParallelTask *)arg;
    t->worker(t->ctx, t->index);
    return NULL;
}

void fire_parallel_run(uint64_t count, void *ctx, FireParallelWorker worker) {
    if (count == 0 || !worker) return;
    if (count == 1) {
        worker(ctx, 0);
        return;
    }
    ParallelTask *tasks = malloc((size_t)(count - 1) * sizeof(ParallelTask));
    pthread_t *threads = malloc((size_t)(count - 1) * sizeof(pthread_t));
    if (!tasks || !threads) {
        free(tasks);
        free(threads);
        for (uint64_t i = 0; i < count; ++i) worker(ctx, i);
        return;
    }
    uint64_t started = 0;
    for (uint64_t i = 1; i < count; ++i) {
        tasks[started].ctx = ctx;
        tasks[started].index = i;
        tasks[started].worker = worker;
        if (pthread_create(&threads[started], NULL, parallel_start, &tasks[started]) != 0) break;
        ++started;
    }
    worker(ctx, 0);
    for (uint64_t i = started + 1; i < count; ++i) worker(ctx, i);
    for (uint64_t i = 0; i < started; ++i) pthread_join(threads[i], NULL);
    free(tasks);
    free(threads);
}
