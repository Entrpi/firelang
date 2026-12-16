#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "grid.h"

uint64_t flog(uint64_t), fsqt(uint64_t), rlog(uint64_t), rsqt(uint64_t);
uint64_t mojo_log_tree(uint64_t), mojo_log_fast(uint64_t), mojo_sqrt_newton(uint64_t), mojo_sqrt_fast(uint64_t);
uint64_t fire_adler(uint64_t, const uint8_t *, uint64_t), mojo_adler(uint64_t, const uint8_t *, uint64_t);
uint64_t *fire_lev(const uint64_t *, uint64_t, uint64_t), *mojo_lev(const uint64_t *, uint64_t, uint64_t);
void mojo_sweep8(uint16_t *, const uint16_t *, const uint16_t *, const uint16_t *, const uint8_t *, const uint8_t *, uint64_t);
void mojo_sweep16(uint16_t *, const uint16_t *, const uint16_t *, const uint16_t *, const uint8_t *, const uint8_t *, uint64_t);
int fire_grid_main(void);
extern Sweep fire_vec;

#define DIE(...) do { fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); exit(1); } while (0)
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e9 + t.tv_nsec; }
static int cmpd(const void *a, const void *b) { double x = *(const double *)a, y = *(const double *)b; return x < y ? -1 : x > y; }
static uint64_t rnd(void) { static uint64_t s = 42; s ^= s << 13; s ^= s >> 7; s ^= s << 17; return s; }

typedef uint64_t (*Fn)(uint64_t);
#define ROUNDS 20
#define NMIX 65536

static void integers(const char *title, int n, const char **names, Fn *fns, const uint64_t *v, size_t len, int reps, uint64_t want) {
    double t[8][ROUNDS];
    for (int r = -3; r < ROUNDS; r++)
        for (int p = 0; p < n; p++) {
            int id = (p + r + 3 * n) % n;
            Fn volatile box = fns[id]; Fn f = box; uint64_t sum = 0; double a = now();
            for (int k = 0; k < reps; k++)
                for (size_t i = 0; i < len; i++) {
                    uint64_t x = v[i]; __asm__ volatile("" : "+r"(x));
                    uint64_t y = f(x); __asm__ volatile("" : "+r"(y)); sum += y;
                }
            double ns = (now() - a) / ((double)reps * len);
            if (sum != want * reps) DIE("%s %s: wrong sum", title, names[id]);
            if (r >= 0) t[id][r] = ns;
        }
    for (int i = 0; i < n; i++) { qsort(t[i], ROUNDS, sizeof(double), cmpd); printf("%s | %s | %.2f ns/call\n", title, names[i], (t[i][ROUNDS/2-1] + t[i][ROUNDS/2]) / 2); }
}

static uint64_t ref_root(uint64_t x) { uint64_t lo = 0, hi = 4294967295u; while (lo < hi) { uint64_t m = lo + (hi - lo + 1) / 2; if (m * m <= x) lo = m; else hi = m - 1; } return lo; }
static uint64_t ref_log(uint64_t x) { uint64_t k = 0; while (x >= 10) { x /= 10; k++; } return k; }

static void run_integers(void) {
    const char *ln[] = {"Fire", "Mojo same algorithm", "Mojo bit trick", "Rust std"};
    const char *sn[] = {"Fire", "Mojo same algorithm", "Mojo hardware sqrt", "Rust std"};
    Fn logs[] = {flog, mojo_log_tree, mojo_log_fast, rlog}, roots[] = {fsqt, mojo_sqrt_newton, mojo_sqrt_fast, rsqt};
    static uint64_t pred[800], mix[NMIX];
    int k = 0; for (int s = 0; s < 64; s += 8) for (uint64_t i = 1; i <= 100; i++) pred[k++] = i << s;
    for (int i = 0; i < NMIX; i++) { int w = 1 + rnd() % 64; uint64_t x = rnd() >> (64 - w); mix[i] = x ? x : 1; }
    static uint64_t edge[800 + NMIX + 500]; int e = 0;
    for (int i = 0; i < 800; i++) edge[e++] = pred[i];
    for (int i = 0; i < NMIX; i++) edge[e++] = mix[i];
    uint64_t p = 1; for (int i = 0; i < 20; i++, p *= 10) { edge[e++] = p; edge[e++] = p + 1; if (p > 1) edge[e++] = p - 1; }
    for (int b = 1; b < 64; b++) { edge[e++] = 1ull << b; edge[e++] = (1ull << b) - 1; }
    uint64_t q[] = {1, 2, 3, 65535, 65536, 4294967294u, 4294967295u}; for (int i = 0; i < 7; i++) { edge[e++] = q[i]*q[i]; if (q[i] > 1) edge[e++] = q[i]*q[i]-1; edge[e++] = q[i]*q[i]+1; }
    edge[e++] = UINT64_MAX; edge[e++] = UINT64_MAX - 1;
    for (int i = 0; i < e; i++) for (int j = 0; j < 4; j++) {
        if (logs[j](edge[i]) != ref_log(edge[i])) DIE("log %s wrong at %llu", ln[j], (unsigned long long)edge[i]);
        if (roots[j](edge[i]) != ref_root(edge[i])) DIE("sqrt %s wrong at %llu", sn[j], (unsigned long long)edge[i]);
    }
    printf("integer kernels agree with a reference on %d inputs\n", e);
    uint64_t a = 0, b = 0, c = 0, d = 0;
    for (int i = 0; i < 800; i++) { a += ref_log(pred[i]); b += ref_root(pred[i]); }
    for (int i = 0; i < NMIX; i++) { c += ref_log(mix[i]); d += ref_root(mix[i]); }
    integers("log10, predictable inputs", 4, ln, logs, pred, 800, 2000, a);
    integers("log10, random inputs", 4, ln, logs, mix, NMIX, 24, c);
    integers("isqrt, predictable inputs", 4, sn, roots, pred, 800, 500, b);
    integers("isqrt, random inputs", 4, sn, roots, mix, NMIX, 6, d);
}

