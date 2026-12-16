#!/usr/bin/env python3
"""Opt-in live Astra comparison. Each selected variant makes two metered turns."""
import argparse
import json
import os
from pathlib import Path
import pty
import random
import re
import signal
import subprocess
import sys
import tempfile
import time
import tty

sys.path.insert(0, str(Path(__file__).resolve().parent))
from climb_codemode import ASTRA, FILE_QUESTION, USAGE
from code_walkthrough import PROMPT, receive


VARIANTS = ('manual', 'solo', 'auto')
FILES = ('routes.conf', 'themes.conf')
TASK = ('Investigate routes.conf and themes.conf independently. If available, use two independent '
        'adviser reviews, one per file. In each file follow active to its entry and find its ID. '
        'Ignore secondary and obsolete. Read only; the only permitted local operation is read_file '
        'on these two paths (including inside Code Mode). Reply with only the two exact IDs, '
        'routes first, separated by a single space.')
GREETING = 'Say hi. Reply with only hi. No tools or delegation.'
BANNER = re.compile(rb'  (?:planned advisers: (\d+) \(no tools|automatic advisers: (\d+) \(read-only), same model\)')
COMPLETED = re.compile(rb'[A-Za-z0-9_.-]{1,48}: completed')
METER = re.compile(rb'  \[requests (\d+) \| tools (\d+) \| request bytes \d+ \| reported tokens (\d+) '
                   rb'\| elapsed \d+s \| chatgpt WebSocket\]')
READS = {b'  read_file {"path":"' + name.encode() + b'"}' for name in FILES}


def fixture(root, seed, manual):
    rng = random.Random(seed)
    ids, jobs = [], []
    for path in FILES:
        entries = {f'entry_{i:03}': f'{rng.getrandbits(40):010x}' for i in range(100)}
        active, secondary, obsolete = rng.sample(list(entries)[10:-10], 3)
        ids.append(entries[active])
        rows = [f'{key}.id={value}' for key, value in entries.items()]
        rows.insert(7, f'obsolete={obsolete}')
        rows.insert(44, f'active={active}')
        rows.insert(91, f'secondary={secondary}')
        (root / path).write_text('\n'.join(rows) + '\n')
        if manual:
            jobs.append(dict(name=Path(path).stem, task=f'Return only the active entry ID in {path}.',
                             code=f'print(read_file("{path}"))'))
    if manual:
        (root / 'plan.json').write_text(json.dumps(jobs))
    return ' '.join(ids)


def approve(block):
    # Match the entire PTY block, not a suffix of a multiline shell proposal.
    lines = block.split(b'\n')
    return (len(lines) >= 2 and lines[-1] == FILE_QUESTION and lines[-2] in READS and
            all(any(p.fullmatch(line) for p in (BANNER, COMPLETED, METER, USAGE)) for line in lines[:-2]))


