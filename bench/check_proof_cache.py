#!/usr/bin/env python3
"""Exercise a freshly built POSIX compiler without touching its real cache."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = '''def leaf() : u64 := 1
def spare() : u64 := 42
def step(x: u64, y: u64) : u64 := if x = 0 then y else 0
def mid() : u64 := let v := step(0, leaf()); v
theorem small() : mid() < 4 := by decide
#eval mid()
'''


def test(folder):
    # One trusted driver, an unrelated project and no inherited database.
    for filename in ('fire', 'firec', 'bootstrap/project.sh', 'bootstrap/proofcache.c', '.fire-build/firec'):
        dest = folder / filename
        dest.parent.mkdir(mode=0o700, exist_ok=True)
        shutil.copy2(ROOT / filename, dest)
    compiler = folder / '.fire-build/firec'
    database = compiler.parent / 'proof-cache/checks.sqlite3'
    project = folder / 'a project' / 'example'
    fire = folder / 'fire'
    subprocess.run([fire, 'init', project], check=True, capture_output=True)
    source = project / 'src/main.fire'
    other = project / '.fire-build/proof-cache/checks.sqlite3'
    other.parent.mkdir(parents=True)
    other.write_bytes(b'never use this project-local cache')

    def run(*args):
        return subprocess.run([fire, '-C', project, *args], text=True, capture_output=True, timeout=30)

    def check(text, hits, misses, error=None):
        source.write_text(text)
        result = run('check', '--json', '--incremental')
        report = json.loads(result.stdout)
        assert report['command'] == 'check' and report['ok'] == (error is None), report
        assert report['cache'] == dict(hits=hits, misses=misses), report
        if error:
            assert result.returncode != 0 and error in report['diagnostic'], report
            regular = run('check', '--json')
            assert regular.returncode == result.returncode, regular
            assert json.loads(regular.stdout)['diagnostic'] == report['diagnostic'], report
        else:
            assert result.returncode == 0 and 'checked src/main.fire' in report['output'], report
        return report

    source.write_text(PROGRAM)
    plain = run('check', '--json')
    assert plain.returncode == 0 and 'cache' not in json.loads(plain.stdout), plain
    for action in ('build', 'run', 'test', 'explain'):
        assert run(action, '--incremental').returncode == 2
    assert not database.exists()
    cold = run('check', '--incremental', 'src/main.fire')
    assert cold.returncode == 0 and 'hits=0 misses=5' in cold.stderr, cold
    assert database.is_file() and other.read_bytes() == b'never use this project-local cache'
    check('-- moved declaration offsets\n' + PROGRAM, 5, 0)
    check(PROGRAM.replace(':= 1', ':= 2'), 2, 3)
    # Insert an unrelated declaration: arena ids change but digests do not.
    check('def before() : bool := true\n' + PROGRAM, 5, 1)
    invalid = PROGRAM.replace(':= 1', ':= 4')
    for _ in range(2):  # not even the valid prefix of a failed run is published
        check(invalid, 2, 3, 'cannot prove theorem')
    check(PROGRAM + 'def leaf() : u64 := 1', 0, 0, 'duplicate declaration')
    check(PROGRAM + 'def', 0, 0, 'expected an identifier')

    # Both implicit refinement edges and explicit second clauses must count.
    cases = [
        ('type Small := u64 where self < 4\ndef bound(x: Small) : u64 := x\n'
         'theorem legal() : bound(3) = 3 := by decide', 3, 'cannot prove call requirement'),
        ('type Tiny := u64 where self < 4\ndef produce() : Tiny := 3', 2, 'cannot prove postcondition'),
        ('def cap() : u64 := 4\ndef accept(x: u64) : u64 requires x < 10 requires x < cap() := x\n'
         'theorem ok() : accept(3) = 3 := by decide', 3, 'cannot prove call requirement'),
        ('def maxVal() : u64 := 4\ndef value() : u64 ensures result >= 1 ensures result < maxVal() := 3',
         2, 'cannot prove postcondition'),
    ]
    for program, total, error in cases:
        check(program, 0, total)
        check(program, total, 0)
        check(program.replace(' 4\n', ' 3\n'), 0, total, error)
    check(cases[2][0] + '\n#eval accept(4)', 3, 0, 'cannot prove call requirement')
    check(PROGRAM.replace('mid() < 4', 'mid() = 0'), 4, 1, 'cannot prove theorem')

    # Unsupported dependencies taint their callers all the way to the goal.
    arrays = ('def arr() : u64 := let a := [1,2]; get(a,0)\ndef ind() : u64 := arr()\n'
              'theorem arrProof() : ind() = 1 := by decide')
    check(arrays, 0, 0)
    check(arrays.replace('[1,2]', '[2,2]'), 0, 0, 'cannot prove theorem')
    check('@parallel def par(x:u64) : u64 := x\ntheorem id() : par(10) = 10 := by decide', 0, 0)
    for extra in ('def size(x: Words) : u64 := wordLen(x)', 'def size(x: View) : u64 := len(x)',
                  'def load() : u64 uses [Disk.Read] := Disk.read(0)'):
        check(PROGRAM + extra, 0, 5)
        check(PROGRAM + extra, 5, 0)
    # A hit on the independent scalar prefix must not skip a new error case.
    checked = PROGRAM + 'def guard(x: u64) : u64 throws [Bad] := if x = 0 then throw Bad else x\n#eval guard(2)'
    check(checked, 5, 0)
    check(checked.replace('x = 0 then throw', 'x = 2 then throw'), 5, 0, 'unhandled error Bad')
    check('def delayed() : u64 := defer 1; 0', 0, 0)

    # A damaged receipt, a busy DB, or a symlink cannot bless an obligation.
    with sqlite3.connect(database) as db:
        db.execute('UPDATE proofs SET receipt = zeroblob(32)')
    check(PROGRAM, 0, 5)
    with db:
        db.execute('BEGIN EXCLUSIVE')
        assert 'cache disabled' in check(PROGRAM, 0, 5)['output']
    db.close()
    check(PROGRAM, 5, 0)
    database.rename(database.with_suffix('.saved'))
    database.symlink_to(other)
    assert 'cache disabled' in check(PROGRAM, 0, 5)['output']
    assert other.read_bytes() == b'never use this project-local cache'
    database.unlink()
    database.with_suffix('.saved').rename(database)

    # Even a wrapper that runs exactly the same binary has a different key.
    compiler.rename(compiler.with_suffix('.real'))
    compiler.write_text('#!/bin/sh\nexec "$0.real" "$@"\n')
    compiler.chmod(0o700)
    check(PROGRAM, 0, 5)
    source.write_text(PROGRAM.replace(':= 1', ':= 3'))
    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(lambda _: run('check', '--incremental', '--json'), range(4)):
            assert result.returncode == 0 and json.loads(result.stdout)['ok'], result
    check(source.read_text(), 5, 0)
    compiler.write_text('#!/bin/sh\nexit 0\n')
    broken = run('check', '--json', '--incremental')
    assert broken.returncode != 0 and 'incomplete proof cache protocol' in json.loads(broken.stdout)['diagnostic']


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(dir=ROOT / '.fire-build', prefix='check-proof-') as directory:
        test(Path(directory))
    print('PASS: native incremental proof reuse, invalidation, isolation and failure handling')
