"""Reuse the answers of Z3 from one compilation in later ones.

Every compilation of a program proves it again, although most proof obligations
do not depend on the target or on the code generator. `Replay` records an answer
together with a 128-bit hash of all the text that it depends on: the query and
the permanent definitions that the query uses, directly or through others. A
later compilation gets a recorded answer only for the same text. Every other
query goes to the real solver. No obligation is dropped or assumed.

Interposing needs LD_PRELOAD, so on macOS every compilation runs its own proofs.
"""
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile

SHIM = r'''
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The compiler sends "definitions (push 1) one obligation (pop 1)". The definitions
   stay until a (reset); nothing else in the solver outlives its query. */
typedef const char *Eval(void *, const char *);
typedef struct { uint64_t a, b; } Hash;
typedef struct { Hash hash; const char *answer; } Known;
/* One definition. A plain (define-fun NAME ...) has a name, and matters to a query only
   if the query uses it, directly or not. Any other form always matters. */
typedef struct { char *name; size_t name_size, *uses, use_count; Hash hash; int used; } Form;
enum { UNUSED, USED, ALWAYS };

static Eval *real;
static FILE *out;
static Known *known;
static size_t known_mask;
static Form *forms;
static size_t count, room;
static size_t *names, names_mask;      /* open addressing, 1 + index into forms */
static char *late; static size_t late_size;  /* definitions that Z3 has not seen */
static int off;                        /* a query looked different: use only Z3 */

static void *need(void *p) { if (!p) abort(); return p; }
static void add_bytes(Hash *h, const void *bytes, size_t n) {
    const unsigned char *s = bytes;
    for (size_t i = 0; i < n; i++) {
        h->a = (h->a ^ s[i]) * 0x100000001b3ull;
        h->b = (h->b + s[i] + 1) * 0x9e3779b97f4a7c15ull;
        h->b ^= h->b >> 29;
    }
}
static size_t *find_name(const char *s, size_t n) {
    Hash h = {0xcbf29ce484222325ull, 0};
    add_bytes(&h, s, n);
    size_t i = (h.a ^ h.a >> 32) & names_mask;
    for (; names[i]; i = (i + 1) & names_mask) {
        Form *f = &forms[names[i] - 1];
        if (f->name_size == n && !memcmp(f->name, s, n)) break;
    }
    return &names[i];
}
/* Moves *s behind the next name with a definition and returns 1 + its index, or 0 at the end. */
static size_t next_use(const char **s, const char *end) {
    while (count && (*s += strspn(*s, " ()\n")) < end) {
        size_t n = strcspn(*s, " ()\n"), i = *find_name(*s, n);
        *s += n;
        if (i) return i;
    }
    return 0;
}
static void mark(size_t i, int how) {
    if (forms[i].used >= how) return;
    forms[i].used = how;
    for (size_t k = 0; k < forms[i].use_count; k++) mark(forms[i].uses[k], how);
}
static void add_form(const char *s, const char *end) {
    static const char plain[] = "(define-fun ";
    Form f = {0};
    if (count == room) {
        forms = need(realloc(forms, (room = room ? 2 * room : 1024) * sizeof *forms));
        free(names);
        names = need(calloc(4 * room, sizeof *names));
        names_mask = 4 * room - 1;
        for (size_t i = 0; i < count; i++) if (forms[i].name) *find_name(forms[i].name, forms[i].name_size) = i + 1;
    }
    add_bytes(&f.hash, s, (size_t)(end - s));
    const char *at = s;
    for (size_t i; (i = next_use(&at, end));) {
        f.uses = need(realloc(f.uses, (f.use_count + 1) * sizeof *f.uses));
        f.uses[f.use_count++] = i - 1;
    }
    if (!strncmp(s, plain, sizeof plain - 1)) {
        s += sizeof plain - 1;
        f.name_size = strcspn(s, " ()\n");
        f.name = memcpy(need(malloc(f.name_size + 1)), s, f.name_size);
    }
    forms[count++] = f;
    if (f.name) *find_name(f.name, f.name_size) = count;
    else mark(count - 1, ALWAYS);
}
static void start(void) {
    real = (Eval *)need(dlsym(RTLD_NEXT, "Z3_eval_smtlib2_string"));
    out = need(fopen(getenv("FIRE_Z3_ANSWERS"), "a+b"));
    if (fseek(out, 0, SEEK_END)) abort();
    size_t size = (size_t)ftell(out), records = 0, step = sizeof(Hash);
    rewind(out);
    char *data = need(malloc(size + 1)), *end = data + size;
    if (fread(data, 1, size, out) != size) abort();
    for (char *p = data; p < end; p += step + strlen(p + step) + 1) records++;
    for (known_mask = 1024; known_mask < 4 * records; known_mask *= 2) {}
    known = need(calloc(known_mask--, sizeof *known));
    for (char *p = data; p < end; p += step + strlen(p + step) + 1) {
        Known k = {{0, 0}, p + step};
        memcpy(&k.hash, p, step);
        size_t i = k.hash.a & known_mask;
        while (known[i].answer) i = (i + 1) & known_mask;
        known[i] = k;
    }
}
/* Keeps the definitions and hashes what the obligation depends on. */
static int understand(const char *query, Hash *h) {
    const char *body = strstr(query, "(push 1)");
    size_t n = strlen(query);
    if (!body || strstr(body + 1, "(push") || n < 7 || strstr(body, "(pop") != query + n - 7 || strpbrk(query, "\"|;")) return 0;
    for (const char *s = query; (s += strspn(s, " \n")) < body;) {
        const char *from = s;
        int depth = 0;
        do depth += (*s == '(') - (*s == ')'); while (++s < body && depth > 0);
        if (depth || *from != '(') return 0;
        if (s - from == 7 && !memcmp(from, "(reset)", 7)) {
            for (; count; count--) { free(forms[count - 1].name); free(forms[count - 1].uses); }
            if (names) memset(names, 0, (names_mask + 1) * sizeof *names);
        }
        add_form(from, s);
    }
    for (size_t i = 0; i < count; i++) if (forms[i].used == USED) forms[i].used = UNUSED;
    const char *at = body;
    for (size_t i; (i = next_use(&at, query + n));) mark(i - 1, USED);
    *h = (Hash){0x243f6a8885a308d3ull, 0x13198a2e03707344ull};
    for (size_t i = 0; i < count; i++) if (forms[i].used) add_bytes(h, &forms[i].hash, sizeof(Hash));
    add_bytes(h, body, n - (size_t)(body - query));
    return 1;
}

const char *Z3_eval_smtlib2_string(void *context, const char *query) {
    Hash h;
    if (!real) start();
    int clear = !off && understand(query, &h);
    off = !clear;
    if (clear)
        for (size_t i = h.a & known_mask; known[i].answer; i = (i + 1) & known_mask)
            if (known[i].hash.a == h.a && known[i].hash.b == h.b) {
                size_t n = (size_t)(strstr(query, "(push 1)") - query);
                late = need(realloc(late, late_size + n + 1));
                memcpy(late + late_size, query, n);
                late[late_size += n] = 0;
                return known[i].answer;
            }
    if (late_size) { late_size = 0; real(context, late); }
    const char *answer = real(context, query);
    if (clear && !strstr(answer, "unknown") && !strstr(answer, "error")) {  /* whole records only */
        fwrite(&h, sizeof h, 1, out);
        fwrite(answer, 1, strlen(answer) + 1, out);
        fflush(out);
    }
    return answer;
}
'''


