#!/usr/bin/env python3
"""Measure prompt cache reads on two synthetic Fire Code sessions."""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from typing import NamedTuple


def workloads(swarm=0):
    # Fresh prefixes per run. Give advisers a longer shared prefix while
    # keeping each JSONL input below Fire's 16 KiB limit.
    table = [f'{(i * 37 + 11) % 1000:03d}' for i in range(700 if swarm else 210)]
    lead = f'Synthetic reference {secrets.token_hex(6)}. Reply with only the requested number. No tools.\n'
    lead += ''.join(f'entry {i:03d} = {value}\n' for i, value in enumerate(table))
    yield 'table', lead, [(f'Return only the number for entry {i:03d}. No tools.', table[i])
                          for i in (3, 17, 39, 51, 72)]
    values = secrets.SystemRandom().sample(range(100, 999), 700 if swarm else 460)
    code = 'const lookup = {\n' + ''.join(f'  item_{i:03d}: {v},\n' for i, v in enumerate(values)) + '};\n'
    yield 'code', code, [(f'What is lookup.item_{i:03d}? Reply with only the number. No tools.', str(values[i]))
                         for i in (13, 258, 408, 185, 332)]


class Usage(NamedTuple):
    inputs: int
    cached: int
    output: int

    def __sub__(self, other):
        return Usage(self.inputs - other.inputs, self.cached - other.cached, self.output - other.output)

    def check(self, label):
        if self.inputs <= 0 or not 0 <= self.cached <= self.inputs or self.output < 0:
            raise SystemExit(f'{label}: invalid usage counters')


def counter(event, key, label):
    value = event.get(key)
    if type(value) is not int or value < 0:
        raise SystemExit(f'{label}: missing or invalid {key}')
    return value


def usage(event, label, prefix=''):
    if event.get('usage_complete') is not True:
        raise SystemExit(f'{label}: incomplete usage')
    counts = Usage(*(counter(event, prefix + key, label)
                     for key in ('input_tokens', 'cache_read_tokens', 'output_tokens')))
    counts.check(label)
    return counts


def parse_process(stdout, label, expected, swarm):
    # Session counters include advisers, but never span process restarts.
    previous = Usage(0, 0, 0)
    turns, workers = [], {}
    for line in stdout.splitlines():
        event = json.loads(line)
        kind = event.get('type') if isinstance(event, dict) else None
        if kind == 'agent_output':
            worker = counter(event, 'worker', label)
            if not 1 <= worker <= swarm or worker in workers or event.get('status') != 'completed':
                raise SystemExit(f'{label}: failed, duplicate or unexpected worker')
            # Every task is new. Local recovery is not a provider cache hit.
            if event.get('reused') is not False:
                raise SystemExit(f'{label}: expected a fresh worker request')
            workers[worker] = usage(event, label)
            continue
        if kind != 'turn' or not isinstance(event.get('text'), str) or len(workers) != swarm:
            raise SystemExit(f'{label}: unexpected event or incomplete turn')
        if counter(event, 'api_calls', label) != swarm + 1 or counter(event, 'tool_calls', label):
            raise SystemExit(f'{label}: unexpected calls')
        session = usage(event, label, 'session_')
        if counter(event, 'session_tokens', label) != session.inputs + session.output:
            raise SystemExit(f'{label}: inconsistent session total')
        if ('session_uncached_input_tokens' in event and
                counter(event, 'session_uncached_input_tokens', label) != session.inputs - session.cached):
            raise SystemExit(f'{label}: inconsistent cached and uncached inputs')
        coordinator = session - previous
        for counts in workers.values():
            coordinator -= counts
        coordinator.check(label + ' coordinator')
        turns.append((event['text'], coordinator, list(workers.values())))
        previous, workers = session, {}
    if workers or len(turns) != expected:
        raise SystemExit(f'{label}: expected {expected} complete turns')
    return turns


def saved_answers(home, prompts, turns, swarm):
    # agent_output carries status and usage, not the adviser's answer. Check
    # the private checkpoint in acceptance order; never print its contents.
    path, = (home / '.fire-code').glob('*/transcript.json')
    items = json.loads(path.read_bytes())['items']
    width = swarm + 3 if swarm else 2  # user, [advisers, synthesis], final
    if len(items) != width * len(prompts):
        raise SystemExit('Incomplete saved history')
    answers = []
    prefix = 'Unverified adviser suggestion (not a tool result): '
    for i, (prompt, (text, _, _)) in enumerate(zip(prompts, turns)):
        group = items[i * width:(i + 1) * width]
        if (group[0]['role'] != 'user' or group[0]['content'] != prompt or
                group[-1]['role'] != 'assistant' or group[-1]['content'] != text):
            raise SystemExit('Saved history does not match the completed turns')
        replies = []
        for item in group[1:1 + swarm]:
            if item['role'] != 'assistant' or not item['content'].startswith(prefix):
                raise SystemExit('Missing saved worker answer')
            replies.append(item['content'][len(prefix):])
        answers.append(replies)
    return answers


