#!/usr/bin/env python3
"""Check how runtime/heap.c spreads maps over threads.

A C harness calls the real runtime. Every index must run exactly once, for
short, long, cheap, costly and uneven maps, alone, nested and from several
threads at once. On Linux it also checks the worker pool: cheap maps start no
thread, costly ones share a fixed set, idle workers block signals and a forked
child still finishes. ThreadSanitizer repeats the run where it is available.
Each planted fault must fail, which shows that these checks can.
"""
from __future__ import annotations

import os
import platform
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POOL = platform.system() == 'Linux'

HARNESS = r'''
#define _DEFAULT_SOURCE
#include "heap.h"
#include <pthread.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

FireBuffer *fire_heap_new(uint64_t);
uint64_t fire_heap_drop(FireBuffer *);
FireBuffer *fire_heap_map(FireBuffer *, const FireBuffer *, uint64_t (*)(uint64_t));
FireBuffer *fire_heap_map_in_place(FireBuffer *, uint64_t (*)(uint64_t));
FireBuffer *fire_heap_for(FireBuffer *, uint64_t, uint64_t (*)(uint64_t, FireBuffer *));
FireBuffer *fire_heap_for_range(FireBuffer *, uint64_t, void (*)(uint64_t, FireBuffer *, uint64_t));

// The pool sees this clock, which only callbacks advance. A busy machine then
// cannot change which maps look worth sharing.
static _Atomic uint64_t clock_ns;
static _Atomic int threads;
#ifdef COUNT_THREADS
int callback_clock(clockid_t id, struct timespec *t) {
    (void)id;
    const uint64_t ns = clock_ns;
    *t = (struct timespec){(time_t)(ns / 1000000000), (long)(ns % 1000000000)};
    return 0;
}
int counted_create(pthread_t *t, const pthread_attr_t *a, void *(*f)(void *), void *x) {
    ++threads;
    return pthread_create(t, a, f, x);
}
#endif

#define NEED(ok, ...) do { if (!(ok)) { printf(__VA_ARGS__); putchar('\n'); fflush(stdout); _exit(1); } } while (0)

static uint64_t work(uint64_t x, uint64_t rounds) {
    clock_ns += rounds;
    while (rounds--) x = (x ^ (x >> 13)) * 0x9E3779B97F4A7C15u + 1;
    return x;
}
static uint64_t cheap(uint64_t x) { return work(x, 1); }
static uint64_t costly(uint64_t x) { return work(x, 2000); }
static uint64_t mark(uint64_t i, FireBuffer *b) { ++clock_ns; return __atomic_fetch_add(&b->words[i], 1, __ATOMIC_SEQ_CST); }
static void marks(uint64_t i, FireBuffer *b, uint64_t end) { while (i < end) mark(i++, b); }
static uint64_t slowMark(uint64_t i, FireBuffer *b) { return work(i, 2000) ^ mark(i, b); }
static uint64_t lateMark(uint64_t i, FireBuffer *b) { return mark(i, b) ^ (i * 4 > b->length ? work(i, 4000) : 0); }

static void once(const char *what, FireBuffer *b, uint64_t n) {
    for (uint64_t i = 0; i < n; i++) NEED(b->words[i] == 1, "%s of %llu ran index %llu %llu times", what,
        (unsigned long long)n, (unsigned long long)i, (unsigned long long)b->words[i]);
    fire_heap_drop(b);
}
static void all_forms(uint64_t n) {
    FireBuffer *src = fire_heap_new(n), *dst = fire_heap_new(n);
    for (uint64_t i = 0; i < n; i++) src->words[i] = i;
    fire_heap_map(dst, src, cheap);
    fire_heap_map_in_place(dst, costly);
    for (uint64_t i = 0; i < n; i++) NEED(dst->words[i] == costly(cheap(i)), "map of %llu is wrong at %llu",
        (unsigned long long)n, (unsigned long long)i);
    fire_heap_drop(src); fire_heap_drop(dst);
    once("parFor", fire_heap_for(fire_heap_new(n), n, mark), n);
    once("range parFor", fire_heap_for_range(fire_heap_new(n), n, marks), n);
    once("costly parFor", fire_heap_for(fire_heap_new(n), n, slowMark), n);
    once("uneven parFor", fire_heap_for(fire_heap_new(n), n, lateMark), n);
}

static uint64_t nested(uint64_t i, FireBuffer *b) {
    if (i % 512 == 0) once("nested parFor", fire_heap_for(fire_heap_new(2048), 2048, slowMark), 2048);
    return mark(i, b);
}
static void *concurrent(void *seed) {
    const uint64_t k = (uint64_t)(uintptr_t)seed;
    for (uint64_t r = 0; r < ROUNDS; r++) all_forms(1024 + (k * 7919 + r * 104729) % 3000);
    return NULL;
}

static __thread int seen;
static _Atomic int workers;
static uint64_t here(uint64_t i, FireBuffer *b) {
    if (!seen) { seen = 1; ++workers; }
    return slowMark(i, b);
}

int main(void) {
    const long cpus = sysconf(_SC_NPROCESSORS_ONLN);
    const uint64_t sizes[] = {0, 1, 511, 1023, 1024, 1025, 4096, 5456, 5457, 20011};
#ifdef COUNT_THREADS
    // Usefulness first: a cheap map stays here, a costly one gets help.
    for (int i = 0; i < 1000; i++) once("cheap parFor", fire_heap_for(fire_heap_new(1024), 1024, mark), 1024);
    NEED(threads == 0, "1,000 cheap maps started %d threads", threads);
#endif
    if (cpus > 1) {
        for (int i = 0; i < 200 && workers < 2; i++) once("shared parFor", fire_heap_for(fire_heap_new(1024), 1024, here), 1024);
        NEED(workers > 1, "a costly map of 1,024 stayed on one thread");
    }
    for (size_t i = 0; i < sizeof sizes / sizeof *sizes; i++) all_forms(sizes[i]);
    once("outer parFor", fire_heap_for(fire_heap_new(8192), 8192, nested), 8192);
    pthread_t t[4];
    for (uintptr_t i = 0; i < 4; i++) NEED(!pthread_create(&t[i], NULL, concurrent, (void *)i), "no thread");
    for (int i = 0; i < 4; i++) pthread_join(t[i], NULL);
#ifdef COUNT_THREADS
    NEED(threads <= 7, "%d threads started, expected at most 7", threads);
    // A signal sent to the process must wait for a thread that accepts it.
    sigset_t one, pending;
    sigemptyset(&one); sigaddset(&one, SIGUSR1);
    pthread_sigmask(SIG_BLOCK, &one, NULL);
    kill(getpid(), SIGUSR1); usleep(20000);
    sigpending(&pending);
    NEED(sigismember(&pending, SIGUSR1) == 1, "an idle worker took a signal");
#ifndef SANITIZED
    // The child has no workers, only their count. It must still finish.
    const pid_t child = fork();
    if (!child) { alarm(8); all_forms(5456); fflush(stdout); _exit(0); }
    int status = 1;
    NEED(waitpid(child, &status, 0) == child && status == 0, "a map after fork failed (status %d)", status);
#endif
#endif
    puts("ok");
    return 0;
}
'''

