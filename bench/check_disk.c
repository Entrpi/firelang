// Standalone: cc -std=c11 -O2 -pthread runtime/disk.c bench/check_disk.c -o /tmp/check_disk
#define _DARWIN_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "../runtime/heap.h"

uint64_t fire_disk_write(const FireBuffer *name, const FireBuffer *bytes);
FireBuffer *fire_disk_load(const FireBuffer *name);
uint64_t fire_disk_remove(const FireBuffer *name);
uint64_t fire_disk_save(uint64_t slot, uint64_t value);
uint64_t fire_disk_read(uint64_t slot);
uint64_t fire_disk_lock(uint64_t slot);
uint64_t fire_disk_unlock(uint64_t slot);
uint64_t fire_disk_fault(uint64_t point);

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr, "%s:%d: %s failed\n", __FILE__, __LINE__, #test); \
    exit(EXIT_FAILURE); \
} } while (0)

static void expect_fatal(uint64_t (*operation)(uint64_t), uint64_t argument) {
    pid_t pid = fork();
    CHECK(pid >= 0);
    if (!pid) {
        if (!freopen("/dev/null", "w", stderr)) _Exit(2);
        operation(argument);
        _Exit(0);
    }
    int status;
    CHECK(waitpid(pid, &status, 0) == pid);
    CHECK(WIFEXITED(status) && WEXITSTATUS(status) == EXIT_FAILURE);
}

static void check_memory(void) {
    CHECK(fire_disk_read(0) == 0);
    CHECK(fire_disk_fault(5) == 0 && fire_disk_save(0, UINT64_MAX) == 2);
    CHECK(fire_disk_read(0) == 0);
    CHECK(fire_disk_fault(1) == 0 && fire_disk_fault(0) == 0);
    CHECK(fire_disk_save(255, 37) == 0);
    CHECK(fire_disk_fault(15) == 0 && fire_disk_save(256, 1) == 3);
    CHECK(fire_disk_save(0, 10) == 0 && fire_disk_save(UINT64_MAX, 0) == 3);
    expect_fatal(fire_disk_read, 256);
    expect_fatal(fire_disk_lock, UINT64_MAX);
    expect_fatal(fire_disk_unlock, 256);
    expect_fatal(fire_disk_unlock, 0);
    expect_fatal(fire_disk_fault, 19);

    struct timespec start, end;
    CHECK(clock_gettime(CLOCK_MONOTONIC, &start) == 0);
    for (unsigned trial = 0; trial < 1000; ++trial) {
        unsigned slot = trial % 255;
        uint64_t old = UINT64_C(0x9e3779b97f4a7c15) * trial;
        uint64_t next = ~old; // Every byte differs, so a torn word cannot match.
        CHECK(fire_disk_save(slot, old) == 0);
        for (unsigned point = 1; point <= 18; ++point) {
            CHECK(fire_disk_fault(point) == 0);
            CHECK(fire_disk_read(slot) == old);
            uint64_t code = fire_disk_save(slot, next);
            CHECK(code == (point <= 14 ? 2 : point == 15 ? 1 : 3));
            int committed = point == 13 || point == 14 || point == 17;
            CHECK(fire_disk_read(slot) == (committed ? next : old));
            CHECK(fire_disk_read(255) == 37);
            CHECK(fire_disk_save(slot, old) == 0); // one-shot, including I/O errors
        }
    }
    CHECK(clock_gettime(CLOCK_MONOTONIC, &end) == 0);
    printf("14000 crash cuts + 4000 I/O errors: %.2f ms\n",
           (end.tv_sec - start.tv_sec) * 1000.0 + (end.tv_nsec - start.tv_nsec) / 1e6);
}

static FireBuffer *pattern(size_t length, unsigned seed) {
    FireBuffer *buf = calloc(1, sizeof(*buf) + length * sizeof(uint64_t));
    CHECK(buf);
    buf->length = length;
    for (size_t i = 0; i < length; ++i) buf->words[i] = (seed + i) & 255;
    return buf;
}

static FireBuffer *file_name(const char *s) {
    FireBuffer *name = pattern(strlen(s), 0);
    for (size_t i = 0; i < name->length; ++i) name->words[i] = (unsigned char)s[i];
    return name;
}

