"""Strict differential conformance suite for ffd (drop-in replacement for fd)."""
import argparse
import datetime
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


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


def write(path, data='x\n'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())


def build_ignore_fixtures(root, home):
    """Ignore files of every kind, above and inside the directory `root` the tools run in."""
    up = root.parent
    write(up / '.gitignore', f'/{root.name}/from_up.txt\n*.upper\n{root.name}/sub/deep_up.txt\n')
    write(up / '.ignore', '*.igup\n!*.keepup\n')
    write(up / '.fdignore', 'fdup*\n')
    write(up / '.git/info/exclude', '*.excl\n')
    for name in ('from_up.txt', 'sub/from_up.txt', 'a.upper', 'b.igup', 'c.keepup', 'fdup1', 'sub/deep_up.txt', 'sub/x/deep_up.txt', 'z.excl'):
        write(root / name)
    write(root / '.gitignore', '*.o\n!keep.o\nbuild/\n/anch.txt\nsrc/gen/*.go\n**/deepstar/x*\nfoo/**\nbar/**/baz\n\\!bang\n\\#hash\n# comment\n'
          'trail   \ntrail2\\ \n*.py[cod]\n[ab]c?\n{p,q{r,s}}.alt\n.hid\n!.shown\n!.shown2/\n\n*~\nx[!y]z\nunclosed[ab\nonly/\n')
    for name in ('m.o', 'keep.o', 'sub/m.o', 'sub/keep.o', 'build/x', 'sub/build/y', 'sub/build2', 'anch.txt', 'sub/anch.txt', 'src/gen/a.go',
                 'src/gen/sub/b.go', 'src/gen/a.txt', 'deepstar/x1', 'q/deepstar/x2', 'q/deepstar/y', 'foo/a/b', 'sub/foo/a', 'bar/baz', 'bar/1/baz',
                 'bar/1/2/baz', 'bar/bazz', '!bang', '#hash', 'trail', 'trail2 ', 'a.pyc', 'a.pyd', 'a.py', 'a.pyx', 'ac1', 'bc2', 'cc3', 'p.alt', 'qr.alt',
                 'q.alt', '.hid', '.shown', '.shown2/a', '.other', 'back~', 'xaz', 'xyz', 'unclosed[ab', 'only/z', 'sub/only', 'UPPER.TXT', 'Mixed.Txt',
                 'lower.txt', '-dash', '-dd/file', 'é.txt', '日本語.txt', 'sp ace.txt', 'new\nline.txt', 'dots/...', 'dots/..a', '.jj/x', 'g.gglob', 'f.fglob'):
        write(root / name)
    # A repository inside the repository, a worktree whose .git is a file, and rules at each level.
    write(root / 'nested/.git/HEAD')
    write(root / 'nested/.gitignore', 'inner.txt\n')
    for name in ('nested/inner.txt', 'nested/outer.txt', 'nested/m.o', 'nested/sub/inner.txt', 'nested/a.igup'):
        write(root / name)
    write(root / 'sub/.gitignore', '!m.o\nlocal*\n')
    write(root / 'sub/.ignore', 'igl*\n!local2\n')
    write(root / 'sub/.fdignore', '!igl2\nfdl\n')
    for name in ('sub/local1', 'sub/local2', 'sub/igl1', 'sub/igl2', 'sub/fdl', 'q/q1', 'q/sub/q1'):
        write(root / name)
    write(root / 'q/.fdignore', 'q1\n')
    write(root / 'main_repo/.git/info/exclude', '*.wtx\n')
    write(root / 'main_repo/.git/worktrees/wt/commondir', '../..\n')
    write(root / 'wt/.git', f'gitdir: {root}/main_repo/.git/worktrees/wt\n')
    write(root / 'wt/a.wtx')
    write(root / 'wt/b.txt')
    write(home / 'git/ignore', '*.gglob\n')
    write(home / 'fd/ignore', '*.fglob\n')
    # Patterns with a class that takes a slash, with an escaped slash, and with nothing in them.
    write(root / 'odd/.gitignore', 'a[!x]*\nb[.-0]c*\nd\\/e\n')
    write(root / 'none/.ignore', '*\n!\n')
    write(root / 'dirs/.ignore', '**//\n')
    write(root / 'stars/.ignore', '**\n!/{b,*}*\n!{x,**}/k**\n')
    for name in ('odd/a/q', 'odd/ab/q', 'odd/ax/q', 'odd/b/c1', 'odd/b.c', 'odd/d/e', 'odd/d/f', 'odd/q/a/z', 'none/f', 'none/g/h',
                 'dirs/f', 'dirs/g/h', 'stars/f', 'stars/bf', 'stars/a/f', 'stars/a/k', 'stars/a/b/k', 'stars/k'):
        write(root / name)
    for name in (',dir/f', '.-dir/f', '..dir/f'):
        write(root / name)
    write(root / 'extra.ign', 'ex1*\n/sub/x\n!g.gglob\nsub/keep.o\n')
    write(root / 'extra2.ign', '!ex1a\n')
    write(root / 'ex1')
    write(root / 'sub/ex1a')


