// A checked owner and its read-only views share one pointer. Fire controls
// their lifetimes; the runtime checks allocation sizes, indices and map shapes.
#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE // clock_gettime with -std=c11
#endif
#include "heap.h"
#include "os.h"
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#include <stdatomic.h>
#include <time.h>
#ifdef __APPLE__
#include <dispatch/dispatch.h>
#else
#include <pthread.h>
#include <signal.h>
#endif
#endif

enum { MAX_THREADS = 16 }; // Of one job, with the caller.

static void fatal(const char *reason) {
    fprintf(stderr, "Fire heap: %s\n", reason);
    fflush(stderr);
    _Exit(EXIT_FAILURE);
}

FireBuffer *fire_heap_new(uint64_t n) {
    if (n > (SIZE_MAX - sizeof(FireBuffer)) / sizeof(uint64_t))
        fatal("allocation size overflow");
    // Even an empty owner has a distinct, nonempty allocation.
    FireBuffer *buf = calloc(1, sizeof(*buf) + (size_t)n * sizeof(uint64_t));
    if (!buf) fatal("cannot allocate buffer");
    buf->length = n;
    return buf;
}

FireBuffer *fire_heap_failure(uint64_t error) {
    FireBuffer *buf = fire_heap_new(0);
    buf->error = error;
    return buf;
}

uint64_t fire_heap_status(const FireBuffer *buf) {
    if (!buf) fatal("null buffer");
    return buf->error;
}

FireBuffer *fire_heap_success(FireBuffer *buf) {
    if (!buf) fatal("null buffer");
    buf->error = 0;
    return buf;
}

uint64_t fire_heap_len(const FireBuffer *buf) {
    if (!buf) fatal("null buffer");
    return buf->length;
}

uint64_t fire_heap_get(const FireBuffer *buf, uint64_t i) {
    if (i >= fire_heap_len(buf)) fatal("index out of bounds");
    return buf->words[i];
}

FireBuffer *fire_heap_set(FireBuffer *buf, uint64_t i, uint64_t value) {
    if (i >= fire_heap_len(buf)) fatal("index out of bounds");
    buf->words[i] = value;
    return buf;
}

uint64_t fire_heap_drop(FireBuffer *buf) {
    if (!buf) fatal("null buffer");
    free(buf);
    return 0;
}

typedef uint64_t (*MapFn)(uint64_t);
// A parallel worker gets an index, what it may write, and up to four values that
// all workers read. A worker with fewer parameters ignores the others.
//   parFor: the owner, whose words generated code only touches with atomics
//   parRows: the bytes [i * width, i * width + width) of the owner, its alone
//   parSum: nothing; its results are added up
// A parFor worker without shared values may compile to a frame-free loop over
// [first, end). See bootstrap/atomics.fire.
typedef uint64_t (*ForFn)(uint64_t, void *, uint64_t, uint64_t, uint64_t, uint64_t);
typedef uint64_t (*SumFn)(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
typedef void (*RangeFn)(uint64_t, FireBuffer *, uint64_t);
typedef struct {
    FireBuffer *dst;
    const FireBuffer *src;
    MapFn fn;
    ForFn each, row;
    SumFn sum;
    RangeFn range;
    uint8_t *bytes;
    uint64_t width;
    uint64_t a, b, c, d;
    uint64_t first, end;
} Slice;

// Returns the sum of the workers' results for parSum.
static uint64_t map_slice(const Slice *s) {
    uint64_t total = 0;
    if (s->range) {
        s->range(s->first, s->dst, s->end);
    } else if (s->each) {
        for (uint64_t i = s->first; i < s->end; ++i) s->each(i, s->dst, s->a, s->b, s->c, s->d);
    } else if (s->row) {
        for (uint64_t i = s->first; i < s->end; ++i) {
            FireMutBytes row = {s->bytes + i * s->width, s->width};
            s->row(i, &row, s->a, s->b, s->c, s->d);
        }
    } else if (s->sum) {
        for (uint64_t i = s->first; i < s->end; ++i) total += s->sum(i, s->a, s->b, s->c, s->d);
    } else {
        for (uint64_t i = s->first; i < s->end; ++i)
            s->dst->words[i] = s->fn(s->src->words[i]);
    }
    return total;
}

static uint64_t processors(void) {
#ifdef _WIN32
    static volatile LONG64 cached = 0;
    uint64_t v = (uint64_t)InterlockedCompareExchange64(&cached, 0, 0);
    if (!v) {
        SYSTEM_INFO info;
        GetSystemInfo(&info);
        v = info.dwNumberOfProcessors ? (uint64_t)info.dwNumberOfProcessors : 1;
        InterlockedExchange64(&cached, (LONG64)v);
    }
    return v;
#else
    static _Atomic uint64_t cached = 0;
    uint64_t v = atomic_load_explicit(&cached, memory_order_relaxed);
    if (!v) {
        long n = sysconf(_SC_NPROCESSORS_ONLN);
        v = n > 0 ? (uint64_t)n : 1;
        atomic_store_explicit(&cached, v, memory_order_relaxed);
    }
    return v;
#endif
}

static uint64_t nanoseconds(void) {
#ifdef _WIN32
    LARGE_INTEGER ticks, rate;
    QueryPerformanceCounter(&ticks);
    QueryPerformanceFrequency(&rate);
    return (uint64_t)((double)ticks.QuadPart * 1e9 / (double)rate.QuadPart);
#else
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) fatal("no clock");
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
#endif
}

