#!/usr/bin/env python3
"""Fire against other languages on the four benchmarks of github.com/bddicken/languages.

The other programs, their flags, their inputs and the checks of the results come from a
clone of that repository, which has no licence and is therefore not copied here:

    git clone https://github.com/bddicken/languages && git -C languages checkout 48fce55
    python3 -B bench/languages/run.py --languages-dir languages --json out.json

Every program is checked with upstream's check-output.sh before anything is timed.
README.md has the rules and says which comparisons are like for like.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = ROOT / '.fire-build' / 'languages'
COMMIT = '48fce55eef1aab3d88cbc969ae0824d6fca31fcc'
TIMED = ('fibonacci', 'loops', 'levenshtein')
BENCHES = TIMED + ('hello-world',)
# Upstream's names. languages.sh has the flags of each.
UPSTREAM = ('C', 'C++', 'Rust', 'Zig', 'Java')
TOOL = {'C': 'gcc', 'C++': 'g++', 'Rust': 'cargo', 'Zig': 'zig', 'Java': 'javac'}
# The same sources with other flags: (name, language, text in upstream's command, instead of it).
VARIANTS = (
    ('C x86-64-v3', 'C', 'gcc -O3', 'gcc -O3 -march=x86-64-v3'),
    ('C clang', 'C', 'gcc -O3', 'clang -O3'),
    ('C++ no -march', 'C++', '-march=native ', ''),
)
SHIMS = ('fire_os_', 'fire_heap_', 'fire_f64_')


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def fail(text):
    raise SystemExit(f'run.py: {text}')


def environment(tools):
    env = {k: v for k, v in os.environ.items() if k not in ('JAVA_TOOL_OPTIONS', '_JAVA_OPTIONS')}
    env['PATH'] = os.pathsep.join([*map(str, tools), env['PATH']])
    env['ZIG_GLOBAL_CACHE_DIR'] = str(BUILD / 'zig-cache')
    return env


def unpack(clone, to):
    """The commit itself, not the files that lie in the clone, so nothing is written there."""
    mark = to / COMMIT
    if mark.exists():
        return
    shutil.rmtree(to, ignore_errors=True)
    to.mkdir(parents=True)
    paths = ['lib', 'languages.sh', *BENCHES]
    pack = subprocess.run(['git', '-C', str(clone), 'archive', COMMIT, *paths], capture_output=True)
    if pack.returncode:
        fail(f'{clone} does not have commit {COMMIT[:7]}: {pack.stderr.decode().strip()}')
    subprocess.run(['tar', '-x', '-C', str(to)], input=pack.stdout, check=True)
    mark.touch()


def commands(src, bench, env):
    """Upstream's own command lines: {language: (build, file, run)}."""
    script = (
        'compile() { printf "compile\\t%s\\t%s\\t%s\\n" "$1" "$2" "$3"; }; '
        'run() { printf "run\\t%s\\t%s\\t%s\\n" "$1" "$2" "$3"; }; '
        'source ../languages.sh; compile_languages; run_languages')
    out = run(['bash', '-c', script], cwd=src / bench, env=env).stdout
    build, start = {}, {}
    for line in out.splitlines():
        kind, *rest = line.split('\t')
        if kind == 'compile' and len(rest) == 3:
            build[rest[0]] = rest[2]
        elif kind == 'run' and len(rest) == 3:
            start[rest[0]] = (rest[1], rest[2])
    return {k: (build[k], *start[k]) for k in build if k in start}


def program(name, bench, build, cmd, cwd, source):
    return {'language': name, 'benchmark': bench, 'build': build, 'cmd': cmd, 'cwd': str(cwd), 'source': source}


def build_upstream(name, src, bench, env, swap=None):
    lang = swap[1] if swap else name
    if not (src / bench / TOOL_DIR[lang]).is_dir():
        return None
    build, file, start = commands(src, bench, env)[lang]
    if swap:
        build = build.replace(swap[2], swap[3])
    r = run(['bash', '-c', build], cwd=src / bench, env=env)
    if r.returncode or not (src / bench / file).exists():
        print(f'  {bench} {name}: build failed, left out\n{(r.stderr or r.stdout)[-1500:]}', file=sys.stderr)
        return None
    return program(name, bench, build, shlex.split(start), src / bench, 'upstream')


TOOL_DIR = {'C': 'c', 'C++': 'cpp', 'Rust': 'rust', 'Zig': 'zig', 'Java': 'jvm'}


