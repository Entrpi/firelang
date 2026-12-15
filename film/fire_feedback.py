"""Check one proposed Fire expression against a trusted template without running it.

The checkout, local toolchain and template are trusted. The comparison protects
the fixed declarations and contracts. This tool is not a sandbox.
"""
import argparse
from dataclasses import fields, is_dataclass, replace
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from syntax import Def, Eval, FireError, _lex, parse
sys.path.pop(0)


def _semantic(node):
    """Keep every field except source offsets, which shift after replacement."""
    if is_dataclass(node):
        return (type(node), tuple(_semantic(getattr(node, f.name)) for f in fields(node)
                                  if f.name not in ('pos', 'param_positions')))
    if isinstance(node, (list, tuple)):
        return tuple(map(_semantic, node))
    return node


def _propose(source, name, expression):
    if (not expression.strip() or expression.splitlines() != [expression]
            or '--' in expression or len(expression) > 262144):
        raise ValueError('Provide one nonempty line of Fire without comments.')
    expr = parse('#eval ' + expression)
    if len(expr) != 1 or not isinstance(expr[0], Eval):
        raise ValueError('Provide only the expression, without declarations.')
    original = parse(source)
    matches = [i for i, d in enumerate(original) if isinstance(d, Def) and d.name == name]
    if len(matches) != 1:
        raise ValueError('Expected one function named ' + name)
    i = matches[0]
    target = original[i]
    end = original[i + 1].pos if i + 1 < len(original) else len(source)
    tokens = [t for t in _lex(source) if target.pos <= t.pos < end]
    if tokens[0].text != 'def':
        raise ValueError('Only ordinary def bodies can be replaced.')
    # A contract can contain its own let binding. Skip its assignment token.
    marker = next(j for j, t in enumerate(tokens) if t.text == ':=' and tokens[j-2].text != 'let')
    start = tokens[marker + 1].pos
    if '\n' in source[start:tokens[-1].pos]:
        raise ValueError('The template body must fit on a single line.')
    body = source[start:end].split('\n', 1)[0].split('--', 1)[0].rstrip()
    proposed = source[:start] + expression.strip() + source[start + len(body):]
    expected = original.copy()
    expected[i] = replace(target, body=expr[0].body)
    if _semantic(parse(proposed)) != _semantic(expected):
        raise ValueError('The proposal must change only the requested function body.')
    return proposed


def _run(*cmd):
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=30)
    if proc.returncode not in (0, 1) or not proc.stdout:
        raise RuntimeError(proc.stderr.strip() or 'Fire failed without a report.')
    return proc.returncode == 0, json.loads(proc.stdout)


def feedback(template: Path, name: str, expression: str) -> dict:
    """Return both checkers' diagnostics and the first concrete failing input."""
    try:
        if template.suffix != '.fire':
            raise ValueError('Supply a trusted .fire template.')
        source = _propose(template.read_text(encoding='utf-8'), name, expression)
        compiler = ROOT / '.fire-build/firec'
        if not compiler.is_file() or not os.access(compiler, os.X_OK):
            raise ValueError('Build the native Fire compiler first.')
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp) / 'proposal.fire'
            candidate.write_text(source, encoding='utf-8')
            lint_ok, diagnostics = _run(sys.executable, '-B', 'fire', 'lint', '--json', candidate)
            check_ok, report = _run('./firec', 'check', '--json', candidate)
        if (not isinstance(diagnostics, list) or not isinstance(report, dict)
                or report.get('command') != 'check' or report.get('ok') is not check_ok
                or not report.get('output' if check_ok else 'diagnostic')):
            raise ValueError('Unexpected Fire report.')
        example = {}
        for entry in diagnostics:
            entry['path'] = template.name
            if entry['severity'] == 'error':
                lint_ok = False
                match = re.search(r'^ +counterexample: (.+)$', entry['message'], re.M)
                if match and not example:
                    for item in match.group(1).split(', '):
                        key, value = item.split(' = ')
                        example[key] = json.loads(value)
        if not check_ok:
            diagnostics.append(dict(severity='error', code='check', message=report['diagnostic']))
        return dict(ok=lint_ok and check_ok, diagnostics=diagnostics, counterexample=example)
    except (OSError, ValueError, FireError, RuntimeError, subprocess.SubprocessError,
            KeyError, IndexError, TypeError, StopIteration) as error:
        failure = dict(severity='error', code='feedback', message=str(error))
        return dict(ok=False, diagnostics=[failure], counterexample={})


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('template', type=Path)
    cli.add_argument('name')
    # Treat a proposal that starts with "--" as data, never a command flag.
    cli.add_argument('expression', nargs=argparse.REMAINDER)
    args = cli.parse_args()
    result = feedback(args.template, args.name, ' '.join(args.expression))
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result['ok'] else 1)
