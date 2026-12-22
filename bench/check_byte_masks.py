#!/usr/bin/env python3
"""Byte scans and byte masks against byte-by-byte C.

One C driver holds the reference and calls the same Fire kernels compiled as
  native       --lib            (x64 SSE2 or ARM64 NEON)
  reference    --lib-reference  (no vector loops)
  system       --system and --system-scalar (rtByte scans; that dialect has no slices)
  linux-arm64  --lib, run by qemu when the host has it
Slices end right before a guard page or start right after one, take every
length 0..300 and every alignment 0..63, and the bytes around them are hits, so
a read outside the slice faults or changes the answer.

--mutations also builds compilers with one guard broken each and requires that
the driver fails on them.
"""
from pathlib import Path
import argparse
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIREC = ROOT / '.fire-build/firec'

# name -> (kind in the driver, source). Kinds share one argument list there.
KERNELS = {
    'find': ('S1', '''
partial def scan(b: Bytes, i: u64, stop: u64, c: u64) : u64 :=
  if i >= stop || i >= byteLen(b) then stop else
  if byteGet(b, i) = c then i else scan(b, i + 1, stop, c)
partial def main(b: Bytes, i: u64, stop: u64, c: u64) : u64 := scan(b, i, stop, c)
'''),
    'find_len': ('S1L', '''
partial def scan(b: Bytes, i: u64, c: u64) : u64 :=
  if i >= byteLen(b) then byteLen(b) else
  let x := byteGet(b, i);
  if x = c then i else scan(b, i + 1, c)
partial def main(b: Bytes, i: u64, c: u64) : u64 := scan(b, i, c)
'''),
    'find_order': ('S1M', '''
partial def scan(c: u64, stop: u64, b: Bytes, i: u64) : u64 :=
  if i >= stop || i >= byteLen(b) then 18446744073709551615 else
  if byteGet(b, i) = c then i else scan(c, stop, b, i + 1)
partial def main(b: Bytes, i: u64, stop: u64, c: u64) : u64 := scan(c, stop, b, i)
'''),
    'find_bool': ('S1B', '''
partial def scan(b: Bytes, i: u64, stop: u64, c: u64) : bool :=
  if i >= stop || i >= byteLen(b) then false else
  if byteGet(b, i) = c then true else scan(b, i + 1, stop, c)
partial def main(b: Bytes, i: u64, stop: u64, c: u64) : u64 := if scan(b, i, stop, c) then 1 else 0
'''),
    'either': ('S2', '''
partial def scan(b: Bytes, i: u64, stop: u64, c: u64, d: u64) : u64 :=
  if i >= stop || i >= byteLen(b) then stop else
  if byteGet(b, i) = c || byteGet(b, i) = d then i else scan(b, i + 1, stop, c, d)
partial def main(b: Bytes, i: u64, stop: u64, c: u64, d: u64) : u64 := scan(b, i, stop, c, d)
'''),
    'either_len': ('S2L', '''
partial def scan(b: Bytes, i: u64, c: u64, d: u64) : u64 :=
  if i >= byteLen(b) then byteLen(b) else
  let x := byteGet(b, i);
  if x = c || x = d then i else scan(b, i + 1, c, d)
partial def main(b: Bytes, i: u64, c: u64, d: u64) : u64 := scan(b, i, c, d)
'''),
    'find2': ('S3', '''
partial def scan(b: Bytes, i: u64, stop: u64, delta: u64, c: u64, d: u64) : u64 :=
  if i >= stop || i >= byteLen(b) || delta >= byteLen(b) - i then stop else
  if byteGet(b, i) = c && byteGet(b, i + delta) = d then i else scan(b, i + 1, stop, delta, c, d)
partial def main(b: Bytes, i: u64, stop: u64, delta: u64, c: u64, d: u64) : u64 :=
  scan(b, i, stop, delta, c, d)
'''),
    'find2_len': ('S3L', '''
partial def scan(b: Bytes, i: u64, delta: u64, c: u64, d: u64) : u64 :=
  if i >= byteLen(b) || delta >= byteLen(b) - i then byteLen(b) else
  if byteGet(b, i) = c && byteGet(b, i + delta) = d then i else scan(b, i + 1, delta, c, d)
partial def main(b: Bytes, i: u64, delta: u64, c: u64, d: u64) : u64 := scan(b, i, delta, c, d)
'''),
}

