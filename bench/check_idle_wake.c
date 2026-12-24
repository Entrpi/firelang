// Lost wake-ups of runtime/heap.c's fire_heap_wait and fire_heap_wake: check_idle_wake THREADS ROUNDS SEED
//   part 1: all threads sleep on one word. The last to arrive in a round changes the word and wakes the others.
//   part 2: the threads play ping-pong in pairs, each pair on a word of its own, 64 words apart.
// Random delays come before every change, and inside heap.c before every atomic load and addition and every system
// call or sleep. A lost wake leaves a thread asleep for good: exit 3 if nothing moved for ten seconds.
// With -U__linux__ it is the way of macOS, a lock and a condition, that is run on Linux.
#define _GNU_SOURCE
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

enum { APART = 64, ONE = 5, HERE = 6, PAIRS = 7, MOST = 64 };
static uint64_t threads, rounds, seed, moved;

static void delay(void) {
    static _Thread_local uint64_t s;
    if (!s) s = (seed * 0x9e3779b97f4a7c15u ^ (uint64_t)(uintptr_t)&s) | 1;
    s ^= s << 13; s ^= s >> 7; s ^= s << 17;
    const uint64_t how = s % 512, much = s >> 32;
    if (how == 0) usleep((unsigned)(much % 60));
    else if (how < 8) sched_yield();
    else if (how < 128) for (volatile uint64_t i = much % 400; i; i = i - 1) {}
}

#define __atomic_load_n(p, order) (delay(), __atomic_load_n(p, order))
#define __atomic_add_fetch(p, n, order) (delay(), __atomic_add_fetch(p, n, order))
#define syscall(...) (delay(), syscall(__VA_ARGS__))
#define pthread_cond_wait(wake, lock) (delay(), pthread_cond_wait(wake, lock))
#include "../runtime/heap.c"
#undef __atomic_load_n
#undef __atomic_add_fetch

static FireBuffer *shared;

static uint64_t change(uint64_t i) {
    delay();
    const uint64_t now = __atomic_add_fetch(&shared->words[i], 1, __ATOMIC_SEQ_CST);
    fire_heap_wake(shared, i);
    __atomic_add_fetch(&moved, 1, __ATOMIC_RELAXED);
    return now;
}

static void *crowd(void *arg) {
    (void)arg;
    for (uint64_t round = 0; round < rounds;) {
        if (__atomic_add_fetch(&shared->words[HERE], 1, __ATOMIC_SEQ_CST) % threads == 0) round = change(ONE);
        else round = fire_heap_wait(shared, ONE, round);
    }
    return NULL;
}

static void *pair(void *arg) {
    const uint64_t me = (uint64_t)(uintptr_t)arg, word = PAIRS + me / 2 * APART;
    for (uint64_t now = 0; now < rounds;) now = now % 2 == me % 2 ? change(word) : fire_heap_wait(shared, word, now);
    return NULL;
}

static void *watch(void *arg) {
    (void)arg;
    for (uint64_t last = UINT64_MAX;;) {
        const uint64_t now = __atomic_load_n(&moved, __ATOMIC_RELAXED);
        if (now == last) { printf("stuck after %llu changes\n", (unsigned long long)now); fflush(stdout); _exit(3); }
        last = now; sleep(10);
    }
}

static void run(void *(*life)(void *)) {
    pthread_t all[MOST];
    for (uint64_t i = 0; i < threads; ++i) if (pthread_create(&all[i], NULL, life, (void *)(uintptr_t)i)) exit(2);
    for (uint64_t i = 0; i < threads; ++i) pthread_join(all[i], NULL);
}

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    threads = strtoull(argv[1], NULL, 10); rounds = strtoull(argv[2], NULL, 10); seed = strtoull(argv[3], NULL, 10);
    if (threads < 2 || threads > MOST || threads % 2) return 2;
    shared = fire_heap_new(PAIRS + MOST / 2 * APART);
    pthread_t watcher;
    if (pthread_create(&watcher, NULL, watch, NULL)) return 2;
    run(crowd);
    run(pair);
    printf("%llu changes\n", (unsigned long long)moved);
    return moved == rounds + threads / 2 * rounds ? 0 : 1;
}
