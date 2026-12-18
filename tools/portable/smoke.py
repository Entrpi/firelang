"""Exercise an extracted Fire tools kit, including on Windows (no shell or mkfifo)."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import tempfile


def check(kit, work):
    suffix = '.exe' if os.name == 'nt' else ''
    names = {'fgrep', 'ffd', 'fdu', 'fjq', 'fawk'}
    is_go = (kit / 'LICENSE-Go.txt').is_file()
    expected = {n + suffix for n in names} | {'LICENSE', 'VERSION'}
    if is_go:
        expected.add('LICENSE-Go.txt')
    if (kit / 'LICENSE-cJSON.txt').exists() or {p.name for p in kit.iterdir()} != expected | {'SHA256SUMS'}:
        raise AssertionError('unexpected kit contents')
    actual = {name: sha256((kit / name).read_bytes()).hexdigest() for name in expected}
    manifest = (kit / 'SHA256SUMS').read_text().splitlines()
    if sorted(manifest) != sorted(f'{digest}  {name}' for name, digest in actual.items()):
        raise AssertionError('kit checksum mismatch')

    def run(tool, *args, data=b'', output=b'', status=0):
        result = subprocess.run([kit / (tool + suffix), *args], input=data, cwd=work,
                                capture_output=True, timeout=10)
        if (result.returncode, result.stdout, bool(result.stderr)) != (status, output, status >= 2):
            raise AssertionError((tool, args, result.returncode, result.stdout[:80], result.stderr[:80]))

    folder = work / 'test dir'
    folder.mkdir()
    (folder / 'one.csv').write_bytes(b'a,17\r\nb,25')
    (folder / '.hidden').write_bytes(b'xx')
    (folder / 'vendor').mkdir()
    (folder / 'vendor' / 'file').write_bytes(b'ignored')
    (folder / '火').write_bytes(b'abc')
    csv = str(Path('test dir') / 'one.csv')
    if is_go:
        run('ffd', '.csv', 'test dir', output=(csv + '\n').encode())
        run('ffd', '--workspace', '', '.', output=(csv + '\n').encode())
        run('fdu', 'test dir', output=b'22 test dir\n')
        run('fdu', '--workspace', 'test dir', output=b'10 test dir\n')
        run('fdu', '--workspace', '..', status=2)
        run('fgrep', '-n', 'a,', csv, output=b'1:a,17\r\n')
        run('fgrep', '-cln', '--', '-x', data=b'\0-x', output=b'(standard input)\n')
        run('fgrep', '-c', 'x', csv, output=b'0\n', status=1)
        run('fgrep', 'x', 'missing', status=2)
        run('fawk', '-F,', 'sum($2)', csv, output=b'42\n')
        run('fawk', '{print $1}', '-', data=b'\ta 1\r\n b 2', output=b'a\nb\n')
        run('fawk', 'sum($1)', data=b'18446744073709551615\n1', status=2)
        run('fjq', '-r', '.[].k', data=b'[{"k":"first","k":"last"}]', output=b'first\n')
        run('fjq', '-r', '.[].k', data=b'[{"k":"ok"},{}]', status=2)
        run('fjq', '.a[1]', data=b'{"a":[0,{"b":2,"a":true}]}', output=b'{"b":2,"a":true}\n')
        run('fjq', '.[]..', data=b'[]', status=2)
        run('fjq', '.', data=b'1e500', status=2)
        run('fjq', '.', data=b'1e-500', status=2)
    else:
        hidden = str(Path('test dir') / '.hidden')
        run('ffd', '-F', '.csv', 'test dir', output=(csv + '\n').encode())
        run('ffd', '-H', '-I', '-F', '.hidden', 'test dir', output=(hidden + '\n').encode())
        for args in (('fdu', '-s', 'test dir'), ('fdu', '-s', '-b', 'test dir')):
            result = subprocess.run([kit / args[0], *args[1:]], cwd=work,
                                    capture_output=True, timeout=10)
            size, sep, rest = result.stdout.partition(b'\t')
            if result.returncode != 0 or result.stderr or not size.isdigit() or sep != b'\t' or rest != b'test dir\n':
                raise AssertionError((args, result.returncode, result.stdout[:80], result.stderr[:80]))
        run('fgrep', '-n', 'a,', csv, output=b'1:a,17\r\n')
        run('fgrep', '-E', 'a,[0-9]+', csv, output=b'a,17\r\n')
        run('fgrep', '-c', 'x', csv, output=b'0\n', status=1)
        run('fgrep', 'x', 'missing', status=2)
        run('fawk', '-F,', '{s+=$2} END {print s}', csv, output=b'42\n')
        run('fawk', '{print $1}', '-', data=b'\ta 1\r\n b 2', output=b'a\nb\n')
        run('fjq', '-r', '.[].k', data=b'[{"k":"ok"},{}]', output=b'ok\nnull\n')
        run('fjq', '-c', '.a[1]', data=b'{"a":[0,{"b":2,"a":true}]}', output=b'{"b":2,"a":true}\n')
        run('fjq', '.', data=b'{"bad":}', status=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kit', type=Path)
    kit = parser.parse_args().kit.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        check(kit, Path(tmp))
    print(f'{kit.name}: checksums and all five tools passed')
