"""Smoke-test the bulk and restricted directory scans after examples/tools/build.sh."""
import os
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / '.fire-build/tools'


def run(*cmd, fails=False):
    got = sp.run([BIN / cmd[0], *cmd[1:]], capture_output=True, timeout=10)
    if got.returncode != (2 if fails else 0) or bool(got.stderr) != fails:
        raise AssertionError((cmd, got.returncode, got.stderr[:100]))
    return got.stdout


def check(folder, sizes, private=False):
    args = ['--workspace'] if private else []
    total = sum(sizes.values())
    assert run('fdu', *args, folder) == f'{total} {folder}\n'.encode()
    for pattern in ['', '.dat', 'absent']:
        files = run('ffd', *args, pattern, folder).splitlines()
        expected = [os.fsencode(p) for p in sizes if pattern in p.name]
        assert sorted(files) == sorted(expected), (folder, pattern, len(files), len(expected))


def exercise():
    top = Path('inputs')
    top.mkdir()
    check('inputs', {})
    first = top / 'first.dat'
    first.write_bytes(b'initial')
    os.link(first, top / 'second.dat')
    os.mkfifo(top / 'pipe.dat')
    (top / 'cycle').symlink_to('.')
    (top / 'leaf').symlink_to('first.dat')
    sizes = {first: 7, top / 'second.dat': 7}
    for name in ['.hidden', 'plain.txt', 'data 1.dat', 'dir.dat/no', 'vendor/code', 'sub/a.dat', 'zero']:
        path = top / name
        path.parent.mkdir(exist_ok=True)
        size = 0 if name == 'zero' else len(name)
        path.write_bytes(b'a' * size)
        sizes[path] = size
    check('inputs', sizes)
    check('inputs', {p: size for p, size in sizes.items()
                     if p.name in ('plain.txt', 'data 1.dat', 'no', 'a.dat', 'zero')}, True)
    for tool in ['fdu', 'ffd']:
        run(tool, *([''] if tool == 'ffd' else []), 'inputs/cycle/', fails=True)
        run(tool, *([''] if tool == 'ffd' else []), 'missing', fails=True)
    # Include >32-bit sizes without allocating file contents.
    large = top / 'sparse'
    with large.open('wb') as out:
        out.truncate((1 << 32) + 73)
    sizes[large] = large.stat().st_size
    # Enough siblings for multiple bulk batches, and enough long paths to
    # flush the output buffer. Leave most of the directories empty.
    for i in range(1150):
        d = top / f'branch-{i:04}-subdirectory'
        d.mkdir()
        if i % 37 == 0:
            for j in range(62):
                f = d / f'item{j:02}.dat'
                f.write_bytes(bytes([j]) * i)
                sizes[f] = i
    check('inputs', sizes)
    check('inputs/.', sizes)
    check('inputs/', sizes)
    # A directory tree past the depth limit must fail in either scanner.
    deep = Path('depth')
    deep.joinpath(*(['child'] * 65)).mkdir(parents=True)
    run('fdu', deep, fails=True)
    run('ffd', '', deep, fails=True)


if __name__ == '__main__':
    previous = Path.cwd()
    with TemporaryDirectory() as tmp:
        try:
            os.chdir(tmp)
            exercise()
        finally:
            os.chdir(previous)
    print('ffd/fdu bulk, path, link and workspace checks passed')
