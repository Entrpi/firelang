"""Strict differential conformance suite for fgrep (drop-in replacement for grep)."""
import argparse
import os
from pathlib import Path
import random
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


def is_gnu_grep(ref_grep):
    version = subprocess.run([str(ref_grep), '--version'], capture_output=True, timeout=30)
    return b'GNU grep' in version.stdout


EDGE_TEXT = b"""foo bar foobar

bar-foo _foo foo_
  b\\n a.b fox fx
x1 b^a {1}a +a *a a{1
the aa then other
 end-
foo
"""

# What GNU grep defines and other greps do not, or do in another way.
GNU_CASES = [
    # Word assertions
    *[(f'assertion {mode or "BRE"} {pat}', [*([mode] if mode else []), *flags, pat], EDGE_TEXT)
      for mode in ('', '-E')
      for flags in ([], ['-o', '-b'], ['-c', '-v'])
      for pat in (r'\bfoo\b', r'\<foo', r'foo\>', r'\Bfoo', r'foo\B', r'\<', r'\>', r'\b', r'\B', r'\bfoo\B',
                  r'\<[a-z]*\>', r'\W\<.', r'.\>\W', r'\b\b', r'\b\B', r'^\b', r'\b$', r'\B$', r'x\>1', r'\<\>')],
    ('assertions beside -w and -i', ['-w', '-i', '-n', r'FOO\>'], EDGE_TEXT),
    ('assertion between literals', ['-c', r'bar\b-\bfoo'], EDGE_TEXT),
    ('buffer anchors', ['-n', '-e', r'\`foo\>', '-e', r"end-\'"], EDGE_TEXT),
    ('repeated group of assertions', ['-E', '-n', r'(\<foo\>.?)+$'], EDGE_TEXT),

    # One byte named inside brackets
    *[(f'bracket {pat}', ['-n', pat], EDGE_TEXT) for pat in
      ('[[=a=]]', '[[.a.]b]*b', '[^[=a=]]', '[[=]=]a]', '[[.ab.]]', '[[=a]', '[[=a=]-c]', '[[.-.]]')],

    # Empty alternatives
    *[(f'empty alternative {" ".join(args)}', args, EDGE_TEXT) for args in (
        ['-E', 'zz|'], ['-E', '|zz'], ['-E', 'foo(x|)bar'], ['-E', '(|x)1'], ['-E', 'a||zz'], ['-E', '(|)'], ['-E', '-o', '(foo|)(bar|)'],
        [r'zz\|'], [r'\|zz'], [r'foo\(x\|\)bar'], ['-E', '-x', 'foo|'], ['-E', '-w', '-n', 'foo|'], ['-E', '-v', '-c', 'foo|'])],

    # Quantifiers: several in a row, without an atom, {,n}, and `{` as a literal
    *[(f'quantifier {" ".join(args)}', args, EDGE_TEXT) for args in (
        [r'fo\?x'], [r'fo\+x'], [r'a\{1'], [r'\+a'], [r'\{1\}a'], ['*a'], [r'\(*a\)'], ['^*a'], [r'o\{,1\}x'],
        ['-E', '-o', 'o+*x'], ['-E', '-o', 'o+?x'], ['-E', '-o', 'fo**'], ['-E', 'o{,1}x'], ['-E', 'o{,}x'], ['-E', 'o{2}{0}x'],
        ['-E', 'a{1'], ['-E', 'a{1,x}'], ['-E', 'zz{x|fx'], ['-E', '*fx'], ['-E', 'a{2,1}'], [r'a\{2,1\}'], ['-E', 'a{}'])],

    # -b and --byte-offset, also for context lines, -o and input read in pieces
    ('-b', ['-b', 'foo'], EDGE_TEXT),
    ('-b -n -H', ['-b', '-n', '-H', 'foo'], EDGE_TEXT),
    ('--byte-offset -o', ['--byte-offset', '-o', '-F', 'foo'], EDGE_TEXT),
    ('-b -v', ['-b', '-v', 'foo'], EDGE_TEXT),
    ('-b -c', ['-b', '-c', 'foo'], EDGE_TEXT),
    ('-b -C 1', ['-b', '-n', '-C', '1', 'fx'], EDGE_TEXT),
    ('-b -A 1 -m 1', ['-b', '-A', '1', '-m', '1', '-F', 'foo'], EDGE_TEXT),
    ('-b in two files', ['-b', '-F', 'foo', 'multi_a.txt', 'multi_b.txt'], None),
    *[(f'-b in a big {place} {" ".join(args)}', ['-b', *args, *(['blocks.txt'] if place == 'file' else [])], place)
      for place in ('file', 'pipe')
      for args in (['-F', 'needle_32'], ['-F', '-n', '-o', 'final'], ['-E', '-c', 'q$'], ['-E', '[a-z]+_no_eol'], ['-B', '1', 'needle_3'])],

    # -o prints matches, and with -v the only lines that have any are context
    ('-v -o', ['-v', '-o', '-F', 'foo'], EDGE_TEXT),
    ('-v -o, no line selected', ['-v', '-o', ''], EDGE_TEXT),
    ('-v -o -C 1', ['-v', '-o', '-n', '-b', '-C', '1', 'foo'], EDGE_TEXT),
    ('-v -o -c', ['-v', '-o', '-c', 'foo'], EDGE_TEXT),
    ('-o -A 1', ['-o', '-A', '1', 'foo'], EDGE_TEXT),
    ('-o -B 2', ['-o', '-B', '2', 'fx'], EDGE_TEXT),
    ('-o of an empty match', ['-o', '-n', 'q*'], EDGE_TEXT),

    # Context of no lines still separates groups
    ('-A 0', ['-A', '0', 'foo'], EDGE_TEXT),
    ('-B 0', ['-B', '0', '-n', '-F', 'foo'], EDGE_TEXT),
    ('-C 0 -o', ['-C', '0', '-o', '-F', 'foo'], EDGE_TEXT),
    ('--context=0', ['--context=0', '-F', 'foo'], EDGE_TEXT),
    ('-A 0 in two files', ['-A', '0', '-F', 'foo', 'multi_a.txt', 'multi_b.txt'], None),
    ('-A wins over a later -C', ['-A', '0', '-C', '1', '-n', 'fx'], EDGE_TEXT),
    ('-B wins over an earlier -C', ['-C', '1', '-B', '0', '-n', 'fx'], EDGE_TEXT),
    ('-C 1 -c', ['-C', '1', '-c', 'foo'], EDGE_TEXT),
    ('-C 1 -l', ['-C', '1', '-l', 'foo'], EDGE_TEXT),

    # The last one of -h and -H counts; -m 0 and an inverted empty pattern
    ('-h -H', ['-h', '-H', 'foo'], EDGE_TEXT),
    ('-H -h', ['-H', '-h', 'foo'], EDGE_TEXT),
    ('-m 0', ['-m', '0', '-c', 'foo'], EDGE_TEXT),
    ('-m 0 before a bad pattern', ['-m', '0', '['], EDGE_TEXT),
    ('-m 0 -L', ['-m', '0', '-L', 'foo'], EDGE_TEXT),
    ('-v -c with an empty pattern', ['-v', '-c', ''], EDGE_TEXT),
    ('-v -c -w with an empty pattern', ['-v', '-c', '-w', ''], EDGE_TEXT),
    ('-F -w with an empty pattern', ['-F', '-w', '-n', ''], EDGE_TEXT),
    ('-F -x -w with an empty pattern', ['-F', '-x', '-w', '-n', ''], EDGE_TEXT),
]


