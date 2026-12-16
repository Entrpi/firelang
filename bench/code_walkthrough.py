#!/usr/bin/env python3
"""Drive one live Fire Code session: four Bash reads, greeting, recall (7 model calls)."""
import argparse
import os
from pathlib import Path
import pty
import re
import secrets
import select
import signal
import subprocess
import tempfile
import time
import tty


STAGES = ('scene', 'tiles', 'shade', 'frame')
READS = [f'cat {name}.py' for name in STAGES]
PROMPT = b'fire> '
APPROVAL = b'  Run this command locally and share its output? [y/N] '


def fixture(root):
    tags = [secrets.token_hex(4) for _ in STAGES]
    bodies = [
        'def project(points):\n    return [(round(x), round(y), c) for x, y, c in points]',
        'def bin_pixels(pixels):\n    bins = {}\n    for x, y, c in pixels:\n'
        '        bins.setdefault((x // 32, y // 32), []).append((x, y, c))\n    return bins',
        'def shade_tile(tile):\n    return [(x, y, LUT[c]) for x, y, c in tile]',
        'from scene import project\nfrom tiles import bin_pixels\nfrom shade import shade_tile\n\n'
        'def render(points):\n    bins = bin_pixels(project(points))\n'
        '    return [pixel for key in sorted(bins) for pixel in shade_tile(bins[key])]',
    ]
    for i, (name, tag, body) in enumerate(zip(STAGES, tags, bodies)):
        table = ''.join(f'    {k}: ({k}, {(k * 37 + i) % 256}, {255-k}),\n' for k in range(256))
        (root / f'{name}.py').write_text(f'STAGE_ID = "{tag}"\n{body}\n\nLUT = {{\n{table}}}\n')
    return ' '.join(tags)


def tasks():
    yield ('Walk through this synthetic rendering codebase. Use exactly four separate Bash calls in order, '
           'one per step, with these exact commands: ' + ', '.join(READS) + '. No other tools or changes. '
           'After all four, explain how render goes from input to output in one sentence, naming all four '
           'functions. Do not mention stage IDs.')
    yield 'Say hi again. Reply with only hi. No tools.'
    yield ('From the earlier Bash results, what were the four STAGE_ID strings in read order? '
           'Reply with only those exact strings separated by single spaces. No tools.')


def receive(fd):
    end = time.monotonic() + 150
    buf = bytearray()
    while not buf.endswith((PROMPT, b'[y/N] ')):
        if not select.select([fd], [], [], max(0, end - time.monotonic()))[0]:
            raise SystemExit('Fire timed out waiting for input')
        part = os.read(fd, 8192)
        if not part or len(buf) > 65536:
            raise SystemExit(f'Fire stopped unexpectedly: {bytes(buf[-400:])!r}')
        buf.extend(part)
    return bytes(buf)


def measure(text, index, previous, websocket):
    # The plain REPL prints cumulative provider counters after *each* step.
    # A turn's cache rate is the ratio of deltas, not the final step's rate.
    meter = re.fullmatch(
        rb'  \[requests (\d+) \| tools (\d+) \| request bytes \d+ \| reported tokens (\d+) '
        rb'\| elapsed \d+s \| chatgpt (?:WebSocket|HTTP/(?:2|1\.1))\]\n  \[input (\d+) \| cached (\d+) \(\d+%\) '
        rb'\| uncached (\d+) \| output (\d+)\]\nfire> ', text)
    if not meter or websocket != (b'chatgpt WebSocket]' in text):
        raise SystemExit(f'Unexpected turn, transport or missing usage: {text[:300]!r}')
    calls, tools, total, inputs, cached, uncached, output = map(int, meter.groups())
    if (calls, tools) != (5 + index, 4) or total != inputs + output or inputs != cached + uncached:
        raise SystemExit('Unexpected model/tool counts or inconsistent provider totals')
    n, c = inputs - previous[0], cached - previous[1]
    if not 0 <= c <= n or not n:
        raise SystemExit('Invalid turn counters')
    report(('Walkthrough', 'Greeting', 'Recall')[index], n, c)
    return inputs, cached


