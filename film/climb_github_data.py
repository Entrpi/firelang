"""Check the two agent reports against GitHub's independent C-seed replays."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'dist/in-this-town/Fire-GitHub-Climbs.json'
REPO = 'justrach/firelang'
URL = 'https://github.com/'+REPO


def gh(*args):
    return sp.check_output(['gh', *args, '--repo', REPO], cwd=ROOT, text=True, timeout=60)


def receipt(search, run_id):
    meta = json.loads(gh('run','view',run_id,'--json',
                         'displayTitle,workflowName,event,headSha,conclusion,url,updatedAt'))
    assert meta['workflowName']=='Replay Fire Climb' and meta['event']=='pull_request_target'
    assert meta['displayTitle']==f"Replay Fire Climb PR {search['pr']} at {search['head']}"
    assert meta['conclusion']=='success' and meta['headSha']==search['head']
    pr = json.loads(gh('pr','view',str(search['pr']),'--json',
                       'headRefOid,baseRefOid,files,createdAt,isDraft,state'))
    assert pr['isDraft'] and pr['state']=='OPEN' and pr['headRefOid']==search['head']
    assert pr['baseRefOid']==search['base']
    assert pr['files']==[dict(path='climbs/'+search['digest']+'.json',changeType='ADDED',additions=1,deletions=0)]
    lines = gh('run','view',run_id,'--log').splitlines()
    report, = [json.loads(line[line.index('{'):]) for line in lines
               if '\tRebuild every step from the C seed\t' in line and '{"status":"verified"' in line]
    return dict(agent=search, replay=report, run=meta['url'], created=pr['createdAt'],
                replayed=meta['updatedAt'], draft=True)


def check(d):
    a,b = d['rounds']
    assert a['created'] < b['created'] and a['run']!=b['run']
    parent = None
    for r in d['rounds']:
        op, replay = r['agent'], r['replay']
        assert r['draft'] and op['state']=='open' and op['url']==f"{URL}/pull/{op['pr']}"
        assert r['run'].startswith(URL+'/actions/runs/')
        assert op['status']=='improved' and replay['status']=='verified'
        for key in ('rule','inputs','target','steps','totals','checks_per_compiler','digest'):
            assert op[key]==replay[key], key
        assert op['checks_per_compiler']==352
        data = dict(v=1,target=op['target'],rule=op['rule'],inputs=op['inputs'],steps=op['steps'])
        raw = (json.dumps(data,separators=(',',':'))+'\n').encode('ascii')
        assert sha256(raw).hexdigest()==op['digest']
        assert op['steps'][:-1]==(parent['steps'] if parent else [])
        assert op['parent']==(parent['steps'][-1] if parent else 0)
        if parent:
            assert op['parent_head']==parent['head'] and op['parent_pr']==parent['pr']
            assert op['base']==parent['base'] and op['totals'][:-1]==parent['totals']
        assert op['candidates']==[op['parent'] ^ bit for bit in (1,2,4)]
        for row in op['scores'].values():
            assert row['passed']==352 and row['total']==row['route']+row['stamps']
        for i,mask in enumerate([0]+op['steps']):
            assert op['scores'][str(mask)]==replay['scores'][str(mask)]
            assert replay['scores'][str(mask)]['total']==op['totals'][i]
        assert op['totals'][-1]==min(op['scores'][str(m)]['total'] for m in op['candidates'])
        parent=op
    assert parent['totals']==[34,21,9]  # Recorded spoken numbers
    assert d['next_round']['status']=='no improvement' and d['next_round']['parent_head']==parent['head']
    assert d['next_round']['totals']==parent['totals']
    return d


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--capture', nargs=5, metavar=('FIRST','RUN1','SECOND','RUN2','NEXT'))
    args=p.parse_args()
    if args.capture:
        first,r1,second,r2,last=args.capture
        read=lambda f: json.loads(Path(f).read_text())
        evidence=dict(scope='Two local agents on one Mac in separate clean checkouts. Independent GitHub replays.',
                      metric='Static ARM64 instructions in two functions, including returns.',
                      rounds=[receipt(read(first),r1),receipt(read(second),r2)],next_round=read(last))
        OUT.write_text(json.dumps(check(evidence),indent=2)+'\n')
    check(json.loads(OUT.read_text()))
    print('Both recorded replays match the agent runs and the narration.')
