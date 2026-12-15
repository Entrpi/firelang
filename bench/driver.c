#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

uint64_t bench_next(uint64_t i, uint64_t n);
uint64_t zig_mod(uint64_t i, uint64_t n);
uint64_t zig_reset(uint64_t i, uint64_t n);

#ifdef HAVE_FIRE_NATIVE
uint64_t bench_native_next(uint64_t i, uint64_t n);
uint64_t bench_self_next(uint64_t i, uint64_t n);
enum { FIRE, FIRE_NATIVE, FIRE_SELF, ZIG_MOD, ZIG_RESET, COUNT };
static const char *const names[] = {"Fire/Clang", "Fire native", "Fire self", "Zig modulo", "Zig reset"};
#else
enum { FIRE, ZIG_MOD, ZIG_RESET, COUNT };
static const char *const names[] = {"Fire/Clang", "Zig modulo", "Zig reset"};
#endif
enum { STEPS = 10000000, ROUNDS = 3 * COUNT };

static void check(uint64_t i, uint64_t n) {
    uint64_t want = (i + 1) % n;
    uint64_t got[] = {
        bench_next(i, n),
#ifdef HAVE_FIRE_NATIVE
        bench_native_next(i, n), bench_self_next(i, n),
#endif
        zig_mod(i, n), zig_reset(i, n)
    };
    for (int k = 0; k < COUNT; ++k) {
        if (got[k] != want) {
            fprintf(stderr, "%s(%" PRIu64 ", %" PRIu64 ") = %" PRIu64
                    ", expected %" PRIu64 "\n", names[k], i, n, got[k], want);
            exit(1);
        }
    }
}

static uint64_t now_ns(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t) != 0) {
        perror("clock_gettime");
        exit(1);
    }
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static uint64_t sample(int k, uint64_t n, int steps) {
    uint64_t i = 0;
    uint64_t start = now_ns();
    // Dispatch once per sample: each step is a direct, out-of-line scalar call.
    switch (k) {
    case FIRE:
        for (int j = 0; j < steps; ++j) i = bench_next(i, n);
        break;
#ifdef HAVE_FIRE_NATIVE
    case FIRE_NATIVE:
        for (int j = 0; j < steps; ++j) i = bench_native_next(i, n);
        break;
    case FIRE_SELF:
        for (int j = 0; j < steps; ++j) i = bench_self_next(i, n);
        break;
#endif
    case ZIG_MOD:
        for (int j = 0; j < steps; ++j) i = zig_mod(i, n);
        break;
    case ZIG_RESET:
        for (int j = 0; j < steps; ++j) i = zig_reset(i, n);
        break;
    }
    uint64_t elapsed = now_ns() - start;
    if (i != (uint64_t)steps % n) {
        fprintf(stderr, "%s: wrong final index %" PRIu64 "\n", names[k], i);
        exit(1);
    }
    return elapsed;
}

static int compare(const void *a, const void *b) {
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return (x > y) - (x < y);
}

#ifdef HAVE_FIRE_NATIVE
uint64_t bench_self_advance(uint64_t i, uint64_t stride, uint64_t n);
uint64_t zig_stride_mod(uint64_t i, uint64_t stride, uint64_t n);
uint64_t zig_stride_wrap(uint64_t i, uint64_t stride, uint64_t n);
enum { SELF, MOD, WRAP, VARIANTS, STRIDE_ROUNDS = 3 * VARIANTS };
static const char *const stride_names[] = {"Fire self", "Zig modulo", "Zig wrap"};

static void check_stride(uint64_t i, uint64_t stride, uint64_t n) {
    uint64_t want = (i + stride) % n;
    uint64_t got[] = {bench_self_advance(i, stride, n), zig_stride_mod(i, stride, n),
                      zig_stride_wrap(i, stride, n)};
    for (int k = 0; k < VARIANTS; ++k) {
        if (got[k] != want) {
            fprintf(stderr, "%s: wrong stride result for (%" PRIu64 ", %" PRIu64 ", %" PRIu64 ")\n",
                    stride_names[k], i, stride, n);
            exit(1);
        }
    }
}

