#!/usr/bin/env python3
"""Exercise Fire's native provider adapters against deterministic loopback servers."""
import argparse
from pathlib import Path
import subprocess
import sys


SUITES = {'responses': [], 'interactions': [], 'anthropic': ['--restart'], 'codemode': [], 'swarm': [], 'auto_swarm': [], 'swarm_edit': []}


def main():
    parser = argparse.ArgumentParser(prog='firec code eval', description=__doc__)
    parser.add_argument('firec', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('suite', choices=['all', *SUITES], default='all', nargs='?')
    args = parser.parse_args()
    failed = []
    for name, options in SUITES.items():
        if args.suite not in ('all', name):
            continue
        print(f'Fire Code | {name} (offline)', flush=True)
        script = Path(__file__).with_name(f'eval_{name}.py')
        result = subprocess.run([sys.executable, '-I', '-B', script, args.firec, *options])
        if result.returncode:
            failed.append(name)
    if failed:
        sys.exit('Failed: ' + ', '.join(failed))
    print('All selected provider evals passed.')


if __name__ == '__main__':
    main()
