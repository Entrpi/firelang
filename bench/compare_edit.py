"""Run Fire's grid, pinned community Rust/Zig kernels and a tuned Zig SIMD control."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess as sp
import tempfile

import levenshtein as lev

SOURCES = {
    'rust/src/levenshtein.rs': 'c4fe9e569808d00d26b4529a11a616d8c4703b7027f4172bc9159a0046be52b8',
    'zig/levenshtein.zig': '5509443a116f21785203d98108523335a33474a1124facc8d9c43756da0cad1a',
}
ADAPTER = Path(__file__).with_name('edit_compare')


def output(*args):
    return sp.check_output(args, text=True).strip()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compile_community(tmp):
    cache = lev.BUILD / 'levenshtein'
    cache.mkdir(exist_ok=True)
    for source, want in SOURCES.items():
        name = Path(source).name
        saved = cache / f'{lev.REV}-{name}'
        raw = saved.read_bytes() if saved.exists() else sp.check_output(
            ['curl', '-qfsSL', '--max-time', '30', '--max-filesize', '32768', f'{lev.BASE}/{source}'])
        if hashlib.sha256(raw).hexdigest() != want:
            raise SystemExit(f'Unexpected digest for {source}')
        if not saved.exists():
            saved.write_bytes(raw)
        (tmp / name).write_bytes(raw)
    for name in ('entry.rs', 'entry.zig', 'Cargo.toml', 'Cargo.lock'):
        shutil.copy(ADAPTER / name, tmp / name)
    funcs = {}
    for mode in ('fast', 'safe'):
        dylib = tmp / f'{mode}.dylib'
        sp.run(['zig', 'build-lib', 'entry.zig', '-lc', '-dynamic', '-O', mode, '-fllvm',
                '-mcpu', 'native', f'-femit-bin={dylib}'], cwd=tmp, check=True)
        funcs[f'Zig {mode}'] = lev._kernel(ctypes.CDLL(str(dylib)), 'distances')
    target = lev.BUILD / 'edit-cargo'
    sp.run(['cargo', 'build', '--locked', '--release', '--target-dir', target],
           cwd=tmp, env=dict(os.environ, RUSTFLAGS='-C target-cpu=native'), check=True)
    rust = target / 'release/libedit_compare.dylib'
    funcs['Rust'] = lev._kernel(ctypes.CDLL(str(rust)), 'distances')
    return funcs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--metal', action='store_true', help='include separately labeled GPU runs')
    parser.add_argument('--baseline', action='store_true', help='also rebuild the generic Fire SIMD path')
    parser.add_argument('--rounds', type=int, help='defaults to two complete rotations')
    args = parser.parse_args()
    if args.rounds is not None and args.rounds < 1:
        parser.error('rounds must be positive')
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        parser.error('this comparison requires macOS arm64')
    if not (lev.BUILD / 'firec').exists():
        parser.error('bootstrap Fire first with ./bootstrap/build.sh --seed')
    files = ['.fire-build/firec', 'bench/grid.fire', 'runtime/distances.c', 'bench/levenshtein.py',
             'bench/levenshtein.zig', 'bench/compare_edit.py', 'bench/edit_compare/entry.rs',
             'bench/edit_compare/entry.zig', 'bench/edit_compare/Cargo.toml', 'bench/edit_compare/Cargo.lock']
    if args.metal:
        files.extend(['runtime/metal.m', 'bench/levenshtein.m'])
    if args.baseline:
        files.extend(['bootstrap/gridarm.fire', 'bench/climb_edit.py'])
    report = dict(cpu=output('sysctl', '-n', 'machdep.cpu.brand_string'), macOS=platform.mac_ver()[0],
                  zig=output('zig', 'version'), rust=output('rustc', '-V'),
                  clang=output('xcrun', 'clang', '--version').splitlines()[0],
                  source=lev.BASE, upstream_sha256=SOURCES, warmups=1,
                  local_sha256={f: sha(lev.ROOT / f) for f in files}, cases={})
    with tempfile.TemporaryDirectory(dir=lev.BUILD) as folder:
        tmp = Path(folder)
        funcs = compile_community(tmp)
        local = lev.build(tmp, neon=True, metal=args.metal)
        report['grid_object_sha256'] = sha(tmp / 'grid.o')
        if args.baseline:
            from climb_edit import build
            funcs['Fire NEON before'], report['generic_grid_sha256'] = build(tmp/'generic', 0)
            if report['generic_grid_sha256'] == report['grid_object_sha256']:
                raise SystemExit('Generic and installed objects match. Rebuild Fire before comparing.')
        for name in ['Fire scalar', 'Fire NEON', 'Zig SIMD', 'Fire+Metal']:
            if name in local:
                funcs[name] = local[name]
        report['rounds'] = args.rounds or 2 * len(funcs)
        for case in lev.INPUTS:
            data = lev.prepare(case)
            times = lev.measure(data, funcs, report['rounds'])
            medians = {k: median(v) for k, v in times.items()}
            report['cases'][case] = dict(ordered=data.ordered, words=data.count,
                                          corpus_sha256=lev.INPUTS[case][2], pairs=len(data.pairs),
                                          sum=sum(data.expected), minimum=min(data.expected),
                                          samples_ms=times, median_ms=medians)
            print(case, medians, flush=True)
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
