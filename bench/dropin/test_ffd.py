"""Strict differential conformance suite for ffd (drop-in replacement for fd)."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def resolve_bin(arg):
    path = Path(arg)
    if path.exists() or os.sep in arg:
        return path.resolve()
    found = shutil.which(arg)
    if not found:
        raise SystemExit(f'candidate binary not found: {arg}')
    return Path(found).resolve()


def find_ref_fd():
    for candidate in ('/Users/rachpradhan/.local/bin/fd', 'fd'):
        found = shutil.which(candidate)
        if found:
            return Path(found).resolve()
    raise SystemExit('reference fd binary not found')


def make_env(empty_home):
    return {
        'PATH': '/usr/bin:/bin:/opt/homebrew/bin:/Users/rachpradhan/.local/bin',
        'HOME': str(empty_home),
        'XDG_CONFIG_HOME': str(empty_home),
        'LC_ALL': 'C',
        'LANG': 'C',
        'NO_COLOR': '1',
    }


def run_tool(binary, args, cwd, env):
    return subprocess.run(
        [str(binary), *args],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=30,
    )


def build_fixtures(root):
    (root / '.git').mkdir()
    (root / '.gitignore').write_text(
        '*.ignored\n'
        'build/\n'
        '/top_only.log\n'
        '!keep.ignored\n'
    )
    (root / 'foo.jpg').write_text('jpg\n')
    (root / 'foo.jpg.bak').write_text('bak\n')
    (root / 'bar.JPG').write_text('upper\n')
    (root / 'keep.ignored').write_text('keep\n')
    (root / 'drop.ignored').write_text('drop\n')
    (root / 'top_only.log').write_text('ignored at root\n')

    (root / '.hidden_file').write_text('secret\n')
    (root / '.hidden_dir').mkdir()
    (root / '.hidden_dir' / 'inside.txt').write_text('inside\n')

    (root / 'build').mkdir()
    (root / 'build' / 'artifact.o').write_text('obj\n')
    (root / 'build' / 'nested').mkdir()
    (root / 'build' / 'nested' / 'gen.c').write_text('c\n')

    src = root / 'src'
    src.mkdir()
    (src / '.gitignore').write_text('*.tmp\n!keep.tmp\n')
    (src / 'main.rs').write_text('fn main() {}\n')
    (src / 'lib.rs').write_text('pub fn lib() {}\n')
    (src / 'CamelCase.TXT').write_text('camel\n')
    (src / 'a[1].txt').write_text('bracket\n')
    (src / 'a1.txt').write_text('plain\n')
    (src / 'drop.tmp').write_text('tmp\n')
    (src / 'keep.tmp').write_text('keep tmp\n')
    (src / 'top_only.log').write_text('not ignored in subdir\n')
    (src / 'deep').mkdir()
    (src / 'deep' / 'leaf_42.py').write_text('print(42)\n')

    links = root / 'links'
    links.mkdir()
    os.symlink('../foo.jpg', links / 'sym.jpg')
    os.symlink('../src', links / 'sym_dir')
    os.symlink('missing_target', links / 'broken_link')


def sorted_lines(data, label):
    if data and not data.endswith(b'\n'):
        raise AssertionError(f'{label}: stdout missing trailing newline: {data[-64:]!r}')
    return sorted(data.splitlines(keepends=True))


def run_suite(candidate):
    ref_fd = find_ref_fd()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        work = root / 'work'
        home = root / 'home'
        work.mkdir()
        home.mkdir()
        build_fixtures(work)
        env = make_env(home)

        cases = [
            ('default listing + gitignore + hidden skip', []),
            ('-H hidden', ['-H']),
            ('--hidden long flag', ['--hidden']),
            ('-I no-ignore', ['-I']),
            ('--no-ignore long flag', ['--no-ignore']),
            ('-H -I all', ['-H', '-I']),
            ('-t f files only', ['-t', 'f']),
            ('-t d dirs only', ['-t', 'd']),
            ('-t l symlinks only', ['-t', 'l']),
            ('-t f -t l combined types', ['-t', 'f', '-t', 'l']),
            ('-e jpg excludes foo.jpg.bak', ['-e', 'jpg']),
            ('-e jpg -t f regular jpg only', ['-e', 'jpg', '-t', 'f']),
            ('-e rs -e py multi ext', ['-e', 'rs', '-e', 'py']),
            ('-F fixed bracket literal', ['-F', 'a[1]']),
            ('-F fixed dot literal', ['-F', 'foo.jpg']),
            ('-g glob *.rs', ['-g', '*.rs']),
            ('-g glob *.TXT', ['-g', '*.TXT']),
            ('-i case-insensitive', ['-i', 'camelcase']),
            ('-s case-sensitive miss', ['-s', 'camelcase']),
            ('-s case-sensitive hit', ['-s', 'CamelCase']),
            ('smart-case lowercase', ['camelcase']),
            ('smart-case uppercase', ['Camelcase']),
            ('-d 0 depth zero', ['-d', '0']),
            ('-d 1 depth one', ['-d', '1']),
            ('-d 2 depth two', ['-d', '2']),
            ('-p full path literal', ['-p', 'src/deep/leaf']),
            ('-p full path regex', ['-p', r'src/.*\.rs$']),
            ('regex anchored', [r'^foo\.jpg$']),
            ('regex alternation + digits', [r'(main|leaf_[0-9]+)\.(rs|py)$']),
            ('explicit subpath', ['.', 'src']),
            ('multiple search paths', ['-t', 'f', '.', 'src', 'links']),
            ('-j 1 single thread', ['-j', '1', '-t', 'f']),
            ('no match exit 0', ['pattern_that_never_matches_xyz']),
        ]

        passed = 0
        for label, args in cases:
            ref = run_tool(ref_fd, args, work, env)
            if ref.returncode != 0 or ref.stderr:
                raise RuntimeError(f'reference fd failed on {label}: rc={ref.returncode} err={ref.stderr!r}')
            cand = run_tool(candidate, args, work, env)
            if cand.returncode != 0 or cand.stderr:
                raise AssertionError(f'{label}: expected rc=0, empty stderr; got rc={cand.returncode}, err={cand.stderr!r}')
            c_lines = sorted_lines(cand.stdout, label)
            r_lines = sorted_lines(ref.stdout, label)
            if c_lines != r_lines:
                raise AssertionError(f'{label}: line set mismatch\nexpected={r_lines!r}\ngot     ={c_lines!r}')
            if label == '-e jpg excludes foo.jpg.bak' and any(b'foo.jpg.bak' in x for x in c_lines):
                raise AssertionError(f'{label}: foo.jpg.bak unexpectedly matched -e jpg')
            passed += 1

        error_cases = [
            ('missing search path', ['.', 'no_such_directory_xyz']),
            ('invalid regex', ['[unclosed_char_class']),
            ('invalid flag', ['--not-a-valid-fd-flag-xyz']),
        ]
        for label, args in error_cases:
            ref = run_tool(ref_fd, args, work, env)
            cand = run_tool(candidate, args, work, env)
            if ref.returncode <= 0 or cand.returncode <= 0:
                raise AssertionError(f'{label}: expected rc > 0, got ref={ref.returncode}, cand={cand.returncode}')
            if not cand.stderr:
                raise AssertionError(f'{label}: expected non-empty stderr on error')
            if cand.stdout:
                raise AssertionError(f'{label}: expected empty stdout on error, got {cand.stdout!r}')
            passed += 1

    print(f'test_ffd: {passed}/{passed} checks passed for {candidate}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', help='Path or name of candidate fd/ffd binary')
    args = parser.parse_args()
    run_suite(resolve_bin(args.candidate))


if __name__ == '__main__':
    main()
