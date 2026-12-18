"""Time the five Fire utilities against Sweat 1.1.1 on all 21 Apple Silicon workloads."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import scale_tools
import tools_blood

ROOT = tools_blood.ROOT
TOOLS = scale_tools.TOOLS
SCALE_WARMUPS = 2
STANDARD_WARMUPS = 3
NORMALIZE = {'ffd': 'sorted-lines', 'fdu': 'size'}


def pkg_config_env():
    env = dict(os.environ)
    extra = [
        '/opt/nanobrew/prefix/lib/pkgconfig',
        '/opt/nanobrew/prefix/opt/z3/lib/pkgconfig',
        '/opt/homebrew/lib/pkgconfig',
    ]
    existing = [p for p in env.get('PKG_CONFIG_PATH', '').split(':') if p]
    merged = existing + [p for p in extra if p not in existing and Path(p).is_dir()]
    if merged:
        env['PKG_CONFIG_PATH'] = ':'.join(merged)
    return env


def build_fire_and_stage(root, sweat_bin):
    build = root / 'build'
    out = root / 'bin'
    out.mkdir()
    for sub in ['harness/base.fire', '.fire-build/firec']:
        (build / sub).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / sub, build / sub)
    shutil.copytree(ROOT / 'examples/tools', build / 'examples/tools')
    sp.run([build / 'examples/tools/build.sh'], cwd=build, env=pkg_config_env(), check=True)
    hashes = {'firec': tools_blood.digest((build / '.fire-build/firec').read_bytes())}
    for fire in TOOLS:
        sweat = 's' + fire[1:]
        shutil.copy2(build / '.fire-build/tools' / fire, out / fire)
        src_sweat = sweat_bin / sweat
        if not src_sweat.is_file() or not os.access(src_sweat, os.X_OK):
            raise SystemExit(f'Missing executable Sweat binary: {src_sweat}')
        shutil.copy2(src_sweat, out / sweat)
        (out / sweat).chmod(0o500)
        hashes[fire] = tools_blood.digest((out / fire).read_bytes())
        hashes[sweat] = tools_blood.digest((out / sweat).read_bytes())
    return hashes


def sweat_scale_command(fire):
    tool, *args = fire
    source = ['rows'] if args[-1] == 'rows' else []
    return {
        'fgrep': ['sgrep', '-F', '-c', 'hot,', *source],
        'fawk': ['sawk', '-F', ',', '{s+=$2} END {print s}', *source],
        'ffd': ['sfd', '-H', '-I', '-t', 'f', '-e', 'fire', '.', 'tree'],
        'fdu': ['sdu', '-sb', 'tree'],
        'fjq': ['sjq', *args],
    }[tool]


def sweat_standard_command(fire, reference):
    sweat = 's' + fire[0][1:]
    if sweat == 'sdu':
        return [sweat, '-sb', fire[1]]
    return [sweat, *[a for a in reference[1:] if a != '--no-config']]


def worker():
    plan = json.loads(Path('plan.json').read_text())
    env = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'HOME': str(HERE)}
    paths = plan['paths']
    for tool in TOOLS:
        sweat = 's' + tool[1:]
        if sweat in paths:
            out = sp.check_output([paths[sweat], '--version'], timeout=5).decode().splitlines()[0]
            if not out.startswith(f'{sweat} '):
                raise SystemExit(f'Unexpected version for {sweat}: {out}')
    warmups = plan['warmups']
    rounds = plan['rounds']
    root_dir = Path.cwd()
    for case in plan['cases']:
        os.chdir(root_dir / case['subdir'])
        samples = {'fire': [], 'sweat': []}
        for i in range(-warmups, rounds):
            for role in ('fire', 'sweat') if i % 2 == 0 else ('sweat', 'fire'):
                tool, *args = case['commands'][role]
                cmd = [paths[tool], *args]
                start = perf_counter_ns()
                if case['stream']:
                    result = scale_tools.measure(cmd, Path('.'), env, True)
                else:
                    result = sp.run(cmd, capture_output=True, timeout=120)
                elapsed = (perf_counter_ns() - start) / 1e6
                output = tools_blood.normalized(result.stdout, case['normalize'])
                if result.returncode or result.stderr or tools_blood.digest(output) != case['expected_sha256']:
                    raise SystemExit(
                        f"{case['name']} / {role} ({tool}): status {result.returncode}, "
                        f"stdout {output[:80]!r}, stderr {result.stderr[:200]!r}"
                    )
                if i >= 0:
                    samples[role].append(elapsed)
        print(json.dumps(samples), flush=True)


def run_cases(root, args):
    hashes = build_fire_and_stage(root, args.sweat_bin.resolve())
    for module in (scale_tools, tools_blood):
        shutil.copyfile(module.__file__, root / Path(module.__file__).name)
    paths = {p.name: str(p) for p in (root / 'bin').iterdir()}
    paths['cat'] = '/bin/cat'
    rg_bin = shutil.which('rg')
    if not rg_bin:
        raise SystemExit('ripgrep (rg) is required for sandbox setup')
    paths['rg'] = str(Path(rg_bin).resolve())

    versions = {'Fire': (ROOT / 'VERSION').read_text().strip()}
    for tool in TOOLS:
        sweat = 's' + tool[1:]
        versions[sweat] = sp.check_output([paths[sweat], '--version']).decode().splitlines()[0]

    selected_tools = set(args.only or TOOLS)
    all_cases = []

    if not args.standard_only:
        scale_dir = root / 'scale'
        scale_dir.mkdir()
        scale_names = {
            ('fgrep', '100 MB'): 'Count matching lines in 100 MB',
            ('fgrep', '1000 MB pipe'): 'Count matching lines in a 1 GB pipe',
            ('fawk', '100 MB'): 'Sum a column of 100 MB',
            ('fawk', '1000 MB pipe'): 'Sum a column from a 1 GB pipe',
            ('ffd', '100,000 files'): 'Find 100,000 files',
            ('fdu', '100,000 files'): 'Sum logical sizes of 100,000 files',
            ('fjq', '1,048,562 B'): 'Extract 49,931 names from 1 MiB of JSON',
        }
        for label, fire, expected, *stream in scale_tools.cases(scale_dir, selected_tools, args.quick, True):
            normalize = NORMALIZE.get(fire[0], 'bytes')
            if isinstance(expected, list):
                expected = b''.join(expected)
            name = scale_names.get((fire[0], label), f'{fire[0]} {label}')
            case = dict(
                group='Scale',
                name=name,
                label=label,
                subdir='scale',
                fire=fire[0],
                sweat='s' + fire[0][1:],
                commands=dict(fire=fire, sweat=sweat_scale_command(fire)),
                stream=any(stream),
                normalize=normalize,
                expected_sha256=tools_blood.digest(tools_blood.normalized(expected, normalize)),
            )
            line, = tools_blood.sandbox(
                root,
                dict(cases=[case], paths=paths, rounds=args.scale_rounds, warmups=SCALE_WARMUPS),
                __file__,
            )
            case['samples_ms'] = samples = json.loads(line)
            case['medians_ms'] = med = {k: median(v) for k, v in samples.items()}
            case['sweat_over_fire'] = med['sweat'] / med['fire']
            print(
                f"[Scale] {fire[0]:5} | {case['name']:44} | Fire {med['fire']:8.3f} ms | "
                f"Sweat {med['sweat']:8.3f} ms | Sweat/Fire {case['sweat_over_fire']:5.2f}x",
                flush=True,
            )
            all_cases.append(case)
        shutil.rmtree(scale_dir)

    if not args.scale_only:
        std_dir = root / 'std'
        std_dir.mkdir()
        raw_std = tools_blood.canonical(std_dir) + tools_blood.extra(std_dir)
        std_cases = []
        for c in raw_std:
            if c['fire'] not in selected_tools:
                continue
            std_cases.append(
                dict(
                    group=c['group'],
                    name=c['name'],
                    subdir='std',
                    fire=c['fire'],
                    sweat='s' + c['fire'][1:],
                    commands=dict(
                        fire=c['commands']['fire'],
                        sweat=sweat_standard_command(c['commands']['fire'], c['commands']['reference']),
                    ),
                    stream=False,
                    normalize=c['normalize'],
                    expected_sha256=c['expected_sha256'],
                )
            )
        if std_cases:
            rows = tools_blood.sandbox(
                root,
                dict(cases=std_cases, paths=paths, rounds=args.standard_rounds, warmups=STANDARD_WARMUPS),
                __file__,
            )
            for case, row in zip(std_cases, rows):
                case['samples_ms'] = samples = json.loads(row)
                case['medians_ms'] = med = {k: median(v) for k, v in samples.items()}
                case['sweat_over_fire'] = med['sweat'] / med['fire']
                for cmd in case['commands'].values():
                    if len(cmd) > 100:
                        cmd[-2530:] = ['<2,530 generated source paths in creation order>']
                print(
                    f"[{case['group']:5}] {case['fire']:5} | {case['name']:44} | Fire {med['fire']:8.3f} ms | "
                    f"Sweat {med['sweat']:8.3f} ms | Sweat/Fire {case['sweat_over_fire']:5.2f}x",
                    flush=True,
                )
                all_cases.append(case)

    wins = sum(1 for c in all_cases if c['medians_ms']['fire'] < c['medians_ms']['sweat'])
    print(f"\nSummary: Fire faster on {wins}/{len(all_cases)} workloads.", flush=True)
    return dict(
        python=platform.python_version(),
        os='macOS ' + platform.mac_ver()[0],
        chip=sp.check_output(['sysctl', '-n', 'machdep.cpu.brand_string']).decode().strip(),
        utc=datetime.now(timezone.utc).isoformat(),
        scale_rounds=args.scale_rounds,
        scale_warmups=SCALE_WARMUPS,
        standard_rounds=args.standard_rounds,
        standard_warmups=STANDARD_WARMUPS,
        versions=versions,
        binary_sha256=hashes,
        wins=wins,
        total=len(all_cases),
        cases=all_cases,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sweat-bin', type=Path, default=ROOT / '.fire-build/sweat-1.1.1/bin')
    parser.add_argument('--only', choices=TOOLS, action='append', help='run only this tool (repeatable)')
    parser.add_argument('--scale-only', action='store_true')
    parser.add_argument('--standard-only', action='store_true')
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--scale-rounds', type=int, default=6)
    parser.add_argument('--standard-rounds', type=int, default=12)
    parser.add_argument('--out', type=Path, default=ROOT / 'dist/bench/Fire-vs-Sweat.json')
    args = parser.parse_args()
    if args.scale_rounds < 2 or args.scale_rounds % 2:
        parser.error('--scale-rounds must be a positive even number')
    if args.standard_rounds < 2 or args.standard_rounds % 2:
        parser.error('--standard-rounds must be a positive even number')
    if (platform.system(), platform.machine()) != ('Darwin', 'arm64'):
        parser.error('requires Apple Silicon macOS')
    with tempfile.TemporaryDirectory(prefix='fire-sweat.') as temp:
        data = run_cases(Path(temp).resolve(), args)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(data, indent=2) + '\n')
        print(args.out)


if __name__ == '__main__':
    if sys.argv[1:] == ['--worker']:
        worker()
    else:
        main()
