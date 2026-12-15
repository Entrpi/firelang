"""End-to-end native tool evaluations. Run on macOS arm64 with python3 -B bench/test_tool_evals.py."""
import os
from pathlib import Path
import subprocess
import tempfile


FIRE = Path(__file__).resolve().parents[1] / 'fire'
PROGRAM = """#eval 42
#eval tools.sumColumn("rows.txt", 3)
#eval tools.sumCsv("rows.csv", 2)
#eval tools.countLines("events.txt", "error")
#eval tools.countLines("logs/events.txt", "e.o")
#eval tools.findFiles("src", ".fire")
#eval tools.fileBytes("src")
#eval 42
#eval tools.selectJson("items.json", ".items[].name")
#eval tools.sumColumn("rows.txt", 3)
#eval 42
"""

INVALID = (
    'sumColumn("a")', 'sumColumn("a", "3")', 'sumColumn("a", 0)',
    'sumCsv("a", 0)', 'sumCsv(7, 2)', 'countLines("a", 1)',
    'findFiles("src", ".fire", 1)', 'fileBytes("src", 3)', 'selectJson("a", false)',
    'sumColumn(".secret", 1)', 'sumCsv("sub/.secret", 2)', 'fileBytes("..")',
    'findFiles("src/../out", "a")', 'countLines("/absolute", "a")',
    'selectJson("../data", ".name")',
)


def invoke(cwd, *args, status=0):
    p = subprocess.run(args, cwd=cwd, env=dict(os.environ, FIRE_CACHE='0'),
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    # A signal, missing executable or timeout must never count as a rejection.
    ok = p.returncode == status if status is not None else p.returncode in (1, 2)
    if not ok or (p.returncode and not p.stderr.strip()):
        raise AssertionError(f'{args} exited {p.returncode}: {p.stderr[:512]!r} {p.stdout[:256]!r}')
    return p.stdout


def build(cwd):
    source = cwd / 'demo.fire'
    for expr in INVALID:
        source.write_text('#eval tools.' + expr + '\n')
        try:
            invoke(cwd, FIRE, 'check', source.name, status=None)
        except AssertionError as error:
            raise AssertionError(f'invalid expression {expr}: {error}') from error

    # All six operations must check and link with none of their inputs present.
    source.write_text(PROGRAM)
    invoke(cwd, FIRE, 'check', source.name)
    invoke(cwd, FIRE, 'build', source.name, '-o', 'demo')
    for name in ('rows.txt', 'rows.csv', 'events.txt', 'logs', 'src', 'items.json'):
        if (cwd / name).exists():
            raise AssertionError(f'compiler created a runtime input: {name}')
    return cwd / 'demo'


def fixtures(cwd):
    (cwd / 'rows.txt').write_bytes(b'north 11 21\nsouth 40 20\n' * 500000)
    (cwd / 'rows.csv').write_bytes(b'aa,11,x\r\nbb,31,y\ncc,,z')
    (cwd / 'events.txt').write_bytes(b'error error\nok\nERROR\nlast error')
    (cwd / 'logs').mkdir()
    (cwd / 'logs/events.txt').write_bytes(b'elo\nerr\n')
    (cwd / 'items.json').write_bytes(b'{"items":[{"name":"first"},{"name":"second"}]}')
    src = cwd / 'src'
    for name, data in [('a.fire', b'abc'), ('dir/b.fire.bak', b'12345'), ('dir.fire/c', b'yz'),
                       ('.hidden.fire', b'hidden'), ('.cache/test.fire', b'skip')]:
        path = src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (src / 'alias.fire').symlink_to('a.fire')
    (src / 'link').symlink_to('dir', target_is_directory=True)


def verify(cwd, binary, total, names):
    got = invoke(cwd, binary).splitlines(keepends=True)
    # Tree iteration order is unspecified. Everything else must be in source order.
    got[5:7] = sorted(got[5:7])
    expected = (b'42 = 42\n' + total + b'42\n2\n0\nsrc/a.fire\nsrc/dir/b.fire.bak\n'
                b'10\n42 = 42\n' + names + total + b'42 = 42\n')
    if b''.join(got) != expected:
        raise AssertionError(f'expected {expected!r}, got {got[:20]!r}')


def main():
    with tempfile.TemporaryDirectory(prefix='fire-evals-') as folder:
        cwd = Path(folder)
        binary = build(cwd)
        invoke(cwd, binary, status=2)
        fixtures(cwd)
        verify(cwd, binary, b'20500000\n', b'first\nsecond\n')

        # Use the same binary with new data and a JSON string requiring unescaping.
        rows = cwd / 'rows.txt'
        rows.write_bytes(b' \ta\t 5\t17\nb 4 3')
        (cwd / 'items.json').write_bytes(b'{"items": [{"name":"th\\u0069rd"}]}')
        verify(cwd, binary, b'20\n', b'third\n')

        # Reject a final file symlink, a symlink ancestor and a directory symlink.
        for name in ('rows.txt', 'logs', 'src'):
            path = cwd / name
            target = path.rename(cwd / (name + '.real'))
            path.symlink_to(target.name, target_is_directory=target.is_dir())
            invoke(cwd, binary, status=2)
            path.unlink()
            target.rename(path)

        (cwd / 'items.json').write_bytes(b'{"items":[{"other":1}]}')
        invoke(cwd, binary, status=2)
        (cwd / 'items.json').write_bytes(b'{"items":[]}')
        rows.write_bytes(b'a b 18446744073709551615\na b 1\n')
        invoke(cwd, binary, status=2)
    print(f'All six native tools passed, including {len(INVALID)} invalid source cases.')


if __name__ == '__main__':
    main()