def build_filter_fixtures(root):
    """Entries that differ in size, time, mode and type."""
    for name, size in (('s0', 0), ('s1', 999), ('s2', 1000), ('s3', 1024), ('s4', 5000), ('big', 3000000)):
        write(root / 'sizes' / name, b'a' * size)
    for name, when in (('t1', 1000000000), ('t2', 1577836800), ('t3', 1893456000), ('t4', 0)):
        write(root / 'times' / name)
        os.utime(root / 'times' / name, (0, when))
    (root / 'emptydir').mkdir()
    for name, mode in (('run', 0o755), ('run_o', 0o601), ('no', 0o644)):
        write(root / 'exec' / name)
        (root / 'exec' / name).chmod(mode)
    os.mkfifo(root / 'fifo')
    links = root / 'links'
    links.mkdir()
    for name, target in (('ld', '../sizes'), ('lf', '../sizes/s1'), ('lb', 'missing'), ('loop', '..'), ('.hb', 'missing'), ('lx', '../exec/run'), ('self', 'self'), ('thru', '../sizes/s1/..')):
        os.symlink(target, links / name)
    for name in ('marked/CACHEDIR.TAG', 'marked/in', 'marked/s/in2', 'm2/.keep', 'm2/f', 'exts/.foo', 'exts/a.foo', 'exts/a.BAR', 'exts/a.tar.gz', 'exts/foo'):
        write(root / name)
    for name in ('a', 'a-b', 'a.b', 'a/b', 'a b'):
        write(root / 'order' / name / 'f')
    deep = root / 'deep'
    for i in range(120):
        deep = deep / f'level{i}'
    write(deep / 'bottom')
    for i in range(1100):
        write(root / 'many' / f'f{i:04d}')
    for i in range(1001):
        write(root / 'most' / f'g{i:04d}')
    for name in ('\u2018q\u2019 \u2013 b', '\u2026', 'a\u20acb', '\u65e5a\u672c'):
        write(root / 'marks' / name)
    try:
        write(Path(os.fsdecode(bytes(root) + b'/caf\xe9.txt')))
    except OSError:
        pass  # macOS only allows names in UTF-8


