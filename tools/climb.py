"""One Fire compiler generation at a time. No proposed program runs here."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import climb_github as hub
from climb_github import require
from climb_trial import INPUTS

RULE = 'select-leaf'
TARGET = 'macos-arm64'
BITS = (1, 2, 4)


def encode(steps):
    data = dict(v=1, target=TARGET, rule=RULE, inputs=INPUTS, steps=list(steps))
    return (json.dumps(data, separators=(',', ':'))+'\n').encode('ascii')


def decode(data):
    require(0 < len(data) <= hub.MAX_BYTES, 'invalid recipe length')
    recipe = json.loads(data.decode('ascii'))
    require(isinstance(recipe, dict), 'expected a recipe')
    steps = recipe.get('steps')
    require(isinstance(steps, list) and 1 <= len(steps) <= 7, 'invalid lineage length')
    previous = 0
    seen = {0}
    for mask in steps:
        require(type(mask) is int and 1 <= mask <= 7 and mask not in seen and
                previous ^ mask in BITS, 'each step must flip exactly one bit without revisiting a policy')
        seen.add(mask)
        previous = mask
    require(data == encode(steps), 'noncanonical or stale challenge recipe')
    return tuple(steps)


def read_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as handle:
        require(stat.S_ISREG(os.fstat(fd).st_mode), 'expected a regular recipe file')
        return decode(handle.read(hub.MAX_BYTES+1))


def measure(masks):
    ids = sorted(set(masks))
    require(ids and all(type(m) is int and m in range(8) for m in ids), 'invalid trial')
    command = ['/usr/bin/python3', '-ISB', str(HERE/'climb_trial.py'), *map(str, ids)]
    print('Rebuilding and testing policies '+', '.join(map(str, ids))+' from the C seed…',
          file=sys.stderr, flush=True)
    result = subprocess.check_output(command, cwd=HERE.parent, stdin=subprocess.DEVNULL,
                                     env={'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LC_ALL':'C'}, timeout=480)
    report = json.loads(result)
    rows = report['scores']
    require(report['inputs'] == INPUTS and set(rows) == set(map(str, ids)), 'incomplete trial')
    for row in rows.values():
        require(row['passed'] == 352 and all(type(row[k]) is int and row[k] > 0
                for k in ('total','route','stamps')) and row['total'] == row['route']+row['stamps'],
                'invalid trial result')
    return {int(k): v for k,v in rows.items()}


def better(new, old):
    return (new['total'] < old['total'] and new['route'] <= old['route']
            and new['stamps'] <= old['stamps'])


def verify(steps, scores):
    prev = 0
    for m in steps:
        require(better(scores[m], scores[prev]), f'policy {m} fails strict improvement over {prev}')
        prev = m
    return prev


def result(steps, measurements, status, **details):
    lineage = (0,)+steps
    return dict(status=status, rule=RULE, inputs=INPUTS, target=TARGET,
                steps=list(steps), totals=[measurements[m]['total'] for m in lineage],
                checks_per_compiler=352, digest=sha256(encode(steps)).hexdigest() if steps else None,
                **details)


def advance(steps, scores, bits=BITS):
    parent = verify(steps, scores)
    candidates = [parent ^ bit for bit in bits]
    eligible = [m for m in candidates if better(scores[m], scores[parent])]
    winner = min(eligible, key=lambda m: (scores[m]['total'], m)) if eligible else None
    lineage = steps+(winner,) if winner is not None else steps
    return result(lineage, scores, 'improved' if eligible else 'no improvement',
                  parent=parent, candidates=candidates, scores=scores)


def number(text):
    require(re.fullmatch('[1-9][0-9]{0,8}', text), 'expected a GitHub pull request number')
    return int(text)


def board():
    hub.identity()
    proposals, rejected, rows = [], [], []
    for n in hub.discover():
        try:
            data, meta = hub.fetch(n)
            steps = decode(data)
            if meta['state'] in ('open','merged'):
                proposals.append((steps,meta))
        except ValueError as exc:
            rejected.append(dict(pr=n, reason=str(exc)))
    scores = measure(range(8)) if proposals else {}
    for steps, meta in proposals:
        try:
            verify(steps, scores)
            rows.append(result(steps, scores, 'verified', **meta))
        except ValueError as exc:
            rejected.append(dict(pr=meta['pr'], reason=str(exc)))
    rows.sort(key=lambda r: (r['totals'][-1], len(r['steps']), r['steps'], r['pr']))
    return dict(verified=rows, rejected=rejected), scores


def run(args):
    if args.action == 'board':
        return board()[0]
    if args.action in ('verify', 'fetch'):
        hub.identity()
        data, meta = hub.fetch(number(args.pr), getattr(args, 'head', None), getattr(args, 'base', None))
        steps = decode(data)
        if args.action == 'fetch':
            return data
    elif args.action == 'verify-file':
        steps, meta = read_file(args.file), {}
    else:
        return step(args)
    scores = measure((0,)+steps)
    verify(steps, scores)
    return result(steps, scores, 'verified', scores=scores, **meta)


def step(args):
    require(not args.fork or args.push, '--fork requires --push')
    require(not (args.recipe and args.push), 'choose either --recipe or --push')
    steps, prior, scores = (), None, None
    if args.source == 'best':
        ranking, scores = board()
        require(ranking['verified'], 'no verified proposals; start a new climb with fire climb step')
        prior = ranking['verified'][0]
        steps = tuple(prior['steps'])
    elif args.source:
        hub.identity()
        data, prior = hub.fetch(number(args.source))
        steps = decode(data)
    bits = (args.bit,) if args.bit else BITS
    parent = steps[-1] if steps else 0
    if scores is None:
        scores = measure([0, *steps, *(parent ^ b for b in bits)])
    report = advance(steps, scores, bits)
    if prior:
        report.update(parent_pr=prior['pr'], parent_head=prior['head'])
    if report['status'] != 'improved':
        require(not args.recipe, 'no improving recipe to export')
        return report
    data = encode(report['steps'])
    if args.recipe:
        return data
    if args.push:
        if prior:
            source, _ = hub.fetch(prior['pr'], prior['head'])
            require(source == encode(steps), 'parent recipe changed')
        # The publisher receives only fresh validated results, never a user file.
        report.update(hub.submit(data, report.get('parent_pr'), args.fork))
    return report


def parse(argv):
    parser = argparse.ArgumentParser(prog='fire climb', description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest='action', required=True)
    search = commands.add_parser('step', help='test one generation locally', allow_abbrev=False)
    search.add_argument('--from', dest='source', metavar='PR|best', help='continue an unmerged or merged proposal')
    search.add_argument('--bit', type=int, choices=BITS, help='partition the search by switch')
    search.add_argument('--push', action='store_true', help='open one private data-only draft if improved')
    search.add_argument('--fork', help='write to an existing private fork owned by this account')
    search.add_argument('--recipe', action='store_true', help='output only canonical data for offline replay')
    commands.add_parser('board', help='rebuild and rank recent proposals')
    commands.add_parser('verify', help='reproduce a GitHub proposal').add_argument('pr')
    commands.add_parser('verify-file', help='reproduce an offline recipe').add_argument('file')
    fetch = commands.add_parser('fetch', help='inspect a pinned PR tree and emit unscored recipe bytes')
    fetch.add_argument('pr')
    fetch.add_argument('--head', required=True, type=hub.oid)
    fetch.add_argument('--base', required=True, type=hub.oid)
    return parser.parse_args(argv)


if __name__ == '__main__':
    try:
        value = run(parse(sys.argv[1:]))
        if isinstance(value, bytes):
            sys.stdout.buffer.write(value)
        else:
            print(json.dumps(value, separators=(',', ':')))
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        sys.exit(f'fire climb: {exc}')
