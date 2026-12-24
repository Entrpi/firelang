// A checked owner and its read-only views share one pointer. Fire controls
// their lifetimes; the runtime checks allocation sizes, indices and map shapes.
#define _GNU_SOURCE
#include "heap.h"
#include <stdio.h>
#include <stdlib.h>
#ifdef _WIN32
#include <windows.h>
#else
#include <unistd.h>
#include <pthread.h>
#include <stdatomic.h>
#ifdef __linux__
#include <limits.h>
#include <linux/futex.h>
#include <sys/syscall.h>
#endif
#ifdef __APPLE__
#include <dispatch/dispatch.h>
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
#endif

// Checked workers may recurse, so give them the main thread's usual stack. Only
// touched pages cost memory. A wide guard also stops C frames above one page.
enum { STACK_BYTES = 8 * 1024 * 1024, GUARD_BYTES = 64 * 1024 };

#ifdef _WIN32
typedef HANDLE Thread;
static DWORD WINAPI worker(LPVOID arg) {
    map_slice(arg);
    return 0;
}
static int start(Thread *thread, Slice *slice) {
    *thread = CreateThread(NULL, STACK_BYTES, worker, slice, STACK_SIZE_PARAM_IS_A_RESERVATION, NULL);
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
    if (pthread_attr_init(&attr)) return 0;
    const int failed = pthread_attr_setstacksize(&attr, STACK_BYTES) ||
                       pthread_attr_setguardsize(&attr, GUARD_BYTES) ||
                       pthread_create(thread, &attr, worker, slice);
    pthread_attr_destroy(&attr);
    return !failed;
}
static void join(Thread thread) {
    if (pthread_join(thread, NULL)) fatal("worker join failed");
}
#endif

// Split job over count threads including the caller. Each worker reads and writes
// only its own indices, so a pure callback can safely map a buffer in place.
static void run_threads(const Slice *job, uint64_t count) {
    typedef struct { Thread thread; Slice slice; } Lane;
    Lane *lanes = count > 1 ? calloc((size_t)count - 1, sizeof(*lanes)) : NULL;
    uint64_t started = 0;
    Slice rest = *job;
    while (lanes && started + 1 < count) {
        Slice *slice = &lanes[started].slice;
        *slice = rest;
        slice->end = rest.first + (rest.end - rest.first) / (count - started);
        if (!start(&lanes[started].thread, slice)) break;
        rest.first = slice->end;
        ++started;
    }
    // If a launch fails, the caller covers the entire unclaimed suffix.
    map_slice(&rest);
    while (started) join(lanes[--started].thread);
    free(lanes);
}