typedef uint64_t (*Upd)(uint64_t, const uint8_t *, uint64_t);
static void run_adler(void) {
    size_t n = 128u << 20; uint8_t *d = malloc(n); for (size_t i = 0; i < n; i++) d[i] = rnd();
    uint64_t a = 1, b = 0; for (size_t i = 0; i < n; i++) { a = (a + d[i]) % 65521; b = (b + a) % 65521; }
    uint64_t want = a | b << 16;
    const char *nm[] = {"Fire", "Mojo same algorithm"}; Upd f[] = {fire_adler, mojo_adler}; double t[2][12];
    for (int r = -2; r < 12; r++) for (int p = 0; p < 2; p++) {
        int id = (p + r + 4) % 2; uint64_t s = 1; double t0 = now();
        for (size_t i = 0; i < n; i += 65536) s = f[id](s, d + i, 65536);
        double ms = (now() - t0) / 1e6; if (s != want) DIE("adler %s wrong", nm[id]); if (r >= 0) t[id][r] = ms;
    }
    for (int i = 0; i < 2; i++) { qsort(t[i], 12, sizeof(double), cmpd); printf("Adler-32, 128 MiB | %s | %.2f ms\n", nm[i], (t[i][5] + t[i][6]) / 2); }
}

static Word words[88];
static int load(const char *path) {
    FILE *f = fopen(path, "r"); if (!f) DIE("no %s", path); char buf[1024]; int n = 0;
    while (fscanf(f, "%1023s", buf) == 1) { if (n == 88) DIE("too many words"); words[n].data = (uint8_t *)strdup(buf); words[n].length = strlen(buf); n++; }
    fclose(f); return n;
}
static void run_lev(const char *title, const char *path, uint64_t ordered) {
    int n = load(path); size_t total = (size_t)n * (n - 1) / (ordered ? 1 : 2);
    const char *nm[] = {"Fire scalar", "Mojo scalar, same algorithm", "Fire SIMD (8 lanes)", "Mojo SIMD 8 lanes", "Mojo SIMD 16 lanes"};
    double t[5][10]; uint64_t *want = mojo_lev((const uint64_t *)words, n, ordered);
    for (int r = -1; r < 10; r++) for (int p = 0; p < 5; p++) {
        int id = (p + r + 5) % 5; double t0 = now(); uint64_t *o =
            id == 0 ? fire_lev((const uint64_t *)words, n, ordered) :
            id == 1 ? mojo_lev((const uint64_t *)words, n, ordered) :
            fire_grid_run(words, n, ordered, id == 2 ? fire_vec : id == 3 ? (Sweep)mojo_sweep8 : (Sweep)mojo_sweep16);
        double ms = (now() - t0) / 1e6;
        if (!o || memcmp(o, want, total * 8)) DIE("lev %s wrong", nm[id]); free(o); if (r >= 0) t[id][r] = ms;
    }
    uint64_t sum = 0; for (size_t i = 0; i < total; i++) sum += want[i];
    printf("%s: all five agree, %zu pairs, distance sum %llu\n", title, total, (unsigned long long)sum);
    for (int i = 0; i < 5; i++) { qsort(t[i], 10, sizeof(double), cmpd); printf("%s | %s | %.2f ms\n", title, nm[i], (t[i][4] + t[i][5]) / 2); }
}

int main(void) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    fire_grid_main();
    if (!fire_vec) DIE("no Fire vector sweep captured");
    run_integers(); run_adler();
    run_lev("Levenshtein current", ".fire-build/mojo/levenshtein-words.txt", 0);
    run_lev("Levenshtein legacy", ".fire-build/mojo/input.txt", 1);
    return 0;
}
