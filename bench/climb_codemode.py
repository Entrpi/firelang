#!/usr/bin/env python3
"""Live tool-choice benchmark. Only the explicitly selected model routes incur calls."""
import argparse
import json
import os
from pathlib import Path
import pty
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import time
import tty

sys.path.insert(0, str(Path(__file__).resolve().parent))
from code_walkthrough import fixture, receive, PROMPT


ASTRA = 'chatgpt-new/gpt-6.3-astra'
FILE_QUESTION = b'  Allow this file operation and share its result? [y/N] '
USAGE = re.compile(rb'  \[input (\d+) \| cached (?:unknown|(\d+) \(\d+%\) \| uncached \d+) \| output (\d+)\]')


def cases(root, case):
    if case == 'render':
        tags = fixture(root)
        return [
            ('Walk through this synthetic rendering codebase. Inspect scene.py, tiles.py, shade.py, and frame.py. '
             'Explain how render goes from input to output in one sentence, naming all four functions. '
             'Do not mention stage IDs. Read only, no changes.',
             lambda s: all(f in s.lower() for f in ('render', 'project', 'bin_pixels', 'shade_tile', '32', 'rgb')) and
             not any(tag in s for tag in tags.split())),
            ('Say hi again. Reply with only hi. No tools.', lambda s: s.lower() == 'hi'),
            ('From the earlier results, what were the four STAGE_ID strings in order scene, tiles, shade, frame? '
             'Reply with only those exact strings separated by single spaces. Do not read files again.', lambda s: s == tags)]
    if case == 'project':
        # Exercise two native projections, not just read_file and peek. Both
        # inputs fit the workspace limit but full reads waste most of a turn.
        tag = secrets.token_hex(6)
        counts = [secrets.randbelow(1000) for _ in range(320)]
        (root / 'build.json').write_text(json.dumps({'history': list(range(1500)), 'release': {'tag': tag}}))
        (root / 'jobs.csv').write_text(''.join(f'job-{i},{n}\n' for i, n in enumerate(counts)))
        return [('Read only. Get release.tag from build.json and the sum of column 2 in jobs.csv '
                 '(comma-separated, no header). Reply with only the tag and the sum separated by one space.',
                 lambda s: s == f'{tag} {sum(counts)}')]
    # Evidence away from the head, followed by a question that requires a
    # different region of the same snapshot. Blind truncation cannot pass.
    first, last = secrets.token_hex(5), secrets.token_hex(5)
    data = [f'route_{i:03} = worker-{i % 31}\n' for i in range(500)]
    data[243], data[493] = f'primary = {first}\n', f'fallback = {last}\n'
    (root / 'routes.conf').write_text(''.join(data))
    return [('What is the exact primary value in routes.conf? Reply with only the value. Read only.', lambda s: s == first),
            ('Now give the fallback value from that file without reading the file again. Reply with only the value.', lambda s: s == last)]


def approve(block, paths):
    # No shell, writes or free-form commands. Never match the suffix of a
    # multiline shell proposal as a file permission request.
    if not block.endswith(FILE_QUESTION):
        return False
    # Direct native calls in one batch log an exit code before the next prompt.
    match = re.fullmatch(rb'(?:  \[(?:requests|input) [^\n]*\]\n|exit=0\n)*  (read_file|fgrep|ffd|fdu|fjq|fawk) (\{[^\n]*\})\n',
                         block[:-len(FILE_QUESTION)])
    return bool(match and json.loads(match[2]).get('path') in paths)


def drive(master, home, root, tasks, verbose):
    if not receive(master).endswith(PROMPT):
        raise RuntimeError('missing initial prompt')
    paths = {'.'} | {p.name for p in root.iterdir()}
    checks, reads, denied, log = [], 0, 0, bytearray()
    start = time.monotonic()
    for i, (prompt, check) in enumerate(tasks):
        os.write(master, prompt.encode() + b'\n')
        while True:
            block = receive(master)
            log.extend(block)
            if block.endswith(PROMPT):
                break
            ok = i == 0 and approve(block, paths)
            reads += int(ok)
            denied += int(not ok)
            os.write(master, b'y\n' if ok else b'n\n')
        path = next(home.glob('.fire-code/*/transcript.json'), None)
        if not path:
            raise RuntimeError('no transcript; check route and credentials')
        items = json.loads(path.read_text())['items']
        answer = items[-1] if items else {}
        if answer.get('role') != 'assistant' or answer.get('tool_calls'):
            raise RuntimeError('incomplete turn; check provider, model or call budget')
        checks.append(check(answer['content'].strip()))
    calls = [c['function'] for item in items for c in item.get('tool_calls', [])]
    results = [item['content'] for item in items if item['role'] == 'tool']
    if verbose:
        for call in calls:
            print(json.dumps(call), file=sys.stderr)
    meters = re.findall(rb'  \[requests (\d+) \| tools (\d+) \| request bytes (\d+) [^\n]+\]', log)
    usage = USAGE.findall(log)
    inputs, cached, outputs = usage[-1] if usage and len(usage) == len(meters) else (None, None, None)
    return dict(checks=checks, seconds=round(time.monotonic() - start, 2),
                requests=int(meters[-1][0]) if meters else None, reads=reads, denied=denied,
                codemode=sum(c['name'] == 'codemode' for c in calls),
                tool_bytes=sum(len(s.encode()) for s in results),
                request_bytes=sum(int(m[2]) for m in meters) if meters and int(meters[-1][0]) == len(meters) else None,
                input_tokens=int(inputs) if inputs else None, output_tokens=int(outputs) if outputs else None,
                uncached=int(inputs) - int(cached) if cached else None,
                websocket=b' WebSocket]' in log)


