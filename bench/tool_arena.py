"""Apple Silicon: portable binaries vs native Fire, Blood and reference tools."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shutil
import signal
from statistics import median
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tools_blood as fixtures

ROLES = ('portable', 'native', 'blood', 'reference')
# Balance every position, including the first launch, in groups of four.
ORDERS = [ROLES[i:] + ROLES[:i] for i in range(4)]


def tiny(root):
    (root / 'one').mkdir()
    (root / 'one/a.fire').write_bytes(b'x')
    (root / 'line').write_bytes(b'fn x\n')
    (root / 'value').write_bytes(b'{"name":"x"}')
    (root / 'row').write_bytes(b'x,1\n')
    task = fixtures.task
    return [task('One line', ['fgrep', '-c', 'fn ', 'line'],
                 ['rg', '--no-config', '-F', '-c', 'fn ', 'line'], b'1\n'),
            task('One filename', ['ffd', '.fire', 'one'],
                 ['fd', '-s', '-H', '-I', '-t', 'f', '-F', '.fire', 'one'], b'one/a.fire\n'),
            task('One file size', ['fdu', 'one'], ['gdu', '-sb', 'one'], b'1 one\n', 'size'),
            task('One key', ['fjq', '-r', '.name', 'value'], ['jq', '-r', '.name', 'value'], b'x\n'),
            task('One row', ['fawk', '-F,', 'sum($2)', 'row'],
                 ['awk', '-F,', '{s+=$2} END {print s}', 'row'], b'1\n')]


def scale_tree(root):
    # Same counts as the published bfd and macOS bdu runs, not their data.
    # Use mostly empty files to bound disk use. Directory metadata dominates.
    paths = []
    total = 0
    for part, count in [('subset', 141620), ('more', 373809 - 141620)]:
        for i in range(count):
            if i % 512 == 0:
                if shutil.disk_usage(root).free < 480 * 2**20:
                    raise SystemExit('Not enough free space for the tree benchmark')
                folder = f'corpus/{part}/d{i // 512:04}'
                (root / folder).mkdir(parents=True)
            path = f'{folder}/f{i:06}.txt'
            data = b'x' * (i % 4096 + 1) if i % 100 == 0 else b''
            (root / path).write_bytes(data)
            if part == 'subset':
                total += len(data)
            paths.append(path.encode())
    return [fixtures.task('List 373,809 files', ['ffd', '', 'corpus'],
                          ['fd', '-H', '-I', '-t', 'f', '', 'corpus'],
                          b'\n'.join(sorted(paths)) + b'\n', 'sorted-lines'),
            fixtures.task('Sum logical sizes of 141,620 files', ['fdu', 'corpus/subset'],
                          ['gdu', '-sb', 'corpus/subset'], f'{total} corpus/subset\n'.encode(), 'size')]


def scale_log(root):
    # 100,000 blocks of 30 variable-width records, 2,697 bytes per block.
    if shutil.disk_usage(root).free < 750 * 2**20:
        raise SystemExit('Not enough free space for the log benchmark')
    block = bytearray()
    total = 0
    for i in range(30):
        value = (37 * i + 11) % 1000
        total += value
        row = f'2026-01-01T00:00:{i:02}Z,server-{i},{value},GET /api/v1/items/{i}?key='.encode()
        block.extend(row.ljust(75 + i - (i < 18), b'x') + b'\n')
    assert len(block) == 2697
    with (root / 'access.csv').open('wb') as log:
        chunk = block * 100
        for _ in range(1000):
            log.write(chunk)
    return [fixtures.task('Sum third field of 269.7 MB CSV', ['fawk', '-F,', 'sum($3)', 'access.csv'],
                          ['awk', '-F,', '{s+=$3} END {print s}', 'access.csv'],
                          f'{total * 100000}\n'.encode())]


def measure(cmd):
    # wait4 collects one child's peak RSS (bytes on Darwin). Keep the watchdog
    # outside timed waits: Popen.wait(timeout=...) can add polling latency.
    start = perf_counter_ns()
    with sp.Popen(cmd, stdout=sp.PIPE) as proc:
        raw = proc.stdout.read()
        _, status, usage = os.wait4(proc.pid, 0)
        elapsed = (perf_counter_ns() - start) / 1e6
        proc.returncode = os.waitstatus_to_exitcode(status)
    if proc.returncode:
        raise SystemExit(f'{Path(cmd[0]).name}: exit {proc.returncode}')
    return raw, elapsed, usage.ru_maxrss


def worker():
    plan = json.loads(Path('plan.json').read_text())
    paths = plan['paths']
    for case in plan['cases']:
        cmds = {role: [paths[c[0]], *c[1:]] for role, c in case['commands'].items()}
        samples = {key: [] for key in ROLES}
        for i in range(-2, plan['rounds']):
            for role in ORDERS[i % 4]:
                signal.alarm(30)
                raw, ms, peak = measure(cmds[role])
                signal.alarm(0)
                if fixtures.digest(fixtures.normalized(raw, case['normalize'])) != case['expected_sha256']:
                    raise SystemExit(f"{case['name']} {role}: output mismatch ({len(raw)} bytes)")
                if i >= 0:
                    samples[role].append([ms, peak])
        print(json.dumps(samples), flush=True)


def run(root, args):
    fixtures.binaries(root, args.archives)
    bindir = root / 'bin'
    for tool in fixtures.RELEASES:
        name = 'f' + tool[1:]
        shutil.copyfile(args.portable / name, bindir / ('portable-' + name))
        (bindir / ('portable-' + name)).chmod(0o500)
    paths = {p.name: str(p) for p in bindir.iterdir()}
    versions = {name: version for name, (version, _) in fixtures.RELEASES.items()}
    versions['Fire'] = (fixtures.ROOT / 'VERSION').read_text().strip()
    for name in ('rg', 'fd', 'gdu', 'jq', 'awk'):
        path = shutil.which(name)
        if not path:
            raise SystemExit(f'{name} required (gdu is GNU coreutils du)')
        paths[name] = str(Path(path).resolve())
        versions[name] = sp.check_output([path, '--version'], text=True).splitlines()[0]
    cases = []
    groups = [('tiny', tiny), ('core', fixtures.canonical), ('extra', fixtures.extra)]
    if args.scale:
        groups = [(args.scale, scale_tree if args.scale == 'tree' else scale_log)]
    for group, generate in groups:
        if group == 'extra' and args.core_only:
            continue
        for case in generate(root):
            cmds = case['commands']
            cmds['native'] = cmds.pop('fire')
            cmds['portable'] = ['portable-' + case['fire'], *cmds['native'][1:]]
            if case['fire'] == 'fdu':
                # gdu -sb counts exactly the regular file bytes on these trees.
                # Check its answer as strictly as the other tools' answers.
                cmds['reference'] = ['gdu', '-sb', cmds['native'][1]]
                case['reference'] = 'gdu'
            case['group'] = group
            cases.append(case)
    # The worker runs from the fixture directory, with no network access.
    shutil.copyfile(fixtures.__file__, root / 'tools_blood.py')
    plan = dict(paths=paths, cases=cases, rounds=args.rounds)
    rows = fixtures.sandbox(root, plan, __file__)
    if len(rows) != len(cases):
        raise SystemExit('Incomplete results')
    print('Median ms / peak MiB:', *ROLES)
    for case, row in zip(cases, rows):
        case['samples_ms_rss_bytes'] = values = json.loads(row)
        case['medians'] = med = {k: list(map(median, zip(*v))) for k, v in values.items()}
        for command in case['commands'].values():
            if len(command) > 100:
                command[-2530:] = ['<2,530 generated files in creation order>']
        print(case['group'], case['fire'], *[f'{med[k][0]:.3f}/{med[k][1]/2**20:.2f}' for k in ROLES], case['name'])
    sizes = {k: Path(p).stat().st_size for k, p in paths.items()}
    print('Executable bytes:', sizes)
    return dict(utc=datetime.now(timezone.utc).isoformat(), os=platform.mac_ver()[0],
                chip=sp.check_output(['sysctl', '-n', 'machdep.cpu.brand_string'], text=True).strip(),
                versions=versions, rounds=args.rounds, warmups=2, orders=ORDERS, sizes=sizes,
                sha256={k: fixtures.digest(Path(p).read_bytes()) for k, p in paths.items()}, cases=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('portable', type=Path, help='extracted macOS arm64 standalone tools')
    parser.add_argument('--archives', type=Path, help='local pinned Blood archives instead of downloads')
    parser.add_argument('--rounds', type=int, default=12)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--core-only', action='store_true')
    mode.add_argument('--scale', choices=['tree', 'log'], help='only run these Blood-sized synthetic fixtures')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    if args.out is None:
        suffix = '-' + args.scale if args.scale else ''
        args.out = fixtures.ROOT / f'dist/bench/tool-arena{suffix}.json'
    if platform.system() != 'Darwin' or platform.machine() != 'arm64' or args.rounds < 4 or args.rounds % 4:
        parser.error('requires Apple Silicon macOS and a positive multiple of four rounds')
    with tempfile.TemporaryDirectory(dir=fixtures.ROOT / '.fire-build', prefix='arena-') as tmp:
        report = run(Path(tmp).resolve(), args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    if sys.argv[1:] == ['--worker']:
        worker()
    else:
        main()