# Trusted system dialect: no slices, so the same scan over rtByte.
SYSTEM = '''
partial def scan(p: u64, i: u64, stop: u64, c: u64) : u64 :=
  if i >= stop then stop else
  if rtByte(p + i) = c then i else scan(p, i + 1, stop, c)
partial def main(p: u64, i: u64, stop: u64, c: u64) : u64 := scan(p, i, stop, c)
'''

DRIVER = r'''
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
typedef uint64_t u64;
typedef struct { const uint8_t *p; u64 n; } Slice;
typedef struct { u64 v, ok; } Res;
#define MAX ((u64)-1)
static const char *kernel = "none";
static u64 now[8], calls;
static Slice cur;
static void dump(void) {
  fprintf(stderr, " %s(len=%llu align=%llu", kernel, (unsigned long long)cur.n, (unsigned long long)((uintptr_t)cur.p % 64));
  for (int k = 0; k < 6; k++) fprintf(stderr, ", %llu", (unsigned long long)now[k]);
  fprintf(stderr, ")\n");
}
static void fault(int s) { fprintf(stderr, "signal %d in", s); dump(); _exit(3); }
static void bad(u64 got, u64 want) {
  fprintf(stderr, "got %llu want %llu in", (unsigned long long)got, (unsigned long long)want); dump(); _exit(2);
}
/* Two data areas: hi ends at a guard page, lo starts after one. */
enum { ROOM = 8192 };
static uint8_t *lo, *hi_end;
static void setup(void) {
  long page = sysconf(_SC_PAGESIZE); size_t n = (ROOM + page - 1) / page * page;
  uint8_t *a = mmap(0, 2 * n + 3 * page, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
  if (a == MAP_FAILED) _exit(9);
  lo = a + page; hi_end = a + page + n + page + n;
  if (mprotect(lo, n, PROT_READ | PROT_WRITE) || mprotect(hi_end - n, n, PROT_READ | PROT_WRITE)) _exit(9);
  signal(SIGSEGV, fault); signal(SIGBUS, fault); signal(SIGILL, fault);
}
/* place 0: ends at the guard; 1: starts after one; 2: any alignment, inside. */
static uint8_t *place(int how, u64 len, u64 align) {
  uint8_t *base = how == 0 ? hi_end - ROOM : lo;
  memset(base, 'X', ROOM);
  return how == 0 ? hi_end - len : how == 1 ? lo : lo + 512 + align;
}
static u64 seed = 88172645463325252ull;
static u64 rnd(void) { seed ^= seed << 13; seed ^= seed >> 7; return seed ^= seed << 17; }

static int hits(const Slice *s, u64 i, int m, u64 c, u64 d, u64 delta) {
  u64 x = s->p[i];
  return m == 1 ? x == c : m == 2 ? x == c || x == d : x == c && s->p[i + delta] == d;
}
/* First i < stop that hits, or none. */
static u64 ref_scan(const Slice *s, u64 i, u64 stop, int m, u64 c, u64 d, u64 delta, u64 none) {
  for (; i < stop && i < s->n && !(m == 3 && delta >= s->n - i); i++) if (hits(s, i, m, c, d, delta)) return i;
  return none;
}
@EXTERN@
static void scans(const Slice *s, u64 i, u64 stop, u64 c, u64 d, u64 delta) {
  cur = *s; now[0] = i; now[1] = stop; now[2] = c; now[3] = d; now[4] = delta;
  u64 got, want;
@SCANS@
}
static void scan_family(int step) {
  static const u64 odd[] = {0, 127, 128, 255, 256, 256 + 'X', MAX, MAX - 255 + 'X'};
  static const u64 deltas[] = {0, 1, 2, 15, 16, 17, 63, 64, 65, MAX, MAX - 1};
  for (int how = 0; how < 2; how++)
    for (u64 len = 0; len <= 300; len += step) {
      uint8_t *p = place(how, len, 0); Slice s = {p, len};
      memset(p, 'a', len);
      for (u64 h = 0; h <= len; h++) {
        if (h < len) p[h] = 'X';
        u64 is[] = {0, h / 2, h, h + 1, len, MAX, MAX - 15}, stops[] = {len, h, h + 1, MAX, 0};
        for (unsigned a = 0; a < 7; a++) for (unsigned b = 0; b < 5; b++) scans(&s, is[a], stops[b], 'X', 'Y', rnd() % 4 ? rnd() % (len + 2) : deltas[rnd() % 11]);
        scans(&s, 0, len, 'Y', 'X', 0);
        if (h < len) p[h] = 'a';
      }
    }
  for (u64 align = 0; align < 64; align++)
    for (u64 len = align % step; len <= 300; len += step) {
      uint8_t *p = place(2, len, align); Slice s = {p, len};
      memset(p, 'a', len);
      for (int k = 0; k < 6; k++) {
        u64 h = len ? rnd() % len : 0;
        if (len && k) p[h] = k & 1 ? 'X' : 'Y';
        for (int t = 0; t < 11; t++) scans(&s, rnd() % (len + 2), t & 1 ? len : rnd() % (len + 80), 'X', 'Y', deltas[t]);
        scans(&s, len > 20 ? len - 1 - rnd() % 20 : 0, len, 'X', 'Y', rnd() % 20);
      }
      for (u64 k = 0; k < len; k++) p[k] = rnd() >> 13;
      for (int t = 0; t < 8; t++) for (int v = 0; v < 8; v++)
        if (t == v || step == 1 || !(rnd() % 4)) scans(&s, rnd() % (len / 4 + 1), len, odd[t], odd[v], rnd() % 9);
    }
}
int main(int argc, char **argv) {
  int step = argc > 1 ? atoi(argv[1]) : 1;
  setup();
  scan_family(step);
@MORE@
  printf("%llu calls\n", (unsigned long long)calls);
  return 0;
}
'''

