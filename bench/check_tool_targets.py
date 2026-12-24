#!/usr/bin/env python3
"""Every pure Fire tool compiles for every target.

The two backends lay out frames differently, so a tool can build on the machine
where it is written and be refused for another one, for example because a frame
is larger than the 4080 bytes that a function may have. This check compiles
each program of examples/tools/pure for every target and prints its largest
frame. The proofs of a program run once: proof_replay.py gives the same answers
to the other targets. (Without LD_PRELOAD, on macOS, every target runs its own.)

    python3 -B bench/check_tool_targets.py
    python3 -B bench/check_tool_targets.py --compiler OTHER/firec SOME.fire
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proof_replay import Replay  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ('macos-arm64', 'macos-x64', 'linux-arm64', 'linux-x64', 'linux-x64-v3', 'windows-x64', 'windows-arm64')
LIMIT = 4080
MAGIC = {'macos': b'\xcf\xfa\xed\xfe', 'linux': b'\x7fELF', 'windows': {'x64': b'\x64\x86', 'arm64': b'\x64\xaa'}}


def largest_frame(target, code):
    """The largest amount that a prologue takes from the stack pointer."""
    if 'x64' in target:  # push rbp; mov rbp, rsp; sub rsp, n
        short = [m[1][0] for m in re.finditer(rb'\x55\x48\x89\xe5\x48\x83\xec(.)', code, re.S)]
        return max(short + [struct.unpack('<I', m[1])[0] for m in re.finditer(rb'\x55\x48\x89\xe5\x48\x81\xec(.{4})', code, re.S)])
    words = struct.unpack(f'<{len(code) // 4}I', code[:len(code) // 4 * 4])
    return max(w >> 10 & 4095 for w in words if w & 0xffc003ff == 0xd10003ff)  # sub sp, sp, n


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('programs', nargs='*', type=Path, default=sorted((ROOT / 'examples/tools/pure').glob('*.fire')))
    parser.add_argument('--compiler', type=Path, default=ROOT / '.fire-build/firec')
    parser.add_argument('--answers', type=Path, metavar='DIR', help='keep the answers of Z3 here for the next run')
    args = parser.parse_args()
    if not args.programs:
        sys.exit('no programs')
    with tempfile.TemporaryDirectory(prefix='fire-tool-targets-') as scratch:
        if args.answers:
            args.answers.mkdir(parents=True, exist_ok=True)
        replay = Replay(args.answers or scratch)

        def build(job):
            program, target = job
            run = replay.compile(args.compiler.resolve(), [f'--{target}'], program.read_bytes(), program.stem)
            if run.returncode:
                return None, f'{program.stem} {target}: {run.stderr.decode(errors="replace").strip()[-300:]}'
            system, machine = target.split('-')[:2]
            magic = MAGIC[system] if system != 'windows' else MAGIC[system][machine]
            if not run.stdout.startswith(magic):
                return None, f'{program.stem} {target}: not an object file for this target'
            return largest_frame(target, run.stdout), None

        with ThreadPoolExecutor(len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else os.cpu_count()) as pool:
            # The first target of each program records its proofs.
            first = list(pool.map(build, [(p, TARGETS[0]) for p in args.programs]))
            rest = list(pool.map(build, [(p, t) for p in args.programs for t in TARGETS[1:]]))
    n, failures = len(TARGETS) - 1, []
    print(f'largest frame, of at most {LIMIT} bytes:')
    print(' ' * 8 + ''.join(f'{t:>15}' for t in TARGETS))
    for i, program in enumerate(args.programs):
        row = [first[i], *rest[i * n:(i + 1) * n]]
        print(f'{program.stem:8}' + ''.join(f'{"FAILS" if size is None else size:>15}' for size, _ in row))
        failures += [message for _, message in row if message]
    for message in failures:
        print(f'FAIL: {message}', file=sys.stderr)
    if failures:
        return 1
    print(f'PASS: {len(args.programs)} programs compile for {len(TARGETS)} targets')
    return 0


if __name__ == '__main__':
    sys.exit(main())
