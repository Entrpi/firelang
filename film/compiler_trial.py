"""Rebuild two Fire compilers in scratch and measure the same ARM64 functions.

Run this file from any directory on Apple Silicon. The trusted bootstrap,
patch and two fixed examples are the inputs. Only the JSON report persists.
"""
import hashlib
import json
import operator
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile

FILM = Path(__file__).resolve().parent
ROOT = FILM.parent
INSTALLED = ROOT / '.fire-build/firec'
PATCH = FILM / 'compiler_select.patch'
OUTPUT = ROOT / 'dist/in-this-town/Fire-Compiler.json'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def call(*args, data=None, cwd=ROOT):
    # Proposal review: only fixed host tools run outside the native sandbox.
    # Neither a generated compiler nor its programs need the source tree.
    if os.environ.get('FIRE_TRIAL_SANDBOX') == '1' and str(args[0]) not in (
            '/bin/sh', '/usr/bin/patch', '/usr/bin/otool'):
        exe = Path(args[0]).resolve(strict=True)
        if ROOT / '.fire-build' not in exe.parents:
            raise RuntimeError('Unexpected trial executable')
        args = ('/usr/bin/sandbox-exec', '-D', 'EXE='+str(exe), '-f',
                ROOT/'native.sb', exe, *args[1:])
        return subprocess.run(args, cwd=cwd, input=data if data is not None else b'',
                              capture_output=True, env={}, timeout=10)
    return subprocess.run(args, cwd=cwd, input=data, capture_output=True,
                          env=dict(os.environ, FIRE_CACHE='0', LC_ALL='C'),
                          timeout=60)


def command(*args, **kwargs):
    proc = call(*args, **kwargs)
    if proc.returncode:
        raise RuntimeError((proc.stderr or proc.stdout).decode(errors='replace'))
    return proc.stdout


def link(folder, name, obj, kind='program'):
    file = folder / (name+'.o')
    file.write_bytes(obj)
    exe = folder / name
    command('/bin/sh', 'bootstrap/link.sh', kind, file, exe)
    return exe


def bundle(folder):
    return b''.join(f.read_bytes() for f in sorted(folder.glob('*.fire')))


def compilers(folder, patch, base):
    scratch = folder / 'bootstrap'
    scratch.mkdir()
    for src in (ROOT/'bootstrap').glob('*.fire'):
        (scratch/src.name).write_bytes(src.read_bytes())
    if bundle(scratch) != base:
        raise RuntimeError('Compiler sources changed during the copy')
    command('/usr/bin/patch','-f','-F','0','-p1',data=patch,cwd=folder)
    changed = bundle(scratch)
    if changed == base:
        raise RuntimeError('The experiment did not change the compiler')
    pair = []
    details = {}
    for name, code in [('before', base), ('after', changed)]:
        obj = command(INSTALLED, '--system', data=code)
        binary = link(folder, name, obj, 'compiler')
        rebuilt = command(binary, '--system', data=code)
        if rebuilt != obj:
            raise RuntimeError(name+' self-rebuild differs from bootstrap object')
        pair.append(binary)
        details[name] = dict(source_sha256=digest(code), object_sha256=digest(obj),
                             self_rebuild_identical=True)
    return pair, details


def instructions(path):
    """Follow _main → the single #eval → the only function, excluding console and labels."""
    text = command('/usr/bin/otool', '-tvV', path).decode()
    rows = {int(pc,16):' '.join(asm.split()) for pc,asm in
            re.findall(r'^([a-f0-9]{16})[ \t]+(.+)$', text, re.M)}
    def callee(pc):
        while pc in rows and rows[pc] != 'ret':
            if rows[pc].startswith('bl '):
                return int(rows[pc].split()[1],16)
            pc += 4
        raise ValueError('Missing direct call in '+path.name)
    main = int(text.split('_main:\n')[1].split()[0],16)
    evaluation = callee(main)
    start = callee(evaluation)
    body = [rows[i] for i in range(start,evaluation,4)]
    if not body or body[-1] != 'ret' or body.count('ret') != 1:
        raise ValueError('Check function boundaries in '+path.name)
    return body