# kind -> (extra C parameters, call arguments, reference expression)
SCAN_KINDS = {
    'S1': ('u64,u64,u64', 'i, stop, c', 'ref_scan(s, i, stop, 1, c, 0, 0, stop)'),
    'S1L': ('u64,u64', 'i, c', 'ref_scan(s, i, MAX, 1, c, 0, 0, s->n)'),
    'S1M': ('u64,u64,u64', 'i, stop, c', 'ref_scan(s, i, stop, 1, c, 0, 0, MAX)'),
    'S1B': ('u64,u64,u64', 'i, stop, c', 'ref_scan(s, i, stop, 1, c, 0, 0, MAX) != MAX'),
    'S2': ('u64,u64,u64,u64', 'i, stop, c, d', 'ref_scan(s, i, stop, 2, c, d, 0, stop)'),
    'S2L': ('u64,u64,u64', 'i, c, d', 'ref_scan(s, i, MAX, 2, c, d, 0, s->n)'),
    'S3': ('u64,u64,u64,u64,u64', 'i, stop, delta, c, d', 'ref_scan(s, i, stop, 3, c, d, delta, stop)'),
    'S3L': ('u64,u64,u64,u64', 'i, delta, c, d', 'ref_scan(s, i, MAX, 3, c, d, delta, s->n)'),
}


def driver_source(names, system):
    ext, body = [], []
    if system:
        for name in names:
            ext.append(f'extern u64 {name}(u64, u64, u64, u64);')
            # The dialect trusts stop, so keep it inside the slice.
            body.append(f'  kernel = "{name}"; u64 st_{name} = stop < s->n ? stop : s->n; now[1] = st_{name};\n'
                        f'  got = {name}((u64)s->p, i, st_{name}, c); want = ref_scan(s, i, st_{name}, 1, c, 0, 0, st_{name});\n'
                        f'  calls++; if (got != want) bad(got, want);')
    else:
        for name in names:
            kind = KERNELS[name][0]
            if kind in SCAN_KINDS:
                params, args, want = SCAN_KINDS[kind]
                ext.append(f'extern Res k_{name}(const Slice *, {params});')
                body.append(f'  kernel = "{name}"; {{ Res r = k_{name}(s, {args}); got = r.v; want = {want};\n'
                            f'  calls++; if (!r.ok || got != want) bad(got, want); }}')
    return (DRIVER.replace('@EXTERN@', '\n'.join(ext)).replace('@SCANS@', '\n'.join(body)).replace('@MORE@', ''))