def build_port(name, src, bench, env):
    """Go and Node. Upstream has them for hello-world only: the others have no clock inside."""
    out = BUILD / 'ports' / f'{bench}-go'
    out.parent.mkdir(parents=True, exist_ok=True)
    if name == 'Go':
        flags = ['go', 'build', '-ldflags', '-s -w', '-o', str(out)]
        files = [src / bench / 'go' / 'code.go'] if bench == 'hello-world' else [HERE / 'ports' / 'common.go', HERE / 'ports' / f'{bench}.go']
        cmd = [*flags, *map(str, files)]
        r = run(cmd, env=env)
        if r.returncode:
            print(f'  {bench} Go: build failed, left out\n{r.stderr[-1500:]}', file=sys.stderr)
            return None
        start, build = [str(out)], shlex.join([os.path.relpath(c, ROOT) if c.startswith('/') else c for c in cmd])
    else:
        file = src / bench / 'js' / 'code.js' if bench == 'hello-world' else HERE / 'ports' / f'{bench}.mjs'
        start, build = ['node', str(file)], ''
    return program(name, bench, build, start, src / bench, 'upstream' if bench == 'hello-world' else 'bench/languages/ports')


def build_fire(name, src, bench, target):
    out = BUILD / 'fire' / (target or 'plain') / bench
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ['./firec', 'build', '--release', *(['--target', target] if target else []),
           f'bench/languages/{bench}.fire', '-o', os.path.relpath(out, ROOT)]
    r = run(cmd, cwd=ROOT)
    if r.returncode:
        fail(f'{" ".join(cmd)}\n{r.stderr or r.stdout}')
    return program(name, bench, shlex.join(cmd), [str(out)], src / bench, 'bench/languages')


def upstream_input(src, bench):
    return run(['bash', './check-output.sh', '-i'], cwd=src / bench).stdout.strip()


def check(src, bench, text):
    r = run(['bash', './check-output.sh', text], cwd=src / bench)
    return r.returncode == 0, r.stdout.strip()


def fields(p, out):
    m = re.fullmatch(r'([\d.]+),([\d.]+),([\d.]+),([\d.]+),(\d+),(-?\d+)', out.strip())
    if not m:
        fail(f'{p["benchmark"]} {p["language"]}: no row of six numbers: {out!r}')
    return [float(x) for x in m.groups()[:4]] + [int(x) for x in m.groups()[4:]]


def spawn(count, cmd):
    """The wall time of `count` runs of a whole process, one after another, in nanoseconds."""
    path = shutil.which(cmd[0]) or cmd[0]
    times = []
    for _ in range(count):
        r, w = os.pipe()
        start = time.perf_counter_ns()
        pid = os.posix_spawn(path, cmd, os.environ, file_actions=[
            (os.POSIX_SPAWN_DUP2, w, 1), (os.POSIX_SPAWN_CLOSE, r), (os.POSIX_SPAWN_CLOSE, w)])
        _, status = os.waitpid(pid, 0)
        times.append(time.perf_counter_ns() - start)
        os.close(w)
        text = os.read(r, 4096)
        os.close(r)
        if status or text.lower() != b'hello, world!\n':
            fail(f'{cmd}: status {status}, output {text!r}')
    return times


def versions(env, clone):
    def first(cmd, line=0):
        try:
            r = run(cmd, env=env)
        except OSError:
            return None
        text = (r.stdout or r.stderr).strip().splitlines()
        return text[line] if r.returncode == 0 and text else None
    found = {
        'gcc': first(['gcc', '--version']), 'g++': first(['g++', '--version']), 'clang': first(['clang', '--version']),
        'rustc': first(['rustc', '--version']), 'zig': first(['zig', 'version']), 'go': first(['go', 'version']),
        'java': first(['java', '-version'], 2) or first(['java', '-version']), 'node': first(['node', '--version']),
        'fire': first(['git', '-C', str(ROOT), 'rev-parse', '--short', 'HEAD']),
    }
    native = run(['g++', '-march=native', '-Q', '--help=target'], env=env).stdout if found['g++'] else ''
    arch = re.search(r'-march=\s+(\S+)', native)
    found['-march=native is'] = arch.group(1) if arch else None
    found['bddicken/languages'] = COMMIT[:7]
    return {k: v for k, v in found.items() if v}


def cpu():
    if platform.system() == 'Darwin':
        return run(['sysctl', '-n', 'machdep.cpu.brand_string']).stdout.strip()
    try:
        return re.search(r'model name\s*: (.*)', Path('/proc/cpuinfo').read_text()).group(1)
    except (OSError, AttributeError):
        return platform.machine()


