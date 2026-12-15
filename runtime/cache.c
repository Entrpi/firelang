// Darwin filesystem and digest helpers for CodeGraff-compatible project keys.
#define _DARWIN_C_SOURCE
#include <CommonCrypto/CommonDigest.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <uuid/uuid.h>

// Git metadata paths can be relative to the directory containing the file.
static int git_pointer(const char *dir, const char *name, const char *prefix, char *out) {
    char file[PATH_MAX], line[PATH_MAX + 16];
    int n = snprintf(file, sizeof file, "%s/%s", dir, name);
    if (n < 0 || (size_t)n >= sizeof file) return 0;
    int fd = open(file, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return 0;
    struct stat st;
    ssize_t size = fstat(fd, &st) == 0 && S_ISREG(st.st_mode) ? read(fd, line, sizeof line) : -1;
    close(fd);
    if (size <= 0 || (size_t)size >= sizeof line || size != st.st_size) return 0;
    while (size && (line[size - 1] == '\n' || line[size - 1] == '\r')) --size;
    line[size] = 0;
    if (strcspn(line, "\r\n") != (size_t)size || strncmp(line, prefix, strlen(prefix))) return 0;
    const char *path = line + strlen(prefix);
    if (!*path) return 0;
    if (*path == '/') return realpath(path, out) != NULL;
    n = snprintf(file, sizeof file, "%s/%s", dir, path);
    return n >= 0 && (size_t)n < sizeof file && realpath(file, out) != NULL;
}

// A .git file alone can be a submodule or a stale pointer. Only share the
// primary checkout's key for .git/worktrees/<id> with a matching backlink.
static void primary_checkout(char *root, const char *marker) {
    char admin[PATH_MAX], common[PATH_MAX], back[PATH_MAX];
    if (!git_pointer(root, ".git", "gitdir: ", admin)) return;
    char *id = strrchr(admin, '/');
    const char suffix[] = "/.git/worktrees";
    if (!id || (size_t)(id - admin) < sizeof suffix - 1 ||
        strncmp(id - (sizeof suffix - 1), suffix, sizeof suffix - 1)) return;
    if (!git_pointer(admin, "commondir", "", common) ||
        !git_pointer(admin, "gitdir", "", back) || strcmp(back, marker)) return;
    id[-10] = 0; // strip /worktrees/<id>
    if (strcmp(admin, common)) return;
    char *git = strrchr(common, '/');
    if (git != common) {
        *git = 0;
        strcpy(root, common);
    }
}

static const char *project_root(char *root) {
    char marker[PATH_MAX];
    struct stat st;
    if (!realpath(".", root)) return "graff-scratch";
    while (root[1]) {
        int n = snprintf(marker, sizeof marker, "%s/.git", root);
        if (n >= 0 && (size_t)n < sizeof marker && lstat(marker, &st) == 0) {
            if (S_ISREG(st.st_mode)) primary_checkout(root, marker);
            return root;
        }
        char *slash = strrchr(root, '/');
        if (slash == root) break;
        *slash = 0;
    }
    return "graff-scratch";
}

// Requests are encoded serially. The returned strings live for the process;
// neither the canonical path nor any credentials go into the request key.
const char *fire_prompt_cache_key(uint64_t adviser) {
    static uuid_string_t key;
    static char children[4][48];
    if (!key[0]) {
        char root[PATH_MAX], material[PATH_MAX + sizeof "graff-kimi-project-cache-v1"];
        unsigned char digest[CC_SHA256_DIGEST_LENGTH];
        int n = snprintf(material, sizeof material, "graff-kimi-project-cache-v1%s", project_root(root));
        CC_SHA256(material, (CC_LONG)n, digest);
        digest[6] = (digest[6] & 0x0f) | 0x50;
        digest[8] = (digest[8] & 0x3f) | 0x80;
        uuid_unparse_lower(digest, key);
        for (unsigned i = 0; i < 4; i++)
            snprintf(children[i], sizeof children[i], "%s-child-%u", key, i);
    }
    return adviser ? children[(adviser - 1) % 4] : key;
}
