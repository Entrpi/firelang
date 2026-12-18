"""Regression checks for raw fjq projection, fallback and atomic validation."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bin_dir', nargs='?', type=Path, default=ROOT / '.fire-build/tools')
    exe = parser.parse_args().bin_dir.resolve() / 'fjq'
    count = 0

    def check(blob, expected, query='.[].k', *, raw=True, error=None):
        nonlocal count
        cmd = [exe, *(['-r'] if raw else []), query]
        result = subprocess.run(cmd, input=blob, capture_output=True, timeout=10)
        stderr = b'fjq: ' + error + b'\n' if error else b''
        if (result.returncode != (2 if error else 0) or result.stdout != expected
                or result.stderr != stderr):
            raise AssertionError(f'{query[:48]} on {blob[:60]!r} returned {result.returncode}, '
                                 f'{len(result.stdout)} bytes {result.stdout[:64]!r}, {result.stderr[:96]!r}')
        count += 1

    # The first matching key wins, even when later objects change key order.
    check(b'[{"k":"a","k":"b"},{"n":1,"k":""},{"k":"c"}] \r\n', b'a\n\nc\n')
    check(b'{"items":[{"k":"a"},{"k":"b"}],"meta":[0,1]}', b'a\nb\n', '.items[].k')
    check(b'[{"s":{"k":"x","id":1},"a":[1]},{"s":{"k":"y"}}]', b'x\ny\n', '.[].s.k')
    check(b'[[{"k":"x"}],[],[{"k":"y"}]]', b'x\ny\n', '.[][].k')
    check(b'[]', b'')
    check(b'["","x","y"]', b'\nx\ny\n', '.[]')
    check(b'[{"k":"raw"},{"k":"\\u03bb\\n\\\""},{"k":"\xe7\x81\xab"}]', b'raw\n\xce\xbb\n"\n\xe7\x81\xab\n')
    check(b'[{"k":"text"},{"k":42},{"k":true}]', b'text\n42\ntrue\n')
    check(b'[{"k":"text"}]', b'"text"\n', raw=False)
    check(b'[{"k":"text"}]', b'text\n', '.[0].k')

    # Once a later row fails, even an entire pipe buffer of valid rows stays private.
    prefix = b'[{"k":"first"},' + b'{"k":"second"},' * 8192
    check(prefix + b'{"k":"last"}]', b'first\n' + b'second\n' * 8192 + b'last\n')
    for tail in (b'{"k":"bad",}]', b'{"k":"short', b'{"k":"x"}]false', b'{"k":"x"}]\0',
                 b'{"k":"\xc0\xaf"}]', b'{"k":"\\uD800"}]', b'{"k":"x","extra":01}]',
                 b'{"k":"x","extra":"\x01"}]', b'{"k":"x","extra":[1,]}]'):
        check(prefix + tail, b'', error=b'invalid JSON')
    check(prefix + b'{"x":0}]', b'', error=b'missing key')
    check(prefix + b'{"k":"\\u0000"}]', b'', error=b'NUL in JSON string')
    check(prefix + b'{"k":"x","extra":1e500}]', b'', error=b'number out of range')
    check(prefix + b'{"k":"x","extra":-1e500}]', b'', error=b'number out of range')
    check(b'{"k":"ok","tiny":1e-500}', b'1e-500\n', '.tiny')
    check(b'[18446744073709551615,-9223372036854775808]',
          b'[18446744073709551615,-9223372036854775808]\n', '.', raw=False)
    check(b'{"k":"\\uD83D\\uDE00"}', b'\xf0\x9f\x98\x80\n', '.k')
    check(b'{"k":"\\uD83D\\uDE00"}', b'"\xf0\x9f\x98\x80"\n', '.k', raw=False)
    for bad_surr in (b'[{"k":"\\uDC00"}]', b'[{"k":"\\uD83D\\u0041"}]', b'{"k":"\\u12'):
        check(bad_surr, b'', error=b'invalid JSON')
    near_eof = b'{"k":"' + b'a' * (1048576 - 10) + b'\\u12'
    assert len(near_eof) == 1048576
    check(near_eof, b'', error=b'invalid JSON')

    # Depth includes containers in skipped siblings. Exercise both sides of each bound.
    for n in (62, 63):
        data = b'[{"k":"ok","extra":' + b'[' * n + b'0' + b']' * n + b'}]'
        if n == 62:
            check(data, b'ok\n')
        else:
            check(data, b'', error=b'JSON nesting exceeds 64')
    key = 'x' * 4092
    check(b'[{"' + key.encode() + b'":"ok"}]', b'ok\n', '.[].' + key)
    check(b'[]', b'', '.[].' + key + 'x', error=b'filter exceeds 4096 bytes')
    payload = b'z' * (1048576 - 2)
    check(b'"' + payload + b'"', payload + b'\n', '.')
    check(b'"' + payload + b'!"', b'', '.', error=b'input exceeds 1 MiB')

    # NEON 16-byte boundary checks (0, 15, 16, 17, 31, 32, 33 bytes).
    for blen in (0, 15, 16, 17, 31, 32, 33):
        val = b'a' * blen
        check(b'["' + val + b'","z"]', val + b'\nz\n', '.[]')
        check(b'[{"k":"' + val + b'","sib":"' + val + b'","num":123456789012345},{"k":"z"}]',
              val + b'\nz\n')
        check(b'[{"a":{"b":"' + val + b'","id":0},"outer":"' + val + b'"},{"a":{"b":"ok"}}]',
              val + b'\nok\n', '.[].a.b')
    # Wide prefix lengths (17..32 bytes) and tiny malformed inputs with wide filters.
    check(b'[{"outer":{"inner":{"value":"x"}},"n":1},{"outer":{"inner":{"value":"ok"}}}]',
          b'x\nok\n', '.[].outer.inner.value')
    check(b'[}', b'', '.[].outer.inner.value', error=b'invalid JSON')

    # Escapes, UTF-8, control characters, and raw NUL around byte offsets 0, 15, 16, 17.
    for pos in (0, 15, 16, 17):
        pre = b'x' * pos
        check(b'[{"k":"raw"},{"k":"' + pre + b'\\n"}]', b'raw\n' + pre + b'\n\n')
        check(b'[{"k":"raw"},{"k":"' + pre + b'\xc3\xa9"}]', b'raw\n' + pre + b'\xc3\xa9\n')
        check(b'[{"k":"raw"},{"k":"' + pre + b'","' + pre + b'\\n":"1"}]', b'raw\n' + pre + b'\n')
        check(b'[{"k":"raw"},{"k":"' + pre + b'","sib":"' + pre + b'\\""}]', b'raw\n' + pre + b'\n')
        check(b'[{"k":"raw"},{"k":"' + pre + b'\x01"}]', b'', error=b'invalid JSON')
        check(b'[{"k":"raw"},{"k":"' + pre + b'\x00"}]', b'', error=b'invalid JSON')
        check(b'[{"k":"' + pre + b'"},{"k":"\\u0000"}]', b'', error=b'NUL in JSON string')

    # Sibling edge cases: 16-digit number, leading zero, trailing comma, and heterogeneous rollback.
    check(b'[{"k":"a","n":1000000000000000},{"k":"b"}]', b'a\nb\n')
    check(b'[{"k":"a","extra":{"x":[1,"two",{}],"y":"ok"}},{"k":"b"}]', b'a\nb\n')
    check(b'[{"k":"a","extra":{"x":[1,"\\n"]}},{"k":"b"}]', b'a\nb\n')
    check(b'[{"k":"a","extra":{"x":[1,01]}}]', b'', error=b'invalid JSON')
    check(b'[{"k":"a","n":01}]', b'', error=b'invalid JSON')
    check(b'[{"k":"a"},]', b'', error=b'invalid JSON')
    check(b'[{"k":"a"},{"x":1,"k":"b"},{"k":"c"}]', b'a\nb\nc\n')
    check(b'[{"k":"a"}] \t\n\x00\n', b'', error=b'invalid JSON')

    # Regular-file (fstat fast path) checks including empty, NUL, nested run, and 1 MiB bounds.
    def check_file(blob, expected, query='.[].k', *, raw=True, error=None):
        nonlocal count
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(blob)
            path = Path(tf.name)
        try:
            cmd = [exe, *(['-r'] if raw else []), query, str(path)]
            result = subprocess.run(cmd, capture_output=True, timeout=10)
            stderr = b'fjq: ' + error + b'\n' if error else b''
            if (result.returncode != (2 if error else 0) or result.stdout != expected
                    or result.stderr != stderr):
                raise AssertionError(f'{query[:48]} on file {blob[:60]!r} returned {result.returncode}, '
                                     f'{result.stdout[:64]!r}, {result.stderr[:96]!r}')
            count += 1
        finally:
            path.unlink(missing_ok=True)

    check_file(b'', b'', '.', error=b'invalid JSON')
    check_file(b'["a","b",' + b'"' + b'y' * 33 + b'"]', b'a\nb\n' + b'y' * 33 + b'\n', '.[]')
    check_file(b'[{"u":{"n":"' + b'p' * 32 + b'"},"z":0},{"u":{"n":"q"},"z":99}]',
               b'p' * 32 + b'\nq\n', '.[].u.n')
    check_file(b'[{"k":"a"}\x00]', b'', error=b'invalid JSON')
    check_file(b'"' + payload + b'"', payload + b'\n', '.')
    check_file(b'"' + payload + b'!"', b'', '.', error=b'input exceeds 1 MiB')
    if sys.platform in ('darwin', 'linux') and shutil.which('nm'):
        syms = subprocess.run(['nm', '-u', str(exe)], capture_output=True, text=True)
        if 'cjson' in syms.stdout.lower():
            raise AssertionError('fjq unexpectedly references cJSON symbols')
    print(f'fjq passed {count} checks')


if __name__ == '__main__':
    main()
