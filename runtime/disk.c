// Native word storage. The memory backend models file and directory sync
// separately; both backends use the same write/close/replace protocol.
#define _DARWIN_C_SOURCE
#define _DEFAULT_SOURCE
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

enum { SLOTS = 256, WORD_BYTES = 8 };
enum { OK, FULL, INTERRUPTED, FAILURE };
// Points 1..9 cut after 0..8 bytes. See docs/disk.md for recovery outcomes.
enum { FILE_SYNCED = 10, CLOSED, RENAME_LOST, RENAME_KEPT, DIR_SYNCED,
       NO_SPACE, FILE_ERROR, DIR_ERROR, NO_PROGRESS };

typedef struct { unsigned char bytes[WORD_BYTES]; } Word;
typedef struct { Word visible, durable; } MemorySlot;
static MemorySlot memory[SLOTS];
static atomic_uint next_fault;
static pthread_once_t locks_once = PTHREAD_ONCE_INIT;
static pthread_mutex_t locks[SLOTS];

static _Noreturn void disk_fatal(const char *reason) {
    fprintf(stderr, "Fire disk: %s\n", reason);
    _Exit(EXIT_FAILURE);
}

static void init_locks(void) {
    pthread_mutexattr_t attr;
    if (pthread_mutexattr_init(&attr) || pthread_mutexattr_settype(&attr, PTHREAD_MUTEX_RECURSIVE))
        disk_fatal("cannot configure locks");
    for (unsigned i = 0; i < SLOTS; ++i)
        if (pthread_mutex_init(&locks[i], &attr)) disk_fatal("cannot initialize lock");
    if (pthread_mutexattr_destroy(&attr)) disk_fatal("cannot release lock attributes");
}

static pthread_mutex_t *slot_lock(uint64_t slot) {
    if (slot >= SLOTS) disk_fatal("slot out of bounds");
    if (pthread_once(&locks_once, init_locks)) disk_fatal("cannot initialize locks");
    return &locks[slot];
}

uint64_t fire_disk_lock(uint64_t slot) {
    if (pthread_mutex_lock(slot_lock(slot))) disk_fatal("cannot lock slot");
    return 0;
}

uint64_t fire_disk_unlock(uint64_t slot) {
    if (pthread_mutex_unlock(slot_lock(slot))) disk_fatal("cannot unlock slot");
    return 0;
}

uint64_t fire_disk_fault(uint64_t point) {
    if (point > NO_PROGRESS) disk_fatal("unknown fault point");
    if (point && getenv("FIRE_DISK_DIR")) disk_fatal("faults require memory storage");
    atomic_store(&next_fault, (unsigned)point);
    return 0;
}

static int open_directory(const char *path) {
    return open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
}

// Do not replace links or special files, even in the private store directory.
static int check_name(int dir, const char *name, int stale) {
    struct stat st;
    if (fstatat(dir, name, &st, AT_SYMLINK_NOFOLLOW)) return errno == ENOENT ? 0 : errno;
    if (!S_ISREG(st.st_mode) || st.st_nlink != 1) return EINVAL;
    if (stale && unlinkat(dir, name, 0)) return errno;
    return 0;
}

// Always short-write in memory, even without a fault. A fault interrupts the
// actual byte loop, not a switch between two precomputed result words.
static ssize_t append_bytes(int fd, Word *dirty, const Word *source, size_t at, unsigned point) {
    if (fd >= 0) return write(fd, source->bytes + at, WORD_BYTES - at);
    if (point == NO_SPACE && at == 4) {
        errno = ENOSPC;
        return -1;
    }
    if (point == NO_PROGRESS) return 0;
    dirty->bytes[at] = source->bytes[at];
    return 1;
}

static int fill_file(int fd, Word source, Word *synced, unsigned point) {
    Word dirty = {0};
    if (point == 1) return EINTR;
    for (size_t at = 0; at < WORD_BYTES;) {
        ssize_t n = append_bytes(fd, &dirty, &source, at, point);
        if (n < 0) return errno;
        if (!n) return EIO;
        at += (size_t)n;
        if (point == 1 + at) return EINTR;
    }
    if (fd >= 0) {
        if (fsync(fd)) return errno;
    } else {
        if (point == FILE_ERROR) return EIO;
        *synced = dirty;
    }
    return point == FILE_SYNCED ? EINTR : 0;
}

