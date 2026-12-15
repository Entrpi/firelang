"""Validate the two route proposals before using them in the film."""
import hashlib
import json
import subprocess
import sys

from fire_feedback import feedback,ROOT

EXAMPLE=ROOT/'film'/'before_eight.fire'
OUTPUT=ROOT/'dist/in-this-town'/'Eleven-Minutes-Late-Agents.json'
START=7*60+49
DEADLINE=8*60


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def display(minutes):
    return f'{minutes//60}:{minutes%60:02d}'


def replay():
    source=EXAMPLE.read_text()
    body=next(line[3:] for line in source.splitlines() if line.startswith(':= '))
    rules=[s.strip() for s in source.splitlines() if s.strip().startswith('ensures ')]
    if (body!='if road < 11 then road else 10' or
         rules!=['ensures result < 11','ensures result = road || result = 10'] or
         'theorem onTime(road: u64) : route(road) < 11 := by decide' not in source):
        raise ValueError('Review the deadline and two paths for this edit')
    draft=body.replace('<','<=')
    previous=sha(EXAMPLE)
    bad=feedback(EXAMPLE,'route',draft)
    if bad['ok'] or bad['counterexample']!={'road':11}:
        raise ValueError(bad)
    road=bad['counterexample']['road']
    if not any('cannot prove postcondition' in x['message'] and x['code']=='check'
               for x in bad['diagnostics']):
        raise ValueError('Check native rejection')
    good=feedback(EXAMPLE,'route',body)
    if not good['ok'] or good['diagnostics'] or good['counterexample']:
        raise ValueError(good)
    def invoke(*args):
        return subprocess.check_output(args,text=True,cwd=ROOT,timeout=35).strip()
    proof=invoke(sys.executable,'-B','fire','check',EXAMPLE)
    compiled=invoke('./firec','run',EXAMPLE)
    if 'proved onTime' not in proof.splitlines() or compiled!=f'route({road}) = 10':
        raise ValueError((proof,compiled))
    bridge=int(compiled.partition(' = ')[2])
    if sha(EXAMPLE)!=previous: raise ValueError('The rules changed during the replay')
    return dict(file='film/'+EXAMPLE.name,sha256=previous,
        adapter_sha256=sha(ROOT/'film/fire_feedback.py'),rules=rules,
        proposal=draft,rejected=bad,revision=body,accepted=good,
        proof=proof.splitlines(),execution=compiled,
        leave=display(START),before=display(DEADLINE),road=road,bridge=bridge,
        road_arrival=display(START+road),bridge_arrival=display(START+bridge))


def record():
    data=replay()
    OUTPUT.parent.mkdir(exist_ok=True,parents=True)
    OUTPUT.write_text(json.dumps(data,indent=2)+'\n')
    print(data['rejected']['counterexample'],data['execution'],data['proof'][1])
    return data


if __name__=='__main__':
    record()
