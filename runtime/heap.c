// A checked owner and its read-only views share one pointer. Fire controls
// their lifetimes; the runtime checks allocation sizes, indices and map shapes.
#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE // clock_gettime with -std=c11
#endif
#include "heap.h"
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

// Every thread takes the next block of indices until none is left, so one
// that gets expensive indices takes fewer blocks.
typedef struct {
    Slice all;
    uint64_t step;
#ifdef _WIN32
    volatile LONG64 next;
#else
    _Atomic uint64_t next;
#endif
} Job;

static void take_blocks(Job *job) {
    for (;;) {
        Slice s = job->all;
#ifdef _WIN32
        s.first = (uint64_t)InterlockedExchangeAdd64(&job->next, (LONG64)job->step);
#else
        s.first = atomic_fetch_add_explicit(&job->next, job->step, memory_order_relaxed);
#endif
        if (s.first >= s.end) return;
        if (s.end - s.first > job->step) s.end = s.first + job->step;
        map_slice(&s);
    }
}

#ifdef __APPLE__
static void dispatch_worker(void *job, size_t idx) {
    (void)idx;
    take_blocks(job);
}
#elif defined(_WIN32)
typedef HANDLE Thread;
static DWORD WINAPI worker(LPVOID job) {
    take_blocks(job);
    return 0;
}
static int start(Thread *thread, Job *job) {
    *thread = CreateThread(NULL, 0, worker, job, 0, NULL);
    return *thread != NULL;
}
static void join(Thread thread) {
    if (WaitForSingleObject(thread, INFINITE) != WAIT_OBJECT_0) fatal("worker join failed");
    CloseHandle(thread);
}
#else
typedef pthread_t Thread;
static void *worker(void *job) {
    take_blocks(job);
    return NULL;
}
static int start(Thread *thread, Job *job) {
    pthread_attr_t attr;
    int rc;
    if (pthread_attr_init(&attr) != 0)
        return pthread_create(thread, NULL, worker, job) == 0;
    (void)pthread_attr_setstacksize(&attr, 2 * 1024 * 1024);
    rc = pthread_create(thread, &attr, worker, job);
    pthread_attr_destroy(&attr);
    return rc == 0;
}
static void join(Thread thread) {
    if (pthread_join(thread, NULL)) fatal("worker join failed");
}
#endif

// Each index is given to one thread. A pure callback reads and writes only its
// own index, so it can safely map a buffer in place.
static FireBuffer *map_ranges(FireBuffer *dst, const FireBuffer *src, MapFn fn, ForFn each, RangeFn range, uint64_t n) {
    enum { MAX_THREADS = 16, BLOCKS = 8, ALONE = 50000 };
    uint64_t count = processors(), done = 0;
    if (count > MAX_THREADS) count = MAX_THREADS;
    if (count > 1) {
        // Starting the threads takes about as long as this work alone, whose
        // cost per index is unknown. A short job therefore starts none.
        const uint64_t begin = nanoseconds();
        for (uint64_t step = 1; done < n && nanoseconds() - begin < ALONE; step *= 2) {
            const uint64_t end = n - done > step ? done + step : n;
            map_slice(&(Slice){dst, src, fn, each, range, done, end});
            done = end;
        }
        if (count > n - done) count = n - done;
    }
    if (count < 2) {
        if (done < n) map_slice(&(Slice){dst, src, fn, each, range, done, n});
        return dst;
    }
    Job job = {{dst, src, fn, each, range, done, n}, (n - done) / (count * BLOCKS), done};
    if (!job.step) job.step = 1;
#ifdef __APPLE__
    dispatch_apply_f((size_t)count, DISPATCH_APPLY_AUTO, &job, dispatch_worker);
#else
    Thread threads[MAX_THREADS - 1];
    uint64_t started = 0;
    while (started + 1 < count && start(&threads[started], &job)) ++started;
    // The caller works too, and does everything if no thread could start.
    take_blocks(&job);
    while (started) join(threads[--started]);
#endif
    return dst;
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
