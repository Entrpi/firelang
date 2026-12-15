"""Time checked native Bounce in batches. Python only builds and times processes."""

import os
from pathlib import Path
from statistics import median
from subprocess import check_output, run
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
FIRE = ROOT / ('firec.cmd' if os.name == 'nt' else 'fire')
ROUNDS, BATCH, EXPECTED = 9, 2000, 1331


def main():
    source = Path(__file__).with_suffix('.fire').read_text(encoding='utf-8')
    body, _, evaluation = source.partition('#eval')
    if evaluation.strip() != 'bounce()':
        raise SystemExit('expected one #eval bounce()')
    # Keep the benchmark body unchanged. Each invocation restarts the seed.
    program = body + f'''partial def batch(n: u64, sum: u64) : u64
  requires n <= {BATCH}
  requires sum <= ({BATCH} - n) * {EXPECTED}
:= if n = 0 then sum else
   let count := bounce();
   if count != {EXPECTED} then 0 else batch(n - 1, sum + count)

#eval batch({BATCH}, 0)
'''
    expected = f'batch({BATCH}, 0) = {BATCH * EXPECTED}'
    build = ROOT / '.fire-build'
    build.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='bounce-', dir=build) as tmp:
        src = Path(tmp) / 'batch.fire'
        exe = Path(tmp) / ('batch.exe' if os.name == 'nt' else 'batch')
        src.write_text(program, encoding='utf-8')
        run([FIRE, 'build', src, '--release', '-o', exe], check=True)
        times = []
        for i in range(ROUNDS + 1):
            start = perf_counter_ns()
            output = check_output([exe], text=True)
            elapsed = perf_counter_ns() - start
            if output.splitlines() != [expected]:
                raise SystemExit(f'expected {expected!r}, got {output!r}')
            if i:  # One untimed warm-up batch.
                times.append(elapsed)
    print(f'Bounce: {ROUNDS} rounds x {BATCH} runs; checksum/round = {BATCH * EXPECTED}')
    print('Wall ms/round:', ' '.join(f'{ns / 1e6:.3f}' for ns in times))
    print(f'Median: {median(times) / BATCH / 1e3:.3f} us/run (100 balls x 50 steps)')


if __name__ == '__main__':
    main()
