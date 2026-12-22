"""Strict differential conformance suite for fgrep (drop-in replacement for grep)."""
import argparse
import os
from pathlib import Path
import random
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


def find_ref_grep():
    for candidate in ('/usr/bin/grep', 'grep'):
        found = shutil.which(candidate)
        if found:
            return Path(found).resolve()
    raise SystemExit('reference grep binary not found')


def is_ripgrep(candidate):
    for name in ('/opt/homebrew/bin/rg', 'rg'):
        found = shutil.which(name)
        if found and os.path.samefile(candidate, found):
            return True
    return False


def is_gnu(grep):
    version = subprocess.run([str(grep), '--version'], capture_output=True).stdout
    return b'GNU grep' in version


def make_env(empty_home):
    return {
        'PATH': '/usr/bin:/bin:/opt/homebrew/bin',
        'HOME': str(empty_home),
        'XDG_CONFIG_HOME': str(empty_home),
        'RIPGREP_CONFIG_PATH': '/dev/null',
        'LC_ALL': 'C',
        'LANG': 'C',
        'NO_COLOR': '1',
    }


def run_tool(binary, args, cwd, env, stdin_data=None):
    return subprocess.run(
        [str(binary), *args],
        cwd=cwd,
        env=env,
        input=stdin_data if stdin_data is not None else b'',
        capture_output=True,
        timeout=30,
    )


def run_redirected(binary, args, cwd, env, redirect):
    """Run with a shell redirection such as `<&-`."""
    return subprocess.run(['/bin/sh', '-c', f'exec "$0" "$@" {redirect}', str(binary), *args],
                          cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)


def build_fixtures(root):
    # Variable line lengths including 1B, 3B, 12B, 32B literal hits and buffer crossings.
    lines = [
        b'alpha beta gamma',
        b'ALPHA BETA GAMMA',
        b'alphabet soup and q',
        b'xyz abc xyz',
        b'needle_12_xy middle',
        b'prefix needle_32_bytes_exact_match_0123 suffix',
        b'-leading_dash_option',
        b'L1',
        b'CTX_HIT_ONE',
        b'L3',
        b'L4',
        b'L5',
        b'CTX_HIT_TWO',
        b'L7',
        b'foo bar foo baz foo',
        b'exact_line',
        b'exact_line_extra',
        b'item42 value99',
        b'col1 col22 col333',
    ]
    (root / 'sample.txt').write_bytes(b'\n'.join(lines) + b'\n')

    # Large file crossing 64 KiB read buffers with long line and unterminated final line.
    big_chunk = (b'skip line one\n'
                 b'hit abc and needle_12_xy\n'
                 b'skip line two with q\n') * 3000
    long_line = (b'p' * 70000 + b'needle_32_bytes_exact_match_0123' + b's' * 19 + b'\n'
                 + b'final_no_eol_needle_32_bytes_exact')
    (root / 'large.txt').write_bytes(big_chunk + long_line)

    (root / 'miss.txt').write_bytes(b'nothing interesting here\nsecond quiet line\n')
    (root / 'multi_a.txt').write_bytes(b'foo 1\nbar 2\nfoo 3\n')
    (root / 'multi_b.txt').write_bytes(b'baz 4\nfoo 5\n')
    (root / 'empty.txt').write_bytes(b'')

    sub = root / 'tree' / 'nested'
    sub.mkdir(parents=True)
    (root / 'tree' / 'top.txt').write_bytes(b'rec_hit top\nmiss\n')
    (sub / 'deep.txt').write_bytes(b'miss\nrec_hit deep\n')
    (sub / 'other.txt').write_bytes(b'no match here\n')

    # Binary input: NUL bytes before, after and far from the matches.
    (root / 'nul_first.bin').write_bytes(b'\0\0head\nneedle one\nneedle two\n')
    (root / 'nul_last.bin').write_bytes(b'needle one\nplain\nneedle two\n' + b'x\0y needle\n')
    (root / 'nul_far.bin').write_bytes(b'needle near\n' + b'filler line\n' * 40000 + b'needle\0far needle\nneedle last\n')
    (root / 'nul_only.bin').write_bytes(b'one\0two\0three\nfour\n')
    # GNU grep reads 98304 bytes at a time: a NUL byte in the second block leaves the first one text.
    (root / 'nul_second.bin').write_bytes(b'needle near\n' + b'filler line\n' * 8200 + b'needle\0far\nneedle last\n')
    (root / 'nul_quiet.bin').write_bytes(b'needle near\n' + b'filler line\n' * 30000 + b'odd\0line\n')
    # The match ends the first block; its context is in the second one, which has a NUL byte further on.
    (root / 'nul_owed.bin').write_bytes(b'filler line\n' * 8191 + b'xxxx needle\n' + b'filler line\n' * 100 + b'\0\nlast\n')
    (root / 'records.nul').write_bytes(b'rec one\nmore\0rec two\0other\0rec three')

    # Text for -w, -o and the regex corners.
    (root / 'words.txt').write_bytes(
        b'1  ba  a.\nba a\n a  \nxba  \n b yaaA1a\nfoo_bar foo-bar foo\nabab abcabc aa bb\n'
        b'abAB aBab xX\na{1}b a+b a|b (a) [a] a\\b\n\n^start$ end$\n\ttab here\nx1y2z3\ncafe\xcc\x81 \xff end\n')
    # Dense matches, long lines and lines that cross every buffer boundary.
    (root / 'dense.txt').write_bytes(b''.join(b'%d foo,foo;bar%s\n' % (i, b'.' * (i % 97)) for i in range(20000)))
    (root / 'long.txt').write_bytes(b'ab ' * 300000 + b'needle\n' + b'c' * 700000 + b'\nneedle' + b'd' * 5)
    (root / 'longer.txt').write_bytes(b'xab ab ' * 400000 + b'end\nab\n')
    (root / 'crlf.txt').write_bytes(b'one\r\ntwo\r\n')
    (root / 'patterns').write_bytes(b'foo\nneedle\n')
    (root / 'no_patterns').write_bytes(b'')
    # Long pattern lists
    rng = random.Random(7)
    words = [''.join(rng.choice('abcdefghijklmnopqrstuvwxyz') for _ in range(rng.randint(3, 9))) for _ in range(60000)]
    (root / 'dictionary').write_text('\n'.join(words) + '\n')
    (root / 'dictionary_part').write_text('\n'.join(words[:3000]) + '\n')
    (root / 'letters').write_text('a\n \nb\n' * 3000)
    (root / 'prose.txt').write_text('\n'.join(' '.join(rng.choice(words) for _ in range(rng.randint(1, 12))) for _ in range(4000)) + '\n')

    src = root / 'proj'
    (src / 'lib' / 'gen').mkdir(parents=True)
    (src / '.hidden').mkdir()
    (src / 'build').mkdir()
    (src / 'main.c').write_bytes(b'int hit;\nint miss;\n')
    (src / 'main.h').write_bytes(b'extern int hit;\n')
    (src / 'README').write_bytes(b'nothing\n')
    (src / 'lib' / 'util.c').write_bytes(b'hit();\n')
    (src / 'lib' / 'gen' / 'util.c.bak').write_bytes(b'hit bak\n')
    (src / '.hidden' / 'x.c').write_bytes(b'hidden hit\n')
    (src / 'build' / 'main.o').write_bytes(b'\x7fELF\0hit\n')
    (src / 'link.c').symlink_to('main.c')
    (src / 'lib' / 'loop').symlink_to('..')

    # Names for the --include patterns, and links that lead nowhere or back.
    names = root / 'names'
    names.mkdir()
    for name in ('Upper.c', 'lower.c', '9.c', ']x.c', '-x.c', 'a]b', '[x]', 'x\\'):
        (names / name).write_bytes(b'hit\n')
    links = root / 'links'
    links.mkdir()
    (links / 'here').symlink_to('.')
    (links / 'file').write_bytes(b'hit\n')
    (root / 'devices').mkdir()
    (root / 'devices' / 'null').symlink_to('/dev/null')
    broken = root / 'broken'
    broken.mkdir()
    (broken / 'self.c').symlink_to('self.c')
    (broken / 'gone.c').symlink_to('nowhere')
    (broken / 'file.h').write_bytes(b'hit\n')


