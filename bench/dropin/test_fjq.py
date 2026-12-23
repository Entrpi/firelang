"""Strict differential conformance suite for fjq (drop-in replacement for jq)."""
import argparse
import json
import os
import random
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


def find_ref_jq():
    for candidate in ('/usr/bin/jq', 'jq'):
        found = shutil.which(candidate)
        if found:
            return Path(found).resolve()
    raise SystemExit('reference jq binary not found')


def make_env(empty_home):
    return {
        'PATH': '/usr/bin:/bin:/opt/homebrew/bin',
        'HOME': str(empty_home),
        'XDG_CONFIG_HOME': str(empty_home),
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


def build_large_pretty_doc():
    """Build a >2.5 MiB pretty-printed JSON document with mixed key order and optional keys."""
    rng = random.Random(104729)
    records = []
    for i in range(14000):
        fields = [
            ('id', i),
            ('service', f'svc-{i % 19}'),
            ('latency_ms', round((i % 97) * 1.375 - (12.5 if i % 11 == 0 else 0.0), 3)),
            ('active', (i % 3) != 0),
            ('tags', [f't{i % 5}', f'env-{i % 3}'] if i % 4 else []),
        ]
        if i % 5 != 0:
            fields.append(('meta', {'region': f'us-{i % 4}', 'retry': i % 7}))
        rng.shuffle(fields)
        records.append(dict(fields))
    doc = {'version': 2, 'source': 'dropin-conformance', 'records': records}
    raw = json.dumps(doc, indent=2).encode('utf-8') + b'\n'
    assert len(raw) > 2_500_000, f'expected >2.5 MiB doc, got {len(raw)}'
    return raw


def build_ndjson_stream():
    rng = random.Random(991)
    lines = []
    for i in range(150):
        obj = [('id', i), ('kind', 'evt' if i % 2 == 0 else 'log')]
        if i % 3 == 0:
            obj.append(('score', round((i - 50) * 0.5, 2)))
        if i % 4 != 0:
            obj.append(('nested', {'name': f'n{i}', 'ok': (i % 5) != 0}))
        rng.shuffle(obj)
        lines.append(json.dumps(dict(obj), separators=(',', ':')))
    return ('\n'.join(lines) + '\n').encode('utf-8')


def wide_object(count, distinct, value=lambda i: i):
    """An object with `count` members but only `distinct` different keys, as raw text."""
    return '{' + ','.join(f'"k\\u00e9{i % distinct}":{json.dumps(value(i))}' for i in range(count)) + '}'


def scaling_cases():
    """Values large enough to leave the paths meant for a few keys or a shallow stack."""
    cases = []
    for count, distinct in ((31, 7), (32, 32), (33, 7), (33, 33), (65, 64), (200, 7), (5000, 1700)):
        doc = wide_object(count, distinct).encode() + b'\n'
        cases += [
            (f'{count} members, {distinct} keys', ['-c', '.'], doc, True),
            (f'{count} members, {distinct} keys, length', ['-c', 'length, (keys | length), ."k\u00e93"'], doc, True),
            (f'{count} members, {distinct} keys, merge', ['-c', '. + {"new": 1} + .'], doc, True),
        ]
    entries = json.dumps([{'key': f'k{i % 40}', 'value': i} for i in range(500)]).encode()
    cases.append(('from_entries with repeated keys', ['-c', 'from_entries'], entries, True))
    # Printing needs a stack frame per open container and an index per object key.
    big = {f'k{i}': i for i in range(30000)}
    cases += [
        ('40000-key object', ['-c', '.'], wide_object(40000, 40000).encode(), True),
        ('40000-key object sorted', ['-S', '.'], wide_object(40000, 40000).encode(), True),
        ('large objects nested in both kinds', ['-c', '.'], json.dumps({'x': [big, {'y': big}], 'z': 1}).encode(), True),
        ('nested tostring', ['-r', 'tostring'], json.dumps({'a': {'b': [1, {f'k{i}': [i] for i in range(60)}, 2]}, 'c': 3}).encode(), True),
        ('nested join of tostring', ['-r', 'map(tostring) | join(";")'], json.dumps([[[i, {'a': [i]}]] for i in range(50)]).encode(), True),
    ]
    tree = json.dumps([1, [2, {'a': 3, 'b': [4, [5]]}], {}, [], 'six']).encode()
    cases += [
        ('.. on a flat array', ['-c', '..'], b'[1,2,3]\n', True),
        ('.. visits children in order', ['-c', '..'], tree, True),
        ('.. collected', ['-c', '[..] | length, .[5]'], tree, True),
        ('.. below an iterator', ['-c', '[.[] | ..] | length'], tree, True),
    ]
    mixes = {
        'strings': ['a', '', None, 'b\u00e9', 'c"\n'],
        'arrays': [[1], [], None, [2, [3]], [4]],
        'objects': [{'a': 1}, {}, None, {'b': 2, 'a': 3}, {'c': None}],
        'numbers': [1, None, 2.5, -4],
        'nulls': [None, None, None],
    }
    for name, items in mixes.items():
        for count in (0, 1, 2, 3, len(items), 200):
            doc = json.dumps([items[i % len(items)] for i in range(count)]).encode()
            cases.append((f'add {count} {name}', ['-c', 'add'], doc, True))
    return cases


def check_add_memory(candidate, cwd, env):
    """Joining n strings must not keep every partial result: that took 4 GB here."""
    doc = json.dumps([f'string {i}' for i in range(40000)]).encode()
    (cwd / 'strings.json').write_bytes(doc)
    with open(os.devnull, 'wb') as null:
        child = subprocess.Popen([str(candidate), 'add | length', 'strings.json'], cwd=cwd, env=env, stdout=null)
        _, status, usage = os.wait4(child.pid, 0)
    child.returncode = os.waitstatus_to_exitcode(status)
    peak = usage.ru_maxrss * (1 if os.uname().sysname == 'Darwin' else 1024)
    if child.returncode or peak > 256 << 20:
        raise AssertionError(f'add over 40000 strings: rc {child.returncode}, peak memory {peak >> 20} MiB')


def run_suite(candidate):
    ref_jq = find_ref_jq()

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        work = root / 'work'
        home = root / 'home'
        work.mkdir()
        home.mkdir()
        env = make_env(home)

        pretty_mixed = (
            b'{\n'
            b'  "z_key": "last-alpha",\n'
            b'  "a_key": [\n'
            b'    {"b": 2, "a": 1},\n'
            b'    {"a": 10, "c": 30}\n'
            b'  ],\n'
            b'  "nested": {"x": null, "y": false, "z": 0}\n'
            b'}\n'
        )
        (work / 'pretty.json').write_bytes(pretty_mixed)

        large_doc = build_large_pretty_doc()
        (work / 'large_2_5mb.json').write_bytes(large_doc)

        ndjson = build_ndjson_stream()
        (work / 'stream.ndjson').write_bytes(ndjson)

        # Tuple: (label, args, stdin_data, exact_rc)
        cases = [
            # Output formatting flags: -r, -c, -S, -n, -s
            ('pretty identity default', ['.'], pretty_mixed, True),
            ('-c compact pretty input', ['-c', '.'], pretty_mixed, True),
            ('-S sorted keys pretty', ['-S', '.'], pretty_mixed, True),
            ('-S -c sorted keys compact', ['-S', '-c', '.'], pretty_mixed, True),
            ('-r raw string vs json string', ['-r', '.z_key'], pretty_mixed, True),
            ('json string quoted without -r', ['.z_key'], pretty_mixed, True),
            ('-n null-input constructor', ['-n', '-c', '{a: 1, b: [2, 3], c: null, d: true}'], b'', True),
            ('-s slurp NDJSON stream', ['-s', '-c', 'length, .[0].id, .[-1].id'], ndjson, True),

            # Missing keys & out-of-range array indices MUST yield null (NOT exit 2!)
            ('missing object key -> null', ['-c', '.does_not_exist'], b'{"a":1}\n', True),
            ('nested missing key -> null', ['-c', '.a.missing.deep'], b'{"a":{"b":2}}\n', True),
            ('out-of-range positive index -> null', ['-c', '.[99]'], b'[10,20]\n', True),
            ('out-of-range negative index -> null', ['-c', '.[-99]'], b'[10,20]\n', True),
            ('-r missing key -> literal null', ['-r', '.missing'], b'{"a":1}\n', True),

            # -e exit status semantics
            ('-e true -> rc 0', ['-e', '.ok'], b'{"ok":true}\n', True),
            ('-e zero -> rc 0', ['-e', '.n'], b'{"n":0}\n', True),
            ('-e false -> rc 1', ['-e', '.ok'], b'{"ok":false}\n', True),
            ('-e null -> rc 1', ['-e', '.missing'], b'{"a":1}\n', True),
            ('-e empty -> rc 4', ['-e', 'empty'], b'{"a":1}\n', True),

            # Pipes |, comma ,, select, map, length, keys, type, has, constructors {}/[]
            ('pipe and comma', ['-c', '.a_key[] | .a, .b'], pretty_mixed, True),
            ('select + pipe', ['-c', '[.a_key[] | select(.a >= 10) | .c]'], pretty_mixed, True),
            ('map + arithmetic', ['-c', 'map(. * 3 + -1)'], b'[0, 2, -4]\n', True),
            ('length on array/object/string/null', ['-c', 'map(length)'], b'[[1,2,3], {"a":1,"b":2}, "hello", null]\n', True),
            ('keys on object and array', ['-c', 'keys'], b'{"z":1,"a":2,"m":3}\n', True),
            ('keys on array', ['-c', 'keys'], b'[10, 20, 30]\n', True),
            ('type builtin', ['-c', 'map(type)'], b'[null, true, 42, "s", [], {}]\n', True),
            ('has builtin', ['-c', 'has("x"), has("missing")'], b'{"x":null}\n', True),
            ('object and array constructors', ['-c', '{first: .[0], pair: [.[1], .[-1]], empty_o: {}, empty_a: []}'], b'[10, 20, 30]\n', True),

            # Escapes and Unicode surrogates
            ('escapes + BMP + surrogate pair raw', ['-r', '.[]'],
             b'["line1\\nline2\\t\\"q\\"\\\\slash\\/","\\u03bb","\\uD83D\\uDE00","\\uD834\\uDD1E"]\n', True),
            ('escapes + surrogate pair JSON', ['-c', '.[]'],
             b'["line1\\n\\t\\"\\\\","\\uD83D\\uDE00"]\n', True),

            # Multi-value NDJSON file + stdin
            ('multi-value NDJSON stdin', ['-c', '{id: .id, ok: .nested.ok, score: .score}'], ndjson, True),
            ('multi-value NDJSON file', ['-r', 'select(.nested.ok == true) | .nested.name', 'stream.ndjson'], None, True),

            # > 1 MiB (2.5+ MiB) pretty-printed + mixed-key-order JSON document
            ('>2.5 MiB pretty mixed-key JSON pipe+select', ['-r', '.records[] | select(.active and .meta.retry == 3) | .service', 'large_2_5mb.json'], None, True),
            ('>2.5 MiB pretty mixed-key JSON count', ['[.records[] | select(.meta != null)] | length', 'large_2_5mb.json'], None, True),
            ('>2.5 MiB pretty mixed-key JSON stdin', ['-c', '.records | length'], large_doc, True),

            # File vs stdin equivalence
            ('pretty file input with -S', ['-S', '.nested', 'pretty.json'], None, True),
        ] + scaling_cases()

        passed = 0
        for label, args, stdin_data, _ in cases:
            ref = run_tool(ref_jq, args, work, env, stdin_data)
            cand = run_tool(candidate, args, work, env, stdin_data)
            if cand.returncode != ref.returncode:
                raise AssertionError(
                    f'{label}: exit code mismatch (expected {ref.returncode}, got {cand.returncode})\n'
                    f'args={args!r}\nref_err={ref.stderr[:200]!r}\ncand_err={cand.stderr[:200]!r}'
                )
            if cand.stderr or ref.stderr:
                raise AssertionError(
                    f'{label}: unexpected stderr\nref_err={ref.stderr[:200]!r}\ncand_err={cand.stderr[:200]!r}'
                )
            if cand.stdout != ref.stdout:
                raise AssertionError(
                    f'{label}: stdout mismatch\nargs={args!r}\n'
                    f'expected_len={len(ref.stdout)} head={ref.stdout[:200]!r}\n'
                    f'got_len     ={len(cand.stdout)} head={cand.stdout[:200]!r}'
                )
            passed += 1

        check_add_memory(candidate, work, env)
        passed += 1

        error_cases = [
            ('invalid JSON trailing comma', ['.'], b'{"a":1,}\n'),
            ('invalid JSON unclosed object', ['.'], b'{"a":1\n'),
            ('invalid JSON double comma', ['.'], b'[1,,2]\n'),
            ('invalid lone high surrogate', ['.'], b'{"s":"\\uD800"}\n'),
            ('invalid filter syntax', ['.[unclosed'], b'{"a":1}\n'),
            ('missing input file', ['.', 'no_such_file_xyz.json'], None),
            ('invalid CLI flag', ['--bogus-fjq-flag-xyz', '.'], b'{}\n'),
        ]
        for label, args, stdin_data in error_cases:
            ref = run_tool(ref_jq, args, work, env, stdin_data)
            cand = run_tool(candidate, args, work, env, stdin_data)
            if ref.returncode <= 0 or cand.returncode <= 0:
                raise AssertionError(f'{label}: expected rc > 0, got ref={ref.returncode}, cand={cand.returncode}')
            if not cand.stderr:
                raise AssertionError(f'{label}: expected non-empty stderr on error')
            if cand.stdout:
                raise AssertionError(f'{label}: expected empty stdout on error, got {cand.stdout[:200]!r}')
            passed += 1

    print(f'test_fjq: {passed}/{passed} checks passed for {candidate}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', help='Path or name of candidate jq/fjq binary')
    args = parser.parse_args()
    run_suite(resolve_bin(args.candidate))


if __name__ == '__main__':
    main()
