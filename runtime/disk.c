// Native word and byte storage. Both backends share the short-write loop.
// The memory backend models file and directory sync separately.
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
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include "heap.h"

enum { SLOTS = 256, WORD_BYTES = 8, LEAF_CAP = 256, BLOCK = 4096 };
enum { OK, FULL, INTERRUPTED, FAILURE, MISSING };
// Points 1..9 cut after 0..8 bytes. See docs/disk.md for recovery outcomes.
enum { FILE_SYNCED = 10, CLOSED, RENAME_LOST, RENAME_KEPT, DIR_SYNCED,
       NO_SPACE, FILE_ERROR, DIR_ERROR, NO_PROGRESS, BYTE_CUT = 1000 };

typedef struct { unsigned char bytes[WORD_BYTES]; } Word;
typedef struct { size_t length; unsigned char bytes[]; } Image;
typedef struct MemoryFile {
    char name[LEAF_CAP];
    Image *image; // NULL is absent, distinct from an empty image.
    struct MemoryFile *next;
} MemoryFile;
static Image *memory[SLOTS];
static MemoryFile *files;
static pthread_mutex_t files_lock = PTHREAD_MUTEX_INITIALIZER;
static _Atomic uint64_t next_fault;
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
    if (point > NO_PROGRESS && point < BYTE_CUT) disk_fatal("unknown fault point");
    if (point && getenv("FIRE_DISK_DIR")) disk_fatal("faults require memory storage");
    atomic_store(&next_fault, point);
    return 0;
}

static uint64_t take_fault(const char *path) {
    uint64_t point = atomic_exchange(&next_fault, 0);
    if (path && point) disk_fatal("armed fault requires memory storage");
    return point;
}

static uint64_t status(int err) {
    if (!err) return OK;
    return err == EINTR ? INTERRUPTED : FAILURE;
}

static uint64_t write_status(int err) {
    if (err == ENOSPC || err == EDQUOT) return FULL;
    return status(err);
}

static int open_directory(const char *path) {
    return open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
}

// Do not replace links or special files, even in the private store directory.
static int check_name(int dir, const char *name) {
    struct stat st;
    if (fstatat(dir, name, &st, AT_SYMLINK_NOFOLLOW)) return errno;
    return S_ISREG(st.st_mode) && st.st_nlink == 1 ? 0 : EINVAL;
}

// Always short-write in memory. Faults interrupt the actual byte loop.
static ssize_t append_bytes(int fd, Image *dirty, const unsigned char *src,
                            size_t at, size_t count, uint64_t point) {
    if (fd >= 0) return write(fd, src, count);
    if (point == NO_SPACE && at == 4) {
        errno = ENOSPC;
        return -1;
    }
    if (point == NO_PROGRESS) return 0;
    dirty->bytes[at] = src[0];
    return 1;
}

static int fill_file(int fd, Image *dirty, const uint64_t *bytes, size_t length, uint64_t point) {
    uint64_t cut = UINT64_MAX;
    if (point >= BYTE_CUT) cut = point - BYTE_CUT;
    else if (point && point <= 9) cut = point - 1 < length ? point - 1 : length;
    if (!cut) return EINTR;
    unsigned char block[BLOCK];
    for (size_t at = 0; at < length;) {
        size_t count = length - at;
        if (count > sizeof block) count = sizeof block;
        for (size_t i = 0; i < count; ++i) block[i] = (unsigned char)bytes[at + i];
        for (size_t sent = 0; sent < count;) {
            ssize_t n = append_bytes(fd, dirty, block + sent, at, count - sent, point);
            if (n < 0) return errno;
            if (!n) return EIO;
            sent += (size_t)n;
            at += (size_t)n;
            if (at == cut) return EINTR;
        }
    }
    if (point == NO_SPACE) return ENOSPC; // Even an empty temp can run out of space.
    if (point == FILE_ERROR || point == NO_PROGRESS) return EIO;
    if (fd >= 0 && fsync(fd)) return errno;
    return point == FILE_SYNCED ? EINTR : 0;
}

// The rename (or unlink, visible == NULL) is visible but not yet durable.
// Only one image survives reboot; release the other while still locked.
static int publish_memory(Image **durable, Image *visible, uint64_t point) {
    if (point == RENAME_LOST) {
        free(visible);
        return EINTR;
    }
    free(*durable);
    *durable = visible; // persisted early for RENAME_KEPT / DIR_ERROR, otherwise directory sync
    if (point == DIR_ERROR) return EIO;
    return point == RENAME_KEPT || point == DIR_SYNCED ? EINTR : 0;
}