# Options that select what ignore files count, each tried from several places.
IGNORE_OPTIONS = [
    [], ['-H'], ['-I'], ['-u'], ['--no-ignore-vcs'], ['--no-ignore-parent'], ['--no-require-git'], ['--no-ignore-parent', '--no-require-git'],
    ['--no-global-ignore-file'], ['-H', '--no-hidden'], ['--no-ignore-vcs', '--ignore-vcs'], ['--no-ignore', '--no-ignore-vcs'],
    ['--ignore-file', 'extra.ign'], ['--ignore-file', 'extra.ign', '--ignore-file', 'extra2.ign'], ['-I', '--ignore-file', 'extra.ign'],
]
IGNORE_PLACES = [
    ('.', []), ('.', ['.', '.']), ('.', ['.', 'sub']), ('.', ['.', './sub/']), ('.', ['.', 'nested', 'wt', 'sub/x']), ('sub', []), ('sub', ['.', '..']),
    ('.', ['.', 'links/ld', 'nested/../sub']), ('nested/sub', ['']), ('.', ['-L']), ('.', ['-a', '.', 'links/ld', 'sub/..']), ('.', ['-0']), ('..', []),
]
EXCLUDES = [
    ['*.txt'], ['sub'], ['sub/'], ['/sub'], ['sub/*.txt'], ['/s*'], ['**/x'], ['x/'], ['{a,b}*'], ['{sub,order}/{**}/f'], ['{sub/**,order/**}/f'], ['{order,sub}/**{,/x}'], ['{*,}*.{o,txt}'], ['*.t[xy]t', '!keep*'], ['sizes/s?'], ['order/**'],
    [''], [' '], ['!'], ['#hash'], ['!bang'], ['-dash'], ['sub/x/deep_up.txt'], ['*[ab]'], ['a{b'], ['[ab'], ['*'], ['.git'],
]
REGEXES = [
    'a', '^a', 'txt$', 'UPPER', 'upper', r'^[a-z]+\.txt$', '^.{4}$', '^.$', '[[:upper:]]', r'\d+', r'^\D+$', r'\w\.\w', r'\W', r'\bsp\b', 'é', '^é', '日',
    r'^...\.txt$', '(foo|bar)', '^(a|b)*c', 'a{2}', 'x{0,1}z', '(?i)UPPER', '(?i:up)PER', '(?-i)a', r'^\.h', '[^a-z]', '^[^a-z]', '(?P<n>a)c',
    '(?x) a c # hi', '(?s)new.line', 'new.line', '^', '', 'a|', '(|a)c', 'a??c', r'\S+ \S+', r'[\w]c', '[a-e&&b-z]c', '[a-c--b]c', '^[a-f~~c-z]', r'\<sp\>',
    r'\Aa', r'c\z', '[]a]', r'[a\]]', r'[\d-]', 'a/b', r'\.pyc?$', '[à-ü]', '[^é]', '^[^é]+$', r'[^\x00-\x7F]', r'\x{e9}', '[[:^alpha:]]', '[^[:alpha:]]',
    '(a|ab)(c|bcd)(d*)', '((((a))))', 'a{0}c', '(?U)a+', r'\d{1,2}', 'a$$', 'f0001$', '[^A]', 'a\nb', r'caf.\.txt',
    r'\b', r'\B', r'^\B', r'\W\b', r'\>.', r'\<é', r'é\b', r'.\Bb', r'\b\W+\b', '(?m:$)', r'\b{start}a',
]
BAD_REGEXES = ['[a-', '(a', 'a)', '*a', 'a{3,1}', '\\', r'\q', '[z-a]', r'[\d-z]', '(?=a)', '(?<n', '(?', r'\1', '[a[b]', 'a{', '^\\.']
GLOBS = [
    '*.txt', '*.{txt,o}', '?c?', '[ab]c*', '**/*.txt', 'sub/**', '**/sub/**', '*/x', '{,a}c1', '[!a]*', '[^a]c*', '*.TXT', '.h*', r'\*', '{a,{b,c}}*', '**',
    '*', 's**4', '*[0-4]', 'keep.?', '[a-]*', '[]a]*', 'É*', '??.txt', '{sub,q}/**/*', '**/work/**/s1', 'a**/b', '{**/s1,s2}',
    '{x,**}b', '{x,**}?[!]]b', '**/',
]
BAD_GLOBS = ['[a', '{a', 'a}', 'a\\']
SIZES = ['1k', '+1k', '-1k', '1ki', '+1ki', '-1kb', '+0b', '0b', '+1m', '+2MB', '-2mib', '999B', '+1g', '-1t']
BAD_SIZES = ['+1', '1', 'k', '1x', '', '1kbb']
TIMES = [
    '2001-09-09', '@1000000000', '@999999999', '2001-09-09 01:46:40', '2001-09-09T01:46:40Z', '2001-09-09 03:46:41+02:00', '2001-09-08T23:46:39-02:00',
    '2020-01-01', '2020-01-01T00:00:00.5', '1d', '2weeks', '1d 2h', '1h30m', '20y', '5y6mo', '400d', '2100-01-01', '10min', '3 weeks, 2 days',
]
# Values of TZ, and dates near which clocks change in some of them or do not exist.
ZONES = [
    None, '', 'UTC', 'UTC0', 'EST5', ':Europe/London', 'America/New_York', 'Asia/Kolkata', 'Australia/Lord_Howe', 'Europe/Dublin',
    '/usr/share/zoneinfo/Asia/Tokyo', 'No/Such_Place', 'EST5EDT,M3.2.0,M11.1.0', '<-02>2<-01>,M3.5.0/-1,M10.5.0/0',
]
ZONE_DATES = [
    '1971-01-01', '2007-03-11 02:30', '2019-07-01T12:00:00', '2024-03-10', '2024-03-10 02:30', '2024-03-31 01:30', '2024-10-27 01:30',
    '2024-11-03 01:30', '2024-04-07 01:45', '2024-10-06 02:15', '2045-03-12 02:30', '2045-11-05 01:30', '2045-12-01',
]
BAD_TIMES = ['2020-13-01', '2020-02-30', 'bogus', '1', '', '@x', '1M']
# One command line each.
OTHERS = [
    ['-u', '-t', 'x'], ['-u', '-t', 'e'], ['-u', '-t', 's'], ['-u', '-t', 'p'], ['-u', '-t', 'executable', '-t', 'l'], ['-u', '-t', 'empty', '-t', 'd'],
    ['-u', '-L', '-t', 'l'], ['-u', '-L', '-t', 'f'], ['-u', '-L', '-t', 'x'], ['-u', '-L', '-t', 'e'], ['-tf', '-e', 'foo'], ['-u', '-e', '.foo'],
    ['-u', '-e', 'tar.gz'], ['-u', '-e', 'bar'], ['-u', '-e', 'é'], ['-e', 'txt', '-E', 'm*'],
    ['-u', '-d', '1'], ['-u', '-d2'], ['-u', '--min-depth', '2'], ['-u', '--exact-depth', '2'], ['-u', '-d', '3', '--min-depth', '3'], ['-u', '--maxdepth=2'],
    ['-u', '-d', '1', '--min-depth', '2'], ['-d', '1', '.', 'sub', 'nested'], ['-u', '--min-depth', '118', '.', 'deep'],
    ['--prune'], ['--prune', 'sub'], ['--prune', '-td'], ['--prune', '-S', '1k'], ['--prune', '--min-depth', '2'],
    ['--and', 'a', '--and', 'c', '1'], ['--and', r'\.', '--', 't'], ['-F', '--and', 'x', 't'], ['-F', '-i', 'uPPer'], ['-F', '-s', 'upper'],
    ['-C', 'sub'], ['-C', 'sub', '.', 'x'], ['-C', 'sub', '-a'], ['-C', 'sub', '-p', 'sub/k'], ['--base-directory=q', '-I'],
    ['--path-separator', '::'], ['--path-separator=|', '-0'], ['--search-path', 'sub'], ['--search-path', 'sub', '--search-path', 'q', 'x'],
    ['--strip-cwd-prefix'], ['--strip-cwd-prefix=never'], ['--strip-cwd-prefix=always', '-0'], ['--strip-cwd-prefix', '.', 'sub'],
    ['--one-file-system'], ['--xdev', '-u'], ['-u', '--ignore-contain', 'CACHEDIR.TAG'], ['-u', '--ignore-contain', '.keep', '--ignore-contain', 'in'],
    ['-j', '2', 's1'], ['-j4'], ['-c', 'never', 's1'], ['--color=auto', 's1'], ['--hyperlink=never', 's1'], ['--no-follow', '-L'], ['-L', '--no-follow'],
    ['-a', 's1'], ['--relative-path', '-a', 's1'], ['-a', '--relative-path', 's1'], ['--', '-dash'], ['.', './-dd'], ['--max-buffer-time', '10', 's1'],
    ['-0', 's1'], ['-0', '.', 'sub'], ['-p', '^/'], ['-p', 'work/sub/x', '.', './sub'], ['-a', '-p', 'work/s'], ['--full-path', '-g', '**/sub/*.o'],
    ['-u', '.', 'many'], ['-u', '.', 'most'], ['-u', '--max-results=1001', '.', 'most'], ['-0', '.', 'most'], ['.', 'many', 'sub'], ['.', 'sub', 'sub/x'], ['--unrestricted'], ['.', 'links/loop', '-d1'], ['-L', '.', 'links/loop', '-d', '2'],
    ['-q'], ['-q', 'nothing_here'], ['-q', 's1', '-t', 'd'], ['--has-results', 's1'], ['--regex', '-g', '^s1$'], ['-g', '--regex', '^s1$'],
    ['-u', '.', 'deep'], ['-1', '^s1$'], ['--max-results=1', '^s1$'], ['--max-results', '1', '-1', '^s1$'],
]
BAD_COMMAND_LINES = [
    ['-d', 'x'], ['-d'], ['-j', '0'], ['--threads', 'x'], ['--color', 'x'], ['-C', 'nope'], ['--bogus'], ['-Z'], ['--and'], ['-E'], ['--hidden=x'],
    ['--strip-cwd-prefix=x'], ['-t', 'q'], ['-d', '1', '--exact-depth', '1'], ['.', 'sizes/s1'], ['-dash'], ['--exact-depth', '2', '--min-depth', '1'],
]
# What fd does differently, or not at all, before 10.5.2.
SINCE_10_5_2 = [
    ['--exact', 's1'], ['--exact', 'S1'], ['--exact', '-i', 'S1'], ['--exact', 'a[1]'], ['-H', '--no-ignore-parent', '--ignore-parent'],
    ['-u', '--ignore'], ['-u', '--no-hidden'], ['--min-depth', '2', '-L', '-t', 'l', '-u'], ['(?i)upper', '--and', 'txt'], ['.', '-'],
]