def messages(stderr):
    """The messages without the name of the program that each one starts with, and without the usage hint, which repeats it."""
    return [line.partition(b': ')[2] for line in stderr.splitlines() if not line.startswith((b'Usage: ', b"Try '"))]


def more_cases():
    """GNU grep features beyond the portable subset, as (label, args, stdin, sort_for_dir, grep_only)."""
    one = [
        # Binary input: `FILE: binary file matches` goes to stderr.
        ['needle', 'nul_first.bin'], ['needle', 'nul_last.bin'], ['needle', 'nul_far.bin'],
        ['-n', 'needle', 'nul_far.bin'], ['-c', 'needle', 'nul_far.bin'], ['-c', 'needle', 'nul_last.bin'],
        ['-c', 'far', 'nul_far.bin'], ['-c', '^far', 'nul_far.bin'], ['-c', 'needle$', 'nul_far.bin'],
        ['-c', '-v', 'needle', 'nul_far.bin'], ['-v', 'needle', 'nul_last.bin'], ['-o', 'needle', 'nul_last.bin'],
        ['-c', 'one.two', 'nul_only.bin'], ['-l', 'three', 'nul_only.bin'], ['-q', 'three', 'nul_only.bin'],
        ['-a', 'needle', 'nul_far.bin'], ['--text', '-n', 'e', 'nul_only.bin'], ['-a', '-o', 'e.t', 'nul_only.bin'],
        ['-I', 'needle', 'nul_first.bin', 'multi_a.txt'], ['-I', '-c', 'needle', 'nul_last.bin'],
        ['--binary-files=without-match', 'foo', 'nul_first.bin', 'multi_a.txt'],
        ['--binary-files=text', 'needle', 'nul_last.bin'], ['--binary-files=binary', 'four', 'nul_only.bin'],
        ['--binary-files=other', 'four', 'nul_only.bin'], ['-m', '1', 'needle', 'nul_last.bin'],
        ['-L', 'needle', 'nul_far.bin', 'multi_a.txt'], ['-I', '-L', 'needle', 'nul_far.bin', 'multi_a.txt'],
        ['-I', 'needle', 'nul_second.bin'], ['-I', '-c', 'needle', 'nul_second.bin'], ['-I', '-l', 'needle', 'nul_second.bin'],
        ['-I', '-L', 'needle', 'nul_second.bin'], ['-I', '-q', 'needle', 'nul_second.bin'], ['-I', '-m', '1', 'needle', 'nul_second.bin'],
        ['-I', '-n', '-o', 'needle', 'nul_second.bin'], ['-I', '-v', '-c', 'needle', 'nul_second.bin'], ['needle', 'nul_second.bin'],
        ['-I', 'needle', 'nul_quiet.bin'], ['-I', '-c', 'needle', 'nul_quiet.bin'], ['-c', 'needle', 'nul_quiet.bin'], ['needle', 'nul_quiet.bin'],
        ['-A', '3', 'needle', 'nul_owed.bin'], ['-C', '1', '-n', 'needle', 'nul_owed.bin'], ['-I', '-A', '3', 'needle', 'nul_owed.bin'],
        ['-A', '9', 'needle$', 'nul_owed.bin'], ['-B', '1', 'needle', 'nul_owed.bin'],
        # NUL-terminated records and names
        ['-z', 'rec', 'records.nul'], ['-z', '-c', '^more', 'records.nul'], ['-z', '-o', 'rec t[a-z]*', 'records.nul'],
        ['-z', '-v', 'rec', 'records.nul'], ['-l', '-Z', 'foo', 'multi_a.txt', 'multi_b.txt'],
        ['-Z', '-n', 'foo', 'multi_a.txt', 'multi_b.txt'], ['--null', '-c', 'foo', 'multi_a.txt', 'miss.txt'],
        # File lists and names
        ['-L', 'foo', 'multi_a.txt', 'miss.txt', 'multi_b.txt'], ['-L', 'never', 'miss.txt'],
        ['-L', '-q', 'foo', 'miss.txt'], ['-c', '-l', 'foo', 'multi_a.txt', 'miss.txt'], ['-L', '-l', 'foo', 'multi_a.txt', 'miss.txt'],
        ['-h', 'foo', 'multi_a.txt', 'multi_b.txt'], ['-H', 'foo', 'multi_a.txt'], ['-H', '-c', 'foo', 'multi_a.txt'],
        ['-H', '-h', 'foo', 'multi_a.txt'], ['--with-filename', '-n', 'foo', 'multi_a.txt'],
        ['--no-filename', 'foo', 'multi_a.txt', 'multi_b.txt'],
        # Messages
        ['-s', 'foo', 'no_such_file', 'multi_a.txt'], ['-s', '-q', 'foo', 'no_such_file', 'multi_a.txt'],
        ['-q', 'foo', 'no_such_file', 'multi_a.txt'], ['foo', 'proj'], ['-s', 'foo', 'proj'],
        # Offsets, tabs, limits
        ['-b', 'foo', 'multi_a.txt'], ['-b', '-o', 'foo', 'sample.txt'], ['-b', '-n', '-H', 'needle', 'large.txt'],
        ['-T', 'foo', 'multi_a.txt', 'multi_b.txt'], ['-T', '-n', '-b', 'foo', 'multi_a.txt'], ['--initial-tab', 'foo', 'sample.txt'],
        ['-m', '0', 'foo', 'multi_a.txt'], ['-m', '2', '-c', 'foo', 'multi_a.txt'], ['-m', '1', '-A', '1', 'foo', 'multi_a.txt'],
        ['-m', '1', '-v', 'foo', 'multi_a.txt'], ['--max-count=2', '-o', 'foo', 'sample.txt'], ['-m', 'x', 'foo', 'multi_a.txt'],
        # Context
        ['-2', 'CTX_HIT_ONE', 'sample.txt'], ['-A', '1', '--group-separator=##', 'CTX_HIT', 'sample.txt'],
        ['-A', '1', '--no-group-separator', 'CTX_HIT', 'sample.txt'], ['-C', '1', '-v', 'foo', 'multi_a.txt', 'multi_b.txt'],
        ['-A', '1', '-o', 'CTX', 'sample.txt'], ['-B', '1', '-c', 'CTX', 'sample.txt'], ['-C', '2', '-n', '-b', '-H', 'q$', 'sample.txt'],
        ['-A', '3', 'needle', 'long.txt', 'multi_a.txt'], ['-A', '-1', 'foo', 'multi_a.txt'], ['-B', '1000000', '-m', '1', 'item42', 'sample.txt'],
        # Long forms
        ['--fixed-strings', '--ignore-case', '--line-number', 'ALPHA', 'sample.txt'], ['--extended-regexp', '--count', 'a|b', 'sample.txt'],
        ['--basic-regexp', '--invert-match', 'a', 'sample.txt'], ['--word-regexp', '--only-matching', 'foo', 'sample.txt'],
        ['--line-regexp', '--regexp=exact_line', 'sample.txt'], ['--files-with-matches', 'foo', 'multi_a.txt', 'miss.txt'],
        ['--files-without-match', 'foo', 'multi_a.txt', 'miss.txt'], ['--quiet', 'foo', 'multi_a.txt'], ['--silent', 'zz', 'multi_a.txt'],
        ['--no-messages', 'foo', 'no_such_file'], ['--after-context=1', '--before-context=1', 'CTX_HIT_ONE', 'sample.txt'],
        ['--context=1', 'CTX_HIT', 'sample.txt'], ['--byte-offset', 'foo', 'multi_b.txt'], ['--no-ignore-case', '-i', 'ALPHA', 'sample.txt'],
        ['-i', '--no-ignore-case', 'ALPHA', 'sample.txt'], ['--ignore', 'ALPHA', 'sample.txt'], ['--file=patterns', 'multi_a.txt', 'large.txt'],
        ['-f', 'no_patterns', 'multi_a.txt'], ['-v', '-f', 'no_patterns', 'multi_a.txt'], ['-f', 'patterns', '-e', 'baz', 'multi_b.txt'],
        ['-f', 'no_such_patterns', 'multi_b.txt'], ['foo', '-n', 'multi_a.txt'], ['-nie', 'FOO', 'multi_a.txt'], ['-cv', 'foo', 'multi_a.txt'],
        ['--line-buffered', 'foo', 'multi_a.txt'], ['--color=never', 'foo', 'multi_a.txt'], ['-U', 'one', 'crlf.txt'], ['-e', 'one$', 'crlf.txt'],
        ['-c', '-f', 'no_patterns', 'multi_a.txt'], ['-L', '-f', 'no_patterns', 'multi_a.txt'], ['-f', 'proj', 'multi_a.txt'],
        ['-d', 'other', 'foo', 'multi_a.txt'], ['-R', '-c', 'hit', 'devices/null'],
        # Color
        ['--color=always', 'foo', 'multi_a.txt'], ['--color=always', '-n', '-b', '-H', '-T', 'foo', 'sample.txt'], ['--colour=always', '-o', '-b', 'foo', 'sample.txt'],
        ['--color=always', '-i', 'alpha', 'sample.txt'], ['--color=always', '-v', 'foo', 'multi_a.txt'], ['--color=always', '-c', 'foo', 'multi_a.txt', 'miss.txt'],
        ['--color=always', '-l', 'foo', 'multi_a.txt', 'miss.txt'], ['--color=always', '-Z', 'foo', 'multi_a.txt', 'multi_b.txt'],
        ['--color=always', '-n', '-C', '1', 'CTX', 'sample.txt'], ['--color=always', '-v', '-n', '-C', '1', 'CTX', 'sample.txt'],
        ['--color=always', '-w', 'ba', 'words.txt'], ['--color=always', '-x', 'exact_line', 'sample.txt'], ['--color=always', '-w', '-x', 'ba a', 'words.txt'],
        ['--color=always', '-E', 'x*', 'words.txt'], ['--color=always', '-E', '^|a$', 'words.txt'], ['--color=always', '-c', '', 'words.txt'],
        # Long pattern lists
        ['-c', '-F', '-f', 'dictionary_part', 'prose.txt'], ['-o', '-F', '-f', 'dictionary_part', 'prose.txt'], ['-w', '-F', '-f', 'dictionary_part', 'prose.txt'],
        ['-x', '-n', '-F', '-f', 'dictionary_part', 'prose.txt'], ['-i', '-c', '-f', 'dictionary_part', 'prose.txt'], ['-v', '-E', '-f', 'dictionary_part', 'prose.txt'],
        ['-o', '-b', '-w', '-E', '-f', 'dictionary_part', 'prose.txt'], ['-c', '-E', '-f', 'dictionary', 'prose.txt'], ['-c', '-F', '-f', 'dictionary', 'prose.txt'],
        ['-o', '-w', '-F', '-f', 'letters', 'words.txt'], ['-o', '-x', '-F', '-f', 'letters', 'words.txt'],
        # Patterns
        ['', 'multi_a.txt'], ['-F', '', 'multi_a.txt'], ['-w', '', 'words.txt'], ['-x', '', 'words.txt'], ['-c', '^$', 'words.txt'],
        ['-e', 'foo', '-e', '', 'multi_a.txt'], ['foo\nbar', 'multi_a.txt'], ['-F', 'foo\nbaz', 'multi_a.txt', 'multi_b.txt'],
        [r'\(ab\)\1', 'words.txt'], [r'\(a\)\(b\)\1\2', 'words.txt'], ['-E', r'(abc|ab)\1', 'words.txt'], ['-o', r'\(.\)\1', 'words.txt'],
        ['-E', '-w', r'(a)\1', 'words.txt'], ['-E', '-x', r'(.*)\1', 'words.txt'], ['-E', '-i', r'(a)\1', 'words.txt'],
        ['-i', '-o', r'\(ab\)\1', 'words.txt'], ['-o', r'\(ab\)\1', 'words.txt'], ['-E', '-i', '-o', r'(.)\1', 'words.txt'], [r'\(a\)\2', 'words.txt'],
        [r'a\+b', 'words.txt'], ['a+b', 'words.txt'], ['-E', 'a+b', 'words.txt'], ['-E', r'a\+b', 'words.txt'], [r'a\|b', 'words.txt'], ['a|b', 'words.txt'],
        [r'a\{2\}', 'words.txt'], ['a{1}', 'words.txt'], ['-E', 'a{1}b', 'words.txt'], ['-E', 'a{,2}b', 'words.txt'], ['-E', 'a{2,}', 'words.txt'],
        ['-E', 'a{2,1}', 'words.txt'], ['-E', 'a{', 'words.txt'], ['-E', '(a', 'words.txt'], ['-E', 'a)', 'words.txt'], [r'\(a', 'words.txt'], [r'a\)', 'words.txt'],
        ['-E', '()', 'words.txt'], ['-E', 'a||b', 'words.txt'], ['*a', 'words.txt'], ['-E', '*a', 'words.txt'], ['-E', '(^a|b$)', 'words.txt'],
        ['a^b', 'words.txt'], ['a$b', 'words.txt'], ['^^start', 'words.txt'], [r'\^start\$', 'words.txt'], ['end$$', 'words.txt'],
        [r'\bfoo\b', 'words.txt'], [r'\Bba', 'words.txt'], [r'\<foo\>', 'words.txt'], [r'foo\>-', 'words.txt'], [r'\w\W\w', 'words.txt'], [r'\s\S', 'words.txt'],
        ['[]a]', 'words.txt'], ['[^]a]', 'words.txt'], ['[a-]', 'words.txt'], ['[[:alpha:][:digit:]]*$', 'words.txt'], ['[[:upper:]]', 'words.txt'],
        ['[:alpha:]', 'words.txt'], ['[[:nope:]]', 'words.txt'], ['[z-a]', 'words.txt'], [r'[\\]', 'words.txt'], ['[[.a.]]', 'words.txt'], ['[[=a=]]', 'words.txt'],
        ['-E', '[0-9][a-z]', '-o', 'words.txt'], ['.', '-c', 'words.txt'], ['-F', 'a+b', 'words.txt'], ['-F', '-x', 'ba a', 'words.txt'], ['a\\', 'words.txt'],
        ['-P', 'foo(?=-)', 'no_such_file'],
        # -w and -o together
        ['-w', '-o', '-b', '-e', 'ba', '-e', ' ', 'words.txt'], ['-w', '-o', '-b', '-E', 'ba| ', 'words.txt'], ['-w', '-o', '-b', '-E', 'b |.?', 'words.txt'],
        ['-w', '-o', '-F', '-i', '-e', 'A', '-e', ' ', 'words.txt'], ['-w', '-x', '-o', 'ba a', 'words.txt'], ['-w', '-x', '-o', '-b', '-e', 'ba a', '-e', 'bb', 'words.txt'],
        ['-w', '-x', '-o', '-E', '-e', 'ba (a|b)', '-e', 'bb', 'words.txt'], ['-o', '-v', 'foo', 'words.txt'],
        ['-o', 'x*', 'words.txt'], ['-o', '-i', 'A', 'words.txt'], ['-w', 'foo', 'words.txt'], ['-w', '-c', 'a', 'words.txt'],
        # Dense matches, long lines, buffer boundaries
        ['-c', 'foo', 'dense.txt'], ['-c', '-v', 'foo', 'dense.txt'], ['-n', 'foo', 'dense.txt'], ['-o', 'foo', 'dense.txt'], ['-c', '-v', '7', 'dense.txt'],
        ['-n', '-v', '-E', '[13579] foo', 'dense.txt'], ['-c', '-w', 'bar', 'dense.txt'], ['-c', '-i', 'FOO;BAR', 'dense.txt'],
        ['-c', '-E', '^1.*9 foo|,foo;bar$', 'dense.txt'], ['-n', '-E', '[0-9]+9999 |bar$', 'dense.txt'], ['-c', 'bar.$', 'dense.txt'],
        ['-c', 'needle', 'long.txt'], ['-b', '-o', 'needle', 'long.txt'], ['-c', '-E', '^c+$', 'long.txt'], ['-n', 'needled*$', 'long.txt'],
        ['-m', '3', '-n', 'needle', 'large.txt'], ['-c', '-E', 'q$|exact$', 'large.txt'],
        # Lines of more than a megabyte
        ['-o', '-b', '-w', 'ab', 'longer.txt'], ['-o', '-b', 'end', 'longer.txt'], ['-o', '-b', '-E', 'b end|^x|b xab ab xab ab end$', 'longer.txt'],
    ]
    cases = [(' '.join(repr(a) if '\n' in a or not a else a for a in args), args, None, False, True) for args in one]

    tree = [
        ['-r', 'hit', 'proj'], ['-R', 'hit', 'proj'], ['-r', '-l', 'hit', 'proj'], ['-r', '-L', 'hit', 'proj'], ['-r', '-c', 'hit', 'proj'],
        ['-r', '-n', '-I', 'hit', 'proj'], ['-r', '-h', 'hit', 'proj'], ['-r', 'hit'], ['-r', 'hit', '.'], ['-r', 'hit', 'proj/', 'multi_a.txt'],
        ['-r', '--include=*.c', 'hit', 'proj'], ['-r', '--include=*.c', '--include=*.h', 'hit', 'proj'], ['-r', '--include', 'main.*', 'hit', 'proj'],
        ['-r', '--exclude=*.c', 'hit', 'proj'], ['-r', '--exclude=main*', '--include=*.c', 'hit', 'proj'], ['-r', '--exclude=lib', 'hit', 'proj'],
        ['-r', '--exclude-dir=lib', 'hit', 'proj'], ['-r', '--exclude-dir=.hidden', '--exclude-dir=build', 'hit', 'proj'],
        ['-r', '--exclude-dir=gen', 'hit', 'proj'], ['-r', '--exclude-dir=proj', 'hit', 'proj'], ['-r', '--exclude-dir=l*', 'hit', 'proj'],
        ['-r', '--exclude-dir=/', 'hit', 'proj/'], ['-r', '--exclude-dir=lib//', 'hit', 'proj/'],
        ['--include=*.c', 'hit', 'proj/main.c', 'proj/main.h'], ['--exclude=*.c', 'hit', 'proj/main.c', 'proj/main.h'],
        ['-d', 'recurse', 'hit', 'proj'], ['-d', 'skip', 'foo', 'proj', 'multi_a.txt'], ['--directories=recurse', '-w', 'hit', 'proj'],
        ['-r', 'hit', 'proj/link.c', 'proj/lib/loop'], ['--recursive', '--files-with-matches', '--null', 'hit', 'proj/lib'],
        ['-r', '--include=[[:upper:]]*', 'hit', 'names'], ['-r', '--include=[[:lower:][:digit:]]*.c', 'hit', 'names'], ['-r', '--exclude=[[:upper:]l]*', 'hit', 'names'],
        ['-r', '--include=[[=l=]]*', 'hit', 'names'], ['-r', '--include=[[.-.]]*', 'hit', 'names'], ['-r', r'--include=[\]]*', 'hit', 'names'],
        ['-r', '--include=[]a]*', 'hit', 'names'], ['-r', '--include=[!]a]*', 'hit', 'names'], ['-r', '--include=[[]x]', 'hit', 'names'], ['-r', '--include=[x', 'hit', 'names'],
        ['-r', '--include=*\\', 'hit', 'names'], ['-r', '--include=x\\', 'hit', 'names'],
        ['-R', 'hit', 'links'], ['-R', '-c', 'hit', 'links'], ['-R', '-c', 'hit', 'devices'], ['-r', '-c', 'hit', 'devices'], ['-R', '-D', 'skip', '-c', 'hit', 'devices'], ['-R', 'hit', 'broken'], ['-r', 'hit', 'broken'], ['-R', '-s', 'hit', 'broken'],
        ['-R', '--include=*.h', 'hit', 'broken'],
        ['--dereference-recursive', '-l', 'bak', 'proj/lib/gen'], ['-r', 'never', 'proj'], ['-r', '-q', 'hit', 'proj'],
    ]
    cases += [(' '.join(args), args, None, True, True) for args in tree]

    stdin = [
        (['-c', 'x'], b'x\ny\nx'), (['-H', 'x'], b'x\n'), (['--label=in', '-H', 'x'], b'x\n'), (['--label=in', '-c', 'x', '-', 'multi_a.txt'], b'x\n'),
        (['x'], b'a\0x\n'), (['-l', 'x'], b'x\n'), (['-n', 'x', '-'], b'q\n' * 100000 + b'x\n'), (['-f', '-', 'multi_a.txt'], b'bar\n'),
        (['-r', 'x', '-'], b'x\n'), (['x', '-', '-'], b'x\n'), ([], b''), (['-E'], b''), (['-A', '1', 'x'], b'x\ny'),
    ]
    cases += [('stdin: ' + ' '.join(args), args, data, False, True) for args, data in stdin]
    return cases


