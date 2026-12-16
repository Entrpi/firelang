#!/usr/bin/env python3
"""Opt-in live Astra trial (four requests): python3 -I -B bench/climb_swarm_edit.py ./firec"""
import argparse
import json
import os
from pathlib import Path
import pty
import re
import signal
import subprocess
import sys
import tempfile
import time
import tty

sys.path.insert(0, str(Path(__file__).resolve().parent))
from climb_swarm import ASTRA, FILE_QUESTION, METER, PROMPT, USAGE, receive


BEFORE = {'a.py': b'def double(x):\n    return x * 3\n', 'b.py': b'def increment(x):\n    return x - 1\n'}
AFTER = {'a.py': b'def double(x):\n    return x * 2\n', 'b.py': b'def increment(x):\n    return x + 1\n'}
TASK = ('Delegate exactly two independent edits in one swarm call. Each job has only name, task and edit. '
        'For edit="a.py" fix double(x) to return x * 2. For edit="b.py" fix increment(x) to return x + 1. '
        'Each writer gets its own snapshot. Have each return only JSON with old_string and new_string, '
        'no path, changing only the expression. No other tools or changes. Briefly report verification.')
BANNER = b'  automatic advisers: 2 (scoped edits, same model)'
WAVE = re.compile(rb'  wave 1 \| ([A-Za-z0-9_.-]{1,48}) \| (dispatch|completed)(?: \(patch verified\))? \| [ -~]+')
SUMMARY = re.compile(rb'  swarm \| 2 completed \(0 reused\), 0 failed, 0 blocked \| \d+ ms')


def approve(block, root, reads, edits):
    # Reject the entire block on any unexpected line, including a multiline bash proposal.
    *prefix, request, question = block.split(b'\n')
    if not reads and (not prefix or prefix.pop(0) != BANNER):
        return False
    if question != FILE_QUESTION or not all(WAVE.fullmatch(s) or SUMMARY.fullmatch(s) for s in prefix):
        return False
    match = re.fullmatch(rb'  (read_file|edit_file) (\{.*\})', request)
    if not match:
        return False
    args = json.loads(match[2])
    # fileApproval prints compact JSON. Round-trip to reject duplicate keys.
    path = args.get('path')
    if json.dumps(args, separators=(',', ':')).encode() != match[2] or path not in BEFORE:
        return False
    before = (root / path).read_bytes()
    if before != BEFORE[path]:
        return False
    if match[1] == b'read_file':
        if set(args) != {'path'} or path in reads:
            return False
        reads.add(path)
    else:
        if set(args) != {'path', 'old_string', 'new_string'} or path not in reads or path in edits:
            return False
        old, new = args['old_string'].encode(), args['new_string'].encode()
        if not old or before.find(old) < 0 or before.find(old) != before.rfind(old) or before.replace(old, new) != AFTER[path]:
            return False
        edits.add(path)
    return True


def check(home, root, trace):
    transcript, = home.glob('.fire-code/*/transcript.json')
    user, assistant, result, answer = json.loads(transcript.read_text())['items']
    call, = assistant['tool_calls']
    fn = call['function']
    # Fire persists the Responses function_call_output as a tool message with a runtime suffix.
    if (user['content'] != TASK or fn['name'] != 'swarm' or result['role'] != 'tool' or
            result['tool_call_id'] != call['id'] or answer['role'] != 'assistant' or answer.get('tool_calls')):
        raise RuntimeError('unexpected turn')
    jobs = json.loads(fn['arguments'])['jobs']
    reports = json.loads(result['content'].partition('\n[runtime:')[0])
    names = {j['name'] for j in jobs}
    verified = [r['name'] for r in reports if r['status'] == 'completed' and r.get('verified') is True]
    routing = (len(jobs) == len(names) == len(reports) == 2 and {j['edit'] for j in jobs} == set(AFTER) and
               all(not j.get('after') and not j.get('depends_on') for j in jobs) and
               sorted(verified) == sorted(names) and
               all(sorted(n for n, s in trace if s == state) == sorted(names) for state in ('dispatch', 'completed')))
    exact = {p: (root / p).read_bytes() for p in AFTER} == AFTER
    if exact:
        # Test only the known constants after BOTH files match, never import or reopen a candidate.
        scope = {}
        for source in AFTER.values():
            exec(source, scope)
        exact = scope['double'](5) == 10 and scope['increment'](5) == 6
    return dict(workers=len(names), verified=len(verified), routing_ok=routing, correct=exact)


def drive(master, home, root):
    if not receive(master).endswith(PROMPT):
        raise RuntimeError('missing initial prompt')
    start = time.monotonic()
    os.write(master, TASK.encode() + b'\n')
    reads, edits, trace = set(), set(), []
    while True:
        block = receive(master)
        lines = block.split(b'\n')
        for line in lines:
            wave = WAVE.fullmatch(line)
            if wave:
                trace.append((wave[1].decode(), wave[2].decode()))
        if lines[-1] == PROMPT:
            break
        if not approve(block, root, reads, edits):
            raise RuntimeError('refusing unexpected approval request')
        os.write(master, b'y\n')
    meter, usage = METER.fullmatch(lines[-3]), USAGE.fullmatch(lines[-2])
    if not meter or not usage or reads != edits or len(edits) != 2:
        raise RuntimeError('missing WebSocket usage or incomplete approvals')
    totals = dict(zip(('requests', 'tools', 'reported_tokens', 'input_tokens', 'cached_tokens', 'output_tokens'),
                      (int(n) if n else None for n in meter.groups() + usage.groups())))
    return dict(seconds=round(time.monotonic() - start, 3), reads=len(reads), edits=len(edits),
                **totals, **check(home, root, trace))


def trial(firec):
    with tempfile.TemporaryDirectory() as tmp:
        root, home = Path(tmp) / 'work', Path(tmp) / 'home'
        root.mkdir()
        home.mkdir(mode=0o700)
        for path, source in BEFORE.items():
            (root / path).write_bytes(source)
        env = dict(PATH=os.environ['PATH'], HOME=str(home), TERM='dumb', NO_COLOR='1',
                   CODEX_HOME=os.environ.get('CODEX_HOME') or str(Path.home() / '.codex'))
        args = [firec, 'code', 'normal', '--model', ASTRA, '--ws', '--swarm', 'auto', '--swarm-edit', 'a.py',
                '--swarm-edit', 'b.py', '--swarm-trace', '--max-model-calls', '4', '--max-run-tool-calls', '5', '-c']
        master, slave = pty.openpty()
        try:
            tty.setraw(slave)
            with subprocess.Popen(args, cwd=root, env=env, stdin=slave, stderr=slave,
                                  stdout=subprocess.DEVNULL, start_new_session=True) as proc:
                try:
                    row = drive(master, home, root)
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    args = parser.parse_args()
    try:
        row = trial(str(args.firec.resolve(strict=True)))
    except RuntimeError as exc:
        row = dict(correct=False, error=str(exc))
    except (Exception, SystemExit) as exc:
        # receive() may include untrusted terminal bytes in a diagnostic.
        row = dict(correct=False, error=type(exc).__name__)
    print(json.dumps(dict(model=ASTRA, **row)))
    sys.exit(int(not (row['correct'] and row['routing_ok'] and row['requests'] == 4)))