// Does one piece of a job, or returns 0 when no piece is left to start.
// Several threads call it at once with the same job.
typedef int (*Piece)(void *job);

// share(piece, job, count) runs all pieces of a job on the caller and at most
// count - 1 other threads. It returns when every started piece has finished.
#if defined(__APPLE__) || defined(_WIN32)
typedef struct { Piece piece; void *job; } Shared;
static void finish(const Shared *s) {
    while (s->piece(s->job)) {}
}
#endif
#ifdef __APPLE__
static void dispatch_worker(void *shared, size_t idx) {
    (void)idx;
    finish(shared);
}
static void share(Piece piece, void *job, uint64_t count) {
    dispatch_apply_f((size_t)count, DISPATCH_APPLY_AUTO, &(Shared){piece, job}, dispatch_worker);
}
#elif defined(_WIN32)
static DWORD WINAPI worker(LPVOID shared) {
    finish(shared);
    return 0;
}
static void share(Piece piece, void *job, uint64_t count) {
    HANDLE threads[MAX_THREADS - 1];
    Shared shared = {piece, job};
    uint64_t started = 0;
    while (started + 1 < count && (threads[started] = CreateThread(NULL, 0, worker, &shared, 0, NULL))) ++started;
    // The caller works too, and does everything if no thread could start.
    finish(&shared);
    while (started) {
        if (WaitForSingleObject(threads[--started], INFINITE) != WAIT_OBJECT_0) fatal("worker join failed");
        CloseHandle(threads[started]);
    }
}
#else
// Threads outlive the job that started them, because starting them costs more
// than most jobs. `busy` admits one job at a time and `lock` guards the rest.
// A worker joins only while a seat is free, and the caller waits only for
// those that joined, so one that wakes late delays nobody.
static struct {
    pthread_mutex_t busy, lock;
    pthread_cond_t opened, idle;
    Piece piece; // Fixed while a worker is active, like `job` and `mask`.
    void *job;
    uint64_t seats, active, threads;
    sigset_t mask, all; // Callbacks see the caller's signals. Idle workers take none.
} pool = {.busy = PTHREAD_MUTEX_INITIALIZER, .lock = PTHREAD_MUTEX_INITIALIZER,
          .opened = PTHREAD_COND_INITIALIZER, .idle = PTHREAD_COND_INITIALIZER};

