#!/usr/bin/env python3
"""Time three dependent native tool calls vs one local Code Mode invocation."""
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / '.fire-build'
ENV = dict(os.environ, FIRE_CODE_TOOLS=str(BUILD / 'tools'), FIRE_CODE_BASE=str(ROOT))
PROGRAM = ('let path := trim(ffd("config", "target.json")); '
           'emit(fnav("src", "around", trim(fjq(path, ".symbol"))))')


def run(cwd, *args):
    return subprocess.check_output([BUILD / 'code', *args], cwd=cwd, env=ENV)


def separate(cwd):
    def tool(name, **args):
        return run(cwd, 'tool', name, json.dumps(args))

    path = tool('ffd', path='config', pattern='target.json').decode().strip()
    symbol = tool('fjq', path=path, filter='.symbol').decode().strip()
    return tool('fnav', path='src', action='around', query=symbol)


def composed(cwd):
    return run(cwd, '--local', PROGRAM)


def main():
    subprocess.run([ROOT / 'fire', 'code', '--local', 'print(1)'], cwd=ROOT,
                   stdout=subprocess.DEVNULL, check=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
        cwd = Path(tmp)
        (cwd / 'config').mkdir()
        (cwd / 'config/target.json').write_text('{"symbol":"parse"}\n')
        (cwd / 'src').mkdir()
        (cwd / 'src/entry.fire').write_text('partial def parse(x: u64) : u64 := x\n'
                                            'partial def caller(x: u64) : u64 := parse(x)\n')
        times = {separate: [], composed: []}
        for i in range(12):
            results = {}
            for fn in (separate, composed) if i % 2 == 0 else (composed, separate):
                start = perf_counter_ns()
                results[fn] = fn(cwd)
                elapsed = perf_counter_ns() - start
                if i >= 2:
                    times[fn].append(elapsed / 1e6)
            if results[separate] != results[composed]:
                raise ValueError('Native and composed results differ')
            if not all(word in results[composed] for word in (b'parse', b'entry.fire')):
                raise ValueError('Missing expected symbol or source file')
    direct, combined = median(times[separate]), median(times[composed])
    print('ffd -> fjq -> fnav: identical output; 2 warmups, 10 measured pairs, no model')
    print(f'Median: 3 separate CLI calls {direct:.3f} ms; 1 composed call {combined:.3f} ms; '
          f'{direct / combined:.2f}x')


if __name__ == '__main__':
    main()
