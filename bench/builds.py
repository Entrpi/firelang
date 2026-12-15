#!/usr/bin/env python3
"""Compare warm native build commands, not compiler internals or runtime speed.

    python3 bench/builds.py --rounds 6 --functions 1 32
    python3 bench/builds.py --release --functions 32

Each single-file program calls every helper with a fixed input. Only the last
helper changes. Optimizers may fold calls; scaling tests the cost of leaving
more source unchanged, not whether any particular function was reused.
"""
import argparse
from pathlib import Path
import platform
from statistics import median
import struct
import subprocess
import tempfile
from time import perf_counter_ns
from typing import NamedTuple, Optional

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / '.fire-build'


def sources(count, version):
    # The remainder bounds the addition even for arbitrary u64 arguments.
    offsets = [*range(1, count), 10000 + version]
    fire, rust, zig = [], [], ['const std = @import("std");']
    for i, offset in enumerate(offsets):
        expr = f'x % 1024 + {offset}'
        fire.append(f'def part{i}(x: u64) : u64 := {expr}')
        rust.append(f'fn part{i}(x: u64) -> u64 {{ {expr} }}')
        zig.append(f'fn part{i}(x: u64) u64 {{ return {expr}; }}')
    total = ' + '.join(f'part{i}(1027)' for i in range(count))
    fire.extend([f'def score() : u64 := {total}', '#eval score()'])
    rust.extend([f'fn score() -> u64 {{ {total} }}',
                 'fn main() { println!("score() = {}", score()); }'])
    zig.extend([f'fn score() u64 {{ return {total}; }}', r'''pub fn main(init: std.process.Init) !void {
    var buf: [64]u8 = undefined;
    const line = try std.fmt.bufPrint(&buf, "score() = {d}\n", .{score()});
    try std.Io.File.stdout().writeStreamingAll(init.io, line);
}'''])
    programs = {'Fire': fire, 'Cargo': rust, 'Zig': zig}
    expected = f'score() = {sum(offsets) + 3 * count}\n'.encode()
    return {k: '\n'.join(v) + '\n' for k, v in programs.items()}, expected


class Project(NamedTuple):
    folder: Path
    source: Path
    command: list
    binary: Optional[Path]


def projects(work, release):
    fire, cargo, zig = work / 'fire', work / 'cargo', work / 'zig'
    for folder in (fire, cargo, zig):
        (folder / 'src').mkdir(parents=True)
    manifest = '[package]\nname = "sample"\nversion = "0.1.0"\n'
    (fire / 'fire.toml').write_text(manifest + 'edition = "2026"\n')
    (cargo / 'Cargo.toml').write_text(manifest + 'edition = "2024"\n\n[workspace]\n')
    flags = ['--release'] if release else []
    return {
        'Fire': Project(fire, fire / 'src/main.fire', [ROOT / 'fire', 'build', *flags],
                        fire / 'target' / ('release' if release else 'dev') / 'sample'),
        'Cargo': Project(cargo, cargo / 'src/main.rs',
                         ['cargo', 'build', '--offline', '--target-dir', 'target', *flags],
                         cargo / 'target' / ('release' if release else 'debug') / 'sample'),
        'Zig': Project(zig, zig / 'src/main.zig',
                       ['zig', 'build-exe', 'src/main.zig', '--cache-dir', '.zig-cache',
                        *(['-O', 'fast'] if release else []), '--listen=-'], None),
    }


# Use the same native artifact cache as Zig 0.17's build runner. A direct
# -femit-bin=path relinks even on an untouched build; experimental -fincremental
# aborts on Darwin's MachO2 linker. Send one std.zig.Client update, then exit.
ZIG_REQUEST = struct.pack('<4I', 1, 0, 0, 0)