def has_v3():
    try:
        flags = set(re.search(r'flags\s*: (.*)', Path('/proc/cpuinfo').read_text()).group(1).split())
    except (OSError, AttributeError):
        return False
    return {'avx2', 'bmi1', 'bmi2', 'fma', 'movbe', 'abm', 'popcnt'} <= flags


def axioms(bench):
    r = run(['./firec', '--axioms', f'bench/languages/{bench}.fire'], cwd=ROOT)
    if r.returncode:
        fail(r.stderr or r.stdout)
    names = re.findall(r'^  (\S+) \[', r.stdout, re.M)
    return {'text': r.stdout, 'outside': [n for n in names if not n.startswith(SHIMS)]}


def instructions(p, args):
    """Counted by callgrind in one call of the function. It cannot run AVX-512 code."""
    log = BUILD / 'callgrind.out'
    r = run(['valgrind', '--tool=callgrind', f'--callgrind-out-file={log}', *p['cmd'], *args], cwd=p['cwd'])
    m = re.search(r'Collected : (\d+)', r.stderr)
    log.unlink(missing_ok=True)
    return int(m.group(1)) if m and r.returncode == 0 else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--languages-dir', type=Path, required=True, help='a clone of github.com/bddicken/languages')
    ap.add_argument('--only', action='append', choices=BENCHES, help='one benchmark; may be repeated')
    ap.add_argument('--language', action='append', help='one language by its name in the table; may be repeated')
    ap.add_argument('--tools', action='append', type=Path, default=[], help='a directory to search first for compilers')
    ap.add_argument('--variants', action='store_true', help='also C and C++ with other flags than upstream')
    ap.add_argument('--rounds', type=int, default=5, help='0 builds and checks only')
    ap.add_argument('--run-ms', type=int, default=1000, help='per program and round (upstream: 10000 once)')
    ap.add_argument('--warmup-ms', type=int, default=300, help='before each of them (upstream: 2000)')
    ap.add_argument('--starts', type=int, default=25, help='processes of hello-world per round')
    ap.add_argument('--prefix', default='', help='command before each timed one, such as "taskset -c 3"')
    ap.add_argument('--instructions', action='store_true', help='count instructions of one call with callgrind')
    ap.add_argument('--no-axioms', action='store_true', help='leave out ./firec --axioms')
    ap.add_argument('--json', type=Path)
    ap.add_argument('--spawn', type=int, help=argparse.SUPPRESS)
    if '--spawn' in sys.argv:
        at = sys.argv.index('--spawn')
        print(json.dumps(spawn(int(sys.argv[at + 1]), sys.argv[at + 2:])))
        return 0
    args = ap.parse_args()
    if args.rounds < 0 or args.run_ms < 1 or args.warmup_ms < 0 or args.starts < 1:
        ap.error('need at least one millisecond and one start')
    clone = args.languages_dir.resolve()
    env = environment([t.resolve() for t in args.tools])
    benches = [b for b in BENCHES if not args.only or b in args.only]
    prefix = shlex.split(args.prefix)
    wanted = (lambda name: not args.language or name in args.language)

    src = BUILD / 'src'
    unpack(clone, src)
    host = {'system': platform.system(), 'machine': platform.machine(), 'cpu': cpu(), 'versions': versions(env, clone)}
    print(f'{host["system"]} {host["machine"]}, {host["cpu"]}')
    for k, v in host['versions'].items():
        print(f'  {k}: {v}')

    # Build all, then check all, and only then time.
    programs = []
    x64 = platform.machine() in ('x86_64', 'AMD64')
    for bench in benches:
        print(f'building {bench}', file=sys.stderr)
        if wanted('Fire'):
            programs.append(build_fire('Fire', src, bench, None))
        if wanted('Fire v3') and x64 and platform.system() == 'Linux' and has_v3():
            programs.append(build_fire('Fire v3', src, bench, 'linux-x64-v3'))
        for name in UPSTREAM:
            if wanted(name):
                if shutil.which(TOOL[name], path=env['PATH']):
                    programs.append(build_upstream(name, src, bench, env))
                else:
                    print(f'  no {TOOL[name]}, no {name}', file=sys.stderr)
        for name, tool in (('Go', 'go'), ('Node', 'node')):
            if wanted(name) and shutil.which(tool, path=env['PATH']):
                programs.append(build_port(name, src, bench, env))
        for i, swap in enumerate(VARIANTS):
            tool = swap[3].split()[0] if swap[3] else TOOL[swap[1]]
            if args.variants and wanted(swap[0]) and (x64 or 'x86' not in swap[0]) and shutil.which(tool, path=env['PATH']):
                other = BUILD / f'src-{i}'
                unpack(clone, other)
                programs.append(build_upstream(swap[0], other, bench, env, swap))
    programs = [p for p in programs if p]

    inputs = {b: upstream_input(src, b) for b in benches}
    for p in programs:
        extra = [] if p['benchmark'] == 'hello-world' else ['1', '0', inputs[p['benchmark']]]
        r = run([*p['cmd'], *extra], cwd=p['cwd'], env=env)
        out = r.stdout.strip()
        ok, why = check(src, p['benchmark'], out)
        if r.returncode or not ok:
            fail(f'{p["benchmark"]} {p["language"]} is wrong, nothing timed: status {r.returncode}, {why}')
        p['checked'] = out if p['benchmark'] == 'hello-world' else fields(p, out)[5]
        p['rounds'] = []
        if args.instructions and p['language'] not in ('Java', 'Node') and shutil.which('valgrind'):
            p['instructions'] = instructions(p, extra)
    print(f'{len(programs)} programs, every result accepted by check-output.sh', file=sys.stderr)

    for i in range(args.rounds):
        for p in programs if i % 2 == 0 else reversed(programs):
            bench = p['benchmark']
            if bench == 'hello-world':
                cmd = [*prefix, sys.executable, '-B', str(Path(__file__).resolve()), '--spawn', str(args.starts), *p['cmd']]
                r = run(cmd, cwd=p['cwd'], env=env)
                if r.returncode:
                    fail(r.stderr)
                ms = [t / 1e6 for t in json.loads(r.stdout)]
                p['rounds'].append({'mean': sum(ms) / len(ms), 'min': min(ms), 'max': max(ms), 'times': len(ms)})
                continue
            r = run([*prefix, *p['cmd'], str(args.run_ms), str(args.warmup_ms), inputs[bench]], cwd=p['cwd'], env=env)
            if r.returncode:
                fail(f'{bench} {p["language"]}: status {r.returncode}\n{r.stderr}')
            mean, deviation, low, high, times, _ = fields(p, r.stdout)
            ok, why = check(src, bench, r.stdout.strip())
            if not ok:
                fail(f'{bench} {p["language"]}: {why}')
            p['rounds'].append({'mean': mean, 'std_dev': deviation, 'min': low, 'max': high, 'times': times})
        print(f'round {i + 1} of {args.rounds} done', file=sys.stderr)

    for p in programs if args.rounds else ():
        times = sum(r['times'] for r in p['rounds'])
        p['mean_ms'] = sum(r['mean'] * r['times'] for r in p['rounds']) / times
        p['min_ms'] = min(r['min'] for r in p['rounds'])
    for bench in benches if args.rounds else ():
        rows = sorted((p for p in programs if p['benchmark'] == bench), key=lambda p: p['min_ms'])
        fire = next((p for p in rows if p['language'] == 'Fire'), rows[0])
        unit = 'whole process, ms' if bench == 'hello-world' else 'ms per call'
        print(f'\n{bench} ({unit})\n\n| | mean | min | min / Fire | times | instructions of one call |\n|---|---:|---:|---:|---:|---:|')
        for p in rows:
            n = p.get('instructions')
            print(f'| {p["language"]} | {p["mean_ms"]:.3f} | {p["min_ms"]:.3f} | {p["min_ms"] / fire["min_ms"]:.2f} '
                  f'| {sum(r["times"] for r in p["rounds"])} | {f"{n:,}" if n else "-"} |')

    trust = {}
    if not args.no_axioms:
        print()
        for bench in benches:
            trust[bench] = axioms(bench)
            print(trust[bench]['text'].rstrip())
            print(f'not in runtime/os.c, heap.c or float.c: {", ".join(trust[bench]["outside"]) or "none"}\n')

    if args.json:
        report = {'host': host, 'commit': COMMIT, 'inputs': inputs, 'axioms': trust, 'programs': programs,
                  'protocol': {'rounds': args.rounds, 'run_ms': args.run_ms, 'warmup_ms': args.warmup_ms,
                               'starts': args.starts, 'prefix': args.prefix}}
        args.json.write_text(json.dumps(report, indent=1) + '\n')
        print(args.json)
    return 0


if __name__ == '__main__':
    sys.exit(main())