static FireBuffer *map_ranges(FireBuffer *dst, const FireBuffer *src, MapFn fn, ForFn each, RangeFn range, uint64_t n) {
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
#endif
    run_threads(&(Slice){dst, src, fn, each, range, 0, n}, count);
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

// Exactly min(threads, n) lanes, at most 1024, on ordinary threads: these workers
// may block or wait for each other, which a shared dispatch pool does not allow.
FireBuffer *fire_heap_for_threads(FireBuffer *shared, uint64_t n, uint64_t threads, ForFn each) {
    if (!each) fatal("invalid parFor worker");
    fire_heap_len(shared);
    if (threads > n) threads = n;
    if (threads > 1024) threads = 1024;
    run_threads(&(Slice){shared, shared, NULL, each, NULL, 0, n}, threads);
    return shared;
}

// Let an idle worker sleep until a shared word changes. A sleeper registers before it
// reads the word, so a waker that sees no sleeper changed the word early enough for
// every later one to notice, and each sleeper reads its own word again after a wake.
#ifdef __linux__
// Words that differ in the last bits of their index have a futex and a count of their own.
typedef struct { uint32_t turn, count; uint64_t apart[15]; } Idle;
static Idle idle_words[64];
static Idle *idle_at(uint64_t i) { return &idle_words[i % 64]; }
static uint64_t idle_until(Idle *idle, const uint64_t *word, uint64_t old) {
    for (;;) {
        const uint32_t turn = __atomic_load_n(&idle->turn, __ATOMIC_SEQ_CST);
        const uint64_t now = __atomic_load_n(word, __ATOMIC_SEQ_CST);
        if (now != old) return now;
        syscall(SYS_futex, &idle->turn, FUTEX_WAIT_PRIVATE, turn, NULL, NULL, 0);
    }
}
static void idle_notify(Idle *idle) {
    __atomic_add_fetch(&idle->turn, 1, __ATOMIC_SEQ_CST);
    syscall(SYS_futex, &idle->turn, FUTEX_WAKE_PRIVATE, INT_MAX, NULL, NULL, 0);
}
#else
// The same with a lock and a condition instead of the futex.
#ifdef _WIN32
typedef struct { _Alignas(128) uint32_t count; SRWLOCK lock; CONDITION_VARIABLE wake; } Idle;
#define IDLE {0, SRWLOCK_INIT, CONDITION_VARIABLE_INIT}
static void idle_enter(Idle *idle) { AcquireSRWLockExclusive(&idle->lock); }
static void idle_leave(Idle *idle) { ReleaseSRWLockExclusive(&idle->lock); }
static void idle_sleep(Idle *idle) { SleepConditionVariableSRW(&idle->wake, &idle->lock, INFINITE, 0); }
static void idle_wake_all(Idle *idle) { WakeAllConditionVariable(&idle->wake); }
#else
typedef struct { _Alignas(128) uint32_t count; pthread_mutex_t lock; pthread_cond_t wake; } Idle;
#define IDLE {0, PTHREAD_MUTEX_INITIALIZER, PTHREAD_COND_INITIALIZER}
static void idle_enter(Idle *idle) { pthread_mutex_lock(&idle->lock); }
static void idle_leave(Idle *idle) { pthread_mutex_unlock(&idle->lock); }
static void idle_sleep(Idle *idle) { pthread_cond_wait(&idle->wake, &idle->lock); }
static void idle_wake_all(Idle *idle) { pthread_cond_broadcast(&idle->wake); }
#endif
#define IDLE4 IDLE, IDLE, IDLE, IDLE
#define IDLE16 IDLE4, IDLE4, IDLE4, IDLE4
static Idle idle_words[64] = {IDLE16, IDLE16, IDLE16, IDLE16};
static Idle *idle_at(uint64_t i) { return &idle_words[i % 64]; }
static uint64_t idle_until(Idle *idle, const uint64_t *word, uint64_t old) {
    uint64_t now;
    idle_enter(idle);
    while ((now = __atomic_load_n(word, __ATOMIC_SEQ_CST)) == old) idle_sleep(idle);
    idle_leave(idle);
    return now;
}
// Whoever has the lock after this one sees the change, and whoever had it before sleeps by now.
static void idle_notify(Idle *idle) {
    idle_enter(idle);
    idle_leave(idle);
    idle_wake_all(idle);
}
#endif

uint64_t fire_heap_wait(FireBuffer *shared, uint64_t i, uint64_t old) {
    if (i >= fire_heap_len(shared)) fatal("index out of bounds");
    Idle *idle = idle_at(i);
    __atomic_add_fetch(&idle->count, 1, __ATOMIC_SEQ_CST);
    const uint64_t now = idle_until(idle, &shared->words[i], old);
    __atomic_sub_fetch(&idle->count, 1, __ATOMIC_SEQ_CST);
    return now;
}

// The caller changed the word first.
uint64_t fire_heap_wake(FireBuffer *shared, uint64_t i) {
    if (i >= fire_heap_len(shared)) fatal("index out of bounds");
    Idle *idle = idle_at(i);
    if (__atomic_load_n(&idle->count, __ATOMIC_SEQ_CST)) idle_notify(idle);
    return 0;
}