def compile_obj(firec, work, name, src, args):
    res = subprocess.run([str(firec), *args], input=src.encode(), capture_output=True)
    if res.returncode:
        raise AssertionError(f'{name} {" ".join(args)}: {res.stderr.decode().strip()}')
    obj = work / f'{name}.o'
    obj.write_bytes(res.stdout)
    return obj


def variants():
    """(name, target flag, --lib form, C compiler, launcher, length step)."""
    system, machine = platform.system(), platform.machine()
    host = {('Linux', 'x86_64'): 'linux-x64', ('Linux', 'aarch64'): 'linux-arm64',
            ('Darwin', 'arm64'): 'macos-arm64', ('Darwin', 'x86_64'): 'macos-x64'}[system, machine]
    yield 'native ' + host, host, '--lib', ['cc'], [], 1
    yield 'reference ' + host, host, '--lib-reference', ['cc'], [], 3
    yield 'system ' + host, host, '--system', ['cc'], [], 1
    cross, qemu = shutil.which('aarch64-linux-gnu-gcc'), shutil.which('qemu-aarch64-static') or shutil.which('qemu-aarch64')
    if host == 'linux-x64' and cross and qemu:
        yield 'linux-arm64 (qemu)', 'linux-arm64', '--lib', [cross, '-static'], [qemu], 3
        yield 'linux-arm64 reference (qemu)', 'linux-arm64', '--lib-reference', [cross, '-static'], [qemu], 37
    elif host == 'linux-x64':
        print('SKIP linux-arm64 (needs qemu-aarch64 and aarch64-linux-gnu-gcc)')


def build(firec, work, variant, names):
    label, target, form, cc, launch, step = variant
    tag = label.replace(' ', '-').replace('(', '').replace(')', '')
    if form == '--system':
        names = ['sys_vector', 'sys_scalar']
        objs = [compile_obj(firec, work, f'{tag}-v', SYSTEM, [f'--{target}', '--system', 'sys_vector']),
                compile_obj(firec, work, f'{tag}-s', SYSTEM, [f'--{target}', '--system-scalar'])]
        objcopy = shutil.which('objcopy') or shutil.which('llvm-objcopy')
        if not objcopy:
            print('SKIP --system-scalar (needs objcopy)')
            names.pop(), objs.pop()
        else:
            subprocess.run([objcopy, '--redefine-sym', 'main=sys_scalar', str(objs[1])], check=True)
    else:
        objs = [compile_obj(firec, work, f'{tag}-{n}', KERNELS[n][1], [f'--{target}', form, f'k_{n}']) for n in names]
    c, exe = work / f'{tag}.c', work / tag
    c.write_text(driver_source(names, form == '--system'))
    subprocess.run([*cc, '-std=gnu11', '-O2', '-Wall', str(c), *map(str, objs), '-o', str(exe)], check=True)
    return [*launch, str(exe), str(step)]


