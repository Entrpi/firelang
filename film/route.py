"""Proof-gated, first-improvement search for a smaller eight-stop Wasm timetable."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / 'examples/town.fire'
RULE = '(i + 1) % 8'


def neighbors(expr):
    # Inline a temporary, then replace a conditional wrap with a remainder.
    # Also consider dropping the guard: cheaper, but not necessarily legal.
    if expr.startswith('let j := i + 1; '):
        yield 'i + 1'
        yield expr.split('; ')[1].replace('j', '(i + 1)')
    elif expr.startswith('if '):
        yield '0'
        yield RULE
    elif expr == RULE:
        yield 'i'
        yield '(i + 1) % 7'


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, timeout=30, text=True)


def climb(out):
    out.mkdir(parents=True, exist_ok=True)
    source = DEMO.read_text()
    assert source.count(RULE) == 1
    attempts = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        def measure(expr, parent):
            seq = len(attempts)
            path = work / f'plan{seq}.fire'
            wasm = path.with_suffix('.wasm')
            path.write_text(source.replace(RULE, expr))
            row = dict(id=seq, parent=parent, body=expr)
            attempts.append(row)
            cmd = [ROOT / 'firec', 'wasm', path, '-o', wasm]
            p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=30)
            if p.returncode:
                if not any(reason in p.stderr for reason in ('postcondition', 'theorem')):
                    raise RuntimeError(p.stderr)
                row['rejected'] = p.stderr.splitlines()[0].split('.fire:')[-1]
                print('rejected by proof:', expr)
                return None
            # Compare the *actual* exports at every valid input; check the guard too.
            run('node', '-e', '''const {readFileSync} = require('node:fs');
const m = new WebAssembly.Module(readFileSync(process.argv[1]));
if (WebAssembly.Module.imports(m).length) throw Error('expected a pure module');
const {next} = new WebAssembly.Instance(m).exports;
for (let i=0n;i<8n;++i) if (next(i)!==(i+1n)%8n) throw Error('route mismatch');
require('node:assert').throws(() => next(8n), WebAssembly.RuntimeError);''', wasm)
            row['bytes'] = wasm.stat().st_size
            print(row['bytes'], 'bytes:', expr)
            return row

        best = measure('let j := i + 1; if j = 8 then 0 else j', None)
        while True:
            for expr in neighbors(best['body']):
                candidate = measure(expr, best['id'])
                if candidate and candidate['bytes'] < best['bytes']:
                    best = candidate
                    break
            else:
                break
        if best['body'] != RULE or not best['bytes'] < attempts[0]['bytes']:
            raise RuntimeError('The final route is not the measured winner')
        # Capture the native evaluation and both theorem names, not a mock terminal.
        report = run(sys.executable, ROOT / 'fire', 'check', DEMO)
        native = run(ROOT / 'firec', 'run', DEMO)
        assert 'proved wraps' in report and 'proved advances' in report
        assert native.splitlines() == ['next(6) = 7', 'next(7) = 0']
        evidence = dict(attempts=attempts, winner=best['id'], check=report, native=native)
        (out / 'proof.json').write_text(json.dumps(evidence, indent=2) + '\n')
        print(native, end='')


if __name__ == '__main__':
    climb(ROOT / 'dist/in-this-town')