static int replace_word(int dir, unsigned slot, Word source, unsigned point) {
    int fd = -1;
    char name[24], temp[24];
    if (dir >= 0) {
        // Cooperating writers cannot mistake a live temp for a crash remnant.
        if (flock(dir, LOCK_EX)) return errno;
        snprintf(name, sizeof name, "fire-%u.word", slot);
        snprintf(temp, sizeof temp, ".fire-%u.tmp", slot);
        int err = check_name(dir, name, 0);
        if (!err) err = check_name(dir, temp, 1);
        if (err) return err;
        fd = openat(dir, temp, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
        if (fd < 0) return errno;
    }

    Word synced = {0};
    int err = fill_file(fd, source, &synced, point);
    if (fd >= 0 && close(fd) && !err) err = errno;
    if (point == CLOSED) err = EINTR;
    if (!err && dir >= 0 && renameat(dir, temp, dir, name)) err = errno;
    if (err) {
        if (dir >= 0) unlinkat(dir, temp, 0);
        return err;
    }

    MemorySlot *m = &memory[slot];
    if (dir < 0) {
        m->visible = synced; // rename
        // Either namespace can survive before the directory sync completes.
        if (point == RENAME_KEPT || point == DIR_ERROR) m->durable = m->visible;
    }
    if (point == RENAME_LOST || point == RENAME_KEPT) return EINTR;
    if (dir >= 0) {
        if (fsync(dir)) return errno;
    } else {
        if (point == DIR_ERROR) return EIO;
        m->durable = m->visible;
    }
    return point == DIR_SYNCED ? EINTR : 0;
}

uint64_t fire_disk_save(uint64_t slot, uint64_t value) {
    unsigned point = atomic_exchange(&next_fault, 0);
    const char *path = getenv("FIRE_DISK_DIR");
    if (path && point) disk_fatal("armed fault requires memory storage");
    if (slot >= SLOTS) return FAILURE;
    Word word;
    for (unsigned i = 0; i < WORD_BYTES; ++i) word.bytes[i] = (unsigned char)(value >> (8 * i));

    fire_disk_lock(slot);
    int dir = path ? open_directory(path) : -1;
    int err = path && dir < 0 ? errno : replace_word(dir, (unsigned)slot, word, point);
    if (dir >= 0 && close(dir) && !err) err = errno;
    if (!path && err == EINTR) memory[slot].visible = memory[slot].durable; // reboot
    fire_disk_unlock(slot);
    if (!err) return OK;
    if (err == ENOSPC || err == EDQUOT) return FULL;
    return err == EINTR ? INTERRUPTED : FAILURE;
}

static Word read_file(const char *path, unsigned slot) {
    int dir = open_directory(path);
    if (dir < 0) disk_fatal("cannot open storage directory");
    char name[24];
    snprintf(name, sizeof name, "fire-%u.word", slot);
    int fd = openat(dir, name, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    int missing = fd < 0 && errno == ENOENT;
    if (close(dir)) disk_fatal("cannot close storage directory");
    if (missing) return (Word){0};
    struct stat st;
    if (fd < 0 || fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_nlink > 1 || st.st_size != WORD_BYTES)
        disk_fatal("cannot open a valid word");
    Word word;
    for (size_t at = 0; at < WORD_BYTES;) {
        ssize_t n = read(fd, word.bytes + at, WORD_BYTES - at);
        if (n <= 0) disk_fatal("cannot read word");
        at += (size_t)n;
    }
    if (close(fd)) disk_fatal("cannot close word");
    return word;
}

uint64_t fire_disk_read(uint64_t slot) {
    fire_disk_lock(slot);
    const char *path = getenv("FIRE_DISK_DIR");
    Word word = path ? read_file(path, (unsigned)slot) : memory[slot].visible;
    fire_disk_unlock(slot);
    uint64_t value = 0;
    for (unsigned i = 0; i < WORD_BYTES; ++i) value |= (uint64_t)word.bytes[i] << (8 * i);
    return value;
}