# (file, guard, broken guard, variant that must fail)
MUTATIONS = [
    ('xbytes.fire', 'let j:=aX(15,10,16);let z4', 'let j:=aX(15,10,15);let z4', 'native'),
    ('xbytes.fire', 'let w:=xbAd(16,16)', 'let w:=xbAd(16,15)', 'native'),
    ('xbytes.fire', 'let y:=xbAd(16,64)', 'let y:=xbAd(16,63)', 'native'),
    ('xbytes.fire', 'let F:=xbAd(64,64)', 'let F:=xbAd(64,63)', 'native'),
    ('xbytes.fire', 'let e:=xlSh(10,224,o)', 'let e:=xlSh(10,224,o-1)', 'native'),
    ('xbytes.fire', 'let H:=aS(n);let I:=aX(15,10,16)', 'let H:=aS(n);let I:=aX(15,10,15)', 'native'),
    ('xbytes.fire', 'aX(15,0,255))else aX(15,k,255)', 'aX(15,0,255))else aX(15,k,511)', 'native'),
    ('xbytes.fire', 'aX(15,0,255))else aX(15,k,255)', 'aX(15,0,511))else aX(15,k,255)', 'native'),
    ('xbytes.fire', 'let x:=aN(59,e,10);aN(66,10,e)', 'let x:=aN(59,e,10);aN(67,10,e)', 'native'),
    ('xbytes.fire', 'let x:=aN(43,10,l);a9(130)', 'let x:=aN(59,10,l);a9(130)', 'native'),
    ('xbytes.fire', 'let d:=aN(43,10,b);let z2:=a9(134)', 'let d:=aN(43,10,b);let z2:=a9(132)', 'native'),
    ('xbytes.fire', 'let d:=a9(130);let e:=xbCm(2,0,0', 'let d:=a9(128);let e:=xbCm(2,0,0', 'native'),
    ('xbytes.fire', 'a3(193,232,16)', 'a3(193,232,15)', 'native'),
    ('neon_bytes.fire', 'qB(4181721100+h*32,3943432511,0)', 'qB(4181721100+h*32,3942842687,0)', 'linux-arm64'),
    ('neon_bytes.fire', '3406302187,2597004684', '3406301163,2597004684', 'linux-arm64'),
    ('neon_bytes.fire', 'let x:=qA(4043374879,0);let L', 'let x:=qA(4043373855,0);let L', 'linux-arm64'),
    ('neon_bytes.fire', 'let G:=nbCondBr(qA(4043374879,0),L,2)', 'let G:=nbCondBr(qA(4043373855,0),L,2)', 'linux-arm64'),
    ('neon_bytes.fire', 'let z:=qA(4043325727,0);let K', 'let z:=qA(4043324703,0);let K', 'linux-arm64'),
    ('neon_bytes.fire', 'let v:=qA(4043570207+e*32,0)', 'let v:=qA(4044356639+e*32,0)', 'linux-arm64'),
    ('neon_bytes.fire', 'qA(4043570207+f*32,0)', 'qA(4044356639+f*32,0)', 'linux-arm64'),
    ('neon_bytes.fire', 'qA(3942645770+d*65536+10*32,0)', 'qA(3942645791+d*65536+10*32,0)', 'linux-arm64'),
    ('neon_bytes.fire', '2592079882+10*65536+3*4096+b*32', '2592079882+10*65536+2*4096+b*32', 'linux-arm64'),
]


def mutant(firec, work, sources, file, old, new):
    """A compiler built from the sources with one guard replaced."""
    parts = []
    for name, text in sources.items():
        if name == file:
            assert text.count(old) == 1, f'{file}: {text.count(old)} copies of {old!r}'
            text = text.replace(old, new)
        parts += [line for line in text.splitlines() if not line.lstrip().startswith('--')]
    obj, out = work / 'mutant.o', work / 'mutant'
    res = subprocess.run([str(firec), '--system'], input='\n'.join(parts).encode() + b'\n', capture_output=True)
    assert res.returncode == 0, f'mutant does not compile: {res.stderr.decode().strip()}'
    obj.write_bytes(res.stdout)
    subprocess.run(['/bin/sh', str(ROOT / 'bootstrap/link.sh'), 'compiler', str(obj), str(out)], check=True)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--firec', type=Path, default=DEFAULT_FIREC)
    parser.add_argument('--mutations', action='store_true', help='also check that broken guards are caught')
    args = parser.parse_args()
    firec = args.firec.resolve()
    (ROOT / '.fire-build').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / '.fire-build', prefix='fire-byte-masks-') as td:
        work = Path(td)
        todo = list(variants())
        for v in todo:
            res = subprocess.run(build(firec, work, v, list(KERNELS)), capture_output=True, text=True)
            assert res.returncode == 0, f'{v[0]}: exit {res.returncode}: {res.stderr.strip()}'
            print(f'PASS {v[0]}: {res.stdout.strip()}', flush=True)
        if args.mutations:
            sources = {p.name: p.read_text() for p in sorted((ROOT / 'bootstrap').glob('*.fire'))}
            for file, old, new, where in MUTATIONS:
                run = [v for v in todo if v[0].startswith(where) and v[2] == '--lib']
                if not run:
                    print(f'SKIP mutation in {file} ({where} cannot run here)')
                    continue
                broken = mutant(firec, work, sources, file, old, new)
                res = subprocess.run(build(broken, work, run[0], list(KERNELS)), capture_output=True, text=True)
                assert res.returncode in (2, 3), f'NOT CAUGHT in {file}: {old!r} -> {new!r} (exit {res.returncode})'
                print(f'CAUGHT {file}: {new!r}: {res.stderr.strip()}', flush=True)
    print('OK byte scans')
    return 0


if __name__ == '__main__':
    sys.exit(main())