def check_redirected(ref_grep, candidate, work, env):
    """Closed standard streams and a full disk. Error texts vary, so only their number is compared."""
    cases = [(['foo', 'multi_a.txt', '-'], '<&-'), (['foo', '-', 'multi_a.txt'], '<&-'), (['foo'], '<&-'), (['-r', 'hit', 'proj/lib/gen'], '<&-'),
             (['-c', 'foo', 'multi_a.txt', 'multi_b.txt'], '<&-'), (['foo', 'multi_a.txt'], '>&-'), (['-q', 'foo', 'multi_a.txt'], '>&-'),
             (['zzz', 'multi_a.txt'], '>&-'), (['foo', 'no_such_file'], '2>&-')]
    if os.path.exists('/dev/full'):
        cases += [(['foo', 'multi_a.txt'], '>/dev/full'), (['-n', 'foo', 'dense.txt', 'multi_a.txt'], '>/dev/full'), (['-l', 'foo', 'multi_a.txt', 'multi_b.txt'], '>/dev/full')]
    for args, redirect in cases:
        ref = run_redirected(ref_grep, args, work, env, redirect)
        cand = run_redirected(candidate, args, work, env, redirect)
        want = (ref.returncode, ref.stdout, len(ref.stderr.splitlines()))
        got = (cand.returncode, cand.stdout, len(cand.stderr.splitlines()))
        if want != got:
            raise AssertionError(f'{args} {redirect}: expected {want}, got {got}\nref_err={ref.stderr[:200]!r}\ncand_err={cand.stderr[:200]!r}')
    return len(cases)