def example(folder, pair, name, file, expected, after):
    src = file.read_bytes()
    installed = command(INSTALLED, data=src)
    result = dict(file='film/'+file.name, source_sha256=digest(src))
    for compiler, count in zip(pair, [17, after]):
        obj = command(compiler, data=src)
        if compiler == pair[0] and obj != installed:
            raise RuntimeError('The installed compiler differs on '+name)
        exe = link(folder, name+'-'+compiler.name, obj)
        out = command(exe).decode().strip()
        body = instructions(exe.with_suffix('.o'))
        if out != expected or len(body) != count:
            raise RuntimeError(f'{compiler.name}: {out}, {len(body)} instructions. Review film.')
        result[compiler.name] = body
        result[compiler.name+'_bytes'] = 4*len(body)
        result['output'] = out
    if file.read_bytes() != src:
        raise RuntimeError(file.name+' changed during the trial')
    return result


def register_cases():
    """All six unsigned comparisons with the subject in each of x0 through x7."""
    maximum = 2**64-1
    names = 'abcdefgh'
    params = ', '.join(n+': u64' for n in names)
    ops = [('=',operator.eq), ('!=',operator.ne), ('<',operator.lt),
           ('<=',operator.le), ('>',operator.gt), ('>=',operator.ge)]
    arms = [('a','h'), ('h','a'), ('a',str(maximum)), (str(maximum-1),'a'),
            ('g','b'), ('0',str(maximum-3))]
    defs, tests = [], []
    for j,(symbol,compare) in enumerate(ops):
        for r,arg in enumerate(names):
            limit = [0,1,11,1024,4095][(r+j)%5]
            name = f'test{j}Reg{r}'
            yes,no = arms[(r+j)%6]
            defs.append(f'def {name}({params}) : u64 := if {arg} {symbol} {limit} then {yes} else {no}')
            values = {0,1,limit,limit+1,max(limit-1,0),2**63-1,2**63,maximum}
            for value in sorted(values):
                args = list(range(41,49))
                args[r] = value
                expr = name+'('+', '.join(map(str,args))+')'
                v = yes if compare(value,limit) else no
                answer = args[names.index(v)] if v in names else int(v)
                tests.append((expr,answer))
    return '\n'.join(defs), tests


def cases():
    yield 'registers', *register_cases(), True
    yield 'flags', '''def allowed(x: u64, ok: bool) : bool := if x <= 4095 then ok else false
def both(x: u64) : bool := if x < 11 then true else false
def last(x: u64) : u64 := if x >= 4095 then 5 else x''', [
        ('allowed(4095, true)','true'), ('allowed(4096, true)','false'),
        ('allowed(1, false)','false'), ('both(11)','false'), ('both(10)','true'),
        ('last(7)',7), ('last(18446744073709551615)',5)], True
    yield 'fallback', '''def divide(x: u64) : u64 := if x = 0 then 0 else 100 / x
def large(x: u64) : u64 := if x >= 4096 then x else 4096
def flag(b: bool) : u64 := if b then 8 else 7
def guarded(x: u64) : u64 uses [Console.Write] := if x < 11 then x else printWord(10)
def minval(x: u64, y: u64) : u64 := if x < y then x else y
partial def part(x: u64) : u64 := if x < 8 then 0 else 2''', [
        ('divide(0)',0), ('divide(5)',20), ('large(0)',4096), ('large(4097)',4097),
        ('flag(true)',8), ('guarded(0)',0), ('minval(4, 3)',3), ('part(5)',0)], False
    yield 'nat', '''def big(x: nat) : nat := if x < 4 then 9 else x
def extra(x: u64, n: nat) : u64 := if x < 11 then x else 10''', [
        ('big(3)',9), ('big(18446744073709551616)',2**64), ('extra(8, 0)',8)], False


