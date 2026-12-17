"""Compare local Fire tool kits on warm synthetic files. First kit is the baseline."""
import argparse
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

TOOLS = ('fgrep', 'fawk', 'ffd', 'fdu', 'fjq')
MIB = 1 << 20


def require_space(root, size):
    if shutil.disk_usage(root).free < size + 64 * MIB:
        raise SystemExit(f'not enough temporary space for {size:,} bytes plus 64 MiB headroom')


def cases(root, tools, quick, stream_largest):
    if tools.intersection(('fgrep', 'fawk')):
        # Four ten-byte records per cycle: one literal match and a sum of 81.
        block = (b'redhot,21\n' + b'sensor,20\n' * 3) * 25_000
        rows = root / 'rows'
        small = 1 if quick else 100
        for mb in (small, small * 10):
            stream = stream_largest and mb > small
            if not stream:
                require_space(root, mb * len(block))
                with rows.open('wb') as out:
                    for _ in range(mb):
                        out.write(block)
            cycles = mb * 25_000
            label = f'{mb} MB' + (' pipe' if stream else '')
            source = [] if stream else ['rows']
            if 'fgrep' in tools:
                yield label, ['fgrep', '-c', 'hot,', *source], f'{cycles}\n'.encode(), stream
            if 'fawk' in tools:
                yield label, ['fawk', '-F', ',', 'sum($2)', *source], f'{cycles * 81}\n'.encode(), stream
            if not stream_largest or stream:
                rows.unlink()

    if tools.intersection(('ffd', 'fdu')):
        require_space(root, 20 * MIB)
        groups = 1 if quick else 100
        paths = []
        total = 0
        for i in range(groups):
            sub = root / 'tree' / f'group{i:02}'
            sub.mkdir(parents=True)
            for j in range(1000):
                file = sub / f'item{j:03}.fire'
                if j == 0:
                    total += file.write_bytes(b'x' * (i + 1))
                else:
                    file.touch()
                if 'ffd' in tools:
                    paths.append(f'{file.relative_to(root)}\n'.encode())
        label = f'{groups * 1000:,} files'
        if 'ffd' in tools:
            yield label, ['ffd', '.fire', 'tree'], paths
        if 'fdu' in tools:
            yield label, ['fdu', 'tree'], f'{total} tree\n'.encode()

    if 'fjq' in tools:
        # 21 bytes per element including its comma, plus 11 bytes of framing.
        count = 1000 if quick else (MIB - 11) // 21
        names = [f'item{i:05}'.encode() for i in range(count)]
        data = b'{"items":[' + b','.join(b'{"name":"' + n + b'"}' for n in names) + b']}'
        require_space(root, len(data))
        (root / 'data').write_bytes(data)
        yield f'{len(data):,} B', ['fjq', '-r', '.items[].name', 'data'], b'\n'.join(names) + b'\n'


def measure(cmd, root, env, stream):
    if not stream:
        return subprocess.run(cmd, cwd=root, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=120)
    # Feed the same ten copies to every kit. Include the producer in wall time.
    with subprocess.Popen(['cat'] + ['rows'] * 10, cwd=root, env=env, stdout=subprocess.PIPE) as producer:
        try:
            result = subprocess.run(cmd, cwd=root, env=env, stdin=producer.stdout,
                                    capture_output=True, timeout=120)
        finally:
            producer.stdout.close()
        if producer.wait(timeout=5):
            raise SystemExit(f'{cmd[0]}: incomplete input stream')
        return result


def compare(root, kits, rounds, label, command, expected, stream=False):
    tool, *args = command
    samples = [[] for _ in kits]
    env = dict(os.environ, LC_ALL='C')
    for rnd in range(-2, rounds):
        for offset in range(len(kits)):
            i = (rnd + offset) % len(kits)
            cmd = [kits[i] / (tool + ('.exe' if os.name == 'nt' else '')), *args]
            start = perf_counter_ns()
            result = measure(cmd, root, env, stream)
            elapsed = (perf_counter_ns() - start) / 1e6
            if result.returncode or result.stderr:
                raise SystemExit(f'{cmd[0]} ({label}): status {result.returncode}, stderr {result.stderr[:500]!r}')
            output = result.stdout
            if tool == 'ffd':
                output = sorted(output.splitlines(keepends=True))
            if output != expected:
                raise SystemExit(f'{cmd[0]} ({label}): incorrect stdout')
            if rnd >= 0:
                samples[i].append(elapsed)
    times = list(map(median, samples))
    for i, ms in enumerate(times):
        print(f'{tool:5} {label:>13}  kit {i}  {ms:9.3f} ms  {times[0] / ms:6.2f}x', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kits', type=Path, nargs='+')
    parser.add_argument('--rounds', type=int, default=6, help='measured rounds (prefer a multiple of kit count)')
    parser.add_argument('--quick', action='store_true', help='use reduced fixtures')
    parser.add_argument('--stream-largest', action='store_true', help='pipe the larger text input via cat to save disk space')
    parser.add_argument('--only', choices=TOOLS, action='append', help='run only this tool (repeatable)')
    args = parser.parse_args()
    if args.stream_largest and not shutil.which('cat'):
        parser.error('--stream-largest requires cat')
    if len(args.kits) < 2 or args.rounds < 1:
        parser.error('supply at least two kit directories and a positive round count')
    kits = [path.resolve() for path in args.kits]
    tools = set(args.only or TOOLS)
    for i, kit in enumerate(kits):
        for tool in sorted(tools):
            exe = kit / (tool + ('.exe' if os.name == 'nt' else ''))
            if not exe.is_file() or not os.access(exe, os.X_OK):
                parser.error(f'not executable: {exe}')
        print(f'kit {i}: {kit}')
    print(f'Median of {args.rounds} rotating rounds after two warmups; includes startup and stdout. '
          'Speedup = kit 0 / kit time.', flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for case in cases(root, tools, args.quick, args.stream_largest):
            compare(root, kits, args.rounds, *case)


if __name__ == '__main__':
    main()