# Text of runtime/heap.c, its broken replacement and what must notice.
FAULTS = [
    ('return before workers finish', 'while (pool.active) pthread_cond_wait', 'while (0) pthread_cond_wait'),
    ('drop the last block', 'pool.blocks = (n - 1) / pool.step + 1;', 'pool.blocks = (n - 1) / pool.step;'),
    ('run a block past its end', 'if (s.end - s.first > pool.step) s.end = s.first + pool.step;', 's.end = s.first + pool.step;'),
    ('admit two maps at once', '!pthread_mutex_trylock(&pool.busy)', '(pthread_mutex_trylock(&pool.busy), 1)'),
    ('start threads for every map', 'pool.threads >= want ||', 'pool.threads -= pool.threads,'),
    ('wake the pool for every map', 'if (spent >= SETTLED &&', 'if (spent + SETTLED >= SETTLED || '),
    ('never wake the pool', 'if (spent >= SETTLED &&', 'if (spent + 1 < 1 &&'),
    ('wait for a worker to join', 'add_threads(count - 1);',
     'add_threads(count - 1); pthread_mutex_lock(&pool.lock); '
     'while (pool.open && !pool.active) pthread_cond_wait(&pool.idle, &pool.lock); pthread_mutex_unlock(&pool.lock);'),
    ('let workers take signals', 'sigfillset(&all);', 'sigemptyset(&all);'),
]