def check_denied(ref_grep, candidate, root, env):
    """Files and directories without read permission; as root the tools run as another user."""
    root.chmod(0o755)
    work = root / 'denied'
    work.mkdir()
    tool = root / 'candidate'
    shutil.copy(candidate, tool)
    tool.chmod(0o755)
    (work / 'closed').mkdir()
    (work / 'closed' / 'file').write_bytes(b'hit\n')
    (work / 'open').write_bytes(b'hit\n')
    (work / 'secret').write_bytes(b'hit\n')
    (work / 'secret').chmod(0)
    (work / 'link').symlink_to('closed/file')
    # names can be listed but not examined
    (work / 'listed' / 'sub').mkdir(parents=True)
    (work / 'listed' / 'file').write_bytes(b'hit\n')
    (work / 'listed' / 'link').symlink_to('file')
    (work / 'listed').chmod(0o444)
    (work / 'closed').chmod(0)
    other = {'user': 65534, 'group': 65534, 'extra_groups': []} if os.geteuid() == 0 else {}
    cases = [['-R', 'hit', '.'], ['-r', 'hit', '.'], ['-R', '-s', 'hit', '.'], ['hit', 'link', 'open', 'secret'], ['-R', '--exclude=link', 'hit', '.'],
             ['-R', '--exclude=secret', '--exclude-dir=closed', 'hit', '.'], ['-R', '-c', '--include=open', 'hit', '.'], ['-l', '-r', 'hit', 'closed', 'open'],
             ['-r', '--include=file', 'hit', 'listed'], ['-r', '--exclude-dir=sub', 'hit', 'listed'], ['-R', '--exclude-dir=sub', 'hit', 'listed']]
    try:
        for args in cases:
            results = []
            for binary in (ref_grep, tool):
                run = subprocess.run([str(binary), *args], cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30, **other)
                results.append((run.returncode, sorted(run.stdout.splitlines()), sorted(messages(run.stderr))))
            if results[0] != results[1]:
                raise AssertionError(f'{args} without permission: expected {results[0]}, got {results[1]}')
    finally:
        (work / 'closed').chmod(0o700)
        (work / 'listed').chmod(0o700)
    return len(cases)


