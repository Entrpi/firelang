"""Offline workflow latency, not model quality or language speed. Darwin arm64."""
import argparse
import os
from pathlib import Path
import platform
import re
from statistics import median, quantiles
import subprocess
import tempfile
from time import monotonic_ns

ROOT = Path(__file__).resolve().parents[1]
ENV = {'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'}
TOOLS = [b'  bash [15s] ./firec check examples/broken.fire',
         b'  bash [15s] ./firec run examples/queens.fire']
COUNTS = b'queens(8) = 92\nqueens(4) = 2\n'
ANSWER = (b'The compiler rejected the unsafe midpoint. The search found 92 solutions '
          b'on an 8x8 board and 2 on a 4x4 board.\n')


def sample(name, argv):
    start = monotonic_ns()
    run = subprocess.run(argv, cwd=ROOT, env=ENV, stdin=subprocess.DEVNULL,
                         capture_output=True)
    elapsed = monotonic_ns() - start
    log = run.stderr
    proof, _, search = log.partition(TOOLS[1])
    events = re.findall(rb'^(?:  bash \[.*|exit=.*)$', log, re.M)
    if not (run.returncode == 0 and len(events) == 4 and events[::2] == TOOLS
            and events[1].startswith(b'exit=1: ')
            and b'cannot prove addition fits u64' in proof.partition(b'exit=1: ')[2]
            and events[3] == b'exit=0: queens(8) = 92'
            and b'exit=0: ' + COUNTS in search and log.count(b'queens(') == 2
            and run.stdout == (ANSWER if name == 'Fire' else COUNTS)):
        raise SystemExit(f'{name} failed (status {run.returncode}): '
                         f'stdout={run.stdout!r} stderr={log!r}')
    return elapsed


def report(label, values):
    ms = [v / 1e6 for v in values]
    q1, _, q3 = quantiles(ms, method='inclusive')
    print(f'{label}: median {median(ms):.3f} ms, range [{min(ms):.3f}, {max(ms):.3f}], '
          f'Q1–Q3 [{q1:.3f}, {q3:.3f}] ms')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pairs', nargs='?', type=int, default=6)
    pairs = parser.parse_args().pairs
    if pairs < 2:
        parser.error('at least two measured pairs required')
    os.chdir(ROOT)
    if not os.access('.fire-build/firec', os.X_OK):
        parser.error('build the Fire compiler first with ./bootstrap/build.sh')
    # Let the normal launcher build/refresh the native agent without running a task.
    subprocess.run(['./firec', 'code', '--help'], env=ENV, check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    with tempfile.TemporaryDirectory(dir=ROOT / 'bench', prefix='.code.') as tmp:
        zig = str(Path(tmp) / 'replay')
        build_env = dict(os.environ, TMPDIR=tmp, ZIG_LOCAL_CACHE_DIR=tmp + '/local',
                         ZIG_GLOBAL_CACHE_DIR=tmp + '/global')
        flags = '-O fast -target native -mcpu native -lc'
        subprocess.run(['zig', 'build-exe', 'bench/code.zig', *flags.split(),
                        '-femit-bin=' + zig], env=build_env, check=True)
        small = str(Path(tmp) / 'replay-small')
        subprocess.run(['zig', 'build-exe', 'bench/code.zig', '-O', 'small', '-fstrip',
                        '-target', 'native', '-mcpu', 'native', '-lc', '-femit-bin=' + small],
                       env=build_env, check=True)
        version = subprocess.check_output(['zig', 'version'], env=build_env, text=True).strip()
        print('Offline two-tool workflow: Fire Code vs minimal Zig replay harness')
        print('Includes compiler, linker and tool times. No inference. Not a full Zig port, '
              'model quality comparison or language ranking.')
        print('Fire uses its full demo loop; Zig uses simplified JSON requests and history.')
        print(f'macOS {platform.mac_ver()[0]} {platform.machine()}, Fire --system, '
              f'Zig {version} {flags}, 2 warm-up pairs, {pairs} measured pairs')
        print('Executable bytes only (excludes shared libraries, including Fire’s cJSON):')
        print(f"Fire Code {os.stat('.fire-build/code').st_size:,}, Zig fast {os.stat(zig).st_size:,}, "
              f'Zig small stripped {os.stat(small).st_size:,} (size only)')
        commands = {'Fire': ['.fire-build/code', '--demo'], 'Zig': [zig]}
        times = {name: [] for name in commands}
        print('pair,first,Fire_ns,Zig_ns')
        for i in range(-2, pairs):
            order = ('Zig', 'Fire') if i % 2 else ('Fire', 'Zig')
            row = {name: sample(name, commands[name]) for name in order}
            if i >= 0:
                for name in order:
                    times[name].append(row[name])
                print(i + 1, order[0], row['Fire'], row['Zig'], sep=',', flush=True)
        for name in commands:
            report(name, times[name])
        report('Paired Fire minus Zig', [a - b for a, b in zip(times['Fire'], times['Zig'])])
        print('Treat differences within run-to-run variation as inconclusive.')


if __name__ == '__main__':
    main()
