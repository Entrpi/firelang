"""Local CLI subsets, not Blood's benchmark corpus. Includes process startup."""
import os
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / '.fire-build/tools'


def run(command, cwd):
    start = perf_counter_ns()
    result = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, check=True,
                            env=dict(os.environ, LC_ALL='C'), timeout=15)
    return result.stdout, (perf_counter_ns() - start) / 1e6


def compare(cwd, command, reference, expected, normalize=lambda x: x, label=None):
    programs = [[BIN / command[0], *command[1:]], reference]
    samples = [[], []]
    # Two warm-ups each, then rotate order across ten pairs. Verify all results.
    for rnd in range(12):
        for i in [rnd % 2, 1 - rnd % 2]:
            raw, elapsed = run(programs[i], cwd)
            if normalize(raw) != expected:
                raise SystemExit(f'wrong output: {programs[i][0]}')
            if rnd >= 2:
                samples[i].append(elapsed)
    fire, other = map(median, samples)
    print(f'{command[0]:6} {fire:8.3f} ms  {label or reference[0]:13} {other:8.3f} ms  reference/Fire {other/fire:.2f}x')


def suite(p, compare=compare):
    """Generate the canonical fixtures and pass each expected result to a runner."""
    # 256K lines; exactly 1/4 match, no file enumeration in this search.
    (p / 'lines').write_bytes((b'fn compute(x)\n' + b'let variable = 42\n' * 3) * 65536)
    keys = [f'item{i:05}' for i in range(12000)]
    (p / 'data').write_text('{"items":[' + ','.join('{"name":"' + k + '"}' for k in keys) + ']}')
    (p / 'rows').write_bytes(b'sensor,21\nsensor,20\n' * 100000)
    paths = []
    for i in range(24):
        sub = p / 'tree' / f'group{i:02}'
        sub.mkdir(parents=True)
        for j in range(50):
            file = sub / f'item{j:02}.fire'
            file.write_bytes(b'x' * (j + 1))
            paths.append(str(file.relative_to(p)).encode())
    compare(p, ['fgrep', '-c', 'fn ', 'lines'], ['rg', '--no-config', '-F', '-c', 'fn ', 'lines'], b'65536\n')
    compare(p, ['ffd', '.fire', 'tree'], ['fd', '-s', '--hidden', '--no-ignore', '-t', 'f', '-F', '.fire', 'tree'],
            sorted(paths), lambda data: sorted(data.splitlines()))
    # du normally counts the directories too. Sum regular files only, in bytes.
    total = "find tree -type f -exec stat -f %z {} + | awk '{s+=$1} END {print s, \"tree\"}'"
    compare(p, ['fdu', 'tree'], ['/bin/sh', '-c', total], b'30600 tree\n', label='find+stat+awk')
    compare(p, ['fjq', '-r', '.items[].name', 'data'], ['jq', '-r', '.items[].name', 'data'],
            ('\n'.join(keys) + '\n').encode())
    compare(p, ['fawk', '-F', ',', 'sum($2)', 'rows'], ['awk', '-F', ',', '{s+=$2} END {print s}', 'rows'], b'4100000\n')


def main():
    subprocess.run([ROOT / 'examples/tools/build.sh'], check=True, cwd=ROOT)
    with tempfile.TemporaryDirectory(dir=ROOT / '.fire-build') as folder:
        p = Path(folder)
        suite(p)


if __name__ == '__main__':
    main()
