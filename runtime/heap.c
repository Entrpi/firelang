// A checked owner and its read-only views share one pointer. Fire controls
// their lifetimes; the runtime checks allocation sizes, indices and map shapes.
#include "heap.h"
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <pthread.h>
#include <unistd.h>
#endif

static void fatal(const char *reason) {
    fprintf(stderr, "Fire heap: %s\n", reason);
    exit(EXIT_FAILURE);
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
    return buf->error;
}

FireBuffer *fire_heap_success(FireBuffer *buf) {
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
// A parFor worker gets an index and the shared owner. Generated code only
// touches its words with atomic instructions; see bootstrap/atomics.fire.
typedef uint64_t (*ForFn)(uint64_t, FireBuffer *);
typedef struct {
    FireBuffer *dst;
    const FireBuffer *src;
    MapFn fn;
    ForFn each;
    uint64_t first, end;
} Slice;

static void map_slice(const Slice *s) {
    if (s->each) {
        for (uint64_t i = s->first; i < s->end; ++i) s->each(i, s->dst);
        return;
    }
    for (uint64_t i = s->first; i < s->end; ++i)
        s->dst->words[i] = s->fn(s->src->words[i]);
}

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
static uint64_t processors(void) {
    SYSTEM_INFO info;
    GetSystemInfo(&info);
    return info.dwNumberOfProcessors;
}
#else
typedef pthread_t Thread;
static void *worker(void *arg) {
    map_slice(arg);
    return NULL;
}
static int start(Thread *thread, Slice *slice) {
    return pthread_create(thread, NULL, worker, slice) == 0;
}
static void join(Thread thread) {
    if (pthread_join(thread, NULL)) fatal("worker join failed");
}
static uint64_t processors(void) {
    long n = sysconf(_SC_NPROCESSORS_ONLN);
    return n > 0 ? (uint64_t)n : 1;
}
#endif

static FireBuffer *map_ranges(FireBuffer *dst, const FireBuffer *src, MapFn fn, ForFn each, uint64_t n) {
    // Include the caller in the budget. Each worker reads and writes only
    // its own indices, so a pure callback can safely map a buffer in place.
    enum { MAX_THREADS = 8, MIN_WORDS = 512 };
    uint64_t count = n / MIN_WORDS;
    if (count > 1) {
        const uint64_t cpus = processors();
        if (count > cpus) count = cpus;
        if (count > MAX_THREADS) count = MAX_THREADS;
    }
    Thread threads[MAX_THREADS - 1];
    Slice slices[MAX_THREADS - 1];
    uint64_t started = 0, first = 0;
    while (started + 1 < count) {
        const uint64_t end = first + n / count;
        slices[started] = (Slice){dst, src, fn, each, first, end};
        if (!start(&threads[started], &slices[started])) break;
        first = end;
        ++started;
    }
    // If a launch fails, the caller covers the entire unclaimed suffix.
    map_slice(&(Slice){dst, src, fn, each, first, n});
    while (started) join(threads[--started]);
    return dst;
}

FireBuffer *fire_heap_map(FireBuffer *dst, const FireBuffer *src, MapFn fn) {
    if (!fn || dst == src) fatal("invalid map callback or aliased buffers");
    const uint64_t n = fire_heap_len(src);
    if (fire_heap_len(dst) != n) fatal("map length mismatch");
    return map_ranges(dst, src, fn, NULL, n);
}

FireBuffer *fire_heap_map_in_place(FireBuffer *dst, MapFn fn) {
    const uint64_t n = fire_heap_len(dst);
    if (!n) return dst;
    if (!fn) fatal("invalid map callback");
    return map_ranges(dst, dst, fn, NULL, n);
}

// Joining every worker publishes their atomic updates to the caller.
FireBuffer *fire_heap_for(FireBuffer *shared, uint64_t n, ForFn each) {
    if (!each) fatal("invalid parFor worker");
    fire_heap_len(shared);
    return map_ranges(shared, shared, NULL, each, n);
}