def build_and_run(work: Path, name: str, source: str, sanitize: bool = False, limit: int = 60) -> tuple[int, str]:
    here = work / name
    here.mkdir()
    (here / 'heap.c').write_text(source)
    (here / 'heap.h').write_text((ROOT / 'runtime/heap.h').read_text())
    (here / 'main.c').write_text(HARNESS)
    cc = [os.environ.get('CC', 'cc'), '-O2', '-pthread', f'-DROUNDS={2 if sanitize else 8}']
    if sanitize:
        cc += ['-g', '-fsanitize=thread', '-DSANITIZED']
    count = ['-DCOUNT_THREADS'] if POOL else []
    swap = ['-Dpthread_create=counted_create', '-Dclock_gettime=callback_clock'] if POOL else []
    subprocess.run([*cc, *swap, '-c', str(here / 'heap.c'), '-o', str(here / 'heap.o')], check=True, capture_output=True)
    subprocess.run([*cc, *count, str(here / 'main.c'), str(here / 'heap.o'), '-o', str(here / 'run')], check=True, capture_output=True)
    command = [str(here / 'run')]
    if sanitize and POOL:
        command = ['setarch', '-R', *command]  # Older sanitizers reject some address layouts.
    try:
        r = subprocess.run(command, capture_output=True, text=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return 124, 'timed out'
    return r.returncode, (r.stdout + r.stderr).strip()


def main() -> int:
    source = (ROOT / 'runtime/heap.c').read_text()
    with tempfile.TemporaryDirectory(prefix='fire-map-pool-') as td:
        work = Path(td)
        for i in range(3):
            code, out = build_and_run(work, f'plain{i}', source)
            assert (code, out) == (0, 'ok'), f'exit {code}: {out}'
        note = 'ThreadSanitizer unavailable'
        try:
            code, out = build_and_run(work, 'tsan', source, sanitize=True)
            assert (code, out) == (0, 'ok'), f'ThreadSanitizer: exit {code}: {out[:4000]}'
            note = 'no data races'
        except (subprocess.CalledProcessError, FileNotFoundError):
            if os.environ.get('CI') and POOL:
                raise
        if not POOL:
            print(f'PASS: every map index runs once, {note} (the worker pool is Linux only)')
            return 0

        def plant(item):
            k, (name, old, new) = item
            assert source.count(old) == 1, f'{name}: the planted fault no longer applies'
            for i in range(5):
                code, out = build_and_run(work, f'fault{k}-{i}', source.replace(old, new), limit=12)
                if code:
                    return name, out.splitlines()[-1] if out else f'exit {code}'
            raise AssertionError(f'planted fault survived: {name}')

        with ThreadPoolExecutor(4) as pool:
            for name, how in pool.map(plant, enumerate(FAULTS)):
                print(f'  caught "{name}": {how[:110]}')
        print(f'PASS: every map index runs once, {note}, {len(FAULTS)} planted faults caught')
    return 0


if __name__ == '__main__':
    sys.exit(main())
