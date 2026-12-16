// Darwin ABI boundary for libcurl's variadic options and write callback.
// Fire owns request policy and decoding. Keep only the multi connection cache
// between calls. One foreground request OR a batch of independent advisers.
#include <curl/curl.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

enum { MAX_BATCH = 8, MAX_BODY = 1048576 };
struct transfer {
    char *body;
    const char *version, *error;
    uint64_t sse, status;
    CURL *easy;
    int complete;
    size_t used, cursor, pending;
};
static CURLM *pool;
static struct curl_slist *headers, *pin;
static struct transfer jobs[MAX_BATCH];
static int running, started, buffered;

static size_t receive(char *data, size_t size, size_t count, void *ctx) {
    struct transfer *t = ctx;
    size_t n = size * count; // libcurl always supplies size = 1
    if (n > MAX_BODY - t->used || memchr(data, 0, n)) {
        t->error = "model response exceeded 1 MiB or contained NUL";
        return 0;
    }
    memcpy(t->body + t->used, data, n);
    t->used += n;
    t->body[t->used] = 0;
    return n;
}

uint64_t fire_http_end(void) {
    for (int i = 0; i < MAX_BATCH; i++) {
        if (jobs[i].easy) {
            curl_multi_remove_handle(pool, jobs[i].easy);
            curl_easy_cleanup(jobs[i].easy);
        }
        free(jobs[i].body);
    }
    memset(jobs, 0, sizeof jobs);
    curl_slist_free_all(headers);
    curl_slist_free_all(pin);
    headers = pin = NULL;
    running = started = buffered = 0;
    return 0;
}

uint64_t fire_http_reset(void) {
    fire_http_end();
    if (pool) curl_multi_cleanup(pool);
    pool = NULL;
    return 0;
}

#define SET(option, value) if (curl_easy_setopt(easy, option, value) != CURLE_OK) goto fail
uint64_t fire_http_start(const char *url, const char *http, const char **fields,
                         const char **bodies, uint64_t n) {
    if (!n || n > MAX_BATCH || jobs[0].easy) return 0;
    if (!pool) {
        pool = curl_multi_init();
        if (!pool || curl_multi_setopt(pool, CURLMOPT_PIPELINING, CURLPIPE_MULTIPLEX)) goto fail;
    }
    int tls = !strncmp(url, "https://", 8);
    long version = !strcmp(http, "1.1") ? CURL_HTTP_VERSION_1_1 : tls ? CURL_HTTP_VERSION_2TLS :
                   !strcmp(http, "2") ? CURL_HTTP_VERSION_2_PRIOR_KNOWLEDGE : CURL_HTTP_VERSION_1_1;
    if (!strncmp(url, "http://localhost", 16) && !(pin = curl_slist_append(NULL, "::127.0.0.1:"))) goto fail;
    for (; *fields; fields++) {
        struct curl_slist *next = curl_slist_append(headers, *fields);
        if (!next) goto fail;
        headers = next;
    }
    for (size_t i = 0; i < n; i++) {
        struct transfer *t = &jobs[i];
        CURL *easy = t->easy = curl_easy_init();
        if (!easy || !(t->body = calloc(MAX_BODY + 1, 1))) goto fail;
        SET(CURLOPT_PROTOCOLS_STR, tls ? "https" : "http");
        SET(CURLOPT_DISALLOW_USERNAME_IN_URL, 1L);
        SET(CURLOPT_PROXY, "");
        SET(CURLOPT_CONNECT_TO, pin);
        SET(CURLOPT_PATH_AS_IS, 1L);
        SET(CURLOPT_URL, url);
        SET(CURLOPT_HTTP_VERSION, version);
        SET(CURLOPT_PIPEWAIT, 1L);
        SET(CURLOPT_TIMEOUT, 120L);
        SET(CURLOPT_NOSIGNAL, 1L);
        SET(CURLOPT_HTTPHEADER, headers);
        SET(CURLOPT_POSTFIELDS, bodies[i]);
        SET(CURLOPT_WRITEFUNCTION, receive);
        SET(CURLOPT_WRITEDATA, t);
        SET(CURLOPT_PRIVATE, t);
        if (curl_multi_add_handle(pool, easy) != CURLM_OK) goto fail;
    }
    return 1;
fail:
    fire_http_reset();
    return 0;
}

