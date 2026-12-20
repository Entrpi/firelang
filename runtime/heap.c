// A checked owner and its read-only views share one pointer. Fire controls
// their lifetimes; the runtime checks allocation sizes, indices and map shapes.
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
#else
#ifdef _WIN32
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
typedef pthread_t Thread;
static void *worker(void *arg) {
    map_slice(arg);
    return NULL;
}
static int start(Thread *thread, Slice *slice) {
    pthread_attr_t attr;
    int rc;
    if (pthread_attr_init(&attr) != 0)
        return pthread_create(thread, NULL, worker, slice) == 0;
    (void)pthread_attr_setstacksize(&attr, 2 * 1024 * 1024);
    rc = pthread_create(thread, &attr, worker, slice);
    pthread_attr_destroy(&attr);
    return rc == 0;
}
static void join(Thread thread) {
    if (pthread_join(thread, NULL)) fatal("worker join failed");
}
#endif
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
#else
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