def zig_binary(folder, reply, noop):
    # std.zig.Server.Message: little-endian tag, payload length, payload.
    digest = None
    while reply:
        tag, size = struct.unpack_from('<II', reply)
        body, reply = reply[8:8 + size], reply[8 + size:]
        if tag == 1 and body != bytes(8):  # ErrorBundle: header, extra u32s, strings
            extra, _ = struct.unpack_from('<II', body)
            raise SystemExit(body[8 + 4 * extra:].replace(b'\0', b'\n').decode(errors='replace'))
        if tag == 2 and len(body) == 17:  # EmitDigest: flags and 16-byte digest
            if bool(body[0] & 1) != noop:
                raise SystemExit(f'Unexpected Zig cache result (expected cache hit: {noop})')
            digest = body[1:].hex()
    if not digest:
        raise SystemExit('No artifact from Zig; expected Zig 0.17 build protocol')
    return folder / '.zig-cache' / 'o' / digest / 'main'


def build(project, expected, noop=False):
    request = ZIG_REQUEST if project.binary is None else None
    start = perf_counter_ns()
    result = subprocess.run(project.command, cwd=project.folder, input=request,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    elapsed = (perf_counter_ns() - start) / 1e6
    if result.returncode:
        raise SystemExit(f'{project.command} exited {result.returncode}:\n'
                         + result.stderr.decode(errors='replace'))
    binary = project.binary or zig_binary(project.folder, result.stdout, noop)
    actual = subprocess.check_output([binary], cwd=project.folder, timeout=10)
    if actual != expected:
        raise SystemExit(f'{binary}: expected {expected!r}, got {actual!r}')
    return elapsed


def measure(work, count, rounds, release):
    tools = projects(work, release)
    samples = {(name, case): [] for name in tools for case in ('no-op', 'edit')}
    initial, expected = sources(count, 0)
    for name, project in tools.items():
        project.source.write_text(initial[name])
        build(project, expected)  # Untimed warm-up, including any bootstrap.
    order = list(tools)
    for version in range(1, rounds + 1):
        for name in order:  # No source, manifest or timestamp writes.
            samples[name, 'no-op'].append(build(tools[name], expected, noop=True))
        changed, expected = sources(count, version)
        for name in order:
            tools[name].source.write_text(changed[name])
            samples[name, 'edit'].append(build(tools[name], expected))
        order = order[1:] + order[:1]
    print('tool   case    median ms   samples (ms)')
    for (name, case), times in samples.items():
        print(f'{name:<6} {case:<6} {median(times):9.2f}   ' + ' '.join(f'{t:.2f}' for t in times))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rounds', type=int, default=6, help='paired samples per tool (default: 6)')
    parser.add_argument('--functions', type=int, nargs='+', default=[1], help='helper counts (default: 1)')
    parser.add_argument('--release', action='store_true', help='Fire/Cargo --release, Zig -O fast')
    args = parser.parse_args()
    if min(args.rounds, *args.functions) < 1:
        parser.error('rounds and functions must be positive')
    versions = [subprocess.check_output([tool, '--version'], text=True).strip()
                for tool in (ROOT / 'fire', 'cargo', 'rustc')]
    zig = subprocess.check_output(['zig', 'version'], text=True).strip()
    if not zig.startswith('0.17.'):
        parser.error('Zig 0.17 required for its native cache protocol')
    print(platform.system(), platform.machine(), *versions, f'zig {zig}', sep=' | ')
    print('Fire/Cargo release, Zig fast' if args.release else 'Fire/Cargo dev, Zig debug')
    print('Warm CLI wall time including linking when needed; excludes writes and output checks.')
    print('Profiles differ in proofs, optimization, debug info and libraries. Zig uses its build cache, not a daemon.')
    BUILD.mkdir(exist_ok=True)
    for count in args.functions:
        print(f'\n{count} helpers, one changed per round, {args.rounds} rounds', flush=True)
        with tempfile.TemporaryDirectory(dir=BUILD, prefix='builds-') as tmp:
            measure(Path(tmp), count, args.rounds, args.release)


if __name__ == '__main__':
    main()
