"""Bounded, archive-based evolution of checked Fire map schedules, not source code."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from tempfile import NamedTemporaryFile


def setting(name, default, limit):
    value = os.getenv(name, str(default))
    if not value.isascii() or not value.isdecimal() or len(value) > 10 or not 1 <= int(value) <= limit:
        raise SystemExit(f'firec evolve: {name} must be in 1..{limit}')
    return int(value)


GENERATIONS = setting('FIRE_EVOLVE_GENERATIONS', 3, 8)
SEED = setting('FIRE_EVOLVE_SEED', 42, 2**32 - 1)


def load_parents(path, choices, max_radius):
    # History is advice only. Never load code, commands, filenames or fitness
    # from disk. Rebuild and remeasure even the previous champion.
    try:
        if not path.is_file() or path.stat().st_size > 2**20:
            return
        history = json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        return
    if not isinstance(history, dict) or not isinstance(history.get('parents'), list):
        return
    for record in history['parents'][:3]:
        if not isinstance(record, dict):
            continue
        genes, radius = record.get('plan'), record.get('radius')
        if (isinstance(genes, str) and len(genes) == len(choices) and
                all(g in options for g, options in zip(genes, choices)) and
                type(radius) is int and 1 <= radius <= max_radius):
            yield genes, radius


def save_history(path, history):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as tmp:
        json.dump(history, tmp, indent=2)
        tmp.write('\n')
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def search(obj, machine, choices, candidates, times, incumbent, admit, race):
    mutable = [i for i, options in enumerate(choices) if len(options) > 1]
    if not mutable:
        print('firec evolve: no alternate backends; keeping', incumbent)
        return incumbent
    key = sha256(machine + obj.read_bytes()).hexdigest()
    root = Path(__file__).resolve().parents[1]
    path = root / '.fire-build' / 'evolution' / (key + '.json')
    rng = Random(SEED)
    max_radius = min(4, len(mutable))
    archive = {}
    children = Counter()
    print(f'firec evolve: seed={SEED}, up to {GENERATIONS} generations, {len(mutable)} mutable maps')

    def remember(name, ratio, radius, parents):
        archive[name] = dict(plan=candidates[name][0], radius=radius, parents=parents, relative_time=ratio)
        children.update(parents)

    for name, ms in times.items():
        remember(name, ms / times[incumbent], 1, [])

    # Compare every cohort with the same reference to reduce drift between
    # generations. Keep slower correct branches available as stepping stones.
    def evaluate(cohort):
        scores = race([incumbent, *cohort], 3)
        for name, (radius, parents) in cohort.items():
            ratio = scores[name] / scores[incumbent]
            remember(name, ratio, radius, parents)
            lineage = '+'.join(parents) or 'history'
            print(f'  {name} <- {lineage}  radius={radius}  {ratio:.3f}x tune time', flush=True)

    recalled = {}
    for i, (plan, radius) in enumerate(load_parents(path, choices, max_radius)):
        name = f'prior{i}'
        if admit(name, plan):
            recalled[name] = radius, []
    if recalled:
        evaluate(recalled)

    def fitness(name):
        return archive[name]['relative_time']

    for generation in range(1, GENERATIONS + 1):
        ranked = sorted(archive, key=fitness)
        # Bias towards fast, less explored ancestors without dropping the rest.
        weights = [1 / ((rank + 1) * (children[name] + 1)) for rank, name in enumerate(ranked)]
        cohort = {}
        for attempt in range(48):
            parent = ranked[0] if attempt == 0 else rng.choices(ranked, weights)[0]
            parents = [parent]
            genes = list(archive[parent]['plan'])
            if len(ranked) > 1 and len(mutable) > 1 and rng.random() < 0.5:
                other = rng.choice([n for n in ranked if n != parent])
                cut = rng.choice(mutable[1:])
                genes[cut:] = archive[other]['plan'][cut:]
                parents.append(other)
            # The mutation radius itself is inherited, perturbed and selected.
            radius = max(1, min(max_radius, archive[parent]['radius'] + rng.choice((-1, 0, 1))))
            for i in rng.sample(mutable, radius):
                genes[i] = rng.choice([g for g in choices[i] if g != genes[i]])
            name = f'g{generation}_{len(cohort) + 1}'
            if admit(name, ''.join(genes)):
                cohort[name] = radius, parents
                if len(cohort) == 3:
                    break
        if not cohort:
            break
        evaluate(cohort)

    ranked = sorted((n for n in archive if n not in times), key=fitness)
    selected = incumbent
    final = {}
    if ranked:
        # Fresh, interleaved confirmation, not the fastest noisy search sample.
        challenger = ranked[0]
        final = race(list(dict.fromkeys(['auto', incumbent, challenger])), 6)
        if final[challenger] <= 0.97 * min(final[incumbent], final['auto']):
            selected = challenger
        print('  confirmation (ms):', ', '.join(f'{n}={ms:.2f}' for n, ms in final.items()))
    # Revisit high performers and a distinct exploratory branch on the next run.
    survivors = ranked[:2]
    if len(ranked) > 2:
        survivors.append(rng.choice(ranked[2:]))
    save_history(path, dict(seed=SEED, tuned=incumbent, selected=selected, confirmation_ms=final,
                            archive=archive, parents=[archive[n] for n in survivors]))
    print(f'firec evolve: selected {selected}; {len(archive)} validated plans; {path.relative_to(root)}')
    return selected
