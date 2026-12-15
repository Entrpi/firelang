"""Replay two proposed edits to a Fire function under a fixed contract."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
EXAMPLE=ROOT/'examples/town.fire'
DEST=ROOT/'dist/in-this-town/Fire-Visitor-proof.json'
BASE='let j := i + 1; if j = 8 then 0 else j'
BAD='i + 1'
FIX='(i + 1) % 8'


def command(*args, reject=False):
    p=subprocess.run(args,capture_output=True,text=True,timeout=35,cwd=ROOT)
    if reject:
        if not p.returncode or 'cannot prove postcondition' not in p.stderr:
            raise RuntimeError('Expected a postcondition rejection. '+p.stdout+p.stderr)
        return p.stderr
    if p.returncode: raise RuntimeError(p.stdout+p.stderr)
    return p.stdout


def verify(candidate=None):
    template=EXAMPLE.read_text()
    if template.count(FIX)!=1 or 'theorem wraps() : next(7) = 0' not in template:
        raise ValueError('Review the next-stop contract in examples/town.fire')
    if candidate is not None and (not candidate.strip() or len(candidate.splitlines())!=1
                                  or '\n' in candidate or '\r' in candidate or '--' in candidate):
        raise ValueError('Supply just the new expression for next(i), on one line.')
    log={'source':'examples/town.fire','sha256':hashlib.sha256(template.encode()).hexdigest(),
         'proposals':[]}
    edits=[('original',BASE),('shortcut',BAD),('repair',FIX)]
    if candidate is not None:
        edits=[('original',BASE),('candidate',candidate)]
    with tempfile.TemporaryDirectory() as tmp:
        for label,body in edits:
            path=Path(tmp)/(label+'.fire')
            module=path.with_suffix('.wasm')
            path.write_text(template.replace(FIX,body))
            entry={'name':label,'body':body}
            log['proposals'].append(entry)
            print(label,body)
            report=command('python3','-B','fire','check',path,reject=label=='shortcut')
            command('./firec','check',path,reject=label=='shortcut')
            if label=='shortcut':
                if 'counterexample: i = 7' not in report:
                    raise RuntimeError(report)
                command('./firec','wasm',path,'-o',module,reject=True)
                if module.exists(): raise RuntimeError('Invalid rewrite emitted code')
                entry.update(rejected=report.splitlines()[0].split('.fire:')[-1],
                             counterexample=report.splitlines()[1].strip())
                print(entry['rejected'],entry['counterexample'])
                continue
            if any('proved '+name not in report for name in ('wraps','advances')):
                raise RuntimeError(report)
            native=command('./firec','run',path).strip().splitlines()
            if native!=['next(6) = 7','next(7) = 0']: raise RuntimeError(native)
            command('./firec','wasm',path,'-o',module)
            answers=command('node','-e',"""
const wasm = new WebAssembly.Module(require('node:fs').readFileSync(process.argv[1]));
const {next} = new WebAssembly.Instance(wasm,{}).exports;
const stops = Array.from({length:8},(_,k)=>Number(next(BigInt(k))));
require('node:assert').throws(()=>next(8n),WebAssembly.RuntimeError);
console.log(JSON.stringify(stops));
""",module)
            stops=json.loads(answers)
            if stops!=[1,2,3,4,5,6,7,0]: raise RuntimeError(stops)
            entry.update(report=report.strip().splitlines(),native=native,cycle=stops,
                         wasm_bytes=module.stat().st_size,invalid_stop_trapped=True)
            print('proved wraps and advances,',entry['wasm_bytes'],'bytes, next stops',stops)
    first,last=log['proposals'][0],log['proposals'][-1]
    if candidate is not None:
        delta=last['wasm_bytes']-first['wasm_bytes']
        print('All eight stops match. Change in module size',format(delta,'+d'),'bytes.')
        return log
    if first['cycle']!=last['cycle'] or last['wasm_bytes']>=first['wasm_bytes']:
        raise RuntimeError('Check program sizes and route before using the film comparison')
    DEST.parent.mkdir(parents=True,exist_ok=True)
    DEST.write_text(json.dumps(log,indent=2)+'\n')
    return log


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--body',help='Check one expression for next(i) against the original rules.')
    try:
        verify(parser.parse_args().body)
    except (ValueError,RuntimeError) as e:
        raise SystemExit(str(e).strip())