def case_suite(agree, work):
    """Letters of all scripts in both cases. A wrong pair shows, as it is in different patterns."""
    place = work / 'cases'
    place.mkdir()
    pairs = {}
    for c in range(128, 0x2c00):
        folded = chr(c).casefold()
        if len(folded) == 1 and folded != chr(c) and not 0x1c80 <= c < 0x1cc0:
            pairs[chr(c)] = folded
    letters = sorted({*pairs, *pairs.values(), *'kKsS', '\u0130', '\u0131', '\u00df', '\u65e5'})
    for c in letters:
        write(place / f'{c}x')
    # Numbered, as a file system may take two cases of a letter for the same name.
    ends = work / 'case_ends'
    ends.mkdir()
    for i, c in enumerate(letters):
        write(ends / f'{i}.{c}')
        write(ends / f'{i}.{c}s')
    passed = 0
    for c in (*'kKsS', '.k', 'ss', *letters[::29]):
        agree('case', 'case_ends', ['-u', '-e', c])
        agree('case', 'case_ends', ['-u', '-e', f'{c}S', '-e', 'none'])
        passed += 2
    for part in (letters[i::23] for i in range(23)):
        agree('case', 'cases', ['-u', '-i', f'^({"|".join(part)})x'])
        agree('case', 'cases', ['-u', '-i', f'^[{"".join(part)}]x'])
        agree('case', 'cases', ['-u', f'{part[7]}x'])
        agree('case', 'cases', ['-u', '-F', f'{part[11]}x'])
        agree('case', 'cases', ['-u', '-i', f'^[{part[3]}-{part[5]}]x'])
        passed += 5
    return passed


