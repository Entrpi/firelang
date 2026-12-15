"""Build a total Fire decision tree, prove it and exhaust its eight inputs in Wasm."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from check import Checker
from syntax import parse
from wasm import emit_wasm

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = (4,) * 8


def source(genes):
    if len(genes) != 8 or any(type(v) is not int or not 1 <= v <= 7 for v in genes):
        raise ValueError('invalid preview genes')

    def tree(values, depth=0):
        if len(values) == 1:
            return str(values[0])
        mid = len(values) // 2
        no, yes = tree(values[:mid], depth + 1), tree(values[mid:], depth + 1)
        if yes == no:
            return yes
        test = ('failed', 'early', 'late')[depth]
        return f'(if {test} then {yes} else {no})'

    # Only bounded literals and these three boolean tests may vary. Do not
    # accept new declarations, copy user expressions or splice archived text.
    return ('-- Fire Code preview v1: ' + ''.join(map(str, genes)) + '\n'
            'def head(failed: bool, early: bool, late: bool) : u64\n'
            '  ensures 1 <= result && result <= 7\n'
            f':= {tree(genes)}\n')


def identity(genes):
    return sha256(source(genes).encode('ascii')).hexdigest()


def compile_policy(genes):
    declarations = parse(source(genes))
    checked = Checker().check(declarations)
    return base64.b64encode(emit_wasm(declarations, checked)).decode('ascii')


def evaluate(batch, node, work):
    if not 1 <= len(batch) <= 16:
        raise ValueError('invalid generation size')
    modules = [compile_policy(g) for g in batch]
    # No PATH, credentials, source paths, user logs or inherited descriptors
    # reach Node. No Wasm bytes from disk or from a model are ever executed.
    argv = ['/usr/bin/sandbox-exec', '-D', f'NODE={node}', '-D', f'PROJECT={ROOT}',
            '-p', (HERE / 'worker.sb').read_text(), node, '--permission', '--no-addons',
            '--max-old-space-size=32', '-e', (HERE / 'worker.js').read_text()]
    run = subprocess.run(argv, cwd=work, env={}, input=json.dumps(modules),
                         text=True, stdout=subprocess.PIPE, timeout=5, check=True)
    return validate(batch, json.loads(run.stdout))


def validate(batch, tables):
    if not isinstance(tables, list) or len(tables) != len(batch):
        raise ValueError('incomplete Wasm batch')
    for table, genes in zip(tables, batch):
        if not isinstance(table, list) or any(type(v) is not int for v in table) or tuple(table) != genes:
            raise ValueError('Wasm output disagrees with the policy; refusing to proceed')
    return tables