def measure(command, name, prefix, questions, restart=False, swarm=0):
    # Advisers see only the current user message. Keep the changing question last.
    prompts = [(prefix if swarm or not i else '') + q for i, (q, _) in enumerate(questions)]
    lines = [json.dumps({'type': 'user', 'text': prompt}) + '\n' for prompt in prompts]
    turns = []
    with tempfile.TemporaryDirectory() as work:
        env = None
        if restart or swarm:
            home = Path(work).resolve() / 'home'
            home.mkdir(mode=0o700)
            env = dict(os.environ, HOME=str(home))
            env.setdefault('CODEX_HOME', str(Path.home() / '.codex'))
            command = [*command, '-c']  # Must follow all launcher options.
        try:
            batches = [[line] for line in lines] if restart else [lines]
            for batch in batches:
                result = subprocess.run(command, input=''.join(batch), text=True, cwd=work, env=env,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
                                        timeout=132 * len(batch) * (2 if swarm else 1))
                turns.extend(parse_process(result.stdout, name, len(batch), swarm))
            answers = saved_answers(home, prompts, turns, swarm) if restart or swarm else [[]] * len(turns)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
            raise SystemExit(f'{name}: Fire Code failed or returned invalid data') from None

    rows = []
    for i, ((_, answer), (text, coordinator, workers), replies) in enumerate(zip(questions, turns, answers), 1):
        calls = [(coordinator, text.strip() == answer)]
        calls.extend((counts, reply.strip() == answer) for counts, reply in zip(workers, replies))
        rows.append(calls)
        if swarm:
            report(f'{name} {i}', [calls])
        else:
            n, c, _ = coordinator
            print(f'{name} {i}: {c}/{n} cached, {n - c} uncached, correct={calls[0][1]}')
    return rows


def summarize(label, calls):
    usage, correct = zip(*calls)
    n, c, output = map(sum, zip(*usage))
    hits = sum(u.cached > 0 for u in usage)
    print(f'{label}: {c}/{n} cached ({c / n:.1%}), {n - c} uncached, '
          f'{hits}/{len(calls)} hits, {sum(correct)}/{len(calls)} correct, '
          f'{output} output, {n + output} total', flush=True)


def report(label, rows):
    if not rows:
        return
    if len(rows[0]) > 1:
        summarize(label + ' coordinator', [row[0] for row in rows])
        summarize(label + ' workers', [call for row in rows for call in row[1:]])
    summarize(label, [call for row in rows for call in row])


def main():
    parser = argparse.ArgumentParser(
        description=__doc__ + ' Live calls: 2 × turns × (1 + workers); default 10.',
        epilog='--restart and --swarm use a temporary HOME for private checkpoints. '
               'ChatGPT sign-in stays in the original CODEX_HOME.')
    parser.add_argument('binary', type=Path, help='packaged fire-code executable')
    parser.add_argument('--provider', help='native Fire Code provider ID')
    parser.add_argument('--model', required=True, help='provider/model, or a model ID with --provider')
    parser.add_argument('--restart', action='store_true', help='start a fresh -c process per prompt')
    parser.add_argument('--swarm', type=int, choices=range(2, 9), default=0, help='advisers per prompt')
    parser.add_argument('--turns', type=int, choices=range(1, 6), default=5, help='turns per workload (default: 5)')
    args = parser.parse_args()
    command = [str(args.binary.resolve()), 'normal', '--model', args.model, '--max-model-calls', str(1 + args.swarm),
               '--max-run-tool-calls', '0', '--json']
    if args.provider is not None:
        command.extend(['--provider', args.provider])
    if args.swarm:
        command.extend(['--swarm', str(args.swarm)])
    all_rows, warm = [], []
    for name, prefix, questions in workloads(args.swarm):
        rows = measure(command, name, prefix, questions[:args.turns], args.restart, args.swarm)
        report(name + ' follow-ups', rows[1:])
        warm.extend(rows[1:])
        all_rows.extend(rows)
    report('All follow-ups', warm)
    report('Including first turns', all_rows)
    return int(not all(ok for row in all_rows for _, ok in row))


if __name__ == '__main__':
    raise SystemExit(main())