def option_cases():
    """(label, directory, arguments) for everything above that has to succeed."""
    for options in IGNORE_OPTIONS:
        for place, rest in IGNORE_PLACES:
            files = [os.path.relpath(x, place) if x.endswith('.ign') else x for x in options]
            yield 'ignore rules', place, [*files, *rest]
    for globs in EXCLUDES:
        chosen = [x for glob in globs for x in ('-E', glob)]
        for more in ([], ['-u'], ['-H', '.', 'sub', 'order'], ['.', './sub']):
            yield 'exclude', '.', [*chosen, *more]
    for regex in REGEXES:
        for more in ([], ['-s'], ['-i'], ['-F'], ['-p'], ['-H', '-e', 'txt'], ['--and', 'a']):
            if '/' not in regex or '-p' in more:
                yield 'regex', '.', [*more, '--', regex]
    for glob in GLOBS:
        for more in (['-g', '-p'], ['-g', '-i', '-p'], ['-g', '-s', '-u', '-p']) + (() if '/' in glob else (['-g'], ['-g', '-u'])):
            yield 'glob', '.', [*more, glob]
    for size in SIZES:
        yield 'size', '.', ['-u', '-S', size]
        yield 'size', '.', ['-u', f'--size={size}', '-L']
        yield 'size', '.', ['-u', '-S', size, '-S', '-3ki']
    for when in TIMES:
        yield 'time', '.', ['-u', '--changed-within', when, '.', 'times']
        yield 'time', '.', ['-u', f'--changed-before={when}', '.', 'times']
        yield 'time', '.', ['-u', '--older', when, '--newer', '@5', '.', 'times']
    for args in OTHERS:
        yield 'options', '.', args


