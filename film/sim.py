"""Build the native search and verify its trace before using it for picture."""
from math import isqrt
from pathlib import Path
import json
import subprocess
import sys

work = Path(sys.argv[1])
work.mkdir(exist_ok=True, parents=True)
out = Path('dist/in-this-town')
out.mkdir(exist_ok=True, parents=True)
with open('film/postman.fire', 'rb') as src, (work/'post.o').open('wb') as obj:
    subprocess.run(['.fire-build/firec', '--system'], stdin=src, stdout=obj, check=True)
subprocess.run(['sh','bootstrap/link.sh','program',work/'post.o',work/'post'], check=True)
trace = subprocess.check_output([work/'post'], timeout=30, text=True)
xy = [(i%10*14+(17*i+13*i*i)%7, i//10*8+(7*i*i+31*i)%5) for i in range(100)]
d = [[isqrt(100*((x-u)**2+(y-v)**2)) for x,y in xy] for u,v in xy]
rows = []
peaks = {}
for line in trace.splitlines():
    branch, parent, cost, *r = map(int, line.split())
    assert sorted(r) == list(range(100)) and r[0] == 0
    assert sum(d[r[i-1]][r[i]] for i in range(100)) == cost
    if rows:
        assert parent < len(rows)
        if branch == rows[parent]['branch']:
            assert cost < rows[parent]['cost']
    peaks[branch] = len(rows)
    rows.append(dict(branch=branch, parent=parent, cost=cost, route=r))
for n in peaks.values():
    r = rows[n]['route'] + [0]
    assert all(d[r[i-1]][r[j]]+d[r[i]][r[j+1]] >= d[r[i-1]][r[i]]+d[r[j]][r[j+1]]
               for i in range(1,99) for j in range(i+1,100))
best = min(peaks.values(), key=lambda n: rows[n]['cost'])
assert len(peaks) == 49 and rows[best]['cost'] < rows[peaks[0]]['cost']
assert rows[peaks[0]+1]['parent'] < peaks[0] and rows[peaks[1]]['cost'] < rows[peaks[0]]['cost']
print(len(rows), 'valid tours; first climb, older parent, first escape, best:')
for n in [0, peaks[0], rows[peaks[0]+1]['parent'], peaks[1], best]:
    print(n, rows[n]['branch'], rows[n]['cost'])
(out/'routes.json').write_text(json.dumps(dict(xy=xy, rows=rows, peaks=list(peaks.values()), best=best),separators=(',',':'))+'\n')
