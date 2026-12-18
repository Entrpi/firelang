"""Time the five Fire utilities against Metal on native Linux AArch64 (Docker container)."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess as sp
import sys
import tarfile
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TOOLS = ('fgrep', 'fawk', 'ffd', 'fdu', 'fjq')
METAL_MAP = {
    'fgrep': 'lgrep',
    'fawk': 'lfields',
    'ffd': 'lfind',
    'fdu': 'ldu',
    'fjq': 'ljson',
}
SCALE_WARMUPS = 2
STANDARD_WARMUPS = 3
MIB = 1 << 20


def digest(data):
    return hashlib.sha256(data).hexdigest()


def normalized(raw, mode):
    if mode == 'sorted-lines':
        if not raw.endswith(b'\n'):
            raise ValueError('missing newline')
        return b'\n'.join(sorted(raw[:-1].split(b'\n'))) + b'\n'
    if mode == 'size':
        return raw.replace(b'\t', b' ', 1)
    return raw


def metal_scale_command(fire):
    tool, *args = fire
    if tool == 'fgrep':
        return ['lgrep', '-F', *args[1:]]
    if tool == 'fawk':
        return ['lfields', '-d', ',', 'sum', '2']
    if tool == 'ffd':
        return ['lfind', '-P', 'tree', '-type', 'f', '-name', '*.fire']
    if tool == 'fdu':
        return ['ldu', '-s', '-b', 'tree']
    if tool == 'fjq':
        return ['ljson', 'raw', 'name']
    raise SystemExit(f'Unknown tool {tool}')


def measure(cmd, cwd, env, stdin_path=None, stream=False):
    if stream:
        with sp.Popen(['cat'] + ['rows'] * 10, cwd=cwd, env=env, stdout=sp.PIPE) as producer:
            try:
                result = sp.run(cmd, cwd=cwd, env=env, stdin=producer.stdout,
                                capture_output=True, timeout=120)
            finally:
                producer.stdout.close()
            if producer.wait(timeout=5):
                raise SystemExit(f'{cmd[0]}: incomplete input stream')
            return result
    if stdin_path:
        with (cwd / stdin_path).open('rb') as fh:
            return sp.run(cmd, cwd=cwd, env=env, stdin=fh, capture_output=True, timeout=120)
    return sp.run(cmd, cwd=cwd, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=120)


def build_cases_in_container(work_root, selected_tools, scale_only, standard_only, quick):
    cases = []

    if not standard_only:
        scale_dir = work_root / 'scale'
        scale_dir.mkdir(parents=True, exist_ok=True)
        if selected_tools.intersection(('fgrep', 'fawk')):
            block = (b'redhot,21\n' + b'sensor,20\n' * 3) * 25_000
            rows = scale_dir / 'rows'
            small = 1 if quick else 100
            mb_list = (small, small * 10)
            with rows.open('wb') as out:
                for _ in range(small):
                    out.write(block)
            for mb in mb_list:
                stream = mb > small
                cycles = mb * 25_000
                if 'fgrep' in selected_tools:
                    name = 'Count matching lines in a 1 GB pipe' if stream else 'Count matching lines in 100 MB'
                    src = [] if stream else ['rows']
                    expected = f'{cycles}\n'.encode()
                    cases.append(dict(
                        group='Scale', name=name, subdir='scale', fire='fgrep', metal='lgrep',
                        commands=dict(fire=['fgrep', '-c', 'hot,', *src],
                                      metal=['lgrep', '-F', '-c', 'hot,', *src]),
                        stdin=dict(fire=None, metal=None), stream=stream, normalize='bytes',
                        expected_sha256=digest(expected), cleanup='rows' if stream else None,
                    ))
                if 'fawk' in selected_tools:
                    name = 'Sum a column from a 1 GB pipe' if stream else 'Sum a column of 100 MB'
                    expected = f'{cycles * 81}\n'.encode()
                    cases.append(dict(
                        group='Scale', name=name, subdir='scale', fire='fawk', metal='lfields',
                        commands=dict(fire=['fawk', '-F', ',', 'sum($2)'],
                                      metal=['lfields', '-d', ',', 'sum', '2']),
                        stdin=dict(fire=None if stream else 'rows',
                                   metal=None if stream else 'rows'),
                        stream=stream, normalize='bytes',
                        expected_sha256=digest(expected),
                        cleanup='rows' if stream else None,
                    ))

        if selected_tools.intersection(('ffd', 'fdu')):
            groups = 1 if quick else 100
            paths = []
            total = 0
            for i in range(groups):
                sub = scale_dir / 'tree' / f'group{i:02}'
                sub.mkdir(parents=True)
                for j in range(1000):
                    f = sub / f'item{j:03}.fire'
                    if j == 0:
                        total += f.write_bytes(b'x' * (i + 1))
                    else:
                        f.touch()
                    if 'ffd' in selected_tools:
                        paths.append(f'{f.relative_to(scale_dir)}\n'.encode())
            if 'ffd' in selected_tools:
                cases.append(dict(
                    group='Scale', name=f'Find {groups * 1000:,} files', subdir='scale',
                    fire='ffd', metal='lfind',
                    commands=dict(fire=['ffd', '.fire', 'tree'],
                                  metal=['lfind', '-P', 'tree', '-type', 'f', '-name', '*.fire']),
                    stdin=dict(fire=None, metal=None), stream=False, normalize='sorted-lines',
                    expected_sha256=digest(normalized(b''.join(paths), 'sorted-lines')),
                    cleanup=None,
                ))
            if 'fdu' in selected_tools:
                cases.append(dict(
                    group='Scale', name=f'Sum logical sizes of {groups * 1000:,} files', subdir='scale',
                    fire='fdu', metal='ldu',
                    commands=dict(fire=['fdu', 'tree'], metal=['ldu', '-s', '-b', 'tree']),
                    stdin=dict(fire=None, metal=None), stream=False, normalize='size',
                    expected_sha256=digest(f'{total} tree\n'.encode()),
                    cleanup=None,
                ))

        if 'fjq' in selected_tools:
            count = 1000 if quick else (MIB - 11) // 21
            names = [f'item{i:05}'.encode() for i in range(count)]
            data = b'{"items":[' + b','.join(b'{"name":"' + n + b'"}' for n in names) + b']}'
            ndjson = b'\n'.join(b'{"name":"' + n + b'"}' for n in names) + b'\n'
            (scale_dir / 'data').write_bytes(data)
            (scale_dir / 'data.ndjson').write_bytes(ndjson)
            expected = b'\n'.join(names) + b'\n'
            cases.append(dict(
                group='Scale', name=f'Extract {count:,} names from 1 MiB of JSON', subdir='scale',
                fire='fjq', metal='ljson',
                commands=dict(fire=['fjq', '-r', '.items[].name'], metal=['ljson', 'raw', 'name']),
                stdin=dict(fire='data', metal='data.ndjson'), stream=False, normalize='bytes',
                expected_sha256=digest(expected), cleanup='scale',
            ))

    if not scale_only:
        std_dir = work_root / 'std'
        std_dir.mkdir(parents=True, exist_ok=True)
        # Canonical 5 workloads
        if selected_tools.intersection(('fgrep',)):
            (std_dir / 'lines').write_bytes((b'fn compute(x)\n' + b'let variable = 42\n' * 3) * 65536)
            cases.append(dict(
                group='Fire', name='Count matching lines in 262,144 lines', subdir='std',
                fire='fgrep', metal='lgrep',
                commands=dict(fire=['fgrep', '-c', 'fn ', 'lines'],
                              metal=['lgrep', '-F', '-c', 'fn ', 'lines']),
                stdin=dict(fire=None, metal=None), stream=False, normalize='bytes',
                expected_sha256=digest(b'65536\n'), cleanup=None,
            ))
        if selected_tools.intersection(('ffd', 'fdu')):
            paths = []
            for i in range(24):
                sub = std_dir / 'tree' / f'group{i:02}'
                sub.mkdir(parents=True)
                for j in range(50):
                    f = sub / f'item{j:02}.fire'
                    f.write_bytes(b'x' * (j + 1))
                    paths.append(str(f.relative_to(std_dir)).encode())
            if 'ffd' in selected_tools:
                cases.append(dict(
                    group='Fire', name='List 1,200 matching files', subdir='std',
                    fire='ffd', metal='lfind',
                    commands=dict(fire=['ffd', '.fire', 'tree'],
                                  metal=['lfind', '-P', 'tree', '-type', 'f', '-name', '*.fire']),
                    stdin=dict(fire=None, metal=None), stream=False, normalize='sorted-lines',
                    expected_sha256=digest(normalized(b'\n'.join(paths) + b'\n', 'sorted-lines')),
                    cleanup=None,
                ))
            if 'fdu' in selected_tools:
                cases.append(dict(
                    group='Fire', name='Sum logical sizes of 1,200 files', subdir='std',
                    fire='fdu', metal='ldu',
                    commands=dict(fire=['fdu', 'tree'], metal=['ldu', '-s', '-b', 'tree']),
                    stdin=dict(fire=None, metal=None), stream=False, normalize='size',
                    expected_sha256=digest(b'30600 tree\n'), cleanup=None,
                ))
        if 'fjq' in selected_tools:
            keys = [f'item{i:05}' for i in range(12000)]
            (std_dir / 'data').write_text('{"items":[' + ','.join('{"name":"' + k + '"}' for k in keys) + ']}')
            (std_dir / 'data.ndjson').write_text('\n'.join('{"name":"' + k + '"}' for k in keys) + '\n')
            cases.append(dict(
                group='Fire', name='Extract 12,000 JSON strings', subdir='std',
                fire='fjq', metal='ljson',
                commands=dict(fire=['fjq', '-r', '.items[].name'], metal=['ljson', 'raw', 'name']),
                stdin=dict(fire='data', metal='data.ndjson'), stream=False, normalize='bytes',
                expected_sha256=digest(('\n'.join(keys) + '\n').encode()), cleanup=None,
            ))
        if 'fawk' in selected_tools:
            (std_dir / 'rows').write_bytes(b'sensor,21\nsensor,20\n' * 100000)
            cases.append(dict(
                group='Fire', name='Sum a column of 200,000 rows', subdir='std',
                fire='fawk', metal='lfields',
                commands=dict(fire=['fawk', '-F', ',', 'sum($2)'], metal=['lfields', '-d', ',', 'sum', '2']),
                stdin=dict(fire='rows', metal='rows'), stream=False, normalize='bytes',
                expected_sha256=digest(b'4100000\n'), cleanup=None,
            ))

        # Extra 9 workloads
        if 'fgrep' in selected_tools:
            names = []
            for i in range(2530):
                path = f'src/dir{i // 100:02}/unit{i:04}.rs'
                sub = std_dir / path
                sub.parent.mkdir(parents=True, exist_ok=True)
                sub.write_bytes(b'// ordinary line of text\n' * (22 + i % 73) + b'fn run() {}\n' +
                                b'let value = 1;\n' * (10 + i % 48))
                names.append(path)
            for desc, flags, pattern, suffix in [
                ('Print literal matches', [], 'fn ', ':fn run() {}'),
                ('List matching paths', ['-l'], 'fn', ''),
                ('Count matches per file', ['-c'], 'fn', ':1'),
            ]:
                expected = ''.join(f'{path}{suffix}\n' for path in names).encode()
                cases.append(dict(
                    group='Extra', name=f'{desc} in 2,530 files', subdir='std',
                    fire='fgrep', metal='lgrep',
                    commands=dict(fire=['fgrep', *flags, pattern, *names],
                                  metal=['lgrep', '-F', *flags, pattern, *names]),
                    stdin=dict(fire=None, metal=None), stream=False, normalize='sorted-lines',
                    expected_sha256=digest(normalized(expected, 'sorted-lines')), cleanup=None,
                ))
            (std_dir / 'large').write_bytes((std_dir / 'lines').read_bytes() * 16)
            cases.append(dict(
                group='Extra', name='Count matching lines in 4,194,304 lines', subdir='std',
                fire='fgrep', metal='lgrep',
                commands=dict(fire=['fgrep', '-c', 'fn ', 'large'],
                              metal=['lgrep', '-F', '-c', 'fn ', 'large']),
                stdin=dict(fire=None, metal=None), stream=False, normalize='bytes',
                expected_sha256=digest(b'1048576\n'), cleanup=None,
            ))

        if selected_tools.intersection(('ffd', 'fdu')):
            jpg = []
            size = 0
            for i in range(12000):
                ext = 'jpg' if i % 6 == 0 else 'txt'
                path = f'mixed/d{i // 100:03}/item{i:05}.{ext}'
                f = std_dir / path
                f.parent.mkdir(parents=True, exist_ok=True)
                count = i % 161 + 1
                f.write_bytes(b'x' * count)
                size += count
                if ext == 'jpg':
                    jpg.append(path)
            if 'ffd' in selected_tools:
                cases.append(dict(
                    group='Extra', name='Find 2,000 JPGs in 12,000 files', subdir='std',
                    fire='ffd', metal='lfind',
                    commands=dict(fire=['ffd', '.jpg', 'mixed'],
                                  metal=['lfind', '-P', 'mixed', '-type', 'f', '-name', '*.jpg']),
                    stdin=dict(fire=None, metal=None), stream=False, normalize='sorted-lines',
                    expected_sha256=digest(normalized(('\n'.join(jpg) + '\n').encode(), 'sorted-lines')),
                    cleanup=None,
                ))
            if 'fdu' in selected_tools:
                cases.append(dict(
                    group='Extra', name='Sum logical sizes of 12,000 files', subdir='std',
                    fire='fdu', metal='ldu',
                    commands=dict(fire=['fdu', 'mixed'], metal=['ldu', '-s', '-b', 'mixed']),
                    stdin=dict(fire=None, metal=None), stream=False, normalize='size',
                    expected_sha256=digest(f'{size} mixed\n'.encode()), cleanup=None,
                ))

        if 'fjq' in selected_tools:
            keys = [f'user{i:05}' for i in range(20000)]
            objs = [{'user': {'name': key, 'id': i}} for i, key in enumerate(keys)]
            (std_dir / 'nested').write_text(json.dumps(objs, separators=(',', ':')))
            (std_dir / 'nested.ndjson').write_text(
                '\n'.join(json.dumps(o, separators=(',', ':')) for o in objs) + '\n'
            )
            cases.append(dict(
                group='Extra', name='Extract 20,000 nested names from one array', subdir='std',
                fire='fjq', metal='ljson',
                commands=dict(fire=['fjq', '-r', '.[].user.name'],
                              metal=['ljson', 'raw', 'user.name']),
                stdin=dict(fire='nested', metal='nested.ndjson'), stream=False, normalize='bytes',
                expected_sha256=digest(('\n'.join(keys) + '\n').encode()), cleanup=None,
            ))

        if 'fawk' in selected_tools:
            (std_dir / 'log').write_bytes(b'north 11 21\nsouth 40 20\n' * 500000)
            cases.append(dict(
                group='Extra', name='Print first field of 1,000,000 rows', subdir='std',
                fire='fawk', metal='lfields',
                commands=dict(fire=['fawk', '{print $1}'], metal=['lfields', '-w', 'pick', '1']),
                stdin=dict(fire='log', metal='log'), stream=False, normalize='bytes',
                expected_sha256=digest(b'north\nsouth\n' * 500000), cleanup=None,
            ))
            cases.append(dict(
                group='Extra', name='Sum third field of 1,000,000 rows', subdir='std',
                fire='fawk', metal='lfields',
                commands=dict(fire=['fawk', 'sum($3)'], metal=['lfields', '-w', 'sum', '3']),
                stdin=dict(fire='log', metal='log'), stream=False, normalize='bytes',
                expected_sha256=digest(b'20500000\n'), cleanup=None,
            ))

    return cases


def worker_main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument('--only', choices=TOOLS, action='append')
    parser.add_argument('--scale-only', action='store_true')
    parser.add_argument('--standard-only', action='store_true')
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--scale-rounds', type=int, default=6)
    parser.add_argument('--standard-rounds', type=int, default=12)
    args = parser.parse_args(argv)

    root = Path('/tmp/fire-metal-bench')
    bin_dir = root / 'bin'
    work_root = root / 'work'
    shutil.rmtree(work_root, ignore_errors=True)
    work_root.mkdir(parents=True)
    env = {'PATH': '/bin:/usr/bin', 'LC_ALL': 'C', 'HOME': str(root)}
    paths = {p.name: str(p) for p in bin_dir.iterdir()}

    selected_tools = set(args.only or TOOLS)
    cases = build_cases_in_container(work_root, selected_tools, args.scale_only, args.standard_only, args.quick)

    results = []
    scale_cleaned = False
    for case in cases:
        if not scale_cleaned and case['group'] != 'Scale':
            shutil.rmtree(work_root / 'scale', ignore_errors=True)
            scale_cleaned = True
        cwd = work_root / case['subdir']
        warmups = SCALE_WARMUPS if case['group'] == 'Scale' else STANDARD_WARMUPS
        rounds = args.scale_rounds if case['group'] == 'Scale' else args.standard_rounds
        samples = {'fire': [], 'metal': []}
        for i in range(-warmups, rounds):
            for role in ('fire', 'metal') if i % 2 == 0 else ('metal', 'fire'):
                tool, *cmd_args = case['commands'][role]
                cmd = [paths[tool], *cmd_args]
                start = perf_counter_ns()
                res = measure(cmd, cwd, env, stdin_path=case['stdin'][role], stream=case['stream'])
                elapsed = (perf_counter_ns() - start) / 1e6
                out = normalized(res.stdout, case['normalize'])
                if res.returncode or res.stderr or digest(out) != case['expected_sha256']:
                    raise SystemExit(
                        f"{case['name']} / {role} ({tool}): status {res.returncode}, "
                        f"stdout {out[:120]!r}, stderr {res.stderr[:240]!r}"
                    )
                if i >= 0:
                    samples[role].append(elapsed)

        med = {k: median(v) for k, v in samples.items()}
        ratio = med['metal'] / med['fire']
        row = dict(case)
        row.pop('cleanup', None)
        row['samples_ms'] = samples
        row['medians_ms'] = med
        row['metal_over_fire'] = ratio
        for c in row['commands'].values():
            if len(c) > 100:
                c[-2530:] = ['<2,530 generated source paths in creation order>']
        print(
            f"[{row['group']:5}] {row['fire']:5} | {row['name']:44} | Fire {med['fire']:8.3f} ms | "
            f"Metal {med['metal']:8.3f} ms | Metal/Fire {ratio:5.2f}x",
            file=sys.stderr, flush=True,
        )
        results.append(row)

    wins = sum(1 for r in results if r['medians_ms']['fire'] < r['medians_ms']['metal'])
    uname = ' '.join(platform.uname()[:3])
    payload = dict(
        python=platform.python_version(),
        os=uname,
        arch=platform.machine(),
        nproc=os.cpu_count(),
        utc=datetime.now(timezone.utc).isoformat(),
        scale_rounds=args.scale_rounds,
        scale_warmups=SCALE_WARMUPS,
        standard_rounds=args.standard_rounds,
        standard_warmups=STANDARD_WARMUPS,
        wins=wins,
        total=len(results),
        cases=results,
    )
    print(json.dumps(payload), flush=True)


def run_host(args):
    if not args.skip_build:
        sp.run(['/bin/sh', 'examples/tools/build_linux.sh'], cwd=ROOT, check=True)
    fire_bin = (ROOT / args.fire_bin).resolve()
    metal_bin = (ROOT / args.metal_bin).resolve()

    hashes = {'firec': digest((ROOT / '.fire-build/firec').read_bytes())}
    sizes = {}
    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode='w') as tar:
        for t in TOOLS:
            fp = fire_bin / t
            mp = metal_bin / METAL_MAP[t]
            for p in (fp, mp):
                if not p.is_file() or not os.access(p, os.X_OK):
                    raise SystemExit(f'Missing executable: {p}')
            for p, arc in ((fp, f'bin/{t}'), (mp, f'bin/{METAL_MAP[t]}')):
                data = p.read_bytes()
                hashes[p.name] = digest(data)
                sizes[p.name] = len(data)
                info = tarfile.TarInfo(arc)
                info.size = len(data)
                info.mode = 0o755
                tar.addfile(info, io.BytesIO(data))
        script_bytes = Path(__file__).read_bytes()
        s_info = tarfile.TarInfo('tools_metal.py')
        s_info.size = len(script_bytes)
        s_info.mode = 0o644
        tar.addfile(s_info, io.BytesIO(script_bytes))

    worker_flags = [
        '--scale-rounds', str(args.scale_rounds),
        '--standard-rounds', str(args.standard_rounds),
    ]
    for t in (args.only or ()):
        worker_flags.extend(['--only', t])
    if args.scale_only:
        worker_flags.append('--scale-only')
    if args.standard_only:
        worker_flags.append('--standard-only')
    if args.quick:
        worker_flags.append('--quick')

    sh_cmd = (
        'mkdir -p /tmp/fire-metal-bench && tar -C /tmp/fire-metal-bench -xf - && '
        'exec python3 -u /tmp/fire-metal-bench/tools_metal.py --worker '
        + ' '.join(worker_flags)
    )
    proc = sp.run(
        ['docker', 'run', '--rm', '-i', '--platform', 'linux/arm64', args.image, 'sh', '-c', sh_cmd],
        input=tar_buf.getvalue(), stdout=sp.PIPE, timeout=600, check=True,
    )
    data = json.loads(proc.stdout.decode())
    data['versions'] = {'Fire': (ROOT / 'VERSION').read_text().strip(), 'Metal': 'master'}
    data['binary_sha256'] = hashes
    data['binary_bytes'] = sizes
    data['host_chip'] = sp.check_output(['sysctl', '-n', 'machdep.cpu.brand_string']).decode().strip()
    print(f"\nSummary: Fire faster on {data['wins']}/{data['total']} workloads.", flush=True)
    if args.out:
        out = Path(args.out)
        if not out.is_absolute():
            out = ROOT / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2) + '\n')
        print(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fire-bin', type=Path, default=Path('.fire-build/tools-linux-arm64'))
    parser.add_argument('--metal-bin', type=Path, default=Path('.fire-build/metal-arm64/bin'))
    parser.add_argument('--image', default='fire-metal-run:arm64')
    parser.add_argument('--skip-build', action='store_true')
    parser.add_argument('--only', choices=TOOLS, action='append')
    parser.add_argument('--scale-only', action='store_true')
    parser.add_argument('--standard-only', action='store_true')
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--scale-rounds', type=int, default=6)
    parser.add_argument('--standard-rounds', type=int, default=12)
    parser.add_argument('--out', default='dist/bench/Fire-vs-Metal.json')
    args = parser.parse_args()
    if args.scale_rounds < 2 or args.scale_rounds % 2:
        parser.error('--scale-rounds must be a positive even number')
    if args.standard_rounds < 2 or args.standard_rounds % 2:
        parser.error('--standard-rounds must be a positive even number')
    run_host(args)


if __name__ == '__main__':
    if '--worker' in sys.argv[1:]:
        idx = sys.argv.index('--worker')
        worker_main(sys.argv[idx + 1:])
    else:
        main()