static void expect_load(const FireBuffer *name, const FireBuffer *expected, uint64_t error) {
    FireBuffer *got = fire_disk_load(name);
    CHECK(got && got->error == error && got->length == (expected ? expected->length : 0));
    if (expected) CHECK(!memcmp(got->words, expected->words, got->length * sizeof(uint64_t)));
    free(got);
}

static void expect_rejected(const FireBuffer *name) {
    FireBuffer *empty = pattern(0, 0);
    expect_load(name, NULL, 3);
    CHECK(fire_disk_write(name, empty) == 3);
    CHECK(fire_disk_remove(name) == 3);
    free(empty);
}

// The same namespace, ownership and binary round trips on both backends.
static void check_named(void) {
    const char *invalid[] = {"", ".", "..", ".hidden", ".fire-file.tmp", ".fire-1.tmp",
                             "/a", "a/b", "a\\b", "../a", "a b", "a\n", "a\xff",
                             "fire-255.word", "FiRe-0.WoRd"};
    for (size_t i = 0; i < sizeof invalid / sizeof *invalid; ++i) {
        FireBuffer *bad = file_name(invalid[i]);
        expect_rejected(bad);
        free(bad);
    }
    FireBuffer *bad = file_name("bad");
    bad->words[1] = 0;
    expect_rejected(bad);
    bad->words[1] = 256 + 'a';
    expect_rejected(bad);
    free(bad);
    FireBuffer *long_name = pattern(256, 0);
    for (size_t i = 0; i < 256; ++i) long_name->words[i] = 'x';
    expect_rejected(long_name);
    long_name->length = 255;

    FireBuffer *name = file_name("Log_1-2.bin");
    FireBuffer *empty = pattern(0, 0), *bytes = pattern(8193, 255);
    expect_load(name, NULL, 4);
    CHECK(fire_disk_remove(name) == 4);
    CHECK(fire_disk_write(name, empty) == 0 && fire_disk_write(long_name, bytes) == 0);
    expect_load(name, empty, 0);
    expect_load(long_name, bytes, 0);
    bytes->words[8192] = 256;
    CHECK(fire_disk_write(name, bytes) == 3);
    bytes->length = UINT64_MAX;
    CHECK(fire_disk_write(name, bytes) == 3);
    bytes->length = 8193;
    expect_load(name, empty, 0);
    bytes->words[8192] = 255;
    expect_load(long_name, bytes, 0);
    FireBuffer *snapshot = fire_disk_load(long_name);
    CHECK(fire_disk_write(long_name, empty) == 0);
    CHECK(snapshot && !snapshot->error && snapshot->length == bytes->length);
    CHECK(!memcmp(snapshot->words, bytes->words, bytes->length * sizeof(uint64_t)));
    free(snapshot);
    CHECK(fire_disk_remove(name) == 0 && fire_disk_remove(name) == 4);
    expect_load(name, NULL, 4);
    expect_load(long_name, empty, 0);
    CHECK(fire_disk_remove(long_name) == 0);
    free(long_name);
    free(name);
    free(bytes);
    free(empty);
}

static void check_named_crashes(void) {
    FireBuffer *name = file_name("journal");
    FireBuffer *old = pattern(19, 91), *next = pattern(4097, 0);
    CHECK(fire_disk_fault(1009) == 0 && fire_disk_write(name, next) == 2);
    expect_load(name, NULL, 4); // interrupted creation, not a zero-length file
    CHECK(fire_disk_write(name, old) == 0);
    for (size_t at = 0; at <= next->length; ++at) {
        CHECK(fire_disk_fault(1000 + at) == 0);
        expect_load(name, old, 0); // loads do not consume the fault
        CHECK(fire_disk_write(name, next) == 2);
        expect_load(name, old, 0);
    }
    CHECK(fire_disk_fault(1001 + next->length) == 0 && fire_disk_write(name, next) == 3);
    CHECK(fire_disk_fault(UINT64_MAX) == 0 && fire_disk_write(name, next) == 3);
    expect_load(name, old, 0);
    for (unsigned point = 1; point <= 18; ++point) {
        int committed = point == 13 || point == 14 || point == 17;
        CHECK(fire_disk_fault(point) == 0);
        CHECK(fire_disk_write(name, next) == (point <= 14 ? 2 : point == 15 ? 1 : 3));
        expect_load(name, committed ? next : old, 0);
        CHECK(fire_disk_write(name, old) == 0);
        CHECK(fire_disk_fault(point) == 0);
        CHECK(fire_disk_remove(name) == (point <= 14 ? 2 : 3));
        expect_load(name, committed ? NULL : old, committed ? 4 : 0);
        CHECK(fire_disk_write(name, old) == 0);
    }
    next->length = 0;
    CHECK(fire_disk_fault(1000) == 0 && fire_disk_write(name, next) == 2);
    expect_load(name, old, 0);
    CHECK(fire_disk_remove(name) == 0);
    free(name);
    free(old);
    free(next);
    puts("disk: 4098 byte offsets + named file publication and removal faults passed");
}

