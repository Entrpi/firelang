"""Select an ARM64 lowering policy for two Fire functions, using real compiler builds.

Run python3 -B film/evolution_trial.py on arm64 macOS with a trusted Fire checkout.
The agent supplied a conditional-select rule and three switches. A mutation toggles
one switch. Compilers must pass the frozen tests before they can compete on code
size. Each round evaluates all single-toggle children of the previous winner.
"""
from difflib import unified_diff
import json
from pathlib import Path
import platform
import tempfile

import compiler_trial as trial

FIRE = getattr(trial, 'FIRE', trial.ROOT)
OUTPUT = FIRE/'.fire-build'/'compiler-generations.json'
EXAMPLES = {
    'route': ('before_eight.fire', 'route(11) = 10'),
    'stamps': ('stamps.fire', 'stamps(25) = 2'),
}
# Test only the shape of each arm. Never inspect a benchmark's name or numbers.
SHAPES = (
    ('two parameters', 'cell(yes) = 5 && cell(no) = 5'),
    ('mixed', '(cell(yes) = 5 && cell(no) != 5) || (cell(yes) != 5 && cell(no) = 5)'),
    ('two literals', 'cell(yes) != 5 && cell(no) != 5'),
)


def changed_files(folder, patch, base):
    scratch = folder/'bootstrap'
    scratch.mkdir()
    for src in (FIRE/'bootstrap').glob('*.fire'):
        (scratch/src.name).write_bytes(src.read_bytes())
    if trial.bundle(scratch) != base:
        raise RuntimeError('Fire changed during the copy')
    trial.command('/usr/bin/patch', '-f', '-F', '0', '-p1', data=patch, cwd=folder)
    return {p.name: p.read_bytes() for p in sorted(scratch.glob('*.fire'))}


def mutate(patched, mask):
    """Restrict the supplied rule without altering its semantic eligibility checks."""
    anchor = b'  let a := selectSource(yes, 9);'
    files = patched.copy()
    original = files['leaf.fire']
    pos = original.index(anchor)
    insert_at = original.rindex(b'  let bind := leafParams', 0, pos)
    guard = ''.join(f'  if {condition} then false else\n'
                    for i, (_,condition) in enumerate(SHAPES) if not mask & (1 << i))
    files['leaf.fire'] = original[:insert_at] + guard.encode() + original[insert_at:]
    return files


def selected_patch(files):
    lines = []
    for name in ('generate.fire', 'leaf.fire'):
        path = 'bootstrap/' + name
        lines += unified_diff((FIRE/path).read_text().splitlines(keepends=True),
                              files[name].decode().splitlines(keepends=True),
                              fromfile='a/'+path, tofile='b/'+path)
    return ''.join(lines)


def build(folder, code):
    obj = trial.command(trial.INSTALLED, '--system', data=code)
    exe = trial.link(folder, 'compiler', obj, 'compiler')
    if trial.command(exe, '--system', data=code) != obj:
        raise RuntimeError('Self-rebuild gave a different object')
    return exe, trial.digest(obj)


def validate(folder, compiler, reference, tests):
    passed = 0
    for name, source, expected, must_match in tests:
        obj = trial.command(compiler, data=source)
        if must_match and obj != trial.command(reference, data=source):
            raise RuntimeError('Fallback changed for '+name)
        exe = trial.link(folder, name, obj)
        if trial.command(exe).decode().splitlines() != expected:
            raise RuntimeError('Answer mismatch in '+name)
        passed += len(expected)
    return passed


def evaluate(folder, number, code, sources, tests):
    """Every genotype uses the same machine, tests and identical benchmark bytes."""
    folder.mkdir()
    compiler, obj_sha = build(folder, code)
    result = dict(mask=number, source_sha256=trial.digest(code), object_sha256=obj_sha,
                  self_rebuild_identical=True)
    bad = sources['route'].replace(b'if road < 11', b'if road <= 11')
    rejected = trial.call(compiler, data=bad)
    if (rejected.returncode!=1 or rejected.stdout or
            b'cannot prove postcondition' not in rejected.stderr):
        raise RuntimeError('Deadline violation accepted')
    result['deadline_rejected'] = True
    result['passed'] = validate(folder, compiler, trial.INSTALLED, tests)
    result['instructions'] = {}
    result['answers'] = {}
    for key, source in sources.items():
        obj = trial.command(compiler, data=source)
        if number==0 and obj!=trial.command(trial.INSTALLED, data=source):
            raise RuntimeError('Installed compiler differs from the rebuilt control')
        binary = trial.link(folder, key, obj)
        output = trial.command(binary).decode().strip()
        if output!=EXAMPLES[key][1]:
            raise RuntimeError('Unexpected result for '+key)
        result['answers'][key] = output
        body = trial.instructions(binary.with_suffix('.o'))
        result['instructions'][key] = body
        result[key] = len(body)
    result['total'] = sum(result[k] for k in sources)
    return result