def trial(firec, model, key, case, verbose, lines):
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as out:
        root, home = Path(tmp) / 'work', Path(tmp) / 'home'
        root.mkdir()
        home.mkdir(mode=0o700)
        tasks = cases(root, case)
        env = dict(PATH=os.environ['PATH'], HOME=str(home), TERM='dumb', NO_COLOR='1', FIRE_INTERACTIONS_STORE='0')
        if lines:
            env['FIRE_CODE_PEEK_LINES'] = str(lines)
        args = [firec, 'code', 'normal', '--model', model, '--max-model-calls', '6', '--max-run-tool-calls', '12']
        if key == 'ChatGPT login':
            env['CODEX_HOME'] = os.environ.get('CODEX_HOME') or str(Path.home() / '.codex')
            args.append('--ws')
        else:
            env[key] = os.environ[key]
        args.append('-c')
        master, slave = pty.openpty()
        try:
            tty.setraw(slave)
            with subprocess.Popen(args, cwd=root, env=env, stdin=slave, stderr=slave,
                                  stdout=out, start_new_session=True) as proc:
                try:
                    row = drive(master, home, root, tasks, verbose)
                    os.write(master, b'/quit\n')
                    if proc.wait(timeout=10):
                        raise RuntimeError('Fire exited unsuccessfully')
                    return row
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGKILL)
                        tty.tcflush(slave, tty.TCIOFLUSH)  # On macOS, unread output keeps a killed child from exiting.
        finally:
            os.close(master)
            os.close(slave)


def evaluate(args, firec, model, key, lines):
    rows = []
    selected = {'both': ['render', 'lookup'], 'all': ['render', 'lookup', 'project']}
    for case in selected.get(args.case, [args.case]):
        for run in range(args.repeat):
            row = trial(firec, model, key, case, args.verbose, lines)
            print(json.dumps(dict(model=model, case=case, run=run + 1, lines=lines, **row)), flush=True)
            rows.append(dict(case=case, **row))
    if any(not all(r['checks']) or r['denied'] or not r['reads'] or
           (r['case'] != 'project' and not r['codemode']) for r in rows):
        return None
    # Prefer fewer round trips, then less tool traffic. Cache warmth and
    # token accounting vary across routes, so keep them out of the ranking.
    if any(not r['requests'] for r in rows):
        return None
    return sum(r['requests'] for r in rows), sum(r['tool_bytes'] for r in rows)


def climb(args, firec, model, key):
    best, score = None, None
    # Start at 12, descend in coarse steps, then refine the last improvement.
    tried = set()
    for step in (0, 4, 4, 2, 1):
        candidate = 12 if best is None else best - step
        if candidate < 1 or candidate in tried:
            continue
        tried.add(candidate)
        result = evaluate(args, firec, model, key, candidate)
        if result is not None and (score is None or result < score):
            best, score = candidate, result
        elif not best:
            return False
    print(json.dumps(dict(model=model, recommended_peek_lines=best, score=score)), flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    parser.add_argument('--model', action='append', help='repeat provider/model for each live route; default Astra')
    parser.add_argument('--case', choices=['render', 'lookup', 'project', 'both', 'all'], default='both')
    parser.add_argument('--repeat', type=int, choices=range(1, 11), default=1)
    parser.add_argument('--verbose', action='store_true', help='show model tool choices on stderr')
    parser.add_argument('--climb', action='store_true', help='test up to five preview sizes; report a recommendation only')
    args = parser.parse_args()
    firec = str(args.firec.resolve(strict=True))
    registry = subprocess.check_output([firec, 'code', '--providers'], text=True)
    keys = {p: k for p, _, k in (s.split(None, 2) for s in registry.splitlines()[1:])}
    keys['chatgpt-new'] = keys['chatgpt']
    failed = False
    for model in args.model or [ASTRA]:
        provider, _, name = model.partition('/')
        if not name or provider not in keys or provider == 'compatible':
            parser.error('use a built-in provider/model route')
        key = keys[provider]
        if key != 'ChatGPT login' and not os.environ.get(key):
            print(json.dumps(dict(model=model, skipped='missing ' + key)), flush=True)
            failed = True
            continue
        if args.climb:
            if args.case in ('lookup', 'project'):
                parser.error('--climb needs the render case')
            failed |= not climb(args, firec, model, key)
        else:
            failed |= evaluate(args, firec, model, key, None) is None
    sys.exit(int(failed))


if __name__ == '__main__':
    main()