static int replace_at(int dir, const char *name, const char *temp,
                      const uint64_t *bytes, size_t length) {
    // Cooperating writers cannot mistake a live temp for a crash remnant.
    if (flock(dir, LOCK_EX)) return errno;
    int err = check_name(dir, name);
    if (err && err != ENOENT) return err;
    err = check_name(dir, temp);
    if (err && err != ENOENT) return err;
    if (!err && unlinkat(dir, temp, 0)) return errno;
    int fd = openat(dir, temp, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (fd < 0) return errno;
    err = fill_file(fd, NULL, bytes, length, 0);
    if (close(fd) && !err) err = errno;
    if (!err && renameat(dir, temp, dir, name)) err = errno;
    if (err) {
        unlinkat(dir, temp, 0);
        return err;
    }
    return fsync(dir) ? errno : 0;
}

static int replace_file(const char *path, const char *name, const char *temp,
                        const uint64_t *bytes, size_t length) {
    int dir = open_directory(path);
    if (dir < 0) return errno;
    int err = replace_at(dir, name, temp, bytes, length);
    if (close(dir) && !err) err = errno;
    return err;
}

static int replace_memory(Image **durable, const uint64_t *bytes, size_t length, uint64_t point) {
    if (point >= BYTE_CUT && point - BYTE_CUT > length) return EINVAL;
    Image *dirty = malloc(sizeof(*dirty) + length);
    if (!dirty) return ENOMEM;
    dirty->length = length;
    int err = fill_file(-1, dirty, bytes, length, point);
    if (point == CLOSED) err = EINTR;
    if (err) {
        free(dirty);
        return err;
    }
    return publish_memory(durable, dirty, point);
}

uint64_t fire_disk_save(uint64_t slot, uint64_t value) {
    const char *path = getenv("FIRE_DISK_DIR");
    uint64_t point = take_fault(path);
    if (slot >= SLOTS) return FAILURE;
    uint64_t bytes[WORD_BYTES];
    for (unsigned i = 0; i < WORD_BYTES; ++i) bytes[i] = (value >> (8 * i)) & 255;
    fire_disk_lock(slot);
    int err;
    if (path) {
        char name[24], temp[24];
        snprintf(name, sizeof name, "fire-%u.word", (unsigned)slot);
        snprintf(temp, sizeof temp, ".fire-%u.tmp", (unsigned)slot);
        err = replace_file(path, name, temp, bytes, WORD_BYTES);
    } else {
        err = replace_memory(&memory[slot], bytes, WORD_BYTES, point);
    }
    fire_disk_unlock(slot);
    return write_status(err);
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
    Word word = {0};
    if (path) word = read_file(path, (unsigned)slot);
    else if (memory[slot]) memcpy(word.bytes, memory[slot]->bytes, WORD_BYTES);
    fire_disk_unlock(slot);
    uint64_t value = 0;
    for (unsigned i = 0; i < WORD_BYTES; ++i) value |= (uint64_t)word.bytes[i] << (8 * i);
    return value;
}

// One non-hidden ASCII component, also safe on case-insensitive volumes.
// Hidden temps and every fire-*.word spelling belong to the runtime.
static int leaf_name(const FireBuffer *name, char leaf[LEAF_CAP]) {
    if (!name || name->error || !name->length || name->length >= LEAF_CAP) return 0;
    char lower[LEAF_CAP];
    size_t length = (size_t)name->length;
    for (size_t i = 0; i < length; ++i) {
        uint64_t c = name->words[i];
        int upper = c >= 'A' && c <= 'Z';
        if (!upper && !(c >= 'a' && c <= 'z') && !(c >= '0' && c <= '9') &&
            c != '_' && c != '-' && !(i && c == '.')) return 0;
        leaf[i] = (char)c;
        lower[i] = (char)(upper ? c + ('a' - 'A') : c);
    }
    leaf[length] = '\0';
    return length < 10 || memcmp(lower, "fire-", 5) || memcmp(lower + length - 5, ".word", 5);
}

// Return a pointer to the list link so creation and deletion need no second lookup.
static MemoryFile **lock_name(const char *leaf) {
    if (pthread_mutex_lock(&files_lock)) disk_fatal("cannot lock files");
    MemoryFile **link = &files;
    while (*link && strcmp((*link)->name, leaf)) link = &(*link)->next;
    return link;
}

static void unlock_name(MemoryFile **link) {
    // A failed first write or a committed removal leaves no directory entry.
    if (*link && !(*link)->image) {
        MemoryFile *empty = *link;
        *link = empty->next;
        free(empty);
    }
    if (pthread_mutex_unlock(&files_lock)) disk_fatal("cannot unlock files");
}

#define MAX_LENGTH ((SIZE_MAX - sizeof(FireBuffer)) / sizeof(uint64_t))

uint64_t fire_disk_write(const FireBuffer *name, const FireBuffer *bytes) {
    const char *path = getenv("FIRE_DISK_DIR");
    uint64_t point = take_fault(path);
    char leaf[LEAF_CAP];
    if (!leaf_name(name, leaf) || !bytes || bytes->error || bytes->length > MAX_LENGTH) return FAILURE;
    size_t length = (size_t)bytes->length;
    for (size_t i = 0; i < length; ++i) if (bytes->words[i] > 255) return FAILURE;
    // One temp suffices: the exclusive directory lock covers reclaim through sync.
    if (path) return write_status(replace_file(path, leaf, ".fire-file.tmp", bytes->words, length));

    MemoryFile **link = lock_name(leaf);
    if (!*link) {
        *link = calloc(1, sizeof(**link));
        if (*link) strcpy((*link)->name, leaf);
    }
    int err = *link ? replace_memory(&(*link)->image, bytes->words, length, point) : ENOMEM;
    unlock_name(link);
    return write_status(err);
}

// The caller owns even an error result. Keep disk.c linkable without heap.c.
static FireBuffer *new_buffer(uint64_t length) {
    if (length > MAX_LENGTH) return NULL;
    FireBuffer *buf = calloc(1, sizeof(*buf) + (size_t)length * sizeof(uint64_t));
    if (buf) buf->length = length;
    return buf;
}

static FireBuffer *load_error(uint64_t code) {
    FireBuffer *buf = new_buffer(0);
    if (!buf) disk_fatal("cannot allocate error result");
    buf->error = code;
    return buf;
}

static int read_bytes(int fd, FireBuffer **result) {
    struct stat st;
    if (fstat(fd, &st)) return errno;
    if (!S_ISREG(st.st_mode) || st.st_nlink != 1 || st.st_size < 0) return EINVAL;
    FireBuffer *buf = new_buffer((uint64_t)st.st_size);
    if (!buf) return ENOMEM;
    *result = buf;
    unsigned char block[BLOCK];
    for (size_t at = 0; at < buf->length;) {
        size_t count = (size_t)buf->length - at;
        if (count > sizeof block) count = sizeof block;
        ssize_t n = read(fd, block, count);
        if (n < 0) return errno;
        if (!n) return EIO;
        for (size_t i = 0; i < (size_t)n; ++i) buf->words[at++] = block[i];
    }
    return 0;
}

FireBuffer *fire_disk_load(const FireBuffer *name) {
    char leaf[LEAF_CAP];
    if (!leaf_name(name, leaf)) return load_error(FAILURE);
    const char *path = getenv("FIRE_DISK_DIR");
    FireBuffer *buf = NULL;
    if (!path) {
        MemoryFile **link = lock_name(leaf);
        Image *image = *link ? (*link)->image : NULL;
        if (image) {
            buf = new_buffer(image->length);
            if (buf) for (size_t i = 0; i < image->length; ++i) buf->words[i] = image->bytes[i];
        }
        uint64_t code = image ? FAILURE : MISSING;
        unlock_name(link);
        return buf ? buf : load_error(code);
    }

    int dir = open_directory(path);
    if (dir < 0) return load_error(status(errno)); // Missing directory != missing file.
    int fd = -1;
    int err = flock(dir, LOCK_SH) ? errno : check_name(dir, leaf);
    if (!err) {
        fd = openat(dir, leaf, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
        err = fd < 0 ? errno : read_bytes(fd, &buf);
    }
    if (fd >= 0 && close(fd) && !err) err = errno;
    if (close(dir) && !err) err = errno;
    if (!err) return buf;
    free(buf);
    return load_error(err == ENOENT ? MISSING : status(err));
}

uint64_t fire_disk_remove(const FireBuffer *name) {
    const char *path = getenv("FIRE_DISK_DIR");
    uint64_t point = take_fault(path);
    char leaf[LEAF_CAP];
    if (!leaf_name(name, leaf)) return FAILURE;
    if (!path) {
        MemoryFile **link = lock_name(leaf);
        uint64_t code;
        if (!*link) code = MISSING;
        else if (point && point < RENAME_LOST) code = INTERRUPTED; // before unlink
        else if (point > DIR_SYNCED && point != DIR_ERROR) code = FAILURE;
        else code = status(publish_memory(&(*link)->image, NULL, point));
        unlock_name(link);
        return code;
    }

    int dir = open_directory(path);
    if (dir < 0) return status(errno);
    int err = flock(dir, LOCK_EX) ? errno : check_name(dir, leaf);
    if (!err && unlinkat(dir, leaf, 0)) err = errno;
    if (!err && fsync(dir)) err = errno;
    if (close(dir) && !err) err = errno;
    return err == ENOENT ? MISSING : status(err);
}
