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
    # Width >= 5 parallel NEON prefilter with dense 2-byte false positives and boundary-crossing matches.
    long_chunk = b''.join(rng.choice((b'needle', b'ne', b'needl', b'...', b'\n', b'\x00', b'needle-x'))
                          for _ in range(4096))
    long_data = (long_chunk * ((2**21 + 37) // len(long_chunk) + 1))[:2**21 + 31] + b'needle'
    check(tool, directory, b'needle', [long_data])
    # First a worker exceeds its buffer. Then the initial split itself
    # lands inside a long line. Both paths must fall back without losing data.
    check(tool, directory, b'ab', [b'ab' * 20000 + b'\n' + b'line ab\n' * 300000])
    check(tool, directory, b'ab', [b'ab' * 40000 + b'\n' + b'line ab\n' * 1100000])
    check(tool, directory, b'ab', [b'ab' * 160000 + b'\n' + b'line ab\n' * 250000])
    check(tool, directory, b'ab', [b'ab' * 1200000 + b'\nab'])
    check(tool, directory, b'z', [b'x\ny\n' * 530000])

    # Multi-file parallel dispatch (>= 16 files): modes, errors, zero-match, NUL, long line, '-' fallback.
    many = []
    for i in range(24):
        name = f'batch{i:02}.txt'
        if i == 5:
            body = b'alpha\x00hit\n' + b'.' * 70000 + b'hit\n'
        elif i % 3 == 0:
            body = b'miss\nhit one\nhit two\n'
        else:
            body = b'miss only\n'
        (directory / name).write_bytes(body)
        many.append(name)
    for mode in ([], ['-n'], ['-c'], ['-l']):
        expected = bytearray()
        for name in many:
            data = (directory / name).read_bytes()
            if mode == ['-c']:
                expected.extend(f'{name}:{count(data, b"hit")}\n'.encode())
            elif mode == ['-l']:
                if b'hit' in data:
                    expected.extend(f'{name}\n'.encode())
            else:
                for number, line in enumerate(data.split(b'\n'), 1):
                    if b'hit' in line:
                        label = f'{number}:'.encode() if mode else b''
                        expected.extend(f'{name}:'.encode() + label + line + b'\n')
        got = subprocess.run([tool, *mode, 'hit', *many], cwd=directory, capture_output=True, timeout=10)
        if (got.returncode, got.stdout, got.stderr) != (0, bytes(expected), b''):
            raise AssertionError(('batch', mode, got.returncode, len(got.stdout), len(expected), got.stderr[:200]))
    # Zero match across >= 16 files -> exit 1.
    got0 = subprocess.run([tool, '-l', 'never_present', *many], cwd=directory, capture_output=True, timeout=10)
    if (got0.returncode, got0.stdout, got0.stderr) != (1, b'', b''):
        raise AssertionError(('batch zero match', got0.returncode, got0.stdout, got0.stderr))
    # Missing file inside >= 16 files -> exit 2 with error on stderr.
    got_err = subprocess.run([tool, '-c', 'hit', many[0], 'missing_file.txt', *many[1:]],
                             cwd=directory, capture_output=True, timeout=10)
    if got_err.returncode != 2 or b'missing_file.txt' not in got_err.stderr:
        raise AssertionError(('batch missing', got_err.returncode, got_err.stderr[:200]))
    # '-' inside >= 16 files falls back cleanly and reads stdin.
    got_dash = subprocess.run([tool, '-c', 'hit', *many[:16], '-'], cwd=directory,
                              input=b'hit here\n', capture_output=True, timeout=10)
    if got_dash.returncode != 0 or b'(standard input):1\n' not in got_dash.stdout or got_dash.stderr:
        raise AssertionError(('batch dash', got_dash.returncode, got_dash.stdout[-40:], got_dash.stderr))
    # stdout == input check inside >= 16 files.
    out_target = directory / many[3]
    with out_target.open('r+b') as fh:
        fh.seek(0, 2)
        got_same = subprocess.run([tool, '-c', 'hit', *many], cwd=directory,
                                  stdout=fh, stderr=subprocess.PIPE, timeout=10)
    if got_same.returncode != 2 or b'input is also the output file' not in got_same.stderr:
        raise AssertionError(('batch sameout', got_same.returncode, got_same.stderr[:200]))


if __name__ == '__main__':
    tools = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / '.fire-build/tools'
    with tempfile.TemporaryDirectory() as temp:
        exercise(tools / 'fgrep', Path(temp))
    print('fgrep line counts passed')
