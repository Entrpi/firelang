// Both entry points dispatch through the kit's firec, without changing cwd.
#include <err.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    // dyld may return a symlink. Never look up the driver via argv[0] or PATH.
    char path[PATH_MAX], resolved[PATH_MAX];
    uint32_t size = sizeof path;
    if (_NSGetExecutablePath(path, &size) != 0) errx(1, "executable path too long");
    if (!realpath(path, resolved)) err(1, "%s", path);
    *strrchr(resolved, '/') = '\0';
    if (snprintf(path, sizeof path, "%s/firec", resolved) >= PATH_MAX)
        errx(1, "driver path too long");

    char **args = calloc((size_t)argc + 2, sizeof *args);
    if (!args) err(1, "calloc");
    int n = 0;
    args[n++] = path;
    if (FIRE_CODE) args[n++] = "code";
    else if (argc == 1) args[n++] = "--help"; // Bare firec would start the agent.
    for (int i = 1; i < argc; i++) args[n++] = argv[i];
    execv(path, args);
    err(1, "%s", path);
}