def random_pattern(rng, ere):
    anchors = ('^', '$', r'\b', r'\<', r'\>', r'\B')
    atoms = ('foo', 'bar', 'a', 'b', 'x', '[ab]', '[^a]', '.', r'\.', '[a-z]', '[[:digit:]]', r'\w', r'\W', '_', 'aa', ' ', *anchors)
    quantifiers = ('*', '+', '?', '{1,2}') if ere else ('*', r'\+', r'\?', r'\{1,2\}')
    out = ''
    for _ in range(rng.randint(1, 4)):
        atom = rng.choice(atoms)
        out += atom
        if rng.random() < .25 and atom not in anchors:
            out += rng.choice(quantifiers)
        if rng.random() < .1:
            out += '|' if ere else r'\|'
    if rng.random() < .15:
        out = f'({out})' if ere else rf'\({out}\)'
    return out


def random_case(rng):
    words = ('foo', 'bar', 'foobar', 'a', 'ab', 'a_b', 'x1', 'foo-bar', '', 'error', 'Error', 'the', 'aa', 'aaa', 'b', ' ',
             'foo bar', 'a.b', '(x)', 'end.', '_a')
    lines = [' '.join(rng.choice(words) for _ in range(rng.randint(0, 5))) for _ in range(rng.randint(1, 12))]
    text = '\n'.join(lines) + ('\n' if rng.random() < .9 else '')
    mode = rng.choice(('-E', '-E', '', '-F'))
    pattern = rng.choice(words) if mode == '-F' else random_pattern(rng, mode == '-E')
    flags = [flag for flag in ('-i', '-v', '-w', '-x', '-c', '-n', '-o', '-q', '-b', '-h', '-H') if rng.random() < .13]
    # GNU grep 3.11 has two bugs where -o meets -w, so these are not generated.
    # `echo foo | grep -owx foo` prints an empty line after the match, and
    # `echo foo aa the | grep -ow '[a-z].\{1,2\}'` misses `aa`, which it finds
    # without `foo`: a shorter match is only tried for the first one of a line.
    if '-o' in flags and '-w' in flags:
        flags.remove('-w' if mode != '-F' or '-x' in flags else '-o')
    if rng.random() < .2:
        flags += [rng.choice(('-A', '-B', '-C')), str(rng.randint(0, 2))]
    if rng.random() < .08:
        flags += ['-m', str(rng.randint(1, 3))]
    return [*([mode] if mode else []), *flags, '-e', pattern], text.encode()


