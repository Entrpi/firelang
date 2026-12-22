// A checked owner and its read-only views share one pointer. Fire controls
// their lifetimes; the runtime checks allocation sizes, indices and map shapes.
#if !defined(_WIN32) && !defined(__APPLE__) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif
#include "heap.h"
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#include <stdatomic.h>
#ifdef __APPLE__
#include <dispatch/dispatch.h>
#else
#include <pthread.h>
#include <signal.h>
#include <time.h>
#endif
#endif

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
// A parFor worker gets an index and the shared owner, or compiles to a frame-free
// loop over [first, end). Generated code only touches words with atomics; see bootstrap/atomics.fire.
typedef uint64_t (*ForFn)(uint64_t, FireBuffer *);
typedef void (*RangeFn)(uint64_t, FireBuffer *, uint64_t);
typedef struct {
    FireBuffer *dst;
    const FireBuffer *src;
    MapFn fn;
    ForFn each;
    RangeFn range;
    uint64_t first, end;
} Slice;

static void map_slice(const Slice *s) {
    if (s->range) {
        s->range(s->first, s->dst, s->end);
        return;
    }
    if (s->each) {
        for (uint64_t i = s->first; i < s->end; ++i) s->each(i, s->dst);
        return;
    }
    for (uint64_t i = s->first; i < s->end; ++i)
        s->dst->words[i] = s->fn(s->src->words[i]);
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

#ifdef __APPLE__
typedef struct {
    FireBuffer *dst;
    const FireBuffer *src;
    MapFn fn;
    ForFn each;
    RangeFn range;
    uint64_t n;
    uint64_t count;
} DispatchJob;

static void dispatch_chunk(void *ctx, size_t idx) {
    const DispatchJob *j = ctx;
    const uint64_t step = j->n / j->count;
    const uint64_t first = (uint64_t)idx * step;
    const uint64_t end = ((uint64_t)idx + 1 == j->count) ? j->n : first + step;
    map_slice(&(Slice){j->dst, j->src, j->fn, j->each, j->range, first, end});
}
#elif defined(_WIN32)
typedef HANDLE Thread;
static DWORD WINAPI worker(LPVOID arg) {
    map_slice(arg);
    return 0;
}
static int start(Thread *thread, Slice *slice) {
    *thread = CreateThread(NULL, 0, worker, slice, 0, NULL);
    return *thread != NULL;
}
static void join(Thread thread) {
    if (WaitForSingleObject(thread, INFINITE) != WAIT_OBJECT_0) fatal("worker join failed");
    CloseHandle(thread);
}
#else
// Threads outlive the map that started them, because starting them costs more
// than most maps. `busy` admits one map at a time and `lock` guards the rest.
// A worker joins only while `open`, and the caller waits only for those that
// joined, so one that wakes late delays nobody.
static struct {
    pthread_mutex_t busy, lock;
    pthread_cond_t opened, idle;
    Slice job; // Fixed while a worker is active. Blocks of `step` cover it.
    uint64_t step, blocks, active, threads;
    int open;
    sigset_t mask, all; // Callbacks see the caller's signals. Idle workers take none.
    _Atomic uint64_t next;
} pool = {.busy = PTHREAD_MUTEX_INITIALIZER, .lock = PTHREAD_MUTEX_INITIALIZER,
          .opened = PTHREAD_COND_INITIALIZER, .idle = PTHREAD_COND_INITIALIZER};

static void claim_blocks(void) {
    // The lock publishes what a block wrote, so a claim needs no ordering.
    for (uint64_t k; (k = atomic_fetch_add_explicit(&pool.next, 1, memory_order_relaxed)) < pool.blocks;) {
        Slice s = pool.job;
        s.first += k * pool.step;
        if (s.end - s.first > pool.step) s.end = s.first + pool.step;
        map_slice(&s);
    }
}

static void *worker(void *unused) {
    (void)unused;
    pthread_mutex_lock(&pool.lock);
    for (;;) {
        while (!pool.open) pthread_cond_wait(&pool.opened, &pool.lock);
        ++pool.active;
        pthread_mutex_unlock(&pool.lock);
        pthread_sigmask(SIG_SETMASK, &pool.mask, NULL);
        claim_blocks();
        pthread_sigmask(SIG_SETMASK, &pool.all, NULL);
        pthread_mutex_lock(&pool.lock);
        pool.open = 0; // Every block is claimed.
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
    pool.threads = pool.active = 0;
    pool.open = 0;
}

// The caller holds `busy`. Missing threads only leave it more blocks to run.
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

static void share(const Slice *job, uint64_t count) {
    enum { BLOCKS_EACH = 4 }; // Uneven blocks still finish together.
    const uint64_t n = job->end - job->first;
    pthread_mutex_lock(&pool.lock);
    pthread_sigmask(SIG_BLOCK, NULL, &pool.mask);
    sigfillset(&pool.all);
    pool.job = *job;
    pool.step = n / (count * BLOCKS_EACH) + 1;
    pool.blocks = (n - 1) / pool.step + 1;
    atomic_store_explicit(&pool.next, 0, memory_order_relaxed);
    pool.open = 1;
    pthread_cond_broadcast(&pool.opened);
    pthread_mutex_unlock(&pool.lock);
    add_threads(count - 1);
    claim_blocks();
    pthread_mutex_lock(&pool.lock);
    pool.open = 0;
    while (pool.active) pthread_cond_wait(&pool.idle, &pool.lock);
    pthread_mutex_unlock(&pool.lock);
}

static uint64_t nanoseconds(void) {
    struct timespec t;
    return clock_gettime(CLOCK_MONOTONIC, &t) ? 0 : (uint64_t)t.tv_sec * 1000000000 + (uint64_t)t.tv_nsec;
}
#endif

static FireBuffer *map_ranges(FireBuffer *dst, const FireBuffer *src, MapFn fn, ForFn each, RangeFn range, uint64_t n) {
    // Include the caller in the budget. Each worker reads and writes only
    // its own indices, so a pure callback can safely map a buffer in place.
    enum { MAX_THREADS = 8, MIN_WORDS = 512 };
    uint64_t count = n / MIN_WORDS;
    if (count > 1) {
        const uint64_t cpus = processors();
        if (count > cpus) count = cpus;
        if (count > MAX_THREADS) count = MAX_THREADS;
    }
#ifdef __APPLE__
    if (count > 1) {
        DispatchJob job = {dst, src, fn, each, range, n, count};
        dispatch_apply_f((size_t)count, DISPATCH_APPLY_AUTO, &job, dispatch_chunk);
        return dst;
    }
    map_slice(&(Slice){dst, src, fn, each, range, 0, n});
    return dst;
#elif defined(_WIN32)
    Thread threads[MAX_THREADS - 1];
    Slice slices[MAX_THREADS - 1];
    uint64_t started = 0, first = 0;
    while (started + 1 < count) {
        const uint64_t end = first + n / count;
        slices[started] = (Slice){dst, src, fn, each, range, first, end};
        if (!start(&threads[started], &slices[started])) break;
        first = end;
        ++started;
    }
    // If a launch fails, the caller covers the entire unclaimed suffix.
    map_slice(&(Slice){dst, src, fn, each, range, first, n});
    while (started) join(threads[--started]);
    return dst;
#else
    // The length says little about the work: a callback may take a nanosecond
    // or read a file. Run growing blocks here until their pace shows that the
    // rest outlasts waking the pool. While another map has it, ask again later.
    enum { FIRST_BLOCK = 16, SETTLED = 4000, WORTH_WAKING = 40000 }; // Elements, then ns.
    Slice rest = {dst, src, fn, each, range, 0, n};
    if (count < 2) {
        map_slice(&rest);
        return dst;
    }
    count = processors() < MAX_THREADS ? processors() : MAX_THREADS;
    const uint64_t began = nanoseconds();
    for (uint64_t step = FIRST_BLOCK; rest.first < n;) {
        Slice s = rest;
        if (n - s.first > step) s.end = s.first + step;
        map_slice(&s);
        rest.first = s.end;
        const uint64_t spent = nanoseconds() - began;
        if (spent >= SETTLED && (double)spent * (double)(n - s.end) >= (double)WORTH_WAKING * (double)s.end &&
            !pthread_mutex_trylock(&pool.busy)) {
            share(&rest, count);
            pthread_mutex_unlock(&pool.busy);
            break;
        }
        // Never alone for longer than one thread's share of an uneven map.
        step = step < n / count / 4 ? step * 4 : n / count;
    }
    return dst;
#endif
}

FireBuffer *fire_heap_map(FireBuffer *dst, const FireBuffer *src, MapFn fn) {
    if (!fn || dst == src) fatal("invalid map callback or aliased buffers");
    const uint64_t n = fire_heap_len(src);
    if (fire_heap_len(dst) != n) fatal("map length mismatch");
    return map_ranges(dst, src, fn, NULL, NULL, n);
}

FireBuffer *fire_heap_map_in_place(FireBuffer *dst, MapFn fn) {
    const uint64_t n = fire_heap_len(dst);
    if (!n) return dst;
    if (!fn) fatal("invalid map callback");
    return map_ranges(dst, dst, fn, NULL, NULL, n);
}

// Joining every worker publishes their atomic updates to the caller.
FireBuffer *fire_heap_for(FireBuffer *shared, uint64_t n, ForFn each) {
    if (!each) fatal("invalid parFor worker");
    fire_heap_len(shared);
    return map_ranges(shared, shared, NULL, each, NULL, n);
}

FireBuffer *fire_heap_for_range(FireBuffer *shared, uint64_t n, RangeFn range) {
    if (!range) fatal("invalid parFor range worker");
    fire_heap_len(shared);
    return map_ranges(shared, shared, NULL, NULL, range, n);
}
