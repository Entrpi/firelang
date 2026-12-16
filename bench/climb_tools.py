"""Compare extracted portable kits on the existing Fire fixtures, without downloads.

Pass the baseline followed by one or more candidate directories. The search
selects independently per command. Only the final choice sees the extra cases.
"""
import argparse
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

from tools_blood import canonical, digest, extra, normalized


def compare(root, case, parent, trial, rounds):
    tool, *args = case['commands']['fire']
    samples = [[], []]
    for i in range(-2, rounds):
        for slot in ((0, 1) if i % 2 == 0 else (1, 0)):
            cmd = [(parent, trial)[slot] / tool, *args]
            start = perf_counter_ns()
            result = subprocess.run(cmd, cwd=root, stdin=subprocess.DEVNULL,
                                    capture_output=True, timeout=30, check=True)
            elapsed = (perf_counter_ns() - start) / 1e6
            if result.stderr or digest(normalized(result.stdout, case['normalize'])) != case['expected_sha256']:
                raise SystemExit(f"{cmd[0]}: incorrect result for {case['name']}")
            if i >= 0:
                samples[slot].append(elapsed)
    old, new = map(median, samples)
    print(f"{tool:5} {parent.name} {old:8.3f} ms -> {trial.name} {new:8.3f} ms "
          f"{old / new:5.2f}x  {case['name']}", flush=True)
    return new / old


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidates', type=Path, nargs='+')
    parser.add_argument('--rounds', type=int, default=10)
    args = parser.parse_args()
    if args.rounds < 2 or args.rounds % 2:
        parser.error('use a positive even number of rounds to balance order')
    baseline = args.baseline.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        winners = {}
        print('Selection: require at least 3% lower median time. Includes process startup.')
        for case in canonical(root):
            parent = baseline
            for path in args.candidates:
                trial = path.resolve()
                if compare(root, case, parent, trial, args.rounds) <= .97:
                    parent = trial
            winners[case['fire']] = parent
        print('Selected:', ', '.join(f'{k}={v.name}' for k, v in winners.items()))
        print('Separate workloads vs baseline (report only, no reselection):')
        for case in extra(root):
            winner = winners[case['fire']]
            if winner != baseline:
                compare(root, case, baseline, winner, args.rounds)


if __name__ == '__main__':
    main()