def run_suite(candidate):
    ref_grep = find_ref_grep()
    rg_mode = is_ripgrep(candidate)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        work = root / 'work'
        home = root / 'home'
        work.mkdir()
        home.mkdir()
        build_fixtures(work)
        env = make_env(home)

        # Tuple: (label, args, stdin_data, sort_for_dir, grep_only)
        cases = [
            # Fixed-string needles: 1B, 3B, 12B, 32B + large buffer / no-EOL
            ('-F 1B needle', ['-F', 'q', 'sample.txt'], None, False, False),
            ('-F 3B needle', ['-F', 'abc', 'sample.txt'], None, False, False),
            ('-F 12B needle', ['-F', 'needle_12_xy', 'sample.txt'], None, False, False),
            ('-F 32B needle', ['-F', 'needle_32_bytes_exact_match_0123', 'sample.txt'], None, False, False),
            ('-F 1B large + count', ['-F', '-c', 'q', 'large.txt'], None, False, False),
            ('-F 3B large + line numbers', ['-F', '-n', 'abc', 'large.txt'], None, False, False),
            ('-F 12B large', ['-F', 'needle_12_xy', 'large.txt'], None, False, False),
            ('-F 32B across >64KiB line', ['-F', 'needle_32_bytes_exact_match_0123', 'large.txt'], None, False, False),
            ('-F 32B unterminated final line', ['-F', 'final_no_eol_needle_32_bytes_exact', 'large.txt'], None, False, False),

            # Regex (default portable BRE/ERE subset + explicit -E ERE)
            ('regex default anchors & classes', [r'^item[0-9][0-9]* value[0-9][0-9]*$', 'sample.txt'], None, False, False),
            ('regex default dot star', [r'alpha.*soup', 'sample.txt'], None, False, False),
            ('-E alternation and +/?', ['-E', r'(CTX_HIT_ONE|col[0-9]+) ?(col22)?', 'sample.txt'], None, False, True),
            ('-E multi-file', ['-E', r'foo [15]|baz', 'multi_a.txt', 'multi_b.txt'], None, False, True),

            # Case, invert, word, whole-line
            ('-i case insensitive', ['-i', 'alpha', 'sample.txt'], None, False, False),
            ('-i -F case insensitive fixed', ['-i', '-F', 'alpha beta', 'sample.txt'], None, False, False),
            ('-v invert match', ['-v', '-F', 'foo', 'multi_a.txt'], None, False, False),
            ('-v -c invert count', ['-v', '-c', '-F', 'foo', 'multi_a.txt'], None, False, False),
            ('-w word boundary', ['-w', 'alpha', 'sample.txt'], None, False, False),
            ('-w -F fixed word boundary', ['-w', '-F', 'foo', 'sample.txt'], None, False, False),
            ('-x whole line', ['-x', 'exact_line', 'sample.txt'], None, False, False),
            ('-x -F whole line fixed', ['-x', '-F', 'exact_line', 'sample.txt'], None, False, False),

            # Output modes: -c, -l, -n, -o, -q, -m N
            ('-c single file match', ['-c', '-F', 'foo', 'multi_a.txt'], None, False, False),
            ('-c single file zero match -> exit 1', ['-c', '-F', 'zzz', 'multi_a.txt'], None, False, True),
            ('-c multi-file with zero count', ['-c', '-F', 'foo', 'multi_a.txt', 'miss.txt', 'multi_b.txt'], None, False, True),
            ('-c multi-file all matching', ['-c', '-F', 'foo', 'multi_a.txt', 'multi_b.txt'], None, False, False),
            ('-l matching files', ['-l', '-F', 'foo', 'multi_a.txt', 'miss.txt', 'multi_b.txt'], None, False, False),
            ('-l no matching files -> exit 1', ['-l', '-F', 'never_here', 'multi_a.txt', 'miss.txt'], None, False, False),
            ('-n numbered multi-file', ['-n', '-F', 'foo', 'multi_a.txt', 'multi_b.txt'], None, False, False),
            ('-o only matching multiple per line', ['-o', '-F', 'foo', 'sample.txt'], None, False, False),
            ('-o -n with regex', ['-o', '-n', r'col[0-9][0-9]*', 'sample.txt'], None, False, False),
            ('-q match -> empty stdout, exit 0', ['-q', '-F', 'foo', 'multi_a.txt'], None, False, False),
            ('-q no match -> empty stdout, exit 1', ['-q', '-F', 'never_here', 'multi_a.txt'], None, False, False),
            ('-m 1 max count', ['-m', '1', '-F', 'foo', 'multi_a.txt'], None, False, False),
            ('-m 1 multi-file', ['-m', '1', '-n', '-F', 'foo', 'multi_a.txt', 'multi_b.txt'], None, False, False),

            # Context lines: -A, -B, -C + group separator -- + -n context
            ('-A 1 after context', ['-A', '1', '-F', 'CTX_HIT', 'sample.txt'], None, False, False),
            ('-B 1 before context', ['-B', '1', '-F', 'CTX_HIT', 'sample.txt'], None, False, False),
            ('-C 1 -n around context with separator', ['-C', '1', '-n', '-F', 'CTX_HIT', 'sample.txt'], None, False, False),
            ('-A 2 -B 1 asymmetric context', ['-A', '2', '-B', '1', '-F', 'CTX_HIT_ONE', 'sample.txt'], None, False, False),

            # Recursive -r
            ('-r recursive fixed', ['-r', '-F', 'rec_hit', 'tree'], None, True, True),
            ('-r -n recursive regex', ['-r', '-n', r'rec_hit (top|deep)', 'tree'], None, True, True),

            # Multiple -e and --
            ('-e multiple patterns', ['-F', '-e', 'bar 2', '-e', 'baz 4', 'multi_a.txt', 'multi_b.txt'], None, False, False),
            ('-- pattern starting with dash', ['-F', '--', '-leading_dash_option', 'sample.txt'], None, False, False),
            ('-e pattern starting with dash', ['-F', '-e', '-leading_dash_option', 'sample.txt'], None, False, False),

            # Stdin & empty file
            ('stdin implicit', ['-F', 'needle'], b'miss\nneedle one\nmiss2\nneedle two\n', False, False),
            ('stdin explicit -', ['-n', '-F', 'needle', '-'], b'first\nneedle line\n', False, False),
            ('stdin - mixed with file', ['-F', 'foo', 'multi_a.txt', '-'], b'foo from stdin\nmiss\n', False, True),
            ('empty file -> exit 1', ['-F', 'a', 'empty.txt'], None, False, False),

            # Error cases (exit 2 + stderr)
            ('missing file -> exit 2', ['-F', 'foo', 'no_such_file.txt'], None, False, False),
            ('match + missing file -> exit 2', ['-F', 'foo', 'multi_a.txt', 'no_such_file.txt'], None, False, False),
            ('invalid regex -> exit 2', ['[unclosed', 'sample.txt'], None, False, False),
            ('invalid flag -> exit 2', ['--bogus-fgrep-flag-xyz', 'sample.txt'], None, False, False),
        ]
        gnu = is_gnu(ref_grep)
        if gnu:
            cases += more_cases()

        passed = 0
        skipped_rg = 0
        for label, args, stdin_data, sort_for_dir, grep_only in cases:
            if rg_mode and grep_only:
                skipped_rg += 1
                continue

            ref = run_tool(ref_grep, args, work, env, stdin_data)
            cand = run_tool(candidate, args, work, env, stdin_data)

            if cand.returncode != ref.returncode:
                raise AssertionError(
                    f'{label}: exit code mismatch (expected {ref.returncode}, got {cand.returncode})\n'
                    f'args={args!r}\nref_err={ref.stderr[:200]!r}\ncand_err={cand.stderr[:200]!r}'
                )

            if ref.returncode == 2:
                # -s reports the error by the exit code alone
                if bool(cand.stderr) != bool(ref.stderr):
                    raise AssertionError(f'{label}: stderr on exit 2: expected {ref.stderr[:200]!r}, got {cand.stderr[:200]!r}')
            elif messages(cand.stderr) != messages(ref.stderr):
                raise AssertionError(f'{label}: stderr on rc={cand.returncode}: expected {ref.stderr[:200]!r}, got {cand.stderr[:200]!r}')

            # For rg multi-file runs without -j 1, worker scheduling can reorder files.
            multi_file_rg = rg_mode and any(not a.startswith('-') for a in args[2:])
            if sort_for_dir or multi_file_rg:
                c_out = sorted(cand.stdout.splitlines(keepends=True))
                r_out = sorted(ref.stdout.splitlines(keepends=True))
            else:
                c_out = cand.stdout
                r_out = ref.stdout

            if c_out != r_out:
                raise AssertionError(
                    f'{label}: stdout mismatch\nargs={args!r}\n'
                    f'expected={ref.stdout[:300]!r}\ngot     ={cand.stdout[:300]!r}'
                )
            passed += 1

        if gnu and not rg_mode:
            passed += check_redirected(ref_grep, candidate, work, env)
            passed += check_denied(ref_grep, candidate, root, env)

    if not gnu:
        print(f'NOTE: {ref_grep} is not GNU grep; skipped the {len(more_cases())} cases about GNU features.')
    if rg_mode:
        print(f'NOTE: candidate is ripgrep (rg); skipped {skipped_rg} POSIX-grep-only cases '
              '(-E, -r, 0-count -c, multi-file <stdin> prefix); run against /usr/bin/grep for 100% grep-flag coverage.')
    print(f'test_fgrep: {passed}/{passed} checks passed for {candidate}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', help='Path or name of candidate grep/fgrep binary')
    args = parser.parse_args()
    run_suite(resolve_bin(args.candidate))


if __name__ == '__main__':
    main()
