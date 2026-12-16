// Read-only ChatGPT sign-in. Never pass the credentials to a child, put them
// in the transcript or attach them to a caller-specified URL. Codex owns
// its file and refresh token; re-read on each request to pick up rotation.
#define __STDC_WANT_LIB_EXT1__ 1
#include <cJSON.h>
#include <fcntl.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

extern uint64_t fire_http_start(const char *, const char *, const char **, const char **, uint64_t);

static cJSON *login(void) {
    const char *dir = getenv("CODEX_HOME");
    int custom = dir && *dir;
    if (!custom) dir = getenv("HOME");
    if (!dir || dir[0] != '/') return NULL;
    char path[PATH_MAX];
    int n = snprintf(path, sizeof path, "%s/%sauth.json", dir, custom ? "" : ".codex/");
    if (n < 0 || (size_t)n >= sizeof path) return NULL;
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0) return NULL;
    struct stat st;
    cJSON *doc = NULL;
    if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_uid == geteuid() &&
        !(st.st_mode & 077) && st.st_size > 0 && st.st_size <= 65536) {
        size_t len = (size_t)st.st_size;
        char *bytes = calloc(len + 1, 1);
        if (bytes) {
            if (read(fd, bytes, len) == st.st_size && !memchr(bytes, 0, len))
                doc = cJSON_ParseWithOpts(bytes, NULL, 1);
            memset_s(bytes, len, 0, len);
            free(bytes);
        }
    }
    close(fd);
    return doc;
}

static const char *string(cJSON *obj, const char *name) {
    return cJSON_GetStringValue(cJSON_GetObjectItemCaseSensitive(obj, name));
}

extern uint64_t fire_ws_open(const char *, const char *, const char *, const char *);

// Both transports copy headers in memory. A null HTTP option selects WS;
// neither transport permits a caller-supplied ChatGPT endpoint.
uint64_t fire_chatgpt_start(const char *http, const char **bodies, uint64_t n, const char *key) {
    cJSON *doc = login();
    cJSON *tokens = cJSON_GetObjectItemCaseSensitive(doc, "tokens");
    const char *token = string(tokens, "access_token");
    const char *account = string(tokens, "account_id");
    const char *mode = string(doc, "auth_mode");
    const char safe[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._";
    char bearer[16384], id[256];
    uint64_t result = 0;
    if ((!mode || !strcmp(mode, "chatgpt")) && token && *token && account && *account &&
        strlen(token) < sizeof bearer - 32 && strlen(account) < sizeof id - 32 &&
        !token[strspn(token, safe)] && !account[strspn(account, safe)]) {
        snprintf(bearer, sizeof bearer, "Authorization: Bearer %s", token);
        snprintf(id, sizeof id, "ChatGPT-Account-Id: %s", account);
        // ChatGPT replaces the JSON cache key with a fresh UUID on every
        // request unless session-id is present. An empty override opts out.
        char session[sizeof "session-id: " + 64];
        if (key) snprintf(session, sizeof session, "session-id: %s", key);
        const char *headers[] = {"Content-Type: application/json", "Accept: text/event-stream",
                                 "originator: fire_code", bearer, id, key ? session : NULL, NULL};
        const char *endpoint = "https://chatgpt.com/backend-api/codex/responses";
        result = http ? fire_http_start(endpoint, http, headers, bodies, n)
                      : fire_ws_open(endpoint, token, account, key);
        memset_s(bearer, sizeof bearer, 0, sizeof bearer);
        if (http && !result) result = 2;
    }
    cJSON_Delete(doc);
    return result;
}