// Join data: fields in-place, never writing past the consumed input. Do not
// deliver an unterminated event, even if the socket closed successfully.
static char *frame(struct transfer *t) {
    while (t->cursor < t->used) {
        char *p = t->body + t->cursor;
        char *end = memchr(p, '\n', t->used - t->cursor);
        if (!end) break;
        t->cursor = end - t->body + 1;
        if (end > p && end[-1] == '\r') end--;
        if (end == p && t->pending) {
            t->body[t->pending - 1] = 0;
            t->pending = 0;
            return t->body;
        }
        if (end - p >= 5 && !memcmp(p, "data:", 5)) {
            p += 5;
            if (p < end && *p == ' ') p++;
            memmove(t->body + t->pending, p, end - p);
            t->pending += end - p;
            t->body[t->pending++] = '\n';
        } else if (end - p >= 6 && !memcmp(p, "event:", 6)) {
            p += 6;
            while (p < end && *p == ' ') p++;
            if (end - p == 5 && !memcmp(p, "error", 5)) {
                t->error = "provider stream error";
                return NULL;
            }
        }
    }
    if (t->complete && (t->pending || t->cursor != t->used)) t->error = "truncated event stream";
    return NULL;
}

// Advisers may require SSE even for one remaining worker. Drain each
// completed response separately; never interleave their event streams.
uint64_t fire_http_buffer_batch(void) {
    buffered = 1;
    return 0;
}

char *fire_http_frame(uint64_t i) {
    if (!buffered || i >= MAX_BATCH || !jobs[i].complete || jobs[i].error) return NULL;
    return frame(&jobs[i]);
}

static int event_stream(struct transfer *t, long status) {
    if (status < 200 || status >= 300) return 0;
    char *mime = NULL;
    curl_easy_getinfo(t->easy, CURLINFO_CONTENT_TYPE, &mime);
    if (mime) return !strncasecmp(mime, "text/event-stream", 17);
    // ChatGPT may omit Content-Type. Only recognize an actual SSE prefix;
    // the normal decoder still requires a completed event and clean EOF.
    return !strncmp(t->body, "event:", 6) || !strncmp(t->body, "data:", 5);
}

// Drain the batch, yielding complete SSE data records to Fire as they arrive.
char *fire_http_next(void) {
    struct transfer *first = &jobs[0];
    for (;;) {
        if (!buffered && first->sse && !first->error) {
            char *event = frame(first);
            if (event) return event;
        }
        if (started && !running) return NULL;
        if ((started && curl_multi_poll(pool, NULL, 0, 1000, NULL)) || curl_multi_perform(pool, &running)) {
            fire_http_reset();
            return NULL;
        }
        started = 1;
        if (!buffered && first->used && !first->sse) {
            long status = 0;
            curl_easy_getinfo(first->easy, CURLINFO_RESPONSE_CODE, &status);
            first->sse = event_stream(first, status);
        }
        int left, completed = 0;
        CURLMsg *msg;
        while ((msg = curl_multi_info_read(pool, &left))) {
            if (msg->msg != CURLMSG_DONE) continue;
            struct transfer *t = NULL;
            long status = 0, version = 0;
            curl_easy_getinfo(msg->easy_handle, CURLINFO_PRIVATE, &t);
            curl_easy_getinfo(msg->easy_handle, CURLINFO_RESPONSE_CODE, &status);
            curl_easy_getinfo(msg->easy_handle, CURLINFO_HTTP_VERSION, &version);
            if (buffered) t->sse = event_stream(t, status);
            t->status = status;
            t->complete = completed = 1;
            t->version = version == CURL_HTTP_VERSION_2_0 ? "2" : version == CURL_HTTP_VERSION_1_1 ? "1.1" :
                         version == CURL_HTTP_VERSION_1_0 ? "1.0" : NULL;
            if (t->error) continue;
            if (msg->data.result == CURLE_OPERATION_TIMEDOUT) t->error = "model request timed out";
            else if (msg->data.result || !t->version) t->error = "HTTP transport failed";
            else if (status < 200 || status >= 300) t->error = "model endpoint did not return HTTP 2xx";
        }
        // Wake the batch collector to checkpoint finished advisers before the rest drain.
        if (completed && running && jobs[1].easy) return "";
    }
}

// First five words borrowed until fire_http_end: body, version, error, SSE, status.
const struct transfer *fire_http_result(uint64_t i) {
    return i < MAX_BATCH && jobs[i].complete ? &jobs[i] : NULL;
}