static uint64_t stride_sample(int k, uint64_t n, uint64_t stride, int steps) {
    uint64_t i = 0;
    uint64_t start = now_ns();
    switch (k) {
    case SELF:
        for (int j = 0; j < steps; ++j) i = bench_self_advance(i, stride, n);
        break;
    case MOD:
        for (int j = 0; j < steps; ++j) i = zig_stride_mod(i, stride, n);
        break;
    case WRAP:
        for (int j = 0; j < steps; ++j) i = zig_stride_wrap(i, stride, n);
        break;
    }
    uint64_t elapsed = now_ns() - start;
    if (i != ((__uint128_t)steps * stride) % n) {
        fprintf(stderr, "%s: wrong final stride index %" PRIu64 "\n", stride_names[k], i);
        exit(1);
    }
    return elapsed;
}

static void run_stride(uint64_t n) {
    const uint64_t limit = UINT64_C(1) << 63;
    check_stride(0, 0, 1);
    check_stride(limit - 1, 0, limit);
    check_stride(limit - 1, 1, limit);
    check_stride(limit - 1, limit - 1, limit);
    if (n > limit) {
        puts("Skipping dynamic stride: n exceeds 2^63");
        return;
    }
    // main validated n > 0; choose a runtime stride strictly below n.
    uint64_t stride = n == 1 ? 0 : n / 3 + 1;
    check_stride(0, stride, n);
    if (stride) check_stride(n - stride, stride, n);
    check_stride(n - 1, stride, n);

    uint64_t times[VARIANTS][STRIDE_ROUNDS];
    for (int k = 0; k < VARIANTS; ++k) stride_sample(k, n, stride, STEPS / 10);
    for (int r = 0; r < STRIDE_ROUNDS; ++r) {
        for (int j = 0; j < VARIANTS; ++j) {
            int k = (r + j) % VARIANTS;
            times[k][r] = stride_sample(k, n, stride, STEPS);
        }
    }
    printf("n=%" PRIu64 ", stride=%" PRIu64 ", %d rounds x %d steps (includes call overhead)\n",
           n, stride, STRIDE_ROUNDS, STEPS);
    printf("%-12s %16s %18s\n", "variant", "median ns/step", "time / Fire self");
    double median[VARIANTS];
    for (int k = 0; k < VARIANTS; ++k) {
        qsort(times[k], STRIDE_ROUNDS, sizeof(uint64_t), compare);
        median[k] = times[k][STRIDE_ROUNDS / 2];
        printf("%-12s %16.3f %17.2fx\n", stride_names[k], median[k] / STEPS, median[k] / median[SELF]);
    }
}
#endif

int main(int argc, char **argv) {
    char *end;
    errno = 0;
    uint64_t n = argc == 2 ? strtoull(argv[1], &end, 10) : 0;
    if (!n || errno || *end || argv[1][0] < '0' || argv[1][0] > '9') {
        fprintf(stderr, "usage: ./bench/run.sh [positive ring size]\n");
        return 2;
    }

    check(0, 1);
    check(0, 2);
    check(1, 2);
    check(UINT64_MAX - 2, UINT64_MAX);
    check(UINT64_MAX - 1, UINT64_MAX);
    check(0, n);
    check(n - 1, n);

    uint64_t times[COUNT][ROUNDS];
    for (int k = 0; k < COUNT; ++k) sample(k, n, STEPS / 10); // Warm up.
    for (int r = 0; r < ROUNDS; ++r) {
        for (int j = 0; j < COUNT; ++j) {
            int k = (r + j) % COUNT; // Rotate so each occupies each slot equally.
            times[k][r] = sample(k, n, STEPS);
        }
    }

    printf("n=%" PRIu64 ", %d rounds x %d steps (includes call overhead)\n", n, ROUNDS, STEPS);
    printf("%-12s %16s %18s\n", "variant", "median ns/step", "time / Fire/Clang");
    double median[COUNT];
    for (int k = 0; k < COUNT; ++k) {
        qsort(times[k], ROUNDS, sizeof(uint64_t), compare);
        median[k] = ((double)times[k][(ROUNDS - 1) / 2] + times[k][ROUNDS / 2]) / 2;
        printf("%-12s %16.3f %17.2fx\n", names[k], median[k] / STEPS, median[k] / median[FIRE]);
    }
#ifdef HAVE_FIRE_NATIVE
    run_stride(n);
#endif
    return 0;
}
