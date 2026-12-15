"""A Fire session that builds and tests candidate compilers during use.

On native arm64 macOS run python3 -B film/evolution_live.py. Add --interactive
to request hours by hand during the search. The worker scores only route and
stamps. The foreground uses a separate lantern program. A promotion changes
the executable for future compilations in this session only. Compiles already
underway finish with the executable they started with. All executables are
temporary. Ordinary firec and its sources are never updated.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import platform
import tempfile
from threading import Lock
from time import monotonic_ns

import compiler_trial as trial
import evolution_trial as evo

OUTPUT = evo.FIRE/'.fire-build'/'lantern-session.json'
LANTERNS = b'''def lanterns(hour: u64) : u64
  ensures result = 1 || result = 2
:= if hour > 17 then 2 else 1
'''
HOUR = 19


def program(hour):
    if not 0 <= hour <= 23:
        raise ValueError('Use a whole hour from 0 to 23')
    return LANTERNS + f'\n#eval lanterns({hour})\n'.encode()


class Session:
    def __init__(self, folder):
        self.folder = folder
        self.started = monotonic_ns()
        self.lock = Lock()
        self.active = 0
        self.events = []
        self.request = 0
        self.builds = {}

    def ms(self):
        return (monotonic_ns()-self.started)//1_000_000

    def record(self, event, message, **fields):
        # Called only under the lock. Long compiler jobs never hold the lock.
        n = len(self.events)+1
        ms = self.ms()
        self.events.append(dict(n=n, ms=ms, event=event, **fields))
        print(f'{n:3}  {ms/1000:7.3f}s  {message}', flush=True)

    def log(self, *args, **kwargs):
        with self.lock:
            self.record(*args, **kwargs)

    def compile(self, phase, hour=HOUR):
        source = program(hour)
        with self.lock:
            self.request += 1
            request = self.request
            mask = self.active
            started = self.ms()
            after = len(self.events)
        # Immutable compiler path captured at request start, even across a promotion.
        compiler = self.folder/str(mask)/'compiler'
        obj = trial.command(compiler, data=source)
        name = 'lanterns-'+str(request)
        exe = trial.link(self.folder, name, obj)
        output = trial.command(exe).decode().strip()
        if output!=f'lanterns({hour}) = {2 if hour>17 else 1}':
            raise RuntimeError('Unexpected lanterns result')
        assembly = trial.instructions(exe.with_suffix('.o'))
        count = len(assembly)
        self.log('compile', f'Use  #{request:02}  compiler {mask}  {output}  {count} instructions'
                 f'  (started {started/1000:.3f}s)',
                 phase=phase, request=request, started_ms=started, started_after=after,
                 mask=mask, hour=hour, output=output, instructions=count,
                 source_sha256=trial.digest(source), object_sha256=trial.digest(obj))
        return assembly

    def background(self, files, sources, tests):
        # Match evolution_trial.search, with a live hand-off between rounds.
        parent = self.builds[0]
        generation = 0
        rejected = {}
        while True:
            generation += 1
            best = parent
            self.log('search', f'Search generation {generation} from compiler {parent["mask"]}',
                     generation=generation, parent=parent['mask'])
            for bit,(shape,_) in enumerate(evo.SHAPES):
                mask = parent['mask'] ^ (1<<bit)
                mutation = ('enable ' if mask & (1<<bit) else 'disable ') + shape
                cached = mask in self.builds
                if not cached and mask not in rejected:
                    code = b''.join(evo.mutate(files,mask).values())
                    try:
                        result = evo.evaluate(self.folder/str(mask), mask, code, sources, tests)
                    except RuntimeError as error:
                        rejected[mask] = str(error)
                    else:
                        self.builds[mask] = result
                if mask in rejected:
                    self.log('reject',f'Reject compiler {mask}: failed validation',
                             generation=generation,mask=mask,reason=rejected[mask])
                    continue
                child = self.builds[mask]
                action = 'Reuse' if cached else 'Test '
                self.log('candidate',f'{action} compiler {mask}  {child["passed"]} cases passed  '
                         f'route + stamps = {child["total"]} instructions',
                         generation=generation, mutation=mutation, cached=cached, **evo.scorecard(child))
                if child['total'] < best['total']:
                    best = child
            if best['mask']==parent['mask']:
                self.log('stop',f'No smaller valid child. Keep compiler {parent["mask"]}.',
                         generation=generation, **evo.scorecard(parent))
                return
            with self.lock:
                self.active = best['mask']
                self.record('promote',f'Next build uses compiler {self.active}  '
                            f'training total {parent["total"]} -> {best["total"]}',
                            generation=generation, parent=parent['mask'], **evo.scorecard(best))
            parent = best


def manual(session, worker):
    print('Enter an hour from 0 to 23 for a fresh build. Enter q to finish after the search.',
          flush=True)
    while True:
        if worker.done():
            worker.result()
        try:
            value = input().strip()
        except EOFError:
            return
        if value.lower() in ('q','quit','exit'):
            return
        if not (value.isascii() and value.isdigit() and len(value)<=2 and int(value)<=23):
            print('Expected 0 through 23, or q.',flush=True)
            continue
        session.compile('interactive', int(value))


def verify(events):
    active = {0:0}
    last = 0
    compiled = []
    for entry in events:
        if entry['event']=='promote':
            if entry['parent']!=last:
                raise RuntimeError('Broken parent chain')
            last = entry['mask']
            active[entry['n']] = last
        if entry['event']=='compile':
            snapshot = max(n for n in active if n<=entry['started_after'])
            if entry['mask']!=active[snapshot]:
                raise RuntimeError('Build did not use the compiler active at request start')
            compiled.append(entry)
    first,final = compiled[0],compiled[-1]
    if first['source_sha256']!=final['source_sha256'] or first['output']!=final['output']:
        raise RuntimeError('The held-out comparison changed')
    if first['phase']!='before' or final['phase']!='after' or final['mask']!=last:
        raise RuntimeError('Incomplete session')
    return dict(requests=len(compiled), before=first['instructions'], after=final['instructions'],
                output=final['output'], active_masks=list(active.values()))


def run(interactive=False):
    if (platform.system(),platform.machine())!=('Darwin','arm64'):
        raise RuntimeError('The live compiler trial needs native arm64 macOS')
    installed = trial.digest(trial.INSTALLED.read_bytes())
    patch = trial.PATCH.read_bytes()
    base = trial.bundle(evo.FIRE/'bootstrap')
    sources = {k:(trial.FILM/name).read_bytes() for k,(name,_) in evo.EXAMPLES.items()}
    tests = []
    for name, defs, cases, may_change in trial.cases():
        src = (defs+'\n'+''.join('#eval '+expr+'\n' for expr,_ in cases)).encode()
        tests.append((name,src,[f'{expr} = {value}' for expr,value in cases],not may_change))
    print('Session only. Timing live. Selecting on route and stamps. Running lanterns separately.',
          flush=True)
    with tempfile.TemporaryDirectory(prefix='live-',dir=evo.FIRE/'.fire-build') as tmp:
        folder = Path(tmp)
        session = Session(folder)
        files = evo.changed_files(folder, patch, base)
        control = evo.evaluate(folder/'0', 0, base, sources, tests)
        session.builds[0] = control
        session.log('control',f'Control 0 passed {control["passed"]} cases. '
                    f'Training total {control["total"]}.', **evo.scorecard(control))
        before = session.compile('before')
        with ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(session.background,files,sources,tests)
            if interactive:
                manual(session,worker)
            while not worker.done():
                session.compile('during')
            worker.result()
        after = session.compile('after')
        summary = verify(session.events)
        if (installed!=trial.digest(trial.INSTALLED.read_bytes()) or
                base!=trial.bundle(evo.FIRE/'bootstrap') or patch!=trial.PATCH.read_bytes() or
                any(sources[k]!=(trial.FILM/name).read_bytes() for k,(name,_) in evo.EXAMPLES.items())):
            raise RuntimeError('Inputs changed during the session')
        builds = {str(mask):{k:v for k,v in row.items() if k not in ('instructions','answers')}
                  for mask,row in session.builds.items()}
    session.log('close','Session closed. Temporary compilers removed. Installed firec unchanged.')
    report = dict(target='macos-arm64', scope='temporary session only', installed_sha256=installed,
                  measure='Static ARM64 instructions in each compiled function, including return',
                  clock='Monotonic milliseconds from session start, including control build',
                  training={k:trial.digest(src) for k,src in sources.items()},
                  held_out=program(HOUR).decode(), summary=summary, builds=builds,
                  before=before, after=after, events=session.events)
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=OUTPUT.parent,delete=False) as f:
        f.write('{\n')
        for k,v in report.items():
            if k=='events':
                f.write('  "events": [\n    '+',\n    '.join(json.dumps(e) for e in v)+'\n  ]\n')
            else:
                f.write(f'  "{k}": '+json.dumps(v,indent=2).replace('\n','\n  ')+',\n')
        f.write('}\n')
    Path(f.name).replace(OUTPUT)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interactive',action='store_true',help='Read hours from stdin')
    parser.add_argument('--output', type=Path, default=OUTPUT, help='Choose a separate session JSON path')
    args=parser.parse_args()
    if args.output.suffix.lower()!='.json':
        parser.error('--output requires a .json file')
    OUTPUT=args.output
    result=run(args.interactive)
    print(result['summary'])
    print(OUTPUT)
