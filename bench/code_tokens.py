"""Measure four fresh Fire Code requests on the native provider route."""
import argparse
from pathlib import Path

from code_cache import measure, report

ROOT = Path(__file__).resolve().parents[1]
TASKS = [
    ('bits', 'What is the decimal value of (27 XOR 10)?', '17'),
    ('loop', 'In Python, what is sum(i*i for i in range(5))?', '30'),
    ('wrap', 'A ring of size 23 starts at index 19. Advance by 8, wrapping. What is the new index?', '4'),
    ('slice', 'In Python, what is len("abcdefg"[1::2])?', '3'),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default='chatgpt-new/gpt-6.3-astra')
    model = parser.parse_args().model
    command = [ROOT / 'firec', 'code', 'normal', '--model', model, '--json',
               '--max-model-calls', '1', '--max-run-tool-calls', '0']
    rows = []
    for label, task, expected in TASKS:
        rows.extend(measure(command, label, 'Do not use tools. Reply only with the integer. ', [(task, expected)]))
    report(model, rows)
    return int(not all(ok for row in rows for _, ok in row))


if __name__ == '__main__':
    raise SystemExit(main())