def validate(folder, pair):
    results = {}
    for name,defs,tests,changes in cases():
        src = (defs+'\n'+''.join('#eval '+expr+'\n' for expr,_ in tests)).encode()
        expected = [f'{expr} = {answer}' for expr,answer in tests]
        objs = []
        for compiler in pair:
            obj = command(compiler,data=src)
            exe = link(folder,name+'-'+compiler.name,obj)
            if command(exe).decode().splitlines() != expected:
                raise RuntimeError(compiler.name+' failed '+name)
            objs.append(obj)
        if (objs[0]!=objs[1]) != changes:
            raise RuntimeError('Unexpected code generation in '+name)
        results[name] = dict(cases=len(tests), first=expected[0], last=expected[-1],
                             objects_identical=not changes)
    return results


def guards(pair):
    src = (FILM/'before_eight.fire').read_bytes()
    bad = src.replace(b'if road < 11',b'if road <= 11')
    failures = [call(c,data=bad) for c in pair]
    if (any(p.returncode!=1 or p.stdout or b'cannot prove postcondition' not in p.stderr
            for p in failures) or failures[0].stderr!=failures[1].stderr):
        raise RuntimeError('Expected both compilers to reject the boundary error')
    targets = {}
    for target in ('macos-x64','linux-x64','windows-x64','windows-arm64','linux-arm64'):
        a,b = [command(c,'--'+target,data=src) for c in pair]
        if (a!=b) != target.endswith('arm64'):
            raise RuntimeError('Unexpected target difference on '+target)
        targets[target] = dict(objects_identical=a==b)
    main = b'partial def main(x: u64) : u64 := if x < 11 then x else 10\n'
    for mode in ('--system','--system-scalar'):
        a,b = [command(c,mode,data=main) for c in pair]
        if a!=b:
            raise RuntimeError('Unexpected change in '+mode)
    return dict(rejected_both=failures[0].stderr.decode().strip(),
                system_objects_identical=True, cross_compile_only=targets)


def run():
    if (platform.system(),platform.machine()) != ('Darwin','arm64'):
        raise RuntimeError('This compiler experiment requires native arm64 macOS')
    installed = digest(INSTALLED.read_bytes())
    patch = PATCH.read_bytes()
    base = bundle(ROOT/'bootstrap')
    data = dict(target='macos-arm64', installed_sha256=installed, patch_sha256=digest(patch),
                measure='Static instructions per function, including return')
    with tempfile.TemporaryDirectory(prefix='select-',dir=ROOT/'.fire-build') as tmp:
        folder = Path(tmp)
        pair,data['compilers'] = compilers(folder,patch,base)
        data['route'] = example(folder,pair,'route',FILM/'before_eight.fire','route(11) = 10',4)
        data['stamps'] = example(folder,pair,'stamps',FILM/'stamps.fire','stamps(25) = 2',5)
        data['guards'] = guards(pair)
        data['checks'] = validate(folder,pair)
        data['cases_per_compiler'] = sum(group['cases'] for group in data['checks'].values())
        if installed != digest(INSTALLED.read_bytes()) or bundle(ROOT/'bootstrap')!=base:
            raise RuntimeError('Compiler changed during trial')
        out = folder / OUTPUT.name
        out.write_text(json.dumps(data,indent=2)+'\n')
        OUTPUT.parent.mkdir(parents=True,exist_ok=True)
        out.replace(OUTPUT)
    return data


if __name__=='__main__':
    trial = run()
    for name in ('route','stamps'):
        info = trial[name]
        print(info['output'],len(info['before']),'->',len(info['after']),'ARM64 instructions')
    print(trial['cases_per_compiler'],'cases passed per compiler')
    print(OUTPUT)
