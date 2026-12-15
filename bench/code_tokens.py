"""Live, no-tool comparison: Fire Code via Graff vs the same Graff CLI directly."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TASKS = [
    ('bits', 'What is the decimal value of (27 XOR 10)?', '17'),
    ('loop', 'In Python, what is sum(i*i for i in range(5))?', '30'),
    ('wrap', 'A ring of size 23 starts at index 19. Advance by 8, wrapping. What is the new index?', '4'),
    ('slice', 'In Python, what is len("abcdefg"[1::2])?', '3'),
]


def fire(model, prompt):
    p = subprocess.run([ROOT / 'firec', 'code', '--model', model, '--max-run-tool-calls', '0',
                        '--max-model-calls', '1', '-p', '-'], input=prompt,
                       capture_output=True, text=True, timeout=160)
    usage = re.findall(r'^  \[input (\d+) \| cached (\d+) \| output (\d+)\]$', p.stderr, re.M)
    if p.returncode or len(usage) != 1 or '[requests 1 | tools 0 |' not in p.stderr:
        raise SystemExit('Fire: expected one successful request, no tool calls and complete token counts')
    return p.stdout.strip(), tuple(map(int, usage[0]))


def direct(model, prompt):
    # Same environment, isolation, tool and retry limits as harness/graff.sh.
    args = [shutil.which('graff'), '--json', '--model', model, '--no-local-tools',
            '--max-run-tool-calls', '0', '--lean', '--no-rlm', '--no-orchestrator',
            '--no-resume', '--no-telemetry', '--max-model-calls', '1',
            '--max-model-attempts', '1', '--no-model-resends']
    env = dict(HOME=os.environ['HOME'], PATH='/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
               GRAFF_LEARNING_PRIVACY='local', GRAFF_FLEET='off', GRAFF_NO_UPDATE_CHECK='1')
    with tempfile.TemporaryDirectory(prefix='fire-tokens-', dir='/tmp') as work:
        p = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True, timeout=125,
                           input=json.dumps({'type': 'user', 'text': prompt}) + '\n')
    events = [json.loads(line) for line in p.stdout.splitlines()]
    turns = [e for e in events if e['type'] == 'turn']
    if (p.returncode or len(turns) != 1 or not turns[0].get('usage_complete') or
            turns[0].get('api_calls') != 1 or turns[0].get('unreported_failed_attempts') or
            any(e['type'] in ('error', 'tool_call', 'tool_rejected') for e in events)):
        raise SystemExit('Graff: expected one successful request, no tool calls and complete token counts')
    turn = turns[0]
    return turn['text'].strip(), (turn['input_tokens'], turn['cache_read_tokens'], turn['output_tokens'])


def main():
    parser = argparse.ArgumentParser(description='Live token comparison; sends four synthetic tasks to each side.')
    parser.add_argument('--model', default='chatgpt-new/gpt-6.3-astra')
    model = parser.parse_args().model
    if not shutil.which('graff') or model not in subprocess.check_output(
            [ROOT / 'firec', 'code', '--models'], text=True).splitlines():
        parser.error('use an exact Graff provider/model from ./firec code --models')
    print(f'{model}: fresh sessions; cached tokens are included in input.', flush=True)
    runs = {'Fire': fire, 'Graff': direct}
    counts = {name: [] for name in runs}
    for i, (label, task, expected) in enumerate(TASKS):
        prompt = 'Do not use tools. Reply only with the integer. ' + task
        for name in (list(runs) if i % 2 == 0 else list(reversed(runs))):
            answer, (inp, cached, out) = runs[name](model, prompt)
            if not (0 <= cached <= inp and inp > 0 and out > 0):
                raise SystemExit(f'{name}: invalid token counts')
            ok = answer == expected
            counts[name].append((inp, cached, out, ok))
            print(f'{label:6} {name:5} input={inp} cached={cached} output={out} correct={ok}', flush=True)
    passed = True
    for name, rows in counts.items():
        inp, cached, out, correct = map(sum, zip(*rows))
        passed &= correct == len(TASKS)
        print(f'{name:5} input={inp} cached={cached} uncached={inp-cached} output={out} '
              f'total={inp+out} correct={correct}/{len(TASKS)}')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