def turn(master, home, variant, prompt, expected, previous):
    start = time.monotonic()
    os.write(master, prompt.encode() + b'\n')
    greeting = prompt == GREETING
    workers, completed, reads = [], [], 0
    while True:
        block = receive(master)
        for line in block.splitlines():
            banner = BANNER.fullmatch(line)
            if banner:
                workers.append(int(banner[1] or banner[2]))
            if COMPLETED.fullmatch(line):
                completed.append(line)
        if block.endswith(PROMPT):
            break
        if not approve(block):
            raise RuntimeError('refusing unexpected approval request')
        allow = not greeting or (variant == 'manual' and reads < 2)
        reads += int(allow)
        os.write(master, b'y\n' if allow else b'n\n')
    elapsed = time.monotonic() - start

    # Fire meters are cumulative, including worker requests. Only use the final
    # meter of this turn; a tool step is not a completed answer.
    lines = block.splitlines()
    meter = METER.fullmatch(lines[-3]) if len(lines) >= 3 else None
    usage = USAGE.fullmatch(lines[-2]) if len(lines) >= 2 else None
    if not meter or not usage:
        raise RuntimeError('missing final WebSocket usage; check credentials or call budget')
    totals = dict(zip(('requests', 'tools', 'reported_tokens', 'input_tokens', 'cached_tokens', 'output_tokens'),
                      (int(n) if n else None for n in meter.groups() + usage.groups())))
    delta = {k: n - previous.get(k, 0) if n is not None and previous.get(k, 0) is not None else None
             for k, n in totals.items()}
    path = next(home.glob('.fire-code/*/transcript.json'), None)
    items = json.loads(path.read_text())['items'] if path else []
    first = next((i for i, item in enumerate(items) if item['role'] == 'user' and item['content'] == prompt), None)
    if first is None:
        raise RuntimeError('missing turn in private transcript')
    answer = items[-1]
    calls = [c['function'] for item in items[first:] for c in item.get('tool_calls', [])]
    swarms = [json.loads(c['arguments']) for c in calls if c['name'] == 'swarm']
    correct = (answer['role'] == 'assistant' and not answer.get('tool_calls') and
               answer['content'].strip() == expected)
    # A fixed plan also runs on trivial follow-ups. Auto should not.
    automatic = variant == 'auto' and not greeting
    expected_batches = [2] if variant == 'manual' or automatic else []
    routing_ok = (workers == expected_batches and len(completed) == len(set(completed)) == sum(expected_batches)
                  and len(swarms) == int(automatic) and all(s.get('jobs') for s in swarms)
                  and (not greeting or not calls))
    return dict(correct=correct, routing_ok=routing_ok, workers=sum(workers), completed=len(completed),
                swarm_calls=len(swarms), reads=reads, seconds=round(elapsed, 3), **delta), totals


def trial(firec, variant, seed):
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as out:
        root, home = Path(tmp) / 'work', Path(tmp) / 'home'
        root.mkdir()
        home.mkdir(mode=0o700)
        expected = fixture(root, seed, variant == 'manual')
        env = dict(PATH=os.environ['PATH'], HOME=str(home), TERM='dumb', NO_COLOR='1',
                   CODEX_HOME=os.environ.get('CODEX_HOME') or str(Path.home() / '.codex'))
        args = [firec, 'code', 'normal', '--model', ASTRA, '--ws', '--max-model-calls', '6',
                '--max-run-tool-calls', '5']
        if variant == 'manual':
            args.extend(['--swarm-plan', 'plan.json'])
        elif variant == 'auto':
            args.extend(['--swarm', 'auto'])
        master, slave = pty.openpty()
        try:
            tty.setraw(slave)
            with subprocess.Popen(args + ['-c'], cwd=root, env=env, stdin=slave, stderr=slave,
                                  stdout=out, start_new_session=True) as proc:
                try:
                    if not receive(master).endswith(PROMPT):
                        raise RuntimeError('missing initial prompt')
                    task, previous = turn(master, home, variant, TASK, expected, {})
                    hi, totals = turn(master, home, variant, GREETING, 'hi', previous)
                    os.write(master, b'/quit\n')
                    if proc.wait(timeout=10):
                        raise RuntimeError('Fire exited unsuccessfully')
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGKILL)
                        tty.tcflush(slave, tty.TCIOFLUSH)  # On macOS, unread output keeps a killed child from exiting.
        finally:
            os.close(master)
            os.close(slave)
    return dict(task=task, greeting=hi, correct=task['correct'] and hi['correct'],
                routing_ok=task['routing_ok'] and hi['routing_ok'],
                seconds=round(task['seconds'] + hi['seconds'], 3), **totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    parser.add_argument('--variant', choices=VARIANTS + ('all',), required=True)
    parser.add_argument('--seed', type=int, default=42, help='reproduce the same synthetic files across runs')
    args = parser.parse_args()
    firec = str(args.firec.resolve(strict=True))
    failed = False
    for variant in VARIANTS if args.variant == 'all' else (args.variant,):
        try:
            row = trial(firec, variant, args.seed)
        except RuntimeError as exc:
            row = dict(error=str(exc))
        print(json.dumps(dict(model=ASTRA, variant=variant, seed=args.seed, **row)), flush=True)
        failed |= not (row.get('correct') and row.get('routing_ok'))
    sys.exit(int(failed))


if __name__ == '__main__':
    main()