def bad_cases():
    yield from (['--', x] for x in BAD_REGEXES)
    yield from (['-g', '--', x] for x in BAD_GLOBS)
    yield from (['-S', x] for x in BAD_SIZES)
    yield from (['--changed-within', x] for x in BAD_TIMES)
    yield from BAD_COMMAND_LINES


def zone_suite(agree, base):
    """Dates are local time: compare where fd draws the line among files half an hour apart."""
    place = base / 'zones'
    place.mkdir()
    marks = [place / f'{half:+}' for half in range(-32, 33)]
    for mark in marks:
        mark.touch()
    passed = 0
    for date in ZONE_DATES:
        shown = datetime.datetime.fromisoformat(date).replace(tzinfo=datetime.timezone.utc).timestamp()
        for half, mark in enumerate(marks, -32):
            os.utime(mark, (shown + half * 1800 + 7,) * 2)
        for zone in ZONES:
            agree(f'TZ={zone}', place, ['--changed-within', date], {} if zone is None else {'TZ': zone})
            passed += 1
    # Whole days end at the same time of day as now, whether or not clocks have changed since.
    now = time.time()
    for days, span in ((30, '30 days'), (91, '13weeks'), (182, '26w'), (366, '366d')):
        for half, mark in enumerate(marks, -32):
            os.utime(mark, (now - days * 86400 + half * 1800 + 700,) * 2)
        for zone in ZONES:
            agree(f'TZ={zone}', place, ['--changed-within', span], {} if zone is None else {'TZ': zone})
            passed += 1
    return passed


def version_of(ref_fd):
    text = subprocess.run([str(ref_fd), '--version'], capture_output=True, text=True).stdout
    return tuple(int(x) for x in re.findall(r'\d+', text)[:3])