static void *worker(void *unused) {
    (void)unused;
    pthread_mutex_lock(&pool.lock);
    for (;;) {
        while (!pool.seats) pthread_cond_wait(&pool.opened, &pool.lock);
        --pool.seats;
        ++pool.active;
        pthread_mutex_unlock(&pool.lock);
        pthread_sigmask(SIG_SETMASK, &pool.mask, NULL);
        while (pool.piece(pool.job)) {}
        pthread_sigmask(SIG_SETMASK, &pool.all, NULL);
        pthread_mutex_lock(&pool.lock);
        pool.seats = 0; // Every piece has started.
        if (!--pool.active) pthread_cond_signal(&pool.idle);
    }
    return NULL;
}

// A fork copies the pool but not its threads, one of which may hold the lock.
// The child therefore starts again with an empty pool.
static void reset_in_child(void) {
    pthread_mutex_init(&pool.busy, NULL);
    pthread_mutex_init(&pool.lock, NULL);
    pthread_cond_init(&pool.opened, NULL);
    pthread_cond_init(&pool.idle, NULL);
    pool.seats = pool.active = pool.threads = 0;
}

// The caller holds `busy`. Missing threads only leave it more pieces to run.
static void add_threads(uint64_t want) {
    static int guarded; // A child keeps the handler too.
    pthread_attr_t attr;
    if (pool.threads >= want) return;
    if (!guarded && pthread_atfork(NULL, NULL, reset_in_child)) return;
    guarded = 1;
    if (pthread_attr_init(&attr)) return;
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    pthread_attr_setstacksize(&attr, 2 * 1024 * 1024);
    pthread_sigmask(SIG_SETMASK, &pool.all, NULL); // A new thread copies this.
    for (pthread_t t; pool.threads < want && !pthread_create(&t, &attr, worker, NULL);) ++pool.threads;
    pthread_sigmask(SIG_SETMASK, &pool.mask, NULL);
    pthread_attr_destroy(&attr);
}

static void share(Piece piece, void *job, uint64_t count) {
    // Another job has the pool, perhaps the one that this is a piece of. Carry
    // on alone, and ask for the pool again after each piece.
    while (pthread_mutex_trylock(&pool.busy))
        if (!piece(job)) return;
    pthread_mutex_lock(&pool.lock);
    pthread_sigmask(SIG_BLOCK, NULL, &pool.mask);
    sigfillset(&pool.all);
    pool.piece = piece;
    pool.job = job;
    pool.seats = count - 1;
    pthread_cond_broadcast(&pool.opened);
    pthread_mutex_unlock(&pool.lock);
    add_threads(count - 1);
    while (piece(job)) {}
    pthread_mutex_lock(&pool.lock);
    pool.seats = 0;
    while (pool.active) pthread_cond_wait(&pool.idle, &pool.lock);
    pthread_mutex_unlock(&pool.lock);
    pthread_mutex_unlock(&pool.busy);
}
#endif

// Every thread takes the next block of indices until none is left, so one
// that gets expensive indices takes fewer blocks.
typedef struct {
    Slice all;
    uint64_t step;
#ifdef _WIN32
    volatile LONG64 next, total;
#else
    _Atomic uint64_t next, total;
#endif
} Job;

static int take_block(void *blocks) {
    Job *job = blocks;
    Slice s = job->all;
#ifdef _WIN32
    s.first = (uint64_t)InterlockedExchangeAdd64(&job->next, (LONG64)job->step);
#else
    s.first = atomic_fetch_add_explicit(&job->next, job->step, memory_order_relaxed);
#endif
    if (s.first >= s.end) return 0;
    if (s.end - s.first > job->step) s.end = s.first + job->step;
    const uint64_t sum = map_slice(&s);
    if (!s.sum) return 1;
#ifdef _WIN32
    InterlockedExchangeAdd64(&job->total, (LONG64)sum);
#else
    atomic_fetch_add_explicit(&job->total, sum, memory_order_relaxed);
#endif
    return 1;
}

