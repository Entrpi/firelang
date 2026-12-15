"""Offline evolution of Fire Code's optional 4 KiB log preview. No model or shell."""
import argparse
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import time

# Run with -I; import only our trusted compiler and controller, never from the
# experiment directory, its archive, or the user's current directory.
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import archive
from fixtures import cases, features, retained
from policy import BASE, evaluate, identity, source
from syntax import FireError


def proposals(rng, population, seen, training):
    """Mutate a missed branch or cross two successful trees, keeping elites."""
    children = {}
    for _ in range(96):
        parent, hits = rng.choice(population)
        genes = list(parent)
        parents = [identity(parent)]
        if len(population) > 1 and rng.randrange(4) == 0:
            mate, _ = rng.choice(population)
            parents.append(identity(mate))
            genes = [rng.choice(pair) for pair in zip(parent, mate)]
        else:
            missed = [features(data, failed) for i, (data, failed, evidence) in enumerate(training)
                      if any((i, j) not in hits for j in range(len(evidence)))]
            if not missed:
                continue
            slot = rng.choice(missed)
            genes[slot] = rng.randint(1, 7)
        child = tuple(genes)
        if child not in seen:
            children[child] = parents
        if len(children) == 8:
            break
    return children


def gate(parent, child, training, holdout):
    # Strict improvement on both sets, not a net gain that hides regressions.
    return all(retained(parent, data) < retained(child, data) for data in (training, holdout))


def describe(table, data):
    return f'{len(retained(table, data))}/{sum(len(row[2]) for row in data)}'


def evolve(start, run_batch, args):
    rng = random.Random(args.seed)
    training = list(cases(False))
    initial = retained(start, training)
    population = [(start, initial)]
    seen = {start}
    report = dict(version=1, seed=args.seed, generations=args.generations, parent=identity(start),
                  initial=describe(start, training), trials=[])
    print(f'Parent: {identity(start)}  train {report["initial"]}')
    deadline = time.monotonic() + 45
    for step in range(1, args.generations + 1):
        if time.monotonic() >= deadline:
            raise ValueError('search time budget exhausted')
        batch = proposals(rng, population, seen, training)
        if not batch:
            break
        seen.update(batch)
        tables = run_batch(list(batch))
        for genes, table in zip(batch, tables):
            hits = retained(table, training)
            report['trials'].append(dict(generation=step, parents=batch[genes], id=identity(genes),
                                         genes=genes, train_hits=len(hits), lost=len(initial - hits)))
            if initial <= hits:
                population.append((genes, hits))
        population.sort(key=lambda pair: (-len(pair[1]), len(source(pair[0]))))
        population = population[:4]
        best, hits = population[0]
        print(f'Generation {step}: {len(batch)} checked; best train {describe(best, training)}')
        if len(hits) == sum(len(row[2]) for row in training):
            break
    # Only a single finalist faces held-out data. No mutation or ranking after this.
    best = population[0][0]
    holdout = list(cases(True))
    passed = gate(start, best, training, holdout)
    report.update(finalist=identity(best), train=describe(best, training),
                  holdout_before=describe(start, holdout), holdout_after=describe(best, holdout),
                  accepted=passed)
    print(f'Held-out evidence: {report["holdout_before"]} -> {report["holdout_after"]}')
    return report, best if passed else None


def main():
    cli = argparse.ArgumentParser(prog='./firec code lab', description=__doc__)
    actions = cli.add_subparsers(dest='action', required=True)
    search = actions.add_parser('evolve', help='run an offline, bounded search')
    search.add_argument('--seed', type=int, default=42)
    search.add_argument('--generations', type=int, choices=range(1, 13), default=6)
    search.add_argument('--from', dest='key', help='start from a reviewed candidate ID')
    for name in ('show', 'table'):
        command = actions.add_parser(name, help='recheck and print source' if name == 'show' else 'recheck and print dispatch table')
        command.add_argument('key')
    args = cli.parse_args()
    if args.action == 'evolve' and not 0 <= args.seed < 2**32:
        cli.error('seed must fit u32')
    node = shutil.which('node')
    solver = shutil.which('z3')
    if not node or not solver:
        cli.error('Node 24 and Z3 are required')
    node = str(Path(node).resolve())
    solver_dir = str(Path(solver).absolute().parent)
    os.environ.clear()
    os.environ['PATH'] = solver_dir + ':/usr/bin:/bin'
    os.umask(0o077)
    folder = archive.directory()
    try:
        with tempfile.TemporaryDirectory(prefix='fire-lab-', dir='/private/tmp') as work:
            os.chdir(work)
            start = BASE if args.key is None else archive.load(folder, args.key)
            tables = evaluate([BASE, start] if start != BASE else [BASE], node, work)
            if args.key is not None:
                if not gate(tables[0], tables[-1], list(cases(False)), list(cases(True))):
                    raise ValueError('policy cannot beat the balanced preview without regression')
            if args.action == 'evolve':
                report, winner = evolve(start, lambda batch: evaluate(batch, node, work), args)
                archive.save(folder, report, winner)
                if winner is None:
                    print('No qualifying improvement. Nothing promoted.')
                else:
                    print(f'Candidate: {identity(winner)} (inactive)')
                    print(source(winner), end='')
            elif args.action == 'show':
                print(source(start), end='')
                print('Balanced -> candidate (evidence retained):')
                for label, held in [('train', False), ('held-out', True)]:
                    data = list(cases(held))
                    print(f'  {label}: {describe(BASE, data)} -> {describe(start, data)}')
            else:
                print(''.join(map(str, tables[-1])))
    finally:
        os.close(folder)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, FireError, RuntimeError, subprocess.SubprocessError) as exc:
        message = 'isolated check failed or timed out' if isinstance(exc, subprocess.SubprocessError) else str(exc)
        sys.exit(f'Fire Code lab: {message}')