def check_random(candidate, ref_grep, work, env, count, seed):
    """Random options, patterns and lines; stdout and exit status must agree."""
    rng = random.Random(seed)
    failures = []
    for _ in range(count):
        args, text = random_case(rng)
        ref = run_tool(ref_grep, args, work, env, text)
        cand = run_tool(candidate, args, work, env, text)
        if (cand.stdout, cand.returncode) != (ref.stdout, ref.returncode):
            failures.append(f'args={args!r} input={text!r}\n  expected={ref.stdout[:300]!r}, {ref.returncode}\n'
                            f'  got     ={cand.stdout[:300]!r}, {cand.returncode} {cand.stderr[:200]!r}')
    if failures:
        raise AssertionError(f'{len(failures)} of {count} random cases differ (seed {seed})\n' + '\n'.join(failures[:5]))


def check_pattern_scaling(candidate):
    """32 times the patterns must not take anywhere near 32 times as long.

    Half a second is allowed on top, so a loaded machine cannot fail the check;
    searching for one pattern after another takes several seconds."""
    rng = random.Random(11)
    words = [''.join(rng.choice('abcdefghijklmnopqrstuvwxyz') for _ in range(7)) for _ in range(1600)]
    text = '\n'.join(' '.join(rng.choice(words)[:6] for _ in range(8)) for _ in range(20000)).encode()
    for mode, suffix in (('-F', 'q'), ('-E', 'q+')):
        best = {}
        for count in (50, 1600):
            args = [str(candidate), mode, '-c'] + [arg for word in words[:count] for arg in ('-e', word + suffix)]
            for _ in range(3):
                start = time.perf_counter()
                result = subprocess.run(args, input=text, capture_output=True, timeout=60)
                elapsed = time.perf_counter() - start
                best[count] = min(best.get(count, elapsed), elapsed)
                if result.returncode not in (0, 1) or result.stderr:
                    raise AssertionError(f'{mode} with {count} patterns: rc {result.returncode} {result.stderr[:200]!r}')
        if best[1600] > 12 * best[50] + 0.5:
            raise AssertionError(f'{mode}: 1600 patterns took {best[1600]:.2f} s, 50 took {best[50]:.2f} s')