// Force a real pre-rename failure, including cleanup of the open temp.
static void check_file_limit(int dir) {
    struct rlimit saved;
    CHECK(getrlimit(RLIMIT_FSIZE, &saved) == 0);
    struct rlimit limit = saved;
    limit.rlim_cur = 4;
    CHECK(setrlimit(RLIMIT_FSIZE, &limit) == 0);
    uint64_t code = fire_disk_save(255, 99);
    CHECK(setrlimit(RLIMIT_FSIZE, &saved) == 0);
    CHECK(code == 3);
    CHECK(faccessat(dir, ".fire-255.tmp", F_OK, 0) < 0 && errno == ENOENT);
    CHECK(fire_disk_read(255) == 42);
}

// Exercise every real short-write boundary and every abandoned temp prefix.
// No fault injection is enabled on the persistent backend.
static void check_named_files(int dir) {
    const char *temp = ".fire-file.tmp", *leaf = "journal";
    FireBuffer *name = file_name(leaf), *old = pattern(11, 72), *next = pattern(33, 248);
    unsigned char bytes[33];
    for (size_t i = 0; i < sizeof bytes; ++i) bytes[i] = (unsigned char)next->words[i];
    CHECK(fire_disk_write(name, old) == 0);
    struct rlimit saved;
    CHECK(getrlimit(RLIMIT_FSIZE, &saved) == 0);
    for (size_t at = 0; at <= sizeof bytes; ++at) {
        if (at < sizeof bytes) {
            struct rlimit limit = saved;
            limit.rlim_cur = at;
            CHECK(setrlimit(RLIMIT_FSIZE, &limit) == 0);
            uint64_t code = fire_disk_write(name, next);
            CHECK(setrlimit(RLIMIT_FSIZE, &saved) == 0);
            CHECK(code == 3);
            expect_load(name, old, 0);
        }
        int fd = openat(dir, temp, O_CREAT | O_EXCL | O_WRONLY, 0600);
        CHECK(fd >= 0 && write(fd, bytes, at) == (ssize_t)at && close(fd) == 0);
        expect_load(name, old, 0);
        CHECK(fire_disk_write(name, old) == 0);
        CHECK(faccessat(dir, temp, F_OK, 0) < 0 && errno == ENOENT);
    }
    CHECK(fire_disk_write(name, next) == 0);
    int fd = openat(dir, leaf, O_RDONLY);
    unsigned char raw[sizeof bytes + 1];
    CHECK(fd >= 0 && read(fd, raw, sizeof raw) == (ssize_t)sizeof bytes && close(fd) == 0);
    CHECK(!memcmp(raw, bytes, sizeof bytes));

    CHECK(symlinkat(leaf, dir, temp) == 0);
    CHECK(fire_disk_write(name, old) == 3);
    CHECK(unlinkat(dir, temp, 0) == 0);
    CHECK(linkat(dir, "fire-255.word", dir, temp, 0) == 0);
    CHECK(fire_disk_write(name, old) == 3);
    CHECK(unlinkat(dir, temp, 0) == 0);
    expect_load(name, next, 0);
    CHECK(fire_disk_remove(name) == 0);
    CHECK(symlinkat("fire-255.word", dir, leaf) == 0);
    expect_rejected(name);
    CHECK(unlinkat(dir, leaf, 0) == 0);
    CHECK(linkat(dir, "fire-255.word", dir, leaf, 0) == 0);
    expect_rejected(name);
    CHECK(unlinkat(dir, leaf, 0) == 0);
    CHECK(mkfifoat(dir, leaf, 0600) == 0);
    expect_rejected(name);
    CHECK(unlinkat(dir, leaf, 0) == 0);
    CHECK(fire_disk_read(255) == 42);
    free(next);
    free(old);
    free(name);
}