def scorecard(result):
    fields = ['mask', 'route', 'stamps', 'total', 'passed']
    return {key:result[key] for key in fields}


def search(measure):
    """Steepest descent on the bit cube. Preserve the parent on ties."""
    parent = measure(0)
    generations = [dict(generation=0, parent=None, candidates=[], winner=parent)]
    while True:
        candidates = []
        for bit,(kind,_) in enumerate(SHAPES):
            mask = parent['mask'] ^ (1<<bit)
            diff = ('enable ' if mask & (1<<bit) else 'disable ') + kind
            try:
                child = measure(mask)
            except RuntimeError as error:
                child = dict(mask=mask, disqualified=str(error))
            candidates.append(dict(child, mutation=diff))
        valid = [c for c in candidates if 'disqualified' not in c]
        best = min([parent]+valid, key=lambda row:row['total'])
        winner = scorecard(best)
        generations.append(dict(generation=len(generations), parent=parent['mask'],
                                candidates=candidates, winner=winner))
        if winner['mask']==parent['mask']:
            return generations
        parent = winner


def run():
    if (platform.system(),platform.machine()) != ('Darwin','arm64'):
        raise RuntimeError('The compiler trial needs native arm64 macOS')
    installed = trial.digest(trial.INSTALLED.read_bytes())
    patch = trial.PATCH.read_bytes()
    base = trial.bundle(FIRE/'bootstrap')
    sources = {k:(trial.FILM/name).read_bytes() for k,(name,_) in EXAMPLES.items()}
    tests = []
    for name, defs, cases, may_change in trial.cases():
        src = (defs+'\n'+''.join('#eval '+expr+'\n' for expr,_ in cases)).encode()
        tests.append((name,src,[f'{expr} = {value}' for expr,value in cases],not may_change))
    report = dict(target='macos-arm64',
                  measure='Sum of static ARM64 instructions in route and stamps, including returns',
                  policy='Toggle one operand shape per child. Keep the smallest valid total. Parent wins ties.',
                  genes=[dict(bit=1<<i, enables=kind) for i,(kind,_) in enumerate(SHAPES)],
                  installed_sha256=installed, rule_patch_sha256=trial.digest(patch),
                  sources={k:trial.digest(src) for k,src in sources.items()},
                  tests={name:len(expected) for name,_,expected,_ in tests},
                  cases_per_compiler=sum(len(test[2]) for test in tests))
    with tempfile.TemporaryDirectory(prefix='evolution-', dir=FIRE/'.fire-build') as tmp:
        folder = Path(tmp)
        files = changed_files(folder, patch, base)
        builds = {}
        def measure(mask):
            if mask not in builds:
                code = b''.join(mutate(files,mask).values()) if mask else base
                builds[mask] = evaluate(folder/str(mask), mask, code, sources, tests)
            return scorecard(builds[mask])
        rounds = search(measure)
        report['generations'] = rounds
        report['distinct_builds'] = len(builds)
        report['builds'] = {str(k):v for k,v in builds.items()}
        winner = rounds[-1]['winner']
        report['winner'] = winner
        report['winning_patch'] = (selected_patch(mutate(files,winner['mask']))
                                   if winner['mask'] else '')
        if installed!=trial.digest(trial.INSTALLED.read_bytes()) or trial.bundle(FIRE/'bootstrap')!=base:
            raise RuntimeError('Compiler changed during search')
        if (patch!=trial.PATCH.read_bytes() or
                any(sources[k]!=(trial.FILM/name).read_bytes() for k,(name,_) in EXAMPLES.items())):
            raise RuntimeError('Inputs changed during search')
        OUTPUT.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.NamedTemporaryFile(mode='w',dir=OUTPUT.parent, delete=False) as f:
            json.dump(report,f,indent=2)
            f.write('\n')
        Path(f.name).replace(OUTPUT)
    return report


if __name__=='__main__':
    result = run()
    for g in result['generations']:
        print(g['generation'], 'parent',g['parent'], 'scores',
              [c.get('total','rejected') for c in g['candidates']], 'winner',g['winner'])
    print(result['distinct_builds'],'distinct compilers.',OUTPUT)