def report(label, inputs, cached):
    print(f'{label}: {cached / inputs:.1%} cached, {cached:,} reused, {inputs - cached:,} uncached', flush=True)


def drive(master, answers, expected, websocket):
    if not receive(master).endswith(PROMPT):
        raise SystemExit('Unexpected startup prompt')
    counters = (0, 0)
    for i, task in enumerate(tasks()):
        start = time.monotonic()
        offset = answers.tell()
        os.write(master, task.encode() + b'\n')
        if i == 0:
            for j, cmd in enumerate(READS):
                text = receive(master)
                # Match the *entire* request, never a suffix of a multiline command.
                prefix = rb'exit=0\n  \[requests [^\n]+\]\n  \[input [^\n]+\]\n' if j else b''
                if not re.fullmatch(prefix + rb'  bash \[\d+s\] ' +
                                    re.escape(cmd.encode() + b'\n' + APPROVAL), text):
                    raise SystemExit(f'Expected only {cmd}: {text[:300]!r}')
                print(f'Approving: {cmd}', flush=True)
                os.write(master, b'y\n')
        text = receive(master)
        if i == 0:
            if not text.startswith(b'exit=0\n'):
                raise SystemExit('Fourth command failed')
            # The fourth tool result has its own meter before the final answer.
            text = text.split(b'\n', 3)[-1]
        counters = measure(text, i, counters, websocket)
        reply = os.pread(answers.fileno(), answers.tell() - offset, offset).decode().strip()
        print(f'{time.monotonic() - start:.1f}s: {reply!r}', flush=True)
        if i == 0 and (not all(f in reply for f in ('render', 'project', 'bin_pixels', 'shade_tile')) or
                       any(tag in reply for tag in expected.split())):
            raise SystemExit('Incomplete walkthrough or leaked recall answer')
        if (i == 1 and reply.lower() != 'hi') or (i == 2 and reply != expected):
            raise SystemExit('Incorrect follow-up')
    report('Session', *counters)


def run(command, root, expected):
    # Use a private terminal for Fire's confirmation prompts. Keep answers on
    # stdout, separate from approvals and usage. Never auto-approve arbitrary Bash.
    master, slave = pty.openpty()
    tty.setraw(slave)
    env = dict(HOME=os.environ['HOME'], PATH=os.environ['PATH'], TERM='dumb', NO_COLOR='1')
    if 'CODEX_HOME' in os.environ:
        env['CODEX_HOME'] = os.environ['CODEX_HOME']
    try:
        with tempfile.TemporaryFile() as answers:
            proc = subprocess.Popen(command, cwd=root, env=env, stdin=slave, stderr=slave,
                                    stdout=answers, start_new_session=True)
            try:
                drive(master, answers, expected, '--ws' in command)
                os.write(master, b'/quit\n')
                if proc.wait(timeout=10):
                    raise SystemExit('Fire exited unsuccessfully')
            finally:
                if proc.poll() is None:
                    os.write(master, b'/quit\n')
                    try:
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        tty.tcflush(slave, tty.TCIOFLUSH)  # On macOS, unread output keeps a killed child from exiting.
                        proc.wait()
    finally:
        os.close(master)
        os.close(slave)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firec', type=Path)
    parser.add_argument('--model', default='chatgpt-new/gpt-6.3-astra')
    parser.add_argument('--ws', action='store_true', help='use native Responses WebSockets')
    args = parser.parse_args()
    command = [str(args.firec.resolve()), 'code', 'normal', '--model', args.model,
               '--max-model-calls', '6', '--max-run-tool-calls', '4']
    if args.ws:
        command.append('--ws')
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        run(command, root, fixture(root))


if __name__ == '__main__':
    main()
