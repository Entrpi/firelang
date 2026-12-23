#!/usr/bin/env python3
"""Writes the Unicode tables of the command-line tools into their source, or checks them.

    unicode_tables.py --ucd DIR FILE.fire ...            writes them
    unicode_tables.py --ucd DIR --check FILE.fire ...    fails if one is not what this script makes
    unicode_tables.py --ucd DIR --libc                   compares what it makes with the C library of this machine

DIR has UnicodeData.txt and DerivedCoreProperties.txt of the Unicode Character Database, for example from
https://www.unicode.org/Public/15.1.0/ucd/ or from the package unicode-data of Debian and Ubuntu. Their SHA-256 has
to be the one written down here for the version that a table asks for. GNU awk and GNU grep ask the C library about a
character, so the sets are those of the GNU C library: version 2.39 agrees with 15.1.0 on each character.

A table is the text of the first lit("...") behind a line "-- Unicode VERSION: NAME", with a name from `tables`. It
covers the characters above 127; what holds for the others is code in the tools. A set is a list of ranges, two
numbers each: the distance from the end of the last range, 128 at first, and the size less one. A mapping has four
numbers for each group of characters: the distance from the last character of the group before, how many there are
less one, the step from one to the next less one, and the difference to the other case, doubled, and one more if that
is lower. A number is written in base 45, the highest digit first, with 45 added to all digits but the last. Digit 0 is
"!", and the others follow from "#" on, without the backslash.
"""
import argparse
import ctypes
import hashlib
import re
import sys
from pathlib import Path

SHA256 = {
    '15.1.0': {
        'UnicodeData.txt': '2fc713e6a31a87c4850a37fe2caffa4218180fadb5de86b43a143ddb4581fb86',
        'DerivedCoreProperties.txt': 'f55d0db69123431a7317868725b1fcbf1eab6b265d756d1bd7f0f6d9f9ee108b',
    },
}
MARK = re.compile(r'\s*-- Unicode (\d+\.\d+\.\d+): (\w+)$')


