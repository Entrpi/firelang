"""Run after examples/tools/build.sh. An optional argument selects another tools directory."""
from pathlib import Path
import random
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]


def count(data, needle):
    lines = data.split(b'\n')
    if not lines[-1]:
        lines.pop()  # a final LF does not start another line
    return sum(needle in line for line in lines)


def check(tool, directory, needle, inputs, pipe=False):
    counts = [count(data, needle) for data in inputs]
    expected = b''
    args = [tool, '-c', '--', needle]
    for i, (data, hits) in enumerate(zip(inputs, counts)):
        name = f'input{i}'.encode()
        if not pipe:
            (directory / name.decode()).write_bytes(data)
            args.append(name)
        if len(inputs) > 1:
            expected += name + b':'
        expected += f'{hits}\n'.encode()
    got = subprocess.run(args, cwd=directory, input=inputs[0] if pipe else b'',
                         capture_output=True, timeout=10)
    if (got.returncode, got.stdout, got.stderr) != (0 if any(counts) else 1, expected, b''):
        raise AssertionError((needle, list(map(len, inputs)), pipe, expected,
                              got.returncode, got.stdout[:100], got.stderr[:200]))


def check_output(tool, directory):
    # Multiple flushes, a single line larger than the buffer, embedded
    # NULs, numbered output and a final unterminated match.
    inputs = {
        b'a': b'skip\nabc\x00abc\n' * 18000 + b'.' * 300000 + b'abc',
        b'b': b'no match\n',
        b'c': b'abc\r\n',
    }
    for name, data in inputs.items():
        (directory / name.decode()).write_bytes(data)
    for mode in ([], ['-n'], ['-l']):
        expected = bytearray()
        for name, data in inputs.items():
            for number, line in enumerate(data.split(b'\n'), 1):
                if b'abc' not in line:
                    continue
                if mode == ['-l']:
                    expected.extend(name + b'\n')
                    break
                label = f'{number}:'.encode() if mode else b''
                expected.extend(name + b':' + label + line + b'\n')
        got = subprocess.run([tool, *mode, 'abc', *inputs], cwd=directory, check=True,
                             input=b'', capture_output=True, timeout=10)
        if got.stdout != expected or got.stderr:
            raise AssertionError((mode, len(expected), len(got.stdout), got.stderr[:200]))


def exercise(tool, directory):
    check_output(tool, directory)
    rng = random.Random(79)
    for needle in (b'x', b'ab', b'abc', b'abcd', b'\xff\x80', b'longer', b''):
        # Start literals on both sides of vector boundaries. Keep a match
        # live across several vectors, then reset it with an adjacent LF.
        rows = [b'\x00' * i + needle * 2 + b'.' * 146 + needle for i in range(128)]
        rows.extend(rng.choice((needle, b'-', b'\x00', needle[:1])) * rng.randrange(1, 128)
                    for _ in range(160))
        data = b'\n'.join(rows) + b'\n\n' + needle
        check(tool, directory, needle, [data], pipe=True)
        check(tool, directory, needle, [data, b'', b'\n', b'~' * 500, data + b'\n'])
        for length in (63, 64, 65, 127, 128, 129):
            check(tool, directory, needle, [b'.' * (length - len(needle)) + needle])

    # Four and eight workers. Every partition sees different line lengths,
    # repeated matches and non-matching lines. The last line has no LF.
    for size in (2**21 - 1, 2**21, 2**23 + 113):
        chunk = b''.join(rng.choice((b'xyz', b'...', b'\n', b'\x00', b'x', b'yz'))
                         for _ in range(4096))
        data = (chunk * (size // len(chunk) + 1))[:size - 3] + b'xyz'
        check(tool, directory, b'xyz', [data])
    # First a worker exceeds its buffer. Then the initial split itself
    # lands inside a long line. Both paths must fall back without losing data.
    check(tool, directory, b'ab', [b'ab' * 160000 + b'\n' + b'line ab\n' * 250000])
    check(tool, directory, b'ab', [b'ab' * 1200000 + b'\nab'])
    check(tool, directory, b'z', [b'x\ny\n' * 530000])


if __name__ == '__main__':
    tools = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / '.fire-build/tools'
    with tempfile.TemporaryDirectory() as temp:
        exercise(tools / 'fgrep', Path(temp))
    print('fgrep line counts passed')