class Replay:
    def __init__(self, scratch):
        self.scratch = Path(scratch)
        self.shim = None
        if platform.system() == 'Linux':
            source, self.shim = self.scratch / 'z3_replay.c', self.scratch / 'z3_replay.so'
            source.write_text(SHIM)
            subprocess.run(['cc', '-O2', '-Wall', '-shared', '-fPIC', source, '-o', self.shim, '-ldl'], check=True)

    def compile(self, compiler, flags, source, key, timeout=900):
        """Compile Fire text. Runs with the same key share the answers of the runs that ended before them."""
        env, log, own = dict(os.environ), self.scratch / f'{key}.proofs', None
        if self.shim:
            # Several threads may use one key. Each adds to its own copy, and a finished
            # copy replaces the shared file whole.
            handle, own = tempfile.mkstemp(prefix=key, suffix='.partial', dir=self.scratch)
            with os.fdopen(handle, 'wb') as out:
                out.write(log.read_bytes() if log.exists() else b'')
            env.update(LD_PRELOAD=str(self.shim), FIRE_Z3_ANSWERS=own)
        for _ in range(4):
            run = subprocess.run([str(compiler), *flags], input=source, capture_output=True, env=env, timeout=timeout)
            # Two failures say nothing about the program. On a busy machine a proof can run
            # into its time limit; the next run goes on from the answers so far. And Z3 4.15
            # now and then trips over its own assertion when a time limit interrupts it.
            if run.returncode == 0 or not re.search(b'ASSERTION VIOLATION|proof solver inconclusive', run.stdout + run.stderr):
                break
        if own and run.returncode == 0:
            os.replace(own, log)
        elif own:
            os.unlink(own)
        return run
