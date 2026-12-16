// Built by scalar.py: compare the very same argument pairs before timing.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

typedef uint64_t word;
typedef word (*kernel)(word, word);
enum { N = 32768 };
static word xs[N], ys[N], expected[N];
static volatile word sink;

static word recurrence(word x, word y) {
    while (x) y = 9 * y + x--;
    return y;
}

static word next(word *seed) {
    *seed ^= *seed << 13;
    *seed ^= *seed >> 7;
    *seed ^= *seed << 17;
    return *seed;
}

static void measure(int id, kernel *variants, int loop) {
    int passes = loop ? 2 : 32;
    for (int j = 0; j < COUNT; ++j) {
        for (int i = 0; i < N; ++i) {
            word x = loop ? xs[i] % 128 : xs[i];
            if (variants[j](x, ys[i]) != expected[i]) {
                fprintf(stderr, "wrong output: case %d compiler %d input %d\n", id, j, i);
                exit(1);
            }
        }
    }
    for (int r = -2; r < ROUNDS; ++r) {
        for (int k = 0; k < COUNT; ++k) {
            int j = (r + 2 + k) % COUNT;
            kernel f = variants[j];
            word sum = 0, start = clock_gettime_nsec_np(CLOCK_UPTIME_RAW);
            for (int p = 0; p < passes; ++p)
                for (int i = 0; i < N; ++i)
                    sum += f(loop ? xs[i] % 128 : xs[i], ys[i]);
            word elapsed = clock_gettime_nsec_np(CLOCK_UPTIME_RAW) - start;
            sink = sum;
            if (r >= 0) printf("%d %d %.6f\n", id, j, (double)elapsed / (passes * N));
        }
    }
}

#define check(id, variants, loop, oracle) do {                  \
    for (int i = 0; i < N; ++i) {                               \
        word x = loop ? xs[i] % 128 : xs[i], y = ys[i];         \
        expected[i] = (oracle);                                 \
    }                                                           \
    measure(id, variants, loop);                                \
} while (0)

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    word seed = strtoull(argv[1], NULL, 10);
    int ordered = atoi(argv[2]);
    for (int i = 0; i < N; ++i) {
        xs[i] = next(&seed);
        ys[i] = next(&seed);
        if (i % 8 == 0) xs[i] &= 63;
        if (i % 8 == 1) ys[i] &= 63;
        if (i % 32 == 2) ys[i] = xs[i];
        if (i < 64) {
            xs[i] = i < 32 ? i : UINT64_MAX - (i - 32);
            ys[i] = i % 2 ? UINT64_MAX : 0;
        }
        if (ordered && xs[i] > ys[i]) {
            word tmp = xs[i]; xs[i] = ys[i]; ys[i] = tmp;
        }
    }
    /* CASES */
    return 0;
}