def run_suite(candidate, random_cases, seed):
    ref_grep = find_ref_grep()
    gnu = is_gnu_grep(ref_grep)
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
        rng = random.Random(7)
        words = [''.join(rng.choice('abcdef') for _ in range(rng.randint(2, 6))) + rng.choice(['', '', '1']) for _ in range(400)]
        (work / 'words.txt').write_text('\n'.join(' '.join(rng.choice(words) + rng.choice(['', 'Q', '_'])
                                                           for _ in range(rng.randint(0, 6))) for _ in range(600)) + '\n')
        (work / 'edges.txt').write_text('ab b\nabb bb\nb_b\na b c\nabc\nc c\n\nbbb\n-b-\nca\nb c')
        (work / 'dense.txt').write_text('\n'.join(''.join(rng.choice('abcdefghijklmnopqrstuvwxyz') for _ in range(300)) + rng.choice(['', ' xy'])
                                                  for _ in range(200)) + '\n')
        blocks = (work / 'large.txt').read_bytes() * 3  # more than one 256 KiB read
        (work / 'blocks.txt').write_bytes(blocks)
        many_fixed = [arg for word in words[:120] for arg in ('-e', word[:4])]
        many_regex = [arg for word in words[:120] for arg in ('-e', word[:3] + '[0-9_]+')]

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

            # One automaton searches for every pattern at once
            ('-F many patterns', ['-F', '-n', *many_fixed, 'words.txt'], None, False, False),
            ('-F many patterns -o', ['-F', '-o', *many_fixed, 'words.txt'], None, False, False),
            ('-F many patterns -w', ['-F', '-w', *many_fixed, 'words.txt'], None, False, False),
            ('-F many patterns -i -v', ['-F', '-i', '-v', '-c', *many_fixed, 'words.txt'], None, False, False),
            ('-F with an empty pattern', ['-F', '-c', '-e', 'zzzz', '-e', '', 'words.txt'], None, False, False),
            ('-F -x with several patterns', ['-F', '-x', '-n', '-e', words[3], '-e', words[70], 'words.txt'], None, False, False),
            ('-E many patterns', ['-E', '-n', *many_regex, 'words.txt'], None, False, True),
            ('-E many patterns -o', ['-E', '-o', *many_regex, 'words.txt'], None, False, True),
            ('-w regex', ['-E', '-w', '-n', '[a-f]+[0-9]?', 'words.txt'], None, False, True),
            ('end anchor before start anchor', ['-E', '-n', 'zz|$^', 'edges.txt'], None, False, True),
            ('-w after a longer word', ['-E', '-w', '-c', 'b+', 'edges.txt'], None, False, True),
            ('-w -o next to other matches', ['-E', '-w', '-o', '-n', 'a+|b', 'edges.txt'], None, False, True),
            ('-w at the end of a line', ['-E', '-w', '-n', 'c$|^a', 'edges.txt'], None, False, True),
            ('anchors inside alternatives', ['-E', '-o', '-n', '^a|b$|c c', 'edges.txt'], None, False, True),
            ('-o prefers the longest match', ['-E', '-o', 'a|ab|abc|b c', 'edges.txt'], None, False, True),
            # More states than the automaton can hold at once
            ('state table refills', ['-E', '-c', '[a-m][a-z]{11}[n-z]', 'dense.txt'], None, False, True),
            ('state table refills -o', ['-E', '-o', '[a-m][a-z]{11}[n-z]', 'dense.txt'], None, False, True),
            ('state table refills -w', ['-E', '-w', '-c', '([a-m][a-z]{9}[n-z] ?)+', 'dense.txt'], None, False, True),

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

        if gnu:
            cases += [(label, args, blocks if text == 'pipe' else None if text == 'file' else text, False, True)
                      for label, args, text in GNU_CASES]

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
                if not cand.stderr:
                    raise AssertionError(f'{label}: expected non-empty stderr on exit 2')
            else:
                if cand.stderr and not ref.stderr:  # GNU grep warns about a leading `*`
                    raise AssertionError(f'{label}: unexpected stderr on rc={cand.returncode}: {cand.stderr[:200]!r}')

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
            check_random(candidate, ref_grep, work, env, random_cases, seed)
            passed += random_cases

        # Back-references are not supported. They have to be an error, never a wrong answer.
        if not rg_mode and not candidate.samefile(ref_grep):
            for args in ([r'\(a\)\1'], ['-E', r'(a)\1']):
                r = run_tool(candidate, args, work, env, b'aa\na1\n')
                assert (r.returncode, r.stdout) == (2, b''), f'back-reference {args}: {r}'
                passed += 1

    if not candidate.samefile(ref_grep):  # BSD grep takes 32 times as long
        check_pattern_scaling(candidate)
        passed += 1

    if not gnu:
        print(f'NOTE: {ref_grep} is not GNU grep; skipped the {len(GNU_CASES)} GNU cases and the random ones')
    if rg_mode:
        print(f'NOTE: candidate is ripgrep (rg); skipped {skipped_rg} POSIX-grep-only cases '
              '(-E, -r, 0-count -c, multi-file <stdin> prefix); run against /usr/bin/grep for 100% grep-flag coverage.')
    print(f'test_fgrep: {passed}/{passed} checks passed for {candidate}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', help='Path or name of candidate grep/fgrep binary')
    parser.add_argument('--random', type=int, default=600, metavar='N', help='number of random cases (default 600)')
    parser.add_argument('--seed', type=int, default=1, help='seed of the random cases (default 1)')
    args = parser.parse_args()
    run_suite(resolve_bin(args.candidate), args.random, args.seed)


if __name__ == '__main__':
    main()