def run_option_suite(candidate, ref_fd, base):
    """Compare stdout and exit status on a tree of awkward cases; returns how many agreed."""
    work = base / 'up' / 'work'
    home = base / 'config'
    work.mkdir(parents=True)
    build_ignore_fixtures(work, home)
    build_filter_fixtures(work)
    env = make_env(home)
    passed = 0

    def agree(label, place, args, more={}):
        ref = run_tool(ref_fd, args, work / place, {**env, **more})
        cand = run_tool(candidate, args, work / place, {**env, **more})
        where = f'{label}: {args!r} in {place}'
        if (cand.returncode, bool(cand.stderr)) != (ref.returncode, bool(ref.stderr)):
            raise AssertionError(f'{where}: expected rc={ref.returncode}, err={ref.stderr!r}; got rc={cand.returncode}, err={cand.stderr!r}')
        end = b'\0' if b'\0' in ref.stdout else b'\n'
        if sorted(cand.stdout.split(end)) != sorted(ref.stdout.split(end)):
            missing = set(ref.stdout.split(end)) - set(cand.stdout.split(end))
            extra = set(cand.stdout.split(end)) - set(ref.stdout.split(end))
            raise AssertionError(f'{where}: missing={sorted(missing)[:8]!r} extra={sorted(extra)[:8]!r}')
        return ref

    # Text that is not UTF-8 is an error, except in paths.
    for args in (['a?'], ['-F', '?'], ['-g', '?a'], ['--and', '?', 'a'], ['-e', '?'], ['-ea?'], ['--extension=?'], ['-E', '?'], ['--exclude=?'],
                 ['--ignore-contain', '?'], ['-e', '?', '--help'], ['-t', '?'], ['--changed-within', '?'], ['--path-separator', '?', 'a'],
                 ['.', '?'], ['a', 'sub', '?'], ['--search-path', '?'], ['--base-directory', '?'], ['--ignore-file', '?'], ['-?'], ['--?'], ['--', '?'], ['-e', '\u65e5?']):
        agree('not UTF-8', '.', [a.replace('?', '\udcff') for a in args])
        passed += 1

    for label, place, args in option_cases():
        agree(label, place, args)
        passed += 1
    for args in bad_cases():
        ref = agree('bad command line', '.', args)
        if ref.returncode == 0:
            raise RuntimeError(f'reference fd accepts {args!r}')
        passed += 1
    if version_of(ref_fd) >= (10, 5, 2):
        for args in SINCE_10_5_2:
            agree('fd 10.5.2', '.', args)
            passed += 1
    else:
        print(f'test_ffd: skipped {len(SINCE_10_5_2)} checks of what fd 10.5.2 added; {ref_fd} is older')

    passed += zone_suite(agree, base)
    passed += case_suite(agree, work)

    # Output that cannot be written: a full disk is an error, a closed descriptor is not.
    if os.path.exists('/dev/full'):
        for args in ([], ['-1'], ['-u', '.', 'many'], ['-q'], ['nothing_here']):
            for redirect in ('> /dev/full', '>&-'):
                codes = [subprocess.run(['sh', '-c', f'exec "$0" "$@" {redirect}', str(tool), *args], cwd=work, env=env, stderr=subprocess.DEVNULL).returncode
                         for tool in (ref_fd, candidate)]
                if codes[0] != codes[1]:
                    raise AssertionError(f'{args!r} {redirect}: expected rc={codes[0]}, got rc={codes[1]}')
                passed += 1

    # Up to 1000 results come out sorted, in the same order, however long the search takes.
    for args in ([], ['-u', '-E', 'm*', '-E', 'case*'], ['-a', '-E', 'm*', '-E', 'case*'], ['-u', '.', 'order', 'sizes'], ['-0', '-u', '.', 'order'], ['-u', '-d', '3', '-E', 'm*', '-E', 'case*', '--', '.', '..', './odd', '-dd', ',dir', '.-dir', '..dir', '../work/odd']):
        wait = ['--max-buffer-time', '100000', *args]
        ref = run_tool(ref_fd, wait, work, env)
        cand = run_tool(candidate, wait, work, env)
        if ref.stdout.count(b'\n') < 1000 and cand.stdout != ref.stdout:
            raise AssertionError(f'order of {args!r}: expected={ref.stdout!r}\ngot     ={cand.stdout!r}')
        passed += 1
    return passed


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

    with tempfile.TemporaryDirectory() as tmp:
        passed += run_option_suite(candidate, ref_fd, Path(tmp).resolve())

    print(f'test_ffd: {passed}/{passed} checks passed for {candidate}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', help='Path or name of candidate fd/ffd binary')
    args = parser.parse_args()
    run_suite(resolve_bin(args.candidate))


if __name__ == '__main__':
    main()