static int open_fds(void) {
    int count = 0;
    for (int fd = 0; fd < 64; ++fd) count += fcntl(fd, F_GETFD) >= 0;
    return count;
}

static void check_files(void) {
    char path[] = "/tmp/fire-disk-XXXXXX";
    CHECK(mkdtemp(path) && setenv("FIRE_DISK_DIR", path, 1) == 0);
    expect_fatal(fire_disk_fault, 1);
    expect_fatal(fire_disk_fault, 1000);
    int dir = open(path, O_RDONLY | O_DIRECTORY);
    CHECK(dir >= 0);
    int before = open_fds();
    CHECK(fire_disk_read(255) == 0);
    CHECK(fire_disk_save(255, 42) == 0);
    void (*previous)(int) = signal(SIGXFSZ, SIG_IGN);
    CHECK(previous != SIG_ERR);
    check_file_limit(dir);
    check_named();
    check_named_files(dir);
    CHECK(signal(SIGXFSZ, previous) != SIG_ERR);

    // A crashed writer left a partial temp. Readers ignore it; the next save reclaims it.
    const char *temp = ".fire-255.tmp", *name = "fire-255.word";
    int fd = openat(dir, temp, O_CREAT | O_EXCL | O_WRONLY, 0600);
    CHECK(fd >= 0 && write(fd, "bad", 3) == 3 && close(fd) == 0);
    CHECK(fire_disk_read(255) == 42);
    uint64_t word = UINT64_C(0x8877665544332211);
    CHECK(fire_disk_save(255, word) == 0 && fire_disk_read(255) == word);
    unsigned char bytes[9];
    fd = openat(dir, name, O_RDONLY);
    CHECK(fd >= 0 && read(fd, bytes, sizeof bytes) == 8 && close(fd) == 0);
    CHECK(!memcmp(bytes, "\x11\x22\x33\x44\x55\x66\x77\x88", 8));
    CHECK(symlinkat(name, dir, temp) == 0);
    CHECK(fire_disk_save(255, 77) == 3 && fire_disk_read(255) == word);
    CHECK(unlinkat(dir, temp, 0) == 0);
    CHECK(symlinkat(name, dir, "fire-0.word") == 0);
    CHECK(fire_disk_save(0, 77) == 3);
    expect_fatal(fire_disk_read, 0);
    CHECK(unlinkat(dir, "fire-0.word", 0) == 0);
    fd = openat(dir, name, O_WRONLY | O_TRUNC);
    CHECK(fd >= 0 && close(fd) == 0);
    expect_fatal(fire_disk_read, 255);
    CHECK(unlinkat(dir, name, 0) == 0);
    CHECK(open_fds() == before);
    CHECK(close(dir) == 0 && rmdir(path) == 0); // no remaining temp or metadata files
    CHECK(fire_disk_save(255, 78) == 3);
    FireBuffer *missing_dir = file_name("journal");
    expect_rejected(missing_dir);
    free(missing_dir);
    expect_fatal(fire_disk_read, 255);
    CHECK(unsetenv("FIRE_DISK_DIR") == 0 && fire_disk_read(255) == 37);
}

enum { THREADS = 4, INCREMENTS = 2000 };
static void *increment(void *unused) {
    (void)unused;
    for (unsigned i = 0; i < INCREMENTS; ++i) {
        CHECK(fire_disk_lock(0) == 0 && fire_disk_lock(0) == 0);
        uint64_t old = fire_disk_read(0);
        CHECK(fire_disk_unlock(0) == 0);
        sched_yield(); // the outer scope must still protect this update
        CHECK(fire_disk_save(0, old + 1) == 0 && fire_disk_unlock(0) == 0);
    }
    return NULL;
}

int main(void) {
    CHECK(unsetenv("FIRE_DISK_DIR") == 0);
    check_memory();
    check_named();
    check_named_crashes();
    check_files();
    pthread_t threads[THREADS];
    CHECK(fire_disk_save(0, 0) == 0);
    for (int i = 0; i < THREADS; ++i) CHECK(!pthread_create(&threads[i], NULL, increment, NULL));
    for (int i = 0; i < THREADS; ++i) CHECK(!pthread_join(threads[i], NULL));
    CHECK(fire_disk_read(0) == THREADS * INCREMENTS);
    puts("disk: recovery, real files, cleanup and recursive slot locks passed");
    return 0;
}