def read(folder, version):
    """The files of the database as text, or an error if they are not those of the version."""
    texts = {}
    for name, digest in SHA256[version].items():
        data = (folder / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            sys.exit(f'unicode_tables: {folder / name} is not that of Unicode {version}')
        texts[name] = data.decode()
    return texts


def properties(text):
    """The sets of characters by property from a file with lines "FIRST..LAST ; PROPERTY # comment"."""
    found = {}
    for line in text.splitlines():
        line = line.split('#')[0]
        if line.strip():
            span, name = [part.strip() for part in line.split(';')][:2]
            first, _, last = span.partition('..')
            found.setdefault(name, set()).update(range(int(first, 16), int(last or first, 16) + 1))
    return found


def tables(texts):
    """All sets and mappings by name."""
    category, blank, to_upper, to_lower, first = {}, set(), {}, {}, 0
    for line in texts['UnicodeData.txt'].splitlines():
        field = line.split(';')
        code = int(field[0], 16)
        if field[1].endswith(', First>'):
            first = code
            continue
        for c in range(first or code, code + 1):
            category[c] = field[2]
        first = 0
        if field[2] == 'Zs' and '<noBreak>' not in field[5]:
            blank.add(code)
        if field[12]:
            to_upper[code] = int(field[12], 16)
        if field[13]:
            to_lower[code] = int(field[13], 16)
    core = properties(texts['DerivedCoreProperties.txt'])

    def of(*names):
        return {c for c, name in category.items() if name in names}

    alpha = core['Alphabetic'] | of('Nd')
    ends = of('Zl', 'Zp')
    return {
        'alpha': alpha,                                  # and alnum
        'punct': set(category) - alpha - blank - ends - of('Cc', 'Cs'),  # graph is alpha and punct, print also blank
        'upperOnly': core['Uppercase'] - set(to_lower),  # upper is this and what toLower changes
        'lowerOnly': core['Lowercase'] - set(to_upper),  # lower is this and what toUpper changes
        'blank': blank,                                  # space is this and U+2028, U+2029
        'cntrl': of('Cc') | ends,
        'toUpper': to_upper,
        'toLower': to_lower,
    }


def compare(made):
    """Prints how the C library of this machine differs from the tables, and returns in how many characters."""
    libc = ctypes.CDLL(None)
    if not libc.setlocale(ctypes.c_int(0), b'C.UTF-8'):
        sys.exit('unicode_tables: there is no locale C.UTF-8')
    libc.gnu_get_libc_version.restype = ctypes.c_char_p
    print('GNU C library', libc.gnu_get_libc_version().decode())
    ends = {0x2028, 0x2029}
    classes = {
        'alpha': made['alpha'], 'alnum': made['alpha'], 'punct': made['punct'], 'cntrl': made['cntrl'],
        'upper': made['upperOnly'] | set(made['toLower']), 'lower': made['lowerOnly'] | set(made['toUpper']),
        'blank': made['blank'], 'space': made['blank'] | ends, 'digit': set(), 'xdigit': set(),
        'graph': made['alpha'] | made['punct'], 'print': made['alpha'] | made['punct'] | made['blank'],
    }
    codes, wrong = range(128, 0x110000), 0

    def report(name, table, differ):
        size = sum(c > 127 for c in table)
        print(f'{name}: {size} characters, {len(differ)} differ', *(f'U+{c:04X}' for c in differ[:8]))
        return len(differ)

    for name, members in classes.items():
        test = getattr(libc, 'isw' + name)
        wrong += report(name, members, [c for c in codes if bool(test(c)) != (c in members)])
    for name, change in (('toUpper', libc.towupper), ('toLower', libc.towlower)):
        wrong += report(name, made[name], [c for c in codes if change(c) != made[name].get(c, c)])
    return wrong


def number(value):
    digits = [value % 45]
    while value := value // 45:
        digits.append(value % 45 + 45)
    return ''.join('!' if d == 0 else chr(d + 34 + (d + 34 >= 92)) for d in reversed(digits))


def encode(table):
    out, last, codes = [], 128, sorted(c for c in table if c > 127)
    i = 0
    while i < len(codes):
        first, step, n = codes[i], 1, 1
        if isinstance(table, dict):
            shift = table[first] - first
            for wanted in (1, 2):
                j = i + 1
                while j < len(codes) and codes[j] - codes[j - 1] == wanted and table[codes[j]] - codes[j] == shift:
                    j += 1
                if j - i > n:
                    n, step = j - i, wanted
        else:
            while i + n < len(codes) and codes[i + n] == first + n:
                n += 1
        out += [number(first - last), number(n - 1)]
        if isinstance(table, dict):
            out += [number(step - 1), number(2 * abs(shift) + (shift < 0))]
        last = first + (n - 1) * step
        i += n
    return ''.join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--ucd', type=Path, required=True, help='folder with the files of the database')
    parser.add_argument('--check', action='store_true', help='write nothing, and fail if a table differs')
    parser.add_argument('--libc', action='store_true', help='compare the tables with the C library of this machine')
    parser.add_argument('files', type=Path, nargs='*')
    args = parser.parse_args()
    made, wrong, count = {}, 0, 0
    if args.libc:
        raise SystemExit(compare(tables(read(args.ucd, max(SHA256)))) != 0)
    for path in args.files:
        lines, before = path.read_text().split('\n'), wrong
        wanted = None
        for i, line in enumerate(lines):
            if mark := MARK.match(line):
                wanted = mark.groups()
            elif wanted and (literal := re.search(r'lit\("([^"]*)"\)', line)):
                version, name = wanted
                if version not in made:
                    made[version] = tables(read(args.ucd, version))
                text = encode(made[version][name])
                count += 1
                if text != literal.group(1):
                    wrong += 1
                    note = f' is not that of Unicode {version}' if args.check else f': {len(text)} bytes'
                    print(f'{path}:{i + 1}: {name}{note}')
                    lines[i] = line[:literal.start(1)] + text + line[literal.end(1):]
                wanted = None
        if wrong > before and not args.check:
            path.write_text('\n'.join(lines))
    print(f'unicode_tables: {count} tables, {wrong} ' + ('differ' if args.check else 'written'))
    if args.check and (wrong or not count):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
