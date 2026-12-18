"""Regression checks for raw fjq projection, fallback and atomic validation."""
import argparse
from pathlib import Path
import subprocess
import sys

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
    if sys.platform in ('darwin', 'linux'):
        syms = subprocess.run(['nm', '-u', str(exe)], capture_output=True, text=True)
        if 'cjson' in syms.stdout.lower():
            raise AssertionError('fjq unexpectedly references cJSON symbols')
    print(f'fjq passed {count} checks')


if __name__ == '__main__':
    main()
