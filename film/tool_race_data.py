"""Recalculate the film's numbers from the three archived sets of raw samples."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REV = '9c550c426922706c6cd7b36d5c04d5009b69676e'
SOURCES = {
    'Fire-vs-Blood.json': '2ab8e0b60e514b367880540c99084bc8a4fc9f6892959b1aba029532952df4ee',
    'Fire-Optimized.json': 'af92d3f868d615b48f4552b78895424bffcf35fdd84a64d5fe8205cf4f350315',
    'Fire-Blocking-Wait.json': '18c69b5dc6a032bf4619018dde486995e3fbec33e3a56b41600e03f0225f4ac6',
}
LABELS = {'fgrep': 'Count matching lines', 'ffd': 'Find files', 'fdu': 'Total file sizes',
          'fjq': 'Read JSON names', 'fawk': 'Sum a column'}
REPORT = ROOT/'dist/in-this-town/Fire-Climbs-Results.json'
DEMO = ROOT/'examples/tools/million.fire'


def archived():
    runs = []
    for name, digest in SOURCES.items():
        raw = (ROOT/'dist/bench'/name).read_bytes()
        assert sha256(raw).hexdigest() == digest, name
        d = json.loads(raw)
        assert d['chip'] == 'Apple M4 Pro' and d['warmups'] == 3
        assert len(d['cases']) == 14 and d['rounds'] == (30, 30, 18)[len(runs)]
        for case in d['cases']:
            for part, times in case['samples_ms'].items():
                assert len(times) == d['rounds'] and min(times) > 0
                assert abs(median(times) - case['medians_ms'][part]) < 1e-8
        runs.append(d)
    before, after, replay = runs
    assert after['binary_sha256'] == replay['binary_sha256']
    assert len({r['fixture_sha256'] for r in runs}) == 1
    rows = []
    for old, new, check in zip(*(d['cases'] for d in runs), strict=True):
        for k in ('name', 'commands', 'normalize', 'expected_sha256'):
            assert old[k] == new[k] == check[k]
        old_ms, new_ms = old['medians_ms'], new['medians_ms']
        assert new_ms['fire'] < new_ms['blood']
        assert check['medians_ms']['fire'] < check['medians_ms']['blood']
        rows.append(dict(task=LABELS[new['fire']], tool=new['fire'], other=new['blood'],
                         workload=new['name'], before_ms=old_ms['fire'], before_other_ms=old_ms['blood'],
                         fire_ms=new_ms['fire'], other_ms=new_ms['blood'],
                         ratio=new_ms['blood']/new_ms['fire'], gain=old_ms['fire']/new_ms['fire']))
    assert [r['tool'] for r in rows[:5]] == list(LABELS)
    assert all(r['before_ms'] > r['before_other_ms'] for r in rows[:5])
    assert rows[-1]['workload'] == 'Sum third field of 1,000,000 rows'
    demo = dict(source=DEMO.read_text().strip(), stdout='20500000\n')
    assert sha256(demo['stdout'].encode()).hexdigest() == new['expected_sha256']
    return dict(commit=REV, source_sha256=SOURCES, hardware=after['chip'], os=after['os'],
                clock=after['timing'], warmups=3, timed_runs=30, blocking_recheck_runs=18,
                scope='Five core CLI comparisons and one separate example on warm synthetic tuning inputs.',
                ratio='Blood time divided by Fire time in the optimized run.',
                gain='Previous Fire time divided by optimized Fire time on the same fixture.',
                rows=rows[:5], million=rows[-1], demo=demo)


def verify_demo():
    """Capture the actual checked program's output. Its execution is not the CLI timing."""
    demo = archived()['demo']
    with tempfile.TemporaryDirectory(prefix='fire-film-') as directory:
        directory = Path(directory)
        binary = directory/'sum'
        sp.run([ROOT/'fire', 'build', DEMO, '-o', binary], cwd=directory, check=True)
        (directory/'rows.txt').write_bytes(b'north 11 21\nsouth 40 20\n' * 500000)
        actual = sp.check_output([binary], cwd=directory)
        assert actual == demo['stdout'].encode(), actual
        print(demo['source'], '=>', actual.decode().strip(), flush=True)


if __name__ == '__main__':
    verify_demo()
    REPORT.write_text(json.dumps(archived(), indent=2)+'\n')
