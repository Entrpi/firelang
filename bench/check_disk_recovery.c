// Compare the checked Fire oracle with process death inside the real POSIX
// writer. Interpose only in this test translation unit, never in a user build.
#define _DARWIN_C_SOURCE
#define _DEFAULT_SOURCE
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

typedef struct { uint64_t value, ok; } Checked;
extern Checked fire_recover(uint64_t old, uint64_t next, uint64_t point);

static unsigned cut, bytes_written;
static int temp_fd = -1;

static void interrupt_at(unsigned step) {
    if (step == cut) _exit(70 + (int)step);
}

static ssize_t observed_write(int fd, const void *bytes, size_t n) {
    if (!cut) return write(fd, bytes, n);
    interrupt_at(1);
    temp_fd = fd;
    // Force every prefix length through the production short-write loop.
    ssize_t done = write(fd, bytes, n ? 1 : 0);
    if (done == 1) interrupt_at(1 + ++bytes_written);
    return done;
}

static int observed_fsync(int fd) {
    int status = fsync(fd);
    if (cut && !status) interrupt_at(fd == temp_fd ? 10 : 14);
    return status;
}

static int observed_rename(int from, const char *tmp, int to, const char *name) {
    if (cut) {
        if (temp_fd < 0 || fcntl(temp_fd, F_GETFD) != -1 || errno != EBADF) _exit(3);
        interrupt_at(11);
    }
    int status = renameat(from, tmp, to, name);
    if (cut && !status) interrupt_at(13);
    return status;
}

#define write observed_write
#define fsync observed_fsync
#define renameat observed_rename
#include "../runtime/disk.c"
#undef renameat
#undef fsync
#undef write

int main(void) {
    char root[] = "/tmp/fire-replay.XXXXXX";
    if (!mkdtemp(root) || chdir(root) || setenv("FIRE_DISK_DIR", ".", 1)) return 1;
    for (unsigned point = 1; point <= 14; ++point) {
        if (point == 12) continue;
        uint64_t old = UINT64_C(0x1122334455667700) + point, next = ~old;
        Checked expected = fire_recover(old, next, point);
        if (!expected.ok || fire_disk_save(0, old)) return 1;
        pid_t pid = fork();
        if (pid < 0) return 1;
        if (!pid) {
            cut = point;
            fire_disk_save(0, next);
            _exit(2); // A missing cut is never a passing recovery test.
        }
        int status;
        if (waitpid(pid, &status, 0) != pid || !WIFEXITED(status) ||
            WEXITSTATUS(status) != 70 + (int)point || fire_disk_read(0) != expected.value ||
            fire_disk_save(0, next) || fire_disk_read(0) != next) {
            fprintf(stderr, "disk recovery failed at cut %u\n", point);
            return 1;
        }
    }
    if (unlink("fire-0.word") || chdir("/") || rmdir(root)) return 1;
    puts("13 POSIX process exits matched the checked Fire recovery model; retries succeeded");
    return 0;
}
