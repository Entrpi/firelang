"""Check fawk after examples/tools/build.sh. Optionally pass a binary directory."""
import argparse
from pathlib import Path
import subprocess
import tempfile


LIMIT = (1 << 64) - 1
BLOCK = 128 * 1024


def reference(data, sep, column, reduce):
    total = 0
    output = bytearray()
    lines = data.split(b'\n')
    if not lines[-1]:
        lines.pop()
    for number, line in enumerate(lines, 1):
        if b'\0' in line:
            return 2, output, b'fawk: unexpected NUL in text input\n'
        line = line.removesuffix(b'\r')
        fields = line.split(sep)
        field = line if column == 0 else fields[column - 1] if column <= len(fields) else b''
        if not reduce:
            output.extend(field + b'\n')
            continue
        prefix = f'fawk: line {number}: '.encode()
        if field and not field.isdigit():
            return 2, b'', prefix + b'expected unsigned decimal digits\n'
        value = int(field or b'0')
        if value > LIMIT:
            return 2, b'', prefix + b'u64 field overflow\n'
        total += value
        if total > LIMIT:
            return 2, b'', prefix + b'u64 sum overflow\n'
    return 0, f'{total}\n'.encode() if reduce else output, b''


def cases():
    # Vary selected fields, crossing multiple read boundaries with uneven strides.
    for width in (1, 7, 8, 12, 13):
        rows = (f'k{i:05},{i * 37 % 10**width:0{width}},z\r\n' for i in range(21001))
        yield ''.join(rows).encode(), b',', 2
    yield b''.join(f' {i:07}\t 01 {i % 101:03}\n'.encode() for i in range(18001)), None, 1
    yield b' 10\t22  033\n' * 15001, None, 3
    yield b'12||34\n' * 1001, b'|', 2
    yield b'1234567\n' * 16384, None, 0
    yield b'4,5\n' * 999 + b',45\n' + b'2,0\n' * 500, b',', 2
    yield b'10  \v12\f\r23\r\n\n12\r\n9\t4', None, 2
    yield b'x' * (2 * BLOCK + 1) + b':11\nx:42', b':', 2
    yield b'\n' * BLOCK + b'7', None, 0
    yield b'', None, 1

    # Same layout with an invalid byte, a missing LF or a failing next block.
    yield b'x,1\n' * 512 + b'x,/\n' + b'x,9\n' * 16, b',', 2
    yield b'x,0\n' * 512 + b'\0,9\n', b',', 2
    yield b'1|2|\n' * 512 + b'1|9\0\n', b'|', 2
    yield b'1|2|\n' * 512 + b'1|:|\n', b'|', 2
    yield b'8,\n' * 513, b',', 3
    full = b'x,1\n' * (BLOCK // 4)
    for value in ('x', LIMIT - BLOCK // 4, LIMIT - BLOCK // 4 + 1, LIMIT + 1):
        yield full + f'x,{value}'.encode(), b',', 2
    # A valid scalar prefix followed by a uniform block can overflow as a group.
    yield f'{LIMIT - 1}\n'.encode() + b'\n' * (BLOCK - 21) + b'1\n' * 257, None, 0

    # Large (> 3 MiB) inputs exercising parallel workers and fallback diagnostics.
    yield b'ab,12\n' * 600_000, b',', 2
    yield b'k,123\r\n' * 500_000 + b'k,7\n' + b'k,456\r\n' * 50_000, b',', 2
    yield b'a,1\n' * 450_000 + b'a,bad\n' + b'a,2\n' * 400_000, b',', 2
    yield b'a,1\n' * 450_000 + b'a,2\0\n' + b'a,2\n' * 400_000, b',', 2
    yield b'a,1\n' * 450_000 + f'a,{LIMIT}\n'.encode() + b'a,2\n' * 400_000, b',', 2
    yield b'a,1\n' * 850_000 + b'a,9', b',', 2
    yield (b'x' * 600 + b',3\n') * 5500, b',', 2
    yield b'north 1 2 3 4 56789\n' * 160_000, None, 6


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = Path(__file__).resolve().parents[2] / '.fire-build/tools'
    parser.add_argument('tools', type=Path, nargs='?', default=default)
    binary = parser.parse_args().tools.resolve() / 'fawk'
    checked = 0
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'rows'
        for i, (data, sep, column) in enumerate(cases(), 1):
            path.write_bytes(data)
            for reduce in (True, False):
                expr = ('sum($%d)' if reduce else '{print $%d}') % column
                args = [binary, *(['-F', sep.decode()] if sep else []), expr]
                expected = reference(data, sep, column, reduce)
                for src in (path, '-'):
                    proc = subprocess.run([*args, src], input=data if src == '-' else b'',
                                          capture_output=True, timeout=10)
                    if (proc.returncode, proc.stdout, proc.stderr) != expected:
                        raise AssertionError(f'case {i} {expr} {src}: exit {proc.returncode}, '
                                             f'stdout {proc.stdout[:60]!r}, stderr {proc.stderr[:100]!r}')
                    checked += 1
    print(f'fawk passed {checked} checks')


if __name__ == '__main__':
    main()
