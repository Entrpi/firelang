// Fire Code uses a fixed timeout protocol for Bash and its bundled tools.
// macOS 15 has no /usr/bin/timeout. Never resolve an executable via PATH.
#define _DARWIN_C_SOURCE
#include <errno.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

static volatile sig_atomic_t expired, grace;

static void expire(int sig) {
    (void)sig;
    // Only our private process group; the supervisor ignores TERM. If the
    // command ignores it too, the second alarm kills the entire group.
    if (expired) kill(0, SIGKILL);
    expired = 1;
    kill(0, SIGTERM);
    alarm(grace);
}

static int seconds(const char *arg) {
    char *end;
    long n = strtol(arg, &end, 10);
    if (*end || n < 1 || n > 60) _exit(125);
    return (int)n;
}

int main(int argc, char **argv) {
    sigset_t alarms;
    sigemptyset(&alarms);
    sigaddset(&alarms, SIGALRM);
    if (sigprocmask(SIG_UNBLOCK, &alarms, NULL)) return 125;
    // Single-process read-only tools stay in the ACP worker's cancellation
    // group. The alarm survives exec, with the default terminating action.
    if (argc >= 4 && !strcmp(argv[1], "--tool") && argv[3][0] == '/') {
        if (signal(SIGALRM, SIG_DFL) == SIG_ERR) return 125;
        alarm(seconds(argv[2]));
        execv(argv[3], argv + 3);
        return errno == ENOENT ? 127 : 126;
    }
    if (argc < 5 || strcmp(argv[1], "-k") || argv[4][0] != '/') return 125;
    grace = seconds(argv[2]);
    int limit = seconds(argv[3]);
    if (setpgid(0, 0)) return 125;
    struct sigaction sa = {.sa_handler = expire, .sa_flags = SA_RESTART};
    sigemptyset(&sa.sa_mask);
    if (sigaction(SIGALRM, &sa, NULL)) return 125;
    pid_t child = fork();
    if (child < 0) return 125;
    if (!child) {
        execv(argv[4], argv + 4);
        _exit(errno == ENOENT ? 127 : 126);
    }
    signal(SIGTERM, SIG_IGN);
    alarm(limit);
    int status;
    while (waitpid(child, &status, 0) < 0) if (errno != EINTR) return 125;
    alarm(0);
    if (expired) return 124;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}