// Each index is given to one thread. A pure callback reads and writes only its
// own index, so it can safely map a buffer in place.
static uint64_t map_ranges(Slice all, uint64_t n) {
    // Blocks per thread, then nanoseconds. Sleeping threads wake sooner than new ones start.
#if defined(__APPLE__) || defined(_WIN32)
    enum { BLOCKS = 8, ALONE = 50000, SETTLED = ALONE, WORTH_WAKING = ALONE };
#else
    enum { BLOCKS = 8, ALONE = 50000, SETTLED = 4000, WORTH_WAKING = 40000 };
#endif
    uint64_t count = processors(), done = 0, total = 0;
    if (count > MAX_THREADS) count = MAX_THREADS;
    if (count > 1) {
        // The length says little about the work: an index may take a nanosecond
        // or read a file. Run growing blocks here until the time they took, or
        // what it predicts for the rest, is worth other threads. No block is
        // more than one thread's share.
        const uint64_t begin = nanoseconds();
        for (uint64_t step = 1; done < n; step = step < n / count / 2 ? step * 2 : n / count + 1) {
            all.first = done;
            all.end = done = n - done > step ? done + step : n;
            total += map_slice(&all);
            const uint64_t spent = nanoseconds() - begin;
            if (spent >= ALONE || (spent >= SETTLED &&
                (double)spent * (double)(n - done) >= (double)WORTH_WAKING * (double)done)) break;
        }
        if (count > n - done) count = n - done;
    }
    all.first = done;
    all.end = n;
    if (count < 2) return done < n ? total + map_slice(&all) : total;
    Job job = {.all = all, .step = (n - done) / (count * BLOCKS), .next = done, .total = total};
    if (!job.step) job.step = 1;
    share(take_block, &job, count);
    return (uint64_t)job.total;
}

FireBuffer *fire_heap_map(FireBuffer *dst, const FireBuffer *src, MapFn fn) {
    if (!fn || dst == src) fatal("invalid map callback or aliased buffers");
    const uint64_t n = fire_heap_len(src);
    if (fire_heap_len(dst) != n) fatal("map length mismatch");
    map_ranges((Slice){.dst = dst, .src = src, .fn = fn}, n);
    return dst;
}

FireBuffer *fire_heap_map_in_place(FireBuffer *dst, MapFn fn) {
    const uint64_t n = fire_heap_len(dst);
    if (!n) return dst;
    if (!fn) fatal("invalid map callback");
    map_ranges((Slice){.dst = dst, .src = dst, .fn = fn}, n);
    return dst;
}

// Joining every worker publishes their updates to the caller.
FireBuffer *fire_heap_for(FireBuffer *shared, uint64_t n, ForFn each, uint64_t a, uint64_t b, uint64_t c, uint64_t d) {
    if (!each) fatal("invalid parFor worker");
    fire_heap_len(shared);
    map_ranges((Slice){.dst = shared, .each = each, .a = a, .b = b, .c = c, .d = d}, n);
    return shared;
}

FireBuffer *fire_heap_for_range(FireBuffer *shared, uint64_t n, RangeFn range) {
    if (!range) fatal("invalid parFor range worker");
    fire_heap_len(shared);
    map_ranges((Slice){.dst = shared, .range = range}, n);
    return shared;
}

FireByteBuf *fire_heap_rows(FireByteBuf *dst, uint64_t n, uint64_t width, ForFn row,
                            uint64_t a, uint64_t b, uint64_t c, uint64_t d) {
    if (!dst || !row) fatal("invalid parRows worker");
    if (width && n > dst->len / width) fatal("rows do not fit the buffer");
    map_ranges((Slice){.row = row, .bytes = dst->data, .width = width, .a = a, .b = b, .c = c, .d = d}, n);
    return dst;
}

uint64_t fire_heap_sum(uint64_t n, SumFn sum, uint64_t a, uint64_t b, uint64_t c, uint64_t d) {
    if (!sum) fatal("invalid parSum worker");
    return map_ranges((Slice){.sum = sum, .a = a, .b = b, .c = c, .d = d}, n);
}
